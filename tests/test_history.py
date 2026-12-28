"""Questions about the past, on a real recorder. It is Monday 28/12/2026, 12:40:00 in Israel."""

from datetime import datetime, timedelta
from unittest.mock import patch

import pytest
from pytest_homeassistant_custom_component.components.recorder.common import async_wait_recording_done

from homeassistant.components.homeassistant.exposed_entities import async_expose_entity
from homeassistant.components.recorder.models import StatisticMeanType
from homeassistant.components.recorder.statistics import async_import_statistics
from homeassistant.core import Context
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from custom_components.whatsapp_assist import history
from custom_components.whatsapp_assist.const import CONF_LANGUAGE, CONF_SENDERS
from test_propose import ai  # noqa: F401 - fixture
from test_reminder_book import write
from test_scheduler import (  # noqa: F401 - fixtures
    OTHER, SENDER, assist_api, find_tool, home, rt_of, sent, texts_of, whatsapp_turn,
)

SAFE, BACK, AC, SHUTTER = "binary_sensor.safe", "binary_sensor.back", "climate.saloon", "cover.window"
SAFE_BATTERY, CAR, TRACKER, CHARGING = ("sensor.safe_battery", history.CAR_BATTERY, "device_tracker.byd_atto_3_location",
                                        history.CAR_CHARGING)
OPENING = {"device_class": "opening"}
BATTERY = {"device_class": "battery", "unit_of_measurement": "%"}
HOME, MALL = (32.47, 34.97), (32.44, 34.92)


def at(text: str) -> datetime:
    day, hour = text.split()
    d, m = day.split("/")
    parts = [int(x) for x in hour.split(":")]
    return datetime(2026, int(m), int(d), *parts, tzinfo=dt_util.get_default_time_zone())


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(recorder_mock, enable_custom_integrations):
    """The recorder has to be set up before everything else."""
    yield


@pytest.fixture
async def past(recorder_mock, home, freezer):  # noqa: F811
    """Records like those of the real home, also with its gaps."""
    hass = home
    freezer.move_to(at("18/12 10:00"))
    hass.states.async_set("zone.home", "0", {"latitude": HOME[0], "longitude": HOME[1], "radius": 100, "friendly_name": "Home"})
    hass.states.async_set("zone.mall", "0", {"latitude": MALL[0], "longitude": MALL[1], "radius": 200,
                                             "friendly_name": "מול החוף", "passive": True})
    log = [
        ("18/12 10:00", SAFE, "off"), ("18/12 10:00", BACK, "off"), ("18/12 10:00", AC, "off"), ("18/12 10:00", SHUTTER, "closed"),
        ("18/12 10:00", SAFE_BATTERY, "100"), ("18/12 10:00", CAR, "60"), ("18/12 10:00", CHARGING, "off"),
        ("18/12 10:00", TRACKER, "home"),
        ("23/12 19:46:56", SAFE, "on"), ("23/12 19:47:46", SAFE, "off"),
        ("23/12 22:50:01", SAFE, "unavailable"), ("23/12 22:50:04", SAFE, "off"),
        ("25/12 22:10", CHARGING, "on"), ("25/12 23:10", CAR, "70"), ("26/12 02:39", CAR, "85"), ("26/12 02:40", CHARGING, "off"),
        ("26/12 08:00", SAFE_BATTERY, "9"), ("26/12 08:20", SAFE_BATTERY, "99"),
        ("27/12 08:12", BACK, "on"), ("27/12 08:13", BACK, "off"),
        ("27/12 09:00", TRACKER, "not_home"),
        ("27/12 13:40", BACK, "on"), ("27/12 13:45", BACK, "off"),
        ("27/12 16:00", CAR, "80"), ("27/12 16:20", TRACKER, "home"),
        ("27/12 16:25", CAR, "unavailable"),
        ("27/12 18:10", AC, "cool"), ("27/12 19:00", AC, "unavailable"), ("27/12 19:10", AC, "cool"), ("27/12 20:00", AC, "heat"),
        ("27/12 21:30", AC, "off"),
        ("27/12 23:30", AC, "heat"), ("28/12 00:30", AC, "off"),
        ("28/12 07:00", SHUTTER, "opening"), ("28/12 07:01", SHUTTER, "open"),
        ("28/12 08:34", CAR, "77"),
        ("28/12 09:00", SHUTTER, "opening"), ("28/12 09:01", SHUTTER, "open"),
        ("28/12 10:00:47", SAFE, "on"), ("28/12 10:05:45", SAFE, "off"),
        ("28/12 12:10", AC, "cool"),
    ]
    attributes = {
        SAFE: {**OPENING, "friendly_name": "כספת"}, BACK: {**OPENING, "friendly_name": "דלת אחורית"},
        AC: {"friendly_name": "סלון"}, SHUTTER: {"friendly_name": "וטרינה סלון"},
        SAFE_BATTERY: {**BATTERY, "friendly_name": "כספת סוללה"}, CAR: {**BATTERY, "friendly_name": "סוללת הרכב"},
        CHARGING: {"device_class": "battery_charging", "friendly_name": "Charging"},
    }
    for when, entity_id, state in log:
        freezer.move_to(at(when))
        extra = attributes.get(entity_id)
        if entity_id == TRACKER:
            where = HOME if state == "home" else MALL
            extra = {"friendly_name": "הרכב", "latitude": where[0], "longitude": where[1]}
        hass.states.async_set(entity_id, state, extra)
    for entity_id in attributes | {TRACKER: 0}:
        async_expose_entity(hass, "conversation", entity_id, entity_id != CHARGING)
    freezer.move_to(at("28/12 12:40"))
    await async_wait_recording_done(hass)
    hass.config_entries.async_update_entry(hass.entry, data={
        **hass.entry.data, CONF_LANGUAGE: "he", CONF_SENDERS: f"{SENDER}=person.alex"})
    await hass.async_block_till_done()
    with patch.object(history, "PEOPLE", ("person.alex",)):
        yield hass


async def ask(hass, name="", question="last", **args) -> str:
    return (await history.answer(hass, {"name": name, "question": question, **args}))[0]


async def refused(hass, *args, **kwargs) -> str:
    with pytest.raises(history.Ask) as err:
        await ask(hass, *args, **kwargs)
    return str(err.value)


async def test_last(past):
    assert await ask(past, "כספת") == "כספת\nפתיחה אחרונה: היום (28/12) ב-10:00\nמשך: 5 דקות"
    assert await ask(past, "כספת", state="off") == "כספת\nסגירה אחרונה: היום (28/12) ב-10:05"
    assert await ask(past, "סלון") == "סלון\nהדלקה אחרונה: היום (28/12) ב-12:10\nמשך: 30 דקות, ועדיין נמשך"
    assert await ask(past, "מזגן סלון", state="off") == "סלון\nכיבוי אחרון: היום (28/12) ב-00:30"
    assert await ask(past, "הרכב") == "הרכב\nחזרה הביתה אחרונה: אתמול (27/12) ב-16:20\nמשך: 20 שעות ו-20 דקות, ועדיין נמשך"
    assert "פתיחה אחרונה: היום (28/12) ב-09:00" in await ask(past, "וטרינה סלון")  # raised further
    assert await ask(past, "כספת", date_from="2026-12-23") == "כספת, 23/12\nפתיחה אחרונה: 23/12 ב-19:46\nמשך: פחות מדקה"


async def test_count(past):
    assert await ask(past, "דלת אחורית", "count", period="yesterday") == (
        "דלת אחורית, אתמול (27/12): 2 פתיחות\n• 13:40 (5 דקות)\n• 08:12 (דקה)")
    assert await ask(past, "דלת אחורית", "count", period="today") == "דלת אחורית, היום (28/12): לא נרשמה פתיחה."
    assert await ask(past, "כספת", "count", period="last_7_days") == (
        "כספת, 7 הימים האחרונים: 2 פתיחות\n• היום (28/12) ב-10:00 (5 דקות)\n• 23/12 ב-19:46 (פחות מדקה)")
    assert (await ask(past, "כספת", "count", period="today")).startswith("כספת, היום (28/12): פתיחה אחת\n")


async def test_duration_leaves_out_the_time_without_data_and_the_other_day(past):
    assert await ask(past, "סלון", "duration", period="yesterday") == (
        "סלון, אתמול (27/12)\nזמן פעולה: 3 שעות ו-40 דקות\n• 23:30 עד 00:00\n• 18:10 עד 21:30\n"
        "המכשיר לא היה זמין 10 דקות מתוך התקופה.")
    today = await ask(past, "סלון", "duration", period="today")
    assert "זמן פעולה: שעה\n• 12:10 עד עכשיו\n• 00:00 עד 00:30" in today
    assert "זמן פעולה: 50 דקות" in await ask(past, "סלון", "duration", date_from="27/12", time_from="18:00", time_to="19:00")
    # over midnight
    assert "זמן פעולה: שעה\n" in await ask(past, "סלון", "duration", date_from="27/12", time_from="22:00", time_to="06:00")


async def test_value_at(past):
    async def value(name, **args):
        return await ask(past, name, "value_at", **args)
    assert await value("סוללת הרכב", period="yesterday", time_from="16:10") == "סוללת הרכב, אתמול (27/12) ב-16:10: 80%"
    gone = await value("סוללת הרכב", period="yesterday", time_from="18:00")
    assert gone == "סוללת הרכב: לא היה נתון זמין אתמול (27/12) ב-18:00.\nהנתון האחרון לפני כן, אתמול (27/12) ב-16:00: 80%"
    assert await value("כספת", period="today", time_from="10:02") == "כספת, היום (28/12) ב-10:02: פתוח"
    assert (await value("סלון", period="yesterday", time_from="20:30")).endswith(": דלוק")
    assert "9%" not in (await value("כספת סוללה", date_from="2026-12-26", time_from="08:10")).split(": ")[1]  # a fault
    text, pin = await history.answer(past, {"name": "הרכב", "question": "value_at", "period": "yesterday", "time_from": "12:00"})
    assert text == "הרכב, אתמול (27/12) ב-12:00: מול החוף" and pin[1:] == MALL
    assert (await value("הרכב", period="yesterday", time_from="17:00")).endswith(": בבית")
    assert "not come yet" in await refused(past, "כספת", "value_at", period="today", time_from="20:00")
    assert "time_from" in await refused(past, "כספת", "value_at", period="today")


async def test_change(past):
    text = await ask(past, "סוללת הרכב", "change", date_from="2026-12-25", date_to="2026-12-28")
    assert text == "סוללת הרכב, 25/12 עד היום (28/12)\nמ-60% ל-77% (עלייה של 17%)\nסך הירידות: 8%, סך העליות: 25%"
    assert "מ-100% ל-99% (ירידה של 1%)" in await ask(past, "כספת", "change", period="last_7_days")  # without the 9%


async def test_last_charge(past):
    assert await ask(past, question="last_charge") == "טעינה אחרונה של הרכב\n25/12 ב-22:10 עד 26/12 ב-02:40\nמ-60% ל-85%"


async def test_before_the_records(past):
    text = await ask(past, "דלת אחורית", "count", date_from="2026-12-01")
    assert text == "דלת אחורית: אין נתונים שמורים ל-1/12.\nיש נתונים מ-18/12 ב-10:00."
    assert "יש נתונים רק מ-18/12 ב-10:00." in await ask(past, "דלת אחורית", "count", period="last_30_days")


async def test_long_term(past):
    start = at("1/12 00:00")
    levels = [80] * 10 + [79, 78, 84, 90, 95] + [95] * 20
    async_import_statistics(past, {
        "mean_type": StatisticMeanType.ARITHMETIC, "has_sum": False, "name": None, "source": "recorder",
        "statistic_id": CAR, "unit_of_measurement": "%", "unit_class": "unitless"}, [
        {"start": start + timedelta(hours=n), "mean": v, "min": v, "max": v} for n, v in enumerate(levels)])
    await async_wait_recording_done(past)
    assert await ask(past, "סוללת הרכב", "value_at", date_from="1/12", time_from="11:20") == (
        "סוללת הרכב, 1/12 ב-11:20: 78%\nלפי נתון שעתי.")
    text = await ask(past, "סוללת הרכב", "change", date_from="2026-12-01")
    assert "מ-80% ל-95% (עלייה של 15%)" in text and "שעתיים" in text
    assert "יש נתונים מ-1/12 ב-00:00" in await ask(past, "סוללת הרכב", "value_at", date_from="5/12", time_from="11:20")
    with patch.object(history, "CAR_CHARGING", "binary_sensor.none"):
        text = await ask(past, question="last_charge")
    assert "בערך 1/12 ב-11:00, מ-78% ל-95%" in text and "משוער" in text


async def test_an_integration_that_is_switched_off(past):
    """No state at all, but the registry and the records are there. Nothing is turned on for the answer."""
    registry = er.async_get(past)
    past.states.async_remove(CAR)
    entry = registry.async_get_or_create("sensor", "byd_vehicle", "x", suggested_object_id="byd_atto_3_battery_level",
                                         original_name="Battery level", original_device_class="battery", unit_of_measurement="%")
    assert entry.entity_id == CAR
    registry.async_update_entity(CAR, aliases=["סוללת הרכב"])
    async_expose_entity(past, "conversation", CAR, True)
    await async_wait_recording_done(past)
    assert await ask(past, "סוללת הרכב", "value_at", period="yesterday", time_from="16:10") == (
        "סוללת הרכב, אתמול (27/12) ב-16:10: 80%")


async def test_what_is_not_clear_is_asked(past):
    async_expose_entity(past, "conversation", BACK, False)
    assert "No single device" in await refused(past, "דלת אחורית")  # not exposed
    assert "No single device" in await refused(past, "אופנוע")
    assert "ask" in (await refused(past, "")).lower()
    assert "question must be" in await refused(past, "כספת", "who")
    assert "period must be" in await refused(past, "כספת", "count", period="this year")
    assert "no such date" in await refused(past, "כספת", "count", date_from="2026-02-30")
    assert "not a time" in await refused(past, "כספת", "value_at", time_from="evening")


async def test_only_for_those_two(past, ai, sent):  # noqa: F811
    assert find_tool(await assist_api(past, whatsapp_turn(past)), "GetHistory") is not None
    assert find_tool(await assist_api(past, Context(user_id=past.user_id)), "GetHistory") is None  # another chat
    with patch.object(history, "PEOPLE", ("person.michael", "person.koral")):
        ctx = whatsapp_turn(past)
        assert find_tool(await assist_api(past, ctx), "GetHistory") is None
        res = await history.tool_history(past, ctx, {"name": "כספת", "question": "last"})  # even if it is called anyway
        assert res == {"success": False, "error": "המידע הזה זמין רק למיכאל ולקורל."}
        assert history.take(past, ctx.id) == ""
        assert "אסור" in history.prompt(rt_of(past), SENDER, rt_of(past).t)
    assert not history.allowed(rt_of(past), OTHER)
    assert "היום יום שני, 2026-12-28" in history.prompt(rt_of(past), SENDER, rt_of(past).t)


async def test_the_real_list_is_the_two_of_them():
    assert history.PEOPLE == ("person.michael", "person.koral")


async def test_the_bridge_sends_the_answer_itself(past, ai, sent):  # noqa: F811
    ai.calls = [("GetHistory", {"question": "last", "name": "כספת", "period": "", "date_from": "", "time_from": ""}),
                ("GetHistory", {"question": "value_at", "name": "הרכב", "period": "yesterday", "time_from": "12:00"})]
    await write(past, "מתי נפתחה הכספת ואיפה היה הרכב אתמול ב-12?")
    words = texts_of(sent)
    assert words == ["כספת\nפתיחה אחרונה: היום (28/12) ב-10:00\nמשך: 5 דקות\n\nהרכב, אתמול (27/12) ב-12:00: מול החוף"]
    assert [p["type"] for p in sent if p.get("type") in ("location", "interactive")] == ["location"]


async def test_also_when_the_ai_dies_after_it(past, ai, sent):  # noqa: F811
    ai.calls, ai.dies = [("GetHistory", {"question": "last", "name": "כספת"})], True
    await write(past, "מתי נפתחה הכספת?")
    assert texts_of(sent) == ["כספת\nפתיחה אחרונה: היום (28/12) ב-10:00\nמשך: 5 דקות"]


async def test_without_an_answer_the_ai_speaks(past, ai, sent):  # noqa: F811
    ai.calls = [("GetHistory", {"question": "last", "name": "אופנוע"})]
    await write(past, "מתי נדלק האופנוע?")
    assert texts_of(sent) == ["the AI's own words"]


async def test_the_schema_can_be_sent_to_an_ai(past):
    import probatio
    tool = find_tool(await assist_api(past, whatsapp_turn(past)), "GetHistory")
    spec = probatio.to_openapi(tool.parameters)
    assert spec["required"] == ["question"] and spec["properties"]["question"]["enum"] == list(history.QUESTIONS)
    assert "" not in str([p.get("enum") for p in spec["properties"].values()]).split("'")
