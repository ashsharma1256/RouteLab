import L from "leaflet";
import { mile, type Ride } from "./api";

export const position = ([lon, lat]: number[]) => lat + "," + lon;
// Tracks are immutable. Share the distance axis across the chart and ride guide.
const axes = new WeakMap<Ride, number[]>();
export function trackDistances(ride: Ride) {
  const cached = axes.get(ride);
  if (cached) return cached;
  const points = ride.geometry.coordinates;
  const distances = [0];
  for (let i = 1; i < points.length; i++) {
    const [x, y] = points[i - 1],
      [u, v] = points[i];
    distances.push(distances[i - 1] + L.latLng(y, x).distanceTo([v, u]));
  }
  axes.set(ride, distances);
  return distances;
}
export function navigation(ride: Ride) {
  const points = ride.geometry.coordinates;
  const distances = trackDistances(ride);
  const total = distances.at(-1)!;
  const start = position(ride.actual_start),
    end = position(points.at(-1)!);
  // Three intermediate points fit Google's mobile browser limit.
  const via = new Set<string>();
  for (const f of [0.25, 0.5, 0.75]) {
    const i = distances.findIndex((d) => d >= total * f);
    const point = position(points[i]);
    if (point !== start && point !== end) via.add(point);
  }
  const maps = "https://www.google.com/maps/dir/?";
  const approach = maps + new URLSearchParams({ api: "1", destination: start });
  const route =
    maps +
    new URLSearchParams({
      api: "1",
      origin: start,
      destination: end,
      travelmode: "bicycling",
      ...(via.size ? { waypoints: [...via].join("|") } : {}),
    });
  return { approach, route, profile: climbs(points, distances) };
}

// Sample at 100 m intervals. Use the longest run of positive intervals.
function climbs(points: number[][], distances: number[]) {
  if (points.some((p) => p.length < 3)) return null;
  let low = Infinity,
    high = -Infinity;
  for (const p of points) {
    low = Math.min(low, p[2]);
    high = Math.max(high, p[2]);
  }
  let last = points[0][2],
    run = 0,
    longest = 0,
    grade = 0,
    i = 1;
  for (let d = 100; d <= distances.at(-1)!; d += 100) {
    while (distances[i] < d) i++;
    const f = (d - distances[i - 1]) / (distances[i] - distances[i - 1]);
    const height = points[i - 1][2] + f * (points[i][2] - points[i - 1][2]);
    const rise = height - last;
    run = rise > 0 ? run + 100 : 0;
    longest = Math.max(longest, run);
    grade = Math.max(grade, rise); // meters gained per 100 horizontal meters
    last = height;
  }
  return { low, high, longest, grade: distances.at(-1)! >= 100 ? grade : null };
}
export function cues(ride: Ride) {
  let distance = 0;
  const roads = new Map<string, number>();
  const steps = (ride.steps ?? []).map((step) => {
    const at = (distance / mile).toFixed(2);
    distance += step.distance_m;
    if (step.road && step.road !== "-" && step.distance_m > 0)
      roads.set(step.road, (roads.get(step.road) ?? 0) + step.distance_m);
    return { at, text: step.instruction };
  });
  return {
    steps,
    roads: [...roads]
      .sort((a, b) => b[1] - a[1])
      .slice(0, 4)
      .map(([name]) => name),
  };
}
export function download(ride: Ride, rank: number) {
  const track = ride.geometry.coordinates
    .map(
      ([lon, lat, z]) =>
        `<trkpt lat="${lat}" lon="${lon}">${z == null ? "" : `<ele>${z}</ele>`}</trkpt>`,
    )
    .join("\n");
  const xml = `<?xml version="1.0" encoding="UTF-8"?><gpx version="1.1" creator="RouteLab" xmlns="http://www.topografix.com/GPX/1/1"><metadata><desc>Routing © openrouteservice.org · Map data © OpenStreetMap contributors</desc></metadata><trk><name>Ride ${rank}</name><trkseg>${track}</trkseg></trk></gpx>`;
  const link = document.createElement("a");
  link.href = URL.createObjectURL(
    new Blob([xml], { type: "application/gpx+xml" }),
  );
  link.download = "ride-" + rank + ".gpx";
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 30000);
}
