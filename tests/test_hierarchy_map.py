"""v2.7 two-level offline map: district towns -> local villages/centres.

Local places are real planner nodes: a Kamalia patient is placed at the
Kamalia demo centre, a flooded within-city segment can cut a patient off
from their OWN town centre, and a town with no centre (Yousafwala)
refers to a neighbouring centre on the same graph. Region files carry
the hierarchy with optional level/parent fields, backward compatible.
"""
import copy
import json
import unittest
from pathlib import Path

from dialysis import geo
from dialysis.region import RegionError, load_region, parse_region
from dialysis.world import demo_world
from tests.helpers import build, set_road
from dialysis.scheduler import solve_csp

ROOT = Path(__file__).resolve().parent.parent


class DemoHierarchy(unittest.TestCase):
    def test_every_main_town_has_local_villages_and_demo_centre(self):
        w = demo_world()
        self.assertEqual(w.towns(), ["V1", "V2", "V3", "J1", "J2", "C1", "C2", "V4",
                                    "DAD", "LARK", "HYDB"])
        for town in w.towns():
            if town in ("LARK", "HYDB"):
                continue  # Dadu referral towns: arrows only, no locals
            locals_ = [n for n in w.local_places(town) if n != town]
            self.assertGreaterEqual(len(locals_), 3, town)
            for n in locals_:
                self.assertEqual(w.places[n]["level"], "local")
                self.assertEqual(w.places[n]["parent"], town)
                self.assertIn("approximate local layout", w.places[n]["geo_source"])
        centres_by_town = {}
        for cid in w.centres:
            p = w.places[cid]
            centres_by_town.setdefault(p.get("parent") or cid, []).append(cid)
        # a demo centre in each main town; Yousafwala (J2) is referral-only
        self.assertEqual(set(centres_by_town),
                         {"V1", "V2", "V3", "J1", "C1", "C2", "V4", "DAD"})
        self.assertEqual(centres_by_town["V4"], ["CPAK"])   # Pakpattan
        self.assertEqual(centres_by_town["V2"], ["CKAM"])   # Kamalia
        self.assertEqual(sorted(centres_by_town["DAD"]), ["CDADN", "DAD"])  # Dadu

    def test_pakpattan_local_villages_are_sourced_names(self):
        w = demo_world()
        labels = {w.places[n]["label"] for n in w.local_places("V4")}
        for name in ("Bunga Hayat", "Malka Hans", "Chak Bedi",
                     "Peer Ghani", "Kalyana"):
            self.assertIn(name, labels)

    def test_local_patient_placed_at_own_town_centre(self):
        ctx = build()
        plan = solve_csp(ctx["domains"]).plan
        self.assertEqual(plan["P03"]["centre"], "CKAM")   # Kot Pathana -> Kamalia
        self.assertEqual(plan["P06"]["centre"], "CPAK")   # Bunga Hayat -> Pakpattan
        self.assertEqual(plan["P01"]["centre"], "CCHI")   # Kassowal -> Chichawatni

    def test_town_without_centre_refers_to_neighbour(self):
        ctx = build()
        plan = solve_csp(ctx["domains"]).plan
        # P10 lives in Noor Shah (Yousafwala, no centre): referral to Okara
        self.assertEqual(plan["P10"]["centre"], "C2")
        self.assertIn("J2", plan["P10"]["route"])

    def test_within_city_flood_cuts_patient_off_from_own_centre(self):
        # P09, Malka Hans: direct local road blocked, town road too deep
        # for a rickshaw -- honestly unplaced, with the local centre named
        ctx = build()
        self.assertEqual(ctx["domains"]["P09"], [])
        self.assertTrue(any("CPAK (local centre)" in r
                            for r in ctx["reasons"]["P09"]))
        # and if staff report the local road open and shallow, P09 places
        w = demo_world()
        set_road(w, "PAK2", "CPAK", status="open", water_cm=5, hours_old=0.5)
        plan = solve_csp(build(w)["domains"]).plan
        self.assertEqual(plan["P09"]["centre"], "CPAK")

    def test_local_projection_markers_do_not_overlap(self):
        w = demo_world()
        for town in w.towns():
            names = w.local_places(town)
            pts = [w.places[n] for n in names]
            bounds = (min(p["lat"] for p in pts), max(p["lat"] for p in pts),
                      min(p["lon"] for p in pts), max(p["lon"] for p in pts))
            pos = {n: geo.project(w.places[n]["lat"], w.places[n]["lon"], bounds)
                   for n in names}
            for n, (x, y, _k) in pos.items():
                self.assertTrue(0 < x < 720, (town, n, x))
                self.assertTrue(0 < y < 440, (town, n, y))
            for i, a in enumerate(names):
                for b in names[i + 1:]:
                    dist = ((pos[a][0] - pos[b][0]) ** 2 +
                            (pos[a][1] - pos[b][1]) ** 2) ** 0.5
                    self.assertGreater(dist, 30, (town, a, b, dist))


class HierarchicalRegionFile(unittest.TestCase):
    def sample(self):
        return json.loads((ROOT / "sample" / "sahiwal_hierarchical_region.json")
                          .read_text())

    def test_hierarchical_sample_loads(self):
        world, warnings = load_region(
            ROOT / "sample" / "sahiwal_hierarchical_region.json")
        self.assertEqual(warnings, [])
        self.assertEqual(len(world.towns()), 8)
        self.assertIn("CPAK", world.centres)
        places = [dict(name=n, **p) for n, p in world.places.items()]
        self.assertTrue(geo.map_block(places)["hierarchical"])

    def test_old_region_without_hierarchy_still_loads(self):
        world, _ = load_region(ROOT / "sample" / "sahiwal_region.json")
        self.assertTrue(all(p.get("level", "district") == "district"
                            for p in world.places.values()))

    def test_parent_validation_errors_are_clear(self):
        raw = self.sample()
        raw["places"]["PAK1"]["parent"] = "NOWHERE"
        with self.assertRaisesRegex(RegionError, "parent town 'NOWHERE'"):
            parse_region(raw)
        raw = self.sample()
        del raw["places"]["PAK1"]["parent"]
        with self.assertRaisesRegex(RegionError, "no parent town"):
            parse_region(raw)
        raw = self.sample()
        raw["places"]["PAK1"]["parent"] = "PAK2"      # parent is itself local
        with self.assertRaisesRegex(RegionError, "district-level"):
            parse_region(raw)
        raw = self.sample()
        raw["places"]["V4"]["parent"] = "C1"          # a town cannot have a parent
        with self.assertRaisesRegex(RegionError, "cannot have a parent"):
            parse_region(raw)
        raw = self.sample()
        raw["places"]["PAK1"]["level"] = "street"
        with self.assertRaisesRegex(RegionError, "level must be one of"):
            parse_region(raw)


class FrontendHierarchy(unittest.TestCase):
    def test_frontend_has_city_focused_offline_map(self):
        js = (ROOT / "static" / "app.js").read_text()
        html = (ROOT / "static" / "index.html").read_text()
        css = (ROOT / "static" / "style.css").read_text()
        for needle in ("openLocalMap", "view-map", "map-full",
                       "Open full city map", "one city at a time",
                       "city map", "townStats", "act now",
                       "Show route on city map", "patient-pin",
                       "referral", "Bunga Hayat", "Malka Hans"):
            self.assertIn(needle, js + html + css, needle)
        # still zero internet: no tiles and no external hosts anywhere in
        # the frontend (the SVG namespace string is not a network request)
        for banned in ("tile.openstreetmap", "tile_url",
                       "openstreetmap.org", "googleapis", "unpkg", "cdn",
                       "fetch(\"http", "fetch('http"):
            self.assertNotIn(banned, js, banned)


if __name__ == "__main__":
    unittest.main()
