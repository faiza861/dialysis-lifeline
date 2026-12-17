"""The local web server (Python's built-in http.server, no frameworks).

    GET    /                       the page
    GET    /static/<file>          style.css, app.js
    GET    /api/state              everything the dashboard shows
    GET    /api/compare?patient=P01  method comparison (A*/UCS/greedy, backtracking/GA)
    GET    /api/plan.csv           the plan as a CSV download
    GET    /api/results            saved V2 simulation results (read-only, from results/)
    POST   /api/patients           add a patient
    PUT    /api/patients/<id>      edit a patient
    DELETE /api/patients/<id>      remove a patient
    POST   /api/reports            record one road report (staff)
    POST   /api/reports/import     import an Excel/CSV/JSON file of road reports
    POST   /api/sync               download road reports from the sync address
    POST   /api/approve            approve one suggestion
    POST   /api/approve-all        approve all current suggestions
    POST   /api/unapprove          withdraw one approval
    POST   /api/reset              restore the fictional demo data

    GET    /healthz                small "is it running" check (no data, no login)
    GET    /api/me                 who is logged in, their role and permissions
    POST   /api/login, /api/logout, /api/password
    GET    /api/audit              admin only: the audit log and whether its chain is intact
    POST   /api/centres            update a centre's power / water / machines out of service
    POST   /api/patients/import    import patient registry Excel/CSV (all-or-nothing)
    POST   /api/centres/import     import centre data Excel/CSV (all-or-nothing)
    POST   /api/centres/profile    feed centre name/area/machines
    GET    /api/patients-template.xlsx|.csv, /api/centres-template.xlsx|.csv

Login is required when the server is started with accounts (live mode). Without
accounts (demo mode, fictional data, this computer only) nobody has to log in.

Every changing request must be JSON ("Content-Type: application/json"). A web
page on another site cannot send that without the browser first asking
permission, which this server never gives, so other sites cannot change data.
The server listens on 127.0.0.1 only and checks the Host header too.
"""
import base64
import binascii
import json
import re
import ssl
import sys
import time
import traceback
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from . import config
from .auth import AuthError, allowed
from .planner import Conflict, NotFound
from .validation import ValidationError

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
# only these files can be requested; no path from the browser touches the disk
STATIC_FILES = {"/": ("index.html", "text/html"),
                "/static/style.css": ("style.css", "text/css"),
                "/static/app.js": ("app.js", "text/javascript"),
                "/static/logo.svg": ("logo.svg", "image/svg+xml"),
                "/static/favicon-16.png": ("favicon-16.png", "image/png"),
                "/static/favicon-32.png": ("favicon-32.png", "image/png"),
                "/favicon.ico": ("favicon-32.png", "image/png"),
                "/static/apple-touch-icon.png": ("apple-touch-icon.png", "image/png"),
                "/static/icon-192.png": ("icon-192.png", "image/png"),
                "/static/icon-512.png": ("icon-512.png", "image/png"),
                "/static/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json")}
PATIENT_PATH = re.compile(r"^/api/patients/([A-Z]\d{2,4})$")


class HttpError(Exception):
    def __init__(self, code, message, **extra):
        super().__init__(message)
        self.code, self.message, self.extra = code, message, extra


class QuietServer(ThreadingHTTPServer):
    """Ignores the harmless noise of clients that hang up or speak plain http to https."""
    daemon_threads = True

    def handle_error(self, request, client_address):
        if isinstance(sys.exc_info()[1], (ssl.SSLError, ConnectionError, TimeoutError)):
            return
        super().handle_error(request, client_address)


RESULTS_DIR = Path(__file__).resolve().parent.parent / "results"
RESULT_FILES = ("run_info", "calibration", "e1_staleness", "e2_search", "e3_policies")


def load_results(results_dir):
    """Newest saved experiment run, or None. Only fixed file names are ever read."""
    results_dir = Path(results_dir)
    try:
        name = (results_dir / "latest.txt").read_text(encoding="utf-8").strip()
        if not re.fullmatch(r"run_[0-9A-Za-z_]+", name):
            return None
        out = {"run": name}
        for key in RESULT_FILES:
            path = results_dir / name / f"{key}.json"
            if path.exists():
                out[key] = json.loads(path.read_text(encoding="utf-8"))
        return out if "e3_policies" in out else None
    except (OSError, ValueError):
        return None


# which permission each changing route needs
NEEDS = {("POST", "/api/patients"): "patients", ("POST", "/api/reports"): "report",
         ("POST", "/api/reports/import"): "report", ("POST", "/api/sync"): "report",
         ("POST", "/api/centres"): "report", ("POST", "/api/approve"): "approve",
         ("POST", "/api/patients/import"): "patients",
         ("POST", "/api/centres/import"): "report",
         ("POST", "/api/centres/profile"): "report",
         ("POST", "/api/approve-all"): "approve", ("POST", "/api/unapprove"): "approve",
         ("POST", "/api/reset"): "reset"}
PUBLIC_API = {"/api/login", "/api/me"}
COOKIE = "dl_session"


class Security:
    """Everything the server needs to run with logins (live mode)."""

    def __init__(self, users, sessions, audit, secure_cookie=False, ip_limit=20):
        self.users, self.sessions, self.audit = users, sessions, audit
        self.secure_cookie, self.ip_limit = secure_cookie, ip_limit
        self.ip_failures = {}

    def ip_blocked(self, ip, now):
        recent = [t for t in self.ip_failures.get(ip, []) if now - t < 600]
        self.ip_failures[ip] = recent
        return len(recent) >= self.ip_limit

    def ip_failed(self, ip, now):
        self.ip_failures.setdefault(ip, []).append(now)


def make_server(planner, host=config.HOST, port=config.PORT, quiet=False,
                results_dir=RESULTS_DIR, security=None, ssl_context=None, allowed_hosts=()):
    """Build (but do not start) the server. port=0 picks a free port (tests)."""

    class Handler(BaseHTTPRequestHandler):
        timeout = 30                    # a stalled client cannot hold a thread forever
        server_version = "DialysisLifeline"
        sys_version = ""

        # ------------------------------------------------------ plumbing ----
        def send(self, code, body, content_type, extra_headers=()):
            raw = body if isinstance(body, bytes) else body.encode("utf-8")
            self.send_response(code)
            text = content_type.startswith("text/") or "json" in content_type or "javascript" in content_type \
                or content_type.endswith("+xml")
            self.send_header("Content-Type", f"{content_type}; charset=utf-8" if text else content_type)
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy",
                             "default-src 'self'; img-src 'self' data:; "
                             "frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
            self.send_header("Cross-Origin-Opener-Policy", "same-origin")
            if ssl_context is not None:
                self.send_header("Strict-Transport-Security", "max-age=31536000")
            for key, value in extra_headers:
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(raw)

        def send_json(self, code, payload):
            self.send(code, json.dumps(payload), "application/json")

        def check_host(self):
            """Refuse requests whose Host header is not this computer (DNS rebinding)."""
            host_header = (self.headers.get("Host") or "").lower()
            port = self.server.server_port
            names = {"127.0.0.1", "localhost"} | {h.lower() for h in allowed_hosts}
            name, _, given_port = host_header.rpartition(":") if ":" in host_header \
                else (host_header, "", "")
            if given_port and not given_port.isdigit():
                raise HttpError(403, "Bad Host header.")
            if name not in names or (given_port and int(given_port) not in (port, 80, 443)):
                raise HttpError(403, "This server does not answer requests for that address.")

        def client_ip(self):
            return self.client_address[0]

        def identity(self):
            """Who is making this request? In demo mode: a fixed local admin."""
            if security is None:
                return dict(user="demo", role="admin")
            cookies = self.headers.get("Cookie") or ""
            token = next((c.split("=", 1)[1] for c in (x.strip() for x in cookies.split(";"))
                          if c.startswith(COOKIE + "=")), None)
            # the page's automatic refresh sends X-Background: it is not user activity
            return security.sessions.get(token, touch=self.headers.get("X-Background") != "1")

        def check_origin(self):
            """A changing request from a web page on another site is refused."""
            origin = self.headers.get("Origin")
            if origin and origin != "null":
                if urlsplit(origin).netloc.lower() != (self.headers.get("Host") or "").lower():
                    raise HttpError(403, "Request refused: it came from another web site.")
            elif origin == "null":
                raise HttpError(403, "Request refused: it came from another web site.")

        def audit(self, who, action, target="", detail=""):
            if security is not None:
                security.audit.write(who["user"] if who else "-", who["role"] if who else "-",
                                     action, target, detail, self.client_ip())

        def read_json(self, limit=None):
            if (self.headers.get("Content-Type") or "").split(";")[0].strip() != "application/json":
                raise HttpError(415, "Requests must be sent as JSON.")
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                raise HttpError(400, "Bad Content-Length header.") from None
            if length > (limit or config.MAX_REQUEST_BYTES):
                raise HttpError(413, "The request is too large.")
            raw = self.rfile.read(length) if length else b"{}"
            try:
                return json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                raise HttpError(400, "The request body is not valid JSON.") from None

        def handle_request(self, method):
            try:
                self.check_host()
                url = urlsplit(self.path)
                if method != "GET":
                    self.check_origin()
                who = self.identity()
                is_api = url.path.startswith("/api/")
                if is_api and who is None and url.path not in PUBLIC_API:
                    raise HttpError(401, "Please log in.", login_required=True)
                if method == "GET":
                    self.route_get(url, who)
                else:
                    self.route_change(method, url.path, self.read_json(
                        config.MAX_IMPORT_REQUEST_BYTES
                        if url.path.endswith("/import") else None), who)
            except AuthError as error:
                self.send_json(400, dict(error=str(error)))
            except HttpError as error:
                self.send_json(error.code, dict(error=error.message, **error.extra))
            except ValidationError as error:
                self.send_json(400, dict(error=str(error), fields=error.fields))
            except NotFound as error:
                self.send_json(404, dict(error=str(error)))
            except Conflict as error:
                self.send_json(409, dict(error=str(error)))
            except ValueError as error:                 # bad report, bad feed, ...
                self.send_json(400, dict(error=str(error)))
            except Exception:                           # a bug: log it, don't leak it
                traceback.print_exc(file=sys.stderr)
                self.send_json(500, dict(
                    error="Something went wrong inside the planner. "
                          "Details were written to the terminal window."))

        do_GET = lambda self: self.handle_request("GET")
        do_POST = lambda self: self.handle_request("POST")
        do_PUT = lambda self: self.handle_request("PUT")
        do_DELETE = lambda self: self.handle_request("DELETE")

        def log_message(self, fmt, *args):
            if quiet:
                return
            # never write query strings to the log: they can carry patient codes
            text = fmt % args
            text = re.sub(r"(\?[^ \"]*)", "", text)
            sys.stderr.write("%s %s\n" % (self.log_date_time_string(), text))

        # ---------------------------------------------------------- GET ----
        def require(self, who, permission):
            if not allowed(who["role"], permission):
                raise HttpError(403, "Your role is not allowed to do this.")

        def masked(self, who):
            """Live viewers never receive home address/landmark/phone number."""
            return security is not None and who and who["role"] == "viewer"

        def state_for(self, who):
            return planner.plan(mask_private=self.masked(who))

        def route_get(self, url, who):
            if url.path == "/healthz":
                return self.send_json(200, dict(ok=True))
            if url.path == "/api/me":
                return self.send_json(200, self.me(who))
            if url.path == "/api/audit":
                self.require(who, "audit")
                self.audit(who, "audit_read")
                ok, count, message = security.audit.verify() if security else (True, 0, "")
                rows = security.audit.read(300) if security else []
                return self.send_json(200, dict(records=rows, intact=ok, count=count,
                                                message=message))
            if url.path in STATIC_FILES:
                name, kind = STATIC_FILES[url.path]
                self.send(200, (STATIC_DIR / name).read_bytes(), kind)
            elif url.path == "/api/state":
                self.require(who, "view")
                if self.headers.get("X-Background") != "1":
                    self.audit(who, "plan_view",
                               detail="address masked (viewer)" if self.masked(who)
                               else "authorised role; address fields included")
                self.send_json(200, self.state_for(who))
            elif url.path == "/api/compare":
                self.require(who, "view")
                pid = (parse_qs(url.query).get("patient") or [None])[0]
                self.send_json(200, planner.compare(pid))
            elif url.path == "/api/results":
                self.require(who, "view")
                data = load_results(results_dir)
                if data is None:
                    raise HttpError(404, "No saved simulation results yet. Run: python run_experiments.py")
                self.send_json(200, data)
            elif url.path in ("/api/road-reports-template.xlsx",
                              "/api/road-reports-template.csv",
                              "/api/patients-template.xlsx",
                              "/api/patients-template.csv",
                              "/api/centres-template.xlsx",
                              "/api/centres-template.csv"):
                # Patient template contains current registry rows: authorised
                # roles only (never viewer). Road/centre templates: no patient data.
                if "patients-template" in url.path:
                    self.require(who, "patients")
                    self.audit(who, "patients_template_download")
                else:
                    self.require(who, "view")
                kind = url.path.rsplit(".", 1)[1]
                if "patients-template" in url.path:
                    data, fname = planner.patient_template(kind), "patients_template"
                elif "centres-template" in url.path:
                    data, fname = planner.centre_template(kind), "centres_template"
                else:
                    data, fname = planner.road_template(kind), "road_reports_template"
                self.send(200, data,
                          "application/vnd.openxmlformats-officedocument."
                          "spreadsheetml.sheet" if kind == "xlsx" else "text/csv",
                          [("Content-Disposition",
                            f'attachment; filename="{fname}.{kind}"')])
            elif url.path == "/api/plan.csv":
                self.require(who, "export")   # least privilege: viewers cannot take records out
                self.audit(who, "export_csv")
                stamp = datetime.now().strftime("%Y%m%d_%H%M")
                self.send(200, planner.csv(), "text/csv", [(
                    "Content-Disposition",
                    f'attachment; filename="dialysis_plan_FICTIONAL_{stamp}.csv"')])
            else:
                raise HttpError(404, "Not found.")

        # ------------------------------------------- POST / PUT / DELETE ----
        def me(self, who):
            if who is None:
                return dict(authenticated=False, live=security is not None,
                            setup_needed=False)
            perms = sorted(k for k in ("view", "export", "report", "patients", "early_flag", "approve",
                                       "reset", "audit") if allowed(who["role"], k))
            return dict(authenticated=True, live=security is not None, user=who["user"],
                        role=who["role"], permissions=perms)

        def route_change(self, method, path, body, who):
            def done(message):
                self.send_json(200, dict(message=message, state=self.state_for(who)))

            # ---- accounts ----
            if method == "POST" and path == "/api/login":
                return self.login(body)
            if method == "POST" and path == "/api/logout":
                if security and who:
                    self.audit(who, "logout")
                    security.sessions.destroy(self.session_token())
                return self.send_json(200, dict(ok=True), )
            if method == "POST" and path == "/api/password":
                return self.change_password(body, who)
            needed = NEEDS.get((method, path)) or (
                "patients" if PATIENT_PATH.match(path) and method in ("PUT", "DELETE") else None)
            if needed:
                self.require(who, needed)

            match = PATIENT_PATH.match(path)
            if match and method == "PUT":
                pid = match.group(1)
                self.check_early_flag(who, body, planner.patient(pid))
                planner.update_patient(pid, body)
                self.audit(who, "patient_update", pid)
                return done(f"Patient {pid} saved. Any earlier approval was cleared.")
            if match and method == "DELETE":
                planner.delete_patient(match.group(1))
                self.audit(who, "patient_delete", match.group(1))
                return done(f"Patient {match.group(1)} removed.")
            if method != "POST":
                raise HttpError(405, "Method not allowed.")
            if path == "/api/patients":
                self.check_early_flag(who, body, None)
                clean = planner.add_patient(body)
                self.audit(who, "patient_add", clean["id"])
                return done(f"Patient {clean['id']} added.")
            if path == "/api/reports":
                self.need(body, "a", "b", "status")
                planner.record_report(body["a"], body["b"], body["status"], body.get("water_cm"))
                self.audit(who, "road_report", f"{body['a']}-{body['b']}", body["status"])
                return done(f"Road report {body['a']}-{body['b']} recorded.")
            if path == "/api/reports/import":
                if isinstance(body, dict) and "content_base64" in body:
                    try:
                        data = base64.b64decode(body["content_base64"], validate=True)
                    except (binascii.Error, ValueError, TypeError):
                        raise HttpError(400, "That file could not be read.") from None
                    filename = str(body.get("filename") or "")
                    count, changed = planner.import_file(filename, data)
                    kind = filename.rsplit(".", 1)[-1].lower() if "." in filename else "file"
                else:
                    feed = body.get("reports") if isinstance(body, dict) else body
                    changed = planner.import_reports(feed)
                    count, kind = (len(feed) if isinstance(feed, list) else changed), "json"
                self.audit(who, "reports_import",
                           detail=f"{kind}: {count} reports, {changed} roads changed")
                return done(f"{count} road reports imported, {changed} roads changed.")
            if path == "/api/sync":
                result = planner.sync()
                self.audit(who, "sync", detail="ok" if result["ok"] else "failed")
                return self.send_json(200, dict(message=result["message"], ok=result["ok"],
                                                state=self.state_for(who)))
            if path == "/api/centres":
                self.need(body, "centre", "power", "water")
                planner.set_centre_status(body["centre"], body["power"], body["water"],
                                          body.get("machines_down", []))
                self.audit(who, "centre_status", body["centre"],
                           f"power={body['power']} water={body['water']} "
                           f"down={body.get('machines_down', [])}")
                return done(f"Status of {body['centre']} saved.")
            if path in ("/api/patients/import", "/api/centres/import"):
                if not (isinstance(body, dict) and "content_base64" in body):
                    raise HttpError(400, "Please choose an Excel (.xlsx) or CSV file.")
                try:
                    data = base64.b64decode(body["content_base64"], validate=True)
                except (binascii.Error, ValueError, TypeError):
                    raise HttpError(400, "That file could not be read.") from None
                filename = str(body.get("filename") or "")
                if path == "/api/patients/import":
                    count = planner.import_patients_file(filename, data)
                    self.audit(who, "patients_import",
                               detail=f"{count} patients (values not logged)")
                    return done(f"{count} patients imported. Existing codes were updated.")
                count = planner.import_centres_file(filename, data)
                self.audit(who, "centres_import", detail=f"{count} centres")
                return done(f"{count} centres imported.")
            if path == "/api/centres/profile":
                self.need(body, "centre", "name", "area", "machines")
                planner.set_centre_profile(body["centre"], body["name"],
                                           body["area"], body["machines"])
                self.audit(who, "centre_profile", body["centre"],
                           f"{len(body['machines'])} machines")
                return done(f"Centre {body['centre']} data saved.")
            if path == "/api/approve":
                self.need(body, "patient", "centre", "machine", "start")
                planner.approve(body["patient"], body["centre"], body["machine"], body["start"])
                self.audit(who, "approve", body["patient"], f"{body['centre']} {body['machine']} {body['start']}")
                return done(f"Patient {body['patient']} approved.")
            if path == "/api/approve-all":
                self.need(body, "plan_id")
                count = planner.approve_all(body["plan_id"])
                self.audit(who, "approve_all", detail=f"{count} approved")
                return done(f"{count} suggestion(s) approved.")
            if path == "/api/unapprove":
                self.need(body, "patient")
                planner.unapprove(body["patient"])
                self.audit(who, "unapprove", body["patient"])
                return done(f"Approval for {body['patient']} withdrawn.")
            if path == "/api/reset":
                if security is not None and (not isinstance(body, dict) or body.get("confirm") != "RESET"):
                    raise HttpError(400, 'To delete all saved data, send confirm: "RESET".')
                self.audit(who, "reset")
                planner.reset()
                return done("Saved patients, reports, approvals and centre status were deleted.")
            raise HttpError(404, "Not found.")

        # ---------------------------------------------------- accounts ----
        def session_token(self):
            for part in (self.headers.get("Cookie") or "").split(";"):
                part = part.strip()
                if part.startswith(COOKIE + "="):
                    return part.split("=", 1)[1]
            return None

        def cookie(self, token, max_age):
            flags = f"{COOKIE}={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age={max_age}"
            return ("Set-Cookie", flags + ("; Secure" if security.secure_cookie else ""))

        def login(self, body):
            if security is None:
                raise HttpError(400, "This server runs in demo mode: no login is needed.")
            self.need(body, "username", "password")
            ip, now = self.client_ip(), time.time()
            if security.ip_blocked(ip, now):
                raise HttpError(429, "Too many failed log-in attempts from this computer. "
                                     "Wait ten minutes and try again.")
            try:
                user, role = security.users.authenticate(body["username"], body["password"])
            except AuthError as error:
                security.ip_failed(ip, now)
                security.audit.write(str(body["username"])[:32] if isinstance(body["username"], str) else "?",
                                     "-", "login_failed", ip=ip)
                raise HttpError(401, str(error)) from None
            token = security.sessions.create(user, role)
            security.audit.write(user, role, "login", ip=ip)
            who = dict(user=user, role=role)
            self.send(200, json.dumps(dict(ok=True, **self.me(who))), "application/json",
                      [self.cookie(token, 12 * 3600)])

        def change_password(self, body, who):
            if security is None:
                raise HttpError(400, "There are no accounts in demo mode.")
            self.need(body, "current", "new")
            try:
                security.users.authenticate(who["user"], body["current"])
            except AuthError:
                raise HttpError(400, "The current password is wrong.") from None
            security.users.set_password(who["user"], body["new"])
            security.sessions.destroy_user(who["user"])       # everybody must log in again
            self.audit(who, "password_change")
            self.send(200, json.dumps(dict(ok=True)), "application/json", [self.cookie("", 0)])

        def check_early_flag(self, who, body, existing):
            """Only a doctor may set the 'doctor approved an earlier session' flag."""
            if allowed(who["role"], "early_flag") or not isinstance(body, dict):
                return
            wanted = bool(body.get("early_ok"))
            was = bool(existing["early_ok"]) if existing else False
            if wanted != was:
                raise HttpError(403, "Only a doctor can change the doctor-approval flag "
                                     "for early sessions.")

        @staticmethod
        def need(body, *names):
            if not isinstance(body, dict):
                raise HttpError(400, "The request must be a JSON object.")
            missing = [n for n in names if n not in body]
            if missing:
                raise HttpError(400, f"Missing: {', '.join(missing)}.")

    server = QuietServer((host, port), Handler)
    if ssl_context is not None:
        server.socket = ssl_context.wrap_socket(server.socket, server_side=True,
                                                do_handshake_on_connect=False)
    return server
