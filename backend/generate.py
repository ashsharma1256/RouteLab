"""Generate road cycling candidates from a user's current location."""

import argparse
import json
import sys

from backend.api import RequestBudget
from backend.candidates import Ride, collection, generate
from backend.selection import evaluate_candidate, select
from backend.units import km_to_m, m_to_km
from backend.optimizer import optimize, BUDGET_STOP, QUALITY_STOP
from backend.optimization_config import GENERATION_RESERVE, BUDGETS, TARGETS, WEIGHTS, OptimizationConfig
from backend.ors import ROOT, api_key


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--current-lon", type=float, required=True)
    parser.add_argument("--current-lat", type=float, required=True)
    parser.add_argument("--start-radius-km", type=float, required=True)
    parser.add_argument("--distance-km", type=float, required=True)
    parser.add_argument("--loop", action=argparse.BooleanOptionalAction, required=True)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--count", type=int)
    source.add_argument("--optimize", choices=BUDGETS, nargs="?", const="thorough",
                        help="Run local search (default mode: thorough).")
    parser.add_argument("--final-count", type=int, default=OptimizationConfig.final_count)
    parser.add_argument("--seed", type=int)
    parser.add_argument("--traffic", choices=WEIGHTS, default="moderate")
    parser.add_argument("--difficulty", choices=[*TARGETS, "no preference"], default="no preference")
    args = parser.parse_args()
    output = ROOT / "candidates.geojson"
    try:
        config = OptimizationConfig(final_count=args.final_count)
        ride = Ride((args.current_lon, args.current_lat), km_to_m(args.start_radius_km),
                    km_to_m(args.distance_km), args.loop,
                    args.final_count if args.optimize else args.count, args.seed)
        key = api_key()
        if args.optimize:
            routes, selected, diagnostics = optimize(
                ride, key, args.traffic, args.difficulty, args.optimize, config)
        else:
            gateway = RequestBudget(key, ride.count + 1 + GENERATION_RESERVE)
            routes, issues = generate(ride, key, gateway=gateway)
            for reason, count in issues.items():
                print(f"{count} × {reason}", file=sys.stderr)
            for feature in routes:
                evaluate_candidate(feature, ride, args.traffic, args.difficulty, config)
            selected, diagnostics = select(routes, config)
            diagnostics.update(generation_issues=dict(issues), retries=gateway.retries,
                               cache_hits=gateway.hits, requests=gateway.limit - gateway.remaining,
                               requests_by_phase=gateway.calls, failed_requests=gateway.failures)
        recommendations = collection(ride, selected)
        recommendations["diagnostics"] = diagnostics
        selected_output = ROOT / "selected.geojson"
        selected_output.write_text(json.dumps(recommendations, allow_nan=False), encoding="utf-8")
        if routes:
            result = json.dumps(collection(ride, routes), allow_nan=False)
            output.write_text(result, encoding="utf-8")
    except (ValueError, OSError) as exc:
        parser.error(str(exc))

    for feature in selected if args.optimize else routes:
        p = feature["properties"]
        report = p["feasibility"]
        length = report["distance_m"]
        label = f"{m_to_km(length):.2f} km" if length is not None else "unknown"
        print(f"#{p['candidate_id']} {p['method']} | start {p['start_distance_m']:.0f} m away"
              f" | ride {label} | ascent {p['ascent_m']} m")
        print("  ", "Feasible" if report["feasible"] else "Rejected", *report["rejection_reasons"])
        scoring = p["scoring"]
        if scoring["J"] is not None:
            print(f"  J {scoring['J']:.4f} | terrain {scoring['terrain']['K']}")
            if scoring["desirability"] is not None:
                print(f"  Desirability {scoring['desirability']:.1f}/100")
        for warning in report["warnings"] + scoring["warnings"]:
            print("  Warning:", warning)
    if routes:
        print(f"Saved {len(routes)} candidates to {output}")
    else:
        print("No candidates generated. Prior candidate export unchanged.", file=sys.stderr)
    print(f"Recommendations saved to {selected_output}")
    print(json.dumps(diagnostics, indent=2))
    if args.optimize:
        return int(not routes or diagnostics["termination"] not in (BUDGET_STOP, QUALITY_STOP))
    return int(len(routes) < ride.count)


if __name__ == "__main__":
    sys.exit(main())
