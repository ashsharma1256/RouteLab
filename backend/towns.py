"""Local Massachusetts polygons, indexed by latitude for horizontal ray casting."""

import gzip
import json
from collections import defaultdict
from functools import cache
from pathlib import Path


BOUNDARIES = Path(__file__).with_name("ma-towns.json.gz")


@cache
def index():
    bands = defaultdict(list)
    if not BOUNDARIES.is_file():
        return bands
    with gzip.open(BOUNDARIES) as stream:
        for name, rings in json.load(stream):
            for ring in rings:
                for (x, y), (u, v) in zip(ring, ring[1:]):
                    if y == v:
                        continue
                    for band in range(int(min(y,v)*100), int(max(y,v)*100)+1):
                        bands[band].append((name, x, y, u, v))
    return bands


def town(x, y):
    # Odd crossing count implies containment. Interior holes cancel in pairs.
    inside = set()
    for name, a, b, c, d in index().get(int(y*100), ()):
        if (b > y) != (d > y) and x < a + (y-b)*(c-a)/(d-b):
            inside.symmetric_difference_update((name,))
    return min(inside, default=None)


def itinerary(coordinates):
    if not index():
        return [], False
    names = []
    complete = True
    for lon, lat, *_ in coordinates:
        name = town(lon, lat)
        if not name:
            complete = False
        elif not names or names[-1] != name:
            names.append(name)
    return names, complete
