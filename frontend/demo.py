"""Generate illustrative closed tracks from scratch, without routing or private input."""
import json
from math import cos, sin, tau
from pathlib import Path

from backend.geography import destination, distance
from backend.models import Results
from backend.scoring import score
from backend.units import miles_to_m

CENTER = (13.405, 52.52)


def example(i, offset):
    angle = i*tau/5
    start = destination(CENTER, offset, angle)
    length = miles_to_m(20+i/2)
    center = destination(start, length/tau, angle)
    coords = []
    for j in range(120):
        t = tau*j/120
        radius = length/tau*(1+.09*sin(3*t)+.04*sin(7*t))
        point = start if not j else destination(center, radius, angle+t+tau/2)
        coords.append([*(round(v, 6) for v in point), round(80+25*cos((4+i)*t)+10*sin(9*t),1)])
    coords.append(coords[0])
    gain = sum(max(0,b[2]-a[2]) for a,b in zip(coords,coords[1:]))
    feature = dict(geometry=dict(type="LineString",coordinates=coords),
                   properties=dict(distance_m=length,ascent_m=gain,extras={
                       "surface":{"summary":[{"value":3,"distance":length*.63}]},
                       "waytype":{"summary":[{"value":3,"distance":length}]}}))
    return dict(candidate_id=i+1, geometry=feature["geometry"],actual_start=coords[0][:2],
                start_distance_m=distance(CENTER,coords[0][:2]),distance_m=length,
                duration_s=length/5,ascent_m=gain,descent_m=gain,
                scoring=score(feature,30000,"low","moderate",feasible=True),
                warnings=["Road access missing. Synthetic example only."],
                towns=["Sample A","Sample B","Sample A"],towns_complete=True)


if __name__ == "__main__":
    routes = [example(i,d) for i,d in enumerate([3600,4100,5200,6600,7100])]
    routes.sort(key=lambda r:r["scoring"]["J"])
    result = Results(search=dict(id="00000000-0000-4000-8000-000000000001",
        status="completed", phase="done", requests_used=20, request_budget=20, message=None),
        routes=routes,generated=5,feasible=5,near_duplicates=0,rejection_reasons={},warnings=[])
    Path(__file__).with_name("src").joinpath("demo.json").write_text(result.model_dump_json()+"\n")
