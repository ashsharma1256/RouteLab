"""Pure Stage 3A checks on one normalized cycling route feature."""

import math
from decimal import Decimal

from backend.geography import Point, distance
from backend.optimization_config import OptimizationConfig


def _finite(value) -> bool:
    return type(value) in (float, int) and math.isfinite(value)


def _position(p) -> bool:
    return (isinstance(p, (tuple, list)) and len(p) in (2, 3)
            and all(_finite(x) for x in p)
            and -180 <= p[0] <= 180 and -90 <= p[1] <= 90)


def _access(props: dict, edges: int, warnings: list[str]) -> bool | None:
    """Return None for incomplete evidence. Never infer safety from routing."""
    if props.get("cycling_accessible") is False:
        return False
    extras = props.get("extras") or {}
    access = extras.get("roadaccessrestrictions") if isinstance(extras, dict) else None
    rows = access.get("values") if isinstance(access, dict) else None
    covered = 0
    uncertain = props.get("profile") != "cycling-road"
    if uncertain:
        warnings.append("Cycling-road routing profile unverified.")
    if not isinstance(rows, list):
        rows = []
    for row in rows:
        if not (isinstance(row, (list, tuple)) and len(row) == 3
                and all(type(x) is int for x in row)):
            uncertain = True
            continue
        start, end, code = row
        if not 0 <= start < end <= edges:
            uncertain = True
            continue
        if code == 1:  # ORS 'No'
            return False
        if code != 0 or start != covered:
            uncertain = True
        covered = end
    if uncertain or not edges or covered != edges:
        warnings.append("Road access missing, incomplete or conditional. Verify before riding.")
        return None
    return True


def evaluate(feature: dict, current: Point, start_radius_m: float, target_m: float,
             loop: bool, config: OptimizationConfig = OptimizationConfig()) -> dict:
    """Evaluate without changing the feature. None means unknown or unmeasurable."""
    if not _position(current) or not _finite(start_radius_m) or start_radius_m < 0:
        raise ValueError("Invalid current location or start radius.")
    if not _finite(target_m) or target_m <= 0 or type(loop) is not bool:
        raise ValueError("A positive target and boolean loop requirement are required.")

    props = feature.get("properties")
    props = props if isinstance(props, dict) else {}
    geometry = feature.get("geometry")
    geometry = geometry if isinstance(geometry, dict) else {}
    coords = geometry.get("coordinates")
    if not isinstance(coords, (list, tuple)):
        coords = []
    valid = (geometry.get("type") == "LineString" and len(coords) >= 2
             and all(_position(p) for p in coords)
             and any(tuple(p[:2]) != tuple(coords[0][:2]) for p in coords[1:]))
    warnings = [str(w.get("message", w) if isinstance(w, dict) else w)
                for w in props.get("warnings") or []]
    skipped = (props.get("skipped_segments") or props.get("connected") is False
               or any("skip" in w.lower() and "segment" in w.lower() for w in warnings))
    connected = valid and not skipped
    start = coords[0][:2] if coords and _position(coords[0]) else None
    end = coords[-1][:2] if coords and _position(coords[-1]) else None
    offset = distance(current[:2], start) if start else None
    closure = distance(start, end) if start and end else None

    length = props.get("distance_m")
    error = relative = None
    within = False
    if _finite(length):
        # Compare decimal meter quantities so subtraction cannot reject a boundary.
        delta = abs(Decimal(str(length)) - Decimal(str(target_m)))
        within = delta <= Decimal(str(config.distance_tolerance_m))
        error = float(delta)
        relative = error / target_m
    else:
        length = None
        warnings.append("Missing or nonfinite cycling distance.")

    checks = {
        "geometry": valid,
        "connected": connected,
        "positive_distance": length is not None and length > 0,
        "distance_tolerance": within,
        "start_radius": offset is not None and offset <= start_radius_m,
        "loop": not loop or (closure is not None and closure <= config.loop_closure_tolerance_m),
        "cycling_access": _access(props, max(0, len(coords) - 1), warnings),
    }
    reasons = {
        "geometry": "Expected a nondegenerate LineString with valid geographic vertices.",
        "connected": "Continuity failed due to invalid geometry or a disconnected or skipped leg.",
        "positive_distance": "Cycling distance must be finite and positive.",
        "distance_tolerance": "Cycling distance missing or outside the allowed range.",
        "start_radius": "Routed start missing or outside the allowed radius.",
        "loop": "Required loop closure missing or beyond tolerance.",
        "cycling_access": "Access explicitly prohibited on the route.",
    }
    failures = [reasons[name] for name, result in checks.items() if result is False]
    return dict(feasible=not failures, distance_m=length, absolute_error_m=error,
                relative_error=relative, start_distance_m=offset, closure_distance_m=closure,
                constraints=checks, rejection_reasons=failures, warnings=warnings)
