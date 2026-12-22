"""Offline sensitivity experiments. Artificial grids have no local map data."""

import math
import random
from collections import Counter
from unittest.mock import patch

from backend import ors
from backend.api import Limiter
from backend.benchmark import pair
from backend.candidates import Ride, waypoints
from backend.geography import EARTH_M, distance
from backend.optimization_config import BENCHMARK_LOCATIONS, BENCHMARK_SEEDS, SIMULATED_GRIDS_M


def artificial_router(center, spacing):
    """Round control points to a grid. Approximate road length with axis-aligned legs."""
    lon, lat = center
    dx = math.degrees(spacing / EARTH_M) / math.cos(math.radians(lat))
    dy = math.degrees(spacing / EARTH_M)

    def snap(point):
        return (lon + round((point[0] - lon) / dx) * dx,
                lat + round((point[1] - lat) / dy) * dy)

    def route(url, body, key):
        if url == ors.SNAP_URL:
            return {"locations": [{"location": snap(p)} for p in body["locations"]]}
        points = body["coordinates"]
        if "options" in body:
            trip = body["options"]["round_trip"]
            points = waypoints(points[0], trip["length"], True, random.Random(trip["seed"]))
        coords = [snap(points[0])]
        for point in points[1:]:
            x, y = snap(point)
            coords.extend([(x, coords[-1][1]), (x, y)])
        length = sum(distance(a, b) for a, b in zip(coords, coords[1:]))
        return {"features": [{"geometry": {"type": "LineString", "coordinates": coords},
                              "properties": {"summary": {"distance": length}}}]}
    return route


def simulate():
    wins, attempts, successes = Counter(), Counter(), Counter()
    for center, spacing in zip(BENCHMARK_LOCATIONS.values(), SIMULATED_GRIDS_M, strict=True):
        for seed in BENCHMARK_SEEDS:
            ride = Ride(center, 10000, 30000, True, 5, seed)
            with patch.object(ors, "post_json", new=artificial_router(center, spacing)):
                result = pair(ride, "offline", "quick", "low", "moderate", Limiter())
            print("Synthetic grid", spacing, seed, result["winner"],
                  [(k, v["count"], v["mean"]) for k, v in result["matched"].items()], flush=True)
            wins[result["winner"]] += 1
            report = result["runs"]["optimized"]["diagnostics"]
            attempts.update(report["attempts"])
            successes.update(report["successes"])
    print("Synthetic wins", dict(wins), "attempts", dict(attempts), "successes", dict(successes))


if __name__ == "__main__":
    simulate()
