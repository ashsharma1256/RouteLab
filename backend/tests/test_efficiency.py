import json
import unittest
from dataclasses import replace
from unittest.mock import Mock, patch

import requests

from backend import ors
from backend.api import Limiter, RequestBudget
from backend.benchmark import pair, winner
from backend.optimization_config import ApiConfig, StopConfig, BENCHMARK_LOCATIONS
from backend.optimizer import Plateau, optimize, QUALITY_STOP
from backend.tests.test_optimizer import RIDE, network


class Clock:
    def __init__(self):
        self.now = 0

    def sleep(self, seconds):
        self.now += seconds

    def limiter(self, **kwargs):
        return Limiter(ApiConfig(**kwargs), lambda: self.now, self.sleep)


class EfficiencyTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()

    @patch("backend.ors.post_json")
    def test_cache_key_expiry_and_isolation(self, send):
        send.return_value = {"array": [1]}
        budget = RequestBudget("secret", 5, self.clock.limiter(cache_ttl_s=10))
        payload = {"a": 1, "b": 2}
        first = budget.post(ors.URL, payload)
        first["array"].append(2)
        self.assertEqual(budget.post(ors.URL, {"b": 2, "a": 1}), {"array": [1]})
        budget.post(ors.SNAP_URL, payload)
        budget.post(ors.URL, {"a": 2})
        self.clock.sleep(10)
        budget.post(ors.URL, payload)
        self.assertEqual(send.call_count, 4)
        self.assertEqual(budget.hits["directions"], 1)
        self.assertNotIn("secret", repr(budget.cache))

    @patch("backend.ors.requests.post")
    def test_no_store(self, send):
        send.return_value = Mock(ok=True, headers={"Cache-Control": "private, no-store"})
        send.return_value.json.return_value = {"ok": True}
        budget = RequestBudget("test", 2)
        for _ in range(2):
            budget.post(ors.URL, {})
        self.assertEqual(send.call_count, 2)

    def test_endpoint_windows(self):
        limiter = self.clock.limiter(snap_per_minute=1, directions_per_minute=2,
                                     directions_per_day=2)
        for endpoint in ("snap", "directions", "directions"):
            limiter.acquire(endpoint)
        self.assertEqual(self.clock.now, 0)
        limiter.acquire("snap")
        self.assertEqual(self.clock.now, 60)
        with self.assertRaisesRegex(ValueError, "daily"):
            limiter.acquire("directions")
        self.clock.sleep(86400)
        limiter.acquire("directions")

    @patch("backend.ors.post_json")
    def test_backoff_budget(self, send):
        send.side_effect = [requests.Timeout(), ors.TransientError(429, 5), {"ok": True}]
        budget = RequestBudget("test", 3, self.clock.limiter())
        self.assertTrue(budget.post(ors.URL, {})["ok"])
        self.assertEqual(self.clock.now, 6)
        self.assertEqual(budget.retries["directions"], 2)
        self.assertEqual(budget.remaining, 0)
        budget.post(ors.URL, {})
        with self.assertRaisesRegex(ValueError, "exhausted"):
            budget.post(ors.SNAP_URL, {})
        self.assertEqual(send.call_count, 3)

    @patch("backend.ors.requests.post")
    def test_quota_and_redaction(self, send):
        send.return_value = Mock(ok=False, status_code=429, headers={
            "X-RateLimit-Remaining": "0", "Retry-After": "secret"})
        _, _, report = optimize(RIDE, "secret", limiter=self.clock.limiter())
        self.assertIn("Quota", report["termination"])
        self.assertNotIn("secret", json.dumps(report))
        self.assertEqual(send.call_count, 1)

    @patch("backend.ors.post_json")
    def test_retry_failure_preserves_archive(self, send):
        send.side_effect = [network(ors.SNAP_URL, {"locations": [(0,0)]}, ""),
                            network(ors.URL, {"coordinates": [(0,0)]}, ""),
                            requests.Timeout(), requests.Timeout(), requests.Timeout()]
        archive, selected, report = optimize(RIDE, "test", limiter=self.clock.limiter())
        self.assertEqual(len(archive), 1)
        self.assertEqual(selected, archive)
        self.assertEqual(report["requests"], 5)
        self.assertEqual(report["retries"]["directions"], 2)
        self.assertEqual(self.clock.now, 3)

    def test_plateau_requires_quality_and_patience(self):
        watch = Plateau(StopConfig(patience=2), 2)
        def check(*values):
            return watch.reached([{"properties": {"scoring": {"J": x}}} for x in values], "refine")
        for _ in range(4):
            self.assertFalse(check(.1))
            self.assertFalse(check(.1, .5))
            self.assertFalse(check(.36, .4))
        self.assertFalse(check(.3, .35))
        self.assertFalse(check(.3, .35))
        self.assertFalse(check(.2, .35))
        self.assertFalse(check(.2, .349))
        self.assertTrue(check(.2, .348))

    def test_early_stop_and_matched_prefix(self):
        policy = StopConfig(mean_limit=1, worst_limit=1, patience=1)
        with patch.object(ors, "post_json", side_effect=network):
            _, selected, report = optimize(RIDE, "test", stop=policy, limiter=self.clock.limiter())
        self.assertEqual(report["termination"], QUALITY_STOP)
        self.assertLess(report["requests"], 100)
        self.assertEqual(len(selected), 5)
        with patch.object(ors, "post_json", side_effect=network):
            result = pair(RIDE, "test", "standard", "unrestricted", "no preference",
                          self.clock.limiter(), early=True)
        self.assertEqual(result["runs"]["random"]["diagnostics"]["requests"], 60)
        self.assertLess(result["matched_requests"], 60)
        self.assertEqual(result["matched"]["random"]["candidates"], result["matched_requests"] - 1)

    def test_paired_fairness_and_reproducibility(self):
        for location in BENCHMARK_LOCATIONS.values():
            ride = replace(RIDE, current=location)
            with patch.object(ors, "post_json", side_effect=network) as send:
                def run(reverse):
                    return pair(ride, "test", "quick", "low", "moderate",
                                self.clock.limiter(), reverse=reverse)
                result = run(False)
                calls = send.call_args_list
                self.assertEqual(calls[:8], calls[20:28])
                self.assertEqual(result["matched_requests"], 20)
                self.assertEqual(result["matched"], run(True)["matched"])
                for arm in result["matched"].values():
                    self.assertEqual(arm["count"], 5)
                    self.assertTrue(all(p["similarity"] <= .65 for p in arm["pairwise"]))
        self.assertEqual(winner(dict(mean=.1, count=5), dict(mean=.2, count=5)), "random")

    @patch("backend.ors.requests.post")
    def test_last_success_prevents_further_endpoint_calls(self, post):
        post.return_value = Mock(ok=True, headers={"X-RateLimit-Remaining": "0"})
        post.return_value.json.return_value = {"ok": True}
        budget = RequestBudget("key", 3)
        budget.post(ors.URL, {})
        budget.post(ors.URL, {})
        with self.assertRaisesRegex(ValueError, "quota"):
            budget.post(ors.URL, {"new": 1})
        self.assertEqual(post.call_count, 1)

    def test_sampling_and_altitude_sensitivity(self):
        from backend.geometry_matching import similarity
        from backend.tests.test_selection import xy
        from math import cos, sin, radians
        def arc(step):
            return [xy(100*cos(radians(i)), 100*sin(radians(i))) for i in range(0, 91, step)]
        self.assertLess(similarity(arc(30), arc(1)), .65)
        self.assertGreater(similarity(arc(10), arc(1)), .99)
        base = [xy(0, 0, 10), xy(100, 0, 10)]
        for offset, z, expected in [(2, 14, 1), (2, 16, 0), (4, 10, 0)]:
            parallel = [xy(0, offset, z), xy(100, offset, z)]
            self.assertEqual(similarity(base, parallel), expected)


class SharedThrottleTests(unittest.TestCase):
    @patch("backend.ors.requests.post")
    def test_quota_blocks_following_job(self, send):
        send.return_value = Mock(ok=False, status_code=429, headers={"X-RateLimit-Remaining": "0"})
        limiter = Clock().limiter()
        for _ in range(2):
            with self.assertRaisesRegex(ValueError, "(?i)quota"):
                RequestBudget("test", 3, limiter).post(ors.URL, {})
        send.assert_called_once()

    @patch("backend.ors.post_json")
    def test_recurring_429_and_next_job(self, send):
        clock = Clock()
        limiter = clock.limiter()
        send.side_effect = ors.TransientError(429, 5)
        with self.assertRaisesRegex(ValueError, "429"):
            RequestBudget("test", 10, limiter).post(ors.URL, {})
        self.assertEqual(clock.now, 10)
        later = RequestBudget("test", 10, limiter)
        with self.assertRaisesRegex(ValueError, "429"):
            later.post(ors.URL, {})
        self.assertEqual(later.remaining, 10)
        self.assertEqual(send.call_count, 3)
        clock.sleep(5)
        send.side_effect = None
        send.return_value = {"ok": True}
        self.assertTrue(later.post(ors.URL, {})["ok"])
