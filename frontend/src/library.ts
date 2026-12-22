import { useEffect, useState } from "react";
import { limitsMi, mile, type Query, type Ride } from "./api";
import params from "./parameters.json";

// Whitelist settings so a future query field cannot silently persist location.
function settings(q: Query) {
  const { distance_m, start_radius_m, loop, traffic, difficulty, mode, seed } =
    q;
  return { distance_m, start_radius_m, loop, traffic, difficulty, mode, seed };
}
export interface Favorite {
  ride: Ride;
  preferences: ReturnType<typeof settings>;
  warnings: string[];
  date: string;
}
function load<T>(key: string, fallback: T): T {
  try {
    return JSON.parse(localStorage.getItem(key) ?? "null") ?? fallback;
  } catch {
    return fallback;
  }
}
function validSettings(q: Query) {
  return (
    Number.isFinite(q.distance_m) &&
    q.distance_m >= 0.1 * mile &&
    q.distance_m <= limitsMi.distance_m * mile &&
    Number.isFinite(q.start_radius_m) &&
    q.start_radius_m >= 0 &&
    q.start_radius_m <= limitsMi.start_radius_m * mile &&
    typeof q.loop === "boolean" &&
    Object.hasOwn(params.search.budgets, q.mode) &&
    Object.hasOwn(params.model.weights, q.traffic) &&
    (q.difficulty === "no preference" ||
      Object.hasOwn(params.model.targets, q.difficulty))
  );
}

function readable(entry: Favorite) {
  const r = entry?.ride,
    points = r?.geometry?.coordinates,
    s = r?.scoring;
  return (
    entry?.preferences &&
    Array.isArray(entry.warnings) &&
    Array.isArray(points) &&
    points.length >= 2 &&
    points.every(
      (p) =>
        Array.isArray(p) &&
        [2, 3].includes(p.length) &&
        p.every(Number.isFinite) &&
        Math.abs(p[0]) <= 180 &&
        Math.abs(p[1]) <= 90,
    ) &&
    Array.isArray(r.actual_start) &&
    r.actual_start[0] === points[0][0] &&
    r.actual_start[1] === points[0][1] &&
    Number.isFinite(s?.J) &&
    Number.isFinite(s.desirability) &&
    s.terrain &&
    s.coverage &&
    s.surface_m &&
    ["E", "T", "S", "B", "Q"].every(
      (k) =>
        Number.isFinite(s.penalties?.[k]) && Number.isFinite(s.weights?.[k]),
    ) &&
    Array.isArray(s.warnings) &&
    Array.isArray(r.warnings) &&
    (!r.towns || Array.isArray(r.towns)) &&
    (!r.steps || Array.isArray(r.steps))
  );
}
export function useLibrary(initial: Query, demo: boolean) {
  const prefix = demo ? "routelab.demo." : "routelab.";
  const prefs = prefix + "preferences.v1",
    rides = prefix + "rides.v1";
  const [query, setQuery] = useState(() => {
    const q = load(prefs, initial);
    if (!validSettings(q)) return initial;
    return { ...initial, ...settings(q) };
  });
  const [favorites, setFavorites] = useState<Favorite[]>(() => {
    const data = load<Favorite[]>(rides, []);
    return Array.isArray(data) ? data.filter(readable) : [];
  });
  const [warning, setWarning] = useState("");
  useEffect(() => {
    if (validSettings(query))
      try {
        localStorage.setItem(prefs, JSON.stringify(settings(query)));
      } catch {
        setWarning("Preferences could not be stored in this browser.");
      }
  }, [query]);
  function update(next: Favorite[]) {
    try {
      localStorage.setItem(rides, JSON.stringify(next));
      setFavorites(next);
      setWarning("");
      return true;
    } catch {
      setWarning(
        "Saved rides could not be updated. Check browser storage or free space.",
      );
      return false;
    }
  }
  function save(ride: Ride, warnings: string[]) {
    return update([
      {
        ride,
        warnings,
        date: new Date().toISOString(),
        preferences: settings(query),
      },
      ...favorites,
    ]);
  }
  function remove(entry: Favorite) {
    return update(favorites.filter((f) => f !== entry));
  }
  return { query, setQuery, favorites, save, remove, warning };
}
