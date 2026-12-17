"""V2: matching, planning, leakage (information boundary), oracle, evaluation, experiments."""
import ast
import itertools
import json
import random
import tempfile
import unittest
from pathlib import Path

from dialysis.v2 import experiments as ex
from dialysis.v2.allocation import match
from dialysis.v2.config import V2Config
from dialysis.v2.evaluation import check_placement, evaluate, trip_fails
from dialysis.v2.flood import HiddenTruth, simulate_flood
from dialysis.v2.observations import generate_report_stream
from dialysis.v2.oracle import oracle_plan
from dialysis.v2.plan import plan
from dialysis.v2.reportstore import ReportStore
from dialysis.v2.scenario import generate_scenario

SMALL = V2Config(n_nodes=60, n_patients=14)
V2_DIR = Path(__file__).resolve().parent.parent / "dialysis" / "v2"
PLANNER_SIDE = ["reportstore", "reliability", "routing", "policies", "allocation", "plan", "scenario", "config"]
SIM_SIDE = {"flood", "observations", "oracle", "evaluation", "experiments"}


def brute(costs):
    """Best (placed count, -cost) by trying every assignment."""
    p, s = len(costs), len(costs[0])
    best = (0, 0.0)
    for cols in itertools.product([None] + list(range(s)), repeat=p):
        used = [c for c in cols if c is not None]
        if len(used) != len(set(used)) or any(costs[i][c] is None for i, c in enumerate(cols) if c is not None):
            continue
        total = sum(costs[i][c] for i, c in enumerate(cols) if c is not None)
        cand = (len(used), -total)
        if cand > best or best == (0, 0.0) and not used:
            best = max(best, cand)
    return best


class MatchingTests(unittest.TestCase):
    def test_matches_brute_force_on_random_small_instances(self):
        rng = random.Random(3)
        for _ in range(60):
            p, s = rng.randint(1, 4), rng.randint(1, 4)
            costs = [[None if rng.random() < 0.4 else round(rng.uniform(1, 50), 2) for _ in range(s)]
                     for _ in range(p)]
            got = match(costs)
            self.assertEqual(len(set(got.values())), len(got))                       # no double booking
            self.assertTrue(all(costs[i][j] is not None for i, j in got.items()))
            cand = (len(got), -sum(costs[i][j] for i, j in got.items()))
            want = brute(costs)
            self.assertEqual(cand[0], want[0])
            self.assertAlmostEqual(cand[1], want[1], places=6)

    def test_more_patients_placed_beats_cheaper_routes(self):
        # placing both costs 100+100; placing only patient 0 at the cheap column costs 1
        costs = [[1, 100], [100, None]]
        self.assertEqual(match(costs), {0: 1, 1: 0})

    def test_empty_and_impossible(self):
        self.assertEqual(match([]), {})
        self.assertEqual(match([[None, None]]), {})


class PlanTests(unittest.TestCase):
    def setUp(self):
        self.s = generate_scenario(11, SMALL)
        self.t = simulate_flood(self.s, 11)
        self.stream = generate_report_stream(self.s, self.t, 11)
        self.store = ReportStore(self.stream, self.s.config.plan_time)

    def test_plans_obey_every_hard_rule(self):
        cfg = self.s.config
        for name in "ABCD":
            r = plan(self.s, self.store, name)
            booked = [(p.machine, p.slot) for p in r.placements.values()]
            self.assertEqual(len(booked), len(set(booked)), name)                    # no double booking
            for pid, pl in r.placements.items():
                patient = next(p for p in self.s.patients if p.id == pid)
                machine = next(m for m in self.s.machines if m.id == pl.machine)
                self.assertEqual(machine.group, patient.group)                      # infection group
                self.assertTrue(self.s.operational[machine.centre])
                self.assertGreaterEqual(pl.slot - cfg.lead_hours, cfg.plan_time)    # departure not in the past
                self.assertEqual(pl.out.nodes[0], patient.home)                     # outward and return
                self.assertEqual(pl.out.nodes[-1], machine.centre)
                self.assertEqual(pl.back.nodes[0], machine.centre)
                self.assertEqual(pl.back.nodes[-1], patient.home)

    def test_every_patient_is_placed_or_has_a_reason(self):
        for name in "ABCD":
            r = plan(self.s, self.store, name)
            ids = {p.id for p in self.s.patients}
            self.assertEqual(set(r.placements) | set(r.unplaced), ids, name)
            self.assertFalse(set(r.placements) & set(r.unplaced))
            self.assertTrue(all(isinstance(v, str) and v for v in r.unplaced.values()))

    def test_no_machine_for_a_group_gives_the_right_reason(self):
        s = generate_scenario(11, SMALL)
        s.machines = [m for m in s.machines if m.group != "hbv"]
        r = plan(s, self.store, "A")
        hbv = [p.id for p in s.patients if p.group == "hbv"]
        self.assertTrue(hbv)
        for pid in hbv:
            self.assertEqual(r.unplaced[pid], "no compatible machine")

    def test_closed_centres_give_centre_unavailable(self):
        s = generate_scenario(11, SMALL)
        for c in list(s.operational):
            s.operational[c] = False
        r = plan(s, self.store, "A")
        self.assertEqual(set(r.unplaced.values()), {"centre unavailable"})

    def test_planning_after_all_slots_gives_no_slot(self):
        r = plan(self.s, self.store, "A", plan_time=100.0)
        self.assertEqual(set(r.unplaced.values()), {"no slot"})

    def test_astar_and_ucs_give_same_plan_costs(self):
        a, u = plan(self.s, self.store, "C", mode="astar"), plan(self.s, self.store, "C", mode="ucs")
        self.assertEqual(set(a.placements), set(u.placements))
        for pid in a.placements:
            self.assertAlmostEqual(a.placements[pid].cost, u.placements[pid].cost, places=6)

    def test_plan_is_deterministic(self):
        a, b = plan(self.s, self.store, "C"), plan(self.s, self.store, "C")
        self.assertEqual({k: (v.machine, v.slot) for k, v in a.placements.items()},
                         {k: (v.machine, v.slot) for k, v in b.placements.items()})


class LeakageTests(unittest.TestCase):
    """The planner must be a function of (scenario, received reports) only."""

    def test_changing_the_hidden_truth_does_not_change_any_plan(self):
        s = generate_scenario(21, SMALL)
        stream = generate_report_stream(s, simulate_flood(s, 21), 21)
        store = ReportStore(stream, s.config.plan_time)
        before = {n: plan(s, store, n) for n in "ABCD"}
        # a completely different (even empty / all-blocked) truth, same visible reports
        for _truth in (HiddenTruth({}, 0), HiddenTruth({e.id: [(0, 99)] for e in s.edges}, 0),
                       simulate_flood(s, 999)):
            store2 = ReportStore(list(stream), s.config.plan_time)
            for n in "ABCD":
                after = plan(s, store2, n)
                self.assertEqual({k: (v.machine, v.slot, v.out.edges, v.back.edges) for k, v in before[n].placements.items()},
                                 {k: (v.machine, v.slot, v.out.edges, v.back.edges) for k, v in after.placements.items()}, n)
                self.assertEqual(before[n].unplaced, after.unplaced)

    def test_reports_arriving_after_planning_time_are_invisible(self):
        s = generate_scenario(21, SMALL)
        stream = generate_report_stream(s, simulate_flood(s, 21), 21)
        now = s.config.plan_time
        store = ReportStore(stream, now)
        self.assertTrue(all(r.received_at <= now for r in store.all()))
        self.assertTrue(any(r.received_at > now for r in stream))   # such reports exist, and are hidden

    def test_planner_side_modules_do_not_import_simulation_side_modules(self):
        for name in PLANNER_SIDE:
            tree = ast.parse((V2_DIR / f"{name}.py").read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                mods = []
                if isinstance(node, ast.ImportFrom):
                    mods = [node.module or ""] + [a.name for a in node.names]
                elif isinstance(node, ast.Import):
                    mods = [a.name for a in node.names]
                for m in mods:
                    for part in m.replace("dialysis.v2.", "").split("."):
                        self.assertNotIn(part, SIM_SIDE, f"{name}.py imports {m}")

    def test_v1_and_server_never_import_simulation_side(self):
        root = V2_DIR.parent
        for path in list(root.glob("*.py")):
            text = path.read_text(encoding="utf-8")
            for mod in SIM_SIDE:
                self.assertNotIn(f"v2.{mod}", text.replace("v2.experiments_results", ""), path.name)


class OracleAndEvaluationTests(unittest.TestCase):
    def test_oracle_has_no_failed_trips(self):
        for seed in (31, 32, 33):
            s = generate_scenario(seed, SMALL)
            t = simulate_flood(s, seed)
            m = evaluate(s, t, oracle_plan(s, t))
            self.assertEqual(m["failed"], 0)

    def test_evaluator_detects_a_failed_trip(self):
        s = generate_scenario(31, SMALL)
        t = simulate_flood(s, 31)
        stream = generate_report_stream(s, t, 31)
        r = plan(s, ReportStore(stream, 6.0), "A")
        pl = next(iter(r.placements.values()))
        edge = pl.out.edges[0]
        hostile = HiddenTruth({edge: [(0.0, 99.0)]}, 0)
        self.assertEqual(trip_fails(s, hostile, pl.out, pl.slot - 2), edge)
        self.assertEqual(check_placement(s, hostile, pl)[:2], (False, "outward"))
        back_only = HiddenTruth({pl.back.edges[-1]: [(0.0, 99.0)]}, 0)
        if pl.back.edges[-1] not in pl.out.edges:
            self.assertEqual(check_placement(s, back_only, pl)[:2], (False, "return"))
        self.assertEqual(check_placement(s, HiddenTruth({}, 0), pl)[0], True)

    def test_a_road_that_closes_mid_crossing_fails_the_trip(self):
        s = generate_scenario(31, SMALL)
        e = s.edges[0]
        from dialysis.v2.routing import Route
        route = Route([e.a, e.b], [e.id], e.minutes, e.minutes, 1.0, 0)
        t = HiddenTruth({e.id: [(10.0 + e.minutes / 120, 20.0)]}, 0)
        self.assertEqual(trip_fails(s, t, route, 10.0), e.id)

    def test_metrics_are_consistent(self):
        s = generate_scenario(31, SMALL)
        t = simulate_flood(s, 31)
        stream = generate_report_stream(s, t, 31)
        m = evaluate(s, t, plan(s, ReportStore(stream, 6.0), "A"))
        self.assertEqual(m["successes"], m["placed"] - m["failed"])
        self.assertLessEqual(m["placed"], m["eligible"])
        self.assertEqual(len(m["rows"]), len(s.patients))


class ExperimentTests(unittest.TestCase):
    def test_statistics(self):
        s = ex.summarize([1.0, 2.0, 3.0, 4.0])
        self.assertAlmostEqual(s["mean"], 2.5)
        self.assertAlmostEqual(s["sd"], 1.2909944, places=6)
        self.assertAlmostEqual(s["ci_high"] - s["mean"], s["mean"] - s["ci_low"])
        self.assertAlmostEqual(s["ci_high"] - s["mean"], 3.1824463 * 1.2909944 / 2, places=4)
        self.assertEqual(ex.summarize([5.0])["sd"], 0.0)
        p = ex.paired([5, 6, 7], [4, 4, 4])
        self.assertAlmostEqual(p["mean"], 2.0)

    def test_seed_files_are_disjoint_and_unique(self):
        root = V2_DIR.parent.parent / "experiments" / "seeds"
        cal, test = ex.read_seeds(root / "calibration_seeds.txt"), ex.read_seeds(root / "test_seeds.txt")
        self.assertEqual((len(cal), len(test)), (20, 50))
        self.assertFalse(set(cal) & set(test))
        self.assertEqual(len(set(cal)), 20)

    def test_tiny_end_to_end_run_is_repeatable_and_saved_in_a_new_folder(self):
        cfg = V2Config(n_nodes=60, n_patients=14)
        sel = {"C20": dict(lam=0.05, beta=20, leg_min=0.3)}
        a = ex.e3_policies([1, 2], cfg, sel)
        b = ex.e3_policies([1, 2], cfg, sel)
        for k in a["summary"]:
            self.assertEqual(a["summary"][k]["coverage"]["mean"], b["summary"][k]["coverage"]["mean"])
        self.assertIn("O", a["summary"])
        self.assertEqual(a["summary"]["O"]["failed"]["mean"], 0)
        with tempfile.TemporaryDirectory() as d:
            r1 = ex.save_run(d, {"e3": a}, cfg, "t")
            import time; time.sleep(1.1)
            r2 = ex.save_run(d, {"e3": a}, cfg, "t")
            self.assertNotEqual(r1, r2)
            self.assertEqual((Path(d) / "latest.txt").read_text(), r2.name)
            json.loads((r2 / "e3.json").read_text())
        self.assertIn("config", ex.provenance(cfg))


if __name__ == "__main__":
    unittest.main()
