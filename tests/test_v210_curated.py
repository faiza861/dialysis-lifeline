"""v2.10/v2.12: no Sync online UI, four curated cities, Dadu example, labels."""
import math
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
APP_JS = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
INDEX = (ROOT / "static" / "index.html").read_text(encoding="utf-8")


class NoSyncOnlineUITest(unittest.TestCase):
    def test_no_sync_button_or_setup_instruction(self):
        self.assertNotIn('id="sync"', INDEX)
        self.assertNotIn("--sync-url", INDEX)
        self.assertNotIn("--sync-url", APP_JS)
        self.assertNotIn('$("sync")', APP_JS)
        self.assertNotIn("renderSyncHelp", APP_JS)

    def test_why_no_sync_explained(self):
        self.assertIn("No online sync, by design", INDEX)
        self.assertIn("Why no Sync online button?", APP_JS)
        self.assertIn("Feed your city data", INDEX)
        self.assertIn("Feed your city data", APP_JS)


class CuratedCitiesTest(unittest.TestCase):
    def test_four_curated_cities_only(self):
        self.assertIn('CURATED_CITIES = ["sahiwal", "pakpattan", "kamalia", "dadu"]', APP_JS)
        self.assertIn("curatedCities().map", APP_JS)
        self.assertNotIn("townAnchors().map", APP_JS)

    def test_dadu_example_region_loads(self):
        from dialysis.region import load_region
        world, _sessions = load_region(
            str(ROOT / "sample" / "dadu_city_region_EXAMPLE.json"))
        labels = {p.get("label") for p in world.places.values()}
        self.assertIn("Dadu", labels)
        self.assertIn("Johi", labels)
        self.assertEqual(len(world.centres), 2)

    def test_dadu_patients_template_has_example_rows(self):
        from dialysis.region import load_region
        from dialysis.template import patient_template_csv
        world, _sessions = load_region(
            str(ROOT / "sample" / "dadu_city_region_EXAMPLE.json"))
        text = patient_template_csv(world).decode("utf-8-sig")
        self.assertIn("P01,Johi", text)
        self.assertIn("Demo house", text)
        self.assertGreaterEqual(len(text.strip().splitlines()), 9)


def _spread(n, top, bottom):
    if n <= 1:
        return [(top + bottom) / 2]
    return [top + i * (bottom - top) / (n - 1) for i in range(n)]


def city_layout(places, town=None):
    """Replica of static/app.js cityLayout (v2.11 two columns)."""
    centres = [p for p in places if p[1] == "centre"]
    villages = [p for p in places if p[1] == "village" and p[0] != town]
    pos = {}
    for p, y in zip(villages, _spread(len(villages), 88, 376)):
        pos[p[0]] = [235, y]
    for p, y in zip(centres, _spread(len(centres), 110, 330)):
        pos[p[0]] = [525, y]
    return pos


def label_box(name, label, kind, x, y):
    """Replica of the v2.11 label anchoring in renderMap."""
    width = len(label) * 7.2 + 6
    if kind == "centre":
        return (x - width / 2, y + 23, x + width / 2, y + 40)
    return (x - 23 - width, y - 8, x - 23, y + 9)


class LabelLayoutTest(unittest.TestCase):
    def test_kept_cities_labels_inside_and_non_overlapping(self):
        from dialysis.world import demo_world
        world = demo_world()
        for town in ("C1", "V4", "V2", "DAD"):  # Sahiwal, Pakpattan, Kamalia, Dadu
            places = [(name, p["kind"], p.get("label") or name)
                      for name, p in world.places.items()
                      if name == town or p.get("parent") == town]
            pos = city_layout([(n, k) for n, k, _ in places], town)
            boxes = {}
            for name, kind, label in [p for p in places if p[0] in pos]:
                box = label_box(name, label, kind, *pos[name])
                boxes[name] = box
                self.assertGreaterEqual(box[0], 0, f"{town} {label} cut left")
                self.assertLessEqual(box[2], 720, f"{town} {label} cut right")
                self.assertGreaterEqual(box[1], 0, f"{town} {label} cut top")
                self.assertLessEqual(box[3], 440, f"{town} {label} cut bottom")
            names = list(boxes)
            for i, a in enumerate(names):
                for b in names[i + 1:]:
                    ax1, ay1, ax2, ay2 = boxes[a]
                    bx1, by1, bx2, by2 = boxes[b]
                    overlap = ax1 < bx2 and bx1 < ax2 and ay1 < by2 and by1 < ay2
                    self.assertFalse(overlap, f"{town}: labels {a} and {b} overlap")


if __name__ == "__main__":
    unittest.main()
