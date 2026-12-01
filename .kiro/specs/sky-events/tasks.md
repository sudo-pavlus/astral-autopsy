# Implementation Plan: sky-events

Design: `.kiro/specs/sky-events/design.md`. Requirements: `.kiro/specs/sky-events/requirements.md`.

Rules for every task:

- A task is done only when `uv run pytest -q` is green **with no skipped tests**. Check with `uv run pytest -q -rs`.
  `de421.bsp` must be provisioned (task 1.6) so the ephemeris tests run instead of skipping.
- Tests never download anything; the network is blocked in `conftest.py`.
- Astronomy only. No market data, no trading code, no API keys. The 2024–2025 reference dates are astronomy checks and
  compute no market result.
- If a reference check fails, investigate the code; do not adjust the reference or widen the tolerance to make it
  pass. Record any open doubt in the task summary.

- [x] 1. Project scaffolding
  - [x] 1.1 Write `pyproject.toml` for uv: project `astral-autopsy`, version `0.1.0`, `requires-python = ">=3.11"`,
    license MIT. Runtime deps: `skyfield==1.55`, `numpy`, `pandas`, `pyyaml`. Dev deps in `[dependency-groups] dev`:
    `pytest`, `hypothesis==6.170.*`. Build backend `hatchling` (MIT) with
    `[tool.hatch.build.targets.wheel] packages = ["src/astral_autopsy"]`. Add `.python-version` (3.12). Run
    `uv sync`, then commit-ready `uv.lock` (the orchestrator commits).
  - [x] 1.2 Create `src/astral_autopsy/__init__.py` with a module docstring that carries the short disclaimer and
    `__version__ = "0.1.0"`.
  - [x] 1.3 Pytest config in `pyproject.toml`: `[tool.pytest.ini_options] testpaths = ["tests"]`,
    `addopts = "-ra"`, `xfail_strict = true`.
  - [x] 1.4 `tests/conftest.py`:
    - session fixture `ephemeris_path` → `Path($ASTRAL_AUTOPSY_CACHE) / "de421.bsp"` if the variable is set, else
      `~/.cache/astral_autopsy/de421.bsp`;
    - session fixture `ephemeris` → `skyfield.api.load_file(path)`, or `pytest.skip(f"de421.bsp not found at
      {path}; ephemeris tests need a pre-provisioned file (set ASTRAL_AUTOPSY_CACHE or place it in
      ~/.cache/astral_autopsy/). Tests never download it.")`;
    - autouse fixture that makes `socket.socket.connect` and `socket.create_connection` raise `RuntimeError("network
      disabled in tests")`;
    - Hypothesis profiles `default` (`derandomize=True`) and `explore` (random), chosen by `HYPOTHESIS_PROFILE`.
  - [x] 1.5 `tests/test_package.py`: `test_package_imports` (imports `astral_autopsy`, checks `__version__`);
    `test_network_is_blocked` (a socket connect raises); `test_ephemeris_fixture_loads` (uses `ephemeris`, checks
    that `"moon"` and `"earth"` resolve).
  - [x] 1.6 Provision the ephemeris outside the test suite, once:
    `mkdir -p ~/.cache/astral_autopsy && curl -fL -o ~/.cache/astral_autopsy/de421.bsp
    https://ssd.jpl.nasa.gov/ftp/eph/planets/bsp/de421.bsp`. Record the file size in bytes for task 13.
    **Done differently:** the file was pre-provisioned by the orchestrator at
    `~/.cache/astral_autopsy/de421.bsp`; the curl step was skipped (network blocked for the agent).
    Measured size: 16,788,480 bytes.
  - [x] 1.7 Verify the skip path by hand: `ASTRAL_AUTOPSY_CACHE=/nonexistent uv run pytest -q -rs` shows the explicit
    skip reason for `test_ephemeris_fixture_loads`. Then `uv run pytest -q -rs` with the real cache: all pass, none
    skipped. Confirm `.gitignore` still has `*.bsp` and does not ignore `.kiro/`.
  - _Requirements: 12.8, 12.12, 14.6_

- [x] 2. `SkyEvent`, constants and event ids (pure)
  - [x] 2.1 In `src/astral_autopsy/sky.py`: the kind, subtype, sign, phase, aspect, eclipse-type and body constants;
    `DEFAULT_PAIRS`; `DEFAULT_ORB_DEG` (design "Constants"). Read-only mappings use `MappingProxyType`.
  - [x] 2.2 `make_event_id`, `parse_event_id` (regex, allowed-value checks, alphabetical order for two bodies,
    `ValueError` quoting the input).
  - [x] 2.3 Frozen, slotted `SkyEvent` with `details` as `MappingProxyType` (`hash=False`) and the `__post_init__`
    checks from the design.
  - [x] 2.4 Tests in `tests/test_sky.py`: `test_constants_exposed`, `test_default_pairs_exact`,
    `test_skyevent_is_frozen`, `test_skyevent_details_read_only`, `test_skyevent_hashable_and_compares_details`,
    `test_skyevent_rejects_inconsistent_id`, `test_skyevent_rejects_naive_or_non_utc_ts`,
    `test_prop_parse_event_id_roundtrip_pure` (Hypothesis over kinds, subtypes, bodies, second-resolution
    datetimes), `test_parse_event_id_rejects_malformed` (wrong separators, unknown kind, wrong subtype for kind,
    unsorted bodies, bad date such as `20250230T000000Z`, trailing text), `test_event_id_has_no_extra_fields`.
  - _Requirements: 1.1–1.7, 8.3, 9.4, 10.1, 10.4, 10.5, 11.18_

- [x] 3. Angle helpers and `aspect_orb` (pure)
  - [x] 3.1 `_norm360` (maps any result `>= 360` to 0.0), `_wrap180` (to `(-180, 180]`), `aspect_orb` with sorted
    normalized inputs and input validation.
  - [x] 3.2 Tests: `test_prop_norm360_half_open` (includes `-1e-14`, `-0.0`, `360.0`, `720.0`, large values),
    `test_prop_wrap180_range`, `test_prop_aspect_orb_symmetric` (exact equality, default settings),
    `test_prop_aspect_orb_bounds_and_periodic` (`[0, 180]`; shifts of `360 k`, `k` in −10..10, equal within 1e-9°),
    `test_aspect_orb_hand_cases` (hand-computed: `(10, 350, 0) == 20`, `(0, 180, 180) == 0`, `(0, 90, 90) == 0`,
    `(359, 61, 60) == 2`, `(0, 270, 90) == 0`), `test_aspect_orb_rejects_bad_input` (NaN, inf, angle 45).
  - _Requirements: 8.1, 8.11, 11.6, 11.7_

- [x] 4. Time, frame and coverage helpers; verify Skyfield assumptions
  - [x] 4.1 Before writing helpers, check each item under "Unverified API assumptions" in the design with a
    throwaway REPL session (do not commit scratch scripts). Update the design if any assumption is wrong.
  - [x] 4.2 Import-time `_TS = load.timescale(builtin=True)`; datetime validation helper (type, awareness, zero
    offset); TT-day conversion relative to `GRID_ANCHOR_TT_JD`; `Time` to truncated UTC `datetime`.
  - [x] 4.3 `coverage(ephemeris)` from the segment intersection shrunk by `COVERAGE_MARGIN_DAYS`; the body-key table;
    `_apparent_lon`; public `ecliptic_longitude`, `moon_phase_angle`.
  - [x] 4.4 Tests: `test_coverage_from_segments` (recomputed independently in the test from `ephemeris.spk.segments`;
    years 1899 and 2053 for de421), `test_coverage_with_stub_kernel` (stub segments with made-up spans; proves
    nothing is hard-coded), `test_ecliptic_longitude_matches_skyfield` (against
    `apparent().ecliptic_latlon(epoch="date")` at fixed instants, within 1e-9°),
    `test_moon_phase_angle_matches_almanac` (against `almanac.moon_phase`), `test_prop_moon_phase_angle_in_range`
    (max 20 examples), `test_single_instant_functions_validate_t` (naive, non-UTC, outside coverage).
  - _Requirements: 2.7, 2.8, 3.3, 4.1–4.3, 4.5, 4.6, 8.4, 11.4, 12.11_

- [x] 5. `detect` validation and skeleton
  - [x] 5.1 `detect` signature with keyword-only `pairs` and `orb`; validation in the Req 3.7 order; pair
    canonicalization and dedupe; returns `[]` until event kinds are added.
  - [x] 5.2 Tests (stub ephemeris, no positions): `test_detect_rejects_naive_t0`, `test_detect_rejects_naive_t1`
    (message names the argument), `test_detect_rejects_non_utc_offset`, `test_detect_rejects_non_datetime`,
    `test_prop_rejects_bad_ranges` (`t0 >= t1`; ranges outside coverage; messages contain the values and the
    coverage), `test_detect_rejects_bad_pairs` (unknown body, `"Mars"`, same body twice, 3-tuple, a bare string),
    `test_detect_rejects_bad_orb` (0, 30, −1, NaN, inf, `True`, `"3"`), `test_validation_order` (inputs with
    several faults report the first fault in Req 3.7 order), `test_validation_computes_no_positions` (the stub
    raises if any position method is touched), `test_detect_does_not_mutate_arguments`.
  - _Requirements: 2.1, 2.7, 2.8, 2.9, 3.1–3.7, 8.2, 11.20_

- [x] 6. Anchored grid and root refinement (pure numerics)
  - [x] 6.1 `_grid(x0, x1)` (anchored indices with `SEARCH_PAD_DAYS`), `_sign_change_cells`, and
    `_refine(fn, lo, hi)` (12 bisections plus one clamped secant step, vectorized, fixed iteration count).
  - [x] 6.2 Tests on synthetic functions such as `sin(2π x / P)` and wrapped linear ramps: `test_refine_accuracy`
    (error under 1 s against the analytic root), `test_prop_refine_independent_of_range` (the same root found from
    differently padded and offset ranges is bit-identical; Hypothesis default settings),
    `test_prop_refine_threshold_monotonic` (enter and leave edges for thresholds `o1 <= o2` are nested),
    `test_root_on_grid_point` (a root exactly at a sample lands in one cell only),
    `test_wrap_jump_is_not_a_root` (the ±180 jump of `wrap180` is rejected).
  - _Requirements: 4.4, 10.2, 11.10, 11.17_

- [x] 7. Moon phases and the shared event pipeline
  - [x] 7.1 Moon phase search (quadrant cells, refine on `wrap180(elong - T)`), event building, the `[t0, t1)` filter
    on datetimes, sorting, and dedupe by id.
  - [x] 7.2 Generic property tests, which later kinds inherit automatically: `test_prop_sorted`,
    `test_prop_no_duplicates`, `test_prop_in_range`, `test_prop_utc_only`, `test_prop_event_id_roundtrip`,
    `test_prop_determinism_in_process`, `test_prop_range_additivity` (ids and full events),
    `test_detect_empty_range_returns_empty` (a few seconds between phases, `pairs=()`).
  - [x] 7.3 Moon phase tests: `test_prop_moon_phase_exact_angles`, `test_prop_moon_phase_matches_sky` (0.05°),
    `test_moon_phases_cyclic_order` (a fixed 2020 range), `test_moon_phases_match_almanac_2020` (every 2020 phase
    within 1 s of `almanac.moon_phases` with `find_discrete`), `test_reference_new_moon_2024_04_08` (18:21 UTC
    ±3 min).
  - _Requirements: 2.2, 2.3, 2.6, 5.1–5.5, 10.2, 10.3, 10.6, 11.1–11.5, 11.16–11.19_

- [x] 8. Moon and Sun sign ingress
  - [x] 8.1 Sign-index cells, refine on `wrap180(lon - B)`, forward-only check with `RuntimeError`, `details`.
  - [x] 8.2 Tests: `test_prop_ingress_boundaries` (0.05°; 1 h earlier in the preceding sign),
    `test_ingress_wrap_to_aries_once` (a fixed range around one Moon and the 2020 Sun 0° crossing: exactly one
    `aries` event each), `test_sun_ingress_matches_seasons_2020_2023` (aries, cancer, libra and capricorn within 1 s
    of `almanac.seasons`), `test_reference_march_equinox_2024` (2024-03-20 03:06 UTC ±2 min, subtype `aries`),
    `test_moon_ingress_count_2020` (one ingress every sidereal month / 12: between 158 and 163 events in 2020, and
    consecutive subtypes follow sign order).
  - _Requirements: 6.1–6.6, 11.14_

- [x] 9. Mercury stations and `is_retrograde`
  - [x] 9.1 `_mercury_rate` (central difference, `wrap180`), station cells and refinement, subtypes, alternation
    check with `RuntimeError`, public `is_retrograde`.
  - [x] 9.2 Tests: `test_prop_retrograde_alternates`, `test_prop_retrograde_matches_daily_change`,
    `test_prop_is_retrograde_matches_central_difference` (20 instants; the test computes the central difference
    itself from `ecliptic_longitude`), `test_is_retrograde_near_stations` (±1 min, ±10 min, ±1 day around each 2020
    station), `test_range_inside_retrograde_has_no_synthetic_station` (a range strictly inside a retrograde returns
    no station), `test_wrap_is_not_retrograde` (a range where Mercury crosses 0° while direct: `is_retrograde` is
    False on both sides), `test_reference_mercury_stations_2024` (2024-04-01 22:14 and 2024-04-25 12:54 UTC,
    ±5 min), `test_reference_mercury_retrogrades_2020` (dates from the design table; check the dates against a
    published table before encoding them).
  - _Requirements: 7.1–7.6, 11.11–11.13_

- [x] 10. Aspects: exact crossings
  - [x] 10.1 Signed difference `D`, the eight targets, cell detection with the `|g_T| < 45` guard, refinement,
    subtype mapping, alphabetical bodies, `pairs=()` handling. Enter/leave are placeholders until task 11.
  - [x] 10.2 Tests: `test_prop_aspect_pair_order_independent`, `test_prop_aspect_accuracy` (orb part; 0.05°),
    `test_aspect_accuracy_moon_pairs` (fixed range with Moon pairs, so the accuracy check is not vacuous),
    `test_conjunction_and_opposition_found` (fixed month with `("moon", "sun")`: the aspect conjunctions and
    oppositions coincide with the new and full moons within 1 min), `test_sun_venus_only_conjunctions` (two years:
    only `conjunction` subtypes, which exercises Req 8.7 against reality), `test_duplicate_pairs_emit_once`
    (`[("mars", "saturn"), ("saturn", "mars")]`), `test_empty_pairs_keep_other_kinds`,
    `test_prop_ids_independent_of_pairs` (aspect ids for pair P are the same alone and with other pairs),
    `test_reference_great_conjunction_2020` (one Jupiter–Saturn conjunction in 2019–2022, dated 2020-12-21 UTC),
    `test_retrograde_triple_crossing` (Mars–Saturn squares 2020-08 to 2021-02: one event per exact crossing with
    distinct ids. The expected dates 2020-08-24, 2020-09-29 and 2021-01-23 are from memory: verify them against a
    published ephemeris before encoding; if unverifiable, assert only that more than one crossing of the same
    `crossing_deg` exists in that span).
    **Done differently:** an hourly brute-force scan of raw Skyfield longitudes (in the test) gives 2020-08-24,
    2020-09-29 and **2021-01-13**; the memory date 2021-01-23 was wrong and the test encodes 2021-01-13. Extra test
    `test_aspect_window_counts_dev_period` pins the docs/astrologer-sources.md window counts (17, 9, 0, 1).
  - _Requirements: 8.1, 8.4, 8.5, 8.7–8.10, 8.12, 10.2, 11.8, 11.9_

- [x] 11. Aspects: orb windows
  - [x] 11.1 Outward chunked walk on the anchored grid to the first sample outside the orb, edge refinement on
    `|g_T| - orb` (the inside endpoint may be the root itself), clipping at the coverage span with `window_clipped`,
    and the `details` fields `orb_allowance`, `enter_utc`, `leave_utc`, `crossing_deg`, `window_clipped`.
  - [x] 11.2 Tests: `test_prop_aspect_accuracy` extended with `enter_utc <= ts_utc <= leave_utc`,
    `test_prop_orb_monotonic`, `test_window_edges_are_at_orb` (at `enter_utc` and `leave_utc`, `aspect_orb` is
    within 0.01° of the allowance), `test_window_independent_of_range` (a Jupiter–Saturn 2020 conjunction found from
    a range that starts after `enter_utc` has the same `enter_utc`), `test_tiny_orb_window_inside_one_cell`
    (orb 0.01° with a Moon pair), `test_triple_pass_shares_window` (if task 10's triple crossing lies in one window,
    its events share `enter_utc` and `leave_utc`).
  - _Requirements: 8.6, 11.9, 11.10, 11.17_

- [x] 12. Lunar eclipses
  - [x] 12.1 Anchored 360-day blocks with 20-day margins, clipped to coverage; `eclipselib.lunar_eclipses`; mapping
    to `ECLIPSE_TYPES`; `orb` from the elongation at `ts_utc`; magnitude details if available.
  - [x] 12.2 Tests: `test_reference_lunar_eclipses_2020_2023` (exact date and type list from the design; verify it
    against the NASA catalogue before encoding), `test_reference_total_lunar_eclipses_2025` (2025-03-14 06:58 and
    2025-09-07 18:11 UTC, ±3 min, subtype `total`), `test_eclipse_and_full_moon_coexist` (2025-03-14: both events,
    different ids, times within 2 h), `test_eclipse_block_boundary_stability` (ranges starting just before and just
    after a block edge give the same eclipse ids), `test_no_solar_eclipse_anywhere` (no constant, kind or subtype
    mentions "solar").
  - _Requirements: 9.1–9.5, 10.2_

- [x] 13. `sky_ephemeris`: load and cache `de421.bsp`
  - [x] 13.1 `src/astral_autopsy/sky_ephemeris.py` per the design: constants (set `EXPECTED_SIZE_BYTES` to the real
    size measured in task 1.6), `resolve_cache_dir`, `_download`, `_verify`, `load_ephemeris`, `EphemerisError`,
    INFO logging.
  - [x] 13.2 Tests in `tests/test_sky_ephemeris.py` (the download is always faked):
    `test_cache_dir_precedence` (argument > env > home, using monkeypatched `HOME` and env),
    `test_existing_file_loads_without_network` (symlink to the cached real file; `_download` patched to fail),
    `test_missing_file_downloads_once_and_moves_into_place` (the fake download copies the cached real file; called
    once with `DE421_URL`; no `.part` file left), `test_undersized_download_rejected`,
    `test_non_spk_download_rejected` (correct size, zero bytes),
    `test_interrupted_download_leaves_no_partial_file` (the fake writes half and raises), `test_error_names_url_and_path`,
    `test_existing_corrupt_file_not_replaced`, `test_refuses_cache_inside_repo_dirs`,
    `test_download_sends_no_credentials` (fake `urlopen` inspects the request: exact URL, no `Authorization`
    header), `test_logs_info_and_prints_nothing` (`caplog`, `capsys`), `test_gitignore_excludes_bsp_not_kiro`,
    `test_sky_does_not_import_sky_ephemeris`.
  - _Requirements: 12.1–12.10, 12.12, 13.3_

- [x] 14. Full range, performance, purity guards and the test budget
  - [x] 14.1 Session fixture `full_range_events`: one timed `detect` over 2020-01-01..2027-02-01 with the default
    pairs. `test_full_range_under_30_seconds`.
  - [x] 14.2 Fixed tests on that fixture: `test_sun_ingress_cadence_full_range`,
    `test_retrograde_matches_daily_change_full_range`, alternation on the full range, and a per-kind count sanity
    check (49 or 50 moon phases a year, 2 to 5 lunar eclipses a year, 3 or 4 Mercury retrogrades a year).
  - [x] 14.3 `test_determinism_across_processes`: run `detect` on a fixed 60-day range in a subprocess (`sys.executable
    -c ...`, same cache path) and compare `event_id`, `ts_utc` and `details` with the in-process result.
  - [x] 14.4 Purity guards: `test_sky_imports_allowed_only` (AST: no pandas, plotly, pyswisseph, `random`,
    `numpy.random`, project modules), `test_sky_has_no_clock_or_io_calls` (AST: no `open`, `datetime.now`, `utcnow`,
    `date.today`, `time.time`, `urllib`, `requests`, `socket`), `test_detect_leaves_global_random_state_alone`
    (`random.getstate()` and `numpy.random.get_state()` unchanged), `test_sky_has_no_exchange_or_key_code`
    (no `api_key`, `apikey`, `secret`, `binance`, `/order` in the source).
  - [x] 14.5 Measure: `uv run pytest -q --durations=25 tests/test_sky.py tests/test_sky_ephemeris.py`. The whole sky
    suite must finish in under 2 minutes. If not, lower the `max_examples` values (never above 20) or shorten
    property ranges (never above 90 days) and record the change and the measured times in the task summary.
    **Measured:** full-range `detect` 2020-01-01..2027-02-01 with the default pairs takes 2.8–4.2 s (1728 events).
    Sky suite: 111 s at first, then 78 s after two speed changes that do not change any value (window walk chunks
    start at 4 steps and double; enter and leave edges refined in one batch). `test_prop_aspect_pair_order_independent`
    moved from 15 to 10 examples (it calls `detect` twice). Task 14 also raised `COVERAGE_MARGIN_DAYS` from 2 to 7
    days (see design item 7).
  - _Requirements: 2.4, 2.5, 4.6, 11.11, 11.12, 11.15, 11.16, 13.1–13.4, 14.1–14.6_

- [x] 15. Final traceability check
  - [x] 15.1 Walk every acceptance criterion in `requirements.md` and confirm it has a passing test named in this
    file or in the design's "Correctness properties" table. Add any missing test.
  - [x] 15.2 `uv run pytest -q -rs`: all green, nothing skipped. In the summary, list every approximation or
    unverified point that remains (design: items 2, 3, 6, 8 and 9 of "What makes this hard", and any reference value
    that could not be checked against a published source).
  - _Requirements: all_
