"""The car's AC and seat heating, now or once at a later time. Fork only. The spec is docs/SCHEDULE_SPEC.md.

The temperature is always sent explicitly, in the same order as the car card on the dashboard does it, because the
car integration otherwise starts with a value of its own. Its actions fail when the car did not confirm the command,
so an action that did not fail was confirmed by the car.
"""
from __future__ import annotations

import asyncio
import logging
import secrets
import time
from typing import Any

from homeassistant.components.homeassistant.exposed_entities import async_should_expose
from homeassistant.core import Context, HomeAssistant
from homeassistant.util import dt as dt_util

from . import propose, schedule

_LOGGER = logging.getLogger(__name__)

CLIMATE = "climate.byd_atto_3_climate"
SEATS = {"driver": "select.byd_atto_3_driver_seat_heating", "passenger": "select.byd_atto_3_passenger_seat_heating"}
TARGET = "input_number.byd_ac_target"  # the temperature on the car card
OWN_TOOL = (CLIMATE, "switch.byd_atto_3_a_c_on")  # not for the general on/off scheduling: it knows no temperature
LOW, HIGH = 17, 33
SEND_TIMEOUT = 120  # seconds for one command

DESCRIPTION = (
    "Turn the car's AC or seat heating on or off, now or once at a later time (up to 24 hours ahead). The user is "
    "asked to confirm by the bridge, not by you. temperature only when the user named one; without it the one on the car card "
    "is used. Without at_time and delay_minutes it is sent now. Examples: 'turn on the car AC' -> ac_on. 'car AC at 24 in 10 "
    "minutes' -> ac_on, temperature 24, delay_minutes 10. 'heat the seat in an hour' -> seat_heat_on, delay_minutes 60. The user gets a message when the car confirms or fails. "
    "GetScheduledActions lists what is scheduled and CancelScheduledActions cancels it."
)


def _degrees(value: object) -> int | None:
    try:
        degrees = round(float(value))  # type: ignore[arg-type]
    except (TypeError, ValueError, OverflowError):
        return None
    return degrees if LOW <= degrees <= HIGH else None


def card_temperature(hass: HomeAssistant) -> int | None:
    """The temperature that is set on the car card."""
    state = hass.states.get(TARGET)
    return _degrees(state.state) if state else None


def _available(hass: HomeAssistant, assistant: str = "conversation") -> bool:
    return hass.states.get(CLIMATE) is not None and async_should_expose(hass, assistant, CLIMATE)


def prompt(hass: HomeAssistant, t: dict[str, str]) -> str:
    temp = card_temperature(hass)
    return t["prompt_car"].format(temp="?" if temp is None else temp) if _available(hass) else ""


async def async_send(hass: HomeAssistant, action: str, entity_ids: list[str], names: list[str],
                     user_id: str) -> list[tuple[str, str]]:
    """Send one command to the car and wait for its confirmation: [(name, done / error)]."""
    _, what, *value = action.split(":")
    results = []
    # one command at a time: AC and seat heating are often asked for together
    async with hass.data.setdefault("whatsapp_assist_car", asyncio.Lock()):
        for entity_id, name in zip(entity_ids, names):
            if what == "ac":
                calls = [("climate", "set_temperature", {"temperature": int(value[0])}),
                         ("climate", "set_hvac_mode", {"hvac_mode": "heat_cool"})]
            elif what == "ac_off":
                calls = [("climate", "set_hvac_mode", {"hvac_mode": "off"})]
            else:
                calls = [("select", "select_option", {"option": value[0]})]
            state = hass.states.get(entity_id)
            ok = state is not None and state.state != "unavailable" and _available(hass)
            try:
                for domain, service, data in calls if ok else []:
                    await asyncio.wait_for(hass.services.async_call(
                        domain, service, {"entity_id": entity_id, **data}, blocking=True,
                        context=Context(user_id=user_id)), SEND_TIMEOUT)
            except Exception as err:  # noqa: BLE001 - reported to the person
                ok = False
                _LOGGER.warning("WhatsApp: %s of %s failed: %s: %s", action, entity_id, type(err).__name__, err)
            results.append((name, "done" if ok else "error"))
    return results


async def tool_car(hass: HomeAssistant, context: Context | None, args: dict[str, Any],
                   assistant: str = "conversation") -> dict:
    from . import scheduler as sched  # noqa: PLC0415 - scheduler.py imports this module

    return sched._logged("CarClimate", args, await _tool(hass, context, args, assistant))  # noqa: SLF001


async def _tool(hass: HomeAssistant, context: Context | None, args: dict[str, Any], assistant: str) -> dict:
    from . import covers, scheduler as sched  # noqa: PLC0415

    fail = sched._fail  # noqa: SLF001
    who = sched._who(hass, context)  # noqa: SLF001
    if who is None:
        return fail("This is only available inside a WhatsApp conversation.")
    rt, sender, user_id = who
    if not _available(hass, assistant):
        return fail("The car is not available to the assistant. Tell the user.")
    asked = args["action"]
    if asked == "ac_on":
        # what the question names is what is sent, so without a number the one on the car card can be used
        asking = propose.captured.get() is not None and args.get("temperature") is None
        temp = card_temperature(hass) if asking else _degrees(args.get("temperature"))
        if temp is None:
            return fail(f"Nothing was sent. temperature must be {LOW} to {HIGH}. On the car card it is "
                        f"{card_temperature(hass) or 'unknown'}. Ask the user to confirm a temperature.")
        action = f"car:ac:{temp}"
    elif asked == "ac_off":
        action = "car:ac_off"
    else:
        action = f"car:seat:{'off' if asked == 'seat_heat_off' else args.get('level') or 'high'}"
    if asked.startswith("ac"):
        entity_ids, names = [CLIMATE], [rt.t["car_ac"]]
    else:
        seat = args.get("seat") or "driver"
        seats = [seat] if seat in SEATS else list(SEATS)
        entity_ids, names = [SEATS[s] for s in seats], [rt.t[f"car_{s}"] for s in seats]
    job = schedule.Job(id=secrets.token_hex(6), sender=sender, user_id=user_id, action=action, entity_ids=entity_ids,
                       names=names, due=time.time(), created=time.time())
    book = rt.scheduler
    what = schedule.what_text(action, names, rt.t)
    if not args.get("at_time") and not args.get("delay_minutes"):
        book.async_run_now(job)
        return sched._ok(rt.t["sched_car_now"].format(what=what), devices=names)  # noqa: SLF001
    now = dt_util.now()
    try:
        due = covers._when(args, now)  # noqa: SLF001
    except schedule.ScheduleError as err:
        return fail(str(err))
    job.due = due.timestamp()
    if (len(book.pending(sender)) >= schedule.MAX_PENDING
            and not any(old.same_target(job) for old in book.jobs.values())):
        return fail("Too many actions are already scheduled. Cancel some first.")
    replaced = await book.async_add(job)
    when = schedule.when_text(due, now, rt.t)
    return sched._ok(schedule.set_text(action, names, when, rt.t), devices=names,  # noqa: SLF001
                     scheduled=[{"action": action, "devices": names, "time": when}],
                     replaced_earlier_schedule=replaced)


def tools() -> list:
    """The CarClimate tool, for llm.py (only offered while a WhatsApp message is being answered)."""
    import probatio  # noqa: PLC0415

    from homeassistant.helpers.llm import LLMContext, Tool, ToolInput, ToolResult  # noqa: PLC0415

    class CarClimateTool(Tool):
        name = "whatsapp_assist__CarClimate"
        title = "Car AC and seat heating"
        description = DESCRIPTION
        integration = "whatsapp_assist"
        parameters = probatio.Schema({
            probatio.Required("action"): probatio.In(["ac_on", "ac_off", "seat_heat_on", "seat_heat_off"]),
            probatio.Optional("temperature", description="Only for ac_on and only when the user named one: 17 to 33"):
                probatio.Coerce(int),
            probatio.Optional("seat", description="Only for seat heating. Default: driver"):
                probatio.In(["driver", "passenger", "both"]),
            probatio.Optional("level", description="Only for seat_heat_on. Default: high"): probatio.In(["high", "low"]),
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
            data = await propose.async_tool(tool_car, hass, llm_context.context, args, llm_context.assistant)
            return ToolResult(data=data, error=not data.get("success"))

    return [CarClimateTool()]
