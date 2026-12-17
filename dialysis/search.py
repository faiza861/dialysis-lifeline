"""Labs 4-6: time-aware route search.

A* is the main router. Uniform-cost search (UCS) and greedy best-first are
included so they can be compared with it.

    mode      priority   cheapest route guaranteed?
    astar     g + h      yes (h never overestimates and is consistent)
    ucs       g          yes
    greedy    h          NO (it ignores the cost already paid)

BFS is not used: it minimises the NUMBER of roads, not minutes.
DFS is not used: it does not guarantee a cheapest route.
"""
import heapq
from collections import namedtuple
from dataclasses import dataclass

import pandas as pd

from . import config
from .knowledge import road_problem
from .world import road_key

# path is a list of place names (None if unreachable); minutes is the cost;
# expanded counts the nodes the search had to open (smaller = less work).
SearchResult = namedtuple("SearchResult", "path minutes expanded")


@dataclass
class RoadGraph:
    edges: dict    # place -> list of (neighbour, minutes, closes_at_hour)
    coords: dict   # place -> (x_km, y_km), used by the heuristic

    def heuristic(self, node, goal):
        """Straight-line minutes at top speed: never more than the real cost."""
        (x1, y1), (x2, y2) = self.coords[node], self.coords[goal]
        km = ((x1 - x2) ** 2 + (y1 - y2) ** 2) ** 0.5
        return km / config.MAX_SPEED_KMH * 60


def build_graph(world, facts, vehicle, travel_model):
    """Keep only roads this vehicle may use, then predict minutes for each.

    The model predicts all roads in ONE batch call (much faster than one call
    per road). Each prediction is raised to at least the top-speed time of the
    straight line, so the A* heuristic can never overestimate.
    """
    usable = [r for r in world.roads
              if road_problem(facts, road_key(r["a"], r["b"]), vehicle) is None]
    coords = {n: (p["x"], p["y"]) for n, p in world.places.items()}
    edges = {n: [] for n in world.places}
    if usable:
        rows = pd.DataFrame([dict(km=r["km"], water_cm=r["water_cm"],
                                  rain_mm=config.RAIN_MM, vehicle=vehicle)
                             for r in usable])
        for road, predicted in zip(usable, travel_model.predict(rows)):
            straight = world.straight_km(road["a"], road["b"])
            floor = max(road["km"], straight) / config.MAX_SPEED_KMH * 60
            minutes = max(float(predicted), floor)
            edges[road["a"]].append((road["b"], minutes, road["closes_at"]))
            edges[road["b"]].append((road["a"], minutes, road["closes_at"]))
    for neighbours in edges.values():
        neighbours.sort()          # repeatable order, whatever order roads were listed in
    return RoadGraph(edges, coords)


def search(graph, start, goal, depart_hour, mode="astar", ignore_closing=False):
    """Find a route from start to goal leaving at depart_hour.

    A road may be used only if the vehicle finishes crossing it before it
    closes. Arriving earlier is never worse, so cheapest-first stays correct.
    ignore_closing=True is used only to explain WHY a route failed.
    """
    if mode not in ("astar", "ucs", "greedy"):
        raise ValueError(f"unknown search mode: {mode}")
    if start not in graph.edges or goal not in graph.edges:
        return SearchResult(None, None, 0)
    # entries: (priority, cost so far, path so far, place) - the path breaks
    # ties, so equal-cost routes always resolve the same way (reproducible)
    frontier = [(0.0, 0.0, (start,), start)]
    best, expanded = {start: 0.0}, 0
    while frontier:
        _, g, path, node = heapq.heappop(frontier)
        if g > best[node]:
            continue                      # stale queue entry (a better one exists)
        if node == goal:
            return SearchResult(list(path), g, expanded)
        expanded += 1
        for nxt, cost, closes in graph.edges[node]:
            ng = g + cost
            if not ignore_closing and depart_hour + ng / 60 > closes:
                continue                  # road would be closed by then
            if ng < best.get(nxt, float("inf")):
                best[nxt] = ng
                h = graph.heuristic(nxt, goal)
                priority = {"astar": ng + h, "ucs": ng, "greedy": h}[mode]
                heapq.heappush(frontier, (priority, ng, path + (nxt,), nxt))
    return SearchResult(None, None, expanded)
