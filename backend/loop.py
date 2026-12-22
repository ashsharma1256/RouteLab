"""Request one road cycling loop and save the first GeoJSON feature."""

import argparse
import json

import requests

# Keep both the original script command and package imports working.
if __package__:
    from .units import m_to_km
    from .ors import ROOT, URL, api_key, build_request, extract_route, request_loop
else:
    from units import m_to_km
    from ors import ROOT, URL, api_key, build_request, extract_route, request_loop


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lon", type=float, required=True)
    parser.add_argument("--lat", type=float, required=True)
    parser.add_argument("--km", type=float, required=True)
    parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args()
    try:
        payload = build_request(args.lon, args.lat, args.km, args.seed)
        route = extract_route(request_loop(payload, api_key()))
        output = ROOT / "route.geojson"
        output.write_text(json.dumps(route, indent=2), encoding="utf-8")
    except requests.RequestException:
        parser.error("ORS request failed. Check connectivity and retry.")
    except (ValueError, OSError) as exc:
        parser.error(str(exc))

    info = route["properties"]
    if info['distance_m'] is not None:
        print(f"{m_to_km(info['distance_m']):.2f} km")
    if info["duration_s"] is not None:
        print(f"{info['duration_s']/60:.1f} min")
    print("Ascent (m):", info["ascent_m"], "Descent (m):", info["descent_m"])
    print("Extras:", ", ".join(info["extras"] or {}) or "none")
    for warning in info["warnings"] or []:
        print("Warning:", warning)
    print(f"Saved {output}")


if __name__ == "__main__":
    main()
