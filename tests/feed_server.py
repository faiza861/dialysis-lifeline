"""A tiny local web server for the sync tests (http or real https)."""
import ssl
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

FIXTURES = Path(__file__).parent / "fixtures"
CERT, KEY = FIXTURES / "test_cert.pem", FIXTURES / "test_key.pem"


class FeedServer:
    """Serves one response. Use as a context manager; .url is the address."""

    def __init__(self, body=b"[]", status=200, https=False, delay=0.0, redirect_to=None):
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                time.sleep(delay)
                if redirect_to:
                    self.send_response(302)
                    self.send_header("Location", redirect_to)
                    self.end_headers()
                    return
                self.send_response(status)
                self.send_header("Content-Length", str(len(outer.body)))
                self.end_headers()
                try:
                    self.wfile.write(outer.body)
                except (BrokenPipeError, ConnectionResetError):
                    pass                        # client stopped reading (size-limit test)

            def log_message(self, *args):       # keep test output quiet
                pass

        self.body = body if isinstance(body, bytes) else body.encode()
        self.https = https
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        if https:
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(CERT, KEY)
            self.server.socket = context.wrap_socket(self.server.socket, server_side=True)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    @property
    def url(self):
        return f"{'https' if self.https else 'http'}://127.0.0.1:{self.server.server_port}/feed.json"

    def client_context(self):
        """A client context that trusts ONLY the test certificate."""
        return ssl.create_default_context(cafile=str(CERT))

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()
