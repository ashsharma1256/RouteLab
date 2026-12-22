import { units } from "./parameters.json";
export const brand = "RouteLab";
export const mile = units.mile,
  feet = (m: number) => Math.round(m / units.foot),
  miles = (m: number) => (m / mile).toFixed(1);
export const limitsMi = { start_radius_m: 50, distance_m: 150 } as const;
export const colors = ["#087755", "#7653cf", "#cf601a", "#1473cc", "#d33872"];
export const percent = (x: number) => Math.round(x * 100) + "%";
export type Point = [number, number];
export interface Query {
  current_lon: number;
  current_lat: number;
  start_radius_m: number;
  distance_m: number;
  loop: boolean;
  traffic: string;
  difficulty: string;
  mode: "quick" | "standard" | "thorough";
  seed?: number;
}
export interface Status {
  id: string;
  status:
    | "queued"
    | "running"
    | "completed"
    | "partial"
    | "failed"
    | "cancelled"
    | "cancelling";
  phase: "queued" | "initial" | "refine" | "fresh" | "done";
  requests_used: number;
  request_budget: number;
  message: string | null;
}
export interface Ride {
  towns?: string[];
  towns_complete?: boolean;
  steps?: { instruction: string; road: string; distance_m: number }[];
  candidate_id: number;
  geometry: { type: "LineString"; coordinates: number[][] };
  actual_start: Point;
  distance_m: number;
  start_distance_m: number;
  duration_s: number | null;
  ascent_m: number | null;
  descent_m: number | null;
  warnings: string[];
  scoring: {
    J: number;
    desirability: number;
    terrain: {
      K: number | null;
      method: string;
      density_ft_per_mile: number | null;
      severity: number | null;
      steepness_used: boolean;
      elevation_available: boolean;
    };
    penalties: Record<string, number>;
    weights: Record<string, number>;
    surface_m: Record<string, number>;
    coverage: Record<string, number>;
    warnings: string[];
  };
}
export interface Results {
  search: Status;
  routes: Ride[];
  generated: number;
  feasible: number;
  near_duplicates: number;
  rejection_reasons: Record<string, number>;
  warnings: string[];
}
export interface Place {
  label: string;
  longitude: number;
  latitude: number;
}
export interface Places {
  places: Place[];
  geocoding_requests: number;
}
export interface Client {
  lookup: (text: string) => Promise<Places>;
  search: (
    q: Query,
    progress: (s: Status) => void,
    signal: AbortSignal,
  ) => Promise<Results>;
}
