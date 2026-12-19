"""Reminders when WhatsApp cannot be used: the phone app, and tries again without internet. 12/12/2026, 17:40:20."""

from unittest.mock import patch

from aiohttp import ClientConnectionError
import pytest
from pytest_homeassistant_custom_component.common import async_mock_service

from homeassistant.const import EVENT_CALL_SERVICE
from homeassistant.exceptions import HomeAssistantError

import custom_components.whatsapp_assist as bridge
from test_reminder_book import book, reminders_of, restart, started, tap, write
from test_scheduler import OTHER, SENDER, forward, home, rt_of, sent, texts_of  # noqa: F401 - fixtures


class Net:
    """What Meta does: None = works, an exception = raised for messages and for the connection check."""
    error: Exception | None = None
    check_error: Exception | None = None
    checks = 0
    tries = 0


@pytest.fixture
def net(home, sent):  # noqa: F811
    state = Net()

    async def post(hass, rt, payload):
        if payload["type"] == "interactive":
            state.tries += 1
        if state.error:
            raise state.error
        sent.append(payload)
        return {"messages": [{"id": f"wamid.out{len(sent)}"}]}

    async def get(hass, rt, method, path, payload=None, params=None):
        assert method == "GET"
        state.checks += 1
        if state.check_error:
            raise state.check_error
        return {}

    with patch.object(bridge, "graph_post", post), patch.object(bridge, "graph_call", get):
        yield state


@pytest.fixture
def phones(home):  # noqa: F811
    """Alex has a phone, and so has Dana. All phone notifications are also copied to WhatsApp, as by default."""
    home.bus.async_listen(EVENT_CALL_SERVICE, bridge._phone_copy_listener(home), bridge._is_phone_notify)
    with patch.object(bridge, "phone_services_by_person",
                      return_value={"mobile_app_alex": "person.alex", "mobile_app_dana": "person.dana"}):
        yield {n: async_mock_service(home, "notify", f"mobile_app_{n}") for n in ("alex", "dana")}


def messages(calls) -> list[str]:
    return [c.data["message"] for c in calls]


async def failed(hass, mid: str) -> None:
    await bridge.handle_payload(hass, rt_of(hass), {"entry": [{"changes": [{"value": {
        "metadata": {"phone_number_id": "100"},
        "statuses": [{"id": mid, "status": "failed", "errors": [{"code": 131047}]}]}}]}]})
    await hass.async_block_till_done()


async def test_closed_window_goes_to_the_app_of_the_writer_only(home, sent, freezer, net, phones):
    await write(home, "15/12 900 טסט")
    sent.clear()
    await forward(home, freezer, days=2, hours=15, minutes=20)
    assert messages(phones["alex"]) == ["📌 Reminder: טסט"] and phones["dana"] == []
    assert sent == []  # nothing in WhatsApp: no template and no copy of the notification
    assert book(home).items == {} and net.tries == 0


async def test_other_phone_notifications_are_still_copied(home, sent, freezer, net, phones):
    await write(home, "2359 א")
    sent.clear()
    await home.services.async_call("notify", "mobile_app_alex", {"message": "door open"}, blocking=True)
    await home.async_block_till_done()
    assert texts_of(sent) == ["door open"]


async def test_daily_reminder_answered_at_once_stays_in_whatsapp(home, sent, freezer, net, phones):
    await write(home, "כל יום 1800 כדור")
    await forward(home, freezer, minutes=19, seconds=41)  # 18:00:01
    for _ in range(3):
        sent_now = [p for p in sent if p["type"] == "interactive"][-1]
        await forward(home, freezer, minutes=1)
        await tap(home, sent_now, 0)
        sent.clear()
        await forward(home, freezer, hours=23, minutes=59)
        assert reminders_of(sent) == ["📌 Reminder: כדור"]
    assert phones["alex"] == []


async def test_meta_refuses(home, sent, freezer, net, phones):
    await write(home, "1800 כדור")
    net.error = HomeAssistantError("WhatsApp API error 400: 131047")
    await forward(home, freezer, minutes=20)
    assert messages(phones["alex"]) == ["📌 Reminder: כדור"] and book(home).items == {}


async def test_meta_reports_later_that_it_was_not_delivered(home, sent, freezer, net, phones):
    await write(home, "1800 כדור")
    await forward(home, freezer, minutes=20)
    mid = f"wamid.out{len(sent)}"
    await failed(home, "wamid.other")
    assert phones["alex"] == []
    await failed(home, mid)
    await failed(home, mid)
    assert messages(phones["alex"]) == ["📌 Reminder: כדור"]


async def test_no_internet_then_it_is_back(home, sent, freezer, net, phones):
    await write(home, "1800 כדור")
    sent.clear()
    net.error = ClientConnectionError("down")
    await forward(home, freezer, minutes=19, seconds=41)
    assert net.tries == 1
    await forward(home, freezer, seconds=59)
    assert net.tries == 1
    await forward(home, freezer, seconds=2)
    assert net.tries == 2
    net.error = None
    await forward(home, freezer, minutes=2, seconds=1)
    assert reminders_of(sent) == ["📌 Reminder: כדור\n(late, it was due at 18:00)"]
    assert phones["alex"] == [] and book(home).items == {}


async def test_no_internet_at_all_gives_up_after_the_agreed_tries(home, sent, freezer, net, phones):
    await write(home, "1800 כדור")
    net.error = TimeoutError()
    await forward(home, freezer, minutes=19, seconds=41)  # 18:00:01
    minutes = []
    for minute in range(1, 200):
        before = net.tries
        await forward(home, freezer, minutes=1, seconds=0.1)
        if net.tries > before:
            minutes.append(minute)
    assert minutes == [1, 3, 5, 7, 9, 69]
    assert book(home).items == {} and phones["alex"] == []


async def test_no_internet_survives_a_restart(home, sent, freezer, net, phones):
    await write(home, "1800 כדור")
    sent.clear()
    net.error = ClientConnectionError()
    await restart(home, freezer, hours=1)
    await started(home)  # Home Assistant is up before the router
    assert net.tries == 1
    await restart(home, freezer, minutes=2)
    net.error = None
    await started(home)
    assert reminders_of(sent) == ["📌 Reminder: כדור\n(late, it was due at 18:00)"]


async def test_no_internet_for_a_repeating_reminder_keeps_the_schedule(home, sent, freezer, net, phones):
    await write(home, "כל יום 1800 כדור")
    sent.clear()
    net.error = ClientConnectionError()
    await forward(home, freezer, minutes=20)
    assert len(book(home).items) == 2
    net.error = None
    await forward(home, freezer, minutes=2)
    assert len(reminders_of(sent)) == 1 and [bool(r.days) for r in book(home).items.values()] == [True]


async def test_closed_window_without_internet_waits_too(home, sent, freezer, net, phones):
    await write(home, "15/12 900 טסט")
    net.check_error = ClientConnectionError()
    await forward(home, freezer, days=2, hours=15, minutes=20)
    assert phones["alex"] == [] and len(book(home).items) == 1
    net.check_error = None
    await forward(home, freezer, minutes=1, seconds=1)
    assert len(phones["alex"]) == 1 and book(home).items == {}


async def test_done_cancels_the_snooze(home, sent, freezer, net, phones):
    await write(home, "1800 כדור")
    sent.clear()
    await forward(home, freezer, minutes=20)
    payload = sent[0]
    await tap(home, payload, 1)
    await tap(home, payload, 1)  # again: replaces, does not add
    assert len(book(home).items) == 1
    await tap(home, payload, 0)
    assert book(home).items == {} and [p["type"] for p in sent[1:]] == ["reaction"] * 3
    sent.clear()
    await forward(home, freezer, minutes=15)
    assert sent == []


async def test_buttons_of_the_old_message_end_when_the_snooze_came(home, sent, freezer, net, phones):
    await write(home, "1800 כדור")
    sent.clear()
    await forward(home, freezer, minutes=20)
    old = sent[0]
    await tap(home, old, 1)
    await forward(home, freezer, minutes=11)
    sent.clear()
    await tap(home, old, 0)
    assert texts_of(sent) == ["This button is no longer active."]


async def app_reminder(hass, sent, freezer, net, phones) -> dict[str, dict]:  # noqa: F811
    """A reminder that came in the app. Returns its buttons by kind."""
    await write(hass, "1800 כדור")
    net.error = HomeAssistantError("131047")
    await forward(hass, freezer, minutes=20)
    net.error = None
    sent.clear()
    return {a["action"].split(":")[1]: a for a in phones["alex"][-1].data["data"]["actions"]}


async def press(hass, action: dict, reply: str | None = None) -> None:
    hass.bus.async_fire("mobile_app_notification_action", {
        "action": action["action"], **({"reply_text": reply} if reply is not None else {})})
    await hass.async_block_till_done()


async def test_app_buttons(home, sent, freezer, net, phones):
    buttons = await app_reminder(home, sent, freezer, net, phones)
    assert list(buttons) == ["done", "snooze", "timer"]
    assert buttons["timer"]["behavior"] == "textInput" and "behavior" not in buttons["snooze"]
    await press(home, buttons["snooze"])
    assert len(book(home).items) == 1
    await press(home, buttons["done"])  # also cancels the snooze
    assert book(home).items == {} and len(phones["alex"]) == 1 and sent == []
    await press(home, buttons["done"])  # an old one
    assert len(phones["alex"]) == 1


async def test_app_timer(home, sent, freezer, net, phones):
    buttons = await app_reminder(home, sent, freezer, net, phones)
    for bad in ("", "abc", "0", "5000", None):
        await press(home, buttons["timer"], bad)
        assert messages(phones["alex"])[-1] == "Please send a number of minutes from 1 to 1440."
        assert phones["alex"][-1].data["data"]["actions"][2]["action"] == buttons["timer"]["action"]
    assert book(home).items == {} and book(home).waiting == {}
    await press(home, buttons["timer"], "60")
    assert len(phones["alex"]) == 6 and sent == []
    await forward(home, freezer, minutes=59, seconds=50)
    assert sent == []
    await forward(home, freezer, seconds=11)
    assert reminders_of(sent) == ["📌 Reminder: כדור"]


async def test_app_buttons_after_a_late_delivery_failure_and_a_restart(home, sent, freezer, net, phones):
    await write(home, "1800 כדור")
    await forward(home, freezer, minutes=20)
    await failed(home, f"wamid.out{len(sent)}")
    await restart(home, freezer, minutes=1)
    await started(home)
    await press(home, phones["alex"][-1].data["data"]["actions"][1])
    assert len(book(home).items) == 1


async def test_app_buttons_of_a_removed_person(home, sent, freezer, net, phones):
    buttons = await app_reminder(home, sent, freezer, net, phones)
    rt_of(home).senders.clear()
    await press(home, buttons["snooze"])
    assert book(home).items == {}
