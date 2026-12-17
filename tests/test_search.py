"""Routing: A*, uniform cost and greedy search, closing times, trusted roads."""
import itertools
import unittest

from dialysis import ml
from dialysis.search import RoadGraph, search
from dialysis.world import demo_world
from tests.helpers import build, set_road


def tiny_graph():
    """A graph where greedy best-first is WRONG but A* and UCS are right.

    Straight line S-G is 10 km (10 min at 60 km/h). Going via A looks close
    to G but the A-G road is long and winding (100 min). Via B is 60 min.
    """
    coords = {"S": (0, 0), "A": (9, 0), "G": (10, 0), "B": (5, 5)}
    edges = {"S": [("A", 9, 99), ("B", 30, 99)],
             "A": [("S", 9, 99), ("G", 100, 99)],
             "B": [("S", 30, 99), ("G", 30, 99)],
             "G": [("A", 100, 99), ("B", 30, 99)]}
    return RoadGraph(edges, coords)


class SearchModes(unittest.TestCase):
    def test_astar_and_ucs_find_the_cheapest_route(self):
        g = tiny_graph()
        for mode in ("astar", "ucs"):
            r = search(g, "S", "G", 0, mode)
            self.assertEqual(r.path, ["S", "B", "G"])
            self.assertAlmostEqual(r.minutes, 60)

    def test_greedy_can_return_a_worse_route(self):
        r = search(tiny_graph(), "S", "G", 0, "greedy")
        self.assertEqual(r.path, ["S", "A", "G"])
        self.assertAlmostEqual(r.minutes, 109)

    def test_astar_matches_ucs_on_every_demo_pair_vehicle_and_hour(self):
        ctx = build()
        checks = 0
        for vehicle, graph in ctx["graphs"].items():
            for s, t in itertools.permutations(ctx["world"].places, 2):
                for hour in (6, 19, 29):
                    a = search(graph, s, t, hour, "astar")
                    u = search(graph, s, t, hour, "ucs")
                    self.assertEqual(a.path is None, u.path is None)
                    if a.path:
                        self.assertAlmostEqual(a.minutes, u.minutes, places=6)
                    checks += 1
        self.assertEqual(checks, 3 * 45 * 44 * 3)  # 3 vehicles x all place pairs x 3 hours

    def test_astar_expands_no_more_than_ucs_on_the_demo_pair(self):
        g = build()["graphs"]["car"]
        self.assertLessEqual(search(g, "V1", "C2", 6, "astar").expanded,
                             search(g, "V1", "C2", 6, "ucs").expanded)

    def test_start_equals_goal(self):
        r = search(tiny_graph(), "S", "S", 0)
        self.assertEqual((r.path, r.minutes), (["S"], 0.0))

    def test_unknown_place_and_bad_mode(self):
        self.assertIsNone(search(tiny_graph(), "S", "ZZ", 0).path)
        with self.assertRaises(ValueError):
            search(tiny_graph(), "S", "G", 0, "dfs")


class ClosingTimes(unittest.TestCase):
    def test_road_that_closes_before_the_crossing_is_not_used(self):
        g = tiny_graph()
        g.edges["B"][1] = ("G", 30, 0.5)    # B-G closes at 00:30, we arrive at 00:60
        g.edges["G"][1] = ("B", 30, 0.5)
        r = search(g, "S", "G", 0, "astar")
        self.assertEqual(r.path, ["S", "A", "G"])           # forced onto the long way

    def test_no_route_when_every_road_closes_but_exists_if_closing_is_ignored(self):
        g = tiny_graph()
        for node in g.edges:
            g.edges[node] = [(n, m, 0.1) for n, m, _ in g.edges[node]]
        self.assertIsNone(search(g, "S", "G", 0).path)
        self.assertIsNotNone(search(g, "S", "G", 0, ignore_closing=True).path)


class TrustedRoadsOnly(unittest.TestCase):
    def edges_of(self, ctx, vehicle):
        return {frozenset((a, b)) for a, nbrs in ctx["graphs"][vehicle].edges.items()
                for b, _, _ in nbrs}

    def test_blocked_unknown_and_old_roads_are_not_in_the_graph(self):
        ctx = build()
        for vehicle in ml.SPEED:
            roads = self.edges_of(ctx, vehicle)
            self.assertNotIn(frozenset(("V3", "J1")), roads)   # blocked
            self.assertNotIn(frozenset(("J2", "C1")), roads)   # unknown, 9 h old

    def test_old_report_removes_the_road(self):
        w = demo_world()
        set_road(w, "V1", "J1", hours_old=3.5)
        self.assertNotIn(frozenset(("V1", "J1")), self.edges_of(build(w), "car"))

    def test_deep_water_removes_the_road_only_for_small_vehicles(self):
        w = demo_world()
        set_road(w, "V1", "V3", water_cm=20)
        ctx = build(w)
        self.assertNotIn(frozenset(("V1", "V3")), self.edges_of(ctx, "rickshaw"))
        self.assertIn(frozenset(("V1", "V3")), self.edges_of(ctx, "car"))

    def test_predicted_minutes_never_below_top_speed_time(self):
        ctx = build()
        w = ctx["world"]
        for graph in ctx["graphs"].values():
            for a, nbrs in graph.edges.items():
                for b, minutes, _ in nbrs:
                    self.assertGreaterEqual(minutes + 1e-9, w.straight_km(a, b))


if __name__ == "__main__":
    unittest.main()
