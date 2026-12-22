# Cycling engine roadmap

Update this file with each stage and significant validation result.

## Completed

- Stage 1 established the Python environment, private key loading and ORS loop request.
- Stage 2 added multiple snapped starts, two generation methods and GeoJSON exports.
- Stage 3A–3C added feasibility, preference scoring, terrain, retracing and diverse ranking.
- Stage 3D added multi-start budgeted search and candidate lineage.
- Stage 3E implemented endpoint controls, early stopping, reproducible paired
  experiments and offline validation. Earlier live evidence includes three anonymous Quick comparisons.
- Stage 3F tooling supports three strategies, matched budgets, per-arm
  checkpoints, numerical comparisons and full-resolution route exports.
  Strategy A remains the default after three matched live comparisons.
- Stage 4 adds a local FastAPI service, queued searches, progress, cancellation,
  typed results and standalone Photon lookup. The CLI remains available.
- Stage 5 adds RouteLab, a local React and Leaflet demo with synthetic
  rides, mobile navigation, simulated job states, elevation profiles and
  a KaTeX methodology page using exported configuration and matched trials.
  Browser tests cover route selection, filtering, search states and navigation.

- Stage 6 connects the browser to the local FastAPI job and geocoding endpoints
  by default. The demo remains available at /?demo=1. Mocked browser tests
  exercise search, budget reporting, partial results and cancellation. The
  Stage 8 regression run used mock transport only.

## Before broad use

1. Confirm account limits and cache permissions with HeiGIT. If approved, finish the remaining
   Stage 3F comparisons. Review exceptions, feasibility,
   diversity, runtime and gains per request. Test experimental operation
   weights separately before considering a change.
2. Compare held-out seeds, operation success and API cost. Check early stopping
   against full budgets. Keep the randomized baseline available.
3. Review unknown access, traffic proxies, elevation noise, parallel roads,
   bridges and low sampling density. Investigate road identifiers and independent
   traffic data. Do not present desirability as cycling safety.
4. Coordinate limits before scaling to multiple processes. The local service
   queues concurrent submissions and shares quotas within one worker.
5. Verify Photon and end-to-end live requests only with explicit authorization.

## Next milestones

Review real map alignment on approved rides,
location privacy and tile usage before wider use. Evaluate recovery after
page reload or loss of a submission response. Jobs are in memory and the
client cannot cancel an unknown job ID. Public deployment remains out of scope.

## Stage 7 ride details

Implemented optional reverse lookup, ORS cue sheets, Massachusetts town order,
terrain summaries, Google Maps links and local GPX export. Keep live reverse
lookup validation explicit. Future work includes expanding boundary coverage
and checking climb summaries against field data.

## Stage 7 usability improvements

Added interactive map-linked elevation profiles, local favorites, preference
restoration without reference coordinates, and an expandable comparison table.
Mocked tests cover mobile reopening, deletion, saved directions and GPX
round-tripping. Review browser storage limits for larger collections.
Live reverse-geocoder accuracy and device-specific navigation remain unverified.

## Stage 8 validation and publication preparation

- Verified constraints and the default strategy against the specification.
  Offline tests cover all preference pairs and the browser-to-optimizer path
  in each mode. No additional live benchmark evidence was collected.
- Hardened local origin checks, validation, provider cooldowns and handling of
  unavailable data. Added explicit attribution and build notices. Both
  geocoding directions now use Photon. Verify them live only with approval.
- Preserved the geographic tracks and paper-style methodology. Fixed short
  window and landscape overlaps and unnecessary map refitting.
- Source release is pending owner licensing and data clearance. Public hosting
  requires the safeguards in PUBLICATION.md. Next priorities include job
  recovery after a lost response and device testing with approved live data.
