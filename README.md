# DialysisLifeline

## START HERE (run it in VS Code on Windows)

1. Extract the zip. In VS Code: **File → Open Folder** and select the inner
   `DialysisLifeline` folder (the one containing `app.py`).
2. **Terminal → New Terminal**, then run these commands in order:

```powershell
python --version
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python app.py
```

3. Open **http://127.0.0.1:8000** in your browser. Demo mode needs no login:
   19 of 20 fictional patients are placed safely and 1 (P09) is refused with a
   clear reason, so you can see both outcomes. Follow the 5 flood-morning questions on
   the Overview page, or press **Start 2-minute demo** for a guided tour.
4. Stop the program with **Ctrl+C** in the terminal. Next time you only need
   `.venv\Scripts\Activate.ps1` then `python app.py`.
5. If PowerShell blocks activation, run once:
   `Set-ExecutionPolicy -Scope Process RemoteSigned`, then activate again.
   If port 8000 is busy: `python app.py --port 8001`.

Presenting it? Follow the 2-minute click-by-click script in
[docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md). Current v2.12 screens, each
explained in plain words, are in [docs/screenshots/README.md](docs/screenshots/README.md).
For a hospital department (live mode with staff log-in, roles and your own
region file), see "Live mode quick start" below and
[DEPLOYMENT.md](DEPLOYMENT.md). Read [SAFETY.md](SAFETY.md) first.

An offline-first planner that suggests which dialysis patients can safely reach which treatment slot during a flood, with staff log-in, roles and an audit trail. **Decision support only: staff approve every plan.** Read [SAFETY.md](SAFETY.md) before any real use. It is a student project, not a medical device, and has not been clinically validated.

Stack: Python standard-library web server, plain HTML/CSS/JS, pandas/scikit-learn/numpy/scipy. No Neo4j, no web framework.

**AI components:** knowledge triples with explicit rules; A* compared with uniform-cost and greedy search; CSP backtracking compared with a genetic algorithm; SVC (follow-up call Yes/No) and Random Forest (travel time) trained on synthetic data; V2 adds a seeded flood simulator, reliability-aware routing and experiments.

## Two modes
| | Demo (default) | Live (`--live`) |
|---|---|---|
| Data | real Sahiwal-area towns, demo centres, fictional patients | your region file; starts with no patients |
| Log-in | none (this computer only) | required, 4 roles, audit log |
| Clock | fixed 06:00 | the computer's real clock |
| Roads | demo values | unknown until reported |
| Network | none — fully offline, map included | optional, https required |

Live-mode extras: centre power/water/machine status, doctor-only early-session flag, typed confirmation before deleting data, automatic backups, print layout, `/healthz`.

Clinic setup is in [DEPLOYMENT.md](DEPLOYMENT.md); security in [SECURITY.md](SECURITY.md).

## Setup (Windows, VS Code terminal, PowerShell)

```
cd DialysisLifeline
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```
If PowerShell blocks the activate script, run once:
`Set-ExecutionPolicy -Scope Process RemoteSigned`.

## Run

```
python -m unittest discover -s tests -t .      # all tests
python app.py                                  # dashboard at http://127.0.0.1:8000
python app.py --port 8001                      # if 8000 is busy
python app.py --live --region sample/region_example.json     # live mode (create accounts first)
python make_feed.py                            # fresh fictional feed, then use "Import file"
python run_experiments.py                      # V2 experiments (about 1 minute)
python run_experiments.py --quick              # tiny check on throw-away seeds
```
Saved patients, reports and approvals go to `data/`. There is **no online sync button, by design**: in a flood there may be no internet and patient data should not need a server/account — sharing Excel/CSV/JSON files by USB/WhatsApp/e-mail *is* the sync, imported offline.
Experiment results go to a **new time-stamped folder** in `results/`; the dashboard
section "Policy results (simulated, V2)" shows the newest one.

## The screen (v2.11 clarity redesign)

Overview is a flood-morning board. Most dialysis patients are prescribed
treatment 2–3 times a week, not every day — so in a flood, staff follow up
**every patient every day**, because a missed session can become dangerous
and roads can close within hours. The first screen tells that story in
plain words: big counts (due today, due tomorrow, safe plan ready, act
now, trusted roads) and the 5 questions staff answer in order — who must
be treated, which roads can be trusted right now, what the safe plan is,
who to call/help first, and approve/print/phone. The **Act now** list is
the call list in order: patients with no safe slot first (with the reason
and the referral/relocation/ambulance next step), then follow-up calls,
including patients with no phone. A built-in **Start 2-minute demo**
button walks through the real pages with step cards for presenting.

Seven pages: **Overview** (flood-morning board, Act now list, plan check,
credibility card, city-map preview), **Map** (simple two-column
city diagram: villages left, centres right, only direct roads drawn,
city-synced patient dropdown, "Tell the patient" instruction card,
zoom/stretch), **Patients** (registry form + Excel/CSV import; search,
filter, sort, approve), **Centres** (four demo cities only, plain
Working/Power out/Water out status; referral centres collapsed),
**Roads** (selected city's roads in plain sentences grouped
Blocked/Unknown/Clear; one-tap reports + Excel/CSV/JSON import), **About** (complete
project overview in plain words: problem, how it works, what each AI part
decides and never decides, safety/security, honest limits, hospital
adoption) and **Insights** (method comparison, audit log, simulated
results). Every non-overview page has a **Back** button (previous page, else
Overview). It works on phones, has light/dark themes, and every control is
reachable by keyboard. The logo is `static/logo.svg`.

**City-focused map (v2.9, Dadu added v2.12):** one selected city at a
time (Sahiwal by default; Pakpattan, Kamalia and Dadu, Sindh -- the most
vulnerable city case, with its own centres, patients D01-D08 and roads
inside the app) on its own Map tab,
specially made for viewing/zooming/stretching. Villages/areas are spread
out on a readable schematic layout (positions approximate, labelled),
patient home pins are area-level with codes and act-now colour, referral
towns are small edge arrows only — no squeezed cluster, no long gateway
lines (the v2.7/v2.8 screenshot problem). Patient registry
(home area/address/landmark/phone/schedule) and centre data
(name/area/machines/groups/power/water) are fed by form or plain
Excel/CSV templates for non-technical staff; address/phone are masked
for viewers, audited, and never exported. Planner: most placed, then
own-city centre first, referral outside only if local is impossible.
Demo: 19 of 20 placed, trusted roads 112/122, P09 (Malka Hans) honestly
refused, P10 referred (no local centre), D01 (Johi) rerouted to Dadu
North around a blocked road. Still **no internet, no tiles**.
Full rationale/research/privacy/adoption: `docs/CITY_FOCUS.md`.

**Credibility, honestly:** no planner can be 100% guaranteed. v2.4 earns
trust with checkable evidence instead — deterministic planning (same data,
same plan), per-patient route evidence (objective, roads used, oldest
report age, rejected alternatives), prediction uncertainty labels,
independent verification, fail-safe refusal on stale/unsafe data, and staff
approval. Patient records: role-gated CSV export with a warning (viewers
cannot export), audit of record views/exports, and full security headers.
Hospital adoption: `docs/ARCHITECTURE.md` + `docs/HOSPITAL_ADOPTION.md`
(adapter seams in `dialysis/adapters.py`).

**About "correct data":** no software can promise 100% correct data. What this version does: it validates every input, re-checks every placement with an independent verifier (10 rules) before approval, ignores road reports that are blocked, unknown or too old, shows how old the data on screen is, and flags when the screen cannot reach the program. It cannot know whether a road report is *true*; people must keep reports fresh.

## Safety rules (tested)
Same infection group; no machine double booking; early sessions only with doctor
approval; blocked, unknown or over-3-hour-old road reports are never trusted; a route
there **and** back is required; unplaced patients are listed with reasons; when patients
cannot be placed the dashboard suggests referral or relocation.

## V2 results (run `run_20261206_172023`, 50 test seeds, synthetic)
Mean ± 95% CI over 50 simulated scenarios (200 nodes, 35 patients, 3 centres). "Safe"
means placed and no road on either journey was blocked in the hidden truth when crossed.

| Policy | Placed % | Failed trips % of placed | Safe placements % |
|---|---|---|---|
| A trust any "open" report | 51.7 ± 5.6 | 53.1 ± 7.5 | 22.3 ± 3.6 |
| B max report age at planning | 10.8 ± 2.4 | 39.0 ± 11.2 | 6.1 ± 1.8 |
| D max report age at departure | 0.0 | n/a | 0.0 |
| C strict (reliability-aware) | 37.2 ± 2.8 | 28.0 ± 5.9 | 27.0 ± 3.1 |
| C middle | 57.8 ± 2.6 | 33.1 ± 5.6 | 38.6 ± 3.6 |
| C max coverage | 91.7 ± 2.3 | 45.6 ± 5.1 | 49.5 ± 4.6 |
| Oracle (knows the truth) | 82.7 ± 3.9 | 0.0 | 82.7 ± 3.9 |

What this does and does not show:
* Paired differences (same seeds) show every C variant has more safe placements than A
  (strict +4.6 [1.5, 7.7] points; middle +16.2; max +27.1). C is **not** better on every
  measure: the strict variant places fewer patients than A (-14.5 points).
* Failed-trip rates are high for every policy. The simulated flood and the report
  noise/delay are harsh invented assumptions, so absolute numbers say nothing about
  real floods. Only the comparisons between policies on identical scenarios are meaningful.
* D places nobody **by construction**: with reports every 1.5-8 h, almost every report is
  older than 3 h at departure. This is a finding about the rule, not a bug.
* "C max coverage" places more patients than the Oracle's 82.7%, because it accepts
  risky journeys; its high failure rate shows the cost. The Oracle is a feasibility
  benchmark, not proven cost-optimal.
* C's parameters (decay rate, penalty, minimum journey reliability) were chosen on 20
  separate calibration seeds, then frozen before the test seeds were run.

## Live mode quick start
```
python manage_users.py add admin1 admin          # asks for a password
python manage_region.py check sample/region_example.json
python app.py --live --region sample/region_example.json
```
`sample/region_example.json` is fictional. Use `python manage_region.py template > region.json` for your own.

## Road reports: Excel/CSV for non-technical data gatherers (or JSON)

Road data gatherers do **not** need JSON. On the Roads page, download the
**Excel template** (`sample/road_reports_template.xlsx`, also a CSV version),
fill in plain columns — From place | To place | Road status
(Open/Blocked/Unknown) | Water depth cm | Date | Time | Reported by
(optional) | Notes (optional) — using place names as shown on the map
(e.g. Malka Hans, Pakpattan demo centre) or codes (PAK2, CPAK), then send the
file to the coordinator by USB stick, WhatsApp file or e-mail. The coordinator
imports it with **Import Excel/CSV/JSON**; no internet is needed. Dates are
day/month/year in Pakistan time unless a Timezone column says otherwise.
Import is all-or-nothing: one wrong row imports nothing and the program names
the row and problem. Newest report wins; only fresh (≤3 h) open reports are
trusted, exactly as before. Macros are refused, formulas are never run, and
old `.xls` files must be saved as `.xlsx` first. The template is generated
from the current map, so its "Place names" sheet always matches your region.

JSON still works for road reports:
```
{"reports": [{"a": "V1", "b": "J1", "status": "open", "reported_at": "2026-12-09T05:00:00+05:00", "water_cm": 5}]}
```
`status` is open, blocked or unknown; `reported_at` needs a time zone.

## Honest limitations
* E4-E6 from the blueprint (full sensitivity grid, scale tests, fairness ablation) are
  **not done**. A fairness table by hazard/distance band is saved in `e3_policies.json`
  but not analysed here.
* Process disclosure: seed 2001 was run once during debugging, so test seeds were moved
  to 5001+ and never used in development. The first calibration objective chose
  an unacceptable failure rate; I added the capped variants C20/C30/Cmax after seeing
  calibration-seed results (not test seeds). An early bug gave hbv and hcv machines the
  same id; it is fixed and has a regression test, and the reported run is after the fix.
* Reliability independence between roads, a binary passable/blocked model (vehicle
  water limits are V1 only), and age measured at leg departure rather than at each road
  are simplifications. All parameters are assumptions.
* V1 demo clock is fixed at 06:00 while V1 report ages use the real clock.
* Live mode (v2.0) is new: roles, audit log, backups, https and region files are tested automatically
  (`tests/test_live_*.py`, `test_deploy.py`) but were never used by real staff or on a real clinic network.
* Accounts are managed from the command line (`manage_users.py`); there is no user screen, two-factor log-in
  or e-mail password reset. Saved files are not encrypted (use disk encryption).
* No Urdu or other language; English only. Map corridors are approximate geometry, not GIS navigation; real road geometry needs the GeoJSON/OSRM step in docs/MAP_DATA.md.
* Docker files are untested; the GitHub Actions workflow has not yet run (it needs a pushed repository).
* Demo mode has no authentication. Installation was verified on Windows (Python 3.13.3, pinned requirements); the full Windows UI run and a real https server are not yet verified (only a
  local self-signed test certificate, in `tests/fixtures`, test use only).
* The escalation banner logic is simple; in the v2.2 demo it is triggered by P09, who cannot be placed safely.
* ML scores (SVC, RF) come from synthetic data and have no real-world meaning.

## Tests
314 tests with the standard library (`unittest`): safety rules, routing (A* = UCS cost,
heuristic admissible, greedy not optimal), CSP/GA, validation, storage, sync, server,
and for V2 the **information-boundary tests** (changing the hidden truth with the same
visible reports changes no plan; planner modules do not import simulator modules),
reliability maths, matching vs brute force, oracle and evaluator.
