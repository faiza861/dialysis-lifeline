"""PLANNER SIDE. The four deployable road-trust policies (the Oracle is in oracle.py).

Identical edge-case handling for every policy:
  * a road reported BLOCKED is never used
  * a road with NO report, or an "unknown" report, is not used (only C may use a
    conservative hazard prior, and it says so)
  * outward and return journeys are both required, each with its own departure time
  * reports that arrive after planning are ignored until the next replan

   A  trust any report that says "open", of any age (naive baseline)
   B  V1 rule: "open" and at most 3 h old at PLANNING time
   D  same 3 h rule, but age is measured at DEPARTURE time (isolates the timing fix)
   C  reliability-aware: r = r0*exp(-lam*age at departure); missing report -> hazard
      prior; roads below edge_min are dropped; cost = minutes + beta*(-ln r);
      a journey leg whose route reliability is below leg_min is rejected
"""
from dataclasses import dataclass

from . import reliability as rel


@dataclass(frozen=True)
class EdgeView:
    usable: bool
    r: float          # reliability used for the cost (1.0 when the policy does not estimate it)
    why: str


class Policy:
    name = "?"
    label = "?"
    time_dependent = False        # does the answer depend on the departure time?
    uses_reliability = False      # does the route cost include the reliability penalty?

    def view(self, edge, report, plan_time, depart, cfg):
        raise NotImplementedError


class TrustOpen(Policy):
    name, label = "A", "A: trust any open report"

    def view(self, edge, report, plan_time, depart, cfg):
        if report is None:
            return EdgeView(False, 1.0, "no report")
        if report.status != "open":
            return EdgeView(False, 1.0, f"reported {report.status}")
        return EdgeView(True, 1.0, "reported open")


class PlanningAge(Policy):
    name, label = "B", "B: V1 rule (age at planning)"

    def view(self, edge, report, plan_time, depart, cfg):
        base = TrustOpen().view(edge, report, plan_time, depart, cfg)
        if not base.usable:
            return base
        age = rel.age_hours(report.reported_at, plan_time)
        if age > cfg.max_age_hours:
            return EdgeView(False, 1.0, f"report {age:.1f} h old at planning")
        return base


class DepartureAge(Policy):
    name, label = "D", "D: departure-time age"
    time_dependent = True

    def view(self, edge, report, plan_time, depart, cfg):
        base = TrustOpen().view(edge, report, plan_time, depart, cfg)
        if not base.usable:
            return base
        age = rel.age_hours(report.reported_at, depart)
        if age > cfg.max_age_hours:
            return EdgeView(False, 1.0, f"report {age:.1f} h old at departure")
        return base


class ReliabilityAware(Policy):
    name, label = "C", "C: reliability-aware"
    time_dependent = True
    uses_reliability = True

    def view(self, edge, report, plan_time, depart, cfg):
        if report is not None and report.status == "blocked":
            return EdgeView(False, 1.0, "reported blocked")
        if report is not None and report.status == "open":
            r = rel.edge_reliability(rel.age_hours(report.reported_at, depart), cfg)
            why = "open report, decayed"
        else:                                     # missing or "unknown": use the prior
            r = rel.prior_reliability(edge.hazard, cfg)
            why = f"no usable report, {edge.hazard}-hazard prior"
        if r < cfg.edge_min:
            return EdgeView(False, r, f"reliability {r:.2f} below {cfg.edge_min}")
        return EdgeView(True, r, why)


POLICIES = {p.name: p for p in (TrustOpen(), PlanningAge(), DepartureAge(), ReliabilityAware())}
