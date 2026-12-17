"""The demo world: a two-level Sahiwal-area referral map, demo data.

Level 1 (district view): real towns at verified coordinates
(dialysis/geo.py, sources in docs/MAP_DATA.md) -- Sahiwal and Chichawatni
tehsils of Sahiwal district, plus the neighbouring referral towns
Pakpattan/Arifwala (Pakpattan district), Kamalia (Toba Tek Singh) and
Okara (Okara district).

Level 2 (local view): click a town and it opens to its main
villages/areas (names sourced from tehsil union-council lists) around a
DEMO centre in that town. Local places are REAL graph nodes with real
local roads, so the planner itself -- not just the picture -- handles a
Kamalia patient treated in Kamalia, a flooded within-city segment, and
referral to another town when the local centre cannot help. Local
positions are approximate offsets around the verified town centre
("approximate local layout, demo"); centres/machines/slots, patients,
road reports and water depths are SYNTHETIC. No real dialysis unit,
patient or address is shown.
"""
import copy
import math
from dataclasses import dataclass

from . import geo


def road_key(a, b):
    """One name for a road whichever way round it is written: 'J1-V2'."""
    return "-".join(sorted((a, b)))


@dataclass
class World:
    places: dict     # name -> {x, y, kind, label?, lat?, lon?, level, parent}
    roads: list      # dicts: a, b, km, water_cm, status, hours_old, closes_at, reported_at
    centres: dict    # name -> {"power": bool, "water": bool, "machines": {id: group}}
    patients: list   # dicts: see make_patient()
    session_starts: tuple = None   # None = config.SLOT_STARTS
    name: str = "Sahiwal area referral map (demo centres, fictional patients)"
    speeds: dict = None            # typical km/h per vehicle; None = invented demo values

    def straight_km(self, a, b):
        """Straight-line distance between two places (used by the A* heuristic)."""
        pa, pb = self.places[a], self.places[b]
        return math.hypot(pa["x"] - pb["x"], pa["y"] - pb["y"])

    def villages(self):
        """Places where a patient may live (district towns and local villages)."""
        return sorted(n for n, p in self.places.items() if p["kind"] == "village")

    def towns(self):
        """District-level town anchors, in map order."""
        return [n for n, p in self.places.items() if p.get("level", "district") != "local"]

    def local_places(self, town):
        """Places shown on one town's local map (the town plus its locals)."""
        return [n for n, p in self.places.items()
                if n == town or p.get("parent") == town]

    def copy(self):
        return copy.deepcopy(self)


# District-level anchors. name: (x_km, y_km) on the demo grid.
_PLACE_XY = {
    "V1": (0, 0), "V2": (2, 7), "V3": (6, 1), "J1": (5, 5),
    "J2": (10, 3), "C1": (9, 8), "C2": (15, 4), "V4": (13, 0),
}
_KIND = {"V": "village", "J": "junction", "C": "centre"}

# Inter-town roads. a, b, water_cm, status, hours_old, closes_at
# (hour counted from today 00:00; 99 = does not close in the plan window)
_ROAD_ROWS = [
    ("V1", "J1", 5, "open", 1, 99), ("V1", "V3", 0, "open", 1, 99),
    ("V2", "J1", 10, "open", 2, 20), ("V2", "C1", 15, "open", 1, 99),
    # V3-J2 is open but 25 cm deep: cars/tractors may pass, a rickshaw
    # (15 cm limit) may not. Inter-town referral routes must respect the
    # same vehicle water limits as local streets.
    ("V3", "J1", 40, "blocked", 1, 99), ("V3", "J2", 25, "open", 1, 99),
    ("J1", "C1", 10, "open", 1, 30), ("J1", "J2", 20, "open", 2, 99),
    ("J2", "C1", 0, "unknown", 9, 99), ("J2", "C2", 10, "open", 1, 99),
    ("V4", "J2", 25, "open", 1, 20), ("V4", "C2", 5, "open", 1, 99),
    ("C1", "C2", 5, "open", 1, 99),
]

# Local level, per town anchor:
#   centre: (centre_id, {machine_id: group}) or None (referral town)
#   villages: (id, sourced name, dx_km_east, dy_km_north) -- approximate
#             offsets around the verified town centre, demo layout only.
# Village/area names are sourced from tehsil union-council lists
# (docs/MAP_DATA.md); positions are NOT surveyed village coordinates.
_LOCAL = {
    "V1": dict(  # Chichawatni tehsil, Sahiwal district
        centre=("CCHI", {"CCHI-M1": "general", "CCHI-M2": "hcv"}),
        villages=[("CHI1", "Kassowal", -6, 3), ("CHI2", "Iqbal Nagar", 5, 4),
                  ("CHI3", "Ghaziabad", -4, -5), ("CHI4", "Chak 42/12.L", 6, -4)]),
    "V2": dict(  # Kamalia tehsil, Toba Tek Singh district (neighbour)
        centre=("CKAM", {"CKAM-M1": "general", "CKAM-M2": "hcv"}),
        villages=[("KAM1", "Beroon Kamalia", -3, 2), ("KAM2", "Kot Pathana", 5, 4),
                  ("KAM3", "Shahpur", -5, -4), ("KAM4", "Chak 739/GB", 6, -3)]),
    "V3": dict(  # Arifwala tehsil, Pakpattan district (neighbour)
        centre=("CARF", {"CARF-M1": "general", "CARF-M2": "hbv"}),
        villages=[("ARF1", "Qaboola", -6, 2), ("ARF2", "Chak Shafi", 5, 4),
                  ("ARF3", "Chak Jeewan Shah", -4, -5), ("ARF4", "Pir Saddar Din", 6, -3)]),
    "J1": dict(  # Harappa town, Sahiwal tehsil
        centre=("CHAR", {"CHAR-M1": "general", "CHAR-M2": "hcv"}),
        villages=[("HAR1", "Jinnah Town Harappa", -3, 3), ("HAR2", "Muhammad Pur", 5, 3),
                  ("HAR3", "Dadrah", -5, -3), ("HAR4", "Murad Ke Kathia", 5, -4)]),
    "J2": dict(  # Yousafwala: no demo centre -- referral to Sahiwal/Okara
        centre=None,
        villages=[("YOU1", "Noor Shah", -2, 7), ("YOU2", "Qadirabad", 6, 3),
                  ("YOU3", "Karyal", -6, -3)]),
    "C1": dict(  # Sahiwal city: main centre is the anchor, plus North/South
        centre=None,
        centres=[("CSAHN", "Sahiwal North demo centre", 2.2, 2.2,
                  {"CSAHN-M1": "general", "CSAHN-M2": "hbv"}),
                 ("CSAHS", "Sahiwal South demo centre", 2.5, -2.5,
                  {"CSAHS-M1": "general", "CSAHS-M2": "hcv"})],
        villages=[("SAH1", "Tariq-bin-Ziad Colony", -3, 2), ("SAH2", "Chak 86/6.R", 3, 3),
                  ("SAH3", "Qasimabad", -4, -3), ("SAH4", "Gulistan", 4, -3)]),
    "C2": dict(  # Okara city (centre is the anchor itself)
        centre=None,
        villages=[("OKA1", "Gogera", -6, 2), ("OKA2", "Jaboka", 5, 4),
                  ("OKA3", "Satghara", -4, -5), ("OKA4", "Bibi Pur", 6, -3)]),
    "V4": dict(  # Pakpattan tehsil, Pakpattan district (neighbour)
        centre=("CPAK", {"CPAK-M1": "general", "CPAK-M2": "hbv"}),
        villages=[("PAK1", "Bunga Hayat", -6, 3), ("PAK2", "Malka Hans", 6, 4),
                  ("PAK3", "Chak Bedi", -5, -4), ("PAK4", "Peer Ghani", 5, -4),
                  ("PAK5", "Kalyana", 0, 7)]),
}

# Local road exceptions: (a, b) -> (water_cm, status, hours_old).
# Everything else local is open, fresh (1 h) and shallow (5 cm).
# P09 lives in Malka Hans (Pakpattan): the direct local road to the
# Pakpattan demo centre is BLOCKED and the road to the town anchor is
# 25 cm deep -- too deep for a rickshaw (15 cm limit). Due tomorrow with
# no doctor-approved early session, P09 honestly cannot be placed:
# staff must arrange referral/relocation/ambulance. This is deliberate:
# within-city flooding can cut a patient off from their OWN town centre.
_LOCAL_ROAD_OVERRIDES = {
    ("PAK2", "CPAK"): (45, "blocked", 1),
    ("PAK2", "V4"): (25, "open", 1),
    ("SAH3", "C1"): (10, "open", 6),        # report too old: not trusted
    ("KAM3", "V2"): (0, "unknown", 9),      # no fresh report: not trusted
    ("PAK5", "V4"): (10, "open", 5),        # report too old: not trusted
}


def make_patient(pid, home, group, due_day, early_ok, vehicle, phone,
                 address="", landmark="", phone_number="", schedule=""):
    """Build one patient record.

    due_day   0 = today, 1 = tomorrow
    early_ok  True only if a DOCTOR has approved a session before the due day
    phone     "yes"/"no": can staff reach the patient by phone?
    address/landmark/phone_number/schedule: crisis registry fields (v2.9).
    Demo values are fictional; the map pin stays at AREA level, never exact.
    """
    return dict(id=pid, home=home, group=group, due_day=due_day,
                early_ok=early_ok, vehicle=vehicle, phone=phone,
                address=address, landmark=landmark,
                phone_number=phone_number, schedule=schedule)


def demo_patients():
    """Twelve fictional patients (codes only, no names), in local villages.

    Address/landmark/phone/schedule are invented demo registry data.
    Sahiwal (the default city) has three demo centres and three patients;
    P09 Malka Hans remains the honest unplaced/act-now story.
    """
    return [
        make_patient("P01", "CHI1", "general", 0, False, "car", "yes", "Demo house 1, Kassowal", "Near demo school", "0300-0000001", "Mon/Wed/Fri"),
        make_patient("P02", "KAM1", "hcv", 1, True, "rickshaw", "yes", "Demo house 2, Beroon Kamalia", "Near demo mosque", "0300-0000002", "Tue/Thu/Sat"),
        make_patient("P03", "KAM2", "general", 0, False, "car", "no", "Demo house 3, Kot Pathana", "Near demo shop", "", "Mon/Wed/Fri"),
        make_patient("P04", "HAR1", "hcv", 0, False, "tractor", "yes", "Demo house 4, Jinnah Town Harappa", "Near demo park", "0300-0000004", "Tue/Thu/Sat"),
        make_patient("P05", "ARF1", "general", 1, True, "car", "yes", "Demo house 5, Qaboola", "Near demo bazaar", "0300-0000005", "Mon/Wed/Fri"),
        make_patient("P06", "PAK1", "hbv", 0, False, "rickshaw", "no", "Demo house 6, Bunga Hayat", "Near demo well", "", "Tue/Thu/Sat"),
        make_patient("P07", "OKA1", "general", 1, True, "tractor", "yes", "Demo house 7, Gogera", "Near demo school", "0300-0000007", "Mon/Wed/Fri"),
        make_patient("P08", "SAH1", "general", 0, False, "car", "yes", "Demo house 8, Tariq-bin-Ziad Colony, Sahiwal", "Near demo park", "0300-0000008", "Mon/Wed/Fri"),
        make_patient("P09", "PAK2", "general", 1, False, "rickshaw", "no", "Demo house 9, Malka Hans", "Near demo shrine road", "", "Tue/Thu/Sat"),
        make_patient("P10", "YOU1", "hbv", 1, True, "car", "yes", "Demo house 10, Noor Shah", "Near demo canal bridge", "0300-0000010", "Mon/Wed/Fri"),
        make_patient("P11", "SAH2", "hcv", 0, False, "rickshaw", "yes", "Demo house 11, Chak 86/6.R, Sahiwal", "Near demo water tank", "0300-0000011", "Tue/Thu/Sat"),
        make_patient("P12", "SAH4", "general", 0, False, "car", "no", "Demo house 12, Gulistan, Sahiwal", "Near demo clinic", "", "Mon/Wed/Fri"),
    ]


def _local_place(anchor, dx_km, dy_km):
    """Approximate local position around a verified town centre (demo layout)."""
    ax, ay = _PLACE_XY[anchor]
    _label, lat, lon, _src = geo.SAHIWAL_PLACES[anchor]
    return dict(
        x=round(ax + dx_km * 0.18, 3), y=round(ay + dy_km * 0.18, 3),
        lat=round(lat + dy_km / 111.32, 6),
        lon=round(lon + dx_km / (111.32 * math.cos(math.radians(lat))), 6),
        level="local", parent=anchor,
        geo_source="approximate local layout around verified town centre (demo)")


def demo_world():
    """A fresh copy of the whole two-level demo scenario."""
    places = {}
    for name, (x, y) in _PLACE_XY.items():
        places[name] = dict(x=x, y=y, kind=_KIND[name[0]], level="district",
                            parent=None, **geo.place_geo(name))

    def straight(a, b):
        pa, pb = places[a], places[b]
        return math.hypot(pa["x"] - pb["x"], pa["y"] - pb["y"])

    # Inter-town road length = straight line x 1.2 (real roads are not straight).
    roads = [dict(a=a, b=b, km=round(straight(a, b) * 1.2, 2), water_cm=w,
                  status=s, hours_old=h, closes_at=c, reported_at=None)
             for a, b, w, s, h, c in _ROAD_ROWS]

    centres = {
        "C1": {"power": True, "water": True,
               "machines": {"C1-M1": "general", "C1-M2": "hcv"}},
        "C2": {"power": True, "water": True,
               "machines": {"C2-M1": "general", "C2-M2": "hbv", "C2-M3": "general"}},
    }

    def add_road(a, b, km):
        water, status, age = _LOCAL_ROAD_OVERRIDES.get(
            (a, b), _LOCAL_ROAD_OVERRIDES.get((b, a), (5, "open", 1)))
        roads.append(dict(a=a, b=b, km=round(max(km, straight(a, b)), 2),
                          water_cm=water, status=status, hours_old=age,
                          closes_at=99, reported_at=None))

    for anchor, spec in _LOCAL.items():
        town = geo.SAHIWAL_PLACES[anchor][0]
        centre_id = anchor if places[anchor]["kind"] == "centre" else None
        if spec["centre"]:
            centre_id, machines = spec["centre"]
            places[centre_id] = dict(kind="centre", label=f"{town} demo centre",
                                     **_local_place(anchor, 0.9, 0.9))
            centres[centre_id] = {"power": True, "water": True,
                                  "machines": dict(machines)}
            add_road(anchor, centre_id, 1.6)
        extra_centres = []
        for cid, label, dx, dy, machines in spec.get("centres", []):
            places[cid] = dict(kind="centre", label=label, **_local_place(anchor, dx, dy))
            centres[cid] = {"power": True, "water": True, "machines": dict(machines)}
            add_road(anchor, cid, round(math.hypot(dx, dy) * 1.2, 2))
            extra_centres.append((cid, dx, dy))
        village_ids = []
        for vid, label, dx, dy in spec["villages"]:
            places[vid] = dict(kind="village", label=label,
                               **_local_place(anchor, dx, dy))
            village_ids.append(vid)
            dist = math.hypot(dx, dy)
            add_road(vid, anchor, round(dist * 1.2, 2))
            if centre_id and centre_id != anchor:
                add_road(vid, centre_id, round(math.hypot(dx - 0.9, dy - 0.9) * 1.2, 2))
            for cid, cx, cy in extra_centres:
                add_road(vid, cid, round(math.hypot(dx - cx, dy - cy) * 1.2, 2))
        # a couple of village-to-village links so one flooded segment
        # can reroute locally instead of always cutting a village off
        for a, b in zip(village_ids, village_ids[1:]):
            if (a, b) == ("PAK1", "PAK2") or (a, b) == ("PAK2", "PAK3"):
                continue  # Malka Hans stays cut off in the demo story
            pa, pb = places[a], places[b]
            km = geo.haversine_km(pa["lat"], pa["lon"], pb["lat"], pb["lon"]) * 1.2
            add_road(a, b, round(km, 2))

    return World(places=places, roads=roads, centres=centres,
                 patients=demo_patients())


def slot_label(start):
    """32 -> 'Tomorrow 08:00'."""
    return f"{'Today' if start < 24 else 'Tomorrow'} {start % 24:02d}:00"
