"""Lab 11: constraint-based scheduling with backtracking.  Lab 9: genetic algorithm.

Constraint problem
    Variables    one per patient
    Domain       every SAFE (centre, machine, start hour) option, found by
                 build_domains(); "not placed" is always allowed
    Constraint   two patients cannot share a machine at the same start hour
                 (all other safety rules are already applied when the domain
                 is built, so every option in a domain is safe on its own)
    Objective    place as many patients as possible, then a centre in the
                 patient's OWN city first (v2.9), then least travel time.
                 Referral outside the city only if no local safe option fits.

A plan is a dict {patient_id: option}. An option is a dict with keys
centre, machine, start, minutes, out_minutes, back_minutes, route, back.
"""
import random
from collections import namedtuple

from . import config
from .knowledge import compatible_machines, slot_problem
from .search import search
from .world import slot_label

CspResult = namedtuple("CspResult", "plan optimal nodes")


# ------------------------------------------------------------ domains ----

def _why_no_route(graph, start, goal, leave, patient_vehicle, what):
    """Explain a failed search: no road at all, or roads that close too early?"""
    if search(graph, start, goal, leave, ignore_closing=True).path is None:
        return f"no trusted open road {what} for a {patient_vehicle}"
    return f"every route {what} closes before the patient could pass"


def build_domains(world, facts, graphs, plan_hour=None):
    """For each patient list every safe option; also collect reasons for rejections.

    Returns (domains, reasons): both are dicts keyed by patient id.
    reasons[pid] is a list of short sentences staff can read.
    """
    plan_hour = config.PLAN_START_HOUR if plan_hour is None else plan_hour
    starts = world.session_starts or config.SLOT_STARTS
    domains, reasons = {}, {}
    for p in world.patients:
        pid, vehicle = p["id"], p["vehicle"]
        graph = graphs[vehicle]
        machines, why = compatible_machines(facts, pid)
        why = list(why)
        failures = {}          # (centre, message) -> list of slot labels
        routes = {}            # (centre, start) -> route result, shared by machines
        slot_notes = set()
        options = []
        for cid, mid in machines:
            for start in starts:
                problem = slot_problem(facts, pid, start)
                if problem:
                    if start // 24 < p["due_day"]:   # only EARLY slots are worth mentioning
                        slot_notes.add(problem)
                    continue
                leave = start - config.PICKUP_LEAD_HOURS
                if leave < plan_hour:
                    slot_notes.add("too late to collect the patient for the earliest slot")
                    continue
                if (cid, start) not in routes:
                    routes[(cid, start)] = _plan_trip(graph, p, cid, start)
                trip = routes[(cid, start)]
                if isinstance(trip, str):          # a failure message
                    labels = failures.setdefault((cid, trip), [])
                    if slot_label(start) not in labels:   # several machines share a route
                        labels.append(slot_label(start))
                    continue
                home_city = world.places.get(p["home"], {}).get("parent") or p["home"]
                centre_city = world.places.get(cid, {}).get("parent") or cid
                local = home_city == centre_city
                options.append(dict(centre=cid, machine=mid, start=start,
                                    local=local,
                                    cost=trip["minutes"] + (0 if local else 100000),
                                    **trip))
        if len(failures) > 2:
            # Two-level map: do not bury staff under one line per centre in
            # the whole referral area. Name the patient's OWN town centre
            # (the one that matters first) and summarise the rest.
            parent = world.places.get(p["home"], {}).get("parent")
            local = [(cid, msg) for (cid, msg) in failures
                     if cid == parent
                     or world.places.get(cid, {}).get("parent") == parent]
            for cid, msg in local[:1]:
                why.append(f"{cid} (local centre): {msg} "
                           f"({', '.join(failures[(cid, msg)])})")
            why.append(f"No other centre in the referral area ({len(failures)} centres "
                       "checked) has a safe route for this patient either.")
        else:
            for (cid, message), slots in failures.items():
                why.append(f"{cid}: {message} ({', '.join(slots)})")
        why.extend(sorted(slot_notes))
        # own-city centres first, then cheapest; start/machine = repeatable
        options.sort(key=lambda o: (o.get("cost", o["minutes"]), o["start"], o["machine"]))
        domains[pid], reasons[pid] = options, why
    return domains, reasons


def _plan_trip(graph, patient, cid, start):
    """Outward AND return route for one centre and slot.

    Returns a dict of trip details, or a string explaining the failure.
    """
    home, vehicle = patient["home"], patient["vehicle"]
    leave = start - config.PICKUP_LEAD_HOURS
    out = search(graph, home, cid, leave)
    if out.path is None:
        return _why_no_route(graph, home, cid, leave, vehicle, f"from {home} to {cid}")
    if out.minutes > config.PICKUP_LEAD_HOURS * 60:
        return (f"fastest trip takes {out.minutes:.0f} min, more than the "
                f"{config.PICKUP_LEAD_HOURS * 60} min pick-up window")
    home_leave = start + config.SESSION_HOURS
    back = search(graph, cid, home, home_leave)
    if back.path is None:
        return _why_no_route(graph, cid, home, home_leave, vehicle,
                             f"home from {cid} after the session")
    return dict(minutes=out.minutes + back.minutes, out_minutes=out.minutes,
                back_minutes=back.minutes, route=out.path, back=back.path)


# ------------------------------------------------------------ scoring ----

def score(plan):
    """Compare plans: more placed first, then own-city, then less travel.

    Option cost = travel minutes plus a large penalty for referral outside
    the patient's city, so any local safe option beats any referral option
    at the same placed count. Safety domains are unchanged.
    """
    return (len(plan), -sum(o.get("cost", o["minutes"]) for o in plan.values()))


def slot_key(option):
    """Two patients may not share this (machine, start hour) pair."""
    return (option["machine"], option["start"])


# ------------------------------------------------ backtracking (exact) ----

def solve_csp(domains, node_limit=config.CSP_NODE_LIMIT):
    """Backtracking with a bound. Exact unless node_limit is reached.

    Steps for each patient: try an option; if its machine slot is free,
    record it and recurse; on return, undo it; finally also try leaving the
    patient unplaced. Patients with the fewest options go first (the MRV idea).

    Bound: if even placing everyone left cannot beat the best plan found so
    far, stop exploring this branch. Patients with an empty domain can never
    be placed, so they are not searched at all.

    Returns CspResult(plan, optimal, nodes). optimal is False only when the
    node limit stopped the search early (the plan is then just the best found).
    """
    order = sorted((p for p in domains if domains[p]),
                   key=lambda p: (len(domains[p]), p))
    n = len(order)
    # cheapest possible minutes for patients order[i:], used by the time bound
    cheapest_rest = [0.0] * (n + 1)
    for i in range(n - 1, -1, -1):
        cheapest_rest[i] = cheapest_rest[i + 1] + min(
            o.get("cost", o["minutes"]) for o in domains[order[i]])

    state = dict(best={}, best_score=(0, 0.0), nodes=0, stopped=False)

    def backtrack(i, plan, used, minutes):
        if state["stopped"]:
            return
        state["nodes"] += 1
        if state["nodes"] > node_limit:
            state["stopped"] = True
            return
        if (len(plan), -minutes) > state["best_score"]:
            state["best"], state["best_score"] = dict(plan), (len(plan), -minutes)
        if i == n:
            return
        best_count, best_neg_minutes = state["best_score"]
        possible = len(plan) + (n - i)               # if everyone left is placed
        if possible < best_count:
            return                                   # cannot reach the best count
        if possible == best_count and minutes + cheapest_rest[i] >= -best_neg_minutes:
            return                                   # same count, cannot be faster
        pid = order[i]
        for option in domains[pid]:
            key = slot_key(option)
            if key in used:                          # constraint: no double booking
                continue
            plan[pid] = option
            used.add(key)
            backtrack(i + 1, plan, used,
                      minutes + option.get("cost", option["minutes"]))
            del plan[pid]                            # undo
            used.remove(key)
        backtrack(i + 1, plan, used, minutes)        # leave this patient unplaced

    backtrack(0, {}, set(), 0.0)
    return CspResult(state["best"], not state["stopped"], state["nodes"])


# ------------------------------------------------------- baseline ----

def first_come(domains):
    """Baseline: patients in list order each take their cheapest free option."""
    plan, used = {}, set()
    for pid, options in domains.items():
        for o in options:
            if slot_key(o) not in used:
                plan[pid] = o
                used.add(slot_key(o))
                break
    return plan


# ------------------------------------------------ genetic algorithm ----

def decode(genes, ids, domains):
    """Turn a chromosome into a plan. A clashing booking is simply skipped,
    so every decoded plan respects the no-double-booking rule."""
    plan, used = {}, set()
    for pid, g in zip(ids, genes):
        if g >= 0:
            option = domains[pid][g]
            if slot_key(option) not in used:
                plan[pid] = option
                used.add(slot_key(option))
    return plan


def solve_ga(domains, pop_size=60, generations=120, seed=7, mutation=0.08):
    """Genetic algorithm. Chromosome: one gene per patient = option index or -1.

    Fitness is score(). Selection by tournament of 3, one-point crossover,
    per-gene mutation, and the best 4 chromosomes are copied unchanged (elitism).
    A fixed seed makes the run repeatable. NOT guaranteed optimal.
    """
    rng = random.Random(seed)
    ids = [p for p in domains if domains[p]]      # others can never be placed
    if not ids:
        return {}
    gene = lambda pid: rng.randrange(-1, len(domains[pid]))
    fit = lambda chrom: score(decode(chrom, ids, domains))
    pop = [[gene(p) for p in ids] for _ in range(pop_size)]
    for _ in range(generations):
        pop.sort(key=fit, reverse=True)
        nxt = pop[:4]                                         # elitism
        while len(nxt) < pop_size:
            a = max(rng.sample(pop, 3), key=fit)              # tournament
            b = max(rng.sample(pop, 3), key=fit)
            cut = rng.randrange(1, len(ids)) if len(ids) > 1 else 0   # crossover
            child = a[:cut] + b[cut:]
            for i, pid in enumerate(ids):                     # mutation
                if rng.random() < mutation:
                    child[i] = gene(pid)
            nxt.append(child)
        pop = nxt
    return decode(max(pop, key=fit), ids, domains)


def schedule(domains):
    """What the app uses: exact backtracking, with the GA as a safety net.

    Returns (plan, method_text). If backtracking hits its node limit the GA
    runs too and the better of the two plans is kept.
    """
    result = solve_csp(domains)
    if result.optimal:
        return result.plan, "backtracking (exact)"
    ga_plan = solve_ga(domains)
    if score(ga_plan) > score(result.plan):
        return ga_plan, "genetic algorithm (backtracking hit its search limit)"
    return result.plan, "backtracking (search limit reached, best found; not proven optimal)"
