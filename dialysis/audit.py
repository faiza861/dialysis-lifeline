"""Append-only audit log: who did what, and when.

Each line is a JSON record that contains the SHA-256 hash of the previous line.
If someone edits or deletes a line afterwards, verify() finds the first broken
link. This is tamper-EVIDENT, not tamper-proof: a person with full access to the
folder could rebuild the whole file. Keep copies of backups somewhere else.

Records hold patient IDs only, never medical details, passwords or tokens.
"""
import hashlib
import json
import threading
from datetime import datetime, timezone
from pathlib import Path

GENESIS = "0" * 64


class AuditLog:
    def __init__(self, data_dir, now=lambda: datetime.now(timezone.utc)):
        self.path = Path(data_dir) / "audit.log"
        self.now = now
        self.lock = threading.Lock()

    @staticmethod
    def _digest(prev, body):
        return hashlib.sha256((prev + body).encode("utf-8")).hexdigest()

    def _last_hash(self):
        if not self.path.exists():
            return GENESIS
        last = GENESIS
        with self.path.open("r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    try:
                        last = json.loads(line)["hash"]
                    except (ValueError, KeyError):
                        pass
        return last

    def write(self, user, role, action, target="", detail="", ip=""):
        with self.lock:
            body = json.dumps(dict(time=self.now().isoformat(timespec="seconds"), user=user,
                                   role=role, action=action, target=str(target)[:80],
                                   detail=str(detail)[:200], ip=ip), sort_keys=True)
            prev = self._last_hash()
            record = dict(json.loads(body), prev=prev, hash=self._digest(prev, body))
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(record, sort_keys=True) + "\n")
                f.flush()

    def read(self, limit=200):
        """Newest records first."""
        if not self.path.exists():
            return []
        rows = []
        with self.path.open("r", encoding="utf-8") as f:
            for line in f:
                try:
                    rows.append(json.loads(line))
                except ValueError:
                    rows.append(dict(time="?", user="?", role="?", action="UNREADABLE LINE",
                                     target="", detail="", ip=""))
        return rows[-limit:][::-1]

    def verify(self):
        """Return (ok, number_of_records, message)."""
        if not self.path.exists():
            return True, 0, "No audit log yet."
        prev, count = GENESIS, 0
        with self.path.open("r", encoding="utf-8") as f:
            for number, line in enumerate(f, 1):
                if not line.strip():
                    continue
                try:
                    record = json.loads(line)
                    claimed = record.pop("hash")
                    link = record.pop("prev")
                except (ValueError, KeyError):
                    return False, count, f"Line {number} is damaged."
                body = json.dumps(record, sort_keys=True)
                if link != prev or self._digest(prev, body) != claimed:
                    return False, count, f"The chain breaks at line {number}: the log was changed."
                prev, count = claimed, count + 1
        return True, count, f"{count} record(s), chain intact."
