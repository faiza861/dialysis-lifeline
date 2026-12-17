# DialysisLifeline — 2-minute demo script

For an AI Lab demonstration. Demo mode uses fictional patients only; no login.
Start the program first (see START HERE in the README) and open
http://127.0.0.1:8000 . If you changed demo data earlier, use
**Roads → Reset demo data** before presenting so the numbers below match.

## The story in one sentence

"During a flood, dialysis patients still need treatment on schedule. This
program checks which roads are safe right now, suggests a centre, machine and
session for each patient, explains anyone it cannot place safely, and staff
approve every plan."

## Click-by-click (about 2 minutes)

1. **Overview — the workflow (20 s).** Point at *Today's workflow* and the
   "What needs attention first" line. Say: "9 of 10 fictional patients are
   placed safely. P09 is not placed, and the program says why instead of
   guessing." Point at the green plan-check bar: every placement was
   re-checked independently against 10 safety rules.
2. **The unplaced patient (25 s).** In *Needs staff attention*, click
   **Show details** for P09. Explain: "P09 travels by rickshaw, which may not
   cross water deeper than 15 cm. The only route still open tomorrow is
   25 cm deep, and an earlier session needs doctor approval. So the system
   refuses and tells staff to arrange referral, relocation or an ambulance
   transfer — it never sends a patient on an unsafe road."
3. **A placed patient and the map (25 s).** Pick a placed patient (for
   example P01) in *Show routes for*. Show the blue outward and orange return
   routes and the "Why this suggestion?" box: machine matches infection
   group, session fits the due day, both routes use only trusted roads.
4. **Roads — live replanning (25 s).** Open **Roads**. Point out trusted vs
   blocked/unknown/too-old reports. Mark one trusted road **Blocked** with
   its quick-report button, go back to **Overview**, and show the plan and
   counts updated at once. (Reset demo data afterwards.)
5. **Approve and print (15 s).** Open **Patients**, click
   **Approve all suggestions**, read the confirmation list, confirm, then
   **Print plan** / **Export CSV**. Say: "Nothing is final until staff
   approve; paper is the fallback if the computer fails."
6. **Insights — the AI (10 s).** Open **Insights → AI methods and
   comparison**. One line each: A* and uniform-cost guarantee the fastest
   trusted route, greedy can be longer; CSP backtracking assigns exactly
   under all safety rules, the genetic algorithm is faster but not
   guaranteed; SVC/Random Forest are small helpers trained on synthetic
   data and never decide treatment.

## Likely professor questions — honest answers

- **Where is the AI?** Knowledge triples with explicit safety rules; A*
  compared with uniform-cost and greedy search for routes; CSP backtracking
  compared with a genetic algorithm for scheduling; SVC (follow-up call)
  and Random Forest (travel time) trained on synthetic data; plus a seeded
  flood simulator (V2) that compares road-trust policies.
- **How accurate is it?** There is no real-world accuracy claim. The ML
  models and flood results use synthetic/simulated data; they show the
  methods work and let us compare policies on identical scenarios. Real
  accuracy would need real, labelled hospital and road data.
- **Why does it refuse to place P09 instead of trying harder?** Because
  safety rules are hard constraints: trusted road there *and* back, water
  depth within the vehicle limit, correct infection-group machine, no
  double booking, early session only with doctor approval. Breaking one to
  raise the placed count would be unsafe.
- **What if a road report is wrong or old?** Reports older than 3 hours,
  blocked or unknown roads are never trusted. The program cannot know
  whether a fresh report is true — staff keep reports fresh, and approvals
  are re-checked and flagged if a route stops being safe.
- **Can a hospital use this today?** As a prototype to adapt, yes: live
  mode has staff login, roles, audit log, backups and a region file for a
  unit's own places/roads/centres. Before real use a clinical team must
  confirm every assumption in SAFETY.md (water limits, speeds, session
  times), train/validate models on real data, and get independent review.
  It is decision support, not a medical device, and is not clinically
  validated.
- **Why offline-first?** Floods cut connectivity. The planner runs on one
  local computer with no internet; optional HTTPS sync only downloads newer
  road reports, and saved data is kept if sync fails.
- **What is the success rate?** In the demo scenario 9 of 10 patients get a
  safe suggested slot and 1 is correctly refused with a reason. In the V2
  simulations, reliability-aware policies produced more *safe* placements
  than trusting any "open" report on identical scenarios (see README) —
  simulated numbers, not a real-world success rate.
