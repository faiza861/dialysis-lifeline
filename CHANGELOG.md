# Changelog

## 2.8 (Excel/CSV road reports for non-technical data gatherers)
* **Roads page imports Excel (.xlsx), CSV and JSON.** Non-technical gatherers fill plain columns (From place, To place, Road status Open/Blocked/Unknown, Water depth cm, Date, Time, optional Reported by/Notes/Timezone) using place names as shown on the map or codes, then send the file by USB/WhatsApp/e-mail; the coordinator imports it offline. Success reads "19 road reports imported, X roads changed"; a wrong row imports nothing and is named with the problem and examples.
* **Templates included and downloadable in the app:** `sample/road_reports_template.xlsx` (formatted, status dropdown, Instructions sheet, Place names sheet listing every place name+code, 19 example rows matching the demo) and `sample/road_reports_template.csv`. Templates are generated from the current map, so a hospital's own region gets its own place list with no code change.
* Dates day/month/year or ISO, times 8:40 PM or 20:40, Excel date/time cells understood; Pakistan time by default, optional Timezone column. All-or-nothing import, newest wins, 3-hour trust and audit unchanged. Standard-library-only XLSX parser (no new dependency): macros refused, formulas never run, size/row/zip guards; old `.xls` must be saved as `.xlsx`. Demo unchanged 9/10, P09 refused.

## 2.7 (two-level offline map: district -> inside each town)
* **District view first, then click a town to go inside it.** Level 1 badges each town with demo centre/referral-only, patient count and Act-now count. Level 2 local map shows the town's main villages/areas, local demo centre, local roads (colour+pattern+symbol status), patients there, selected patient local route, breadcrumb (District view > town) and Back to district map; neighbouring towns are dashed gateways. Zoom/pan/reset, keyboard, 390px, light/dark, print at both levels. Still zero internet: no tiles, CSP `img-src 'self' data:`.
* **Real sourced local names, honestly labelled:** Pakpattan (Bunga Hayat, Malka Hans, Chak Bedi, Peer Ghani, Kalyana), Kamalia, Sahiwal, Chichawatni, Arifwala, Okara, Harappa, Yousafwala villages/areas from tehsil/union-council lists (sources in `docs/MAP_DATA.md`); positions are approximate offsets around the verified town centre, labelled "approximate local layout, demo". Demo centres in each main town (machines invented); Yousafwala referral-only. Administrative truth stated: Sahiwal district = Sahiwal + Chichawatni; Pakpattan/Arifwala, Kamalia, Okara are neighbouring referral districts.
* **Planner integration:** 45 places / 93 roads / 7 centres; local villages and roads are real graph nodes/edges. Demo still 9/10 placed, trusted roads 87/93: most patients treated in their own town, P10 (Noor Shah, Yousafwala) referred to Okara, P09 (Malka Hans, Pakpattan) honestly refused — direct local road blocked, town road 25 cm too deep for a rickshaw, no early-session approval — first on Act now with next action. Safety rules/verifier unchanged in strength; tests updated only where demo data intentionally changed, plus new hierarchy tests.
* **Global hospital implementability:** hierarchical region format (`level`/`parent`, backward compatible, clear validation errors) documented in `docs/MAP_DATA.md` + `docs/HOSPITAL_ADOPTION.md`; `sample/sahiwal_hierarchical_region.json` is copy-and-edit for any ward worldwide, no code change. Demo tour now 8 steps (district -> Pakpattan local -> back); About, demo script, README updated.

## 2.6 (offline-first map fix)
* **Removed the online map tiles entirely.** Field screenshots of v2.5 showed OpenStreetMap 403 "Access blocked" tiles covering the map (OSM's tile policy requires a Referer header, which this app's privacy headers suppress; donated tile servers also give no availability guarantee) and a blank schematic view (root cause: toggling `.hidden` on an SVG element does not reflect to the attribute, so it never unhid). A crisis ward may have no internet, so the map must not need it.
* **One offline vector situational map**: real Sahiwal-area towns at verified coordinates, approximate Ravi/Sutlej river context, graticule, north arrow, computed scale bar, zoom (buttons/Ctrl+scroll/double-tap/pinch), drag pan, reset, click/tap/keyboard town and corridor details, selected-patient route there+back. Road status is colour + pattern + symbol (green solid trusted, amber dashed ! stale, red dashed × blocked, grey dotted ? unknown) for colour-blind safety. Controls live inside the map frame; responsive (desktop/phone), light/dark, print-friendly. No Real/Schematic toggle confusion; regions without lat/lon get a schematic layout from the same renderer that actually renders.
* CSP tightened back to `img-src 'self' data:` (no external requests at all). `docs/MAP_DATA.md` documents why tiles were removed (policy links) and the hospital offline path (pre-packaged vector data, MBTiles/PMTiles, GeoJSON/OSM extract, OSRM/Valhalla). Demo tour, About, README, demo script updated. No safety rule weakened; demo still 9/10 with P09 refused.

## 2.5 (real-map situational view)
* Overview map is now a **real map of the Sahiwal area, Punjab**: real towns (Chichawatni, Kamalia, Arifwala, Harappa, Yousafwala, Sahiwal, Okara, Pakpattan; Noor Shah for context) with coordinates verified 2026-12-17 from GeoNames/Wikipedia/OpenStreetMap sources (`dialysis/geo.py`, table in `docs/MAP_DATA.md`), on an OpenStreetMap base map with zoom (buttons/Ctrl+scroll/double-click, levels 8–15), drag pan, closer look, click town/corridor details (status, report age, water, why trusted/refused, patients using it), legend, and selected-patient route there+back highlighted.
* Honest labelling: demo centres placed at real towns (not real dialysis units), patients fictional at town level, corridor lines approximate (not navigation), planner lengths are demo assumptions. Tiles need internet (attribution shown, no bulk download); offline/tile failure falls back to the schematic map with a clear message and planning still works. **Real map / Schematic (offline)** toggle; CSP allows images only from `tile.openstreetmap.org` besides self.
* Region files: optional `label`/`lat`/`lon` per place enables the real map for a hospital's own region; new `sample/sahiwal_region.json`. `docs/MAP_DATA.md` explains safety-cost route selection and the GeoJSON/OSM extract → graph, OSRM/Valhalla, flood-layer (river gauges/PDMA) and validation path. Demo tour, About page and README updated. No safety rule weakened; demo still 9/10 with P09 refused.

## 2.4 (credibility, security and hospital-adoption release)
* Complete **About / Project overview** page: problem, who it is for, end-to-end workflow, what each AI part decides and never decides, safety/security, honest limits, hospital adoption. **Back button** on every non-overview page (previous page, else Overview) and dialogs; demo tour extended to 7 steps ending on About.
* Credibility evidence, honestly framed (no "100% guaranteed" claim): Overview credibility card (independent-check result, road-evidence freshness, objective, method, prediction limits), per-patient route evidence (objective, roads used, oldest report age, rejected alternatives with reasons), follow-up prediction uncertainty (SVC margin + confidence label, advisory only), deterministic routing tie-breaking (same data, same plan).
* Patient-record security: CSV export is now coordinator/doctor/admin only (viewers cannot export) with a UI warning and audit entry; audit log also records patient-record views and audit-log reads; security headers added (X-Frame-Options, Referrer-Policy, Permissions-Policy, COOP, stricter CSP); server logs strip query strings. SECURITY.md gains a deployment checklist. Demo mode unchanged (fictional, no login, labelled).
* Hospital-ready structure: `docs/ARCHITECTURE.md`, `docs/HOSPITAL_ADOPTION.md`, and `dialysis/adapters.py` Protocol seams (PatientSource, RoadReportSource, TravelTimeModel, FollowUpModel) with a written safety contract. No safety rule weakened; demo still 9/10 with P09 refused.

## 2.3 (flood-morning workflow release)
* Overview reframed around the real crisis: "Flood morning: who needs dialysis, who can reach safely, who needs help now", with the honest daily-follow-up explanation (most patients are prescribed 2–3 sessions a week, not daily treatment; in a flood staff follow up every patient every day because a missed session can become dangerous).
* The 5 flood-morning questions replace the 4-step workflow: who must be treated (due today / doctor-approved early), which roads can be trusted right now, what the safe plan is, who to call/help first, approve/print/phone. Big live counts: due today, due tomorrow, safe plan ready, act now, trusted roads.
* New **Act now** call list on Overview, in order: approval no longer safe, then no safe slot (reason + referral/relocation/ambulance next step), then follow-up-call patients (synthetic demo model, labelled), with due day, vehicle and phone contact shown. Patient detail and plan table now show due day and phone reachability.
* Built-in **Start 2-minute demo** guided walkthrough: 6 dismissible step cards that open the real pages and highlight the real controls; it changes no data. `docs/DEMO_SCRIPT.md` rewritten to match, including the daily follow-up professor Q&A.
* Frontend and docs only (`static/index.html`, `static/app.js`, `static/style.css`, README, CHANGELOG, demo script): no backend, schema, safety-rule or demo-data change; demo still places 9 of 10 with P09 honestly refused.

## 2.2 (workflow and demonstration release)
* Guided 4-step workflow on Overview (check road reports → review the suggested plan → approve placements → print/export and phone patients) with live placed/unplaced counts, a plain-language "what needs attention first" line, and buttons that open the existing Roads/Patients pages, approval, print and CSV export. No new features; existing controls only.
* Plain-language explanations: each placed patient shows why the suggestion is safe; each unplaced patient shows the reason and the staff next step (referral, relocation or ambulance transfer). AI methods (A*/uniform-cost/greedy, CSP vs genetic algorithm, SVC/Random Forest) each get a one-line explanation; synthetic-data labels kept visible.
* Demo story: road V3–J2 is now reported open with 25 cm of water, so 9 of 10 fictional patients are placed and P09 (rickshaw, due tomorrow, no doctor-approved early session) is honestly refused with a clear reason. No safety rule was weakened; demo-count tests were updated to match.
* UI polish: larger touch targets (44 px icon buttons, 42–48 px buttons/chips), workflow cards in light and dark themes, mobile stacking, print layout unchanged (workflow hidden on paper).
* Adoption: `requirements.txt` pinned to the tested versions (numpy 2.5.5, scipy 1.18.1, pandas 3.1.2, scikit-learn 1.10.0); README gains a START HERE Windows/VS Code section and the correct test count (272); `.gitignore` also covers `.venv-*/` and experiment quick-runs.
* New `docs/DEMO_SCRIPT.md`: 2-minute click-by-click demonstration plus likely professor questions with honest answers.

## 2.1 (interface release)
* New interface: five pages (Overview, Patients, Centres, Roads, Insights), phone-friendly bottom tab bar, light/dark/automatic theme, help dialog, first-steps checklist in live mode.
* Interactive map: hover/focus tooltips, click or Enter for details and one-tap road reports, zoom (buttons, Ctrl+scroll) and drag-to-pan, keyboard accessible.
* Search, filters and sorting for patients and roads; confirmation dialogs (approve-all lists every placement; reset needs typing RESET).
* Logo and favicons (browser tab, Apple touch icon, web manifest).
* Independent plan verifier (`dialysis/verify.py`): re-checks every placement against 10 safety rules; approve-all is blocked if it fails. It cannot tell whether a road report is true.
* Data freshness: "updated at" label, automatic refresh every 30 s, clear offline banner. Background refreshes do not extend a log-in session.
* Log-in: show/hide password, Caps Lock hint, remembers the user name only.

## 2.0 (live-mode release)
* Live mode: staff log-in, four roles, audit log, session and lock-out rules.
* Region files (`manage_region.py`): your own places, roads, centres, machines, session times and vehicle speeds. Roads start unknown (untrusted).
* Real clock for planning; slots that have already started are dropped.
* Centre status: power, water, machines out of service; approvals re-checked.
* Same-time road reports keep the more cautious one.
* Doctor-only early-session flag; typed confirmation for deleting data.
* Automatic backups and `backup_restore.py`; print layout; https and LAN options; `/healthz`.
* V2 simulator and experiments (seeded flood simulation, policies A/B/C/D and an Oracle benchmark).

## 1.0
* Offline planner: triples and rules, A*/UCS/greedy, CSP backtracking, genetic algorithm, SVC, Random Forest, CSV export, road-report sync.
