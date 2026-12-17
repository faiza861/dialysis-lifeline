"""SIMULATION SIDE. Experiments E1-E3 and the calibration step.

Protocol (so that no result is tuned on the data it is reported on)
  1. calibrate  : choose policy C's parameters on the CALIBRATION seeds only,
                  using an objective declared in advance (mean successful coverage)
  2. freeze     : the chosen parameters are saved and never changed again
  3. E1, E2, E3: run on the TEST seeds with the frozen parameters

All results describe performance INSIDE THE SIMULATOR under assumed flood, report
and reliability models. They are not evidence about real roads.
"""
import hashlib
import itertools
import json
import platform
import random
import statistics
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import scipy
from scipy import stats

from . import reliability as rel
from .config import V2Config
from .evaluation import evaluate
from .flood import simulate_flood
from .observations import generate_report_stream
from .oracle import oracle_plan
from .plan import build_graph, plan
from .policies import POLICIES
from .reportstore import ReportStore
from .routing import search
from .scenario import generate_scenario

ROOT = Path(__file__).resolve().parents[2]


def read_seeds(path):
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    return [int(x) for x in lines if x.strip() and not x.startswith("#")]


# ---------------------------------------------------------------- statistics ----

def summarize(values):
    """Mean, sample standard deviation and a 95% t confidence interval for the mean."""
    n = len(values)
    mean = statistics.fmean(values) if n else float("nan")
    sd = statistics.stdev(values) if n > 1 else 0.0
    half = stats.t.ppf(0.975, n - 1) * sd / n ** 0.5 if n > 1 else float("nan")
    return dict(n=n, mean=mean, sd=sd, ci_low=mean - half, ci_high=mean + half)


def paired(a, b):
    """Summary of the per-seed differences a - b (same seeds, so differences are paired)."""
    return summarize([x - y for x, y in zip(a, b)])


# ------------------------------------------------------------ one scenario ----

def build_world(seed, cfg):
    """Scenario + hidden truth + the report stream, from one seed."""
    scenario = generate_scenario(seed, cfg)
    truth = simulate_flood(scenario, seed)
    stream = generate_report_stream(scenario, truth, seed)
    return scenario, truth, stream


def run_policies(scenario, truth, stream, variants=None, mode="astar"):
    """Plan with each variant and evaluate against the hidden truth.

    variants: {label: (policy letter, config or None)}. Default: A, B, D, C, O.
    """
    base = scenario.config
    variants = variants or {name: (name, None) for name in "ABDCO"}
    store = ReportStore(stream, base.plan_time)               # the planner's whole view
    out = {}
    try:
        for label, (letter, cfg) in variants.items():
            scenario.config = cfg or base
            result = (oracle_plan(scenario, truth) if letter == "O"
                      else plan(scenario, store, letter, mode=mode))
            metrics = evaluate(scenario, truth, result)
            metrics["policy"] = label
            out[label] = metrics
    finally:
        scenario.config = base
    return out


# --------------------------------------------------------------- calibration ----

GRID = dict(lam=(0.03, 0.05, 0.10), beta=(5.0, 20.0, 50.0),
            leg_min=(0.05, 0.10, 0.20, 0.30, 0.40, 0.50))
FAILURE_CAPS = (("C20", 20.0), ("C30", 30.0), ("Cmax", None))


def calibrate(seeds, base_cfg=None):
    """Grid search for policy C on the CALIBRATION seeds only.

    Selection rules, applied to the mean over the calibration seeds:
      C20   best successful coverage with failed-trip rate <= 20%
      C30   best successful coverage with failed-trip rate <= 30%
      Cmax  best successful coverage with no cap
    If no setting meets a cap, the setting with the lowest failed-trip rate is used.

    NOTE (disclosed): the first version of this step used only the uncapped rule.
    After looking at the calibration grid (never the test seeds) it was clear that
    rule accepts ~47% failed trips, so the capped rules were added. No setting got
    below ~10% failed trips: the remaining failures come from noisy and delayed
    reports, which no choice of parameters can remove.
    """
    base = base_cfg or V2Config()
    worlds = [build_world(s, base) for s in seeds]          # truth and reports built once
    rows = []
    for lam, beta, leg_min in itertools.product(GRID["lam"], GRID["beta"], GRID["leg_min"]):
        cfg = base.with_(lam=lam, beta=beta, leg_min=leg_min)
        succ, fail, cov = [], [], []
        for scenario, truth, stream in worlds:
            m = run_policies(scenario, truth, stream, {"C": ("C", cfg)})["C"]
            succ.append(m["success_coverage"]); fail.append(m["failed_rate"]); cov.append(m["coverage"])
        rows.append(dict(lam=lam, beta=beta, leg_min=leg_min,
                         success_coverage=statistics.fmean(succ),
                         failed_rate=statistics.fmean(fail), coverage=statistics.fmean(cov)))
    selected = {}
    for label, cap in FAILURE_CAPS:
        ok = [r for r in rows if cap is None or r["failed_rate"] <= cap]
        pick = (max(ok, key=lambda r: (round(r["success_coverage"], 9), -r["failed_rate"]))
                if ok else min(rows, key=lambda r: r["failed_rate"]))
        selected[label] = dict(pick, cap=cap, met_cap=bool(ok))
    return dict(grid=rows, selected=selected, seeds=list(seeds))


def variants_from(selected, base_cfg):
    """Policies for E3: A, B, D, the frozen C operating points, and the Oracle."""
    variants = {name: (name, None) for name in "ABD"}
    for label, params in selected.items():
        variants[label] = ("C", base_cfg.with_(lam=params["lam"], beta=params["beta"],
                                               leg_min=params["leg_min"]))
    variants["O"] = ("O", None)
    return variants


# ---------------------------------------------------------------------- E1 ----

AGE_BINS = ((0, 3), (3, 6), (6, 12), (12, 1e9))


def e1_staleness(seeds, cfg, delays=(0, 2, 4, 6, 8)):
    """Does measuring age at DEPARTURE expose stale reports that a planning-time check misses?

    For each controlled departure delay: how many reports that pass the 3 h rule at
    planning cross it by departure, and how often is a 'trusted' open report actually
    wrong (the road is blocked) when the patient departs?
    """
    by_delay = {d: dict(b_pass=0, crossed=0, b_wrong=0, d_pass=0, d_wrong=0) for d in delays}
    by_bin = defaultdict(lambda: dict(n=0, still_open=0, model_r=0.0))
    for seed in seeds:
        scenario, truth, stream = build_world(seed, cfg)
        store = ReportStore(stream, cfg.plan_time)
        for e in scenario.edges:
            r = store.latest(e.id)
            if r is None or r.status != "open":
                continue
            age_plan = rel.age_hours(r.reported_at, cfg.plan_time)
            for d in delays:
                depart = cfg.plan_time + d
                age_dep = rel.age_hours(r.reported_at, depart)
                blocked = truth.is_blocked_at(e.id, depart)
                row = by_delay[d]
                if age_plan <= cfg.max_age_hours:
                    row["b_pass"] += 1
                    row["crossed"] += age_dep > cfg.max_age_hours
                    row["b_wrong"] += blocked
                if age_dep <= cfg.max_age_hours:
                    row["d_pass"] += 1
                    row["d_wrong"] += blocked
                for lo, hi in AGE_BINS:                 # empirical reliability by age
                    if lo <= age_dep < hi:
                        cell = by_bin[(lo, hi, d)]
                        cell["n"] += 1
                        cell["still_open"] += not blocked
                        cell["model_r"] += rel.edge_reliability(age_dep, cfg)
    delay_rows = []
    for d, c in by_delay.items():
        delay_rows.append(dict(
            delay_hours=d, passes_b=c["b_pass"],
            crossing_rate=100 * c["crossed"] / c["b_pass"] if c["b_pass"] else None,
            wrong_open_among_b=100 * c["b_wrong"] / c["b_pass"] if c["b_pass"] else None,
            passes_d=c["d_pass"],
            wrong_open_among_d=100 * c["d_wrong"] / c["d_pass"] if c["d_pass"] else None))
    pooled = defaultdict(lambda: dict(n=0, still_open=0, model_r=0.0))
    for (lo, hi, _), c in by_bin.items():
        for k in c:
            pooled[(lo, hi)][k] += c[k]
    bin_rows = [dict(age_bin=f"{lo}-{'inf' if hi > 1e8 else hi} h", n=c["n"],
                     observed_still_open=100 * c["still_open"] / c["n"] if c["n"] else None,
                     model_r=100 * c["model_r"] / c["n"] if c["n"] else None)
                for (lo, hi), c in sorted(pooled.items())]
    return dict(by_delay=delay_rows, by_age=bin_rows, seeds=list(seeds),
                note=("bins pool the controlled departure delays, so the same report can "
                      "appear in several bins; compare the two columns, not the counts"))


# ---------------------------------------------------------------------- E2 ----

def e2_search(seeds, cfg, pairs_per_seed=20):
    """A*, UCS and greedy on the same weighted graph (policy C's, departure 07:00)."""
    rng = random.Random("e2")
    totals = {m: dict(cost=[], expanded=[], ms=[]) for m in ("astar", "ucs", "greedy")}
    mismatches = heuristic_violations = pairs = greedy_worse = 0
    excess = []
    for seed in seeds:
        scenario, truth, stream = build_world(seed, cfg)
        store = ReportStore(stream, cfg.plan_time)
        graph = build_graph(scenario, store, POLICIES["C"], cfg.plan_time, cfg.plan_time + 1)
        villages = [n.id for n in scenario.nodes if n.kind == "village"]
        for _ in range(pairs_per_seed):
            src, dst = rng.choice(villages), rng.choice(scenario.centres())
            found = {}
            for mode in totals:
                t0 = time.perf_counter()
                found[mode] = search(graph, src, dst, mode)
                found[mode + "_ms"] = (time.perf_counter() - t0) * 1000
            if found["ucs"] is None:
                continue                                  # unreachable under this graph
            pairs += 1
            u, a, g = found["ucs"], found["astar"], found["greedy"]
            mismatches += abs(a.cost - u.cost) > 1e-9
            heuristic_violations += graph.h(src, dst) > u.cost + 1e-9
            greedy_worse += g.cost > u.cost + 1e-9
            excess.append(100 * (g.cost - u.cost) / u.cost if u.cost else 0.0)
            for mode in totals:
                totals[mode]["cost"].append(found[mode].cost)
                totals[mode]["expanded"].append(found[mode].expanded)
                totals[mode]["ms"].append(found[mode + "_ms"])
    table = {m: dict(mean_cost=statistics.fmean(v["cost"]), mean_expanded=statistics.fmean(v["expanded"]),
                     mean_ms=statistics.fmean(v["ms"])) for m, v in totals.items()}
    return dict(pairs=pairs, table=table, astar_cost_mismatches=int(mismatches),
                heuristic_violations=int(heuristic_violations),
                greedy_suboptimal_pairs=int(greedy_worse),
                greedy_mean_excess_percent=statistics.fmean(excess) if excess else 0.0,
                seeds=list(seeds))


# ---------------------------------------------------------------------- E3 ----

def e3_policies(seeds, cfg, selected):
    """A/B/D, C at its frozen operating points, and O on identical seeded scenarios:
    means with 95% CIs, paired differences and fairness by hazard and distance band."""
    variants = variants_from(selected, cfg)
    per = defaultdict(lambda: defaultdict(list))
    fair = defaultdict(lambda: defaultdict(lambda: dict(eligible=0, placed=0, failed=0)))
    reasons = defaultdict(lambda: defaultdict(int))
    for seed in seeds:
        scenario, truth, stream = build_world(seed, cfg)
        for name, m in run_policies(scenario, truth, stream, variants).items():
            for key in ("coverage", "failed_rate", "success_coverage", "mean_minutes",
                        "expanded", "runtime_ms", "placed", "failed", "eligible"):
                per[name][key].append(m[key])
            for r in m["rows"]:
                for kind in ("hazard", "distance"):
                    cell = fair[name][(kind, r[kind])]
                    cell["eligible"] += r["eligible"]; cell["placed"] += r["placed"]; cell["failed"] += r["failed"]
            for reason, count in m["unplaced_reasons"].items():
                reasons[name][reason] += count
    summary = {name: {k: summarize(v) for k, v in d.items()} for name, d in per.items()}
    paired_rows = {}
    for c_label in selected:
        for other in ("A", "B", "D"):
            paired_rows[f"{c_label} - {other}"] = {
                k: paired(per[c_label][k], per[other][k])
                for k in ("success_coverage", "coverage", "failed_rate")}
    fairness = {name: [dict(kind=k[0], group=k[1], eligible=c["eligible"], placed=c["placed"],
                            failed=c["failed"],
                            coverage=100 * c["placed"] / c["eligible"] if c["eligible"] else None,
                            failed_rate=100 * c["failed"] / c["placed"] if c["placed"] else None)
                        for k, c in sorted(cells.items())]
                for name, cells in fair.items()}
    return dict(summary=summary, paired=paired_rows, fairness=fairness,
                frozen_parameters=selected,
                unplaced_reasons={n: dict(r) for n, r in reasons.items()}, seeds=list(seeds))


# ------------------------------------------------------------------ saving ----

def code_hash():
    h = hashlib.sha256()
    for path in sorted((ROOT / "dialysis" / "v2").glob("*.py")):
        h.update(path.read_bytes())
    return h.hexdigest()[:16]


def provenance(cfg, **extra):
    return dict(created_utc=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                python=sys.version.split()[0], platform=platform.platform(),
                numpy=np.__version__, scipy=scipy.__version__, code_hash=code_hash(),
                config=cfg.to_dict(), **extra)


def save_run(out_dir, results, cfg, label=""):
    """Write a NEW time-stamped folder (final outputs are never overwritten)."""
    out = Path(out_dir)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    run = out / f"run_{stamp}{('_' + label) if label else ''}"
    run.mkdir(parents=True, exist_ok=False)
    for name, payload in results.items():
        (run / f"{name}.json").write_text(json.dumps(payload, indent=1), encoding="utf-8")
    (out / "latest.txt").write_text(run.name, encoding="utf-8")
    return run
