"""The HTTP API, tested against a real server on a free port."""
import csv
import http.client
import io
import json
import tempfile
import threading
import unittest
from datetime import datetime, timezone
from pathlib import Path

from dialysis.planner import Planner
from dialysis.server import make_server
from dialysis.storage import Storage
from tests.feed_server import FeedServer


class ServerCase(unittest.TestCase):
    sync_url = None

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.planner = Planner(Storage(Path(cls.tmp.name) / "data"), sync_url=cls.sync_url)
        cls.server = make_server(cls.planner, "127.0.0.1", 0, quiet=True)
        cls.port = cls.server.server_port
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.tmp.cleanup()

    def setUp(self):
        self.call("POST", "/api/reset", {})

    def call(self, method, path, body=None, headers=None, raw=None, host=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = {"Host": host or f"127.0.0.1:{self.port}"}
        data = raw
        if body is not None:
            data = json.dumps(body)
            h["Content-Type"] = "application/json"
        h.update(headers or {})
        conn.request(method, path, body=data, headers=h)
        resp = conn.getresponse()
        payload = resp.read()
        conn.close()
        ctype = resp.getheader("Content-Type", "")
        parsed = json.loads(payload) if "json" in ctype else payload.decode("utf-8")
        return resp.status, parsed, resp


def patient(**changes):
    p = dict(id="P13", home="V4", group="general", due_day=0, early_ok=False,
             vehicle="car", phone="yes")
    p.update(changes)
    return p


class Pages(ServerCase):
    def test_page_and_static_files(self):
        for path, marker in (("/", "<title>"), ("/static/style.css", "{"), ("/static/app.js", "fetch")):
            status, body, resp = self.call("GET", path)
            self.assertEqual(status, 200, path)
            self.assertIn(marker, body)
        self.assertIn("default-src 'self'", resp.getheader("Content-Security-Policy"))
        self.assertEqual(resp.getheader("X-Content-Type-Options"), "nosniff")

    def test_only_listed_files_are_served(self):
        for path in ("/static/../dialysis/config.py", "/static/%2e%2e/app.py", "/app.py",
                     "/data/patients.json", "/static/", "/nope", "/api/nope"):
            self.assertEqual(self.call("GET", path)[0], 404, path)

    def test_state_has_everything_the_dashboard_needs(self):
        status, state, _ = self.call("GET", "/api/state")
        self.assertEqual(status, 200)
        for key in ("summary", "places", "roads", "patients", "plan_id", "sync", "warnings",
                    "villages", "timing", "notice"):
            self.assertIn(key, state)
        self.assertEqual(state["summary"]["placed"], 19)
        self.assertEqual(state["summary"]["unplaced"], 1)
        self.assertIn("FICTIONAL", state["notice"])


class Protection(ServerCase):
    def test_changes_must_be_json(self):
        status, body, _ = self.call("POST", "/api/reset", raw="{}",
                                    headers={"Content-Type": "text/plain"})
        self.assertEqual(status, 415)
        status, _, _ = self.call("POST", "/api/reset", raw="{}")
        self.assertEqual(status, 415)

    def test_foreign_host_header_is_refused(self):
        self.assertEqual(self.call("GET", "/api/state", host="evil.example")[0], 403)
        self.assertEqual(self.call("GET", "/", host="127.0.0.1.evil.example")[0], 403)

    def test_bad_bodies(self):
        self.assertEqual(self.call("POST", "/api/patients", raw="{nope",
                                   headers={"Content-Type": "application/json"})[0], 400)
        self.assertEqual(self.call("POST", "/api/patients", raw=b"\xff",
                                   headers={"Content-Type": "application/json"})[0], 400)
        self.assertEqual(self.call("POST", "/api/patients", body=[1, 2])[0], 400)
        big = "x" * 70_000
        self.assertEqual(self.call("POST", "/api/patients", body={"junk": big})[0], 413)

    def test_unknown_routes_and_methods(self):
        self.assertEqual(self.call("POST", "/api/nope", {})[0], 404)
        self.assertEqual(self.call("PUT", "/api/state", {})[0], 405)
        self.assertEqual(self.call("DELETE", "/api/patients/abc", {})[0], 405)
        self.assertEqual(self.call("POST", "/api/approve", {"patient": "P01"})[0], 400)

    def test_internal_errors_do_not_leak_details(self):
        original = self.planner.plan
        self.planner.plan = lambda: 1 / 0
        try:
            import contextlib
            with contextlib.redirect_stderr(io.StringIO()):
                status, body, _ = self.call("GET", "/api/state")
        finally:
            self.planner.plan = original
        self.assertEqual(status, 500)
        self.assertNotIn("ZeroDivision", json.dumps(body))
        self.assertNotIn("Traceback", json.dumps(body))


class PatientApi(ServerCase):
    def test_add_edit_delete(self):
        status, body, _ = self.call("POST", "/api/patients", patient())
        self.assertEqual(status, 200)
        self.assertEqual(body["state"]["summary"]["total"], 21)
        status, body, _ = self.call("PUT", "/api/patients/P13", patient(home="V1"))
        self.assertEqual(status, 200)
        self.assertEqual(next(p for p in body["state"]["patients"] if p["id"] == "P13")["home"], "V1")
        status, body, _ = self.call("DELETE", "/api/patients/P13", {})
        self.assertEqual(body["state"]["summary"]["total"], 20)

    def test_validation_errors_come_back_per_field(self):
        status, body, _ = self.call("POST", "/api/patients",
                                    patient(id="Ali", home="J1", due_day=5))
        self.assertEqual(status, 400)
        self.assertEqual(set(body["fields"]), {"id", "home", "due_day"})
        self.assertIn("error", body)

    def test_unknown_patient_is_404(self):
        self.assertEqual(self.call("PUT", "/api/patients/P77", patient(id="P77"))[0], 404)
        self.assertEqual(self.call("DELETE", "/api/patients/P77", {})[0], 404)


class ApprovalAndReports(ServerCase):
    def test_approve_flow_with_stale_plan_protection(self):
        state = self.call("GET", "/api/state")[1]
        p = state["patients"][0]
        status, body, _ = self.call("POST", "/api/approve", dict(
            patient=p["id"], centre=p["centre"], machine=p["machine"], start=p["start"]))
        self.assertEqual(status, 200)
        self.assertEqual(body["state"]["summary"]["approved"], 1)
        self.assertEqual(self.call("POST", "/api/approve-all", {"plan_id": "stale"})[0], 409)
        status, body, _ = self.call("POST", "/api/approve-all", {"plan_id": body["state"]["plan_id"]})
        self.assertEqual(body["state"]["summary"]["approved"], 19)  # P09 cannot be placed in the demo
        status, body, _ = self.call("POST", "/api/unapprove", {"patient": p["id"]})
        self.assertEqual(body["state"]["summary"]["approved"], 18)

    def test_staff_report_changes_the_plan(self):
        # flood every road out of Kot Pathana (P03's village): P03 drops out
        for a, b in (("KAM2", "CKAM"), ("KAM2", "V2"), ("KAM1", "KAM2")):
            self.call("POST", "/api/reports", dict(a=a, b=b, status="blocked"))
        status, body, _ = self.call("POST", "/api/reports", dict(a="KAM2", b="KAM3", status="blocked"))
        self.assertEqual(status, 200)
        self.assertEqual(body["state"]["summary"]["placed"], 18)  # P03 cut off + P09 demo-unplaced

    def test_bad_report_is_400_with_a_message(self):
        status, body, _ = self.call("POST", "/api/reports", dict(a="V2", b="C1", status="flooded"))
        self.assertEqual(status, 400)
        self.assertIn("status must be", body["error"])
        status, body, _ = self.call("POST", "/api/reports",
                                    dict(a="V2", b="C1", status="open", water_cm=9999))
        self.assertEqual(status, 400)

    def test_import_file_endpoint(self):
        now = datetime.now(timezone.utc).isoformat()
        feed = [dict(a="V2", b="C1", status="blocked", reported_at=now)]
        status, body, _ = self.call("POST", "/api/reports/import", dict(reports=feed))
        self.assertEqual(status, 200)
        self.assertEqual(body["state"]["saved_reports"], 1)
        bad = [dict(a="V2", b="C1", status="blocked", reported_at="yesterday")]
        self.assertEqual(self.call("POST", "/api/reports/import", dict(reports=bad))[0], 400)
        self.assertEqual(self.call("POST", "/api/reports/import", dict(reports="x"))[0], 400)

    def test_csv_download(self):
        status, text, resp = self.call("GET", "/api/plan.csv")
        self.assertEqual(status, 200)
        self.assertIn("attachment", resp.getheader("Content-Disposition"))
        self.assertIn("FICTIONAL", resp.getheader("Content-Disposition"))
        self.assertEqual(len(list(csv.DictReader(io.StringIO(text)))), 20)

    def test_compare_endpoint(self):
        status, body, _ = self.call("GET", "/api/compare?patient=P01")
        self.assertEqual(status, 200)
        self.assertEqual(len(body["routing"]["rows"]), 3)
        self.assertTrue(body["models"]["synthetic"])


class SyncEndpoint(ServerCase):
    def test_offline_mode_message(self):
        status, body, _ = self.call("POST", "/api/sync", {})
        self.assertEqual(status, 200)
        self.assertFalse(body["ok"])
        self.assertIn("Offline", body["message"])


class SyncEndpointOnline(ServerCase):
    feed = FeedServer("[]")

    @classmethod
    def setUpClass(cls):
        cls.feed.__enter__()
        now = datetime.now(timezone.utc).isoformat()
        cls.feed.body = json.dumps([dict(a="V2", b="C1", status="blocked", reported_at=now)]).encode()
        cls.sync_url = cls.feed.url
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls.feed.__exit__(None, None, None)

    def test_online_sync_then_failure_keeps_saved_data(self):
        status, body, _ = self.call("POST", "/api/sync", {})
        self.assertTrue(body["ok"])
        self.assertEqual(body["state"]["saved_reports"], 1)
        self.assertTrue(body["state"]["sync"]["configured"])
        self.assertTrue(body["state"]["sync"]["last"]["ok"])
        self.feed.server.shutdown()                       # the "internet" goes away
        self.feed.server.server_close()
        status, body, _ = self.call("POST", "/api/sync", {})
        self.assertFalse(body["ok"])
        self.assertIn("Using saved data", body["message"])
        self.assertEqual(body["state"]["saved_reports"], 1)   # still there


if __name__ == "__main__":
    unittest.main()
