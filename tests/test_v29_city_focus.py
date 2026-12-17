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


def city_layout(places):
    """Replica of static/app.js cityLayout() for label-overlap checking."""
    W = 720
    centres = [p for p in places if p["kind"] == "centre"]
    villages = [p for p in places if p["kind"] == "village"]
    others = [p for p in places if p["kind"] not in ("centre", "village")]
    pos = {}
    slots = ([[W / 2, 205]] if len(centres) <= 1 else
             [[245, 205], [475, 205]] if len(centres) == 2 else
             [[175, 215], [360, 175], [545, 215]] if len(centres) == 3 else
             [[120 + i * (480 / max(len(centres) - 1, 1)), 205]
              for i in range(len(centres))])
    for p, xy in zip(centres, slots):
        pos[p["name"]] = xy
    for i, p in enumerate(villages):
        angle = -math.pi / 2 + i * 2 * math.pi / max(len(villages), 1)
        pos[p["name"]] = [W / 2 + math.cos(angle) * 285,
                          215 + math.sin(angle) * 148]
    for i, p in enumerate(others):
        pos[p["name"]] = [W / 2, 298 if centres else 215 + i * 40]
    return pos


def label_box(place, xy):
    x, y = xy
    vx, vy = x - 360, y - 215
    anchor = ("middle" if place["kind"] == "centre" else
              "start" if vx < -180 else "end" if vx > 180 else
              "end" if vx < -60 else "start" if vx > 60 else "middle")
    dx = -22 if anchor == "end" else 22 if anchor == "start" else 0
    dy = (34 if place["kind"] == "centre" else -28 if abs(vx) > 180
          else -24 if vy < -40 else 32 if vy > 40 else 4)
    text = place.get("label") or place["name"]
    width = len(text) * 7.6 + 8
    lx = x + dx
    left = lx if anchor == "start" else lx - width if anchor == "end" else lx - width / 2
    return (left, y + dy - 8, left + width, y + dy + 8, text)


class CityLayoutLabels(unittest.TestCase):
    def test_every_city_labels_do_not_overlap_and_stay_on_map(self):
        world = demo_world()
        for town in world.towns():
            places = [dict(name=n, **world.places[n])
                      for n in world.local_places(town)]
            pos = city_layout(places)
            boxes = [label_box(p, pos[p["name"]]) for p in places]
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
                    self.assertGreater(math.hypot(a[0] - b[0], a[1] - b[1]), 55,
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
                          state["summary"]["unplaced"]), (12, 11, 1))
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
            self.assertEqual(self.planner.import_patients_file(name, data), 12)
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
            "c.xlsx", centre_template_xlsx(world)), 9)
        self.assertEqual(self.planner.import_centres_file(
            "c.csv", centre_template_csv(world)), 9)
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
        for needle in ("cityLayout", "patient-pin", "referral-g",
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
