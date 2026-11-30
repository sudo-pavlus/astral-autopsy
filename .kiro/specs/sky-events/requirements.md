# Requirements Document: sky-events

## Introduction

Astral Autopsy is an entertainment and educational project. It is **not financial advice**. There is no scientific evidence that astrology predicts returns. The literature reports small, contested lunar-phase and Mercury-retrograde effects in equities, usually explained by investor beliefs and not by causation, and crypto evidence is weak. The project is **paper trading only**: no exchange accounts, no API keys, no order endpoints.

The sky-events feature is the astronomy part of the app. It turns the NASA JPL ephemeris (Skyfield with `de421.bsp`) into a time-ordered list of discrete, named sky events. The `rules` module derives its state windows from these events (for example "between a new moon and the next full moon"), and the `machine` module derives its sky features from them. It answers one question: "What happened in the sky between `t0` and `t1`?"

All of this runs offline in the Python lab. Its results reach the static site only through the exported JSON; the browser never computes sky positions.

The feature provides:

- the `SkyEvent` data model, with a stable unique id that downstream modules store as `reason_event_id`;
- `detect(ephemeris, t0, t1) -> list[SkyEvent]`, which is pure and deterministic;
- six event kinds: `moon_phase`, `moon_sign_ingress`, `mercury_retrograde`, `aspect`, `lunar_eclipse`, `sun_ingress`;
- ephemeris loading with a local cache for `de421.bsp`, in the separate sky_ephemeris module so that `sky.py` stays pure;
- input validation;
- a test budget that keeps the sky test suite fast.

All positions are geocentric, tropical ecliptic (of date), and all timestamps are UTC.

Out of scope:

- Solar eclipse detection. No requirement in this document claims or implies it.
- Houses, ascendants, natal charts, sidereal zodiacs, and heliocentric positions.
- Interpreting events as trading signals (the `rules` spec), trading, and narration.
- Any claim that an event predicts price movement.

## Glossary

- **sky_events module**: The `astral_autopsy.sky` module (`src/astral_autopsy/sky.py`) and the types it exports. The module name in the structure steering is `sky`. Requirements refer to it as "the sky_events module".
- **sky_ephemeris module**: The `astral_autopsy.sky_ephemeris` module (`src/astral_autopsy/sky_ephemeris.py`). It loads and caches `de421.bsp` and is the only part of this feature that performs file or network I/O. The sky_events module does not import it; callers pass the loaded Ephemeris in.
- **Ephemeris**: A loaded Skyfield kernel (`de421.bsp`) that gives body positions for a bounded time span.
- **Ephemeris coverage**: The closed time span `[coverage_start_utc, coverage_end_utc]` for which the loaded Ephemeris can compute positions.
- **SkyEvent**: An immutable record of one detected event: `event_id`, `ts_utc`, `kind`, `subtype`, `bodies`, `exact_angle`, `orb`, and `details`.
- **Event kind**: One of the fixed strings `moon_phase`, `moon_sign_ingress`, `mercury_retrograde`, `aspect`, `lunar_eclipse`, `sun_ingress`.
- **Subtype**: A fixed string that refines the kind (for example `full` for `moon_phase`, `start` for `mercury_retrograde`).
- **Event id** (`event_id`): A deterministic string that identifies one event. Other modules store it as `reason_event_id`.
- **Ecliptic longitude**: Geocentric apparent longitude of a body along the ecliptic of date (tropical), in degrees in `[0, 360)`.
- **Elongation**: Moon ecliptic longitude minus Sun ecliptic longitude, modulo 360, in degrees in `[0, 360)`. This is the "phase angle" of the Moon.
- **Principal phase**: One of new moon (0°), first quarter (90°), full moon (180°), last quarter (270°).
- **Sign**: One of the 12 tropical 30° zodiac segments, starting with Aries at 0°.
- **Ingress**: The moment a body's ecliptic longitude crosses a multiple of 30°, moving into a new Sign.
- **Station**: The moment a body's ecliptic longitude stops changing direction, at which the daily longitude change changes sign.
- **Retrograde**: The interval between a station-retrograde and the next station-direct, during which ecliptic longitude decreases.
- **Daily longitude change**: Ecliptic longitude at 00:00 UTC of day `d+1` minus that at 00:00 UTC of day `d`, wrapped to `(-180, 180]` degrees.
- **Separation**: The smallest angle between the ecliptic longitudes of two bodies, in `[0, 180]` degrees. It is symmetric in the two bodies.
- **Aspect angle**: One of 0°, 60°, 90°, 120°, 180°.
- **Orb**: The absolute difference between a Separation and an Aspect angle, in degrees.
- **Orb allowance**: The maximum Orb, in degrees, within which a pair counts as being in aspect. Default 3°.
- **Pair list**: The configured list of unordered planet pairs checked for aspects.
- **Time range**: The half-open UTC interval `[t0, t1)` passed to `detect`.
- **Ephemeris cache**: A local directory that holds the downloaded `de421.bsp`. It is never committed.

## Requirements

### Requirement 1: SkyEvent data model

**User Story:** As a rules author, I want every sky event to have the same typed shape and a stable id, so that a signal can point back to the exact event that caused it.

#### Acceptance Criteria

1. THE sky_events module SHALL define `SkyEvent` as an immutable (frozen) dataclass with the fields `event_id: str`, `ts_utc: datetime`, `kind: str`, `subtype: str`, `bodies: tuple[str, ...]`, `exact_angle: float`, `orb: float`, and `details: Mapping[str, str | float | int]`.
2. THE sky_events module SHALL set `ts_utc` on every SkyEvent to a timezone-aware `datetime` whose offset is UTC.
3. THE sky_events module SHALL set `kind` on every SkyEvent to exactly one of `moon_phase`, `moon_sign_ingress`, `mercury_retrograde`, `aspect`, `lunar_eclipse`, `sun_ingress`.
4. THE sky_events module SHALL set `bodies` to lowercase body names (for example `("moon", "sun")`), and for `aspect` events SHALL order the two names alphabetically.
5. THE sky_events module SHALL set `exact_angle` to the angle that defines the event, in degrees, and SHALL set `orb` to the deviation from that angle at `ts_utc` (0.0 for events detected at their exact moment).
6. THE sky_events module SHALL define the allowed `subtype` values as follows:
   - `moon_phase`: `new`, `first_quarter`, `full`, `last_quarter`;
   - `mercury_retrograde`: `start`, `end`;
   - `aspect`: `conjunction`, `sextile`, `square`, `trine`, `opposition`;
   - `lunar_eclipse`: `penumbral`, `partial`, `total`;
   - `moon_sign_ingress` and `sun_ingress`: the lowercase name of the Sign being entered (`aries` through `pisces`).
7. THE sky_events module SHALL expose the event kinds, subtypes, and aspect angles as module-level `UPPER_SNAKE` constants.

### Requirement 2: The detect function and its contract

**User Story:** As a pipeline author, I want a single pure function that returns every sky event in a time range, so that the CLI and the app can call it without knowing the astronomy.

#### Acceptance Criteria

1. THE sky_events module SHALL expose `detect(ephemeris, t0, t1, *, pairs=DEFAULT_PAIRS, orb=DEFAULT_ORB_DEG) -> list[SkyEvent]`.
2. WHEN `detect` is called with a valid Ephemeris and a valid Time range, THE sky_events module SHALL return every event of every kind defined in this document whose `ts_utc` lies in `[t0, t1)`.
3. THE sky_events module SHALL return the events sorted ascending by `ts_utc`, with ties broken by `(kind, subtype, bodies)`.
4. THE sky_events module SHALL NOT perform network access, file I/O, or reads of the wall clock inside `detect`.
5. THE sky_events module SHALL NOT use global random state inside `detect`.
6. WHEN the Time range contains no events, THE sky_events module SHALL return an empty list.
7. THE sky_events module SHALL accept `t0` and `t1` as timezone-aware UTC `datetime` values.
8. IF `t0` or `t1` is a naive `datetime`, THEN THE sky_events module SHALL raise `ValueError` that names the offending argument and states that UTC-aware datetimes are required.
9. THE sky_events module SHALL NOT mutate the Ephemeris or its arguments.

### Requirement 3: Input validation

**User Story:** As a user, I want clear errors for bad dates, so that I never get a silently empty or wrong result.

#### Acceptance Criteria

1. IF `t0` is not strictly earlier than `t1`, THEN THE sky_events module SHALL raise `ValueError` whose message contains both values.
2. IF `t0` is earlier than `coverage_start_utc` or `t1` is later than `coverage_end_utc`, THEN THE sky_events module SHALL raise `ValueError` whose message contains the requested range and the Ephemeris coverage.
3. THE sky_events module SHALL derive Ephemeris coverage from the loaded Ephemeris and SHALL NOT hard-code coverage dates.
4. IF an entry in the Pair list names a body that is unknown, or names the same body twice, THEN THE sky_events module SHALL raise `ValueError` that names the bad entry.
5. IF the Orb allowance is not greater than 0 and less than 30, THEN THE sky_events module SHALL raise `ValueError` that states the allowed range.
6. WHEN validation fails, THE sky_events module SHALL raise before computing any positions and SHALL return no partial result.
7. THE sky_events module SHALL validate arguments in the order: datetime awareness, `t0 < t1`, coverage, Pair list, Orb allowance.

### Requirement 4: Reference frame and time

**User Story:** As an astronomy student, I want the frame and time scale stated and fixed, so that I can check any event against another source.

#### Acceptance Criteria

1. THE sky_events module SHALL compute all body positions as geocentric apparent positions.
2. THE sky_events module SHALL express all longitudes in the tropical ecliptic frame of date, in degrees in `[0, 360)`.
3. THE sky_events module SHALL report all timestamps in UTC.
4. THE sky_events module SHALL locate exact event moments by root finding to within 1 minute of the true instant, as computed from the same Ephemeris.
5. THE sky_events module SHALL NOT use sidereal longitudes, heliocentric longitudes, or topocentric (observer-location) corrections.
6. THE sky_events module SHALL use only Skyfield and the `de421.bsp` Ephemeris for body positions, with `numpy` and the standard library for supporting math. It SHALL NOT import `pyswisseph`.

### Requirement 5: Moon phases

**User Story:** As a user exploring lunar rules, I want the four principal moon phases with exact times, so that I can write rules such as "sell at the full moon".

#### Acceptance Criteria

1. WHEN the Elongation reaches 0°, 90°, 180°, or 270° inside the Time range, THE sky_events module SHALL emit one `moon_phase` event with subtype `new`, `first_quarter`, `full`, or `last_quarter` respectively.
2. THE sky_events module SHALL set `bodies` to `("moon", "sun")` and `exact_angle` to the phase angle (0.0, 90.0, 180.0, or 270.0) on every `moon_phase` event.
3. THE sky_events module SHALL expose a function `moon_phase_angle(ephemeris, t) -> float` that returns the Elongation at time `t`.
4. THE sky_events module SHALL emit no `moon_phase` events for intermediate phases (crescent, gibbous).
5. WHILE the Time range spans at least one synodic month, THE sky_events module SHALL emit the four phases in cyclic order, `new`, `first_quarter`, `full`, `last_quarter`, with no phase skipped or repeated.

### Requirement 6: Moon and Sun sign ingress

**User Story:** As a user, I want the moments the Moon and Sun enter each zodiac sign, so that I can write rules that depend on the Moon's sign or on the season.

#### Acceptance Criteria

1. WHEN the Moon's ecliptic longitude crosses a multiple of 30° moving forward inside the Time range, THE sky_events module SHALL emit one `moon_sign_ingress` event whose subtype is the Sign being entered.
2. WHEN the Sun's ecliptic longitude crosses a multiple of 30° inside the Time range, THE sky_events module SHALL emit one `sun_ingress` event whose subtype is the Sign being entered.
3. THE sky_events module SHALL set `bodies` to `("moon",)` for `moon_sign_ingress` events and `("sun",)` for `sun_ingress` events.
4. THE sky_events module SHALL set `exact_angle` on ingress events to the longitude of the sign boundary (0, 30, ..., 330) and `orb` to 0.0.
5. THE sky_events module SHALL treat the wrap from 359.99…° to 0° as a crossing into `aries`, and SHALL emit exactly one event for it.
6. THE sky_events module SHALL emit `moon_sign_ingress` and `sun_ingress` for `aries` at the moment the Sun or Moon reaches 0° of longitude. For the Sun this is the March equinox.

### Requirement 7: Mercury retrograde stations

**User Story:** As a user exploring the "Mercury retrograde" rule, I want the start and end of each retrograde period, so that I can trade or stay flat during it.

#### Acceptance Criteria

1. WHEN Mercury's Daily longitude change changes from positive to negative inside the Time range, THE sky_events module SHALL emit one `mercury_retrograde` event with subtype `start` at the moment of the Station.
2. WHEN Mercury's Daily longitude change changes from negative to positive inside the Time range, THE sky_events module SHALL emit one `mercury_retrograde` event with subtype `end` at the moment of the Station.
3. THE sky_events module SHALL set `bodies` to `("mercury",)` on `mercury_retrograde` events, and `exact_angle` to Mercury's ecliptic longitude at the Station.
4. THE sky_events module SHALL emit `start` and `end` events in strict alternation within one result, in the order they occur in time. WHEN the Time range begins or ends inside a Retrograde, THE sky_events module SHALL emit only the stations that lie inside the range, and SHALL NOT synthesize a station at a range boundary.
5. THE sky_events module SHALL expose `is_retrograde(ephemeris, t) -> bool` that returns True exactly when Mercury's instantaneous ecliptic longitude is decreasing at `t`.
6. THE sky_events module SHALL handle the 360°→0° wrap when it computes longitude change, so that a wrap is never read as a retrograde.

### Requirement 8: Planetary aspects

**User Story:** As a user, I want aspects between planets I choose, with an orb I can set, so that I can test rules such as "Mars square Saturn".

#### Acceptance Criteria

1. THE sky_events module SHALL support the Aspect angles 0° (`conjunction`), 60° (`sextile`), 90° (`square`), 120° (`trine`), and 180° (`opposition`), and no others.
2. THE sky_events module SHALL accept a Pair list of unordered body-name pairs and an Orb allowance in degrees, with default Orb allowance `DEFAULT_ORB_DEG = 3.0`.
3. THE sky_events module SHALL define `DEFAULT_PAIRS` as a documented constant equal to exactly `(("jupiter", "venus"), ("mars", "saturn"), ("jupiter", "saturn"))`, in that order. This list is fixed before any backtest and SHALL NOT be changed on the basis of results.
4. THE sky_events module SHALL support the bodies `sun`, `moon`, `mercury`, `venus`, `mars`, `jupiter`, `saturn`, `uranus`, `neptune`, and `pluto`. For planets with satellites in `de421.bsp`, it SHALL use the planetary system barycenter.
5. WHEN the Separation of a pair equals an Aspect angle at a moment inside the Time range, THE sky_events module SHALL emit one `aspect` event at that moment, with `exact_angle` equal to the Aspect angle and `orb` equal to 0.0.
6. THE sky_events module SHALL record the Orb allowance used and the moments at which the pair entered and left the Orb allowance window around that exact moment, as `orb_allowance`, `enter_utc`, and `leave_utc` in `details`.
7. WHEN a pair's Orb stays within the Orb allowance but never reaches the exact Aspect angle (for example, a planet turns retrograde before it completes the aspect), THE sky_events module SHALL emit no `aspect` event for that approach.
8. WHEN a pair crosses the same Aspect angle more than once because of retrograde motion, THE sky_events module SHALL emit one event per exact crossing.
9. THE sky_events module SHALL set `bodies` to the two body names ordered alphabetically, whatever order the Pair list gave.
10. WHEN the Pair list contains the same pair twice, in either order, THE sky_events module SHALL emit each resulting event once.
11. THE sky_events module SHALL expose `aspect_orb(lon_a, lon_b, aspect_angle) -> float` that returns the Orb for two ecliptic longitudes.
12. WHEN the Pair list is empty, THE sky_events module SHALL emit no `aspect` events and SHALL still emit all other event kinds.

### Requirement 9: Lunar eclipses

**User Story:** As a user, I want lunar eclipses listed, so that I can write rules around them, and I do not want solar eclipses claimed.

#### Acceptance Criteria

1. WHEN a lunar eclipse has its greatest-eclipse moment inside the Time range, THE sky_events module SHALL emit one `lunar_eclipse` event at that moment, as determined by Skyfield's lunar eclipse search on the same Ephemeris.
2. THE sky_events module SHALL set subtype to `penumbral`, `partial`, or `total` as classified by that search.
3. THE sky_events module SHALL set `bodies` to `("moon", "sun")`, and `exact_angle` to 180.0.
4. THE sky_events module SHALL NOT detect, emit, or document solar eclipses, and no `SkyEvent.kind` value SHALL refer to a solar eclipse.
5. WHEN the same Time range also contains a full moon at the same time as an eclipse, THE sky_events module SHALL emit both the `moon_phase` event and the `lunar_eclipse` event as separate events.

### Requirement 10: Stable unique event ids

**User Story:** As a developer of `rules` and `seance`, I want an event id that never changes for the same event, so that a trade can be traced to its sky event across runs and machines.

#### Acceptance Criteria

1. THE sky_events module SHALL derive `event_id` only from `kind`, `subtype`, `bodies`, and `ts_utc` truncated to whole seconds, in the form `<kind>:<subtype>:<body1>[+<body2>]:<YYYYMMDDTHHMMSSZ>`.
2. THE sky_events module SHALL produce the same `event_id` for the same event whatever the Time range, the Pair list, the Orb allowance, or the call order.
3. THE sky_events module SHALL produce `event_id` values that are unique within one result.
4. THE sky_events module SHALL NOT include random values, counters, list positions, or hashes of memory addresses in `event_id`.
5. THE sky_events module SHALL expose `parse_event_id(event_id) -> tuple[str, str, tuple[str, ...], datetime]` that is the inverse of the id format, and SHALL raise `ValueError` for strings not in that format.
6. IF two detected events would produce the same `event_id`, THEN THE sky_events module SHALL keep one of them (see Requirement 11.2).

### Requirement 11: Correctness properties

**User Story:** As a maintainer, I want the key invariants stated as "for any input" rules, so that they become Hypothesis property tests that run offline against the sample ephemeris window.

Every criterion below quantifies over all valid inputs: any Time range `[t0, t1)` inside the Ephemeris coverage with `t0 < t1`, any valid Pair list, and any valid Orb allowance.

#### Acceptance Criteria

1. **Sorted.** FOR ANY Time range, THE sky_events module SHALL return a list whose `ts_utc` values are non-decreasing, with ties ordered by `(kind, subtype, bodies)`.
2. **Duplicate-free.** FOR ANY Time range, THE sky_events module SHALL return a list in which no two events share the same `event_id`, and no two events are equal.
3. **In range.** FOR ANY Time range, THE sky_events module SHALL return only events with `t0 <= ts_utc < t1`.
4. **Phase angle in [0, 360).** FOR ANY time `t` inside Ephemeris coverage, `moon_phase_angle(ephemeris, t)` SHALL return a value `x` with `0 <= x < 360`. FOR ANY Time range, every `moon_phase` event SHALL have `exact_angle` in `{0.0, 90.0, 180.0, 270.0}`.
5. **Phase matches the sky.** FOR ANY `moon_phase` event returned for any Time range, the Elongation at its `ts_utc` SHALL differ from its `exact_angle` by at most 0.05° (circular difference).
6. **Aspect orb symmetry.** FOR ANY two ecliptic longitudes `a`, `b` in `[0, 360)` and ANY Aspect angle, `aspect_orb(a, b, angle)` SHALL equal `aspect_orb(b, a, angle)`.
7. **Aspect orb bounds.** FOR ANY longitudes `a`, `b` and ANY Aspect angle, `aspect_orb(a, b, angle)` SHALL be in `[0, 180]`, and SHALL be unchanged when either longitude is shifted by a multiple of 360°.
8. **Aspect pair-order independence.** FOR ANY Time range and ANY pair `(A, B)`, `detect` with the Pair list `[(A, B)]` SHALL return the same `aspect` events as `detect` with the Pair list `[(B, A)]`.
9. **Aspect accuracy.** FOR ANY `aspect` event returned for any Time range and Orb allowance, the Orb of the pair at `ts_utc` SHALL be at most 0.05°, and `enter_utc <= ts_utc <= leave_utc`.
10. **Orb allowance monotonicity.** FOR ANY Time range and ANY orb allowances `o1 <= o2`, the `aspect` events returned for `o1` SHALL be the same events (same ids) as those returned for `o2`, and each event's `leave_utc - enter_utc` SHALL be no longer for `o1` than for `o2`.
11. **Retrograde consistent with longitude change.** FOR ANY Time range and ANY UTC day `d` fully inside it, Mercury's Daily longitude change on day `d` SHALL be negative when `d` lies strictly between a `mercury_retrograde` `start` event and the next `end` event that bound it, and SHALL be non-negative when `d` lies strictly between an `end` event and the next `start` event. Days that contain a station SHALL be excluded.
12. **Retrograde alternation.** FOR ANY Time range, the `mercury_retrograde` events SHALL alternate between `start` and `end`.
13. **`is_retrograde` agrees with the sign.** FOR ANY time `t` inside Ephemeris coverage, `is_retrograde(ephemeris, t)` SHALL equal `True` exactly when the central difference of Mercury's ecliptic longitude over `[t - 1h, t + 1h]` is negative.
14. **Ingress boundaries.** FOR ANY `moon_sign_ingress` or `sun_ingress` event returned for any Time range, the body's longitude at `ts_utc` SHALL differ from `exact_angle` by at most 0.05° (circular difference), and the longitude one hour earlier SHALL lie in the preceding Sign.
15. **Sun ingress cadence.** FOR ANY Time range of at least 366 days, THE sky_events module SHALL return at least 12 `sun_ingress` events per 365.25 days of range, with no two Sun ingress events less than 27 days apart.
16. **Determinism.** FOR ANY Time range, Pair list, and Orb allowance, two calls to `detect` with equal arguments SHALL return equal lists, with equal `event_id`, `ts_utc`, and `details`, whether the calls happen in the same process or in separate processes.
17. **Range additivity.** FOR ANY `t0 < tm < t1`, `detect(t0, tm) + detect(tm, t1)` SHALL equal `detect(t0, t1)` with respect to `event_id`, except that `aspect` events whose `enter_utc` or `leave_utc` crosses `tm` MAY differ in those two `details` fields only.
18. **Id stability.** FOR ANY event returned by `detect`, `parse_event_id(event.event_id)` SHALL return the event's `kind`, `subtype`, `bodies`, and `ts_utc` truncated to whole seconds.
19. **UTC only.** FOR ANY Time range, every returned `ts_utc` SHALL be timezone-aware with a zero UTC offset.
20. **Input rejection.** FOR ANY `t0 >= t1`, and FOR ANY range that reaches outside Ephemeris coverage, `detect` SHALL raise `ValueError` and SHALL return no events.

### Requirement 12: Ephemeris loading and local caching

**User Story:** As a first-time user, I want the ephemeris downloaded once and reused, so that the app works offline after the first run and the repository stays small.

#### Acceptance Criteria

1. THE sky_ephemeris module SHALL expose `load_ephemeris(cache_dir: Path | None = None)` that returns a loaded Ephemeris object for `de421.bsp`. The sky_ephemeris module is the only module of this feature that performs file or network I/O, and the sky_events module SHALL NOT import it.
2. WHEN `de421.bsp` exists in the Ephemeris cache and passes the integrity check, THE sky_ephemeris module SHALL load it and SHALL NOT use the network.
3. WHEN `de421.bsp` does not exist in the Ephemeris cache, THE sky_ephemeris module SHALL download it once from `https://ssd.jpl.nasa.gov/ftp/eph/planets/bsp/de421.bsp` and store it in the Ephemeris cache.
4. THE sky_ephemeris module SHALL download to a temporary file in the Ephemeris cache and move it into place only after the integrity check passes, so that an interrupted download never leaves a partial `de421.bsp`.
5. THE sky_ephemeris module SHALL verify integrity by checking that the file loads as a valid SPK kernel and that its size is within 5% of the expected 16.8 MB.
6. IF the download fails or the integrity check fails, THEN THE sky_ephemeris module SHALL delete the temporary file and raise an error whose message names the URL and the cache path, and SHALL NOT silently fall back to another source.
7. THE sky_ephemeris module SHALL use `cache_dir` when given, else the directory in the environment variable `ASTRAL_AUTOPSY_CACHE` when set, else a user-level cache directory (`~/.cache/astral_autopsy`).
8. THE sky_ephemeris module SHALL NOT write `de421.bsp` inside the `src/`, `data/sample/`, `web/`, or `.kiro/` directories by default, and SHALL NOT stage it for version control. The repository `.gitignore` SHALL exclude `*.bsp` and SHALL NOT exclude `.kiro/`.
9. THE sky_ephemeris module SHALL use only the single JPL URL above, send no credentials, and use no API keys or tokens.
10. THE sky_ephemeris module SHALL log at INFO level when a download starts and when it finishes, and SHALL NOT print to stdout.
11. THE sky_events module SHALL expose the Ephemeris coverage of a loaded Ephemeris as `coverage(ephemeris) -> tuple[datetime, datetime]` in UTC, computed from the loaded object without file or network I/O.
12. WHILE the test suite runs, THE test suite SHALL use a pre-provisioned or injected Ephemeris and SHALL NOT trigger a download. IF `de421.bsp` is not available locally, THEN ephemeris-dependent tests SHALL be skipped with an explicit reason, and pure-math tests (for example Requirement 11.6 and 11.7) SHALL still run.

### Requirement 13: Performance and scope guardrails

**User Story:** As a maintainer running the offline build, I want the full project range to be detected quickly, so that rebuilding the exported JSON stays practical.

#### Acceptance Criteria

1. WHEN `detect` is called for the full lab range (2020-01-01 to 2027-02-01 UTC, which covers the market data and the act-1 sky snapshots until the site's end date) with the default Pair list on a typical developer laptop, THE sky_events module SHALL return in under 30 seconds.
2. THE sky_events module SHALL NOT import `pandas` or `plotly`.
3. THE sky_events module SHALL NOT import from `sky_ephemeris`, `rules`, `market`, `machine`, `engine`, `report`, `seance`, `export`, or `cli`.
4. THE sky_events module SHALL contain no exchange, trading, or API-key code.

### Requirement 14: Test budget

**User Story:** As a maintainer, I want the sky tests to stay fast, so that the pytest hook on every `.py` save remains usable.

#### Acceptance Criteria

1. THE test suite SHALL run every Hypothesis property test that needs the Ephemeris with at most 20 examples (`@settings(max_examples=20)` or lower).
2. THE test suite SHALL generate Time ranges of at most 90 days for every Hypothesis property test that needs the Ephemeris.
3. THE test suite SHALL run pure-math property tests that need no Ephemeris (for example Requirement 11.6 and 11.7) with Hypothesis default settings.
4. WHEN the full sky test suite (`tests/test_sky.py` and `tests/test_sky_ephemeris.py`) runs on a typical developer laptop with `de421.bsp` already cached, THE test suite SHALL finish in under 2 minutes.
5. WHERE a criterion needs a Time range longer than 90 days (Requirement 11.15 needs at least 366 days, Requirement 13.1 needs the full lab range), THE test suite SHALL check it with a fixed-range example test instead of a Hypothesis property test, and that test SHALL count toward the 2-minute limit.
6. THE test suite SHALL NOT trigger a network download (see Requirement 12.12).

## Resolved decisions

- **Ephemeris loading location.** `load_ephemeris` and the download and cache logic live in `src/astral_autopsy/sky_ephemeris.py` (Requirement 12). `sky.py` stays pure and receives a loaded Ephemeris as an argument. `coverage` stays in `sky.py` because it reads only the loaded object and `detect` needs it for validation.
- **Default pairs.** `DEFAULT_PAIRS = (("jupiter", "venus"), ("mars", "saturn"), ("jupiter", "saturn"))` (Requirement 8.3), fixed before any backtest.

## Open Questions for design.md

- State windows that are already open at `t0`. Requirement 7.4 forbids synthesized stations at range boundaries, and an aspect whose exact moment lies before `t0` is not emitted even if its orb window reaches into the range. The `rules` design must decide how to get the state at `t0`: call `detect` with a warm-up margin before `t0`, or use `is_retrograde` and `moon_phase_angle` for the starting state.
