# City-focused redesign (v2.9) — one city, its centres, its patients

## The idea (from the project owner, after field screenshots)

Screenshots of v2.7/v2.8 showed the problem plainly: opening a town's
local map squeezed its villages into a tiny cluster in one corner, long
lines to neighbouring towns dominated the picture, and labels overlapped
even when zoomed. The owner's proposal:

> Limit the scope to **one selected city**. Show the dialysis centres
> **within that city**, feed patient home/address data and centre data
> into the system, and guide patients — including village and
> small-village patients — to a nearby centre in a crisis. Give the map
> its own tab/option specially designed for viewing, zooming and
> stretching it.

Research supports this, with one improvement: keep referral to other
cities as a visible fallback (small edge arrows), because a city centre
can lose power/water or fill up. Local first, referral only if local is
impossible — never local-only blindness.

## Real-life basis (brief research)

- **Missed dialysis in disasters is itself an emergency.** Floods and
  storms make roads impassable and close units; preparedness guidance
  stresses identifying backup dialysis centres, keeping centre
  name/address/phone and distance from home, planning evacuation routes,
  and registering with local emergency/special-needs services so patients
  can be notified, sheltered and transported
  ([Renal Preparedness Project, preparedness guide](https://www.therenalpreparednessproject.org/preparedness-guide);
  [hurricane guide](https://www.therenalpreparednessproject.org/blog/hurricane-season-and-dialysis-what-you-need-to-know)).
  The National Kidney Foundation similarly advises keeping backup unit
  names/locations/phone numbers, medicine and medical information, asking
  the unit for its disaster plan, and arranging alternative transport if
  community transport fails
  ([NKF, Planning for emergencies](https://www.kidney.org/kidney-topics/planning-emergencies-guide-people-kidney-disease?cb=677&page=17)).
- **Facilities must plan for their patient population and continuity.**
  The CMS Emergency Preparedness Rule for ESRD facilities requires an
  emergency plan based on facility/community risk assessment, addressing
  the patient population, services the facility can provide in an
  emergency, continuity of operations, a communications plan, and a
  system to track staff/patient location during an emergency
  ([ASPR TRACIE, CMS ESRD requirements](https://asprtracie.hhs.gov/documents/aspr-tracie-cms-ep-rule-esrd-requirements.pdf)).
- **Last-mile access decides outcomes.** A centre that exists on a
  district map does not help a village patient whose local road is under
  25 cm of water. That is why v2.9 plans village → own-city centre
  first, with vehicle water limits and trusted-road rules unchanged, and
  honestly refuses (Act now: referral/relocation/ambulance) when no
  safe local option exists — P09 in Malka Hans is the demo example.

These sources are general preparedness guidance, not patient-specific
medical advice, and this prototype is not clinically validated.

## What v2.9 does

1. **Dedicated Map tab.** Full-width large map with stretch/full-screen
   button, city selector (Sahiwal default; other towns selectable, one
   city at a time), clean spread-out schematic layout designed for
   readability (centres in the middle, villages/areas on a wide ring —
   not squeezed lat/lon; positions labelled approximate), only that
   city's villages/areas, centres, patient home pins (area level, code,
   act-now/due/placed colour), road status, selected patient route
   home → centre, zoom/pan/pinch/reset, click details, legend, and
   referral towns as small edge arrows only. Overview keeps the crisis
   workflow plus a small preview linking to the Map tab; the
   intermingled multi-town local view is gone from Overview.
2. **Feed the data.** Patient form: home area/village, address/landmark,
   phone number, can-phone, schedule, due day, doctor-approved-early.
   Centre data: name, area, machines/groups, power/water status.
   Excel/CSV templates + import for patients and centres (Patients /
   Centres pages), reusing the road-report spreadsheet parser:
   place-name matching, row errors named, all-or-nothing, macros
   refused, formulas never run, fully offline. Demo: Sahiwal city with
   three demo centres (main, North, South) and patients at home
   areas/villages around Sahiwal, including P09 honestly unplaced;
   other cities remain selectable with their local data.
3. **Planner.** Most patients placed first, then nearest suitable centre
   **within the patient's own city** (machine group, slot, safe route
   there and back), then least travel. Referral outside the city only
   if local is impossible, with the reason shown in the patient detail
   and evidence. Safety rules and the independent verifier are
   unchanged in strength.

## Data-feeding workflow (non-technical staff)

1. Coordinator downloads **Patient Excel template** / **Centre Excel
   template** (generated from the current map, with Instructions and
   Place names sheets).
2. Staff fill plain columns — place names as shown on the map — and send
   the file by USB/WhatsApp/e-mail. No JSON, no internet.
3. Coordinator imports on the Patients/Centres page. Existing patient
   codes update (approval cleared), new codes are added; centre rows
   update name/area/machines/power/water. One wrong row imports nothing
   and is named with the problem.
4. Road reports keep their own Excel/CSV/JSON flow on the Roads page.

## Privacy

Home address + dialysis schedule is sensitive health/location data.

- Patient **codes only, never names**. Demo addresses/phones are fictional.
- Address/landmark/phone number are shown only to authorised roles
  (coordinator/doctor/admin); **viewers receive them masked** from the
  server. Record views and imports are audited; the values themselves
  are never written to the audit log.
- Map pins are **area-level only**, never an exact house.
- Address/phone are **never in the exported plan CSV**.
- Saved files are not encrypted by the app: use disk encryption,
  role accounts, and local governance/consent before any real use
  (see `SECURITY.md`, `SAFETY.md`).

## Global ward adoption — one city file per ward

Any dialysis ward anywhere can adopt this without code change: copy the
hierarchical region file (`sample/sahiwal_hierarchical_region.json`),
replace it with **one city** — its areas/villages, centres, machines,
roads and session times — then feed patients/centres by Excel/CSV and
road reports by Excel/CSV/JSON. Neighbouring cities can be added as
referral towns in the same file, or run as separate ward installs that
refer to each other by phone. See `docs/HOSPITAL_ADOPTION.md` and
`docs/MAP_DATA.md`. Before real use: clinical review of every rule,
vehicle/water assumption and slot; real road/centre data; staff
training; and a paper fallback. Staff approve every plan.
