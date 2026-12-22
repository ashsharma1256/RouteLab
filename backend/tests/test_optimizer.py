import json
import random
import unittest
from collections import Counter
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from dataclasses import replace
from unittest.mock import Mock, patch

import requests

from backend import generate, ors
from backend.api import Limiter
from backend.optimization_config import ApiConfig, StopConfig
from backend.candidates import Ride
from backend.geography import distance
from backend.geometry_matching import GeometryCache
from backend.optimization_config import OptimizationConfig, SearchConfig
from backend.optimizer import RequestBudget, choose_parent, optimize, working_pool
from backend.proposals import explore, operation_weights, refine
from backend.selection import select

RIDE = Ride((0, 0), 1000, 30000, True, 5, 42)
CONFIG = OptimizationConfig()
SETTINGS = SearchConfig()
START = (0., 0.)


def network(url, body, key, length=30000, fixed=False):
    if url == ors.SNAP_URL:
        return {"locations": [{"location": p} for p in body["locations"]]}
    x, y = START if fixed else body["coordinates"][0]
    coords = [(x, y), (x + .001, y), (x, y)]
    return {"features": [{"geometry": {"type": "LineString", "coordinates": coords},
                          "properties": {"summary": {"distance": length}}}]}


def run_search(mock=network, mode="quick", **kwargs):
    with patch.object(ors, "post_json", side_effect=mock) as post:
        limiter = Limiter(ApiConfig(directions_per_minute=100, retries=0))
        result = optimize(RIDE, "test", mode=mode, limiter=limiter, stop=StopConfig(enabled=False), **kwargs)
        assert post.call_count == result[2]["requests"]
        json.dumps(result, allow_nan=False)
        return result


class ProposalTests(unittest.TestCase):
    def setUp(self):
        self.round = explore(RIDE, START, 42, 0)
        self.way = explore(RIDE, START, 42, 1)

    def modify(self, base, op, seed=42, post=None, ride=RIDE):
        return refine(base, 40000, op, ride, SETTINGS, random.Random(seed),
                      post or (lambda url, body: network(url, body, "key")))

    def test_compatibility(self):
        weights = operation_weights(self.round, RIDE, SETTINGS, 4)
        self.assertEqual(set(weights), {"start", "distance"})
        self.assertAlmostEqual(weights["distance"], .35 / .55)
        self.assertEqual(operation_weights(self.round, RIDE, SETTINGS, 1), {"distance": 1})
        zero = replace(RIDE, start_radius_m=0)
        self.assertNotIn("start", operation_weights(self.way, zero, SETTINGS, 4))

    def test_distance(self):
        for base in (self.round, self.way):
            child = self.modify(base, "distance")
            self.assertLess(child.requested_m, base.requested_m)
            self.assertEqual(child.seed, base.seed)
            short = refine(base, 15000, "distance", RIDE, SETTINGS, random.Random(1), None)
            self.assertGreater(short.requested_m, base.requested_m)
        child = self.modify(self.way, "distance")
        self.assertLess(distance(START, child.coordinates[1]), distance(START, self.way.coordinates[1]))
        self.assertEqual(child.coordinates[-1], START)

    def test_move_and_edit(self):
        moved = self.modify(self.way, "move")
        self.assertNotEqual(moved.coordinates, self.way.coordinates)
        self.assertGreater(distance(START, moved.coordinates[1]), RIDE.start_radius_m)
        sizes = set()
        for seed in range(20):
            edited = self.modify(self.way, "edit", seed)
            self.assertNotEqual(edited.coordinates, self.way.coordinates)
            self.assertEqual(edited.coordinates[0], edited.coordinates[-1])
            sizes.add(len(edited.coordinates))
        self.assertEqual(sizes, {3, 4, 5})

    def test_start_snap(self):
        child = self.modify(self.way, "start")
        self.assertNotEqual(child.coordinates[0], START)
        self.assertEqual(child.coordinates[-1], child.coordinates[0])
        self.assertLessEqual(distance(START, child.coordinates[0]), RIDE.start_radius_m)
        self.assertEqual(self.way.coordinates[0], START)
        with self.assertRaises(ors.NoRoute):
            self.modify(self.round, "start", post=lambda *_: {"locations": [{"location": (1, 1)}]})

    def test_open_ride(self):
        ride = replace(RIDE, loop=False)
        base = explore(ride, START, 42, 0)
        for op in SETTINGS.operations:
            child = self.modify(base, op, ride=ride)
            self.assertNotEqual(child.coordinates[0], child.coordinates[-1])


class OptimizerTests(unittest.TestCase):
    def test_budget_modes_and_allocation(self):
        for mode, limit in SETTINGS.budgets.items():
            archive, selected, report = run_search(mode=mode)
            calls = report["requests_by_phase"]
            self.assertEqual(report["requests"], limit)
            self.assertEqual(calls["initial"].total(), .4 * limit)
            self.assertLessEqual(abs(calls["refine"].total() - .4 * limit), 1)
            self.assertLessEqual(abs(calls["fresh"].total() - .2 * limit), 1)
            self.assertEqual(sum(c["directions"] for c in calls.values()), len(archive))
            self.assertEqual(sum(c.total() for c in calls.values()), limit)
            self.assertEqual({r["properties"]["method"] for r in archive}, {"waypoints", "round_trip"})
            self.assertEqual(len(selected), 5)
            self.assertEqual(selected, select(archive)[0])
            self.assertTrue(all(p["similarity"] <= .65 for p in report["pairwise"]))

    @patch("backend.ors.post_json", side_effect=ors.NoRoute("unroutable"))
    def test_strict_budget_including_failures(self, post):
        budget = RequestBudget("key", 2)
        for _ in range(2):
            with self.assertRaises(ors.NoRoute):
                budget.post(ors.URL, {})
        with self.assertRaisesRegex(ValueError, "exhausted"):
            budget.post(ors.URL, {})
        self.assertEqual(post.call_count, 2)

    def test_reproducible(self):
        self.assertEqual(run_search(), run_search())

    def test_near_feasible_improves(self):
        # First seven routed candidates narrowly exceed the upper bound.
        count = Counter()
        def near(url, body, key):
            count[url] += 1
            return network(url, body, key, 39000 if count[ors.URL] <= 7 else 30000)
        archive, selected, report = run_search(near)
        self.assertEqual(report["infeasible"], 7)
        self.assertGreater(sum(report["successes"].values()), 0)
        self.assertTrue(any(r["properties"]["parent_id"] in range(1, 8) for r in archive))
        self.assertTrue(all(r["properties"]["feasibility"]["feasible"] for r in selected))
        pool = working_pool(archive, RIDE, CONFIG, SETTINGS)
        self.assertTrue(pool[0]["feasibility"]["feasible"])
        self.assertEqual(len(pool), len(archive))
        self.assertIn(choose_parent(pool, Counter(), SETTINGS, random.Random(1)), pool)

    def test_no_improvement_preserves_best(self):
        archive, selected, report = run_search(lambda *args: network(*args, fixed=True))
        self.assertIs(selected[0], archive[0])
        self.assertEqual(len(report["improvements"]), 1)
        self.assertEqual(sum(report["successes"].values()), 0)
        self.assertEqual(report["exact_duplicates"], len(archive) - 1)
        self.assertEqual(report["geometry_hits"]["retracing"], len(archive) - 1)
        self.assertGreater(report["geometry_hits"]["similarity"], 0)

    def test_routed_start_outside_and_far_distance(self):
        def displaced(url, body, key):
            result = network(url, body, key)
            if url == ors.URL:
                result["features"][0]["geometry"]["coordinates"] = [(1, 1), (1.001, 1), (1, 1)]
            return result
        for fake in (displaced, lambda *args: network(*args, length=70000)):
            archive, selected, report = run_search(fake)
            self.assertFalse(selected)
            self.assertEqual(report["candidates_by_phase"]["refine"], 0)
            self.assertEqual(report["requests_by_phase"]["fresh"].total(), 12)
            self.assertFalse(working_pool(archive, RIDE, CONFIG, SETTINGS))

    def test_partial_results_on_error(self):
        for error in (requests.Timeout(), ValueError("ORS HTTP 403")):
            responses = [network(ors.SNAP_URL, {"locations": [START]}, ""),
                         network(ors.URL, {"coordinates": [START]}, ""), error]
            archive, selected, report = run_search(responses)
            self.assertEqual(archive, selected)
            self.assertEqual(len(archive), 1)
            self.assertEqual(report["requests"], 3)
            self.assertNotIn("budget exhausted", report["termination"])

    @patch("backend.ors.requests.post")
    def test_real_transport_rate_limit(self, post):
        post.return_value = Mock(ok=False, status_code=429, headers={"Retry-After": "60"})
        _, selected, report = optimize(RIDE, "test")
        self.assertFalse(selected)
        self.assertEqual(report["requests"], 1)
        self.assertEqual(report["request_limit"], 100)
        self.assertIn("429", report["termination"])

    def test_geometry_cache(self):
        cache = GeometryCache(CONFIG)
        a = [(0, 0), (.001, 0)]
        b = [(0, 0), (.002, 0)]
        self.assertEqual(cache.similarity(a, b), .5)
        self.assertEqual(cache.similarity(b, a[::-1]), .5)
        self.assertEqual(cache.hits["similarity"], 1)
        a[1] = (.002, 0)
        self.assertEqual(cache.similarity(a, b), 1)
        self.assertEqual(cache.hits["similarity"], 1)

    def test_improvement_history_and_unsuccessful_children(self):
        calls = Counter()
        def improving(url, body, key):
            calls[url] += 1
            # Same route geometry with progressively better mocked summaries.
            length = {1: 35000, 2: 33000, 3: 30000}.get(calls[ors.URL], 37000)
            return network(url, body, key, length, fixed=True)
        archive, selected, report = run_search(improving)
        self.assertEqual([h["candidate_id"] for h in report["improvements"]], [1, 2, 3])
        self.assertIs(selected[0], archive[2])
        self.assertTrue(all(r["properties"]["proposal"] for r in archive))

    def test_invalid_access_never_becomes_parent(self):
        def blocked(url, body, key):
            result = network(url, body, key)
            if url == ors.URL:
                result["features"][0]["properties"]["extras"] = {
                    "roadaccessrestrictions": {"values": [[0, 2, 1]]}}
            return result
        archive, selected, report = run_search(blocked)
        self.assertEqual(len(archive), report["infeasible"])
        self.assertFalse(selected)
        self.assertFalse(sum(report["attempts"].values()))

    def test_settings_validation(self):
        for args in (dict(pool_size=0), dict(near_fraction=-1), dict(correction_limit=1),
                     dict(budgets=dict(SETTINGS.budgets, quick=1)),
                     dict(allocations=dict(SETTINGS.allocations, fresh=.6)),
                     dict(operations=dict(SETTINGS.operations, start=.4))):
            with self.assertRaises(ValueError):
                replace(SETTINGS, **args)

    def test_cli_optimized_exports_after_rate_limit(self):
        args = ("generate --current-lon 0 --current-lat 0 --start-radius-km 1 "
                "--distance-km 30 --loop --seed 42 --optimize quick").split()
        responses = [network(ors.SNAP_URL, {"locations": [START]}, ""),
                     network(ors.URL, {"coordinates": [START]}, ""),
                     network(ors.URL, {"coordinates": [START]}, "", length=40000),
                     ValueError("ORS rate limit (429).")]
        with (TemporaryDirectory() as folder,
              patch.object(generate, "ROOT", Path(folder)),
              patch.object(generate, "api_key", return_value="test"),
              patch.object(ors, "post_json", side_effect=responses),
              patch("sys.argv", args), redirect_stdout(StringIO())):
            self.assertEqual(generate.main(), 1)
            archive = json.loads((Path(folder) / "candidates.geojson").read_text())
            result = json.loads((Path(folder) / "selected.geojson").read_text())
        self.assertEqual(len(archive["features"]), 5)
        self.assertEqual(result["features"], archive["features"][:3])
        self.assertEqual(result["diagnostics"]["requests"], 4)
        self.assertIn("429", result["diagnostics"]["termination"])

    def test_unroutable_attempts_remain_charged(self):
        def disconnected(url, body, key):
            if url == ors.URL:
                raise ors.NoRoute("Disconnected")
            return network(url, body, key)
        archive, selected, report = run_search(disconnected)
        self.assertFalse(archive or selected)
        self.assertEqual(report["requests"], 20)
        self.assertEqual(report["generation_issues"]["Disconnected"], 19)
