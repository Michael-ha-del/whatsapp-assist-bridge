# Reminders — approved spec (19/12/2026, built in 1.4.0.2)

Status: **approved by Michael and built** (fork version 1.4.0.2). Do not re-ask these decisions.
Any design move that is not written here needs Michael's approval first.

## What it does
A WhatsApp **text** message that starts with a time is a reminder. At that time the bot sends
`📌 תזכורת: <text>` to the person who wrote it. Parsing is done in code; the AI agent is never involved.

## Message formats
Order is always: (date or days) → time → text.

| Message | Meaning |
|---|---|
| `2002 כדור`, `800 כדור` | One time, next 20:02 / 08:00 (today, or tomorrow if the time has passed) |
| `מחר 800 רופא` | One time, tomorrow |
| `1/2 900 טסט` | One time, 1 February (day/month); next year if that date has passed. Today with a time that has passed is an error |
| `כל יום 2002 כדור` | Every day |
| `כל א ג ה 800 ויטמין` | Every week on those days |
| `תזכורות` | Numbered list of the sender's own reminders |
| `מחק 2` | Delete number 2 from that list, answer with a ✅ reaction |
| Anything else (`תדליק מזגן ב-18`) | Goes to the AI agent, unchanged |

## Decisions (final)
| Topic | Decision |
|---|---|
| One time or repeating | **One time always**, unless written explicitly with `כל יום` / `כל <days>`. Never inferred from the text. |
| Time | 3 or 4 digits: `800` = 08:00, `2002` = 20:02. 2 digits are a whole hour: `21` = 21:00 (00 to 23; another number, such as `25 מעלות`, goes to the AI agent). |
| Confirmation | **Only a ✅ reaction** on the user's message. No text, also when the time has passed and it was set for tomorrow. |
| Bad format (e.g. `2572 כדור`) | Nothing is set; short explanation as text. |
| Time with a colon (`20:02 כדור`) | Not a reminder: goes to the AI agent. |
| Voice notes | Always go to the AI agent, never to reminders. |
| Recipient | Only the person who created the reminder. Each person sees and deletes only their own. |
| Buttons | `בוצע`, `נודניק 10 דק'`, `טיימר`. |
| בוצע | ✅ reaction, closes this occurrence. Also cancels a snooze or timer that was set from the same message. |
| נודניק | ✅ reaction, the same reminder again after 10 minutes. |
| טיימר | Bot asks how many minutes; user writes e.g. `60`; ✅ reaction; same reminder again after 60 minutes. |
| Snoozing a repeating reminder | Does not change its schedule. |
| No tap | No second reminder. |
| Server was down | Send late, with a note such as `באיחור, הייתה אמורה להגיע ב-20:02`. For a repeating reminder only the latest missed one. |
| No internet (nothing can be sent) | Try again 1 minute later, then every 2 minutes, 5 retries in all (1, 3, 5, 7, 9 minutes after the failure); then once more an hour later; then give up. |
| Outside the 24 h window, or sending failed | Home Assistant app notification to that same person. **Never a paid template.** |
| Buttons in the app notification | The same three. `טיימר` opens a text field for the minutes inside the notification. |

## Technical notes for the build
- Keep new logic in its own module, with small hooks in `__init__.py` and `messages.py`, to keep upstream syncs easy.
- Sender → `rt.senders` → person → `phone_services_by_person()` gives the phone for the fallback. No extra table.
- Do not use `send_alert` for reminders: outside the window it sends a template.
- `_phone_copy_listener` copies every `notify.mobile_app_*` call to WhatsApp. Reminder fallbacks must be excluded,
  otherwise they come back as a template.
- `WINDOW_SECONDS` is 23.5 h. A daily reminder answered right after it arrives is ~23 h 57 m old at the next one,
  so reminders need the full 24 h. Meta error 131047 may come in the API answer or later in a webhook
  `statuses` entry (`handle_payload` only logs it today): both must trigger the app fallback, once.
- Reminders, pending snoozes and sent-button ids must survive a restart (`Store`). `rt.buttons` is memory only.
- Use local time with DST handled by Home Assistant (`dt_util`).
- A management screen in Home Assistant (view, add, edit, delete) was discussed and left for the future.
