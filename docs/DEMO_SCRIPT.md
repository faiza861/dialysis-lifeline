# DialysisLifeline — 2-minute demo script

For an AI Lab demonstration. Demo mode uses fictional patients only; no login.
Start the program first (see START HERE in the README) and open
http://127.0.0.1:8000 . If you changed demo data earlier, use
**Roads → Reset demo data** before presenting so the numbers below match.

**Easiest presenting route:** press **Start 2-minute demo** on the Overview
page and click **Next** through the 9 step cards while you talk. The script
below is what to say at each step. (You can also click the pages yourself;
the tour changes no data.)

## The story in one sentence

"Dialysis cannot wait for flood water to go down. Most patients are
prescribed treatment 2–3 times a week — not every day — so during a flood
staff must follow up **every patient every day**: who is due, who can travel
safely there and back, and who needs help now. DialysisLifeline answers
those questions in order, and staff approve every plan."

## Click-by-click (about 2 minutes)

1. **Overview — the flood morning (25 s).** Point at the headline, the big
   counts and the 5 questions. Say: "It is 06:00 in the demo. 11 patients are
   due today and 9 tomorrow; 6 of tomorrow's patients have doctor approval
   to come early today, before roads close. 19 of 20 get a safe suggested
   plan — centre, machine, time, and a safe route there *and* back."
   Point at the green plan-check bar: every placement was re-checked
   independently against 10 safety rules.
2. **Act now list (25 s).** Say: "This is the call list, in order. P09
   lives in Malka Hans, inside Pakpattan. Her own town centre is close —
   but the direct local road is reported blocked, the town road has 25 cm
   of water, too deep for her rickshaw, and an early session needs doctor
   approval she does not have. So the system refuses and tells staff to
   arrange referral, relocation or an ambulance today — it never sends a
   patient on an unsafe road, even a short local one. P06 is next:
   placed at the Pakpattan centre, but flagged for a follow-up call and
   has no phone, so staff reach them through family or a community
   worker."
3. **City diagram — Sahiwal (20 s).** Open the **Map** tab: "Read it
   left to right — patient villages on the left, three demo centres on
   the right, only the direct roads drawn: green clear, red blocked.
   Pick a patient (only Sahiwal patients are listed, so the route always
   matches the map) and read the **Tell the patient** card: which centre,
   when to leave, which road, which road to avoid. No internet needed."
4. **Switch city — Pakpattan (25 s).** Click **Pakpattan**: "Only
   Pakpattan shows now: Bunga Hayat, Malka Hans, Chak Bedi, Peer Ghani,
   Kalyana — real village names from the tehsil union-council list,
   layout positions approximate and labelled — its demo centre, patient
   pins and local roads judged by the same fresh-report rules." Click
   the red Malka Hans road: blocked, why P09 is refused. Pick P06 in
   *Show routes for*: blue = outward, orange = return, only trusted
   local roads. Say: "The planner prefers a suitable centre in the
   patient's own city; referral outside only if local is impossible —
   Yousafwala has no centre, so P10 is referred to Okara, and the reason
   is shown, and the patient dropdown switches city with the map.
   Patient homes and centre data are fed by form or plain
   Excel/CSV templates; address/phone are masked for viewers."
5. **Switch city — Dadu, Sindh (25 s).** Click **Dadu**: "Research scored
   Dadu as Pakistan's most vulnerable dialysis city, so it is a full city
   in the app: Johi, Mehar, Khairpur Nathan Shah, Phulji Station, Sita
   Road, Kakar, Radhan, Wahi Pandhi, two demo centres, eight fictional
   patients D01-D08. D01 in Johi: the direct road to the main centre is
   BLOCKED, so the planner reroutes to Dadu North and the card says which
   road not to use. No road connects Dadu to Punjab, so nobody is sent
   absurdly far; Larkana/Hyderabad are referral only."
6. **Roads — live replanning (20 s).** Open **Roads**: only this city's
   roads, plain sentences grouped Blocked, Unknown/too old, then Clear
   (only fresh "clear" reports count).
   Mark one trusted road **Blocked**, go back to **Overview**, and show
   the counts and Act now list updated at once. (Reset demo data
   afterwards.)
7. **Approve and print (15 s).** Open **Patients**, click
   **Approve all suggestions**, read the confirmation list, confirm, then
   **Print plan** / **Export CSV**. Say: "Nothing is final until staff
   approve; then they phone each patient. Paper is the fallback if the
   computer fails. Tomorrow morning they follow up everyone again."
8. **Credibility + About (20 s).** Back on **Overview**, point at "Why you
   can trust this plan — and its limits": independent check result, road
   evidence freshness, objective, labelled prediction uncertainty. Say:
   "No planner is 100% guaranteed. Credibility is evidence, independent
   checking, fail-safe refusal and staff approval." Open **About** for the
   complete project overview, then use the **Back** button (every page has
   one) to return.
8. **Insights — the AI (15 s).** Open **Insights → AI methods and
   comparison**. One line each: A* and uniform-cost guarantee the fastest
   trusted route, greedy can be longer; CSP backtracking assigns exactly
   under all safety rules, the genetic algorithm is faster but not
   guaranteed; SVC/Random Forest are small helpers trained on synthetic
   data and never decide treatment.

## Likely professor questions — honest answers

- **Is the map real?** Town/village names are real (Sahiwal area,
  Punjab; sources in `docs/MAP_DATA.md`); the city layout is a spread-out
  schematic for readability with positions labelled approximate, drawn
  offline from data in the app — no internet or map tiles, deliberately,
  because a crisis ward may be offline and public tile servers can block
  apps. The centres are demo centres placed at
  each main town (machines invented), village names are sourced from
  tehsil/union-council lists but their local positions are approximate
  offsets labelled demo, patients are fictional, and corridor lines are
  approximate — not turn-by-turn navigation. A hospital would load its
  own GeoJSON/OSM road network and a routing engine (OSRM/Valhalla) as
  documented in `docs/MAP_DATA.md`; safety still comes from the trust
  rules, never from the picture.

- **Do dialysis patients need treatment daily?** No — most are prescribed
  2–3 sessions a week. The *daily* part in a crisis is follow-up: every
  day staff re-check who is due, whether roads are still passable, and who
  missed or may miss a session, because a missed session plus flood travel
  can become dangerous quickly. That daily follow-up loop is exactly the
  5-question workflow on the Overview page.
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
  double booking, early session only with doctor approval. P09's own
  Pakpattan centre is minutes away, but her local road is blocked and the
  alternative is too deep for a rickshaw. Breaking a rule to raise the
  placed count would be unsafe. Instead it puts P09 first on the Act now
  list with a human next step — and if staff report that local road open
  and shallow, she is placed at once (try it on the Roads page).
- **Can another hospital/country use this map?** Yes: copy
  `sample/sahiwal_hierarchical_region.json`, replace towns, villages
  (`level`/`parent`), centres and road lengths with their own — no code
  change, works offline. See `docs/MAP_DATA.md`.
- **Road data gatherers are non-technical — must they write JSON?** No.
  They fill the Excel template (plain columns, place names as on the map,
  status dropdown, Instructions and Place names sheets) and send the file by
  USB/WhatsApp/e-mail; the coordinator imports Excel/CSV/JSON on the Roads
  page, fully offline. One wrong row imports nothing and is named with the
  problem. Newest wins, 3-hour trust unchanged.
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
  local computer with no internet. There is deliberately no "Sync online"
  button: sharing Excel/CSV files by USB/WhatsApp/e-mail is the sync, so it
  works in a flood and patient data needs no server or account. Only four
  city maps are shown (Sahiwal, Pakpattan, Kamalia, Dadu); other towns are
  referral arrows only.
- **What is the success rate?** In the demo scenario 19 of 20 patients get a
  safe suggested slot and 1 is correctly refused with a reason and a next
  step. In the V2 simulations, reliability-aware policies produced more
  *safe* placements than trusting any "open" report on identical scenarios
  (see README) — simulated numbers, not a real-world success rate.
