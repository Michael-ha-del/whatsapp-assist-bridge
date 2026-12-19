"""Reminders: the message format (no Home Assistant imports, so it can be tested on its own). Fork only.

The order is always (date or days) -> time -> text, for example "2002 כדור" or "1/2 900 טסט". The message is
read here in code and never by the AI. parse() answers one question: is this a reminder command, a reminder
with a mistake in it, or a message for the AI (None)? The full spec is docs/REMINDERS_SPEC.md.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone

DAY_LETTERS = "אבגדהוש"  # Sunday..Saturday
BAD_TIME, BAD_DATE, BAD_DAYS, PAST = "bad_time", "bad_date", "bad_days", "past"

# direction marks that a phone may add around numbers in Hebrew text; they are invisible
_MARKS = re.compile("[\u200e\u200f\u061c\u202a-\u202e\u2066-\u2069]")
# 2 digits are a whole hour (21 = 21:00); a number that is not an hour (25) is left to the AI
_TAIL = r"(?P<time>\d{3,4}|[01]\d|2[0-3])\s+(?P<text>\S.*)"
_ONCE = re.compile(rf"(?:(?P<tomorrow>מחר)\s+|(?P<day>\d{{1,2}})/(?P<month>\d{{1,2}})\s+)?{_TAIL}", re.DOTALL)
_REPEAT = re.compile(rf"כל\s+(?P<days>יום|[א-ת](?:\s+[א-ת])*)\s+{_TAIL}", re.DOTALL)
_DELETE = re.compile(r"מחק\s+(\d{1,4})")


@dataclass(frozen=True)
class Once:
    due: datetime
    text: str


@dataclass(frozen=True)
class Repeat:
    days: tuple[int, ...]  # 0 = Sunday .. 6 = Saturday
    at: time
    text: str


@dataclass(frozen=True)
class ListAll:
    pass


@dataclass(frozen=True)
class Delete:
    number: int


@dataclass(frozen=True)
class Mistake:
    reason: str  # BAD_TIME / BAD_DATE / BAD_DAYS / PAST


def parse(message: str, now: datetime) -> Once | Repeat | ListAll | Delete | Mistake | None:
    """None = not a reminder: the message goes to the AI. `now` is local time with a time zone."""
    msg = _MARKS.sub("", message or "").strip()
    if msg == "תזכורות":
        return ListAll()
    if m := _DELETE.fullmatch(msg):
        return Delete(int(m[1]))
    if m := _REPEAT.fullmatch(msg):
        letters = DAY_LETTERS if m["days"] == "יום" else m["days"].split()
        if any(c not in DAY_LETTERS for c in letters):
            return Mistake(BAD_DAYS)
        at = _clock(m["time"])
        return Repeat(tuple(sorted({DAY_LETTERS.index(c) for c in letters})), at, m["text"]) if at else Mistake(BAD_TIME)
    if m := _ONCE.fullmatch(msg):
        at = _clock(m["time"])
        if at is None:
            return Mistake(BAD_TIME)
        if m["day"]:
            day, month = int(m["day"]), int(m["month"])
            if (day, month) == (now.day, now.month) and not _after(_local(now.date(), at, now), now):
                return Mistake(PAST)  # today, but the time has passed: not silently a year from now
            due = _on_date(day, month, at, now)
            return Once(due, m["text"]) if due else Mistake(BAD_DATE)
        due = _local(now.date() + timedelta(days=1 if m["tomorrow"] else 0), at, now)
        if not _after(due, now):
            due = _local(now.date() + timedelta(days=1), at, now)
        return Once(due, m["text"])
    return None


def next_due(days: tuple[int, ...], at: time, after: datetime) -> datetime:
    """The first time a repeating reminder is due after `after`."""
    for n in range(8):
        day = after.date() + timedelta(days=n)
        if day.isoweekday() % 7 in days and _after(due := _local(day, at, after), after):
            return due
    raise ValueError("no days")


def last_due(days: tuple[int, ...], at: time, first: datetime, now: datetime) -> datetime:
    """The latest time up to `now` that a repeating reminder was due; `first` is one that has come already."""
    due = first
    while not _after(following := next_due(days, at, due), now):
        due = following
    return due


def _clock(digits: str) -> time | None:
    hour, minute = (int(digits), 0) if len(digits) == 2 else (int(digits[:-2]), int(digits[-2:]))
    return time(hour, minute) if hour <= 23 and minute <= 59 else None


def _on_date(day: int, month: int, at: time, now: datetime) -> datetime | None:
    """The next time this date comes (29/2 only exists in some years); None = there is no such date."""
    for year in range(now.year, now.year + 9):
        try:
            due = _local(date(year, month, day), at, now)
        except ValueError:
            continue
        if _after(due, now):
            return due
    return None


def _local(day: date, at: time, now: datetime) -> datetime:
    """Local clock time. A time that the change to summer time skips moves on to the next real one."""
    return datetime.combine(day, at, now.tzinfo).astimezone(timezone.utc).astimezone(now.tzinfo)


def _after(a: datetime, b: datetime) -> bool:
    return a.astimezone(timezone.utc) > b.astimezone(timezone.utc)
