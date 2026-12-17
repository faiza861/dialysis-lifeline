"""v2.6 offline map: verified coordinates, projection, no online tiles.

Regression context: v2.5 loaded OpenStreetMap tiles, which returned 403
"Access blocked" on the user's laptop (OSM tile policy requires a Referer;
this app sends Referrer-Policy: no-referrer), and its schematic fallback
rendered blank because `.hidden` was toggled on an SVG element. v2.6 draws
one offline vector map from data in the repo; these tests pin that down.
"""
import json
import unittest
from pathlib import Path

from dialysis import geo
from dialysis.region import RegionError, load_region, parse_region
from dialysis.world import demo_world

ROOT = Path(__file__).resolve().parent.parent


def demo_places():
    world = demo_world()
    return [dict(name=n, **p) for n, p in world.places.items()]


def demo_bounds(places):
    pts = places + geo.CONTEXT_PLACES + [
        dict(lat=a, lon=b) for r in geo.RIVERS for a, b in r["points"]]
    return (min(p["lat"] for p in pts), max(p["lat"] for p in pts),
            min(p["lon"] for p in pts), max(p["lon"] for p in pts))


class GeoDataTests(unittest.TestCase):
    def test_demo_places_are_real_sahiwal_towns(self):
        world = demo_world()
        labels = {n: p["label"] for n, p in world.places.items()}
        self.assertEqual(labels["C1"], "Sahiwal")
        self.assertEqual(labels["C2"], "Okara")
        self.assertEqual(labels["V1"], "Chichawatni")
        self.assertEqual(labels["DAD"], "Dadu")   # v2.12 fourth city
        for name, p in world.places.items():
            self.assertIn("geo_source", p)
            if name.startswith("DAD") or name in ("CDADN", "LARK", "HYDB"):
                # Dadu, Sindh component: real Sindh latitude/longitude band
                self.assertTrue(25.0 < p["lat"] < 28.0, p)
                self.assertTrue(67.0 < p["lon"] < 69.0, p)
            else:
                self.assertTrue(30.0 < p["lat"] < 31.2, p)
                self.assertTrue(72.4 < p["lon"] < 73.7, p)

    def test_sahiwal_okara_distance_is_real_world_scale(self):
        # Sahiwal -> Okara is roughly 36 km straight-line.
        d = geo.haversine_km(30.66595, 73.10186, 30.80917, 73.45361)
        self.assertTrue(30 < d < 45, d)

    def test_map_block_is_offline_geo_with_rivers(self):
        block = geo.map_block(demo_places())
        self.assertTrue(block["offline"])
        self.assertTrue(block["geo"])
        self.assertNotIn("tile_url", block)
        # Noor Shah is a real local place since v2.7: no duplicate context dot
        self.assertEqual(block["context_places"], [])
        self.assertTrue(block["hierarchical"])
        self.assertEqual([r["name"] for r in block["rivers"]],
                         ["River Ravi (approx.)", "River Sutlej (approx.)"])
        self.assertIn("no internet", block["note"])

    def test_map_block_without_lat_lon_is_offline_schematic(self):
        places = demo_places()
        places[0] = dict(places[0])
        del places[0]["lat"]
        block = geo.map_block(places)
        self.assertTrue(block["offline"])
        self.assertFalse(block["geo"])
        self.assertEqual(block["rivers"], [])
        self.assertIn("schematic", block["note"])

    def test_sahiwal_sample_region_loads_with_geo_map(self):
        world, _warnings = load_region(ROOT / "sample" / "sahiwal_region.json")
        places = [dict(name=n, **p) for n, p in world.places.items()]
        self.assertTrue(geo.map_block(places)["geo"])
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

    def test_projection_places_towns_inside_frame_in_real_order(self):
        # district level only: local villages are projected on their own
        # town map (tested separately), not squeezed onto the district map
        # Sahiwal-area district towns (Dadu is a separate Sindh component,
        # hundreds of km away; it has its own city diagram, not this frame)
        places = [p for p in demo_places() if p.get("level", "district") != "local"
                  and p["lat"] > 29.0]
        bounds = demo_bounds(places)
        pos = {p["name"]: geo.project(p["lat"], p["lon"], bounds)
               for p in places}
        for name, (x, y, _k) in pos.items():
            self.assertTrue(0 < x < 720, (name, x))
            self.assertTrue(0 < y < 440, (name, y))
        # real relative geography: Okara NE of Sahiwal, Arifwala south,
        # Kamalia NW of Harappa, Pakpattan SE of Yousafwala
        self.assertGreater(pos["C2"][0], pos["C1"][0])
        self.assertLess(pos["C2"][1], pos["C1"][1])
        self.assertGreater(pos["V3"][1], pos["C1"][1])
        self.assertLess(pos["V2"][0], pos["J1"][0])
        self.assertGreater(pos["V4"][0], pos["J2"][0])
        self.assertGreater(pos["V4"][1], pos["J2"][1])
        # no two town markers overlap (node diameter is 32 map units)
        names = sorted(pos)
        for i, a in enumerate(names):
            for b in names[i + 1:]:
                dist = ((pos[a][0] - pos[b][0]) ** 2 +
                        (pos[a][1] - pos[b][1]) ** 2) ** 0.5
                self.assertGreater(dist, 34, (a, b, dist))

    def test_scale_bar_km_per_unit_matches_haversine(self):
        places = demo_places()
        bounds = demo_bounds(places)
        x1, y1, km_per_unit = geo.project(30.66595, 73.10186, bounds)
        x2, y2, _ = geo.project(30.80917, 73.45361, bounds)
        map_km = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5 * km_per_unit
        real_km = geo.haversine_km(30.66595, 73.10186, 30.80917, 73.45361)
        self.assertAlmostEqual(map_km, real_km, delta=real_km * 0.05)

    def test_csp_allows_no_external_images(self):
        server = (ROOT / "dialysis" / "server.py").read_text()
        self.assertIn("img-src 'self' data:;", server)
        self.assertNotIn("tile.openstreetmap.org", server)

    def test_frontend_is_one_offline_map_no_tiles_no_toggle(self):
        js = (ROOT / "static" / "app.js").read_text()
        html = (ROOT / "static" / "index.html").read_text()
        css = (ROOT / "static" / "style.css").read_text()
        for banned in ("tile.openstreetmap", "tile_url", "renderRealMap",
                       "map-mode-real", "map-mode-schematic", "real-map",
                       "Schematic (offline)"):
            self.assertNotIn(banned, js + html + css, banned)
        for needle in ("works offline", "map-hud", "graticule", "river",
                       "LABEL_POS", "pinch"):
            self.assertIn(needle, js + html + css, needle)
        # the single SVG map must not start hidden (v2.5 blank-map bug)
        self.assertIn('<svg id="map"', html)
        self.assertNotIn('id="map" class="map" role="group" '
                         'aria-labelledby="map-desc" viewBox="0 0 720 440" hidden',
                         html)


if __name__ == "__main__":
    unittest.main()
