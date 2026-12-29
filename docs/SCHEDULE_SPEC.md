# One-time scheduled commands — approved spec (26/12/2026)

Status: approved by Michael. Do not re-ask these decisions. Any design move that is not written here needs his approval.

## Chapters
1. **Shutters, and reports after a power cut** — built in 1.4.0.6 (`covers.py`, hooks in `scheduler.py`).
2. **The car: AC and seat heating, now or later** — built in 1.4.0.7 (`car.py`).
3. **Scripts** — built in 1.4.0.8 (`scripts.py`). Scripts that are exposed to Assist and need no input, night mode
   (`script.1791403244043`) first. The report says that the script ran without an error, not what the devices did.
4. **Home AC with a mode and a temperature**, later or for a while — built in 1.4.0.8 (`home_ac.py`).
5. **Managing** — built in 1.4.0.8 (`manage.py`), without the AI: `מתוזמנים` (numbered list), `בטל תזמון 2`,
   `שנה תזמון 2 ל-21:30`, `דחה תזמון 2 בחצי שעה` (or `הקדם`). "On for 20 minutes" is moved and cancelled together with its
   end. A report about a missed action has a "בצע עכשיו" button, in WhatsApp and in the app, for a day and once.

## Decisions
| Topic | Decision |
|---|---|
| Repeating | Never. Once, up to 24 hours ahead, then it is deleted. |
| Confirmation | Since 1.4.0.9 (`propose.py`) in code for all the bridge's own tools: the AI's tool call changes nothing, the bridge asks with ✅ / ❌, and a yes is carried out without the AI. A number ("24") changes the temperature in the question. Valid for 10 minutes. Since 1.4.0.13 also on, off and brightness right now (`switch_now.py`); the answer to the yes is one message with the result (1.4.0.14, decided by Michael 29/12/2026). What the other built-in tools do now (the Nehora gate, scenes, media) is still confirmed by the AI's own question; when a yes to it led to no command, the bot says so instead of the AI's answer. |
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

## New devices
Never exposed automatically (decided 26/12/2026). For every new device in Home Assistant, offer Michael what to expose to the
bot and what not, and which scenarios become possible; expose only after he approves.

## The car (26/12/2026)
| Topic | Decision |
|---|---|
| Temperature | The question always names it: the one that was asked for, or else the one on the car card (`input_number.byd_ac_target`). The answer may be another temperature, and then the bot asks again with it. |
| The card's own temperature | Not changed by the bot. |
| Seat heating without details | The driver's seat, high. |
| The existing "Car AC" scripts | Not used by the car card, and not used here. |
| Missed because of a power cut | Never sent late, also not a turn-off (the car may be moving by then). Reported in both. |
| Turning off | OPEN. The integration sends a duration with the AC (10 minutes by default); check what the car does. For seat heating it sends none. Check together at the end, or build a protection. |

## One timer per device (28/12/2026, 1.4.0.12, `device_timer.py`)
Decided by Michael: the bot uses the timers that already exist, so that the cards show what it did.
| Topic | Behaviour |
|---|---|
| AC or boiler "for 40 minutes" / "until 21:00" | Once the device is on, its own timer is started: `script.ac_off_in` (the dial of the AC window) or `script.boiler_on_for` (the Switcher). That timer ends it, not the bot. |
| AC or boiler that is on, "off in 20 minutes" | The same timer. |
| "Off at 23:00" | Stays with the bot, by the clock: it must happen also when the AC was turned off and on again before that. |
| Changed on the card | The schedule of the bot moves with it. |
| Turned off by hand, or cancelled on the card | The schedule disappears without a message. |
| Cancelled or moved in the chat | The timer of the device is cancelled or moved. |
| Lights (29/12/2026, 1.4.0.15) | The kitchen LED and the hallway lamp end with `timer.light_timer_kitchen` / `timer.light_timer_hallway`, the timers of their windows on the home page. The automation `light_timers` turns the lamp off. The hallway lamp has a second light entity, its night light: "turn off the hallway" turns off that one too. |
| The end | The same WhatsApp message as before. |
| The timer cannot be started, the boiler for more than 60 minutes, or several devices in one request | The bot ends it itself, as before. |
