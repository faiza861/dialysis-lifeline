# Most vulnerable city case study: Dadu, Sindh

Sahiwal stays the main demo (the project owner's city, Sutlej/Ravi belt,
best for her viva). This document selects **one** real-life deployment
case study by scoring candidates. Since v2.12 Dadu is also a **full
fourth city inside the demo app** (Map diagram, Centres, Roads,
patients D01-D08), and it still ships ready to use as a standalone ward
file: `sample/dadu_city_region_EXAMPLE.json` plus Excel/CSV templates
generated for Dadu (`sample/dadu_*_template.xlsx/.csv`). Demo centres,
machines, patients and addresses are fictional and labelled; area
names are real.

## Scoring (1 = low, 5 = high; judgement from sources below)

| City | Flood exposure/history | Dialysis scarcity | Travel burden | Poverty/vulnerability | Data availability | Total |
|---|---|---|---|---|---|---|
| **Dadu** | 5 | 5 | 5 | 5 | 4 | **24** |
| Rajanpur | 5 | 4 | 4 | 5 | 3 | 21 |
| DG Khan | 5 | 3 | 4 | 4 | 3 | 19 |
| Larkana | 4 | 2 (SIUT centre) | 3 | 4 | 4 | 17 |
| Muzaffargarh | 4 | 3 | 3 | 4 | 3 | 17 |
| Thatta | 4 | 4 | 4 | 4 | 2 | 18 |
| Sukkur | 3 | 2 (SIUT centre) | 3 | 3 | 4 | 15 |
| Pakpattan | 4 (2025 Sutlej) | 3 | 3 | 3 | 4 | 17 |

Scores are transparent judgement, not measured indices — no city-level
dialysis registry exists in Pakistan, so burden is inferred from centre
scarcity and travel evidence.

## Why Dadu wins

- **Flood:** Sindh was most heavily affected in 2022; NDMA records Dadu,
  Larkana, Khairpur and Thatta widely devastated, with 8,389 km of Sindh
  roads destroyed ([NDMA Infrastructure Risk Atlas 2025](https://mail.ndma.gov.pk/storage/ia-books/June2025/9ieQeLV3Xzn4Rc4kKXfL.pdf)).
  FAO ranked Dadu among Sindh's worst-hit districts in 2022
  ([Dawn summary](https://www.dawn.com/news/print/1727288)), and FAO 2025
  again lists Dadu first in Sindh for flood-affected agricultural area
  (477 km²). Dadu also flooded badly in 2010 (Johi/Mehar/KN Shah union
  councils evacuated, [Dawn](https://www.dawn.com/news/556471)).
- **Dialysis scarcity:** DHQ Hospital Dadu's dialysis centre only became
  functional again **after 16 years**, as a 10-bed unit run with LUMHS
  Jamshoro; before that, patients from Kachho, Johi, KN Shah, Mehar and
  Moro travelled to Hyderabad/Karachi paying huge transport charges, and
  one patient reported Rs 10,000 taxi + Rs 15,000–20,000 hospital costs
  per visit ([Sindh Courier](https://sindhcourier.com/dialysis-center-at-dadu-hospital-becomes-functional-after-16-years/)).
  SIUT's free centres are in Karachi, Sukkur and Larkana — not Dadu
  ([SIUT satellite centres](https://siut.org/about-us/our-satellite-centres)).
- **Travel burden nationally:** end-stage kidney disease incidence in
  Pakistan is ~100–150 per million with dialysis rate ~15 per million;
  most patients are rural ([SIUT model 2023](https://pmc.ncbi.nlm.nih.gov/articles/PMC10367084/)).
  Travel cost, lodging and distance were the top reasons for missed
  dialysis at SIUT despite free treatment
  ([SIUT access study](https://www.ectrx.org/detail/supplement/2017/15/1/1/46/0)).
- **Vulnerability:** Dadu district is ~75% rural (2023 census: 1.30M of
  1.74M in villages); Johi tehsil literacy is 30.25%
  ([Dadu District](https://en.wikipedia.org/wiki/Dadu_District)).
  Non-technical Excel data gathering and plain instructions matter here.
- **Runner-up Rajanpur:** NDMA most-at-risk, worst-affected Punjab
  district in 2022 with DG Khan, hill-torrent floods
  ([Dawn](https://www.dawn.com/news/1705935)) — a ward there copies the
  Dadu file the same way.

## The Dadu example (in the app since v2.12, and ready to use standalone)

- Areas (real tehsil/union-council names, approximate layout positions):
  Johi, Mehar, Khairpur Nathan Shah, Phulji Station, Sita Road, Kakar,
  Radhan, Wahi Pandhi — from Dadu's four tehsils (Dadu, Johi, Khairpur
  Nathan Shah, Mehar; 52 union councils)
  ([District Disaster Risk Management Plan, Dadu](http://spopk.org/wp-content/uploads/2019/11/dadu-drm-plan-draft-1.1.pdf)).
- Centres: Dadu (main) + Dadu North **demo** centre — fictional capacity;
  a real ward replaces machines/groups/power/water with its own via the
  centre template. Referral arrows: Larkana (SIUT) and Hyderabad, the
  real referral directions patients historically travelled.
- Templates generated for Dadu place names:
  `sample/dadu_road_reports_template.xlsx`, `dadu_patients_template.xlsx`,
  `dadu_centres_template.xlsx` (+ CSV twins). Non-technical gatherers in
  Johi/Mehar/KN Shah fill road rows; coordinator imports offline.
- Run it: `python app.py --live --region sample/dadu_city_region_EXAMPLE.json`
  (create staff accounts first; see README/HOSPITAL_ADOPTION).

## Crisis improvements included (no feature bloat)

1. **Pre-monsoon readiness checklist** — `docs/PRE_MONSOON_CHECKLIST.md`:
   verify registry, centre power/water/fuel, referral phone numbers,
   printed plan + patient cards, USB backup, road-gatherer roster.
2. **Printable patient instruction card** —
   `sample/patient_instruction_card.md`: one page per patient (code,
   centre, schedule, what to do if road flooded, who to call), filled by
   staff, no app needed at the patient's home.
3. **Centre outage handling** already in the planner: mark power/water
   off on the Centres page and patients replan to the other centre or
   referral, approvals flagged — now documented in the checklist.

Honest limits: student prototype, not clinically validated, demo
capacity/patients fictional, layout approximate not navigation, road
distances are planning assumptions a Dadu ward must confirm locally.
