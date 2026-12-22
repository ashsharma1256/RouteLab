"""Reproducible routing inputs and local moves. Never edit a parent's feature."""

import math
import random
from dataclasses import asdict, dataclass, replace

from backend import ors
from backend.candidates import snap_starts, waypoints
from backend.geography import Point, destination, distance


@dataclass(frozen=True)
class Proposal:
    method: str
    seed: int
    requested_m: float
    coordinates: tuple[Point, ...]

    def payload(self):
        if self.method == "round_trip":
            return ors.round_trip(*self.coordinates[0], self.requested_m, self.seed)
        return ors.directions(list(self.coordinates))

    def metadata(self):
        return asdict(self)


def explore(ride, start, seed, index):
    if ride.loop and index % 2 == 0 and ride.target_m <= ors.ROUND_TRIP_LIMIT_M:
        return Proposal("round_trip", seed, ride.target_m, (start,))
    points = waypoints(start, ride.target_m, ride.loop, random.Random(seed))
    return Proposal("waypoints", seed, ride.target_m, tuple(points))


def operation_weights(proposal, ride, settings, remaining):
    """A start move requires a Snap and a Directions call."""
    weights = dict(settings.operations)
    if proposal.method == "round_trip":
        del weights["move"], weights["edit"]
    if not ride.start_radius_m or remaining < 2:
        del weights["start"]
    return {op: w / sum(weights.values()) for op, w in weights.items()}


def corrected_length(proposal, observed, target, settings, rng):
    change = settings.correction_gain * (target / observed - 1)
    change += rng.uniform(-settings.distance_jitter, settings.distance_jitter)
    limit = settings.correction_limit
    length = proposal.requested_m * (1 + max(-limit, min(limit, change)))
    if proposal.method == "round_trip":
        return min(length, ors.ROUND_TRIP_LIMIT_M)
    return length


def bearing(a, b):
    lon, lat = map(math.radians, a)
    lon2, lat2 = map(math.radians, b)
    delta = lon2 - lon
    return math.atan2(math.sin(delta) * math.cos(lat2),
                      math.cos(lat) * math.sin(lat2) -
                      math.sin(lat) * math.cos(lat2) * math.cos(delta))


def refine(proposal, observed, op, ride, settings, rng, post):
    points = list(proposal.coordinates)
    start = points[0]
    length = proposal.requested_m

    def perturb(point):
        return destination(point, rng.random() * ride.target_m * settings.waypoint_step_fraction,
                           rng.random() * math.tau)

    if op == "distance":
        length = corrected_length(proposal, observed, ride.target_m, settings, rng)
        ratio = length / proposal.requested_m
        for i, p in enumerate(points[1:], 1):
            points[i] = destination(start, distance(start, p) * ratio, bearing(start, p))
    elif op == "start":
        step = rng.random() * min(settings.start_step_m, ride.start_radius_m)
        probe = destination(start, step, rng.random() * math.tau)
        if distance(ride.current, probe) > ride.start_radius_m:
            probe = destination(start, step, bearing(start, ride.current))
        matches = snap_starts(ride, [probe], post)
        if not matches or matches[0] == start:
            raise ors.NoRoute("No different in-radius start matched")
        points[0] = matches[0]
    elif op == "move":
        i = rng.randrange(1, len(points) - 1)
        points[i] = perturb(points[i])
    elif op == "edit":
        actions = ["replace"]
        if len(points) - 2 < settings.max_intermediate:
            actions.append("add")
        if len(points) > 3:
            actions.append("remove")
        action = rng.choice(actions)
        if action == "remove":
            points.pop(rng.randrange(1, len(points) - 1))
        else:
            # Insert between adjacent points or replace the point between two neighbors.
            span = 1 if action == "add" else 2
            left = rng.randrange(len(points) - span)
            a, b = points[left], points[left + span]
            midpoint = destination(a, distance(a, b) / 2, bearing(a, b))
            points[left + 1:left + span] = [perturb(midpoint)]
    else:
        raise ValueError("Unknown refinement operation.")
    if ride.loop and proposal.method == "waypoints":
        points[-1] = points[0]
    return replace(proposal, coordinates=tuple(points), requested_m=length)
