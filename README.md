# RouteLab · Road cycling route discovery

RouteLab finds up to five distinct road rides near a location you choose.
Set how far you're willing to travel to the start, how far you want to cycle,
and your preferences for traffic, terrain and loops.

**Only the cycling start must be inside the radius.** A ride can go beyond
the circle. Travel to the start doesn't count toward your cycling distance.

## Features

- Enter a place, drop a map pin or use browser geolocation.
- Choose Quick, Standard or Thorough search and track the request budget.
- Compare rides by distance, duration, climbing, traffic estimate and match score.
- Trace an elevation profile on the map and inspect turn-by-turn directions.
- Save rides in your browser or download the full track as GPX.

RouteLab runs locally with a React, TypeScript and Leaflet interface and a
Python FastAPI backend. Live routing uses OpenRouteService (ORS).

## Installation

Use Node.js 24 with npm, Python 3.13 and a POSIX shell on macOS or Linux.
From the repository root, install the frontend dependencies.

```sh
npm ci --prefix frontend
```

### Try the demo without an API key

```sh
npm run dev --prefix frontend -- --host 127.0.0.1 --strictPort
```

Open [the demo](http://127.0.0.1:5173/?demo=1). Its synthetic rides illustrate
the interface and should never be used for navigation. Map tiles require
internet access. Stop the demo with Ctrl+C before launching both servers.

### Generate live rides

Get an [ORS API key](https://account.heigit.org/), then install the backend
and open the local configuration file. This keeps any existing `.env` intact.

```sh
python3.13 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements.txt
test -f .env || (umask 077 && cp .env.example .env)
nano .env
```

Paste your key after `ORS_API_KEY=`, save with Ctrl+O and Enter, then exit
with Ctrl+X. Keep the key in the root `.env` only. With ports 8000 and 5173
available, start both services.

```sh
./start-local.sh
```

Open [RouteLab](http://127.0.0.1:5173/), choose **Plan**, select a location
and click **Generate routes**. Quick uses up to 20 routing requests from
your quota. Stop both servers with Ctrl+C.

## How routes are ranked

The default search spends 40% of its budget exploring routes, 40% refining
promising candidates and 20% trying fresh alternatives. The engine checks
the actual snapped start, geometry and available access data. Ride length
must be within ±5 miles of the target. Required loops must finish within
10 meters of their start.

For feasible rides, lower cost wins. The match score is $100(1-J)$, where

$$J = \alpha E + \beta T + \delta S + \lambda B + \mu Q.$$

The terms penalize distance error, estimated traffic exposure, surface,
retracing and terrain mismatch. Preferences determine the weights.
A length-weighted overlap check removes near-duplicates, so a search can
return fewer than five rides or none.

## Testing

After both installs, use Google Chrome and run these checks from the root.
Tests use mocked routing and consume no ORS quota.

```sh
.venv/bin/python -m pip check
.venv/bin/python -m unittest discover -s backend/tests
npm run lint --prefix frontend
npm run build --prefix frontend
npm test --prefix frontend
```

## Limitations and privacy

Traffic and terrain are estimates. Match scores measure preference fit.
Check access and conditions before riding. Google Maps may recalculate the route.
Live routing sends coordinates to ORS, place lookups use Photon and map tiles
reveal the viewed area. Saved rides retain precise tracks in browser storage.

## Documentation

- [Mathematical methodology and benchmarks](OPTIMIZATION.md)
- [Development, CLI examples and optional town data](DEVELOPMENT.md)
- [Interactive API reference](http://127.0.0.1:8000/docs) with the backend running
- [Roadmap](ROADMAP.md) and [publication, privacy and licensing](PUBLICATION.md)
