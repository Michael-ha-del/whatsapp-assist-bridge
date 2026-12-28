# Questions about the past — approved spec (28/12/2026)

Status: approved by Michael. Built in 1.4.0.10 (`history.py`, tool `GetHistory`). Do not re-ask these decisions.

| Topic | Decision |
|---|---|
| Who | Only `person.michael` and `person.koral` (`PEOPLE`), for **every** question about the past. Checked in code by the number that wrote; to anyone else the tool is not even offered. |
| Which devices | Everything that is exposed to Assist, also new devices, by their kind. The car's place is included (zone name and a map pin). |
| Questions | last time, how many times, for how long, value at a moment, change in a period, the car's last charging. |
| Who words the answer | The code. The AI only picks device, question and period; the bridge sends the answer itself. |
| How far back | What Home Assistant keeps, not extended: 10 days in detail; older only hourly means of numeric sensors. A period without records is answered as such, with the date the records begin. |
| Not available | Counted neither as on nor as off, and mentioned from 5 minutes. |
| Not clear which device | The AI asks. Nothing is guessed. |
| Confirmation | None: it only reads the recorder. No device or car is contacted. |

"Charging" is read from `binary_sensor.byd_atto_3_charging`; older than the records it is estimated from rises of the hourly level.
