"""Resumable, equal-budget three-strategy experiments. Offline unless --live."""

import argparse
import json
from collections import Counter
from itertools import permutations, product
from dataclasses import asdict
from statistics import mean, median

from backend import ors
from backend.api import Limiter
from backend.benchmark import export_routes, metrics
from backend.candidates import Ride
from backend.checkpoint import Journal, read_json, write_json
from backend.geography import distance
from backend.optimization_config import (BENCHMARK_LOCATIONS, REFINEMENT_PROFILES, VALIDATION_SEEDS, VALIDATION_MODE,
                                         VALIDATION_STRATEGIES, OptimizationConfig, SearchConfig,
                                         StopConfig)
from backend.optimizer import BUDGET_STOP, optimize

LIMIT = SearchConfig().budgets[VALIDATION_MODE]
CONFIG = OptimizationConfig()
SCENARIO = dict(radius_m=10000, target_m=30000, loop=True, traffic="low", difficulty="moderate")
METHODS = tuple(VALIDATION_STRATEGIES)


def average(xs):
    values = [x for x in xs if x is not None]
    return mean(values) if values else None


def rates(successes, attempts):
    return {op: successes[op] / n if n else None for op, n in attempts.items()}


def calibration(archive):
    """Link measured route changes to the actual proposals and their parents."""
    records = []
    for feature in archive:
        p = feature["properties"]
        if not p["parent_id"]:
            continue
        old = archive[p["parent_id"] - 1]["properties"]
        step = None
        if p["operation"] == "start":
            step = distance(old["actual_start"], p["actual_start"])
        elif p["operation"] == "move":
            step = max(distance(a, b) for a, b in zip(old["proposal"]["coordinates"],
                                                      p["proposal"]["coordinates"]))
        error = p["feasibility"]["absolute_error_m"]
        j = p["scoring"]["J"]
        records.append(dict(operation=p["operation"], parent=p["parent_id"], child=p["candidate_id"],
                            displacement_m=step, feasible=p["feasibility"]["feasible"],
                            error_reduction_m=None if error is None else
                            old["feasibility"]["absolute_error_m"] - error,
                            j_reduction=None if j is None else old["scoring"]["J"] - j))
    return records


def run(folder, city, seed, method, key, limiter, *, profile="current"):
    ride = Ride(BENCHMARK_LOCATIONS[city], SCENARIO["radius_m"], SCENARIO["target_m"],
                SCENARIO["loop"], CONFIG.final_count, seed)
    settings = SearchConfig(allocations=VALIDATION_STRATEGIES[method],
                            operations=REFINEMENT_PROFILES[profile])
    journal = Journal(key, LIMIT, limiter, folder / "steps")
    archive, chosen, d = optimize(
        ride, key, SCENARIO["traffic"], SCENARIO["difficulty"], VALIDATION_MODE, CONFIG,
        settings, randomized=settings.allocations["initial"] == 1,
        stop=StopConfig(enabled=False), gateway=journal)
    timing = journal.timing()
    d["strategy"] = method
    values = metrics(chosen, d)
    overlaps = [p["similarity"] for p in values["pairwise"]]
    result = dict(refinement_profile=profile, operations=dict(settings.operations),
                  city=city, seed=seed, method=method, allocations=dict(settings.allocations),
                  **timing, **values, diagnostics=d, max_similarity=max(overlaps, default=None),
                  mean_similarity=average(overlaps), refinements=calibration(archive),
                  success_rates=rates(d["successes"], d["attempts"]),
                  complete=d["termination"] == BUDGET_STOP and d["requests"] == LIMIT)
    export_routes(folder, ride, method, chosen)
    write_json(folder / "result.json", result)
    return result


def aggregate(rows):
    attempts, successes, cost = Counter(), Counter(), Counter()
    for r in rows:
        d = r["diagnostics"]
        attempts.update(d["attempts"])
        successes.update(d["successes"])
        cost.update(d["operation_requests"])
    fields = ("best", "mean", "worst", "count", "feasible_rate", "max_similarity",
              "mean_similarity", "seconds", "wait_seconds")
    averages = {k: average(r[k] for r in rows) for k in fields}
    operations = {}
    for op in attempts:
        children = [child for r in rows for child in r["refinements"] if child["operation"] == op]
        moves = [c["displacement_m"] for c in children if c["displacement_m"] is not None]
        operations[op] = dict(
            children=len(children), median_step_m=median(moves) if moves else None,
            mean_error_reduction_m=average(c["error_reduction_m"] for c in children),
            mean_j_reduction=average(c["j_reduction"] for c in children),
            successes_per_call=successes[op] / cost[op] if cost[op] else None)
    return dict(runs=len(rows), averages=averages, attempts=attempts, successes=successes,
                calibration=operations,
                success_rates=rates(successes, attempts), operation_requests=cost,
                requests=sum(r["diagnostics"]["requests"] for r in rows),
                full_lists=sum(r["count"] == CONFIG.final_count for r in rows))


def summarize(results):
    groups = {}
    for r in results:
        if r["complete"]:
            groups.setdefault((r["city"], r["seed"]), {})[r["method"]] = r
    matched = []
    comparable = []
    comparisons = []
    wins = Counter()
    for (city, seed), group in groups.items():
        if set(group) != set(METHODS):
            continue
        matched.extend(group.values())
        counts = {k: r["count"] for k, r in group.items()}
        means = {k: r["mean"] for k, r in group.items()}
        winner = "incomparable"
        if len(set(counts.values())) == 1 and min(counts.values()) > 0:
            comparable.append(group)
            winners = [k for k, v in means.items() if v == min(means.values())]
            winner = winners[0] if len(winners) == 1 else "tie"
        wins[winner] += 1
        comparisons.append(dict(city=city, seed=seed, counts=counts, means=means, winner=winner))
    effects = {}
    for method in METHODS:
        differences = [g[method]["mean"] - g["A"]["mean"] for g in comparable]
        effects[method] = dict(
            mean_delta_vs_A=average(differences),
            lower_than_A=sum(x < 0 for x in differences),
            higher_than_A=sum(x > 0 for x in differences),
            by_city={city: average(g[method]["mean"] - g["A"]["mean"] for g in comparable
                                   if g["A"]["city"] == city) for city in BENCHMARK_LOCATIONS})
    return dict(comparable=len(comparable), quality_effects=effects,
                completed=sum(r["complete"] for r in results), comparisons=comparisons,
                wins=wins, strategies={m: aggregate([r for r in matched if r["method"] == m])
                                      for m in METHODS})


def experiments():
    # Rotate through all six orders to balance pacing and service-order effects.
    orders = list(permutations(METHODS))
    for index, (city, seed) in enumerate(product(BENCHMARK_LOCATIONS, VALIDATION_SEEDS)):
        for method in orders[index % len(orders)]:
            yield city, seed, method


def remaining(folder):
    steps = sorted((folder / "steps").glob("step-*.json"))
    if not steps:
        return LIMIT
    return LIMIT - sum(sum(c.values()) for c in read_json(steps[-1])["calls"].values())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--location", choices=BENCHMARK_LOCATIONS)
    parser.add_argument("--seed", type=int, choices=VALIDATION_SEEDS)
    parser.add_argument("--strategy", choices=METHODS)
    parser.add_argument("--refinement", choices=REFINEMENT_PROFILES, default="current")
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    root = ors.ROOT / "stage3f-results"
    if args.refinement != "current":
        root = ors.ROOT / "stage3f-experimental"
    plan = {}
    results = {}
    for city, seed, method in experiments():
        folder = root / city / str(seed) / method
        path = folder / "result.json"
        if path.exists():
            results[folder] = read_json(path)
            if results[folder]["complete"]:
                continue
        if ((not args.location or args.location == city) and (not args.seed or args.seed == seed)
                and (not args.strategy or args.strategy == method)):
            plan[folder] = (city, seed, method)
    print(json.dumps(dict(pending=len(plan), max_new_requests=sum(map(remaining, plan)),
                          live=args.live)), flush=True)
    if args.live and plan:
        # Refuse to mix results after a change to the controlled design.
        manifest = root / "design.json"
        design = dict(locations=BENCHMARK_LOCATIONS, seeds=VALIDATION_SEEDS, limit=LIMIT,
                      strategies=VALIDATION_STRATEGIES, model=repr(CONFIG),
                      search=repr(SearchConfig(operations=REFINEMENT_PROFILES[args.refinement])), api=asdict(Limiter().config),
                      **SCENARIO)
        if manifest.exists() and read_json(manifest) != json.loads(json.dumps(design)):
            parser.error("Design changed. Preserve and move the previous results directory first.")
        write_json(manifest, design)
        try:
            key = ors.api_key()
        except ValueError as exc:
            parser.error(str(exc))
        limiter = Limiter()
        for folder, job in plan.items():
            print("Running", *job, flush=True)
            result = run(folder, *job, key, limiter, profile=args.refinement)
            results[folder] = result
            write_json(root / "summary.json", summarize(results.values()))
            if not result["complete"]:
                print(result["diagnostics"]["termination"])
                return 1
    summary = summarize(results.values())
    print(json.dumps(summary, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
