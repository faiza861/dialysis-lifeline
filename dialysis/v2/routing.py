"""PLANNER SIDE. A*, uniform-cost search and greedy best-first on ONE cost definition.

The cost of a road is whatever the policy put into the weighted graph
(travel minutes, plus beta * -ln(reliability) for policy C). It is never below
the road's travel minutes, and the heuristic is straight-line distance at the
fastest speed in the scenario, so

    h(n) <= cheapest remaining cost      (admissible)
    h(a) <= cost(a, b) + h(b)            (consistent, by the triangle inequality)

provided every road is at least as long as the straight line between its ends
(the generator guarantees this and the tests verify it). Then A* returns the
same cost as UCS. Greedy ignores cost-so-far and is NOT guaranteed optimal.
"""
import heapq
import itertools
import math
from dataclasses import dataclass


@dataclass
class WGraph:
    adj: dict          # node -> [(neighbour, edge_id, cost, minutes, r)]
    xy: list           # node -> (x_km, y_km)
    max_speed: float   # km/h, for the heuristic

    def h(self, a, b):
        (x1, y1), (x2, y2) = self.xy[a], self.xy[b]
        return math.hypot(x1 - x2, y1 - y2) / self.max_speed * 60


@dataclass
class Route:
    nodes: list
    edges: list
    cost: float
    minutes: float
    reliability: float
    expanded: int


def search(graph, start, goal, mode="astar"):
    """Return a Route, or None if the goal cannot be reached. Counts expanded nodes."""
    if mode not in ("astar", "ucs", "greedy"):
        raise ValueError(f"unknown search mode: {mode}")
    tie = itertools.count()                     # keeps heap comparisons simple
    # entry: (priority, tie, g, node, minutes, reliability, nodes, edges)
    frontier = [(0.0, next(tie), 0.0, start, 0.0, 1.0, (start,), ())]
    best, expanded = {start: 0.0}, 0
    while frontier:
        _, _, g, node, minutes, rel, nodes, edges = heapq.heappop(frontier)
        if g > best[node]:
            continue                            # stale entry
        if node == goal:
            return Route(list(nodes), list(edges), g, minutes, rel, expanded)
        expanded += 1
        for nxt, edge_id, cost, mins, r in graph.adj[node]:
            ng = g + cost
            if ng < best.get(nxt, math.inf):
                best[nxt] = ng
                h = graph.h(nxt, goal)
                priority = {"astar": ng + h, "ucs": ng, "greedy": h}[mode]
                heapq.heappush(frontier, (priority, next(tie), ng, nxt, minutes + mins,
                                          rel * r, nodes + (nxt,), edges + (edge_id,)))
    return None


def count_expanded_on_failure(graph, start, goal, mode):
    """A failed search still did work; return how many nodes it opened."""
    tie = itertools.count()
    frontier, best, expanded = [(0.0, next(tie), 0.0, start)], {start: 0.0}, 0
    while frontier:
        _, _, g, node = heapq.heappop(frontier)
        if g > best[node]:
            continue
        expanded += 1
        for nxt, _, cost, _, _ in graph.adj[node]:
            if g + cost < best.get(nxt, math.inf):
                best[nxt] = g + cost
                heapq.heappush(frontier, (g + cost, next(tie), g + cost, nxt))
    return expanded
