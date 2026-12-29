"""Turn a device on or off now, or set the brightness of a light now. Fork only (docs/SCHEDULE_SPEC.md).

The built-in tools leave the confirmation to the AI, and an AI can answer "I turned it off" to a yes without calling any
tool. With this tool the bridge asks (propose.py) and carries it out after the yes, without the AI, and then reports what
the device really did.
"""
from __future__ import annotations

import asyncio
import logging
import secrets
import time
from typing import Any

from homeassistant.components.homeassistant.exposed_entities import async_should_expose
from homeassistant.core import Context, HomeAssistant, State
from homeassistant.helpers import entity_registry as er

from . import car, propose, schedule, truth

_LOGGER = logging.getLogger(__name__)
CONFIRM_WAIT = 5  # seconds, at most, for the lights to report the new brightness
TOLERANCE = 3  # percent

DESCRIPTION = (
    "Turn a device on or off right now, or set the brightness of a light right now. The user is asked to confirm by the "
    "bridge, not by you. Use it for every such request without a time, instead of the built-in on/off and light tools. "
    "Examples: 'turn off the kitchen light' -> action turn_off. 'kitchen light to 30%' -> action turn_on, brightness 30. "
    "'turn off all the lights' -> action turn_off, domain light, without a name. "
    "With a time or a length use ScheduleAction. Not for the car, shutters, scenes, scripts or the temperature of an AC."
)


def fields(v: Any) -> dict:
    """Tool parameters. v = the schema library of this Home Assistant version."""
    return {
        v.Required("action", description="turn_on or turn_off"): v.In(list(schedule.ACTIONS)),
        v.Optional("name", description="Name of the device, written exactly like one of its names in the overview of the "
                                       "devices of this home, also when the user worded it differently"): str,
        v.Optional("area", description="Area name. Only together with domain, for all such devices in the area"): str,
        v.Optional("domain", description="Device type. Usually leave it out and pass just the name"):
            v.In(list(schedule.DOMAINS)),
        v.Optional("brightness", description="Percent, 1 to 100. Only with turn_on, for a light, when the user named one"):
            v.Coerce(int),
    }


def _percent(state: State | None) -> int | None:
    value = state.attributes.get("brightness") if state and state.state == "on" else None
    return round(value / 255 * 100) if isinstance(value, (int, float)) else None


def _dimmable(state: State) -> bool:
    modes = state.attributes.get("supported_color_modes") or []
    return state.domain == "light" and any(m not in ("onoff", "unknown") for m in modes)


async def async_send(hass: HomeAssistant, action: str, entity_ids: list[str], names: list[str],
                     user_id: str) -> list[tuple[str, str]]:
    """Set the brightness: [(name, done / sent / failed / error)]."""
    percent = schedule.brightness_of(action)
    allowed = [e for e in entity_ids if (s := hass.states.get(e)) is not None and s.state != "unavailable"
               and async_should_expose(hass, "conversation", e)]
    failed = False
    if allowed:
        try:
            await hass.services.async_call("light", "turn_on", {"entity_id": allowed, "brightness_pct": percent},
                                           blocking=True, context=Context(user_id=user_id))
        except Exception as err:  # noqa: BLE001 - reported to the person
            failed = True
            _LOGGER.warning("WhatsApp: %s of %s failed: %s: %s", action, allowed, type(err).__name__, err)

    def there(entity_id: str) -> bool:
        now = _percent(hass.states.get(entity_id))
        return now is not None and abs(now - percent) <= TOLERANCE

    waited = 0.0
    while not failed and waited < CONFIRM_WAIT and not all(there(e) for e in allowed):
        await asyncio.sleep(0.5)
        waited += 0.5
    results = []
    for entity_id, name in zip(entity_ids, names):
        state = hass.states.get(entity_id)
        if entity_id not in allowed or failed:
            outcome = "error"
        elif there(entity_id):
            outcome = "done"
        else:  # it is on, but reports another brightness (or none): not confirmed
            outcome = "sent" if state is not None and state.state == "on" else "failed"
        results.append((name, outcome))
    return results


async def async_do(rt: Any, job: schedule.Job) -> str:
    """Carry it out now. Returns the one message for the chat: what the device really did."""
    try:
        if schedule.brightness_of(job.action) is None:
            results = await rt.scheduler.async_switch(job.action, job.entity_ids, job.names, job.user_id)
            return schedule.now_text(job.action, results, rt.t)
        results = await async_send(rt.scheduler.hass, job.action, job.entity_ids, job.names, job.user_id)
    except Exception:  # noqa: BLE001 - the person always gets an answer
        _LOGGER.exception("WhatsApp: %s of %s failed", job.action, job.entity_ids)
        results = [(name, "error") for name in job.names]
        if schedule.brightness_of(job.action) is None:
            return schedule.now_text(job.action, results, rt.t)
    return schedule.outcome_text(job.action, results, False, rt.t).replace("⏰ ", "")


async def tool_switch(hass: HomeAssistant, context: Context | None, args: dict[str, Any],
                      assistant: str = "conversation") -> dict:
    from . import scheduler as sched  # noqa: PLC0415 - scheduler.py imports this module

    return sched._logged("SwitchNow", args, await _tool(hass, context, args, assistant))  # noqa: SLF001


async def _tool(hass: HomeAssistant, context: Context | None, args: dict[str, Any], assistant: str) -> dict:
    from . import scheduler as sched  # noqa: PLC0415

    fail, clean = sched._fail, sched._clean  # noqa: SLF001
    who = sched._who(hass, context)  # noqa: SLF001
    if who is None:
        return fail("This tool is only available inside a WhatsApp conversation.")
    rt, sender, user_id = who
    action, percent = args["action"], args.get("brightness")
    name, area, domain = clean(args.get("name")), clean(args.get("area")), clean(args.get("domain"))
    if not name and not (domain and (area or domain == "light")):
        return fail("Nothing was done. Pass the device name, or an area together with a domain.")
    if percent is not None and action == "turn_off":
        percent = None  # some models send 0 for "not used"
    if percent is not None and not 1 <= percent <= 100:
        return fail("Nothing was done. brightness must be 1 to 100; to turn a light off use turn_off.")
    states, error = sched._match(hass, name, area, domain, assistant)  # noqa: SLF001
    if error:
        return fail(error)
    if any(s.entity_id in car.OWN_TOOL for s in states):
        return fail("Nothing was done. For the car AC use the CarClimate tool.")
    if not states or len(states) > schedule.MAX_TARGETS:
        return fail("Nothing was done. Too many devices match. Ask the user to name one device." if states else
                    f"Nothing was done. No matching device. This tool works for {sched.SUPPORTED}.")
    ent_reg = er.async_get(hass)
    if percent is not None:
        states = [s for s in states if s.domain == "light"]
        fixed = [s for s in states if s.state not in truth.NO_STATE and not _dimmable(s)]
        if not states or fixed:
            return fail("Nothing was done. The brightness of that device cannot be set. Tell the user.")
    names = [sched._display_name(ent_reg, s) for s in states]  # noqa: SLF001
    if all(s.state in truth.NO_STATE for s in states):
        return fail(f"{', '.join(names)} is not available now. Nothing was done. Tell the user.")
    now = time.time()
    job = schedule.Job(id=secrets.token_hex(6), sender=sender, user_id=user_id,
                       action=action if percent is None else f"{schedule.LIGHT}{percent}",
                       entity_ids=[s.entity_id for s in states], names=names, due=now, created=now, inline=True)
    if propose.captured.get() is not None:  # only asking yet
        rt.scheduler.async_run_now(job)
        return sched._ok("asking", devices=names)  # noqa: SLF001
    text = await async_do(rt, job)  # the person has just said yes to a question of the AI
    rt.results.setdefault(context.id, []).append(text)  # sent instead of the words of the AI
    return sched._ok(text, devices=names)  # noqa: SLF001
