"""See, cancel and move what is scheduled, by number and without the AI. Fork only (docs/SCHEDULE_SPEC.md).

"מתוזמנים" = a numbered list; "בטל תזמון 2"; "שנה תזמון 2 ל-21:30"; "דחה תזמון 2 בחצי שעה" (or "הקדם").
Reminders have their own list and "מחק 2"; the word "תזמון" keeps the two apart.
"""
from __future__ import annotations

from dataclasses import dataclass
import re
import time
from typing import Any

from homeassistant.util import dt as dt_util

from . import covers, schedule
from .reminders import _MARKS

LIST, CANCEL, MOVE, SHIFT, BAD = "list", "cancel", "move", "shift", "bad"

_LIST = re.compile(r"(?:ה?מתוזמנים|ה?תזמונים|מה מתוזמן)")
_COMMAND = re.compile(r"(?P<verb>בטלי?|מחקי?|שני|שנה|הזיזי?|הזז|העבירי?|העבר|דחה|דחי|הקדימי?|הקדם)\s+(?:את\s+)?תזמון\s+"
                      r"(?P<n>\d{1,3})(?:\s+(?P<rest>.+))?")
_TIME = re.compile(r"ל\s*-?\s*(?:שעה\s+)?(?:(?P<h>\d{1,2}):(?P<m>\d{2})|(?P<digits>\d{1,4}))")
_LENGTH = re.compile(r"ב\s*-?\s*(?:עוד\s+)?(?:(?P<n>\d{1,4})\s*(?P<unit>דקות|דקה|דק'?|שעות|שעה)|(?P<word>.+))")
_WORDS = {"רבע שעה": 15, "חצי שעה": 30, "שעה": 60, "שעה וחצי": 90, "שעתיים": 120, "שעתיים וחצי": 150, "שלוש שעות": 180}


@dataclass(frozen=True)
class Command:
    kind: str
    number: int = 0
    at: str = ""  # "HH:MM"
    minutes: int = 0


def parse(message: str) -> Command | None:
    """None = not about managing schedules: it goes on to the AI."""
    msg = " ".join(_MARKS.sub("", message or "").replace("״", '"').replace("׳", "'").strip(" .!?").split())
    if _LIST.fullmatch(msg):
        return Command(LIST)
    m = _COMMAND.fullmatch(msg)
    if m is None:
        return None
    verb, number, rest = m["verb"], int(m["n"]), m["rest"] or ""
    if verb.startswith(("בטל", "מחק")):
        return Command(BAD if rest else CANCEL, number)
    if verb.startswith(("דח", "הקד")) and (length := _LENGTH.fullmatch(rest)):
        minutes = _WORDS.get(length["word"] or "", 0) or int(length["n"] or 0) * (
            60 if (length["unit"] or "").startswith("שע") else 1)
        if minutes:
            return Command(SHIFT, number, minutes=-minutes if verb.startswith("הקד") else minutes)
    if at := _TIME.fullmatch(rest):
        digits = at["digits"] or ""
        hour, minute = (at["h"], at["m"]) if at["h"] else (digits, "00") if len(digits) <= 2 else (digits[:-2], digits[-2:])
        return Command(MOVE, number, at=f"{hour}:{minute}")
    return Command(BAD, number)


def _lines(jobs: list[schedule.Job], t: dict[str, str]) -> list[str]:
    now = dt_util.now()
    return [t["sched_move_item"].format(
        what=schedule.what_text(j.action, j.names, t),
        time=schedule.when_text(dt_util.as_local(dt_util.utc_from_timestamp(j.due)), now, t)) for j in jobs]


async def async_answer(rt: Any, sender: str, command: Command) -> str:
    t, book = rt.t, rt.scheduler
    if command.kind == LIST:
        jobs = book.pending(sender)
        book.listed[sender] = [j.id for j in jobs]
        if not jobs:
            return t["sched_none"]
        lines = [f"{n}. {line}" for n, line in enumerate(_lines(jobs, t), 1)]
        return "\n".join([t["manage_list"], *lines, "", t["manage_help"]])
    # the numbers are those of the list they saw last, also when something was carried out since
    ids = book.listed.get(sender) or [j.id for j in book.pending(sender)]
    job = book.jobs.get(ids[command.number - 1]) if 0 < command.number <= len(ids) else None
    if job is None:
        return t["manage_no_number"].format(n=command.number)
    if command.kind == BAD:
        return f"{t['manage_bad']}\n\n{t['manage_help']}"
    if command.kind == CANCEL:
        jobs = book.with_partner(job)
        lines = _lines(jobs, t)
        await book.async_cancel(jobs)
        return "\n".join([t["manage_cancelled"], *lines])
    now = time.time()
    if command.kind == SHIFT:
        due = job.due + command.minutes * 60
    else:
        try:
            due = covers._when({"at_time": command.at}, dt_util.now()).timestamp()  # noqa: SLF001
        except schedule.ScheduleError:
            return t["manage_bad_time"]
    # an end may not come before its own start
    first = min((j.due for j in book.jobs.values() if job.group and j.group == job.group and j.due < job.due), default=now)
    if not max(now, first) < due <= max(now, first) + schedule.MAX_DELAY_MINUTES * 60:
        return t["manage_bad_time"]
    return "\n".join([t["manage_changed"], *_lines(await book.async_shift(job, due), t)])
