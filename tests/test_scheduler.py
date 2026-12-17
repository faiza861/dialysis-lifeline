"""Scheduling: domains, safety of every plan, backtracking vs brute force, GA."""
import itertools
import random
import unittest

from dialysis import config
from dialysis.knowledge import build_facts, road_problem
from dialysis.scheduler import (build_domains, decode, first_come, schedule, score,
                                slot_key, solve_csp, solve_ga)
from dialysis.world import demo_world, make_patient, road_key
from tests.helpers import build, patient, set_road


def check_plan_is_safe(testcase, ctx, plan):
    """Assert every safety rule for every placed patient."""
    world, facts, used = ctx["world"], ctx["facts"], set()
    for pid, o in plan.items():
        p = patient(world, pid)
        # infection group matches the machine
        machine_group = world.centres[o["centre"]]["machines"][o["machine"]]
        testcase.assertEqual(machine_group, p["group"])
        # centre has power and water
        testcase.assertTrue(world.centres[o["centre"]]["power"])
        testcase.assertTrue(world.centres[o["centre"]]["water"])
        # no double booking
        testcase.assertNotIn(slot_key(o), used)
        used.add(slot_key(o))
        # early session only with doctor approval, never after the due day
        day = o["start"] // 24
        testcase.assertLessEqual(day, p["due_day"])
        if day < p["due_day"]:
            testcase.assertTrue(p["early_ok"])
        # a route to the centre AND back exists, both over trusted roads only
        testcase.assertEqual((o["route"][0], o["route"][-1]), (p["home"], o["centre"]))
        testcase.assertEqual((o["back"][0], o["back"][-1]), (o["centre"], p["home"]))
        for path in (o["route"], o["back"]):
            for a, b in zip(path, path[1:]):
                testcase.assertIsNone(
                    road_problem(facts, road_key(a, b), p["vehicle"]), f"{pid} {a}-{b}")
        # outward trip fits inside the pick-up window
        testcase.assertLessEqual(o["out_minutes"], config.PICKUP_LEAD_HOURS * 60)


class DemoPlan(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = build()
        cls.result = solve_csp(cls.ctx["domains"])

    def test_eleven_demo_patients_are_placed_and_proven_optimal(self):
        # P09 cannot be placed safely in the v2.9 demo (Malka Hans cut off, see world.py)
        self.assertEqual(len(self.result.plan), 11)
        self.assertNotIn("P09", self.result.plan)
        self.assertTrue(self.result.optimal)

    def test_every_placed_patient_satisfies_every_safety_rule(self):
        check_plan_is_safe(self, self.ctx, self.result.plan)

    def test_every_option_in_every_domain_is_safe(self):
        for pid, options in self.ctx["domains"].items():
            for o in options:
                check_plan_is_safe(self, self.ctx, {pid: o})

    def test_total_minutes_for_the_demo_plan(self):
        # total travel for the 11 placed demo patients in the v2.9
        # city-focused scenario (score cost adds a referral penalty for
        # P10, so sum the actual minutes here)
        self.assertEqual(round(sum(o["minutes"] for o in self.result.plan.values())), 427)

    def test_return_trip_is_a_separate_search(self):
        o = self.result.plan["P01"]
        self.assertAlmostEqual(o["minutes"], o["out_minutes"] + o["back_minutes"])


class Rules(unittest.TestCase):
    def test_early_session_only_with_approval(self):
        w = demo_world()
        ctx = build(w)
        starts_p09 = {o["start"] for o in ctx["domains"]["P09"]}   # not approved
        starts_p05 = {o["start"] for o in ctx["domains"]["P05"]}   # approved
        self.assertTrue(starts_p09 <= {32, 37})
        self.assertTrue(starts_p05 & {8, 13})

    def test_hbv_patient_only_at_hbv_machines(self):
        ctx = build()
        # hbv machines only: Pakpattan (local), Sahiwal North and Okara;
        # never a general/hcv machine
        self.assertEqual({o["machine"] for o in ctx["domains"]["P06"]},
                         {"CPAK-M2", "C2-M2", "CSAHN-M2"})

    def test_no_double_booking_when_patients_compete_for_one_machine(self):
        w = demo_world()
        # six general patients, one working centre: C1 has a single general machine
        for cid, centre in w.centres.items():
            if cid != "C1":
                centre["power"] = False
        w.patients = [make_patient(f"P{i:02}", "SAH1", "general", 0, False, "car", "yes")
                      for i in range(1, 7)]
        ctx = build(w)
        plan = solve_csp(ctx["domains"]).plan
        # 1 machine x 2 slots today (08:00, 13:00) -> only 2 can be placed
        self.assertEqual(len(plan), 2)
        check_plan_is_safe(self, ctx, plan)

    def test_unplaced_patients_get_reasons(self):
        w = demo_world()
        # Kamalia centre cut off AND inter-town roads blocked: Kamalia
        # patients P02/P03 have no safe centre anywhere
        for a, b in (("CKAM", "V2"), ("KAM1", "CKAM"), ("KAM2", "CKAM"), ("KAM3", "CKAM"), ("KAM4", "CKAM"),
                     ("V2", "J1"), ("V2", "C1")):
            set_road(w, a, b, status="blocked")
        ctx = build(w)
        plan = solve_csp(ctx["domains"]).plan
        for pid in ("P02", "P03"):                         # both live in Kamalia
            self.assertNotIn(pid, plan)
            self.assertTrue(ctx["reasons"][pid])
        self.assertTrue(any("no trusted open road" in r for r in ctx["reasons"]["P03"]))
        self.assertTrue(any("CKAM (local centre)" in r for r in ctx["reasons"]["P03"]))
        self.assertEqual(len(plan), 9)                     # Kamalia cut off (2) + P09 unplaced

    def test_stale_report_makes_patients_unplaceable(self):
        w = demo_world()
        for a, b in (("SAH1", "C1"), ("SAH1", "SAH2"), ("SAH1", "CSAHN"),
                     ("SAH1", "CSAHS")):
            set_road(w, a, b, hours_old=3.5)               # all roads out of SAH1 are old
        ctx = build(w)
        self.assertEqual(ctx["domains"]["P08"], [])
        self.assertTrue(any("old" in r or "no trusted" in r for r in ctx["reasons"]["P08"]))

    def test_no_return_route_means_no_option(self):
        # all roads out of SAH1 close at 10:00, before any session could
        # finish and the patient travel home: no option may be offered.
        w = demo_world()
        for a, b in (("SAH1", "C1"), ("SAH1", "SAH2"), ("SAH1", "CSAHN"),
                     ("SAH1", "CSAHS")):
            set_road(w, a, b, closes_at=10.0)              # closes before any return
        ctx = build(w)
        for o in ctx["domains"]["P08"]:
            self.fail(f"P08 should have no option, got {o['centre']} {o['start']}")
        self.assertTrue(any("closes before" in r or "no trusted" in r
                            for r in ctx["reasons"]["P08"]))

    def test_centre_without_power_is_never_used(self):
        w = demo_world()
        w.centres["C1"]["power"] = False
        ctx = build(w)
        plan = solve_csp(ctx["domains"]).plan
        self.assertTrue(plan)
        self.assertNotIn("C1", {o["centre"] for o in plan.values()})


def random_domains(rng, n_patients, n_keys, max_options):
    """Synthetic domains with lots of clashes, to stress the search."""
    keys = [(f"M{i}", 8) for i in range(n_keys)]
    domains = {}
    for i in range(n_patients):
        opts = []
        for _ in range(rng.randint(0, max_options)):
            machine, start = rng.choice(keys)
            opts.append(dict(machine=machine, start=start,
                             minutes=round(rng.uniform(10, 100), 1)))
        domains[f"P{i}"] = sorted(opts, key=lambda o: o["minutes"])
    return domains


def brute_force(domains):
    """Try every combination (slow, but obviously correct)."""
    ids, best = list(domains), (0, 0.0)
    for combo in itertools.product(*[[None] + domains[i] for i in ids]):
        plan = {i: o for i, o in zip(ids, combo) if o}
        keys = [slot_key(o) for o in plan.values()]
        if len(keys) == len(set(keys)):
            best = max(best, score(plan))
    return best


class BacktrackingVersusBruteForce(unittest.TestCase):
    def test_matches_brute_force_on_demo_subsets(self):
        domains = build()["domains"]
        rng = random.Random(3)
        for _ in range(25):
            sub = {i: domains[i][:5] for i in rng.sample(list(domains), 4)}
            a, b = score(solve_csp(sub).plan), brute_force(sub)
            self.assertEqual(a[0], b[0])
            self.assertAlmostEqual(a[1], b[1])

    def test_matches_brute_force_on_random_clashing_domains(self):
        rng = random.Random(11)
        for _ in range(150):
            d = random_domains(rng, rng.randint(1, 6), rng.randint(1, 3), 3)
            a, b = score(solve_csp(d).plan), brute_force(d)
            self.assertEqual(a[0], b[0], d)
            self.assertAlmostEqual(a[1], b[1])

    def test_node_limit_stops_the_search_and_says_so(self):
        rng = random.Random(5)
        d = random_domains(rng, 14, 3, 3)
        result = solve_csp(d, node_limit=50)
        self.assertFalse(result.optimal)
        self.assertLessEqual(result.nodes, 51)
        keys = [slot_key(o) for o in result.plan.values()]
        self.assertEqual(len(keys), len(set(keys)))        # still no double booking

    def test_schedule_falls_back_to_ga_when_limit_is_hit(self):
        rng = random.Random(5)
        d = random_domains(rng, 14, 3, 3)
        import dialysis.scheduler as s
        original = s.solve_csp
        s.solve_csp = lambda dom: original(dom, node_limit=20)
        try:
            plan, method = schedule(d)
        finally:
            s.solve_csp = original
        self.assertIn("limit", method)
        keys = [slot_key(o) for o in plan.values()]
        self.assertEqual(len(keys), len(set(keys)))

    def test_empty_input(self):
        self.assertEqual(solve_csp({}).plan, {})
        self.assertEqual(solve_csp({"P1": []}).plan, {})


class GeneticAlgorithm(unittest.TestCase):
    def test_ga_plan_is_safe_and_not_better_than_exact(self):
        ctx = build()
        plan = solve_ga(ctx["domains"])
        check_plan_is_safe(self, ctx, plan)
        self.assertLessEqual(score(plan), score(solve_csp(ctx["domains"]).plan))

    def test_ga_is_repeatable_with_the_same_seed(self):
        d = build()["domains"]
        self.assertEqual(score(solve_ga(d, seed=1)), score(solve_ga(d, seed=1)))

    def test_ga_handles_zero_one_and_unplaceable_patients(self):
        self.assertEqual(solve_ga({}), {})
        self.assertEqual(solve_ga({"P": []}), {})
        one = {"P": [dict(machine="m", start=8, minutes=5.0)]}
        self.assertEqual(list(solve_ga(one)), ["P"])        # was a crash in the starter

    def test_decode_skips_clashes(self):
        o = dict(machine="m", start=8, minutes=5.0)
        d = {"A": [o], "B": [o]}
        self.assertEqual(len(decode([0, 0], ["A", "B"], d)), 1)

    def test_ga_never_beats_exact_on_random_domains_and_stays_valid(self):
        rng = random.Random(8)
        for _ in range(15):
            d = random_domains(rng, 7, 3, 3)
            ga, exact = solve_ga(d, 30, 40), solve_csp(d).plan
            self.assertLessEqual(score(ga)[0], score(exact)[0])
            keys = [slot_key(o) for o in ga.values()]
            self.assertEqual(len(keys), len(set(keys)))

    def test_first_come_is_valid(self):
        plan = first_come(random_domains(random.Random(2), 8, 3, 3))
        keys = [slot_key(o) for o in plan.values()]
        self.assertEqual(len(keys), len(set(keys)))


if __name__ == "__main__":
    unittest.main()
