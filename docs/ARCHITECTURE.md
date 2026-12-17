# Architecture — DialysisLifeline

Plain-language map of the code, so a hospital IT team or a new student can
change one part without breaking the safety core.

## The pipeline (every time the screen asks for the state)

```
patients + road reports + centre status        (storage.py / region.py)
        |
knowledge.py   facts (triples) + hard safety rules, human-readable reasons
        |
search.py      A* fastest TRUSTED route there and back (UCS/greedy for comparison)
        |
scheduler.py   CSP backtracking: most patients placed, then least travel
               (genetic algorithm only as a labelled fallback)
        |
ml.py          SVC follow-up prompt + Random Forest travel minutes (synthetic)
        |
verify.py      INDEPENDENT re-check of every placement against 10 rules
        |
planner.py     assembles rows, evidence, credibility block, approvals
        |
server.py      HTTP, roles, sessions, audit, security headers
        |
static/        plain HTML/CSS/JS, no build step, works offline
```

## Module boundaries

| Module | Owns | Must never do |
|---|---|---|
| `dialysis/knowledge.py` | Safety rules and rejection reasons | Trust a blocked/unknown/stale road |
| `dialysis/search.py` | Route finding on trusted roads only | Decide a road is safe |
| `dialysis/scheduler.py` | Assignment objective (placed first, then travel) | Put an unsafe option in a domain |
| `dialysis/ml.py` | Advisory predictions with uncertainty | Decide treatment or override rules |
| `dialysis/verify.py` | Independent second check | Share code paths with the scheduler |
| `dialysis/planner.py` | Orchestration, evidence, approvals | Approve on behalf of staff |
| `dialysis/auth.py` / `audit.py` | Accounts, roles, sessions, audit chain | Store/log plain passwords |
| `dialysis/server.py` | HTTP boundary, headers, role enforcement | Trust the browser's role checks |
| `dialysis/region.py` / `storage.py` | Your map and saved data | Invent patients, roads or approvals |
| `dialysis/adapters.py` | Protocols for hospital replacement parts | Weaken the safety contract |
| `dialysis/v2/` | Seeded flood simulator + policy experiments | Leak hidden truth into planning |

## Credibility design (why "100% guaranteed" is the wrong promise)

No planner can be 100% credible. This design earns trust differently:
deterministic output (fixed seeds, sorted options, explicit tie-breaking —
same data in, same plan out), evidence on every suggestion (objective, roads
used, oldest report age, rejected alternatives with reasons), an independent
verifier, labelled prediction uncertainty, fail-safe refusal on stale/unsafe
data, and human approval for every plan. The Overview "Why you can trust
this plan — and its limits" card surfaces exactly this, live.

## Changing things safely

* New safety rule: add it in `knowledge.py`, mirror it in `verify.py`, add a test.
* New data source: implement an adapter in `adapters.py`; keep unknowns unknown.
* New model: keep it advisory, show uncertainty, never gate safety on it.
* Run the full suite (`python -m unittest discover -s tests`) before and after.
