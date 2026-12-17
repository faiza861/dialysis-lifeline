"""Timestamped road reports: validate, merge (newest wins) and apply.

A report looks like this (the same format is used for the online feed, the
file import and reports typed in by staff):

    {"a": "V2", "b": "C1", "status": "blocked",
     "reported_at": "2026-12-05T07:00:00+05:00", "water_cm": 12}

water_cm is optional. reported_at MUST include a time zone, so that the
report's age is the same on every computer.

This module does no networking, so it works fully offline.
"""
import math
from datetime import datetime, timedelta, timezone

from . import config
from .world import road_key


def utc_now():
    return datetime.now(timezone.utc)


def parse_time(text):
    """ISO 8601 text -> aware datetime. 'Z' is accepted on every Python version."""
    if not isinstance(text, str):
        raise ValueError("reported_at must be text")
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    when = datetime.fromisoformat(text)
    if when.tzinfo is None:
        raise ValueError("reported_at needs a time zone, e.g. +05:00 or Z")
    return when


SEVERITY = {"open": 0, "unknown": 1, "blocked": 2}


def check_report(raw, road_keys, now=None):
    """Return a clean report or raise ValueError with a clear message."""
    now = now or utc_now()
    if not isinstance(raw, dict):
        raise ValueError(f"a report must be an object, got {type(raw).__name__}")
    try:
        a, b, status = raw["a"], raw["b"], raw["status"]
    except KeyError as missing:
        raise ValueError(f"report is missing {missing}") from None
    if not (isinstance(a, str) and isinstance(b, str)):
        raise ValueError("a and b must be place names")
    if road_key(a, b) not in road_keys:
        raise ValueError(f"there is no road {a}-{b}")
    if status not in config.ROAD_STATUSES:
        raise ValueError(f"status must be one of {', '.join(config.ROAD_STATUSES)}")
    try:
        when = parse_time(raw.get("reported_at"))
    except ValueError as error:
        raise ValueError(f"road {a}-{b}: {error}") from None
    if (when - now).total_seconds() > config.MAX_FUTURE_SKEW_SECONDS:
        raise ValueError(f"road {a}-{b}: reported_at is in the future")
    clean = dict(a=a, b=b, status=status,
                 reported_at=when.astimezone(timezone.utc).isoformat())
    if "water_cm" in raw:
        water = raw["water_cm"]
        # bool is an int subclass, and strings like "12" are refused on purpose
        if isinstance(water, bool) or not isinstance(water, (int, float)):
            raise ValueError(f"road {a}-{b}: water_cm must be a number")
        if not (math.isfinite(water) and 0 <= water <= config.MAX_WATER_REPORT_CM):
            raise ValueError(
                f"road {a}-{b}: water_cm must be between 0 and {config.MAX_WATER_REPORT_CM}")
        clean["water_cm"] = float(water)
    return clean


def road_keys_of(world):
    return {road_key(r["a"], r["b"]) for r in world.roads}


def merge_reports(reports, incoming, road_keys, now=None):
    """Add incoming reports to `reports` (a dict keyed by road). Newest report wins.

    All or nothing: if ANY entry is bad, nothing is changed and ValueError is
    raised. Returns the number of roads whose report changed.
    """
    if not isinstance(incoming, list):
        raise ValueError("reports must be a list")
    clean = [check_report(r, road_keys, now) for r in incoming]
    changed = 0
    for report in clean:
        key = road_key(report["a"], report["b"])
        old = reports.get(key)
        if old is None:
            newer = True
        else:
            t_new, t_old = parse_time(report["reported_at"]), parse_time(old["reported_at"])
            # the same instant: keep the MORE CAUTIOUS report (blocked > unknown > open)
            newer = t_new > t_old or (t_new == t_old and
                                      SEVERITY[report["status"]] > SEVERITY[old["status"]])
        if newer:
            reports[key] = report
            changed += 1
    return changed


def apply_reports(world, reports, now=None):
    """Write the saved reports into the world. Each report ages as real time passes.

    Built-in demo roads keep their fixed hours_old until a report replaces them.
    """
    now = now or utc_now()
    for road in world.roads:
        report = reports.get(road_key(road["a"], road["b"]))
        if not report:
            continue
        age = (now - parse_time(report["reported_at"])) / timedelta(hours=1)
        road.update(status=report["status"], hours_old=round(max(age, 0.0), 2),
                    water_cm=report.get("water_cm", road["water_cm"]),
                    reported_at=report["reported_at"])


def validate_saved_reports(saved, road_keys):
    """Check a dict loaded from disk. Raises ValueError if anything is wrong.

    Saved reports may be old (that is fine, they are simply not trusted), so
    the 'future' check is skipped by using a far-future clock.
    """
    if not isinstance(saved, dict):
        raise ValueError("saved reports must be an object")
    far_future = utc_now() + timedelta(days=36500)
    clean = {}
    for key, report in saved.items():
        cleaned = check_report(report, road_keys, far_future)
        if road_key(cleaned["a"], cleaned["b"]) != key:
            raise ValueError(f"saved report filed under the wrong road: {key}")
        clean[key] = cleaned
    return clean
