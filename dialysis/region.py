"""Load YOUR region (places, roads, dialysis centres, machines) from a JSON file.

Without a region file the program uses the fictional demo map. A region file
describes only geography and equipment. It contains NO patient data.

    {
      "name": "District X",
      "session_starts": [8, 13, 32, 37],            (optional; hours from today 00:00)
      "speeds_kmh": {"car": 40, "rickshaw": 25, "tractor": 18},   (optional but recommended)
      "places": {"V1": {"x": 0, "y": 0, "kind": "village",
                        "label": "Real town name", "lat": 30.53, "lon": 72.69},
                 "J1": {"x": 5, "y": 5, "kind": "junction"},
                 "C1": {"x": 9, "y": 8, "kind": "centre"}},
      "roads":  [{"a": "V1", "b": "J1", "km": 8.5}],   (km optional: 1.2 x straight line)
      "centres": {"C1": {"machines": {"C1-M1": "general", "C1-M2": "hcv"}}}
    }

x and y are kilometres on any flat map grid. Optional label/lat/lon per place
(real town name and WGS84 coordinates) enable the real-geography offline
situational map; without them a schematic layout is drawn instead
(docs/MAP_DATA.md).

HIERARCHY (v2.7, optional and backward compatible): a place may carry
"level": "district" (a town shown on the area map; the default) or
"local" (a village/area/centre inside one town), and a local place names
its town with "parent": "<town place id>". Clicking the town on the
district map opens its local map. Local places are ordinary graph nodes:
local roads, a local centre and within-city flooding all plan exactly
like inter-town roads. Any hospital anywhere can copy
sample/sahiwal_hierarchical_region.json and replace the names,
coordinates, centres and machines -- no code change. Every
road starts as "unknown": a road is only used after somebody reports it open
(see the 3-hour rule).
"""
import json
import math
import re
from pathlib import Path

from . import config
from .world import World, road_key

NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,15}$")     # no "-": road keys join names with "-"
MACHINE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,23}$")
KINDS = ("village", "junction", "centre")
LEVELS = ("district", "local")
MAX_PLACES, MAX_ROADS, MAX_MACHINES = 300, 900, 60


class RegionError(ValueError):
    """The region file is wrong. The message says what and where."""


def _num(value, what, low=-1000.0, high=1000.0):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise RegionError(f"{what} must be a number.")
    if not low <= value <= high:
        raise RegionError(f"{what} must be between {low:g} and {high:g}.")
    return float(value)


def parse_region(raw):
    """Check a dict (from JSON) and return (World, warnings). Raises RegionError."""
    if not isinstance(raw, dict):
        raise RegionError("The region file must contain a JSON object.")
    unknown = set(raw) - {"name", "session_starts", "speeds_kmh", "places", "roads", "centres"}
    if unknown:
        raise RegionError(f"Unexpected field(s): {', '.join(sorted(unknown))}.")
    name = raw.get("name", "Region")
    if not isinstance(name, str) or not 1 <= len(name) <= 60:
        raise RegionError("name must be text of 1-60 characters.")

    raw_places = raw.get("places")
    if not isinstance(raw_places, dict) or not raw_places:
        raise RegionError("places must be a non-empty object.")
    if len(raw_places) > MAX_PLACES:
        raise RegionError(f"At most {MAX_PLACES} places are allowed.")
    places = {}
    for pname, p in raw_places.items():
        if not NAME.match(pname):
            raise RegionError(f"Place name '{pname}': use a letter then letters, digits or _ "
                              "(at most 16 characters, no '-' or spaces).")
        if not isinstance(p, dict) or not {"x", "y", "kind"} <= set(p) \
                or set(p) - {"x", "y", "kind", "label", "lat", "lon",
                             "level", "parent"}:
            raise RegionError(f"Place {pname} needs x, y and kind "
                              "(label, lat, lon, level and parent are optional).")
        if p["kind"] not in KINDS:
            raise RegionError(f"Place {pname}: kind must be one of {', '.join(KINDS)}.")
        level = p.get("level", "district")
        if level not in LEVELS:
            raise RegionError(f"Place {pname}: level must be one of {', '.join(LEVELS)}.")
        parent = p.get("parent")
        if parent is not None and not isinstance(parent, str):
            raise RegionError(f"Place {pname}: parent must be the name of its town place.")
        if level == "local" and not parent:
            raise RegionError(f"Place {pname} is level \"local\" but has no parent town. "
                              "Add \"parent\": \"<town place id>\".")
        if level == "district" and parent:
            raise RegionError(f"Place {pname} is level \"district\" (a town) so it "
                              "cannot have a parent; remove parent or set level \"local\".")
        place = dict(x=_num(p["x"], f"{pname}.x"), y=_num(p["y"], f"{pname}.y"),
                     kind=p["kind"], level=level, parent=parent)
        if "label" in p:
            if not isinstance(p["label"], str) or not 1 <= len(p["label"]) <= 60:
                raise RegionError(f"Place {pname}: label must be text of 1-60 characters.")
            place["label"] = p["label"]
        if ("lat" in p) != ("lon" in p):
            raise RegionError(f"Place {pname}: give both lat and lon, or neither.")
        if "lat" in p:
            place["lat"] = _num(p["lat"], f"{pname}.lat", -90.0, 90.0)
            place["lon"] = _num(p["lon"], f"{pname}.lon", -180.0, 180.0)
        places[pname] = place

    for pname, place in places.items():
        parent = place.get("parent")
        if parent is None:
            continue
        if parent == pname:
            raise RegionError(f"Place {pname} cannot be its own parent town.")
        if parent not in places:
            raise RegionError(f"Place {pname}: parent town '{parent}' is not in places. "
                              "Add the town as a district-level place first.")
        if places[parent].get("level", "district") != "district":
            raise RegionError(f"Place {pname}: parent '{parent}' must be a district-level "
                              "town (only two map levels are supported).")

    raw_centres = raw.get("centres")
    if not isinstance(raw_centres, dict) or not raw_centres:
        raise RegionError("centres must be a non-empty object.")
    centres, machine_ids = {}, set()
    for cid, c in raw_centres.items():
        if cid not in places or places[cid]["kind"] != "centre":
            raise RegionError(f"Centre {cid} must also be a place with kind \"centre\".")
        if not isinstance(c, dict) or set(c) - {"machines"} or "machines" not in c:
            raise RegionError(f"Centre {cid} needs only a machines object.")
        machines = c["machines"]
        if not isinstance(machines, dict) or not machines:
            raise RegionError(f"Centre {cid} needs at least one machine.")
        for mid, group in machines.items():
            if not MACHINE.match(mid):
                raise RegionError(f"Machine id '{mid}' is not valid.")
            if mid in machine_ids:
                raise RegionError(f"Machine id {mid} is used twice.")
            if group not in config.GROUPS:
                raise RegionError(f"Machine {mid}: group must be one of {', '.join(config.GROUPS)}.")
            machine_ids.add(mid)
        centres[cid] = dict(power=True, water=True, machines=dict(machines))
    if len(machine_ids) > MAX_MACHINES:
        raise RegionError(f"At most {MAX_MACHINES} machines are allowed.")
    for pname, p in places.items():
        if p["kind"] == "centre" and pname not in centres:
            raise RegionError(f"Place {pname} has kind \"centre\" but no entry in centres.")
    if not any(p["kind"] == "village" for p in places.values()):
        raise RegionError("There must be at least one village (where patients live).")

    raw_roads = raw.get("roads")
    if not isinstance(raw_roads, list) or not raw_roads:
        raise RegionError("roads must be a non-empty list.")
    if len(raw_roads) > MAX_ROADS:
        raise RegionError(f"At most {MAX_ROADS} roads are allowed.")
    roads, seen = [], set()
    for i, r in enumerate(raw_roads, 1):
        if not isinstance(r, dict) or not {"a", "b"} <= set(r) or set(r) - {"a", "b", "km"}:
            raise RegionError(f"Road {i}: needs a and b (and optionally km).")
        a, b = r["a"], r["b"]
        if a not in places or b not in places:
            raise RegionError(f"Road {i} ({a}-{b}) uses a place that is not in places.")
        if a == b:
            raise RegionError(f"Road {i} joins {a} to itself.")
        key = road_key(a, b)
        if key in seen:
            raise RegionError(f"Road {a}-{b} is listed twice.")
        seen.add(key)
        straight = math.hypot(places[a]["x"] - places[b]["x"], places[a]["y"] - places[b]["y"])
        km = round(straight * 1.2, 2) if "km" not in r else _num(r["km"], f"road {a}-{b} km", 0.0, 500.0)
        if km <= 0:
            raise RegionError(f"Road {a}-{b}: km must be above 0 (the two places may coincide).")
        # a road can never be shorter than the straight line: A* relies on this
        km = max(km, round(straight, 2))
        # unreported roads are never trusted: status unknown, report "very old"
        roads.append(dict(a=a, b=b, km=km, water_cm=0, status="unknown", hours_old=999,
                          closes_at=99, reported_at=None))

    starts = raw.get("session_starts")
    if starts is not None:
        if (not isinstance(starts, list) or not 1 <= len(starts) <= 8
                or any(isinstance(h, bool) or not isinstance(h, int) or not 0 <= h < 48 for h in starts)
                or starts != sorted(set(starts))):
            raise RegionError("session_starts must be 1-8 increasing whole hours between 0 and 47.")
        starts = tuple(starts)

    speeds = raw.get("speeds_kmh")
    if speeds is not None:
        if not isinstance(speeds, dict) or set(speeds) != set(config.VEHICLES):
            raise RegionError(f"speeds_kmh needs exactly: {', '.join(config.VEHICLES)}.")
        speeds = {v: _num(k, f"speeds_kmh.{v}", 5.0, float(config.MAX_SPEED_KMH))
                  for v, k in speeds.items()}

    warnings = _connectivity_warnings(places, roads, centres)
    if speeds is None:
        warnings.append("No speeds_kmh in the region file: travel times use INVENTED demo speeds "
                        "(car 40, rickshaw 25, tractor 18 km/h). Add real typical speeds.")
    return World(places=places, roads=roads, centres=centres, patients=[],
                 session_starts=starts, name=name, speeds=speeds), warnings


def _connectivity_warnings(places, roads, centres):
    """Not errors (a road may be cut on purpose), but staff should know."""
    adj = {n: set() for n in places}
    for r in roads:
        adj[r["a"]].add(r["b"]); adj[r["b"]].add(r["a"])
    seen, stack = set(), [next(iter(centres))]
    while stack:
        n = stack.pop()
        if n not in seen:
            seen.add(n); stack.extend(adj[n] - seen)
    warnings = []
    for n, p in places.items():
        if n not in seen and p["kind"] == "village":
            warnings.append(f"Village {n} has no road connection to the centre {next(iter(centres))}.")
        elif not adj[n]:
            warnings.append(f"{n} has no roads.")
    return warnings


def load_region(path):
    """Read and check a region file. Returns (World, warnings)."""
    path = Path(path)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise RegionError(f"Cannot read {path}: {error.strerror or error}") from None
    except ValueError as error:
        raise RegionError(f"{path} is not valid JSON: {error}") from None
    return parse_region(raw)


TEMPLATE = {
    "name": "My region (EDIT ME)",
    "session_starts": [8, 13, 32, 37],
    "speeds_kmh": {"car": 40, "rickshaw": 25, "tractor": 18},
    "places": {
        "V1": {"x": 0, "y": 0, "kind": "village"},
        "V2": {"x": 2, "y": 7, "kind": "village"},
        "J1": {"x": 5, "y": 5, "kind": "junction"},
        "C1": {"x": 9, "y": 8, "kind": "centre"},
    },
    "roads": [{"a": "V1", "b": "J1"}, {"a": "V2", "b": "J1"}, {"a": "J1", "b": "C1"}],
    "centres": {"C1": {"machines": {"C1-M1": "general", "C1-M2": "hbv", "C1-M3": "hcv"}}},
}
