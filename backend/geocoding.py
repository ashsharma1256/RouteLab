"""Optional, single-call HeiGIT Photon lookup with its own usage accounting."""

from dataclasses import dataclass
from threading import Lock

import requests

from backend import ors, usage
from backend.api import Limiter
from backend.models import Place, Places


@dataclass(frozen=True)
class LookupLimits:
    geocode_per_minute: int = 30
    geocode_per_day: int = 1000


class LookupFailure(Exception):
    def __init__(self, status):
        self.status = status


class Geocoder:
    def __init__(self):
        self.lock = Lock()
        self.limiter = Limiter(LookupLimits())
        self.calls = 0

    def lookup(self, query: str) -> Places:
        return self._get("photon/v1/api", {"q": query, "limit": 5})

    def reverse(self, longitude: float, latitude: float) -> Places:
        return self._get("photon/v1/reverse", {"lon": longitude, "lat": latitude, "limit": 1})

    def _get(self, path, params) -> Places:
        try:
            key = ors.api_key()
        except ValueError:
            raise LookupFailure(503) from None
        with self.lock:
            try:
                self.limiter.acquire("geocode", wait=False)
                usage.enforce("geocode")
            except ValueError:
                raise LookupFailure(429) from None
            self.calls += 1
            count = self.calls
        try:
            response = requests.get("https://api.heigit.org/" + path,
                                    headers={"Authorization": key},
                                    params=params,
                                    timeout=(5, 15), allow_redirects=False)
            if response.status_code != 200:
                raise LookupFailure(429 if response.status_code == 429 else 502)
            places = []
            for feature in response.json()["features"]:
                props = feature["properties"]
                lon, lat = feature["geometry"]["coordinates"][:2]
                parts = [props.get(k) for k in ("name", "housenumber", "street", "city",
                                                 "state", "postcode", "country")]
                label = props.get("label") or ", ".join(dict.fromkeys(str(p) for p in parts if p))
                if not label:
                    continue
                places.append(Place(label=label.replace(key, "[redacted]"), longitude=lon, latitude=lat))
            return Places(places=places, geocoding_requests=count)
        except (requests.RequestException, ValueError, TypeError, KeyError, IndexError, AttributeError):
            raise LookupFailure(502) from None
