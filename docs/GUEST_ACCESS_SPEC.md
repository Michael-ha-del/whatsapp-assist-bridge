# Guest access — approved spec (16/12/2026, not built yet)

Status: **approved by Michael, not implemented.** Build exactly this; do not re-ask these decisions.

## What it does
An admin writes to the bot, e.g. `תן גישה ל-0521234567 ל-48 שעות`. The bot asks to confirm (✅/❌ buttons),
stores the grant, and removes it by itself when the time is up. The guest can then control the home's
air conditioners only, for that period.

## Decisions (final)
| Topic | Decision |
|---|---|
| Allowed devices | **The 6 AC climate entities only**: `climate.ac_mamad`, `climate.ac_saloon_tadiran_3_5`, `climate.ac_right_room_f1`, `climate.ac_computer_room_f1`, `climate.ac_master_bedroom`, `climate.ac_kitchen`. Actions: turn on/off, HVAC mode (cool/heat), target temperature; status questions about these ACs (current temp, on/off). **No** AC sub-switches (beeper, display light, etc.). |
| Not allowed | Everything else: car, boiler, shutters, lights, TVs, safe, lock, doors, location, shopping list. The guest learns nothing else about the home. |
| Device list | **Fixed** list for all guests (the 6 ACs above), not per grant. |
| Who can grant/revoke | **Michael and Koral** (`person.michael`, `person.koral`). |
| Duration | Given in hours. **Max 168 h** (one week). |
| Notifications | To **both Michael and Koral** when access **starts** and when it **ends** (expiry or revoke). No per-action reports. |
| Guest UX | **Hybrid**: a WhatsApp menu (interactive list: pick AC → buttons on/off/temperature) **and** free text / voice. |
| Admin commands | grant (`תן גישה ל-<number> ל-<N> שעות`), list (`למי יש גישה?`), revoke (`בטל גישה ל-<number>`). Admin-only, confirmed with ✅/❌. |

## Security design (hard enforcement, not prompt-only)
- In Home Assistant a non-admin user can still control **every** exposed entity, so the guest must **not** go
  through the normal Assist tools.
- Guest free text / voice → **`ai_task.generate_data` with the existing `ai_task.google_ai_task` entity**,
  structured output only: `{entity, action (turn_on|turn_off|set_temperature|set_mode|status), value}`.
- The bridge **validates** `entity` against the fixed allow-list and the action against the allowed actions,
  then calls the HA service itself, in the guest's user context. Anything else → polite refusal.
- Menu taps map to the same validated actions (no AI involved).
- Guest messages never reach the normal conversation agent or the bridge's other tools (SendLocation, schedules).

## Home Assistant prerequisites (done 17/12/2026)
- HA person/user **`אורח`** created: non-admin, Allow login on. (Find its `person.*` id before building.)
- AI Task entity exists: **Google AI Task** (Gemini, gemini-3.1-flash-lite).

## Technical notes for the build
- Fork: `github.com/Michael-ha-del/whatsapp-assist-bridge`, branch `main`, installed via HACS from the fork.
  Keep fork changes in `extras.py` (+ small hooks in `__init__.py`, `messages.py`, `llm.py`) to keep upstream syncs easy.
- Today a sender must be in the config-entry allow-list (`rt.senders`, number → person). Guests need a
  **second, dynamic list** (number → expiry) stored with `Store`, checked in `handle_message` before the
  "not allowed" branch, mapped to the guest person/user.
- Expiry must survive restarts (store absolute UTC expiry; check on each message + a periodic task to send
  the "access ended" notice).
- The guest must write first (24 h window). The bot cannot message a guest first without a paid template.
- Notifications to Michael/Koral are sent as WhatsApp text (inside their 24 h window) — if outside the window,
  fall back to the HA mobile app notification (no paid templates; no payment method on the Meta account).
- Bump the manifest version (`1.3.0.x`), push, update via HACS, restart, test with a real second number.
