"""The planner: approvals, persistence, edits, road reports, reset and comparison."""
import csv
import io
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dialysis.planner import Conflict, NotFound, Planner
from dialysis.scheduler import slot_key
from dialysis.storage import Storage
from dialysis.validation import ValidationError
from tests.test_scheduler import check_plan_is_safe


def new_patient(**changes):
    p = dict(id="P13", home="V4", group="general", due_day=0, early_ok=False,
             vehicle="car", phone="yes")
    p.update(changes)
    return p


class PlannerCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name) / "data"
        self.clock = datetime(2026, 12, 5, 7, 0, tzinfo=timezone.utc)
        self.planner = self.make()

    def make(self):
        return Planner(Storage(self.dir), now_fn=lambda: self.clock)

    def tearDown(self):
        self.tmp.cleanup()

    def row(self, pid, state=None):
        return next(r for r in (state or self.planner.plan())["patients"] if r["id"] == pid)


class Dashboard(PlannerCase):
    def test_demo_summary_matches_the_guide(self):
        s = self.planner.plan()["summary"]
        # v2.12 demo story: 19 of 20 placed, P09 unplaced (Malka Hans cut off)
        self.assertEqual((s["total"], s["placed"], s["unplaced"], s["approved"]), (20, 19, 1, 0))
        self.assertEqual(self.row("P09")["status"], "unplaced")
        self.assertTrue(self.row("P09")["why"])

    def test_nothing_is_approved_until_staff_approve(self):
        rows = self.planner.plan()["patients"]
        self.assertEqual(sum(r["status"] == "suggested" for r in rows), 19)
        self.assertFalse(any(r["status"] == "approved" for r in rows))

    def test_every_placed_row_has_outward_and_return_routes(self):
        for r in self.planner.plan()["patients"]:
            if r["status"] not in ("approved", "suggested"):
                continue
            self.assertEqual((r["route"][0], r["route"][-1]), (r["home"], r["centre"]))
            self.assertEqual((r["back"][0], r["back"][-1]), (r["centre"], r["home"]))
            self.assertAlmostEqual(r["minutes"], r["out_minutes"] + r["back_minutes"], places=0)

    def test_road_info_explains_trust(self):
        roads = {(r["a"], r["b"]): r for r in self.planner.plan()["roads"]}
        self.assertEqual(roads[("J2", "C1")]["trust_note"], "status unknown")
        self.assertFalse(roads[("V3", "J1")]["trusted"])
        self.assertTrue(roads[("V1", "J1")]["trusted"])

    def test_blocking_kamalia_centre_and_intertown_roads(self):
        for a, b in (("CKAM", "V2"), ("KAM1", "CKAM"), ("KAM2", "CKAM"), ("KAM3", "CKAM"), ("KAM4", "CKAM"),
                     ("V2", "J1"), ("V2", "C1")):
            self.planner.record_report(a, b, "blocked")
        state = self.planner.plan()
        self.assertEqual(state["summary"]["placed"], 17)  # P02/P03 cut off, P09 already unplaced
        for pid in ("P02", "P03"):
            self.assertEqual(self.row(pid, state)["status"], "unplaced")
            self.assertTrue(self.row(pid, state)["why"])


class Approvals(PlannerCase):
    def approve(self, pid):
        r = self.row(pid)
        self.planner.approve(pid, r["centre"], r["machine"], r["start"])

    def test_approve_one_then_unapprove(self):
        self.approve("P01")
        self.assertEqual(self.row("P01")["status"], "approved")
        self.assertEqual(self.planner.plan()["summary"]["approved"], 1)
        self.planner.unapprove("P01")
        self.assertEqual(self.row("P01")["status"], "suggested")

    def test_approval_survives_a_restart(self):
        self.approve("P01")
        self.assertEqual(self.row("P01", self.make().plan())["status"], "approved")

    def test_approved_slot_is_reserved_even_when_others_change(self):
        self.approve("P01")
        keep = (self.row("P01")["machine"], self.row("P01")["start"])
        self.planner.add_patient(new_patient(id="P14", home="V1"))
        plan = self.planner.plan()
        self.assertEqual((self.row("P01", plan)["machine"], self.row("P01", plan)["start"]), keep)
        others = [(r["machine"], r["start"]) for r in plan["patients"]
                  if r["id"] != "P01" and r["status"] in ("approved", "suggested")]
        self.assertNotIn(keep, others)

    def test_no_double_booking_across_approved_and_suggested(self):
        self.approve("P03")
        placed = [(r["machine"], r["start"]) for r in self.planner.plan()["patients"]
                  if r["status"] in ("approved", "suggested")]
        self.assertEqual(len(placed), len(set(placed)))

    def test_approve_all_needs_the_plan_the_staff_saw(self):
        plan_id = self.planner.plan()["plan_id"]
        self.planner.add_patient(new_patient())              # the plan changes underneath
        with self.assertRaises(Conflict):
            self.planner.approve_all(plan_id)
        self.assertEqual(self.planner.approve_all(self.planner.plan()["plan_id"]), 20)  # 19 demo + the new patient; P09 stays unplaced
        self.assertEqual(self.planner.plan()["summary"]["approved"], 20)

    def test_approving_something_that_is_not_the_current_suggestion_is_refused(self):
        r = self.row("P01")
        with self.assertRaises(Conflict):
            self.planner.approve("P01", r["centre"], r["machine"], r["start"] + 1)
        with self.assertRaises(NotFound):
            self.planner.approve("P99", "C1", "C1-M1", 8)

    def test_approval_is_withdrawn_when_the_route_stops_being_safe(self):
        self.approve("P03")                                   # Kamalia patient at CKAM
        for a, b in (("KAM2", "CKAM"), ("KAM2", "V2"), ("KAM1", "KAM2"),
                     ("KAM2", "KAM3")):
            self.planner.record_report(a, b, "blocked")
        row = self.row("P03")
        self.assertEqual(row["status"], "approval_invalid")
        self.assertIn("Earlier approval withdrawn", row["why"][0])
        self.assertEqual(self.planner.plan()["summary"]["unplaced"], 2)  # P03 invalid + P09 demo-unplaced

    def test_editing_a_patient_cancels_their_approval(self):
        self.approve("P01")
        self.planner.update_patient("P01", new_patient(id="P01", home="V1", vehicle="rickshaw"))
        self.assertEqual(self.row("P01")["status"], "suggested")

    def test_deleting_a_patient_cancels_their_approval(self):
        self.approve("P01")
        self.planner.delete_patient("P01")
        self.assertEqual(self.planner.storage.load_approvals(), {})
        self.assertEqual(self.planner.plan()["summary"]["total"], 19)

    def test_approved_plan_still_satisfies_every_safety_rule(self):
        self.planner.approve_all(self.planner.plan()["plan_id"])
        c = self.planner._compute(self.clock)
        check_plan_is_safe(self, c, c["plan"])


class PatientsAndReports(PlannerCase):
    def test_add_persist_edit_delete(self):
        self.planner.add_patient(new_patient())
        again = self.make()
        self.assertEqual(again.plan()["summary"]["total"], 21)
        again.update_patient("P13", new_patient(home="V1", phone="no"))
        self.assertEqual(self.row("P13")["home"], "V1")
        self.planner.delete_patient("P13")
        self.assertEqual(self.planner.plan()["summary"]["total"], 20)

    def test_invalid_patient_is_rejected_with_field_messages(self):
        with self.assertRaises(ValidationError) as caught:
            self.planner.add_patient(new_patient(id="P01", group="flu"))
        self.assertEqual(set(caught.exception.fields), {"id", "group"})
        self.assertEqual(self.planner.plan()["summary"]["total"], 20)

    def test_id_of_existing_patient_cannot_change_and_unknown_patient(self):
        with self.assertRaises(ValidationError):
            self.planner.update_patient("P01", new_patient(id="P02"))
        with self.assertRaises(NotFound):
            self.planner.update_patient("P77", new_patient(id="P77"))
        with self.assertRaises(NotFound):
            self.planner.delete_patient("P77")

    def test_patient_limit(self):
        from dialysis import config
        for i in range(21, config.MAX_PATIENTS + 1):  # 20 demo patients already
            self.planner.add_patient(new_patient(id=f"P{i:02}"))
        with self.assertRaises(ValidationError):
            self.planner.add_patient(new_patient(id="P99"))

    def test_staff_report_is_saved_timestamped_and_survives_restart(self):
        self.planner.record_report("V1", "J1", "blocked", water_cm=40)
        road = next(r for r in self.make().plan()["roads"] if (r["a"], r["b"]) == ("V1", "J1"))
        self.assertEqual((road["status"], road["water_cm"], road["hours_old"]), ("blocked", 40, 0.0))
        self.assertEqual(road["source"], "report")

    def test_report_goes_stale_after_three_hours_and_is_then_not_trusted(self):
        self.planner.record_report("V1", "J1", "open")
        self.clock += timedelta(hours=2.5)
        self.assertTrue(next(r for r in self.planner.plan()["roads"]
                             if (r["a"], r["b"]) == ("V1", "J1"))["trusted"])
        self.clock += timedelta(hours=1)
        road = next(r for r in self.planner.plan()["roads"] if (r["a"], r["b"]) == ("V1", "J1"))
        self.assertFalse(road["trusted"])
        self.assertIn("old", road["trust_note"])

    def test_bad_staff_report_is_rejected(self):
        with self.assertRaises(ValueError):
            self.planner.record_report("V1", "J1", "flooded")
        with self.assertRaises(ValueError):
            self.planner.record_report("V1", "C2", "open")

    def test_import_file_all_or_nothing(self):
        good = dict(a="V2", b="C1", status="blocked", reported_at=self.clock.isoformat())
        bad = dict(good, a="V1", b="J1", status="flooded")
        with self.assertRaises(ValueError):
            self.planner.import_reports([good, bad])
        self.assertEqual(self.planner.storage.load_reports(), {})
        self.assertEqual(self.planner.import_reports([good]), 1)

    def test_offline_sync_message_when_no_address(self):
        result = self.planner.sync()
        self.assertFalse(result["ok"])
        self.assertIn("Offline", result["message"])
        self.assertFalse(self.planner.plan()["sync"]["configured"])

    def test_reset_restores_the_demo(self):
        self.planner.add_patient(new_patient())
        self.planner.record_report("V1", "J1", "blocked")
        self.planner.reset()
        state = self.planner.plan()
        self.assertEqual(state["summary"]["total"], 20)
        self.assertEqual(state["saved_reports"], 0)


class ExportAndCompare(PlannerCase):
    def test_csv_has_a_row_per_patient_with_status(self):
        rows = list(csv.DictReader(io.StringIO(self.planner.csv())))
        self.assertEqual(len(rows), 20)
        self.assertEqual(sum("SUGGESTED" in r["status"] for r in rows), 19)
        self.assertEqual(sum("NOT PLACED" in r["status"] for r in rows), 1)
        self.planner.approve_all(self.planner.plan()["plan_id"])
        rows = list(csv.DictReader(io.StringIO(self.planner.csv())))
        self.assertEqual(sum("APPROVED" in r["status"] for r in rows), 19)
        self.assertEqual(sum("NOT PLACED" in r["status"] for r in rows), 1)

    def test_comparison_panel_data(self):
        c = self.planner.compare("P01")
        modes = {r["method"]: r for r in c["routing"]["rows"]}
        self.assertAlmostEqual(modes["astar"]["minutes"], modes["ucs"]["minutes"])
        self.assertLessEqual(modes["astar"]["expanded"], modes["ucs"]["expanded"])
        self.assertFalse(modes["greedy"]["guaranteed_cheapest"])
        sched = {r["method"]: r for r in c["scheduling"]["rows"]}
        self.assertEqual(sched["backtracking"]["placed"], 19)
        self.assertLessEqual(sched["genetic algorithm"]["placed"], sched["backtracking"]["placed"])
        self.assertTrue(c["models"]["synthetic"])

    def test_comparison_works_for_unknown_or_unplaced_patient(self):
        self.assertIn("Example trip", self.planner.compare("P99")["routing"]["label"])
        self.assertIn("Example trip", self.planner.compare()["routing"]["label"])


if __name__ == "__main__":
    unittest.main()
