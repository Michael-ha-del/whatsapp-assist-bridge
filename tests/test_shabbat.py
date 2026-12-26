"""Shabbat, holiday and fast times on request."""

from datetime import datetime
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from zoneinfo import ZoneInfo

import pytest

from custom_components.whatsapp_assist import shabbat as s

TZ = ZoneInfo("Asia/Jerusalem")
HOME = "פרדס חנה - כרכור"


def item(kind, title, start, until, times, sub="sub", emoji="🕯️"):
    return {"kind": kind, "emoji": emoji, "title": title, "sub": sub, "from": start + "+02:00", "until": until + "+02:00",
            "times": [{"label": label, "at": at + "+02:00"} for label, at in times]}


VAYECHI = item("shabbat", "שבת פרשת ויחי", "2026-12-25T00:00", "2026-12-26T17:37",
               [("כניסה", "2026-12-25T16:11"), ("יציאה", "2026-12-26T17:22")], "שישי–שבת, 25–26 בדצמבר")
SHEMOT = item("shabbat", "שבת פרשת שמות", "2027-01-01T00:00", "2027-01-02T17:42",
              [("כניסה", "2027-01-01T16:15"), ("יציאה", "2027-01-02T17:27")])
PURIM = item("day", "פורים שמח!", "2027-03-23T00:00", "2027-03-24T00:00", [])
ESTHER = item("fast", "תענית אסתר", "2027-03-21T00:00", "2027-03-22T18:33",
              [("תחילה", "2027-03-22T04:25"), ("סיום", "2027-03-22T18:18")])
# a holiday on Thursday evening that runs into Shabbat
EVE = item("holiday", "ערב ראש השנה", "2027-09-29T00:00", "2027-09-30T00:00", [("כניסה", "2027-09-29T17:53")])
DAY1 = item("holiday", "ראש השנה", "2027-09-30T00:00", "2027-10-01T00:00", [("כניסה", "2027-09-29T17:53")])
DAY2 = item("holiday", "ראש השנה | שבת", "2027-10-01T00:00", "2027-10-02T19:14",
            [("כניסה", "2027-10-01T17:50"), ("יציאה", "2027-10-02T18:59")])
KIPPUR = item("holiday", "ערב יום כיפור", "2027-10-10T00:00", "2027-10-11T00:00",
              [("כניסה", "2027-10-10T17:43"), ("יציאה", "2027-10-11T18:49")])
CITIES = {HOME: [VAYECHI, SHEMOT, ESTHER, PURIM, EVE, DAY1, DAY2, KIPPUR]}


def ask(subject, *when, city=HOME, others=None):
    return s.answer(subject, city, "michael", CITIES, others or {}, datetime(*when, tzinfo=TZ))


@pytest.mark.parametrize(("msg", "subject"), [
    ("זמני השבת", s.SHABBAT), ("שבת שלום", s.SHABBAT), ("שבת שלום!! 🕯️", s.SHABBAT), ("מתי כניסת שבת", s.SHABBAT),
    ("מתי יציאת שבת?", s.SHABBAT), ("מתי נכנסת השבת", s.SHABBAT), ("מתי השבת יוצאת", s.SHABBAT),
    ("מתי צאת השבת.", s.SHABBAT), ("זמני כניסת ויציאת השבת", s.SHABBAT), ("\u200fזמני השבת הקרובה\u200f", s.SHABBAT),
    ("כניסת שבת", s.SHABBAT), ("זמני החג", s.HOLIDAY), ("זמני חג", s.HOLIDAY), ("חג שמח", s.HOLIDAY),
    ("מתי כניסת חג", s.HOLIDAY), ("מתי יציאת החג", s.HOLIDAY), ("מתי הצום", s.FAST), ("מתי נגמר הצום?", s.FAST),
    ("זמני הצום", s.FAST),
])
def test_asked(msg, subject):
    assert s.parse(msg) == subject


@pytest.mark.parametrize("msg", [
    "", "שבת", "השבת", "השבת מזגן סלון", "השבת את ההתראות", "תדליק דוד לפני כניסת שבת", "מתי יוצא הרכב", "מה השעה", "חג",
    "שלום", "שמח", "מתי שבת וחג", "מתי החג פסח", "זמני השבת בתל אביב", "כן", "🕯️", "מתי נגמר הטיימר", "תזכורת לשבת",
])
def test_everything_else_goes_to_the_ai(msg):
    assert s.parse(msg) is None


def test_exactly_the_friday_message():
    friday = "🕯️ *שבת פרשת ויחי*\nשישי–שבת, 25–26 בדצמבר\nכניסה 16:11 | יציאה 17:22\n📍 פרדס חנה - כרכור"
    assert ask(s.SHABBAT, 2026, 12, 25, 9, 0) == friday
    assert ask(s.SHABBAT, 2026, 12, 22, 9, 0) == friday  # the middle of the week
    assert ask(s.SHABBAT, 2026, 12, 26, 17, 36) == friday
    assert "שמות" in ask(s.SHABBAT, 2026, 12, 26, 17, 38)


def test_holiday_and_fast():
    now = (2027, 1, 5, 9, 0)
    text = ask(s.HOLIDAY, *now)  # not Purim, and with the end that is only in the Friday item
    assert text.index("*ערב ראש השנה*") < text.index("*ראש השנה | שבת*") and "יציאה 18:59" in text
    assert text.count("📍") == 1
    assert "*ראש השנה | שבת*" in ask(s.SHABBAT, *now)
    assert "תענית אסתר" in ask(s.FAST, *now) and "סיום 18:18" in ask(s.FAST, *now)
    assert "יום כיפור" in ask(s.FAST, 2027, 10, 5, 9, 0)
    assert ask(s.HOLIDAY, 2027, 10, 1, 9, 0).startswith("🕯️ *ראש השנה | שבת*")


def test_other_city_and_missing_data():
    others = {"michael": {"name": "לונדון", "items": [SHEMOT]}}
    assert ask(s.SHABBAT, 2026, 12, 29, 9, 0, city="אחר", others=others).endswith("📍 לונדון (שעון מקומי)")
    assert ask(s.HOLIDAY, 2026, 12, 29, 9, 0, city="אחר", others=others) == \
        "אין עדיין זמנים לחג הקרוב\n📍 לונדון (שעון מקומי)"
    assert ask(s.SHABBAT, 2026, 12, 29, 9, 0, city="אחר") == "זמני השבת לא זמינים כרגע"
    assert ask(s.SHABBAT, 2028, 12, 29, 9, 0).startswith("אין עדיין זמנים לשבת הקרובה")


def test_load(tmp_path):
    assert s.load(str(tmp_path)) == ({}, {})
    (tmp_path / "shabbat_times").mkdir()
    (tmp_path / "shabbat_times" / "data.json").write_text(json.dumps({"cities": CITIES}), encoding="utf-8")
    (tmp_path / "shabbat_times" / "others.json").write_text("broken", encoding="utf-8")
    assert s.load(str(tmp_path)) == (CITIES, {})


@pytest.mark.parametrize(("text", "who", "to_ai"), [
    ("זמני השבת", "michael", False), ("זמני השבת", "guest", True), ("מה המצב", "michael", True)])
async def test_message(hass, tmp_path, text, who, to_ai):
    """Through the real message handler: one plain text to the person who asked, and the AI is not called."""
    import time

    from custom_components import whatsapp_assist as wa

    hass.states.async_set("input_select.shabbat_city_michael", HOME)
    rt = wa.Runtime(entry=SimpleNamespace(options={}, data={}), senders={"972500000000": f"person.{who}"})
    post = AsyncMock(return_value={})
    with patch.object(wa, "graph_post", post), patch.object(wa, "_linked_user", AsyncMock(return_value="u1")), \
            patch.object(s, "load", return_value=(CITIES, {})), \
            patch.object(s, "answer", return_value="times") as answer, \
            patch.object(wa, "converse_with_fallback", AsyncMock(side_effect=RuntimeError("AI"))) as ai:
        call = wa.handle_message(hass, rt, {"id": "m1", "from": "972500000000", "type": "text",
                                            "timestamp": str(int(time.time())), "text": {"body": text}})
        if to_ai:
            with pytest.raises(RuntimeError, match="AI"):
                await call
            assert not answer.called
            return
        await call
    assert not ai.called and answer.call_args.args[:3] == (s.SHABBAT, HOME, "michael")
    sent = [c.args[2] for c in post.call_args_list if c.args[2].get("type") == "text"]
    assert [(m["to"], m["text"]["body"], "context" in m) for m in sent] == [("972500000000", "times", False)]
