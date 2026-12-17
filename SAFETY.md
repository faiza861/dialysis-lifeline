# Safety, limits and validation checklist

**DialysisLifeline is decision support, not a medical device.** It has not been clinically validated, approved by any regulator, or tested with real patients. A qualified clinician must approve every suggestion, and the software cannot replace clinical judgement or local emergency procedures.

## What it guarantees (and tests check)
* Infection group matches the machine; no machine is booked twice.
* Early sessions only with the doctor flag, which only doctors can set.
* Blocked, unknown, missing or over-3-hour-old road reports are never used. If two reports have the same time, the more cautious wins.
* A route there **and** back is required; unplaced patients are listed with reasons and a referral hint.
* Approvals are re-checked at every replan and flagged if no longer safe. A flagged approval stays on file and counts again if the slot becomes safe again.

## What it assumes (confirm for your region before use)
| Assumption | Where | Why it matters |
|---|---|---|
| Vehicle water limits (rickshaw 15 cm, car 30 cm, tractor 60 cm) | `dialysis/config.py` | Invented demo values. Wrong limits could send a vehicle through unsafe water. |
| 3-hour report age limit | `config.MAX_REPORT_AGE_HOURS` | Floods can change faster. Shorten it if reports are frequent. |
| Vehicle speeds | `speeds_kmh` in the region file | Without it, **invented** speeds are used (the app warns). Travel times come from a Random Forest trained on synthetic data shaped by these speeds. |
| Session start times, 4-hour sessions, 2-hour pickup lead | region file / `config.py` | Must match your unit's shifts. |
| "Due today / tomorrow" | patient form | Counted from midnight by the computer's clock. After midnight "today" is a new day: re-check due days. |
| Follow-up-call flag (SVC) | `dialysis/ml.py` | Trained on **synthetic** data; shown as "(demo model)". Treat as a prompt, never a decision. |

## Known failure modes
* No fresh road reports → nobody is placed (by design). Plan manually and use the referral hint.
* Wrong computer clock → wrong report ages and slot times.
* A road that closes after a report was made is not known until someone reports it.
* Server down → use the printed plan and your paper procedure.
* Everything is single-machine: there is no automatic failover.

## Data protection
Enter **patient codes only** (P01...). The program has no fields for names, phone numbers or addresses (only "can staff reach the patient: yes/no"). Files are not encrypted at rest; use disk encryption. Check your country's health-data law before storing anything that could identify a person.

## Before real use: checklist
1. A clinical lead reviews and signs off every assumption above for your region.
2. Region file checked against a real map; speeds measured locally.
3. Run a **drill** with fictional codes and a paper-based comparison; staff practise the offline and printed fallback.
4. Decide who holds each role; no shared accounts.
5. Backups copied off the computer; restore tested once.
6. Written procedure for when the planner and the clinical team disagree (the team decides).
7. Independent security review if the network is shared with other systems.

## Research results
The V2 simulation results in the README are from **synthetic** flood scenarios. They compare policies against each other; they do not predict real-world performance.
