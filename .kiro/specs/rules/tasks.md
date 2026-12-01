# Implementation Plan: rules

Design: `.kiro/specs/rules/design.md`. Requirements: `.kiro/specs/rules/requirements.md`.

Rules for every task:

- A task is done only when `uv run pytest -q` is green **with no skipped tests** (check with `uv run pytest -q -rs`).
- Never edit `rules/astrologer.yaml`. If it seems to need an edit, stop and record the problem as an open question.
- `rules.py` does no I/O. Tests read the rule file and pass its text in.
- Never request positions for a Day on or after 2024-01-01, and never load market data in these tests. Sky-context
  margins that reach into 2024–2025 are astronomy only.
- If a reference count or date check fails, investigate the code. Do not change the reference or widen a tolerance.
  Record open doubts in the task summary.
- Ephemeris Hypothesis tests: `max_examples <= 20`, `deadline=None`, ranges of at most 90 Days. Pure tests use the
  default settings (the `default` profile is derandomized in `conftest.py`).

- [x] 0. Preconditions
  - [x] 0.1 Confirm sky-events tasks 9–12 are done (Mercury stations, aspect crossings, orb windows, lunar eclipses)
    and `uv run pytest -q -rs` is green with nothing skipped. Tasks 1–6 below are pure and may start earlier; tasks 7
    onward need the finished sky module.
  - [x] 0.2 Confirm `pyyaml` is already a runtime dependency in `pyproject.toml` (it is, from sky-events task 1.1). No
    new dependency is needed.
  - _Requirements: 13.2_

- [x] 1. Types, constants and `Signal`
  - [x] 1.1 In `src/astral_autopsy/rules.py`: module docstring with the disclaimer; the constants of design "Data
    model"; `RuleFileError`, `RuleEvaluationError`; frozen dataclasses `EventSpec`, `FromToWindow`, `AroundWindow`,
    `AspectWindow`, `Rule` (with `declared_positions`), `RuleSet` (with `get`).
  - [x] 1.2 `Signal` with `__post_init__` validation (index `datetime64[ns, UTC]` named `ts_utc`, consecutive Day
    starts; columns exactly `position`, `rule_id`, `reason_event_id`, object dtype; positions in `POSITIONS`; one
    `rule_id` equal to `Signal.rule_id`; reasons `str` or `None`, never NaN) and `to_positions_frame()` (deep copy).
  - [x] 1.3 Tests: `test_constants_exposed`, `test_dataclasses_frozen`, `test_declared_positions`,
    `test_signal_accepts_valid_frame`, `test_signal_rejects_bad_frames` (wrong column order, extra column, lowercase
    `long`, NaN reason, two rule ids, naive index, gap in Days, non-midnight Day),
    `test_to_positions_frame_is_a_copy`.
  - _Requirements: 1.2–1.6, 11.1–11.6_

- [x] 2. Strict YAML loader
  - [x] 2.1 `_StrictLoader(yaml.SafeLoader)` with the duplicate-key and non-string-key mapping constructor; document
    count and top-level checks; `yaml.YAMLError` → `RuleFileError` with source, line and column.
  - [x] 2.2 Tests: `test_duplicate_key_rejected` (top level, inside a rule, inside `while_aspect`; message has both
    line numbers), `test_non_string_key_rejected` (`1: x`, `true: x`), `test_empty_document_rejected`,
    `test_multiple_documents_rejected`, `test_top_level_not_mapping_rejected`, `test_syntax_error_has_line_and_column`,
    `test_no_python_object_construction` (`!!python/object` tag rejected).
  - _Requirements: 2.1–2.4, 2.7_

- [x] 3. Schema validation and the frozen file
  - [x] 3.1 Top-level, rule and window validation with key paths (design "Schema pass"); type helpers that reject
    `bool` for numbers and non-`str` for strings; window-shape selection by key set; Event spec, From-to, Around and
    While-aspect checks; resolved `orb_deg`; bodies sorted; angles as sorted floats.
  - [x] 3.2 `test_parse_astrologer_yaml_exactly`: read `rules/astrologer.yaml`, parse, and compare with the table in
    design "What the frozen file parses to", field by field.
  - [x] 3.3 `test_astrologer_yaml_unchanged`: sha256 of the file bytes equals a constant. Before writing the constant,
    run `git diff --quiet -- rules/astrologer.yaml` and `git log --oneline -- rules/astrologer.yaml` to confirm the
    working copy equals the committed pre-registration; take the digest from the committed blob
    (`git show HEAD:rules/astrologer.yaml | sha256sum`). Do not commit.
  - [x] 3.4 Example tests, one per error: unknown and missing top-level keys; `version: 2`; unquoted
    `preregistered_on` (a YAML date); `oracle: wizard`; empty or duplicate `assets`; each `evaluation` value changed
    and an extra `evaluation` key; `orb_deg` 0, 10.5, `.nan`, `true`; empty `rules`; id `Mercury-Short`, `-a`, `a--b`,
    `a_b`, `""`; duplicate ids (message names both positions); empty `claim`; empty `windows`; mixed window shapes;
    `position: FLAT`, `position: long`, `position: yes`; unknown kind; subtype not allowed for kind; From-to with
    `aspect` kind, with different kinds, with equal subtypes, without subtype; Around with `days_before: true`, `-1`,
    `31`, `0` and `0` together; unknown body, `Mars`, same body twice, three bodies; angle 45, `true`, duplicate
    `[0, 0.0]`, empty list; `while_aspect.orb_deg` out of range; unknown key inside `while_aspect`. Each asserts the
    key path and the offending value appear in the message.
  - [x] 3.5 `test_prop_parser_rejects_single_mutation`: Hypothesis builds a valid rule-file mapping (strategies over
    the allowed values), checks it parses, then applies one mutation drawn from the list in Req 14.12, dumps with
    `yaml.safe_dump`, and asserts `RuleFileError`. Default settings.
  - _Requirements: 2.5, 2.6, 3.1–3.13, 4.1–4.13, 13.6, 14.12_

- [x] 4. Days and decision instants
  - [x] 4.1 `_validate_days(days)` (non-empty UTC `DatetimeIndex`, midnights, consecutive, strictly increasing; any
    unit, converted to ns) and `_decision_instants(days) -> np.ndarray[int64]` (`asi8 // 10**9 + 86_400`).
  - [x] 4.2 Tests: `test_days_rejects_bad_input` (naive, non-UTC tz, gap, duplicate, unsorted, 12:00, empty, a list
    instead of an index), `test_days_accepts_microsecond_unit`, `test_decision_instant_is_next_midnight`
    (hand case: Day 2020-01-01 → 1577923200), `test_prop_decision_instants_exact` (pure, any Day range).
  - _Requirements: 5.1, 5.2, 5.6_

- [x] 5. Pure evaluators: From-to, Around, combining
  - [x] 5.1 `_from_to_state(F, F_ids, T, T_ids, tau)` and `_around_state(E, E_ids, before_s, after_s, tau)` with
    `searchsorted` (design "From-to", "Around"); the equal-time and no-event errors.
  - [x] 5.2 `_combine(windows_results, positions)` with the conflict error and file-order reasons; FLAT reasons for
    all-From-to rules.
  - [x] 5.3 `tests/rules_synth.py`: builders for synthetic `SkyEvent`s via `sky.make_event_id`, and brute-force
    reference functions that loop over every event.
  - [x] 5.4 Tests: `test_prop_from_to_matches_reference` and `test_prop_around_matches_reference` (state and reason;
    event times drawn so that some fall exactly on instants and at ±1 s), `test_event_at_instant_counts` (hand case:
    `from` at exactly `τ` → active at `τ`), `test_event_one_second_after_instant_does_not_count`,
    `test_around_days_hand_case` (event at D 04:00 with 3/3 → Days D−3..D+2 active, 6 Days; event at D 00:00:00 →
    D−4..D+2, 7 Days), `test_around_overlap_is_union_and_latest_reason`, `test_conflicting_windows_raise`,
    `test_lunar_windows_never_conflict_synthetic` (alternating quarter events: always exactly one window active),
    `test_flat_reason_is_last_to_event`.
  - _Requirements: 6.1–6.3, 7.1, 7.3, 7.4, 9.1–9.4, 10.1–10.3, 10.6, 14.7, 14.8_

- [x] 6. Pure While-aspect evaluation: Runs and reasons
  - [x] 6.1 `_aspect_activity(lon_a, lon_b, angles, orb)` using scalar `sky.aspect_orb` per grid point;
    `_runs(active) -> (starts, ends)`; `_aspect_reasons(...)` (earliest crossing in `(τ_start − 1 d, τ_end + 1 d)`,
    else the Synthetic window id); the grid-edge error.
  - [x] 6.2 Tests on synthetic longitude arrays and synthetic crossing events: `test_orb_inclusive_at_threshold`
    (an orb exactly 3.0 is active), `test_runs_hand_case`, `test_triple_crossing_reason_is_earliest`,
    `test_crossing_after_first_day_is_reason` (the reason is the same on the Run's first Day as on its last),
    `test_grazing_run_gets_synthetic_id` (format, angle choice, `sky.parse_event_id` rejects it),
    `test_crossing_of_unlisted_angle_ignored`, `test_run_at_grid_edge_raises`,
    `test_prop_reason_independent_of_requested_days` (pure: any sub-range of a synthetic grid gives the same reasons).
  - _Requirements: 8.1–8.3, 10.4, 10.5, 10.7, 10.8_

- [x] 7. Sky addition: `sky.ecliptic_longitudes`
  - [x] 7.1 Only after the sky-events session has finished its tasks 9–15 (no concurrent edits of `sky.py`): add
    `ecliptic_longitudes(ephemeris, body, times)` to `sky.py` as in design "Addition to the sky-events API". Additive
    only; no existing function changes. Append a short note to `.kiro/specs/sky-events/design.md`, "Public API",
    saying it was added for `rules`.
  - [x] 7.2 Tests in `tests/test_sky.py`: `test_ecliptic_longitudes_matches_scalar` (a year of midnights for two bodies,
    within 1e-9°; report whether it was bit-equal), `test_ecliptic_longitudes_empty`,
    `test_ecliptic_longitudes_rejects_bad_input` (naive time, out of coverage, unknown body),
    `test_ecliptic_longitudes_read_only`.
  - [x] 7.3 Re-run the whole sky suite and confirm it is still under its 2-minute budget.
  - _Requirements: 8.4, 12.4, 12.7_

- [x] 8. `build_sky_context`
  - [x] 8.1 Implement design "Sky context": span, pairs from the rules, one `sky.detect` call, `event_index`, year-block
    longitudes, read-only arrays.
  - [x] 8.2 Session fixture `dev_context` in `tests/test_rules.py` (or `conftest.py`): Days 2020-01-01..2023-12-31,
    the parsed astrologer rules, default orb. Time it once and print nothing; record the time in the task summary.
  - [x] 8.3 Tests: `test_context_span_and_pairs` (span 2018-11-28 .. 2025-02-04 for the Development Days; pairs
    `(("jupiter", "venus"), ("mars", "saturn"))`), `test_context_detect_called_once` (monkeypatch a counting wrapper
    around `sky.detect`), `test_context_longitudes_cover_years`, `test_context_is_read_only`,
    `test_context_outside_coverage_propagates` (stub span far outside de421), `test_context_build_under_30_seconds`.
  - _Requirements: 12.1–12.6, 16.1_

- [x] 9. `positions`
  - [x] 9.1 Implement design "Positions assembly": coverage-of-needs checks (Req 12.5), window evaluation from the
    context, From-to cross-check with `RuntimeError`, combining, frame construction, `Signal`.
  - [x] 9.2 Example tests: `test_positions_needs_outside_context_raise` (Days near the context edge for each window
    shape; missing pair), `test_crosscheck_detects_corrupted_context` (a context with one Mercury station removed
    raises `RuntimeError`), `test_positions_does_not_mutate_inputs`, `test_positions_under_1_second` (each rule on the
    Development Days with `dev_context`).
  - [x] 9.3 Ephemeris properties (≤ 20 examples, ≤ 90 Days, inside the Development period, `dev_context`, all five
    rules drawn): `test_prop_covers_every_day_once`, `test_prop_positions_allowed`,
    `test_prop_declared_positions_only`, `test_prop_determinism`, `test_prop_range_additivity`,
    `test_prop_while_aspect_matches_instant_orb`, `test_prop_from_to_matches_instant_functions`,
    `test_prop_reasons_traceable`.
  - [x] 9.4 `test_context_independence`: a second context built for a 90-Day Development range gives frames equal to
    those from `dev_context` for all five rules.
  - [x] 9.5 `test_positions_frame_matches_engine_schema`: check the frame against the paper-engine Positions frame
    rules (index equality with a synthetic OHLCV index for the same Days, column names and order, allowed strings, one
    rule id, reason types). The `engine.run` round trip is task 13.
  - _Requirements: 5.3–5.5, 6.4, 6.5, 8.4, 10.7, 10.8, 11.7, 12.5, 13.3, 13.4, 14.1–14.6, 14.9–14.11, 16.2_

- [x] 10. Development-period sanity check against reality
  - [x] 10.1 `test_dev_counts_match_reference`: the five rules on 2020-01-01..2023-12-31 with `dev_context`; count Runs
    and non-FLAT Days; assert the tolerances of Req 15.2 (Mercury 13 windows exactly, 288 ± 15 Days; eclipses 10
    distinct `lunar_eclipse` reasons, 60 SHORT Days unless an eclipse is at 00:00:00; Venus–Jupiter 17 ± 1 windows,
    96 ± 19 Days; Mars–Saturn 9 ± 1 windows, 134 ± 11 Days; lunar: no FLAT, LONG share in [0.45, 0.55], 48–51 LONG
    Runs). Report the actual numbers in the task summary.
  - [x] 10.2 `test_dev_aspect_windows_are_active`: for every sky `aspect` event of the two frozen pairs with a listed
    angle in the Development period, every Decision instant in `[enter_utc + 600 s, leave_utc − 600 s]` is active.
    Also report (not assert) how many active Runs are grazing.
  - [x] 10.3 Reference-date tests from design "Additional reality checks" (first quarter 2020-01-03; Mercury
    2020-02-17 → 2020-03-10, 22 SHORT Days; Day 2023-12-31 SHORT; the 2022-05-16 eclipse SHORT Days 2022-05-13..18).
    Verify each date against a published table (USNO / NASA eclipse catalogue / an ephemeris table) before encoding;
    if one cannot be verified, derive the expected Days from the sky event's `ts_utc` instead and say so in the
    summary.
  - [x] 10.4 `test_no_test_period_days_requested`: the helper that builds `days` for tests raises for any Day on or
    after 2024-01-01, and every test uses it.
  - _Requirements: 7.2, 15.1–15.5_

- [x] 11. Purity guards, performance and the test budget
  - [x] 11.1 `test_rules_imports_allowed_only` (AST: stdlib, `numpy`, `pandas`, `yaml`, `astral_autopsy.sky`),
    `test_rules_has_no_io_clock_or_random` (no `open`, `Path`, `os.environ`, `datetime.now`, `utcnow`, `date.today`,
    `time.time`, `random`, `numpy.random`, `print`, `logging`), `test_rules_has_no_exchange_or_key_code` (no `api_key`,
    `apikey`, `secret`, `binance`, `/order`).
  - [x] 11.2 Measure `uv run pytest -q --durations=25 tests/test_rules.py`. Under 60 s total. If over, lower example
    counts (never above 20) or shorten ranges, and record the measured times and any change in the summary.
  - _Requirements: 13.1, 13.2, 13.5, 16.3–16.6_

- [x] 12. Final traceability check
  - [x] 12.1 Walk every acceptance criterion of `requirements.md` and confirm a passing test covers it; add any that is
    missing.
  - [x] 12.2 `uv run pytest -q -rs`: all green, nothing skipped. In the summary list what remains approximate or
    unverified: the sampling-phase tolerance, reference dates that could not be checked, bit-equality of
    `ecliptic_longitudes`, the Moon-pair attribution limitation, and the open questions of `requirements.md`.
  - _Requirements: all_

- [x] 13. Engine round trip (blocked until `engine.run` exists)
  - [x] 13.1 When the paper-engine tasks have implemented `engine.run`, add `test_signal_runs_through_engine`: synthetic
    OHLCV and funding frames on Development Days (no market files), each astrologer rule's `to_positions_frame()`
    passed to `engine.run` in spot and futures mode, asserting only that validation passes and that spot `held` never
    shows SHORT. No metric is computed or asserted.
  - _Requirements: 5.5, 11.7_
