"""v2.10: no Sync online UI, three curated cities, Dadu example, labels."""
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
    def test_three_curated_cities_only(self):
        self.assertIn('CURATED_CITIES = ["sahiwal", "pakpattan", "kamalia"]', APP_JS)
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


def city_layout(places):
    """Replica of static/app.js cityLayout (v2.10 radii)."""
    W = 720
    centres = [p for p in places if p[1] == "centre"]
    villages = [p for p in places if p[1] == "village"]
    others = [p for p in places if p[1] not in ("centre", "village")]
    pos = {}
    slots = ([[W / 2, 205]] if len(centres) <= 1 else
             [[245, 205], [475, 205]] if len(centres) == 2 else
             [[185, 225], [360, 170], [535, 225]] if len(centres) == 3 else
             [[120 + i * 480 / max(len(centres) - 1, 1), 205]
              for i in range(len(centres))])
    for p, slot in zip(centres, slots):
        pos[p[0]] = slot
    for i, p in enumerate(villages):
        angle = -math.pi / 2 + i * 2 * math.pi / max(len(villages), 1)
        pos[p[0]] = [W / 2 + math.cos(angle) * 245, 215 + math.sin(angle) * 142]
    for i, p in enumerate(others):
        pos[p[0]] = [W / 2, 298 if centres else 215 + i * 40]
    return pos


def label_box(name, label, kind, x, y):
    """Replica of the v2.10 label anchoring in renderMap."""
    vx, vy = x - 360, y - 215
    anchor = ("middle" if kind == "centre" else
              "start" if vx < -150 else "end" if vx > 150 else
              "end" if vx < -60 else "start" if vx > 60 else "middle")
    dx = -20 if anchor == "end" else 20 if anchor == "start" else 0
    dy = (36 if kind == "centre" else -26 if abs(vx) > 150 else
          -24 if vy < -40 else 34 if vy > 40 else 4)
    width = max(len(label) * 7.2, 30)
    lx, ly = x + dx, y + dy
    left = lx if anchor == "start" else lx - width if anchor == "end" else lx - width / 2
    return (left, ly - 13, left + width, ly + 4)


class LabelLayoutTest(unittest.TestCase):
    def test_kept_cities_labels_inside_and_non_overlapping(self):
        from dialysis.world import demo_world
        world = demo_world()
        for town in ("C1", "V4", "V2"):  # Sahiwal, Pakpattan, Kamalia
            places = [(name, p["kind"], p.get("label") or name)
                      for name, p in world.places.items()
                      if name == town or p.get("parent") == town]
            pos = city_layout([(n, k) for n, k, _ in places])
            boxes = {}
            for name, kind, label in places:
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
