"""Lab 15: knowledge representation with triples and explicit rules.

Facts are (subject, relation, object) triples kept in a Python set, e.g.
    ("C1", "HAS_MACHINE", "C1-M1")      ("C1-M1", "SERVES", "general")
    ("P01", "NEEDS", "general")         ("J1-V2", "STATUS", "open")

This is NOT a graph database and does not use Cypher; query() only shows the
same idea (match a pattern, None means "anything").

Storing a fact is different from reasoning. The rule functions below DERIVE
answers from the facts. Each rule returns None when the rule is satisfied, or
a short human-readable reason when it is broken. Those reasons are what staff
see for patients who cannot be placed.
"""
from . import config
from .world import road_key


def build_facts(world):
    """Turn the world into a set of triples."""
    facts = set()
    for cid, centre in world.centres.items():
        facts.add((cid, "HAS_POWER", bool(centre["power"])))
        facts.add((cid, "HAS_WATER", bool(centre["water"])))
        for mid, group in centre["machines"].items():
            facts.add((cid, "HAS_MACHINE", mid))
            facts.add((mid, "SERVES", group))
    for p in world.patients:
        pid = p["id"]
        facts.add((pid, "LIVES_AT", p["home"]))
        facts.add((pid, "NEEDS", p["group"]))
        facts.add((pid, "USES", p["vehicle"]))
        facts.add((pid, "DUE_DAY", p["due_day"]))
        facts.add((pid, "EARLY_APPROVED", bool(p["early_ok"])))
    for r in world.roads:
        key = road_key(r["a"], r["b"])
        facts.add((key, "STATUS", r["status"]))
        facts.add((key, "AGE_HOURS", r["hours_old"]))
        facts.add((key, "WATER_CM", r["water_cm"]))
    return facts


def query(facts, s=None, r=None, o=None):
    """Like a tiny Cypher MATCH: None means 'anything'. Sorted for repeatable output."""
    return sorted((f for f in facts
                   if s in (None, f[0]) and r in (None, f[1]) and o in (None, f[2])),
                  key=str)


def value(facts, s, r, default=None):
    """The object of the first (s, r, ?) fact, or default."""
    found = query(facts, s, r)
    return found[0][2] if found else default


# ---------------------------------------------------------------- rules ----

def centre_problem(facts, cid):
    """Rule: a centre is usable only with power AND water."""
    if not value(facts, cid, "HAS_POWER", False):
        return f"{cid} has no power"
    if not value(facts, cid, "HAS_WATER", False):
        return f"{cid} has no water"
    return None


def compatible_machines(facts, pid):
    """Rule: the machine's infection group must equal the patient's group.

    Returns (list of (centre, machine), list of rejection reasons).
    """
    group = value(facts, pid, "NEEDS")
    found, why = [], []
    for cid in sorted({f[0] for f in query(facts, r="HAS_MACHINE")}):
        problem = centre_problem(facts, cid)
        if problem:
            why.append(problem)
            continue
        here = [m for _, _, m in query(facts, cid, "HAS_MACHINE")
                if (m, "SERVES", group) in facts]
        if not here:
            why.append(f"{cid} has no {group} machine")
        found += [(cid, m) for m in here]
    return found, why


def report_problem(facts, key):
    """Rule: do not trust blocked, unknown or old road reports.

    An unreported or old road is NEVER assumed open (like unvisited rooms in
    Wumpus World). A report exactly MAX_REPORT_AGE_HOURS old is still trusted.
    """
    status = value(facts, key, "STATUS", "unknown")
    if status == "blocked":
        return "reported blocked"
    if status != "open":
        return "status unknown"
    age = value(facts, key, "AGE_HOURS", 999)
    if age > config.MAX_REPORT_AGE_HOURS:
        return f"report is {age:.1f} h old (limit {config.MAX_REPORT_AGE_HOURS} h)"
    return None


def road_problem(facts, key, vehicle):
    """Rule: the road must be trusted AND shallow enough for this vehicle."""
    problem = report_problem(facts, key)
    if problem:
        return problem
    water = value(facts, key, "WATER_CM", 0)
    limit = config.WATER_LIMIT_CM[vehicle]
    if water > limit:
        return f"water {water:g} cm is above the {vehicle} limit of {limit} cm"
    return None


def slot_problem(facts, pid, start):
    """Rule: an EARLY session is allowed only with doctor approval."""
    day = start // 24
    due = value(facts, pid, "DUE_DAY", 0)
    if day == due:
        return None
    if day < due:
        if value(facts, pid, "EARLY_APPROVED", False):
            return None
        return "an earlier session needs doctor approval"
    return "a session after the due day is not allowed"
