# Design Document: sky-events

Entertainment and educational project. **Not financial advice.** There is no scientific evidence that astrology
predicts returns. **Paper trading only**: no exchange accounts, no API keys, no order endpoints. This module computes
astronomy only and makes no claim that any event moves a market.

Requirements: `.kiro/specs/sky-events/requirements.md` (approved; referenced below as "Req N.M").

## What makes this hard

Written before the design, as required by `working-style.md`. Each item says what a simple solution would get wrong
and where the design handles it. Statements about the Skyfield 1.55 API come from my knowledge of the library and were
not executed while writing this document; task 4 verifies each one before code depends on it (see "Unverified API
assumptions" at the end).

1. **Conjunction and opposition are tangent points of the unsigned separation.** The separation
   `sep = min(d, 360 - d)` with `d = (lonA - lonB) mod 360` touches 0° at a conjunction and 180° at an opposition
   without crossing. `sep - angle` never changes sign there, so a sign-change search misses every conjunction and
   opposition. The design searches the **signed** difference `D = (lonA - lonB) mod 360` instead, for crossings of
   the eight targets 0, 60, 90, 120, 180, 240, 270, 300. Sextile, square and trine each have two targets (60/300,
   90/270, 120/240). For each target `T` the search function is `g_T = wrap180(D - T)`, wrapped to `(-180, 180]`. A
   crossing of `T` is a sign change of `g_T` with both samples small (`|g_T| < 45°`). The wrap discontinuity of
   `g_T` sits at `D = T + 180` and shows up as a jump of about 360° between samples, which the magnitude test
   rejects. The 360→0 wrap of `D` itself is harmless: for `T = 0`, `D = 359.9` gives `g = -0.1` and `D = 0.1` gives
   `g = +0.1`, an ordinary sign change.

2. **Range additivity (Req 11.17) and id stability (Req 10.2).** An `event_id` contains `ts_utc` truncated to whole
   seconds. Skyfield's `searchlib.find_discrete` samples from the given start time with `numpy.linspace`, so its grid
   depends on `t0` and `t1`. Two calls with different ranges refine the same root from different brackets and stop at
   slightly different instants (within its 1 ms epsilon). If the true instant lies within a millisecond of a second
   boundary, the truncated seconds differ and the ids disagree. A smaller epsilon makes this rarer but never removes
   it. The design removes the cause instead:
   - Every search samples a **fixed absolute grid**: TT Julian dates `GRID_ANCHOR_TT_JD + k * GRID_STEP_DAYS` for
     integer `k`, with anchor J2000.0 (TT JD 2451545.0) and a step of 0.25 day. The grid does not depend on `t0`.
   - `detect` samples the padded range `[t0 - SEARCH_PAD_DAYS, t1 + SEARCH_PAD_DAYS]`, snapped outward to grid
     points. The pad is 1 day, which is more than one step, so the grid cell that contains any root in `[t0, t1)` is
     sampled at both ends whatever the range.
   - Each root is refined inside its grid cell by a **fixed number of iterations** (12 bisections, then one secant
     step) with no tolerance-based early exit. The refinement path depends only on the cell and the function, so the
     same event gives a bit-identical root float from any search range, and therefore the same truncated second.
   - Only then are events filtered to `[t0, t1)`, comparing Python `datetime` values, never floats.
   - **Epsilon.** After 12 bisections the bracket is 6 h / 4096 = 5.27 s wide. The secant step inside that bracket
     brings the typical error far below 1 ms for these smooth functions: the interpolation error is about
     `|g''| * Δ² / (8 |g'|)`, which is around 1e-5 s for the Moon's elongation. The worst case, if the secant step
     helps nothing, is the bracket width of 5.27 s. Truncation to whole seconds adds less than 1 s, and the ±1 h
     central-difference definition of a station (item 4) adds a few seconds. All of this stays under the 1-minute
     limit of Req 4.4. The precision comes from the fixed iteration count, not from a tolerance, and stability comes
     from the anchored bracket, not from the precision.
   - **Residual risk.** Bit-identical evaluation assumes that numpy and Skyfield compute each element of an array the
     same way whatever the array's length and position. The design refines brackets in batches whose composition
     changes with the range. If a SIMD kernel ever gave a 1-ulp different value, a bisection decision could flip only
     when the midpoint lies within about 1e-12° of the root. That flip changes the result by at most the epsilon above,
     and it changes the id only if the root also lies within that distance of a second boundary. I consider this
     negligible but cannot prove it is impossible. Test 11.17 would catch it.

3. **Step size versus the shortest gap between successive roots.** A grid cell must never hide two roots of the same
   function, or a sign change cancels out. The step is 0.25 day (6 h) for every kind:

   | Function | Fastest change | Change per 6 h step | Shortest gap between roots | Safe? |
   |---|---|---|---|---|
   | Moon elongation, quadrant boundaries | about 15.3°/day | at most 3.9° | 90° (about 6.5 days) | yes |
   | Moon longitude, sign boundaries | about 15.4°/day | at most 3.9° | 30° (about 2 days) | yes |
   | Sun longitude, sign boundaries | about 1.02°/day | about 0.26° | 30° (about 29 days) | yes |
   | Mercury longitude rate, stations | n/a | n/a | about 19 days (shortest retrograde) | yes |
   | Pair difference `D`, Moon in pair | about 17.6°/day (Moon plus retrograde Mercury) | at most 4.4° | 30° between targets | yes |
   | Pair difference `D`, planets only | about 3.4°/day | at most 0.9° | 30° between targets | see below |

   The Moon is always faster than every other body (11.8°/day minimum against a planet maximum of about 2.2°/day),
   so any pair that includes the Moon has a monotonic `D`. For two planets, `D` can stop and reverse when one of them
   is near a station. If `D` crosses a target and returns inside one 6 h cell, both crossings cancel and are missed.
   That requires an overshoot past the exact angle of at most `|D''| * step² / 8`: about 0.002° when Mercury or Venus
   is in the pair, and about 0.0002° for the default pairs. **This is a known, documented limitation.** Such a graze
   is physically indistinguishable from the "orb reached but never exact" case of Req 8.7. A turning-point check
   could remove it; I left it out to keep the first version small (see "Possible later improvements").

4. **Mercury stations.** A station is a root of the ecliptic-longitude rate. Two ways to get the rate:
   - Skyfield's `frame_latlon_and_rates(ecliptic_frame)` gives an instantaneous longitude rate. I am not certain how
     1.55 carries velocity through `.apparent()` (aberration and deflection are applied to the position) or whether
     `ecliptic_frame` provides the rotation-rate term. Either issue would bias the rate near a station, which is
     where it matters.
   - **Chosen:** a numerical central difference, `rate(t) = wrap180(lon(t + H) - lon(t - H)) / (2H)` with
     `H = 1 h`. This is exactly the quantity in Req 11.13, so `is_retrograde` (Req 7.5), the station root search
     (Req 7.1, 7.2), and the property test use **one definition** and agree by construction. Its truncation error
     against the true instantaneous rate is `lon''' * H² / 6`, which moves the root by about
     `lon''' * H² / (6 * lon'')`, roughly 3 s for Mercury. That is inside the 1-minute limit. `is_retrograde` and the
     true instantaneous sign can therefore disagree only within a few seconds of a station.
   - **Why the wrap cannot fake a station.** Mercury moves at most about 2.2°/day, so it moves at most about 0.19°
     in 2 h. `wrap180` maps the raw difference into `(-180, 180]`, so a step from 359.95° to 0.05° reads as +0.10°,
     not -359.9°. The same applies to the daily longitude change in Req 11.11, which is computed in the test with the
     same wrap.
   - Stations are at least about 19 days apart, against a 6 h grid, so none is skipped. Subtype follows the direction
     of the sign change: rate from `>= 0` to `< 0` is `start`, from `< 0` to `>= 0` is `end`. Alternation (Req 7.4)
     follows from the alternating sign of a continuous function with simple roots. The implementation still checks
     it and raises `RuntimeError` on violation, because a violation would mean a missed root.

5. **Aspect orb windows (`enter_utc`, `leave_utc`) and the search range.** For slow pairs a 3° window can last
   months (Jupiter–Saturn) and starts long before `t0` or ends long after `t1`. If the window were clipped to the
   search range, its edges would depend on the range: Req 11.17 tolerates that, but it makes the window semantics
   depend on the call. The design computes the **true window**, independent of the range. From the refined root it
   walks outward along the same absolute grid, in chunks of 64 steps (16 days), until it finds a sample with
   `|g_T| > orb`. It then refines the edge between that sample and the previous inside point (which may be the root
   itself when the orb is tiny) with the same fixed-iteration refinement on `h = |g_T| - orb`. Computing outside
   `[t0, t1)` keeps `detect` pure: it only evaluates more positions.
   - The walk stops at the kernel's usable span. A window cut there gets `details["window_clipped"] = 1` (else 0).
     For de421 this can only happen within months of 1899 or 2053, never in the lab range.
   - Several exact crossings inside one contiguous window (a retrograde triple pass) each give their own event
     (Req 8.8) and share the same `enter_utc` and `leave_utc`.
   - **Monotonicity (Req 11.10).** Exact crossings do not depend on the orb, so the event set and ids are the same
     for any orb. For `o1 <= o2`, the first outside sample for `o1` is at or nearer the root than for `o2`. If the two
     brackets differ, they are disjoint and ordered. If they are the same, every bisection decision for `o1` is at
     least as far toward the root as for `o2`, because `|g| - o1 >= |g| - o2` and float subtraction is monotonic. The
     secant fraction `(a - o) / (a - b)` is monotonic in `o` for the same `a, b`. Truncation to seconds is
     monotonic. So `leave - enter` is never longer for `o1`.
   - Because windows are never clipped by the range, the design meets Req 11.17 strictly: the two `details` fields
     that the requirement allows to differ come out equal as well.

6. **Lunar eclipses.** `skyfield.eclipselib.lunar_eclipses(start_time, end_time, ephemeris)` returns
   `(t, y, details)`. `t` holds the times of greatest eclipse, and `y` holds the codes 0, 1, 2, which index
   `eclipselib.LUNAR_ECLIPSES = ['Penumbral', 'Partial', 'Total']`. The design maps them to `penumbral`, `partial`,
   `total`. Internally it calls `find_minima` with a grid that starts at `start_time`, so the same anchoring problem
   as item 2 applies. The design calls it on **fixed absolute blocks**: block `j` is
   `[GRID_ANCHOR + 360 j, GRID_ANCHOR + 360 (j + 1))` TT days. Each block is searched over the block plus a 20-day
   margin on each side, clipped to the coverage span, and keeps only eclipses whose time falls inside the block.
   Every block search is the same call on every run, so the times are identical. (An eclipse whose two estimates from
   neighbouring blocks straddle the block edge within their sub-millisecond disagreement would be dropped by both.
   The probability is about 1e-10 per block edge; noted, not handled.)
   - **Full moon and eclipse coexist (Req 9.5).** The `moon_phase` `full` event (elongation exactly 180°) and the
     `lunar_eclipse` event (greatest eclipse) are produced by separate searches, have different `kind` values and
     therefore different ids, and are both kept. Their times differ by minutes to tens of minutes. The eclipse
     event's `orb` is the circular difference between the elongation at its `ts_utc` and 180°, so it is small but
     not zero.

7. **Coverage from the kernel (Req 3.3).** `coverage(ephemeris)` reads the segment spans in the loaded kernel
   (`ephemeris.spk.segments`, the jplephem `Segment` attributes `start_jd` and `end_jd`, in TDB). It takes their
   intersection and shrinks it by `COVERAGE_MARGIN_DAYS = 7.0` on each side. The margin covers everything `detect`
   evaluates beyond `[t0, t1)`: the 1-day search pad, up to one grid step of snapping (0.25 day), the ±1 h rate
   window, light-time back-dating inside `observe()` (up to about 5.5 h for Pluto), and Skyfield's
   `find_maxima` inside `eclipselib.lunar_eclipses`, which samples one `step_days = 5.0` step beyond the span it is
   given. (The first version used 2.0 days; Hypothesis found a range starting 1900-01-01 where the eclipse search
   reached before the kernel start and raised `OutOfRangeError`. Changed in task 14.) Without the margin, a range
   ending exactly at the kernel edge would raise Skyfield's `EphemerisRangeError` deep in a search instead of the
   clean `ValueError` of Req 3.2. Nothing is hard-coded: for de421 the result is about 1899-08-04 to 2053-10-01,
   whatever the kernel says.

8. **Time scales and datetimes.** Skyfield works in TT/TDB; the API and the ids are UTC.
   - The grid lives in TT, so leap seconds never touch the grid. UTC appears only at the input
     (`Timescale.from_datetime`) and the output (`Time.utc_datetime()`).
   - Naive datetimes are rejected (Req 2.8). Aware datetimes with a non-zero UTC offset are also rejected with
     `ValueError`. They are unambiguous, but accepting them would hide timezone bugs upstream. Any `tzinfo` with zero
     offset is accepted (`timezone.utc`, `ZoneInfo("UTC")`, pandas `Timestamp` in UTC).
   - The timescale is built **once at import**: `skyfield.api.load.timescale(builtin=True)`. That reads leap-second
     data bundled inside the Skyfield package. No network, and it happens outside `detect` (Req 2.4). UT1 and ΔT are
     never used, so ΔT predictions do not matter. If IERS has announced a leap second after Skyfield 1.55's bundled
     table, UTC times after it would be 1 s off. I know of none up to 2027-02-01, but I have not verified that against
     IERS Bulletin C.
   - `ts_utc` is stored **truncated to whole seconds**, the same value the id uses. Then
     `parse_event_id(e.event_id)[3] == e.ts_utc` always holds, and the range filter, sorting and ids all use one
     value.

9. **Floating-point edge cases in angles.**
   - Skyfield computes longitude as `arctan2(...) % tau`. For a tiny negative input that can round to exactly
     `tau`, which is 360.0°. `numpy.mod(-1e-14, 360.0)` also returns 360.0. Req 11.4 requires `[0, 360)`, so every
     angle goes through `_norm360(x)`: `mod(x, 360)`, then any value `>= 360` becomes 0.0.
   - `aspect_orb` symmetry (Req 11.6) must be exact. `mod(a - b)` and `mod(b - a)` are not exact complements in
     float, so `min(d, 360 - d)` computed from either order can differ in the last bit. `aspect_orb` therefore sorts
     its two normalized inputs before computing, which makes it symmetric by construction.
   - Req 11.7 says the orb is "unchanged" when a longitude is shifted by a multiple of 360°. In float, `a + 360 k` is
     itself rounded (for `a = 0.1`, `k = 1`, the shifted value carries an error of about 2e-14°), so no implementation
     can promise bit equality. The test checks equality within `1e-9°`. This is an interpretation of the requirement
     and is reported as such.

10. **Performance (Req 13.1, under 30 s for 2020-01-01..2027-02-01) and the test budget (Req 14, under 2 min).**
    Skyfield's cost is mostly per call (light-time iteration, deflection by Sun, Jupiter and Saturn), not per array
    element. So the design evaluates whole arrays: one `earth.at(t)` per time array, shared by all bodies, and all
    brackets of one kind refined together in each iteration. The full lab range has about 10,400 grid points and
    about 1,700 events. Estimate, not measured: under 1 s for the grid, about 13 refinement rounds of about 12
    vectorized body evaluations each, and under 1 s for eclipses. That puts the full range at a few seconds and a
    90-day `detect` around 0.2 to 0.5 s. The test budget is planned from that estimate (see "Testing strategy") and
    measured in task 14. Hypothesis's default 200 ms deadline would flake on ephemeris tests, so those use
    `deadline=None`.

11. **Reference dates fall inside the test period.** The fixed reality checks requested for this spec (2024 and 2025
    dates) are astronomy only. They load no market data and compute no trading result, so they do not touch the
    held-out evaluation. Extra reference checks in 2020–2023 are added where I know reliable values.

## Overview

`astral_autopsy.sky` turns a loaded JPL kernel into a sorted, de-duplicated list of `SkyEvent` records for a UTC
range. It is pure: no I/O, no clock, no randomness. `astral_autopsy.sky_ephemeris` is the only part that touches files
or the network. It downloads `de421.bsp` once into a user cache and loads it. Downstream, `rules` turns events into
state windows and `machine` turns them into features. The exported JSON carries the results to the browser, which
computes nothing.

## Architecture

```
                         caller (cli / export / tests)
                                   │
         ┌─────────────────────────┴──────────────────────────┐
         │ sky_ephemeris.py  (I/O)                             │
         │   load_ephemeris(cache_dir) ─► SpiceKernel          │
         │   cache dir: arg > $ASTRAL_AUTOPSY_CACHE >          │
         │              ~/.cache/astral_autopsy                │
         │   download: urllib → temp file → verify → replace   │
         └─────────────────────────┬──────────────────────────┘
                                   │ SpiceKernel (passed in)
         ┌─────────────────────────▼──────────────────────────┐
         │ sky.py  (pure; imports skyfield, numpy, stdlib)     │
         │   validate ─► padded anchored grid ─► sample bodies │
         │   ─► find sign-change cells ─► refine roots         │
         │   ─► build SkyEvent ─► filter [t0,t1) ─► sort/dedupe│
         │   + eclipselib.lunar_eclipses on anchored blocks    │
         └────────────────────────────────────────────────────┘
```

- `sky.py` imports only `skyfield` (`skyfield.api.load` for the timescale, `skyfield.framelib.ecliptic_frame`,
  `skyfield.eclipselib`, `skyfield.jpllib.SpiceKernel` for type hints), `numpy`, and the standard library. It does not
  import `pandas`, `plotly`, `sky_ephemeris`, or any other project module (Req 4.6, 13.2, 13.3).
- `sky.py` keeps no module-level state except constants and the import-time timescale. There are no caches.
- `sky_ephemeris.py` imports `skyfield.api.load_file`, `urllib.request`, `tempfile`, `os`, `pathlib`, `logging`.

### Internal pipeline of `detect`

1. **Validate** in the order of Req 3.7: awareness of `t0` then `t1`, zero UTC offset, `t0 < t1`, coverage, pair
   list, orb allowance. No positions are computed before validation passes (Req 3.6).
2. **Canonicalize pairs**: each pair becomes `tuple(sorted(pair))`; duplicates are dropped, keeping first-seen order
   (Req 8.9, 8.10).
3. **Grid**: `x` = TT days since `GRID_ANCHOR_TT_JD`. `k_lo = floor((x(t0) - SEARCH_PAD_DAYS) / STEP)`,
   `k_hi = ceil((x(t1) + SEARCH_PAD_DAYS) / STEP)`. Times are built as
   `_TS.tt_jd(GRID_ANCHOR_TT_JD, x)` (two-part Julian date, so no precision is lost to the large whole part).
4. **Sample** on the grid: apparent ecliptic longitudes of the Sun and the Moon; Mercury at `x ± H`; each body used by
   a pair. `earth.at(t)` is computed once per time array.
5. **Find cells** per kind (below), producing brackets `(x_lo, x_hi, target, direction)`.
6. **Refine** all brackets of a kind together: `_refine(fn, lo, hi)` runs 12 bisections that keep
   `(g(lo) >= 0) != (g(hi) >= 0)`, then one secant step clamped to `[lo, hi]`.
7. **Lunar eclipses** from the anchored blocks.
8. **Build events**: convert root `x` to UTC, truncate to the second, compute `exact_angle`, `orb`, `details`, and the
   id.
9. **Filter** `t0 <= ts_utc < t1` on datetimes, **sort** by `(ts_utc, kind, subtype, bodies)`, and **dedupe** by
   `event_id`, keeping the first (Req 2.3, 10.6, 11.1–11.3).

### Shared position helper

`_apparent_lon(ephemeris, body, t) -> np.ndarray` computes
`earth.at(t).observe(ephemeris[KEY[body]]).apparent().frame_latlon(ecliptic_frame)` and returns `_norm360` of the
longitude in degrees. `ecliptic_frame` is Skyfield's true ecliptic and equinox of date, which is the tropical ecliptic
of date (Req 4.2). Observing from `ephemeris['earth']` (NAIF 399) gives geocentric apparent positions, with no
topocentric correction (Req 4.1, 4.5). This is the same definition Skyfield's own `almanac.moon_phase` and
`almanac.seasons` use, which makes those functions independent cross-checks for the tests.

Body keys (Req 8.4; planetary system barycenters for planets that have moons):

| Body | de421 key |
|---|---|
| sun | `sun` |
| moon | `moon` |
| mercury | `mercury` (199) |
| venus | `venus` (299) |
| mars | `mars barycenter` (4) |
| jupiter | `jupiter barycenter` (5) |
| saturn | `saturn barycenter` (6) |
| uranus | `uranus barycenter` (7) |
| neptune | `neptune barycenter` (8) |
| pluto | `pluto barycenter` (9) |

de421 also contains the body center for Mars (499). Req 8.4 asks for the barycenter for planets with satellites, so
the barycenter is used. The two differ by centimetres, which is invisible at the 0.05° level.

## Data model

```python
@dataclass(frozen=True, slots=True)
class SkyEvent:
    event_id: str
    ts_utc: datetime                      # aware, UTC, microsecond == 0
    kind: str                             # one of EVENT_KINDS
    subtype: str                          # one of SUBTYPES[kind]
    bodies: tuple[str, ...]               # lowercase; alphabetical for two bodies
    exact_angle: float
    orb: float
    details: Mapping[str, str | float | int] = field(hash=False)  # MappingProxyType, keys sorted
```

- `details` is wrapped in `types.MappingProxyType`, so it is read-only. It is excluded from `__hash__` (a mapping
  proxy is not hashable) but included in `__eq__`. `SkyEvent` stays hashable and still compares `details`.
- `__post_init__` checks: `ts_utc` is aware with zero offset and whole seconds; `kind` and `subtype` are allowed;
  bodies are supported and correctly ordered; `event_id == make_event_id(kind, subtype, bodies, ts_utc)`. Code that
  hand-builds events (for example rules tests) cannot create an inconsistent one.
- Floats derived from positions (`exact_angle` of stations, float values in `details`, the eclipse `orb`) are rounded
  to `DETAIL_FLOAT_DECIMALS = 6` decimal places. That is 0.0036 arcsec, far below any check, and it keeps exported
  JSON free of last-bit noise. Defined constants (0.0, 90.0, ...) are exact.

### Constants (Req 1.7, 8.3)

```
KIND_MOON_PHASE = "moon_phase"; KIND_MOON_SIGN_INGRESS = "moon_sign_ingress"
KIND_MERCURY_RETROGRADE = "mercury_retrograde"; KIND_ASPECT = "aspect"
KIND_LUNAR_ECLIPSE = "lunar_eclipse"; KIND_SUN_INGRESS = "sun_ingress"
EVENT_KINDS = (the six above)
SIGNS = ("aries", "taurus", "gemini", "cancer", "leo", "virgo",
         "libra", "scorpio", "sagittarius", "capricorn", "aquarius", "pisces")
MOON_PHASES = {"new": 0.0, "first_quarter": 90.0, "full": 180.0, "last_quarter": 270.0}   (read-only mapping)
ASPECT_ANGLES = {"conjunction": 0.0, "sextile": 60.0, "square": 90.0, "trine": 120.0, "opposition": 180.0}
ECLIPSE_TYPES = ("penumbral", "partial", "total")
RETROGRADE_SUBTYPES = ("start", "end")
SUBTYPES = {kind: tuple of allowed subtypes}
SUPPORTED_BODIES = ("sun", "moon", "mercury", "venus", "mars", "jupiter", "saturn", "uranus", "neptune", "pluto")
DEFAULT_PAIRS = (("jupiter", "venus"), ("mars", "saturn"), ("jupiter", "saturn"))   # fixed before any backtest
DEFAULT_ORB_DEG = 3.0
```

Internal tuning constants (named, documented, and fixed; never tuned on market results):

```
GRID_ANCHOR_TT_JD = 2451545.0     # J2000.0 TT
GRID_STEP_DAYS = 0.25
SEARCH_PAD_DAYS = 1.0
REFINE_BISECTIONS = 12            # bracket 6 h / 4096 = 5.27 s, then one secant step
RATE_HALF_WINDOW_DAYS = 1 / 24    # ±1 h central difference (Req 11.13)
COVERAGE_MARGIN_DAYS = 7.0        # was 2.0; see "What makes this hard", item 7
ECLIPSE_BLOCK_DAYS = 360.0
ECLIPSE_BLOCK_MARGIN_DAYS = 20.0
WINDOW_WALK_CHUNK_STEPS = 4       # first walk chunk; doubles each round (was a fixed 64); speed only
DETAIL_FLOAT_DECIMALS = 6
```

### Event id (Req 10)

Format: `<kind>:<subtype>:<body1>[+<body2>]:<YYYYMMDDTHHMMSSZ>`, for example
`moon_phase:new:moon+sun:20240408T182100Z` or `aspect:conjunction:jupiter+saturn:20201221T...Z`.

- `make_event_id(kind, subtype, bodies, ts_utc) -> str` is public, so other modules and tests can build ids without
  re-implementing the format.
- `parse_event_id(s)` matches
  `^(?P<kind>[a-z_]+):(?P<subtype>[a-z_]+):(?P<b1>[a-z]+)(?:\+(?P<b2>[a-z]+))?:(?P<ts>\d{8}T\d{6}Z)$`. It then checks
  that kind, subtype and bodies are allowed and that two bodies are in alphabetical order. It parses `ts` with
  `datetime.strptime(..., "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)`. Any failure raises `ValueError` that
  quotes the input.
- Ids contain nothing but those four fields (Req 10.4). Uniqueness within a result (Req 10.3) holds because two events
  of the same kind, subtype and bodies cannot occur in the same second, and the final dedupe guarantees it anyway.

### `details` per kind

| Kind | `exact_angle` | `orb` | `details` keys |
|---|---|---|---|
| `moon_phase` | 0, 90, 180, 270 | 0.0 | `moon_lon_deg`, `sun_lon_deg` |
| `moon_sign_ingress`, `sun_ingress` | 0, 30, ..., 330 | 0.0 | `sign_index` (int 0–11), `from_sign` (str) |
| `mercury_retrograde` | Mercury longitude at the station | 0.0 | `sign` (str, the sign Mercury stations in) |
| `aspect` | 0, 60, 90, 120, 180 | 0.0 | `orb_allowance` (float), `enter_utc`, `leave_utc` (str `YYYY-MM-DDTHH:MM:SSZ`, truncated), `crossing_deg` (float, signed target 0–300), `window_clipped` (int 0/1) |
| `lunar_eclipse` | 180.0 | circular \|elongation(ts_utc) − 180\| | `umbral_magnitude`, `penumbral_magnitude` (float), if Skyfield 1.55's `details` provides them |

Floats in `details` are rounded as above. The `aspect` keys required by Req 8.6 are `orb_allowance`, `enter_utc` and
`leave_utc`; the others are additions for the wheel and the séance.

## Public API

```python
def detect(ephemeris: SpiceKernel, t0: datetime, t1: datetime, *,
           pairs: Iterable[Sequence[str]] = DEFAULT_PAIRS,
           orb: float = DEFAULT_ORB_DEG) -> list[SkyEvent]
def coverage(ephemeris: SpiceKernel) -> tuple[datetime, datetime]
def moon_phase_angle(ephemeris: SpiceKernel, t: datetime) -> float
def is_retrograde(ephemeris: SpiceKernel, t: datetime) -> bool
def ecliptic_longitude(ephemeris: SpiceKernel, body: str, t: datetime) -> float
def aspect_orb(lon_a: float, lon_b: float, aspect_angle: float) -> float
def make_event_id(kind: str, subtype: str, bodies: tuple[str, ...], ts_utc: datetime) -> str
def parse_event_id(event_id: str) -> tuple[str, str, tuple[str, ...], datetime]
```

`ecliptic_longitude` is not named in the requirements. It is added because the property tests (Req 11.5, 11.9,
11.13, 11.14) need the longitude of one body at one instant, and because `rules` (answer to the open question below),
`machine` features and the act-1 wheel snapshots need the same thing. It uses the same `_apparent_lon` as `detect`.

The single-instant functions validate `t` the same way as `detect` (aware, zero offset, inside coverage) and raise
`ValueError` otherwise.

`ecliptic_longitudes(ephemeris, body, times: Sequence[datetime]) -> numpy.ndarray` was added later for the `rules`
spec (rules design, "Addition to the sky-events API"). It is additive and changes no existing function: the
vectorised form of `ecliptic_longitude` through the same `_lons_at_x`, each element validated like `t` (coverage
computed once per call), returned as a read-only float array. Measured on adding it: agreement with the scalar
function within about 1e-12 deg, not bit-equal; `rules` computes it in fixed one-year blocks so the value at an
instant never depends on the requested span.

## Algorithms per event kind

All searches use the padded anchored grid and `_refine` from the pipeline above. `wrap180(x)` maps to `(-180, 180]`.

### Moon phases (Req 5)

- `elong(x) = _norm360(lon_moon - lon_sun)`. `moon_phase_angle` returns this value at one instant.
- Quadrant `q = floor(elong / 90)`, in 0..3. A cell is a crossing where `q(hi) != q(lo)`. The implementation asserts
  `q(hi) == (q(lo) + 1) % 4`; the elongation only increases, so anything else is an internal error.
- Target `T = 90 * q(hi)`; refine `g = wrap180(elong - T)`. The wrap from 359.x to 0 is the `new` crossing, handled by
  `wrap180`.
- Subtype from `T`: 0 `new`, 90 `first_quarter`, 180 `full`, 270 `last_quarter`. Only these four targets exist, so no
  intermediate phases are emitted (Req 5.4). Cyclic order (Req 5.5) follows from monotonic elongation and the
  one-crossing-per-cell guarantee.
- Skyfield's `almanac.moon_phases(ephemeris)` with `find_discrete` uses the same definition with its own grid. The
  tests use it as an independent oracle (agreement within 1 s).

### Sign ingress (Req 6)

- Sign index `s = floor(lon / 30)`, clamped to 0..11. A cell is a crossing where `s` changes. Target `B = 30 * s(hi)`;
  refine `g = wrap180(lon - B)`. Subtype `SIGNS[s(hi)]`; `exact_angle = B`; `orb = 0.0`.
- Moon (Req 6.1): crossings must be forward (`s(hi) == (s(lo) + 1) % 12`). A backward crossing raises `RuntimeError`,
  because the geocentric Moon never moves backward and a backward crossing would mean a bug.
- Sun (Req 6.2): the same function and the same forward check. The geocentric Sun never moves backward.
- The 359.99→0 wrap gives `s` from 11 to 0, which is one crossing into `aries` (Req 6.5, 6.6). For the Sun this is the
  March equinox. `almanac.seasons` serves as a cross-check for the aries, cancer, libra and capricorn ingresses.

### Mercury retrograde stations (Req 7)

- `rate(x) = wrap180(lon_mercury(x + H) - lon_mercury(x - H)) / (2H)`, with `H = RATE_HALF_WINDOW_DAYS`, in °/day.
- A cell is a station where `rate >= 0` changes truth value. Refine on `rate`. Subtype `start` for a change from
  `>= 0` to `< 0`, `end` for the reverse.
- `exact_angle` = Mercury's longitude at the refined root; `details["sign"]` = its sign.
- `is_retrograde(eph, t)` returns `rate(t) < 0`, computed with the same function on a one-element array.
- Ranges that start or end inside a retrograde emit only the stations inside (Req 7.4); nothing is synthesized at a
  boundary.

### Aspects (Req 8)

- For each canonical pair `(a, b)` with `a < b`: `D = _norm360(lon_a - lon_b)`.
- For each target `T` in `(0, 60, 90, 120, 180, 240, 270, 300)`: `g_T = wrap180(D - T)`. A cell is a crossing if
  `(g_T >= 0)` differs between its ends and both `|g_T| < 45`. Refine on `g_T`.
- Subtype from `T`: 0 conjunction, 60/300 sextile, 90/270 square, 120/240 trine, 180 opposition. `exact_angle` = the
  aspect angle; `orb = 0.0`; `bodies = (a, b)`.
- Orb window: see "What makes this hard", item 5. Within `orb < 30°` the windows of different targets cannot overlap
  (neighbouring targets are 30° apart), and `|g_T|` equals `aspect_orb(lon_a, lon_b, angle)` inside the window.
- An approach that comes within the orb but turns back before the exact angle has no sign change and gives no event
  (Req 8.7). For example, Venus never gets more than about 47° from the Sun, so `("sun", "venus")` only ever gives
  conjunctions.
- Each crossing of the same angle during retrograde motion is its own event (Req 8.8).
- `pairs=()` skips this whole step; all other kinds are unaffected (Req 8.12).
- `aspect_orb(a, b, angle)`: validate that `a` and `b` are finite and that `angle` is one of `ASPECT_ANGLES`'
  values; `a', b' = _norm360(a), _norm360(b)`; `lo, hi = sorted((a', b'))`; `d = hi - lo` (in `[0, 360)`);
  `sep = min(d, 360 - d)`; return `abs(sep - angle)`. Symmetric by construction; in `[0, 180]`.

### Lunar eclipses (Req 9)

- Blocks: for each block `j` whose span `[A + 360 j, A + 360 (j + 1))` (TT days from the anchor `A`) meets the padded
  range, call
  `eclipselib.lunar_eclipses(_TS.tt_jd(A, lo_j), _TS.tt_jd(A, hi_j), ephemeris)` with
  `lo_j = 360 j - 20`, `hi_j = 360 (j + 1) + 20`, both clipped to the coverage span. Keep results with
  `360 j <= x < 360 (j + 1)`.
- `subtype = ECLIPSE_TYPES[y]`, `bodies = ("moon", "sun")`, `exact_angle = 180.0`,
  `orb = circular |moon_phase_angle(ts_utc) - 180|`.
- No solar eclipse code, constant or text exists anywhere in the module (Req 9.4).

## Error handling

| Condition | Error | Message contains |
|---|---|---|
| `t0` or `t1` not a `datetime` | `TypeError` | argument name, received type |
| `t0` or `t1` naive | `ValueError` | argument name, "timezone-aware UTC datetime required" |
| aware, non-zero offset | `ValueError` | argument name, offset, "must be UTC" |
| `t0 >= t1` | `ValueError` | both values, ISO format |
| outside coverage | `ValueError` | requested range and coverage, ISO format |
| pair not a 2-sequence of str, unknown body (names are case-sensitive and lowercase), same body twice | `ValueError` | `repr` of the bad entry and the supported bodies |
| orb not a finite real in `(0, 30)` (also bools, strings, NaN) | `ValueError` | "orb must be > 0 and < 30 degrees", the value |
| `aspect_orb` non-finite longitude or unknown angle | `ValueError` | the value, the allowed angles |
| malformed event id | `ValueError` | the input string |
| internal invariant broken (backward Moon or Sun ingress, unexpected quadrant step, retrograde alternation broken) | `RuntimeError` | which invariant, the time |

Validation raises before any position is computed (Req 3.6). Skyfield's `EphemerisRangeError` cannot escape from a
validated call, because the coverage margin keeps every evaluation inside the kernel. If it did escape, that would be
a design bug, and it is left unwrapped so the cause stays visible.

`detect` does not mutate its arguments (Req 2.9): `pairs` is read into a new tuple; datetimes are immutable. jplephem
loads segment coefficients lazily through the already-open memory map on first use. That is an internal cache of the
passed-in object, not a semantic change, and no file is opened by `detect`.

### sky_ephemeris error handling (Req 12)

- `EphemerisError(RuntimeError)`, raised for a failed download or integrity check, with the URL and the cache path in
  the message (Req 12.6). The temporary file is deleted in a `finally`-style cleanup.
- An existing `de421.bsp` that fails the integrity check raises `EphemerisError` and asks the user to delete it. It is
  never deleted or replaced silently.
- A `cache_dir` that resolves inside the repository's `src/`, `data/sample/`, `web/` or `.kiro/` raises `ValueError`
  (Req 12.8).

## sky_ephemeris design (Req 12)

```python
DE421_URL = "https://ssd.jpl.nasa.gov/ftp/eph/planets/bsp/de421.bsp"
DE421_FILENAME = "de421.bsp"
EXPECTED_SIZE_BYTES = 16_788_480        # to be confirmed against the real file in task 13
SIZE_TOLERANCE = 0.05
CACHE_ENV_VAR = "ASTRAL_AUTOPSY_CACHE"

def resolve_cache_dir(cache_dir: Path | None = None) -> Path
def load_ephemeris(cache_dir: Path | None = None) -> SpiceKernel
def _download(url: str, dest: Path) -> None      # urllib.request.urlopen(url, timeout=60), streamed, no headers
def _verify(path: Path) -> None                  # size within 5 %, load_file() succeeds, required segments present
```

- Resolution order (Req 12.7): argument, then `$ASTRAL_AUTOPSY_CACHE`, then `Path.home() / ".cache" / "astral_autopsy"`.
- Existing file: `_verify`, then `skyfield.api.load_file(path)`. No network (Req 12.2).
- Missing file: create the directory; write to a `tempfile.NamedTemporaryFile(dir=cache, prefix="de421.",
  suffix=".part", delete=False)`; `_download`; `_verify(temp)` (load, check segments for earth, moon, sun, mercury,
  venus, and the barycenters 4–9; close the kernel); `os.replace(temp, final)`, which is atomic on one filesystem;
  load and return (Req 12.3, 12.4, 12.5).
- `logging.getLogger(__name__).info(...)` when a download starts and finishes. No `print` (Req 12.10).
- Only `DE421_URL`; the request carries no credentials, tokens or custom auth headers (Req 12.9).
- `.gitignore` already contains `*.bsp` and does not exclude `.kiro/` (Req 12.8); a test pins both facts.
- Concurrent first-run downloads from two processes are not locked against each other. Each uses its own temp file and
  `os.replace` is atomic, so the worst case is a duplicate download.

## Testing strategy

### Layers

1. **Pure tests (no ephemeris, always run).** `aspect_orb` properties, id format and parse round-trip, `SkyEvent`
   invariants, `_norm360`/`wrap180` edge cases, and the root-finding core (`_refine`, grid cells) on synthetic
   functions with known roots. The anchoring property ("same root from any padded range, bit for bit") is tested
   here on cheap synthetic functions with Hypothesis default settings. Validation tests use a **stub ephemeris**: an
   object with only `.spk.segments` carrying `start_jd` and `end_jd`. Validation must raise before any position is
   computed, and the stub cannot compute positions, so a passing test also proves Req 3.6.
2. **Ephemeris property tests.** `@settings(max_examples <= 20, deadline=None)`, ranges at most 90 days (Req 14.1,
   14.2). Tests that are not about aspects pass `pairs=()` to save time.
3. **Fixed reference tests (reality checks).** Published almanac values with stated tolerances, listed below.
4. **Independent cross-checks** against Skyfield's own `almanac.moon_phases` and `almanac.seasons` (a different grid
   and search code over the same ephemeris).
5. **Full-range fixed tests**: one session-scoped `detect` over 2020-01-01..2027-02-01 with the default pairs. It is
   timed (Req 13.1) and reused for cadence (Req 11.15), eclipse lists, stations and references, so the expensive call
   runs once.
6. **Static guard tests**: an AST scan of `sky.py` for forbidden imports (pandas, plotly, pyswisseph, project
   modules, `random`, `numpy.random`) and forbidden names (`datetime.now`, `utcnow`, `date.today`, `time.time`), and
   a scan for exchange/API-key strings (Req 2.4, 2.5, 4.6, 13.2–13.4).
7. **sky_ephemeris tests** with a monkeypatched `_download` and a fake `urlopen`. Valid-file cases symlink the cached
   real `de421.bsp` into `tmp_path`.

### Test infrastructure (`tests/conftest.py`)

- Session fixture `ephemeris`: path = `$ASTRAL_AUTOPSY_CACHE/de421.bsp`, else `~/.cache/astral_autopsy/de421.bsp`.
  If the file is missing it calls `pytest.skip(...)` with the path and how to provision it. It loads with
  `skyfield.api.load_file` and never downloads (Req 12.12, 14.6).
- An autouse fixture blocks the network: `socket.socket.connect` and `socket.create_connection` raise. Any accidental
  download fails loudly.
- Hypothesis profiles: `default` with `derandomize=True`, so test runs are deterministic as the steering requires;
  `explore` with random seeds, selected with `HYPOTHESIS_PROFILE=explore`, for occasional wider searches. Pure tests
  keep the default `max_examples` (Req 14.3).
- Strategies: `utc_datetimes` drawn across the whole coverage (bounds read from `coverage(ephemeris)`), durations
  from 1 s to 90 days, and pair lists of up to 3 distinct-body pairs drawn from `SUPPORTED_BODIES`, weighted so that
  Moon pairs appear often (they produce events in short ranges).

### Fixed reference values (astronomy only)

| Check | Reference | Tolerance |
|---|---|---|
| New moon | 2024-04-08 18:21 UTC | ±3 min |
| Mercury station retrograde | 2024-04-01 22:14 UTC | ±5 min |
| Mercury station direct | 2024-04-25 12:54 UTC | ±5 min |
| Total lunar eclipse, greatest | 2025-03-14 06:58 UTC | ±3 min |
| Total lunar eclipse, greatest | 2025-09-07 18:11 UTC | ±3 min |
| March equinox (`sun_ingress` `aries`) | 2024-03-20 03:06 UTC | ±2 min |
| Mercury retrogrades 2020 (dates) | start/end 02-17/03-10, 06-18/07-12, 10-14/11-03 | same UTC date ±1 day |
| Lunar eclipses 2020–2023 (date, type) | 2020-01-10, 2020-06-05, 2020-07-05, 2020-11-30 penumbral; 2021-05-26 total; 2021-11-19 partial; 2022-05-16 total; 2022-11-08 total; 2023-05-05 penumbral; 2023-10-28 partial | exact list, date ±0 |
| Jupiter–Saturn great conjunction | 2020-12-21 (UTC date), the only one in 2019–2022 | date |

Station times are poorly conditioned: the rate is near zero, so a tiny longitude difference between ephemerides moves
the instant by tens of seconds. That is why the station tolerance is wider. Published almanacs round to the minute.
The 2020 Mercury dates and the 2020–2023 eclipse list are from memory and must be checked against a published table
(NASA eclipse catalogue, an ephemeris table) before they are encoded in tests (task notes say so). If the code
disagrees with a checked reference, the code is investigated; the reference is not adjusted.

### Test budget (Req 14)

Starting values, estimated at 0.2–0.5 s per 90-day `detect`. Task 14 measures with `pytest --durations=25` and lowers
example counts if the suite exceeds 2 minutes. Counts may go down, never above 20.

| Group | Examples | detect calls per example | Estimated |
|---|---|---|---|
| single-detect properties (11.1–11.3, 11.5, 11.9, 11.11, 11.12, 11.14, 11.18, 11.19) | 15 each | 1 | about 40 s |
| multi-detect properties (11.8, 11.10, 11.16, 11.17, 10.2) | 10 each | 2–3 | about 30 s |
| single-instant properties (11.4, 11.13) | 20 each | 0 (cheap) | about 2 s |
| full-range fixture + fixed tests | 1 | 1 | about 5–10 s |
| cross-process determinism | 1 subprocess | 1 | about 3 s |
| pure tests | Hypothesis default | 0 | about 3 s |

## Correctness properties

Each Req 11 criterion maps to a named test in `tests/test_sky.py`. "Eph" = needs `de421.bsp`, so it is skipped with
an explicit reason when the file is absent.

| Criterion | Test | Eph | Notes |
|---|---|---|---|
| 11.1 Sorted | `test_prop_sorted` | yes | checks `(ts_utc, kind, subtype, bodies)` is non-decreasing |
| 11.2 Duplicate-free | `test_prop_no_duplicates` | yes | ids unique and no two events equal |
| 11.3 In range | `test_prop_in_range` | yes | `t0 <= ts_utc < t1`, with microsecond `t0`/`t1` |
| 11.4 Phase angle in [0, 360) | `test_prop_moon_phase_angle_in_range` (instants), `test_prop_moon_phase_exact_angles` (events) | yes | pure companion `test_prop_norm360_half_open` covers the 360.0 rounding edge without the ephemeris |
| 11.5 Phase matches sky | `test_prop_moon_phase_matches_sky` | yes | circular difference at most 0.05° at `ts_utc` |
| 11.6 Orb symmetry | `test_prop_aspect_orb_symmetric` | no | exact equality; default Hypothesis settings |
| 11.7 Orb bounds | `test_prop_aspect_orb_bounds_and_periodic` | no | `[0, 180]` exactly; shift by `360 k` (k in −10..10) equal within 1e-9° (see item 9) |
| 11.8 Pair-order independence | `test_prop_aspect_pair_order_independent` | yes | `[(A, B)]` against `[(B, A)]`, equal events |
| 11.9 Aspect accuracy | `test_prop_aspect_accuracy` | yes | `aspect_orb` at `ts_utc` at most 0.05°; `enter_utc <= ts_utc <= leave_utc`. Fixed companion `test_aspect_accuracy_moon_pairs` makes sure it is not vacuous |
| 11.10 Orb monotonicity | `test_prop_orb_monotonic` | yes | same ids for `o1 <= o2`; window for `o1` nested in window for `o2` |
| 11.11 Retrograde vs daily change | `test_prop_retrograde_matches_daily_change`; fixed `test_retrograde_matches_daily_change_full_range` | yes | daily change at 00:00 UTC with wrap; days containing a station excluded |
| 11.12 Alternation | `test_prop_retrograde_alternates` | yes | also checked on the full range |
| 11.13 `is_retrograde` vs central difference | `test_prop_is_retrograde_matches_central_difference`; fixed `test_is_retrograde_near_stations` | yes | the fixed test probes ±1 min, ±10 min and ±1 day around each 2020 station |
| 11.14 Ingress boundaries | `test_prop_ingress_boundaries` | yes | at most 0.05° at `ts_utc`; 1 h earlier lies in the preceding sign |
| 11.15 Sun ingress cadence | `test_sun_ingress_cadence_full_range` | yes | fixed range longer than 366 days (Req 14.5) |
| 11.16 Determinism | `test_prop_determinism_in_process`; fixed `test_determinism_across_processes` | yes | the subprocess runs `detect` on a fixed range and prints JSON; compared field by field |
| 11.17 Range additivity | `test_prop_range_additivity` | yes | asserts id equality (the requirement) and full-event equality (the stricter design claim) |
| 11.18 Id stability | `test_prop_event_id_roundtrip` (eph), `test_prop_parse_event_id_roundtrip_pure`, `test_parse_event_id_rejects_malformed` | mixed | pure tests build synthetic ids |
| 11.19 UTC only | `test_prop_utc_only` | yes | `utcoffset() == timedelta(0)` and `microsecond == 0` |
| 11.20 Input rejection | `test_prop_rejects_bad_ranges` | no | stub ephemeris; `t0 >= t1` and out-of-coverage ranges raise `ValueError` |

Other requirement tests (not Req 11) are listed in `tasks.md` next to the task that implements them.

## Answer to the open question: state windows already open at `t0`

**Recommendation: `rules` derives every state, including the state at `t0`, only from events, by calling `detect`
with a fixed warm-up before `t0`. It then cross-checks the state at `t0` against the single-instant functions and
raises if they disagree.**

Reasons:

- Every signal must carry a `reason_event_id`. A state open at `t0` needs the id of the event that opened it (the
  last new moon, the last station-retrograde). Single-instant functions (`is_retrograde`, `moon_phase_angle`) give
  the state but no event, so on their own they cannot produce a traceable signal.
- One code path (replaying events) is easier to keep consistent than two (instant functions at `t0`, events after
  `t0`) that may disagree within the root-finding epsilon of a boundary.
- Range additivity (Req 11.17) and id stability (Req 10.2) guarantee that the events from `detect(t0 - W, t1)` are
  identical to those of any other range over the same span. The warm-up therefore changes nothing after `t0`.
- Using sky events dated after day `t` is not a look-ahead leak. The ephemeris predicts them in advance. Look-ahead
  rules concern market data, and `engine` enforces those.

Proposed contract for the `rules` design:

- `WARMUP_DAYS = 400`, a fixed constant. That covers the longest gap between Mercury stations (about 4 months), a
  synodic month, a full solar year of ingresses, and the 3° windows of the default pairs, which last at most a few
  months, or up to about a year for a triple pass.
- At `t0`, `rules` checks its derived state against the instant functions: `is_retrograde`, the quadrant from
  `moon_phase_angle`, the sign from `ecliptic_longitude`, and in-orb status from `aspect_orb` on two
  `ecliptic_longitude` values. If they disagree, it raises an error that tells the user to raise the warm-up. This
  catches large user-chosen orbs (up to 29.99°), whose windows can last longer than the warm-up.
- For "in orb" aspect states, several exact crossings can share one window (shared `enter_utc` and `leave_utc`), so
  `rules` should key windows by `(bodies, subtype, enter_utc, leave_utc)` and take the first crossing's id as the
  reason.

## Unverified API assumptions (verified in task 4 before use)

- `skyfield.api.load.timescale(builtin=True)` does no network or file writes.
- `Timescale.tt_jd(jd, fraction)` accepts arrays for the fraction.
- `ephemeris.spk.segments[i].start_jd` and `.end_jd` exist and are TDB Julian dates.
- `frame_latlon(ecliptic_frame)` on an `Apparent` position returns longitude in `[0, 360]` degrees (360.0 possible,
  hence `_norm360`).
- `eclipselib.lunar_eclipses(start, end, eph)` returns `(Time, int array, dict of arrays)`, with codes matching
  `LUNAR_ECLIPSES`, and the `details` key names.
- `Time.utc_datetime()` returns `tzinfo` with zero offset and microsecond resolution.
- de421's real file size (16,788,480 bytes assumed) and span (about 1899-07-29 to 2053-10-09).

If any of these turns out false, the design note in this file is updated before code relies on it.

**Verified in task 4.1 (Skyfield 1.55, jplephem 2.24, numpy 2.5.5), REPL checks, no scratch files kept:**

- `load.timescale(builtin=True)` created no file in the working directory and used no network (tests block sockets).
  Its bundled leap-second table ends with 2017-01-01 (JD 2457754.5); TT − UTC on 2027-02-01 is 69.184 s.
- `Timescale.tt_jd(jd, fraction)` accepts an array fraction (via `_normalize_jd_and_fraction`).
- `ephemeris.spk.segments[i].start_jd` / `.end_jd` exist (TDB). de421: all 15 segments span TDB JD 2414864.5 to
  2471184.5, which is 1899-07-28 23:59:18 UTC to 2053-10-08 23:58:51 UTC. With the 2-day margin, `coverage` returns
  1899-07-30 23:59:18 to 2053-10-06 23:58:50 UTC (the "about" dates above were off by one or two days).
- `frame_latlon(ecliptic_frame)` returns longitude in degrees from `arctan2 % tau`; `numpy.mod(-1e-14, 360.0)`
  returns exactly 360.0, so `_norm360` is needed. `frame_latlon(ecliptic_frame)` agrees with
  `ecliptic_latlon(epoch="date")` within 1e-9° (test).
- `eclipselib.lunar_eclipses(start, end, eph)` returns `(Time, int array, dict)`; codes index
  `LUNAR_ECLIPSES = ['Penumbral', 'Partial', 'Total']`; `details` keys are `closest_approach_radians`,
  `moon_radius_radians`, `penumbra_radius_radians`, `umbra_radius_radians`, `umbral_magnitude`,
  `penumbral_magnitude`. 2025: greatest eclipse 2025-03-14 06:58:45 and 2025-09-07 18:11:47 UTC, both code 2.
- `Time.utc_datetime()` returns `tzinfo=timezone.utc`. It first rounds to the nearest microsecond
  (`_utc_tuple(0.5e-6)`), then `sky` truncates to the second. So `ts_utc` is "round to 1 µs, then truncate"; the
  difference from pure truncation is at most 0.5 µs and is deterministic for a given root float.
- `Time.whole` and `Time.tt_fraction` exist; `_x_from_datetime` uses `(whole - GRID_ANCHOR_TT_JD) + tt_fraction`.
- de421 size: 16,788,480 bytes (file pre-provisioned by the orchestrator, see tasks.md 1.6).

## Possible later improvements (not in scope)

- A turning-point check on planet–planet `D` to catch double crossings inside one 6 h cell (item 3).
- Locking concurrent first-run downloads.

## Implementation notes and deviations (tasks 9–15)

- **Window walk (item 5).** The walk starts with a 4-step chunk and doubles it each round instead of fixed 64-step
  chunks. The result depends only on the first grid sample outside the orb, so chunking changes speed, never values.
  This keeps very long windows cheap: Neptune–Pluto with a 29.99° orb has a window from 1917 to the end of the kernel
  coverage. A sample counts as outside when `|g_T| >= orb` (the design said `>`), so the inside endpoint always has
  `h < 0` and the bracket always has a sign change. All enter and leave edges of a pair are refined in one batch.
- **Clipped windows.** When the walk reaches the coverage limit first, the edge is the last grid sample inside the orb
  (not refined) and `window_clipped = 1`. Only reachable within months of 1899 or 2053, or with very large orbs.
- **Shared windows of a multiple pass.** Two crossings in one window get the same edges whenever each edge bracket
  is a pair of grid samples. If the window edge falls in the same 6 h cell as the last crossing (only possible for
  orbs below about 0.9° for planet pairs), that crossing's bracket starts at the root and the edges can differ by
  less than one cell. Not handled.
- **Mars–Saturn square triple pass.** The design said 2020-08-24, 2020-09-29 and 2021-01-23 from memory. An hourly
  brute-force scan of raw Skyfield longitudes in the test gives 2020-08-24, 2020-09-29 and **2021-01-13** (D = 90°
  each time). The first two share one 3° window (2020-08-15 to 2020-10-09); the third has its own.
- **Eclipse orb** is computed from the elongation at the truncated `ts_utc`, rounded to 6 decimals.
- **sky_ephemeris `_verify`** opens the temporary file with `skyfield.jpllib.SpiceKernel(path)` because
  `load_file()` dispatches on the file extension and rejects `.part`. It checks the NAIF targets 1–10, 199, 299, 301
  and 399, then closes the kernel.
