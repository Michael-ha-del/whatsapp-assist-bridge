"""The bridge asks ✅ / ❌ itself and carries out a yes without the AI. 12/12/2026, 17:40:20."""

import asyncio
from unittest.mock import patch

import pytest

from homeassistant.components import conversation
from homeassistant.components.conversation.const import DATA_COMPONENT
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import intent, llm

from custom_components.whatsapp_assist import propose
from custom_components.whatsapp_assist.const import CONF_AGENT_ID, CONF_FALLBACK_AGENT_ID
from test_car import auto, on  # noqa: F401 - fixtures
from test_covers import LIVING, SMALL, house  # noqa: F401 - fixtures
from test_reminder_book import tap, write
from test_scheduler import (  # noqa: F401 - fixtures
    BOILER, SENDER, assist_api, forward, home, rt_of, sent, texts_of,
)


class Agent(conversation.ConversationEntity):
    """Calls the given tools of the bridge, then answers, or dies."""

    _attr_name = "Fake AI"
    _attr_unique_id = "fake-ai"

    @property
    def supported_languages(self):
        return "*"

    def __init__(self):
        self.calls, self.dies, self.turns, self.results = [], False, 0, []

    async def _async_handle_message(self, user_input, chat_log):
        self.turns += 1
        api = await assist_api(self.hass, user_input.context)
        for name, args in self.calls:
            tool = next(t for t in api.tools if t.name.endswith(name))
            res = await api.async_call_tool(llm.ToolInput(tool_name=tool.name, tool_args=args))
            self.results.append(res.data)
        if self.dies:
            raise HomeAssistantError("503 UNAVAILABLE high demand")
        response = intent.IntentResponse(language="en")
        response.async_set_speech("the AI's own words")
        return conversation.ConversationResult(response=response, conversation_id=chat_log.conversation_id)


@pytest.fixture
async def ai(home, monkeypatch):  # noqa: F811
    monkeypatch.setattr(propose, "ENABLED", True)
    agent = Agent()
    await home.data[DATA_COMPONENT].async_add_entities([agent])
    home.config_entries.async_update_entry(home.entry, data={
        **home.entry.data, CONF_AGENT_ID: agent.entity_id, CONF_FALLBACK_AGENT_ID: ""})
    await home.async_block_till_done()
    real = asyncio.sleep

    async def no_wait(_delay, *_args):
        await real(0)

    with patch("asyncio.sleep", no_wait):
        yield agent


def asked(payloads):
    return [p for p in payloads if p.get("type") == "interactive"]


def body(payload):
    return payload["interactive"]["body"]["text"]


async def test_yes_is_carried_out_without_the_ai(house, ai, sent, freezer):  # noqa: F811
    ai.calls = [("ScheduleShutter", {"name": "וטרינה סלון", "position": 0, "delay_minutes": 60})]
    await write(house, "סגור תריס וטרינה סלון בעוד שעה")
    assert [body(p) for p in asked(sent)] == ["closing וטרינה סלון, 18:40?"]  # not the AI's own words
    assert rt_of(house).scheduler.jobs == {} and house.calls == []
    assert "Nothing was done" in ai.results[0]["result"]["message"]
    ai.dies = True  # Google is overloaded from here on
    question = asked(sent)[0]
    sent.clear()
    await tap(house, question, 0)
    assert texts_of(sent) == ["Scheduled: closing וטרינה סלון, 18:40."] and ai.turns == 1
    await tap(house, question, 0)
    assert "no longer valid" in texts_of(sent)[-1] and len(rt_of(house).scheduler.jobs) == 1
    await forward(house, freezer, minutes=60)
    assert house.calls == [(LIVING, 0, house.user_id)]


async def test_no(house, ai, sent):  # noqa: F811
    ai.calls = [("ScheduleShutter", {"name": "וטרינה סלון", "position": 0, "delay_minutes": 60})]
    await write(house, "x")
    await tap(house, asked(sent)[0], 1)
    assert texts_of(sent)[-1] == "OK, I did nothing." and rt_of(house).scheduler.jobs == {}


async def test_the_ai_dies_after_its_tool_call(house, ai, sent):  # noqa: F811
    ai.calls, ai.dies = [("ScheduleShutter", {"name": "וטרינה סלון", "position": 0, "delay_minutes": 60})], True
    await write(house, "x")
    assert [body(p) for p in asked(sent)] == ["closing וטרינה סלון, 18:40?"]
    await write(house, "yes")  # typed, also without the AI
    assert len(rt_of(house).scheduler.jobs) == 1


async def test_car_with_the_temperature_of_the_card_and_another_one(auto, ai, sent, freezer):  # noqa: F811
    ai.calls = [("CarClimate", {"action": "ac_on"})]
    await write(auto, "תדליק מזגן ברכב")
    assert body(asked(sent)[0]).startswith("turning on the car AC at 17°, now?") and "24" in body(asked(sent)[0])
    await write(auto, "24 מעלות")
    assert body(asked(sent)[1]).startswith("turning on the car AC at 24°, now?") and ai.turns == 1
    await tap(auto, asked(sent)[0], 0)  # the button of the first question
    await auto.async_block_till_done()
    assert auto.calls == [] and "no longer valid" in texts_of(sent)[-1]
    await tap(auto, asked(sent)[1], 0)
    await auto.async_block_till_done()
    assert auto.calls == on(auto, 24)
    assert texts_of(sent)[-2:] == ["Doing it now: turning on the car AC at 24°.",
                                   "🚗 The car confirmed: turning on the car AC at 24°."]


async def test_two_things_in_one_question(auto, ai, sent, freezer):  # noqa: F811
    ai.calls = [("CarClimate", {"action": "ac_on", "delay_minutes": 5}),
                ("CarClimate", {"action": "seat_heat_on", "delay_minutes": 5})]
    await write(auto, "x")
    assert body(asked(sent)[0]).startswith("Shall I do this?\n• turning on the car AC at 17°, 17:45\n• heating the driver's seat, high, 17:45")
    await tap(auto, asked(sent)[0], 0)
    await forward(auto, freezer, minutes=5, seconds=1)
    assert len(auto.calls) == 3


async def test_boiler_now_for_a_while_counts_from_the_yes(home, ai, sent, freezer):  # noqa: F811
    ai.calls = [("ScheduleAction", {"action": "turn_on", "name": "Boiler", "for_minutes": 20})]
    await write(home, "x")
    assert "• turning on Boiler, now\n• turning off Boiler, 18:00" in body(asked(sent)[0])
    assert home.states.get(BOILER).state == "off"
    freezer.tick(300)
    await tap(home, asked(sent)[0], 0)
    await home.async_block_till_done()
    assert home.states.get(BOILER).state == "on"
    await forward(home, freezer, minutes=19)
    assert home.states.get(BOILER).state == "on"
    await forward(home, freezer, minutes=1, seconds=1)
    assert home.states.get(BOILER).state == "off"


async def test_a_yes_that_comes_too_late(home, ai, sent, freezer):  # noqa: F811
    ai.calls = [("ScheduleAction", {"action": "turn_on", "name": "Boiler", "delay_minutes": 2})]
    await write(home, "x")
    freezer.tick(180)
    await tap(home, asked(sent)[0], 0)
    assert "already passed" in texts_of(sent)[-1] and rt_of(home).scheduler.jobs == {}
    ai.calls = [("ScheduleAction", {"action": "turn_on", "name": "Boiler", "delay_minutes": 60})]
    sent.clear()
    await write(home, "y")
    freezer.tick(601)
    await tap(home, asked(sent)[0], 0)
    assert "no longer valid" in texts_of(sent)[-1] and rt_of(home).scheduler.jobs == {}


async def test_the_ai_asked_itself_and_got_a_yes(home, ai, sent):  # noqa: F811
    """An AI that still asks first: its question was answered, so the person is not asked twice."""
    ai.calls = [("ScheduleAction", {"action": "turn_on", "name": "Boiler", "delay_minutes": 60})]
    await write(home, "", type="interactive", interactive={
        "type": "button_reply", "button_reply": {"id": "cf:yes", "title": "✅ Yes"}})
    assert len(rt_of(home).scheduler.jobs) == 1 and rt_of(home).proposals == {} and rt_of(home).confirmed == set()


async def test_a_typed_yes_belongs_to_the_last_question_only(home, ai, sent):  # noqa: F811
    ai.calls = [("ScheduleAction", {"action": "turn_on", "name": "Boiler", "delay_minutes": 60})]
    await write(home, "x")
    ai.calls = []
    await write(home, "open the door")  # the AI answers something else
    await write(home, "yes")
    assert ai.turns == 3 and rt_of(home).scheduler.jobs == {}
    await tap(home, asked(sent)[0], 0)  # the first question's own button still works
    assert len(rt_of(home).scheduler.jobs) == 1


async def test_what_cannot_be_done_is_not_asked(house, ai, sent):  # noqa: F811
    ai.calls = [("ScheduleShutter", {"name": "שער נהורה", "position": 100, "delay_minutes": 5})]
    await write(house, "x")
    assert texts_of(sent) == ["the AI's own words"] and rt_of(house).proposals == {}
    house.put(SMALL, "תריס סלון קטן", 10, state="unavailable")
    ai.calls = [("ScheduleShutter", {"name": "תריס סלון קטן", "position": 0, "delay_minutes": 5})]
    sent.clear()
    await write(house, "x")
    assert "not available right now" in body(asked(sent)[0])


async def test_another_persons_answer_does_nothing(home, ai, sent):  # noqa: F811
    ai.calls = [("ScheduleAction", {"action": "turn_on", "name": "Boiler", "delay_minutes": 60})]
    await write(home, "x")
    said = []

    async def reply(text):
        said.append(text)

    await propose.async_answer(rt_of(home), "15550002222", True, reply, rt_of(home).proposals[SENDER].id)
    assert "no longer valid" in said[0]
    assert rt_of(home).scheduler.jobs == {}
