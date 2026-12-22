import { useState } from "react";
import { RideGuide } from "./RideGuide";
import {
  Bookmark,
  Eye,
  EyeOff,
  Mountain,
  Clock3,
  ChevronDown,
  MapPin,
  Info,
} from "lucide-react";
import { colors, feet, miles, percent, type Ride } from "./api";
export function Card({
  r,
  save,
  saved,
  demo,
  i,
  active,
  hidden,
  toggle,
  select,
}: {
  r: Ride;
  save: () => void;
  saved: boolean;
  demo: boolean;
  i: number;
  active: boolean;
  hidden: boolean;
  toggle: () => void;
  select: () => void;
}) {
  const [inspected, setInspected] = useState(false);
  const s = r.scoring,
    k = s.terrain.K,
    t = s.penalties.T;
  const m = Math.round((r.duration_s ?? 0) / 60);
  const paved = [1, 3, 4].reduce((sum, id) => sum + (s.surface_m[id] || 0), 0);
  const color = colors[i];
  return (
    <article
      className={"ride " + (active ? "active " : "") + (hidden ? "muted" : "")}
      style={{ "--route": color } as React.CSSProperties}
    >
      <button
        className="eye"
        aria-label={(hidden ? "Show" : "Hide") + " route " + (i + 1)}
        onClick={toggle}
      >
        {hidden ? <EyeOff /> : <Eye />}
      </button>
      <button className="select" onClick={select} aria-pressed={active}>
        <span className="flex items-center gap-2">
          <b className="number">{i + 1}</b>
          <strong>{miles(r.distance_m)} mi</strong>
          <span className="score">{Math.round(s.desirability)} match</span>
        </span>
        <span className="metrics">
          <span>
            <Clock3 />
            {r.duration_s == null
              ? "Unknown"
              : Math.floor(m / 60) + "h " + (m % 60) + "m"}
          </span>
          <span>
            <Mountain />
            {r.ascent_m == null
              ? "Unknown"
              : feet(r.ascent_m).toLocaleString() + " ft"}
          </span>
          <span>
            <MapPin />
            {miles(r.start_distance_m)} mi away
          </span>
        </span>
        <span className="facts">
          <span>
            Traffic est.<b>{percent(t)}</b>
          </span>
          <span>
            Terrain
            <b>
              {k == null ? (
                "Unknown"
              ) : (
                <>
                  <meter
                    min="0"
                    max="1"
                    value={k}
                    aria-label="Terrain difficulty"
                  />
                  {Math.round(k * 100)}
                </>
              )}
            </b>
          </span>
          <span>
            Paved¹
            <b>
              {s.coverage.surface ? percent(paved / r.distance_m) : "Unknown"}
            </b>
          </span>
        </span>
      </button>
      <button
        className="bookmark"
        disabled={saved}
        onClick={save}
        title="Save the full route and its settings in this browser"
      >
        <Bookmark fill={saved ? "currentColor" : "none"} />
        {saved ? "Saved" : "Save"}
      </button>
      <details
        onToggle={(e) => {
          if (e.currentTarget.open) setInspected(true);
        }}
      >
        <summary>
          Ride details
          <ChevronDown size={14} />
        </summary>
        {inspected && <RideGuide ride={r} rank={i + 1} demo={demo} />}
        <p>
          Match is desirability out of 100. Traffic is estimated exposure, not
          vehicle counts. Terrain measures climbing intensity.
        </p>
        <b>Objective J · {s.J.toFixed(3)}</b>
        <table>
          <thead>
            <tr>
              <th>Penalty</th>
              <th>Value</th>
              <th>Weight</th>
            </tr>
          </thead>
          <tbody>
            {Object.entries({
              E: "Distance",
              T: "Traffic",
              S: "Surface",
              B: "Retracing",
              Q: "Difficulty",
            }).map(([id, name]) => (
              <tr key={id}>
                <td>{name}</td>
                <td>{s.penalties[id].toFixed(3)}</td>
                <td>{percent(s.weights[id])}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <b>Data coverage</b>
        {Object.entries(s.coverage).map(([key, v]) => (
          <div className="flex justify-between" key={key}>
            {key}
            <span>{percent(v)}</span>
          </div>
        ))}
        <p>
          <Info size={14} /> ¹ Paved counts confirmed asphalt, concrete and
          paved segments. Unknown surfaces may also be paved.
        </p>
        {[...new Set([...r.warnings, ...s.warnings])].map((w) => (
          <p key={w}>{w}</p>
        ))}
      </details>
    </article>
  );
}
