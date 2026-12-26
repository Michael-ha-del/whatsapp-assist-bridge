"""The car's AC and seat heating. The clock starts at 12/12/2026, 17:40:20."""

import pytest

from homeassistant.components.homeassistant.exposed_entities import async_expose_entity
from homeassistant.exceptions import HomeAssistantError

from custom_components.whatsapp_assist import car
from custom_components.whatsapp_assist.messages import TEXTS
from test_covers import restart
from test_reminder_fallback import messages, net, phones  # noqa: F401 - fixtures
from test_scheduler import (  # noqa: F401 - fixtures
    assist_api, call, find_tool, forward, home, rt_of, sent, texts_of, whatsapp_turn,
)

DRIVER, PASSENGER = car.SEATS.values()


@pytest.fixture
def auto(home):  # noqa: F811
    home.calls, home.asleep = [], False
    home.states.async_set(car.CLIMATE, "off", {"friendly_name": "BYD Climate", "temperature": 22, "supported_features": 409})
    home.states.async_set("switch.byd_atto_3_a_c_on", "off", {"friendly_name": "Car switch"})
    home.states.async_set(car.TARGET, "17.0")
    for seat in (DRIVER, PASSENGER):
        home.states.async_set(seat, "off")
    for entity_id in car.OWN_TOOL:
        async_expose_entity(home, "conversation", entity_id, True)

    async def handle(c):
        if home.asleep:
            raise HomeAssistantError("the car didn't confirm")
        home.calls.append((c.service, *[v for k, v in c.data.items() if k != "entity_id"], c.data["entity_id"], c.context.user_id))

    for domain, service in (("climate", "set_temperature"), ("climate", "set_hvac_mode"), ("select", "select_option")):
        home.services.async_register(domain, service, handle)
    return home


async def ask(hass, **args):
    return await call(hass, whatsapp_turn(hass), "CarClimate", **args)


def on(hass, temp):
    return [("set_temperature", temp, car.CLIMATE, hass.user_id), ("set_hvac_mode", "heat_cool", car.CLIMATE, hass.user_id)]


async def test_ac_now(auto, sent):  # noqa: F811
    ok, text, _ = await ask(auto, action="ac_on", temperature=17)
    assert ok and text.startswith("Sending to the car now: turning on the car AC at 17°.")
    await auto.async_block_till_done()
    assert auto.calls == on(auto, 17)
    assert texts_of(sent) == ["🚗 The car confirmed: turning on the car AC at 17°."]


async def test_ac_later_and_a_correction(auto, sent, freezer):  # noqa: F811
    assert (await ask(auto, action="ac_on", temperature=17, at_time="18:10"))[1] == \
        "Scheduled: turning on the car AC at 17°, 18:10."
    assert (await ask(auto, action="ac_on", temperature=24, at_time="18:10"))[2]["replaced_earlier_schedule"]
    assert (await ask(auto, action="ac_on", temperature=24, at_time="20:00"))[0]
    assert (await ask(auto, action="ac_on", temperature=24))[0]  # now: the later ones stay
    await auto.async_block_till_done()
    auto.calls.clear()
    assert len(rt_of(auto).scheduler.jobs) == 2
    await forward(auto, freezer, minutes=30)
    assert auto.calls == on(auto, 24)
    assert (await call(auto, whatsapp_turn(auto), "CancelScheduledActions", name="car AC"))[0]
    assert rt_of(auto).scheduler.jobs == {}


@pytest.mark.parametrize("args", [{}, {"temperature": 16}, {"temperature": 34}])
async def test_never_without_a_confirmed_temperature(auto, args):
    ok, error, _ = await ask(auto, action="ac_on", **args)
    assert not ok and "it is 17" in error and auto.calls == []


async def test_seat_heating(auto, sent, freezer):  # noqa: F811
    await ask(auto, action="seat_heat_on")
    await auto.async_block_till_done()
    await ask(auto, action="seat_heat_on", level="low", seat="both", delay_minutes=5)
    await forward(auto, freezer, minutes=5, seconds=1)
    await ask(auto, action="seat_heat_off")
    await auto.async_block_till_done()
    assert [c[1:3] for c in auto.calls] == [("high", DRIVER), ("low", DRIVER), ("low", PASSENGER), ("off", DRIVER)]
    assert texts_of(sent)[0] == "🚗 The car confirmed: heating the driver's seat, high."


async def test_car_does_not_answer(auto, sent, net, phones):  # noqa: F811
    auto.asleep = True
    await ask(auto, action="ac_on", temperature=20)
    await auto.async_block_till_done()
    assert "did not confirm" in texts_of(sent)[0] and messages(phones["alex"]) == texts_of(sent)


async def test_power_cut(auto, sent, freezer, net, phones):  # noqa: F811
    await ask(auto, action="ac_on", temperature=20, delay_minutes=5)
    await restart(auto, freezer, minutes=6)
    await forward(auto, freezer, seconds=2)
    assert auto.calls == [] and "Not done: turning on the car AC at 20°" in texts_of(sent)[0] and len(phones["alex"]) == 1


async def test_general_scheduling_refuses_the_car_ac(auto):
    for name in ("BYD Climate", "Car switch"):
        ok, error, _ = await call(auto, whatsapp_turn(auto), "ScheduleAction", action="turn_on", name=name, delay_minutes=5)
        assert not ok and "CarClimate" in error


async def test_prompt_and_exposure(auto):
    for t in TEXTS.values():
        assert "17" in car.prompt(auto, t)
        for name in ("car_ac", "car_driver", "car_passenger"):
            assert t[name]
    import probatio
    api = await assist_api(auto, whatsapp_turn(auto))
    spec = probatio.to_openapi(find_tool(api, "CarClimate").parameters, custom_serializer=api.custom_serializer)
    assert spec["required"] == ["action"] and spec["properties"]["temperature"]["type"] == "integer"
    async_expose_entity(auto, "conversation", car.CLIMATE, False)
    assert car.prompt(auto, TEXTS["en"]) == "" and not (await ask(auto, action="ac_off"))[0]
