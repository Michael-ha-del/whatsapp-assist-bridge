"""Local additions (fork): voice messages and yes/no reply buttons.

Kept in its own module so syncing the fork with upstream touches as few upstream lines as possible.

Voice: a WhatsApp voice note (type "audio") is downloaded from Meta and transcribed by a Home Assistant
speech-to-text entity (for example Google AI STT). The text then goes through the normal text flow,
and the reply starts with what was heard, so the user sees what the bot understood.

Buttons: the AI is asked to end every yes/no confirmation question with CONFIRM_MARKER. The bridge removes
the marker and sends the question with two WhatsApp reply buttons. A tap comes back as an interactive
reply whose id starts with CONFIRM_ID_PREFIX and is turned into a plain "yes"/"no" text for the AI.
"""
from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Awaitable, Callable

from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from . import api

_LOGGER = logging.getLogger(__name__)

CONFIRM_MARKER = "[CONFIRM]"
CONFIRM_ID_PREFIX = "cf:"
CONFIRM_YES_ID = "cf:yes"
CONFIRM_NO_ID = "cf:no"
MAX_AUDIO_BYTES = 16 * 1024 * 1024  # WhatsApp audio limit is 16 MB
MAX_BODY = 1024  # interactive message body limit


# ---------------------------------------------------------------- buttons

def confirm_reply_text(button_id: str, t: dict[str, str]) -> str | None:
    """Interactive reply id -> the word the AI should see ('כן' / 'לא'), or None if it is not ours."""
    if button_id == CONFIRM_YES_ID:
        return t["confirm_yes_word"]
    if button_id == CONFIRM_NO_ID:
        return t["confirm_no_word"]
    return None


def split_confirm(speech: str) -> tuple[str, bool]:
    """Remove the marker. Returns (clean text, whether yes/no buttons should be shown)."""
    text = speech or ""
    if CONFIRM_MARKER not in text:
        return text, False
    return " ".join(text.replace(CONFIRM_MARKER, " ").split(" ")).strip(), True


async def send_reply(post: Callable[[dict], Awaitable[dict]], send_text: Callable[..., Awaitable[None]],
                     to: str, speech: str, heard: str | None, t: dict[str, str]) -> None:
    """Send the AI answer: with the transcript of a voice note first, and yes/no buttons when asked for."""
    text, buttons = split_confirm(speech)
    if heard:
        text = f"{t['voice_heard'].format(text=heard)}\n\n{text}".strip()
    if not buttons or not text:
        await send_text(to, text)
        return
    if len(text) > MAX_BODY:  # long answer: text first, then a short question with the buttons
        await send_text(to, text)
        text = t["confirm_short"]
    try:
        await post({"recipient_type": "individual", "to": to, "type": "interactive", "interactive": {
            "type": "button", "body": {"text": text[:MAX_BODY]}, "action": {"buttons": [
                {"type": "reply", "reply": {"id": CONFIRM_YES_ID, "title": t["confirm_yes_btn"][:20]}},
                {"type": "reply", "reply": {"id": CONFIRM_NO_ID, "title": t["confirm_no_btn"][:20]}},
            ]}}})
    except Exception:  # noqa: BLE001 - never lose the question because the buttons failed
        _LOGGER.exception("WhatsApp: could not send yes/no buttons - sending plain text")
        await send_text(to, text)


# ---------------------------------------------------------------- voice

async def download_media(hass: HomeAssistant, version: str, token: str, media_id: str) -> bytes:
    """Media id -> bytes (two calls: the media URL from the Graph API, then the file itself)."""
    session = async_get_clientsession(hass)
    meta = await api.graph(session, version, token, "GET", media_id)
    url = meta.get("url")
    if not url:
        raise ValueError("no media url")
    if int(meta.get("file_size") or 0) > MAX_AUDIO_BYTES:
        raise ValueError("voice note too large")
    async with session.get(url, headers={"Authorization": f"Bearer {token}"}, timeout=60) as r:
        if r.status >= 400:
            raise ValueError(f"media download failed: HTTP {r.status}")
        if (r.content_length or 0) > MAX_AUDIO_BYTES:
            raise ValueError("voice note too large")
        # read the whole body: content.read(n) may return only the first chunk, which cut longer voice notes
        data = bytearray()
        async for chunk in r.content.iter_chunked(64 * 1024):
            data.extend(chunk)
            if len(data) > MAX_AUDIO_BYTES:
                raise ValueError("voice note too large")
        data = bytes(data)
        expected = int(meta.get("file_size") or 0)
        if expected and len(data) != expected:
            _LOGGER.warning("WhatsApp: voice note download incomplete (%s of %s bytes)", len(data), expected)
    if len(data) > MAX_AUDIO_BYTES:
        raise ValueError("voice note too large")
    return data


def _stt_entity_id(hass: HomeAssistant) -> str | None:
    """The speech-to-text entity to use: a Google one if there is one, else the first one."""
    ids = sorted(s.entity_id for s in hass.states.async_all("stt"))
    return next((i for i in ids if "google" in i), ids[0] if ids else None)


def _stt_language(entity, language: str | None) -> str | None:
    """'he' -> 'he-IL' (the first supported language with the same base)."""
    base = (language or "en").split("-")[0].lower()
    supported = list(getattr(entity, "supported_languages", None) or [])
    if language in supported:
        return language
    return next((lang for lang in supported if lang.lower().split("-")[0] == base), language)


async def transcribe(hass: HomeAssistant, audio: bytes, language: str | None) -> str | None:
    """OGG/Opus voice note -> text with a Home Assistant STT entity. None when it did not work."""
    from homeassistant.components import stt

    entity_id = _stt_entity_id(hass)
    if not entity_id:
        _LOGGER.warning("WhatsApp: a voice message arrived but there is no speech-to-text entity")
        return None
    entity = stt.async_get_speech_to_text_entity(hass, entity_id)
    if entity is None:
        _LOGGER.warning("WhatsApp: speech-to-text entity %s not found", entity_id)
        return None
    metadata = stt.SpeechMetadata(
        language=_stt_language(entity, language),
        format=stt.AudioFormats.OGG,
        codec=stt.AudioCodecs.OPUS,
        bit_rate=stt.AudioBitRates.BITRATE_16,
        sample_rate=stt.AudioSampleRates.SAMPLERATE_16000,
        channel=stt.AudioChannels.CHANNEL_MONO,
    )

    async def stream() -> AsyncIterator[bytes]:
        yield audio

    result = await entity.async_process_audio_stream(metadata, stream())
    if result.result != stt.SpeechResultState.SUCCESS or not (result.text or "").strip():
        return None
    return result.text.strip()


async def voice_to_text(hass: HomeAssistant, version: str, token: str, audio_msg: dict,
                        language: str | None) -> str | None:
    """A WhatsApp 'audio' message object -> its text, or None."""
    media_id = str(audio_msg.get("id") or "")
    if not media_id:
        return None
    try:
        data = await download_media(hass, version, token, media_id)
        return await transcribe(hass, data, language)
    except Exception:  # noqa: BLE001
        _LOGGER.exception("WhatsApp: could not transcribe a voice message")
        return None
