"""Budgeted multi-start local search over ORS request parameters."""

import math
import random
from collections import Counter
from dataclasses import replace
from statistics import mean

import requests

from backend import ors
from backend.api import RequestBudget
from backend.candidates import candidate, find_starts
from backend.geometry_matching import GeometryCache
from backend.optimization_config import OptimizationConfig, SearchConfig, StopConfig
from backend.proposals import Proposal, explore, operation_weights, refine
from backend.selection import evaluate_candidate, select


QUALITY_STOP = "Quality targets met and refinement plateaued"
BUDGET_STOP = "Request budget exhausted"


class Plateau:
    """Count completed refinements while a full high-quality set persists."""

    def __init__(self, policy, count):
        self.policy = policy
        self.count = count
        self.reference = None
        self.stale = 0

    def reached(self, selected, phase):
        if not self.policy.enabled:
            return False
        scores = [f["properties"]["scoring"]["J"] for f in selected]
        if (len(scores) != self.count or max(scores) > self.policy.worst_limit
                or mean(scores) > self.policy.mean_limit):
            self.reference = None
            self.stale = 0
            return False
        current = mean(scores)
        if self.reference is None or self.reference - current > self.policy.improvement:
            self.reference = current
            self.stale = 0
        elif phase == "refine":
            self.stale += 1
        return self.stale >= self.policy.patience


def working_pool(archive, ride, config, settings):
    """Only finite scores with no violations except a bounded distance miss."""
    ranked = []
    for feature in archive:
        p = feature["properties"]
        report = p["feasibility"]
        value = p["scoring"]["J"]
        if value is None or not math.isfinite(value):
            continue
        if any(v is False for k, v in report["constraints"].items() if k != "distance_tolerance"):
            continue
        excess = max(0, report["absolute_error_m"] - config.distance_tolerance_m)
        relative = excess / ride.target_m
        if relative <= settings.near_fraction:
            ranked.append((value + settings.violation_weight * relative, p["candidate_id"], p))
    return [p for _, _, p in sorted(ranked)]


def choose_parent(pool, visits, settings, rng):
    if rng.random() < settings.parent_exploration:
        return rng.choice(pool)
    elite = pool[:settings.pool_size]
    weights = [1 / (rank * (1 + visits[p["candidate_id"]]))
               for rank, p in enumerate(elite, 1)]
    return rng.choices(elite, weights)[0]


def next_phase(budget, settings, pool):
    """Interleave fresh exploration by actual call deficit, including Snap costs."""
    used = budget.limit - budget.remaining
    fractions = settings.allocations
    initial = max(1, round(budget.limit * fractions["initial"]))
    if used < initial:
        return "initial"
    if not pool:
        return "fresh"
    fresh_share = fractions["fresh"] / (fractions["fresh"] + fractions["refine"])
    due = round((used - initial + 1) * fresh_share)
    return "fresh" if budget.calls["fresh"].total() < due else "refine"


def optimize(ride, key, traffic="moderate", difficulty="no preference", mode="thorough",
             config=OptimizationConfig(), settings=SearchConfig(), *,
             randomized=False, stop=StopConfig(), limiter=None, gateway=None):
    rng = random.Random(ride.seed)
    budget = gateway or RequestBudget(key, settings.budgets[mode], limiter)
    plateau = Plateau(stop, config.final_count)
    force_fresh = False
    cache = GeometryCache(config)
    archive, selected, improvements = [], [], []
    issues, visits = Counter(), Counter()
    attempts = Counter(dict.fromkeys(settings.operations, 0))
    successes = attempts.copy()
    operation_calls = attempts.copy()
    counts = Counter(dict.fromkeys(settings.allocations, 0))
    best = math.inf
    exploration_index = 0
    termination = BUDGET_STOP
    initial_calls = max(1, round(budget.limit * settings.allocations["initial"]))
    try:
        starts = find_starts(replace(ride, count=initial_calls), rng, key, post=budget.post)
        if not starts:
            termination = "No cycling-road start matched within the radius"
        while starts and budget.remaining:
            before = budget.remaining
            pool = [] if randomized or force_fresh else working_pool(archive, ride, config, settings)
            force_fresh = False
            phase = next_phase(budget, settings, pool)
            budget.phase = phase
            parent = None
            op = None
            try:
                if phase == "refine":
                    parent = choose_parent(pool, visits, settings, rng)
                    visits[parent["candidate_id"]] += 1
                    base = Proposal(**parent["proposal"])
                    weights = operation_weights(base, ride, settings, budget.remaining)
                    op = rng.choices(list(weights), list(weights.values()))[0]
                    attempts[op] += 1
                    proposal = refine(base, parent["distance_m"], op, ride, settings,
                                      rng, budget.post)
                else:
                    start = starts[exploration_index % len(starts)]
                    seed = rng.randrange(2_147_483_647)
                    proposal = explore(ride, start, seed, exploration_index)
                    exploration_index += 1
                data = budget.post(ors.URL, proposal.payload())
            except ors.NoRoute as exc:
                issues[str(exc)] += 1
                force_fresh = before == budget.remaining
                continue
            finally:
                if op:
                    operation_calls[op] += before - budget.remaining

            force_fresh = before == budget.remaining
            feature = candidate(data, ride, proposal.coordinates[0], proposal.method,
                                proposal.seed, len(archive) + 1)
            props = feature["properties"]
            props.update(request_number=budget.limit - budget.remaining, proposal=proposal.metadata(), phase=phase, operation=op,
                         parent_id=parent["candidate_id"] if parent else None)
            evaluate_candidate(feature, ride, traffic, difficulty, config, cache=cache)
            archive.append(feature)
            counts[phase] += 1
            value = props["scoring"]["J"]
            if props["feasibility"]["feasible"] and value is not None and math.isfinite(value):
                if parent and (not parent["feasibility"]["feasible"] or value < parent["scoring"]["J"]):
                    successes[op] += 1
                if value < best:
                    best = value
                    improvements.append(dict(request=budget.limit - budget.remaining,
                                             candidate_id=props["candidate_id"], J=value))
                # A worse candidate cannot displace a full greedy prefix.
                if len(selected) < config.final_count or value < selected[-1]["properties"]["scoring"]["J"]:
                    selected, _ = select(archive, config, cache=cache)
            if not randomized and not force_fresh and plateau.reached(selected, phase):
                termination = QUALITY_STOP
                break
    except requests.RequestException:
        termination = "ORS transport or response error"
    except (KeyError, TypeError, IndexError, AttributeError):
        termination = "Malformed ORS response"
    except ValueError as exc:
        termination = str(exc).replace(key, "[redacted]") if key else str(exc)

    selected, diagnostics = select(archive, config, cache=cache)
    geometries = [cache.key(f["geometry"]["coordinates"]) for f in archive
                  if f["properties"]["feasibility"]["constraints"]["geometry"]]
    exact = len(geometries) - len(set(geometries))
    diagnostics.update(strategy="random" if randomized else "optimized",
                       cache_hits=budget.hits, retries=budget.retries, failed_requests=budget.failures,
                       stale_refinements=plateau.stale, mode=mode, seed=ride.seed, termination=termination, candidates_by_phase=counts,
                       improvements=improvements, attempts=attempts, successes=successes, operation_requests=operation_calls,
                       exact_duplicates=exact, geometry_hits=cache.hits, generation_issues=issues,
                       request_limit=budget.limit, requests=budget.limit - budget.remaining,
                       requests_by_phase=budget.calls)
    return archive, selected, diagnostics
