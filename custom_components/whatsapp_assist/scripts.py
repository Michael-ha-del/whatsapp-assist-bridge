"""Run a Home Assistant script once at a later time. Fork only. The spec is docs/SCHEDULE_SPEC.md.

Only scripts that are exposed to Assist and that need no input. The report says that the script ran without an error,
not what the devices did.
"""
from __future__ import annotations

import asyncio
import logging
import secrets
import time
from typing import Any

from homeassistant.components.homeassistant.exposed_entities import async_should_expose
from homeassistant.core import Context, HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.service import async_get_all_descriptions
from homeassistant.util import dt as dt_util

from . import schedule

_LOGGER = logging.getLogger(__name__)
RUN_WAIT = 60  # seconds; a script that takes longer goes on, and is reported as still running

DESCRIPTION = (
    "Run a script (for example night mode) once at a later time, up to 24 hours ahead. Only after the user confirmed the "
    "script and the clock time. Example: 'night mode in an hour', confirmed for 19:07 -> name night mode, at_time 19:07. "
    "The user gets a message when it ran. GetScheduledActions lists it and CancelScheduledActions cancels it. "
    "Never use it to run a script now."
)


async def async_send(hass: HomeAssistant, action: str, entity_ids: list[str], names: list[str],
                     user_id: str) -> list[tuple[str, str]]:
    """Run the scripts: [(name, done / sent (still running) / error)]."""
    results = []
    for entity_id, name in zip(entity_ids, names):
        state = hass.states.get(entity_id)
        if state is None or state.state == "unavailable" or not async_should_expose(hass, "conversation", entity_id):
            results.append((name, "error"))
            continue
        # by its unique id, like the script's own action; not cancelled when the wait is over
        entry = er.async_get(hass).async_get(entity_id)
        service = entry.unique_id if entry and hass.services.has_service("script", entry.unique_id) else (
            entity_id.split(".", 1)[1])
        run = hass.async_create_background_task(hass.services.async_call(
            "script", service, {}, blocking=True, context=Context(user_id=user_id)), f"whatsapp {entity_id}")
        await asyncio.wait({run}, timeout=RUN_WAIT)
        if not run.done():
            run.add_done_callback(lambda task: task.cancelled() or task.exception())  # its error is in the script's trace
            results.append((name, "sent"))
        elif run.exception() is not None:
            _LOGGER.warning("WhatsApp: %s failed: %s", entity_id, run.exception())
            results.append((name, "error"))
        else:
            results.append((name, "done"))
    return results


async def tool_script(hass: HomeAssistant, context: Context | None, args: dict[str, Any],
                      assistant: str = "conversation") -> dict:
    from . import scheduler as sched  # noqa: PLC0415 - scheduler.py imports this module

    return sched._logged("ScheduleScript", args, await _tool(hass, context, args, assistant))  # noqa: SLF001


async def _tool(hass: HomeAssistant, context: Context | None, args: dict[str, Any], assistant: str) -> dict:
    from . import covers, scheduler as sched  # noqa: PLC0415

    who = sched._who(hass, context)  # noqa: SLF001
    if who is None:
        return sched._fail("Scheduling is only available inside a WhatsApp conversation.")  # noqa: SLF001
    rt, sender, user_id = who
    now = dt_util.now()
    try:
        due = covers._when(args, now)  # noqa: SLF001
    except schedule.ScheduleError as err:
        return sched._fail(str(err))  # noqa: SLF001
    ent_reg = er.async_get(hass)
    states = {s.entity_id: s for s in hass.states.async_all("script") if async_should_expose(hass, assistant, s.entity_id)}
    entity_id, close = schedule.resolve_name(
        args["name"], {e: sched._all_names(hass, ent_reg, s) for e, s in states.items()})  # noqa: SLF001
    if entity_id is None:
        return sched._fail(f"No single script is meant by '{args['name']}', so nothing was scheduled. "  # noqa: SLF001
                           + (f"The closest are: {'; '.join(close)}. Ask the user which one." if close else
                              "Only scripts that are exposed to the assistant can be scheduled. Tell the user."))
    entry = ent_reg.async_get(entity_id)
    about = (await async_get_all_descriptions(hass)).get("script", {})
    fields = (about.get(entry.unique_id if entry else "") or about.get(entity_id.split(".", 1)[1]) or {}).get("fields")
    if fields:
        return sched._fail("That script needs details, so it cannot be scheduled here and nothing was scheduled. For "  # noqa: SLF001
                           "turning a device on for a while use ScheduleAction.")
    name = sched._display_name(ent_reg, states[entity_id])  # noqa: SLF001
    return await sched.async_book(rt, schedule.Job(
        id=secrets.token_hex(6), sender=sender, user_id=user_id, action=schedule.SCRIPT, entity_ids=[entity_id],
        names=[name], due=due.timestamp(), created=time.time()), now)


def tools() -> list:
    """The ScheduleScript tool, for llm.py (only offered while a WhatsApp message is being answered)."""
    import probatio  # noqa: PLC0415

    from .covers import make_tool  # noqa: PLC0415

    return [make_tool("ScheduleScript", "Schedule a script", DESCRIPTION, {
        probatio.Required("name", description="Name of the script"): str,
        probatio.Optional("at_time", description="24-hour clock time HH:MM, the one the user confirmed"): str,
        probatio.Optional("delay_minutes", description="Minutes from now, only instead of at_time"): probatio.Coerce(float),
        probatio.Optional("tomorrow", description="true only when the user meant tomorrow at that time"): bool,
    }, tool_script)]
