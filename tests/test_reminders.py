"""Reminders: which messages are reminders, and when they are due."""

from datetime import datetime, time
from zoneinfo import ZoneInfo

import pytest

from custom_components.whatsapp_assist import reminders as r

TZ = ZoneInfo("Asia/Jerusalem")
NOW = datetime(2026, 12, 19, 21, 0, 30, tzinfo=TZ)  # a Saturday


def at(*args):
    return datetime(*args, tzinfo=TZ)


@pytest.mark.parametrize(("msg", "due", "text"), [
    ("2202 כדור", at(2026, 12, 19, 22, 2), "כדור"),
    ("2002 כדור", at(2026, 12, 20, 20, 2), "כדור"),  # already passed today
    ("2100 כדור", at(2026, 12, 20, 21, 0), "כדור"),  # the running minute counts as passed
    ("800 כדור", at(2026, 12, 20, 8, 0), "כדור"),
    ("מחר 21 בדיקה fb ha", at(2026, 12, 20, 21, 0), "בדיקה fb ha"),
    ("22 לאכול", at(2026, 12, 19, 22, 0), "לאכול"),
    ("08 כדור", at(2026, 12, 20, 8, 0), "כדור"),
    ("00 כדור", at(2026, 12, 20, 0, 0), "כדור"),
    ("1/2 09 טסט", at(2027, 2, 1, 9, 0), "טסט"),
    ("0800 כדור", at(2026, 12, 20, 8, 0), "כדור"),
    ("000 כדור", at(2026, 12, 20, 0, 0), "כדור"),
    ("מחר 800 רופא", at(2026, 12, 20, 8, 0), "רופא"),
    ("מחר 2300 רופא", at(2026, 12, 20, 23, 0), "רופא"),
    ("1/2 900 טסט", at(2027, 2, 1, 9, 0), "טסט"),
    ("01/02 0900 טסט", at(2027, 2, 1, 9, 0), "טסט"),
    ("25/12 900 טסט לרכב", at(2026, 12, 25, 9, 0), "טסט לרכב"),
    ("19/12 2200 א", at(2026, 12, 19, 22, 0), "א"),
    ("18/12 800 א", at(2027, 12, 18, 8, 0), "א"),
    ("29/2 900 א", at(2028, 2, 29, 9, 0), "א"),
    ("1800 לקנות 3 חלב כל יום", at(2026, 12, 20, 18, 0), "לקנות 3 חלב כל יום"),  # never repeats because of the text
    ("1800 שורה\nשנייה", at(2026, 12, 20, 18, 0), "שורה\nשנייה"),
    ("\u200f 1800   לאכול \u200f", at(2026, 12, 20, 18, 0), "לאכול"),
])
def test_once(msg, due, text):
    assert r.parse(msg, NOW) == r.Once(due, text)


@pytest.mark.parametrize(("msg", "days", "clock", "text"), [
    ("כל יום 2002 כדור", (0, 1, 2, 3, 4, 5, 6), time(20, 2), "כדור"),
    ("כל א ג ה 800 ויטמין", (0, 2, 4), time(8, 0), "ויטמין"),
    ("כל ה א א 800 ויטמין", (0, 4), time(8, 0), "ויטמין"),
    ("כל א ג 21 כדור", (0, 2), time(21, 0), "כדור"),
    ("כל יום 07 כדור", (0, 1, 2, 3, 4, 5, 6), time(7, 0), "כדור"),
    ("כל ש 2100 הבדלה", (6,), time(21, 0), "הבדלה"),
])
def test_repeat(msg, days, clock, text):
    assert r.parse(msg, NOW) == r.Repeat(days, clock, text)


@pytest.mark.parametrize(("msg", "reason"), [
    ("2572 כדור", r.BAD_TIME), ("2400 כדור", r.BAD_TIME), ("960 כדור", r.BAD_TIME), ("כל יום 2572 כדור", r.BAD_TIME),
    ("31/2 900 טסט", r.BAD_DATE), ("1/13 900 טסט", r.BAD_DATE), ("0/1 900 טסט", r.BAD_DATE),
    ("כל א ח 800 ויטמין", r.BAD_DAYS),
    ("19/12 800 א", r.PAST), ("19/12 2100 א", r.PAST),
])
def test_mistakes(msg, reason):
    assert r.parse(msg, NOW) == r.Mistake(reason)


@pytest.mark.parametrize("msg", [
    "תדליק מזגן ב-18", "תדליק דוד ב-1830", "", "60", "1800", "25 מעלות בסלון", "8 כדור", "21", "מחר 24 א", "12345 א", "מה המצב", "כל התריסים למטה",
    "כל יום כדור", "מחר לאכול", "1/2 טסט", "מחק את התזכורת", "מחק", "תזכורות שלי", "20:02 כדור", "2002כדור", "כן",
])
def test_everything_else_goes_to_the_ai(msg):
    assert r.parse(msg, NOW) is None


def test_commands():
    assert r.parse("תזכורות", NOW) == r.ListAll()
    assert r.parse(" מחק 2 ", NOW) == r.Delete(2)


def test_next_due():
    daily = tuple(range(7))
    assert r.next_due(daily, time(20, 2), NOW) == at(2026, 12, 20, 20, 2)
    assert r.next_due(daily, time(22, 0), NOW) == at(2026, 12, 19, 22, 0)
    assert r.next_due((0, 2, 4), time(8, 0), NOW) == at(2026, 12, 20, 8, 0)
    assert r.next_due((0, 2, 4), time(8, 0), at(2026, 12, 20, 8, 0)) == at(2026, 12, 22, 8, 0)
    assert r.next_due((6,), time(8, 0), NOW) == at(2026, 12, 26, 8, 0)


def test_summer_time():
    before = at(2027, 3, 25, 12, 0)  # the clock jumps from 02:00 to 03:00 on 26/3/2027
    assert r.next_due(tuple(range(7)), time(20, 2), before).hour == 20
    assert r.next_due(tuple(range(7)), time(20, 2), at(2027, 3, 26, 12, 0)).hour == 20
    assert r.parse("26/3 230 א", before).due == at(2027, 3, 26, 3, 30)
