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
    assert texts_of(sent) == ["📌 Reminder: כדור"] and sent[0]["to"] == SENDER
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
    await forward(home, freezer, hours=14, minutes=20)  # Sunday 08:00:20
    assert len(texts_of(sent)) == 1
    await forward(home, freezer, days=1)  # Monday
    assert len(texts_of(sent)) == 1
    await forward(home, freezer, days=1)  # Tuesday
    assert texts_of(sent) == ["📌 Reminder: ויטמין"] * 2
    assert len(book(home).items) == 1


async def test_restart_before_the_time(home, sent, freezer):
    await write(home, "1800 כדור")
    sent.clear()
    await restart(home, freezer, minutes=5)
    await started(home)
    assert sent == []
    await forward(home, freezer, minutes=15)
    assert texts_of(sent) == ["📌 Reminder: כדור"]


async def test_late_after_a_restart(home, sent, freezer):
    await write(home, "1800 כדור")
    sent.clear()
    await restart(home, freezer, hours=1)
    assert sent == []  # not before Home Assistant has started
    await started(home)
    assert texts_of(sent) == ["📌 Reminder: כדור\n(late, it was due at 18:00)"]
    assert book(home).items == {}
    await restart(home, freezer, minutes=1)
    await started(home)
    assert len(sent) == 1


async def test_repeating_missed_several_times_comes_once(home, sent, freezer):
    await write(home, "כל יום 800 ויטמין")
    sent.clear()
    await restart(home, freezer, days=3)  # Tuesday 17:40
    await started(home)
    assert texts_of(sent) == ["📌 Reminder: ויטמין\n(late, it was due at 08:00)"]
    await forward(home, freezer, hours=14, minutes=20)
    assert texts_of(sent)[1:] == ["📌 Reminder: ויטמין"]


async def test_late_from_another_day_shows_the_date(home, sent, freezer):
    await write(home, "1800 כדור")
    sent.clear()
    await restart(home, freezer, days=2)
    await started(home)
    assert texts_of(sent) == ["📌 Reminder: כדור\n(late, it was due at 12/12 18:00)"]


async def test_never_a_template_outside_the_window(home, sent, freezer):
    await write(home, "20/12 900 טסט")
    sent.clear()
    await forward(home, freezer, days=8)
    assert [p["type"] for p in sent] == ["text"]


async def test_removed_person_gets_nothing(home, sent, freezer):
    await write(home, "1800 כדור")
    sent.clear()
    rt_of(home).senders.clear()
    await forward(home, freezer, minutes=20)
    assert sent == [] and book(home).items == {}
