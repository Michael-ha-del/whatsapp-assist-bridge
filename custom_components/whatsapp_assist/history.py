"""Questions about the past: read only, and only for the people in PEOPLE. Fork only. The spec is docs/HISTORY_SPEC.md.

The AI only understands the question (which device, what about it, which period). The answer is worked out and worded here
and sent by the bridge itself, so an AI cannot change a number on the way. Everything is read from Home Assistant's
recorder: nothing is switched, and no device or car is contacted.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime, time as clock, timedelta
import logging
import re
from typing import Any

from homeassistant.components.homeassistant.exposed_entities import async_should_expose
from homeassistant.core import Context, HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from homeassistant.util.location import distance

from . import schedule

_LOGGER = logging.getLogger(__name__)

PEOPLE = ("person.michael", "person.koral")  # by the phone number that wrote; checked in code, never by the AI
TOOL = "GetHistory"  # "Get": the bridge treats it as read only (fallback.py)

CAR_BATTERY = "sensor.byd_atto_3_battery_level"
CAR_CHARGING = "binary_sensor.byd_atto_3_charging"
SAME_AS = {"sensor.car_location": "device_tracker.byd_atto_3_location"}  # its own history is young and has no coordinates
LONG_TERM = {"sensor.front_door_lock_battery": "sensor.front_door_lock_battery_history"}  # hourly values kept elsewhere

LAST, COUNT, DURATION, VALUE, CHANGE, CHARGE = "last", "count", "duration", "value_at", "change", "last_charge"
QUESTIONS = (LAST, COUNT, DURATION, VALUE, CHANGE, CHARGE)
PERIODS = {"last_24_hours": 1, "last_7_days": 7, "last_30_days": 30}
SWITCHED = ("binary_sensor", "switch", "light", "input_boolean", "fan", "climate", "media_player", "cover", "lock",
            "device_tracker")
BAD = ("", "unavailable", "unknown", "None")
FAR = 400  # days: how far back is looked at all
SHOWN = 10
GAP_NOTE = timedelta(minutes=5)  # a device that was away for less is not worth a note

DESCRIPTION = (
    "Answer a question about the PAST of a device: when something last happened, how many times, for how long, what a value "
    "was, how it changed, when the car was last charged. Use it for every such question, never your own guess. It only "
    "reads. The bridge sends the answer to the user by itself. "
    "question: last = the last time it was opened / turned on / came home (state off: closed / turned off / left home). "
    "count = how many times and when. duration = how long it was on or open. value_at = the value, state or place at one "
    "moment (needs time_from and a day). change = how much a number rose or fell in a period. last_charge = the car's last "
    "charging. name = the device's name exactly as in the overview of the devices; for a battery the name of the battery sensor. "
    "The day: period, or date_from (and date_to) as YYYY-MM-DD. Hours: time_from, time_to as HH:MM. "
    "'how much battery did the car have yesterday at 18:00' -> value_at, period yesterday, time_from 18:00. "
    "'when was the safe last opened' -> last. 'how long was the AC on yesterday' -> duration, period yesterday."
)


class Ask(Exception):
    """The question cannot be answered as it was put; the text tells the AI why."""


def allowed(rt: Any, sender: str) -> bool:
    return rt.senders.get(sender) in PEOPLE


def prompt(rt: Any, sender: str, t: dict[str, str]) -> str:
    if not allowed(rt, sender):
        return t["prompt_history_denied"]
    now = dt_util.now()
    return t["prompt_history"].format(date=now.strftime("%Y-%m-%d"), day=t["weekdays"].split()[now.weekday()])


# ---------------------------------------------------------------- the period


@dataclass(frozen=True)
class Window:
    start: datetime  # UTC, like every time here until it is shown
    end: datetime
    label: str


def _local(day: date, at: clock) -> datetime:
    return dt_util.as_utc(datetime.combine(day, at, tzinfo=dt_util.get_default_time_zone()))


def _day(value: Any, today: date) -> date | None:
    text = str(value or "").strip()
    if not text:
        return None
    if m := re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})(?:[T ].*)?", text):
        year, month, day = map(int, m.groups())
    elif m := re.fullmatch(r"(\d{1,2})[/.](\d{1,2})(?:[/.](\d{4}|\d{2}))?", text):
        day, month, year = int(m[1]), int(m[2]), int(m[3] or 0)
        year = year + 2000 if 0 < year < 100 else year
        if not year:
            year = today.year if (month, day) <= (today.month, today.day) else today.year - 1
    else:
        raise Ask(f"'{text}' is not a date. Use YYYY-MM-DD.")
    try:
        return date(year, month, day)
    except ValueError:
        raise Ask(f"There is no such date: {text}. Ask the user which day they mean.") from None


def _hour(value: Any) -> clock | None:
    text = str(value or "").strip()
    if not text:
        return None
    if (m := re.fullmatch(r"(\d{1,2})(?::(\d{2}))?(?::\d{2})?", text)) and int(m[1]) <= 24 and int(m[2] or 0) < 60:
        return clock(int(m[1]) % 24, int(m[2] or 0))
    raise Ask(f"'{text}' is not a time. Use HH:MM.")


def _days(args: dict, now: datetime) -> tuple[date, date] | None:
    today = dt_util.as_local(now).date()
    first, last = _day(args.get("date_from"), today), _day(args.get("date_to"), today)
    if first or last:
        first, last = first or last, last or first
        return min(first, last), max(first, last)
    period = str(args.get("period") or "").strip()
    if period in ("today", "yesterday"):
        day = today - timedelta(days=period == "yesterday")
        return day, day
    return None


def window(args: dict, now: datetime, default_days: int) -> Window:
    """now is UTC. Without a period: the last default_days."""
    begin, until = _hour(args.get("time_from")), _hour(args.get("time_to"))
    period = str(args.get("period") or "").strip()
    if period and period not in ("today", "yesterday", *PERIODS):
        raise Ask(f"period must be one of: today, yesterday, {', '.join(PERIODS)}. For other days use date_from and date_to.")
    days = _days(args, now)
    if days is None and (begin or until) and period not in PERIODS:
        days = (dt_util.as_local(now).date(),) * 2
    if days is None:
        count = PERIODS.get(period, default_days)
        label = {1: "24 השעות האחרונות", 7: "7 הימים האחרונים", 30: "30 הימים האחרונים"}.get(count, "")
        return Window(now - timedelta(days=count), now, label)
    first, last = days
    start = _local(first, begin or clock(0))
    end = _local(last, until) if until and until != clock(0) else _local(last + timedelta(days=1), clock(0))
    if end <= start and first == last:  # from 22:00 until 06:00
        end = _local(last + timedelta(days=1), until or clock(0))
    if start >= now:
        raise Ask("That time has not come yet. Tell the user you can only tell about the past.")
    label = _date(start, now) if first == last else f"{_date(start, now)} עד {_date(_local(last, clock(12)), now)}"
    if begin or until:
        label += f", {_clock(start)} עד {_clock(min(end, now))}"
    return Window(start, min(end, now), label)


def moment(args: dict, now: datetime) -> datetime:
    at = _hour(args.get("time_from")) or _hour(args.get("time_to"))
    if at is None:
        raise Ask("For value_at pass time_from. If the user named no hour, ask them for it.")
    days = _days(args, now)
    day = days[0] if days else dt_util.as_local(now).date()
    when = _local(day, at)
    if when > now:
        raise Ask("That time has not come yet. Tell the user you can only tell about the past.")
    return when


# ---------------------------------------------------------------- wording (Hebrew, like the rest of the fork's own answers)


def _clock(when: datetime) -> str:
    return dt_util.as_local(when).strftime("%H:%M")


def _date(when: datetime, now: datetime) -> str:
    day, today = dt_util.as_local(when).date(), dt_util.as_local(now).date()
    text = f"{day.day}/{day.month}" + (f"/{day.year}" if day.year != today.year else "")
    name = {0: "היום", 1: "אתמול"}.get((today - day).days)
    return f"{name} ({text})" if name else text


def _at(when: datetime, now: datetime) -> str:
    return f"{_date(when, now)} ב-{_clock(when)}"


def length(span: timedelta) -> str:
    seconds = int(span.total_seconds())
    if seconds < 60:
        return "פחות מדקה"
    minutes = round(seconds / 60)
    hours, minutes = divmod(minutes, 60)
    parts = []
    if hours:
        parts.append({1: "שעה", 2: "שעתיים"}.get(hours, f"{hours} שעות"))
    if minutes:
        parts.append("דקה" if minutes == 1 else f"{minutes} דקות")
    return " ו-".join(parts)


@dataclass(frozen=True)
class Words:
    on: str
    off: str
    ons: str
    offs: str
    lasting: str


_OPEN = Words("פתיחה", "סגירה", "פתיחות", "סגירות", "פתיחה")
_POWER = Words("הדלקה", "כיבוי", "הדלקות", "כיבויים", "פעולה")
_LOCK = Words("פתיחת נעילה", "נעילה", "פתיחות נעילה", "נעילות", "מצב לא נעול")
_HOME = Words("חזרה הביתה", "יציאה מהבית", "חזרות הביתה", "יציאות מהבית", "שהייה בבית")
_SENSE = Words("זיהוי", "סיום זיהוי", "זיהויים", "סיומי זיהוי", "זיהוי")


def _times(number: int, words: Words, on: bool) -> str:
    return f"{words.on if on else words.off} אחת" if number == 1 else f"{number} {words.ons if on else words.offs}"


# ---------------------------------------------------------------- the device


@dataclass(frozen=True)
class Device:
    entity_id: str
    name: str
    kind: str  # the domain
    device_class: str
    unit: str

    @property
    def words(self) -> Words:
        if self.kind == "device_tracker":
            return _HOME
        if self.kind == "lock" or self.device_class == "lock":
            return _LOCK
        if self.kind == "cover" or self.device_class in ("opening", "door", "window", "garage_door"):
            return _OPEN
        if self.kind == "binary_sensor" and self.device_class not in ("power", "running", "battery_charging", "plug", "light"):
            return _SENSE
        return _POWER

    def is_on(self, state: str) -> bool:
        if self.kind == "device_tracker":
            return state == "home"
        if self.kind == "cover":
            return state != "closed"
        if self.kind == "climate":
            return state != "off"
        if self.kind == "media_player":
            return state not in ("off", "standby")
        if self.kind == "lock":
            return state != "locked"
        return state == "on"


def _devices(hass: HomeAssistant, assistant: str) -> dict[str, tuple[Device, list[str]]]:
    """Every exposed device with a past, also one whose integration is switched off: its past is still there."""
    registry = er.async_get(hass)
    ids = {s.entity_id for s in hass.states.async_all((*SWITCHED, "sensor"))}
    ids |= {e.entity_id for e in registry.entities.values() if e.domain in (*SWITCHED, "sensor")}
    out = {}
    for entity_id in ids:
        if not async_should_expose(hass, assistant, entity_id):
            continue
        entry, state = registry.async_get(entity_id), hass.states.get(entity_id)
        attributes = state.attributes if state else {}
        aliases = [a for a in ((entry.aliases if entry else None) or ()) if isinstance(a, str) and a.strip()]
        full = (state.name if state else None) or (entry and (entry.name or entry.original_name)) or entity_id
        domain = entity_id.split(".", 1)[0]
        device_class = str(attributes.get("device_class") or (entry and (entry.device_class or entry.original_device_class)) or "")
        unit = str(attributes.get("unit_of_measurement") or (entry and entry.unit_of_measurement) or "")
        if device_class == "battery" and domain == "sensor":
            unit = unit or "%"
        names = [full, *aliases, entity_id]
        # said with the kind of device, while its name is only the room
        kinds = {"climate": "מזגן", "cover": "תריס", "light": "אור", "media_player": "טלוויזיה"}.get(domain)
        names += [f"{kinds} {n}" for n in (full, *aliases)] if kinds else []
        out[entity_id] = (Device(entity_id, aliases[0] if aliases else full, domain, device_class, unit), names)
    return out


def _numeric(hass: HomeAssistant, device: Device) -> bool:
    if device.kind != "sensor":
        return False
    state = hass.states.get(device.entity_id)
    return bool(device.unit) or (state is not None and _number(state.state) is not None)


def _fits(hass: HomeAssistant, device: Device, question: str) -> bool:
    if question in (LAST, COUNT, DURATION):
        return device.kind in SWITCHED or device.entity_id in SAME_AS
    return _numeric(hass, device) if question == CHANGE else True


def find(hass: HomeAssistant, name: str, question: str, assistant: str) -> list[Device]:
    """The device that is meant; more than one only when they carry the very same name (one TV, two integrations)."""
    every = _devices(hass, assistant)
    fit = {k: v for k, v in every.items() if _fits(hass, v[0], question)}
    wanted = name.strip().casefold()
    if not wanted:
        raise Ask("Pass the device's name. If the user named no device, ask which one.")
    exact = [d for d, names in fit.values() if wanted in (n.casefold() for n in names)]
    if question == VALUE and len(exact) > 1:  # "the car": its place
        exact = [d for d in exact if d.kind == "device_tracker" or d.entity_id in SAME_AS] or exact
    ids = {SAME_AS.get(d.entity_id, d.entity_id) for d in exact}
    if len(ids) > 1 and len({d.name.casefold() for d in exact}) > 1:
        raise Ask(f"More than one device fits '{name}': {'; '.join(sorted({d.name for d in exact}))}. Ask the user which one.")
    close: list[str] = []
    if not exact:
        key, close = schedule.resolve_name(name, {k: names for k, (_, names) in fit.items()})
        exact = [fit[key][0]] if key else []
    if not exact:
        raise Ask(f"No single device fits '{name}' for this question, so nothing was answered." + (
            f" The closest names: {'; '.join(dict.fromkeys(close))}. If one is clearly meant, call again with that exact name; "
            "otherwise ask the user which one." if close else " Tell the user this device has no history here."))
    result = {}
    for device in exact:
        real = SAME_AS.get(device.entity_id, device.entity_id)
        result[real] = device if real == device.entity_id else replace(
            device, entity_id=real, kind=real.split(".", 1)[0], device_class="", unit="")
    return list(result.values())


# ---------------------------------------------------------------- what was recorded


@dataclass(frozen=True)
class Row:
    at: datetime
    state: str | None  # None = not available then
    where: tuple[float, float] | None = None


def _number(state: Any) -> float | None:
    try:
        value = float(state)
    except (TypeError, ValueError):
        return None
    return value if abs(value) < 1e12 else None


def _row(state: Any, start: datetime) -> Row:
    lat, lon = state.attributes.get("latitude"), state.attributes.get("longitude")
    return Row(max(state.last_updated, start), None if state.state in BAD else state.state,
               (lat, lon) if lat is not None and lon is not None else None)


async def rows(hass: HomeAssistant, entity_id: str, start: datetime, end: datetime) -> list[Row]:
    """What the device was, from start (or from its first record) until end. Oldest first, without repetitions."""
    from homeassistant.components.recorder import get_instance, history  # noqa: PLC0415

    place = entity_id.startswith("device_tracker.")

    def read() -> list[Any]:
        return history.get_significant_states(
            hass, start, end, [entity_id], include_start_time_state=True, significant_changes_only=False,
            no_attributes=not place).get(entity_id, [])

    found = [_row(s, start) for s in await get_instance(hass).async_add_executor_job(read)]
    now_state = hass.states.get(entity_id)
    # the newest change may not be written yet, and a device that never changes may have no record left
    if now_state is not None and now_state.last_changed <= end and (not found or now_state.last_changed > found[-1].at):
        found.append(replace(_row(now_state, start), at=max(now_state.last_changed, start)))
    found.sort(key=lambda r: r.at)
    out: list[Row] = []
    for row in found:
        if out and out[-1].state == row.state and (not place or out[-1].where == row.where):
            continue
        out.append(row)
    return out


async def hourly(hass: HomeAssistant, entity_id: str, start: datetime, end: datetime) -> list[tuple[datetime, float]]:
    """(beginning of the hour, mean) from the long-term statistics."""
    from homeassistant.components.recorder import get_instance, statistics  # noqa: PLC0415

    wanted = LONG_TERM.get(entity_id, entity_id)
    data = await get_instance(hass).async_add_executor_job(
        statistics.statistics_during_period, hass, start, end, {wanted}, "hour", None, {"mean"})
    return [(dt_util.utc_from_timestamp(r["start"]), r["mean"]) for r in data.get(wanted, []) if r.get("mean") is not None]


def without_glitches(points: list[tuple[datetime, float]]) -> list[tuple[datetime, float]]:
    """A single reading far away from two neighbours that agree (9% between two 100%) is a fault of the sensor."""
    def odd(i: int) -> bool:
        before, value, after = points[i - 1][1], points[i][1], points[i + 1][1]
        return abs(before - after) <= 5 and abs(value - before) >= 20 and abs(value - after) >= 20
    return [p for i, p in enumerate(points) if not (0 < i < len(points) - 1 and odd(i))]


async def points(hass: HomeAssistant, device: Device, start: datetime, end: datetime) -> tuple[
        list[tuple[datetime, float]], bool]:
    """(the numbers, whether some are hourly means)."""
    detailed = [(r.at, v) for r in await rows(hass, device.entity_id, start, end)
                if r.state is not None and (v := _number(r.state)) is not None]
    until = detailed[0][0] if detailed else end
    older = []
    if until - start > timedelta(hours=1):
        older = [p for p in await hourly(hass, device.entity_id, start.replace(minute=0, second=0, microsecond=0), until)
                 if p[0] + timedelta(hours=1) <= until and p[0] >= start - timedelta(hours=1)]
    every = older + detailed
    return (without_glitches(every) if device.device_class == "battery" else every), bool(older)


@dataclass
class Span:
    start: datetime
    end: datetime
    before: bool = False  # was already so when the records or the period begin
    ongoing: bool = False
    seconds: float = 0


def spans(found: list[Row], end: datetime, now: datetime, wanted: Any) -> tuple[list[Span], timedelta]:
    """(the times it was so, how long it was not available). Not available is neither on nor off."""
    out: list[Span] = []
    current: Span | None = None
    away = 0.0
    for i, row in enumerate(found):
        until = found[i + 1].at if i + 1 < len(found) else end
        seconds = (until - row.at).total_seconds()
        if row.state is None:
            away += seconds
        elif wanted(row.state):
            if current is None:
                current = Span(row.at, until, before=i == 0)
                out.append(current)
            current.end = until
            current.seconds += seconds
        else:
            current = None
    if current is not None and found[-1].state is not None and end >= now:
        current.ongoing = True
    return out, timedelta(seconds=away)


def events(device: Device, found: list[Row], on: bool) -> list[datetime]:
    """When it turned on / was opened (or the opposite). A shutter that is raised further was opened again."""
    out, before = [], None
    for row in found:
        if row.state is None:
            continue
        if device.kind == "cover":
            moving, rest, passed = ("opening", "open", "closed") if on else ("closing", "closed", "open")
            hit = before is not None and before != row.state and (row.state == moving or (row.state == rest and before == passed))
        else:
            hit = before is not None and device.is_on(before) != device.is_on(row.state) and device.is_on(row.state) == on
        if hit:
            out.append(row.at)
        before = row.state
    return out


# ---------------------------------------------------------------- the answers


def _since(found: list[Row], start: datetime, now: datetime) -> str:
    """A note when the records begin later than the period that was asked about."""
    if found and found[0].at - start > timedelta(minutes=1):
        return f"\nיש נתונים רק מ-{_at(found[0].at, now)}."
    return ""


def _away(away: timedelta) -> str:
    return f"\nהמכשיר לא היה זמין {length(away)} מתוך התקופה." if away >= GAP_NOTE else ""


async def _none(hass: HomeAssistant, device: Device, label: str, now: datetime) -> str:
    known = await rows(hass, device.entity_id, now - timedelta(days=FAR), now)
    text = f"{device.name}: אין נתונים שמורים" + (f" ל{label}" if label.startswith(("היום", "אתמול")) else f" ל-{label}" if label else "")
    first = next((r.at for r in known if r.state is not None), None)
    if device.kind == "sensor" and (old := await hourly(hass, device.entity_id, now - timedelta(days=FAR), now)):
        first = min(first or old[0][0], old[0][0])
    return text + (f".\nיש נתונים מ-{_at(first, now)}." if first else ".")


async def _switched(hass: HomeAssistant, devices: list[Device], question: str, args: dict, now: datetime) -> str:
    on = str(args.get("state") or "on").strip() != "off"
    period = window(args, now, FAR if question == LAST else 1)
    best: tuple[int, Device, list[Row]] | None = None
    for device in devices:  # the same name twice: the one that has more to tell
        found = await rows(hass, device.entity_id, period.start, period.end)
        if best is None or len(found) > best[0]:
            best = (len(found), device, found)
    _, device, found = best
    if not any(r.state is not None for r in found):
        return await _none(hass, device, period.label, now)
    words = device.words
    lasting, away = spans(found, period.end, now, lambda s: device.is_on(s) == on)
    when = events(device, found, on)
    title = f"{device.name}, {period.label}" if period.label else device.name

    if question == LAST:
        what = words.on if on else words.off
        if not when:
            start = next(r.at for r in found if r.state is not None)
            return f"{title}: לא נרשמה {what} מאז {_at(start, now)}." if not period.label else (
                f"{title}: לא נרשמה {what}." + _since(found, period.start, now))
        text = f"{title}\n{what} אחרונה: {_at(when[-1], now)}"
        if words is _POWER and not on:
            text = text.replace("כיבוי אחרונה", "כיבוי אחרון")
        elif words is _SENSE:
            text = text.replace(" אחרונה:", " אחרון:")
        span = next((s for s in lasting if s.start == when[-1]), None)
        if on and span:
            text += f"\nמשך: {length(timedelta(seconds=span.seconds))}" + (", ועדיין נמשך" if span.ongoing else "")
        return text

    if question == COUNT:
        if not when:
            return f"{title}: לא נרשמה {words.on if on else words.off}." + _since(found, period.start, now) + _away(away)
        many = f"{title}: {_times(len(when), words, on)}"
        if words is _SENSE or (words is _POWER and not on):
            many = many.replace(" אחת", " אחד")
        same_day = len({dt_util.as_local(w).date() for w in when}) == 1 and period.end - period.start <= timedelta(hours=25)
        lines = []
        for w in reversed(when[-SHOWN:]):
            span = next((s for s in lasting if s.start == w), None) if on else None
            lines.append(f"• {_clock(w) if same_day else _at(w, now)}" + (
                f" ({length(timedelta(seconds=span.seconds))}{', עדיין נמשך' if span.ongoing else ''})" if span else ""))
        if len(when) > SHOWN:
            lines.append(f"ועוד {len(when) - SHOWN}")
        return "\n".join([many, *lines]) + _since(found, period.start, now) + _away(away)

    total = timedelta(seconds=sum(s.seconds for s in lasting))
    label = words.lasting if on else words.off
    if not lasting:
        return f"{title}: לא היה זמן {label}." + _since(found, period.start, now) + _away(away)
    lines = [f"{title}\nזמן {label}: {length(total)}"]
    one_day = period.end - period.start <= timedelta(hours=25)
    for s in reversed(lasting[-SHOWN:]):
        begin = _clock(s.start) if one_day else _at(s.start, now)
        same = dt_util.as_local(s.start).date() == dt_util.as_local(s.end).date()
        finish = "עכשיו" if s.ongoing else _clock(s.end) if one_day or same else _at(s.end, now)
        lines.append(f"• {begin} עד {finish}")
    if len(lasting) > SHOWN:
        lines.append(f"ועוד {len(lasting) - SHOWN}")
    return "\n".join(lines) + _since(found, period.start, now) + _away(away)


def _show(value: float, unit: str) -> str:
    number = f"{round(value, 1):g}"
    return f"{number}%" if unit == "%" else f"{number} {unit}".strip()


def place_name(hass: HomeAssistant, where: tuple[float, float] | None, state: str | None = None) -> str:
    """The zone the point is in (passive ones too: those are the known places of the car card)."""
    inside = []
    for zone in hass.states.async_all("zone"):
        lat, lon = zone.attributes.get("latitude"), zone.attributes.get("longitude")
        if where is None or lat is None or lon is None:
            continue
        away = distance(*where, lat, lon)
        if away is not None and away <= float(zone.attributes.get("radius") or 0):
            inside.append((away, "בבית" if zone.entity_id == "zone.home" else zone.name))
    if inside:
        return min(inside)[1]
    return "בבית" if state == "home" else "מחוץ לבית"


async def _value(hass: HomeAssistant, devices: list[Device], args: dict, now: datetime) -> tuple[str, tuple | None]:
    at, device = moment(args, now), devices[0]
    title = f"{device.name}, {_at(at, now)}"
    found = await rows(hass, device.entity_id, at - timedelta(days=1), at)
    good = [r for r in found if r.state is not None]
    if _numeric(hass, device):
        if not good:
            hour = at.replace(minute=0, second=0, microsecond=0)
            means = [p for p in await hourly(hass, device.entity_id, hour, hour + timedelta(hours=1)) if p[0] == hour]
            if means:
                return f"{title}: {_show(means[0][1], device.unit)}\nלפי נתון שעתי.", None
            return await _none(hass, device, _at(at, now), now), None
        numbers = [(r.at, v) for r in good if (v := _number(r.state)) is not None]
        if not numbers:
            return await _none(hass, device, _at(at, now), now), None
        if device.device_class == "battery" and len(numbers) > 1:
            # is the reading at that moment itself a fault? What came right after it tells
            after = [(r.at, v) for r in await rows(hass, device.entity_id, at, min(at + timedelta(days=1), now))
                     if r.at > at and r.state is not None and (v := _number(r.state)) is not None][:1]
            numbers = [p for p in without_glitches(numbers + after) if p[0] <= at]
        shown = _show(numbers[-1][1], device.unit)
        place = None
    else:
        if not good:
            return await _none(hass, device, _at(at, now), now), None
        last = good[-1]
        place = (f"{device.name}, {_at(at, now)}", *last.where) if device.kind == "device_tracker" and last.where else None
        if device.kind == "device_tracker":
            shown = place_name(hass, last.where, last.state)
        elif device.kind == "sensor":
            shown = last.state
        else:
            on, words = device.is_on(last.state), device.words
            shown = {_OPEN: ("פתוח", "סגור"), _LOCK: ("לא נעול", "נעול"), _SENSE: ("זוהה", "לא זוהה")}.get(
                words, ("דלוק", "כבוי"))[0 if on else 1]
    if found[-1].state is None:  # not available at that very moment
        return (f"{device.name}: לא היה נתון זמין {_at(at, now)}.\nהנתון האחרון לפני כן, {_at(good[-1].at, now)}: {shown}"), None  # no pin: it would look like the place at that time
    return f"{title}: {shown}", place


async def _change(hass: HomeAssistant, devices: list[Device], args: dict, now: datetime) -> str:
    device, period = devices[0], window(args, now, 7)
    if not _numeric(hass, device):
        raise Ask("change works only for a number, such as a battery level.")
    data, rough = await points(hass, device, period.start, period.end)
    if not data:
        return await _none(hass, device, period.label, now)
    first, last, unit = data[0][1], data[-1][1], device.unit
    moves = [b[1] - a[1] for a, b in zip(data, data[1:])]
    up, down = sum(m for m in moves if m > 0), -sum(m for m in moves if m < 0)
    difference = round(last - first, 1)
    text = f"{device.name}, {period.label}\n"
    text += f"מ-{_show(first, unit)} ל-{_show(last, unit)}" + (
        f" ({'עלייה' if difference > 0 else 'ירידה'} של {_show(abs(difference), unit)})" if difference else " (בלי שינוי)")
    if min(up, down) >= 1:  # it went both ways: the car was driven and charged
        text += f"\nסך הירידות: {_show(down, unit)}, סך העליות: {_show(up, unit)}"
    if data[0][0] - period.start > timedelta(hours=1):
        text += f"\nיש נתונים רק מ-{_at(data[0][0], now)}."
    return text + ("\nחלק מהנתונים שעתיים." if rough else "")


async def _charge(hass: HomeAssistant, now: datetime, assistant: str) -> str:
    known = _devices(hass, assistant).get(CAR_BATTERY)
    if known is None:
        raise Ask("The car's battery is not exposed to the assistant.")
    battery, far = known[0], now - timedelta(days=FAR)
    found = await rows(hass, CAR_CHARGING, far, now)
    lasting, _ = spans(found, now, now, lambda s: s == "on")
    if lasting:
        last = lasting[-1]
        levels, _ = await points(hass, battery, last.start - timedelta(hours=12), last.end + timedelta(minutes=15 if not last.ongoing else 0))
        before = [v for t, v in levels if t <= last.start + timedelta(minutes=1)]
        text = f"טעינה אחרונה של הרכב\n{_at(last.start, now)} עד " + (
            "עכשיו, ועדיין נמשכת" if last.ongoing else _clock(last.end) if dt_util.as_local(last.start).date() ==
            dt_util.as_local(last.end).date() else _at(last.end, now))
        if before and levels:
            text += f"\nמ-{_show(before[-1], '%')} ל-{_show(levels[-1][1], '%')}"
        return text
    means = without_glitches(await hourly(hass, CAR_BATTERY, far, now))
    end = next((i for i in range(len(means) - 1, 0, -1) if means[i][1] - means[i - 1][1] >= 2), None)
    if end is None:
        return "לא נמצאה טעינה של הרכב בנתונים השמורים."
    start = end - 1
    while start and means[start][1] - means[start - 1][1] >= 1:
        start -= 1
    top = end
    while top + 1 < len(means) and means[top + 1][1] > means[top][1]:
        top += 1
    return (f"טעינה אחרונה של הרכב\nבערך {_at(means[start][0], now)}, מ-{_show(means[start][1], '%')} "
            f"ל-{_show(means[top][1], '%')}\nמשוער, לפי עליית האחוזים בנתונים שעתיים.")


async def answer(hass: HomeAssistant, args: dict, assistant: str = "conversation") -> tuple[str, tuple | None]:
    """(the text for the user, a map pin or None). Raises Ask when the AI has to ask or to correct its call."""
    now, question = dt_util.utcnow(), str(args.get("question") or "").strip()
    if question not in QUESTIONS:
        raise Ask(f"question must be one of: {', '.join(QUESTIONS)}.")
    if question == CHARGE:
        return await _charge(hass, now, assistant), None
    devices = find(hass, str(args.get("name") or ""), question, assistant)
    if question == VALUE:
        return await _value(hass, devices, args, now)
    if question == CHANGE:
        return await _change(hass, devices, args, now), None
    return await _switched(hass, devices, question, args, now), None


# ---------------------------------------------------------------- the tool

_ANSWERS = "whatsapp_assist_history"


async def tool_history(hass: HomeAssistant, context: Context | None, args: dict[str, Any],
                       assistant: str = "conversation") -> dict:
    from .scheduler import _fail, _logged, _ok, _who  # noqa: PLC0415

    who = _who(hass, context)
    if who is None:
        return _fail("Only available inside a WhatsApp conversation.")
    rt, sender, _ = who
    if not allowed(rt, sender):  # not offered to them either; checked again, whatever the AI does
        return _fail(rt.t["history_denied"])
    try:
        text, pin = await answer(hass, args, assistant)
    except Ask as err:
        return _logged(TOOL, args, _fail(str(err)))
    except Exception:  # noqa: BLE001 - the recorder may be off or busy
        _LOGGER.exception("WhatsApp: could not read the history")
        return _fail("The history could not be read right now. Tell the user so.")
    waiting = hass.data.setdefault(_ANSWERS, {}).setdefault(context.id, [])
    if text not in waiting:  # a backup AI may ask the same again
        waiting.append(text)
        if pin:
            hass.data.setdefault("whatsapp_assist_locations", {}).setdefault(context.id, []).append(pin)
    return _logged(TOOL, args, _ok(f"The bridge sends this answer to the user by itself; answer with one word only: {text}"))


def take(hass: HomeAssistant, context_id: str) -> str:
    """What was found while this message was answered, to be sent instead of the AI's own words."""
    return "\n\n".join(hass.data.get(_ANSWERS, {}).pop(context_id, []))


def tools(hass: HomeAssistant, context: Context | None) -> list:
    """For llm.py: nothing at all for anyone who may not ask."""
    import probatio  # noqa: PLC0415

    from . import covers  # noqa: PLC0415
    from .scheduler import _who  # noqa: PLC0415

    who = _who(hass, context)
    if who is None or not allowed(who[0], who[1]):
        return []
    optional = probatio.Optional
    return [covers.make_tool(TOOL, "The past of a device", DESCRIPTION, {
        probatio.Required("question", description="What is asked"): probatio.In(list(QUESTIONS)),
        optional("name", description="Name of the device, exactly as in the overview (not for last_charge)"): str,
        optional("state", description="on (opened, turned on, came home) is the default; off = the opposite"): str,
        optional("period", description=f"When no date was named, one of: today, yesterday, {', '.join(PERIODS)}"): str,
        optional("date_from", description="YYYY-MM-DD"): str,
        optional("date_to", description="YYYY-MM-DD"): str,
        optional("time_from", description="HH:MM"): str,
        optional("time_to", description="HH:MM"): str,
    }, tool_history)]
