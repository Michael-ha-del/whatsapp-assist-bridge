"""Scheduled shutters, and reports that survive power cuts. The clock starts at 12/12/2026, 17:40:20."""

from datetime import timedelta
import time
from unittest.mock import patch

from aiohttp import ClientConnectionError
import pytest

from homeassistant.components.homeassistant.exposed_entities import async_expose_entity

from custom_components.whatsapp_assist import covers, schedule
from custom_components.whatsapp_assist.messages import TEXTS
from test_reminder_fallback import messages, net, phones  # noqa: F401 - fixtures
from test_scheduler import (  # noqa: F401 - fixtures
    BOILER, DOMAIN, SENDER, assist_api, call, find_tool, forward, home, rt_of, sent, texts_of, turn, whatsapp_turn,
)

LIVING, SMALL, GATE, SECRET = "cover.living", "cover.small", "cover.gate", "cover.secret"


@pytest.fixture
def house(home):  # noqa: F811
    calls = []

    def put(entity_id, name, position, kind="shutter", state=None):
        home.states.async_set(entity_id, state or ("closed" if position == 0 else "open"), {
            "friendly_name": name, "device_class": kind, "current_position": position, "supported_features": 15})

    put(LIVING, "וטרינה סלון", 100)
    put(SMALL, "תריס סלון קטן", 10)
    put(GATE, "שער נהורה", 100, "garage")
    put(SECRET, "תריס סודי", 100)
    for e in (LIVING, SMALL, GATE, SECRET):
        async_expose_entity(home, "conversation", e, e != SECRET)
    stuck = set()

    async def move(service_call):
        calls.append((service_call.data["entity_id"], service_call.data["position"], service_call.context.user_id))
        if service_call.data["entity_id"] not in stuck:
            old = home.states.get(service_call.data["entity_id"])
            put(old.entity_id, old.name, service_call.data["position"])

    home.services.async_register("cover", "set_cover_position", move)
    home.calls, home.put, home.stuck = calls, put, stuck
    with patch.object(covers, "MOVE_WAIT", 0):
        yield home


async def schedule_it(hass, **args):
    return await call(hass, whatsapp_turn(hass), "ScheduleShutter", **args)


async def restart(hass, freezer, **down):
    assert await hass.config_entries.async_unload(hass.entry.entry_id)
    freezer.tick(timedelta(**down))
    assert await hass.config_entries.async_setup(hass.entry.entry_id)
    await hass.async_block_till_done()


async def test_close_in_an_hour_once(house, sent, freezer):  # noqa: F811
    ok, text, _ = await schedule_it(house, name="תריס וטרינה סלון", position=0, at_time="18:40")
    assert (ok, text) == (True, "Scheduled: closing וטרינה סלון, 18:40.")
    await forward(house, freezer, minutes=59)
    assert house.calls == []
    await forward(house, freezer, minutes=1)
    assert house.calls == [(LIVING, 0, house.user_id)]
    assert texts_of(sent) == ["⏰ Done as scheduled: closing וטרינה סלון."]
    await forward(house, freezer, days=1)
    assert len(house.calls) == 1 and rt_of(house).scheduler.running == {} and rt_of(house).scheduler.reports == {}


async def test_percentage_and_all(house, sent, freezer):  # noqa: F811
    assert (await schedule_it(house, name="וטרינה סלון", position="20", delay_minutes=30))[0]
    assert (await schedule_it(house, all_shutters=True, position=10, delay_minutes=60))[0]
    await forward(house, freezer, minutes=30, seconds=1)
    assert house.calls == [(LIVING, 20, house.user_id)]
    await forward(house, freezer, minutes=30)
    assert house.calls[1:] == [(LIVING, 10, house.user_id)]  # the small one was at 10 already; never the gate
    assert "moving וטרינה סלון to 10%" in texts_of(sent)[-1]


@pytest.mark.parametrize("args", [
    {"name": "שער נהורה"}, {"name": "תריס סודי"}, {"name": "תריס סלון"}, {}, {"name": "x", "all_shutters": True}])
async def test_not_scheduled(house, args):
    ok, error, _ = await schedule_it(house, position=0, delay_minutes=5, **args)
    assert not ok and rt_of(house).scheduler.jobs == {}
    if args.get("name") == "תריס סלון":
        assert "וטרינה סלון" in error and "תריס סלון קטן" in error


@pytest.mark.parametrize("args", [
    {"position": 101, "delay_minutes": 5}, {"position": 0}, {"position": 0, "delay_minutes": 5, "at_time": "18:00"},
    {"position": 0, "delay_minutes": 1441}, {"position": 0, "at_time": "17:35"},
    {"position": 0, "at_time": "18:00", "tomorrow": True}])
async def test_bad_times(house, args):
    assert not (await schedule_it(house, name="וטרינה סלון", **args))[0] and rt_of(house).scheduler.jobs == {}


async def test_tomorrow(house):
    assert (await schedule_it(house, name="וטרינה סלון", position=0, at_time="17:35", tomorrow=True))[0]
    ok, text, _ = await schedule_it(house, name="וטרינה סלון", position=100, at_time="07:00")
    assert ok and "tomorrow 07:00" in text and len(rt_of(house).scheduler.jobs) == 2


async def test_two_times_and_a_correction(house):
    for position, at in ((0, "18:00"), (0, "23:00"), (20, "18:00")):
        assert (await schedule_it(house, name="וטרינה סלון", position=position, at_time=at))[0]
    assert [j.action for j in rt_of(house).scheduler.pending(SENDER)] == ["position:20", "position:0"]


async def test_list_and_cancel(house):
    ctx = whatsapp_turn(house)
    await turn(house, BOILER, True)
    await call(house, ctx, "ScheduleShutter", name="וטרינה סלון", position=0, delay_minutes=60)
    await call(house, ctx, "ScheduleAction", action="turn_off", name="Boiler", delay_minutes=5)
    assert (await call(house, ctx, "GetScheduledActions"))[1] == \
        "Scheduled:\nTurn off Boiler at 17:45\nclosing וטרינה סלון, 18:40"
    assert "closing" in (await call(house, ctx, "CancelScheduledActions", name="תריס וטרינה סלון"))[1]
    assert [j.action for j in rt_of(house).scheduler.jobs.values()] == ["turn_off"]


@pytest.mark.parametrize("down", [{"minutes": 5, "seconds": 5}, {"hours": 5}])
async def test_power_cut_at_that_moment(house, sent, freezer, net, phones, down):  # noqa: F811
    await schedule_it(house, name="וטרינה סלון", position=0, delay_minutes=5)
    await restart(house, freezer, **down)
    await forward(house, freezer, seconds=2)
    want = "⚠️ Not done: closing וטרינה סלון, scheduled for 17:45. Home Assistant was not running at that time."
    assert house.calls == [] and texts_of(sent) == [want] and messages(phones["alex"]) == [want]
    assert phones["dana"] == []


async def test_power_cut_and_the_internet_is_back_later(house, sent, freezer, net, phones):  # noqa: F811
    await schedule_it(house, name="וטרינה סלון", position=0, delay_minutes=5)
    net.error = ClientConnectionError()
    await restart(house, freezer, minutes=6)
    await forward(house, freezer, seconds=2)
    await forward(house, freezer, seconds=61)
    assert sent == [] and phones["alex"] == [] and len(rt_of(house).scheduler.reports) == 1
    await restart(house, freezer, minutes=1)  # and another power cut
    net.error = None
    await forward(house, freezer, seconds=2)
    assert len(texts_of(sent)) == 1 and len(phones["alex"]) == 1 and rt_of(house).scheduler.reports == {}
    await forward(house, freezer, hours=1)
    assert len(texts_of(sent)) == 1


async def test_power_cut_while_it_moves(house, hass_storage, sent, freezer, net, phones):  # noqa: F811
    job = schedule.Job("j1", SENDER, house.user_id, "position:0", [LIVING], ["וטרינה סלון"], time.time(), 0)
    assert await house.config_entries.async_unload(house.entry.entry_id)
    key = f"{DOMAIN}.{house.entry.entry_id}.scheduled"
    hass_storage[key] = {"version": 1, "key": key, "data": {"jobs": [], "running": [job.as_dict()]}}
    assert await house.config_entries.async_setup(house.entry.entry_id)
    whatsapp_turn(house)
    await forward(house, freezer, seconds=2)
    assert len(texts_of(sent)) == 1 and "stopped in the middle of: closing וטרינה סלון" in texts_of(sent)[0]
    assert len(phones["alex"]) == 1 and house.calls == []


async def test_shutter_does_not_respond(house, sent, freezer, net, phones):  # noqa: F811
    house.stuck.add(LIVING)
    await schedule_it(house, name="וטרינה סלון", position=0, delay_minutes=5)
    await schedule_it(house, name="תריס סלון קטן", position=0, delay_minutes=6)
    await forward(house, freezer, minutes=5, seconds=1)
    house.put(SMALL, "תריס סלון קטן", None, state="unavailable")
    await forward(house, freezer, minutes=1)
    assert ["did not reach" in texts_of(sent)[0], "Could not" in texts_of(sent)[1]] == [True, True]
    assert len(phones["alex"]) == 2


async def test_outside_the_window_the_app_gets_the_report(house, sent, freezer, net, phones):  # noqa: F811
    await schedule_it(house, name="וטרינה סלון", position=0, delay_minutes=5)
    rt_of(house).last_inbound.clear()
    await forward(house, freezer, minutes=5, seconds=1)
    assert sent == [] and messages(phones["alex"]) == ["⏰ Done as scheduled: closing וטרינה סלון."]


async def test_the_ai_gets_the_tool_and_its_parameters(house):
    import probatio

    api = await assist_api(house, whatsapp_turn(house))
    spec = probatio.to_openapi(find_tool(api, "ScheduleShutter").parameters, custom_serializer=api.custom_serializer)
    assert spec["required"] == ["position"] and spec["properties"]["position"]["type"] == "integer"
    assert spec["properties"]["at_time"]["type"] == "string" and spec["properties"]["all_shutters"]["type"] == "boolean"


def test_texts_exist_in_both_languages():
    for t in TEXTS.values():
        for position in (0, 20, 100):
            for kind in ("done", "already", "sent", "failed", "error"):
                assert "X" in schedule.outcome_text(f"position:{position}", [("X", kind)], False, t)
        assert "19:07" in t["prompt_shutter"].format(time="19:07")
