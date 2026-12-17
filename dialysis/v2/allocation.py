"""PLANNER SIDE. Compatibility rules, journey options and EXACT assignment.

One session per patient, so this is a bipartite matching problem: patients on one
side, machine-slots on the other. scipy's linear_sum_assignment solves it exactly.
Objective, in this order: (1) place as many patients as possible, (2) then least
total route cost. Leaving a patient unassigned is an explicit "dummy" column whose
cost is so large that placing someone is always preferred.

CSP and GA are NOT needed here (they matter once sessions are coupled, e.g. a
weekly schedule). They stay in the V1 planner.
"""
from dataclasses import dataclass

import numpy as np
from scipy.optimize import linear_sum_assignment

INF = 1e12


@dataclass
class Placement:
    patient: str
    machine: str
    centre: int
    slot: float
    cost: float
    minutes: float
    reliability: float
    out: object          # Route home -> centre
    back: object         # Route centre -> home


def match(costs):
    """Exact lexicographic assignment.

    costs[i][j] = cost of giving patient i column j, or None if not allowed.
    Returns {i: j} for the patients that were placed.
    """
    p = len(costs)
    s = len(costs[0]) if p else 0
    if p == 0 or s == 0:
        return {}
    finite = [c for row in costs for c in row if c is not None]
    if not finite:
        return {}
    big = (p + 1) * (max(finite) + 1)            # placing anyone beats any route saving
    matrix = np.full((p, s + p), INF)
    for i, row in enumerate(costs):
        for j, c in enumerate(row):
            if c is not None:
                matrix[i, j] = c
        matrix[i, s:] = big                       # "unassigned" dummy columns
    rows, cols = linear_sum_assignment(matrix)
    return {int(i): int(j) for i, j in zip(rows, cols) if j < s and matrix[i, j] < INF}


def assign(scenario, router, plan_time):
    """Build options with `router`, match exactly, explain everyone not placed.

    router.leg(src, dst, depart) returns a Route or None.
    Returns (placements dict, reasons dict).
    """
    cfg = scenario.config
    columns = [(m, s) for m in scenario.machines if scenario.operational[m.centre]
               for s in scenario.slots()]
    options, reasons = {}, {}
    for patient in scenario.patients:
        same_group = [m for m in scenario.machines if m.group == patient.group]
        usable = [m for m in same_group if scenario.operational[m.centre]]
        if not same_group:
            reasons[patient.id] = "no compatible machine"
            continue
        if not usable:
            reasons[patient.id] = "centre unavailable"
            continue
        feasible_slots = [s for s in scenario.slots() if s - cfg.lead_hours >= plan_time]
        if not feasible_slots:
            reasons[patient.id] = "no slot"
            continue
        found = {}
        for j, (machine, slot) in enumerate(columns):
            if machine.group != patient.group or slot not in feasible_slots:
                continue
            out = router.leg(patient.home, machine.centre, slot - cfg.lead_hours)
            if out is None:
                continue
            back = router.leg(machine.centre, patient.home, slot + cfg.session_hours)
            if back is None:
                continue
            found[j] = Placement(patient.id, machine.id, machine.centre, slot,
                                 out.cost + back.cost, out.minutes + back.minutes,
                                 out.reliability * back.reliability, out, back)
        options[patient.id] = found
        if not found:
            reasons[patient.id] = "no route"
    ids = [p.id for p in scenario.patients if options.get(p.id)]
    costs = [[options[i][j].cost if j in options[i] else None for j in range(len(columns))]
             for i in ids]
    chosen = match(costs)
    placements = {}
    for row, j in chosen.items():
        placements[ids[row]] = options[ids[row]][j]
    for pid in ids:
        if pid not in placements:
            reasons[pid] = "capacity conflict"
    return placements, reasons
