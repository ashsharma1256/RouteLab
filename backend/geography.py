"""Great-circle calculations with longitude first and distances in meters."""

import math

Point = tuple[float, float]
EARTH_M = 6_371_008.8


def distance(a: Point, b: Point) -> float:
    """Haversine distance on a sphere."""
    lon1, lat1 = map(math.radians, a)
    lon2, lat2 = map(math.radians, b)
    h = (math.sin((lat2 - lat1) / 2) ** 2
         + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2)
    return 2 * EARTH_M * math.asin(math.sqrt(min(1, h)))


def destination(origin: Point, meters: float, bearing: float) -> Point:
    """Travel along a great circle at an initial bearing in radians from north."""
    lon, lat = map(math.radians, origin)
    angle = meters / EARTH_M
    y = (math.sin(lat) * math.cos(angle)
         + math.cos(lat) * math.sin(angle) * math.cos(bearing))
    end_lat = math.asin(max(-1, min(1, y)))
    delta = math.atan2(math.sin(bearing) * math.sin(angle) * math.cos(lat),
                       math.cos(angle) - math.sin(lat) * math.sin(end_lat))
    return (math.degrees(lon + delta) + 180) % 360 - 180, math.degrees(end_lat)
