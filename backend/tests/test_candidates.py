import json
import random
import unittest
from dataclasses import replace
from unittest.mock import patch

from backend import ors
from backend.feasibility import evaluate
from backend.candidates import Ride, candidate, collection, find_starts, generate, waypoints
from backend.geography import destination, distance

RIDE = Ride((0, 0), 1000, 30_000, True, 5, 42)
START = (0.005, 0)
OUTSIDE = (0.1, 0)


def response(coords):
    return {"features": [{"geometry": {"type": "LineString", "coordinates": coords},
                          "properties": {"summary": {"distance": 22000}}}]}


def network(url, payload, key):
    if url == ors.SNAP_URL:
        return {"locations": [{"location": p} for p in payload["locations"]]}
    points = payload["coordinates"]
    if len(points) == 1:
        points = [points[0], OUTSIDE, points[0]]
    return response(points)


class CandidateTests(unittest.TestCase):
    def test_geography(self):
        self.assertAlmostEqual(distance((0, 0), (1, 0)), 111195, delta=1)
        origin = (179.99, 40)
        self.assertAlmostEqual(distance(origin, destination(origin, 30000, 1)), 30000)

    def test_snap_rejects_outside_missing_and_duplicate_matches(self):
        matches = [None, {"location": OUTSIDE}, {"location": START}, {"location": START}]
        with patch.object(ors, "post_json", return_value={"locations": matches}):
            self.assertEqual(find_starts(RIDE, random.Random(1), "test"), [START])

    def test_only_actual_start_is_constrained(self):
        data = response([START, OUTSIDE, START])
        info = candidate(data, RIDE, (0.004, 0), "round_trip", 1, 1)["properties"]
        self.assertAlmostEqual(info["start_distance_m"], 556, delta=1)
        self.assertEqual(info["distance_m"], 22000)
        self.assertIsNone(info["ascent_m"])
        self.assertEqual(info["extras"], {})
        for coords in ([OUTSIDE, START, OUTSIDE], [START, OUTSIDE, RIDE.current]):
            retained = candidate(response(coords), RIDE, START, "round_trip", 1, 1)
            self.assertFalse(evaluate(retained, RIDE.current, 1000, 30000, True)["feasible"])

    def test_open_endpoint_and_elevation_fallback(self):
        ride = replace(RIDE, loop=False)
        data = response([[*START, 10], [0.02, 0, 25], [*OUTSIDE, 20]])
        info = candidate(data, ride, START, "waypoints", 2, 1)["properties"]
        self.assertEqual(info["ascent_m"], 15)
        closed = candidate(response([START, OUTSIDE, START]), ride, START, "waypoints", 2, 1)
        self.assertTrue(evaluate(closed, ride.current, 1000, 30000, False)["feasible"])

    def test_zero_radius(self):
        ride = replace(RIDE, start_radius_m=0, count=1)
        with patch.object(ors, "post_json", side_effect=network) as post:
            routes, issues = generate(ride, "test")
            self.assertEqual(len(routes), 1)
            self.assertFalse(issues)
            self.assertEqual(post.call_args_list[0].args[1]["locations"], [ride.current])
        with patch.object(ors, "post_json", return_value={"locations": [{"location": START}]}) as post:
            self.assertFalse(generate(ride, "test")[0])
            post.assert_called_once()

    def test_reproducibility_and_export(self):
        with patch.object(ors, "post_json", side_effect=network) as post:
            routes, issues = generate(RIDE, "test")
            self.assertFalse(issues)
            self.assertEqual(post.call_count, 6)
            self.assertEqual(generate(RIDE, "test")[0], routes)
        props = [r["properties"] for r in routes]
        self.assertEqual(len({p["seed"] for p in props}), 5)
        self.assertEqual(len({p["actual_start"] for p in props}), 5)
        self.assertEqual({p["method"] for p in props}, {"round_trip", "waypoints"})
        result = json.loads(json.dumps(collection(RIDE, routes)))
        self.assertEqual(result["type"], "FeatureCollection")
        features = result["features"]
        self.assertEqual(len(features), 11)
        self.assertEqual(features[0]["properties"]["kind"], "current_location")
        for marker, route in zip(features[1::2], features[2::2]):
            self.assertEqual(marker["geometry"]["coordinates"], route["geometry"]["coordinates"][0])
            self.assertEqual(marker["properties"]["candidate_id"], route["properties"]["candidate_id"])

    def test_waypoint_scaling_and_open_routes(self):
        for loop in [True, False]:
            points = waypoints(START, 30000, loop, random.Random(3))
            self.assertEqual(points[-1] == START, loop)
            self.assertGreater(distance(RIDE.current, points[1]), RIDE.start_radius_m)
            length = sum(distance(a, b) for a, b in zip(points, points[1:]))
            self.assertAlmostEqual(length, 30000 / 1.3, delta=1)
        with patch.object(ors, "post_json", side_effect=network):
            routes, issues = generate(replace(RIDE, loop=False), "test")
            self.assertFalse(issues)
            self.assertEqual(len(routes), 5)
            self.assertTrue(all(r["properties"]["method"] == "waypoints" for r in routes))

    @patch("backend.ors.requests.post")
    def test_rate_limit_keeps_previous_results(self, post):
        from unittest.mock import Mock
        snap, route, limited = Mock(ok=True), Mock(ok=True), Mock(ok=False, status_code=429)
        snap.json.return_value = {"locations": [{"location": START}]}
        route.json.return_value = response([START, OUTSIDE, START])
        limited.headers = {"Retry-After": "60"}
        post.side_effect = [snap, route, limited]
        routes, issues = generate(RIDE, "test")
        self.assertEqual(len(routes), 1)
        self.assertIn("429", next(iter(issues)))
        self.assertEqual(post.call_count, 3)

    def test_infeasible_is_bounded(self):
        with patch.object(ors, "post_json", side_effect=[
            {"locations": [{"location": START}]}, *[ors.NoRoute("Disconnected")] * 8
        ]) as post:
            routes, issues = generate(RIDE, "test")
            self.assertFalse(routes)
            self.assertEqual(issues["Disconnected"], 8)
            self.assertEqual(post.call_count, 9)

    def test_invalid_parameters(self):
        for kwargs in [dict(start_radius_m=-1), dict(target_m=0), dict(count=0),
                       dict(current=(0, 95)), dict(target_m=float("nan"))]:
            with self.assertRaises(ValueError):
                replace(RIDE, **kwargs)
