"""Shared geometry for retracing and length-weighted Jaccard similarity."""

import math
from collections import defaultdict
from dataclasses import dataclass

from backend.geography import EARTH_M
from backend.optimization_config import OptimizationConfig


@dataclass(frozen=True)
class Edge:
    # Complex coordinates represent local east + north * 1j in meters.
    a: complex
    b: complex
    z0: float | None
    z1: float | None
    source: tuple[complex, complex]

    @property
    def length(self):
        return abs(self.b - self.a)

    def elevation(self, fraction):
        if self.z0 is not None and self.z1 is not None:
            return self.z0 + fraction * (self.z1 - self.z0)

    def section(self, start, end):
        delta = self.b - self.a
        return Edge(self.a + start * delta, self.a + end * delta,
                    self.elevation(start), self.elevation(end), self.source)


def chunks(coords, origin, chunk_m):
    """Canonical orientation and order remove dependence on traversal order."""
    lon, lat = origin
    scale = math.cos(math.radians(lat))

    def project(p):
        delta = math.remainder(p[0] - lon, 360)
        return EARTH_M * complex(math.radians(delta) * scale, math.radians(p[1] - lat))

    edges = []
    for p, q in zip(coords, coords[1:]):
        if tuple(p[:2]) > tuple(q[:2]):
            p, q = q, p
        a, b = project(p), project(q)
        edge = Edge(a, b, p[2] if len(p) > 2 else None,
                    q[2] if len(q) > 2 else None, (a, b))
        count = math.ceil(edge.length / chunk_m)
        for i in range(count):
            edges.append(edge.section(i / count, (i + 1) / count))
    return sorted(edges, key=lambda e: (e.a.real, e.a.imag, e.b.real, e.b.imag,
                                        e.z0 is None, e.z0, e.z1 is None, e.z1))


def clip(lo, hi, value, slope, limit):
    """Restrict an interval to |value + slope*x| <= limit."""
    if not slope:
        return (lo, hi) if abs(value) <= limit else (0., 0.)
    left, right = sorted((y - value) / slope for y in (-limit, limit))
    return max(lo, left), min(hi, right)


def straddles(source, line, radius):
    """Both ends lie beyond opposite sides of the other road's corridor."""
    a, b = line
    heading = (b - a) / abs(b - a)
    left, right = sorted(((p - a) / heading).imag for p in source)
    return left < -radius and right > radius


def overlap_interval(edge, previous, config):
    length = edge.length
    heading = (edge.b - edge.a) / length
    # Rotate into the edge frame, with x measured along its length.
    p = (previous.a - edge.a) / heading
    q = (previous.b - edge.a) / heading
    dx = q.real - p.real
    if not dx:
        return None
    slope = (q.imag - p.imag) / dx
    if abs(slope) > math.tan(math.radians(config.match_angle_deg)):
        return None
    if (straddles(edge.source, previous.source, config.crossing_clearance_m)
            and straddles(previous.source, edge.source, config.crossing_clearance_m)):
        return None
    lo, hi = max(0., min(p.real, q.real)), min(length, max(p.real, q.real))
    lo, hi = clip(lo, hi, p.imag - p.real * slope, slope, config.match_offset_m)
    if hi > lo and None not in (edge.z0, edge.z1, previous.z0, previous.z1):
        grade = (previous.z1 - previous.z0) / dx
        offset = previous.z0 - grade * p.real - edge.z0
        difference = grade - (edge.z1 - edge.z0) / length
        lo, hi = clip(lo, hi, offset, difference, config.match_vertical_m)
    return (lo, hi) if hi > lo else None


class RoadSet:
    """Index only the portions of each chunk not already represented."""

    def __init__(self, coords, origin, config):
        self.config = config
        self.cell = config.chunk_m + config.match_offset_m
        self.grid = defaultdict(list)
        self.edges = []
        pieces = chunks(coords, origin, config.chunk_m)
        self.total = math.fsum(edge.length for edge in pieces)
        if not self.total:
            raise ValueError("Road matching requires nonzero geometry.")
        for edge in pieces:
            for start, end in self.uncovered(edge):
                piece = edge.section(start / edge.length, end / edge.length)
                if piece.length:
                    self.grid[self.key(piece)].append(piece)
                    self.edges.append(piece)
        self.unique = math.fsum(edge.length for edge in self.edges)

    def key(self, edge):
        midpoint = (edge.a + edge.b) / 2
        return math.floor(midpoint.real / self.cell), math.floor(midpoint.imag / self.cell)

    def uncovered(self, edge):
        x, y = self.key(edge)
        matches = []
        # Matching midpoints are at most one cell width apart.
        for i in range(x - 1, x + 2):
            for j in range(y - 1, y + 2):
                for old in self.grid.get((i, j), ()):
                    interval = overlap_interval(edge, old, self.config)
                    if interval:
                        matches.append(interval)
        cursor = 0.
        for lo, hi in sorted(matches):
            if lo > cursor:
                yield cursor, lo
            cursor = max(cursor, hi)
        if cursor < edge.length:
            yield cursor, edge.length

    def shared_with(self, other):
        missing = math.fsum(b - a for edge in self.edges for a, b in other.uncovered(edge))
        return max(0., self.unique - missing)


def retracing(coords, config: OptimizationConfig) -> float:
    roads = RoadSet(coords, min(tuple(p[:2]) for p in coords), config)
    return max(0., 1 - roads.unique / roads.total)


def jaccard(a: RoadSet, b: RoadSet) -> float:
    """Both sets must use the same origin and config."""
    shared = min(a.unique, b.unique, (a.shared_with(b) + b.shared_with(a)) / 2)
    # Suppress projection roundoff at exact cutoffs before strict comparison.
    return round(min(1., shared / (a.unique + b.unique - shared)), a.config.similarity_decimals)


def similarity(first, second, config=OptimizationConfig()):
    origin = min(tuple(p[:2]) for coords in (first, second) for p in coords)
    return jaccard(RoadSet(first, origin, config), RoadSet(second, origin, config))


class GeometryCache:
    """Search-local cache. Coordinates include altitude and never depend on candidate IDs."""

    def __init__(self, config):
        self.config = config
        self.identities = {}
        self.lengths = {}
        self.pairs = {}
        self.hits = {"retracing": 0, "similarity": 0}

    def key(self, coords):
        # Intern each geometry once so pair entries store only two integers.
        points = tuple(map(tuple, coords))
        canonical = min(points, points[::-1])
        return self.identities.setdefault(canonical, len(self.identities))

    def retracing(self, coords):
        key = self.key(coords)
        if key in self.lengths:
            self.hits["retracing"] += 1
        else:
            self.lengths[key] = retracing(coords, self.config)
        return self.lengths[key]

    def similarity(self, a, b):
        key = frozenset((self.key(a), self.key(b)))
        if key in self.pairs:
            self.hits["similarity"] += 1
        else:
            self.pairs[key] = similarity(a, b, self.config)
        return self.pairs[key]
