"""SIMULATION SIDE. Checks a finished plan against the hidden truth.

This is the only place a plan meets the truth. A planned journey FAILS if any road
on it is blocked (in the hidden truth) at any moment during the crossing.
"""
from collections import Counter


def trip_fails(scenario, truth, route, depart):
    """Return the id of the first road that is blocked when crossed, else None."""
    t = depart
    for edge_id in route.edges:
        minutes = scenario.edges[edge_id].minutes
        if not truth.passable_during(edge_id, t, t + minutes / 60):
            return edge_id
        t += minutes / 60
    return None


def check_placement(scenario, truth, placement):
    """Returns (ok, leg, edge_id) for the outward and return journeys."""
    cfg = scenario.config
    bad = trip_fails(scenario, truth, placement.out, placement.slot - cfg.lead_hours)
    if bad is not None:
        return False, "outward", bad
    bad = trip_fails(scenario, truth, placement.back, placement.slot + cfg.session_hours)
    if bad is not None:
        return False, "return", bad
    return True, None, None


def eligible_patients(scenario):
    """Patients that a compatible machine, an operational centre and a feasible slot exist
    for (roads are NOT considered: that is what the policies are tested on)."""
    cfg = scenario.config
    slots = [s for s in scenario.slots() if s - cfg.lead_hours >= cfg.plan_time]
    ok = []
    for p in scenario.patients:
        if slots and any(m.group == p.group and scenario.operational[m.centre]
                         for m in scenario.machines):
            ok.append(p.id)
    return ok


def distance_band(scenario, patient):
    d = min(scenario.distance_km(patient.home, c) for c in scenario.centres())
    side = scenario.config.n_nodes ** 0.5 * 2.8
    return "near" if d < side * 0.25 else "mid" if d < side * 0.45 else "far"


def evaluate(scenario, truth, result):
    """Metrics for one plan on one scenario, plus per-patient rows for fairness."""
    eligible = set(eligible_patients(scenario))
    rows, failed = [], 0
    for p in scenario.patients:
        placed = p.id in result.placements
        fail = False
        if placed:
            fail = not check_placement(scenario, truth, result.placements[p.id])[0]
            failed += fail
        rows.append(dict(patient=p.id, hazard=scenario.nodes[p.home].hazard,
                         distance=distance_band(scenario, p), eligible=p.id in eligible,
                         placed=placed, failed=fail))
    placed_n, eligible_n = len(result.placements), len(eligible)
    successes = placed_n - failed
    return dict(
        policy=result.policy, eligible=eligible_n, placed=placed_n, failed=failed,
        successes=successes,
        coverage=100 * placed_n / eligible_n if eligible_n else 0.0,
        failed_rate=100 * failed / placed_n if placed_n else 0.0,
        success_coverage=100 * successes / eligible_n if eligible_n else 0.0,
        mean_minutes=(sum(pl.minutes for pl in result.placements.values()) / placed_n
                      if placed_n else 0.0),
        expanded=result.expanded, runtime_ms=result.runtime_ms,
        unplaced_reasons=dict(Counter(result.unplaced.values())), rows=rows)
