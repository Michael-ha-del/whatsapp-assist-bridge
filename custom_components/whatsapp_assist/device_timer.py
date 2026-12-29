"""One timer per device: "on for 40 minutes" ends with the timer the Home Assistant cards show. Fork only.

The ACs at home have a timer helper (the dial of the AC window), the lights have one too (the window of the lamp) and
the boiler has the timer of its Switcher. When the bridge turned one of them on for a while, it starts that timer and does not turn the device off itself any more. Its job
stays in the list, only to follow the timer: moved on the card = moved here, cancelled or turned off by hand = gone
without a word, ended = the usual report. When the timer could not be started the job stays the bridge's own, as before.
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import TYPE_CHECKING, Any

from homeassistant.core import Context, Event, callback
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.util import dt as dt_util

from . import schedule

if TYPE_CHECKING:
    from .scheduler import Scheduler

_LOGGER = logging.getLogger(__name__)

WANTED, HELD = "wanted", "held"  # Job.native: may be handed over / the timer of the device ends it
AC_KEYS = {
    "climate.ac_master_bedroom": "master_bedroom",
    "climate.ac_mamad": "mamad",
    "climate.ac_saloon_tadiran_3_5": "saloon",
    "climate.ac_kitchen": "kitchen",
    "climate.ac_computer_room_f1": "computer_room_f1",
    "climate.ac_right_room_f1": "right_room_f1",
}
AC_SCRIPT = "ac_off_in"
LIGHT_TIMERS = {  # the automation light_timers of Home Assistant turns the lamp off, and cancels the timer when it is off
    "light.kitchen_led": "timer.light_timer_kitchen",
    "light.hallway_ceiling": "timer.light_timer_hallway",
    "light.hallway_ceiling_nightlight": "timer.light_timer_hallway",
}
# One lamp, two lights: while its night light is on, the lamp itself says "off" and ignores turn_off.
NIGHT_LIGHT = {"light.hallway_ceiling": "light.hallway_ceiling_nightlight"}
BOILER, BOILER_SCRIPT, BOILER_MAX = "switch.boiler", "boiler_on_for", 60
BOILER_RUNNING, BOILER_LEFT = "binary_sensor.boiler_running", "sensor.boiler_time_left"
BOILER_SLACK = 3 * 60  # its time left is in whole minutes and is read every 30 seconds
OFF_WAIT = 90  # seconds for an AC to report that it is off after its timer ended


def supported(entity_ids: list[str]) -> bool:
    return len(entity_ids) == 1 and (entity_ids[0] in AC_KEYS or entity_ids[0] in LIGHT_TIMERS
                                     or entity_ids[0] == BOILER)


def _timer(entity_id: str) -> str:
    if entity_id in LIGHT_TIMERS:
        return LIGHT_TIMERS[entity_id]
    return f"timer.ac_timer_{AC_KEYS[entity_id]}"


def _same_timer(one: schedule.Job, other: schedule.Job) -> bool:
    lights = [LIGHT_TIMERS.get(job.entity_ids[0]) for job in (one, other)]
    return one.entity_ids == other.entity_ids or (lights[0] is not None and lights[0] == lights[1])


def lamp_on(hass: Any, entity_id: str) -> bool:
    """A light is on, also when only the night light of the same lamp is."""
    return any((s := hass.states.get(e)) is not None and s.state == "on"
               for e in (entity_id, NIGHT_LIGHT.get(entity_id)) if e)


def _minutes(due: float) -> int:
    return max(1, round((due - time.time()) / 60))


async def _start(book: Scheduler, job: schedule.Job) -> bool:
    """Start (or move) the timer of the device so that it ends at job.due. True = it is running."""
    hass, entity_id, minutes = book.hass, job.entity_ids[0], _minutes(job.due)
    if entity_id in LIGHT_TIMERS:
        return await _start_light(book, job)
    if entity_id == BOILER:
        if minutes > BOILER_MAX or not hass.services.has_service("script", BOILER_SCRIPT):
            return False
        script, data = BOILER_SCRIPT, {"minutes": minutes}
    else:
        if hass.states.get(_timer(entity_id)) is None or not hass.services.has_service("script", AC_SCRIPT):
            return False
        script, data = AC_SCRIPT, {
            "climate_entity": entity_id, "timer_entity": _timer(entity_id),
            "direction_entity": f"input_select.ac_timer_dir_{AC_KEYS[entity_id]}", "minutes": minutes}
    try:
        await hass.services.async_call("script", script, data, blocking=True, context=Context(user_id=job.user_id))
    except Exception as err:  # noqa: BLE001 - the bridge ends it itself then
        _LOGGER.warning("WhatsApp: the timer of %s was not started: %s: %s", entity_id, type(err).__name__, err)
        return False
    if entity_id == BOILER:
        return True
    timer = hass.states.get(_timer(entity_id))
    return timer is not None and timer.state == "active"


async def _start_light(book: Scheduler, job: schedule.Job) -> bool:
    hass, timer_id = book.hass, _timer(job.entity_ids[0])
    if hass.states.get(timer_id) is None:
        return False
    try:
        await hass.services.async_call("timer", "start", {
            "entity_id": timer_id, "duration": max(1, round(job.due - time.time()))},
            blocking=True, context=Context(user_id=job.user_id))
    except Exception as err:  # noqa: BLE001 - the bridge ends it itself then
        _LOGGER.warning("WhatsApp: %s was not started: %s: %s", timer_id, type(err).__name__, err)
        return False
    timer = hass.states.get(timer_id)
    return timer is not None and timer.state == "active"


async def async_hand_over(book: Scheduler, job: schedule.Job) -> bool:
    """The device is on: let its own timer end it."""
    if job.native != WANTED or job.id not in book.jobs or not supported(job.entity_ids):
        return False
    if not job.closing and not _is_on(book, job.entity_ids[0]):  # only "turn it off in N minutes": never turn it on for that
        return False
    if not await _start(book, job):
        return False
    if job.id not in book.jobs:  # cancelled in the meantime
        await _stop(book, job)
        return False
    for old in list(book.jobs.values()):  # one device, one timer: also when somebody else asked before
        if old is not job and old.native == HELD and _same_timer(old, job):
            book.forget(old)
    job.native = HELD
    book.arm(job)
    await book.save()
    return True


async def _stop(book: Scheduler, job: schedule.Job) -> None:
    """Cancelled in the chat: the device stays on. The boiler still has the automatic shutdown of its Switcher."""
    entity_id = job.entity_ids[0]
    domain, service, target = (("switch", "turn_on", BOILER) if entity_id == BOILER
                               else ("timer", "cancel", _timer(entity_id)))
    try:
        await book.hass.services.async_call(domain, service, {"entity_id": target}, blocking=True,
                                            context=Context(user_id=job.user_id))
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning("WhatsApp: the timer of %s was not cancelled: %s: %s", entity_id, type(err).__name__, err)


async def async_release(book: Scheduler, jobs: list[schedule.Job]) -> None:
    for job in jobs:
        if job.native == HELD:
            await _stop(book, job)


async def async_moved(book: Scheduler, job: schedule.Job) -> None:
    """Moved in the chat ("postpone 2 by half an hour"): move the timer too, or end it here when it cannot."""
    if job.native != HELD or await _start(book, job):
        return
    await _stop(book, job)
    job.native = ""
    book.arm(job)


@callback
def async_follow(book: Scheduler, job: schedule.Job) -> Any:
    """Follow the timer of the device. Returns the function that stops it."""
    entity_id = job.entity_ids[0]
    watched = [BOILER_RUNNING, BOILER_LEFT] if entity_id == BOILER else [_timer(entity_id)]

    @callback
    def changed(_event: Event) -> None:
        async_sync(book, job)

    return async_track_state_change_event(book.hass, watched, changed)


@callback
def async_sync(book: Scheduler, job: schedule.Job) -> None:
    if book.jobs.get(job.id) is not job or job.native != HELD:
        return
    state = book.hass.states.get
    if job.entity_ids[0] == BOILER:
        running, left = state(BOILER_RUNNING), state(BOILER_LEFT)
        if running is None or running.state not in ("on", "off"):
            return
        if running.state == "off":
            _over(book, job, job.due - time.time() <= BOILER_SLACK)
            return
        try:
            due = time.time() + float(left.state) * 60
        except (AttributeError, ValueError):
            return
        if float(left.state) > 0 and abs(due - job.due) > BOILER_SLACK:
            _move(book, job, due)
        return
    timer = state(_timer(job.entity_ids[0]))
    if timer is None or timer.state in ("unavailable", "unknown"):
        return
    if timer.state == "active":
        end = dt_util.parse_datetime(str(timer.attributes.get("finishes_at")))
        if end is not None and abs(end.timestamp() - job.due) > 1:
            _move(book, job, end.timestamp())
    elif timer.state == "idle":
        _over(book, job, timer.attributes.get("last_transition") == "finished")


@callback
def _move(book: Scheduler, job: schedule.Job, due: float) -> None:
    job.due = due
    book.hass.async_create_task(book.save())


@callback
def _over(book: Scheduler, job: schedule.Job, ended: bool) -> None:
    book.forget(job)
    book.hass.async_create_task(_report(book, job) if ended else book.save())


async def _report(book: Scheduler, job: schedule.Job) -> None:
    """The timer ended. Home Assistant turns the device off and keeps trying; here only the message."""
    entity_id, waited = job.entity_ids[0], 0
    while waited < OFF_WAIT and _is_on(book, entity_id):
        await asyncio.sleep(1)
        waited += 1
    state = book.hass.states.get(BOILER_RUNNING if entity_id == BOILER else entity_id)
    await book.report_end(job, state is not None and state.state == "off" and not _is_on(book, entity_id))


def _is_on(book: Scheduler, entity_id: str) -> bool:
    if entity_id in LIGHT_TIMERS:
        return lamp_on(book.hass, entity_id)
    state = book.hass.states.get(BOILER_RUNNING if entity_id == BOILER else entity_id)
    return state is not None and state.state not in ("off", "unavailable", "unknown")
