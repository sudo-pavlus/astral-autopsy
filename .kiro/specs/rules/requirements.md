# Requirements Document: rules

## Introduction

Astral Autopsy is an entertainment and educational project. It is **not financial advice**. There is no scientific evidence that astrology predicts returns. The literature reports small, contested lunar-phase and Mercury-retrograde effects in equities, usually explained by investor beliefs and not by causation, and crypto evidence is weak. The project is **paper trading only**: no exchange accounts, no API keys, no order endpoints.

The rules feature turns one pre-registered rule into a daily target-position series. A rule describes a sky state, as one or more state windows, and the position held while that state lasts. The `rules` module reads and strictly validates a rule file (`rules/astrologer.yaml` first), evaluates one rule at the decision instant of every requested UTC Day, and returns a `Signal` whose frame is exactly the Positions frame defined by the paper-engine spec (`position`, `rule_id`, `reason_event_id`, indexed by `ts_utc`). It answers one question: "On each Day, at that Day's close, which position does this rule ask for, and which sky event put it there?"

The module computes astronomy-derived states only. It reads no market data, fills nothing, and knows nothing about modes or leverage. Spot mode's SHORT→FLAT mapping, the fill at the next Day's open, costs, funding and leverage all belong to the `engine` (paper-engine spec). Its results reach the static site only through the exported JSON; the browser computes nothing.

This document is written before any backtest. `rules/astrologer.yaml` is frozen (pre-registered on 2026-12-01). Every interpretation of that file pinned below, in particular the boundary rules of Requirements 6 to 8, is part of the pre-registration and SHALL be committed before any backtest uses it.

The `BRIEF.md` Modules-table contract (`Rule(... priority)`, `BUY`/`SELL`, `apply(rules, events) -> list[Signal]`) is obsolete. The "Decisions (2026-12-01)" section overrides it: rules are state windows with LONG/FLAT/SHORT, one rule per test, no priority stacking.

Out of scope:

- Reading files. `rules.py` performs no I/O (structure steering). Callers (`cli`, `export`, tests) read the rule file's text and pass it in.
- Conviction strength (see "Open questions for the owner", item a), the act-5 menu file format (a later spec revision), Machine predictions (the `machine` spec, which reuses the `Signal` type).
- Fills, costs, funding, leverage, the Spot mapping, Sharpe ratios, Chance nulls and verdicts.
- Any claim that a sky state predicts price movement.

## Glossary

- **rules module**: The `astral_autopsy.rules` module (`src/astral_autopsy/rules.py`).
- **sky module**: The `astral_autopsy.sky` module; its API is defined in `.kiro/specs/sky-events/design.md`.
- **Rule file**: A YAML document with the schema of Requirement 3, such as `rules/astrologer.yaml`.
- **Rule**: One entry of the Rule file's `rules` list: an `id`, a `claim`, and one or more Windows.
- **Window**: One entry of a Rule's `windows` list. It has one of three shapes, From-to, Around or While-aspect, and a `position` (`LONG` or `SHORT`).
- **From-to window**: A Window with keys `from`, `to`, `position`.
- **Around window**: A Window with keys `around`, `days_before`, `days_after`, `position`.
- **While-aspect window**: A Window with keys `while_aspect` (`bodies`, `angles`, optional `orb_deg`) and `position`.
- **Event spec**: A mapping `{kind, subtype}` (subtype optional where allowed) that selects sky events by `SkyEvent.kind` and `SkyEvent.subtype`.
- **Day**: A UTC calendar day `[D 00:00, D+1 00:00)`, identified by its start, as in the market spec. The Day index is a `DatetimeIndex` of consecutive Day starts in UTC.
- **Decision instant** `τ_t`: The close of Day `t`, which is 00:00:00 UTC of Day `t+1`. The rule is evaluated at this instant for Day `t`.
- **Active**: A Window is active at an instant when the condition of Requirement 6, 7 or 8 holds at that instant.
- **Declared positions**: The set of `position` values of a Rule's Windows, plus `FLAT`.
- **Positions frame**: As defined by the paper-engine spec: one row per Day, index `ts_utc` (`datetime64[ns, UTC]`), columns `position` (`LONG`/`FLAT`/`SHORT`), `rule_id` (str), `reason_event_id` (str or None). Row `t` is the decision for Day `t`.
- **Signal**: The rules module's result type, holding one `rule_id` and one Positions frame.
- **Sky context**: An immutable bundle built once per evaluation span: the ephemeris, the sky events from one `sky.detect` call over a padded span, and daily ecliptic longitudes of the bodies that While-aspect windows need (Requirement 12).
- **Run**: A maximal sequence of consecutive Decision instants at which a given While-aspect window is active.
- **Exact crossing**: A sky `aspect` event, emitted by `sky.detect` at the moment a pair's separation equals an aspect angle.
- **Grazing window**: A Run that contains no Exact crossing of its pair and angles (sky-events Requirement 8.7 emits no event for it).
- **Synthetic window id**: The deterministic `reason_event_id` used for a Grazing window (Requirement 10.5). It is not a `SkyEvent` id.
- **Development period** (`dev`): Days 2020-01-01 to 2023-12-31 inclusive. **Test period** (`test`): Days 2024-01-01 to 2026-10-31 inclusive.

## Requirements

### Requirement 1: Public API and types

**User Story:** As the report and export author, I want a small typed API, so that I can load the pre-registered rules once and get one engine-ready position series per rule.

#### Acceptance Criteria

1. THE rules module SHALL expose `parse_rule_file(text: str, *, source: str = "<string>") -> RuleSet`, `build_sky_context(ephemeris, days, rules, *, orb: float = sky.DEFAULT_ORB_DEG) -> SkyContext`, and `positions(rule: Rule, days: pandas.DatetimeIndex, sky: SkyContext) -> Signal`, each type-hinted.
2. THE rules module SHALL define the frozen dataclasses `EventSpec`, `FromToWindow`, `AroundWindow`, `AspectWindow`, `Rule`, `RuleSet`, `SkyContext` and `Signal` with the fields listed in design.md.
3. THE rules module SHALL expose the constants `POSITIONS = ("LONG", "FLAT", "SHORT")`, `WINDOW_POSITIONS = ("LONG", "SHORT")`, `ASSETS = ("BTCUSDT", "ETHUSDT")`, `ORACLES = ("astrologer", "machine", "chance")`, `RULE_FILE_VERSION = 1`, `EVALUATION` (the required `evaluation` block of Requirement 3.6), `FROM_TO_KINDS`, `AROUND_KINDS`, `FROM_TO_LOOKBACK_DAYS = 400`, `SKY_MARGIN_DAYS = 400`, `MAX_AROUND_DAYS = 30`, `MAX_RULE_ORB_DEG = 10.0`, `CROSSCHECK_GUARD_SECONDS = 600`, and `SYNTHETIC_WINDOW_PREFIX = "aspect_window"`.
4. THE rules module SHALL define `RuleFileError(ValueError)` for every Rule file problem, `RuleEvaluationError(ValueError)` for problems found while evaluating a rule (Requirement 9.3, 12.5), and SHALL raise `ValueError` or `TypeError` for invalid arguments.
5. THE rules module SHALL take one Rule per `positions` call. It SHALL NOT combine, vote over or prioritise several Rules.
6. THE rules module SHALL NOT take a mode, a leverage or an asset argument. Its output is the same for both assets and both modes.

### Requirement 2: YAML parsing

**User Story:** As the owner of the pre-registration, I want the YAML read so strictly that a silently misread rule is impossible, so that the backtest tests exactly what was written down.

#### Acceptance Criteria

1. THE rules module SHALL parse the Rule file with a loader derived from PyYAML's `SafeLoader`, and SHALL NOT construct arbitrary Python objects.
2. IF a YAML mapping contains the same key twice, THEN THE rules module SHALL raise `RuleFileError` naming the key and its location. (PyYAML's default behaviour, keeping the last value, SHALL NOT apply.)
3. IF a mapping key is not a string, THEN THE rules module SHALL raise `RuleFileError` naming the key and its location.
4. IF the document is empty, contains more than one YAML document, or its top level is not a mapping, THEN THE rules module SHALL raise `RuleFileError`.
5. IF a value whose schema type is a string arrives as another type (for example a YAML 1.1 boolean such as `yes`, `on` or `no`, an unquoted date, or a number), THEN THE rules module SHALL raise `RuleFileError`. IF a value whose schema type is an integer or a number arrives as a boolean, THEN THE rules module SHALL raise `RuleFileError`.
6. THE rules module SHALL parse `rules/astrologer.yaml` exactly as committed and SHALL NOT require any edit to it. The YAML comments in it SHALL have no effect.
7. WHEN YAML syntax is invalid, THE rules module SHALL raise `RuleFileError` that contains the `source` and the line and column reported by the YAML parser.

### Requirement 3: Rule file schema

**User Story:** As a rule author, I want every field checked against a fixed schema with a clear message, so that a typo is an error and not a different rule.

#### Acceptance Criteria

1. THE top-level mapping SHALL have exactly the keys `version`, `preregistered_on`, `oracle`, `assets`, `orb_deg`, `evaluation`, `rules`. IF a key is missing or an unknown key is present, THEN THE rules module SHALL raise `RuleFileError` naming it.
2. `version` SHALL be the integer `RULE_FILE_VERSION` (1).
3. `preregistered_on` SHALL be a string of the form `YYYY-MM-DD` that is a valid calendar date. THE rules module SHALL NOT compare it with the clock.
4. `oracle` SHALL be one of `ORACLES`.
5. `assets` SHALL be a non-empty list of distinct values from `ASSETS`.
6. `evaluation` SHALL be a mapping equal to exactly `{decision_time: day_close_utc, fill: next_day_open, outside_windows: FLAT}`, with no other keys. IF any value differs, THEN THE rules module SHALL raise `RuleFileError` stating that only these semantics are supported.
7. `orb_deg` (top level) SHALL be a finite number with `0 < orb_deg <= MAX_RULE_ORB_DEG`. It is the default orb of While-aspect windows that omit `orb_deg` (Requirement 4.12).
8. `rules` SHALL be a non-empty list of Rules.
9. Each Rule SHALL be a mapping with exactly the keys `id`, `claim`, `windows`.
10. `id` SHALL be a string matching `^[a-z][a-z0-9]*(-[a-z0-9]+)*$` (lowercase kebab-case). IF two Rules have the same `id`, THEN THE rules module SHALL raise `RuleFileError` naming the id and both positions in the list.
11. `claim` SHALL be a non-empty string after stripping whitespace.
12. `windows` SHALL be a non-empty list of Windows (Requirement 4).
13. THE rules module SHALL keep the Rules and the Windows in file order in the returned `RuleSet`.

### Requirement 4: Window schema

**User Story:** As a rule author, I want each window shape to accept only the kinds, subtypes, bodies and angles the sky module can compute, so that no window silently never fires.

#### Acceptance Criteria

1. Each Window SHALL be a mapping with exactly one shape: the keys `{from, to, position}`, or `{around, days_before, days_after, position}`, or `{while_aspect, position}`. IF the keys match no shape, mix shapes, or include an unknown key, THEN THE rules module SHALL raise `RuleFileError` naming the Window and the keys found.
2. `position` SHALL be `LONG` or `SHORT`. IF it is `FLAT`, THEN THE rules module SHALL raise `RuleFileError` stating that outside windows is already FLAT.
3. An Event spec SHALL be a mapping with the key `kind` and, where allowed, `subtype`, and no other keys.
4. `kind` SHALL be one of the sky module's `EVENT_KINDS`, and `subtype`, when present, SHALL be one of `sky.SUBTYPES[kind]`. IF either is unknown, THEN THE rules module SHALL raise `RuleFileError` listing the allowed values.
5. In a From-to window, `from` and `to` SHALL each have a `kind` in `FROM_TO_KINDS = ("moon_phase", "mercury_retrograde", "sun_ingress", "moon_sign_ingress")` and a required `subtype`.
6. In a From-to window, `from` and `to` SHALL have the same `kind` and different `subtype` values.
7. In an Around window, `around` SHALL have a `kind` in `AROUND_KINDS = ("lunar_eclipse", "moon_phase", "mercury_retrograde", "sun_ingress", "moon_sign_ingress")`. `subtype` is optional; WHEN it is absent, THE rules module SHALL select every subtype of that kind.
8. `days_before` and `days_after` SHALL be integers (not booleans) in `[0, MAX_AROUND_DAYS]`, with `days_before + days_after >= 1`.
9. `while_aspect` SHALL be a mapping with the keys `bodies`, `angles` and optional `orb_deg`, and no other keys.
10. `bodies` SHALL be a list of exactly two distinct names from `sky.SUPPORTED_BODIES` (lowercase, case-sensitive). THE rules module SHALL store them sorted alphabetically, whatever order the file gives.
11. `angles` SHALL be a non-empty list of distinct numbers (not booleans), each equal to one of `sky.ASPECT_ANGLES` values (0, 60, 90, 120, 180). `0` and `0.0` are the same angle.
12. `orb_deg` of a While-aspect window SHALL be a finite number with `0 < orb_deg <= MAX_RULE_ORB_DEG`. WHEN it is absent, THE rules module SHALL use the top-level `orb_deg`.
13. Every error of this requirement SHALL be a `RuleFileError` whose message contains the `source`, the location as a key path (for example `rules[2].windows[0].around.kind`), the offending value, and the allowed values where a fixed set exists.

### Requirement 5: Days and decision instants

**User Story:** As the engine author, I want the rule evaluated at each Day's close and indexed exactly like the OHLCV frame, so that the engine's next-open fill is the only shift in the pipeline.

#### Acceptance Criteria

1. `positions` SHALL accept `days` as a non-empty `pandas.DatetimeIndex` with UTC timezone whose values are consecutive Day starts (00:00:00 exactly, one Day apart, strictly increasing). IF any of these conditions fails, THEN THE rules module SHALL raise `ValueError` naming the first offending value.
2. THE rules module SHALL evaluate Day `t` at its Decision instant `τ_t = t + 1 day` (00:00:00 UTC of Day `t+1`), and at no other instant.
3. THE rules module SHALL set the position of Day `t` to the position of the active Window at `τ_t`, and to `FLAT` when no Window is active at `τ_t` (the `evaluation.outside_windows` value).
4. THE rules module SHALL NOT shift positions by a Day. The fill at the Day-`t+1` open is the engine's job.
5. THE rules module SHALL emit `SHORT` unchanged. The Spot mapping (SHORT→FLAT) is applied by the engine (paper-engine Requirement 5.1).
6. THE rules module SHALL compare times as exact integers (whole seconds since 1970-01-01T00:00:00Z), whatever the resolution unit of `days`, and SHALL NOT compare floats of times.

### Requirement 6: From-to windows

**User Story:** As a user of the lunar and Mercury rules, I want the state between two kinds of event computed exactly, including on the first Day of a range, so that the first trade is not an artefact of where the range starts.

#### Acceptance Criteria

1. A From-to window SHALL be active at instant `τ` WHEN, among the Sky context's events with `ts_utc <= τ`, a `from` event exists and the most recent one is strictly later than the most recent `to` event (or no `to` event exists).
2. AN event whose `ts_utc` equals `τ` SHALL count as having happened at `τ`. `ts_utc` is the sky module's value, truncated to whole seconds; an event whose true instant lies in `[τ, τ + 1 s)` therefore counts at `τ`. A `from` and a `to` event with the same `ts_utc` cannot occur for the kinds of 4.5 (the events of one kind are hours to days apart); IF they occur, THEN THE rules module SHALL raise `RuleEvaluationError`.
3. THE rules module SHALL determine the state at the first Decision instant `τ_0` of `days` from Sky context events that start at least `FROM_TO_LOOKBACK_DAYS` before `τ_0` (the warm-up), not from events inside the requested range only. IF, for some `τ`, neither a `from` nor a `to` event of the Window lies in the Sky context at or before `τ`, THEN THE rules module SHALL raise `RuleEvaluationError` naming the Window and the context span.
4. THE rules module SHALL cross-check the derived state at the first Decision instant that is more than `CROSSCHECK_GUARD_SECONDS` away from every `from` and `to` event of the Window, using the sky module's single-instant functions: `moon_phase_angle` for `moon_phase`, `is_retrograde` for `mercury_retrograde`, and `ecliptic_longitude` of the Sun or the Moon for `sun_ingress` and `moon_sign_ingress` (rule in design.md). IF the two disagree, THEN THE rules module SHALL raise `RuntimeError` naming the Window, the instant and both states.
5. THE derived state SHALL depend only on `τ` and the sky events, and SHALL NOT depend on the first Day of `days`.

### Requirement 7: Around windows

**User Story:** As a user of the eclipse rule, I want "±3 days" pinned to exact instants, so that the number of SHORT Days around each eclipse is known before any backtest.

#### Acceptance Criteria

1. An Around window SHALL be active at instant `τ` WHEN at least one selected event `e` satisfies `e.ts_utc − days_before × 86 400 s <= τ <= e.ts_utc + days_after × 86 400 s` (a closed interval in whole seconds).
2. THE rules module SHALL use sky events dated after `τ` to evaluate Around windows (a window opens `days_before` Days before its event). Sky events are predictable from the ephemeris in advance, so this is not look-ahead in the market sense; no market data is involved.
3. WHEN an event's `ts_utc` is not exactly 00:00:00, its window of `days_before + days_after` Days SHALL contain exactly `days_before + days_after` Decision instants; WHEN it is exactly 00:00:00, it SHALL contain one more. For the eclipse rule (3 and 3) this is 6 Days per eclipse, or 7 for an eclipse at exactly midnight.
4. Overlapping windows of the same Around window SHALL form their union.

### Requirement 8: While-aspect windows

**User Story:** As a user of the aspect rules, I want the in-orb state computed from the planets' positions at each decision instant, so that approaches that never perfect the aspect are not silently lost.

#### Acceptance Criteria

1. A While-aspect window SHALL be active at instant `τ` WHEN `min over angles a of sky.aspect_orb(lon_A(τ), lon_B(τ), a) <= orb_deg`, where `lon_A`, `lon_B` are the two bodies' geocentric apparent ecliptic longitudes at `τ` from the sky module.
2. THE rules module SHALL NOT derive While-aspect activity from sky `aspect` events, because sky-events Requirement 8.7 emits no event for an approach that enters the orb without perfecting the aspect.
3. THE orb comparison SHALL be inclusive (`<=`): a pair exactly at `orb_deg` is in orb.
4. THE longitude of a body at a Decision instant SHALL be the same float whatever Day range, Sky context span or call order produced it (Requirement 12.4).

### Requirement 9: Combining the Windows of one Rule

**User Story:** As the owner of "one rule per test, no priority stacking", I want overlapping windows of one rule handled without hidden priorities.

#### Acceptance Criteria

1. WHEN no Window of the Rule is active at `τ`, THE position SHALL be `FLAT`.
2. WHEN one or more Windows are active at `τ` and all of them have the same `position`, THE position SHALL be that `position`.
3. IF Windows with different `position` values are active at the same `τ`, THEN THE rules module SHALL raise `RuleEvaluationError` naming the Rule, the Day and the Windows. It SHALL NOT choose one.
4. THE position of every Day SHALL be one of the Rule's Declared positions.

### Requirement 10: Reason event ids

**User Story:** As the author of the "Why did the bot trade?" panel and the séance, I want every active Day traced to the sky event that put the rule in its state, with a documented fallback, so that every trade can be explained.

#### Acceptance Criteria

1. ON an active Day, `reason_event_id` SHALL be the reason of the first active Window in file order, as defined in 10.2 to 10.5.
2. For a From-to window, the reason SHALL be the `event_id` of the most recent `from` event at or before `τ`.
3. For an Around window, the reason SHALL be the `event_id` of the latest selected event `e` with `τ − days_after × 86 400 s <= e.ts_utc <= τ + days_before × 86 400 s` (the most recently opened active window).
4. For a While-aspect window, the reason SHALL be the `event_id` of the earliest Exact crossing of the window's pair, with a subtype among the window's angles, whose `ts_utc` lies in the open interval `(τ_start − 1 day, τ_end + 1 day)`, where `τ_start` and `τ_end` are the first and last Decision instants of the Run containing `τ`. THE Run SHALL be determined completely, including Decision instants before the first or after the last requested Day. The crossing MAY lie after `τ` (see 7.2).
5. IF the Run contains no Exact crossing (a Grazing window), THEN the reason SHALL be the Synthetic window id `aspect_window:<subtype>:<body1>+<body2>:<YYYYMMDDTHHMMSSZ>`, where the timestamp is `τ_start` and `<subtype>` is the name of the window's angle with the smallest orb at `τ_start` (ties to the smaller angle). `sky.parse_event_id` rejects this id, so consumers can tell it from a sky event id.
6. ON a FLAT Day of a Rule whose Windows are all From-to windows, `reason_event_id` SHALL be the `event_id` of the most recent `to` event, over all its Windows, at or before `τ`, or None if there is none in the Sky context. ON a FLAT Day of any other Rule, it SHALL be None.
7. EVERY non-None `reason_event_id` SHALL be either the `event_id` of an event in the Sky context or a Synthetic window id.
8. THE reason of a Day SHALL depend only on `τ`, the Rule and the sky, and SHALL NOT depend on the requested Day range.

### Requirement 11: Signal and the Positions frame

**User Story:** As the engine and report author, I want the rules output to be exactly the paper-engine Positions frame, so that it can be passed to `engine.run` unchanged.

#### Acceptance Criteria

1. `Signal` SHALL have the fields `rule_id: str` and `frame: pandas.DataFrame`, and a method `to_positions_frame() -> pandas.DataFrame` that returns a deep copy of `frame`.
2. `frame` SHALL have an index equal to `days` (same values, same order, dtype `datetime64[ns, UTC]`), named `ts_utc`, and exactly the columns `position`, `rule_id`, `reason_event_id`, in that order, with `object` dtype.
3. `position` SHALL hold only the Python strings `LONG`, `FLAT`, `SHORT`.
4. `rule_id` SHALL hold the Rule's `id` on every row.
5. `reason_event_id` SHALL hold a Python `str` or `None` (never NaN).
6. `Signal` SHALL validate its frame on construction against 11.2 to 11.5 and raise `ValueError` otherwise, so that the `machine` module can build a `Signal` with the same guarantees.
7. FOR the frame of any Signal, `engine.run` input validation (paper-engine Requirement 3.4 to 3.8) SHALL pass when the OHLCV index equals `days`.

### Requirement 12: Sky context

**User Story:** As a pipeline author, I want the expensive sky computation done once per span, with checks that it covers everything a rule needs, so that results never depend on where a range starts or ends.

#### Acceptance Criteria

1. `build_sky_context(ephemeris, days, rules, *, orb)` SHALL validate `days` as in 5.1 and call `sky.detect` once over `[τ_0 − SKY_MARGIN_DAYS, τ_n + SKY_MARGIN_DAYS)`, where `τ_0` and `τ_n` are the first and last Decision instants, with `pairs` equal to the union of the While-aspect `bodies` of the given Rules (in first-seen order) and the given `orb`.
2. THE Sky context SHALL record its span, its pairs and its events, and SHALL be immutable.
3. THE Sky context SHALL hold, for every body of those pairs, the ecliptic longitude at every 00:00 UTC instant of every UTC calendar year that meets the span.
4. THE longitudes SHALL be computed in blocks of one UTC calendar year each (all 00:00 UTC instants of that year, in one call), so that the value at a given instant never depends on the span.
5. IF `positions` needs events or longitudes outside the Sky context's span (From-to: `[τ_0 − FROM_TO_LOOKBACK_DAYS, τ_n]`; Around: `[τ_0 − days_after, τ_n + days_before]`; While-aspect: every Run touching `days`, plus one Day on each side), or a Rule's pair is not among the context's pairs, THEN THE rules module SHALL raise `RuleEvaluationError` naming the Rule, the needed interval and the context span.
6. THE span SHALL lie inside `sky.coverage(ephemeris)`; otherwise the `ValueError` from the sky module SHALL propagate.
7. THE longitudes of 12.3 SHALL come from the sky module, through an additive public function `sky.ecliptic_longitudes(ephemeris, body, times) -> numpy.ndarray` that returns, for a sequence of UTC datetimes, the same quantity as `sky.ecliptic_longitude` (same frame, same `[0, 360)` normalisation) in one vectorised evaluation. This is an addition to the sky-events API; it changes no existing sky function.

### Requirement 13: Purity, determinism and boundaries

**User Story:** As a maintainer, I want the rules module to be a pure function of its inputs, so that the exported JSON is reproducible and the module cannot trade or call out.

#### Acceptance Criteria

1. THE rules module SHALL perform no file or network I/O, read no clock or environment variable, print nothing, and use no random state.
2. THE rules module SHALL import only the standard library, `numpy`, `pandas`, `yaml` and `astral_autopsy.sky`. It SHALL NOT import `sky_ephemeris`, `market`, `engine`, `machine`, `report`, `seance`, `export` or `cli`.
3. FOR equal inputs, `parse_rule_file`, `build_sky_context` and `positions` SHALL return equal results.
4. THE rules module SHALL NOT mutate its arguments.
5. THE rules module SHALL contain no API keys, secrets, exchange clients, or exchange order, trade or account endpoints.
6. THE rules module SHALL NOT write to, or require edits of, any file under `rules/`.

### Requirement 14: Correctness properties

**User Story:** As a maintainer, I want the key invariants stated as "for any input" rules, so that they become Hypothesis property tests.

Ephemeris-based criteria quantify over Day ranges of 1 to 90 Days inside the Development period; pure criteria quantify over synthetic events and longitudes.

#### Acceptance Criteria

1. **Covers every Day once.** FOR ANY Rule and Day range, the frame index SHALL equal `days`: every requested Day appears exactly once, in order, and no other Day appears.
2. **Positions in the allowed set.** FOR ANY Rule and Day range, every `position` SHALL be in `POSITIONS`.
3. **Declared positions.** FOR ANY Rule and Day range, every `position` SHALL be among the Rule's Declared positions.
4. **Determinism.** FOR ANY Rule and Day range, two `positions` calls SHALL return frames equal under `pandas.testing.assert_frame_equal` with exact checks.
5. **Range additivity.** FOR ANY Rule and Days `a < b < c`, the frame for `[a, c)` SHALL equal the frame for `[a, b)` concatenated with the frame for `[b, c)`, with the same Sky context.
6. **Context independence.** FOR the Rules of `rules/astrologer.yaml` and a fixed Day range, frames computed with two Sky contexts of different spans SHALL be equal.
7. **From-to matches a reference.** FOR ANY synthetic sorted `from`/`to` event times and instants, the From-to state SHALL equal a brute-force reference (a loop over all events).
8. **Around matches a reference.** FOR ANY synthetic event times, `days_before`, `days_after` and instants, the Around state and reason SHALL equal a brute-force reference.
9. **While-aspect matches the instant orb.** FOR ANY Day in a range, the While-aspect state SHALL equal the orb condition computed independently with the scalar `sky.ecliptic_longitude` and `sky.aspect_orb`.
10. **From-to matches the instant functions.** FOR ANY Day whose Decision instant is more than `CROSSCHECK_GUARD_SECONDS` from every relevant event, the Mercury rule SHALL be SHORT exactly when `sky.is_retrograde` is True, and the lunar rule SHALL be LONG exactly when `moon_phase_angle` lies in `[270, 360) ∪ [0, 90)`.
11. **Reasons are traceable.** FOR ANY Rule and Day range, every active Day SHALL have a non-None `reason_event_id` that satisfies 10.7, and every From-to reason SHALL be a `from` event with `ts_utc <= τ`.
12. **Parser strictness.** FOR ANY valid Rule file mapping and ANY single mutation (unknown key, missing key, bad id, duplicate id, unknown kind, subtype, body or angle, boolean in a numeric field, orb out of range), `parse_rule_file` SHALL raise `RuleFileError`.

### Requirement 15: Development-period sanity check against reality

**User Story:** As a skeptic, I want the rules checked against counts computed independently before pre-registration, so that a misread window is caught before any backtest.

#### Acceptance Criteria

1. THE test suite SHALL compute the five Rules of `rules/astrologer.yaml` on the Days 2020-01-01 to 2023-12-31 with the real ephemeris and no market data.
2. THE test suite SHALL compare the results with the Development column of "Event counts" in `docs/astrologer-sources.md`, counting a window as a Run of consecutive non-FLAT Days and a Day as a non-FLAT Day:
   - `mercury-retrograde-short`: exactly 13 windows; 288 Days within ±15 (tolerance in design.md);
   - `lunar-eclipse-bearish-window`: exactly 10 distinct reason events, all `lunar_eclipse`; exactly 60 SHORT Days unless an eclipse falls exactly at 00:00:00 UTC (Requirement 7.3);
   - `venus-jupiter-benefic-long`: 17 windows within ±1; 96 Days within ±19;
   - `mars-saturn-hard-aspect-short`: 9 windows within ±1; 134 Days within ±11;
   - `lunar-new-long-full-short`: no FLAT Day, the share of LONG Days in `[0.45, 0.55]`, and 48 to 51 LONG windows (one per lunation; 4 years hold about 49.5 lunations).
3. THE test suite SHALL also check each While-aspect rule against sky aspect windows: for every Exact crossing of the rule's pair and angles in the Development period, every Decision instant in `[enter_utc + 600 s, leave_utc − 600 s]` SHALL be active.
4. IF a count falls outside its tolerance, THEN the code SHALL be investigated. The reference and the tolerance SHALL NOT be adjusted to make the test pass.
5. THE test suite SHALL NOT request positions for any Day of the Test period. Sky events and longitudes in the Sky context margins after 2023-12-31 are astronomy only and SHALL NOT be combined with market data.

### Requirement 16: Performance and test budget

**User Story:** As a maintainer, I want the rules tests to stay fast, so that the pytest hook on every `.py` save stays usable.

#### Acceptance Criteria

1. WHEN `build_sky_context` is called for the Development period with the pairs of `rules/astrologer.yaml`, it SHALL finish in under 30 seconds on a typical developer laptop.
2. WHEN `positions` is called for one Rule on the Development period with a prepared Sky context, it SHALL finish in under 1 second.
3. THE test suite SHALL run every ephemeris-based Hypothesis property test with at most 20 examples, `deadline=None`, and Day ranges of at most 90 Days.
4. THE test suite SHALL run pure property tests (no ephemeris) with Hypothesis default settings.
5. WHEN `tests/test_rules.py` runs with `de421.bsp` cached, it SHALL finish in under 60 seconds.
6. THE test suite SHALL NOT download anything, and ephemeris tests SHALL use the `ephemeris` fixture from `tests/conftest.py`.

## Resolved decisions

Each is fixed here, before any backtest, from mechanics and not from results.

1. **Decision instant.** Day `t` is evaluated at 00:00:00 UTC of Day `t+1` (the file's `evaluation` block). Positions are not shifted; the engine fills at the Day-`t+1` open.
2. **Event exactly at the instant counts** (`ts_utc <= τ`), for every shape. An instant is the end of Day `t`, and an event stamped at that second has occurred by then.
3. **Start state from a fixed warm-up plus a cross-check** (answer to the sky-events open question). Events in a 400-Day warm-up give both the state and the reason id; the single-instant sky functions check the state once. Requirement 6.3 and 6.4.
4. **"±3 days" is a closed interval of 3 × 24 h around the event's `ts_utc`**, evaluated at Decision instants: 6 Days per eclipse in general. The alternative, the eclipse's UTC date ±3 dates (7 Days), was rejected because it ignores the file's rule that a window is evaluated at the decision instant.
5. **While-aspect from positions, not events.** Activity uses the longitudes at each instant; events only provide the reason id.
6. **"Within 3°" is inclusive** (`orb <= orb_deg`).
7. **Overlapping windows with different positions are an error**, not a priority choice.
8. **FLAT reason ids** only for all-From-to rules (the `to` event that closed the state), None otherwise.
9. **No I/O in `rules.py`.** Callers read the file and pass its text.
10. **No Test-period seal in `rules`.** Positions are sky-only and contain no market information; the market module's Seal guards the data. Tests still never request Test-period Days (Requirement 15.5).
11. **`orb_deg` capped at 10°** (`MAX_RULE_ORB_DEG`). This keeps windows of different listed angles of one pair apart (listed angles are at least 30° apart), which the Run-based reason rule relies on (design.md). The file uses 3°.

## Open questions for the owner

**(a) Conviction "strength 2 = two events pointing the same way" under one rule per test.** Every Astrologer rule except the lunar rule has exactly one window shape, and the lunar rule's two windows never overlap. Within one rule, "two events pointing the same way" can only happen for an Around window whose events overlap (never for eclipses, which are at least about a month apart) or for a While-aspect rule whose orb is under 1° (the "exact aspect" case). "A cosmic storm (an eclipse, a retrograde and a hard aspect in the same week)" needs three different rules' states by definition. Possible readings: strength computed from the other pre-registered rules' states (that is voting, which "one rule per test" forbids), strength defined per rule from within that rule only (most rules then never reach strength 2 or 3), or a dedicated "combo" rule with its own definition. This spec builds no strength column. Not resolved here.

**(b) The Holm family.** The obvious family is 5 Astrologer rules × 2 assets × 2 modes = 20 tests, plus the Machine (2 × 2 = 4), and possibly the conviction question for each (doubling to 48, still ≤ 50). Facts relevant to the choice: three of the five rules (`mercury-retrograde-short`, `lunar-eclipse-bearish-window`, `mars-saturn-hard-aspect-short`) are SHORT-only, so in spot mode they are FLAT on every Day, and their spot Sharpe is the zero-variance case of the report spec. `venus-jupiter-benefic-long` is LONG-only, so its spot and futures runs differ only by funding. Counting those as separate tests spends correction budget on degenerate or near-duplicate tests. Not resolved here.

**(c) Ambiguities in `rules/astrologer.yaml`, with the recommended reading** (pinned in the requirements above unless the owner objects before the first backtest):

1. *Top-level `orb_deg: 3.0` versus per-window `orb_deg: 3.0`.* The file does not say what the top-level value governs. Recommended: it is the default for While-aspect windows that omit `orb_deg` (Requirement 4.12). Both values are 3.0 in the file, so every reading gives the same result.
2. *`around: {kind: lunar_eclipse}` with no subtype.* Recommended: all three eclipse types, matching the claim "(penumbral, partial or total)" (Requirement 4.7).
3. *"±3 days".* Recommended: the closed interval `[ts − 72 h, ts + 72 h]` evaluated at Decision instants, giving 6 SHORT Days per eclipse (Requirement 7, Resolved decision 4). The alternative "eclipse date ±3 calendar dates" gives 7. With 10 Development-period eclipses that is 60 versus 70 SHORT Days.
4. *"Within 3°": `<` or `<=`.* Recommended: `<=` (Requirement 8.3). The difference matters only when a longitude difference is exactly 3° at a midnight, which practically never happens.
5. *Which events count at the decision instant.* Recommended: `ts_utc <= τ` with the sky module's whole-second `ts_utc` (Requirement 6.2).
6. *`bodies: [jupiter, venus]` order.* Irrelevant to the separation; stored sorted (Requirement 4.10).
7. *File-level `assets`.* The positions do not depend on the asset. Recommended: `assets` only lists which markets the report backtests each rule on; the rules module validates it and otherwise ignores it.
8. *The comment "Verdicts are computed at 1x leverage" and "In spot mode SHORT is replaced by FLAT".* They describe engine and report behaviour. The rules module does not implement them (Requirement 5.5, 1.6).
