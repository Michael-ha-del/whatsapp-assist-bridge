"""Shutters at a later time: one time, up to 24 hours ahead. Fork only. The spec is docs/SCHEDULE_SPEC.md.

Storage, timers and reports are those of scheduler.py; a shutter job is a job with the action "position:<0-100>".
Only shutters that are exposed to Assist: never a gate, a garage door or any other kind of cover.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
import logging
import secrets
import time
from typing import Any

from homeassistant.components.homeassistant.exposed_entities import async_should_expose
from homeassistant.core import Context, HomeAssistant, State
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from . import propose, schedule

_LOGGER = logging.getLogger(__name__)

KINDS = ("shutter", "blind", "shade", "curtain")
SET_POSITION = 4  # CoverEntityFeature.SET_POSITION
MOVE_WAIT = 90  # seconds, at most, for a shutter to reach its position
MOVE_STEP = 1
TOLERANCE = 2  # percent
JUST_PASSED = timedelta(minutes=30)
WORD = "תריס"

TOOL_SHUTTER = "whatsapp_assist__ScheduleShutter"
DESCRIPTION = (
    "Open, close or move a window shutter once, at a later time (up to 24 hours ahead). The user is asked to confirm by "
    "the bridge, not by you. Examples: 'close the living room shutter in an hour' -> position 0, delay_minutes 60. 'lower it to 20% at 21:00' -> position 20, at_time 21:00. For all the shutters pass "
    "all_shutters true and no name. The result gives the exact time. The user gets a message when it was carried out. "
    "GetScheduledActions lists these too and CancelScheduledActions cancels them. Never use it to move a shutter now."
)


def _allowed(hass: HomeAssistant, state: State | None, assistant: str) -> bool:
    return (state is not None and state.domain == "cover" and state.attributes.get("device_class") in KINDS
            and async_should_expose(hass, assistant, state.entity_id))


def match(hass: HomeAssistant, name: str | None, assistant: str = "conversation") -> tuple[list[State], list[str]]:
    """(the one shutter that is meant, or all of them without a name; else the closest names)."""
    from .scheduler import _all_names  # noqa: PLC0415 - scheduler.py imports this module

    states = [s for s in hass.states.async_all("cover") if _allowed(hass, s, assistant)]
    if not name:
        return states, []
    ent_reg = er.async_get(hass)
    known: dict[str, list[str]] = {}
    for state in states:
        names = _all_names(hass, ent_reg, state)
        # people say "תריס וטרינה סלון" for a shutter that is called "וטרינה סלון"
        known[state.entity_id] = names + [f"{WORD} {n}" for n in names if WORD not in n]
    entity_id, close = schedule.resolve_name(name, known)
    return [s for s in states if s.entity_id == entity_id], close


def _at(state: State | None, position: int, tolerance: int = 0) -> bool | None:
    """Is the shutter at this position? None = it does not say."""
    if state is None or state.state in ("unavailable", "unknown"):
        return None
    current = state.attributes.get("current_position")
    if isinstance(current, (int, float)):
        return abs(current - position) <= tolerance and state.state not in ("opening", "closing")
    if position in (0, 100) and state.state in ("open", "closed"):
        return state.state == ("closed" if position == 0 else "open")
    return None


async def async_move(hass: HomeAssistant, position: int, entity_ids: list[str], names: list[str],
                     user_id: str) -> list[tuple[str, str]]:
    """Move the shutters now and wait until they are there: [(name, done / already / sent / failed / error)]."""
    result: dict[str, str] = {}

    async def command(entity_id: str) -> None:
        state = hass.states.get(entity_id)
        # checked again now: it may have been removed, hidden from Assist or lost its power since
        if state is None or not _allowed(hass, state, "conversation") or state.state == "unavailable":
            result[entity_id] = "error"
            return
        if _at(state, position):
            result[entity_id] = "already"
            return
        data: dict[str, Any] = {"entity_id": entity_id}
        if int(state.attributes.get("supported_features") or 0) & SET_POSITION:
            service, data["position"] = "set_cover_position", position
        elif position in (0, 100):
            service = "close_cover" if position == 0 else "open_cover"
        else:
            result[entity_id] = "error"
            return
        try:
            await hass.services.async_call("cover", service, data, blocking=True, context=Context(user_id=user_id))
        except Exception as err:  # noqa: BLE001 - the other shutters still move
            _LOGGER.warning("WhatsApp: %s of %s raised %s: %s", service, entity_id, type(err).__name__, err)
            result[entity_id] = "error"

    await asyncio.gather(*(command(e) for e in entity_ids))
    moving = [e for e in entity_ids if e not in result]
    waited = 0
    while moving:
        for entity_id in list(moving):
            if _at(hass.states.get(entity_id), position, TOLERANCE):
                result[entity_id] = "done"
                moving.remove(entity_id)
        if not moving or waited >= MOVE_WAIT:
            break
        await asyncio.sleep(MOVE_STEP)
        waited += MOVE_STEP
    for entity_id in moving:
        state = hass.states.get(entity_id)
        there = _at(state, position, TOLERANCE)
        lost = state is None or state.state == "unavailable"
        result[entity_id] = "failed" if there is False or lost else "sent"
    return [(name, result[e]) for e, name in zip(entity_ids, names)]


def _when(args: dict[str, Any], now: datetime) -> datetime:
    due = schedule.parse_when(args.get("delay_minutes") or None, args.get("at_time"), now)
    if args.get("at_time") in (None, ""):
        return due
    tomorrow = due.date() > now.date()
    if args.get("tomorrow"):
        if not tomorrow:
            raise schedule.ScheduleError("That is more than 24 hours ahead, which is not possible. Tell the user.")
    elif tomorrow and now - (due - timedelta(days=1)) <= JUST_PASSED:
        # a confirmation that came after the time: never silently a day later
        raise schedule.ScheduleError("That time has just passed, so nothing was scheduled. Ask the user for a new time. "
                                     "Only if they really mean tomorrow, call again with tomorrow true.")
    return due


async def tool_shutter(hass: HomeAssistant, context: Context | None, args: dict[str, Any],
                       assistant: str = "conversation") -> dict:
    from . import scheduler as sched  # noqa: PLC0415 - scheduler.py imports this module

    return sched._logged("ScheduleShutter", args, await _schedule(hass, context, args, assistant))  # noqa: SLF001


async def _schedule(hass: HomeAssistant, context: Context | None, args: dict[str, Any], assistant: str) -> dict:
    from . import scheduler as sched  # noqa: PLC0415

    who = sched._who(hass, context)  # noqa: SLF001
    if who is None:
        return sched._fail("Scheduling is only available inside a WhatsApp conversation.")  # noqa: SLF001
    rt, sender, user_id = who
    fail = sched._fail  # noqa: SLF001
    name = str(args.get("name") or "").strip()
    if bool(name) == bool(args.get("all_shutters")):
        return fail("Pass either the name of one shutter or all_shutters true.")
    now = dt_util.now()
    try:
        due = _when(args, now)
    except schedule.ScheduleError as err:
        return fail(str(err))
    states, close = match(hass, name or None, assistant)
    if not states:
        return fail(f"No single shutter is meant by '{name}', so nothing was scheduled. "
                    + (f"The closest names are: {'; '.join(close)}. Ask the user which one they mean." if close else
                       "This tool works only for shutters that are exposed to the assistant. Tell the user."))
    ent_reg = er.async_get(hass)
    names = [sched._display_name(ent_reg, s) for s in states]  # noqa: SLF001
    job = schedule.Job(id=secrets.token_hex(6), sender=sender, user_id=user_id,
                       action=f"{schedule.MOVE}{args['position']}", entity_ids=[s.entity_id for s in states],
                       names=names, due=due.timestamp(), created=time.time())
    book = rt.scheduler
    if (len(book.pending(sender)) >= schedule.MAX_PENDING
            and not any(old.same_target(job) for old in book.jobs.values())):
        return fail("Too many actions are already scheduled. Cancel some first.")
    replaced = await book.async_add(job)
    when = schedule.when_text(due, now, rt.t)
    return sched._ok(schedule.set_text(job.action, names, when, rt.t), devices=names,  # noqa: SLF001
                     scheduled=[{"action": job.action, "devices": names, "time": when}],
                     replaced_earlier_schedule=replaced)


def tools() -> list:
    """The ScheduleShutter tool, for llm.py (only offered while a WhatsApp message is being answered)."""
    import probatio  # noqa: PLC0415

    from homeassistant.helpers.llm import LLMContext, Tool, ToolInput, ToolResult  # noqa: PLC0415

    class ScheduleShutterTool(Tool):
        name = TOOL_SHUTTER
        title = "Schedule moving a shutter"
        description = DESCRIPTION
        integration = "whatsapp_assist"
        parameters = probatio.Schema({
            probatio.Optional("name", description="Name of the shutter, exactly as in the overview of the devices"): str,
            probatio.Optional("all_shutters", description="true = all the shutters, instead of name"): bool,
            probatio.Required("position", description="0 = closed, 100 = open, or the percentage that was asked for"):
                probatio.All(probatio.Coerce(int), probatio.Range(min=0, max=100)),
            probatio.Optional("at_time", description="24-hour clock time HH:MM, when the user named one"): str,
            probatio.Optional("delay_minutes", description="Minutes from now, only instead of at_time"):
                probatio.Coerce(float),
            probatio.Optional("tomorrow", description="true only when the user meant tomorrow at that time"): bool,
        })

        async def async_call(self, hass: HomeAssistant, tool_input: ToolInput, llm_context: LLMContext) -> ToolResult:
            try:
                args = self.parameters(dict(tool_input.tool_args or {}))
            except Exception as err:  # noqa: BLE001 - tell the AI what was wrong instead of failing the whole turn
                return ToolResult(data={"success": False, "error": f"Invalid arguments: {err}"}, error=True)
            data = await propose.async_tool(tool_shutter, hass, llm_context.context, args, llm_context.assistant)
            return ToolResult(data=data, error=not data.get("success"))

    return [ScheduleShutterTool()]


def make_tool(short_name: str, tool_title: str, about: str, fields: dict, run: Any) -> Any:
    """A tool of the bridge for llm.py. run(hass, context, args, assistant) -> the answer for the AI."""
    import probatio  # noqa: PLC0415

    from homeassistant.helpers.llm import LLMContext, Tool, ToolInput, ToolResult  # noqa: PLC0415

    class BridgeTool(Tool):
        name = f"whatsapp_assist__{short_name}"
        title = tool_title
        description = about
        integration = "whatsapp_assist"
        parameters = probatio.Schema(fields)

        async def async_call(self, hass: HomeAssistant, tool_input: ToolInput, llm_context: LLMContext) -> ToolResult:
            try:
                args = self.parameters(dict(tool_input.tool_args or {}))
            except Exception as err:  # noqa: BLE001 - tell the AI what was wrong instead of failing the whole turn
                return ToolResult(data={"success": False, "error": f"Invalid arguments: {err}"}, error=True)
            data = await propose.async_tool(run, hass, llm_context.context, args, llm_context.assistant)
            return ToolResult(data=data, error=not data.get("success"))

    return BridgeTool()
