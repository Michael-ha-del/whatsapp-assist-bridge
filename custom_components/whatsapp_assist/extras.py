"""Local additions (fork): yes/no reply buttons, unavailable-device notes and map pins.

Kept in its own module so syncing the fork with upstream touches as few upstream lines as possible.

Voice notes come from upstream (voice.py); send_reply only prefixes the echo of what was heard.

Buttons: the AI is asked to end every yes/no confirmation question with CONFIRM_MARKER. The bridge removes
the marker and sends the question with two WhatsApp reply buttons. A tap comes back as an interactive
reply whose id starts with CONFIRM_ID_PREFIX and is turned into a plain "yes"/"no" text for the AI.
"""
from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable

from homeassistant.core import HomeAssistant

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


# ---------------------------------------------------------------- unavailable devices

NO_STATE = ("unavailable", "unknown")


def _turn_tool_names(hass: HomeAssistant, conv_id: str) -> list[str]:
    """Device names the AI passed to its tools in the last turn (the 'name' argument of Assist intents)."""
    from homeassistant.components.conversation.chat_log import DATA_CHAT_LOGS

    log = (hass.data.get(DATA_CHAT_LOGS) or {}).get(conv_id)
    if log is None:
        return []
    start = getattr(log, "turn_start", None)
    if start is None:
        start = max((i for i, c in enumerate(log.content) if getattr(c, "role", "") == "user"), default=-1) + 1
    names: list[str] = []
    for c in log.content[start:]:
        for call in getattr(c, "tool_calls", None) or []:
            value = (getattr(call, "tool_args", None) or {}).get("name")
            for n in value if isinstance(value, list) else [value]:
                if isinstance(n, str) and n.strip():
                    names.append(n.strip())
    return names


def _unavailable_matches(hass: HomeAssistant, names: list[str]) -> list[str]:
    """Names (as the user knows them) of exposed devices that match the given names and are not reachable."""
    from homeassistant.components.homeassistant.exposed_entities import async_should_expose
    from homeassistant.helpers import entity_registry as er

    wanted = {n.casefold() for n in names}
    ent_reg = er.async_get(hass)
    found: list[str] = []
    for state in hass.states.async_all():
        if state.state not in NO_STATE or not async_should_expose(hass, "conversation", state.entity_id):
            continue
        entry = ent_reg.async_get(state.entity_id)
        labels = {str(state.attributes.get("friendly_name") or "")}
        labels |= {a for a in (getattr(entry, "aliases", None) or ()) if isinstance(a, str)}
        if any(lbl.strip().casefold() in wanted for lbl in labels if lbl.strip()):
            found.append(str(state.attributes.get("friendly_name") or state.entity_id))
    return found


def add_unavailable_notes(hass: HomeAssistant, conv_id: str, speech: str, t: dict[str, str]) -> str:
    """When the AI tried to use a device that is unavailable, say so plainly (never 'I did not understand')."""
    try:
        found = _unavailable_matches(hass, _turn_tool_names(hass, conv_id))
    except Exception:  # noqa: BLE001 - never lose the answer because of this check
        _LOGGER.exception("WhatsApp: unavailable-device check failed")
        return speech
    if not found:
        return speech
    notes = "\n".join(t["unavailable_note"].format(name=n) for n in dict.fromkeys(found))
    _LOGGER.info("WhatsApp: request involved unavailable devices: %s", ", ".join(found))
    text, buttons = split_confirm(speech)
    return f"{text}\n\n{notes}".strip() + (f" {CONFIRM_MARKER}" if buttons else "")


# ---------------------------------------------------------------- a yes that led to nothing

def tools_of_turn(hass: HomeAssistant, conv_id: str) -> list[str] | None:
    """Names of every tool the AI called in the last turn, also read-only ones. None = cannot be known."""
    try:
        from homeassistant.components.conversation.chat_log import DATA_CHAT_LOGS

        log = (hass.data.get(DATA_CHAT_LOGS) or {}).get(conv_id)
        if log is None:
            return None
        start = getattr(log, "turn_start", None)
        if start is None:
            start = max((i for i, c in enumerate(log.content) if getattr(c, "role", "") == "user"), default=-1) + 1
        return [str(call.tool_name) for c in log.content[start:] for call in getattr(c, "tool_calls", None) or []]
    except Exception:  # noqa: BLE001 - never lose the answer because of this check
        _LOGGER.exception("WhatsApp: could not see which tools the AI used")
        return None


def yes_without_action(speech: str, called: list[str] | None, acted: bool, t: dict[str, str]) -> str:
    """The person said yes to a question of the AI: never let it claim something it did not do."""
    if called is None or acted or CONFIRM_MARKER in (speech or ""):
        return speech
    _LOGGER.warning("WhatsApp: a yes led to no action (tools: %s); the AI said: %s", called or "none", (speech or "")[:200])
    if not called:
        return t["not_done"]
    return f"{speech}\n\n{t['not_done_note']}".strip()  # it looked something up: that may be all that was asked


# ---------------------------------------------------------------- location pin

TOOL_LOCATION = "whatsapp_assist__SendLocation"
LOCATION_DESCRIPTION = (
    "Send the current location of a device or person (for example the car) to the user as a WhatsApp map pin "
    "that opens in maps and navigation apps. Use it whenever the user asks where something is. In name write "
    "the device's name exactly as in the overview of the devices of this home. The pin is sent right after your "
    "answer, so do not write coordinates or links yourself."
)
LOCATION_DOMAINS = ("device_tracker", "person")


def _location_candidates(hass: HomeAssistant):
    """Exposed entities that have a position: (state, set of names in lower case)."""
    from homeassistant.components.homeassistant.exposed_entities import async_should_expose
    from homeassistant.helpers import entity_registry as er

    ent_reg = er.async_get(hass)
    for state in hass.states.async_all():
        if state.domain not in LOCATION_DOMAINS and "latitude" not in state.attributes:
            continue
        if not async_should_expose(hass, "conversation", state.entity_id):
            continue
        entry = ent_reg.async_get(state.entity_id)
        names = {str(state.attributes.get("friendly_name") or ""), state.entity_id}
        names |= {a for a in (getattr(entry, "aliases", None) or ()) if isinstance(a, str)}
        yield state, {n.strip().casefold() for n in names if n and n.strip()}


def find_location(hass: HomeAssistant, name: str):
    """Name -> (display name, latitude, longitude) of the best matching exposed entity, or a reason string."""
    wanted = (name or "").strip().casefold()
    if not wanted:
        return "no name was given"
    exact, partial = [], []
    for state, names in _location_candidates(hass):
        if wanted in names:
            exact.append(state)
        elif any(wanted in n or n in wanted for n in names):
            partial.append(state)
    matches = exact or partial
    if not matches:
        return f"no device with a location matches '{name}'"
    state = matches[0]
    lat, lon = state.attributes.get("latitude"), state.attributes.get("longitude")
    if lat is None or lon is None:
        return f"the location of '{state.name}' is unknown right now"
    return state.name, float(lat), float(lon)


def location_tools() -> list:
    """The SendLocation tool, for llm.py (only offered while a WhatsApp message is being answered)."""
    import probatio
    from homeassistant.helpers.llm import LLMContext, Tool, ToolAnnotations, ToolInput, ToolResult

    from . import scheduler

    class SendLocationTool(Tool):
        name = TOOL_LOCATION
        title = "Send a location pin"
        description = LOCATION_DESCRIPTION
        integration = "whatsapp_assist"
        parameters = probatio.Schema({probatio.Required("name", description="Name of the device or person"): str})
        annotations = ToolAnnotations(read_only=True, destructive=False, idempotent=True, open_world=False)

        async def async_call(self, hass: HomeAssistant, tool_input: ToolInput,
                             llm_context: LLMContext) -> ToolResult:
            if not scheduler.is_whatsapp_turn(hass, llm_context.context):
                return ToolResult(data={"success": False, "error": "only available in WhatsApp"}, error=True)
            found = find_location(hass, str((tool_input.tool_args or {}).get("name") or ""))
            if isinstance(found, str):
                return ToolResult(data={"success": False, "error": found}, error=True)
            display, lat, lon = found
            pending = hass.data.setdefault("whatsapp_assist_locations", {})
            pending.setdefault(llm_context.context.id, []).append((display, lat, lon))
            return ToolResult(data={"success": True, "result": {
                "ok": True, "message": f"A map pin of {display} will be sent right after your answer. "
                                       "Do not write coordinates or links."}})

    return [SendLocationTool()]


async def send_pending_locations(hass: HomeAssistant, context_id: str,
                                 post: Callable[[dict], Awaitable[dict]], to: str) -> None:
    """Send the map pins the AI asked for during this message (after the text answer)."""
    for display, lat, lon in hass.data.get("whatsapp_assist_locations", {}).pop(context_id, []):
        try:
            await post({"recipient_type": "individual", "to": to, "type": "location", "location": {
                "latitude": lat, "longitude": lon, "name": display}})
        except Exception:  # noqa: BLE001
            _LOGGER.exception("WhatsApp: could not send a location pin")


# ---------------------------------------------------------------- failure reason


def failure_text(err: str, t: dict[str, str]) -> str:
    """The real reason the AI did not answer, instead of always "busy"."""
    e = (err or "").lower()
    if "404" in e or "not_found" in e or "no longer available" in e or "not found" in e:
        return t["fail_model"]
    if e == "timeout":
        return t["fail_slow"]
    if any(k in e for k in ("429", "resource_exhausted", "resource exhausted", "quota")):
        return t["fail_quota"]
    if any(k in e for k in ("503", "unavailable", "high demand", "overload")):
        return t["busy"]
    return t["fail_other"]
