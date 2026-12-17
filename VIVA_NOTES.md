# Viva notes: what each file does

## Entry points
* `app.py` start the dashboard (trains the small models, starts the server).
* `run_experiments.py` V2 pipeline: calibrate on calibration seeds, freeze, run E1-E3 on test seeds, save a new folder.
* `make_feed.py` writes a fictional road-report file with current time stamps.

## V1 `dialysis/`
* `config.py` every constant (slots, 3-hour limit, water limits).
* `world.py` the fictional demo map, patients and centres.
* `knowledge.py` triples `(subject, relation, object)` and rule functions returning a reason when violated.
* `search.py` A*, uniform cost, greedy on the road graph; heuristic is straight-line time, so A* stays optimal.
* `scheduler.py` CSP with backtracking (MRV, bound, node limit), a genetic algorithm, and a comparison.
* `ml.py` SVC (follow-up call) and Random Forest (travel time), synthetic data, trained at start-up (no pickle).
* `validation.py`, `reports.py`, `storage.py`, `sync.py`, `export.py` input checks, report trust, atomic saves, https sync, CSV with formula-injection guard.
* `planner.py` ties it together; approvals are re-checked on every replan.
* `server.py` built-in `http.server`; JSON-only changes, Host check, size limit, `/api/results` read-only.

## V2 `dialysis/v2/`
Planner side (never sees the truth): `reportstore`, `reliability`, `routing`, `policies`, `allocation`, `plan`.
Simulation side: `flood`, `observations`, `oracle`, `evaluation`, `experiments`.
`scenario` and `config` are shared inputs. A test enforces the boundary.
* Reliability: `r = r0 * exp(-lambda * age)`, age = departure - report time; route reliability is the product; cost = minutes + beta * (-ln r).
* Allocation is an exact assignment (`scipy linear_sum_assignment`): first most patients placed, then least cost.

## Likely questions
* Why not CSP/GA in V2? One session per patient is a matching problem; exact matching is simpler and optimal. CSP/GA stay in V1.
* Why is D empty? Reports are older than 3 h at departure; structural.
* Can you claim C is best? No: it improves safe placements over A in these simulations but the strict variant places fewer patients, and all numbers are synthetic.
* What changed from the starter? Fixed GA crash with 1 patient, loopback URL check, atomic saves, approvals re-validated, many safety checks, tests.

## Live-mode files (added in v2.0)
* `dialysis/auth.py` scrypt password hashes, roles/permissions table, lock-out, in-memory sessions.
* `dialysis/audit.py` append-only log; each line holds the SHA-256 of the previous one (tamper-evident).
* `dialysis/region.py` loads and strictly validates a region file; roads start unknown.
* `dialysis/backup.py` rotating copies of the data folder; `backup_restore.py` restores.
* `manage_users.py`, `manage_region.py`, `backup_restore.py` command-line admin tools.
* `server.py` now also: login/logout/password, role checks per route, Origin and Host checks, audit calls, `/healthz`, https support.
* Why the early-session flag is doctor-only: it is a clinical decision, so the server refuses coordinators.
* Why unknown roads at start: a missing report must never be read as "open".
* Why same-time reports keep the worse one: if two reports disagree and cannot be ordered, caution wins.
