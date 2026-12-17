"""Live mode building blocks: passwords, accounts, sessions, audit log, backups, region file."""
import json
import tempfile
import unittest
from pathlib import Path

from dialysis import auth
from dialysis.audit import AuditLog
from dialysis.backup import Backups
from dialysis.region import TEMPLATE, RegionError, parse_region


class Clock:
    def __init__(self): self.t = 1000.0
    def __call__(self): return self.t


class PasswordTests(unittest.TestCase):
    def test_hash_verify_and_unique_salts(self):
        a, b = auth.hash_password("correct-horse-1"), auth.hash_password("correct-horse-1")
        self.assertNotEqual(a["salt"], b["salt"])
        self.assertTrue(auth.verify_password("correct-horse-1", a))
        self.assertFalse(auth.verify_password("correct-horse-2", a))
        self.assertFalse(auth.verify_password("x", {"salt": "zz", "hash": "00"}))
        self.assertNotIn("correct", json.dumps(a))

    def test_weak_passwords_are_refused(self):
        for bad in ("short", "aaaaaaaaaaaa", "xx-nurse2-xx-yy", 12345678901234, None):
            with self.assertRaises(auth.AuthError):
                auth.check_password_strength(bad, "nurse2")
        auth.check_password_strength("a-good-passphrase", "nurse2")


class UserStoreTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.clock = Clock()
        self.users = auth.UserStore(self.dir.name, now=self.clock)
        self.users.add("admin1", "admin", "correct-horse-1")

    def tearDown(self): self.dir.cleanup()

    def test_login_and_generic_errors(self):
        self.assertEqual(self.users.authenticate("admin1", "correct-horse-1"), ("admin1", "admin"))
        for user, pw in (("admin1", "nope-nope-nope"), ("ghost", "correct-horse-1"), (None, "x"), ("admin1", 5)):
            with self.assertRaises(auth.AuthError) as ctx:
                self.users.authenticate(user, pw)
            self.assertEqual(str(ctx.exception), "Wrong user name or password.")

    def test_file_holds_no_plain_password(self):
        self.assertNotIn("correct-horse-1", (Path(self.dir.name) / "users.json").read_text())

    def test_lockout_after_five_failures_then_unlock(self):
        for _ in range(auth.MAX_FAILURES):
            with self.assertRaises(auth.AuthError):
                self.users.authenticate("admin1", "wrong-wrong-wrong")
        with self.assertRaises(auth.AuthError) as ctx:      # even the right password is refused
            self.users.authenticate("admin1", "correct-horse-1")
        self.assertIn("locked", str(ctx.exception))
        self.clock.t += auth.LOCK_SECONDS + 1
        self.assertEqual(self.users.authenticate("admin1", "correct-horse-1")[0], "admin1")

    def test_validation_and_duplicates(self):
        for name in ("A", "Bad Name", "x" * 40, "1abc"):
            with self.assertRaises(auth.AuthError):
                self.users.add(name, "viewer", "a-good-passphrase")
        with self.assertRaises(auth.AuthError):
            self.users.add("admin1", "viewer", "a-good-passphrase")
        with self.assertRaises(auth.AuthError):
            self.users.add("nurse2", "boss", "a-good-passphrase")

    def test_disabled_user_cannot_log_in_and_last_admin_is_protected(self):
        self.users.add("nurse2", "viewer", "a-good-passphrase")
        self.users.set_disabled("nurse2", True)
        with self.assertRaises(auth.AuthError):
            self.users.authenticate("nurse2", "a-good-passphrase")
        with self.assertRaises(auth.AuthError):
            self.users.set_disabled("admin1", True)
        with self.assertRaises(auth.AuthError):
            self.users.set_role("admin1", "viewer")

    def test_damaged_file_is_reported_not_ignored(self):
        (Path(self.dir.name) / "users.json").write_text("{broken")
        with self.assertRaises(auth.AuthError):
            self.users.exists()


class SessionTests(unittest.TestCase):
    def test_idle_and_absolute_timeouts(self):
        clock = Clock()
        s = auth.Sessions(now=clock, idle=60, absolute=300)
        token = s.create("u", "viewer")
        self.assertEqual(s.get(token)["user"], "u")
        clock.t += 50; self.assertIsNotNone(s.get(token))     # activity refreshes the idle timer
        clock.t += 50; self.assertIsNotNone(s.get(token))
        for _ in range(5):
            clock.t += 50; s.get(token)
        self.assertIsNone(s.get(token))                        # absolute limit passed
        t2 = s.create("u", "viewer"); clock.t += 61
        self.assertIsNone(s.get(t2))
        self.assertIsNone(s.get(None)); self.assertIsNone(s.get("garbage"))

    def test_background_requests_do_not_keep_a_session_alive(self):
        clock = Clock()
        s = auth.Sessions(now=clock, idle=60, absolute=3000)
        token = s.create("u", "viewer")
        for _ in range(2):
            clock.t += 25
            self.assertIsNotNone(s.get(token, touch=False))      # polling at 25 and 50 s: still inside 60 s
        clock.t += 25                                            # 75 s after the last real activity
        self.assertIsNone(s.get(token, touch=False))             # polling did not extend it

    def test_tokens_are_random_and_can_be_destroyed(self):
        s = auth.Sessions()
        a, b = s.create("u", "admin"), s.create("u", "admin")
        self.assertNotEqual(a, b); self.assertGreaterEqual(len(a), 40)
        s.destroy_user("u"); self.assertIsNone(s.get(a)); self.assertIsNone(s.get(b))

    def test_permissions_table(self):
        self.assertTrue(auth.allowed("doctor", "approve"))
        self.assertFalse(auth.allowed("coordinator", "approve"))
        self.assertFalse(auth.allowed("coordinator", "early_flag"))
        self.assertTrue(auth.allowed("coordinator", "report"))
        self.assertFalse(auth.allowed("viewer", "report"))
        self.assertFalse(auth.allowed("doctor", "reset"))
        self.assertFalse(auth.allowed("admin", "no-such-permission"))


class AuditTests(unittest.TestCase):
    def test_chain_detects_edit_delete_and_insert(self):
        with tempfile.TemporaryDirectory() as d:
            log = AuditLog(d)
            for i in range(4):
                log.write("u", "admin", "approve", f"P0{i}")
            self.assertEqual(log.verify()[:2], (True, 4))
            lines = log.path.read_text().splitlines()
            log.path.write_text("\n".join([lines[0], lines[1].replace("P01", "P99"), *lines[2:]]) + "\n")
            self.assertFalse(log.verify()[0])
            log.path.write_text("\n".join([lines[0], *lines[2:]]) + "\n")        # a line removed
            self.assertFalse(log.verify()[0])
            log.path.write_text("\n".join(lines[:2] + lines[1:2] + lines[2:]) + "\n")   # a line repeated
            self.assertFalse(log.verify()[0])
            log.path.write_text("not json\n")
            self.assertFalse(log.verify()[0])

    def test_newest_first_and_secrets_are_truncated(self):
        with tempfile.TemporaryDirectory() as d:
            log = AuditLog(d)
            log.write("u", "admin", "a"); log.write("u", "admin", "b", detail="x" * 999)
            rows = log.read()
            self.assertEqual([r["action"] for r in rows], ["b", "a"])
            self.assertLessEqual(len(rows[0]["detail"]), 200)
            self.assertEqual(AuditLog(tempfile.mkdtemp()).verify()[:2], (True, 0))


class BackupTests(unittest.TestCase):
    def test_backup_prune_and_restore(self):
        with tempfile.TemporaryDirectory() as d:
            data = Path(d)
            b = Backups(d, keep=2)
            self.assertIsNone(b.make())                              # nothing to copy yet
            (data / "patients.json").write_text('{"v": 1}')
            n1 = b.make("one")
            (data / "patients.json").write_text('{"v": 2}')
            b.make("two"); b.make("three")
            self.assertEqual(len(b.list()), 2)                       # old ones pruned
            self.assertNotIn(n1, b.list())
            newest = b.list()[0]
            (data / "patients.json").write_text('{"v": 3}')
            b.restore(newest)
            self.assertEqual((data / "patients.json").read_text(), '{"v": 2}')
            self.assertTrue(any("before-restore" in n for n in b.list()))
            for bad in ("../x", "nope", ".hidden"):
                with self.assertRaises(ValueError):
                    b.restore(bad)

    def test_throttle(self):
        clock = Clock()
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "patients.json").write_text("{}")
            b = Backups(d, min_gap_seconds=100, now=clock)
            b.maybe(); b.maybe()
            self.assertEqual(len(b.list()), 1)
            clock.t += 101; b.maybe()
            self.assertEqual(len(b.list()), 2)


def region(**changes):
    raw = json.loads(json.dumps(TEMPLATE)); raw.update(changes); return raw


class RegionTests(unittest.TestCase):
    def test_template_is_valid_and_roads_start_untrusted(self):
        world, warnings = parse_region(TEMPLATE)
        self.assertEqual(warnings, [])
        self.assertTrue(all(r["status"] == "unknown" and r["hours_old"] >= 999 for r in world.roads))
        for r in world.roads:     # road length never below the straight line (A* heuristic)
            self.assertGreaterEqual(r["km"], world.straight_km(r["a"], r["b"]) - 0.01)

    def test_each_kind_of_mistake_gives_a_clear_error(self):
        bad = [
            ("not an object", []),
            ("unknown field", region(extra=1)),
            ("bad place name", region(places={**TEMPLATE["places"], "V-3": {"x": 1, "y": 1, "kind": "village"}})),
            ("bad kind", region(places={**TEMPLATE["places"], "V3": {"x": 1, "y": 1, "kind": "hill"}})),
            ("nan coordinate", region(places={**TEMPLATE["places"], "V3": {"x": float("nan"), "y": 1, "kind": "village"}})),
            ("road to nowhere", region(roads=[{"a": "V1", "b": "ZZ"}])),
            ("self road", region(roads=[{"a": "V1", "b": "V1"}])),
            ("duplicate road", region(roads=[{"a": "V1", "b": "J1"}, {"a": "J1", "b": "V1"}])),
            ("negative km", region(roads=[{"a": "V1", "b": "J1", "km": -3}])),
            ("centre not a place", region(centres={"C9": {"machines": {"M": "general"}}})),
            ("bad group", region(centres={"C1": {"machines": {"M1": "hiv"}}})),
            ("no machines", region(centres={"C1": {"machines": {}}})),
            ("duplicate machine id", region(places={**TEMPLATE["places"], "C2": {"x": 9, "y": 9, "kind": "centre"}},
                                            centres={"C1": {"machines": {"M1": "general"}}, "C2": {"machines": {"M1": "hbv"}}})),
            ("centre place without entry", region(places={**TEMPLATE["places"], "C2": {"x": 9, "y": 9, "kind": "centre"}})),
            ("no village", region(places={"J1": {"x": 0, "y": 0, "kind": "junction"}, "C1": {"x": 3, "y": 3, "kind": "centre"}},
                                  roads=[{"a": "J1", "b": "C1"}])),
            ("bad session starts", region(session_starts=[13, 8])),
            ("session start 99", region(session_starts=[99])),
        ]
        for label, raw in bad:
            with self.assertRaises(RegionError, msg=label):
                parse_region(raw)

    def test_disconnected_village_gives_a_warning_not_an_error(self):
        raw = region(places={**TEMPLATE["places"], "V9": {"x": 50, "y": 50, "kind": "village"}})
        _, warnings = parse_region(raw)
        self.assertTrue(any("V9" in w for w in warnings))

    def test_shorter_than_straight_km_is_raised(self):
        raw = region(roads=[{"a": "V1", "b": "J1", "km": 0.1}, {"a": "V2", "b": "J1"}, {"a": "J1", "b": "C1"}])
        world, _ = parse_region(raw)
        self.assertGreaterEqual(world.roads[0]["km"], 7.0)


if __name__ == "__main__":
    unittest.main()


class SpeedTests(unittest.TestCase):
    def test_speeds_are_validated_and_change_the_model(self):
        for bad in ({"car": 40}, {"car": 40, "rickshaw": 25, "tractor": 99}, {"car": "x", "rickshaw": 25, "tractor": 18},
                    {"car": 40, "rickshaw": 25, "tractor": 18, "boat": 5}):
            with self.assertRaises(RegionError):
                parse_region(region(speeds_kmh=bad))
        world, warnings = parse_region(region(speeds_kmh={"car": 30, "rickshaw": 20, "tractor": 10}))
        self.assertEqual(world.speeds["car"], 30.0)
        self.assertFalse(any("INVENTED" in w for w in warnings))
        raw = region(); del raw["speeds_kmh"]
        self.assertTrue(any("INVENTED" in w for w in parse_region(raw)[1]))

    def test_slower_local_speeds_give_longer_predicted_trips(self):
        import pandas as pd
        from dialysis import ml
        row = pd.DataFrame([dict(km=10, water_cm=0, rain_mm=0, vehicle="car")])
        fast = ml.get_models({"car": 50, "rickshaw": 25, "tractor": 18})["regressor"].predict(row)[0]
        slow = ml.get_models({"car": 20, "rickshaw": 25, "tractor": 18})["regressor"].predict(row)[0]
        self.assertGreater(slow, fast * 1.8)
