"""Turn on an AC at home with a mode and/or a temperature, later or for a while. Fork only (docs/SCHEDULE_SPEC.md).

Without a mode and a temperature the general ScheduleAction tool does it: the AC then starts as it was last used.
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
from homeassistant.util import dt as dt_util

from . import car, device_timer, schedule

_LOGGER = logging.getLogger(__name__)
CONFIRM_WAIT = 15  # seconds, at most, for the AC to report the new state

DESCRIPTION = (
    "Turn on an AC at home with a mode and/or a temperature, at a later time, for a limited time, or both. The user "
    "is asked to confirm by the bridge, not by you. Examples: 'living room AC on heat 24 in an hour' -> mode heat, "
    "temperature 24, delay_minutes 60. 'on cool 22 at 20:00 for two hours' -> also for_minutes 120: it is turned off by itself at the end. "
    "Without a mode and a temperature use ScheduleAction. Not for the car."
)


def _states(hass: HomeAssistant, assistant: str) -> list[State]:
    return [s for s in hass.states.async_all("climate")
            if s.entity_id != car.CLIMATE and async_should_expose(hass, assistant, s.entity_id)]


async def async_send(hass: HomeAssistant, action: str, entity_ids: list[str], names: list[str],
                     user_id: str) -> list[tuple[str, str]]:
    """Turn the AC on with these settings: [(name, done / sent / failed / error)]."""
    _, mode, temp = action.split(":")
    results = []
    for entity_id, name in zip(entity_ids, names):
        state = hass.states.get(entity_id)
        if state is None or state.state == "unavailable" or not async_should_expose(hass, "conversation", entity_id):
            results.append((name, "error"))
            continue
        calls = [("set_hvac_mode", {"hvac_mode": mode}) if mode else ("turn_on", {})]
        if temp:
            calls.append(("set_temperature", {"temperature": float(temp)}))
        try:
            for service, data in calls:
                await hass.services.async_call("climate", service, {"entity_id": entity_id, **data}, blocking=True,
                                               context=Context(user_id=user_id))
        except Exception as err:  # noqa: BLE001 - reported to the person
            _LOGGER.warning("WhatsApp: %s of %s failed: %s: %s", action, entity_id, type(err).__name__, err)
            results.append((name, "error"))
            continue
        waited = 0
        while not (there := _there(hass.states.get(entity_id), mode, temp)) and waited < CONFIRM_WAIT:
            await asyncio.sleep(1)
            waited += 1
        now = hass.states.get(entity_id)
        results.append((name, "done" if there else "failed" if now and now.state == "off" else "sent"))
    return results


def _there(state: State | None, mode: str, temp: str) -> bool:
    if state is None or state.state in ("off", "unavailable", "unknown") or (mode and state.state != mode):
        return False
    return not temp or state.attributes.get("temperature") == float(temp)


async def tool_ac(hass: HomeAssistant, context: Context | None, args: dict[str, Any],
                  assistant: str = "conversation") -> dict:
    from . import scheduler as sched  # noqa: PLC0415 - scheduler.py imports this module

    return sched._logged("ScheduleAC", args, await _tool(hass, context, args, assistant))  # noqa: SLF001


async def _tool(hass: HomeAssistant, context: Context | None, args: dict[str, Any], assistant: str) -> dict:
    from . import covers, scheduler as sched  # noqa: PLC0415

    fail = sched._fail  # noqa: SLF001
    who = sched._who(hass, context)  # noqa: SLF001
    if who is None:
        return fail("Scheduling is only available inside a WhatsApp conversation.")
    rt, sender, user_id = who
    ent_reg = er.async_get(hass)
    states = {s.entity_id: s for s in _states(hass, assistant)}
    known = {}
    for entity_id, state in states.items():
        names = sched._all_names(hass, ent_reg, state)  # noqa: SLF001
        known[entity_id] = names + [f"{word} {n}" for n in names for word in ("מזגן", "ac")]
    entity_id, close = schedule.resolve_name(args["name"], known)
    if entity_id is None:
        return fail(f"No single AC is meant by '{args['name']}', so nothing was scheduled. "
                    + (f"The closest are: {'; '.join(close)}. Ask the user which one." if close else "Tell the user."))
    state = states[entity_id]
    mode, temp = args.get("mode") or "", args.get("temperature")
    if mode and mode not in (state.attributes.get("hvac_modes") or []):
        return fail(f"This AC has no mode {mode}. Nothing was scheduled.")
    if temp is not None:
        low, high = state.attributes.get("min_temp", 16), state.attributes.get("max_temp", 30)
        if not low <= temp <= high or temp % 0.5:
            return fail(f"The temperature of this AC must be {low} to {high}. Nothing was scheduled. Ask the user.")
    if not mode and temp is None:
        return fail("Nothing was scheduled. Without a mode and a temperature use ScheduleAction.")
    now = dt_util.now()
    later = args.get("at_time") or args.get("delay_minutes")
    try:
        start = covers._when(args, now) if later else now  # noqa: SLF001
        end = None
        if args.get("for_minutes") or args.get("until_time"):
            _, end = schedule.plan(None, None, args.get("for_minutes"), args.get("until_time"), start)
        elif not later:
            return fail("Pass at_time, or how long it should be on. To turn it on now without an end use the usual tools.")
    except schedule.ScheduleError as err:
        return fail(str(err))
    name = sched._display_name(ent_reg, state)  # noqa: SLF001
    if not any(word in name.casefold() for word in ("מזגן", "ac ", " ac")):
        name = rt.t["ac_name"].format(name=name)
    group = secrets.token_hex(6)
    job = schedule.Job(id=secrets.token_hex(6), sender=sender, user_id=user_id,
                       action=f"ac:{mode}:{'' if temp is None else f'{temp:g}'}", entity_ids=[entity_id], names=[name],
                       due=start.timestamp(), created=time.time(), group=group)
    off = end and schedule.Job(id=secrets.token_hex(6), sender=sender, user_id=user_id, action="turn_off",
                               entity_ids=[entity_id], names=[name], due=end.timestamp(), created=time.time(),
                               closing=True, group=group,
                               native=device_timer.WANTED if device_timer.supported([entity_id]) else "")
    if later:
        result = await sched.async_book(rt, job, now)
        if not result["success"] or not off:
            return result
    else:
        result = sched._ok(rt.t["now_sending"].format(what=schedule.what_text(job.action, job.names, rt.t)),  # noqa: SLF001
                           devices=[name], scheduled=[])
    ending = await sched.async_book(rt, off, now)
    if not ending["success"]:  # never on without the end that was asked for
        await rt.scheduler.async_cancel([job])
        return ending
    if not later:
        rt.scheduler.async_run_now(job)
    result["result"]["message"] += "\n" + ending["result"]["message"]
    result["scheduled"] += ending["scheduled"]
    return result


def tools() -> list:
    """The ScheduleAC tool, for llm.py (only offered while a WhatsApp message is being answered)."""
    import probatio  # noqa: PLC0415

    from .covers import make_tool  # noqa: PLC0415

    return [make_tool("ScheduleAC", "Schedule a home AC with settings", DESCRIPTION, {
        probatio.Required("name", description="Name of the AC, exactly as in the overview of the devices"): str,
        probatio.Optional("mode", description="Only when the user named a mode"):
            probatio.In(["cool", "heat", "auto", "dry", "fan_only"]),
        probatio.Optional("temperature", description="Only when the user named a temperature"): probatio.Coerce(float),
        probatio.Optional("at_time", description="24-hour clock time HH:MM, when the user named one"): str,
        probatio.Optional("delay_minutes", description="Minutes from now, only instead of at_time"): probatio.Coerce(float),
        probatio.Optional("for_minutes", description="How many minutes it stays on"): probatio.Coerce(float),
        probatio.Optional("until_time", description="Clock time HH:MM at which it is turned off"): str,
        probatio.Optional("tomorrow", description="true only when the user meant tomorrow at that time"): bool,
    }, tool_ac)]
