"""Shared helpers for the tests: build a planning context from a world."""
from dialysis import ml
from dialysis.knowledge import build_facts
from dialysis.scheduler import build_domains
from dialysis.search import build_graph
from dialysis.world import demo_world, road_key


def build(world=None):
    """Run the pipeline up to the domains. Returns a dict of the pieces."""
    world = world or demo_world()
    facts = build_facts(world)
    model = ml.get_models()["regressor"]
    graphs = {v: build_graph(world, facts, v, model) for v in ml.SPEED}
    domains, reasons = build_domains(world, facts, graphs)
    return dict(world=world, facts=facts, graphs=graphs,
                domains=domains, reasons=reasons)


def set_road(world, a, b, **changes):
    """Change one road in a world (tests only)."""
    for r in world.roads:
        if road_key(r["a"], r["b"]) == road_key(a, b):
            r.update(changes)
            return r
    raise KeyError(f"{a}-{b}")


def patient(world, pid):
    return next(p for p in world.patients if p["id"] == pid)
