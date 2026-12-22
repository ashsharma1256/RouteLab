import { colors, feet, miles, percent, type Ride } from "./api";
import { ChevronDown } from "lucide-react";
export function Compare({
  routes,
  choose,
}: {
  routes: Ride[];
  choose: (i: number) => void;
}) {
  const metrics: [string, (r: Ride) => string][] = [
    ["Distance", (r) => miles(r.distance_m) + " mi"],
    ["Gain", (r) => (r.ascent_m == null ? "—" : feet(r.ascent_m) + " ft")],
    [
      "Time",
      (r) =>
        r.duration_s == null ? "—" : Math.round(r.duration_s / 60) + " min",
    ],
    ["Traffic est.", (r) => percent(r.scoring.penalties.T)],
    [
      "Terrain / 100",
      (r) =>
        r.scoring.terrain.K == null
          ? "—"
          : String(Math.round(100 * r.scoring.terrain.K)),
    ],
    ["To start", (r) => miles(r.start_distance_m) + " mi"],
    ["Match / 100", (r) => String(Math.round(r.scoring.desirability))],
  ];
  return (
    <details className="compare">
      <summary>
        Compare rides
        <ChevronDown />
      </summary>
      <div tabIndex={0} className="overflow-x-auto">
        <table>
          <thead>
            <tr>
              <th>Ride</th>
              {routes.map((r, i) => (
                <th key={r.candidate_id}>
                  <button
                    aria-label={"Select ride " + (i + 1)}
                    style={{ background: colors[i] }}
                    className="number"
                    onClick={() => choose(i)}
                  >
                    {i + 1}
                  </button>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {metrics.map(([name, value]) => (
              <tr key={name}>
                <th scope="row">{name}</th>
                {routes.map((r) => (
                  <td key={r.candidate_id}>{value(r)}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}
