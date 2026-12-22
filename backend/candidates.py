"""Generate unranked cycling candidates. All distances here are meters."""

import math
import random
from collections import Counter
from dataclasses import dataclass

import requests

from backend import ors
from backend.optimization_config import GENERATION_RESERVE
from backend.geography import Point, destination, distance


@dataclass(frozen=True)
class Ride:
    current: Point
    start_radius_m: float
    target_m: float
    loop: bool
    count: int
    seed: int | None = None

    def __post_init__(self):
        lon, lat = self.current
        if not (-180 <= lon <= 180 and -90 <= lat <= 90):
            raise ValueError("Invalid current longitude or latitude.")
        if not 0 <= self.start_radius_m < math.inf:
            raise ValueError("Start radius must be finite and nonnegative.")
        if not 0 < self.target_m < math.inf or self.count < 1:
            raise ValueError("Supply a positive finite ride distance and positive count.")


def point(coords) -> Point:
    lon, lat = coords[:2]
    if not (-180 <= lon <= 180 and -90 <= lat <= 90):
        raise ValueError("Invalid network coordinate.")
    return lon, lat


def find_starts(ride: Ride, rng: random.Random, key: str, *, post=None) -> list[Point]:
    """Probe different sectors in one batch. Only keep cycling-road matches."""
    probes = [ride.current]
    if ride.start_radius_m:
        n = min(24, max(6, 2 * ride.count))
        offset = rng.random() * math.tau
        for i in range(n):
            bearing = offset + math.tau * i / n
            radius = ride.start_radius_m * math.sqrt(rng.random())
            probes.append(destination(ride.current, radius, bearing))

    starts = snap_starts(ride, probes, post or (lambda url, body: ors.post_json(url, body, key)))
    rng.shuffle(starts)
    return starts


def snap_starts(ride, probes, post):
    # ORS needs a positive network search distance, even for exact starts.
    payload = {"locations": probes, "radius": max(1, min(1000, ride.start_radius_m))}
    matches = post(ors.SNAP_URL, payload)["locations"]
    starts = []
    for match in matches:
        if match:
            start = point(match["location"])
            if distance(ride.current, start) <= ride.start_radius_m and start not in starts:
                starts.append(start)
    return starts


def waypoints(start: Point, target_m: float, loop: bool, rng: random.Random) -> list[Point]:
    """Reserve some distance for road detours around the idealized shape."""
    length = target_m / 1.3
    heading = rng.random() * math.tau
    turn = rng.choice([-1, 1])
    if loop:
        # An equilateral triangle has three equal legs and a 60 degree apex.
        side = length / 3
        return [start, destination(start, side, heading),
                destination(start, side, heading + turn * math.pi / 3), start]

    # Two equal legs with a 30 degree change in direction.
    middle = destination(start, length / 2, heading)
    end = destination(middle, length / 2, heading + turn * math.pi / 6)
    return [start, middle, end]


def candidate(data: dict, ride: Ride, selected: Point, method: str,
              seed: int, number: int) -> dict:
    feature = ors.extract_route(data)
    coords = feature["geometry"]["coordinates"]
    start = point(coords[0])
    offset = distance(ride.current, start)

    info = feature["properties"]
    # Requests from this generator always use the cycling-road endpoint.
    info["profile"] = info.get("profile") or "cycling-road"
    if info["ascent_m"] is None and all(
        isinstance(c, (tuple, list)) and len(c) >= 3 and isinstance(c[2], (float, int)) for c in coords
    ):
        info["ascent_m"] = sum(max(0, b[2] - a[2]) for a, b in zip(coords, coords[1:]))
        info["ascent_source"] = "vertex_differences"
    else:
        info["ascent_source"] = "ors" if info["ascent_m"] is not None else None
    info.update(kind="route", candidate_id=number, method=method, seed=seed,
                selected_start=selected, actual_start=start, start_distance_m=offset,
                target_m=ride.target_m, loop=ride.loop)
    return feature


def generate(ride: Ride, key: str, *, gateway=None) -> tuple[list[dict], Counter]:
    """Stop on service failures. Bound retries for individual unroutable shapes."""
    rng = random.Random(ride.seed)
    routes = []
    issues = Counter()
    try:
        post = gateway.post if gateway else lambda url, body: ors.post_json(url, body, key)
        starts = find_starts(ride, rng, key, post=post)
        if not starts:
            reason = ("No exact cycling-road match at current location"
                      if ride.start_radius_m == 0 else "No cycling-road starts found in radius")
            return [], Counter({reason: 1})

        first_seed = rng.randrange(1_000_000_000)
        for attempt in range(ride.count + GENERATION_RESERVE):
            start = starts[attempt % len(starts)]
            seed = (first_seed + attempt) % 2_147_483_647
            if ride.loop and attempt % 2 == 0 and ride.target_m <= ors.ROUND_TRIP_LIMIT_M:
                method = "round_trip"
                payload = ors.round_trip(*start, ride.target_m, seed)
            else:
                method = "waypoints"
                points = waypoints(start, ride.target_m, ride.loop, random.Random(seed))
                payload = ors.directions(points)
            try:
                data = post(ors.URL, payload)
                feature = candidate(data, ride, start, method, seed, len(routes) + 1)
                feature["properties"]["proposal"] = dict(
                    method=method, seed=seed, requested_m=ride.target_m,
                    coordinates=tuple(map(tuple, payload["coordinates"])))
                routes.append(feature)
            except ors.NoRoute as exc:
                issues[str(exc)] += 1
            if len(routes) == ride.count:
                break
    except requests.RequestException:
        issues["ORS connection or response failed. Retry later."] += 1
    except (KeyError, TypeError, IndexError, AttributeError):
        issues["Malformed ORS response"] += 1
    except ValueError as exc:
        issues[str(exc)] += 1
    return routes, issues


def collection(ride: Ride, routes: list[dict]) -> dict:
    def marker(location: Point, **properties) -> dict:
        return {"type": "Feature", "geometry": {"type": "Point", "coordinates": location},
                "properties": properties}

    features = [marker(ride.current, kind="current_location", start_radius_m=ride.start_radius_m)]
    for route in routes:
        info = route["properties"]
        features.append(marker(info["actual_start"], kind="cycling_start",
                               candidate_id=info["candidate_id"],
                               start_distance_m=info["start_distance_m"]))
        features.append(route)
    return {"type": "FeatureCollection", "features": features}
