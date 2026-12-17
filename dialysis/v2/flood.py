"""SIMULATION SIDE. The hidden flood: when each road is really blocked.

The planner must never import this module. Only the report generator, the Oracle
and the evaluator may look at a HiddenTruth.

Assumptions (all invented, see V2Config): the flood front reaches the river at a
random onset time and moves away from it; a road at distance d from the river is
cut with probability block_peak_prob * exp(-d / river_scale_km); a cut road stays
blocked for a random 6-24 hours; 2% of roads are blocked by unrelated causes.
"""
import math
import random
from dataclasses import dataclass


@dataclass
class HiddenTruth:
    windows: dict        # edge id -> list of (start, end) hours when the road is blocked
    onset: float         # when the flood reached the river

    def is_blocked_at(self, edge_id, t):
        return any(a <= t < b for a, b in self.windows.get(edge_id, ()))

    def passable_during(self, edge_id, t0, t1):
        """True if the road is open for the WHOLE crossing from t0 to t1."""
        return not any(a < t1 and t0 < b for a, b in self.windows.get(edge_id, ()))

    def depth_at(self, edge_id, t):
        """Illustrative water depth in cm: above 30 cm the road counts as blocked."""
        for a, b in self.windows.get(edge_id, ()):
            if a <= t < b:
                return 35.0 + 25.0 * min(1.0, (t - a) / 2.0)
        return 5.0


def simulate_flood(scenario, seed):
    """Same scenario + same seed -> the same hidden truth."""
    cfg = scenario.config
    rng = random.Random(f"flood-{seed}")        # separate stream from the scenario's
    onset = rng.uniform(*cfg.onset_range)
    windows = {}
    for e in scenario.edges:
        p = cfg.block_peak_prob * math.exp(-e.river_km / cfg.river_scale_km)
        if rng.random() < p:
            start = max(0.0, onset + e.river_km / cfg.spread_kmh + rng.gauss(0, 1.0))
            windows[e.id] = [(start, start + rng.uniform(*cfg.block_duration_range))]
        elif rng.random() < cfg.base_block_prob:
            start = rng.uniform(0, 24)
            windows[e.id] = [(start, start + rng.uniform(2, 10))]
    return HiddenTruth(windows, onset)
