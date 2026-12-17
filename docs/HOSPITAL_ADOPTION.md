# Hospital adoption guide — from prototype to your unit

DialysisLifeline is a student prototype: **not a medical device, not
clinically validated**. A hospital can adopt the *design and code structure*,
but real use needs the validation and governance below. Nothing here makes
the software "100% credible" — credibility is evidence, independent checking,
labelled uncertainty, fail-safe refusal and accountable human approval.

## 1. Plug in your own data (no core changes)

* **Your map:** copy `sample/region_example.json`, replace places, roads,
  centres, machines (with infection groups), session times and vehicle
  speeds. Start with `manage_region.py`. Roads start *unknown* (untrusted)
  until your staff report them — that is deliberate.
* **Your patients:** patient **codes only** (never names/phones/addresses in
  this app). Enter via the Patients page, or implement `PatientSource`
  (`dialysis/adapters.py`) against your EHR export.
* **Your road reports:** staff one-tap reports, Excel/CSV template import
  for non-technical data gatherers (download the template from the Roads page;
  it is generated from your region, with a Place names sheet; gatherers fill
  plain columns and send the file by USB/WhatsApp/e-mail, coordinator imports
  offline), JSON import, or the sync feed;
  or implement `RoadReportSource` against an authority feed. Reports must
  carry a timestamp; stale reports are refused automatically.
* **Your models:** replace `ml.py` behind `TravelTimeModel` / `FollowUpModel`.
  Contract: travel model estimates minutes only; follow-up model is advisory
  only. Neither may mark a road usable or decide treatment.

## 2. Configure the clinical assumptions (clinical sign-off required)

Review every number with your nephrology and transport leads: vehicle water
limits, report-age limit, session length, pick-up lead time, due-day and
early-session policy, infection-group machine rules. These ship as demo
assumptions (`dialysis/config.py`, region file) and are wrong for your unit
until your clinicians say otherwise.

## 3. Deploy securely

* Live mode only, on the clinic network, behind HTTPS (see `DEPLOYMENT.md`
  and `SECURITY.md`). Never expose the built-in server to the public internet.
* Create named accounts per staff member (`manage_users.py`); least-privilege
  roles: viewer (look only, no export), coordinator, doctor, admin.
* Full-disk encryption on the host; encrypted, off-device backups; test restore.
* Keep the audit log; review it. Patient codes only in the app and exports;
  exported CSVs go to approved encrypted storage and are deleted after use.

## 4. Validate before trusting it with real planning

* Shadow-mode trial: run beside your current process, compare decisions,
  record every disagreement and every refusal.
* Local data validation: road-report accuracy/freshness, travel-time error,
  follow-up prompt usefulness. Retrain or remove the synthetic models.
* Failure drills: power cut, centre closure, road closing mid-day, computer
  failure (paper plan), stale reports. Approvals must flag, never silently keep.
* Governance: named clinical owner, change control for rules/limits, staff
  training, incident reporting, periodic re-validation. Regulatory review
  for your jurisdiction before any patient-facing use.

## 5. Daily operating rhythm (the workflow the UI encodes)

Every flood morning: due list -> fresh road reports -> centre status ->
review safe plan + evidence -> Act now calls (no-slot patients first:
referral/relocation/ambulance) -> doctor approval -> print/phone -> follow
up every patient again tomorrow. Treatment is prescribed 2-3x/week for most
patients; **follow-up** is daily during the crisis.

## City (hierarchical) region file — v2.9, one city file per ward

Use `sample/sahiwal_hierarchical_region.json` as the template for a real
ward: district-level towns, each with local villages/areas/centres
(`"level": "local", "parent": "<town id>"`), local + inter-town roads,
machines and session times. Any dialysis ward anywhere in the world
copies this file, replaces names/coordinates/centres with its own, and
gets the one-city-at-a-time offline map and own-city-first planning with
no code change. Feed patients (home area/address/phone/schedule) and
centres (name/area/machines/power/water) by form or the Excel/CSV
templates on the Patients/Centres pages; address/phone are masked for
viewers, audited, and never exported. See `docs/CITY_FOCUS.md`. The loader validates the hierarchy and names the exact
place/problem (missing parent, parent not a town, town with a parent).
Old flat region files still load unchanged. Full format and data-source
notes: `docs/MAP_DATA.md`.
