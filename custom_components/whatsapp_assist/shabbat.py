"""Shabbat, holiday and fast times on request, answered in code and never by the AI. Fork only.

The times are read from /config/shabbat_times (written by shabbat_times.py), and the answer is worded exactly like the
09:00 message of script.shabbat_times_whatsapp. A change of the wording has to be made in both places.
"""
from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import re

SHABBAT, HOLIDAY, FAST = "shabbat", "holiday", "fast"
OTHER = "אחר"  # the option of the city picker for a city that is stored for a week only
FOLDER = "shabbat_times"

_SUBJECT = {"שבת": SHABBAT, "השבת": SHABBAT, "חג": HOLIDAY, "החג": HOLIDAY, "צום": FAST, "הצום": FAST}
_GREETING = {"שבת שלום": SHABBAT, "חג שמח": HOLIDAY}
_ASK = set("מתי מה באיזו באיזה שעה שעת שעות השעות זמן זמני הזמן הזמנים "
           "כניסת כניסה הכניסה יציאת יציאה היציאה צאת נכנסת נכנס יוצאת יוצא "
           "מתחיל מתחילה תחילת נגמר נגמרת מסתיים מסתיימת סיום סוף".split())
_FILLER = set("של הקרוב הקרובה היום הערב".split())
_NAME = {SHABBAT: "שבת", HOLIDAY: "חג", FAST: "צום"}


def parse(message: str) -> str | None:
    """SHABBAT / HOLIDAY / FAST, or None: the message goes to the AI. Every word has to be a known one."""
    words = re.sub(r"[^\w\s]|_", " ", re.sub("[\u0591-\u05c7\u200e\u200f\u061c\u202a-\u202e\u2066-\u2069]", "",
                                             message or "")).split()
    if found := _GREETING.get(" ".join(words)):
        return found
    subjects, asked = set(), False
    for word in words:
        if word in _SUBJECT:
            subjects.add(_SUBJECT[word])
        elif word in _ASK or (word[0] == "ו" and word[1:] in _ASK):
            asked = True
        elif word not in _FILLER:
            return None
    return subjects.pop() if asked and len(subjects) == 1 else None


def load(config_dir: str) -> tuple[dict, dict]:
    """(the cities, the other city of each user). Reads files: run it in the executor."""
    def read(name: str) -> dict:
        try:
            data = json.loads((Path(config_dir) / FOLDER / name).read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}
    return read("data.json").get("cities") or {}, read("others.json")


def answer(subject: str, city: str, who: str, cities: dict, others: dict, now: datetime) -> str:
    """The current event, until 15 minutes after it ends, or else the next one."""
    if city == OTHER:
        mine = others.get(who) or {}
        items, label = mine.get("items"), f"{mine.get('name', '')} (שעון מקומי)"
    else:
        items, label = cities.get(city), city
    if not items:
        return "זמני השבת לא זמינים כרגע"
    coming = sorted((x for x in items if _time(x["until"]) > now), key=lambda x: _time(x["from"]))
    first = next((n for n, x in enumerate(coming) if _is(subject, x)), None)
    if first is None:
        return f"אין עדיין זמנים ל{_NAME[subject]} הקרוב{'ה' if subject == SHABBAT else ''}\n📍 {label}"
    parts = [coming[first]]
    if not _has_end(parts[0]):  # a holiday that runs into Shabbat: its end is in the item that starts on Friday
        parts += [x for x in coming[first + 1:] if x["kind"] == HOLIDAY and _has_end(x)][:1]
    return "\n\n".join(_text(x) for x in parts) + f"\n📍 {label}"


def _is(subject: str, item: dict) -> bool:
    title = item["title"].split(" | ")
    if subject == SHABBAT:
        return item["kind"] in (SHABBAT, HOLIDAY) and any(t.split()[0] == "שבת" for t in title)
    if subject == FAST and any(t.endswith("יום כיפור") for t in title):
        return True
    return item["kind"] == subject


def _has_end(item: dict) -> bool:
    return any(t["label"] in ("יציאה", "סיום") for t in item["times"])


def _text(item: dict) -> str:
    times = " | ".join(f"{t['label']} {t['at'][11:16]}" for t in item["times"])
    return f"{item['emoji']} *{item['title']}*\n{item['sub']}\n{times}"


def _time(value: str) -> datetime:
    return datetime.fromisoformat(value)
