"""PLANNER SIDE. The road reports the planner is allowed to see.

A report says what someone SAW at reported_at and reached the planner at
received_at (reports are delayed). The store only ever holds reports that have
already been received, and keeps the newest observation per road.
"""
from dataclasses import dataclass

STATUSES = ("open", "blocked", "unknown")


@dataclass(frozen=True)
class Report:
    edge_id: int
    status: str
    reported_at: float     # hour when the road was observed
    received_at: float     # hour when the report reached the planner
    source: str = "field"

    def __post_init__(self):
        if self.status not in STATUSES:
            raise ValueError(f"status must be one of {STATUSES}")
        if self.received_at < self.reported_at:
            raise ValueError("a report cannot arrive before it was made")


class ReportStore:
    def __init__(self, reports, now):
        """Keep reports received up to `now`; newest observation per road wins."""
        self.now = now
        self._latest = {}
        for r in reports:
            if r.received_at > now:
                continue                       # not here yet: the planner cannot know it
            old = self._latest.get(r.edge_id)
            if old is None or r.reported_at > old.reported_at:
                self._latest[r.edge_id] = r

    def latest(self, edge_id):
        return self._latest.get(edge_id)

    def all(self):
        """Every report the planner holds (newest per road)."""
        return list(self._latest.values())

    def __len__(self):
        return len(self._latest)
