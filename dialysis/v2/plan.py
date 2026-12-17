"""PLANNER SIDE. Ties a policy, route search and exact matching into one plan.

plan() receives only the scenario (geography and requests) and a ReportStore
(received reports). It has no way to reach the hidden truth.
"""
import time
from dataclasses import dataclass

from . import routing
from .allocation import assign
from .policies import POLICIES
from .routing import WGraph
from . import reliability as rel


@dataclass
class PlanResult:
    policy: str
    placements: dict          # patient id -> Placement
    unplaced: dict            # patient id -> reason
    expanded: int             # search nodes opened
    runtime_ms: float
    search_mode: str


def build_graph(scenario, store, policy, plan_time, depart):
    """Weighted graph holding only the roads this policy is willing to use at `depart`."""
    cfg = scenario.config
    adj = {n.id: [] for n in scenario.nodes}
    for e in scenario.edges:
        v = policy.view(e, store.latest(e.id), plan_time, depart, cfg)
        if not v.usable:
            continue
        cost = rel.edge_cost(e.minutes, v.r, cfg.beta) if policy.uses_reliability else e.minutes
        for a, b in ((e.a, e.b), (e.b, e.a)):
            adj[a].append((b, e.id, cost, e.minutes, v.r))
    return WGraph(adj, [(n.x, n.y) for n in scenario.nodes], cfg.max_speed)


class PolicyRouter:
    """Finds journey legs for one policy, caching graphs and routes."""

    def __init__(self, scenario, store, policy, plan_time, mode):
        self.scenario, self.store, self.policy = scenario, store, policy
        self.plan_time, self.mode = plan_time, mode
        self.expanded = 0
        self._graphs, self._legs = {}, {}

    def leg(self, src, dst, depart):
        key_time = depart if self.policy.time_dependent else None
        key = (src, dst, key_time)
        if key not in self._legs:
            if key_time not in self._graphs:
                self._graphs[key_time] = build_graph(
                    self.scenario, self.store, self.policy, self.plan_time, depart)
            graph = self._graphs[key_time]
            route = routing.search(graph, src, dst, self.mode)
            if route is None:
                self.expanded += routing.count_expanded_on_failure(graph, src, dst, self.mode)
            else:
                self.expanded += route.expanded
                # policy C refuses journeys whose estimated reliability is too low
                if self.policy.uses_reliability and route.reliability < self.scenario.config.leg_min:
                    route = None
            self._legs[key] = route
        return self._legs[key]


def plan(scenario, store, policy_name, plan_time=None, mode="astar"):
    policy = POLICIES[policy_name]
    plan_time = scenario.config.plan_time if plan_time is None else plan_time
    started = time.perf_counter()
    router = PolicyRouter(scenario, store, policy, plan_time, mode)
    placements, reasons = assign(scenario, router, plan_time)
    return PlanResult(policy_name, placements, reasons, router.expanded,
                      (time.perf_counter() - started) * 1000, mode)
