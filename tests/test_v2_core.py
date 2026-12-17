"""V2 core: scenario, hidden flood, reports, reliability, routing, policies."""
import itertools
import math
import random
import unittest
from datetime import datetime, timedelta, timezone

from dialysis.v2 import reliability as rel
from dialysis.v2.config import V2Config
from dialysis.v2.flood import HiddenTruth, simulate_flood
from dialysis.v2.observations import generate_report_stream
from dialysis.v2.plan import build_graph
from dialysis.v2.policies import POLICIES
from dialysis.v2.reportstore import Report, ReportStore
from dialysis.v2.routing import WGraph, search
from dialysis.v2.scenario import generate_scenario

SMALL = V2Config(n_nodes=50, n_patients=12)


def world(seed=1, cfg=SMALL):
    s = generate_scenario(seed, cfg)
    t = simulate_flood(s, seed)
    return s, t, generate_report_stream(s, t, seed)


class ConfigTests(unittest.TestCase):
    def test_bad_values_are_rejected(self):
        for bad in (dict(r0=0), dict(r0=1.2), dict(lam=-1), dict(beta=-1), dict(edge_min=0),
                    dict(n_nodes=5), dict(priors=(("high", 0.0), ("medium", 0.8), ("low", 0.9))),
                    dict(group_probs=(("general", 0.5), ("hbv", 0.1), ("hcv", 0.1)))):
            with self.assertRaises(ValueError, msg=bad):
                V2Config().with_(**bad)


class ScenarioTests(unittest.TestCase):
    def test_same_seed_same_scenario_different_seed_differs(self):
        a, b, c = generate_scenario(3, SMALL), generate_scenario(3, SMALL), generate_scenario(4, SMALL)
        self.assertEqual((a.edges, a.patients, a.machines), (b.edges, b.patients, b.machines))
        self.assertNotEqual(a.edges, c.edges)

    def test_graph_is_connected_and_roads_are_not_shorter_than_straight_lines(self):
        s = generate_scenario(5, SMALL)
        seen, stack = {0}, [0]
        while stack:
            for nxt, _ in s.adj[stack.pop()]:
                if nxt not in seen:
                    seen.add(nxt); stack.append(nxt)
        self.assertEqual(len(seen), 50)
        for e in s.edges:
            self.assertGreaterEqual(e.km, s.distance_km(e.a, e.b) - 1e-9)

    def test_default_size_matches_the_blueprint(self):
        s = generate_scenario(1)
        self.assertEqual((len(s.nodes), len(s.patients), len(s.centres())), (200, 35, 3))
        self.assertEqual(len(s.machines), 3 * 6)
        self.assertTrue(all(p.group in ("general", "hbv", "hcv") for p in s.patients))
        self.assertTrue(all(s.nodes[p.home].kind == "village" for p in s.patients))

    def test_machine_ids_are_unique(self):
        # regression: hbv and hcv machines once shared the id 'M0-h1'
        s = generate_scenario(1, SMALL)
        ids = [m.id for m in s.machines]
        self.assertEqual(len(ids), len(set(ids)))

    def test_scenario_object_holds_no_flood_information(self):
        s = generate_scenario(1, SMALL)
        for obj in (s, *s.edges[:3], *s.nodes[:3]):
            self.assertFalse(any("truth" in a or "window" in a or "blocked" in a for a in vars(obj)))


class FloodTests(unittest.TestCase):
    def test_same_seed_same_truth(self):
        s = generate_scenario(2, SMALL)
        self.assertEqual(simulate_flood(s, 9).windows, simulate_flood(s, 9).windows)
        self.assertNotEqual(simulate_flood(s, 9).windows, simulate_flood(s, 10).windows)

    def test_blocked_windows(self):
        t = HiddenTruth({7: [(10.0, 12.0)]}, onset=8)
        self.assertFalse(t.is_blocked_at(7, 9.99))
        self.assertTrue(t.is_blocked_at(7, 10.0))
        self.assertFalse(t.is_blocked_at(7, 12.0))
        self.assertTrue(t.passable_during(7, 8.0, 10.0))      # finishes just as it closes
        self.assertFalse(t.passable_during(7, 9.5, 10.5))     # overlaps the start
        self.assertFalse(t.passable_during(7, 11.0, 13.0))
        self.assertTrue(t.passable_during(7, 12.0, 13.0))
        self.assertTrue(t.passable_during(99, 0, 100))
        self.assertGreater(t.depth_at(7, 11.0), 30)
        self.assertLessEqual(t.depth_at(7, 5.0), 30)

    def test_roads_near_the_river_block_more_often(self):
        s = generate_scenario(1)
        t = simulate_flood(s, 1)
        near = [e for e in s.edges if e.river_km < 3]
        far = [e for e in s.edges if e.river_km > 15]
        rate = lambda es: sum(e.id in t.windows for e in es) / len(es)
        self.assertGreater(rate(near), rate(far) + 0.3)


class ReportTests(unittest.TestCase):
    def test_store_only_holds_received_reports(self):
        reports = [Report(1, "open", 1.0, 2.0), Report(1, "blocked", 4.0, 7.0), Report(2, "open", 5.0, 5.5)]
        store = ReportStore(reports, now=6.0)
        self.assertEqual(store.latest(1).status, "open")       # the newer one arrives at 7.0
        self.assertEqual(store.latest(2).status, "open")
        self.assertEqual(ReportStore(reports, now=7.0).latest(1).status, "blocked")
        self.assertIsNone(ReportStore(reports, now=1.0).latest(1))

    def test_newest_observation_wins_even_if_it_arrived_first(self):
        store = ReportStore([Report(1, "blocked", 5.0, 5.2), Report(1, "open", 3.0, 5.5)], now=6)
        self.assertEqual(store.latest(1).status, "blocked")

    def test_invalid_reports_rejected(self):
        with self.assertRaises(ValueError):
            Report(1, "flooded", 1.0, 2.0)
        with self.assertRaises(ValueError):
            Report(1, "open", 3.0, 2.0)

    def test_stream_is_reproducible_sorted_delayed_and_incomplete(self):
        s, t, stream = world(7)
        self.assertEqual(stream, generate_report_stream(s, t, 7))
        self.assertEqual(stream, sorted(stream, key=lambda r: (r.received_at, r.edge_id)))
        self.assertTrue(any(r.received_at > r.reported_at for r in stream))
        self.assertLess(len({r.edge_id for r in stream}), len(s.edges))   # not every road is reported
        self.assertTrue({r.status for r in stream} <= {"open", "blocked", "unknown"})

    def test_reports_are_noisy_not_perfect(self):
        s, t, stream = world(8, V2Config(n_nodes=50, n_patients=5, noise_flip=0.3))
        wrong = sum((r.status == "blocked") != t.is_blocked_at(r.edge_id, r.reported_at)
                    for r in stream if r.status != "unknown")
        self.assertGreater(wrong, 0)


class ReliabilityTests(unittest.TestCase):
    cfg = V2Config()

    def test_age_is_measured_at_departure_and_never_negative(self):
        self.assertEqual(rel.age_hours(2.0, 7.0), 5.0)
        self.assertEqual(rel.age_hours(8.0, 7.0), 0.0)         # a "future" report counts as new

    def test_iso_timestamps_respect_time_zones_and_future_dates(self):
        dep = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
        self.assertAlmostEqual(rel.age_hours_from_iso("2026-12-05T15:00:00+05:00", dep), 2.0)  # 10:00 UTC
        self.assertEqual(rel.age_hours_from_iso("2026-12-05T13:00:00Z", dep), 0.0)
        with self.assertRaises(ValueError):
            rel.age_hours_from_iso("2026-12-05T10:00:00", dep)         # no time zone
        with self.assertRaises(ValueError):
            rel.age_hours_from_iso("2026-12-05T10:00:00Z", dep.replace(tzinfo=None))

    def test_reliability_decreases_monotonically_and_stays_in_range(self):
        values = [rel.edge_reliability(a, self.cfg) for a in (0, 0.5, 1, 3, 6, 12, 48, 1000)]
        self.assertEqual(values, sorted(values, reverse=True))
        self.assertTrue(all(0 < v <= 1 for v in values))
        self.assertAlmostEqual(values[0], self.cfg.r0)
        with self.assertRaises(ValueError):
            rel.edge_reliability(-1, self.cfg)

    def test_route_reliability_is_the_product(self):
        self.assertAlmostEqual(rel.route_reliability([0.9, 0.8, 0.5]), 0.36)
        self.assertEqual(rel.route_reliability([]), 1.0)

    def test_edge_cost_is_nonnegative_and_additive(self):
        for minutes, r in itertools.product((0, 5, 60), (1.0, 0.9, 0.2)):
            self.assertGreaterEqual(rel.edge_cost(minutes, r, 20), minutes)
        a, b = rel.edge_cost(10, 0.9, 20), rel.edge_cost(20, 0.8, 20)
        self.assertAlmostEqual(a + b, 30 + 20 * (-math.log(0.9) - math.log(0.8)))
        with self.assertRaises(ValueError):
            rel.edge_cost(-1, 0.5, 1)
        with self.assertRaises(ValueError):
            rel.edge_cost(1, 0.0, 1)

    def test_prior_lookup(self):
        self.assertLess(rel.prior_reliability("high", self.cfg), rel.prior_reliability("low", self.cfg))


class PolicyEdgeCases(unittest.TestCase):
    cfg = V2Config()

    def setUp(self):
        self.s = generate_scenario(1, SMALL)
        self.e = self.s.edges[0]

    def usable(self, name, report, plan_time=6.0, depart=7.0):
        return POLICIES[name].view(self.e, report, plan_time, depart, self.cfg)

    def test_same_handling_of_blocked_unknown_and_missing(self):
        blocked, unknown = Report(0, "blocked", 5.9, 6.0), Report(0, "unknown", 5.9, 6.0)
        for name in "ABD":
            self.assertFalse(self.usable(name, blocked).usable, name)
            self.assertFalse(self.usable(name, unknown).usable, name)
            self.assertFalse(self.usable(name, None).usable, name)
        self.assertFalse(self.usable("C", blocked).usable)

    def test_c_uses_a_prior_for_missing_or_unknown_reports(self):
        for report in (None, Report(0, "unknown", 5.9, 6.0)):
            view = self.usable("C", report)
            self.assertTrue(view.usable)
            self.assertEqual(view.r, self.cfg.prior_map[self.e.hazard])

    def test_old_open_report_is_trusted_by_a_only(self):
        old = Report(0, "open", 0.0, 0.5)                      # 6 h old at planning
        self.assertTrue(self.usable("A", old).usable)
        self.assertFalse(self.usable("B", old).usable)
        self.assertFalse(self.usable("D", old).usable)

    def test_the_timing_difference_between_b_and_d(self):
        report = Report(0, "open", 4.0, 4.5)                   # 2 h old at planning
        self.assertTrue(self.usable("B", report, depart=14.0).usable)    # B ignores departure
        self.assertFalse(self.usable("D", report, depart=14.0).usable)   # 10 h old at departure
        self.assertTrue(self.usable("D", report, depart=6.5).usable)

    def test_c_reliability_decays_with_departure_age_and_can_drop_the_road(self):
        report = Report(0, "open", 5.0, 5.2)
        near = self.usable("C", report, depart=6.0)
        later = self.usable("C", report, depart=20.0)
        self.assertGreater(near.r, later.r)
        very_late = POLICIES["C"].view(self.e, report, 6.0, 5.0 + 200, self.cfg)
        self.assertFalse(very_late.usable)

    def test_graphs_only_contain_roads_the_policy_accepts(self):
        s, t, stream = world(3)
        store = ReportStore(stream, s.config.plan_time)
        for name, policy in POLICIES.items():
            g = build_graph(s, store, policy, 6.0, 7.0)
            for node, nbrs in g.adj.items():
                for nxt, edge_id, cost, minutes, r in nbrs:
                    self.assertGreaterEqual(cost, minutes)
                    self.assertTrue(policy.view(s.edges[edge_id], store.latest(edge_id), 6.0, 7.0, s.config).usable)


def fixture_graph():
    """Greedy takes the short-looking road that is actually a long detour."""
    xy = [(0, 0), (9, 0), (10, 0), (5, 5)]
    adj = {0: [(1, 0, 9.0, 9.0, 1.0), (3, 1, 30.0, 30.0, 1.0)],
           1: [(0, 0, 9.0, 9.0, 1.0), (2, 2, 100.0, 100.0, 1.0)],
           2: [(1, 2, 100.0, 100.0, 1.0), (3, 3, 30.0, 30.0, 1.0)],
           3: [(0, 1, 30.0, 30.0, 1.0), (2, 3, 30.0, 30.0, 1.0)]}
    return WGraph(adj, xy, 60.0)


class RoutingTests(unittest.TestCase):
    def test_greedy_is_not_guaranteed_optimal(self):
        g = fixture_graph()
        self.assertAlmostEqual(search(g, 0, 2, "astar").cost, 60)
        self.assertAlmostEqual(search(g, 0, 2, "ucs").cost, 60)
        self.assertAlmostEqual(search(g, 0, 2, "greedy").cost, 109)

    def test_astar_equals_ucs_on_every_policy_graph(self):
        rng = random.Random(1)
        for seed in (1, 2, 3):
            s, t, stream = world(seed)
            store = ReportStore(stream, s.config.plan_time)
            for name in "ABCD":
                g = build_graph(s, store, POLICIES[name], 6.0, 7.0)
                for _ in range(25):
                    a, b = rng.randrange(50), rng.randrange(50)
                    ra, ru = search(g, a, b, "astar"), search(g, a, b, "ucs")
                    self.assertEqual(ra is None, ru is None)
                    if ra:
                        self.assertAlmostEqual(ra.cost, ru.cost, places=9)

    def test_heuristic_is_admissible_and_consistent(self):
        s, t, stream = world(4)
        g = build_graph(s, ReportStore(stream, 6.0), POLICIES["C"], 6.0, 7.0)
        for node, nbrs in g.adj.items():
            for nxt, _, cost, minutes, _ in nbrs:
                for goal in (0, 10, 25):
                    self.assertLessEqual(g.h(node, goal), cost + g.h(nxt, goal) + 1e-9)   # consistent
        for goal in (0, 10, 25):
            for start in range(0, 50, 7):
                r = search(g, start, goal, "ucs")
                if r:
                    self.assertLessEqual(g.h(start, goal), r.cost + 1e-9)                  # admissible

    def test_route_reports_minutes_reliability_and_edges(self):
        s, t, stream = world(5)
        g = build_graph(s, ReportStore(stream, 6.0), POLICIES["C"], 6.0, 7.0)
        r = next(x for x in (search(g, 0, k, "astar") for k in range(1, 50)) if x and len(x.edges) > 1)
        self.assertEqual(len(r.nodes), len(r.edges) + 1)
        self.assertAlmostEqual(r.minutes, sum(s.edges[e].minutes for e in r.edges))
        self.assertTrue(0 < r.reliability <= 1)
        self.assertGreaterEqual(r.cost, r.minutes)

    def test_edge_cases(self):
        g = fixture_graph()
        self.assertEqual(search(g, 0, 0, "astar").cost, 0)
        g.adj[2] = []; g.adj[1] = [(0, 0, 9.0, 9.0, 1.0)]; g.adj[3] = [(0, 1, 30.0, 30.0, 1.0)]
        self.assertIsNone(search(g, 0, 2, "astar"))
        with self.assertRaises(ValueError):
            search(g, 0, 1, "dfs")


if __name__ == "__main__":
    unittest.main()
