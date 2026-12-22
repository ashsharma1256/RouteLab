"""Independent Stage 3B objective. Feasibility only gates the displayed score."""

import math
from decimal import Decimal

from backend.geometry_matching import retracing
from backend.metadata import distribution, number, traffic_exposure, weighted
from backend.optimization_config import TERMS, OptimizationConfig
from backend.units import m_to_feet, m_to_miles


def distance_penalty(length, target, tolerance):
    error = abs(Decimal(str(length)) - Decimal(str(target)))
    if tolerance == 0:
        if error:
            raise ValueError("Nonzero error cannot be normalized by zero tolerance.")
        return 0.
    return float(error / Decimal(str(tolerance)))


def applied_weights(traffic, difficulty, config):
    if traffic not in config.weights or difficulty not in (*config.targets, "no preference"):
        raise ValueError("Unknown traffic or difficulty preference.")
    weights = dict(zip(TERMS, config.weights[traffic]))
    if difficulty == "no preference":
        weights["Q"] = 0.
    mass = math.fsum(weights.values())
    return {term: weight / mass for term, weight in weights.items()}


def terrain(length, ascent, grades, coverage, preference, config):
    density = h = severity = c = None
    if number(ascent) and ascent >= 0:
        density = m_to_feet(ascent) / m_to_miles(length)
        h = min(1., density / config.density_scale_ft_per_mile)
    if coverage > 0 and coverage >= config.minimum_grade_coverage:
        known = {k: v for k, v in grades.items() if k is not None}
        severity = min(1., weighted(known, config.grades) / coverage)
        c = min(1., severity / config.severity_scale)

    if h is not None and c is not None:
        k = config.density_weight * h + (1 - config.density_weight) * c
        method = "combined"
    elif h is not None:
        k, method = h, "elevation only"
    elif c is not None:
        k, method = c, "steepness only"
    else:
        k, method = None, "unknown"

    if preference == "no preference":
        q = 0.
    elif k is None:
        q = config.unknown_difficulty
    else:
        q = abs(k - config.targets[preference])
    return q, dict(density_ft_per_mile=density, severity=severity, K=k, method=method,
                   elevation_available=h is not None, steepness_used=c is not None)


def score(feature, target_m, traffic="moderate", difficulty="no preference",
          *, feasible=None, config=OptimizationConfig(), cache=None):
    """Score a normalized feature independently of any rejection reasons."""
    props = feature["properties"]
    length = props.get("distance_m")
    if not all(number(d) and d > 0 for d in (length, target_m)):
        raise ValueError("Scoring requires positive finite ride and target lengths.")
    coords = feature["geometry"]["coordinates"]
    weights = applied_weights(traffic, difficulty, config)
    extras = props.get("extras")
    extras = extras if isinstance(extras, dict) else {}
    warnings = []
    shares, coverage, sources = {}, {}, {}
    for key, table in (("waytype", config.traffic), ("surface", config.surface),
                       ("steepness", config.grades)):
        shares[key], coverage[key], sources[key] = distribution(
            extras.get(key), coords, length, table, config.summary_relative_tolerance,
            unknown=None if key == "steepness" else 0)
        if sources[key] != "summary":
            warnings.append(f"{key} distance source: {sources[key]}.")
        if coverage[key] < 1:
            action = "see terrain method" if key == "steepness" else "unknown penalty applied"
            warnings.append(f"{key}: {(1 - coverage[key]) * length:.3f} m unclassified, {action}.")

    q, details = terrain(length, props.get("ascent_m"), shares["steepness"],
                         coverage["steepness"], difficulty, config)
    if not details["elevation_available"]:
        warnings.append("Elevation gain unavailable.")
    elif props.get("ascent_source") == "vertex_differences":
        warnings.append("Elevation gain estimated from vertex differences.")
    if details["steepness_used"] and coverage["steepness"] < 1:
        warnings.append("Estimated severity from the classified portion.")
    if details["K"] is None and difficulty != "no preference":
        warnings.append("Used configured unknown difficulty penalty.")
    if any(code in shares["waytype"] for code in (8, 9, 10)):
        warnings.append("Steps, ferry or construction reported. Review cycling access.")

    penalties = dict(E=distance_penalty(length, target_m, config.distance_tolerance_m),
                     T=traffic_exposure(shares["waytype"], config),
                     S=weighted(shares["surface"], config.surface),
                     B=cache.retracing(coords) if cache else retracing(coords, config), Q=q)
    objective = math.fsum(weights[k] * penalties[k] for k in TERMS)
    return dict(traffic=traffic, difficulty=difficulty, penalties=penalties,
                weights=weights, J=objective,
                desirability=100 * (1 - objective) if feasible else None,
                coverage=coverage, sources=sources, terrain=details,
                surface_m={str(k): v * length for k, v in shares["surface"].items()},
                warnings=warnings)
