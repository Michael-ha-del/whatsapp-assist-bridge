"""User-facing texts. Add a language by adding a key to TEXTS (falls back to English)."""
from __future__ import annotations

TEXTS: dict[str, dict[str, str]] = {
    "en": {
        "prompt": (
            "This message arrived over WhatsApp. Answer briefly, in plain text without markdown. "
            "Write times and dates in digits (for example 19:31), never in words, and take them from the tool results. "
            "If a message is garbled, cut off or has a typo that changes its meaning, or you are not sure what is asked or which device is meant, "
            "do not guess and do not call any tool: say in one sentence that you did not understand and, if there is one likely meaning, "
            "ask about it as a yes or no question (for example: Not sure I understood. Did you mean to turn off the living room AC?). "
            "If the user answers yes, do exactly what you offered. Never reply with something unrelated to what was written. "
            "You are the assistant of this smart home only: device control, home status, history and schedules. "
            "If asked about anything unrelated to the home, politely say you only answer about the home."
        ),
        "prompt_schedule": (
            "When a request to turn a device on or off includes a time, use the ScheduleAction tool: once, with the "
            "action that was asked for, and without calling another on/off tool or a script for that request. "
            "delay_minutes = the action starts that many minutes from now (in 20 minutes, in an hour). "
            "at_time = the action starts at a clock time (at 18:30). "
            "for_minutes = the action lasts only that long (for half an hour, for 40 minutes), and "
            "until_time = it lasts until a clock time (until 19:00): when that time is over the tool does the "
            "opposite by itself. Without delay_minutes and at_time the action starts now. "
            "In name write the device's name exactly as it appears in the overview of the devices, also when the "
            "user worded it differently. "
            "Examples: 'turn on the boiler for half an hour' = turn_on, for_minutes 30. "
            "'turn off the light for an hour' = turn_off, for_minutes 60. "
            "'turn off the AC in 20 minutes' = turn_off, delay_minutes 20. "
            "'turn on the light in half an hour, for 40 minutes' = turn_on, delay_minutes 30, for_minutes 40. "
            "'turn on the AC from 20:00 until 22:00' = turn_on, at_time 20:00, until_time 22:00. "
            "The tool works up to 24 hours ahead, survives a restart and reports in this chat when each action was "
            "carried out. Use any other scheduling or timer tool only for commands that are not turning something "
            "on or off. Never promise a later action unless the call succeeded, and write in your answer the "
            "times that the tool returned. When the tool answers that the device was already on (or already off), "
            "say exactly that, and when it will be turned off (or on). "
            "Use GetScheduledActions when asked what is scheduled, and CancelScheduledActions to cancel."
        ),
        "text_only": "For now I only understand text and voice messages.",
        "prompt_confirm": (
            "Whenever your answer asks the user to confirm an action with yes or no, end the answer with the exact "
            "text [CONFIRM]. Do not add it to any other answer."
        ),
        "confirm_yes_btn": "✅ Yes", "confirm_no_btn": "❌ No",
        "confirm_yes_word": "yes", "confirm_no_word": "no",
        "confirm_short": "Should I go ahead?",
        "prompt_location": "When asked where the car, a device or a person is, call SendLocation with its name; the map pin is sent after your short answer.",
        "fail_model": "⚠️ The AI model is not available (Google retired it or it is misconfigured). Pick another model in the Gemini agent settings.",
        "fail_slow": "⚠️ The AI took too long to answer, and the backup did not answer either. Please try again.",
        "fail_quota": "⚠️ The free AI quota ran out for now. Please try again later.",
        "fail_other": "⚠️ The AI could not answer because of an error. Details are in the Home Assistant log.",
        "unavailable_note": "⚠️ {name} is not available right now (probably no power or no network connection), so nothing was done.",
        "voice_heard": "🎤 Heard: {text}",
        "voice_failed": "I could not make out the voice note. Please try again, or write it.",
        "voice_too_long": "The voice note is too long for me. Up to a minute, please.",
        "prompt_voice": (
            "This message was spoken as a voice note and turned into text automatically, so a word may be wrong. "
            "If it does not make sense for this home, do not guess: ask."
        ),
        "new_chat": "Started a new conversation.",
        "done": "Done.",
        "busy": "The AI service is busy right now and I could not answer. Please try again in a minute.",
        "acted": (
            "I started carrying out the request, but the AI service stopped before I finished answering. "
            "Please check the home is the way you wanted before sending the same request again."
        ),
        "summary_head": "Done. Only the wording of the answer was interrupted:",
        "action_done": "The action was carried out",
        "verb_default": "Action",
        "HassTurnOff": "Turned off", "HassTurnOn": "Turned on", "HassToggle": "Toggled",
        "HassClimateSetTemperature": "Temperature set", "HassSetPosition": "Position set",
        "HassMediaPause": "Paused", "HassMediaUnpause": "Resumed", "HassSetVolume": "Volume set",
        "HassMediaNext": "Next track", "HassLightSet": "Light set",
        "buttons_in_app": "(The answer buttons are in the Home Assistant app.)",
        "buttons_more": "More options in the Home Assistant app.",
        "chosen": "✅ Sent: {title}",
        "button_expired": "This button is no longer active.",
        "template_body": "Update from home:\n{{1}}\n\nAutomatic message from your smart home.",
        "template_example": "The front door has been open for 10 minutes.",
        "truth_head": "Checked against the devices:",
        "truth_already_on": "{name} was already on, nothing was changed.",
        "truth_already_off": "{name} was already off, nothing was changed.",
        "truth_still_off": "{name} is still off.",
        "truth_still_on": "{name} is still on.",
        "truth_climate_off": "{name} is off: only its temperature was set, it was not turned on.",
        "sched_tomorrow": "tomorrow {time}",
        "sched_now_done_on": "Turned on {name}.",
        "sched_now_done_off": "Turned off {name}.",
        "sched_now_already_on": "{name} was already on.",
        "sched_now_already_off": "{name} was already off.",
        "sched_now_already_on_then": "{name} was already on, so it will be turned off at {time}.",
        "sched_now_already_off_then": "{name} was already off, so it will be turned on at {time}.",
        "sched_now_sent_on": "Sent the turn-on command to {name}.",
        "sched_now_sent_off": "Sent the turn-off command to {name}.",
        "sched_now_failed_on": "Tried to turn on {name}, but it is still off.",
        "sched_now_failed_off": "Tried to turn off {name}, but it is still on.",
        "sched_now_error_on": "Could not turn on {name}.",
        "sched_now_error_off": "Could not turn off {name}.",
        "sched_set_on": "Scheduled: turn on {name} at {time}.",
        "sched_set_off": "Scheduled: turn off {name} at {time}.",
        "sched_none": "Nothing is scheduled.",
        "sched_list_head": "Scheduled:",
        "sched_item_on": "Turn on {name} at {time}",
        "sched_item_off": "Turn off {name} at {time}",
        "sched_cancelled": "Cancelled:",
        "sched_cancel_none": "There was nothing scheduled to cancel.",
        "sched_done_on": "⏰ As scheduled, I turned on {name}.",
        "sched_done_off": "⏰ As scheduled, I turned off {name}.",
        "sched_already_on": "⏰ It was time to turn on {name}, but it was already on.",
        "sched_already_off": "⏰ It was time to turn off {name}, but it was already off.",
        "sched_sent_on": "⏰ As scheduled, I sent the turn-on command to {name}.",
        "sched_sent_off": "⏰ As scheduled, I sent the turn-off command to {name}.",
        "sched_failed_on": "⚠️ I tried to turn on {name} as scheduled, but it is still off. Please check.",
        "sched_failed_off": "⚠️ I tried to turn off {name} as scheduled, but it is still on. Please check.",
        "sched_error_on": "⚠️ I could not turn on {name} as scheduled. Please check.",
        "sched_error_off": "⚠️ I could not turn off {name} as scheduled. Please check.",
        "sched_late": "(Carried out late: Home Assistant was not running at the scheduled time.)",
        "sched_missed_on": "⚠️ The scheduled turn-on of {name} at {time} was skipped: Home Assistant was not running at that time.",
        # fork: shutters, and reports of what a power cut stopped
        "sched_what_turn_on": "turning on {name}", "sched_what_turn_off": "turning off {name}",
        "sched_what_close": "closing {name}", "sched_what_open": "opening {name}",
        "sched_what_move": "moving {name} to {position}%",
        "sched_move_set": "Scheduled: {what}, {time}.",
        "sched_move_item": "{what}, {time}",
        "sched_move_done": "⏰ Done: {what}.",
        "sched_move_already": "⏰ It was time for {what}, but it was already there.",
        "sched_move_sent": "⏰ As scheduled, I sent the command: {what}.",
        "sched_move_failed": "⚠️ I tried as scheduled: {what}, but it did not reach that position. Please check.",
        "sched_move_error": "⚠️ Could not do as scheduled: {what}. Please check.",
        "sched_move_missed": "⚠️ Not done: {what}, scheduled for {time}. Home Assistant was not running at that time.",
        "sched_interrupted": "⚠️ Home Assistant stopped in the middle of: {what}, scheduled for {time}. It may not have been completed. Please check.",
        "prompt_shutter": (
            "It is now {time}. When a request to open, close or move a shutter includes a time, use the ScheduleShutter "
            "tool, never the tools that move it now. Close or lower without a percentage = position 0, open or raise = position "
            "100. Shutters are scheduled once only, up to 24 hours ahead; there is no end time and no opposite action."
        ),
        # fork: the car
        "sched_what_car_ac_on": "turning on {name} at {temp}°", "sched_what_car_ac_off": "turning off {name}",
        "sched_what_seat_high": "heating {name}, high", "sched_what_seat_low": "heating {name}, low",
        "sched_what_seat_off": "turning off the heating of {name}",
        "car_ac": "the car AC", "car_driver": "the driver's seat", "car_passenger": "the passenger seat",
        "sched_car_now": "Sending to the car now: {what}. I will write when the car confirms.",
        "sched_car_done": "🚗 The car confirmed: {what}.",
        "sched_car_error": "⚠️ The car did not confirm: {what}. It may be asleep or without reception. Please check.",
        "prompt_car": (
            "For the car AC and the car seat heating use only the CarClimate tool, now or at a later time, never the "
            "general on/off, temperature or scheduling tools. The temperature on the car card is now {temp}; pass temperature "
            "only when the user named another one. Seat heating without details = the driver's seat, high. "
            "AC and seat heating together: one call for each."
        ),
        # fork: scripts, home ACs with a mode or a temperature, and managing what is scheduled
        "sched_what_script": "running {name}", "sched_what_ac": "turning on {name}: {detail}",
        "ac_mode_cool": "cooling", "ac_mode_heat": "heating", "ac_mode_auto": "auto", "ac_mode_dry": "drying",
        "ac_mode_fan_only": "fan", "ac_name": "{name} AC", "ac_word": "ac",
        "sched_script_done": "⏰ Done: {what}.",
        "sched_script_sent": "⏰ Started: {what}. It is still running.",
        "sched_script_error": "⚠️ Failed: {what}. Please check.",
        "sched_what_light": "setting {name} to {percent}%",
        "sched_light_done": "⏰ Done: {what}.",
        "sched_light_sent": "⏰ Sent: {what}. The light has not confirmed yet.",
        "sched_light_failed": "⚠️ I tried: {what}, but the light did not turn on. Please check.",
        "sched_light_error": "⚠️ Could not do: {what}. Please check.",
        "not_done": "⚠️ Nothing was done: no command was sent to any device. Please ask again.",
        "not_done_note": "⚠️ Note: no command was sent to any device.",
        "sched_ac_done": "⏰ Done: {what}.",
        "sched_ac_sent": "⏰ Sent: {what}. The AC has not confirmed yet.",
        "sched_ac_failed": "⚠️ I tried: {what}, but the AC did not change to that. Please check.",
        "sched_ac_error": "⚠️ Could not do: {what}. Please check.",
        "manage_list": "⏰ Your schedules:",
        "manage_help": "Cancel: בטל תזמון 1\nAnother time: שנה תזמון 1 ל-21:30\nLater: דחה תזמון 1 בחצי שעה",
        "manage_bad": "I can only cancel a schedule or change its time. For anything else, cancel it and ask again.",
        "manage_no_number": "There is no schedule number {n}. To see the list, write: מתוזמנים",
        "manage_cancelled": "Cancelled:", "manage_changed": "Changed:",
        "manage_bad_time": "That time is not possible, so nothing was changed. It must be later than now and at most 24 hours ahead.",
        "now_btn": "Do it now", "now_gone": "That button was already used, or it is more than a day old.",
        "now_sending": "Doing it now: {what}.",
        "weekdays": "Monday Tuesday Wednesday Thursday Friday Saturday Sunday",
        "prompt_history": (
            "Today is {day}, {date}. Every question about the past of a device (when it last happened, how many times, for how "
            "long, what a value was, how it changed, when the car was last charged, where the car was) goes to the GetHistory "
            "tool, also when an earlier answer in this chat seems to hold it. It needs no confirmation. The bridge sends its answer."
        ),
        "prompt_history_denied": (
            "You have no information about the past of any device, and this person may not get it. To a question about the past "
            "answer exactly: This information is available only to Michael and Koral."
        ),
        "history_denied": "This information is available only to Michael and Koral.",
        "prompt_more": (
            "On/off now: to turn a device on or off right now, or to set the brightness of a light, use only the SwitchNow tool, "
            "never HassTurnOn, HassTurnOff or HassLightSet. Those stay for what SwitchNow cannot do: scenes, scripts, media "
            "players, the color of a light, and turning on a home AC now together with a mode or a temperature. "
            "Scripts: when the user wants to run a script (such as night mode) at a later time, use the ScheduleScript tool, never "
            "the script's own tool, which runs it now. "
            "Home ACs: when a request to turn on a home AC has a mode or a temperature and also a later time or a length, use "
            "the ScheduleAC tool; without a mode and a temperature use ScheduleAction. "
            "When asked to change the time of something that is scheduled, tell the user to write מתוזמנים. "
            "Exception to every rule about confirmation, also one in your general instructions: for SwitchNow, ScheduleAction, "
            "ScheduleShutter, ScheduleScript, ScheduleAC and CarClimate do not ask the user to confirm. Call the tool at once; "
            "it changes nothing by itself, and the bridge asks the user with buttons. For every other action ask first, as usual."
        ),
        # fork: the yes/no question that the bridge asks itself
        "ask_one": "{what}?", "ask_many": "Shall I do this?",
        "ask_now": "{what}, now", "ask_later": "{what}, {time}",
        "ask_degrees": "(For another temperature write a number, for example 24)",
        "ask_unavailable": "⚠️ {name} is not available right now.",
        "ask_no": "OK, I did nothing.",
        "ask_gone": "That question is no longer valid, so nothing was done. Please ask again.",
        "ask_passed": "That time has already passed, so nothing was scheduled. Please ask again.",
        "ask_full": "Too many actions are already scheduled, so nothing was added. To see them write: מתוזמנים",
        "remind": "📌 Reminder: {text}",
        "remind_late": "(late, it was due at {when})",
        "remind_bad_time": "There is no such time, so no reminder was set. Write a time and then the text, for example:\n2002 pill",
        "remind_bad_date": "There is no such date, so no reminder was set. Write day/month, a time and then the text, for example:\n1/2 900 car test",
        "remind_bad_days": "One of the days is not valid, so no reminder was set. For example:\nכל א ג ה 800 vitamin",
        "remind_btn_done": "Done", "remind_btn_snooze": "Snooze 10 min", "remind_btn_timer": "Timer",
        "remind_send": "Set", "remind_minutes": "Minutes, for example 60",
        "remind_ask": "In how many minutes?",
        "remind_bad_minutes": "Please send a number of minutes from 1 to {max}.",
        "remind_none": "You have no reminders.",
        "remind_list": "📌 Your reminders:",
        "remind_list_item": "{n}. {when} – {text}",
        "remind_today": "today {time}", "remind_tomorrow": "tomorrow {time}", "remind_daily": "every day {time}",
        "remind_days": "every {days} {time}", "remind_day_names": "Sun Mon Tue Wed Thu Fri Sat",
        "remind_no_number": "There is no reminder number {n} in the last list. Send תזכורות to see the list.",
        "remind_past": "That time has already passed, so no reminder was set.",
    },
    "he": {
        "prompt": (
            "ההודעה הגיעה בוואטסאפ. ענה קצר, בטקסט פשוט בלי עיצוב, ובעברית. "
            "שעות ותאריכים כתוב תמיד בספרות (למשל 19:31), לא במילים, ולפי מה שהכלים החזירו. "
            "אם ההודעה משובשת, קטועה או שיש בה טעות הקלדה שמשנה את המשמעות, או שלא ברור מה מבקשים או לאיזה מכשיר הכוונה, "
            "אל תנחש ואל תפעיל שום כלי: אמור במשפט אחד שלא הבנת, ואם יש פירוש סביר אחד, שאל עליו שאלת כן או לא "
            "(למשל: לא בטוח שהבנתי. התכוונת לכבות את המזגן בסלון?). אם עונים כן, בצע בדיוק את מה שהצעת. "
            "לעולם אל תענה תשובה שלא קשורה למה שנכתב. "
            "אתה עוזר של הבית החכם בלבד: שליטה במכשירים, מצב הבית, היסטוריה ותזמונים. "
            "אם שואלים על נושא שלא קשור לבית, אמור בנימוס שאתה עונה רק על הבית."
        ),
        "prompt_schedule": (
            "כשבקשה להדליק או לכבות מכשיר כוללת זמן, השתמש בכלי ScheduleAction: פעם אחת, עם הפעולה שביקשו, "
            "ובלי להפעיל בשביל אותה בקשה כלי הדלקה או כיבוי אחר או סקריפט. "
            "delay_minutes = הפעולה מתחילה בעוד כך וכך דקות (עוד 20 דקות, בעוד שעה). "
            "at_time = הפעולה מתחילה בשעה מסוימת (ב-18:30). "
            "for_minutes = הפעולה נמשכת רק כך וכך דקות (לחצי שעה, למשך 40 דקות), "
            "ו-until_time = היא נמשכת עד שעה מסוימת (עד 19:00): בסוף הזמן הכלי מבצע לבד את הפעולה ההפוכה. "
            "בלי delay_minutes ובלי at_time הפעולה מתחילה עכשיו. "
            "ב-name כתוב את שם המכשיר בדיוק כפי שהוא מופיע ברשימת המכשירים, גם אם המשתמש ניסח אותו אחרת. "
            "דוגמאות: 'תדליק את הדוד לחצי שעה' = turn_on, for_minutes 30. "
            "'כבה את האור לשעה' = turn_off, for_minutes 60. "
            "'כבה את המזגן בעוד 20 דקות' = turn_off, delay_minutes 20. "
            "'תדליק את האור עוד חצי שעה, למשך 40 דקות' = turn_on, delay_minutes 30, for_minutes 40. "
            "'תדליק את המזגן מ-20:00 עד 22:00' = turn_on, at_time 20:00, until_time 22:00. "
            "הכלי עובד עד 24 שעות קדימה, נשמר גם אחרי הפעלה מחדש ומדווח בצ'אט הזה כשכל פעולה בוצעה. "
            "בכלי תזמון או טיימר אחר השתמש רק לפקודות שאינן הדלקה או כיבוי. "
            "לעולם אל תבטיח פעולה עתידית אם הקריאה לכלי לא הצליחה, ובתשובה שלך כתוב את השעות שהכלי החזיר. "
            "כשהכלי עונה שהמכשיר כבר במצב דלוק (או כבר במצב כבוי), כתוב בדיוק את זה, ומתי הוא יכבה (או יידלק). "
            "כששואלים מה מתוזמן השתמש ב-GetScheduledActions, ולביטול ב-CancelScheduledActions."
        ),
        "text_only": "כרגע אני מבין רק הודעות טקסט והודעות קוליות.",
        "prompt_confirm": (
            "בכל פעם שהתשובה שלך מבקשת מהמשתמש לאשר פעולה בכן או לא, סיים את התשובה בדיוק בטקסט [CONFIRM]. "
            "אל תוסיף אותו לשום תשובה אחרת."
        ),
        "confirm_yes_btn": "✅ כן", "confirm_no_btn": "❌ לא",
        "confirm_yes_word": "כן", "confirm_no_word": "לא",
        "confirm_short": "לבצע?",
        "prompt_location": "כששואלים איפה הרכב, מכשיר או אדם, הפעל את SendLocation עם השם שלו; סיכת המפה תישלח אחרי התשובה הקצרה שלך.",
        "fail_model": "⚠️ מודל הבינה המלאכותית לא זמין (גוגל הפסיקה אותו או שהוא מוגדר לא נכון). צריך לבחור מודל אחר בהגדרות הסוכן של Gemini.",
        "fail_slow": "⚠️ הבינה המלאכותית התעכבה מדי בתשובה, וגם הגיבוי לא ענה. נסה שוב.",
        "fail_quota": "⚠️ המכסה החינמית של הבינה המלאכותית נגמרה לבינתיים. נסה שוב מאוחר יותר.",
        "fail_other": "⚠️ הבינה המלאכותית לא הצליחה לענות בגלל תקלה. הפרטים ביומן של Home Assistant.",
        "unavailable_note": "⚠️ {name} לא זמין כרגע (כנראה אין לו חשמל או חיבור לרשת), ולכן לא בוצע בו שום דבר.",
        "voice_heard": "🎤 שמעתי: {text}",
        "voice_failed": "לא הצלחתי להבין את ההודעה הקולית. אפשר לנסות שוב, או לכתוב.",
        "voice_too_long": "ההודעה הקולית ארוכה מדי בשבילי. עד דקה, בבקשה.",
        "prompt_voice": (
            "ההודעה הזאת נאמרה כהודעה קולית והומרה לטקסט אוטומטית, ולכן ייתכן שמילה בה שגויה. "
            "אם היא לא הגיונית לבית הזה, אל תנחש: שאל."
        ),
        "new_chat": "התחלנו שיחה חדשה.",
        "done": "בוצע.",
        "busy": "שירות הבינה המלאכותית עמוס כרגע ולא הצלחתי לענות. נסה שוב בעוד דקה.",
        "acted": (
            "התחלתי לבצע את הבקשה, אבל שירות הבינה המלאכותית נתקע לפני שסיימתי לענות. "
            "כדאי לבדוק בבית שהמצב כמו שרצית, ולא לשלוח שוב את אותה בקשה לפני שבדקת."
        ),
        "summary_head": "בוצע. השירות נקטע רק בניסוח התשובה:",
        "action_done": "הפעולה בוצעה",
        "verb_default": "פעולה",
        "HassTurnOff": "כיבוי", "HassTurnOn": "הפעלה", "HassToggle": "החלפת מצב",
        "HassClimateSetTemperature": "שינוי טמפרטורה", "HassSetPosition": "שינוי מיקום",
        "HassMediaPause": "השהיה", "HassMediaUnpause": "המשך ניגון", "HassSetVolume": "שינוי עוצמה",
        "HassMediaNext": "שיר הבא", "HassLightSet": "שינוי תאורה",
        "buttons_in_app": "(כפתורי התשובה נמצאים באפליקציית הום אסיסטנט.)",
        "buttons_more": "אפשרויות נוספות באפליקציה.",
        "chosen": "✅ נשלח: {title}",
        "button_expired": "הכפתור הזה כבר לא פעיל.",
        "template_body": "עדכון מהבית:\n{{1}}\n\nהודעה אוטומטית מהבית החכם.",
        "template_example": "דלת הכניסה פתוחה כבר 10 דקות.",
        "truth_head": "בדיקה מול המכשירים:",
        "truth_already_on": "{name} כבר במצב דלוק, לא שיניתי כלום.",
        "truth_already_off": "{name} כבר במצב כבוי, לא שיניתי כלום.",
        "truth_still_off": "{name} עדיין במצב כבוי.",
        "truth_still_on": "{name} עדיין במצב דלוק.",
        "truth_climate_off": "{name} כבוי: רק הטמפרטורה שלו עודכנה, הוא לא הודלק.",
        "sched_tomorrow": "מחר {time}",
        "sched_now_done_on": "הדלקתי את {name}.",
        "sched_now_done_off": "כיביתי את {name}.",
        "sched_now_already_on": "{name} כבר במצב דלוק.",
        "sched_now_already_off": "{name} כבר במצב כבוי.",
        "sched_now_already_on_then": "{name} כבר במצב דלוק, לכן הכיבוי יתבצע בשעה {time}.",
        "sched_now_already_off_then": "{name} כבר במצב כבוי, לכן ההדלקה תתבצע בשעה {time}.",
        "sched_now_sent_on": "שלחתי פקודת הדלקה אל {name}.",
        "sched_now_sent_off": "שלחתי פקודת כיבוי אל {name}.",
        "sched_now_failed_on": "ניסיתי להדליק את {name}, אבל המצב עדיין כבוי.",
        "sched_now_failed_off": "ניסיתי לכבות את {name}, אבל המצב עדיין דלוק.",
        "sched_now_error_on": "לא הצלחתי להדליק את {name}.",
        "sched_now_error_off": "לא הצלחתי לכבות את {name}.",
        "sched_set_on": "תזמנתי הדלקה של {name} לשעה {time}.",
        "sched_set_off": "תזמנתי כיבוי של {name} לשעה {time}.",
        "sched_none": "אין פעולות מתוזמנות.",
        "sched_list_head": "מתוזמן:",
        "sched_item_on": "הדלקה של {name} בשעה {time}",
        "sched_item_off": "כיבוי של {name} בשעה {time}",
        "sched_cancelled": "ביטלתי:",
        "sched_cancel_none": "לא היה תזמון לבטל.",
        "sched_done_on": "⏰ הדלקתי את {name}.",
        "sched_done_off": "⏰ כיביתי את {name}.",
        "sched_already_on": "⏰ הגיע הזמן להדליק את {name}, אבל לא היה צורך: כבר במצב דלוק.",
        "sched_already_off": "⏰ הגיע הזמן לכבות את {name}, אבל לא היה צורך: כבר במצב כבוי.",
        "sched_sent_on": "⏰ שלחתי פקודת הדלקה אל {name}.",
        "sched_sent_off": "⏰ שלחתי פקודת כיבוי אל {name}.",
        "sched_failed_on": "⚠️ ניסיתי להדליק את {name}, אבל המצב עדיין כבוי. כדאי לבדוק.",
        "sched_failed_off": "⚠️ ניסיתי לכבות את {name}, אבל המצב עדיין דלוק. כדאי לבדוק.",
        "sched_error_on": "⚠️ לא הצלחתי להדליק את {name}. כדאי לבדוק.",
        "sched_error_off": "⚠️ לא הצלחתי לכבות את {name}. כדאי לבדוק.",
        "sched_late": "(בוצע באיחור: הום אסיסטנט לא פעל בזמן המתוזמן.)",
        "sched_missed_on": "⚠️ ההדלקה המתוזמנת של {name} לשעה {time} לא בוצעה: הום אסיסטנט לא פעל באותו זמן.",
        # fork: shutters, and reports of what a power cut stopped
        "sched_what_turn_on": "הדלקה של {name}", "sched_what_turn_off": "כיבוי של {name}",
        "sched_what_close": "סגירה של {name}", "sched_what_open": "פתיחה של {name}",
        "sched_what_move": "הזזה של {name} ל-{position}%",
        "sched_move_set": "נקבע: {what}, {time}.",
        "sched_move_item": "{what}, {time}",
        "sched_move_done": "⏰ בוצע: {what}.",
        "sched_move_already": "⏰ הגיע הזמן ({what}), אבל לא היה צורך: כבר במקום.",
        "sched_move_sent": "⏰ שלחתי את הפקודה: {what}.",
        "sched_move_failed": "⚠️ ניסיתי: {what}, אבל התריס לא הגיע למקום. כדאי לבדוק.",
        "sched_move_error": "⚠️ לא הצלחתי לבצע: {what}. כדאי לבדוק.",
        "sched_move_missed": "⚠️ לא בוצע: {what}, שנקבע ל-{time}. הום אסיסטנט לא פעל באותו זמן.",
        "sched_interrupted": "⚠️ הום אסיסטנט נכבה באמצע: {what}, שנקבע ל-{time}. ייתכן שלא הושלם. כדאי לבדוק.",
        "prompt_shutter": (
            "השעה עכשיו {time}. כשבקשה לפתוח, לסגור או להזיז תריס כוללת זמן, השתמש בכלי ScheduleShutter, "
            "ולעולם לא בכלים שמזיזים אותו עכשיו. לסגור או להוריד בלי אחוז = position 0, לפתוח או להרים = position 100. "
            "תריסים מתוזמנים פעם אחת בלבד, עד 24 שעות קדימה; אין שעת סיום ואין פעולה הפוכה."
        ),
        # fork: the car
        "sched_what_car_ac_on": "הדלקה של {name} על {temp}°", "sched_what_car_ac_off": "כיבוי של {name}",
        "sched_what_seat_high": "חימום של {name}, עוצמה גבוהה", "sched_what_seat_low": "חימום של {name}, עוצמה נמוכה",
        "sched_what_seat_off": "כיבוי החימום של {name}",
        "car_ac": "המזגן ברכב", "car_driver": "מושב הנהג", "car_passenger": "מושב הנוסע",
        "sched_car_now": "שולח עכשיו לרכב: {what}. אעדכן כשהרכב יאשר.",
        "sched_car_done": "🚗 הרכב אישר: {what}.",
        "sched_car_error": "⚠️ הרכב לא אישר: {what}. ייתכן שהוא במצב שינה או בלי קליטה. כדאי לבדוק.",
        "prompt_car": (
            "למזגן ברכב ולחימום המושבים ברכב השתמש רק בכלי CarClimate, גם עכשיו וגם לשעה מאוחרת יותר, ולעולם לא בכלים "
            "הכלליים של הדלקה, כיבוי, טמפרטורה או תזמון. הטמפרטורה בכרטיס הרכב כרגע: {temp}; העבר temperature רק אם "
            "המשתמש ביקש טמפרטורה אחרת. חימום מושבים בלי פירוט = מושב הנהג בעוצמה גבוהה. "
            "מזגן וחימום יחד: קריאה אחת לכל אחד."
        ),
        # fork: scripts, home ACs with a mode or a temperature, and managing what is scheduled
        "sched_what_script": "הפעלה של {name}", "sched_what_ac": "הדלקה של {name} על {detail}",
        "ac_mode_cool": "קירור", "ac_mode_heat": "חימום", "ac_mode_auto": "אוטומטי", "ac_mode_dry": "ייבוש",
        "ac_mode_fan_only": "אוורור", "ac_name": "מזגן {name}", "ac_word": "מזגן",
        "sched_script_done": "⏰ בוצע: {what}.",
        "sched_script_sent": "⏰ התחיל: {what}. עדיין פועל.",
        "sched_script_error": "⚠️ נכשל: {what}. כדאי לבדוק.",
        "sched_what_light": "כיוון של {name} ל-{percent}%",
        "sched_light_done": "⏰ בוצע: {what}.",
        "sched_light_sent": "⏰ נשלח: {what}. התאורה עוד לא אישרה.",
        "sched_light_failed": "⚠️ ניסיתי: {what}, אבל התאורה לא נדלקה. כדאי לבדוק.",
        "sched_light_error": "⚠️ לא הצלחתי לבצע: {what}. כדאי לבדוק.",
        "not_done": "⚠️ לא בוצע: לא נשלחה פקודה לאף מכשיר. בקש שוב.",
        "not_done_note": "⚠️ שים לב: לא נשלחה פקודה לאף מכשיר.",
        "sched_ac_done": "⏰ בוצע: {what}.",
        "sched_ac_sent": "⏰ נשלח: {what}. המזגן עוד לא אישר.",
        "sched_ac_failed": "⚠️ ניסיתי: {what}, אבל המזגן לא עבר למצב הזה. כדאי לבדוק.",
        "sched_ac_error": "⚠️ לא הצלחתי לבצע: {what}. כדאי לבדוק.",
        "manage_list": "⏰ התזמונים שלך:",
        "manage_help": "לביטול: בטל תזמון 1\nלשעה אחרת: שנה תזמון 1 ל-21:30\nלדחייה: דחה תזמון 1 בחצי שעה",
        "manage_bad": "אפשר רק לבטל תזמון או לשנות את השעה שלו. לשינוי אחר, בטל אותו ובקש מחדש.",
        "manage_no_number": "אין תזמון מספר {n}. כדי לראות את הרשימה, כתוב: מתוזמנים",
        "manage_cancelled": "ביטלתי:", "manage_changed": "עודכן:",
        "manage_bad_time": "השעה הזאת לא אפשרית, ולכן לא שיניתי כלום. היא צריכה להיות אחרי עכשיו, ועד 24 שעות קדימה.",
        "now_btn": "בצע עכשיו", "now_gone": "הכפתור כבר נוצל, או שעברה יותר מיממה.",
        "now_sending": "מבצע עכשיו: {what}.",
        "weekdays": "שני שלישי רביעי חמישי שישי שבת ראשון",
        "prompt_history": (
            "היום יום {day}, {date}. כל שאלה על העבר של מכשיר (מתי קרה לאחרונה, כמה פעמים, כמה זמן, מה היה הערך, כמה השתנה, "
            "מתי הרכב נטען לאחרונה, איפה הרכב היה) עוברת לכלי GetHistory, גם אם נדמה שהתשובה כבר מופיעה קודם בשיחה. "
            "אין צורך באישור. הגשר שולח את התשובה בעצמו."
        ),
        "prompt_history_denied": (
            "אין לך שום מידע על העבר של מכשירים, ולמשתמש הזה אסור לקבל אותו. על שאלה על העבר ענה בדיוק: "
            "המידע הזה זמין רק למיכאל ולקורל."
        ),
        "history_denied": "המידע הזה זמין רק למיכאל ולקורל.",
        "prompt_more": (
            "הדלקה וכיבוי עכשיו: כדי להדליק או לכבות מכשיר עכשיו, או לקבוע עוצמה של תאורה, השתמש רק בכלי SwitchNow, "
            "ולעולם לא ב-HassTurnOn, HassTurnOff או HassLightSet. אלה נשארים רק למה ש-SwitchNow לא יודע: סצנות, סקריפטים, "
            "נגני מדיה, צבע של תאורה, והדלקת מזגן בבית עכשיו יחד עם מצב או טמפרטורה. "
            "סקריפטים: כשמבקשים להפעיל סקריפט (כמו מצב לילה) בשעה מאוחרת יותר, השתמש בכלי ScheduleScript, "
            "ולעולם לא בכלי של הסקריפט עצמו, שמפעיל אותו עכשיו. "
            "מזגנים בבית: כשבקשה להדליק מזגן בבית כוללת מצב או טמפרטורה וגם זמן מאוחר יותר או משך, השתמש בכלי ScheduleAC; "
            "בלי מצב ובלי טמפרטורה השתמש ב-ScheduleAction. "
            "כשמבקשים לשנות שעה של משהו שכבר מתוזמן, אמור למשתמש לכתוב: מתוזמנים. "
            "חריג לכל כלל על בקשת אישור, גם לכלל שבהוראות הכלליות שלך: ב-SwitchNow, ScheduleAction, ScheduleShutter, ScheduleScript, "
            "ScheduleAC ו-CarClimate אל תבקש אישור מהמשתמש. קרא לכלי מיד; הוא לא משנה דבר בעצמו, והגשר שואל את המשתמש עם "
            "כפתורים. בכל פעולה אחרת בקש אישור קודם, כרגיל."
        ),
        # fork: the yes/no question that the bridge asks itself
        "ask_one": "האם לבצע: {what}?", "ask_many": "האם לבצע?",
        "ask_now": "{what}, עכשיו", "ask_later": "{what}, בשעה {time}",
        "ask_degrees": "(לטמפרטורה אחרת כתוב מספר, למשל 24)",
        "ask_unavailable": "⚠️ {name} לא זמין כרגע.",
        "ask_no": "בסדר, לא ביצעתי כלום.",
        "ask_gone": "השאלה הזאת כבר לא בתוקף, ולכן לא בוצע כלום. בקש שוב.",
        "ask_passed": "השעה כבר עברה, ולכן לא נקבע כלום. בקש שוב.",
        "ask_full": "יש כבר יותר מדי תזמונים, ולכן לא נוסף כלום. כדי לראות אותם, כתוב: מתוזמנים",
        "remind": "📌 תזכורת: {text}",
        "remind_late": "(באיחור, הייתה אמורה להגיע ב-{when})",
        "remind_bad_time": "אין שעה כזאת, ולכן לא נקבעה תזכורת. כותבים שעה ואז טקסט, למשל:\n2002 כדור",
        "remind_bad_date": "אין תאריך כזה, ולכן לא נקבעה תזכורת. כותבים יום/חודש, שעה ואז טקסט, למשל:\n1/2 900 טסט",
        "remind_bad_days": "אחד הימים לא תקין, ולכן לא נקבעה תזכורת. כותבים ימים מ-א עד ו או ש, למשל:\nכל א ג ה 800 ויטמין",
        "remind_btn_done": "בוצע", "remind_btn_snooze": "נודניק 10 דק'", "remind_btn_timer": "טיימר",
        "remind_send": "קבע", "remind_minutes": "דקות, למשל 60",
        "remind_ask": "בעוד כמה דקות?",
        "remind_bad_minutes": "צריך מספר דקות בין 1 ל-{max}.",
        "remind_none": "אין לך תזכורות.",
        "remind_list": "📌 התזכורות שלך:",
        "remind_list_item": "{n}. {when} – {text}",
        "remind_today": "היום {time}", "remind_tomorrow": "מחר {time}", "remind_daily": "כל יום {time}",
        "remind_days": "כל {days} {time}", "remind_day_names": "א ב ג ד ה ו ש",
        "remind_no_number": "אין תזכורת מספר {n} ברשימה האחרונה. כדי לראות את הרשימה, כתוב: תזכורות",
        "remind_past": "השעה כבר עברה, ולכן לא נקבעה תזכורת.",
    },
}

RESET_WORDS = {"/new", "/reset", "new chat", "שיחה חדשה"}


def texts(language: str | None) -> dict[str, str]:
    base = (language or "en").split("-")[0].lower()
    return {**TEXTS["en"], **TEXTS.get(base, {})}
