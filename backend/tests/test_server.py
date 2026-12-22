import time
import unittest
from threading import Event
from unittest.mock import Mock, patch
from uuid import uuid4

import requests
from fastapi.testclient import TestClient

from backend import ors
from backend.optimization_config import ApiConfig
from backend.server import app
from backend.tests.test_optimizer import network


BODY = dict(current_lon=0, current_lat=0, seed=42)
SECRET = "private-ors-token"


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(ors, "api_key", return_value=SECRET))
        self.send = self.enterContext(patch.object(ors, "post_json", side_effect=network))
        self.lookup = self.enterContext(patch("backend.geocoding.requests.get"))
        self.client = self.enterContext(TestClient(app))

    def submit(self, **kwargs):
        r = self.client.post("/searches", json={**BODY, **kwargs})
        self.assertEqual(r.status_code, 202, r.text)
        return "/searches/" + r.json()["id"]

    def finish(self, path):
        deadline = time.monotonic() + 4
        while time.monotonic() < deadline:
            r = self.client.get(path + "/results")
            if r.status_code == 200:
                self.assertNotIn(SECRET, r.text)
                return r.json()
            self.assertEqual(r.status_code, 409)
            time.sleep(.01)
        self.fail("Job did not finish")

    def test_health_docs_cors(self):
        self.assertEqual(self.client.get("/health").json(), {"status": "ok"})
        self.assertEqual(self.client.get("/docs").status_code, 200)
        self.assertIn("/searches", self.client.get("/openapi.json").json()["paths"])
        for origin, status in [("http://localhost:5173", 200), ("https://example.org", 400)]:
            r = self.client.options("/searches", headers={"Origin": origin,
                                                         "Access-Control-Request-Method": "POST"})
            self.assertEqual(r.status_code, status)
        self.send.assert_not_called()

    def test_invalid(self):
        for invalid in [dict(current_lon=200), dict(current_lat=-91), dict(loop="yes"),
                        dict(distance_m=0), dict(start_radius_m=-1), dict(mode="bad"),
                        dict(traffic="high"), dict(difficulty="intense"), dict(api_key=SECRET)]:
            r = self.client.post("/searches", json={**BODY, **invalid})
            self.assertEqual(r.status_code, 422)
            self.assertNotIn(SECRET, r.text)
        self.assertEqual(self.client.get("/searches/" + str(uuid4())).status_code, 404)
        self.send.assert_not_called()

    def test_ranked_routes(self):
        data = self.finish(self.submit(mode="Quick", difficulty="hard"))
        self.assertEqual(data["search"]["status"], "completed")
        self.assertEqual(data["search"]["request_budget"], 20)
        self.assertEqual(data["search"]["requests_used"], self.send.call_count)
        self.assertEqual(len(data["routes"]), 5)
        scores = []
        for ride in data["routes"]:
            self.assertEqual(ride["actual_start"], ride["geometry"]["coordinates"][0])
            self.assertEqual(ride["distance_m"], 30000)
            self.assertIn("duration_s", ride)
            self.assertIn("K", ride["scoring"]["terrain"])
            self.assertEqual(ride["scoring"]["penalties"]["T"], .5)
            self.assertTrue(ride["warnings"])
            scores.append(ride["scoring"]["J"])
        self.assertEqual(sorted(scores), scores)

    def test_progress_concurrency_and_cancellation(self):
        active, release = Event(), Event()
        def slow(*args):
            active.set()
            release.wait(3)
            return network(*args)
        self.send.side_effect = slow
        first = self.submit(mode="Thorough")
        self.assertTrue(active.wait(1))
        try:
            state = self.client.get(first).json()
            self.assertEqual((state["phase"], state["requests_used"]), ("initial", 1))
            self.assertEqual(self.client.get(first + "/results").status_code, 409)
            second = self.submit(mode="Standard")
            self.assertEqual(self.client.get(second).json()["status"], "queued")
            self.assertEqual(self.client.delete(second).json()["status"], "cancelled")
            self.assertEqual(self.client.delete(first).json()["status"], "cancelling")
            self.assertEqual(self.client.get("/health").status_code, 200)
        finally:
            release.set()
        self.assertEqual(self.finish(first)["search"]["status"], "cancelled")
        self.assertEqual(self.finish(second)["search"]["requests_used"], 0)
        self.assertEqual(self.send.call_count, 1)

    def test_shared_quota(self):
        app.state.searches.limiter.config = ApiConfig(snap_per_day=1)
        first, second = self.submit(), self.submit()
        self.assertEqual(self.finish(first)["search"]["status"], "completed")
        data = self.finish(second)
        self.assertEqual(data["search"]["status"], "failed")
        self.assertEqual(data["search"]["requests_used"], 0)

    def test_cancel_during_backoff(self):
        active = Event()
        def unavailable(*args):
            active.set()
            raise ors.TransientError(429, 20)
        self.send.side_effect = unavailable
        path = self.submit()
        self.assertTrue(active.wait(1))
        self.client.delete(path)
        self.assertEqual(self.finish(path)["search"]["status"], "cancelled")
        self.assertEqual(self.send.call_count, 1)

    def test_partial_and_redaction(self):
        app.state.searches.limiter.config = ApiConfig(retries=0)
        for error in (requests.Timeout(SECRET), ValueError("quota " + SECRET),
                      ors.TransientError(429)):
            self.send.side_effect = [network(ors.SNAP_URL, {"locations": [(0,0)]}, ""),
                                     network(ors.URL, {"coordinates": [(0,0)]}, ""), error]
            result = self.finish(self.submit())
            self.assertEqual(result["search"]["status"], "partial")
            self.assertEqual(result["search"]["requests_used"], 3)
            self.assertEqual(len(result["routes"]), 1)

    def test_500_skip_and_constraints(self):
        app.state.searches.limiter.config = ApiConfig(retries=0)
        def error_then_bad_starts(url, payload, key):
            if self.send.call_count == 2:
                raise ors.TransientError(500)
            data = network(url, payload, key)
            if url == ors.URL:
                data["features"][0]["geometry"]["coordinates"] = [(1,1), (1.001,1), (1,1)]
            return data
        self.send.side_effect = error_then_bad_starts
        result = self.finish(self.submit(start_radius_m=0))
        self.assertFalse(result["routes"])
        self.assertTrue(result["rejection_reasons"])
        self.assertEqual(result["generated"], 18)

    def test_geocode(self):
        self.lookup.return_value = Mock(status_code=200)
        self.lookup.return_value.json.return_value = {"features": [
            {"properties": {"name": "Berlin"}, "geometry": {"coordinates": [13.40, 52.52]}}]}
        result = self.client.post("/geocode", json={"query": "Berlin Germany"}).json()
        self.assertEqual(result["geocoding_requests"], 1)
        self.assertEqual(result["places"][0]["longitude"], 13.40)
        self.lookup.return_value.status_code = 429
        self.assertEqual(self.client.post("/geocode", json={"query": "Berlin"}).status_code, 429)
        self.send.assert_not_called()

    def test_ride_guide(self):
        def instructions(url, payload, key):
            result = network(url, payload, key)
            if url == ors.URL:
                self.assertTrue(payload["instructions"])
                result["features"][0]["properties"]["segments"] = [
                    {"steps": [{"distance": 30000, "instruction": "Continue", "name": "Main St"}]}]
            return result
        self.send.side_effect = instructions
        result = self.finish(self.submit())
        self.assertEqual(result["routes"][0]["steps"][0]["road"], "Main St")
        self.assertLessEqual(self.send.call_count, 20)
        self.lookup.assert_not_called()
        self.assertEqual(ors.directions_steps({"segments":[{"steps":[{}]}]}), [])

    def test_towns_and_reverse(self):
        from backend import towns
        from backend.prepare_towns import convert
        from pathlib import Path
        from tempfile import TemporaryDirectory

        folder = self.enterContext(TemporaryDirectory())
        path = Path(folder) / "fixture.gz"
        self.enterContext(patch.object(towns, "BOUNDARIES", path))
        towns.index.cache_clear()
        self.addCleanup(towns.index.cache_clear)
        points = [(0.5, 0.5), (1.5, 0.5)]
        self.assertEqual(towns.itinerary(points), ([], False))
        data = {"features": [
            {"properties": {"census_name": name}, "geometry": {"type": "Polygon",
             "coordinates": [[[x,0],[x+1,0],[x+1,1],[x,1],[x,0]]]}}
            for x, name in enumerate(["East", "West"])]}
        path.write_bytes(convert(data))
        towns.index.cache_clear()
        self.assertEqual(towns.itinerary(points + points[:1]), (["East", "West", "East"], True))
        self.assertEqual(towns.itinerary([(9,9)]), ([], False))
        self.lookup.return_value = Mock(status_code=200)
        self.lookup.return_value.json.return_value = {"features":[
            {"properties":{"street":"Main Street"},"geometry":{"coordinates":points[0]}}]}
        response = self.client.post("/reverse", json={"longitude":13.405,"latitude":52.52})
        self.assertEqual(response.json()["places"][0]["label"], "Main Street")
        self.assertTrue(self.lookup.call_args.args[0].endswith("/photon/v1/reverse"))
        self.assertEqual(self.lookup.call_args.kwargs["params"], {"lon": 13.405, "lat": 52.52, "limit": 1})
        self.assertEqual(self.client.post("/reverse", json={"longitude":0,"latitude":91}).status_code,422)
        self.lookup.assert_called_once()

    def test_browser_origin_and_private_responses(self):
        denied = {"Origin": "https://example.com"}
        for url in ("/searches", "/reverse", "/geocode"):
            self.assertEqual(self.client.post(url, headers=denied, json=BODY).status_code, 403)
        self.assertEqual(self.client.get("/health").headers["cache-control"], "no-store")
        for url in ("/searches", "/reverse", "/geocode"):
            invalid = self.client.post(url, json={SECRET: SECRET})
            self.assertEqual(invalid.status_code, 422)
            self.assertNotIn(SECRET, invalid.text)
        self.send.assert_not_called()
        self.lookup.assert_not_called()

    def test_explicit_denials_survive_normalization(self):
        for field in ("cycling_accessible", "connected"):
            def denied(url, payload, key):
                result = network(url, payload, key)
                if url == ors.URL:
                    result["features"][0]["properties"][field] = False
                return result
            self.send.side_effect = denied
            result = self.finish(self.submit())
            self.assertEqual(result["routes"], [])
            self.assertGreater(result["generated"], 0)
            self.assertTrue(result["rejection_reasons"])

    def test_all_preferences_and_modes(self):
        from backend.optimization_config import OptimizationConfig, BUDGETS
        config = OptimizationConfig()
        for i, traffic in enumerate(config.weights):
            for j, difficulty in enumerate([*config.targets, "no preference"]):
                # Independent offline trials, using the real worker and mocked transport.
                app.state.searches.limiter.config = ApiConfig(directions_per_minute=2000, snap_per_minute=2000)
                mode = list(BUDGETS)[(i+j) % 3]
                radius = (0, 5000, 10000)[j % 3]
                target = (25000, 30000, 35000)[i % 3]
                with self.subTest(traffic=traffic, difficulty=difficulty, mode=mode):
                    result = self.finish(self.submit(traffic=traffic, difficulty=difficulty,
                        mode=mode, start_radius_m=radius, distance_m=target, loop=bool(j % 2)))
                    self.assertEqual(result["search"]["request_budget"], BUDGETS[mode])
                    self.assertTrue(result["routes"])
                    for route in result["routes"]:
                        s = route["scoring"]
                        self.assertLessEqual(route["start_distance_m"], radius)
                        self.assertAlmostEqual(s["penalties"]["E"], abs(30000-target)/8046.72)
                        self.assertAlmostEqual(s["weights"]["Q"], 0 if j == 4 else .2)
                        self.assertAlmostEqual(s["weights"]["T"], config.weights[traffic][1]/(.8 if j==4 else 1))
                        self.assertAlmostEqual(s["J"], sum(s["weights"][k]*v for k,v in s["penalties"].items()))
                        self.assertAlmostEqual(s["desirability"], 100*(1-s["J"]))

    def test_bad_optional_metadata_does_not_lose_results(self):
        def incomplete(url, payload, key):
            result = network(url, payload, key)
            if url == ors.URL:
                props = result["features"][0]["properties"]
                props.update(ascent=-1, descent=float("nan"))
                props["summary"]["duration"] = "unknown"
            return result
        self.send.side_effect = incomplete
        result = self.finish(self.submit())
        self.assertEqual(result["search"]["status"], "completed")
        ride = result["routes"][0]
        for field in ("duration_s", "ascent_m", "descent_m"):
            self.assertIsNone(ride[field])
