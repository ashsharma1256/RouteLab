"""Paired ORS experiments. Dry-run unless --live is explicitly supplied."""

import argparse
import json
import sys
import time
from statistics import mean

from backend import ors
from backend.api import Limiter
from backend.candidates import Ride, collection
from backend.optimization_config import (BENCHMARK_LOCATIONS, BENCHMARK_SEEDS, BUDGETS,
                                         TARGETS, WEIGHTS, OptimizationConfig, StopConfig)
from backend.optimizer import BUDGET_STOP, QUALITY_STOP, optimize
from backend.selection import select


def metrics(routes, report):
    scores = [route["properties"]["scoring"]["J"] for route in routes]
    if scores != sorted(scores) or any(not r["properties"]["feasibility"]["feasible"] for r in routes):
        raise ValueError("Invalid ranking or infeasible recommendation")
    pairs = report["pairwise"]
    if (len(pairs) != len(scores) * (len(scores) - 1) // 2
            or any(not 0 <= pair["similarity"] <= report["threshold"] for pair in pairs)):
        raise ValueError("Incomplete or invalid pairwise similarity report")
    return dict(best=min(scores, default=None), mean=mean(scores) if scores else None,
                worst=max(scores, default=None), count=len(scores), pairwise=pairs,
                candidates=report["total"], feasible=report["feasible"],
                feasible_rate=report["feasible"] / report["total"] if report["total"] else None)


def winner(a, b):
    """Only compare mean quality for equal, nonempty recommendation counts."""
    if not a["count"] or a["count"] != b["count"]:
        return "incomparable"
    if a["mean"] == b["mean"]:
        return "tie"
    return "random" if a["mean"] < b["mean"] else "optimized"


def export_routes(folder, ride, method, chosen):
    """Write one map per arm, outside benchmark timing and JSON Lines output."""
    colors = {"random": "#2563eb", "optimized": "#db2777"}
    colors.update(A="#db2777", B="#059669", C="#2563eb")
    data = collection(ride, chosen)
    data["features"][0]["properties"].update(title="Current location", **{"marker-color": "#444444"})
    for rank, (marker, feature) in enumerate(zip(data["features"][1::2], data["features"][2::2]), 1):
        label = f"{method} #{rank} (seed {ride.seed})"
        marker["properties"].update(title=f"Start · {label}", **{"marker-color": colors[method]})
        feature["properties"] = dict(feature["properties"], title=label, rank=rank,
                                     strategy=method, search_seed=ride.seed, stroke=colors[method])
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"seed-{ride.seed}-{method}.geojson"
    path.write_text(json.dumps(data, allow_nan=False), encoding="utf-8")
    print(path, file=sys.stderr)


def pair(ride, key, mode, traffic, difficulty, limiter, *, early=False, reverse=False,
         export_dir=None):
    config = OptimizationConfig()
    runs = {}
    archives = {}
    for method in (("optimized", "random") if reverse else ("random", "optimized")):
        before = limiter.wait_seconds
        started = time.monotonic()
        archive, chosen, report = optimize(
            ride, key, traffic, difficulty, mode, config, randomized=method == "random",
            stop=StopConfig(enabled=early), limiter=limiter)
        elapsed = time.monotonic() - started
        archives[method] = archive
        runs[method] = dict(metrics(chosen, report), seconds=elapsed,
                            wait_seconds=limiter.wait_seconds - before, diagnostics=report)
        if export_dir is not None:
            export_routes(export_dir, ride, method, chosen)
        if report["termination"] not in (BUDGET_STOP, QUALITY_STOP):
            return dict(runs=runs, incomplete=True, reason=report["termination"])
    common = min(run["diagnostics"]["requests"] for run in runs.values())
    matched = {}
    for name, archive in archives.items():
        prefix = [f for f in archive if f["properties"]["request_number"] <= common]
        matched[name] = metrics(*select(prefix, config))
    return dict(runs=runs, incomplete=False, matched_requests=common, matched=matched,
                winner=winner(matched["random"], matched["optimized"]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--locations", nargs="+", choices=BENCHMARK_LOCATIONS,
                        default=list(BENCHMARK_LOCATIONS))
    parser.add_argument("--seeds", nargs="+", type=int, default=BENCHMARK_SEEDS)
    parser.add_argument("--mode", choices=BUDGETS, default="quick")
    parser.add_argument("--traffic", choices=WEIGHTS, default="low")
    parser.add_argument("--difficulty", choices=[*TARGETS, "no preference"], default="moderate")
    parser.add_argument("--loop", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--early", action="store_true")
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    cap = 2 * len(args.locations) * len(args.seeds) * BUDGETS[args.mode]
    print(json.dumps(dict(max_requests=cap, configuration=vars(args))), flush=True)
    if not args.live:
        return 0
    try:
        key = ors.api_key()
    except ValueError as exc:
        parser.error(str(exc))
    limiter = Limiter()
    index = 0
    for location in args.locations:
        for seed in args.seeds:
            ride = Ride(BENCHMARK_LOCATIONS[location], 10000, 30000, args.loop, 5, seed)
            result = pair(ride, key, args.mode, args.traffic, args.difficulty, limiter,
                          early=args.early, reverse=bool(index % 2),
                          export_dir=ors.ROOT / "benchmark-maps" / location)
            print(json.dumps(dict(location=location, seed=seed, **result), allow_nan=False), flush=True)
            if result["incomplete"]:
                return 1
            index += 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
