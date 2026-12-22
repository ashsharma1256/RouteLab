import katex from "katex";
import "katex/dist/katex.min.css";
import data from "./parameters.json";
import { percent } from "./api";
const { model: m, search: s, comparisons } = data;
const tex = String.raw;
function math(source: string) {
  return (
    <div
      className="formula"
      dangerouslySetInnerHTML={{
        __html: katex.renderToString(source, { displayMode: true }),
      }}
    />
  );
}
function coefficients(table: Record<string, number>) {
  return Object.entries(table)
    .sort(([a], [b]) => Number(a) - Number(b))
    .map(([id, v]) => id + " → " + v)
    .join(", ");
}
export default function Method() {
  const tolerance = m.distance_tolerance_m / data.units.mile;
  const trials = comparisons.filter((c) => c.winner !== "incomparable");
  return (
    <main className="method">
      <h1>Route selection</h1>
      <p>
        OpenRouteService routes road bikes on OpenStreetMap data. It supplies
        distance, estimated time and, when available, elevation and road
        attributes. RouteLab estimates traffic exposure and terrain intensity.
        Neither the estimates nor the match score establish safety.
      </p>
      <h2>1 &ensp; Objective function</h2>
      <p>For each feasible ride γ, minimize</p>
      {math(tex`J(\gamma)=\alpha E+\beta T+\delta S+\lambda B+\mu Q.`)}
      <p>
        For ride length <i>L</i> and target <i>D</i> in miles, <i>E</i> = |
        <i>L</i> − <i>D</i>| / {tolerance}. Retracing <i>B</i> is the fraction
        of horizontal distance previously ridden in either direction.
      </p>
      <p>
        Traffic <i>T</i> and surface <i>S</i> are distance-weighted mean
        penalties for road and surface classes. Unknown portions receive{" "}
        {m.traffic[0]} and {m.surface[0]}, respectively. We have no measured
        vehicle counts.
      </p>
      <p>
        Terrain intensity combines ascent <i>h</i> in ft/mi and mean grade
        penalty <i>C</i> over classified distance, including zero penalties for
        level and downhill sections.
      </p>
      {math(
        tex`K=${m.density_weight}\min(1,h/${m.density_scale_ft_per_mile})+${+(1 - m.density_weight).toFixed(5)}\min(1,C/${m.severity_scale}).`,
      )}
      <p>
        Use grades at ≥ {percent(m.minimum_grade_coverage)} coverage. A sole
        available component receives full weight. <i>Q</i> is the absolute gap
        between <i>K</i> and the target (
        {Object.entries(m.targets)
          .map(([k, v]) => k + " " + v)
          .join(", ")}
        ), or {m.unknown_difficulty} if both inputs are missing.
      </p>
      <p>
        Without a terrain preference we omit <i>Q</i> and renormalize the other
        weights. Match equals 100(1 − <i>J</i>).
      </p>
      <details>
        <summary>Weights and ORS class coefficients</summary>
        <table>
          <thead>
            <tr>
              <th>Traffic</th>
              {["E", "T", "S", "B", "Q"].map((t) => (
                <th key={t}>{t}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {Object.entries(m.weights).map(([key, row]) => (
              <tr key={key}>
                <th scope="row">{key}</th>
                {row.map((v, i) => (
                  <td key={i}>{v}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
        <p>
          Each pair gives ORS class ID → penalty. If summary lengths differ from
          ride length by more than {percent(m.summary_relative_tolerance)}, we
          prefer usable indexed segments. Gaps and conflicts remain unknown.
        </p>
        <p>
          <i>Way type.</i> {coefficients(m.traffic)}.
        </p>
        <p>
          <i>Surface.</i> {coefficients(m.surface)}.
        </p>
        <p>
          <i>Steepness.</i> {coefficients(m.grades)}.
        </p>
      </details>
      <h2>2 &ensp; Stochastic search</h2>
      <p>
        Quick, Standard and Thorough allow {s.budgets.quick},{" "}
        {s.budgets.standard} and {s.budgets.thorough} requests, including snaps
        and retries. Strategy A targets {percent(s.allocations.initial)} initial
        exploration, {percent(s.allocations.refine)} refinement and{" "}
        {percent(s.allocations.fresh)} fresh exploration. A full list of
        high-quality rides can trigger early stopping when improvements stall.
      </p>
      <p>
        We sample seeded loops and waypoint routes. Refinement favors better,
        less frequently selected parents and can consider distance misses up to
        an extra {percent(s.near_fraction)} of <i>D</i>. Moves adjust distance,
        shift a waypoint, move the start or edit waypoints, with respective
        weights {Object.values(s.operations).map(percent).join(", ")}{" "}
        renormalized over eligible moves.
      </p>
      <p>
        Final rides must be connected, have positive length within ±{tolerance}{" "}
        miles of <i>D</i> and respect explicit cycling prohibitions. Missing
        access data requires review. Only the snapped and actual starts must lie
        within the straight-line radius. Travel there is excluded. Required
        loops close within {m.loop_closure_tolerance_m} m. Otherwise either
        shape qualifies.
      </p>
      <p>
        Consider feasible rides in increasing <i>J</i>, breaking ties by
        candidate ID. For unique road lengths <i>a</i> and <i>b</i> and
        estimated shared length <i>x</i> in either direction, length-weighted
        Jaccard similarity is
      </p>
      {math(tex`\operatorname{Jac}(A,B)=\frac{x}{a+b-x}.`)}
      <p>
        Skip a ride if similarity to any retained ride exceeds{" "}
        {percent(m.similarity_threshold)}. Keep at most {m.final_count}. Nearby
        parallel roads can be mistaken for shared segments.
      </p>
      <p>
        <i>Preliminary evidence.</i> In {trials.length} matched live trials
        across {new Set(trials.map((t) => t.city)).size} cities, A had the
        lowest mean <i>J</i> in {trials.filter((t) => t.winner === "A").length}{" "}
        and independent random search in{" "}
        {trials.filter((t) => t.winner === "C").length}. The incomplete
        benchmark cannot establish general superiority or validate rider
        preferences.
      </p>
    </main>
  );
}
