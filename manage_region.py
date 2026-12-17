"""Create and check a region file (your places, roads, centres and machines).

    python manage_region.py template > region.json     a small example to edit
    python manage_region.py check region.json          reports every problem it finds
"""
import json
import sys

from dialysis.region import TEMPLATE, RegionError, load_region


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["template"]:
        print(json.dumps(TEMPLATE, indent=2))
    elif len(argv) == 2 and argv[0] == "check":
        try:
            world, warnings = load_region(argv[1])
        except RegionError as error:
            raise SystemExit(f"Not valid: {error}")
        print(f"OK: {world.name}: {len(world.places)} places, {len(world.roads)} roads, "
              f"{len(world.centres)} centre(s), "
              f"{sum(len(c['machines']) for c in world.centres.values())} machines.")
        for w in warnings:
            print("Warning:", w)
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
