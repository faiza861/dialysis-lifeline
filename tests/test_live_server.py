"""Live mode end to end: log-in, roles, audit trail, safety rules with a real clock."""
import http.client
import json
import tempfile
import threading
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from dialysis.audit import AuditLog
from dialysis.auth import Sessions, UserStore
from dialysis.backup import Backups
from dialysis.planner import Planner
from dialysis.region import TEMPLATE, parse_region
from dialysis.server import Security, make_server
from dialysis.storage import Storage

PW = "a-good-passphrase"
REGION = dict(TEMPLATE, places={**TEMPLATE["places"],
                                "C1": {"x": 9, "y": 8, "kind": "centre"}})


def local_now(hour=5, minute=0):
    """A timezone-aware 'now' whose LOCAL clock reads hour:minute, whatever the machine's zone."""
    return datetime(2026, 12, 9, hour, minute).astimezone()


class Client:
    def __init__(self, port, host=None):
        self.port, self.cookie, self.host = port, None, host

    def call(self, method, path, body=None, headers=None, raw=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = {"Host": self.host or f"127.0.0.1:{self.port}"}
        if self.cookie:
            h["Cookie"] = self.cookie
        data = raw
        if body is not None:
            data, h["Content-Type"] = json.dumps(body), "application/json"
        h.update(headers or {})
        conn.request(method, path, body=data, headers=h)
        r = conn.getresponse()
        payload = r.read()
        set_cookie = r.getheader("Set-Cookie")
        if set_cookie and "dl_session=" in set_cookie:
            value = set_cookie.split(";")[0]
            self.cookie = None if value.endswith("=") else value
        conn.close()
        ctype = r.getheader("Content-Type", "")
        return r.status, (json.loads(payload) if "json" in ctype else payload.decode()), r

    def login(self, user, pw=PW):
        return self.call("POST", "/api/login", dict(username=user, password=pw))


class LiveCase(unittest.TestCase):
    now = local_now(5)

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls.tmp.name)
        cls.users = UserStore(cls.dir)
        for name, role in (("admin1", "admin"), ("doc1", "doctor"), ("coord1", "coordinator"), ("view1", "viewer")):
            cls.users.add(name, role, PW)
        cls.audit = AuditLog(cls.dir)
        cls.security = Security(cls.users, Sessions(), cls.audit)
        world, _ = parse_region(REGION)
        cls.storage = Storage(cls.dir, world=world, live=True, backups=Backups(cls.dir))
        cls.planner = Planner(cls.storage, region=world, live=True, now_fn=lambda: cls.now)
        cls.server = make_server(cls.planner, "127.0.0.1", 0, quiet=True, security=cls.security)
        cls.port = cls.server.server_port
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown(); cls.server.server_close(); cls.tmp.cleanup()

    def setUp(self):
        self.planner.storage.reset()
        self.__class__.now = local_now(5)
        self.security.ip_failures.clear()
        for name in ("admin1", "doc1", "coord1", "view1"):
            self.users.set_password(name, PW)           # also clears lockouts from earlier tests

    def as_user(self, name):
        c = Client(self.port); status, body, _ = c.login(name)
        self.assertEqual(status, 200, body); return c


def patient(**kw):
    p = dict(id="P11", home="V1", group="general", due_day=0, early_ok=False, vehicle="car", phone="yes")
    p.update(kw); return p


class LoginTests(LiveCase):
    def test_everything_needs_login_except_the_page_health_and_me(self):
        c = Client(self.port)
        for path in ("/api/state", "/api/compare", "/api/plan.csv", "/api/results", "/api/audit"):
            self.assertEqual(c.call("GET", path)[0], 401, path)
        for method, path in (("POST", "/api/patients"), ("POST", "/api/approve-all"), ("POST", "/api/reset"),
                             ("POST", "/api/reports"), ("PUT", "/api/patients/P01"), ("DELETE", "/api/patients/P01")):
            self.assertEqual(c.call(method, path, {})[0], 401, path)
        self.assertEqual(c.call("GET", "/healthz")[1], {"ok": True})
        self.assertEqual(c.call("GET", "/")[0], 200)
        status, me, _ = c.call("GET", "/api/me")
        self.assertEqual((status, me["authenticated"], me["live"]), (200, False, True))
        self.assertTrue(c.call("GET", "/api/state")[1]["login_required"])

    def test_login_cookie_flags_and_me(self):
        c = Client(self.port); status, body, resp = c.login("doc1")
        self.assertEqual(status, 200)
        cookie = resp.getheader("Set-Cookie")
        for flag in ("HttpOnly", "SameSite=Strict", "Path=/"):
            self.assertIn(flag, cookie)
        self.assertNotIn("password", json.dumps(body))
        me = c.call("GET", "/api/me")[1]
        self.assertEqual((me["user"], me["role"]), ("doc1", "doctor"))
        self.assertIn("approve", me["permissions"]); self.assertNotIn("reset", me["permissions"])
        self.assertEqual(c.call("GET", "/api/state")[0], 200)

    def test_wrong_password_is_generic_and_audited(self):
        c = Client(self.port)
        a = c.login("doc1", "wrong-wrong-wrong"); b = c.login("nobody", "wrong-wrong-wrong")
        self.assertEqual((a[0], b[0]), (401, 401)); self.assertEqual(a[1]["error"], b[1]["error"])
        self.assertTrue(any(r["action"] == "login_failed" for r in self.audit.read()))

    def test_account_lockout_and_logout(self):
        c = Client(self.port)
        for _ in range(5):
            c.login("view1", "wrong-wrong-wrong")
        status, body, _ = c.login("view1")
        self.assertEqual(status, 401); self.assertIn("locked", body["error"])
        self.users.authenticate("admin1", PW)
        d = self.as_user("coord1")
        self.assertEqual(d.call("POST", "/api/logout", {})[0], 200)
        self.assertEqual(d.call("GET", "/api/state")[0], 401)       # the old token is dead

    def test_invalid_session_cookie_is_refused(self):
        c = Client(self.port); c.cookie = "dl_session=forged"
        self.assertEqual(c.call("GET", "/api/state")[0], 401)

    def test_password_change_logs_everyone_out(self):
        c = self.as_user("view1"); other = self.as_user("view1")
        self.assertEqual(c.call("POST", "/api/password", dict(current="wrong-wrong-1", new="another-passphrase"))[0], 400)
        self.assertEqual(c.call("POST", "/api/password", dict(current=PW, new="short"))[0], 400)
        self.assertEqual(c.call("POST", "/api/password", dict(current=PW, new="another-passphrase"))[0], 200)
        self.assertEqual(other.call("GET", "/api/state")[0], 401)
        self.assertEqual(Client(self.port).login("view1", "another-passphrase")[0], 200)
        self.users.set_password("view1", PW)


class SecurityHeaderTests(LiveCase):
    def test_other_sites_and_bad_hosts_are_refused(self):
        c = self.as_user("doc1")
        self.assertEqual(c.call("POST", "/api/unapprove", {"patient": "P01"},
                                headers={"Origin": "https://evil.example"})[0], 403)
        self.assertEqual(c.call("POST", "/api/unapprove", {"patient": "P01"}, headers={"Origin": "null"})[0], 403)
        own = f"http://127.0.0.1:{self.port}"
        self.assertNotEqual(c.call("POST", "/api/unapprove", {"patient": "P01"}, headers={"Origin": own})[0], 403)
        self.assertEqual(Client(self.port, host="evil.example").call("GET", "/healthz")[0], 403)
        self.assertEqual(c.call("POST", "/api/unapprove", raw="x", headers={"Content-Type": "text/plain"})[0], 415)

    def test_errors_do_not_leak_details(self):
        c = self.as_user("admin1")
        status, body, _ = c.call("POST", "/api/approve", {"patient": "P11"})
        self.assertEqual(status, 400); self.assertNotIn("Traceback", json.dumps(body))


class RoleTests(LiveCase):
    def test_viewer_can_look_but_not_change(self):
        v = self.as_user("view1")
        self.assertEqual(v.call("GET", "/api/state")[0], 200)
        self.assertEqual(v.call("GET", "/api/plan.csv")[0], 403)  # viewers cannot export records
        for method, path, body in (("POST", "/api/patients", patient()), ("POST", "/api/reports", dict(a="V1", b="J1", status="open")),
                                   ("POST", "/api/approve-all", dict(plan_id="x")), ("POST", "/api/centres", dict(centre="C1", power=False, water=True)),
                                   ("POST", "/api/sync", {}), ("POST", "/api/reset", dict(confirm="RESET")), ("GET", "/api/audit", None)):
            self.assertEqual(v.call(method, path, body)[0], 403, path)

    def test_coordinator_works_with_patients_and_roads_but_cannot_approve(self):
        c = self.as_user("coord1")
        self.assertEqual(c.call("POST", "/api/patients", patient())[0], 200)
        self.assertEqual(c.call("POST", "/api/reports", dict(a="V1", b="J1", status="open"))[0], 200)
        self.assertEqual(c.call("POST", "/api/centres", dict(centre="C1", power=True, water=True, machines_down=[]))[0], 200)
        self.assertEqual(c.call("POST", "/api/approve-all", dict(plan_id="x"))[0], 403)
        self.assertEqual(c.call("POST", "/api/unapprove", dict(patient="P11"))[0], 403)
        self.assertEqual(c.call("POST", "/api/reset", dict(confirm="RESET"))[0], 403)

    def test_only_a_doctor_may_set_or_change_the_early_session_flag(self):
        c = self.as_user("coord1"); d = self.as_user("doc1")
        status, body, _ = c.call("POST", "/api/patients", patient(early_ok=True, due_day=1))
        self.assertEqual(status, 403); self.assertIn("doctor", body["error"])
        self.assertEqual(d.call("POST", "/api/patients", patient(early_ok=True, due_day=1))[0], 200)
        # a coordinator may edit other fields of that patient if the flag stays as it is ...
        self.assertEqual(c.call("PUT", "/api/patients/P11", patient(early_ok=True, due_day=1, vehicle="tractor"))[0], 200)
        # ... but cannot switch it off or on
        self.assertEqual(c.call("PUT", "/api/patients/P11", patient(early_ok=False, due_day=1))[0], 403)
        self.assertEqual(d.call("PUT", "/api/patients/P11", patient(early_ok=False, due_day=1))[0], 200)
        self.assertEqual(c.call("PUT", "/api/patients/P11", patient(early_ok=True, due_day=1))[0], 403)

    def test_doctor_approves_and_admin_resets_only_with_confirmation(self):
        d = self.as_user("doc1"); a = self.as_user("admin1")
        self.assertEqual(d.call("POST", "/api/reset", dict(confirm="RESET"))[0], 403)
        self.assertEqual(a.call("POST", "/api/reset", {})[0], 400)
        self.assertEqual(a.call("POST", "/api/reset", dict(confirm="yes"))[0], 400)
        a.call("POST", "/api/patients", patient())
        self.assertEqual(a.call("POST", "/api/reset", dict(confirm="RESET"))[0], 200)
        self.assertEqual(a.call("GET", "/api/state")[1]["patients"], [])


class AuditEndpointTests(LiveCase):
    def test_actions_are_recorded_and_only_admin_reads_them(self):
        c = self.as_user("coord1"); d = self.as_user("doc1"); a = self.as_user("admin1")
        c.call("POST", "/api/patients", patient())
        c.call("POST", "/api/reports", dict(a="V1", b="J1", status="open"))
        d.call("POST", "/api/approve-all", dict(plan_id=d.call("GET", "/api/state")[1]["plan_id"]))
        self.assertEqual(c.call("GET", "/api/audit")[0], 403)
        self.assertEqual(d.call("GET", "/api/audit")[0], 403)
        status, body, _ = a.call("GET", "/api/audit")
        self.assertEqual(status, 200); self.assertTrue(body["intact"])
        actions = [(r["user"], r["action"]) for r in body["records"]]
        for expected in (("coord1", "patient_add"), ("coord1", "road_report"), ("doc1", "approve_all"), ("doc1", "login")):
            self.assertIn(expected, actions)
        text = json.dumps(body)
        self.assertNotIn(PW, text); self.assertNotIn("dl_session", text)


class LiveSafetyTests(LiveCase):
    """The same safety rules, but with an empty region, a real clock and unknown roads."""

    def setUp(self):
        super().setUp()
        self.a = self.as_user("admin1")

    def report_all(self, status="open"):
        for a, b in (("V1", "J1"), ("V2", "J1"), ("J1", "C1")):
            self.assertEqual(self.a.call("POST", "/api/reports", dict(a=a, b=b, status=status))[0], 200)

    def test_live_starts_with_no_patients_and_untrusted_roads(self):
        state = self.a.call("GET", "/api/state")[1]
        self.assertEqual(state["patients"], [])
        self.assertTrue(state["live"]); self.assertEqual(state["region_name"], "My region (EDIT ME)")
        self.assertEqual(state["summary"]["roads_trusted"], 0)
        self.assertNotIn("FICTIONAL", state["notice"])

    def test_unreported_roads_mean_nobody_is_placed(self):
        self.a.call("POST", "/api/patients", patient())
        p = self.a.call("GET", "/api/state")[1]["patients"][0]
        self.assertEqual(p["status"], "unplaced")
        self.assertTrue(p["why"])

    def test_with_fresh_open_reports_the_patient_is_placed_and_routes_both_ways(self):
        self.a.call("POST", "/api/patients", patient())
        self.report_all()
        p = self.a.call("GET", "/api/state")[1]["patients"][0]
        self.assertEqual(p["status"], "suggested")
        self.assertEqual((p["route"][0], p["route"][-1]), ("V1", "C1"))
        self.assertEqual((p["back"][0], p["back"][-1]), ("C1", "V1"))

    def test_blocked_road_and_old_report_remove_the_suggestion(self):
        self.a.call("POST", "/api/patients", patient()); self.report_all()
        self.a.call("POST", "/api/reports", dict(a="J1", b="C1", status="blocked"))
        self.assertEqual(self.a.call("GET", "/api/state")[1]["patients"][0]["status"], "unplaced")
        self.__class__.now = self.now + timedelta(minutes=1)     # a NEWER open report replaces the blocked one
        self.report_all()
        self.assertEqual(self.a.call("GET", "/api/state")[1]["patients"][0]["status"], "suggested")
        self.__class__.now = self.now + timedelta(hours=3, minutes=1)    # reports are now 3 h 1 min old
        self.assertEqual(self.a.call("GET", "/api/state")[1]["patients"][0]["status"], "unplaced")

    def test_real_clock_drops_slots_that_are_too_late(self):
        self.a.call("POST", "/api/patients", patient()); self.report_all()
        self.__class__.now = local_now(5)                    # 08:00 slot: leave 06:00 -> possible
        self.assertEqual(self.a.call("GET", "/api/state")[1]["patients"][0]["start"], 8)
        self.report_all()                                    # reports stamped at the new "now"
        self.__class__.now = local_now(7, 30)                # 08:00 and 13:00-2h=11:00: first slot gone
        self.report_all()
        p = self.a.call("GET", "/api/state")[1]["patients"][0]
        self.assertEqual(p["start"], 13)
        self.assertIn("07:30", self.a.call("GET", "/api/state")[1]["planning_time"])

    def test_power_water_and_machines_down_change_the_plan_and_withdraw_approvals(self):
        d = self.as_user("doc1")
        self.a.call("POST", "/api/patients", patient()); self.report_all()
        state = d.call("GET", "/api/state")[1]
        d.call("POST", "/api/approve-all", dict(plan_id=state["plan_id"]))
        self.assertEqual(d.call("GET", "/api/state")[1]["patients"][0]["status"], "approved")
        self.assertEqual(self.a.call("POST", "/api/centres", dict(centre="C1", power=False, water=True, machines_down=[]))[0], 200)
        p = self.a.call("GET", "/api/state")[1]["patients"][0]
        self.assertEqual(p["status"], "approval_invalid")
        self.assertTrue(any("no power" in w for w in p["why"]))
        self.a.call("POST", "/api/centres", dict(centre="C1", power=True, water=False, machines_down=[]))
        self.assertTrue(any("no water" in w for w in self.a.call("GET", "/api/state")[1]["patients"][0]["why"]))
        self.a.call("POST", "/api/centres", dict(centre="C1", power=True, water=True, machines_down=["C1-M1"]))
        st = self.a.call("GET", "/api/state")[1]
        self.assertEqual(st["centres"]["C1"]["down"], ["C1-M1"]); self.assertNotIn("C1-M1", st["centres"]["C1"]["machines"])
        self.assertTrue(any("no general machine" in w for w in st["patients"][0]["why"]))
        # once the centre is fine again the stored approval counts again (it is still on file)
        self.a.call("POST", "/api/centres", dict(centre="C1", power=True, water=True, machines_down=[]))
        self.assertEqual(self.a.call("GET", "/api/state")[1]["patients"][0]["status"], "approved")

    def test_centre_status_validation(self):
        for body in (dict(centre="C9", power=True, water=True), dict(centre="C1", power="yes", water=True),
                     dict(centre="C1", power=True, water=True, machines_down=["X"]),
                     dict(centre="C1", power=True, water=True, machines_down="C1-M1"), dict(centre="C1")):
            self.assertIn(self.a.call("POST", "/api/centres", body)[0], (400, 404), body)

    def test_patient_codes_only(self):
        status, body, _ = self.a.call("POST", "/api/patients", patient(id="Ahmed"))
        self.assertEqual(status, 400)
        status, body, _ = self.a.call("POST", "/api/patients", dict(patient(), name="Ahmed Khan"))
        self.assertEqual(status, 400)                       # no free-text personal fields exist
        status, body, _ = self.a.call("POST", "/api/patients", patient(home="V9"))
        self.assertEqual(status, 400)

    def test_data_survives_restart_and_is_backed_up(self):
        self.a.call("POST", "/api/patients", patient())
        again = Storage(self.dir, world=self.planner.region, live=True)
        self.assertEqual([p["id"] for p in again.load_patients()], ["P11"])
        self.assertTrue(Backups(self.dir).make("test"))
        self.assertTrue(Backups(self.dir).list())


class HostTests(unittest.TestCase):
    def test_allowed_hosts_for_lan_use(self):
        with tempfile.TemporaryDirectory() as d:
            users = UserStore(d); users.add("admin1", "admin", PW)
            world, _ = parse_region(REGION)
            planner = Planner(Storage(d, world=world, live=True), region=world, live=True)
            server = make_server(planner, "127.0.0.1", 0, quiet=True, allowed_hosts=["dialysis.lan"],
                                 security=Security(users, Sessions(), AuditLog(d)))
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                port = server.server_port
                for host, expect in ((f"dialysis.lan:{port}", 200), ("dialysis.lan", 200), ("DIALYSIS.LAN:443", 200),
                                     ("other.lan", 403), (f"dialysis.lan:{port}x", 403)):
                    self.assertEqual(Client(port, host=host).call("GET", "/healthz")[0], expect, host)
            finally:
                server.shutdown(); server.server_close()


if __name__ == "__main__":
    unittest.main()
