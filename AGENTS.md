# Road cycling route generator

Build a local learning project in small, independently testable stages. Eventually
accept the user's current location, maximum starting-point radius, target cycling
distance, loop requirement and traffic preference. Eventually rank distinct routes
and display them on a map.

## Architecture

- The current location is a reference point. Only the actual ride start must be
  within the inclusive straight-line radius. Check both Snap and the first
  Directions vertex. Zero requires an exact match. The approach journey is
  excluded from ride distance. Never clip waypoints, endpoints or geometry to
  this radius. Required loops close within 10 m of the actual start by default.
  Optional loops permit either shape.
- backend/loop.py preserves the Stage 1 single-start CLI. backend/ors.py owns
  credentials, transport and response parsing. backend/geography.py handles
  spherical math. backend/candidates.py chooses starts and shapes and builds
  unranked GeoJSON. backend/generate.py is the generation CLI.
- Stage 3A uses backend/feasibility.py independently of generation. Keep
  all evaluated candidates and report all hard failures. Default distance
  tolerance is 5 miles (8,046.72 m) inclusive. Warn on unknown access.
  Use backend/units.py for conversions and backend/optimization_config.py
  for Stage 3 parameters. Update OPTIMIZATION.md with each stage.
- Stage 3B keeps backend/scoring.py independent of feasibility. Score usable
  rejected candidates too. Only feasible rides get desirability. Preserve
  unbounded E, coverage, unknowns and warnings. Use backend/metadata.py for
  ORS distance accounting and backend/geometry_matching.py for shared lengths.
  Keep scoring defaults in backend/optimization_config.py. Verify changes on
  synthetic cases and local saved routes without making new requests.
- Stage 3C uses backend/selection.py to rank feasible finite scores by J
  then candidate ID. Keep IDs unique across the pool. Share the RoadSet
  matcher with retracing. Reject only similarity above the configured limit.
  Preserve candidates.geojson and export ranked routes plus diagnostics to
  selected.geojson. A short list is valid. Never loosen constraints to fill it.
- Stage 3D uses backend/optimizer.py and backend/proposals.py. Keep every
  accepted ORS feature and its generation inputs, including rejected rides.
  Use SearchConfig for search controls. Route every optimizer network call
  through RequestBudget.post, including Snap, failures and future retries.
  Keep geometry caches local to one search and one configuration. Test with
  synthetic responses or offline replay. A bare --optimize can spend 100
  live requests. Preserve the separate --count path.
- Stage 3E uses backend/api.py for per-run ORS caching and counted retries.
  Share rolling endpoint limits across a benchmark, isolate arm caches and
  never print credentials, error bodies or raw headers. Keep benchmarks dry
  by default. Use backend/validation.py on matching archives and selected
  exports. Label simulations separately from live evidence. Keep ROADMAP.md
  current when adding stages, changing limitations or recording validation.
  Keep traffic enrichment separate from geometry generation. Preserve segment
  indices and source metadata for future OSM features and historical vehicle
  counts. Road class alone cannot establish traffic volume.
- Stage 3F keeps Strategy A and the current operation probabilities as
  application defaults. Experimental probabilities require an explicit
  benchmark flag and a separate checkpoint directory.
- Stage 4 exposes the engine through backend/server.py and backend/models.py.
  Run one Uvicorn process bound to loopback. backend/jobs.py serializes
  searches under one shared limiter. Preserve cancellation, per-job budgets,
  private credentials and CLI independence. Geocoding has separate accounting.
  Test HTTP with mocked transport only. Stage 5 uses frontend/src/api.ts
  for public types and frontend/src/mock.ts for synthetic examples.
  Keep the browser independent of Python and credentials. Run frontend.sync
  after changing engine settings, check Method.tsx against OPTIMIZATION.md
  and use npm test inside frontend. Stage 6 uses src/http.ts by default.
  Keep ?demo=1 explicit. Mock browser requests in tests and never retry
  search submission automatically. Keep ORS credentials outside Vite.

## Conventions

- Use Python 3.13 and the root virtual environment. Record dependencies in
  backend/requirements.txt. Follow README.md for setup and tests.
- Use small typed functions and explain formulas, units and assumptions.
  Keep meters and seconds internally. GeoJSON uses longitude then latitude.
  Preserve vertex order and optional elevation when interpreting segment indices.
- Verify API changes against HeiGIT documentation. Mock HTTP in unit tests.
  Keep live tests explicit because they consume quota and disclose coordinates.
- Never log or commit credentials, private route output or the virtual environment.
  Update the README and offline tests with behavior changes.

Stage 7 uses backend/towns.py for offline Massachusetts coverage. Preserve
the full track for GPX, label Google routing as approximate and keep reverse
lookups explicit. Directions must reuse the original ORS call. Leave CLI and
benchmark requests unchanged.

## Stage 8 release checks

- Follow the Stage 8 offline validation commands in README.md. Browser stack
  tests invoke the root Python environment and mock external routing.
- Keep local data and credentials out of the frontend and Git. Town boundaries
  are an optional local file. Preserve working operation without them.
- Review PUBLICATION.md before distribution. Keep notices in the build and
  do not select a project license or publish without the owner's decision.
