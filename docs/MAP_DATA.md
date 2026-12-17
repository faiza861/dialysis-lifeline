# Map data: real Sahiwal situational map, and how a hospital loads its own

## What you see in v2.5

The Overview map is now a **real map of the Sahiwal area, Punjab, Pakistan**:
real towns on an OpenStreetMap base map, with zoom in/out (+ / − buttons,
Ctrl+scroll, double-click), drag to pan, and a closer look at any town
(zoom levels 8–15). Road corridors are coloured by trust — **green trusted,
amber report too old, red blocked/unknown** — the selected patient's route
there (blue) and back (orange) is highlighted, and clicking any town or
corridor shows plain details: status, report age, water depth, why it is
trusted or refused, and which patients use it. A **Real map / Schematic
(offline)** toggle switches views.

### Verified town coordinates (checked 2026-12-17)

| Node | Real town | Lat | Lon | Source |
|---|---|---|---|---|
| V1 | Chichawatni | 30.5301 | 72.6916 | GeoNames-derived town centre (geoplace.org) |
| V2 | Kamalia | 30.733 | 72.650 | Wikipedia, "Kamalia" |
| V3 | Arifwala | 30.29806 | 73.05611 | Wikipedia, "Arif Wala" |
| J1 | Harappa | 30.6325 | 72.8703 | GeoNames town centre |
| J2 | Yousafwala | 30.70226 | 73.21945 | OpenStreetMap village, via Mapcarta |
| C1 | Sahiwal | 30.66595 | 73.10186 | GeoNames city centre |
| C2 | Okara | 30.80917 | 73.45361 | Wikipedia, "Okara, Pakistan" |
| V4 | Pakpattan | 30.34417 | 73.38389 | Wikipedia, "Pakpattan" |
| context | Noor Shah | 30.826617 | 73.201335 | Town coordinates (fromto.city), cross-checked with a published survey GPS point near 30.824, 73.203 |

Coordinates live in `dialysis/geo.py` (single source, with source notes) and
in `sample/sahiwal_region.json`, a ready region file using the same towns.

### Honest limits — read before demonstrating

- **Towns and base map are real; almost everything else is demo.** The two
  centres are *demo centres placed at Sahiwal and Okara* — not real dialysis
  units; machines, slots and capacity are invented. Patients are fictional
  and shown at town level only, never real addresses.
- **Corridor lines are approximate**, drawn as gentle curves between towns
  for situational awareness. They are **not** the real road geometry and
  **not turn-by-turn navigation**. Road lengths/times in the planner are
  demo planning assumptions, not measured Sahiwal–Okara distances.
- **Tiles need internet.** Map tiles come from OpenStreetMap
  (`tile.openstreetmap.org`, attribution shown in the map corner, ©
  OpenStreetMap contributors). The app never bulk-downloads or scrapes
  tiles (OSM tile usage policy). Offline, or if tiles fail, the app falls
  back to the schematic map with a clear message — **planning, safety
  rules and approvals work fully offline either way.**
- The picture never decides safety. The planner graph (places, roads,
  fresh-report trust rules, water/vehicle limits) is the source of truth;
  the map only draws it.

## How map data improves safest-route selection

A route is only as good as its edges. In this planner each road edge
carries a **safety cost**, not just distance:

1. **Hard refusal first:** blocked, unknown, or stale-report roads are
   removed from the graph entirely; water deeper than the vehicle's limit
   removes the edge for that vehicle. No score can resurrect them.
2. **Then optimisation:** among trusted edges, A* minimises travel time;
   the scheduler maximises patients placed first, then least total travel.
   Report age and reliability are shown as evidence, and the independent
   verifier re-checks every placement.
3. **Situational value:** seeing *where* the red/amber corridors are
   (which side of the Ravi-side towns, which junction is cut) tells staff
   where to send report collectors, ambulances or relocation effort —
   that is the real-world benefit of the map, beyond the numbers.

## How a hospital implements its own map data

1. **Region file (today, no code):** copy `sample/sahiwal_region.json`,
   replace places with your towns/villages/junctions/centres, each with
   `label`, `lat`, `lon` (WGS84), list your roads with real `km`, your
   machines and session times. If every place has lat/lon, the real map
   switches on automatically; otherwise the schematic map is used.
2. **GeoJSON / OpenStreetMap extract (next step):** export your district
   from OpenStreetMap (e.g. a Geofabrik Pakistan extract filtered to your
   bounding box, or an Overpass query for `highway=*` + `place=*`). Convert
   ways to graph edges: nodes = junctions/towns/centres, edges = road
   segments with length, surface, bridge/ford flags and the polyline
   geometry. Store polylines per edge so corridors follow real roads.
   Keep the trust overlay separate: geometry is static, reports are live.
3. **Routing engine:** for turn-by-turn geometry and travel times, run a
   self-hosted **OSRM** or **Valhalla** on the same OSM extract (offline,
   no API key, patient data never leaves the clinic). Feed its edge
   lengths/times into the planner graph; keep DialysisLifeline's trust
   rules on top — a routing engine must never override a blocked/stale
   report or a water-depth limit.
4. **Flood layer:** overlay river-gauge readings (e.g. Ravi at Balloki/
   Sidhnai, Sutlej gauges), PDMA/rescue flood alerts, and staff road
   reports with timestamps. Convert gauge height + local knowledge into
   per-edge water-depth estimates, but keep human reports as the trusted
   source until the layer is locally validated.
5. **Validate before real use:** drive the corridors, compare planner
   times with real trips, confirm vehicle water limits with local staff,
   run shadow mode (plan in parallel, treat by existing process) for a
   full flood season, and get clinical + district-authority sign-off.
   See `docs/HOSPITAL_ADOPTION.md` and `SAFETY.md`.

Privacy: map tiles are the only external request and contain no patient
data (only tile coordinates of the public base map). In live mode with
real patients, consider a self-hosted tile server or the schematic map so
no external request is made at all.
