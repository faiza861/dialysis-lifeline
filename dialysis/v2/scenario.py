"""A reproducible synthetic rural catchment: roads, villages, centres, machines, patients.

Nothing here is a real place. The same seed always gives the same scenario.
The scenario holds only things the planner is allowed to know (geography and
requests). The hidden flood lives in flood.py.
"""
import math
import random
from dataclasses import dataclass, field

import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import minimum_spanning_tree

from .config import V2Config


@dataclass(frozen=True)
class Node:
    id: int
    x: float
    y: float
    kind: str            # village | junction | centre
    river_km: float      # distance to the river (public geography)
    hazard: str          # high | medium | low  (a synthetic hazard band)


@dataclass(frozen=True)
class Edge:
    id: int
    a: int
    b: int
    km: float
    road_type: str
    speed: float         # baseline km/h
    river_km: float      # distance of the road's midpoint to the river
    hazard: str

    @property
    def minutes(self):
        return self.km / self.speed * 60


@dataclass(frozen=True)
class Machine:
    id: str
    centre: int          # node id of the centre
    group: str


@dataclass(frozen=True)
class Patient:
    id: str
    home: int
    group: str


@dataclass
class Scenario:
    seed: int
    config: V2Config
    nodes: list
    edges: list
    machines: list
    patients: list
    operational: dict                 # centre node id -> bool (power and water ok)
    adj: dict = field(default_factory=dict)   # node id -> [(neighbour, edge id)]

    def centres(self):
        return sorted(self.operational)

    def edge_between(self, a, b):
        return next(e for n, eid in self.adj[a] if n == b for e in [self.edges[eid]])

    def distance_km(self, a, b):
        na, nb = self.nodes[a], self.nodes[b]
        return math.hypot(na.x - nb.x, na.y - nb.y)

    def slots(self):
        return list(self.config.slot_starts)


def hazard_band(river_km):
    """Synthetic hazard band from distance to the river."""
    return "high" if river_km < 3 else "medium" if river_km < 8 else "low"


def river_x(y, side, phase):
    """The river is a gently winding north-south line."""
    return 0.5 * side + 0.12 * side * math.sin(2 * math.pi * y / side + phase)


def generate_scenario(seed, cfg=None):
    cfg = (cfg or V2Config()).validate()
    rng = random.Random(seed)
    n = cfg.n_nodes
    side = 2.8 * math.sqrt(n)                 # keeps road density similar at any size
    phase = rng.uniform(0, 2 * math.pi)
    xy = np.array([[rng.uniform(0, side), rng.uniform(0, side)] for _ in range(n)])

    # centres: the nodes closest to three fixed spots on the map
    spots = [(0.25, 0.5), (0.75, 0.5), (0.5, 0.85), (0.5, 0.15)][:cfg.n_centres]
    centres = []
    for fx, fy in spots:
        order = np.argsort(np.hypot(xy[:, 0] - fx * side, xy[:, 1] - fy * side))
        centres.append(int(next(i for i in order if int(i) not in centres)))
    others = [i for i in range(n) if i not in centres]
    rng.shuffle(others)
    junctions = set(others[:int(cfg.junction_share * n)])

    nodes = []
    for i in range(n):
        d = abs(xy[i, 0] - river_x(xy[i, 1], side, phase))
        kind = "centre" if i in centres else "junction" if i in junctions else "village"
        nodes.append(Node(i, float(xy[i, 0]), float(xy[i, 1]), kind, float(d), hazard_band(d)))

    # roads: minimum spanning tree (so everything is connected) + 3 nearest neighbours
    dist = np.hypot(xy[:, None, 0] - xy[None, :, 0], xy[:, None, 1] - xy[None, :, 1])
    pairs = set()
    mst = minimum_spanning_tree(csr_matrix(dist + 1e-9)).tocoo()
    pairs.update((int(min(a, b)), int(max(a, b))) for a, b in zip(mst.row, mst.col))
    for i in range(n):
        for j in np.argsort(dist[i])[1:cfg.knn + 1]:
            pairs.add((min(i, int(j)), max(i, int(j))))
    speeds = dict(cfg.speeds)
    edges = []
    for a, b in sorted(pairs):
        road_type = rng.choices(list(speeds), weights=[2, 3, 2])[0]
        km = float(dist[a, b]) * rng.uniform(1.05, 1.35)     # never shorter than a straight line
        mid_x, mid_y = (xy[a, 0] + xy[b, 0]) / 2, (xy[a, 1] + xy[b, 1]) / 2
        d = abs(mid_x - river_x(mid_y, side, phase))
        edges.append(Edge(len(edges), a, b, km, road_type, speeds[road_type], float(d), hazard_band(d)))

    machines = [Machine(f"M{c}-{group}{k + 1}", c, group)
                for c in centres for group, count in cfg.machines for k in range(count)]
    villages = [nd.id for nd in nodes if nd.kind == "village"]
    groups, weights = zip(*cfg.group_probs)
    patients = [Patient(f"P{k + 1:03d}", rng.choice(villages), rng.choices(groups, weights)[0])
                for k in range(cfg.n_patients)]

    scenario = Scenario(seed, cfg, nodes, edges, machines, patients, {c: True for c in centres})
    adj = {i: [] for i in range(n)}
    for e in edges:
        adj[e.a].append((e.b, e.id))
        adj[e.b].append((e.a, e.id))
    scenario.adj = adj
    return scenario
