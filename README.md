# RouteLab · Road cycling route discovery

RouteLab suggests up to five distinct road rides near a chosen location.
Only the ride start is radius-limited. The Python engine uses OpenRouteService
and ranks feasible rides by distance, traffic proxy, surface, retracing and
terrain preference. Review access and conditions before riding.

## Quick start

Use Python 3.13, Node.js 24 with npm, and a POSIX shell on macOS or Linux.
Open a terminal in this repository. Install once.

```sh
python3.13 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt
npm ci --prefix frontend
```

For a first look without a key, use `npm run dev --prefix frontend -- --host 127.0.0.1 --strictPort`
and open [the demo](http://127.0.0.1:5173/?demo=1). Stop it with Ctrl+C before
starting both servers.

For live rides, obtain an [ORS key](https://account.heigit.org/) and prepare
the local file. This preserves an existing .env.

```sh
test -f .env || (umask 077 && cp .env.example .env)
nano .env
```

Set ORS_API_KEY after the equals sign. Save with Ctrl+O, Enter and Ctrl+X.
Then run `./start-local.sh` with ports 8000 and 5173 free. Open
[RouteLab](http://127.0.0.1:5173/). Choose Plan on mobile. Press Enter in
the address field to resolve a place. Generate routes starts a search that
uses your account quota. Quick permits
up to 20 routing requests. Keep the terminal open. Stop both with Ctrl+C.
See [the complete walkthrough](#stage-6-local-application) and
[local API docs](http://127.0.0.1:8000/docs).

The Vite client uses React, TypeScript, Tailwind, React Leaflet, Leaflet,
KaTeX, Lucide and local fonts. FastAPI, Uvicorn and Pydantic serve the API.
Requests and python-dotenv handle upstream calls and credentials. See
[publication, privacy and license notes](PUBLICATION.md) and
[mathematical details](OPTIMIZATION.md). The later sections preserve the
incremental CLI exercises. Live commands consume quota.

## Optional Massachusetts town names

The local polygon file is excluded from Git pending redistribution review.
The map, ranking and GPX export work without it. To enable local lookup,
review the [LMEC project](https://github.com/nblmc/massachusetts-municipal-boundaries)
and obtain data-cooked/mass-municipalities.geojson for permitted local use.
With the file in Downloads, run this once before starting RouteLab.

```sh
.venv/bin/python -m backend.prepare_towns "$HOME/Downloads/mass-municipalities.geojson"
```

This creates backend/ma-towns.json.gz and refuses to overwrite an existing
copy. Restart the service after adding the file.

## Stage 8 offline validation

Install Google Chrome for Playwright and use the root virtual environment.
Tests use mocked transport and synthetic or saved rides. Chrome requests to
external hosts are blocked. The stack checks send real form payloads to
FastAPI TestClient and the optimizer with a mock ORS transport. They require
both installs above. Use the default local API URL for tests.

```sh
.venv/bin/python -m pip check
.venv/bin/python -m unittest discover -s backend/tests
npm run lint --prefix frontend
npm run build --prefix frontend
npm test --prefix frontend
```

Lint runs TypeScript strict unused-symbol checks and Prettier verification.
Build runs the TypeScript check, Vite production build and license notices.
The optional `.venv/bin/python -m backend.validation` needs your own matching
candidate and selection files. It never routes or rewrites them.

## Live requests

Get a key through [HeiGIT](https://account.heigit.org/). Edit the local
`.env` file and put your key after `ORS_API_KEY=`. An existing shell variable
takes precedence. Keep the key out of source files and screenshots.

Live commands use quota and transmit locations to ORS. The local GeoJSON includes
coordinates, potentially your home. Git ignores the route exports and .env.

## Stage 2 • Five loops in Hamburg, Germany

Run from the project root.

```sh
.venv/bin/python -m backend.generate \
  --current-lon 9.9937 --current-lat 53.5511 \
  --start-radius-km 10 --distance-km 30 --loop --count 5 --seed 42
```

Use `--no-loop` to allow open or closed rides. Omit `--seed` for a fresh sample. A fixed seed
repeats the proposals given the same network responses. Map updates and routing
service changes can affect results.

### Which distance does the radius constrain?

The current location is where the user is now. The cycling start is where they
begin riding. Only the start must lie within the radius. Travel to it contributes
zero to the cycling target. A ride that starts 8 km away, reaches 17 km away
and returns to its start is valid for a 10 km radius.

1. **Find starts.** Include the current location and sample up to 24 additional
   points in different angular sectors. Using radius × √U for uniform random
   U between 0 and 1 makes sampling approximately uniform by area for local
   disks. Send all probes to [ORS Snap](https://giscience.github.io/openrouteservice/api-reference/endpoints/snapping/)
   with the cycling-road profile. The network search distance is between 1 m
   and 1 km. Drop unmatched, repeated and out-of-radius results. Shuffle the
   starts and cycle through them if necessary. A road match gives no assurance
   of parking or suitability as a meeting place.
2. **Route.** Alternate seeded ORS round trips and programmatic loops. Use
   waypoints alone for open rides and targets above 100 km to avoid the
   [round-trip limit](https://heigit.org/openrouteservice-maps-alternative-routes-roundtrips-and-more-2/).
   For waypoint rides, divide target length by 1.3 as an initial estimate of
   straight-line length allowing for road detours. For a loop, place two points
   one third of that length from the start on bearings 60° apart, then return
   to the start. For open rides use two equal legs with a 30° turn. ORS routes
   these points along roads. The factor is a heuristic. Actual rides can vary
   substantially from target. Stage 2 does no distance filtering or ranking.
3. **Check the actual start.** ORS may move coordinates again during routing.
   Measure the first vertex from the current location using the haversine
   formula on a spherical Earth of mean radius 6,371,008.8 m. Flag distances
   greater than the limit as infeasible. With zero radius, probe only the current location
   and reject any displacement at either step. Required loops must close within 10 m by default. Intermediate vertices and endpoints have no radius test.

### Output and failure handling

Open `candidates.geojson` as a FeatureCollection. Five successes give 11 features,
one current location plus a cycling start marker and LineString per candidate.
Join starts and routes by candidate_id. The selected_start field is the Snap
match and actual_start is the routed first vertex. The marker uses actual_start.
Each route records method, per-attempt seed, target_m, start_distance_m,
distance_m, duration_s, ascent_m, descent_m, warnings and available extras.
Ascent uses ORS totals when available, otherwise the sum of positive elevation
changes if every vertex has elevation. This fallback can amplify noise.
Missing measurements are null. Segment codes are described below.

A successful five-ride run normally uses one Snap and five Directions calls.
Unroutable requests and transport retries share three reserve calls
across the batch. Unresolved service errors stop generation, including
[HTTP 429](https://giscience.github.io/openrouteservice/api-reference/error-codes).
Respect Retry-After when provided. A partial batch replaces the output with
successful candidates and exits with status 1. Zero successes leave the prior candidate file unchanged and produce
an empty recommendation list with a current-location marker. Increase a small radius if no cycling starts were found.

## Stage 3A • Read the feasibility report

The generation command evaluates each ride locally and stores its report under
`properties.feasibility`. The requested count includes rejected candidates.
A successful export can contain zero feasible rides.

The default absolute tolerance is **5 miles (8,046.72 m)** in either direction.
A 30 km request accepts 21.95328 through 38.04672 km inclusive. Only positive
cycling distances qualify. Relative error is a fraction.

Inspect a saved export offline from the project root with this command.

```sh
.venv/bin/python - <<'PY'
import json
from pathlib import Path
from backend.feasibility import evaluate

features = json.loads(Path("candidates.geojson").read_text())["features"]
home = next(f for f in features if f["properties"]["kind"] == "current_location")
for feature in features:
    p = feature["properties"]
    if p["kind"] == "route":
        report = evaluate(feature, home["geometry"]["coordinates"],
                          home["properties"]["start_radius_m"], p["target_m"], p["loop"])
        print(p["candidate_id"], json.dumps(report, indent=2))
PY
```

Check `feasible`, `constraints`, `rejection_reasons` and `warnings` alongside
distance and closure metrics. A null cycling_access means access is unverified.
Feasibility gives no safety guarantee. See [OPTIMIZATION.md](OPTIMIZATION.md).

## Stage 3B • Generate and score candidates

The same command now adds `properties.scoring` to each route in generation
order. This example uses live ORS quota and replaces candidates.geojson.

```sh
.venv/bin/python -m backend.generate \
  --current-lon 9.9937 --current-lat 53.5511 \
  --start-radius-km 10 --distance-km 30 --loop --count 5 --seed 42 \
  --traffic low --difficulty hard
```

Traffic accepts `"very low"`, `low`, `moderate` (default) or `unrestricted`.
Difficulty accepts `easy`, `moderate`, `hard`, `"very hard"` or `"no preference"`
(default). These preferences affect scoring and selection. They leave proposal generation unchanged.

For offline scoring, add `from backend.scoring import score` to the Stage 3A
example and replace its final print statement with the following lines.

```python
        result = score(feature, p["target_m"], "low", "hard", feasible=report["feasible"])
        print(p["candidate_id"], json.dumps(result, indent=2))
```

Lower J is better. Desirability is available only for feasible rides.
Read penalties, weights, coverage, surface_m (meters by ORS ID), terrain
and warnings together. K measures terrain rather than endurance. Traffic
estimates use road types and cannot establish safety. See
[the model and configuration](OPTIMIZATION.md) for details.

## Stage 3C • Generate and select rides near Berlin, Germany

Run this live command from the project root. It requests 12 candidates for
five places using the default 5 mile (8,046.72 m) distance tolerance. A typical
run costs one Snap plus 12 Directions requests, with up to three extra attempts
for unroutable requests. Selection itself makes no API calls.

```sh
.venv/bin/python -m backend.generate \
  --current-lon 13.405 --current-lat 52.52 \
  --start-radius-km 10 --distance-km 30 --loop \
  --traffic low --difficulty moderate --seed 42 \
  --count 12 --final-count 5
```

- `candidates.geojson` keeps the evaluated pool in generation order, including
  rejected routes. Its route features retain feasibility and scoring reports.
- `selected.geojson` contains the current location followed by each actual
  start marker and its recommended route in rank order. The top-level
  `diagnostics` object and terminal output include counts, rejection reasons,
  unavailable scores, conflicting IDs and overlaps, selected IDs and pairwise
  similarities. Check `shortfall` if the pool could not fill all places.
- `--count` controls generation and `--final-count` controls selection.
  A full generation run can legitimately produce zero recommendations.
  A short selection alone does not cause a nonzero exit code.

For offline reuse, call `backend.selection.select(routes)` on evaluated route
features with distinct integer IDs and a common request and scoring policy.
It returns the selected features and diagnostics. Re-evaluate old features
using `evaluate_candidate` when preferences or model settings change.
See [Stage 3C methodology](OPTIMIZATION.md#stage-3c--selection).

## Stage 3D • Optimize near Berlin

Run either command from the project root. Each uses live ORS quota and the
existing five-mile distance tolerance. Start with Quick. The optimizer uses
a request limit instead of the Stage 2 candidate count. Do not pass both
`--count` and `--optimize`.

### Quick (20 requests maximum)

```sh
.venv/bin/python -m backend.generate \
  --current-lon 13.405 --current-lat 52.52 \
  --start-radius-km 10 --distance-km 30 --loop \
  --traffic low --difficulty moderate --seed 42 \
  --final-count 5 --optimize quick
```

### Thorough (100 requests maximum)

```sh
.venv/bin/python -m backend.generate \
  --current-lon 13.405 --current-lat 52.52 \
  --start-radius-km 10 --distance-km 30 --loop \
  --traffic low --difficulty moderate --seed 42 \
  --final-count 5 --optimize thorough
```

Use `--optimize standard` for 60 requests. Bare `--optimize` defaults to
Thorough. A seed reproduces choices given identical ORS responses. Actual
network results can change. A full list alone does not stop optimization. See Stage 3E below.

Each run replaces the same local exports. Copy them elsewhere first if you
need to compare runs. The archive in `candidates.geojson` includes feasible
and rejected rides, proposal coordinates, requested meters, method, seed,
phase, operation and parent ID. `selected.geojson` contains recommendations
and diagnostics. Check termination and request counts before interpreting a
short list. Partial results survive service failures. An interrupted search
or zero generated routes returns status 1. With zero routes the prior archive
remains untouched. The recommendation file then contains only the current
location and diagnostics.

The first 40% of requests explore. The search then interleaves local changes
to promising rides with fresh proposals. Only feasible routes qualify for
selection. See [OPTIMIZATION.md](OPTIMIZATION.md) for the selection policy,
limitations and all search settings. To test without ORS run
`.venv/bin/python -m unittest discover -s backend/tests -v`.

## Stage 3E • Verify the engine

The generation and optimization CLIs share an in-memory request cache and
endpoint limiter. Check the [current plan](https://account.heigit.org/info/plans)
against ApiConfig before running. One process cannot see other use of your key.
A full, feasible, distinct list can stop search early after six stagnant
refinements if mean J ≤ .35 and worst J ≤ .45. See [OPTIMIZATION.md](OPTIMIZATION.md)
for thresholds, measured limitations and calibration. See [ROADMAP.md](ROADMAP.md)
for readiness and open work.

### Offline checks

```sh
.venv/bin/python -m unittest discover -s backend/tests -v
.venv/bin/python -m backend.validation
.venv/bin/python -m backend.simulation
```

Validation reads the latest matching Stage 3D or 3E optimization archive and
selected export in the project root. It checks the recommendations, measures
vertex spacing, drops vertices to stress matching and perturbs proposal chords.
Simulation uses artificial grids. Neither command contacts ORS or changes
exports. Simulation can take tens of seconds.

### Paired experiments

Dry run first. No key or quota required. Defaults are Quick, all three locations,
seeds 42, 73 and 101, radius 10 km, target 30 km ±5 miles, required loop, low
traffic, moderate difficulty and up to five recommendations.

```sh
.venv/bin/python -m backend.benchmark
```

Each live command below is independent. Running all three individual city
commands duplicates the combined run. Logs contain one configuration line and
one JSON record per pair. The files are local and ignored by Git. The CLI
does not replace candidates.geojson or selected.geojson.

```sh
# 120 calls maximum per city
.venv/bin/python -m backend.benchmark --locations berlin --live > benchmark-demo.jsonl
.venv/bin/python -m backend.benchmark --locations munich --live > benchmark-munich.jsonl
.venv/bin/python -m backend.benchmark --locations hamburg --live > benchmark-hamburg.jsonl

# All three together, 360 calls maximum
.venv/bin/python -m backend.benchmark --live > benchmark-all.jsonl

# Alternate open-allowed scenario, 120 calls maximum
.venv/bin/python -m backend.benchmark --locations munich --no-loop --traffic "very low" --difficulty hard --live > benchmark-open.jsonl

# Test early stopping, 120 calls maximum
.venv/bin/python -m backend.benchmark --locations berlin --early --live > benchmark-early.jsonl
```

### Open benchmark routes in geojson.io

Open one .geojson file at a time. A live run writes the full final selection
for each method, with the current location and ranked start markers. Blue
indicates randomized generation and pink indicates optimization. For example:

- `benchmark-maps/munich/seed-42-random.geojson`
- `benchmark-maps/munich/seed-42-optimized.geojson`

Use the same seed for both maps. Paths print to stderr. Redirect stdout to
a .jsonl file for numerical results. JSON Lines contains multiple records
without geometry and cannot be imported as GeoJSON. A rerun replaces maps
for the same city, seed and method. Copy maps before changing preferences.
Earlier numerical logs alone cannot recover route coordinates.

Add `--mode standard` or `--mode thorough` to either a preview or a live
command. Budget = locations × seeds × 2 methods × mode cap. Standard costs
up to 360 per city or 1,080 combined. Thorough costs up to 600 per city or
1,800 combined. Check remaining daily allowance first. Retries count toward
these bounds. If an arm stops on an API failure, the CLI writes the partial
record, exits 1 and does not start more runs. Inspect the last line before
resuming. A new invocation creates a new local rate window.

Compare matched results at the common request count. Lower mean J wins only
for equally sized nonempty lists. Inspect best, worst, count, feasible_rate,
pairwise, diagnostics, seconds and wait_seconds too. A tie or incomparable
result is preserved. `--early` enables quality stopping for the optimizer.
Both arms otherwise use their full budget when possible.

## Stage 1 • Single-start compatibility command

Here `--lon` and `--lat` directly specify the requested cycling start.
This example sends a public starting point in Heidelberg to ORS and uses API quota.

```sh
.venv/bin/python backend/loop.py --lon 8.681495 --lat 49.41461 --km 20 --seed 1
```

Check the printed distance and estimated duration. Each successful run replaces
`route.geojson`. Inspect the first and last coordinates for loop closure.
A failed run leaves any previous result in place.

### ORS request and segment data

1. Requests sends the key in the Authorization header to the
   [Directions GeoJSON endpoint](https://playground.heigit.org/). GeoJSON
   gives us readable coordinates without decoding a compressed polyline.
2. The cycling-road profile receives one start and a round_trip object.
   Multiply kilometers by 1,000 for the target length in meters. Three generated
   points guide the loop. Change the seed to try another direction. The
   [routing options](https://giscience.github.io/openrouteservice/api-reference/endpoints/directions/routing-options)
   do not guarantee exact length or a unique result.
3. The script saves the first feature. Each vertex contains longitude, latitude
   and, when supplied, elevation in meters. Missing ascent or descent is null.
   Displayed minutes equal duration in seconds divided by 60.
4. In properties.extras, each values entry gives a start vertex index, end
   vertex index and category code. Use the [ORS extra information tables](https://giscience.github.io/openrouteservice/api-reference/endpoints/directions/extra-info/)
   to interpret surface, way type and steepness. These describe route segments,
   without measuring live traffic.

## Stage 3F • Controlled comparison and resume

From the project root, preview all remaining work without an API key or ORS
traffic. The same command rebuilds the aggregate report from local results.

```sh
.venv/bin/python -m backend.stage3f
```

A is current stochastic search, B is exploration-heavy and C is random.
All use Standard (60 actual requests including Snap, Directions and retries),
seeds 42 and 123, 10 km start radius, 30 km ±5 miles, required loop, low
traffic, moderate terrain and five requested rides. Quality stopping is off.
Check the [account plan](https://account.heigit.org/info/plans) first. Local
ceilings are 40 Directions and 100 Snap requests/minute, 2,000/day each.
Other processes and previous launches are outside the local limiter. Leave
a minute after a recent run and check daily headroom before resuming.

Live examples below share the same results directory. Use only one process
at a time. Commands skip completed runs. Omitting --live previews the cost.

```sh
# One strategy, at most 60 requests
.venv/bin/python -m backend.stage3f --location berlin --seed 42 --strategy A --live

# Individual three-way comparisons, at most 180 requests each
.venv/bin/python -m backend.stage3f --location berlin --seed 42 --live
.venv/bin/python -m backend.stage3f --location berlin --seed 123 --live
.venv/bin/python -m backend.stage3f --location munich --seed 42 --live
.venv/bin/python -m backend.stage3f --location munich --seed 123 --live
.venv/bin/python -m backend.stage3f --location hamburg --seed 42 --live
.venv/bin/python -m backend.stage3f --location hamburg --seed 123 --live

# One city, both seeds, up to 360
.venv/bin/python -m backend.stage3f --location munich --live

# Full suite or resume, up to 1,080 from scratch
.venv/bin/python -m backend.stage3f --live
```

Inspect `stage3f-results/summary.json` for matched comparisons, exceptions,
operation calibration and per-city changes from A. Negative mean deltas favor
the alternative. Per-run results include improvements by call, full diagnostics,
timing, and parent-child measurements. For example, Berlin seed 42 writes:

- `stage3f-results/berlin/42/A/result.json`
- `stage3f-results/berlin/42/A/seed-42-A.geojson`
- `stage3f-results/berlin/42/B/seed-42-B.geojson`
- `stage3f-results/berlin/42/C/seed-42-C.geojson`

Open the .geojson files in geojson.io. Check complete in result.json before
using the maps. A service interruption can leave partial outputs. Rerun the
same command to resume. Keep the private steps directory intact. Archive
the entire stage3f-results directory before changing the experimental design.
The previous two-way benchmark and application defaults are unchanged.

Use a fresh directory for the current example centers. Keep older private archives separate.

### Resuming after a Directions HTTP 500

Use `.venv/bin/python -m backend.stage3f` for a read-only preview. Keep
the original design, result files and steps intact. Resume with the same
filters and `--live` after checking quota and allowing the rate window to
clear. Completed strategies are skipped. A failed Directions step recorded
as "Unavailable request" in an older journal stays charged and is skipped
on replay. Another strategy may propose the same route independently.

A persistent HTTP 500 on a Directions proposal now skips that proposal after
bounded retries. Three consecutive exhausted Directions 500s pause the run.
If this happens, wait for service recovery before resuming. Initial Snap
failures still stop the search. Never run two writers on the same journal.

## Stage 4 local FastAPI service

From the repository root, install the pinned dependencies once and start the server.

```sh
.venv/bin/python -m pip install -r backend/requirements.txt
.venv/bin/python -m uvicorn backend.server:app --host 127.0.0.1 --port 8000 --workers 1
```

Keep this terminal open. Use Ctrl+C to stop. Use one process without reload.
The queue, results and rate windows live in memory and disappear on restart.
Other CLI processes and servers do not share the same quota ledger. Avoid
concurrent CLI runs. There is no authentication. Keep the service on loopback.
CORS allows the local development client on localhost or 127.0.0.1 port 5173.

### Interactive testing

1. Open [Swagger UI](http://127.0.0.1:8000/docs). Expand GET /health, click
   **Try it out**, then **Execute**. Expect HTTP 200. Health and
   [OpenAPI](http://127.0.0.1:8000/openapi.json) use no ORS calls.
2. To test validation offline, submit the example below with distance_m set
   to 0. Expect HTTP 422. Never paste a key in Swagger. Live endpoints use
   ORS_API_KEY from the server environment or the root .env.
3. Optional live lookup: POST /geocode with `{"query":"Berlin, Germany"}`.
   Choose a result and supply its longitude and latitude as the current
   location. This sends the query to Photon and consumes one separate call.
   Geocoding uses local ceilings of 30/minute and 1,000/day. The response
   includes a cumulative count for this process.
4. To perform a **live** search, expand POST /searches, choose **Try it out**,
   paste the JSON below and click **Execute**. Expect 202 and a job id.
   Search modes quick, standard and thorough cap calls at 20, 60 and 100.
5. Paste the id into GET /searches/{job_id} and execute again to refresh.
   Read phase, requests_used and request_budget. The budget is a ceiling,
   not a completion percentage. DELETE /searches/{job_id} requests cancellation.
   Queued searches cancel immediately. A dispatched call may finish before
   cancellation takes effect. Partial recommendations can still be available.
6. GET /searches/{job_id}/results returns 409 until terminal. Completed,
   partial, cancelled and failed searches return 200 with status and any
   retained results. Unknown or expired IDs return 404. Up to 32 jobs are
   retained. The oldest finished job is evicted when capacity is required.
   A fully occupied active queue returns 429.

```json
{
  "current_lon": 13.405,
  "current_lat": 52.52,
  "start_radius_m": 10000,
  "distance_m": 30000,
  "loop": true,
  "traffic": "low",
  "difficulty": "moderate",
  "mode": "quick",
  "seed": 42
}
```

Only the coordinates are required. Defaults match the example except difficulty
defaults to "no preference" and seed is unset. Radius may be zero through half
Earth's circumference. The HTTP service accepts a positive cycling target up
to 6,000 km, based on [hosted cycling restrictions](https://giscience.github.io/openrouteservice/hosted-api-restrictions).
A valid request can yield fewer than five routes, including zero. The radius
limits the actual ride start only. False for loop allows both shapes.

Routes are in rank order. Each geometry is a GeoJSON LineString with longitude,
latitude and optional elevation. actual_start is the routed longitude/latitude.
Reported lengths and elevation use meters and duration uses seconds. Read
scoring.penalties.T as a traffic proxy, scoring.terrain.K as terrain difficulty,
and scoring.J and desirability together with coverage and warnings. Missing
terrain or ascent may be null. These are not safety assurances.

### Experimental refinement profile

Preview only, no automatic API requests:

```sh
.venv/bin/python -m backend.stage3f --location berlin --seed 42 --strategy A --refinement experimental
```

An explicit --live would spend up to 60 calls for this arm. Experimental
maps, journals and results use stage3f-experimental/ so the original study
remains untouched. The default profile is current. C has no refinement.

## Stage 5 RouteLab frontend

Use Node.js 24 with npm. From the project root, install and launch locally.

```sh
cd frontend
npm ci
npm run dev -- --host 127.0.0.1 --strictPort
```

Open [Demo](http://127.0.0.1:5173/?demo=1) or [Methodology](http://127.0.0.1:5173/?demo=1#methodology). The plain root URL now uses live routing.
Stop Vite with Control-C. No Python server, .env or ORS account is required.
The browser requests attributed OpenStreetMap tiles for the visible area, so
the tile provider can infer the map area. GPS requires browser permission.
Base tiles need connectivity. The demo makes no ORS, Photon or FastAPI calls.

- Explore opens five synthetic loops displayed over Berlin. These are illustrations, not navigable routes.
  Map picks pulse briefly before returning to Plan. Select a route by line, start marker or card. The blue dot marks your location.
  The eye toggles a route. The circle toggle only changes visibility.
  On narrow screens use Plan, Map and Rides.
- Reset shows the initial empty state. Use the sample place list (try Brandenburg Gate), pick a map point or use GPS. Only ride starts are radius-limited.
  The numeric fields and sliders use miles with one decimal for display.
  The demo controls span 0–50 mi for starts and 0.1–150 mi for rides.
  The recorded defaults retain their exact 10,000 and 30,000 meter values.
- Select a Demo scenario and Generate routes. Try Success, Partial, No routes,
  Rate limit and Server error. Cancel while running to test interruption.
  Reset the inputs and choose Success for the original five. Reaching the
  simulated request cap with rides is successful.
- The demo filters saved starts and ride lengths. All examples are loops,
  which are allowed with either loop setting. Mode changes the simulated
  budget. Traffic and terrain preferences are captured but the demo keeps
  the original rank, objective and scores. The Hamburg preset is outside the synthetic sample area.
  Traffic is a road-type proxy, terrain estimates climbing intensity and
  match measures preference fit. Verify access and conditions before riding.

### Offline browser checks and production build

With Google Chrome and the root Python environment installed, run from the project root in a second terminal.

```sh
cd frontend
npm run build
npm test
```

Playwright starts or reuses the loopback Vite server. Tests block external
HTTPS resources and simulate location. For a visual tile check use Explore.
Use src/api.ts for branding, display conversions and the client contract.
Stage 6 uses src/http.ts by default. Only ?demo=1 selects src/mock.ts. Keep secrets out of Vite.

Refresh the public configuration and validate the fixture from the repository
root after changes to Python models, settings or benchmark summaries.

```sh
.venv/bin/python -m frontend.sync
```

This checks frontend/src/demo.json against backend.models.Results and
writes frontend/src/parameters.json from engine constants, retaining only the already published anonymous comparison rows. Review Method.tsx explanations against
OPTIMIZATION.md when updating the snapshot. Keep private rides and raw
benchmark archives out of the frontend.

## Stage 6 local application

Use Python 3.13 and Node 24. For a fresh installation run from the repository root.

```sh
python3.13 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt
npm ci --prefix frontend
(umask 077; cp -n .env.example .env)
```

Set ORS_API_KEY in the root .env only. Keep an existing key in place.
With ports 8000 and 5173 free, launch both services from the root.

```sh
./start-local.sh
```

Use Ctrl+C to stop both. If both services are already running, use them
directly. [Health](http://127.0.0.1:8000/health) requires no ORS calls.
The browser defaults to http://127.0.0.1:8000. For a different local API
port, start Uvicorn separately as in Stage 4 with the new port, then run
`cd frontend && VITE_API_URL=http://127.0.0.1:8001 npm run dev -- --host 127.0.0.1 --strictPort`.
Vite variables are public. Never put a key in them.

### One manual Quick check

1. Open [RouteLab](http://127.0.0.1:5173/) and refresh. On mobile choose Plan.
   The initial map uses a Berlin example point. Leave them unchanged
   to avoid a geocoding request. GPS and map picks also avoid geocoding.
   Looking up an address sends it to Photon via POST /geocode. When there
   are multiple matches choose one before generating.
2. Set the radius to 6 miles, target to 19 miles, loop on, low traffic,
   moderate terrain and Quick. Click Generate routes once. This sends route
   coordinates to ORS and can spend up to 20 routing requests.
3. Watch queued and active phases. The bar measures requests used against
   the cap. It can stop early. A completed search at 20/20 is normal.
   Compare a numbered start with its card, select a different ride and
   inspect elevation and score details. Only starts must lie within the
   circle. A valid 19 mi request permits 14–24 mi rides and may return
   fewer than five, including none. Scores and exact routes vary.
4. For offline scenarios use [Demo](http://127.0.0.1:5173/?demo=1).
   The live client posts once, polls GET /searches/{id} about once per
   second and reads /results after a terminal status. Cancel sends DELETE
   even if the submission ID arrives late. An in-flight ORS call can finish.
   Keep the page open until cancellation is confirmed. A browser reload
   or lost POST response can leave a running server job. Check before
   resubmitting. Each browser HTTP call times out after 15 seconds.

Run offline checks from the root with Chrome installed.

```sh
.venv/bin/python -m unittest discover -s backend/tests
npm run build --prefix frontend
npm test --prefix frontend
```

## Stage 7 ride details and export

Expand **Ride details** on a recommendation. New live searches request ORS
instructions in the original Directions calls. They add payload size but no
extra routing calls. Turn distances are summed in order to show the mileage
at each instruction. Roads are listed by total distance on each reported
name. Older responses and the saved demo have no cue sheets.

- Start and finish use actual routed coordinates. **Find nearby address** sends
  one point to the local POST /reverse endpoint and then [HeiGIT Photon](https://github.com/komoot/photon/blob/master/docs/api-v1.md).
  Each click consumes a separate geocoding call under the shared local limiter.
  The nearest label may identify a nearby property. It cannot establish
  parking availability or permission. The demo never performs this lookup.
- Towns follow the order of route vertices, including reentry. Coverage is
  Massachusetts only. Short crossings between vertices, border roads and
  gaps in mapped boundaries can produce omissions or extra transitions.
  backend/ma-towns.json.gz derives from Garrett Dash Nelson's [Leventhal Map
  & Education Center Massachusetts municipalities](https://github.com/nblmc/massachusetts-municipal-boundaries).
  The compressed file stores each census_name and flattened polygon rings
  from data-cooked/mass-municipalities.geojson at six decimal places.
- Elevation extrema use the complete track. The longest climb counts consecutive
  positive 100 m intervals. The steepest uphill is the largest grade among
  those fixed intervals. Both estimates ignore any final incomplete interval
  and are sensitive to elevation noise. They do not affect scoring.
- **Navigate to start** opens the actual destination in Google Maps.
  **Open in Google Maps** shares the endpoints and up to three intermediate
  points near the ride's distance quartiles with Google. [Maps URLs](https://developers.google.com/maps/documentation/urls/get-started)
  need no Google API key. Google chooses its own roads and may skip stops.
  **Download GPX** writes the original track locally with optional elevations
  in meters, without sending it to another service.

Restart the backend after updating. Existing in-memory jobs do not gain
instructions retroactively. The GPX and Google links also work in demo mode.

## Stage 7 interactive profiles, saved rides and comparison

- Select a ride and hover, tap or drag across its elevation profile. Focus
  the plot and use Left, Right, Home or End for keyboard inspection. The
  cursor follows the nearest recorded vertex. Horizontal distance uses
  cumulative geographical segment lengths scaled to ORS ride mileage.
  Gain and loss come from the response and peak elevation from the track.
  Missing totals show a dash. Incomplete elevation tracks have no plot.
- Expand Compare rides under Rides. Scroll horizontally for more columns.
  Choose a numbered column to highlight the same route on the map. Traffic
  and terrain are heuristic estimates. A dash indicates unavailable data.
- Save stores a snapshot of the full route, directions, scores, warnings and
  generation settings in this browser. Use Saved rides to open or delete one.
  Back to search restores current results. Opening a ride or downloading GPX
  makes no routing or reverse lookup requests. Basemap tiles may still load.
- Previous distance, start radius, loop, traffic, terrain and mode are restored
  automatically. Reset restores defaults. The separate reference coordinates,
  typed address and GPS reading are excluded. Saved tracks include precise
  starts, endpoints and intermediate vertices and may reveal private locations.
  The start distance shown is from the original search. Its reference pin and
  radius are omitted on replay. A previously looked-up address is transient.
- Storage is local to the browser profile and origin. Use the same hostname
  and port. Demo and live collections are separate. Browser capacity limits
  apply and clearing site data removes favorites and preferences. Export GPX
  before clearing data if you need a copy of a track.
