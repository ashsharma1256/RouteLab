import json
import math
import unittest
from dataclasses import replace

from backend.geography import EARTH_M
from backend.geometry_matching import retracing, similarity
from backend.optimization_config import OptimizationConfig
from backend.selection import select

CONFIG = OptimizationConfig()


def xy(x, y=0, *z):
    return [math.degrees(x / EARTH_M), math.degrees(y / EARTH_M), *z]


def line(start=0, end=100, y=0):
    return [xy(start, y), xy(end, y)]


def route(cid, objective, coords, feasible=True):
    return {"geometry": {"type": "LineString", "coordinates": coords},
            "properties": {"candidate_id": cid, "scoring": {"J": objective},
                           "feasibility": {"feasible": feasible,
                                           "rejection_reasons": [] if feasible else ["distance"]}}}


class GeometryTests(unittest.TestCase):
    def check(self, a, b, expected):
        value = similarity(a, b)
        self.assertTrue(0 <= value <= 1)
        self.assertEqual(value, similarity(b, a))
        self.assertEqual(value, similarity(a[::-1], b))
        self.assertAlmostEqual(value, expected)

    def test_identity_and_repeated_traversals(self):
        self.check(line(), line(), 1)
        repeated = [xy(x) for x in (0, 100, 30, 0, 80, 100)]
        self.check(line(), repeated, 1)
        self.check(repeated, line(50, 150), 1/3)
        self.assertAlmostEqual(retracing(repeated, CONFIG), 2/3)

    def test_partial(self):
        self.check(line(), line(25, 125), 75/125)
        self.check(line(), line(100, 200), 0)
        self.check(line(), line(300, 500), 0)

    def test_parallel_and_coordinate_noise(self):
        for y in (.1, 1, 2.9, 3.1, 6):
            self.check(line(), line(y=y), float(y < 3))
        self.assertGreater(similarity(line(), [xy(0, .3), xy(50, -.3), xy(100, .3)]), .99)

    def test_curves(self):
        def arc(step):
            return [xy(100 * math.cos(t), 100 * math.sin(t))
                    for t in map(math.radians, range(0, 91, step))]
        for step in (10, 18):
            value = similarity(arc(step), arc(1))
            self.assertGreater(value, .99)
            self.assertEqual(value, similarity(arc(1), arc(step)))

    def test_crossings(self):
        for degrees in (1, 3, 5, 10, 30, 90):
            t = math.radians(degrees)
            x, y = 100 * math.cos(t), 100 * math.sin(t)
            self.check(line(-100, 100), [xy(-x, -y), xy(x, y)], 0)

    def test_vertical_separation(self):
        base = [xy(0, 0, 10), xy(100, 0, 10)]
        higher = [xy(0, 0, 18), xy(100, 0, 18)]
        self.check(base, higher, 0)
        self.check(base, line(), 1)
        self.check(base, [xy(0, 0, 10), xy(100, 0, 20)], 1/3)
        self.assertAlmostEqual(retracing(base + higher[::-1], CONFIG), 0)

    def test_rotated_loop(self):
        corners = [xy(0), xy(100), xy(100, 100), xy(0, 100)]
        self.check(corners + corners[:1], corners[2:] + corners[:3], 1)


class SelectionTests(unittest.TestCase):
    def test_strict_threshold(self):
        for length, count in [(65, 2), (65.001, 1)]:
            _, report = select([route(1, .1, line()), route(2, .2, line(end=length))])
            self.assertEqual(report["selected"], count)
        self.assertEqual(similarity(line(), line(end=65)), .65)

    def test_best_duplicate_and_all_prior_routes(self):
        pool = [route(1, .4, line()), route(2, .1, line(y=20)),
                route(3, .2, line()), route(4, .5, line(y=20))]
        selected, report = select(pool)
        self.assertEqual(selected, [pool[1], pool[2]])
        self.assertEqual(report["near_duplicates"], 2)
        self.assertEqual(report["conflicts"][1][0]["selected"], 3)
        self.assertEqual(report["conflicts"][4][0]["selected"], 2)
        self.assertEqual(len(report["pairwise"]), 1)
        self.assertTrue(report["shortfall"])
        self.assertEqual(len(pool), 4)

    def test_ties_and_limit(self):
        pool = [route(i, .2, line(y=i * 10)) for i in range(7, 0, -1)]
        for order in (pool, pool[::-1]):
            _, report = select(order)
            self.assertEqual(report["ranked_ids"], [1, 2, 3, 4, 5])
            self.assertEqual(len(report["pairwise"]), 10)
            self.assertIsNone(report["shortfall"])
        self.assertEqual(len(select(pool, replace(CONFIG, final_count=2))[0]), 2)

    def test_undefined_and_infeasible(self):
        pool = [route(i, x, line()) for i, x in enumerate([None, math.nan, math.inf])]
        pool.append(route(4, .01, line(), False))
        selected, report = select(pool)
        self.assertFalse(selected)
        self.assertEqual(report["feasible"], 3)
        self.assertEqual(len(report["unavailable_scores"]), 3)
        self.assertEqual(report["rejection_reasons"], {"distance": 1})
        json.dumps(report, allow_nan=False)
        for candidates in ([], pool[-1:]):
            selected, report = select(candidates)
            self.assertFalse(selected)
            self.assertTrue(report["shortfall"])

    def test_conflict_with_two_distinct_selections(self):
        # The middle road covers 80% of each, but the first pair share only 60%.
        pool = [route(1, .1, line(0, 80)), route(2, .2, line(20, 100)),
                route(3, .3, line(0, 100))]
        _, report = select(pool)
        self.assertEqual(report["ranked_ids"], [1, 2])
        self.assertEqual(len(report["conflicts"][3]), 2)
        self.assertEqual(report["pairwise"][0]["similarity"], .6)
        self.assertEqual(report["near_duplicates"], 1)

    def test_invalid_config(self):
        for args in (dict(final_count=0), dict(similarity_threshold=1.01),
                     dict(crossing_clearance_m=-1), dict(match_vertical_m=-1)):
            with self.assertRaises(ValueError):
                replace(CONFIG, **args)
