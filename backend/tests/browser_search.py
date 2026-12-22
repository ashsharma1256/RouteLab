"""Playwright bridge for the real application stack with offline ORS responses."""

import json
import sys
import time
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend import ors
from backend.optimization_config import ApiConfig
from backend.server import app


def fake_ors(url, body, key):
    if url == ors.SNAP_URL:
        return {"locations": [{"location": position} for position in body["locations"]]}
    x, y = body["coordinates"][0]
    points = [[x, y, 100], [x+.005, y, 120], [x+.005, y+.005, 105]]
    if "options" in body or body["coordinates"][-1] == body["coordinates"][0]:
        points.append(points[0])
    return {"features": [{"geometry": {"type": "LineString", "coordinates": points},
                          "properties": {"summary": {"distance": 2000, "duration": 540},
                                         "ascent": 20, "descent": 15 if len(points)==3 else 20}}]}


def run(payload):
    with (patch.object(ors, "api_key", return_value="offline"),
          patch.object(ors, "post_json", side_effect=fake_ors) as calls,
          TestClient(app) as client):
        # No upstream server or wall-clock throttling in this simulation.
        app.state.searches.limiter.config = ApiConfig(directions_per_minute=100)
        submitted = client.post("/searches", json=payload)
        submitted.raise_for_status()
        path = "/searches/" + submitted.json()["id"]
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            state = client.get(path).json()
            if state["phase"] == "done":
                result = client.get(path + "/results")
                result.raise_for_status()
                assert calls.call_count == state["requests_used"]
                return dict(submitted=submitted.json(), status=state, results=result.json())
            time.sleep(.01)
        raise TimeoutError("Offline search did not finish")


if __name__ == "__main__":
    print(json.dumps(run(json.load(sys.stdin)), allow_nan=False))
