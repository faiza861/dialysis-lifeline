"""The demo world: curated city diagrams with fictional demo data.

Four clearly visible demo cities (v2.12): Sahiwal (main), Pakpattan
(Sutlej flood belt), Kamalia (Ravi side) and Dadu, Sindh -- the most
vulnerable city from the research in docs/VULNERABLE_CITY.md, now a
first-class city inside the app (map, centres, roads, patients), not
only a sample file. The Sahiwal-area towns keep their verified
coordinates (dialysis/geo.py, sources in docs/MAP_DATA.md); Dadu is a
separate, disconnected component (no roads to Punjab, so the planner
can never route a Dadu patient to a Punjab centre; Larkana/Hyderabad
are referral arrows only).

Each city opens to its main villages/areas (names sourced from tehsil
union-council lists) around DEMO centres in that city. Local places are
REAL graph nodes with real local roads, so the planner itself -- not
just the picture -- handles a Kamalia patient treated in Kamalia, a
flooded within-city segment, and referral when the local centre cannot
help. Local positions are approximate offsets around the town centre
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

# Dadu, Sindh (v2.12): fourth curated demo city, inside the app.
# Anchor "DAD" is the main demo centre (label "Dadu" so the city chip
# reads Dadu); "CDADN" is the Dadu North demo centre. Areas are real
# Dadu tehsil/union-council names (docs/VULNERABLE_CITY.md); lat/lon are
# approximate town positions, grid offsets are a scaled demo layout.
# Distances are planning assumptions for local confirmation, not
# surveyed road lengths. NO roads connect Dadu to the Punjab towns:
# referral is Larkana/Hyderabad (arrows only, no centres there).
# D01 Johi: direct road to the main centre BLOCKED, rerouted to Dadu
# North -- the honest blocked-road story for Dadu. D08 Wahi Pandhi:
# road to Dadu North unknown, main centre road clear.
_DADU_ANCHOR = "DAD"
_DADU_XY = (-70, -60)          # far from the Punjab grid: disconnected
_DADU_AREAS = [  # id, name, lat, lon, grid dx, dy, km to DAD, km to CDADN
    ("DAD1", "Johi", 26.69, 67.61, -13, -4, 18, 21),
    ("DAD2", "Mehar", 27.18, 67.82, 3, 38, 45, 48),
    ("DAD3", "Khairpur Nathan Shah", 27.10, 67.73, -5, 32, 40, 43),
    ("DAD4", "Phulji Station", 26.65, 67.85, 5, -7, 12, 15),
    ("DAD5", "Sita Road", 26.91, 67.84, 5, 16, 22, 25),
    ("DAD6", "Kakar", 26.99, 67.72, -5, 23, 30, 33),
    ("DAD7", "Radhan", 27.28, 67.90, 9, 47, 58, 61),
    ("DAD8", "Wahi Pandhi", 26.83, 67.48, -25, 8, 35, 38),
]
_DADU_ROAD_OVERRIDES = {
    ("DAD1", "DAD"): (45, "blocked", 1),    # Johi -> main centre blocked
    ("DAD1", "CDADN"): (8, "open", 1),      # reroute: Dadu North clear
    ("DAD8", "CDADN"): (0, "unknown", 9),   # no fresh report: not trusted
}
_DADU_REFERRAL = [  # referral towns: arrows only, no demo centre
    ("LARK", "Larkana", 27.56, 68.21, 30, 55, 110),
    ("HYDB", "Hyderabad", 25.40, 68.37, 25, -70, 160),
]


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
    """Twenty fictional patients (codes only, no names), in local villages.

    Address/landmark/phone/schedule are invented demo registry data.
    Sahiwal (the default city) has three demo centres and three patients;
    P09 Malka Hans remains the honest unplaced/act-now story. D01-D08 are
    the Dadu patients (v2.12), matching the Dadu patients template rows.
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
        # Dadu, Sindh (v2.12): fictional example patients, demo addresses.
        make_patient("D01", "DAD1", "general", 0, False, "car", "yes", "Demo house D1, Johi", "Near demo school", "0300-0000101", "Mon/Wed/Fri"),
        make_patient("D02", "DAD2", "hcv", 1, False, "rickshaw", "yes", "Demo house D2, Mehar", "Near demo mosque", "0300-0000102", "Tue/Thu/Sat"),
        make_patient("D03", "DAD3", "general", 0, False, "tractor", "no", "Demo house D3, Khairpur Nathan Shah", "Near demo shop", "", "Mon/Wed/Fri"),
        make_patient("D04", "DAD4", "hbv", 1, True, "car", "yes", "Demo house D4, Phulji Station", "Near demo station", "0300-0000104", "Tue/Thu/Sat"),
        make_patient("D05", "DAD5", "general", 0, False, "car", "yes", "Demo house D5, Sita Road", "Near demo bazaar", "0300-0000105", "Mon/Wed/Fri"),
        make_patient("D06", "DAD6", "hcv", 1, False, "rickshaw", "no", "Demo house D6, Kakar", "Near demo well", "", "Tue/Thu/Sat"),
        make_patient("D07", "DAD7", "general", 0, False, "tractor", "yes", "Demo house D7, Radhan", "Near demo canal bridge", "0300-0000107", "Mon/Wed/Fri"),
        make_patient("D08", "DAD8", "hbv", 1, True, "car", "yes", "Demo house D8, Wahi Pandhi", "Near demo clinic", "0300-0000108", "Tue/Thu/Sat"),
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

    # ---- Dadu, Sindh: fourth curated city, disconnected component ----
    ax, ay = _DADU_XY
    places[_DADU_ANCHOR] = dict(
        x=ax, y=ay, kind="centre", label="Dadu", level="district",
        parent=None, lat=26.7317, lon=67.7796,
        geo_source="approximate town position (demo)")
    centres[_DADU_ANCHOR] = {
        "power": True, "water": True, "name": "Dadu demo centre",
        "area": "Dadu",
        "machines": {"DAD-M1": "general", "DAD-M2": "general",
                     "DAD-M3": "hcv"}}
    places["CDADN"] = dict(
        x=ax + 2, y=ay + 3, kind="centre", label="Dadu North demo centre",
        level="local", parent=_DADU_ANCHOR, lat=26.80, lon=67.84,
        geo_source="approximate local layout around Dadu (demo)")
    centres["CDADN"] = {
        "power": True, "water": True,
        "machines": {"CDADN-M1": "general", "CDADN-M2": "hbv"}}

    def add_dadu_road(a, b, km):
        water, status, age = _DADU_ROAD_OVERRIDES.get(
            (a, b), _DADU_ROAD_OVERRIDES.get((b, a), (5, "open", 1)))
        roads.append(dict(a=a, b=b, km=km, water_cm=water, status=status,
                          hours_old=age, closes_at=99, reported_at=None))

    add_dadu_road(_DADU_ANCHOR, "CDADN", 4)
    for vid, label, lat, lon, dx, dy, km_main, km_north in _DADU_AREAS:
        places[vid] = dict(
            x=ax + dx, y=ay + dy, kind="village", label=label,
            level="local", parent=_DADU_ANCHOR, lat=lat, lon=lon,
            geo_source="approximate local layout around Dadu (demo)")
        add_dadu_road(vid, _DADU_ANCHOR, km_main)
        add_dadu_road(vid, "CDADN", km_north)
    for rid, label, lat, lon, dx, dy, km in _DADU_REFERRAL:
        places[rid] = dict(
            x=ax + dx, y=ay + dy, kind="village", label=label,
            level="district", parent=None, lat=lat, lon=lon,
            geo_source="approximate town position (demo)")
        # referral corridor only (no demo centre there); report too old
        # to trust, so it is never used as a treatment route
        roads.append(dict(a=_DADU_ANCHOR, b=rid, km=km, water_cm=10,
                          status="open", hours_old=9, closes_at=99,
                          reported_at=None))

    return World(places=places, roads=roads, centres=centres,
                 patients=demo_patients(),
                 name=("Sahiwal, Pakpattan, Kamalia and Dadu demo cities "
                       "(demo centres, fictional patients)"))


def slot_label(start):
    """32 -> 'Tomorrow 08:00'."""
    return f"{'Today' if start < 24 else 'Tomorrow'} {start % 24:02d}:00"
