import { lazy, useMemo, Suspense, useEffect, useState, useRef } from "react";
import { createRoot } from "react-dom/client";
import {
  Bike,
  BookOpen,
  Map as MapIcon,
  SlidersHorizontal,
  Route,
  LocateFixed,
  MapPin,
  Search,
  RefreshCw,
  MousePointer2,
  FlaskConical,
  ArrowRight,
  ChevronDown,
  Info,
} from "lucide-react";
import "@fontsource-variable/inter";
import "@fontsource-variable/manrope";
import "leaflet/dist/leaflet.css";
import "./style.css";
import {
  brand,
  miles,
  type Place,
  type Query,
  type Results,
  type Status,
  type Point,
} from "./api";
import { initial, example, mockClient, places, scenarios } from "./mock";
import { liveClient } from "./http";
const demo = new URLSearchParams(location.search).get("demo") === "1";
import { RideMap } from "./Map";
import { Card } from "./Card";
import { Compare } from "./Compare";
import { useLibrary, type Favorite } from "./library";
import { Preferences } from "./Preferences";
const Method = lazy(() => import("./Method"));
const tabs = ["Plan", "Map", "Rides"];
function App() {
  const [method, setMethod] = useState(location.hash === "#methodology");
  const [tab, setTab] = useState("Map");
  const {
    query: q,
    setQuery: setQ,
    favorites,
    save,
    remove,
    warning,
  } = useLibrary(initial, demo);
  const [opened, setOpened] = useState<Favorite | null>(null);
  const [library, setLibrary] = useState(false);
  function view(item: Favorite | null) {
    invalidateLocation();
    setNotice("");
    setOpened(item);
    setLibrary(false);
    setSelected(0);
    setHidden([]);
    setPick(false);
    setTab(item ? "Map" : "Rides");
    document.querySelector(".results")?.scrollTo(0, 0);
  }
  const [label, setLabel] = useState(places[0].label);
  const [text, setText] = useState(label),
    [notice, setNotice] = useState("");
  const [result, setResult] = useState<Results | null>(demo ? example : null),
    [selected, setSelected] = useState(0);
  const [hidden, setHidden] = useState<number[]>([]),
    [pick, setPick] = useState(false);
  const [scenario, setScenario] = useState("Success"),
    [error, setError] = useState("");
  const [running, setRunning] = useState<Status | null>(null);
  const request = useRef<AbortController | null>(null);
  const client = demo ? mockClient(scenario) : liveClient;
  const [busy, setBusy] = useState(false),
    [cancelling, setCancelling] = useState(false);
  const [matches, setMatches] = useState<Place[]>([]);
  const locationVersion = useRef(0);
  const [locating, setLocating] = useState(false);
  function cancel() {
    setCancelling(true);
    request.current?.abort();
  }
  function invalidateLocation() {
    locationVersion.current++;
    setMatches([]);
    setLocating(false);
  }
  useEffect(() => {
    document.title = brand;
    const onHash = () => {
      invalidateLocation();
      setNotice("");
      setPick(false);
      setMethod(location.hash === "#methodology");
      window.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);
  function clear() {
    document.querySelector(".results")?.scrollTo(0, 0);
    invalidateLocation();
    setNotice("");
    setRunning(null);
    setOpened(null);
    setLibrary(false);
    setResult(null);
    setError("");
    setHidden([]);
    setSelected(0);
    setPick(false);
  }
  function change(patch: Partial<Query>) {
    clear();
    setQ((old) => ({ ...old, ...patch }));
  }
  function locate(
    [lon, lat]: Point,
    name = lat.toFixed(5) + ", " + lon.toFixed(5),
  ) {
    change({ current_lon: lon, current_lat: lat });
    setLabel(name);
    setText(name);
    setNotice("");
    setTab("Plan");
  }
  async function lookup() {
    if (locating || !text.trim()) {
      setNotice("Enter a place or address.");
      return;
    }
    const version = ++locationVersion.current;
    setLocating(true);
    setNotice("Looking up location…");
    try {
      const found = (await client.lookup(text.trim())).places;
      if (version !== locationVersion.current) return;
      if (!demo && found.length > 1) {
        setMatches(found);
        setNotice("Choose a location.");
        return;
      }
      const [place] = found;
      if (place) {
        locate([place.longitude, place.latitude], place.label);
        return place;
      }
      setNotice("No match. Try another address or pick on the map.");
    } catch (e) {
      if (version === locationVersion.current) setNotice((e as Error).message);
    } finally {
      if (version === locationVersion.current) setLocating(false);
    }
    return undefined;
  }
  function gps() {
    if (!navigator.geolocation) {
      setNotice("Location unavailable. Pick on map instead.");
      return;
    }
    const version = ++locationVersion.current;
    setLocating(true);
    setNotice("Locating…");
    navigator.geolocation.getCurrentPosition(
      (p) =>
        version === locationVersion.current &&
        locate([p.coords.longitude, p.coords.latitude]),
      () => {
        if (version === locationVersion.current) {
          setLocating(false);
          setNotice("Location unavailable. Pick on map instead.");
        }
      },
      { timeout: 10000 },
    );
  }
  async function generate() {
    if (
      request.current ||
      locating ||
      pick ||
      matches.length ||
      q.distance_m <= 0 ||
      q.start_radius_m < 0
    )
      return;
    let query = q;
    if (label !== text) {
      const place = await lookup();
      if (!place) return;
      query = {
        ...q,
        current_lon: place.longitude,
        current_lat: place.latitude,
      };
    }
    clear();
    setBusy(true);
    setTab("Rides");
    const ctrl = new AbortController();
    request.current = ctrl;
    try {
      const data = await client.search(query, setRunning, ctrl.signal);
      if (request.current !== ctrl) return;
      setResult(data);
      if (data.search.status === "failed")
        setError(data.search.message || "Search failed.");
      if (data.search.status === "cancelled") setError("Search cancelled.");
    } catch (e) {
      if (request.current === ctrl)
        setError(
          demo && ctrl.signal.aborted
            ? "Search cancelled."
            : (e as Error).message,
        );
    } finally {
      if (request.current === ctrl) {
        request.current = null;
        setRunning(null);
        setBusy(false);
        setCancelling(false);
      }
    }
  }
  function choose(i: number) {
    setSelected(i);
    setHidden((h) => (h.includes(i) ? h.filter((x) => x !== i) : h));
  }
  // Stable arrays prevent status updates from refitting a manually zoomed map.
  const routes = useMemo(
    () => (opened ? [opened.ride] : (result?.routes ?? [])),
    [opened, result],
  );
  const bookmarked = useMemo(
    () =>
      routes.map((r) =>
        favorites.some(
          ({ ride }) =>
            ride === r ||
            (ride.distance_m === r.distance_m &&
              ride.scoring.J === r.scoring.J &&
              JSON.stringify(ride.geometry.coordinates) ===
                JSON.stringify(r.geometry.coordinates)),
        ),
      ),
    [routes, favorites],
  );
  const progress = running ? running.requests_used / running.request_budget : 0;
  function toggle(i: number) {
    const h = hidden.includes(i)
      ? hidden.filter((x) => x !== i)
      : [...hidden, i];
    setHidden(h);
    if (h.includes(selected) || selected === -1)
      setSelected(routes.findIndex((_, j) => !h.includes(j)));
  }
  return (
    <>
      <header>
        <a className="logo" href="#explore">
          <span>
            <Bike size={25} />
          </span>
          {brand}
        </a>
        <nav>
          <a href="#explore" aria-current={!method ? "page" : undefined}>
            <MapIcon />
            Explore
          </a>
          <a href="#methodology" aria-current={method ? "page" : undefined}>
            <BookOpen />
            Methodology
          </a>
        </nav>
        {demo && (
          <label className="demo">
            <FlaskConical />
            Demo <span>· {scenario}</span>
            <ChevronDown />
            <select
              aria-label="Demo response"
              disabled={busy}
              value={scenario}
              onChange={(e) => {
                clear();
                setScenario(e.target.value);
                setTab("Plan");
              }}
            >
              {scenarios.map((s) => (
                <option key={s}>{s}</option>
              ))}
            </select>
          </label>
        )}
        <div className="utility-links">
          <a
            href="https://ashishsharma.net"
            target="_blank"
            rel="noopener noreferrer"
          >
            ashishsharma.net
          </a>
          <a
            href="https://github.com/ashsharma1256/RouteLab"
            target="_blank"
            rel="noopener noreferrer"
          >
            GitHub
          </a>
          <a href="/privacy">
            Privacy &amp; Usage
          </a>
        </div>
      </header>
      {method ? (
        <Suspense fallback={<p>Loading methodology…</p>}>
          <Method />
        </Suspense>
      ) : (
        <main className="workspace" data-tab={tab}>
          <section className="plan panel">
            <div className="title">
              <h1>Plan a ride</h1>
              <button
                className="reset"
                disabled={busy}
                aria-label="Reset search"
                onClick={() => {
                  clear();
                  setQ(initial);
                  setText(places[0].label);
                  setLabel(places[0].label);
                  setNotice("");
                }}
              >
                <RefreshCw />
                Reset
              </button>
            </div>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                generate();
              }}
            >
              <fieldset disabled={busy}>
                <label htmlFor="location">Current location</label>
                <div className="address">
                  <MapPin />
                  <input
                    onKeyDown={(event) => {
                      if (
                        event.key === "Enter" &&
                        !event.nativeEvent.isComposing
                      ) {
                        event.preventDefault();
                        if (!locating && label !== text) void lookup();
                      }
                    }}
                    id="location"
                    autoComplete="off"
                    value={text}
                    required
                    maxLength={300}
                    list={demo ? "places" : undefined}
                    onChange={(e) => {
                      clear();
                      setText(e.target.value);
                      setNotice("");
                      const p = places.find((p) => p.label === e.target.value);
                      if (demo && p) locate([p.longitude, p.latitude], p.label);
                    }}
                  />
                  <button
                    aria-label="Look up location"
                    type="button"
                    disabled={locating}
                    onClick={lookup}
                  >
                    <Search />
                  </button>
                </div>
                <datalist id="places">
                  {places.map((p) => (
                    <option key={p.label}>{p.label}</option>
                  ))}
                </datalist>
                <div className="actions">
                  <button type="button" disabled={locating} onClick={gps}>
                    <LocateFixed />
                    Use GPS
                  </button>
                  <button
                    type="button"
                    aria-pressed={pick}
                    onClick={() => {
                      invalidateLocation();
                      setNotice("");
                      if (opened) view(null);
                      setPick(!pick);
                      setTab("Map");
                    }}
                  >
                    <MousePointer2 />
                    {pick ? "Cancel pick" : "Pick on map"}
                  </button>
                </div>
                {notice && <p role="status">{notice}</p>}
                {matches.map((p, i) => (
                  <button
                    type="button"
                    className="py-2 text-left"
                    key={i}
                    onClick={() => locate([p.longitude, p.latitude], p.label)}
                  >
                    {p.label}
                  </button>
                ))}
                <hr />
                <Preferences q={q} change={change} />
              </fieldset>
              {busy ? (
                <button
                  type="button"
                  className="primary"
                  disabled={cancelling}
                  onClick={cancel}
                >
                  {cancelling ? "Cancelling…" : "Cancel search"}
                </button>
              ) : (
                <button
                  disabled={locating || pick || matches.length > 0}
                  className="primary"
                >
                  <Route />
                  Generate routes
                  <ArrowRight className="ml-auto" />
                </button>
              )}
            </form>
          </section>
          <RideMap
            key={opened?.date ?? "search"}
            saved={!!opened}
            query={q}
            routes={routes}
            hidden={hidden}
            selected={selected}
            choose={(i) => {
              choose(i);
              document
                .querySelectorAll("article.ride")
                [i]?.scrollIntoView({ block: "nearest" });
            }}
            pick={pick ? (p) => locate(p) : undefined}
          />
          <section className="results panel" aria-label="Recommendations">
            <div className="title">
              <h2>{opened ? "Saved ride" : "Recommended rides"}</h2>
              {result && !opened && (
                <span className="count">{routes.length}</span>
              )}
            </div>
            {!busy && (
              <div className="library">
                <button
                  aria-expanded={library}
                  onClick={() => setLibrary(!library)}
                >
                  Saved rides ({favorites.length}) <ChevronDown />
                </button>
                {opened && (
                  <button onClick={() => view(null)}>Back to search</button>
                )}
              </div>
            )}
            {warning && <p role="alert">{warning}</p>}
            {library && (
              <div className="favorites">
                <p>
                  This browser stores the exact ride track, which may reveal
                  your location. Your separate search coordinates are omitted.
                </p>
                {favorites.map((f) => (
                  <div key={f.date}>
                    <button onClick={() => view(f)}>
                      {miles(f.ride.distance_m)} mi ·{" "}
                      {f.ride.towns?.[0] || "Ride"} ·{" "}
                      {new Date(f.date).toLocaleDateString()}
                    </button>
                    <button
                      onClick={() => {
                        if (
                          window.confirm(
                            "Delete this saved ride from this browser?",
                          ) &&
                          remove(f) &&
                          opened === f
                        )
                          view(null);
                      }}
                    >
                      Delete
                    </button>
                  </div>
                ))}
              </div>
            )}
            {routes.length > 1 && (
              <Compare
                routes={routes}
                choose={(i) => {
                  choose(i);
                  setTab("Map");
                }}
              />
            )}
            <div aria-live="polite">
              {opened ? (
                <p>
                  Original search · {miles(opened.preferences.distance_m)} mi
                  target · {miles(opened.preferences.start_radius_m)} mi radius
                  · {opened.preferences.loop ? "loop" : "loop optional"} ·
                  traffic {opened.preferences.traffic} · terrain{" "}
                  {opened.preferences.difficulty} · {opened.preferences.mode}.
                  Start distance is from the original search.
                </p>
              ) : busy ? (
                <div className="empty">
                  <RefreshCw className="animate-spin" />
                  <h3>
                    {cancelling
                      ? "Cancelling…"
                      : running
                        ? "Finding rides"
                        : "Submitting search…"}
                  </h3>
                  {running && (
                    <>
                      <p>
                        {
                          {
                            initial: "Exploring starts",
                            refine: "Refining routes",
                            fresh: "Trying new routes",
                            queued: "Queued",
                            done: "Done",
                          }[running.phase]
                        }
                      </p>
                      <progress
                        aria-label="Routing request budget used"
                        value={progress}
                        max="1"
                      />
                      <p>
                        {running.requests_used} / {running.request_budget}{" "}
                        requests
                      </p>
                    </>
                  )}
                  <button disabled={cancelling} onClick={cancel}>
                    {cancelling ? "Cancelling…" : "Cancel search"}
                  </button>
                </div>
              ) : routes.length ? (
                <>
                  <p>
                    {demo ? "Synthetic demo · Not for navigation" : "Routing"} ·{" "}
                    {result?.search.requests_used}/
                    {result?.search.request_budget} requests
                  </p>
                  <p className="caution">
                    {demo ? "Simulated scores · " : ""} Traffic and terrain are
                    estimates. Check road access before riding.
                  </p>
                  {error && <p>{error}</p>}
                  {result?.search.status === "partial" && (
                    <p>
                      Search interrupted. Showing available rides.{" "}
                      {result.search.message}
                    </p>
                  )}
                </>
              ) : (
                <div className="empty">
                  <Bike />
                  <h3>
                    {error || (result ? "No matching rides" : "Ready to ride?")}
                  </h3>
                  <p>
                    {!demo
                      ? error
                        ? ""
                        : result
                          ? "Try another start radius or ride distance."
                          : "Choose a location and generate routes."
                      : result
                        ? "None of the five synthetic rides matched. This demo cannot generate new local routes."
                        : "This demo filters five synthetic rides. It cannot generate new local routes."}
                  </p>
                  <button
                    onClick={() => {
                      setTab("Plan");
                      document.getElementById("location")?.focus();
                    }}
                  >
                    Plan a ride
                  </button>
                </div>
              )}
            </div>
            {routes.map((r, i) => (
              <Card
                key={opened?.date ?? r.candidate_id}
                saved={!!opened || bookmarked[i]}
                save={() => save(r, result?.warnings ?? [])}
                demo={demo}
                r={r}
                i={i}
                active={i === selected}
                hidden={hidden.includes(i)}
                toggle={() => toggle(i)}
                select={() => {
                  choose(i);
                  setTab("Map");
                }}
              />
            ))}
            {(opened?.warnings ?? result?.warnings)?.map((w) => (
              <p key={w}>{w}</p>
            ))}
            <p className="note">
              <Info />
              {demo
                ? "Demo filters by distance and start radius. Preferences don’t rescore these rides. "
                : ""}
              Match is not a safety rating.
            </p>
          </section>
          <div className="tabs">
            {tabs.map((name, i) => {
              const Icon = [SlidersHorizontal, MapIcon, Route][i];
              return (
                <button
                  key={name}
                  onClick={() => {
                    setPick(false);
                    setTab(name);
                  }}
                  aria-pressed={tab === name}
                >
                  <Icon />
                  {name}
                </button>
              );
            })}
          </div>
        </main>
      )}
    </>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
