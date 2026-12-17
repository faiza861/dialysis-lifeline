"""v2.9 city-focused redesign: one city map, registry data, local-first."""
import base64
import json
import math
import tempfile
import unittest
from pathlib import Path

from dialysis.planner import Planner
from dialysis.spreadsheet import SpreadsheetError
from dialysis.storage import Storage
from dialysis.template import (centre_template_csv, centre_template_xlsx,
                               patient_template_csv, patient_template_xlsx)
from dialysis.world import demo_world

ROOT = Path(__file__).resolve().parent.parent


def _spread(n, top, bottom):
    if n <= 1:
        return [(top + bottom) / 2]
    return [top + i * (bottom - top) / (n - 1) for i in range(n)]


def city_layout(places, town=None):
    """Replica of static/app.js cityLayout() v2.11 two columns."""
    villages = [p for p in places if p["kind"] == "village" and p["name"] != town]
    centres = [p for p in places if p["kind"] == "centre"]
    pos = {}
    for p, y in zip(villages, _spread(len(villages), 88, 376)):
        pos[p["name"]] = [235, y]
    for p, y in zip(centres, _spread(len(centres), 110, 330)):
        pos[p["name"]] = [525, y]
    return pos


def label_box(place, xy):
    x, y = xy
    text = place.get("label") or place["name"]
    width = len(text) * 7.2 + 6
    if place["kind"] == "centre":
        return (x - width / 2, y + 23, x + width / 2, y + 40, text)
    return (x - 23 - width, y - 8, x - 23, y + 9, text)


class CityLayoutLabels(unittest.TestCase):
    def test_every_city_labels_do_not_overlap_and_stay_on_map(self):
        world = demo_world()
        for town in world.towns():
            places = [dict(name=n, **world.places[n])
                      for n in world.local_places(town)]
            pos = city_layout(places, town)
            boxes = [label_box(p, pos[p["name"]]) for p in places if p["name"] in pos]
            for left, top, right, bottom, text in boxes:
                self.assertGreaterEqual(left, -2, f"{town} {text} off left")
                self.assertLessEqual(right, 722, f"{town} {text} off right")
                self.assertGreaterEqual(top, 0, f"{town} {text} off top")
                self.assertLessEqual(bottom, 440, f"{town} {text} off bottom")
            for i, a in enumerate(boxes):
                for b in boxes[i + 1:]:
                    overlap = a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]
                    self.assertFalse(overlap, f"{town}: '{a[4]}' overlaps '{b[4]}'")
            # place centres are spread out, not squeezed into a cluster
            pts = list(pos.values())
            for i, a in enumerate(pts):
                for b in pts[i + 1:]:
                    self.assertGreater(math.hypot(a[0] - b[0], a[1] - b[1]), 40,
                                       f"{town} places too close")


class DemoCityStory(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.planner = Planner(Storage(Path(self.tmp.name) / "data"))

    def tearDown(self):
        self.tmp.cleanup()

    def test_sahiwal_has_three_centres_and_local_patients(self):
        state = self.planner.plan()
        sahiwal = [cid for cid, c in state["centres"].items() if c["city"] == "C1"]
        self.assertEqual(sorted(sahiwal), ["C1", "CSAHN", "CSAHS"])
        self.assertEqual((state["summary"]["total"], state["summary"]["placed"],
                          state["summary"]["unplaced"]), (20, 19, 1))
        rows = {r["id"]: r for r in state["patients"]}
        self.assertEqual(rows["P09"]["status"], "unplaced")      # honest act-now
        self.assertTrue(rows["P12"]["local_centre"])             # Gulistan -> Sahiwal
        self.assertTrue(rows["P11"]["local_centre"])
        self.assertTrue(rows["P10"]["referral"])                 # no local centre
        for pid in ("P01", "P02", "P03", "P04", "P05", "P06", "P07", "P08"):
            self.assertTrue(rows[pid]["local_centre"], pid)
        self.assertTrue(state["verification"]["ok"])

    def test_address_masked_for_viewer_only(self):
        shown = self.planner.plan()["patients"][0]
        masked = self.planner.plan(mask_private=True)["patients"][0]
        self.assertIn("Demo house", shown["address"])
        self.assertNotIn("Demo house", masked["address"])
        self.assertIn("hidden for viewer", masked["address"])
        self.assertEqual(masked["phone_number"], "•••")
        self.assertNotIn("Demo house", self.planner.csv())      # never exported

    def test_patient_excel_and_csv_import(self):
        world = demo_world()
        for name, data in (("p.xlsx", patient_template_xlsx(world)),
                           ("p.csv", patient_template_csv(world))):
            self.assertEqual(self.planner.import_patients_file(name, data), 20)
        csv_text = ("Patient code,Home area/village,Address/landmark,Phone number,"
                    "Can phone? (yes/no),Infection group,Vehicle,Due (today/tomorrow),"
                    "Doctor approved early? (yes/no),Schedule\n"
                    "P21,Gulistan,Demo lane 9 near clinic,0300-9999999,yes,general,car,"
                    "today,no,Mon/Wed/Fri\n").encode()
        self.assertEqual(self.planner.import_patients_file("new.csv", csv_text), 1)
        row = next(r for r in self.planner.plan()["patients"] if r["id"] == "P21")
        self.assertEqual(row["home"], "SAH4")
        self.assertTrue(row["local_centre"])
        bad = csv_text.replace(b"Gulistan", b"Nowhereville")
        with self.assertRaises(SpreadsheetError) as caught:
            self.planner.import_patients_file("bad.csv", bad)
        self.assertIn("Row 2", str(caught.exception))
        self.assertIn("Nothing was imported", str(caught.exception))

    def test_centre_excel_import_and_profile_form(self):
        world = demo_world()
        self.assertEqual(self.planner.import_centres_file(
            "c.xlsx", centre_template_xlsx(world)), 11)
        self.assertEqual(self.planner.import_centres_file(
            "c.csv", centre_template_csv(world)), 11)
        self.planner.set_centre_profile(
            "CSAHN", "Sahiwal North Renal Unit (demo)", "Chak 86/6.R",
            {"CSAHN-M1": "general", "CSAHN-M2": "hbv", "CSAHN-M3": "general"})
        centre = self.planner.plan()["centres"]["CSAHN"]
        self.assertEqual(centre["name"], "Sahiwal North Renal Unit (demo)")
        self.assertEqual(len(centre["all_machines"]), 3)
        bad = (b"Centre code,Centre name,Area place,General machines,HBV machines,"
               b"HCV machines,Power? (yes/no),Water? (yes/no)\n"
               b"CZZ,Nowhere,Gulistan,1,0,0,yes,yes\n")
        with self.assertRaises(SpreadsheetError):
            self.planner.import_centres_file("bad.csv", bad)

    def test_templates_round_trip(self):
        self.assertIn(b"Patient code", self.planner.patient_template("csv"))
        self.assertIn(b"Centre code", self.planner.centre_template("csv"))
        self.assertTrue(self.planner.patient_template("xlsx")[:2] == b"PK")
        self.assertTrue(self.planner.centre_template("xlsx")[:2] == b"PK")


class FrontendCityMap(unittest.TestCase):
    def test_map_tab_and_data_feeding_ui_exist(self):
        js = (ROOT / "static" / "app.js").read_text()
        html = (ROOT / "static" / "index.html").read_text()
        for needle in ('data-view="map"', 'id="view-map"', 'id="open-map"',
                       'id="map-full"', 'id="import-patients"',
                       'id="import-centres"', 'id="f-address"',
                       "patients-template.xlsx", "centres-template.xlsx"):
            self.assertIn(needle, html, needle)
        for needle in ("cityLayout", "patient-pin", "referral-line",
                       "requestFullscreen", "bindImport",
                       "/api/patients/import", "/api/centres/import",
                       "/api/centres/profile", "defaultCity"):
            self.assertIn(needle, js, needle)
        # Overview no longer carries the intermingled multi-town map
        overview = html.split('id="view-overview"')[1].split('id="view-map"')[0]
        self.assertNotIn('id="map-box"', overview)
        self.assertIn("City map preview", overview)


if __name__ == "__main__":
    unittest.main()
