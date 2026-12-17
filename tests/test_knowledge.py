"""Safety rules: infection groups, centre status, road trust, early sessions."""
import unittest

from dialysis.knowledge import (build_facts, centre_problem, compatible_machines,
                                query, road_problem, slot_problem, value)
from dialysis.world import demo_world
from tests.helpers import set_road


class FactsAndQuery(unittest.TestCase):
    def test_triples_and_query_wildcard(self):
        facts = build_facts(demo_world())
        self.assertIn(("C1", "HAS_MACHINE", "C1-M1"), facts)
        self.assertEqual(len(query(facts, "C2", "HAS_MACHINE")), 3)
        self.assertEqual(value(facts, "P01", "NEEDS"), "general")
        self.assertIsNone(value(facts, "NOBODY", "NEEDS"))


class InfectionGroups(unittest.TestCase):
    def test_machine_group_must_match_patient_group(self):
        facts = build_facts(demo_world())
        for pid, group in (("P01", "general"), ("P04", "hcv"), ("P06", "hbv")):
            machines, _ = compatible_machines(facts, pid)
            self.assertTrue(machines)
            for centre, machine in machines:
                self.assertIn((machine, "SERVES", group), facts)

    def test_hbv_patient_never_gets_c1_which_has_no_hbv_machine(self):
        facts = build_facts(demo_world())
        machines, why = compatible_machines(facts, "P06")
        # hbv machines exist at Okara, Pakpattan, Arifwala, Sahiwal North and
        # Dadu North demo centres -- but never at C1, which has no hbv machine
        self.assertEqual({c for c, _ in machines}, {"C2", "CPAK", "CARF", "CSAHN", "CDADN"})
        self.assertIn("C1 has no hbv machine", why)

    def test_centre_without_power_or_water_is_rejected(self):
        w = demo_world()
        for centre in w.centres.values():
            centre["power"] = False
        w.centres["C2"]["power"] = True
        w.centres["C2"]["water"] = False
        facts = build_facts(w)
        self.assertEqual(centre_problem(facts, "C1"), "C1 has no power")
        self.assertEqual(centre_problem(facts, "C2"), "C2 has no water")
        machines, why = compatible_machines(facts, "P01")
        self.assertEqual(machines, [])
        self.assertEqual(len(why), len(w.centres))


class RoadTrust(unittest.TestCase):
    def setUp(self):
        self.w = demo_world()

    def problem(self, vehicle="car", **changes):
        set_road(self.w, "V1", "J1", **changes)
        return road_problem(build_facts(self.w), "J1-V1", vehicle)

    def test_open_recent_shallow_road_is_trusted(self):
        self.assertIsNone(self.problem(status="open", hours_old=1, water_cm=5))

    def test_blocked_road_is_not_trusted(self):
        self.assertEqual(self.problem(status="blocked"), "reported blocked")

    def test_unknown_road_is_not_trusted(self):
        self.assertEqual(self.problem(status="unknown"), "status unknown")

    def test_report_older_than_3_hours_is_not_trusted(self):
        self.assertIn("old", self.problem(hours_old=3.01))

    def test_report_exactly_3_hours_old_is_still_trusted(self):
        self.assertIsNone(self.problem(hours_old=3.0))

    def test_demo_unknown_road_is_untrusted(self):
        # J2-C1 is "unknown" and 9 hours old in the demo data
        facts = build_facts(self.w)
        self.assertIsNotNone(road_problem(facts, "C1-J2", "tractor"))

    def test_water_limit_depends_on_vehicle(self):
        self.assertIsNotNone(self.problem("rickshaw", water_cm=16))
        self.assertIsNone(self.problem("rickshaw", water_cm=15))
        self.assertIsNotNone(self.problem("car", water_cm=31))
        self.assertIsNone(self.problem("tractor", water_cm=60))
        self.assertIsNotNone(self.problem("tractor", water_cm=61))


class EarlySessions(unittest.TestCase):
    def test_early_session_needs_doctor_approval(self):
        facts = build_facts(demo_world())
        # P09 is due tomorrow with NO approval; P05 is due tomorrow WITH approval
        self.assertIsNotNone(slot_problem(facts, "P09", 8))     # today = early
        self.assertIsNone(slot_problem(facts, "P09", 32))       # tomorrow = on time
        self.assertIsNone(slot_problem(facts, "P05", 8))

    def test_session_after_due_day_is_never_allowed(self):
        facts = build_facts(demo_world())
        self.assertIsNotNone(slot_problem(facts, "P01", 32))    # due today


if __name__ == "__main__":
    unittest.main()
