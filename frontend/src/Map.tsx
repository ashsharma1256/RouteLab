import { trackDistances } from "./rideTools";
import { useMemo, useState, useEffect, useRef } from "react";
import L from "leaflet";
import {
  MapContainer,
  TileLayer,
  useMapEvents,
  Circle,
  Marker,
  Polyline,
  Tooltip,
} from "react-leaflet";
import { Plus, Minus, Scan, ChevronDown, Mountain, Radius } from "lucide-react";
import { type Point, type Query, type Ride, colors, feet, miles } from "./api";
const mapTilerKey = import.meta.env.VITE_MAPTILER_KEY;
interface Props {
  saved?: boolean;
  query: Query;
  routes: Ride[];
  selected: number;
  hidden: number[];
  choose: (i: number) => void;
  pick?: (p: Point) => void;
}
const latlng = ([x, y]: number[]): Point => [y, x];
function Layers({
  saved,
  routes,
  query: q,
  selected,
  hidden,
  choose,
  pick,
}: Props) {
  const [radius, setRadius] = useState(true);
  const [expanded, setExpanded] = useState(() => window.innerHeight > 510);
  useEffect(() => {
    const size = window.matchMedia("(max-height:510px)");
    const resize = () => setExpanded(!size.matches);
    size.addEventListener("change", resize);
    return () => size.removeEventListener("change", resize);
  }, []);
  const [error, setError] = useState(false);
  const center: Point = [q.current_lat, q.current_lon];
  // Keep the clicked point stationary until the confirmation finishes.
  const [pending, setPending] = useState<L.LatLng | null>(null);
  const onPick = useRef(pick);
  onPick.current = pick;
  const picking = !!pick;
  useEffect(() => {
    if (!pending) return;
    if (!picking) {
      setPending(null);
      return;
    }
    const timer = window.setTimeout(() => {
      onPick.current?.([pending.lng, pending.lat]);
      setPending(null);
    }, 720);
    return () => window.clearTimeout(timer);
  }, [pending, picking]);
  const map = useMapEvents({
    click: (e) => {
      if (pick) setPending(e.latlng);
    },
  });
  const current = routes[selected];
  const chart =
    !pick &&
    current &&
    !hidden.includes(selected) &&
    current.geometry.coordinates.every((p) => Number.isFinite(p[2]));
  function fit() {
    const size = map.getSize();
    if (!size.x || !size.y) return;
    const sideChart =
      chart && expanded && window.innerHeight <= 510 && size.x >= 550;
    const bounds =
      saved && current
        ? L.latLngBounds([latlng(current.actual_start)])
        : L.latLng(center).toBounds(q.start_radius_m * 2);
    routes.forEach((r, i) => {
      if (!hidden.includes(i))
        r.geometry.coordinates.forEach((p) => bounds.extend(latlng(p)));
    });
    map.fitBounds(bounds, {
      paddingTopLeft: [30, 60],
      paddingBottomRight: [
        sideChart ? size.x * 0.5 : 30,
        Math.min(size.y * 0.45, chart && expanded && !sideChart ? 200 : 70),
      ],
      maxZoom: 16,
      animate: false,
    });
  }
  useEffect(() => {
    // Only refit on resize or a change in visible bounds, never on polling.
    const ob = new ResizeObserver(() => {
      map.invalidateSize({ pan: false });
      fit();
    });
    ob.observe(map.getContainer());
    return () => ob.disconnect();
  }, [routes, q, expanded, chart, hidden]);
  const controls = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (controls.current) L.DomEvent.disableClickPropagation(controls.current);
  }, []);
  return (
    <>
      <TileLayer
        url={
          mapTilerKey
            ? `https://api.maptiler.com/maps/outdoor-v4/256/{z}/{x}/{y}.png?key=${mapTilerKey}`
            : "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
        }
        className="tiles"
        eventHandlers={{
          tileerror: () => setError(true),
          tileload: () => setError(false),
        }}
        attribution={
          (mapTilerKey
            ? '<a href="https://www.maptiler.com/copyright/">© MapTiler</a> · '
            : '') +
          '<a href="https://openrouteservice.org/">© openrouteservice.org</a> · ' +
          '<a href="https://www.openstreetmap.org/copyright">© OpenStreetMap</a> contributors · ' +
          '<a href="https://www.openstreetmap.org/fixthemap">Report a map issue</a>'
        }
      />
      {!saved && radius && (
        <Circle
          center={center}
          radius={q.start_radius_m}
          interactive={false}
          pathOptions={{
            weight: 2,
            dashArray: "6 7",
            color: "#277960",
            fillOpacity: 0.045,
          }}
        />
      )}
      {routes
        .map((r, i) => ({ r, i }))
        .sort((a, b) => Number(a.i === selected) - Number(b.i === selected))
        .map(({ r, i }) =>
          hidden.includes(i) ? null : (
            <Road
              key={i + "-" + (i === selected) + "-" + !!pick}
              ride={r}
              i={i}
              active={i === selected}
              choose={choose}
              picking={!!pick}
            />
          ),
        )}
      {!saved && (
        <Marker
          key={String(picking)}
          position={pending ?? center}
          interactive={!picking}
          keyboard={!picking}
          title="Current location"
          zIndexOffset={900}
          icon={L.divIcon({
            className: pending ? "pin confirmed" : "pin",
            iconSize: [19, 19],
          })}
        >
          <Tooltip>Current location</Tooltip>
        </Marker>
      )}
      <div ref={controls} className="map-ui">
        {!saved && (
          <button
            className="map-label"
            aria-pressed={radius}
            onClick={() => setRadius(!radius)}
          >
            <Radius size={17} />
            {miles(q.start_radius_m)} mi start radius
          </button>
        )}
        <div className="zoom">
          <button aria-label="Fit routes" onClick={fit}>
            <Scan />
          </button>
          <button aria-label="Zoom in" onClick={() => map.zoomIn()}>
            <Plus />
          </button>
          <button aria-label="Zoom out" onClick={() => map.zoomOut()}>
            <Minus />
          </button>
        </div>
        {pick && (
          <div role="status" className="prompt">
            {pending ? "✓ Location set" : "Tap the map to set your location"}
          </div>
        )}
        {error && <small className="offline">Base tiles unavailable</small>}
        {chart && (
          <div className="profile" data-expanded={expanded}>
            <button
              onClick={() => setExpanded(!expanded)}
              aria-expanded={expanded}
            >
              <Mountain size={18} color={colors[selected]} />
              Elevation profile{" "}
              <span className="ml-auto">Route {selected + 1}</span>
              <ChevronDown
                size={16}
                style={{ rotate: expanded ? "0deg" : "180deg" }}
              />
            </button>
            {expanded && (
              <Chart key={selected} ride={current} color={colors[selected]} />
            )}
          </div>
        )}
      </div>
    </>
  );
}
function Road({
  ride: r,
  i,
  active,
  choose,
  picking,
}: {
  ride: Ride;
  i: number;
  active: boolean;
  choose: Props["choose"];
  picking: boolean;
}) {
  const p = useMemo(() => r.geometry.coordinates.map(latlng), [r]);
  const color = colors[i];
  return (
    <>
      <Polyline
        positions={p}
        interactive={false}
        smoothFactor={0}
        pathOptions={{ color: "white", weight: active ? 9 : 6, opacity: 0.9 }}
      />
      <Polyline
        positions={p}
        smoothFactor={0}
        interactive={!picking}
        eventHandlers={{ click: () => choose(i) }}
        pathOptions={{
          color,
          weight: active ? 5.5 : 3.8,
          opacity: active ? 1 : 0.86,
        }}
      >
        <Tooltip sticky>
          Route {i + 1} · {miles(r.distance_m)} mi
        </Tooltip>
      </Polyline>
      <Marker
        position={latlng(r.actual_start)}
        title={"Select route " + (i + 1)}
        zIndexOffset={active ? 500 : 0}
        icon={L.divIcon({
          html: '<b style="background:' + color + '">' + (i + 1) + "</b>",
          className: "start",
          iconSize: [30, 30],
        })}
        interactive={!picking}
        keyboard={!picking}
        eventHandlers={{ click: () => choose(i) }}
      >
        <Tooltip>Route {i + 1} start</Tooltip>
      </Marker>
    </>
  );
}
function Chart({ ride, color }: { ride: Ride; color: string }) {
  const c = ride.geometry.coordinates;
  const [index, setIndex] = useState<number | null>(null);
  const { alt, max, min, xs, line } = useMemo(() => {
    const alt = c.map((p) => feet(p[2]));
    const max = alt.reduce((a, b) => Math.max(a, b)),
      min = alt.reduce((a, b) => Math.min(a, b));
    const distances = trackDistances(ride);
    // Scale horizontal progress to match the official cycling length.
    const xs = distances.map((d) => d / (distances.at(-1) || 1));
    const line = alt
      .map(
        (a, i) =>
          xs[i] * 600 + "," + (58 - (54 * (a - min)) / (max - min || 1)),
      )
      .join(" ");
    return { alt, max, min, xs, line };
  }, [ride]);
  function inspect(e: React.PointerEvent<SVGSVGElement>) {
    const box = e.currentTarget.getBoundingClientRect();
    const fraction = (e.clientX - box.left) / box.width;
    let lo = 0,
      hi = c.length - 1;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (xs[mid] < fraction) lo = mid + 1;
      else hi = mid;
    }
    setIndex(lo > 0 && fraction - xs[lo - 1] < xs[lo] - fraction ? lo - 1 : lo);
  }
  const reading =
    index === null
      ? ""
      : miles(xs[index] * ride.distance_m) + " mi · " + alt[index] + " ft";
  const height = (m: number | null) => (m == null ? "—" : feet(m) + " ft");
  return (
    <>
      <div className="profile-stats">
        <span>Gain {height(ride.ascent_m)}</span>
        <span>Loss {height(ride.descent_m)}</span>
        <span>Peak {max} ft</span>
      </div>
      {index !== null && (
        <Marker
          position={latlng(c[index])}
          interactive={false}
          keyboard={false}
          zIndexOffset={1500}
          icon={L.divIcon({ className: "probe", iconSize: [17, 17] })}
        />
      )}
      <div className="chart">
        <aside>
          <span>{max} ft</span>
          <span>{min} ft</span>
        </aside>
        <div>
          <svg
            role="slider"
            tabIndex={0}
            aria-valuemin={0}
            aria-valuemax={c.length - 1}
            aria-valuenow={index ?? 0}
            aria-valuetext={reading || "Start"}
            onPointerDown={inspect}
            onPointerMove={inspect}
            onPointerLeave={(e) => {
              if (e.pointerType === "mouse") setIndex(null);
            }}
            onBlur={() => setIndex(null)}
            onKeyDown={(e) => {
              const moves: Record<string, number> = {
                Home: 0,
                End: c.length - 1,
                ArrowRight: (index ?? 0) + 1,
                ArrowLeft: (index ?? 0) - 1,
              };
              if (Object.hasOwn(moves, e.key)) {
                e.preventDefault();
                e.stopPropagation();
                setIndex(Math.max(0, Math.min(c.length - 1, moves[e.key])));
              }
            }}
            aria-label={"Elevation from " + min + " to " + max + " feet"}
            width="100%"
            height="62"
            viewBox="0 0 600 62"
            preserveAspectRatio="none"
          >
            <polygon
              points={"0,62 " + line + " 600,62"}
              fill={color}
              opacity=".14"
            />
            <polyline
              points={line}
              fill="none"
              stroke={color}
              strokeWidth="1.7"
              vectorEffect="non-scaling-stroke"
            />
            {index !== null && (
              <line
                x1={600 * xs[index]}
                x2={600 * xs[index]}
                y1={0}
                y2={62}
                stroke="#132820"
                vectorEffect="non-scaling-stroke"
              />
            )}
          </svg>
          {index !== null && (
            <output
              style={{
                left: Math.max(24, Math.min(76, 100 * xs[index])) + "%",
              }}
            >
              {reading}
            </output>
          )}
          <div className="flex justify-between">
            {[0, 0.25, 0.5, 0.75, 1].map((x) => (
              <span key={x}>{+miles(x * ride.distance_m)} mi</span>
            ))}
          </div>
        </div>
      </div>
    </>
  );
}
export function RideMap(props: Props) {
  return (
    <section
      className={"map " + (props.pick ? "picking" : "")}
      aria-label="Route map"
    >
      <MapContainer
        center={[props.query.current_lat, props.query.current_lon]}
        zoom={11}
        zoomControl={false}
        zoomSnap={0.1}
        wheelPxPerZoomLevel={
          navigator.platform.startsWith("Mac")
            ? 9 / window.devicePixelRatio
            : 15
        }
        wheelDebounceTime={20}
        zoomAnimation={false}
        style={{ height: "100%" }}
      >
        <Layers {...props} />
      </MapContainer>
      {mapTilerKey && (
        <a
          className="maptiler-credit"
          href="https://www.maptiler.com/"
          target="_blank"
          rel="noopener noreferrer"
        >
          <img
            src="https://api.maptiler.com/resources/logo.svg"
            alt="MapTiler"
          />
        </a>
      )}
    </section>
  );
}
