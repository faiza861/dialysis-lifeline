"""v2.5 real-map data: verified Sahiwal coordinates, region lat/lon, CSP."""
import json
import unittest
from pathlib import Path

from dialysis import geo
from dialysis.region import RegionError, load_region, parse_region
from dialysis.world import demo_world

ROOT = Path(__file__).resolve().parent.parent


class GeoDataTests(unittest.TestCase):
    def test_demo_places_are_real_sahiwal_towns(self):
        world = demo_world()
        labels = {n: p["label"] for n, p in world.places.items()}
        self.assertEqual(labels["C1"], "Sahiwal")
        self.assertEqual(labels["C2"], "Okara")
        self.assertEqual(labels["V1"], "Chichawatni")
        for p in world.places.values():
            self.assertTrue(30.0 < p["lat"] < 31.2, p)
            self.assertTrue(72.4 < p["lon"] < 73.7, p)
            self.assertIn("geo_source", p)

    def test_sahiwal_okara_distance_is_real_world_scale(self):
        # Sahiwal -> Okara is roughly 36 km straight-line.
        d = geo.haversine_km(30.66595, 73.10186, 30.80917, 73.45361)
        self.assertTrue(30 < d < 45, d)

    def test_map_block_real_only_when_all_places_have_lat_lon(self):
        world = demo_world()
        places = [dict(name=n, **p) for n, p in world.places.items()]
        block = geo.map_block(places)
        self.assertTrue(block["real"])
        self.assertIn("tile.openstreetmap.org", block["tile_url"])
        self.assertIn("OpenStreetMap", block["attribution"])
        self.assertEqual(block["context_places"][0]["name"], "Noor Shah")
        places[0] = dict(places[0])
        del places[0]["lat"]
        self.assertFalse(geo.map_block(places)["real"])

    def test_sahiwal_sample_region_loads_with_real_map(self):
        world, _warnings = load_region(ROOT / "sample" / "sahiwal_region.json")
        places = [dict(name=n, **p) for n, p in world.places.items()]
        self.assertTrue(geo.map_block(places)["real"])
        self.assertEqual(world.places["C1"]["label"], "Sahiwal")

    def test_region_lat_lon_validation(self):
        raw = json.loads((ROOT / "sample" / "sahiwal_region.json").read_text())
        raw["places"]["V1"]["lat"] = 123.0
        with self.assertRaises(RegionError):
            parse_region(raw)
        raw = json.loads((ROOT / "sample" / "sahiwal_region.json").read_text())
        del raw["places"]["V1"]["lon"]
        with self.assertRaises(RegionError):
            parse_region(raw)

    def test_csp_allows_only_osm_tiles(self):
        server = (ROOT / "dialysis" / "server.py").read_text()
        self.assertIn("img-src 'self' data: https://tile.openstreetmap.org", server)

    def test_frontend_has_real_map_and_offline_fallback(self):
        js = (ROOT / "static" / "app.js").read_text()
        html = (ROOT / "static" / "index.html").read_text()
        for needle in ("renderRealMap", "tile_url", "Schematic (offline)",
                       "could not load (offline?)", "zoomReal"):
            self.assertIn(needle, js + html)


if __name__ == "__main__":
    unittest.main()
