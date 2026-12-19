"""Reminders inside Home Assistant: from the WhatsApp message to the reminder. Saturday 12/12/2026, 17:40:20."""

from datetime import timedelta
import time
from unittest.mock import patch

from homeassistant.core import CoreState
from homeassistant.exceptions import HomeAssistantError

import custom_components.whatsapp_assist as bridge
from test_scheduler import OTHER, SENDER, forward, home, rt_of, sent, texts_of  # noqa: F401 - fixtures

_n = 0


async def write(hass, text: str, sender: str = SENDER, **extra) -> str:
    global _n
    _n += 1
    mid = f"wamid.{_n}"
    await bridge.handle_message(hass, rt_of(hass), {
        "id": mid, "from": sender, "timestamp": str(int(time.time())), "type": "text", "text": {"body": text}, **extra})
    await hass.async_block_till_done()
    return mid


def reminders_of(payloads: list[dict]) -> list[str]:
    return [p["interactive"]["body"]["text"] for p in payloads if p.get("type") == "interactive"]


async def tap(hass, payload: dict, n: int, sender: str = SENDER) -> str:
    """Tap button n (0 done, 1 snooze, 2 timer) of a reminder that was sent."""
    reply = payload["interactive"]["action"]["buttons"][n]["reply"]
    return await write(hass, "", sender, type="interactive", interactive={"type": "button_reply", "button_reply": reply})


async def due_now(hass, sent, freezer, message: str = "1800 כדור") -> dict:
    """Write a reminder, wait for it, and return its payload."""
    await write(hass, message)
    sent.clear()
    await forward(hass, freezer, minutes=20)
    payload = sent[0]
    sent.clear()
    return payload


def check(mid: str) -> dict:
    return {"recipient_type": "individual", "to": SENDER, "type": "reaction", "reaction": {"message_id": mid, "emoji": "✅"}}


def keep_window_open(hass) -> None:
    """These tests are about the schedule; test_reminder_fallback.py is about the 24 hours."""
    rt_of(hass).last_inbound[SENDER] = time.time() + 30 * 86400


def book(hass):
    return rt_of(hass).reminders


async def restart(hass, freezer, **down) -> None:
    """Home Assistant goes down, time passes, and it starts again."""
    assert await hass.config_entries.async_unload(hass.entry.entry_id)
    freezer.tick(timedelta(**down))
    hass.set_state(CoreState.not_running)
    assert await hass.config_entries.async_setup(hass.entry.entry_id)
    await hass.async_block_till_done()


async def started(hass) -> None:
    hass.set_state(CoreState.running)
    hass.bus.async_fire("homeassistant_started")
    await hass.async_block_till_done()


async def test_one_time(home, sent, freezer):
    mid = await write(home, "1800 כדור")
    assert sent == [{"recipient_type": "individual", "to": SENDER, "type": "reaction",
                     "reaction": {"message_id": mid, "emoji": "✅"}}]  # only the ✅: no text, no AI
    sent.clear()
    await forward(home, freezer, minutes=19)
    assert sent == []
    await forward(home, freezer, minutes=1)
    assert reminders_of(sent) == ["📌 Reminder: כדור"] and sent[0]["to"] == SENDER
    assert book(home).items == {}
    await forward(home, freezer, days=1)
    assert len(sent) == 1


async def test_hebrew_text(home):
    assert bridge.texts("he")["remind"].format(text="כדור") == "📌 תזכורת: כדור"


async def test_mistakes_set_nothing(home, sent):
    for message in ("2572 כדור", "31/2 900 טסט", "כל א ח 800 ויטמין", "12/12 800 א"):
        sent.clear()
        await write(home, message)
        assert len(texts_of(sent)) == 1 and len(sent) == 1, message
    assert book(home).items == {}


async def test_other_messages_and_strangers(home, sent):
    with patch.object(bridge, "converse_with_fallback", side_effect=HomeAssistantError("AI")) as ai:
        try:
            await write(home, "turn on the AC at 18")
        except HomeAssistantError:
            pass
        assert ai.called
    sent.clear()
    await write(home, "1800 כדור", sender=OTHER)
    assert sent == [] and book(home).items == {}


async def test_voice_never_sets_a_reminder(home, sent):
    with patch.object(bridge, "_voice_text", return_value=("ok", "1800 כדור")), \
            patch.object(bridge.voice, "OK", "ok"), \
            patch.object(bridge, "converse_with_fallback", side_effect=HomeAssistantError("AI")) as ai:
        try:
            await write(home, "", type="audio", audio={"id": "1"})
        except HomeAssistantError:
            pass
        assert ai.called
    assert book(home).items == {}


async def test_repeating(home, sent, freezer):
    await write(home, "כל א ג 800 ויטמין")
    sent.clear()
    keep_window_open(home)
    await forward(home, freezer, hours=14, minutes=20)  # Sunday 08:00:20
    assert len(reminders_of(sent)) == 1
    await forward(home, freezer, days=1)  # Monday
    assert len(reminders_of(sent)) == 1
    await forward(home, freezer, days=1)  # Tuesday
    assert reminders_of(sent) == ["📌 Reminder: ויטמין"] * 2
    assert len(book(home).items) == 1


async def test_restart_before_the_time(home, sent, freezer):
    await write(home, "1800 כדור")
    sent.clear()
    await restart(home, freezer, minutes=5)
    await started(home)
    assert sent == []
    await forward(home, freezer, minutes=15)
    assert reminders_of(sent) == ["📌 Reminder: כדור"]


async def test_late_after_a_restart(home, sent, freezer):
    await write(home, "1800 כדור")
    sent.clear()
    await restart(home, freezer, hours=1)
    assert sent == []  # not before Home Assistant has started
    await started(home)
    assert reminders_of(sent) == ["📌 Reminder: כדור\n(late, it was due at 18:00)"]
    assert book(home).items == {}
    await restart(home, freezer, minutes=1)
    await started(home)
    assert len(sent) == 1


async def test_repeating_missed_several_times_comes_once(home, sent, freezer):
    await write(home, "כל יום 800 ויטמין")
    sent.clear()
    keep_window_open(home)
    await restart(home, freezer, days=3)  # Tuesday 17:40
    await started(home)
    assert reminders_of(sent) == ["📌 Reminder: ויטמין\n(late, it was due at 08:00)"]
    await forward(home, freezer, hours=14, minutes=20)
    assert reminders_of(sent)[1:] == ["📌 Reminder: ויטמין"]


async def test_late_from_another_day_shows_the_date(home, sent, freezer):
    await write(home, "1800 כדור")
    sent.clear()
    keep_window_open(home)
    await restart(home, freezer, days=2)
    await started(home)
    assert reminders_of(sent) == ["📌 Reminder: כדור\n(late, it was due at 12/12 18:00)"]


async def test_removed_person_gets_nothing(home, sent, freezer):
    await write(home, "1800 כדור")
    sent.clear()
    rt_of(home).senders.clear()
    await forward(home, freezer, minutes=20)
    assert sent == [] and book(home).items == {}


async def test_buttons(home, sent, freezer):
    payload = await due_now(home, sent, freezer)
    assert [b["reply"]["title"] for b in payload["interactive"]["action"]["buttons"]] == ["Done", "Snooze 10 min", "Timer"]
    assert all(len(bridge.texts("he")[f"remind_btn_{a}"]) <= 20 for a in ("done", "snooze", "timer"))


async def test_done(home, sent, freezer):
    payload = await due_now(home, sent, freezer)
    mid = await tap(home, payload, 0)
    assert sent == [check(mid)]
    await forward(home, freezer, days=1)
    assert len(sent) == 1 and book(home).items == {}
    await tap(home, payload, 1)
    assert texts_of(sent) == ["This button is no longer active."] and book(home).items == {}


async def test_snooze_twice(home, sent, freezer):
    payload = await due_now(home, sent, freezer)
    for _ in range(2):
        mid = await tap(home, payload, 1)
        assert sent == [check(mid)]
        sent.clear()
        await forward(home, freezer, minutes=9, seconds=50)
        assert sent == []
        await forward(home, freezer, seconds=11)
        assert reminders_of(sent) == ["📌 Reminder: כדור"]
        payload = sent[0]
        sent.clear()


async def test_timer_also_after_a_restart(home, sent, freezer):
    payload = await due_now(home, sent, freezer)
    await tap(home, payload, 2)
    assert texts_of(sent) == ["In how many minutes?"]
    await restart(home, freezer, minutes=1)
    await started(home)
    sent.clear()
    mid = await write(home, "60")
    assert sent == [check(mid)]
    sent.clear()
    await forward(home, freezer, minutes=59, seconds=50)
    assert sent == []
    await forward(home, freezer, seconds=11)
    assert reminders_of(sent) == ["📌 Reminder: כדור"]


async def test_timer_bad_number_then_a_good_one(home, sent, freezer):
    payload = await due_now(home, sent, freezer)
    await tap(home, payload, 2)
    for bad in ("0", "1441", "99999999"):
        sent.clear()
        await write(home, bad)
        assert texts_of(sent) == ["Please send a number of minutes from 1 to 1440."]
    await write(home, "5")
    assert len(book(home).items) == 1


async def test_a_new_reminder_while_waiting_for_minutes(home, sent, freezer):
    payload = await due_now(home, sent, freezer)
    await tap(home, payload, 2)
    await write(home, "2000 אחר")
    assert [r.text for r in book(home).items.values()] == ["אחר"] and book(home).waiting == {}
    await tap(home, payload, 1)  # the buttons still work
    assert len(book(home).items) == 2


async def test_a_number_goes_to_the_ai_when_nobody_asked(home, sent, freezer):
    payload = await due_now(home, sent, freezer)
    for before in (None, "timer"):
        if before:
            await tap(home, payload, 2)
            await forward(home, freezer, minutes=11)  # too late for an answer
        with patch.object(bridge, "converse_with_fallback", side_effect=HomeAssistantError("AI")) as ai:
            try:
                await write(home, "24")
            except HomeAssistantError:
                pass
            assert ai.called
    assert book(home).items == {}


async def test_snooze_keeps_the_schedule_of_a_repeating_reminder(home, sent, freezer):
    payload = await due_now(home, sent, freezer, "כל יום 1800 כדור")
    before = [r.due for r in book(home).items.values()]
    await tap(home, payload, 1)
    assert [r.due for r in book(home).items.values() if r.days] == before and len(book(home).items) == 2


async def test_buttons_of_another_person_and_old_buttons(home, sent, freezer):
    payload = await due_now(home, sent, freezer)
    rt_of(home).senders[OTHER] = "person.alex"
    await tap(home, payload, 1, sender=OTHER)
    assert texts_of(sent) == ["This button is no longer active."] and book(home).items == {}
    await forward(home, freezer, days=7, minutes=1)
    sent.clear()
    await tap(home, payload, 1)
    assert texts_of(sent) == ["This button is no longer active."]


async def test_list_and_delete(home, sent, freezer):
    rt_of(home).senders[OTHER] = "person.alex"
    await write(home, "1900 של מישהו אחר", sender=OTHER)
    for message in ("כל א ג 800 ויטמין", "1800 כדור", "מחר 900 רופא", "1/2 900 טסט", "כל יום 2200 דלת"):
        await write(home, message)
    sent.clear()
    await write(home, "תזכורות")
    assert texts_of(sent) == ["📌 Your reminders:\n1. today 18:00 – כדור\n2. every day 22:00 – דלת\n"
                              "3. every Sun Tue 08:00 – ויטמין\n4. tomorrow 09:00 – רופא\n5. 01/02/2027 09:00 – טסט"]
    await forward(home, freezer, minutes=20)  # number 1 came and is gone; the numbers the person sees do not move
    sent.clear()
    mid = await write(home, "מחק 2")
    assert sent == [check(mid)]
    assert sorted(r.text for r in book(home).items.values() if r.sender == SENDER) == sorted(["ויטמין", "רופא", "טסט"])
    for gone in ("מחק 1", "מחק 2", "מחק 0", "מחק 9"):
        sent.clear()
        await write(home, gone)
        assert "no reminder number" in texts_of(sent)[0]
    await write(home, "מחק 1", sender=OTHER)  # never saw a list
    assert len(book(home).items) == 4
    sent.clear()
    await forward(home, freezer, hours=1)
    await forward(home, freezer, hours=3, minutes=30)
    assert reminders_of(sent) == ["📌 Reminder: של מישהו אחר"]  # the deleted 22:00 one did not come


async def test_empty_list(home, sent):
    await write(home, "תזכורות")
    assert texts_of(sent) == ["You have no reminders."]


async def test_long_text_is_not_cut(home, sent, freezer):
    await write(home, "1800 " + "א" * 2000)
    sent.clear()
    await forward(home, freezer, minutes=20)
    assert texts_of(sent) == ["📌 Reminder: " + "א" * 2000]
    assert len(sent) == 2 and len(reminders_of(sent)[0]) <= 1024
