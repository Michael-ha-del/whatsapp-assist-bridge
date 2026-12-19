"""Reminders: the Home Assistant side (storage, timers, sending). Fork only.

The message format is read in reminders.py. A reminder belongs to the person who wrote it and goes only to them.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, time as clock_time
import logging
import secrets
from typing import Any, Awaitable, Callable

from homeassistant.core import CoreState, HomeAssistant, callback
from homeassistant.helpers.event import async_track_point_in_utc_time
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import reminders
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

LATE_SECONDS = 60  # later than this (Home Assistant was down): say so in the reminder
SET = "set"  # answer of async_message: the reminder is stored


@dataclass
class Reminder:
    id: str
    sender: str  # WhatsApp id of the person who wrote it
    user_id: str  # their Home Assistant user
    text: str
    due: float  # epoch seconds; for a repeating reminder: the next time
    days: list[int] | None = None  # 0 = Sunday .. 6 = Saturday; None = one time
    at: str | None = None  # "HH:MM", only for a repeating reminder

    @classmethod
    def from_dict(cls, d: dict) -> "Reminder | None":
        try:
            days = [int(x) for x in d["days"]] if d.get("days") else None
            if days and not all(0 <= x <= 6 for x in days):
                return None
            at = clock_time.fromisoformat(d["at"]).strftime("%H:%M") if days else None
            return cls(str(d["id"]), str(d["sender"]), str(d["user_id"]), str(d["text"]), float(d["due"]), days, at)
        except (KeyError, TypeError, ValueError):
            return None

    @property
    def due_local(self) -> datetime:
        return dt_util.as_local(dt_util.utc_from_timestamp(self.due))


class ReminderBook:
    """The reminders of one config entry."""

    def __init__(self, hass: HomeAssistant, entry_id: str, texts: Callable[[], dict[str, str]],
                 send: Callable[[str, str], Awaitable[Any]], allowed: Callable[[str, str], Awaitable[bool]]) -> None:
        self.hass = hass
        self.items: dict[str, Reminder] = {}
        self._unsub: dict[str, Callable[[], None]] = {}
        self._unloaded = False
        self._store: Store = Store(hass, 1, f"{DOMAIN}.{entry_id}.reminders")
        self._texts = texts
        self._send = send  # (wa_id, text)
        self._allowed = allowed  # (wa_id, user id) -> still an allowed sender, linked to that same user?

    async def async_load(self) -> None:
        saved = await self._store.async_load() or {}
        for raw in saved.get("reminders") or []:
            item = Reminder.from_dict(raw) if isinstance(raw, dict) else None
            if item is None:
                _LOGGER.warning("WhatsApp: a stored reminder could not be read and was skipped")
                continue
            self.items[item.id] = item
            self._arm(item)

    @callback
    def async_unload(self) -> None:
        """Stop the timers. The reminders stay in storage and are armed again on the next setup."""
        self._unloaded = True
        for unsub in self._unsub.values():
            unsub()
        self._unsub.clear()

    async def async_message(self, sender: str, user_id: str, message: str) -> str | None:
        """SET, the text of an answer, or None when the message is not a reminder and goes to the AI."""
        now = dt_util.now()
        found = reminders.parse(message, now)
        if isinstance(found, reminders.Mistake):
            return self._texts()[f"remind_{found.reason}"]
        new_id = secrets.token_hex(6)
        if isinstance(found, reminders.Once):
            item = Reminder(new_id, sender, user_id, found.text, found.due.timestamp())
        elif isinstance(found, reminders.Repeat):
            item = Reminder(new_id, sender, user_id, found.text, reminders.next_due(found.days, found.at, now).timestamp(),
                            list(found.days), found.at.strftime("%H:%M"))
        else:
            return None
        self.items[item.id] = item
        await self._save()  # before the ✅: what is confirmed is stored
        self._arm(item)
        return SET

    async def _save(self) -> None:
        await self._store.async_save({"reminders": [asdict(r) for r in self.items.values()]})

    @callback
    def _arm(self, item: Reminder) -> None:
        if self._unloaded:  # a reload while a reminder was being sent: the new setup arms it
            return

        @callback
        def fire(_now: Any = None) -> None:
            self._unsub.pop(item.id, None)
            self.hass.async_create_task(self._run(item.id))

        if item.due > dt_util.utcnow().timestamp():
            self._unsub[item.id] = async_track_point_in_utc_time(self.hass, fire, dt_util.utc_from_timestamp(item.due))
        elif self.hass.state is CoreState.running:
            fire()
        else:  # its time passed while Home Assistant was down
            self._unsub[item.id] = async_at_started(self.hass, fire)

    async def _run(self, item_id: str) -> None:
        item = self.items.get(item_id)
        if item is None:
            return
        try:
            if not await self._allowed(item.sender, item.user_id):
                _LOGGER.warning("WhatsApp: a reminder was dropped: its writer is no longer an allowed sender")
                self.items.pop(item_id, None)
                await self._save()
                return
            now = dt_util.now()
            due, following = item.due_local, None
            if item.days and item.at:
                days, at = tuple(item.days), clock_time.fromisoformat(item.at)
                due = reminders.last_due(days, at, due, now)  # only the latest one that was missed
                following = reminders.next_due(days, at, now)
            try:
                await self._send(item.sender, self._text(item.text, due, now))
            except Exception as err:  # noqa: BLE001
                _LOGGER.error("WhatsApp: a reminder could not be sent: %s", err)
            # Stored only now: after a crash while sending, a reminder comes twice rather than never.
            if following is None:
                self.items.pop(item_id, None)
            else:
                item.due = following.timestamp()
                self._arm(item)
            await self._save()
        except Exception:  # noqa: BLE001
            _LOGGER.exception("WhatsApp: a reminder failed")

    def _text(self, text: str, due: datetime, now: datetime) -> str:
        t = self._texts()
        out = t["remind"].format(text=text)
        if now.timestamp() - due.timestamp() > LATE_SECONDS:
            when = due.strftime("%H:%M" if due.date() == now.date() else "%d/%m %H:%M")
            out += "\n" + t["remind_late"].format(when=when)
        return out
