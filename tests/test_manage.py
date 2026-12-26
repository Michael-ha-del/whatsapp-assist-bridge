"""Scripts, home ACs with settings, managing by number, and the "do it now" button. 12/12/2026, 17:40:20."""

import asyncio
from unittest.mock import patch

import pytest

from homeassistant.components.homeassistant.exposed_entities import async_expose_entity
from homeassistant.setup import async_setup_component

from custom_components.whatsapp_assist import home_ac, manage, schedule, scripts
from custom_components.whatsapp_assist.const import EVENT_PHONE_ACTION
from custom_components.whatsapp_assist.manage import Command, parse
from custom_components.whatsapp_assist.messages import TEXTS
from test_covers import restart
from test_reminder_book import tap, write
from test_reminder_fallback import net, phones  # noqa: F401 - fixtures
from test_scheduler import (  # noqa: F401 - fixtures
    BOILER, OTHER, SENDER, assist_api, call, find_tool, forward, home, rt_of, sent, texts_of, turn, whatsapp_turn,
)

AC = "climate.saloon"


@pytest.fixture
async def house(home):  # noqa: F811
    home.ran, home.stuck = [], False

    async def note(c):
        home.ran.append((c.data.get("n"), c.context.user_id))

    home.services.async_register("test", "note", note)
    assert await async_setup_component(home, "script", {"script": {
        "night": {"alias": "מצב לילה", "sequence": [{"action": "test.note", "data": {"n": "night"}}]},
        "broken": {"alias": "תקול", "sequence": [{"action": "test.missing"}]},
        "slow": {"alias": "איטי", "sequence": [{"delay": 100}, {"action": "test.note", "data": {"n": "slow"}}]},
        "boiler_for": {"alias": "דוד לזמן", "fields": {"minutes": {}}, "sequence": []},
        "secret": {"alias": "סודי", "sequence": []}}})
    for name in ("night", "broken", "slow", "boiler_for", "secret"):
        async_expose_entity(home, "conversation", f"script.{name}", name != "secret")

    def put(state="off", temp=20):
        home.states.async_set(AC, state, {"friendly_name": "סלון", "hvac_modes": ["cool", "heat", "off"], "min_temp": 16,
                                          "max_temp": 30, "temperature": temp, "supported_features": 385})
    put()
    async_expose_entity(home, "conversation", AC, True)

    async def climate(c):
        home.ran.append((c.service, c.data.get("hvac_mode") or c.data.get("temperature"), c.context.user_id))
        now = home.states.get(AC)
        if not home.stuck:
            put({"turn_on": "cool", "turn_off": "off"}.get(c.service) or c.data.get("hvac_mode") or now.state,
                c.data.get("temperature") or now.attributes["temperature"])

    for service in ("set_hvac_mode", "set_temperature", "turn_on", "turn_off"):
        home.services.async_register("climate", service, climate)
    with patch.object(home_ac, "CONFIRM_WAIT", 0):
        yield home


async def ask(hass, tool, **args):
    return await call(hass, whatsapp_turn(hass), tool, **args)


async def say(hass, sent, text):  # noqa: F811
    sent.clear()
    await write(hass, text)
    return texts_of(sent)[-1] if texts_of(sent) else None


# ---- scripts


async def test_night_mode_in_an_hour(house, sent, freezer):  # noqa: F811
    assert (await ask(house, "ScheduleScript", name="מצב לילה", at_time="18:40"))[1] == "Scheduled: running מצב לילה, 18:40."
    await forward(house, freezer, minutes=60)
    assert house.ran == [("night", house.user_id)] and texts_of(sent) == ["⏰ Done: running מצב לילה."]


async def test_script_that_fails(house, sent, freezer):  # noqa: F811
    await ask(house, "ScheduleScript", name="תקול", delay_minutes=1)
    await forward(house, freezer, seconds=61)
    assert "Failed" in texts_of(sent)[0]


async def test_slow_script_is_not_stopped_by_the_wait(house):
    release, over = asyncio.Event(), []

    async def slow(_call):
        await release.wait()
        over.append(True)

    house.services.async_register("script", "slow", slow)
    with patch.object(scripts, "RUN_WAIT", -1):
        assert await scripts.async_send(house, "script:run", ["script.slow"], ["איטי"], house.user_id) == [("איטי", "sent")]
    release.set()
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    assert over == [True]


@pytest.mark.parametrize("name", ["סודי", "דוד לזמן", "משהו"])
async def test_scripts_that_cannot_be_scheduled(house, name):
    assert not (await ask(house, "ScheduleScript", name=name, delay_minutes=5))[0] and rt_of(house).scheduler.jobs == {}


# ---- home AC


async def test_ac_with_settings_for_a_while(house, sent, freezer):  # noqa: F811
    ok, text, _ = await ask(house, "ScheduleAC", name="מזגן סלון", mode="heat", temperature=24, at_time="18:00", for_minutes=30)
    assert ok and text == "Scheduled: turning on סלון AC: heating 24°, 18:00.\nScheduled: turn off סלון AC at 18:30."
    await forward(house, freezer, minutes=20)
    assert [r[:2] for r in house.ran] == [("set_hvac_mode", "heat"), ("set_temperature", 24.0)]
    assert texts_of(sent) == ["⏰ Done: turning on סלון AC: heating 24°."]
    await forward(house, freezer, minutes=30)
    assert house.states.get(AC).state == "off"


async def test_ac_now_for_a_while_and_temperature_only(house, sent, freezer):  # noqa: F811
    assert (await ask(house, "ScheduleAC", name="סלון", temperature=22, for_minutes=10))[0]
    await house.async_block_till_done()
    assert [r[:2] for r in house.ran] == [("turn_on", None), ("set_temperature", 22.0)]
    assert [j.action for j in rt_of(house).scheduler.pending(SENDER)] == ["turn_off"]


@pytest.mark.parametrize("args", [{"mode": "dry"}, {"temperature": 35}, {"temperature": 22.3}, {}, {"name": "רכב", "mode": "heat"}])
async def test_ac_refused(house, args):
    assert not (await ask(house, "ScheduleAC", **{"name": "סלון", "delay_minutes": 5, **args}))[0]
    assert rt_of(house).scheduler.jobs == {}


async def test_ac_that_does_not_change(house, sent, freezer, net, phones):  # noqa: F811
    house.stuck = True
    await ask(house, "ScheduleAC", name="סלון", mode="heat", delay_minutes=5)
    await forward(house, freezer, minutes=5, seconds=1)
    assert "did not change" in texts_of(sent)[0] and len(phones["alex"]) == 1


# ---- managing


@pytest.mark.parametrize(("text", "want"), [
    ("מתוזמנים", Command("list")), ("מה מתוזמן?", Command("list")), ("בטל תזמון 2", Command("cancel", 2)),
    ("בטל את תזמון 12.", Command("cancel", 12)), ("שנה תזמון 2 ל-21:30", Command("move", 2, "21:30")),
    ("שנה תזמון 2 ל 930", Command("move", 2, "9:30")), ("העבר תזמון 1 לשעה 21", Command("move", 1, "21:00")),
    ("דחה תזמון 2 בחצי שעה", Command("shift", 2, minutes=30)), ("דחה תזמון 2 ב-20 דקות", Command("shift", 2, minutes=20)),
    ("דחה תזמון 2 בשעתיים", Command("shift", 2, minutes=120)), ("דחה תזמון 1 ב-3 שעות", Command("shift", 1, minutes=180)),
    ("הקדם תזמון 2 ברבע שעה", Command("shift", 2, minutes=-15)), ("שנה תזמון 2 ל-40%", Command("bad", 2)),
    ("דחה תזמון 2", Command("bad", 2)),
    ("מחק 2", None), ("בטל את התזמון של הדוד", None), ("בעוד שעה סגור תריס סלון", None), ("תזכורות", None), ("", None)])
def test_parse(text, want):
    assert parse(text) == want


async def test_list_cancel_and_move(house, sent, freezer):  # noqa: F811
    await ask(house, "ScheduleScript", name="מצב לילה", at_time="19:00")
    await ask(house, "ScheduleAction", action="turn_on", name="Boiler", at_time="18:00", for_minutes=20)
    text = await say(house, sent, "מתוזמנים")
    assert "1. turning on Boiler, 18:00\n2. turning off Boiler, 18:20\n3. running מצב לילה, 19:00\n" in text
    # the end moves with the start, or the boiler would stay on
    assert await say(house, sent, "שנה תזמון 1 ל-20:00") == "Changed:\nturning on Boiler, 20:00\nturning off Boiler, 20:20"
    assert await say(house, sent, "דחה תזמון 3 בחצי שעה") == "Changed:\nrunning מצב לילה, 19:30"  # still the same number
    assert "not possible" in await say(house, sent, "הקדם תזמון 2 בשעה")  # an end before its start
    assert "not possible" in await say(house, sent, "שנה תזמון 3 ל-17:35")  # just passed: not silently tomorrow
    assert "not possible" in await say(house, sent, "שנה תזמון 3 ל-29:00")
    assert "only cancel" in await say(house, sent, "שנה תזמון 3 ל-40%")
    assert await say(house, sent, "בטל תזמון 1") == "Cancelled:\nturning on Boiler, 20:00\nturning off Boiler, 20:20"
    assert "no schedule number 1" in await say(house, sent, "בטל תזמון 1")
    assert "no schedule number 9" in await say(house, sent, "בטל תזמון 9")
    await forward(house, freezer, minutes=110)
    assert house.ran == [("night", house.user_id)]
    assert await say(house, sent, "מתוזמנים") == "Nothing is scheduled."


async def test_moved_jobs_survive_a_restart(house, sent, freezer):  # noqa: F811
    await ask(house, "ScheduleAction", action="turn_on", name="Boiler", at_time="18:00", for_minutes=20)
    await say(house, sent, "דחה תזמון 1 בשעה")
    await restart(house, freezer, minutes=1)
    assert (await say(house, sent, "בטל תזמון 1")).count("Boiler") == 2


async def test_only_their_own(house, sent):  # noqa: F811
    await ask(house, "ScheduleScript", name="מצב לילה", at_time="19:00")
    book = rt_of(house).scheduler
    assert await manage.async_answer(rt_of(house), OTHER, Command("list")) == "Nothing is scheduled."
    assert "no schedule" in await manage.async_answer(rt_of(house), OTHER, Command("cancel", 1)) and len(book.jobs) == 1


# ---- the button on a missed action


async def missed(hass, sent, freezer, **args):  # noqa: F811
    await ask(hass, "ScheduleAction", action="turn_on", name="Boiler", delay_minutes=5, **args)
    sent.clear()
    await restart(hass, freezer, minutes=30)
    await forward(hass, freezer, seconds=2)
    return [p for p in sent if p["type"] == "interactive"][0]


async def test_do_it_now(house, sent, freezer, net, phones):  # noqa: F811
    payload = await missed(house, sent, freezer, for_minutes=20)
    assert len(texts_of(sent)) == 1 and house.states.get(BOILER).state == "off"  # nothing about its end
    assert rt_of(house).scheduler.jobs == {}
    assert phones["alex"][0].data["data"]["actions"][0]["title"] == "Do it now"
    assert await rt_of(house).scheduler.async_do_missed(payload["interactive"]["action"]["buttons"][0]["reply"]["id"], OTHER) \
        == TEXTS["en"]["now_gone"]
    await tap(house, payload, 0)
    await house.async_block_till_done()
    assert house.states.get(BOILER).state == "on"
    await tap(house, payload, 0)
    assert texts_of(sent)[-1] == TEXTS["en"]["now_gone"]  # only once
    await forward(house, freezer, minutes=20, seconds=1)
    assert house.states.get(BOILER).state == "off"  # still for 20 minutes


async def test_do_it_now_from_the_phone_after_another_restart(house, sent, freezer, net, phones):  # noqa: F811
    await missed(house, sent, freezer)
    action = phones["alex"][0].data["data"]["actions"][0]["action"]
    await restart(house, freezer, minutes=5)
    house.bus.async_fire(EVENT_PHONE_ACTION, {"action": action})
    await house.async_block_till_done()
    assert house.states.get(BOILER).state == "on"


async def test_replacing_a_start_takes_its_end_along(house):
    await ask(house, "ScheduleAction", action="turn_on", name="Boiler", at_time="19:00", for_minutes=20)
    await ask(house, "ScheduleAction", action="turn_on", name="Boiler", at_time="20:00")
    assert [j.action for j in rt_of(house).scheduler.pending(SENDER)] == ["turn_on"]


def test_actions_and_texts():
    for t in TEXTS.values():
        for action in ("ac:heat:24", "ac::22.5", "ac:fan_only:", "script:run"):
            kind = schedule.kind_of(action)
            for outcome in ("done", "sent", "error"):
                assert "X" in schedule.outcome_text(action, [("X", outcome)], False, t), kind
        assert set(TEXTS["en"]) == set(t)
    for bad in ("ac::", "ac:x:20", "script:", "car:ac:5", "position:101"):
        assert schedule.kind_of(bad) is None


async def test_parameters_can_be_sent_to_an_ai(house):
    import probatio
    api = await assist_api(house, whatsapp_turn(house))
    for name in ("ScheduleAC", "ScheduleScript"):
        spec = probatio.to_openapi(find_tool(api, name).parameters, custom_serializer=api.custom_serializer)
        assert spec["required"] == ["name"]
