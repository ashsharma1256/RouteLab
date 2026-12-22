"""Distance accounting shared by ORS traffic, surface and steepness models."""

import math
from collections import Counter

from backend.geography import distance


def number(x):
    return type(x) in (int, float) and math.isfinite(x)


def category(value):
    return int(value) if number(value) and int(value) == value else None


def from_ranges(rows, coords, length):
    """Assign each edge once. Conflicting labels leave that edge unknown."""
    labels = {}
    for row in rows:
        if not isinstance(row, (list, tuple)) or len(row) != 3:
            continue
        start, stop, value = row
        if type(start) != int or type(stop) != int or not 0 <= start < stop < len(coords):
            continue
        code = category(value)
        for i in range(start, stop):
            labels[i] = code if labels.get(i, code) == code else None
    totals = Counter()
    for i, (a, b) in enumerate(zip(coords, coords[1:])):
        totals[labels.get(i)] += distance(a[:2], b[:2])
    scale = length / sum(totals.values()) if sum(totals.values()) else 0
    return {k: v * scale for k, v in totals.items()}


def distribution(extra, coords, length, table, tolerance, *, unknown=None):
    """Return class fractions, coverage and provenance. None is the missing bin."""
    extra = extra if isinstance(extra, dict) else {}
    bins = Counter()
    summary = extra.get("summary")
    for row in summary if isinstance(summary, list) else []:
        if isinstance(row, dict) and number(row.get("distance")) and row["distance"] > 0:
            bins[category(row.get("value"))] += row["distance"]
    total = math.fsum(bins.values())
    source = "summary" if total else "missing"
    ranges = extra.get("values")
    if abs(total - length) > tolerance * length:
        if isinstance(ranges, list) and ranges:
            derived = from_ranges(ranges, coords, length)
            if any(code in table and dist > 0 for code, dist in derived.items()):
                bins, source = derived, "geometry"
        if source == "summary":
            source = "scaled excess" if total > length else "partial summary"

    # Every meter can contribute at most once. Shortfalls stay unclassified.
    divisor = max(length, math.fsum(bins.values()))
    shares = Counter()
    for code, meters in bins.items():
        if code in table and code != unknown:
            shares[code] += meters / divisor
    classified = math.fsum(v for k, v in bins.items() if k in table and k != unknown)
    coverage = min(1., classified / divisor)
    if coverage < 1:
        shares[unknown] = 1 - coverage
    return shares, coverage, source


def weighted(shares, table):
    return min(1., math.fsum(fraction * table[code] for code, fraction in shares.items()))


def traffic_exposure(shares, config):
    """Current model uses only waytype. Future traffic inputs belong here."""
    return weighted(shares, config.traffic)
