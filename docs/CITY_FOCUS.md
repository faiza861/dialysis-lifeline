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


## v2.10 — curated cities, no online sync (Pakistan research)

Field screenshots showed eight city chips and a disabled "Sync online"
button with technical instructions. Both confused the demo, so v2.10
keeps only what is necessary and clearly visible:

- **Three city maps only: Sahiwal, Pakpattan, Kamalia.** Sahiwal is the
  main demo city (three centres, most patients). Pakpattan is in the
  Sutlej flood belt — OCHA's September 2025 update lists Pakpattan,
  Okara, Kasur, Arifwala and Bahawalnagar under Sutlej "high flood"
  warning, with eastern Punjab's worst flood affecting ~3.9 million
  people ([OCHA, Pakistan Monsoon Floods 2025 Flash Update #6](https://www.unocha.org/publications/report/pakistan/pakistan-monsoon-floods-2025-flash-update-6-04-september-2025)).
  Kamalia (Ravi side) is the third. Chichawatni, Arifwala, Harappa,
  Yousafwala and Okara remain in the planner graph as **referral arrows
  only** — referral still works, the map stays readable.
- **Why these areas are vulnerable:** NDMA's Infrastructure Risk Atlas
  (2025) classifies south Punjab districts DG Khan, Rajanpur and
  Muzaffargarh among Punjab's most flood-at-risk, and records Sindh as
  most heavily affected in 2022 (Dadu, Larkana, Khairpur, Thatta widely
  devastated; 8,389 km of roads destroyed)
  ([NDMA Infrastructure Risk Atlas 2025](https://mail.ndma.gov.pk/storage/ia-books/June2025/9ieQeLV3Xzn4Rc4kKXfL.pdf)).
  FAO's 2022 assessment likewise ranked Dadu among Sindh's worst-hit and
  Rajanpur/DG Khan among Punjab's ([Dawn summary of FAO assessment](https://www.dawn.com/news/print/1727288)).
  So `sample/dadu_city_region_EXAMPLE.json` is a copy-and-edit one-city
  example for a high-vulnerability Sindh ward (demo centres, approximate
  layout) — kept as a file, not cluttering the demo UI. A Rajanpur/DG Khan
  ward would copy it the same way.
- **Dialysis burden and travel:** Pakistan's end-stage kidney disease
  incidence is estimated at 100–150 per million population with a
  dialysis rate of only ~15 per million, and most patients live rurally,
  far from city centres ([SIUT model, Transplant International 2023](https://pmc.ncbi.nlm.nih.gov/articles/PMC10367084/)).
  At SIUT Karachi, travel cost (33.2%), lodging (30.9%) and long distance
  (20.1%) were the main reasons for missed dialysis despite free
  treatment ([SIUT access study](https://www.ectrx.org/detail/supplement/2017/15/1/1/46/0)).
  That is exactly why one-city scope + patient home areas + nearest
  suitable centre + safe-road planning is the life-saving core: it cuts
  the travel that makes patients miss sessions, especially in floods.
  No reliable city-by-city dialysis patient registry exists for Pakistan,
  so the demo does not claim Sahiwal has "the most" patients nationally;
  it is the main demo city because the project is based there and the
  Sutlej/Ravi belt around it flooded in 2025.
- **No "Sync online" button.** In a crisis there may be no internet, and
  patient data should not need a server or account. Sharing Excel/CSV/JSON
  files by USB stick, WhatsApp file or e-mail *is* the sync: it works
  offline, staff control what leaves the ward, and nothing fails exactly
  when it is needed most. (Legacy backend sync code remains unused by the
  UI; no visible option or setup instruction is shown.)
- **Feed your city data — one guide** (About page and help): Patients
  page (home area/address/phone/schedule), Centres page
  (name/area/machines/power/water), Roads page (plain Excel from
  non-technical gatherers). Duplicated technical text removed.
- Sahiwal label fixes: narrower village ring so "Gulistan" is never cut,
  label halos, shorter referral labels anchored inside the map, patient
  pins placed outward from the home area, and act-now counts on city
  chips taken from the same Act now list as the Overview.

## v2.11 — clarity redesign (field screenshots)

The v2.10 ring layout still drew every village-to-centre, village-to-
village and centre-to-centre road as an intermingled mesh, labels and
patient pins collided, the patient dropdown could show a Pakpattan
patient (P06) over the Sahiwal map with no route, the Centres page
listed all 9 centres including old towns, and the Roads page listed
103 coded roads. v2.11 fixes all four decisively — simple over complete:

- **Two-column diagram:** villages left (labels to their left), centres
  right (labels below), only direct village-to-centre roads by default
  (all-roads advanced toggle), word-labelled BLOCKED/UNKNOWN roads,
  pins above home villages, other roads faded behind the selected
  route, referral towns as one bottom line. Even row spread means
  labels/pins cannot overlap (replica-tested for all three cities).
- **City/patient sync:** dropdown lists only the selected city's
  patients; switching city selects its first patient; selecting a
  patient switches to their city.
- **Tell the patient card:** centre, leave/session times, route,
  roads to avoid, return, phone/family action; act-now = do not
  travel + referral/ambulance.
- **Centres:** three demo cities only (5 centres) grouped with city
  chips and plain Working/Power out/Water out status; referral centres
  collapsed under advanced.
- **Roads:** selected city's roads only, plain names, grouped
  Blocked / Unknown-too old / Clear, one plain sentence per road.
- Template instruction sheets are generated from the region itself,
  so Dadu templates show Dadu examples and true row counts.


## v2.12 — Dadu inside the app (fourth curated city)

Field feedback: the app showed only Sahiwal/Pakpattan/Kamalia centres,
patients and roads — no Dadu centre or patient information, because
Dadu existed only as a sample region file. v2.12 makes Dadu a full
fourth curated city everywhere: Map chip + two-column diagram (Johi,
Mehar, Khairpur Nathan Shah, Phulji Station, Sita Road, Kakar, Radhan,
Wahi Pandhi; Dadu + Dadu North demo centres), Centres group, Roads
filter (17 roads in plain sentences), patients D01-D08 with demo home
areas/addresses, Tell-the-patient card, dropdown sync. Demo: 20
patients, 19 placed, P09 still act-now, D01 (Johi) rerouted to Dadu
North around a BLOCKED direct road. Dadu is a disconnected graph
component — no road to Punjab — so own-city placement is guaranteed by
construction; Larkana/Hyderabad are referral arrows only. Centres main
list is now 7 (Sahiwal 3, Pakpattan 1, Kamalia 1, Dadu 2); label/pin
replica tests cover all four cities.
