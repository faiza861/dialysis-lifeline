"""The logo, favicons and manifest are served with the right types; unknown paths are refused."""
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from dialysis.planner import Planner
from dialysis.server import make_server
from dialysis.storage import Storage


class StaticAssetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.server = make_server(Planner(Storage(Path(cls.tmp.name) / "data")), "127.0.0.1", 0, quiet=True)
        cls.port = cls.server.server_port
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.tmp.cleanup()

    def get(self, path):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{path}") as r:
                return r.status, r.headers.get("Content-Type", ""), r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers.get("Content-Type", ""), e.read()

    def test_icons_and_manifest(self):
        for path, kind in (("/static/logo.svg", "image/svg+xml"), ("/static/favicon-32.png", "image/png"),
                           ("/static/favicon-16.png", "image/png"), ("/static/apple-touch-icon.png", "image/png"),
                           ("/static/icon-512.png", "image/png"), ("/favicon.ico", "image/png")):
            status, ctype, body = self.get(path)
            self.assertEqual(status, 200, path)
            self.assertTrue(ctype.startswith(kind), (path, ctype))
            self.assertGreater(len(body), 100, path)
        status, ctype, body = self.get("/static/manifest.webmanifest")
        self.assertEqual(status, 200)
        self.assertIn(b"DialysisLifeline", body)

    def test_page_links_the_icon(self):
        _, _, body = self.get("/")
        self.assertIn(b"/static/logo.svg", body)
        self.assertIn(b"apple-touch-icon", body)

    def test_unknown_static_file_and_traversal_refused(self):
        self.assertEqual(self.get("/static/nothing.png")[0], 404)
        self.assertEqual(self.get("/static/../app.py")[0], 404)

    def test_state_includes_verification(self):
        import json
        _, _, body = self.get("/api/state")
        v = json.loads(body)["verification"]
        self.assertTrue(v["ok"])
        self.assertEqual(v["rules"], 10)


if __name__ == "__main__":
    unittest.main()
