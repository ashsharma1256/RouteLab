import json
import math
import unittest
from dataclasses import replace

from backend.geography import EARTH_M
from backend.geometry_matching import retracing
from backend.optimization_config import OptimizationConfig
from backend.scoring import applied_weights, score
from backend.units import feet_to_m, miles_to_m

CONFIG = OptimizationConfig()
MILE = miles_to_m(1)


def summary(*rows):
    return {"summary": [{"value": code, "distance": length} for code, length in rows]}


def ride(ascent=None, **extras):
    return {"geometry": {"type": "LineString", "coordinates": [[0, 0], [.001, 0], [.002, 0]]},
            "properties": {"distance_m": MILE, "extras": extras, "ascent_m": ascent}}


def measure(*points):
    coords = [[math.degrees(x / EARTH_M), math.degrees(y / EARTH_M)] for x, y in points]
    return retracing(coords, CONFIG)


class MatchingTests(unittest.TestCase):
    def test_reverse_and_multiple_passes(self):
        self.assertAlmostEqual(measure((0, 0), (100, 0), (0, 0)), .5)
        self.assertAlmostEqual(measure((0, 0), (100, 0), (0, 0), (100, 0)), 2/3)

    def test_same_direction(self):
        square = [(0, 0), (100, 0), (100, 100), (0, 100), (0, 0)]
        self.assertAlmostEqual(measure(*square, (100, 0)), .2)

    def test_partial_different_sampling(self):
        self.assertAlmostEqual(measure((0, 0), (100, 0), (93, 0), (71, 0), (50, 0)), 1/3)

    def test_offset_and_parallel(self):
        self.assertAlmostEqual(measure((0, 0), (100, 0), (100, 2), (0, 2)), 100/202)
        self.assertAlmostEqual(measure((0, 0), (100, 0), (100, 6), (0, 6)), 0)

    def test_crossing(self):
        self.assertAlmostEqual(measure((0, 0), (100, 100), (100, 0), (0, 100)), 0)


class ScoringTests(unittest.TestCase):
    def test_hand_calculation(self):
        feature = ride(feet_to_m(62.5), waytype=summary((1, MILE/2), (6, MILE/2)),
                       surface=summary((2, MILE/2), (3, MILE/2)),
                       steepness=summary((2, MILE/2), (-2, MILE/2)))
        s = score(feature, MILE, "low", "moderate", feasible=True)
        self.assertAlmostEqual(s["terrain"]["density_ft_per_mile"], 62.5)
        self.assertAlmostEqual(s["terrain"]["severity"], .075)
        self.assertAlmostEqual(s["terrain"]["K"], .5)
        for key, value in zip("ETSBQ", [0, .5, .4, 0, .17]):
            self.assertAlmostEqual(s["penalties"][key], value)
        self.assertAlmostEqual(s["J"], .278)
        self.assertAlmostEqual(s["desirability"], 72.2)
        self.assertAlmostEqual(s["surface_m"]["2"], MILE/2)

    def test_all_preferences(self):
        for traffic in CONFIG.weights:
            for difficulty in (*CONFIG.targets, "no preference"):
                s = score(ride(0), MILE, traffic, difficulty, feasible=True)
                self.assertAlmostEqual(sum(s["weights"].values()), 1)
                self.assertEqual(s["penalties"]["Q"], CONFIG.targets.get(difficulty, 0))
                self.assertEqual(s["weights"]["Q"], 0 if difficulty == "no preference" else .2)
                self.assertTrue(all(0 <= x <= 1 for x in s["penalties"].values()))
                self.assertTrue(0 <= s["J"] <= 1)
                json.dumps(s, allow_nan=False)

    def test_renormalize(self):
        weights = dict(CONFIG.weights, low=(.1, .1, .2, .1, .5))
        row = applied_weights("low", "no preference", replace(CONFIG, weights=weights))
        self.assertEqual(list(row.values()), [.2, .2, .4, .2, 0])
        with self.assertRaises(ValueError):
            replace(CONFIG, weights=dict(weights, low=(.1, .1, .1, .1, .1)))

    def test_distance_unclipped(self):
        s = score(ride(), MILE + 2 * 8046.72, feasible=False)
        self.assertAlmostEqual(s["penalties"]["E"], 2)
        self.assertIsNone(s["desirability"])
        self.assertEqual(score(ride(), MILE + 8046.72)["penalties"]["E"], 1)

    def test_missing(self):
        s = score(ride(), MILE, difficulty="easy")
        self.assertIsNone(s["terrain"]["K"])
        self.assertEqual(s["penalties"]["Q"], .5)
        self.assertEqual(s["penalties"]["T"], .5)
        self.assertEqual(s["penalties"]["S"], .4)
        self.assertFalse(any(s["coverage"].values()))
        self.assertTrue(s["warnings"])
        self.assertEqual(score(ride(), MILE)["penalties"]["Q"], 0)

    def test_partial_and_unknown(self):
        s = score(ride(waytype=summary((1, MILE/2)),
                       surface=summary((999, MILE/2), (3, MILE/2))), MILE)
        self.assertEqual(s["coverage"]["waytype"], .5)
        self.assertEqual(s["coverage"]["surface"], .5)
        self.assertAlmostEqual(s["penalties"]["T"], .75)
        self.assertAlmostEqual(s["penalties"]["S"], .2)

    def test_excess_and_geometry_fallback(self):
        feature = ride(waytype=summary((1, MILE), (6, MILE)),
                       surface={"summary": [{"value": 1, "distance": 1}],
                                "values": [[0, 1, 11], [0, 1, 11], [1, 2, 3]]})
        s = score(feature, MILE)
        self.assertAlmostEqual(s["penalties"]["T"], .5)
        self.assertAlmostEqual(s["penalties"]["S"], .5)
        self.assertEqual(s["sources"]["surface"], "geometry")
        self.assertAlmostEqual(sum(s["surface_m"].values()), MILE)

    def test_grade_effect(self):
        def climb(code):
            return score(ride(10, steepness=summary((code, MILE/4), (0, 3*MILE/4))), MILE)
        self.assertGreater(climb(4)["terrain"]["K"], climb(1)["terrain"]["K"])

    def test_grade_fallback(self):
        partial = summary((1, MILE*.8))
        s = score(ride(steepness=partial), MILE)
        self.assertAlmostEqual(s["terrain"]["K"], .05/.15)
        self.assertEqual(s["terrain"]["method"], "steepness only")
        poor = summary((5, MILE*.79))
        self.assertIsNone(score(ride(steepness=poor), MILE)["terrain"]["K"])
        s = score(ride(feet_to_m(200), steepness=poor), MILE)
        self.assertEqual(s["terrain"]["K"], 1)
        self.assertEqual(s["terrain"]["method"], "elevation only")
