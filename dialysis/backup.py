"""Automatic backups of the saved-data folder.

A backup is a time-stamped copy of the small JSON files in data/ (patients,
reports, approvals, centre status, users, audit log). The newest `keep` copies are
kept. Restoring is a deliberate manual step (backup_restore.py) so nobody
overwrites good data by accident; the current data is backed up first.
"""
import shutil
import time
from datetime import datetime
from pathlib import Path

FILES = ("patients.json", "reports.json", "approvals.json", "centres.json",
         "centre_profiles.json",
         "meta.json", "users.json", "audit.log")


class Backups:
    def __init__(self, data_dir, keep=48, min_gap_seconds=120, now=time.time):
        self.data = Path(data_dir)
        self.dir = self.data / "backups"
        self.keep, self.gap, self.now = keep, min_gap_seconds, now
        self._last = 0.0

    def make(self, label=""):
        """Copy the data files into a new folder. Returns its name, or None if nothing to copy."""
        files = [self.data / n for n in FILES if (self.data / n).exists()]
        if not files:
            return None
        name = datetime.fromtimestamp(self.now()).strftime("%Y%m%d-%H%M%S")
        if label:
            name += f"-{label}"
        target = self.dir / name
        n = 1
        while target.exists():
            n += 1
            target = self.dir / f"{name}-{n}"
        target.mkdir(parents=True)
        for f in files:
            shutil.copy2(f, target / f.name)
        self._last = self.now()
        self._prune()
        return target.name

    def maybe(self):
        """Called after every save: makes a backup at most once per min_gap_seconds."""
        if self.now() - self._last >= self.gap:
            try:
                self.make()
            except OSError:
                pass                      # a failed backup must never block saving

    def list(self):
        """Newest first (by creation order, not by name)."""
        if not self.dir.exists():
            return []
        found = [(p.stat().st_mtime_ns, p.name) for p in self.dir.iterdir() if p.is_dir()]
        return [name for _, name in sorted(found, reverse=True)]

    def restore(self, name):
        """Put a backup's files back. The current files are backed up first."""
        source = self.dir / name
        if "/" in name or "\\" in name or name.startswith(".") or not source.is_dir():
            raise ValueError(f"There is no backup called {name}.")
        self.make("before-restore")
        for f in FILES:
            if (source / f).exists():
                shutil.copy2(source / f, self.data / f)
            elif (self.data / f).exists() and f != "users.json":
                (self.data / f).unlink()

    def _prune(self):
        for old in self.list()[self.keep:]:
            shutil.rmtree(self.dir / old, ignore_errors=True)
