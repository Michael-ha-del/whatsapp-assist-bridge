"""One timer per device: what the bot turns on for a while ends with the timer of the cards. 12/12/2026, 17:40:20."""

import pytest

from homeassistant.components.homeassistant.exposed_entities import async_expose_entity
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util

from custom_components.whatsapp_assist import device_timer, schedule
from test_propose import Agent, ai, asked, body  # noqa: F401 - fixtures
from test_reminder_book import tap, write
from test_scheduler import SENDER, forward, home, rt_of, sent, texts_of  # noqa: F401 - fixtures

AC, TIMER, WAY = "climate.ac_saloon_tadiran_3_5", "timer.ac_timer_saloon", "input_select.ac_timer_dir_saloon"
OFF_IN = {  # script.ac_off_in, as it is in Home Assistant (28/12/2026)
    "mode": "parallel", "sequence": [
        {"if": [{"condition": "template", "value_template": "{{ is_state(climate_entity, 'off') }}"}], "then": [
            {"action": "timer.cancel", "target": {"entity_id": "{{ timer_entity }}"}},
            {"action": "climate.turn_on", "target": {"entity_id": "{{ climate_entity }}"}},
            {"wait_template": "{{ states(climate_entity) not in ['off', 'unavailable', 'unknown'] }}",
             "timeout": "00:01:00", "continue_on_timeout": False}]},
        {"action": "input_select.select_option", "target": {"entity_id": "{{ direction_entity }}"}, "data": {"option": "off"}},
        {"action": "timer.start", "target": {"entity_id": "{{ timer_entity }}"},
         "data": {"duration": "{{ (minutes | int) * 60 }}"}}]}


@pytest.fixture
async def flat(ai, home):  # noqa: F811
    hass = home
    hass.agent, hass.calls, hass.boiler = ai, [], []
    assert await async_setup_component(hass, "timer", {"timer": {"ac_timer_saloon": {"restore": True}}})
    assert await async_setup_component(hass, "input_select", {"input_select": {"ac_timer_dir_saloon": {
        "options": ["none", "off", "on"]}}})
    hass.states.async_set(AC, "off", {"friendly_name": "סלון", "temperature": 25, "hvac_modes": ["off", "heat", "cool", "dry"],
                                      "min_temp": 16, "max_temp": 30, "supported_features": 409})
    hass.states.async_set("switch.boiler", "off", {"friendly_name": "דוד"})
    hass.states.async_set(device_timer.BOILER_RUNNING, "off")
    hass.states.async_set(device_timer.BOILER_LEFT, "0")
    for e in (AC, "switch.boiler"):
        async_expose_entity(hass, "conversation", e, True)

    async def climate(c):
        hass.calls.append((c.service, c.data.get("hvac_mode")))
        attrs = dict(hass.states.get(AC).attributes)
        if c.service == "set_temperature":
            attrs["temperature"] = c.data["temperature"]
        new = {"turn_on": "dry", "turn_off": "off"}.get(c.service) or c.data.get("hvac_mode") or hass.states.get(AC).state
        hass.states.async_set(AC, new, attrs)

    async def boiler(c):
        hass.boiler.append((c.service, c.data.get("minutes")))
        on = c.service != "turn_off"
        hass.states.async_set(device_timer.BOILER_LEFT, str(c.data.get("minutes", 61)) if on else "0")
        hass.states.async_set("switch.boiler", "on" if on else "off", {"friendly_name": "דוד"})
        hass.states.async_set(device_timer.BOILER_RUNNING, "on" if on else "off")

    for s in ("turn_on", "turn_off", "set_hvac_mode", "set_temperature"):
        hass.services.async_register("climate", s, climate)
    for s in ("turn_on", "turn_off"):
        hass.services.async_register("switch", s, boiler)
    # the automations of the house: the end of the timer turns the AC off, a change by hand cancels the timer
    assert await async_setup_component(hass, "script", {"script": {"ac_off_in": OFF_IN}})
    hass.services.async_register("script", "boiler_on_for", boiler)
    assert await async_setup_component(hass, "automation", {"automation": [
        {"alias": "end", "trigger": {"platform": "event", "event_type": "timer.finished"},
         "action": [{"action": "climate.turn_off", "target": {"entity_id": AC}}]},
        {"alias": "by hand", "mode": "parallel", "trigger": [
            {"platform": "state", "entity_id": AC, "to": "off"}, {"platform": "state", "entity_id": AC, "from": "off"}],
         "condition": [{"condition": "state", "entity_id": TIMER, "state": "active"}],
         "action": [{"action": "timer.cancel", "target": {"entity_id": TIMER}}]}]})
    await hass.async_block_till_done()
    yield hass
    await hass.services.async_call("timer", "cancel", {"entity_id": TIMER}, blocking=True)


async def ask(hass, sent, tool="ScheduleAction", **args):  # noqa: F811
    hass.agent.calls = [(tool, args)]
    await write(hass, "x")
    question = asked(sent)[-1]
    sent.clear()
    await tap(hass, question, 0)
    await hass.async_block_till_done()


def left(hass):
    end = dt_util.parse_datetime(hass.states.get(TIMER).attributes["finishes_at"])
    return round((end - dt_util.utcnow()).total_seconds() / 60)


def jobs(hass):
    return list(rt_of(hass).scheduler.jobs.values())


def offs(hass):
    return [c for c in hass.calls if c[0] == "turn_off"]


@pytest.mark.parametrize(("tool", "args", "state"), [
    ("ScheduleAction", {"action": "turn_on", "name": "סלון", "for_minutes": 40}, "dry"),
    ("ScheduleAC", {"name": "סלון", "mode": "heat", "temperature": 24, "for_minutes": 40}, "heat")])
async def test_for_a_while_shows_on_the_card_and_ends_once(flat, sent, freezer, tool, args, state):  # noqa: F811
    await ask(flat, sent, tool, **args)
    assert flat.states.get(AC).state == state and flat.states.get(TIMER).state == "active" and left(flat) == 40
    assert flat.states.get(WAY).state == "off"
    assert [j.native for j in jobs(flat)] == ["held"]
    sent.clear()
    await forward(flat, freezer, minutes=41)
    assert len(offs(flat)) == 1 and jobs(flat) == []
    assert len(texts_of(sent)) == 1 and texts_of(sent)[0].startswith("⏰ As scheduled, I turned off סלון")


async def test_moved_on_the_card(flat, sent, freezer):  # noqa: F811
    await ask(flat, sent, action="turn_on", name="סלון", for_minutes=40)
    await flat.services.async_call("timer", "start", {"entity_id": TIMER, "duration": 90 * 60}, blocking=True)
    await flat.async_block_till_done()
    assert round((jobs(flat)[0].due - dt_util.utcnow().timestamp()) / 60) == 90
    await forward(flat, freezer, minutes=60)
    assert flat.states.get(AC).state == "dry" and offs(flat) == []  # not after the 40 minutes of the bot
    await forward(flat, freezer, minutes=31)
    assert flat.states.get(AC).state == "off" and len(offs(flat)) == 1


async def test_by_hand_ends_it_without_a_word(flat, sent, freezer):  # noqa: F811
    await ask(flat, sent, action="turn_on", name="סלון", for_minutes=40)
    sent.clear()
    await flat.services.async_call("climate", "turn_off", {"entity_id": AC}, blocking=True)
    await flat.async_block_till_done()
    assert flat.states.get(TIMER).state == "idle" and jobs(flat) == []
    await flat.services.async_call("climate", "turn_on", {"entity_id": AC}, blocking=True)
    await forward(flat, freezer, minutes=60)
    assert flat.states.get(AC).state == "dry" and texts_of(sent) == []


async def test_cancel_and_move_in_the_chat(flat, sent, freezer):  # noqa: F811
    await ask(flat, sent, action="turn_on", name="סלון", for_minutes=40)
    await write(flat, "דחה תזמון 1 בחצי שעה")
    assert left(flat) == 70 and jobs(flat)[0].native == "held"
    await write(flat, "בטל תזמון 1")
    await flat.async_block_till_done()
    assert flat.states.get(TIMER).state == "idle" and jobs(flat) == [] and flat.states.get(AC).state == "dry"


async def test_off_in_twenty_minutes_and_off_at_a_time(flat, sent, freezer):  # noqa: F811
    await flat.services.async_call("climate", "turn_on", {"entity_id": AC}, blocking=True)
    await ask(flat, sent, action="turn_off", name="סלון", delay_minutes=20)
    assert left(flat) == 20 and jobs(flat)[0].native == "held"
    await ask(flat, sent, action="turn_off", name="סלון", at_time="23:00")  # stays with the bot
    assert flat.states.get(TIMER).state == "idle" and [j.native for j in jobs(flat)] == [""]
    assert flat.states.get(AC).state == "dry"


async def test_never_turns_on_to_turn_off_later(flat, sent, freezer):  # noqa: F811
    await ask(flat, sent, action="turn_off", name="סלון", delay_minutes=20)
    assert flat.states.get(AC).state == "off" and flat.calls == [] and jobs(flat)[0].native == ""


async def test_later_for_a_while(flat, sent, freezer):  # noqa: F811
    await ask(flat, sent, action="turn_on", name="סלון", delay_minutes=30, for_minutes=40)
    assert flat.states.get(TIMER).state == "idle" and len(jobs(flat)) == 2
    await forward(flat, freezer, minutes=30)
    assert left(flat) == 40 and [j.native for j in jobs(flat)] == ["held"]


async def test_without_the_script_the_bot_ends_it_as_before(flat, sent, freezer):  # noqa: F811
    flat.services.async_remove("script", "ac_off_in")
    await ask(flat, sent, action="turn_on", name="סלון", for_minutes=40)
    assert [j.native for j in jobs(flat)] == ["wanted"]
    await forward(flat, freezer, minutes=41)
    assert flat.states.get(AC).state == "off"


async def test_restart(flat, sent, freezer):  # noqa: F811
    await ask(flat, sent, action="turn_on", name="סלון", for_minutes=40)
    assert await flat.config_entries.async_reload(flat.entry.entry_id)
    await flat.async_block_till_done()
    assert [j.native for j in jobs(flat)] == ["held"]
    sent.clear()
    await forward(flat, freezer, minutes=41)
    await forward(flat, freezer, seconds=5)
    assert len(offs(flat)) == 1 and texts_of(sent) == ["⏰ As scheduled, I turned off סלון."] and jobs(flat) == []


async def test_the_timer_ended_while_the_bot_was_down(flat, sent, freezer):  # noqa: F811
    await ask(flat, sent, action="turn_on", name="סלון", for_minutes=40)
    assert await flat.config_entries.async_unload(flat.entry.entry_id)
    sent.clear()
    await forward(flat, freezer, minutes=41)
    assert flat.states.get(AC).state == "off" and texts_of(sent) == []
    assert await flat.config_entries.async_setup(flat.entry.entry_id)
    await forward(flat, freezer, seconds=5)
    assert len(offs(flat)) == 1 and jobs(flat) == [] and len(texts_of(sent)) == 1


async def test_boiler(flat, sent, freezer):  # noqa: F811
    await ask(flat, sent, action="turn_on", name="דוד", for_minutes=30)
    assert flat.boiler[-1] == ("boiler_on_for", 30) and jobs(flat)[0].native == "held"
    flat.states.async_set(device_timer.BOILER_LEFT, "50")  # longer on the card
    await flat.async_block_till_done()
    assert round((jobs(flat)[0].due - dt_util.utcnow().timestamp()) / 60) == 50
    sent.clear()
    await forward(flat, freezer, minutes=50)
    assert ("turn_off", None) not in flat.boiler  # its own timer does it
    flat.states.async_set(device_timer.BOILER_LEFT, "0")
    flat.states.async_set(device_timer.BOILER_RUNNING, "off")
    await flat.async_block_till_done()
    assert jobs(flat) == [] and texts_of(sent) == ["⏰ As scheduled, I turned off דוד."]


async def test_boiler_for_more_than_an_hour_stays_with_the_bot(flat, sent):  # noqa: F811
    await ask(flat, sent, action="turn_on", name="דוד", for_minutes=90)
    assert flat.boiler == [("turn_on", None)] and jobs(flat)[0].native == "wanted"


def test_an_older_saved_job_still_loads():
    job = schedule.Job("1", SENDER, "u", "turn_off", [AC], ["x"], 1.0, 1.0)
    old = job.as_dict()
    old.pop("native")
    assert schedule.Job.from_dict(old) == job
