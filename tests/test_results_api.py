"""GET /api/results reads saved V2 results safely."""
import json
import tempfile
import threading
import unittest
from pathlib import Path

from dialysis.planner import Planner
from dialysis.server import load_results, make_server
from dialysis.storage import Storage
from tests.test_server import ServerCase


class LoadResultsTests(unittest.TestCase):
    def test_missing_or_broken_results_give_none(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(load_results(d))
            (Path(d) / "latest.txt").write_text("../../etc", encoding="utf-8")
            self.assertIsNone(load_results(d))                     # path traversal refused
            (Path(d) / "latest.txt").write_text("run_x", encoding="utf-8")
            self.assertIsNone(load_results(d))                     # folder missing
            (Path(d) / "run_x").mkdir()
            (Path(d) / "run_x" / "e3_policies.json").write_text("{broken", encoding="utf-8")
            self.assertIsNone(load_results(d))                     # corrupt JSON

    def test_valid_run_is_loaded(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "latest.txt").write_text("run_x", encoding="utf-8")
            (Path(d) / "run_x").mkdir()
            (Path(d) / "run_x" / "e3_policies.json").write_text('{"summary": {}}', encoding="utf-8")
            self.assertEqual(load_results(d)["run"], "run_x")


class ResultsEndpointTests(ServerCase):
    @classmethod
    def setUpClass(cls):
        cls.empty = tempfile.TemporaryDirectory()
        cls.tmp = tempfile.TemporaryDirectory()
        cls.planner = Planner(Storage(Path(cls.tmp.name) / "data"))
        cls.server = make_server(cls.planner, "127.0.0.1", 0, quiet=True, results_dir=cls.empty.name)
        cls.port = cls.server.server_port
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    def test_404_with_helpful_message_when_nothing_saved(self):
        status, body, _ = self.call("GET", "/api/results")
        self.assertEqual(status, 404)
        self.assertIn("run_experiments.py", body["error"])


if __name__ == "__main__":
    unittest.main()
