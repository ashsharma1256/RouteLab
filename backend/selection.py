"""Evaluate once, then select from any pool of uniquely numbered candidates."""

import math
from collections import Counter

from backend.feasibility import evaluate
from backend.geometry_matching import similarity
from backend.optimization_config import OptimizationConfig
from backend.scoring import score


def evaluate_candidate(feature, ride, traffic, difficulty, config=OptimizationConfig(), *, cache=None):
    """Keep both reports on the original feature for export and later refinement."""
    props = feature["properties"]
    report = evaluate(feature, ride.current, ride.start_radius_m, ride.target_m,
                      ride.loop, config)
    props["feasibility"] = report
    try:
        if not report["constraints"]["geometry"]:
            raise ValueError("Cannot score invalid geometry.")
        props["scoring"] = score(feature, ride.target_m, traffic, difficulty,
                                 feasible=report["feasible"], config=config, cache=cache)
    except ValueError as exc:
        props["scoring"] = {"J": None, "desirability": None, "warnings": [str(exc)]}


def select(routes, config=OptimizationConfig(), *, cache=None):
    """Return selected features and diagnostics without changing the input pool."""
    compare = cache.similarity if cache else lambda a, b: similarity(a, b, config)
    ranked = []
    failures = {}
    unavailable = {}
    seen = set()
    for route in routes:
        props = route["properties"]
        cid = props["candidate_id"]
        if cid in seen:
            raise ValueError("Candidate IDs must be unique within a selection pool.")
        seen.add(cid)
        report = props["feasibility"]
        scoring = props.get("scoring") or {}
        value = scoring.get("J")
        if not report["feasible"]:
            failures[cid] = report["rejection_reasons"]
        if type(value) not in (float, int) or not math.isfinite(value):
            unavailable[cid] = scoring.get("warnings") or ["Missing or nonfinite J."]
        elif report["feasible"]:
            ranked.append((value, cid, route))

    selected = []
    pairs = []
    duplicates = {}
    for _, cid, route in sorted(ranked):
        if len(selected) == config.final_count:
            break
        comparisons = []
        for other in selected:
            overlap = compare(route["geometry"]["coordinates"], other["geometry"]["coordinates"])
            comparisons.append(dict(candidate=cid, selected=other["properties"]["candidate_id"],
                                    similarity=overlap))
        conflicts = [pair for pair in comparisons
                     if pair["similarity"] > config.similarity_threshold]
        if conflicts:
            duplicates[cid] = conflicts
        else:
            selected.append(route)
            pairs.extend(comparisons)

    shortfall = None
    if len(selected) < config.final_count:
        shortfall = (f"Pool exhausted. Of {len(seen)} candidates, {len(failures)} infeasible, "
                     f"{len(unavailable.keys() - failures.keys())} feasible without scores, "
                     f"{len(duplicates)} near-duplicates. Limits unchanged.")
    reasons = Counter(reason for items in failures.values() for reason in items)
    diagnostics = dict(total=len(seen), feasible=len(seen) - len(failures),
                       infeasible=len(failures), rejection_reasons=dict(reasons),
                       rejected=failures, unavailable_scores=unavailable,
                       near_duplicates=len(duplicates), conflicts=duplicates,
                       requested=config.final_count, selected=len(selected),
                       ranked_ids=[r["properties"]["candidate_id"] for r in selected],
                       threshold=config.similarity_threshold, pairwise=pairs,
                       shortfall=shortfall)
    return selected, diagnostics
