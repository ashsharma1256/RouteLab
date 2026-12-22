import sample from "./demo.json";
import params from "./parameters.json";
import {
  type Query,
  type Results,
  type Client,
  type Status,
  type Place,
} from "./api";
export const initial: Query = {
  current_lon: 13.405,
  current_lat: 52.52,
  start_radius_m: 10000,
  distance_m: 30000,
  loop: true,
  traffic: "low",
  difficulty: "moderate",
  mode: "quick",
};
export const places: Place[] = [
  ["Berlin, Germany", 13.405, 52.52],
  ["Brandenburg Gate", 13.3777, 52.5163],
  ["Hamburg, Germany", 9.9937, 53.5511],
  ["Munich, Germany", 11.582, 48.1351],
].map(([label, longitude, latitude]) => ({
  label: String(label),
  longitude: Number(longitude),
  latitude: Number(latitude),
}));
// Validated by backend.models.Results in frontend/sync.py. All five rides close exactly.
export const example = sample as unknown as Results;
export const scenarios = [
  "Success",
  "Partial",
  "No routes",
  "Rate limit",
  "Server error",
];
function offset(q: Query, [x, y]: number[]) {
  const rad = Math.PI / 180;
  return (
    2 *
    params.units.earth *
    Math.asin(
      Math.sqrt(
        Math.min(
          1,
          Math.sin(((q.current_lat - y) * rad) / 2) ** 2 +
            Math.cos(q.current_lat * rad) *
              Math.cos(y * rad) *
              Math.sin(((q.current_lon - x) * rad) / 2) ** 2,
        ),
      ),
    )
  );
}
export function mockClient(scenario: string): Client {
  return {
    async lookup(s) {
      return {
        geocoding_requests: 0,
        places: s.trim()
          ? places.filter((p) =>
              p.label.toLowerCase().includes(s.trim().toLowerCase()),
            )
          : [],
      };
    },
    async search(q, progress, signal) {
      const budget = params.search.budgets[q.mode];
      const status: Status = {
        ...example.search,
        status: "running",
        request_budget: budget,
        requests_used: 0,
        phase: "initial",
        message: null,
      };
      for (let i = 0; i < (scenario === "Partial" ? 5 : 10); i++) {
        signal.throwIfAborted();
        progress({
          ...status,
          phase: i < 4 ? "initial" : i < 8 ? "refine" : "fresh",
          requests_used: Math.round((budget * i) / 10),
        });
        await new Promise((resolve) => setTimeout(resolve, 320));
      }
      signal.throwIfAborted();
      if (scenario === "Rate limit")
        throw Error("Request limit reached. Wait a minute and try again.");
      if (scenario === "Server error")
        throw Error("Routing is temporarily unavailable. Try again shortly.");
      const partial = scenario === "Partial";
      const routes = example.routes
        .map((r) => ({ ...r, start_distance_m: offset(q, r.actual_start) }))
        .filter(
          (r) =>
            r.start_distance_m <= q.start_radius_m &&
            Math.abs(r.distance_m - q.distance_m) <=
              params.model.distance_tolerance_m,
        )
        .slice(
          0,
          scenario === "No routes" ? 0 : partial ? 2 : params.model.final_count,
        );
      return {
        ...example,
        routes,
        feasible: routes.length,
        search: {
          ...status,
          status: partial ? "partial" : "completed",
          phase: "done",
          requests_used: partial ? budget / 2 : budget,
          message: partial ? "Service interrupted" : "Request budget exhausted",
        },
      };
    },
  };
}
