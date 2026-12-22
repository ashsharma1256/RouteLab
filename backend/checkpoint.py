"""Private, ordered experiment checkpoints. Never shared across arms or API keys."""

import json
import time
from collections import Counter
from pathlib import Path

from backend import ors
from backend.api import CandidateServerError, RequestBudget


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, allow_nan=False), encoding="utf-8")
    temp.replace(path)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def route_input(url, result):
    """Only the input fields required to reconstruct the evaluation, no HTTP metadata."""
    if url == ors.SNAP_URL:
        return {"locations": [{"location": m["location"]} if m else None
                              for m in result["locations"]]}
    feature = ors.extract_route(result)
    p = feature["properties"]
    return {"features": [{"geometry": feature["geometry"], "properties": {
        **{k: p[k] for k in ("connected", "cycling_accessible") if k in p},
        "summary": {"distance": p["distance_m"], "duration": p["duration_s"]},
        "ascent": p["ascent_m"], "descent": p["descent_m"],
        "extras": p["extras"], "warnings": p["warnings"]}}],
        "metadata": {"query": {"profile": p["profile"], "skip_segments": p["skipped_segments"]}}}


class Journal(RequestBudget):
    """Rebuild deterministic search state by replaying completed steps in order."""

    def __init__(self, key, limit, limiter, folder: Path):
        super().__init__(key, limit, limiter)
        self.folder = folder
        self.index = 0
        self.previous = len(list(folder.glob("step-*.json")))
        self.started = time.monotonic()
        self.start_wait = limiter.wait_seconds
        self.prior_seconds = self.prior_wait = 0.
        self.resume_count = 0
        if self.previous:
            last = read_json(self.path(self.previous))
            self.prior_seconds = last["seconds"]
            self.prior_wait = last["wait_seconds"]
            self.resume_count = last["resumes"] + 1

    def path(self, index):
        return self.folder / f"step-{index:04}.json"

    def timing(self):
        return dict(seconds=self.prior_seconds + time.monotonic() - self.started,
                    wait_seconds=self.prior_wait + self.limiter.wait_seconds - self.start_wait,
                    resumes=self.resume_count)

    def save(self, result=None, failure=None):
        write_json(self.path(self.index), dict(
            request=self.request, result=result, failure=failure, calls=self.calls,
            retries=self.retries, failures=self.failures, hits=self.hits, **self.timing()))

    def dispatch(self, url, payload):
        # Charge even a call interrupted in flight. Never write headers or the key.
        self.save(failure="Interrupted request")
        return super().dispatch(url, payload)

    def post(self, url, payload):
        self.index += 1
        self.request = json.dumps([self.phase, url, payload], sort_keys=True)
        if self.index <= self.previous:
            row = read_json(self.path(self.index))
            if row["request"] != self.request:
                raise RuntimeError("Checkpoint diverged. Inspect the experiment before continuing.")
            self.calls = {k: Counter(v) for k, v in row["calls"].items()}
            self.retries, self.failures, self.hits = map(Counter, (row["retries"], row["failures"], row["hits"]))
            if row["failure"]:
                if self.index == 1 and self.remaining:
                    # Initial Snap is required to start. Keep prior call charges.
                    return self.fetch(url, payload)
                raise ors.NoRoute(row["failure"])
            return row["result"]
        return self.fetch(url, payload)

    def fetch(self, url, payload):
        try:
            result = super().post(url, payload)
            inputs = route_input(url, result)
        except CandidateServerError as exc:
            self.save(failure=str(exc))
            raise
        except ors.NoRoute:
            self.save(failure="Unroutable proposal")
            raise
        except Exception:
            self.save(failure="Unavailable request")
            raise
        self.save(result=inputs)
        return inputs
