# Stage 3A • Hard constraints

For a cycling route γ, p₀ is the user's current location, s and e are the
first and last horizontal coordinates of the routed geometry, R is the
maximum starting radius, D is the requested ride length and L(γ) is the ORS
cycling distance. The approach from p₀ to s is excluded. Coordinates use
longitude and latitude in degrees. Distances and elevations use meters.
One international mile equals 1,609.344 m and one foot equals 0.3048 m.

## Configuration

Both limits in backend/optimization_config.py accept finite nonnegative
meters and include the boundary. Zero requires exact agreement.

| Parameter | Default | Meaning |
| --- | ---: | --- |
| distance_tolerance_m | 8,046.72 m (5 miles) | Largest absolute discrepancy from D |
| loop_closure_tolerance_m | 10 m | Largest endpoint gap for required loops |

Ten meters accommodates small differences in road snapping near a meeting
point. Points across a barrier could still be physically separated.
This initial assumption needs field validation. It never expands R.

## Decision rules

- Require finite R ≥ 0 and D > 0. Use haversine distance d on a sphere of
  radius 6,371,008.8 m. Ignore elevation for proximity. Require d(p₀,s) ≤ R.
  Directions can move the previously snapped start, so measure from the first
  route vertex. No other vertex is subject to R.
- Require finite L(γ) > 0 and |L(γ) − D| ≤ distance_tolerance_m. Compare decimal
  representations to avoid binary subtraction errors at the boundary.
  Relative error |L(γ) − D| / D is a diagnostic fraction with no cutoff.
- Measure d(s,e) whenever possible. For a required loop compare it to
  loop_closure_tolerance_m. Otherwise accept open and closed shapes.
- Require one LineString with at least two distinct horizontal points,
  finite ordinates and legal bounds. Reject disconnected flags, skipped legs
  and multipart geometry. Vertex spacing alone cannot distinguish a straight
  road from a gap. A continuous line cannot prove network connectivity.
- Preserve ORS warnings. Check the routing profile and available
  [access codes](https://giscience.github.io/openrouteservice/api-reference/endpoints/directions/extra-info/road-access-restrictions).
  Code 1 (No) or cycling_accessible=false rejects a route. Complete code 0
  coverage on a cycling-road route passes the access check. Conditional,
  incomplete or unavailable evidence yields null and a warning.

Feasible means no hard failure detected. Unknown access requires review.
An ORS result cannot guarantee safety or permission. Missing required
measurements fail their checks. Keep all evaluated candidates and their
reasons. Malformed responses lacking a usable feature may fail extraction.

# Stage 3B • Objective and terrain

The evaluator computes J = αE + βT + δS + λB + μQ. Lower is better.
All five penalties are dimensionless in [0,1] for feasible rides. The CLI
computes J independently of rejection reasons and displays 100 × (1 − J)
only for feasible rides. Invalid geometry or nonpositive length prevents
scoring. Preferences never modify the hard limits.

## Weights and distance

The configuration field `weights` holds these rows in E, T, S, B, Q order.
Each weight lies in [0,1], rows sum to one and the first four must have
positive combined mass.

| Traffic | α | β | δ | λ | μ |
| --- | ---: | ---: | ---: | ---: | ---: |
| Very low | .12 | .52 | .12 | .04 | .20 |
| Low | .24 | .36 | .16 | .04 | .20 |
| Moderate | .36 | .20 | .16 | .08 | .20 |
| Unrestricted | .52 | 0 | .20 | .08 | .20 |

With no difficulty preference, set μ and Q to zero and divide remaining
weights by their actual sum (default .80). K is still computed.
E = |L − D| / distance_tolerance_m. Never cap E. At zero tolerance an exact
match yields zero by convention. For any mismatch J is undefined and the
CLI retains the feature with a warning.

## Distance accounting

For each extra, prefer positive finite ORS summary distances in meters.
If their total differs from L by more than `summary_relative_tolerance`
(default .01, fraction in [0,1]), use usable indexed geometry ranges instead.
Haversine edge lengths are scaled to L. A range [i,j,c] covers edges i
through j−1. Repeated labels count once and conflicts become unknown.
Never combine summary and geometry totals. With no usable ranges, use the
available summary. Scale excess totals proportionally to L. Leave shortfalls,
unrecognized codes and missing data unknown. Coverage is recognized meters
divided by L. Class 0 is unknown for surface and waytype but known for grade.

T = Σ L_c t_c / L and S = Σ L_c u_c / L. Every entry in `traffic` and
`surface` is a dimensionless penalty in [0,1]. Code 0 is the fallback.
All requested IDs match the official tables.

- [Waytype](https://giscience.github.io/openrouteservice/api-reference/endpoints/directions/extra-info/waytype)
  defaults are 0 unknown .50, 1 state road 1, 2 road .60, 3 street .25,
  4 path .05, 5 track .10, 6 cycleway 0 and 7 footway .05. Additional IDs
  8 steps, 9 ferry and 10 construction each receive a neutral .50 and an
  access review warning. These categories do not establish cycling permission.
  The traffic function is a separate extension point for future counts,
  speed limits, infrastructure and lane data. T is a heuristic without
  measured traffic or safety validation.
- [Surface](https://giscience.github.io/openrouteservice/api-reference/endpoints/directions/extra-info/surface)
  defaults are 0 unknown .40, 1 paved 0, 2 unpaved .80, 3 asphalt 0,
  4 concrete 0, 6 metal .30, 7 wood .40, 8 compacted gravel .50,
  10 gravel .70, 11 dirt 1, 12 ground 1, 13 ice 1, 14 paving stones .30,
  17 grass 1 and 18 grass paver .80. Sand (15) receives 1 for loose footing.
  Retired IDs 5 cobblestone, 9 fine gravel and 16 woodchips map to .30,
  .70 and .80, matching current paving stone, gravel and unpaved groups.

## Retracing

B = 1 − unique length / traveled length = repeated length / traveled length.
Without stable edge IDs use the same local equirectangular projection for
both lengths, centered at the lexicographically smallest longitude/latitude pair. This ratio avoids mixing planar
and ORS lengths. Use horizontal length. Stage 3C adds a vertical matching check when available. Split edges into equal pieces of at most
`chunk_m` (20 m, finite and positive). Index previous pieces by midpoint
in cells one maximum chunk plus one lateral tolerance wide.

Project nearby pieces onto the current piece in either direction. Reject
angular differences above `match_angle_deg` (12°, range [0,90) degrees).
Clip overlap to the current extent and to `match_offset_m` (3 m, finite
and nonnegative) on each side. Sum the union of matched intervals to avoid
counting a repeated meter twice on a single pass. An ordinary perpendicular
crossing contributes nothing. The defaults allow small map shifts and
different vertex spacing. Close parallel roads, shallow crossings and stacked
roads can produce false matches. Differently simplified curves can be missed.
Projection distortion grows on long routes and near the poles.

## Terrain and preference

Elevation density h is gain in feet divided by cycling miles.
hₙ = min(1, h / density_scale_ft_per_mile), default 125 ft/mi, positive.
For complete data C = Σ L_c v_c / L. The `grades` table uses dimensionless
coefficients in [0,1] from the specified model. Official
[steepness IDs](https://giscience.github.io/openrouteservice/api-reference/endpoints/directions/extra-info/steepness)
−5 through 0 contribute zero. For uphill IDs 1–5 the coefficients are .05,
.15, .40, .75 and 1 for grades [1,4), [4,7), [7,10), [10,16) and ≥16 percent.
Cₙ = min(1, C / severity_scale), default .15, positive and dimensionless.

With partial grades require positive coverage at least
`minimum_grade_coverage` (.80, fraction in [0,1]). Divide the observed
weighted sum by classified length, assuming missing portions are similar.
This limits extrapolation to 20% by default but can bias estimates if
steep segments are disproportionately missing. Otherwise C is unknown.

K = w hₙ + (1 − w) Cₙ with `density_weight` w = .70 in [0,1].
Use the sole available normalized component if only one exists. Neither
available means K is null. Zero ascent is valid. Missing ascent is unknown.
K describes terrain per unit distance and excludes endurance.

Q = |K − target|. The `targets` table uses easy 0, moderate .33, hard .67
and very hard 1, all in [0,1]. When K is unknown and difficulty is requested,
use `unknown_difficulty` (.50, range [0,1]). Reports include the method,
availability, coverage, sources and warnings.

# Stage 3C • Selection

## Shared road lengths

For each pair use a common projection anchored at the smallest coordinate
across both routes. Orient each source edge consistently and sort chunks by
their projected endpoints and elevations. This makes reversal and a change
of loop start immaterial. The same RoadSet implementation now computes
retracing. A grid finds nearby chunks. Each incoming chunk contributes only
intervals outside the union already represented. Repeated passes add no
extra weight to either set. The total before removing repeats still supplies
the denominator for B.

Let a and b be the unique horizontal lengths. Measure how much of A is
covered by B and vice versa. Projecting slightly different curves can give
different lengths, so use the mean of these two measurements, bounded by
the shorter unique length, as shared length s. Report s / (a + b − s).
This is symmetric and bounded. For two 100 m roads sharing 50 m, the
intersection is 50 m, the union is 150 m and similarity is 1/3.

## New configuration

| Field | Default | Valid range and purpose |
| --- | ---: | --- |
| similarity_threshold | 0.65 | [0,1], largest allowed pairwise similarity |
| final_count | 5 | Positive integer, maximum recommendations |
| similarity_decimals | 12 | Integer 1–15, numerical precision of reported and compared similarity |
| crossing_clearance_m | 1 m | Finite ≥ 0, minimum excursion on each side to identify a crossing |
| match_vertical_m | 5 m | Finite ≥ 0, maximum interpolated elevation difference |

The existing 3 m lateral tolerance, 12° angle limit and 20 m maximum chunk
length remain unchanged. For a shallow crossing, exclude overlap if both
original segments extend beyond the crossing clearance on opposite sides
of each other's lines. This uses the original segments before subdivision.
When both edges have elevations at both ends, linearly interpolate altitude
and clip matches to the vertical tolerance. Otherwise use horizontal evidence.

Stress tests on synthetic 200 m lines crossing centrally at 1°, 3°, 5°,
10°, 30° and 90° give zero. Crossings at a vertex, very short segments and
almost parallel roads can still be confused. Parallel lines 2.9 m apart
match fully and 3.1 m apart do not. An 8 m vertical separation rejects a
match, but terrain-derived elevation can miss a bridge or split a real match.
No reliable road-level identifier is assumed. On a 100 m radius quarter circle,
10° and 18° samples compared with 1° samples score about .999 and .996.
At 30° the coarse chords deviate beyond the corridor and similarity drops
to .293. These synthetic results do not establish field accuracy.

## Greedy recommendations

Evaluate the original constraints and objective, retaining the full pool.
Exclude infeasible candidates and missing or nonfinite J from selection.
Order eligible candidates by increasing J, breaking exact ties by smaller
integer candidate ID. Use unique IDs across all batches. Compare each
candidate with every accepted route and reject it once if any similarity
exceeds the threshold. Record all conflicts. A similarity equal to .65 is
allowed. Rounding to the configured precision prevents binary projection
noise turning .65 into .6500000000000002. Differences below that precision
are unresolved. Stop at the requested count or exhaustion. Duplicate counts
cover only examined candidates. Infeasibility and score availability can overlap.

This prioritizes individually desirable rides under a diversity constraint.
Greedy choices need not maximize the quality or size of the entire set.
Reapply selection to the full pool after adding candidates in Stage 3D.
See Stage 3E for efficiency and validation.

# Stage 3D • Budgeted multi-start local search

ORS maps a proposal to a road route. We can change the inputs but cannot
predict which roads ORS will choose. Search is sequential and stochastic.
It offers no guarantee of improvement or global optimality.

## Archive and parents

Batch Snap validates probes using the Stage 2 method. Cycle through shuffled
valid starts. Alternate seeded round trips and waypoint proposals for loops
within the existing ORS round-trip limit. Open requests and longer targets
use waypoints. Both initial and fresh proposals use new pseudorandom seeds.
Fresh routes reuse the pool of valid starts and regenerate the geometry
without inheriting a parent. One random stream controls parent choice and
mutations. Equal seeds require identical service responses to reproduce a run.

Archive each usable returned feature with its original Stage 3A and 3B
reports, proposal and lineage. Each accepted response has a new integer ID.
No-route responses have no geometry to archive and are counted as issues.
A parent's coordinates never change. A failed child cannot replace a parent.

Require a finite J and no failed constraint except distance tolerance.
Unknown access retains the Stage 3A warning policy. Let

    v = max(0, |L − D| − τ) / D
    parent priority = J + violation_weight × v

Require v ≤ near_fraction. At D = 30 km the default permits an additional
4.5 km beyond either tolerance boundary for parent eligibility only.
The original feasibility report and J never change. No distance slack
applies to final selection.

Rank parents by increasing priority then ID. With probability
parent_exploration draw uniformly from all eligible parents. Otherwise
sample from the first pool_size, with probabilities proportional to
1 / (one-based rank × (1 + previous parent selections)). This favors low J
and gives less frequently visited candidates a chance. Rebuild the pool
from the archive each iteration. No approximate duplicate is deleted.

## Mutations

Choose one operation, dividing each compatible weight by the sum of compatible
weights. Round trips permit distance and start only. A start move requires
positive R and at least two remaining calls. Intermediate points are never
constrained by R. Maintain a closed coordinate list for waypoint loops.

- **Distance.** For the parent's requested length P and measured length L,
  set P′ = P × (1 + clamp(g × (D/L − 1) + ε, −c, c)). Here g is correction_gain,
  c is correction_limit and ε is uniform on ±distance_jitter. Preserve the
  seed and cap round-trip requests at the existing 100 km limit. For waypoint
  routes rescale the radial distances from the start by P′/P while preserving
  bearings. Requested meters are a shape scale for this method. Directions
  receives only the resulting coordinates. D always stays fixed.
- **Move.** Choose an intermediate vertex uniformly. Perturb it by a uniform
  bearing and a uniform distance from zero to waypoint_step_fraction × D.
- **Start.** Perturb the start by a uniform bearing and a uniform distance
  up to min(R, start_step_m). Redirect an outside probe toward the current
  location. Snap the probe and require a different valid match in R. The
  bound applies to the proposed step before Snap. Directions may move it
  again, so evaluate the actual first vertex. Out-of-radius responses remain
  in the archive and cannot become parents or recommendations.
- **Edit.** Choose uniformly among allowed add, remove and replace actions.
  Add at a perturbed leg midpoint, remove an interior vertex, or replace it
  with the perturbed midpoint of its neighbors. Retain at least one interior
  vertex and disable addition at max_intermediate. Open endpoints stay free
  of radius constraints.

## SearchConfig in backend/optimization_config.py

| Parameter | Default | Units, valid range and purpose |
| --- | --- | --- |
| budgets | quick 20, standard 60, thorough 100 | Integer requests ≥2 per mode, hard total caps |
| allocations | initial .40, refine .40, fresh .20 | Positive shares summing to 1, request targets and fresh cadence |
| operations | distance .35, move .30, start .20, edit .15 | Positive probabilities summing to 1 before compatibility filtering |
| pool_size | 12 | Positive integer, maximum ranked parents for weighted draws |
| parent_exploration | .20 | [0,1], probability of uniform parent exploration |
| violation_weight | 1 | Finite ≥0, dimensionless multiplier for normalized distance excess |
| near_fraction | .15 | [0,1], excess relative to desired length for parents only |
| correction_gain | .75 | [0,1], fraction of proportional length correction |
| correction_limit | .25 | (0,1), maximum fractional length step |
| distance_jitter | .04 | [0,1], symmetric fractional noise amplitude before clamping |
| start_step_m | 1000 | Finite positive meters, maximum start proposal step |
| waypoint_step_fraction | .04 | (0,1], perturbation radius relative to D |
| max_intermediate | 6 | Positive integer, stop adding intermediate vertices at this count |

## Requests and diagnostics

The gateway checks remaining budget and counts each attempted request before
dispatch, even on failures. Snap and Directions share one counter. Redirects
are disabled. Stage 3E adds bounded retries and private memory caching. The first
batch Snap consumes one initial request. Target at least one initial call,
rounding budget × initial share to the nearest integer. After that, schedule
fresh proposals whenever their count falls behind the rounded cumulative
fresh share of post-initial calls, fresh / (fresh + refine), normally one in
three. A two-call start mutation can briefly shift this schedule. Reassign
refinement to fresh exploration when the working pool is empty. Stop at the
hard cap, no valid starts, a rate limit, quota failure or other service error.

Reuse Stage 3C selection when a new candidate can affect the current prefix
and once again on the full archive at termination. Retain the same 0.65
threshold and matching limitations above. Search-local geometry caches key
on complete coordinates including elevation, allowing reversed sequences
and unordered pairs. No geometry cache decides feasibility.

- Improvements record the first feasible finite J and each strict decrease
  with candidate ID and request number. Success means a feasible child that
  restores feasibility or strictly improves its feasible parent's J.
  Attempts include unsuccessful snaps and failed routing calls.
- Exact duplicates count repeated valid coordinate sequences across the
  archive, allowing reversal. Near-duplicates count Stage 3C greedy conflicts
  among examined eligible routes, including exact matches. Counts can overlap.
- Requests are grouped by phase and endpoint. A rejected Snap costs one
  request and produces no candidate. Phase counts of candidates can differ
  from request allocations. Cache hits are reported separately by operation.
- Stochastic choices can revisit similar parameter values, especially with a
  small start radius. A full budget may produce no better route. See Stage 3E for the validation results.

# Stage 3E • Service controls and empirical validation

## Request policy

The [ORS published Standard table](https://staging.openrouteservice.org/plans/)
lists 40 Directions and 100 Snap calls per minute, 2,000 per day for each.
The [current account page](https://account.heigit.org/info/plans) could not
be independently read during implementation. Confirm your subscription and
[terms](https://account.heigit.org/info/tos) before live experiments. These
defaults are configurable assumptions, not confirmation of your key's limits.

ApiConfig controls the sequential gateway in backend/api.py. Each endpoint
has separate rolling 60-second and 24-hour windows. A benchmark shares the
limiter across arms. Other processes and previous invocations are invisible.
The original Stage 1 standalone script still makes one direct request.

| Field | Default | Purpose and range |
| --- | --- | --- |
| directions_per_minute, snap_per_minute | 40, 100 | Positive integer attempts per rolling minute |
| directions_per_day, snap_per_day | 2000, 2000 | Positive integer attempts per rolling day |
| retries | 2 | Nonnegative integer extra attempts per request within budget |
| backoff_s | 1 | Positive finite initial seconds, doubles for each successive retry |
| max_wait_s | 30 | Positive finite maximum retry delay, independent of local minute pacing |
| cache_enabled | true | Boolean, disable when account policy forbids reuse |
| cache_ttl_s | 300 | Positive finite maximum lifetime in seconds, limited by server max-age |

Cache successful responses privately for one search using endpoint and
canonical JSON body, preserving array order. Return deep copies. Respect
no-store, no-cache and zero max-age. No disk cache, credentials in cache
keys, logged authorization headers or response error bodies. A cache-only
iteration gives way to fresh exploration. The gateway counts every attempted
dispatch, including retries, against its endpoint, phase and total. Cache
hits do not increment these counts. GENERATION_RESERVE remains three whole
calls (nonnegative integer) for the original count-based CLI.

Retry connection errors, timeouts, HTTP 408, 429 and 500/502/503/504 with
exponential backoff. Honor longer Retry-After dates or seconds. Stop if
the required wait exceeds the cap or no calls remain. Authorization failures,
quota exhaustion and local daily ceilings stop the run with partial results.
A zero remaining header on success prevents subsequent calls to that endpoint.
The gateway does not automatically resume after a daily reset.

## Quality stopping

StopConfig.enabled defaults to true for optimization. Require a full selected
list meeting both mean_limit .35 and worst_limit .45. Both are inclusive J
values in [0,1]. These correspond to mean desirability ≥65 and minimum ≥55.
Establish a reference mean when the conditions first hold. Reset patience
after a cumulative decrease greater than improvement .005 (range [0,1],
half a desirability point) or if quality is lost. Stop after patience 6
(positive integer) completed refinement candidates with no such improvement.
Fresh improvements can reset patience. Failed requests and cache-only steps
cannot advance it. These are starting hypotheses. The request ceiling always
wins. No preference weights, penalty coefficients or hard limits changed.

## Experiment design

BENCHMARK_LOCATIONS supplies longitude/latitude degree pairs for Berlin,
Munich and Hamburg. BENCHMARK_SEEDS defaults to 42, 73, 101 (integer
sequence). Each pair uses the same constraints, preferences, initial sample,
proposal capabilities, objective, feasibility, greedy selection and cap.
The random arm replaces every refinement slot with independent exploration.
The optimized arm uses Stage 3D. Alternate order across successive pairs.
Keep separate response caches so the second arm receives no free initial
population. Runtime includes waiting and final selection. wait_seconds tracks
scheduled rate and retry sleeps. Report full-run results and recompute both
selections from archived prefixes at the smaller actual dispatch count,
including results served from cache by that point. Feasible rate divides
feasible features by generated features. Failed calls have separate counts.
Only compare means with equal nonzero counts. A transport interruption marks
a pair incomplete. Quality stopping is off by default for equal-budget trials.
These paired observations are descriptive, not a statistical superiority test.

## Observations and calibration

**Previously saved live run at Site 1.** Quick, seed 42, 20 dispatches including
four Snap calls. Of 15 returned candidates, 10 were feasible. The final five
had best/mean/worst J of .3138/.3541/.3843. The initial six proposals already
provided five feasible rides at .3138/.3963/.5304. Reselecting from initial
and fresh proposals alone gave mean .3655. That subset excludes the cost
and potential benefit of replacing refinement with new draws. It is not an
equal-budget random baseline. The best individual route appeared on request
four. Final maximum pairwise similarity was .2070 across ten pairs.

The sole distance adjustment cut absolute error by 2,026.2 m and J by .0675.
Start changes improved 0/3 parents. Their parent similarities ranged from
.4610 to .9985, and one change increased absolute distance error by 7,583.9 m.
The only waypoint move retained .9908 similarity and slightly worsened J.
No edit was attempted. This small sample cannot identify optimal step sizes.

**Offline controls.** CALIBRATION_STEPS_M = 5, 100, 500, 1000, 1200, 5000
(positive meter ceilings). Use common random bearings and fractional step
lengths on the saved initial waypoint shapes. Across six trials per setting,
median absolute changes in the straight control polygon length were:

| Step cap (m) | Start change (m) | Intermediate change (m) |
| ---: | ---: | ---: |
| 5 | 1.0 | 0.6 |
| 100 | 20.0 | 12.5 |
| 500 | 103.2 | 62.5 |
| 1000 | 214.2 | 124.4 |
| 1200 | 260.8 | 149.0 |
| 5000 | 1670.9 | 599.1 |

This isolates shape sensitivity without Snap, road detours or radial checks.
A 5 m ceiling barely moves a shape. A 5 km ceiling may disrupt a good route.
Neither predicts whether the router will choose a different road.

**Artificial grid experiment.** SIMULATED_GRIDS_M = 50, 250, 500 (positive
spacings in meters, one per test origin). The offline router rounds controls
to a grid, joins them with axis-aligned legs and simulates round trips with
the existing triangle generator. It has no local road, traffic or elevation
data. Both arms returned five distinct feasible rides in all nine Quick pairs.
Random had lower mean J in seven. Optimization won only on the 50 m grid
with seed 42 and 500 m grid with seed 73. Optimizer successes were 4/18
distance, 2/6 move, 8/22 start and 3/8 edit. The largest mean gap was
about .00588. The synthetic router favors some moves and does not establish
how any actual city performs. Keep current steps, weights and 40/40/20
allocation. Compare smaller start steps and more fresh exploration against
current settings on held-out live seeds before tuning.

**Sampling.** The saved archive contained 11,085 edges including repeated
roads. Median spacing was 34.8 m, 95th percentile 148.1 m and maximum 755.9 m.
SAMPLE_STRIDES = 2, 4, 8 (integer vertex strides ≥2, retaining endpoints).
Against the original routes, median similarities were .809, .309 and .110.
Every second-vertex sample stayed above .65 (minimum .781). More severe
simplification can defeat deduplication. Two real parent-child pairs above
.99 demonstrate that the normal data can match closely. Long edges alone
cannot identify under-sampled bends. Without a denser reference we cannot
estimate the native false-negative rate. Preserve full ORS geometry. Future
checks should compare stable road edge identifiers, road levels and measured
lateral offsets before widening tolerances that already merge parallel roads.

No new live ORS benchmark was run. Live multi-city diversity, intervention
effects, wall-clock performance and optimal stopping thresholds remain open.

# Stage 3F • Controlled live validation

This preliminary study tests whether the synthetic result transfers to roads.
The strategy table lives in VALIDATION_STRATEGIES. Shares are fractions of
charged requests, not numbers of candidates. StopConfig is disabled.

| Strategy | Initial | Refine | Fresh | Intended calls |
| --- | ---: | ---: | ---: | --- |
| A current | 40% | 40% | 20% | 24 / 24 / 12 |
| B exploration-heavy | 50% | 20% | 30% | 30 / 12 / 18 |
| C random | 100% | 0% | 0% | 60 / 0 / 0 |

VALIDATION_MODE is standard. VALIDATION_SEEDS are 42 and 123. Use the same
three centers and common 10 km radius, 30 km target, 5 mile tolerance,
required loop, low traffic, moderate terrain and five requested rides.
SearchConfig accepts pure initial exploration as a special allocation.
The application continues to use A. No changes to scoring or constraints.

Each matched block shares start probing, both generation methods, the
initial seed stream and all evaluation code. The seed streams can diverge
after mutation begins. The six blocks use all six possible strategy orders
when run together to spread pacing effects. Use independent response caches
with one limiter per invocation. Failed attempts and retries consume budget.
Cache hits do not. Start moves can cost two requests. Missing eligible parents
and whole-call scheduling can shift actual allocations. Inspect requests_by_phase.

## Resumption and reporting

The private experiment journal stores ordered routing inputs and normalized
geometry, summaries, access and snapping results needed for deterministic
reconstruction. It never stores authorization headers. It is scoped to the
specific trial, separate from the short-lived API cache. Each dispatch is
charged before sending. A completed step atomically replaces the pending
record. Resume reconstructs search state locally, including RNG decisions and
request charges. A pending call is conservatively treated as spent and lost.
If the initial Snap failed, it must be retried within the remaining budget.
The process-local rate window and response cache restart. Resume time includes
state reconstruction and excludes downtime. Review resumed trials separately.
Run sequentially. Do not edit checkpoint files or change code mid-trial.

Numerical summaries include only complete 60-call triplets. All triplets
contribute descriptive counts, rates, diversity and runtime. Only equal,
positive list sizes contribute mean-J wins and quality effects versus A.
Inspect full-list frequency first. The summary gives individual exceptions,
per-city paired deltas, pooled successes per attempt and per operation call.
Mean changes in meters and J are parent minus child on measured children.
Positive reductions indicate improvement. A child can improve while still
being infeasible or too similar for selection. Compare rates and call costs
with membership in the final five. Best-J histories begin at the first
feasible score. Diversity uses full ORS vertices and the existing .65 limit.
Parallel roads, elevation errors and sparse bends remain unresolved.

## Evidence before running Stage 3F

The saved Site 2 Quick log is supporting evidence only. All arms returned
five routes using 20 calls each. Do not count the repeated seed-42 file twice.

| Seed | Current mean J | Random mean J | Lower mean |
| --- | ---: | ---: | --- |
| 42 | .27116 | .28084 | Current |
| 73 | .30424 | .27022 | Random |
| 101 | .30728 | .31049 | Current |

Random had the better overall average (.2872 vs .2942) despite winning only
one block. Current search produced a higher average feasible fraction (.9165
vs .7865). Mean runtimes were about 24 seconds each. Maximum overlaps were
.538 current and .314 random. Current improved 3/6 distance moves, 1/3
waypoint moves, 1/6 start moves and 1/3 edits. This small sample suggests
watching start-move cost. It cannot justify a change to the step sizes.
These prior runs omit B and seed 123 and cannot substitute for the new trial.

At the start of Stage 3F we retained A provisionally. For subsequent studies,
inspect all six matched comparisons and location effects alongside feasibility,
full-list yield, overlap, runtime and requests. Prefer a repeated improvement
across cities to a large isolated win. Report C if it consistently leads.
Do not infer causality for a particular step size from observational child
measurements. Require approval before any default change. If a challenger
emerges, compare just that configuration and A on one unused seed (e.g. 211)
in all three cities, up to 360 further requests, before adopting it.

### Stage 3F transport recovery

An isolated Directions HTTP 500 uses the existing two retries (1 s, 2 s
backoff unless Retry-After requires longer). Each attempt is charged.
An exhausted proposal is checkpointed with a specific HTTP 500 reason and
the next proposal proceeds. A final failed call at the budget ceiling is
still charged. DIRECTIONS_500_PAUSE_AFTER is a transport safeguard with a
default of three consecutive exhausted Directions proposals per process
and arm. Success or a normal unroutable Directions response resets the
streak. The safeguard pauses a likely outage. Snap failures, excessive
Retry-After delays, authentication and quota failures retain their prior
stop behavior. Separate arms keep independent accounting. No legacy
checkpoints are rewritten to infer unknown historical error codes.

# Stage 4 • Default search and experimental calibration

The anonymized sites below are unrelated to the current example centers.
The partial Stage 3F snapshot at backend integration had 11 completed arms
and three complete matched blocks. All returned five recommendations in
the matched blocks. Lower mean J wins.

| Location and seed | A | B | C | Winner |
| --- | ---: | ---: | ---: | --- |
| Site 1 42 | .30239 | .32423 | .30825 | A |
| Site 1 123 | .28052 | .28430 | .27575 | C |
| Site 2 42 | .27110 | .27140 | .27356 | A |

Keep A (40% initial, 40% refinement, 20% fresh) as the application default.
Three paired comparisons, two cities and two seeds with incomplete coverage
do not establish general superiority. Strategy B and pure random C remain
available through Stage 3F. No objective or feasibility terms changed.

REFINEMENT_PROFILES in backend/optimization_config.py holds positive
dimensionless weights summing to one. Renormalize over compatible operations
exactly as before. The HTTP service always uses current.

| Operation | Current | Experimental | A successes / attempts | Calls |
| --- | ---: | ---: | ---: | ---: |
| Distance | .35 | .50 | 12/26 | 27 |
| Move waypoint | .30 | .30 | 1/5 | 6 |
| Move start | .20 | .15 | 3/20 | 37 |
| Edit waypoint | .15 | .05 | 0/2 | 2 |

Distance correction produced more observed successes per call, but the
average signed reduction in J for those children was negative. The sample
for edits is only two. Eligibility, selected parents and failures confound
these descriptive rates. The alternative is a hypothesis, not a calibrated
replacement. Test current versus experimental A on equal 60-call blocks,
matching locations, seeds, constraints, start probes and scoring. Alternate
order, disable early stopping and compare full-list mean and worst J,
feasibility, overlap, cost and runtime. Report individual exceptions.
Validate any proposed change on unseen seeds across multiple locations
before choosing a default. Keep the experimental journal root separate.

A future measure of expected positive objective improvement per API request
for operation o is the sum of max(0, J(parent) − J(child)) over feasible,
finite-scored children of o divided by all actual requests charged to o.
Failed attempts and infeasible children add zero gain. Count associated Snap
calls, routing calls and retries. Exclude cache-only proposals from the gain
and report undefined for zero calls. Separate feasibility restorations from
improvements to already feasible parents. Track final-set improvement too,
since a better child may still duplicate another recommendation.

The API queues searches in one background worker with a shared routing
limiter, per-search budgets and caches. Results come from the same greedy
selection and retain full geometry. The Quick HTTP default controls cost
only. The CLI search mode defaults remain unchanged. Place lookup uses
[HeiGIT Photon](https://ask.openrouteservice.org/t/deprecating-geocoding-service-pelias-in-favour-of-photon/8276)
with its own counter. The caller chooses the physical location explicitly.

## Stage 8 verification

Strategy A, the default mutation probabilities, feasibility limits, score
coefficients and greedy selection rule remain unchanged. Explicit connectivity
and cycling denials now survive normalization and checkpoint replay when
present. A negative or nonfinite optional measurement is unavailable. Missing
gain still uses positive vertex differences where the full track permits it.
No estimate is a safety assessment.

The shared routing limiter now carries a 429 cooldown into later jobs for
the same endpoint. During cooldown it rejects a new dispatch without
charging a request. A zero remaining quota on a 429 blocks subsequent
calls like a zero remaining success. Existing bounded retries and the
consecutive Directions 500 guard still apply. The separate browser address
lookup quota rejects excess local requests immediately instead of sleeping
past the client timeout. Both address directions use Photon.

Offline coverage crosses all traffic and difficulty pairs with varying
distances, loop flags, radii and modes. The browser stack tests verify the
form, API, optimizer and rendered metrics on synthetic transport responses.
Replay of a local matched archive reproduced five selected rides. These
checks add no empirical evidence to the three Stage 3F comparisons.
