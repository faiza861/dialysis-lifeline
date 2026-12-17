"""v2.12: Dadu is a fourth curated city INSIDE the demo app.

Map chip + diagram, Centres group, Roads filter, Patients D01-D08,
Tell-the-patient card data, dropdown sync -- and the planner can never
route a Dadu patient to a Punjab centre (disconnected component).
"""
import tempfile
import unittest
from pathlib import Path

from dialysis.planner import Planner
from dialysis.storage import Storage
from dialysis.validation import ID_PATTERN
from dialysis.world import demo_world

ROOT = Path(__file__).resolve().parent.parent
APP_JS = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
INDEX = (ROOT / "static" / "index.html").read_text(encoding="utf-8")

DADU_AREAS = ["Johi", "Mehar", "Khairpur Nathan Shah", "Phulji Station",
              "Sita Road", "Kakar", "Radhan", "Wahi Pandhi"]


class DaduInDemoWorld(unittest.TestCase):
    def test_dadu_places_centres_patients(self):
        w = demo_world()
        self.assertEqual(w.places["DAD"]["label"], "Dadu")
        self.assertEqual(w.places["DAD"]["kind"], "centre")
        labels = [w.places[f"DAD{i}"]["label"] for i in range(1, 9)]
        self.assertEqual(labels, DADU_AREAS)
        for i in range(1, 9):
            self.assertEqual(w.places[f"DAD{i}"]["parent"], "DAD")
        self.assertEqual(w.places["CDADN"]["label"], "Dadu North demo centre")
        self.assertEqual(w.places["CDADN"]["parent"], "DAD")
        dadu = [p for p in w.patients if p["id"].startswith("D")]
        self.assertEqual([p["id"] for p in dadu],
                         [f"D0{i}" for i in range(1, 9)])
        self.assertEqual([p["home"] for p in dadu],
                         [f"DAD{i}" for i in range(1, 9)])
        for p in dadu:  # fictional demo registry data, clearly labelled
            self.assertIn("Demo house", p["address"])
        self.assertEqual(len(w.patients), 20)
        self.assertEqual(len(w.centres), 11)

    def test_no_road_connects_dadu_to_punjab(self):
        w = demo_world()
        dadu = {n for n, p in w.places.items()
                if n == "DAD" or p.get("parent") == "DAD"
                or n in ("LARK", "HYDB")}
        for r in w.roads:
            self.assertEqual(r["a"] in dadu, r["b"] in dadu,
                             f"road {r['a']}-{r['b']} crosses regions")

    def test_patient_code_pattern_allows_city_letter(self):
        self.assertTrue(ID_PATTERN.match("D01"))
        self.assertTrue(ID_PATTERN.match("P11"))
        self.assertFalse(ID_PATTERN.match("Ali"))
        self.assertFalse(ID_PATTERN.match("D1"))


class DaduPlanStory(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.state = Planner(Storage(Path(self.tmp.name) / "data")).plan()
        self.rows = {r["id"]: r for r in self.state["patients"]}

    def tearDown(self):
        self.tmp.cleanup()

    def test_demo_numbers_and_p09_still_act_now(self):
        s = self.state["summary"]
        self.assertEqual((s["total"], s["placed"], s["unplaced"]), (20, 19, 1))
        self.assertEqual((s["roads_trusted"], s["roads_total"]), (112, 122))
        self.assertEqual(self.rows["P09"]["status"], "unplaced")
        self.assertTrue(self.state["verification"]["ok"])

    def test_all_dadu_patients_placed_in_dadu(self):
        for i in range(1, 9):
            row = self.rows[f"D0{i}"]
            self.assertIn(row["status"], ("suggested", "approved"), row)
            self.assertIn(row["centre"], ("DAD", "CDADN"), row)
            self.assertTrue(row["local_centre"], row)
            self.assertEqual(row["city"], "DAD")

    def test_d01_blocked_road_reroutes_to_dadu_north(self):
        row = self.rows["D01"]          # Johi: direct road BLOCKED
        self.assertEqual(row["centre"], "CDADN")
        self.assertEqual(row["route"], ["DAD1", "CDADN"])
        roads = {(r["a"], r["b"]): r for r in self.state["roads"]}
        self.assertEqual(roads[("DAD1", "DAD")]["status"], "blocked")
        self.assertFalse(roads[("DAD1", "DAD")]["trusted"])

    def test_dadu_centres_carry_city_for_centres_page(self):
        centres = self.state["centres"]
        self.assertEqual(centres["DAD"]["city"], "DAD")
        self.assertEqual(centres["DAD"]["name"], "Dadu demo centre")
        self.assertEqual(centres["CDADN"]["city"], "DAD")
        self.assertEqual(centres["CDADN"]["name"], "Dadu North demo centre")


class DaduFrontend(unittest.TestCase):
    def test_four_curated_cities_everywhere(self):
        self.assertIn('CURATED_CITIES = ["sahiwal", "pakpattan", "kamalia", "dadu"]',
                      APP_JS)
        self.assertIn("All 4 demo cities", APP_JS)
        self.assertIn("Dadu, Sindh (2)", INDEX)
        self.assertIn("four clearly visible", INDEX)
        self.assertIn('town: "DAD"', APP_JS)          # demo tour step
        self.assertIn("most vulnerable city, inside the app", APP_JS)

    def test_roads_filter_includes_anchor_centre_roads(self):
        # village -> Dadu demo centre must show on the Roads page
        self.assertNotIn("r.a !== town && r.b !== town", APP_JS)


if __name__ == "__main__":
    unittest.main()
