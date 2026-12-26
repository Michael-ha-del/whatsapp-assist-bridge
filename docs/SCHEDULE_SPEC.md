# One-time scheduled commands — approved spec (26/12/2026)

Status: approved by Michael. Do not re-ask these decisions. Any design move that is not written here needs his approval.

## Chapters
1. **Shutters, and reports after a power cut** — built in 1.4.0.6 (`covers.py`, hooks in `scheduler.py`).
2. **The car: AC and seat heating, now or later** — built in 1.4.0.7 (`car.py`).
3. **Scripts** — not built. Any script that is exposed to Assist can be scheduled: night mode
   (`script.1791403244043`) first. The report only says that it was started.
4. **Managing** — not built. Without the AI: `מתוזמנים` (numbered list), `בטל תזמון 2`, `שנה תזמון 2 ל-21:30`,
   `דחה תזמון 2 בחצי שעה`; and a "בצע עכשיו" button on the message about an action that was missed.
5. Later: a home AC with a temperature and a mode.

## Decisions
| Topic | Decision |
|---|---|
| Repeating | Never. Once, up to 24 hours ahead, then it is deleted. |
| Confirmation | The usual ✅ / ❌ question, with the clock time in it. It is an instruction to the AI, not a lock in code. |
| Close or lower without a percentage | 0%. |
| When the time comes | Carried out at once, without a warning before it. |
| Home Assistant was down at that time | **Never carried out late**, however short the gap. Reported when it is back, in WhatsApp **and** in the phone app. |
| Exception | A turn-off (boiler, AC) is still carried out late, with the same double report. |
| Power cut while it is being carried out | Reported in both: it may not have been completed. |
| The device did not respond | Reported in both. |
| No internet | Tried again every minute for 10 minutes, then every 10 minutes for a day. Survives another restart. |
| More than 24 h since the person last wrote | Phone app only. Never a paid template. |
| Who | Each person sees and cancels only their own. |
| Which covers | Shutters, blinds, shades and curtains exposed to Assist. Never a gate or a garage door. |
| Nehora gate | Opening only, now only (`scene.open_nehora`), the usual confirmation. No lock in code, not scheduled. |

## The car (26/12/2026)
| Topic | Decision |
|---|---|
| Temperature | The question always names it: the one that was asked for, or else the one on the car card (`input_number.byd_ac_target`). The answer may be another temperature, and then the bot asks again with it. |
| The card's own temperature | Not changed by the bot. |
| Seat heating without details | The driver's seat, high. |
| The existing "Car AC" scripts | Not used by the car card, and not used here. |
| Missed because of a power cut | Never sent late, also not a turn-off (the car may be moving by then). Reported in both. |
| Turning off | OPEN. The integration sends a duration with the AC (10 minutes by default); check what the car does. For seat heating it sends none. Check together at the end, or build a protection. |
