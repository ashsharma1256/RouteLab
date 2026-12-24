"""Sequential ORS gateway. Share a limiter across runs but isolate response caches."""

import json
import time
from collections import Counter, defaultdict, deque
from copy import deepcopy

import requests

from backend import ors, usage
from backend.optimization_config import ApiConfig, DIRECTIONS_500_PAUSE_AFTER


class CandidateServerError(ors.NoRoute):
    """An isolated Directions 500 after exhausting the permitted attempts."""


class Limiter:
    def __init__(self, config=ApiConfig(), clock=time.monotonic, sleep=time.sleep):
        self.config = config
        self.clock = clock
        self.sleep = sleep
        self.history = defaultdict(deque)
        self.exhausted = set()
        self.retry_at = {}
        self.wait_seconds = 0.

    def wait(self, seconds):
        self.sleep(seconds)
        self.wait_seconds += seconds

    def acquire(self, endpoint, *, wait=True):
        calls = self.history[endpoint]
        minute = getattr(self.config, endpoint + "_per_minute")
        daily = getattr(self.config, endpoint + "_per_day")
        while True:
            now = self.clock()
            while calls and calls[0] + 86400 <= now:
                calls.popleft()
            if endpoint in self.exhausted or len(calls) >= daily:
                raise ValueError(f"Local daily {endpoint} quota exhausted.")
            if now < self.retry_at.get(endpoint, 0):
                raise ValueError("ORS HTTP 429. Retry later.")
            if len(calls) < minute or calls[-minute] + 60 <= now:
                calls.append(now)
                return
            if not wait:
                raise ValueError("Local minute limit reached.")
            self.wait(calls[-minute] + 60 - now)


class RequestBudget:
    """Count only dispatched calls. Retries use the same hard cap."""

    def __init__(self, key, limit, limiter=None):
        self._key = key
        self.limit = limit
        self.limiter = limiter or Limiter()
        self.phase = "initial"
        self.calls = {phase: Counter() for phase in ("initial", "refine", "fresh")}
        self.hits = Counter()
        self.retries = Counter()
        self.failures = Counter()
        self.cache = {}
        self.consecutive_500s = 0

    @property
    def remaining(self):
        return self.limit - sum(c.total() for c in self.calls.values())

    def dispatch(self, url, payload):
        return ors.post_json(url, payload, self._key)

    def post(self, url, payload):
        endpoint = {ors.SNAP_URL: "snap", ors.URL: "directions"}[url]
        cfg = self.limiter.config
        identity = (endpoint, json.dumps(payload, sort_keys=True, allow_nan=False))
        if identity in self.cache:
            expires, response = self.cache[identity]
            if self.limiter.clock() < expires:
                self.hits[endpoint] += 1
                return deepcopy(response)
            del self.cache[identity]

        for attempt in range(cfg.retries + 1):
            if self.remaining <= 0:
                raise ValueError("Request budget exhausted")
            self.limiter.acquire(endpoint)
            usage.enforce(endpoint)
            self.calls[self.phase][endpoint] += 1
            if attempt:
                self.retries[endpoint] += 1
            try:
                data = self.dispatch(url, payload)
            except (ors.TransientError, requests.Timeout, requests.ConnectionError) as exc:
                self.failures[endpoint] += 1
                delay = max(cfg.backoff_s * 2 ** attempt, getattr(exc, "delay", None) or 0)
                if isinstance(exc, ors.TransientError) and exc.status == 429:
                    self.limiter.retry_at[endpoint] = self.limiter.clock() + delay
                if delay > cfg.max_wait_s:
                    raise
                if attempt == cfg.retries or not self.remaining:
                    if url == ors.URL and isinstance(exc, ors.TransientError) and exc.status == 500:
                        self.consecutive_500s += 1
                        # Stop a likely outage before it drains the entire suite.
                        if self.consecutive_500s >= DIRECTIONS_500_PAUSE_AFTER:
                            raise ValueError("Repeated Directions HTTP 500s. Search paused.") from exc
                        raise CandidateServerError("Directions HTTP 500: candidate skipped") from exc
                    raise
                self.limiter.wait(delay)
                continue
            except ors.QuotaExhausted:
                self.limiter.exhausted.add(endpoint)
                self.failures[endpoint] += 1
                raise
            except ors.NoRoute:
                self.failures[endpoint] += 1
                if url == ors.URL:
                    self.consecutive_500s = 0
                raise
            except (ValueError, requests.RequestException):
                self.failures[endpoint] += 1
                raise
            if url == ors.URL:
                self.consecutive_500s = 0
            if getattr(data, "quota_empty", False):
                self.limiter.exhausted.add(endpoint)
            ttl = getattr(data, "ttl", None)
            if cfg.cache_enabled and ttl != 0:
                lifetime = min(ttl, cfg.cache_ttl_s) if ttl is not None else cfg.cache_ttl_s
                self.cache[identity] = self.limiter.clock() + lifetime, deepcopy(data)
            return data
