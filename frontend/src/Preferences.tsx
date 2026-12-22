import { limitsMi, mile, miles, type Query } from "./api";
import params from "./parameters.json";
export function Preferences({
  q,
  change,
}: {
  q: Query;
  change: (patch: Partial<Query>) => void;
}) {
  return (
    <>
      {(["start_radius_m", "distance_m"] as const).map((key) => {
        const radius = key === "start_radius_m",
          value = +miles(q[key]),
          max = limitsMi[key];
        return (
          <div key={key} className="slider">
            <label>
              {radius ? "Start radius" : "Ride distance"}
              <span>
                <input
                  aria-label={
                    radius ? "Start radius miles" : "Ride distance miles"
                  }
                  type="number"
                  step="0.1"
                  min={radius ? 0 : 0.1}
                  max={max}
                  value={value || (radius ? 0 : "")}
                  placeholder="0"
                  required
                  onChange={(e) => change({ [key]: +e.target.value * mile })}
                />{" "}
                mi
              </span>
            </label>
            <input
              type="range"
              aria-label={
                radius ? "Adjust start radius" : "Adjust ride distance"
              }
              min={radius ? 0 : 0.1}
              max={max}
              step=".1"
              value={value}
              onChange={(e) => change({ [key]: +e.target.value * mile })}
              style={{
                background:
                  "linear-gradient(to right,#097455 " +
                  (value / max) * 100 +
                  "%,#e0e6e3 0)",
              }}
            />
            {radius && (
              <p>
                Only the start must be inside this radius. Your ride can go
                beyond it.
              </p>
            )}
          </div>
        );
      })}
      <label className="switch">
        Loop ride
        <input
          type="checkbox"
          checked={q.loop}
          onChange={(e) => change({ loop: e.target.checked })}
        />
      </label>
      <hr />
      {(["traffic", "difficulty"] as const).map((k) => (
        <label className="preference" key={k}>
          {k === "traffic" ? "Traffic preference" : "Terrain difficulty"}
          <select
            value={q[k]}
            onChange={(e) => change({ [k]: e.target.value })}
          >
            {(k === "traffic"
              ? Object.keys(params.model.weights)
              : [...Object.keys(params.model.targets), "no preference"]
            ).map((v) => (
              <option key={v} value={v}>
                {v[0].toUpperCase() + v.slice(1)}
              </option>
            ))}
          </select>
        </label>
      ))}
      <b>Search mode</b>
      <div className="modes">
        {(Object.keys(params.search.budgets) as Query["mode"][]).map((mode) => (
          <button
            key={mode}
            type="button"
            aria-pressed={mode === q.mode}
            onClick={() => change({ mode })}
          >
            {mode}
          </button>
        ))}
      </div>
      <p>Up to {params.search.budgets[q.mode]} routing requests</p>
    </>
  );
}
