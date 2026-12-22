import { useMemo, useState } from "react";
import { ChevronDown, Download, ExternalLink } from "lucide-react";
import { feet, miles, percent, type Ride } from "./api";
import { address } from "./http";
import { navigation, cues, position, download } from "./rideTools";
function Endpoint({
  name,
  point,
  demo,
}: {
  name: string;
  point: number[];
  demo: boolean;
}) {
  const [label, setLabel] = useState("");
  const [loading, setLoading] = useState(false);
  async function lookup() {
    setLoading(true);
    try {
      setLabel(await address(point));
    } catch {
      setLabel("Lookup unavailable. Use the coordinates.");
    } finally {
      setLoading(false);
    }
  }
  return (
    <div>
      <b>{name}</b>
      <div>{position(point).replace(",", ", ")}</div>
      {!demo &&
        (label ? (
          <p role="status">{label}</p>
        ) : (
          <button type="button" disabled={loading} onClick={lookup}>
            {loading ? "Looking up…" : "Find nearby address"}
          </button>
        ))}
    </div>
  );
}
export function RideGuide({
  ride,
  rank,
  demo,
}: {
  ride: Ride;
  rank: number;
  demo: boolean;
}) {
  const { approach, route, profile } = useMemo(() => navigation(ride), [ride]);
  const { steps, roads } = useMemo(() => cues(ride), [ride]);
  const end = ride.geometry.coordinates.at(-1)!;
  const same = position(end) === position(ride.actual_start);
  return (
    <div className="guide">
      <h4>Route overview</h4>
      <Endpoint
        name={same ? "Start and finish" : "Start"}
        point={ride.actual_start}
        demo={demo}
      />
      {!same && <Endpoint name="Finish" point={end} demo={demo} />}
      {ride.towns?.length ? (
        <p>
          <b>MA towns</b> · {ride.towns.join(" → ")}
          {!ride.towns_complete && " (partial coverage)"}
        </p>
      ) : (
        <p>Town data unavailable. Coverage is limited to Massachusetts.</p>
      )}
      {roads.length > 0 && (
        <p>
          <b>Most distance on</b> · {roads.join(", ")}
        </p>
      )}
      <p>Retraced distance · {percent(ride.scoring.penalties.B)}</p>
      <div className="links">
        <a href={approach} target="_blank" rel="noreferrer">
          Navigate to start <ExternalLink />
        </a>
        <a href={route} target="_blank" rel="noreferrer">
          Open in Google Maps (approx.) <ExternalLink />
        </a>
        <button onClick={() => download(ride, rank)}>
          Download GPX <Download />
        </button>
      </div>
      <p>
        Google Maps recalculates the ride and may change roads. GPX preserves
        the original track.
      </p>
      <h4>Elevation and terrain</h4>
      {profile ? (
        <>
          <p>
            Low {feet(profile.low)} ft · High {feet(profile.high)} ft
          </p>
          {profile.grade != null && (
            <p>
              Longest climb ≈ {miles(profile.longest)} mi · Steepest uphill ≈{" "}
              {profile.grade.toFixed(1)}%<br />
              Estimated from consecutive 100 m intervals.
            </p>
          )}
        </>
      ) : (
        <p>Elevation profile unavailable.</p>
      )}
      {steps.length ? (
        <details>
          <summary>
            Turn-by-turn directions ({steps.length})<ChevronDown />
          </summary>
          <ol aria-label="Directions">
            {steps.map((step, i) => (
              <li key={i}>
                <b>{step.at} mi</b> {step.text}
              </li>
            ))}
          </ol>
        </details>
      ) : (
        <p>Turn directions unavailable for this ride.</p>
      )}
      <h4>Scoring</h4>
    </div>
  );
}
