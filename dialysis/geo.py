"""Real geography for the demo situational map: Sahiwal area, Punjab, Pakistan.

The TOWNS are real and their coordinates below were verified on 2026-12-17
against GeoNames / Wikipedia / OpenStreetMap-derived sources (see
docs/MAP_DATA.md for the source table). v2.7 adds a second, LOCAL level:
each main town opens to its main villages/areas (names sourced from tehsil
union-council lists, docs/MAP_DATA.md) around a DEMO centre in that town.
Local positions are approximate offsets around the verified town centre --
an "approximate local layout, demo", never precise village coordinates.
Everything else stays demo: centres are DEMO centres placed at real towns
(not real dialysis units; machines/slots invented), patients are fictional
(never real addresses), road reports/water depths are invented, and lines
are approximate corridors for situational awareness -- NOT turn-by-turn
navigation and NOT real road geometry. The planner graph (places/roads/
trust rules) remains the source of truth for safety; this module only
says where to draw things.

Administrative truth, stated plainly so the demo never misleads: Sahiwal
district has two tehsils, Sahiwal and Chichawatni (Harappa and Yousafwala
are towns in it). Pakpattan and Arifwala are Pakpattan district, Kamalia
is Toba Tek Singh district, and Okara is Okara district. Together they
form the neighbouring referral area a Sahiwal ward actually works with in
a flood, which is why the district-level map shows all of them.
"""
import math

# node -> (real town label, latitude, longitude, coordinate source)
# Sources checked 2026-12-17; full citations in docs/MAP_DATA.md.
SAHIWAL_PLACES = {
    "V1": ("Chichawatni", 30.5301, 72.6916, "GeoNames-derived town centre"),
    "V2": ("Kamalia", 30.733, 72.650, "Wikipedia town coordinates"),
    "V3": ("Arifwala", 30.29806, 73.05611, "Wikipedia town coordinates"),
    "J1": ("Harappa", 30.6325, 72.8703, "GeoNames town centre"),
    "J2": ("Yousafwala", 30.70226, 73.21945, "OpenStreetMap village (via Mapcarta)"),
    "C1": ("Sahiwal", 30.66595, 73.10186, "GeoNames city centre"),
    "C2": ("Okara", 30.80917, 73.45361, "Wikipedia city coordinates"),
    "V4": ("Pakpattan", 30.34417, 73.38389, "Wikipedia town coordinates"),
}

# Real nearby towns shown for context only. They are NOT planner nodes:
# no patients, no roads, no treatment -- just orientation on the map.
CONTEXT_PLACES = [
    dict(name="Noor Shah", lat=30.826617, lon=73.201335,
         source="town coordinates checked 2026-12-17 (see docs/MAP_DATA.md)"),
]

# v2.6: NO online tiles. The v2.5 OpenStreetMap tile layer failed in the
# field (403 "Access blocked": OSM's tile policy requires a Referer, which
# our privacy headers suppress, and donated tile servers give no SLA) and
# crisis hospitals may have no internet at all. The map is now drawn
# entirely from data in this repo: verified town coordinates, approximate
# river context lines below, and the planner's own road corridors.
# See docs/MAP_DATA.md for the policy links and the PMTiles/MBTiles path.
MAP_CENTRE = dict(lat=30.60, lon=73.05)

# Approximate river courses for orientation ONLY (hand-modelled from the
# known geography: Ravi passes north of Sahiwal/Okara, Sutlej south of
# Pakpattan/Arifwala). Labelled approximate in the UI; never used for
# planning, water depth, or safety decisions.
RIVERS = [
    dict(name="River Ravi (approx.)", points=[
        [30.94, 72.52], [30.91, 72.80], [30.90, 73.08], [30.93, 73.36],
        [30.97, 73.66]]),
    dict(name="River Sutlej (approx.)", points=[
        [30.20, 72.52], [30.16, 72.88], [30.15, 73.20], [30.18, 73.52],
        [30.23, 73.72]]),
]


def haversine_km(lat1, lon1, lat2, lon2):
    """Great-circle distance in km (for display/context, not planning)."""
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def place_geo(node):
    """Geo fields for a demo node, or {} if the node has no real location."""
    row = SAHIWAL_PLACES.get(node)
    if row is None:
        return {}
    label, lat, lon, source = row
    return dict(label=label, lat=lat, lon=lon, geo_source=source)


def project(lat, lon, bounds, width=720, height=440, margin=56):
    """Equirectangular projection used by the offline map (JS mirrors this).

    bounds = (min_lat, max_lat, min_lon, max_lon). Longitude is scaled by
    cos(mean latitude) so shapes/distances look right at this latitude.
    Returns (x, y, km_per_unit) where km_per_unit converts map units to km
    (for the scale bar). Pure function so tests can verify rendering data.
    """
    min_lat, max_lat, min_lon, max_lon = bounds
    kx = math.cos(math.radians((min_lat + max_lat) / 2))
    span_x = max((max_lon - min_lon) * kx, 1e-9)
    span_y = max(max_lat - min_lat, 1e-9)
    scale = min((width - 2 * margin) / span_x, (height - 2 * margin) / span_y)
    ox = (width - span_x * scale) / 2
    oy = (height - span_y * scale) / 2
    x = ox + (lon - min_lon) * kx * scale
    y = height - oy - (lat - min_lat) * scale
    km_per_unit = 111.32 / scale  # 1 degree latitude ~= 111.32 km
    return x, y, km_per_unit


def map_block(places):
    """Map metadata for /api/state. Always offline; geo only if lat/lon complete."""
    geo_places = [p for p in places if isinstance(p.get("lat"), (int, float))
                  and isinstance(p.get("lon"), (int, float))]
    if len(geo_places) != len(places) or not places:
        return dict(offline=True, geo=False, context_places=[], rivers=[],
                    centre=None,
                    note=("Offline schematic map: this region has no "
                          "latitude/longitude for every place. Add lat/lon to "
                          "the region file for a real-geography map "
                          "(docs/MAP_DATA.md). No internet is needed either way."))
    towns = [p for p in places if p.get("level", "district") != "local"]
    # a context town that is now a real local place (Noor Shah, v2.7)
    # must not be drawn twice
    labels = {p.get("label") for p in places}
    context = [c for c in CONTEXT_PLACES if c["name"] not in labels]
    return dict(offline=True, geo=True, context_places=context,
                rivers=RIVERS, centre=MAP_CENTRE, hierarchical=len(towns) < len(places),
                note=("District view: real towns at their real locations, drawn "
                      "offline from data in this app — no internet needed. "
                      "Tap a town to open its local map (main villages, demo "
                      "centre, local roads). Demo centres in each main town; "
                      "patients fictional; local layout and corridor lines "
                      "approximate, not navigation."))
