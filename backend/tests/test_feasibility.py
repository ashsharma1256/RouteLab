import json
import math
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from backend import generate

from backend import units
from backend.feasibility import evaluate
from backend.geography import distance
from backend.optimization_config import OptimizationConfig

HOME = (0, 0)
START = (0.005, 0)
FAR = (0.1, 0)


def route(length=30000, coords=None, **props):
    return {"type": "Feature",
            "geometry": {"type": "LineString",
                         "coordinates": [START, FAR, START] if coords is None else coords},
            "properties": {"distance_m": length, "profile": "cycling-road", **props}}


def check(feature, radius=1000, loop=True, **kwargs):
    return evaluate(feature, HOME, radius, 30000, loop, **kwargs)


class FeasibilityTests(unittest.TestCase):
    def test_units(self):
        for to_m, from_m, meters in [
            (units.miles_to_m, units.m_to_miles, 1609.344),
            (units.km_to_m, units.m_to_km, 1000),
            (units.feet_to_m, units.m_to_feet, 0.3048),
        ]:
            self.assertEqual(to_m(1), meters)
            self.assertAlmostEqual(from_m(to_m(123.4)), 123.4)

    def test_config(self):
        for value in (-1, math.inf, math.nan, True):
            with self.assertRaises(ValueError):
                OptimizationConfig(value)
            with self.assertRaises(ValueError):
                OptimizationConfig(loop_closure_tolerance_m=value)
        self.assertFalse(check(route(30001), config=OptimizationConfig(0))["feasible"])

    def test_distance_boundaries(self):
        for length in (30000, 21953.28, 38046.72):
            report = check(route(length))
            self.assertTrue(report["feasible"])
            self.assertEqual(report["distance_m"], length)
            error = 0 if length == 30000 else 8046.72
            self.assertEqual(report["absolute_error_m"], error)
            self.assertEqual(report["relative_error"], error / 30000)
        for length in (21953.279, 38046.721):
            self.assertFalse(check(route(length))["constraints"]["distance_tolerance"])

    def test_bad_length(self):
        for length in (0, -5, None, math.inf, math.nan, False, "30000"):
            report = check(route(length))
            self.assertFalse(report["constraints"]["positive_distance"])
            json.dumps(report, allow_nan=False)

    def test_start_boundary_and_unrestricted_intermediate(self):
        radius = distance(HOME, START)
        self.assertGreater(distance(HOME, FAR), radius)
        self.assertTrue(check(route(), radius)["feasible"])
        self.assertFalse(check(route(), radius - 0.001)["feasible"])

    def test_snap_overrides_cached_fields(self):
        feature = route(coords=[FAR, START, FAR], selected_start=HOME,
                        actual_start=HOME, start_distance_m=0)
        report = check(feature)
        self.assertFalse(report["constraints"]["start_radius"])
        self.assertEqual(report["start_distance_m"], distance(HOME, FAR))

    def test_zero_radius(self):
        self.assertTrue(check(route(coords=[HOME, FAR, HOME]), 0)["feasible"])
        self.assertFalse(check(route(), 0)["feasible"])

    def test_closure(self):
        for end, expected in [((0.00508, 0), True), ((0.0051, 0), False)]:
            report = check(route(coords=[START, FAR, end]))
            self.assertEqual(report["feasible"], expected)
            self.assertEqual(report["closure_distance_m"], distance(START, end))

    def test_optional_loop(self):
        for end in (START, FAR):
            self.assertTrue(check(route(coords=[START, HOME, end]), loop=False)["feasible"])

    def test_geometry(self):
        for coords in ([], [START], [START, START], [START, None, FAR],
                       [START, (181, 0), FAR], [START, (0, math.nan), FAR]):
            self.assertFalse(check(route(coords=coords))["constraints"]["geometry"])
        feature = route(coords=[[START, FAR], [HOME, START]])
        feature["geometry"]["type"] = "MultiLineString"
        self.assertFalse(check(feature)["feasible"])
        for props in (dict(connected=False), dict(skipped_segments=[1])):
            self.assertFalse(check(route(**props))["constraints"]["connected"])

    def test_access(self):
        missing = check(route())
        self.assertTrue(missing["feasible"])
        self.assertIsNone(missing["constraints"]["cycling_access"])
        self.assertTrue(missing["warnings"])
        for code, expected in [(1, False), (0, True), (16, None)]:
            feature = route(extras={"roadaccessrestrictions": {"values": [[0, 2, code]]}})
            report = check(feature)
            self.assertIs(report["constraints"]["cycling_access"], expected)
            self.assertEqual(report["feasible"], expected is not False)

    def test_collect_all_failures_without_modifying_candidate(self):
        feature = route(50000, [FAR, HOME], cycling_accessible=False)
        original = json.dumps(feature)
        report = check(feature)
        self.assertEqual(len(report["rejection_reasons"]), 4)
        self.assertEqual(json.dumps(feature), original)

    def test_cli_keeps_both_results(self):
        features = [route(30000), route(50000)]
        for i, feature in enumerate(features):
            feature["properties"].update(candidate_id=i, actual_start=START,
                                         start_distance_m=distance(START, HOME),
                                         method="round_trip", ascent_m=None)
        args = "generate --current-lon 0 --current-lat 0 --start-radius-km 1"
        args += " --distance-km 30 --loop --count 2"
        with TemporaryDirectory() as folder, (
            patch.object(generate, "ROOT", Path(folder))
        ), patch.object(generate, "api_key", return_value="test"), (
            patch.object(generate, "generate", return_value=(features, {}))
        ), patch("sys.argv", args.split()), redirect_stdout(StringIO()):
            self.assertEqual(generate.main(), 0)
            saved = json.loads((Path(folder) / "candidates.geojson").read_text())
            ranked = json.loads((Path(folder) / "selected.geojson").read_text())
        self.assertEqual(ranked["type"], "FeatureCollection")
        self.assertEqual(ranked["diagnostics"]["ranked_ids"], [0])
        self.assertEqual(ranked["features"], saved["features"][:3])
        home, marker, route_feature = ranked["features"]
        self.assertEqual(home["geometry"]["coordinates"], list(HOME))
        self.assertEqual(marker["geometry"]["coordinates"], route_feature["geometry"]["coordinates"][0])
        reports = [f["properties"]["feasibility"] for f in saved["features"][2::2]]
        self.assertEqual([r["feasible"] for r in reports], [True, False])
        scores = [f["properties"]["scoring"] for f in saved["features"][2::2]]
        self.assertIsNotNone(scores[0]["desirability"])
        self.assertIsNone(scores[1]["desirability"])
        self.assertGreater(scores[1]["penalties"]["E"], 1)
