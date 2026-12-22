"""Stage 3 limits and dimensionless scoring tables. See OPTIMIZATION.md for units."""

import math
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Mapping

from backend.units import miles_to_m

TRAFFIC = {0: .50, 1: 1., 2: .60, 3: .25, 4: .05, 5: .10, 6: 0., 7: .05,
           8: .50, 9: .50, 10: .50}
SURFACE = {0: .40, 1: 0., 2: .80, 3: 0., 4: 0., 5: .30, 6: .30, 7: .40,
           8: .50, 9: .70, 10: .70, 11: 1., 12: 1., 13: 1., 14: .30,
           15: 1., 16: .80, 17: 1., 18: .80}
GRADES = {**dict.fromkeys(range(-5, 1), 0.), 1: .05, 2: .15, 3: .40, 4: .75, 5: 1.}
TARGETS = {"easy": 0., "moderate": .33, "hard": .67, "very hard": 1.}
# Order follows the terms of J.
TERMS = ("E", "T", "S", "B", "Q")
WEIGHTS = {
    "very low": (.12, .52, .12, .04, .20),
    "low": (.24, .36, .16, .04, .20),
    "moderate": (.36, .20, .16, .08, .20),
    "unrestricted": (.52, .00, .20, .08, .20),
}


def _number(x):
    return type(x) in (int, float) and math.isfinite(x)


@dataclass(frozen=True)
class OptimizationConfig:
    # Inclusive nonnegative limits in meters.
    distance_tolerance_m: float = miles_to_m(5)
    loop_closure_tolerance_m: float = 10.
    traffic: Mapping = field(default_factory=lambda: TRAFFIC)
    surface: Mapping = field(default_factory=lambda: SURFACE)
    grades: Mapping = field(default_factory=lambda: GRADES)
    targets: Mapping = field(default_factory=lambda: TARGETS)
    weights: Mapping = field(default_factory=lambda: WEIGHTS)
    density_scale_ft_per_mile: float = 125.
    severity_scale: float = .15
    density_weight: float = .70  # severity gets the complement
    unknown_difficulty: float = .50
    minimum_grade_coverage: float = .80
    summary_relative_tolerance: float = .01
    match_offset_m: float = 3.
    match_angle_deg: float = 12.
    crossing_clearance_m: float = 1.
    match_vertical_m: float = 5.
    similarity_threshold: float = .65
    final_count: int = 5
    similarity_decimals: int = 12
    chunk_m: float = 20.

    def __post_init__(self):
        if type(self.similarity_decimals) is not int or not 1 <= self.similarity_decimals <= 15:
            raise ValueError("Similarity precision must be 1 to 15 decimal places.")
        if type(self.final_count) is not int or self.final_count < 1:
            raise ValueError("Final route count must be a positive integer.")
        for name in ("crossing_clearance_m", "match_vertical_m", "similarity_threshold", "distance_tolerance_m", "loop_closure_tolerance_m", "match_offset_m",
                     "density_scale_ft_per_mile", "severity_scale", "chunk_m", "match_angle_deg",
                     "density_weight", "unknown_difficulty", "minimum_grade_coverage",
                     "summary_relative_tolerance"):
            x = getattr(self, name)
            if not _number(x) or x < 0:
                raise ValueError(f"{name} must be finite and nonnegative.")
        if min(self.density_scale_ft_per_mile, self.severity_scale, self.chunk_m) <= 0:
            raise ValueError("Normalization scales and chunk length must be positive.")
        if self.match_angle_deg >= 90 or max(self.similarity_threshold, self.density_weight, self.unknown_difficulty,
                                             self.minimum_grade_coverage,
                                             self.summary_relative_tolerance) > 1:
            raise ValueError("Angle or fraction outside its range.")
        for name, defaults in (("traffic", TRAFFIC), ("surface", SURFACE),
                               ("grades", GRADES), ("targets", TARGETS)):
            table = dict(getattr(self, name))
            if not defaults.keys() <= table.keys() or any(
                    not _number(v) or not 0 <= v <= 1 for v in table.values()):
                raise ValueError(f"Invalid {name} table.")
            object.__setattr__(self, name, MappingProxyType(table))
        rows = {k: tuple(v) for k, v in self.weights.items()}
        if rows.keys() != WEIGHTS.keys():
            raise ValueError("Missing or unexpected traffic preferences.")
        for row in rows.values():
            if (len(row) != len(TERMS) or any(not _number(v) or v < 0 for v in row)
                    or not math.isclose(sum(row), 1) or not sum(row[:-1])):
                raise ValueError("Weights must sum to one with positive non-difficulty mass.")
        object.__setattr__(self, "weights", MappingProxyType(rows))


BUDGETS = {"quick": 20, "standard": 60, "thorough": 100}
OPERATIONS = {"distance": .35, "move": .30, "start": .20, "edit": .15}
PHASES = {"initial": .40, "refine": .40, "fresh": .20}


@dataclass(frozen=True)
class SearchConfig:
    """Stage 3D controls. Fractions are dimensionless. See OPTIMIZATION.md."""
    budgets: Mapping = field(default_factory=lambda: BUDGETS)
    allocations: Mapping = field(default_factory=lambda: PHASES)
    operations: Mapping = field(default_factory=lambda: OPERATIONS)
    pool_size: int = 12
    parent_exploration: float = .20
    violation_weight: float = 1.
    near_fraction: float = .15
    correction_gain: float = .75
    correction_limit: float = .25
    distance_jitter: float = .04
    start_step_m: float = 1000.
    waypoint_step_fraction: float = .04
    max_intermediate: int = 6

    def __post_init__(self):
        for name, defaults in (("budgets", BUDGETS), ("allocations", PHASES),
                               ("operations", OPERATIONS)):
            values = dict(getattr(self, name))
            if values.keys() != defaults.keys():
                raise ValueError(f"Expected {list(defaults)} in {name}.")
            if name == "budgets":
                if any(type(v) is not int or v < 2 for v in values.values()):
                    raise ValueError("Allow at least one Snap and one Directions call.")
            elif name == "allocations" and values == {"initial": 1., "refine": 0., "fresh": 0.}:
                pass  # Pure exploration never enters the post-initial scheduler.
            elif (any(not _number(v) or v <= 0 for v in values.values())
                  or not math.isclose(sum(values.values()), 1)):
                raise ValueError(f"{name} requires positive probabilities summing to one.")
            object.__setattr__(self, name, MappingProxyType(values))
        if any(type(v) is not int or v < 1 for v in (self.pool_size, self.max_intermediate)):
            raise ValueError("Pool size and intermediate limit must be positive integers.")
        for value in (self.parent_exploration, self.near_fraction, self.correction_gain,
                      self.distance_jitter, self.waypoint_step_fraction, self.correction_limit):
            if not _number(value) or not 0 <= value <= 1:
                raise ValueError("Search fractions must be in [0, 1].")
        if not 0 < self.correction_limit < 1 or not self.waypoint_step_fraction:
            raise ValueError("Require a positive step and a correction limit below one.")
        if not _number(self.start_step_m) or self.start_step_m <= 0:
            raise ValueError("Start movement must be positive and finite.")
        if not _number(self.violation_weight) or self.violation_weight < 0:
            raise ValueError("Violation weight must be finite and nonnegative.")


@dataclass(frozen=True)
class ApiConfig:
    """Per-endpoint request ceilings and bounded transport retries."""
    directions_per_minute: int = 40
    snap_per_minute: int = 100
    directions_per_day: int = 2000
    snap_per_day: int = 2000
    retries: int = 2
    backoff_s: float = 1.
    max_wait_s: float = 30.
    cache_enabled: bool = True
    cache_ttl_s: float = 300.

    def __post_init__(self):
        for name, value in vars(self).items():
            if name.endswith(("_minute", "_day")) and (type(value) is not int or value < 1):
                raise ValueError(f"Invalid endpoint limit: {name}")
        if type(self.retries) is not int or self.retries < 0:
            raise ValueError("Retries must be a nonnegative integer.")
        if any(not _number(v) or v <= 0 for v in (self.backoff_s, self.max_wait_s, self.cache_ttl_s)):
            raise ValueError("API durations must be positive finite seconds.")


@dataclass(frozen=True)
class StopConfig:
    enabled: bool = True
    mean_limit: float = .35
    worst_limit: float = .45
    improvement: float = .005
    patience: int = 6

    def __post_init__(self):
        if not all(_number(v) and 0 <= v <= 1 for v in
                   (self.mean_limit, self.worst_limit, self.improvement)):
            raise ValueError("Quality thresholds must lie in [0, 1].")
        if type(self.patience) is not int or self.patience < 1:
            raise ValueError("Patience must be a positive integer.")


BENCHMARK_SEEDS = (42, 73, 101)
BENCHMARK_LOCATIONS = {
    "berlin": (13.405, 52.52),
    "munich": (11.582, 48.1351),
    "hamburg": (9.9937, 53.5511),
}

# Offline sensitivity probes, separate from production search controls.
CALIBRATION_STEPS_M = (5, 100, 500, 1000, 1200, 5000)
SAMPLE_STRIDES = (2, 4, 8)

GENERATION_RESERVE = 3  # extra calls beyond one Snap and desired candidate count
# Artificial snap spacings for offline sensitivity analysis only, in meters.
SIMULATED_GRIDS_M = (50, 250, 500)

# Controlled validation only. Do not change PHASES or application defaults.
VALIDATION_SEEDS = (42, 123)
VALIDATION_MODE = "standard"
VALIDATION_STRATEGIES = {
    "A": dict(PHASES),
    "B": {"initial": .50, "refine": .20, "fresh": .30},
    "C": {"initial": 1., "refine": 0., "fresh": 0.},
}

# Transport outage guard, separate from the benchmark's search design.
DIRECTIONS_500_PAUSE_AFTER = 3  # consecutive proposals exhausting HTTP 500 attempts

# Opt-in Stage 3F comparison only. No changes to the application's SearchConfig.
REFINEMENT_PROFILES = {
    "current": OPERATIONS,
    "experimental": {"distance": .50, "move": .30, "start": .15, "edit": .05},
}
