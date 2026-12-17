"""v2.4: credibility evidence, export least-privilege, headers, adapters."""
import tempfile
import unittest

from dialysis import adapters, ml
from dialysis.auth import allowed
from dialysis.planner import Planner
from dialysis.search import RoadGraph, search
from dialysis.storage import Storage

def tempdir():
    return tempfile.TemporaryDirectory()


class ExportPermissionTests(unittest.TestCase):
    def test_viewer_cannot_export_others_can(self):
        self.assertFalse(allowed("viewer", "export"))
        for role in ("coordinator", "doctor", "admin"):
            self.assertTrue(allowed(role, "export"), role)


class DeterministicRoutingTests(unittest.TestCase):
    def test_equal_cost_routes_resolve_the_same_way_every_time(self):
        # diamond with two equal-cost routes A-B-D and A-C-D
        edges = {"A": [("C", 10.0, 99), ("B", 10.0, 99)],
                 "B": [("A", 10.0, 99), ("D", 10.0, 99)],
                 "C": [("A", 10.0, 99), ("D", 10.0, 99)],
                 "D": [("B", 10.0, 99), ("C", 10.0, 99)]}
        coords = {"A": (0, 0), "B": (1, 1), "C": (1, -1), "D": (2, 0)}
        for e in edges.values():
            e.sort()
        graph = RoadGraph(edges, coords)
        results = {tuple(search(graph, "A", "D", 6).path) for _ in range(5)}
        self.assertEqual(len(results), 1)
        self.assertEqual(search(graph, "A", "D", 6).minutes, 20.0)


class PredictionUncertaintyTests(unittest.TestCase):
    def test_follow_up_detail_labels_uncertainty_and_advisory(self):
        models = ml.get_models()
        detail = ml.predict_follow_up_detail(
            models["classifier"], models["labels"],
            dict(vehicle="rickshaw", road_risk="high", phone="no", distance="far"))
        self.assertIn(detail["flag"], ("Yes", "No"))
        self.assertIn(detail["confidence"], ("clearer", "borderline", "uncertain"))
        self.assertIn("Advisory only", detail["advisory"])
        self.assertIn("never overrides safety rules", detail["advisory"])


class CredibilityBlockTests(unittest.TestCase):
    def test_state_carries_evidence_and_honest_guarantee(self):
        with tempdir() as d:
            planner = Planner(Storage(d))
            # seed demo patients the way demo mode does
            from dialysis.world import demo_world
            planner.storage.save_patients(demo_world().patients)
            state = planner.plan()
        cred = state["credibility"]
        self.assertIn("No planner can be 100% guaranteed", cred["guarantee"])
        self.assertTrue(cred["verification"]["ok"])
        self.assertEqual(cred["data_freshness"]["total_roads"], len(state["roads"]))
        placed = [p for p in state["patients"] if p["status"] in ("approved", "suggested")]
        self.assertEqual(len(placed), 11)
        for p in placed:
            self.assertIn("Safety first", p["evidence"]["objective"])
            self.assertTrue(p["evidence"]["roads_used"])
            self.assertLessEqual(p["evidence"]["oldest_report_hours"],
                                 p["evidence"]["report_age_limit_hours"])
            self.assertIn(p["call_detail"]["confidence"],
                          ("clearer", "borderline", "uncertain"))
        unplaced = [p for p in state["patients"] if p["status"] == "unplaced"]
        self.assertEqual([p["id"] for p in unplaced], ["P09"])
        self.assertTrue(unplaced[0]["evidence"]["rejected"])


class AdapterSeamTests(unittest.TestCase):
    def test_protocols_exist_and_storage_fits_patient_source(self):
        for name in ("PatientSource", "RoadReportSource", "TravelTimeModel", "FollowUpModel"):
            self.assertTrue(hasattr(adapters, name), name)
        with tempdir() as d:
            self.assertIsInstance(Storage(d), adapters.PatientSource)


if __name__ == "__main__":
    unittest.main()
