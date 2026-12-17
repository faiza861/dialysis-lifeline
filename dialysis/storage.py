"""Local storage: plain JSON files in the data/ folder.

Why this works offline: nothing here touches the network.

Why write to a temporary file first? If the program or computer stops in the
middle of a write, the old file is still complete. os.replace() swaps the
files in one step.

If a saved file is damaged, it is renamed to name.corrupt-<time> (never
deleted) and the program starts from defaults and tells the user.
"""
import json
import os
from datetime import datetime
from pathlib import Path

from . import config
from .reports import road_keys_of, validate_saved_reports
from .validation import ValidationError, validate_patient_list
from .world import demo_patients, demo_world


class Storage:
    def __init__(self, data_dir, world=None, live=False, backups=None):
        self.dir = Path(data_dir)
        self.warnings = []            # shown on the dashboard
        self.live = live              # live: start with NO patients (never the demo ones)
        self.backups = backups        # optional Backups object, called after each save
        self._world = world or demo_world()    # used only to know valid roads and villages

    # ---------------------------------------------------------- helpers ----
    def _path(self, name):
        return self.dir / f"{name}.json"

    def _write(self, name, payload):
        self.dir.mkdir(parents=True, exist_ok=True)
        body = dict(notice=config.LIVE_NOTICE if self.live else config.DATA_NOTICE, **payload)
        temp = self._path(name).with_suffix(".tmp")
        temp.write_text(json.dumps(body, indent=1), encoding="utf-8")
        os.replace(temp, self._path(name))             # never leaves half a file
        if self.backups:
            self.backups.maybe()

    def _read(self, name, key):
        """Return the saved value for `key`, or None if there is no file."""
        path = self._path(name)
        if not path.exists():
            return None
        try:
            return json.loads(path.read_text(encoding="utf-8"))[key]
        except (OSError, ValueError, KeyError, TypeError) as error:
            self._quarantine(path, error)
            return None

    def _quarantine(self, path, error):
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        moved = path.with_name(f"{path.name}.corrupt-{stamp}")
        try:
            os.replace(path, moved)
            where = f"The damaged file was kept as {moved.name}."
        except OSError:
            where = "The damaged file could not be moved."
        self.warnings.append(f"Saved file {path.name} was unreadable ({error}). "
                             f"Defaults were loaded. {where}")

    # --------------------------------------------------------- patients ----
    def load_patients(self):
        """Saved patients, or the fictional demo patients if nothing is saved."""
        raw = self._read("patients", "patients")
        if raw is None:
            return [] if self.live else demo_patients()
        try:
            return validate_patient_list(raw, self._world.villages())
        except ValidationError as error:
            self._quarantine(self._path("patients"), f"{error}: {error.fields}")
            return [] if self.live else demo_patients()

    def save_patients(self, patients):
        self._write("patients", dict(patients=patients))

    # ---------------------------------------------------------- reports ----
    def load_reports(self):
        """Saved road reports as a fresh dict {road key: report}."""
        raw = self._read("reports", "reports")
        if raw is None:
            return {}
        try:
            return validate_saved_reports(raw, road_keys_of(self._world))
        except ValueError as error:
            self._quarantine(self._path("reports"), error)
            return {}

    def save_reports(self, reports):
        self._write("reports", dict(reports=reports))

    # -------------------------------------------------------- approvals ----
    def load_approvals(self):
        raw = self._read("approvals", "approvals")
        if raw is None:
            return {}
        ok = isinstance(raw, dict) and all(
            isinstance(v, dict) and {"centre", "machine", "start"} <= set(v)
            for v in raw.values())
        if not ok:
            self._quarantine(self._path("approvals"), "unexpected format")
            return {}
        return raw

    def save_approvals(self, approvals):
        self._write("approvals", dict(approvals=approvals))

    # ---------------------------------------------------- centre status ----
    def load_centre_status(self):
        """{centre: {power, water, machines_down}} typed in by staff."""
        raw = self._read("centres", "centres")
        if raw is None:
            return {}
        ok = isinstance(raw, dict) and all(
            c in self._world.centres and isinstance(v, dict)
            and isinstance(v.get("power"), bool) and isinstance(v.get("water"), bool)
            and isinstance(v.get("machines_down"), list)
            and all(m in self._world.centres[c]["machines"] for m in v["machines_down"])
            for c, v in raw.items())
        if not ok:
            self._quarantine(self._path("centres"), "unexpected format")
            return {}
        return raw

    def save_centre_status(self, status):
        self._write("centres", dict(centres=status))

    # --------------------------------------------------- centre profiles ----
    def load_centre_profiles(self):
        """{centre: {name, area, machines}} fed by staff (form or Excel)."""
        raw = self._read("centre_profiles", "centre_profiles")
        if raw is None:
            return {}
        ok = isinstance(raw, dict) and all(
            c in self._world.centres and isinstance(v, dict)
            and isinstance(v.get("name", ""), str)
            and isinstance(v.get("area", ""), str)
            and isinstance(v.get("machines"), dict) and v["machines"]
            and all(isinstance(m, str) and g in config.GROUPS
                    for m, g in v["machines"].items())
            for c, v in raw.items())
        if not ok:
            self._quarantine(self._path("centre_profiles"), "unexpected format")
            return {}
        return raw

    def save_centre_profiles(self, profiles):
        self._write("centre_profiles", dict(centre_profiles=profiles))

    # ------------------------------------------------------------- meta ----
    def load_meta(self):
        raw = self._read("meta", "meta")
        return raw if isinstance(raw, dict) else {}

    def save_meta(self, meta):
        self._write("meta", dict(meta=meta))

    # ------------------------------------------------------------ reset ----
    def reset(self):
        """Delete saved patients, reports, approvals and sync status."""
        for name in ("patients", "reports", "approvals", "meta", "centres",
                     "centre_profiles"):
            try:
                self._path(name).unlink()
            except FileNotFoundError:
                pass
        self.warnings.clear()
