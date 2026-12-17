# Map data: offline city diagrams (Sahiwal/Pakpattan/Kamalia/Dadu), and how a hospital loads its own

## What you see in v2.9 — one city at a time, still no internet

Field screenshots of the v2.7 two-level map showed villages squeezed
into a tiny cluster with long gateway lines dominating and labels
overlapping. v2.9 therefore shows **one selected city at a time** on a
dedicated Map tab (Sahiwal default; Pakpattan, Kamalia and Dadu,
Sindh selectable as the four curated cities): that city's villages/areas spread out on a readable
schematic layout (centres in the middle, villages on a wide ring;
positions approximate and labelled, not navigation), its dialysis
centres, patient home pins at area level with codes and act-now colour,
local road status, and the selected patient's route home → centre.
Referral towns are small edge arrows only. Zoom/pan/pinch/reset,
stretch/full-screen, keyboard, phone width, dark theme and print work
offline. Administrative truth: Sahiwal district is Sahiwal + Chichawatni
tehsils; Pakpattan/Arifwala, Kamalia and Okara are neighbouring
referral districts. Rationale, research and privacy: `docs/CITY_FOCUS.md`.

This is **planner integration, not pictures**: every village/area and
local road is a real graph node/edge, and the planner prefers a suitable
centre in the patient's own city, referring outside only if local is
impossible. A flooded within-city segment can block, reroute or refuse a
patient from their *own* town centre (demo: P09, Malka Hans in
Pakpattan); a town with no centre (Yousafwala) refers to a neighbour
(demo: P10, Noor Shah → Okara).

### Local village/area names — sources (checked 2026-12-17)

Only names found in a source are used. Exact village coordinates could
not be verified for most, so local places sit at **approximate offsets
around the verified town centre, labelled "approximate local layout,
demo"** — never presented as surveyed positions. A hospital replaces
them with its own surveyed lat/lon (below).

| Town | Local places shown | Source for the names |
|---|---|---|
| Pakpattan | Bunga Hayat, Malka Hans, Chak Bedi, Peer Ghani, Kalyana | Pakpattan Tehsil union-council list (Wikipedia) |
| Kamalia | Beroon Kamalia, Kot Pathana, Shahpur, Chak 739/GB | Kamalia tehsil union-council list (research article listing Kamalia UCs) |
| Sahiwal | Tariq-bin-Ziad Colony, Chak 86/6.R, Qasimabad, Gulistan | Sahiwal neighbourhood / rural union-council lists |
| Chichawatni | Kassowal, Iqbal Nagar, Ghaziabad, Chak 42/12.L | Chichawatni Tehsil towns/villages lists (Wikipedia) |
| Arifwala | Qaboola, Chak Shafi, Chak Jeewan Shah, Pir Saddar Din | Arifwala Tehsil union-council list (Wikipedia) |
| Okara | Gogera, Jaboka, Satghara, Bibi Pur | Okara District / Okara Tehsil towns and union councils |
| Harappa | Jinnah Town Harappa, Muhammad Pur, Dadrah, Murad Ke Kathia | Sahiwal rural union-council list |
| Yousafwala (referral, no centre) | Noor Shah, Qadirabad, Karyal | Sahiwal subtowns / rural union-council lists |

Demo centres (machines invented, labelled demo): Sahiwal, Okara,
Pakpattan, Kamalia, Chichawatni, Arifwala, Harappa. Patients fictional.

### Hierarchical region format (any ward, anywhere, no code change)

Copy `sample/sahiwal_hierarchical_region.json` and replace the names.
Each place may carry `"level": "district"` (a town) or
`"level": "local"` with `"parent": "<town id>"` (a village/area/centre
inside that town). Rules enforced by the loader with clear errors: a
local place must name a parent, the parent must exist and be a
district-level town, and a town cannot itself have a parent. Places
without `level` default to district, so old region files keep working.
Roads, centres, machines and session times are listed exactly as before;
the city map and the planner pick the hierarchy up automatically.
A dialysis ward in any country copies the file, puts in its own towns,
villages, centres and road lengths, and runs — no code change.

## What you see in v2.6 — one map, no internet

The Overview map is a **real-geography situational map of the Sahiwal area,
Punjab, Pakistan**, drawn entirely from data stored in this app: real towns
at their verified coordinates, approximate River Ravi (north) and River
Sutlej (south) context lines, a latitude/longitude graticule, north arrow
and a computed scale bar. Zoom in/out (+ / − buttons, Ctrl+scroll,
double-tap, pinch), drag to pan, reset button — a closer look at any town,
**with no internet, no map tiles and no API key**. Road corridors are
colour + pattern + symbol coded for colour-blind safety — **green solid
trusted, amber dashed (!) report too old, red dashed (×) blocked, grey
dotted (?) unknown** — the selected patient's route there (blue) and back
(orange) is highlighted, and clicking/tapping/Enter on any town or corridor
shows plain details: status, report age, water depth, why it is trusted or
refused, and which patients use it. There is no Real/Schematic toggle to
confuse staff: if a region file has no lat/lon, the same renderer draws a
schematic layout from the region's x/y positions instead.

### Why the online tiles were removed (v2.5 field failure)

v2.5 loaded base-map tiles from `tile.openstreetmap.org`. On the user's own
laptop the tiles returned **403 "Access blocked"** images covering the map,
and the schematic fallback rendered blank. Root causes, both fixed in v2.6:

1. **Tile policy vs privacy headers.** OpenStreetMap data is free, but its
   tile servers are donation-funded with no SLA, and the
   [OSM tile usage policy](https://operations.osmfoundation.org/policies/tiles/)
   requires web apps to send a valid HTTP `Referer` and forbids restrictive
   `Referrer-Policy` headers; see also
   [Blocked tiles](https://wiki.openstreetmap.org/wiki/Blocked_Tiles).
   This app deliberately sends `Referrer-Policy: no-referrer` to protect
   patient-record privacy, so OSM blocked the tiles. Weakening privacy
   headers for a background picture is the wrong trade in a health app —
   and in a flood, a ward may have **no internet at all**, so any
   tile-dependent map is the wrong design for this problem.
2. **Blank schematic bug.** The old code toggled the `.hidden` property on
   an SVG element, which does not reflect to the `hidden` attribute, so the
   schematic SVG never unhid and zoom controls floated over the help text.
   v2.6 has a single always-rendered SVG map with controls inside its frame.

Expert offline-map practice is to **pre-package the map data with the app**
rather than fetch it live: small vector datasets (like this app's town /
corridor / river data) for situational views, or for street-level detail a
pre-built **MBTiles** (SQLite tile container) or **PMTiles** (single-file
tile archive) pack generated from an OpenStreetMap extract and shipped /
side-loaded before the crisis, rendered locally. That is the documented
hospital path below; nothing is scraped or bulk-downloaded from OSM tile
servers, and town coordinates keep their source attribution in the table
below (OpenStreetMap-derived data is © OpenStreetMap contributors, ODbL).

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

- **Towns are real and at their real locations; almost everything else is demo.** The
  centres are *demo centres placed in each main town* (Sahiwal, Okara,
  Pakpattan, Kamalia, Chichawatni, Arifwala, Harappa) — not real dialysis
  units; machines, slots and capacity are invented. Village/area names are
  sourced (table above) but their local positions are approximate offsets,
  labelled demo. Patients are fictional, never real addresses.
- **Corridor and river lines are approximate**, drawn as gentle curves
  between towns (rivers hand-modelled from known geography) for situational
  awareness. They are **not** real road/river geometry and **not
  turn-by-turn navigation**. Road lengths/times in the planner are demo
  planning assumptions, not measured Sahiwal–Okara distances. The scale bar
  is computed from the projection and is correct for straight-line distance.
- **No internet is needed or used.** The map, planning, safety rules and
  approvals all work fully offline; the app makes no external requests
  (CSP `img-src 'self' data:`).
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

1. **Hierarchical region file (today, no code):** copy
   `sample/sahiwal_hierarchical_region.json`, replace places with your
   towns (`"level": "district"`) and their villages/areas/centres
   (`"level": "local", "parent": "<town>"`), each with `label`, `lat`,
   `lon` (WGS84), list your roads (local and inter-town) with real `km`,
   your machines and session times. If every place has lat/lon, the
   city-focused offline map switches on automatically;
   otherwise a schematic layout is drawn at both levels. Either way it
   works with no internet, and validation errors name the exact place
   and problem. (`sample/sahiwal_region.json` is the older flat example;
   flat files still load.)
2. **GeoJSON / OpenStreetMap extract (next step):** export your district
   from OpenStreetMap (e.g. a Geofabrik Pakistan extract filtered to your
   bounding box, or an Overpass query for `highway=*` + `place=*`). Convert
   ways to graph edges: nodes = junctions/towns/centres, edges = road
   segments with length, surface, bridge/ford flags and the polyline
   geometry. Store polylines per edge so corridors follow real roads.
   Keep the trust overlay separate: geometry is static, reports are live.
3. **Offline street-level pack (optional):** generate an MBTiles or
   PMTiles pack from the same OSM extract (e.g. with Planetiler) on a
   connected staging computer, then side-load the single file to the ward
   computer before flood season; render it locally. Never bulk-download
   tiles from `tile.openstreetmap.org` (policy above) and never depend on
   live tile servers during a crisis.
4. **Routing engine:** for turn-by-turn geometry and travel times, run a
   self-hosted **OSRM** or **Valhalla** on the same OSM extract (offline,
   no API key, patient data never leaves the clinic). Feed its edge
   lengths/times into the planner graph; keep DialysisLifeline's trust
   rules on top — a routing engine must never override a blocked/stale
   report or a water-depth limit.
5. **Flood layer:** overlay river-gauge readings (e.g. Ravi at Balloki/
   Sidhnai, Sutlej gauges), PDMA/rescue flood alerts, and staff road
   reports with timestamps. Convert gauge height + local knowledge into
   per-edge water-depth estimates, but keep human reports as the trusted
   source until the layer is locally validated.
6. **Validate before real use:** drive the corridors, compare planner
   times with real trips, confirm vehicle water limits with local staff,
   run shadow mode (plan in parallel, treat by existing process) for a
   full flood season, and get clinical + district-authority sign-off.
   See `docs/HOSPITAL_ADOPTION.md` and `SAFETY.md`.

Privacy: the app makes **no external requests at all** — map included —
so no patient-adjacent data (not even map tile coordinates) leaves the
clinic computer. If a hospital later adds a pre-packaged MBTiles/PMTiles
street-level pack, keep it local/self-hosted for the same reason.
