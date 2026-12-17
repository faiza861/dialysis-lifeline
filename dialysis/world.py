"""The demo world: real Sahiwal-area towns, demo roads/centres/patients.

Town names and coordinates are real (dialysis/geo.py, verified sources in
docs/MAP_DATA.md). Patients, road reports, water depths, machines and slots
are SYNTHETIC. The two centres are DEMO centres placed at real towns
(Sahiwal and Okara), not real dialysis units.

The starter code kept this data in module-level lists that other modules
changed in place. Here it lives in a small World object that is passed
around, so tests can build their own world without side effects.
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
    places: dict     # name -> {"x": km, "y": km, "kind": village|junction|centre}
    roads: list      # dicts: a, b, km, water_cm, status, hours_old, closes_at, reported_at
    centres: dict    # name -> {"power": bool, "water": bool, "machines": {id: group}}
    patients: list   # dicts: see make_patient()
    session_starts: tuple = None   # None = config.SLOT_STARTS
    name: str = "Sahiwal area, Punjab (demo centres, fictional patients)"
    speeds: dict = None            # typical km/h per vehicle; None = invented demo values

    def straight_km(self, a, b):
        """Straight-line distance between two places (used by the A* heuristic)."""
        pa, pb = self.places[a], self.places[b]
        return math.hypot(pa["x"] - pb["x"], pa["y"] - pb["y"])

    def villages(self):
        """Places where a patient may live."""
        return sorted(n for n, p in self.places.items() if p["kind"] == "village")

    def copy(self):
        return copy.deepcopy(self)


# name: (x_km, y_km)
_PLACE_XY = {
    "V1": (0, 0), "V2": (2, 7), "V3": (6, 1), "J1": (5, 5),
    "J2": (10, 3), "C1": (9, 8), "C2": (15, 4), "V4": (13, 0),
}
_KIND = {"V": "village", "J": "junction", "C": "centre"}

# a, b, water_cm, status, hours_old, closes_at (hour counted from today 00:00)
_ROAD_ROWS = [
    ("V1", "J1", 5, "open", 1, 99), ("V1", "V3", 0, "open", 1, 99),
    ("V2", "J1", 10, "open", 2, 20), ("V2", "C1", 15, "open", 1, 99),
    # V3-J2 is open but 25 cm deep: cars/tractors may pass, a rickshaw (15 cm
    # limit) may not. That is why demo patient P09 (rickshaw, due tomorrow, no
    # doctor-approved early session) cannot be placed: the only route that is
    # still open tomorrow is too deep for the vehicle. Staff must arrange a
    # referral/relocation instead -- the demo shows this on purpose.
    ("V3", "J1", 40, "blocked", 1, 99), ("V3", "J2", 25, "open", 1, 99),
    ("J1", "C1", 10, "open", 1, 30), ("J1", "J2", 20, "open", 2, 99),
    ("J2", "C1", 0, "unknown", 9, 99), ("J2", "C2", 10, "open", 1, 99),
    ("V4", "J2", 25, "open", 1, 20), ("V4", "C2", 5, "open", 1, 99),
    ("C1", "C2", 5, "open", 1, 99),
]


def make_patient(pid, home, group, due_day, early_ok, vehicle, phone):
    """Build one patient record.

    due_day   0 = today, 1 = tomorrow
    early_ok  True only if a DOCTOR has approved a session before the due day
    phone     "yes"/"no": can staff reach the patient by phone?
    """
    return dict(id=pid, home=home, group=group, due_day=due_day,
                early_ok=early_ok, vehicle=vehicle, phone=phone)


def demo_patients():
    """Ten fictional patients (IDs only, no names)."""
    return [
        make_patient("P01", "V1", "general", 0, False, "car", "yes"),
        make_patient("P02", "V1", "hcv", 1, True, "rickshaw", "yes"),
        make_patient("P03", "V2", "general", 0, False, "car", "no"),
        make_patient("P04", "V2", "hcv", 0, False, "tractor", "yes"),
        make_patient("P05", "V3", "general", 1, True, "car", "yes"),
        make_patient("P06", "V3", "hbv", 0, False, "rickshaw", "no"),
        make_patient("P07", "V4", "general", 1, True, "tractor", "yes"),
        make_patient("P08", "V4", "general", 0, False, "car", "yes"),
        make_patient("P09", "V1", "general", 1, False, "rickshaw", "no"),
        make_patient("P10", "V2", "hbv", 1, True, "car", "yes"),
    ]


def demo_world():
    """A fresh copy of the whole demo scenario."""
    places = {name: dict(x=x, y=y, kind=_KIND[name[0]], **geo.place_geo(name))
              for name, (x, y) in _PLACE_XY.items()}

    def straight(a, b):
        (x1, y1), (x2, y2) = _PLACE_XY[a], _PLACE_XY[b]
        return math.hypot(x1 - x2, y1 - y2)

    # Road length = straight line x 1.2, because real roads are not straight.
    roads = [dict(a=a, b=b, km=round(straight(a, b) * 1.2, 2), water_cm=w,
                  status=s, hours_old=h, closes_at=c, reported_at=None)
             for a, b, w, s, h, c in _ROAD_ROWS]

    # Each machine serves one infection group only (demo rule: confirm with staff)
    centres = {
        "C1": {"power": True, "water": True,
               "machines": {"C1-M1": "general", "C1-M2": "hcv"}},
        "C2": {"power": True, "water": True,
               "machines": {"C2-M1": "general", "C2-M2": "hbv", "C2-M3": "general"}},
    }
    return World(places=places, roads=roads, centres=centres,
                 patients=demo_patients())


def slot_label(start):
    """32 -> 'Tomorrow 08:00'."""
    return f"{'Today' if start < 24 else 'Tomorrow'} {start % 24:02d}:00"
