"""Deployment: command-line safety checks and https for a local network."""
import http.client
import json
import ssl
import tempfile
import threading
import unittest
from pathlib import Path

import app
from dialysis.audit import AuditLog
from dialysis.auth import Sessions, UserStore
from dialysis.planner import Planner
from dialysis.region import TEMPLATE, parse_region
from dialysis.server import Security, make_server
from dialysis.storage import Storage

FIXTURES = Path(__file__).parent / "fixtures"
CERT, KEY = str(FIXTURES / "test_cert.pem"), str(FIXTURES / "test_key.pem")


class CommandLineTests(unittest.TestCase):
    def refuses(self, *args):
        with self.assertRaises(SystemExit) as ctx, tempfile.TemporaryDirectory() as d:
            app.main([*args, "--data-dir", d])
        self.assertNotEqual(ctx.exception.code, 0)
        return ctx.exception

    def test_network_use_needs_live_https_and_allowed_host(self):
        self.refuses("--host", "0.0.0.0")                                           # demo on a network
        self.refuses("--host", "0.0.0.0", "--live")                                 # no region
        self.refuses("--host", "0.0.0.0", "--live", "--region", "x.json")           # no https
        self.refuses("--host", "0.0.0.0", "--live", "--region", "x.json", "--cert", CERT, "--key", KEY)  # no allowed host
        self.refuses("--cert", CERT)                                                # key missing
        self.refuses("--sync-url", "http://example.com/feed.json")                  # plain http feed

    def test_live_needs_an_account_and_a_valid_region(self):
        with tempfile.TemporaryDirectory() as d:
            region = Path(d) / "r.json"
            region.write_text(json.dumps(TEMPLATE))
            with self.assertRaises(SystemExit) as ctx:
                app.main(["--live", "--region", str(region), "--data-dir", d])
            self.assertIn("manage_users.py add", str(ctx.exception))
            region.write_text("{broken")
            with self.assertRaises(SystemExit) as ctx:
                app.main(["--live", "--region", str(region), "--data-dir", d])
            self.assertIn("Region file problem", str(ctx.exception))

    def test_loopback_detection(self):
        for host in ("127.0.0.1", "localhost", "::1"):
            self.assertTrue(app.is_loopback(host))
        for host in ("0.0.0.0", "192.168.1.5", "clinic.lan"):
            self.assertFalse(app.is_loopback(host))


class HttpsTests(unittest.TestCase):
    def test_login_over_https_sets_secure_cookie_and_hsts(self):
        with tempfile.TemporaryDirectory() as d:
            UserStore(d).add("admin1", "admin", "a-good-passphrase")
            world, _ = parse_region(TEMPLATE)
            planner = Planner(Storage(d, world=world, live=True), region=world, live=True)
            security = Security(UserStore(d), Sessions(), AuditLog(d), secure_cookie=True)
            server = make_server(planner, "127.0.0.1", 0, quiet=True, security=security,
                                 ssl_context=app.build_ssl(CERT, KEY))
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                client_ctx = ssl.create_default_context(cafile=CERT)
                client_ctx.check_hostname = False          # the test certificate is for 'localhost'
                conn = http.client.HTTPSConnection("127.0.0.1", server.server_port, context=client_ctx, timeout=10)
                conn.request("POST", "/api/login", json.dumps(dict(username="admin1", password="a-good-passphrase")),
                             {"Content-Type": "application/json", "Host": f"127.0.0.1:{server.server_port}"})
                r = conn.getresponse(); r.read()
                self.assertEqual(r.status, 200)
                self.assertIn("Secure", r.getheader("Set-Cookie"))
                self.assertIn("max-age", r.getheader("Strict-Transport-Security"))
                # plain http to the https port gets no answer
                plain = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)
                with self.assertRaises(Exception):
                    plain.request("GET", "/healthz"); plain.getresponse().read()
            finally:
                server.shutdown(); server.server_close()


if __name__ == "__main__":
    unittest.main()
