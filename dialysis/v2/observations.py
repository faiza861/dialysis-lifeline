"""SIMULATION SIDE. Turns the hidden truth into delayed, noisy, incomplete reports.

This is the ONLY bridge from hidden truth to what the planner sees, and it is
deliberately lossy: only some roads are monitored, observations come every few
hours, reports arrive late, and a few are wrong or "unknown".
"""
import random

from .reportstore import Report


def generate_report_stream(scenario, truth, seed, horizon=30.0):
    """All reports that will ever exist up to `horizon`, sorted by arrival time."""
    cfg = scenario.config
    rng = random.Random(f"reports-{seed}")
    periods = dict(cfg.report_periods)       # busy roads are watched more often
    stream = []
    for e in scenario.edges:
        if rng.random() >= cfg.monitored_prob:
            continue                                    # this road is never reported
        period = periods[e.road_type]
        t = rng.uniform(0, period)
        while t <= horizon:
            status = "blocked" if truth.is_blocked_at(e.id, t) else "open"
            if rng.random() < cfg.unknown_prob:
                status = "unknown"
            elif rng.random() < cfg.noise_flip:
                status = "open" if status == "blocked" else "blocked"
            delay = rng.expovariate(1.0 / cfg.delay_mean)
            stream.append(Report(e.id, status, t, t + delay, "sensor-sim"))
            t += period
    stream.sort(key=lambda r: (r.received_at, r.edge_id))
    return stream
