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
SNOOZE_MINUTES = 10
MAX_MINUTES = 24 * 60  # the longest timer
WAIT_SECONDS = 10 * 60  # how long a number is taken as the answer to "in how many minutes?"
BUTTON_SECONDS = 7 * 24 * 3600  # how long the buttons of a reminder work
BUTTON_PREFIX = "rem:"
RETRY_SECONDS = (60, 120, 120, 120, 120, 3600)  # waits between the tries when there is no internet; then it gives up
SET = "set"  # an answer that is only a ✅: it was done and stored


class NoInternet(Exception):
    """Nothing can be sent now: not to WhatsApp and not to the phone app."""


@dataclass
class Reminder:
    id: str
    sender: str  # WhatsApp id of the person who wrote it
    user_id: str  # their Home Assistant user
    text: str
    due: float  # epoch seconds; for a repeating reminder: the next time
    days: list[int] | None = None  # 0 = Sunday .. 6 = Saturday; None = one time
    at: str | None = None  # "HH:MM", only for a repeating reminder
    tries: int = 0  # how many times it could not be sent because there was no internet
    first_due: float | None = None  # when it was due before those tries

    @classmethod
    def from_dict(cls, d: dict) -> "Reminder | None":
        try:
            days = [int(x) for x in d["days"]] if d.get("days") else None
            if days and not all(0 <= x <= 6 for x in days):
                return None
            at = clock_time.fromisoformat(d["at"]).strftime("%H:%M") if days else None
            return cls(str(d["id"]), str(d["sender"]), str(d["user_id"]), str(d["text"]), float(d["due"]), days, at,
                       int(d.get("tries") or 0), float(d["first_due"]) if d.get("first_due") else None)
        except (KeyError, TypeError, ValueError):
            return None

    @property
    def due_local(self) -> datetime:
        return dt_util.as_local(dt_util.utc_from_timestamp(self.due))


class ReminderBook:
    """The reminders of one config entry."""

    def __init__(self, hass: HomeAssistant, entry_id: str, texts: Callable[[], dict[str, str]],
                 send: Callable[[str, str, list[tuple[str, str]]], Awaitable[str | None]],
                 to_phone: Callable[[str, str, list[tuple[str, str]]], Awaitable[Any]],
                 allowed: Callable[[str, str], Awaitable[bool]]) -> None:
        self.hass = hass
        self.items: dict[str, Reminder] = {}
        self._unsub: dict[str, Callable[[], None]] = {}
        self._unloaded = False
        self.sent: dict[str, dict] = {}  # token in the button ids -> sender, text, time of a reminder that was sent
        self.waiting: dict[str, dict] = {}  # sender -> token, time: the bot asked "in how many minutes?"
        self.lists: dict[str, list[str]] = {}  # sender -> reminder ids in the order of the last list they got
        self._store: Store = Store(hass, 1, f"{DOMAIN}.{entry_id}.reminders")
        self._texts = texts
        # (wa_id, text, [(button id, title)]) -> WhatsApp message id, or None when it went to the phone app instead.
        # Raises NoInternet.
        self._send = send
        self._to_phone = to_phone  # (wa_id, text, buttons): the Home Assistant app of that person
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
        self.sent = dict(saved.get("sent") or {})
        self.waiting = dict(saved.get("waiting") or {})
        self.lists = dict(saved.get("lists") or {})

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
        if (answer := await self._minutes(sender, user_id, message, now)) is not None:
            return answer
        found = reminders.parse(message, now)
        if isinstance(found, reminders.ListAll):
            return await self._list(sender, now)
        if isinstance(found, reminders.Delete):
            return await self._delete(sender, found.number)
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
        return await self._add(item)

    async def async_button(self, sender: str, user_id: str, button_id: str) -> str:
        """A tap on a button of a reminder: SET or the text of an answer."""
        action, _, token = button_id.removeprefix(BUTTON_PREFIX).partition(":")
        record = self.sent.get(token)
        if record is None or record["sender"] != sender or self._old(record, BUTTON_SECONDS):
            return self._texts()["button_expired"]
        snoozed = record.get("next")  # the reminder that a snooze or timer of this message set
        if snoozed and snoozed not in self.items:
            return self._texts()["button_expired"]  # it came already: its own message has the buttons now
        if action == "timer":
            self.waiting[sender] = {"token": token, "time": dt_util.utcnow().timestamp()}
            await self._save()
            return self._texts()["remind_ask"]
        if action == "snooze":
            return await self._again(sender, user_id, token, SNOOZE_MINUTES)
        self.sent.pop(token)  # done: also ends a snooze or timer that was set from this message
        self._remove(snoozed)
        await self._save()
        return SET

    @callback
    def stop_waiting(self, sender: str) -> None:
        self.waiting.pop(sender, None)

    async def _minutes(self, sender: str, user_id: str, message: str, now: datetime) -> str | None:
        """The answer to "in how many minutes?". Any other message ends the waiting and is handled as usual."""
        wait = self.waiting.pop(sender, None)
        if wait is None or self._old(wait, WAIT_SECONDS) or wait["token"] not in self.sent:
            return None
        number = message.strip()
        if not (number.isascii() and number.isdigit()):
            return None
        if len(number) > 6 or not 1 <= int(number) <= MAX_MINUTES:
            self.waiting[sender] = wait
            return self._texts()["remind_bad_minutes"].format(max=MAX_MINUTES)
        return await self._again(sender, user_id, wait["token"], int(number))

    async def _again(self, sender: str, user_id: str, token: str, minutes: int) -> str:
        """The same reminder once more in N minutes. A repeating reminder keeps its own schedule."""
        record = self.sent[token]
        self._remove(record.get("next"))  # a second snooze of the same message replaces the first one
        record["next"] = secrets.token_hex(6)
        return await self._add(Reminder(record["next"], sender, user_id, record["text"],
                                        dt_util.utcnow().timestamp() + minutes * 60))

    @callback
    def _remove(self, item_id: str | None) -> None:
        self.items.pop(item_id, None)
        if unsub := self._unsub.pop(item_id, None):
            unsub()

    async def _add(self, item: Reminder) -> str:
        self.items[item.id] = item
        await self._save()  # before the ✅: what is confirmed is stored
        self._arm(item)
        return SET

    async def _list(self, sender: str, now: datetime) -> str:
        t = self._texts()
        mine = sorted((r for r in self.items.values() if r.sender == sender), key=lambda r: r.due)
        self.lists[sender] = [r.id for r in mine]
        await self._save()
        if not mine:
            return t["remind_none"]
        return "\n".join([t["remind_list"], *(
            t["remind_list_item"].format(n=n, when=self._when(r, now), text=_short(r.text))
            for n, r in enumerate(mine, 1))])

    async def _delete(self, sender: str, number: int) -> str:
        """By the numbers of the last list this person got, so a list that changed since cannot hit another one."""
        shown = self.lists.get(sender) or []
        item = self.items.get(shown[number - 1]) if 1 <= number <= len(shown) else None
        if item is None or item.sender != sender:
            return self._texts()["remind_no_number"].format(n=number)
        self._remove(item.id)
        await self._save()
        return SET

    def _when(self, item: Reminder, now: datetime) -> str:
        t, due = self._texts(), item.due_local
        if item.days:
            if len(item.days) == 7:
                return t["remind_daily"].format(time=item.at)
            names = t["remind_day_names"].split()
            return t["remind_days"].format(days=" ".join(names[d] for d in item.days), time=item.at)
        ahead = (due.date() - now.date()).days
        if ahead in (0, 1):
            return t["remind_tomorrow" if ahead else "remind_today"].format(time=due.strftime("%H:%M"))
        return due.strftime("%d/%m %H:%M" if due.year == now.year else "%d/%m/%Y %H:%M")

    @staticmethod
    def _old(record: dict, seconds: float) -> bool:
        return dt_util.utcnow().timestamp() - record["time"] > seconds

    async def _save(self) -> None:
        self.sent = {k: v for k, v in self.sent.items() if not self._old(v, BUTTON_SECONDS)}
        await self._store.async_save({"reminders": [asdict(r) for r in self.items.values()], "sent": self.sent,
                                      "waiting": self.waiting, "lists": self.lists})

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
            elif item.first_due:
                due = dt_util.as_local(dt_util.utc_from_timestamp(item.first_due))
            again = None  # when to try once more
            try:
                await self._deliver(item, self._text(item.text, due, now), now)
            except NoInternet:
                if item.tries < len(RETRY_SECONDS):
                    again = dt_util.utcnow().timestamp() + RETRY_SECONDS[item.tries]
                else:
                    _LOGGER.error("WhatsApp: no internet, a reminder was given up after %d tries", item.tries + 1)
            # Stored only now: after a crash while sending, a reminder comes twice rather than never.
            if item_id not in self.items:
                pass  # deleted in the meantime
            elif following is not None:
                item.due = following.timestamp()
                self._arm(item)
                if again:  # the missed one is tried on its own, next to the schedule
                    await self._add(Reminder(secrets.token_hex(6), item.sender, item.user_id, item.text, again,
                                             tries=1, first_due=due.timestamp()))
            elif again:
                item.due, item.tries, item.first_due = again, item.tries + 1, due.timestamp()
                self._arm(item)
            else:
                self.items.pop(item_id)
            await self._save()
        except Exception:  # noqa: BLE001
            _LOGGER.exception("WhatsApp: a reminder failed")

    async def _deliver(self, item: Reminder, text: str, now: datetime) -> None:
        token = secrets.token_hex(6)
        record = {"sender": item.sender, "user_id": item.user_id, "text": item.text, "time": now.timestamp(), "message": text, "mid": None}
        self.sent[token] = record
        try:
            record["mid"] = await self._send(item.sender, text, self._buttons(token))
        except NoInternet:
            self.sent.pop(token, None)
            raise
        except Exception as err:  # noqa: BLE001
            self.sent.pop(token, None)
            _LOGGER.error("WhatsApp: a reminder could not be sent: %s", err)

    def _buttons(self, token: str) -> list[tuple[str, str]]:
        t = self._texts()
        return [(f"{BUTTON_PREFIX}{a}:{token}", t[f"remind_btn_{a}"]) for a in ("done", "snooze", "timer")]

    async def async_undelivered(self, mid: str | None) -> None:
        """WhatsApp accepted a message and reported later that it was not delivered: if it was a reminder, use the app."""
        token = next((k for k, v in self.sent.items() if mid and v.get("mid") == mid), None)
        if token is None:
            return
        record = self.sent[token]
        record["mid"] = None  # so a second report of the same message does nothing
        await self._save()
        await self._to_phone(record["sender"], record["message"], self._buttons(token))

    async def async_phone_action(self, action_id: str, reply: object) -> None:
        """A button of a reminder in the Home Assistant app. The token in its id was sent only to that person."""
        action, _, token = action_id.removeprefix(BUTTON_PREFIX).partition(":")
        record = self.sent.get(token)
        if record is None:
            _LOGGER.info("WhatsApp: a button of an old reminder was tapped in the app")
            return
        sender, user_id = record["sender"], str(record.get("user_id"))
        if not await self._allowed(sender, user_id):
            return
        answer = await self.async_button(sender, user_id, action_id)
        if action == "timer" and sender in self.waiting:  # the app asks for the number itself, in the same step
            answer = await self._minutes(sender, user_id, str(reply or ""), dt_util.now())
            self.waiting.pop(sender, None)
            if answer != SET:
                bad = self._texts()["remind_bad_minutes"].format(max=MAX_MINUTES)
                await self._to_phone(sender, bad, self._buttons(token))
                return
        if answer != SET:
            await self._to_phone(sender, answer, [])

    def _text(self, text: str, due: datetime, now: datetime) -> str:
        t = self._texts()
        out = t["remind"].format(text=text)
        if now.timestamp() - due.timestamp() > LATE_SECONDS:
            when = due.strftime("%H:%M" if due.date() == now.date() else "%d/%m %H:%M")
            out += "\n" + t["remind_late"].format(when=when)
        return out


def _short(text: str, limit: int = 100) -> str:
    line = " ".join(text.split())
    return line if len(line) <= limit else line[:limit].rstrip() + "…"
