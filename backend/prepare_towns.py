"""Convert a local LMEC municipal GeoJSON to RouteLab's compact ring format."""

import argparse
import gzip
import json
from pathlib import Path

from backend.towns import BOUNDARIES


def convert(data):
    rows = []
    for feature in data["features"]:
        geometry = feature["geometry"]
        polygons = geometry["coordinates"]
        if geometry["type"] == "Polygon":
            polygons = [polygons]
        elif geometry["type"] != "MultiPolygon":
            raise ValueError("Expected a polygon or multipolygon.")
        rings = [[[round(x, 6), round(y, 6)] for x, y in ring]
                 for polygon in polygons for ring in polygon]
        rows.append([feature["properties"]["census_name"], rings])
    return gzip.compress(json.dumps(rows, separators=(",", ":")).encode(), mtime=0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    args = parser.parse_args()
    packed = convert(json.loads(args.source.read_text(encoding="utf-8")))
    with BOUNDARIES.open("xb") as output:
        output.write(packed)
    print("Boundary file prepared. Restart the server to load it.")
