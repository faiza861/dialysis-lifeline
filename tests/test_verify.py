"""The independent plan checker: it must accept good plans and catch every kind of damage."""
import copy
import tempfile
import unittest

from dialysis.planner import Planner, Conflict
from dialysis.storage import Storage
from dialysis.verify import verify_plan


def good_state():
    planner = Planner(Storage(tempfile.mkdtemp()))
    return planner, planner.plan()


class VerifyTests(unittest.TestCase):
    def setUp(self):
        self.planner, self.state = good_state()

    def tamper(self, change):
        s = copy.deepcopy(self.state)
        change(s)
        return verify_plan(s)

    def rules(self, result):
        return {v["rule"] for v in result["violations"]}

    def test_a_good_plan_passes_and_is_reported_in_the_state(self):
        v = self.state["verification"]
        self.assertTrue(v["ok"]); self.assertEqual(v["violations"], [])
        self.assertEqual(v["checked"], self.state["summary"]["placed"])
        self.assertGreater(v["checked"], 0)

    def first_placed(self, s):
        return next(p for p in s["patients"] if p["status"] in ("approved", "suggested"))

    def test_wrong_machine_group(self):
        def change(s):
            p = self.first_placed(s)
            other = next(c for c in s["centres"].values() for m, g in c["machines"].items() if g != p["group"])
            s["centres"][p["centre"]]["machines"][p["machine"]] = "hbv" if p["group"] != "hbv" else "hcv"
        self.assertIn(2, self.rules(self.tamper(change)))

    def test_missing_machine_or_centre(self):
        self.assertIn(1, self.rules(self.tamper(lambda s: self.first_placed(s).update(machine="NOPE"))))
        self.assertIn(1, self.rules(self.tamper(lambda s: self.first_placed(s).update(centre="NOPE"))))

    def test_double_booking_including_overlap(self):
        def change(s):
            placed = [p for p in s["patients"] if p["status"] in ("approved", "suggested")]
            a, b = placed[0], placed[1]
            b.update(centre=a["centre"], machine=a["machine"], start=a["start"] + 2, group=a["group"])
            s["centres"][a["centre"]]["machines"][a["machine"]] = a["group"]
        self.assertIn(3, self.rules(self.tamper(change)))

    def test_early_and_late_sessions(self):
        self.assertIn(4, self.rules(self.tamper(lambda s: self.first_placed(s).update(due_day=1, early_ok=False, start=8))))
        self.assertIn(4, self.rules(self.tamper(lambda s: self.first_placed(s).update(due_day=0, start=32))))
        ok = self.tamper(lambda s: self.first_placed(s).update(due_day=1, early_ok=True, start=8))
        self.assertNotIn(4, self.rules(ok))

    def test_centre_without_power_or_water(self):
        def change(s):
            s["centres"][self.first_placed(s)["centre"]]["power"] = False
        self.assertIn(5, self.rules(self.tamper(change)))

    def test_broken_routes(self):
        self.assertIn(6, self.rules(self.tamper(lambda s: self.first_placed(s).update(route=["V4", "C2"]))))
        self.assertIn(7, self.rules(self.tamper(lambda s: self.first_placed(s).update(back=["C1"]))))
        self.assertIn(6, self.rules(self.tamper(lambda s: self.first_placed(s).update(route=["V1", "ZZ", "C1"]))))

    def test_untrusted_or_too_deep_roads(self):
        def block_first_route_road(s):
            p = self.first_placed(s)
            a, b = p["route"][0], p["route"][1]
            for r in s["roads"]:
                if {r["a"], r["b"]} == {a, b}:
                    r.update(trusted=False, trust_note="blocked")
        self.assertIn(8, self.rules(self.tamper(block_first_route_road)))

        def deep(s):
            p = self.first_placed(s); p["vehicle"] = "rickshaw"
            a, b = p["back"][0], p["back"][1]
            for r in s["roads"]:
                if {r["a"], r["b"]} == {a, b}:
                    r["water_cm"] = 16
        self.assertIn(8, self.rules(self.tamper(deep)))

    def test_departure_in_the_past_and_missing_reason(self):
        self.assertIn(9, self.rules(self.tamper(lambda s: s.update(plan_hour=7.5))))     # 08:00 slot leaves 06:00
        def no_reason(s):
            p = s["patients"][0]; p.update(status="unplaced", why=[])
        self.assertIn(10, self.rules(self.tamper(no_reason)))

    def test_approve_all_is_refused_when_the_check_fails(self):
        planner = self.planner
        plan_id = planner.plan()["plan_id"]
        import dialysis.planner as module
        original = module.verify_plan
        module.verify_plan = lambda state: dict(ok=False, checked=0, rules=10,
                                                violations=[dict(patient="P01", rule=2, message="x")])
        try:
            with self.assertRaises(Conflict):
                planner.approve_all(plan_id)
        finally:
            module.verify_plan = original
        self.assertEqual(planner.plan()["summary"]["approved"], 0)
        planner.approve_all(planner.plan()["plan_id"])
        self.assertGreater(planner.plan()["summary"]["approved"], 0)

    def test_every_real_plan_in_a_range_of_situations_verifies(self):
        for status in ("blocked", "unknown"):
            for road in self.state["roads"][:6]:
                self.planner.record_report(road["a"], road["b"], status, None)
                self.assertTrue(self.planner.plan()["verification"]["ok"], (road, status))
                self.planner.record_report(road["a"], road["b"], "open", None)
        self.planner.storage.reset()
        for cid in self.state["centres"]:
            self.planner.set_centre_status(cid, False, True, [])
            self.assertTrue(self.planner.plan()["verification"]["ok"])
            self.planner.set_centre_status(cid, True, True, [])


if __name__ == "__main__":
    unittest.main()
