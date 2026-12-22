"""Shared OpenRouteService requests and GeoJSON extraction."""

import math
import time
from email.utils import parsedate_to_datetime
import os
from pathlib import Path

import requests
from dotenv import load_dotenv

if __package__:
    from .units import km_to_m
else:
    from units import km_to_m

ROOT = Path(__file__).resolve().parents[1]
BASE = "https://api.heigit.org/openrouteservice/v2"
URL = f"{BASE}/directions/cycling-road/geojson"
ROUND_TRIP_LIMIT_M = 100_000
SNAP_URL = f"{BASE}/snap/cycling-road/json"


class NoRoute(ValueError):
    """A location could not be matched or connected."""


def api_key() -> str:
    load_dotenv(ROOT / ".env", interpolate=False)
    key = os.getenv("ORS_API_KEY", "").strip()
    if not key:
        raise ValueError("Set ORS_API_KEY in .env or your environment.")
    return key


def directions(coordinates: list) -> dict:
    return {
        "coordinates": coordinates,
        "elevation": True,
        "extra_info": ["surface", "waytype", "steepness"],
        "instructions": False,
    }


def build_request(lon: float, lat: float, km: float, seed: int) -> dict:
    return round_trip(lon, lat, km_to_m(km), seed)


def round_trip(lon: float, lat: float, length_m: float, seed: int) -> dict:
    if not (-180 <= lon <= 180 and -90 <= lat <= 90):
        raise ValueError("Longitude or latitude outside its valid range.")
    if not math.isfinite(length_m) or length_m <= 0:
        raise ValueError("Distance must be positive and finite.")
    payload = directions([[lon, lat]])
    payload["options"] = {"round_trip": {"length": length_m, "points": 3, "seed": seed}}
    return payload


def request_loop(payload: dict, key: str) -> dict:
    return post_json(URL, payload, key)


class QuotaExhausted(ValueError):
    """A zero remaining header must stop later jobs on the same endpoint."""


class TransientError(ValueError):
    def __init__(self, status, delay=None):
        self.status = status
        self.delay = delay
        super().__init__(f"ORS HTTP {status}. Retry later.")


class ResponseData(dict):
    """Carry HTTP reuse constraints without adding them to the GeoJSON."""
    ttl = None


def retry_delay(value):
    if not value:
        return None
    try:
        return int(value) if value.isdigit() else max(0, parsedate_to_datetime(value).timestamp() - time.time())
    except (ValueError, OverflowError, TypeError, AttributeError):
        return None


def post_json(url: str, payload: dict, key: str) -> dict:
    response = requests.post(
        url, headers={"Authorization": key}, json=payload, timeout=(5, 60), allow_redirects=False
    )
    if response.is_redirect is True:
        raise ValueError("Unexpected ORS redirect. Check the configured endpoint.")
    if not response.ok:
        status = response.status_code
        if status in (401, 403):
            raise ValueError(f"ORS HTTP {status}. Check authorization or daily quota.")
        if status in (429, 502, 503, 504, 500, 408):
            if status == 429 and response.headers.get("X-RateLimit-Remaining") == "0":
                raise QuotaExhausted("ORS HTTP 429. Quota exhausted.")
            raise TransientError(status, retry_delay(response.headers.get("Retry-After")))
        try:
            code = response.json()["error"]["code"]
        except (KeyError, TypeError, ValueError):
            code = None
        if code in (2009, 2010):
            raise NoRoute(f"ORS routing error {code}")
        raise ValueError(f"ORS HTTP {status}. Check quota and inputs.")
    data = ResponseData(response.json())
    data.quota_empty = response.headers.get("X-RateLimit-Remaining") == "0"
    control = str(response.headers.get("Cache-Control", "")).lower()
    for directive in control.split(","):
        name, _, value = directive.strip().partition("=")
        if name in ("no-store", "no-cache"):
            data.ttl = 0
            break
        if name == "max-age":
            data.ttl = int(value) if value.isdigit() else 0
    return data


def directions_steps(properties):
    """Keep complete cue sheets only. A missing step would shift later mileages."""
    steps = []
    try:
        for segment in properties.get("segments", []):
            if not segment.get("steps"):
                return []
            for step in segment["steps"]:
                text = step["instruction"]
                length = float(step["distance"])
                if not isinstance(text, str) or not text.strip() or not math.isfinite(length) or length < 0:
                    return []
                steps.append(dict(instruction=text, road=str(step.get("name") or ""), distance_m=length))
    except (AttributeError, KeyError, ValueError, TypeError, OverflowError):
        return []
    return steps


def optional_measure(value):
    """Malformed optional measurements cannot invalidate a whole results list."""
    return value if type(value) in (float, int) and math.isfinite(value) and value >= 0 else None


def extract_route(data: dict) -> dict:
    """Keep the original geometry so extra-info indices still match its vertices."""
    try:
        feature = data["features"][0]
        geometry = feature["geometry"]
        properties = feature["properties"]
        summary = properties.get("summary") or {}
        query = (data.get("metadata") or {}).get("query") or {}
        if geometry["type"] != "LineString" or len(geometry["coordinates"]) < 2:
            raise ValueError("Expected a nonempty route LineString.")
        return {
            "type": "Feature",
            "geometry": geometry,
            "properties": {
                **({"steps": directions_steps(properties)} if "segments" in properties else {}),
                "distance_m": summary.get("distance"),
                **{k: properties[k] for k in ("connected", "cycling_accessible") if k in properties},
                "profile": query.get("profile"),
                "skipped_segments": query.get("skip_segments", []),
                "duration_s": optional_measure(summary.get("duration")),
                "ascent_m": optional_measure(properties.get("ascent", summary.get("ascent"))),
                "descent_m": optional_measure(properties.get("descent", summary.get("descent"))),
                "extras": properties.get("extras") or {},
                "warnings": properties.get("warnings") or [],
            },
        }
    except (KeyError, IndexError, TypeError, AttributeError) as exc:
        raise ValueError("ORS returned no usable route or summary.") from exc
