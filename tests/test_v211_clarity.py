"""v2.11 clarity redesign: two-column diagram, city/patient sync,
Tell-the-patient card, curated Centres, plain-sentence Roads,
region-aware template instructions."""
import unittest
from pathlib import Path

from dialysis.region import load_region
from dialysis.template import (centre_instructions, patient_instructions,
                               road_instructions, _rows)
from dialysis.world import demo_world

ROOT = Path(__file__).resolve().parent.parent
APP_JS = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
INDEX = (ROOT / "static" / "index.html").read_text(encoding="utf-8")

# Replica of static/app.js cityLayout (v2.11 two columns)
VILLAGE_X, CENTRE_X, TOP, BOTTOM = 235, 525, 88, 376


def spread(n, top, bottom):
    if n <= 1:
        return [(top + bottom) / 2]
    return [top + i * (bottom - top) / (n - 1) for i in range(n)]


def city_layout(places, town):
    villages = [p for p in places if p["kind"] == "village" and p["name"] != town]
    centres = [p for p in places if p["kind"] == "centre"]
    pos = {}
    for p, y in zip(villages, spread(len(villages), TOP, BOTTOM)):
        pos[p["name"]] = (VILLAGE_X, y)
    for p, y in zip(centres, spread(len(centres), 110, 330)):
        pos[p["name"]] = (CENTRE_X, y)
    return pos


def boxes(places, town, patients):
    """Label + pin boxes exactly as renderMap places them."""
    pos = city_layout(places, town)
    out = []
    for p in places:
        if p["name"] not in pos:
            continue
        x, y = pos[p["name"]]
        text = p.get("label") or p["name"]
        width = len(text) * 7.2 + 6
        if p["kind"] == "centre":      # label centred below node
            out.append((x - width / 2, y + 36 - 13, x + width / 2, y + 36 + 4, text))
        else:                          # label end-anchored left of node
            out.append((x - 23 - width, y + 5 - 13, x - 23, y + 5 + 4, text))
        out.append((x - 15, y - 15, x + 15, y + 15, p["name"] + " node"))
    by_home = {}
    for q in patients:                 # pins above home village
        if q["home"] not in pos:
            continue
        idx = by_home[q["home"]] = by_home.get(q["home"], 0) + 1
        hx, hy = pos[q["home"]]
        x, y = hx + (idx - 1) * 30, hy - 30
        out.append((x - 13, y - 13, x + 13, y + 13, q["id"] + " pin"))
    return out


class TwoColumnDiagram(unittest.TestCase):
    def test_labels_pins_nodes_never_overlap(self):
        world = demo_world()
        for town in ("C1", "V4", "V2"):  # Sahiwal, Pakpattan, Kamalia
            places = [dict(name=n, **world.places[n])
                      for n in world.places
                      if n == town or world.places[n].get("parent") == town]
            patients = [p for p in world.patients
                        if world.places[p["home"]].get("parent") == town
                        or p["home"] == town]
            all_boxes = boxes(places, town, patients)
            for left, top, right, bottom, text in all_boxes:
                self.assertGreaterEqual(left, 0, f"{town} {text} cut left")
                self.assertLessEqual(right, 720, f"{town} {text} cut right")
                self.assertGreaterEqual(top, 0, f"{town} {text} cut top")
                self.assertLessEqual(bottom, 440, f"{town} {text} cut bottom")
            for i, a in enumerate(all_boxes):
                for b in all_boxes[i + 1:]:
                    overlap = a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]
                    self.assertFalse(overlap, f"{town}: '{a[4]}' overlaps '{b[4]}'")

    def test_only_direct_roads_by_default(self):
        self.assertIn("showAllMapRoads", APP_JS)
        self.assertIn("isDirect", APP_JS)
        self.assertIn('id="map-all-roads"', INDEX)
        self.assertIn("ROAD_WORD", APP_JS)
        self.assertIn("referral-line", APP_JS)
        self.assertNotIn("referral-g", APP_JS)


class CityPatientSync(unittest.TestCase):
    def test_dropdown_only_selected_city(self):
        self.assertIn("cityPatients(city)", APP_JS)
        self.assertIn("Only ${townLabel(city)} patients are listed", APP_JS)
        self.assertIn('id="pick-note"', INDEX)

    def test_switching_city_resets_patient_and_select_switches_city(self):
        self.assertIn("selected = here[0].id", APP_JS)
        self.assertIn("mapTown = city", APP_JS)
        # attention/plan selection must not reset the chosen patient
        self.assertNotIn("openLocalMap(townOfPlace(home))", APP_JS)

    def test_tell_the_patient_card(self):
        for needle in ("Tell the patient", "Do NOT use", "do not travel",
                       "Leave home", "Never cross deep water",
                       "community worker"):
            self.assertIn(needle, APP_JS, needle)


class CuratedCentresAndRoads(unittest.TestCase):
    def test_centres_only_three_cities_main_list(self):
        world = demo_world()
        curated = {"C1", "V4", "V2"}
        main = [cid for cid, c in world.centres.items()
                if (world.places[cid].get("parent") or cid) in curated]
        self.assertEqual(sorted(main), ["C1", "CKAM", "CPAK", "CSAHN", "CSAHS"])
        for needle in ("centre-city-filters", "centres-referral",
                       "Referral centres in other towns (advanced)",
                       "Power out", "Water out", "machines working",
                       "centre-edit"):
            self.assertIn(needle, APP_JS + INDEX, needle)

    def test_roads_city_only_plain_sentences_grouped(self):
        world = demo_world()

        def town_of(name):
            place = world.places[name]
            return place.get("parent") or name

        for town in ("C1", "V4", "V2"):
            roads = [r for r in world.roads
                     if town_of(r["a"]) == town and town_of(r["b"]) == town
                     and r["a"] != town and r["b"] != town]
            self.assertLess(len(roads), 20, town)   # not the 103-road list
            self.assertGreater(len(roads), 5, town)
        for needle in ("roadSentence", "do not use", "ROAD_GROUPS",
                       "road-city-filters", 'id="roads-all"',
                       "Gulistan or Malka Hans"):
            self.assertIn(needle, APP_JS + INDEX, needle)
        self.assertNotIn('id="roads-table"', INDEX)


class RegionAwareTemplates(unittest.TestCase):
    def test_dadu_instructions_use_dadu_examples_and_counts(self):
        world, _ = load_region(str(ROOT / "sample" / "dadu_city_region_EXAMPLE.json"))
        road = "\n".join(r[0] for r in road_instructions(world, len(_rows(world)) - 1))
        self.assertIn("Johi  ->  Dadu", road)
        self.assertIn("The 12 rows", road)
        self.assertNotIn("Malka Hans", road)
        patient = "\n".join(r[0] for r in patient_instructions(world))
        self.assertIn("Johi, Mehar, Khairpur Nathan Shah", patient)
        self.assertIn("DAD1", patient)
        self.assertIn("The 8 rows", patient)
        self.assertNotIn("Gulistan", patient)
        centre = "\n".join(r[0] for r in centre_instructions(world))
        self.assertIn("C1, CDADN", centre)
        self.assertIn("The 2 rows", centre)
        self.assertNotIn("CSAHN", centre)

    def test_demo_instructions_counts(self):
        world = demo_world()
        road = "\n".join(r[0] for r in road_instructions(world, len(_rows(world)) - 1))
        self.assertIn("The 19 rows", road)
        patient = "\n".join(r[0] for r in patient_instructions(world))
        self.assertIn("The 12 rows", patient)


if __name__ == "__main__":
    unittest.main()
