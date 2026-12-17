"""PLANNER SIDE. How far to trust a road report at the time the patient will travel.

    age_hours   = max(0, departure_time - report_time)      (never negative)
    r_edge(age) = r0 * exp(-lam * age_hours)                (an ASSUMED decay)
    R_route     = product of r_edge over the route          (assumes independent roads)
    edge_cost   = travel_minutes + beta * (-ln r_edge)      (never negative)

These formulas are transparent assumptions, not calibrated probabilities.
Nearby roads probably flood together, so multiplying reliabilities is a
simplification (documented in the README).
"""
import math
from datetime import datetime

from dialysis.reports import parse_time      # V1 helper: ISO time, time zone required


def age_hours(reported_at, depart_time):
    """Age in hours when the journey starts. A report dated after departure counts as age 0."""
    return max(0.0, depart_time - reported_at)


def age_hours_from_iso(reported_iso, depart_dt):
    """Same, for real timestamps (V1 data). Time zones are required and respected."""
    if not isinstance(depart_dt, datetime) or depart_dt.tzinfo is None:
        raise ValueError("departure time needs a time zone")
    return max(0.0, (depart_dt - parse_time(reported_iso)).total_seconds() / 3600)


def edge_reliability(age, cfg):
    if age < 0:
        raise ValueError("age cannot be negative")
    r = cfg.r0 * math.exp(-cfg.lam * age)
    return min(1.0, max(r, 1e-12))           # keeps -ln(r) finite


def prior_reliability(hazard, cfg):
    """Conservative guess for a road with NO report, from its synthetic hazard band."""
    return cfg.prior_map[hazard]


def route_reliability(edge_reliabilities):
    result = 1.0
    for r in edge_reliabilities:
        result *= r
    return result


def edge_cost(minutes, r, beta):
    if minutes < 0 or beta < 0 or not 0 < r <= 1:
        raise ValueError("minutes and beta must be >= 0 and r in (0, 1]")
    return minutes + beta * (-math.log(r))
