"""Real geography for the demo situational map: Sahiwal area, Punjab, Pakistan.

The TOWNS are real and their coordinates below were verified on 2026-12-17
against GeoNames / Wikipedia / OpenStreetMap-derived sources (see
docs/MAP_DATA.md for the source table). Everything else stays demo:
the two "centres" are DEMO centres placed at real towns (not real dialysis
units, and their machines/slots are invented), patients are fictional and
live at town level only (never real addresses), road reports/water depths
are invented, and the lines between towns are approximate corridors for
situational awareness -- NOT turn-by-turn navigation and NOT the real road
geometry. The planner graph (places/roads/trust rules) remains the source
of truth for safety; this module only says where to draw things.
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

# OpenStreetMap standard tiles. Attribution is required and shown in the UI.
# Tiles need internet; offline the app falls back to the schematic map.
# We never bulk-download or scrape tiles (OSM tile usage policy).
TILE_URL = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
TILE_ATTRIBUTION = "© OpenStreetMap contributors"
MAP_CENTRE = dict(lat=30.60, lon=73.05, zoom=9)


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


def map_block(places):
    """Map metadata for /api/state. Real map only if every place has lat/lon."""
    geo = [p for p in places if isinstance(p.get("lat"), (int, float))
           and isinstance(p.get("lon"), (int, float))]
    if len(geo) != len(places) or not places:
        return dict(real=False, tile_url=None, attribution=TILE_ATTRIBUTION,
                    context_places=[], centre=None,
                    note=("This region has no latitude/longitude for every place, "
                          "so only the schematic map is shown. Add lat/lon to the "
                          "region file to enable the real map (docs/MAP_DATA.md)."))
    return dict(real=True, tile_url=TILE_URL, attribution=TILE_ATTRIBUTION,
                context_places=CONTEXT_PLACES, centre=MAP_CENTRE,
                note=("Real towns and map tiles (OpenStreetMap, needs internet). "
                      "Demo centres placed at real towns; patients fictional; "
                      "corridor lines approximate, not navigation."))
