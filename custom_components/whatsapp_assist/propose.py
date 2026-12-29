"""The yes/no question for what the bridge's own tools do, asked and carried out in code. Fork only.

The AI is needed once, to understand the request. Its tool call changes nothing: what it would do is captured here, the
bridge sends the question with ✅ / ❌ itself, and a yes is carried out without the AI (which may be overloaded by then).
Only for the bridge's own tools (schedules, shutters at a time, car, AC with settings, scripts at a time). What the
built-in tools do now is still confirmed by the AI's own question.
"""
from __future__ import annotations

from contextvars import ContextVar
from dataclasses import dataclass, field
import logging
import re
import secrets
import time
from typing import Any

from homeassistant.util import dt as dt_util

from . import schedule

_LOGGER = logging.getLogger(__name__)

ENABLED = True
YES, NO = "ask:yes:", "ask:no:"
VALID_SECONDS = 10 * 60  # an older question is not carried out any more

# While a tool call is only being understood: what it would have done. None = really do it.
captured: ContextVar[list | None] = ContextVar("whatsapp_assist_captured", default=None)

_NUMBER = re.compile(r"(?:ל|על|שנה ל|תשנה ל|to )?\s*-?\s*(\d{2})\s*(?:מעלות|°)?")
_AC = re.compile(r"(car:ac:|ac:[a-z_]*:)(\d{2}(?:\.5)?)?")


@dataclass
class Proposal:
    context_id: str  # the message that was being answered
    later: list[schedule.Job] = field(default_factory=list)
    now: list[schedule.Job] = field(default_factory=list)
    id: str = field(default_factory=lambda: secrets.token_hex(6))
    created: float = field(default_factory=lambda: time.time())
    latest: bool = True  # nothing else was written since: only then a typed "yes" or "24" belongs to this question


def is_word(text: str, word: str) -> bool:
    return text.strip(" .!").casefold() == word.casefold()


async def async_tool(run: Any, hass: Any, context: Any, args: dict, assistant: str) -> dict:
    """Run a tool of the bridge. Unless the person has just said yes, only capture what it would do."""
    from .scheduler import _ok, _who  # noqa: PLC0415 - scheduler.py imports this module

    who = _who(hass, context)
    if not ENABLED or who is None or context.id in who[0].confirmed:
        return await run(hass, context, args, assistant)
    rt, sender, _ = who
    jobs: list[tuple[str, schedule.Job]] = []
    token = captured.set(jobs)
    try:
        result = await run(hass, context, args, assistant)
    finally:
        captured.reset(token)
    if not result.get("success") or not jobs:
        return result
    proposal = rt.proposals.get(sender)
    if proposal is None or proposal.context_id != context.id:
        proposal = rt.proposals[sender] = Proposal(context.id)
    for kind, job in jobs:
        # the AI may call twice for the same thing; the last one counts
        ours = proposal.now if kind == "now" else proposal.later
        ours[:] = [j for j in ours if not j.same_target(job)] + [job]
    return _ok("Nothing was done or scheduled yet. The bridge itself is now asking the user to confirm this with yes/no "
               "buttons, and will carry it out after a yes. Do not ask and do not call the tool again; answer with one word.")


def question(hass: Any, proposal: Proposal, t: dict[str, str]) -> str:
    now = dt_util.now()
    lines = [t["ask_now"].format(what=schedule.what_text(j.action, j.names, t)) for j in proposal.now]
    lines += [t["ask_later"].format(what=schedule.what_text(j.action, j.names, t), time=schedule.when_text(
        dt_util.as_local(dt_util.utc_from_timestamp(j.due)), now, t)) for j in sorted(proposal.later, key=lambda j: j.due)]
    text = t["ask_one"].format(what=lines[0]) if len(lines) == 1 else t["ask_many"] + "\n" + "\n".join(f"• {x}" for x in lines)
    states = {n: hass.states.get(e) for j in proposal.now + proposal.later for e, n in zip(j.entity_ids, j.names)}
    if gone := [n for n, s in states.items() if s is None or s.state == "unavailable"]:
        text += "\n" + t["ask_unavailable"].format(name=", ".join(gone))
    if any(_with_degrees(j) for j in proposal.now + proposal.later):
        text += "\n" + t["ask_degrees"]
    return text


def buttons(proposal: Proposal, t: dict[str, str]) -> list[tuple[str, str]]:
    return [(YES + proposal.id, t["confirm_yes_btn"]), (NO + proposal.id, t["confirm_no_btn"])]


def _with_degrees(job: schedule.Job) -> bool:
    m = _AC.fullmatch(job.action)
    return bool(m and m[2])


def change_degrees(rt: Any, sender: str, text: str) -> Proposal | None:
    """"24" as the answer to a question about an AC: the same question with 24. None = it is not that."""
    proposal = rt.proposals.get(sender)
    m = _NUMBER.fullmatch(text.strip(" .!"))
    if proposal is None or not proposal.latest or m is None or time.time() - proposal.created > VALID_SECONDS:
        return None
    jobs = [j for j in proposal.now + proposal.later if _with_degrees(j)]
    degrees = int(m[1])
    if len(jobs) != 1 or not (17 <= degrees <= 33 if jobs[0].action.startswith("car:") else 16 <= degrees <= 30):
        return None
    jobs[0].action = _AC.fullmatch(jobs[0].action)[1] + str(degrees)
    proposal.id = secrets.token_hex(6)  # the buttons of the earlier question end here
    return proposal


async def async_answer(rt: Any, sender: str, yes: bool, reply: Any, proposal_id: str | None = None) -> None:
    """The person answered the question: do it, or drop it. reply(text) writes back."""
    text, start = await _decide(rt, sender, yes, proposal_id)
    if done := [j for j in start if j.inline]:  # on/off now: one message, with the result
        from . import switch_now  # noqa: PLC0415 - switch_now.py imports this module

        start = [j for j in start if not j.inline]
        text = "\n".join([x for x in [text] if x] + [await switch_now.async_do(rt, j) for j in done])
    try:
        await reply(text)
    except Exception:  # noqa: BLE001 - they said yes: it is done also when WhatsApp does not take the answer
        _LOGGER.exception("WhatsApp: could not answer a confirmation")
    for job in start:
        rt.scheduler.async_run_now(job)


async def _decide(rt: Any, sender: str, yes: bool, proposal_id: str | None) -> tuple[str, list[schedule.Job]]:
    t, proposal = rt.t, rt.proposals.get(sender)
    if proposal is None or (proposal_id and proposal.id != proposal_id):
        return t["ask_gone"], []
    rt.proposals.pop(sender)
    if not yes:
        return t["ask_no"], []
    now = time.time()
    if now - proposal.created > VALID_SECONDS:
        return t["ask_gone"], []
    if proposal.now:  # "now, for 20 minutes": the end is counted from the yes
        groups = {j.group for j in proposal.now if j.group}
        for job in proposal.later:
            if job.group in groups:
                job.due += now - proposal.created
    if any(j.due <= now for j in proposal.later):
        return t["ask_passed"], []
    book = rt.scheduler
    if len(book.pending(sender)) + len(proposal.later) > schedule.MAX_PENDING:
        return t["ask_full"], []
    lines = []
    for job in sorted(proposal.later, key=lambda j: j.due):
        await book.async_add(job)
        lines.append(schedule.set_text(job.action, job.names, schedule.when_text(
            dt_util.as_local(dt_util.utc_from_timestamp(job.due)), dt_util.now(), t), t))
    for job in proposal.now:
        job.due = job.created = now
        if not job.inline:
            lines.insert(0, t["now_sending"].format(what=schedule.what_text(job.action, job.names, t)))
    return "\n".join(lines), proposal.now
