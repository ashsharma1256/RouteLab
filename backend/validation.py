"""Offline analysis of existing exports. No live calls or file writes."""

import json
import math
import random
from statistics import median

from backend.benchmark import metrics
from backend.geography import destination, distance
from backend.geometry_matching import similarity
from backend.optimization_config import BENCHMARK_SEEDS, CALIBRATION_STEPS_M, SAMPLE_STRIDES
from backend.ors import ROOT
from backend.selection import select


def routes(name):
    data = json.loads((ROOT / name).read_text())
    return [f for f in data["features"] if f["properties"]["kind"] == "route"]


def sampling(features):
    lengths = []
    sensitivity = {}
    for feature in features:
        coords = feature["geometry"]["coordinates"]
        lengths.extend(distance(a[:2], b[:2]) for a, b in zip(coords, coords[1:]))
    for stride in SAMPLE_STRIDES:
        scores = []
        for feature in features:
            coords = feature["geometry"]["coordinates"]
            sparse = coords[:-1:stride] + [coords[-1]]
            scores.append(similarity(coords, sparse))
        sensitivity[stride] = dict(minimum=min(scores), median=median(scores))
    return dict(edges=len(lengths), median_m=median(lengths), max_m=max(lengths),
                p95_m=sorted(lengths)[math.ceil(.95 * len(lengths)) - 1],
                downsampling=sensitivity)


def perturbations(features):
    """Measure changes to proposal chords only, without assuming ORS road choices."""
    results = {}
    for kind in ("start", "waypoint"):
        for step in CALIBRATION_STEPS_M:
            changes = []
            for f in features:
                p = f["properties"]
                if p["method"] != "waypoints":
                    continue
                points = p["proposal"]["coordinates"]
                for seed in BENCHMARK_SEEDS:
                    rng = random.Random(seed)
                    moved = list(points)
                    i = 0 if kind == "start" else rng.randrange(1, len(points) - 1)
                    moved[i] = destination(points[i], step * rng.random(), math.tau * rng.random())
                    if p["loop"]:
                        moved[-1] = moved[0]
                    def length(path):
                        return sum(distance(a, b) for a, b in zip(path, path[1:]))
                    changes.append(abs(length(moved) - length(points)))
            if changes:
                results[f"{kind}_{step}m"] = dict(trials=len(changes), median_change_m=median(changes))
    return results


def analyze():
    archive = routes("candidates.geojson")
    saved = routes("selected.geojson")
    selected, report = select(archive)
    if saved != selected:
        raise ValueError("Exports do not match. Use files from the same optimization run.")
    initial = [r for r in archive if r["properties"]["phase"] == "initial"]
    parents = {r["properties"]["candidate_id"]: r for r in archive}
    deltas = []
    for feature in archive:
        p = feature["properties"]
        if p.get("parent_id") is None:
            continue
        parent = parents[p["parent_id"]]
        old = parent["properties"]
        deltas.append(dict(op=p["operation"], parent=old["candidate_id"], child=p["candidate_id"],
                           delta_J=p["scoring"]["J"] - old["scoring"]["J"],
                           error_change_m=p["feasibility"]["absolute_error_m"]
                           - old["feasibility"]["absolute_error_m"],
                           overlap=similarity(parent["geometry"]["coordinates"],
                                              feature["geometry"]["coordinates"])))
    for pair in report["pairwise"]:
        a, b = (parents[pair[k]]["geometry"]["coordinates"] for k in ("candidate", "selected"))
        if similarity(a, b) != pair["similarity"]:
            raise ValueError("Inconsistent selected-route overlap.")
    fresh = [f for f in archive if f["properties"]["phase"] != "refine"]
    return dict(initial=metrics(*select(initial)), without_children=metrics(*select(fresh)),
                final=metrics(selected, report),
                children=deltas, sampling=sampling(archive), proposal_tests=perturbations(initial))


if __name__ == "__main__":
    print(json.dumps(analyze(), indent=2))
