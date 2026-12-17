"""SIMULATION SIDE. Policy O, the Oracle: plans with the hidden truth.

It is an unattainable upper-bound benchmark and is never deployable. Nothing in
the dashboard or the planner imports this file; only the experiments do.

The Oracle uses the same assignment code as every other policy; only its journey
legs differ: it checks each road against the true blocked windows at the moment
the vehicle would cross it, so its trips are valid by construction. (It does not
claim to find the cheapest possible time-dependent route: waiting is not modelled,
so earliest arrival is not always best. It is a feasibility benchmark.)
"""
import heapq
import itertools
import math

from .allocation import assign
from .plan import PlanResult
from .routing import Route
import time


class OracleRouter:
    def __init__(self, scenario, truth):
        self.scenario, self.truth = scenario, truth
        self.expanded = 0
        self._legs = {}

    def leg(self, src, dst, depart):
        key = (src, dst, depart)
        if key not in self._legs:
            self._legs[key] = self._search(src, dst, depart)
        return self._legs[key]

    def _search(self, src, dst, depart):
        tie = itertools.count()
        frontier = [(0.0, next(tie), src, (src,), ())]
        best = {src: 0.0}
        while frontier:
            minutes, _, node, nodes, edges = heapq.heappop(frontier)
            if minutes > best[node]:
                continue
            if node == dst:
                return Route(list(nodes), list(edges), minutes, minutes, 1.0, 0)
            self.expanded += 1
            for nxt, edge_id in self.scenario.adj[node]:
                e = self.scenario.edges[edge_id]
                enter = depart + minutes / 60
                if not self.truth.passable_during(edge_id, enter, enter + e.minutes / 60):
                    continue
                m = minutes + e.minutes
                if m < best.get(nxt, math.inf):
                    best[nxt] = m
                    heapq.heappush(frontier, (m, next(tie), nxt, nodes + (nxt,), edges + (edge_id,)))
        return None


def oracle_plan(scenario, truth, plan_time=None):
    plan_time = scenario.config.plan_time if plan_time is None else plan_time
    started = time.perf_counter()
    router = OracleRouter(scenario, truth)
    placements, reasons = assign(scenario, router, plan_time)
    return PlanResult("O", placements, reasons, router.expanded,
                      (time.perf_counter() - started) * 1000, "ucs-time-dependent")
