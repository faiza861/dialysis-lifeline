"""All V2 settings in one frozen dataclass, so every experiment can record exactly
which numbers it used. Every value is an ASSUMPTION, not a measured quantity."""
from dataclasses import asdict, dataclass, replace


@dataclass(frozen=True)
class V2Config:
    # ---- synthetic graph --------------------------------------------------
    n_nodes: int = 200
    n_patients: int = 35
    n_centres: int = 3
    knn: int = 3                      # each node is also linked to its 3 nearest nodes
    junction_share: float = 0.08
    speeds: tuple = (("main", 50.0), ("minor", 35.0), ("track", 25.0))   # km/h
    # ---- time, in hours from the start of the simulation ------------------
    plan_time: float = 6.0
    slot_starts: tuple = (9.0, 13.0, 17.0)
    session_hours: float = 4.0
    lead_hours: float = 2.0           # patient leaves home this long before the slot
    # ---- machines per centre and patient mix ------------------------------
    machines: tuple = (("general", 4), ("hbv", 1), ("hcv", 1))
    group_probs: tuple = (("general", 0.70), ("hbv", 0.15), ("hcv", 0.15))
    # ---- hidden flood (simulation side only) ------------------------------
    river_scale_km: float = 5.0       # flood exposure falls off with river distance
    block_peak_prob: float = 0.90     # chance a road AT the river is cut
    base_block_prob: float = 0.02     # chance of an unrelated blockage anywhere
    onset_range: tuple = (6.0, 14.0)  # when the flood reaches the river
    spread_kmh: float = 1.5           # speed of the flood front away from the river
    block_duration_range: tuple = (6.0, 24.0)
    # ---- report generation (simulation side only) -------------------------
    monitored_prob: float = 0.80      # share of roads that are ever reported
    report_periods: tuple = (("main", 1.5), ("minor", 4.0), ("track", 8.0))  # hours between observations
    delay_mean: float = 1.0           # mean hours between observation and arrival
    noise_flip: float = 0.05          # wrong status reported
    unknown_prob: float = 0.03        # "unknown" status reported
    # ---- reliability model (planner side) ---------------------------------
    r0: float = 0.99                  # reliability of a brand-new "open" report
    lam: float = 0.05                 # decay per hour of report age
    beta: float = 20.0                # minutes of cost per unit of -ln(reliability)
    edge_min: float = 0.20            # policy C ignores roads below this reliability
    leg_min: float = 0.30             # policy C rejects a journey leg below this
    max_age_hours: float = 3.0        # the V1 freshness rule, used by policies B and D
    priors: tuple = (("high", 0.50), ("medium", 0.80), ("low", 0.95))   # missing report

    def validate(self):
        problems = []
        if not 0 < self.r0 <= 1:
            problems.append("r0 must be in (0, 1]")
        if self.lam < 0 or self.beta < 0:
            problems.append("lam and beta must not be negative")
        if not 0 < self.edge_min <= 1 or not 0 < self.leg_min <= 1:
            problems.append("edge_min and leg_min must be in (0, 1]")
        if any(not 0 < p <= 1 for _, p in self.priors):
            problems.append("every prior must be in (0, 1]")
        if self.n_nodes < self.n_centres + 5:
            problems.append("too few nodes")
        if abs(sum(p for _, p in self.group_probs) - 1) > 1e-9:
            problems.append("group_probs must add up to 1")
        if problems:
            raise ValueError("; ".join(problems))
        return self

    def with_(self, **changes):
        return replace(self, **changes).validate()

    def to_dict(self):
        return asdict(self)

    @property
    def max_speed(self):
        return max(speed for _, speed in self.speeds)

    @property
    def prior_map(self):
        return dict(self.priors)
