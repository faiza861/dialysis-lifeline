"""Road reports and online sync: validation, newest-wins, https, failure handling."""
import json
import socket
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from dialysis import config, sync
from dialysis.knowledge import build_facts, report_problem
from dialysis.reports import (apply_reports, check_report, merge_reports, road_keys_of,
                              validate_saved_reports)
from dialysis.storage import Storage
from dialysis.world import demo_world
from tests.feed_server import FeedServer

NOW = datetime(2026, 12, 5, 7, 0, tzinfo=timezone.utc)
WORLD = demo_world()
KEYS = road_keys_of(WORLD)


def report(a="V2", b="C1", status="blocked", ago_hours=0.0, **extra):
    when = NOW - timedelta(hours=ago_hours)
    return dict(a=a, b=b, status=status, reported_at=when.isoformat(), **extra)


class ReportValidation(unittest.TestCase):
    def bad(self, raw, text):
        with self.assertRaises(ValueError) as caught:
            check_report(raw, KEYS, NOW)
        self.assertIn(text, str(caught.exception))

    def test_good_report_is_normalised_to_utc(self):
        raw = report()
        raw["reported_at"] = "2026-12-05T11:30:00+05:00"
        self.assertEqual(check_report(raw, KEYS, NOW)["reported_at"], "2026-12-05T06:30:00+00:00")

    def test_z_suffix_is_accepted(self):
        raw = report()
        raw["reported_at"] = "2026-12-05T06:00:00Z"
        self.assertEqual(check_report(raw, KEYS, NOW)["status"], "blocked")

    def test_time_zone_is_required(self):
        raw = report()
        raw["reported_at"] = "2026-12-05T06:00:00"
        self.bad(raw, "time zone")

    def test_future_report_rejected_but_small_clock_skew_allowed(self):
        self.bad(report(ago_hours=-1), "future")
        check_report(report(ago_hours=-0.05), KEYS, NOW)          # 3 min ahead is OK

    def test_unknown_road_status_and_missing_fields(self):
        self.bad(report(a="V1", b="C2"), "no road")
        self.bad(report(status="flooded"), "status must be")
        self.bad({"a": "V2", "b": "C1"}, "missing")
        self.bad("nope", "object")
        self.bad(report(a=["V2"]), "place names")

    def test_water_depth_checks(self):
        self.assertEqual(check_report(report(water_cm=12), KEYS, NOW)["water_cm"], 12.0)
        for bad in (-1, 501, float("nan"), float("inf"), True, "12", None):
            self.bad(report(water_cm=bad), "water_cm")


class MergeRules(unittest.TestCase):
    def test_newest_report_wins(self):
        saved = {}
        merge_reports(saved, [report(status="blocked", ago_hours=2)], KEYS, NOW)
        merge_reports(saved, [report(status="open", ago_hours=1)], KEYS, NOW)
        self.assertEqual(saved["C1-V2"]["status"], "open")
        changed = merge_reports(saved, [report(status="blocked", ago_hours=5)], KEYS, NOW)
        self.assertEqual(changed, 0)                               # older one ignored
        self.assertEqual(saved["C1-V2"]["status"], "open")

    def test_one_bad_entry_rejects_the_whole_feed(self):
        saved = {}
        feed = [report(status="blocked"), report(a="V1", b="J1", status="nonsense")]
        with self.assertRaises(ValueError):
            merge_reports(saved, feed, KEYS, NOW)
        self.assertEqual(saved, {})                                # nothing was applied

    def test_feed_must_be_a_list(self):
        with self.assertRaises(ValueError):
            merge_reports({}, {"a": 1}, KEYS, NOW)


class AgeingRules(unittest.TestCase):
    def road_state(self, ago_hours, now_shift=0.0, status="open"):
        saved = {}
        merge_reports(saved, [report("V1", "J1", status, ago_hours)], KEYS, NOW)
        world = demo_world()
        apply_reports(world, saved, NOW + timedelta(hours=now_shift))
        return report_problem(build_facts(world), "J1-V1"), world

    def test_fresh_open_report_is_trusted(self):
        self.assertIsNone(self.road_state(1.0)[0])

    def test_report_becomes_untrusted_as_time_passes(self):
        self.assertIsNone(self.road_state(1.0, now_shift=1.9)[0])     # 2.9 h old
        self.assertIsNotNone(self.road_state(1.0, now_shift=2.5)[0])  # 3.5 h old

    def test_blocked_report_is_never_trusted(self):
        self.assertEqual(self.road_state(0.1, status="blocked")[0], "reported blocked")

    def test_report_replaces_built_in_age_and_records_time(self):
        _, world = self.road_state(1.0)
        road = next(r for r in world.roads if (r["a"], r["b"]) == ("V1", "J1"))
        self.assertEqual(road["hours_old"], 1.0)
        self.assertIsNotNone(road["reported_at"])

    def test_saved_reports_validate_even_if_old(self):
        saved = {"C1-V2": check_report(report(ago_hours=100), KEYS, NOW)}
        self.assertEqual(validate_saved_reports(saved, KEYS), saved)
        with self.assertRaises(ValueError):
            validate_saved_reports({"V1-J1": check_report(report(), KEYS, NOW)}, KEYS)


class UrlChecks(unittest.TestCase):
    def test_https_and_loopback_http_are_accepted(self):
        for url in ("https://example.org/feed.json", "http://127.0.0.1:8001/f.json",
                    "http://localhost/f.json"):
            self.assertEqual(sync.check_url(url), url)

    def test_everything_else_is_rejected(self):
        for url in ("http://example.org/feed.json",
                    "http://127.0.0.1.evil.invalid/feed.json",    # string-prefix trick
                    "http://localhost.evil.invalid/feed.json",
                    "ftp://example.org/feed.json", "file:///etc/passwd",
                    "https://user:pw@example.org/f.json", "https://", "", None, "example.org"):
            with self.assertRaises(ValueError, msg=url):
                sync.check_url(url)


class Download(unittest.TestCase):
    def test_plain_http_on_this_computer(self):
        with FeedServer(json.dumps([report()])) as srv:
            self.assertEqual(len(sync.download(srv.url)), 1)

    def test_real_https_with_a_trusted_certificate(self):
        with FeedServer(json.dumps([report()]), https=True) as srv:
            self.assertEqual(len(sync.download(srv.url, srv.client_context())), 1)

    def test_https_with_an_untrusted_certificate_is_refused(self):
        # no ssl_context -> default verification -> the self-signed cert must fail
        with FeedServer("[]", https=True) as srv:
            with self.assertRaises(sync.SyncUnavailable):
                sync.download(srv.url)

    def test_bad_feeds_are_rejected(self):
        for body, text in (("not json", "JSON"), ('{"a": 1}', "list"),
                           (b"\xff\xfe", "JSON"), ("[" + "1," * 60000 + "1]", "too large")):
            with FeedServer(body) as srv:
                with self.assertRaises(ValueError) as caught:
                    sync.download(srv.url)
                self.assertIn(text, str(caught.exception))

    def test_server_error_and_dead_server_and_timeout(self):
        with FeedServer("[]", status=500) as srv:
            with self.assertRaises(sync.SyncUnavailable):
                sync.download(srv.url)
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()                                                 # nothing listens here now
        with self.assertRaises(sync.SyncUnavailable):
            sync.download(f"http://127.0.0.1:{port}/x.json")
        with mock.patch.object(config, "SYNC_TIMEOUT_SECONDS", 0.3):
            with FeedServer("[]", delay=1.5) as srv:
                with self.assertRaises(sync.SyncUnavailable):
                    sync.download(srv.url)

    def test_redirect_to_plain_http_elsewhere_is_refused(self):
        with FeedServer("[]", redirect_to="http://example.org/feed.json") as srv:
            with self.assertRaises(ValueError):
                sync.download(srv.url)


class SyncNow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Storage(Path(self.tmp.name) / "data")
        self.saved_file = Path(self.tmp.name) / "data" / "reports.json"

    def tearDown(self):
        self.tmp.cleanup()

    def run_sync(self, url, **kw):
        return sync.sync_now(url, self.store, WORLD, now=datetime.now(timezone.utc), **kw)

    def fresh_feed(self, **kw):
        now = datetime.now(timezone.utc)
        return json.dumps([dict(a="V2", b="C1", status="blocked",
                                reported_at=now.isoformat(), **kw)])

    def test_success_saves_reports_and_remembers_the_attempt(self):
        with FeedServer(self.fresh_feed(), https=True) as srv:
            result = self.run_sync(srv.url, ssl_context=srv.client_context())
        self.assertTrue(result["ok"])
        self.assertEqual(result["changed"], 1)
        self.assertEqual(self.store.load_reports()["C1-V2"]["status"], "blocked")
        self.assertTrue(self.store.load_meta()["last_sync"]["ok"])

    def test_no_address_means_offline_mode_and_saved_data_is_kept(self):
        self.store.save_reports({})
        before = self.saved_file.read_bytes()
        result = self.run_sync(None)
        self.assertFalse(result["ok"])
        self.assertIn("Offline", result["message"])
        self.assertEqual(self.saved_file.read_bytes(), before)

    def seed_saved_report(self):
        old = check_report(dict(a="V1", b="J1", status="blocked",
                                reported_at=datetime.now(timezone.utc).isoformat()), KEYS)
        self.store.save_reports({"J1-V1": old})
        return self.saved_file.read_bytes()

    def test_failures_leave_saved_data_untouched(self):
        before = self.seed_saved_report()
        with FeedServer("[]", status=503) as srv:
            self.assertIn("Could not reach", self.run_sync(srv.url)["message"])
        with FeedServer("garbage") as srv:
            self.assertIn("rejected", self.run_sync(srv.url)["message"])
        with FeedServer("[]", https=True) as srv:                 # untrusted certificate
            self.assertFalse(self.run_sync(srv.url)["ok"])
        self.assertEqual(self.run_sync("http://example.org/f.json")["ok"], False)
        self.assertEqual(self.saved_file.read_bytes(), before)

    def test_feed_with_one_bad_entry_saves_nothing(self):
        before = self.seed_saved_report()
        good = json.loads(self.fresh_feed())[0]
        bad = dict(good, a="V1", b="J1", status="flooded")
        with FeedServer(json.dumps([good, bad])) as srv:
            result = self.run_sync(srv.url)
        self.assertFalse(result["ok"])
        self.assertEqual(self.saved_file.read_bytes(), before)

    def test_disk_failure_while_saving_keeps_old_data(self):
        before = self.seed_saved_report()
        with FeedServer(self.fresh_feed()) as srv:
            with mock.patch.object(self.store, "save_reports", side_effect=OSError("disk full")):
                result = self.run_sync(srv.url)
        self.assertFalse(result["ok"])
        self.assertIn("could not be saved", result["message"])
        self.assertEqual(self.saved_file.read_bytes(), before)

    def test_older_feed_does_not_overwrite_newer_saved_report(self):
        newer = datetime.now(timezone.utc)
        self.store.save_reports({"C1-V2": check_report(
            dict(a="V2", b="C1", status="open", reported_at=newer.isoformat()), KEYS)})
        stale_feed = json.dumps([dict(a="V2", b="C1", status="blocked",
                                      reported_at=(newer - timedelta(hours=1)).isoformat())])
        with FeedServer(stale_feed) as srv:
            result = self.run_sync(srv.url)
        self.assertTrue(result["ok"])
        self.assertEqual(result["changed"], 0)
        self.assertEqual(self.store.load_reports()["C1-V2"]["status"], "open")


if __name__ == "__main__":
    unittest.main()


class TieBreakTests(unittest.TestCase):
    def test_same_instant_keeps_the_more_cautious_report(self):
        from dialysis.reports import merge_reports, parse_time
        keys = {"J1-V1"}
        t = "2026-12-09T05:00:00+00:00"
        now = parse_time(t)
        reports = {}
        merge_reports(reports, [dict(a="V1", b="J1", status="open", reported_at=t)], keys, now)
        merge_reports(reports, [dict(a="V1", b="J1", status="blocked", reported_at=t)], keys, now)
        self.assertEqual(reports["J1-V1"]["status"], "blocked")
        # an open report with the same time stamp must not undo a block
        self.assertEqual(merge_reports(reports, [dict(a="V1", b="J1", status="open", reported_at=t)], keys, now), 0)
        self.assertEqual(reports["J1-V1"]["status"], "blocked")
        # a strictly newer open report does replace it
        later = "2026-12-09T05:01:00+00:00"
        merge_reports(reports, [dict(a="V1", b="J1", status="open", reported_at=later)], keys, parse_time(later))
        self.assertEqual(reports["J1-V1"]["status"], "open")
