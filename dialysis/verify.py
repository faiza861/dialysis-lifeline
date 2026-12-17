"""An independent second check of the finished plan.

The scheduler (CSP / genetic algorithm) builds the plan. This module re-checks the
result from the plain facts on screen (patients, machines, roads, centres) with its own,
separate code, so a bug in the scheduler cannot silently put an unsafe plan on the
screen. If anything fails, the dashboard shows a red warning and "Approve all" is
refused until staff review it.

It checks every placed patient (suggested or approved):
  1  the centre and the machine exist and the machine is not out of service
  2  the machine's infection group equals the patient's
  3  no machine is booked twice at overlapping times
  4  early / late sessions: a session before the due day needs the doctor flag; none may be after it
  5  the centre has power and water
  6  outward route: starts at home, ends at the centre, uses only real roads
  7  return route: starts at the centre, ends at home, uses only real roads
  8  every road on both routes is trusted (open, fresh report) and not deeper than the vehicle allows
  9  the departure time is not already in the past
 10  every unplaced patient has a written reason

NOT re-checked here: the closing time of a road during the crossing (the scheduler's own
tests cover it), and whether road reports are true (the program can only trust reports).
"""

RULES = 10


def verify_plan(state):
    """Return {ok, checked, rules, violations:[{patient, rule, message}]} for a plan dict."""
    problems = []

    def bad(pid, rule, message):
        problems.append(dict(patient=pid, rule=rule, message=message))

    roads = {frozenset((r["a"], r["b"])): r for r in state["roads"]}
    places = {p["name"] for p in state["places"]}
    session = state["timing"]["session_hours"]
    lead = state["timing"]["pickup_lead_hours"]
    water_limit = state["limits"]["water_cm"]
    plan_hour = state.get("plan_hour")
    booked = {}                                    # (centre, machine) -> [(start, end, patient)]
    checked = 0

    for p in state["patients"]:
        pid, status = p["id"], p["status"]
        if status not in ("approved", "suggested"):
            if not p.get("why"):
                bad(pid, 10, "not placed, but no reason is given")
            continue
        checked += 1
        centre = state["centres"].get(p.get("centre"))
        if centre is None:
            bad(pid, 1, f"centre {p.get('centre')} does not exist")
            continue
        group = centre["machines"].get(p.get("machine"))
        if group is None:
            bad(pid, 1, f"machine {p.get('machine')} is not available at {p['centre']}")
        elif group != p["group"]:
            bad(pid, 2, f"a {p['group']} patient is on a {group} machine")
        start = p["start"]
        for other_start, other_end, other in booked.get((p["centre"], p["machine"]), []):
            if start < other_end and other_start < start + session:
                bad(pid, 3, f"machine {p['machine']} is also booked for {other} at the same time")
        booked.setdefault((p["centre"], p["machine"]), []).append((start, start + session, pid))
        day = start // 24
        if day < p["due_day"] and not p["early_ok"]:
            bad(pid, 4, "an early session needs doctor approval")
        if day > p["due_day"]:
            bad(pid, 4, "the session is after the due day")
        if not centre["power"] or not centre["water"]:
            bad(pid, 5, f"{p['centre']} has no " + ("power" if not centre["power"] else "water"))

        for rule, name, path, first, last in (
                (6, "outward", p.get("route") or [], p["home"], p["centre"]),
                (7, "return", p.get("back") or [], p["centre"], p["home"])):
            if len(path) < 2 or path[0] != first or path[-1] != last:
                bad(pid, rule, f"the {name} route does not run from {first} to {last}")
                continue
            if any(n not in places for n in path):
                bad(pid, rule, f"the {name} route uses an unknown place")
                continue
            for a, b in zip(path, path[1:]):
                road = roads.get(frozenset((a, b)))
                if road is None:
                    bad(pid, rule, f"the {name} route uses {a}-{b}, which is not a road")
                elif not road["trusted"]:
                    bad(pid, 8, f"the {name} route uses {a}-{b}, which is not trusted ({road['trust_note']})")
                elif road["water_cm"] > water_limit[p["vehicle"]]:
                    bad(pid, 8, f"{a}-{b} is {road['water_cm']} cm deep, too deep for a {p['vehicle']}")
        if plan_hour is not None and start - lead < plan_hour - 1e-9:
            bad(pid, 9, "the pickup time has already passed")

    return dict(ok=not problems, checked=checked, rules=RULES, violations=problems)
