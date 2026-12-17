"""Staff accounts, roles, login sessions and brute-force protection.

Standard library only: passwords are hashed with scrypt (hashlib.scrypt) with a
random salt per user and compared in constant time. Sessions live in memory, so
restarting the program logs everybody out (a safe default).

Roles (what each may do):
    viewer       see the plan, the map, reports (no export: records stay in the app)
    export       coordinator/doctor/admin only: download the plan CSV (audited)
    coordinator  + record/import/sync road reports, update centre status,
                   add and edit patients (but NOT the doctor-approval flag)
    doctor       + approve / withdraw plans, set the doctor-approval flag
    admin        + reset data, read the audit log, everything else

The browser hides buttons a role may not use, but the SERVER is what enforces it.
"""
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
from pathlib import Path

ROLES = ("viewer", "coordinator", "doctor", "admin")
PERMISSIONS = {
    "view": {"viewer", "coordinator", "doctor", "admin"},
    "export": {"coordinator", "doctor", "admin"},          # CSV download of patient plan
    "report": {"coordinator", "doctor", "admin"},         # road reports, centre status
    "patients": {"coordinator", "doctor", "admin"},       # add / edit / delete
    "early_flag": {"doctor", "admin"},                    # doctor approval for early sessions
    "approve": {"doctor", "admin"},
    "reset": {"admin"},
    "audit": {"admin"},
}
USERNAME = re.compile(r"^[a-z][a-z0-9._-]{2,31}$")
MIN_PASSWORD = 10
MAX_PASSWORD = 128
SCRYPT = dict(n=2 ** 14, r=8, p=1, dklen=32)

# brute-force protection
MAX_FAILURES = 5
LOCK_SECONDS = 15 * 60
IDLE_SECONDS = 30 * 60
ABSOLUTE_SECONDS = 12 * 3600


class AuthError(Exception):
    """Wrong username/password, locked account, or a bad password choice."""


def allowed(role, permission):
    return role in PERMISSIONS.get(permission, ())


def check_password_strength(password, username=""):
    if not isinstance(password, str):
        raise AuthError("The password must be text.")
    if len(password) < MIN_PASSWORD:
        raise AuthError(f"The password must have at least {MIN_PASSWORD} characters.")
    if len(password) > MAX_PASSWORD:
        raise AuthError(f"The password must have at most {MAX_PASSWORD} characters.")
    if username and username.lower() in password.lower():
        raise AuthError("The password must not contain the user name.")
    if len(set(password)) < 5:
        raise AuthError("The password is too repetitive.")


def hash_password(password, salt=None):
    salt = salt or os.urandom(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, **SCRYPT)
    return dict(salt=salt.hex(), hash=digest.hex())


def verify_password(password, record):
    try:
        salt = bytes.fromhex(record["salt"])
        expected = bytes.fromhex(record["hash"])
    except (KeyError, ValueError):
        return False
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, **SCRYPT)
    return hmac.compare_digest(digest, expected)


# a hash to check against when the user does not exist, so timing does not reveal it
_DUMMY = hash_password("dummy-password-for-timing")


class UserStore:
    """users.json in the data folder. Written atomically; never contains plain passwords."""

    def __init__(self, data_dir, now=time.time):
        self.path = Path(data_dir) / "users.json"
        self.now = now
        self.lock = threading.RLock()

    # -- file --
    def _load(self):
        if not self.path.exists():
            return {}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))["users"]
            if not isinstance(data, dict):
                raise ValueError("users must be an object")
            return data
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise AuthError(f"users.json is damaged ({error}). Restore it from a backup "
                            "or fix it by hand; the program will not start without it.") from None

    def _save(self, users):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_suffix(".tmp")
        temp.write_text(json.dumps(dict(users=users), indent=1), encoding="utf-8")
        os.replace(temp, self.path)
        try:
            os.chmod(self.path, 0o600)      # no effect on Windows, harmless
        except OSError:
            pass

    # -- management (used by manage_users.py) --
    def exists(self):
        return bool(self._load())

    def list(self):
        with self.lock:
            return [dict(username=u, role=r["role"], disabled=r.get("disabled", False),
                         locked=r.get("locked_until", 0) > self.now())
                    for u, r in sorted(self._load().items())]

    def add(self, username, role, password):
        with self.lock:
            if not isinstance(username, str) or not USERNAME.match(username):
                raise AuthError("User names are 3-32 characters: lower-case letters, digits, . _ -")
            if role not in ROLES:
                raise AuthError(f"The role must be one of: {', '.join(ROLES)}.")
            check_password_strength(password, username)
            users = self._load()
            if username in users:
                raise AuthError(f"User {username} already exists.")
            users[username] = dict(role=role, **hash_password(password),
                                   created=int(self.now()), failures=[], locked_until=0)
            self._save(users)

    def set_password(self, username, password):
        with self.lock:
            users = self._load()
            if username not in users:
                raise AuthError(f"There is no user {username}.")
            check_password_strength(password, username)
            users[username].update(hash_password(password), failures=[], locked_until=0)
            self._save(users)

    def set_disabled(self, username, disabled):
        with self.lock:
            users = self._load()
            if username not in users:
                raise AuthError(f"There is no user {username}.")
            if disabled and users[username]["role"] == "admin" and sum(
                    1 for r in users.values()
                    if r["role"] == "admin" and not r.get("disabled")) <= 1:
                raise AuthError("You cannot disable the last active admin.")
            users[username]["disabled"] = bool(disabled)
            self._save(users)

    def set_role(self, username, role):
        with self.lock:
            users = self._load()
            if username not in users:
                raise AuthError(f"There is no user {username}.")
            if role not in ROLES:
                raise AuthError(f"The role must be one of: {', '.join(ROLES)}.")
            if users[username]["role"] == "admin" and role != "admin" and sum(
                    1 for r in users.values()
                    if r["role"] == "admin" and not r.get("disabled")) <= 1:
                raise AuthError("You cannot demote the last active admin.")
            users[username]["role"] = role
            self._save(users)

    # -- login --
    def authenticate(self, username, password):
        """Return (username, role) or raise AuthError with ONE generic message.

        The message never says whether the user exists. Five wrong passwords lock
        the account for 15 minutes (this also slows down guessing).
        """
        generic = AuthError("Wrong user name or password.")
        with self.lock:
            users = self._load()
            record = users.get(username) if isinstance(username, str) else None
            now = self.now()
            if record is None or not isinstance(password, str) or len(password) > MAX_PASSWORD:
                verify_password("x", _DUMMY)
                raise generic
            if record.get("locked_until", 0) > now:
                minutes = int((record["locked_until"] - now) // 60) + 1
                raise AuthError(f"This account is locked for about {minutes} more minute(s) "
                                "after too many wrong passwords.")
            if record.get("disabled") or not verify_password(password, record):
                if not record.get("disabled"):
                    fails = [t for t in record.get("failures", []) if now - t < LOCK_SECONDS]
                    fails.append(now)
                    record["failures"] = fails
                    if len(fails) >= MAX_FAILURES:
                        record.update(locked_until=now + LOCK_SECONDS, failures=[])
                    self._save(users)
                raise generic
            if record.get("failures") or record.get("locked_until"):
                record.update(failures=[], locked_until=0)
                self._save(users)
            return username, record["role"]


class Sessions:
    """Random session tokens kept in memory with idle and absolute time limits."""

    def __init__(self, now=time.time, idle=IDLE_SECONDS, absolute=ABSOLUTE_SECONDS):
        self.now, self.idle, self.absolute = now, idle, absolute
        self._items = {}
        self.lock = threading.Lock()

    def create(self, username, role):
        token = secrets.token_urlsafe(32)
        t = self.now()
        with self.lock:
            self._items[token] = dict(user=username, role=role, born=t, seen=t)
        return token

    def get(self, token, touch=True):
        """The session for this token, or None.

        touch=True counts the request as activity (restarts the idle timer). Automatic
        background refreshes use touch=False, so a screen left open and unattended
        still logs out after the idle time.
        """
        if not token:
            return None
        with self.lock:
            item = self._items.get(token)
            t = self.now()
            if item is None:
                return None
            if t - item["seen"] > self.idle or t - item["born"] > self.absolute:
                del self._items[token]
                return None
            if touch:
                item["seen"] = t
            return dict(item)

    def destroy(self, token):
        with self.lock:
            self._items.pop(token, None)

    def destroy_user(self, username):
        with self.lock:
            for token in [k for k, v in self._items.items() if v["user"] == username]:
                del self._items[token]
