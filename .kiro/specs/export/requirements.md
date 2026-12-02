# Requirements Document: export

## Introduction

Astral Autopsy is an entertainment and educational project. It is **not financial advice**. There is no scientific evidence that astrology predicts returns. The literature reports small, contested lunar-phase and Mercury-retrograde effects in equities, usually explained by investor beliefs and not by causation, and crypto evidence is weak. The project is **paper trading only**: no exchange accounts, no API keys, no order endpoints. Shorts, leverage and funding are simulated from public historical data.

The export feature is the bridge between the Python lab and the browser theatre. The command `python -m astral_autopsy build --out web/data` turns the lab's development-period results into the static JSON files that the site reads. It answers one question: "Which files, with which numbers and which words, does the site get, so that every word agrees with every number and nothing of the sealed test period leaks?"

The data contract is **not defined here**. It is defined in `.kiro/specs/app/design.md` ("Data contract (`web/data/`)": general rules, rounding table, file list and size budgets, schemas, versioning) and `.kiro/specs/app/requirements.md`. This spec mirrors that contract: same paths, fields, rounding, envelopes, `build_id`, manifest written last with `sha256` and `bytes`, and sealed `test` blocks. Where the app spec is ambiguous or provisional, `design.md` of this spec resolves it and lists the resolution ("Resolutions of app-spec ambiguities").

This document contains no result. The numbers the export writes for the Family come from the code of the `report` module and must equal the committed development report `results/dev-report-2026-12-01.json` after rounding.

Scope of this first export (the critical path for the first working site):

- `manifest.json`, `sky/index.json`, `sky/<year>.json` for 2020 to 2027, `events/dev.json`, `market/dev.json`, `astrologer/rules.json`;
- `runs/astrologer/<rule>/<asset>-<mode>.json` for the 5 pre-registered rules × `BTCUSDT`, `ETHUSDT` × `spot`, `futures` (futures at leverages 1, 2 and 3);
- `chance/astrologer/<rule>/<asset>-<mode>.json` (1x) and `verdicts.json`;
- a small, deterministic, template-based text generator for séance, certificate and chart texts, inside the export module.

Out of scope:

- `machine/*`, `chance/machine/*`, `menu/*` and conviction certificates. The site shows the Machine as a placeholder; the manifest states which blocks are not built.
- The final evaluation of the test period. The export never loads, computes or writes a test-period market value or result.
- The web theatre itself (`web/` outside `web/data/`), owned by the `app` spec.
- Any change to `rules/astrologer.yaml`, to the report's pinned statistics, or to the engine's mechanics.
- Any claim that a strategy is profitable or that sky events move prices.

## Glossary

- **Export module**: `src/astral_autopsy/export.py`.
- **Export run**: One execution of `python -m astral_autopsy build`. (The app spec's word "Build" means the frontend build; this spec does not use it for the export.)
- **Out directory**: The directory given by `--out`, normally `web/data/`.
- **Data file**: One JSON file written by an Export run, as listed in the app design's file list.
- **Data contract**: The app design's section "Data contract (`web/data/`)", including the resolutions in this spec's design.
- **Envelope**: The fields `schema`, `schema_version` and `build_id` at the top of every Data file.
- **Display string**: A field with the suffix `_display` (or a string in a certificate's `lines`) that holds a number already formatted for reading.
- **Generated text**: A field with the suffix `_text`, a `texts` entry, or `seance_text`, produced by the Text generator.
- **Text generator**: The template-based function set inside the Export module that writes every Generated text from Display strings and fixed words only.
- **Reference report**: The committed file `results/dev-report-2026-12-01.json`, written by `dev-report`.
- **Dev report object**: The `report.DevReport` that an Export run obtains by calling `report.build_dev_report`.
- **Family**, **Test key**, **Verdict**, **Null**, **Circular shift**, **Detection limit**: as defined in the report requirements.
- **Featured run**: One rule × asset × mode, with its equity at each leverage that the mode allows.
- **Cloud**: The bounded sample of null equity curves in a Chance file.
- **Development period**: `[2020-01-01, 2024-01-01)` UTC, 1461 Days (`market.DEV_START`, `market.DEV_END`).
- **Test period**: `[2024-01-01, 2026-11-01)` UTC (`market.TEST_START`, `market.TEST_END`).
- **Sealed**: A `test` block that is exactly `{"status": "sealed"}`, and the state in which no Data file holds a test-period price, return, equity, trade, null value, Sharpe, p-value or verdict.
- **Sky snapshot**: The geocentric apparent, tropical ecliptic-of-date positions of the ten supported bodies at 00:00 UTC of one calendar day.
- **Covered range**: 2020-01-01 to 2027-12-31, the days with a Sky snapshot.
- **Fixture export**: An Export run on synthetic or sample inputs with `fixture: true` in its manifest, used only by tests.
- **Budget**: The per-file raw and gzip size limits of the app design's file list.

## Requirements

### Requirement 1: The `build` command

**User Story:** As the owner, I want one command that writes the whole data directory from the lab's code and inputs, so that the published numbers are reproducible and not hand-edited.

#### Acceptance Criteria

1. THE CLI SHALL offer the subcommand `build` with the options `--out` (required), `--data-root` (optional, the market data root as in `dev-report`) and `--check` (optional flag), and no other option. In particular it SHALL offer no option that changes periods, rules, seeds, null sizes, cloud sizes, rounding or the test-period state.
2. THE Export run SHALL use one pinned build configuration (`export.DEFAULT_BUILD_CONFIG`, design.md "Build configuration"); the CLI SHALL refuse any other configuration.
3. IF `report.DEFAULT_FAMILY_PENDING_OWNER` is `True`, THEN THE Export run SHALL write nothing and exit with code 5.
4. IF the Out directory lies inside `data/sample/`, `.kiro/`, `results/`, `rules/`, `src/`, `tests/` or `docs/`, THEN THE Export run SHALL write nothing and exit with code 2.
5. IF the Out directory exists and contains any file (other than `.gitkeep`) that is not listed in a `manifest.json` previously written there by an Export run with `fixture: false`, THEN THE Export run SHALL write nothing, list the unexpected files, and exit with code 2.
6. IF market data, the rules file, `docs/astrologer-sources.md`, the Reference report or the ephemeris cannot be read or fail their checks, THEN THE Export run SHALL write nothing and exit with a non-zero code (3 for market data, 4 for the other inputs).
7. WHEN `--check` is given, THE Export run SHALL build every Data file in memory, compare it byte for byte with the files in the Out directory, write nothing, and exit with code 0 only if the set of files and every byte are identical (code 9 otherwise, naming the differing files).
8. THE Export run SHALL log the duration of each stage (design.md "Runtime") at INFO level and SHALL NOT print any test-period value (none exists in memory).

### Requirement 2: The sealed test period

**User Story:** As the owner of the pre-registration, I want the export to be unable to leak the test period, so that the site can ship before the final evaluation.

#### Acceptance Criteria

1. THE Export module SHALL NOT pass `unseal_test` to any market function, and its source SHALL NOT contain the string `unseal_test`.
2. THE Export run SHALL load candles and funding only for `[market.DEV_START, market.DEV_END)`.
3. EVERY `test` block in every Data file SHALL be exactly `{"status": "sealed"}`, `manifest.test_period` SHALL be exactly `{"status": "sealed"}`, and every certificate's `alive` SHALL be `null`.
4. THE Export run SHALL NOT write any field whose value is derived from a market value, return, equity, trade, null or statistic of a day on or after 2024-01-01.
5. Sky snapshots for 2024 to 2027 (`sky/2024.json` to `sky/2027.json`) SHALL contain astronomy only (signs, tenths of a degree, retrograde flags, Moon phase).
6. A calendar date string (`YYYY-MM-DD`, alone or as the date part of an instant) on or after 2024-01-01 SHALL appear only in: `sky/*.json`; `manifest.periods.test`; `manifest.sky.covered_end_day`; the `ts_utc` and `id` of an entry of `events/dev.json` (an astronomical instant referenced by a development-period window); nowhere else, and never inside a Generated text.
7. Before publishing, THE Export run SHALL run the seal scan of design.md ("Seal guards") over every Data file and SHALL publish nothing if the scan finds a violation (exit code 7).

### Requirement 3: Statistics come from the report module

**User Story:** As a skeptic, I want the site's Sharpe values, p-values and verdicts to come from the same code that produced the committed report, so that the export cannot invent or drift from the statistics.

#### Acceptance Criteria

1. THE Export module SHALL obtain every Sharpe value, null value, `k`, `n_null`, p-value, Holm result, detection limit, status and buy-and-hold reference statistic from a `report.DevReport` (in the Export run: from `report.build_dev_report`) or from public `report` functions. It SHALL NOT re-implement the Sharpe ratio, the null, the p-value, the Holm correction or the detection limits.
2. THE Export module SHALL obtain equity curves, trades and liquidations from `engine.run`, and Cloud curves from `report.null_equity_curves`.
3. THE Cloud of a Test SHALL use the first `n_curves` offsets of that Test's `null.offsets`, in drawn order. Before publishing, THE Export run SHALL check that the Sharpe values of these curves' daily returns, computed by `report.sharpe` from `engine.returns_fast` on the same shifted codes, equal the first `n_curves` values of `null.sharpes` exactly.
4. Before writing anything, THE Export run SHALL compare the Dev report object with the Reference report (design.md "Reference gate") and SHALL publish nothing if any compared value differs after the rounding of Requirement 5 (exit code 6). Integer fields (`k`, `n_null`, `n_admissible`, `n_active`, `trade_count`, offsets) and strings (`status`, `method`, keys, `rules_sha256`) SHALL be compared exactly.
5. THE values the Data files show for every Test of the Reference report (development Sharpe, `k`, `n_null`, p, Holm p, `m`, detection limit and its kind, status, `holm_pass`, `untestable`, null median, buy-and-hold Sharpe and total return) SHALL equal the Reference report's values after the rounding and formatting of Requirement 5, and a test SHALL check this on the committed `web/data/`.
6. THE 1x Sharpe of a Featured run, computed from the export's own `engine.run`, SHALL equal the Dev report object's development Sharpe of the same Test exactly.

### Requirement 4: Envelope, serialisation, `build_id` and determinism

**User Story:** As a maintainer, I want byte-identical files for identical inputs, so that the committed data can be reproduced and reviewed.

#### Acceptance Criteria

1. EVERY Data file SHALL be a JSON object with `schema` (`"astral-autopsy/<name>"`, names in design.md "Schemas"), `schema_version` (1 for every file in this version) and `build_id`.
2. THE Export module SHALL serialise with `json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)` plus one trailing `"\n"`, encoded as UTF-8, after rounding every float and normalising `-0.0` to `0.0`. A missing value SHALL be `null`.
3. THE `build_id` SHALL be the lowercase hex sha256 of the canonical JSON (the serialisation of 4.2) of the export inputs listed in design.md ("build_id"), and SHALL NOT contain or depend on a time, a host name, a user name, an absolute path or an environment variable.
4. THE Export module SHALL NOT read the wall clock, global random state or environment variables in the code that builds Data files, and SHALL take every date from the build configuration or from the `market` constants.
5. WHEN two Export runs (in separate processes) are given the same inputs, THE Data files SHALL be byte-identical.
6. THE order of every array SHALL be defined by the data, never by a Python `set`, dict insertion of unordered sources, or a value-based sort of results: rules in file order, assets in `market.SYMBOLS` order, modes in `("spot", "futures")` order, Family keys in Family order, events in `sky.detect` order, nulls in drawn order.
7. THE Export run SHALL write `manifest.json` last. Its `files` list SHALL contain one entry per other Data file, sorted by `path`, with `path`, `schema`, `schema_version`, `bytes` and `sha256` of the exact written bytes. The manifest SHALL NOT list itself.

### Requirement 5: Rounding and Display strings

**User Story:** As a visitor, I want every number to read the same in a sentence, a certificate and a table, so that no two places disagree.

#### Acceptance Criteria

1. THE Export module SHALL round numbers as the app design's rounding table states (equity 4 decimals; cloud equity as integer thousandths; prices 2; trade P/L 4; Sharpe 3; Holm p 4; detection limit 6; longitudes as integer tenths of a degree within a sign plus a sign index; Moon phase angle as integer degrees), with the pinned rounding function of design.md ("Rounding"): decimal half-up on the shortest `repr` of the float.
2. EVERY Display string SHALL be formatted by one of the pinned formatters of design.md ("Display formats") directly from the unrounded value, with U+2212 MINUS SIGN for negative values and no negative zero (`"−0.00"` never appears).
3. THE p-value Display string SHALL be computed from the integers `k` and `n_null` exactly as `(k + 1) / (n_null + 1)`, rounded to 4 decimals, followed by `" (<k + 1> in <n_null + 1>)"`.
4. THE Export module SHALL round each longitude to 0.1° on the full longitude first (`lon10 = floor(lon × 10 + 0.5) mod 3600`) and only then split it into `sign = lon10 div 300` and `deg10 = lon10 mod 300`, so that no Display reads "30.0°" of a sign.
5. THE Export module SHALL provide the reference function `format_sign_degree(sign, deg10)` that produces the act-1 text the app design pins, and a test SHALL check it for all 12 × 300 inputs.
6. WHEN a Display string and a Generated text refer to the same value, THE Generated text SHALL contain the identical string.

### Requirement 6: `manifest.json`

**User Story:** As the site, I want one small entry file that tells me what exists, which version it is and what is not built yet.

#### Acceptance Criteria

1. THE manifest SHALL contain the fields of the app design's manifest schema: `contract_version` (1), `package_version`, `fixture`, `inputs`, `disclaimer`, `periods`, `test_period`, `stake`, `costs`, `sky`, `files`.
2. THE `disclaimer.full` paragraphs SHALL equal the three bullets of product.md's "Mandatory disclaimer" with Markdown emphasis removed, and a test SHALL compare them with `.kiro/steering/product.md`.
3. THE manifest SHALL contain `availability`, an object that states for each block whether it is built: `astrologer`, `chance_astrologer`, `verdicts` are `"built"`; `machine`, `chance_machine`, `menu`, `conviction` are `"not_built"` in this version.
4. THE manifest SHALL contain `methods`, an object of Generated texts that state the fill timing, the costs, that futures are priced from spot candles (klines from `data.binance.vision/data/spot/`) with funding from the USDⓈ-M perpetual (`futures/um`), that the funding events of a UTC day are charged on that day as a documented approximation, and that leverage changes risk and can trigger liquidation while verdicts use 1x.
5. THE manifest SHALL state the stake (10 000 paper USDT) once, and every equity value in every Data file SHALL be a multiple of that stake.

### Requirement 7: Sky snapshots (`sky/index.json`, `sky/<year>.json`)

**User Story:** As a visitor in act 1, I want the real sky of my date, computed by the lab, so that the wheel shows astronomy and not a browser approximation.

#### Acceptance Criteria

1. THE Export run SHALL write `sky/<year>.json` for every year 2020 to 2027, with one Sky snapshot per calendar day at 00:00:00 UTC, so that the Covered range is 2020-01-01 to 2027-12-31.
2. EACH Sky snapshot SHALL contain, for each of the ten supported bodies (Sun to Pluto, `sky.SUPPORTED_BODIES` order), the sign index and the tenths of a degree within the sign, computed from `sky.ecliptic_longitudes` (geocentric apparent, tropical ecliptic of date).
3. FOR every body except the Sun and the Moon, THE Export run SHALL write a daily retrograde flag `retro[D] = 1` exactly WHEN `wrap180(λ(D+1 00:00) − λ(D 00:00)) < 0`, where `λ` is the unrounded longitude from `sky.ecliptic_longitudes`; otherwise 0. The flag SHALL be computed in Python; the site never derives it.
4. EACH Sky snapshot SHALL contain the Moon phase angle (Moon minus Sun longitude, mod 360, as `sky.moon_phase_angle` defines it) as an integer degree 0..359, and a phase-name index 0..7 from the pinned bins of design.md.
5. THE `sky/index.json` file SHALL list the bodies, the 12 signs, the 8 Moon phase names and the year files, in fixed order.
6. THE Mercury retrograde flags SHALL agree with the development-period `mercury_retrograde` events on every day whose interval `[D 00:00, D+1 00:00)` contains no Mercury station, and a test SHALL check this.
7. Tests SHALL check the snapshots against published reference dates (design.md "Astronomy references"): Moon phase names on known new and full moon dates, and retrograde flags inside known retrograde periods of Mercury, Venus, Mars, Jupiter, Saturn and Pluto.

### Requirement 8: `events/dev.json`

**User Story:** As a visitor in act 2 and in the trace panel, I want every sky event that a trade cites, with its instant and the bodies' positions.

#### Acceptance Criteria

1. THE events file SHALL contain every event that `sky.detect` returned for the Astrologer rules' sky context with `ts_utc` in the Development period and a kind the rules use (`moon_phase`, `mercury_retrograde`, `lunar_eclipse`, and `aspect` for the rule pairs), plus every event id referenced by an exported trade (entry or exit reason) even if its instant lies outside the Development period.
2. EVERY `reason_event_id` and `exit_reason_event_id` in every run file SHALL resolve to exactly one entry of the events file, and a test SHALL check this.
3. A synthetic aspect-window id (prefix `rules.SYNTHETIC_WINDOW_PREFIX`) SHALL appear as an entry with `synthetic: true`, whose `label_text` states that no exact aspect occurred in that window.
4. EACH entry SHALL carry `lon10` for each of its bodies at the event instant (integer tenths of a degree, 0..3599, rounded as in 5.4) and a `day` index relative to the period's `start_day` (it may be negative or at least `n_days` for referenced events outside the period).
5. THE events SHALL keep the order of `sky.detect`; referenced events outside the period and synthetic entries SHALL be merged by `(ts_utc, id)`.

### Requirement 9: `market/dev.json`

**User Story:** As a visitor in act 2, I want the prices and the buy-and-hold reference, with an honest caveat where the reference misleads.

#### Acceptance Criteria

1. THE market file SHALL contain, per asset, the development-period daily close prices (spot candles) rounded to 2 decimals, and the price-axis extent `[min, max]`.
2. THE market file SHALL contain the buy-and-hold reference equity at 1x for each asset and mode (`"<asset>|<mode>"`), labelled `sample: "dev"`, `label: "reference_only"`, with its Sharpe and total-return Display strings equal to the Dev report object's buy-and-hold values.
3. EVERY futures buy-and-hold series SHALL carry a `caveat_text` Generated text that states that the reference buys a fixed number of units on the first day and never rebalances (so it is 1x only at entry), the funding it paid as a share of the stake (a Display string next to it), and its liquidation day WHERE it was liquidated. Spot series SHALL carry `caveat_text: null`.
4. Equity values after a liquidation SHALL be `0.0`, and the series SHALL carry its liquidation record (day and Generated text) or `null`.

### Requirement 10: `astrologer/rules.json`

**User Story:** As a visitor, I want each pre-registered rule in plain words with its source, exactly as it was registered.

#### Acceptance Criteria

1. THE rules file SHALL list the rules of `rules/astrologer.yaml` in file order, each with `id`, `claim` (verbatim), `source_text`, `source_ref`, `windows_text` and `declared_positions`, plus `preregistered_on` and `rules_sha256` (sha256 of the file bytes).
2. THE `windows_text` SHALL be generated from the parsed windows (`rules.parse_rule_file`) by templates per window shape, and SHALL state the position, the window bounds, the orb, and that the position is FLAT outside the windows.
3. THE `source_text` SHALL be taken from the "Sources" cell of the rule's row in the "Candidates" table of `docs/astrologer-sources.md`, with Markdown removed. IF a rule id has no row, THEN THE Export run SHALL fail with code 4.
4. THE Export module SHALL NOT write to `rules/astrologer.yaml` or `docs/astrologer-sources.md`.

### Requirement 11: Run files (`runs/astrologer/<rule>/<asset>-<mode>.json`)

**User Story:** As a visitor in act 2, I want to watch the rule trade, switch leverage by lookup and follow each trade to its event.

#### Acceptance Criteria

1. THE Export run SHALL write one run file per rule × asset × mode (20 files), with the `dev` block of the app design's run schema and `test: {"status": "sealed"}`.
2. FOR futures runs THE `dev` block SHALL hold leverages `"1"`, `"2"`, `"3"`, and FOR spot runs only `"1"`; each leverage SHALL have its own equity series, extent, liquidation record and summary, from `engine.run` with that leverage.
3. `rule_positions` SHALL be the run-length encoding `[start_index, length, code]` of the rule's decisions before the spot mapping, and `held` the run-length encoding of the held positions after the spot mapping and the next-open shift (`held[0] = 0`, `held[t] = decision[t−1]`), independent of leverage. Both SHALL cover every day of the period exactly once.
4. THE trade list SHALL have one entry per maximal run of equal non-zero `held` codes, with the leverage-independent fields stored once (days, fill price Display strings, reason event ids, `seance_text`) and per-leverage fields in `by_leverage` (`exists`, `exit_reason`, `pnl`, `pnl_display`, `funding_display`, `costs_display`, and `liquidation_day` WHERE `exit_reason` is `"liquidation"`).
5. A trade that the account never opens at a leverage because it was already liquidated SHALL have `{"exists": false}` for that leverage.
6. `pnl`, `funding_display` and `costs_display` SHALL be fractions of the account equity at the trade's entry (`entry_equity` of `engine.run`), with the sign of their effect on equity (funding paid and costs are negative).
7. EVERY liquidation SHALL be reported with its day, its price Display string, `gapped`, and a Generated text; equity SHALL be `0.0` from the liquidation day on, never negative.
8. EVERY 2x and 3x summary text SHALL say that leverage changes risk and can trigger liquidation and that verdicts use 1x, and no Generated text SHALL say or imply that leverage cannot change Sharpe.
9. A spot run whose rule only declares SHORT windows SHALL be written as an always-FLAT run (equity 1.0 every day, no trades, `spot_mapped: true`), with `untestable` and `untestable_text` from its Verdict.

### Requirement 12: Chance files (`chance/astrologer/<rule>/<asset>-<mode>.json`)

**User Story:** As a visitor in act 4, I want the rule's curve inside a cloud drawn from the same Chance that produced its p-value.

#### Acceptance Criteria

1. THE Export run SHALL write one Chance file per rule × asset × mode at 1x (20 files), with the app design's Chance schema and `test: {"status": "sealed"}`.
2. `sharpes` SHALL be the Test's `null.sharpes` in drawn order, rounded to 3 decimals; `n_null`, `n_admissible` and `method` SHALL equal the Verdict's.
3. THE histogram SHALL be computed in Python by the pinned bin rule of design.md ("Histogram") from the exported `sharpes`, with counts that sum to `n_null`.
4. THE Cloud SHALL hold `n_curves = min(100, n_null)` curves (100 = `report.CLOUD_SAMPLE_SIZE`), built from the first `n_curves` offsets in drawn order (Requirement 3.3), decimated to every 7th day from day 0 plus the last day, stored as integer thousandths of the stake, together with the rule's own 1x curve and the buy-and-hold curve on the same days, and the offsets used (`cloud.offsets`).
5. WHEN the Test is untestable (`method = "degenerate_constant"`), `sharpes` SHALL be empty, `histogram` and `cloud` SHALL be `null`, and `untestable_text` SHALL say why.
6. FOR futures Tests, THE Chance file SHALL carry the futures buy-and-hold caveat text next to `buy_and_hold_milli`.

### Requirement 13: `verdicts.json`

**User Story:** As a visitor in act 5, I want a certificate per pre-registered test whose words come from its numbers.

#### Acceptance Criteria

1. THE verdicts file SHALL contain `family` (keys in Family order, `m`, `alpha_display`, `family_complete`, `pending`, `pending_owner`, Generated `text`), `oracle_summary_text` (`astrologer` generated, `machine: null`) and `certificates`.
2. THE certificates SHALL be one per Verdict of the Dev report object: first the Family members in Family order, then the descriptive (spot) Tests in rule file order and asset order. Pending Family members (the Machine) SHALL have no certificate; they SHALL be listed in `family.pending`, and `family.text` SHALL explain that they count with p = 1 until built.
3. EACH certificate SHALL carry the fields of the app design's certificate schema; `status`, `holm_pass`, `untestable` and `in_family` SHALL be copied from the Verdict; `alive` SHALL be `null`.
4. WHEN a Verdict's detection limits carry the reason `non_positive_gap`, or the permutation limit is not positive, THE certificate SHALL use the analytic limit as its headline (`detection_kind: "analytic"`) and add the reason to `notes.warnings`. WHEN neither limit exists, `lines.detection` SHALL be `null` and the detection text SHALL say that the rule never held a position in that mode.
5. A `dev_fail` certificate's Generated texts SHALL say plainly that the cause of death is chance and that a rule failing the development stage cannot be alive whatever the sealed test period shows.
6. A `dev_pass` certificate's Generated texts SHALL say that it survived the development stage only, that the test period is sealed and decides, and SHALL NOT call the rule alive or say it works.
7. A `descriptive` certificate's Generated texts SHALL say that the Test is not in the pre-registered family and receives no verdict.

### Requirement 14: Generated text

**User Story:** As the owner, I want the theatre in the wording and the honesty in the substance, so that no sentence contradicts a number or claims an edge.

#### Acceptance Criteria

1. THE Text generator SHALL be deterministic and template-based (no LLM, no randomness), and SHALL fill templates only with Display strings, integers formatted by the pinned formatters, names from the data (rule ids, asset names, body and sign names) and day strings.
2. EVERY number that appears in a Generated text SHALL be equal, character for character, to a Display string or formatted integer of the same Data file object, or be one of the fixed constants listed in design.md ("Text rules"), and a test SHALL check this for every Generated text of a build.
3. NO Generated text SHALL contain a phrase of the forbidden list in design.md ("Text rules"), which includes claims that a rule or strategy works, is profitable, predicts, or that the planets move markets, the phrase "alive, for now" while the test period is sealed, and any sentence saying leverage cannot change Sharpe.
4. EVERY trade SHALL have a `seance_text` chosen by the kind, subtype and position of its entry reason event; séance texts SHALL contain no numbers.
5. EVERY chart in the run and Chance files SHALL have an `alt_text` that states what the chart shows using the same Display strings.

### Requirement 15: Size budgets

**User Story:** As a visitor on a phone, I want small files, and as the owner I want to know before publishing if a file is too large.

#### Acceptance Criteria

1. Before publishing, THE Export run SHALL measure every Data file's raw size and gzip size (level 6, `mtime = 0`) and compare them with the Budgets of the app design's file list (sealed state).
2. IF a Data file exceeds its Budget, THEN THE Export run SHALL publish nothing, report every file with its measured sizes and its Budget, and exit with code 7. THE Export module SHALL NOT trim content, change rounding or change the Cloud size to meet a Budget.
3. A test SHALL check the committed `web/data/` against the same Budgets, and a test SHALL check the Fixture export's files against the same Budgets, unscaled (a check of the mechanism only).

### Requirement 16: Safe writing

**User Story:** As a collaborator, I want the export never to clobber files it does not own, and never to leave a half-written data directory that looks complete.

#### Acceptance Criteria

1. THE Export run SHALL build and validate every Data file in memory before writing any file.
2. THE Export run SHALL write each Data file atomically (a temporary file in the same directory, then rename), the manifest last.
3. AFTER writing the new manifest, THE Export run SHALL delete only the files that the previous manifest listed and the new one does not, and empty directories they leave.
4. THE Export run SHALL NOT delete or overwrite any file outside the Out directory, and SHALL NOT touch `web/` outside the Out directory.

### Requirement 17: Runtime

**User Story:** As the owner, I want the export to finish in minutes, by reusing the report instead of recomputing statistics twice.

#### Acceptance Criteria

1. THE Export run SHALL detect sky events once (one `rules.build_sky_context`) and reuse its events for positions and for the events file.
2. THE Export run SHALL compute the 20 nulls of 1000 shifts once (inside `report.build_dev_report`) and reuse their offsets and Sharpe values for the Chance files.
3. THE Export run on the full Development period SHALL finish within 10 minutes on the owner's development machine; the measured duration SHALL be reported in the task summary of the real export task.

### Requirement 18: Tests

**User Story:** As a maintainer, I want the export's promises checked offline and deterministically.

#### Acceptance Criteria

1. THE export tests SHALL live in `tests/test_export.py`, run offline with `uv run pytest -q`, and use only synthetic inputs, `data/sample/`, the cached ephemeris (through the existing `ephemeris` fixture), the Reference report and the committed `web/data/`.
2. THE tests SHALL never load, compute, print or inspect a test-period market value or result.
3. Tests that need the ephemeris SHALL be marked `slow` (as `tests/conftest.py` does) and together take at most 90 seconds.
4. THE tests SHALL cover at least the properties listed in design.md ("Testing strategy"): byte-identical output across processes; envelope and schema shape of every file; sealed blocks and the seal scan (including a negative case); no `unseal_test`; rounding and Display formats; words agree with numbers; forbidden phrases; Cloud offsets and Sharpe equality with the null; trade reasons resolve; run-length encodings cover every day; spot never short and never leveraged; balance never negative; a hand-computed trade case; astronomy references; consistency with the Reference report; size Budgets; safe writing.
5. No export test SHALL be skipped when the task that adds it is marked done.

### Requirement 19: Data for the method plates (design round 2026-12, step 3)

**User Story:** As a visitor, I want small explainers that show how Holm and the detection limit work on the real numbers, without the browser computing any of them.

#### Acceptance Criteria

1. `verdicts.json` `family.holm_steps` SHALL list every Family member once, in the order of the report's Holm ranks (raw p ascending, ties by test key; pending members enter with p = 1 and therefore come last), each as `{test_key, rank, oracle, rule_name, asset, p, p_display, divisor, threshold, threshold_display, passes, stops_here, pending}`. `p` is the raw p rounded to 4 decimals and `p_display` is `fmt_p_value(k, n_null)` (`"1.0000"` for pending members); `divisor = m − rank + 1`; `threshold = alpha / divisor` rounded to 6 decimals and `threshold_display` the same value with 4 decimals half-up.
2. `passes` SHALL be copied from the report's Holm result. `stops_here` SHALL be true for the first member (by rank) that does not pass and false for all others; no member after it passes. THE Export run SHALL fail if the staircase disagrees with the report (a passing member with p not below its threshold, or a first failure with p below its threshold).
3. EACH in-family, testable certificate SHALL carry `holm_bar_sharpe` (3 decimals) and `holm_bar_sharpe_display` (`fmt_sharpe`): the smallest value s of the Test's own null Sharpe values such that a rule with Sharpe s would pass the first Holm step, `m × (k(s) + 1) / (n_null + 1) < alpha` with `k(s) = #(null ≥ s)` (the report's p formula and its strict Holm rule). Both SHALL be `null` for descriptive or untestable certificates, and when no null value passes.
4. These fields SHALL be development-period only, SHALL NOT change any existing number, and tests SHALL check the staircase and the stop rule against `report.holm` (a hand-computed case and a property test) and the bar against `report.p_value`.

### Requirement 20: The sky chart (`sky/chart.json`, design round 2026-12, step 4)

**User Story:** As a visitor, I want a real star map of the moment instead of a zodiac wheel, with the planets among the real stars, without the browser computing any position.

#### Acceptance Criteria

1. THE Export run SHALL write `sky/chart.json` (schema `astral-autopsy/sky-chart`, schema_version 1, the build's `build_id`) from the vendored `data/catalogue/d3-celestial/` files, with `frame` "geocentric apparent ecliptic of date", `star_epoch` "2022-01-01T00:00:00Z" and a `notes` string that states that proper motion (and annual aberration and parallax) are ignored.
2. `stars` SHALL hold every catalogue star with magnitude ≤ 4.5 whose ecliptic latitude at `star_epoch` is ≥ −40°, converted once from J2000 with Skyfield's `ecliptic_frame` (`sky.j2000_to_ecliptic_of_date`), as integer `[lon10, lat10, mag10, bv100 or null]`, sorted by magnitude (brightest first, ties by Hipparcos number).
3. `lines` SHALL hold, per constellation with at least one line vertex at latitude ≥ −40°, `{id, name, segments}` converted the same way; `labels` SHALL hold `{id, name, lon10, lat10, rank}` from `constellations.json` for label points at latitude ≥ −40°.
4. `bodies` SHALL hold the geocentric apparent ecliptic latitudes (`sky.ecliptic_latitudes`) of the Moon and the eight planets at 00:00 UTC of every day of the export period (2020-01-01 to 2023-12-31) as `lat10[body]`, with `start_day` and `n_days`; no day on or after 2024-01-01 (seal scan). Longitudes, retrograde flags and the Moon's phase stay in the sky-year files.
5. THE Export run SHALL copy the catalogue's LICENSE byte for byte to `sky/LICENSE-d3-celestial.txt`, listed in the manifest with schema `astral-autopsy/licence-text` (the only Data file that is not JSON), and SHALL record `catalogue_sha256` in `manifest.inputs`.
6. THE chart SHALL NOT change any other Data file except the manifest: `build_id` does not include the catalogue (its hash is recorded in the manifest and in the chart's `source`).
7. Budgets: `sky/chart.json` 91 KB raw / 19 KB gzip (first export + 25 %), the licence 2 / 1 KB. Tests SHALL check frame sanity (Regulus +0.46°, Spica −2.05°, Polaris +66.10° ecliptic latitude; the Moon within ±5.4°, Pluto within ±18°), counts, sorting, the last day and the budget.

### Requirement 21: The Machine's development results (design R27, Machine track run 5)

**User Story:** As a visitor in acts 3 to 5, I want the Machine's walk-forward runs, its own Chance, its certificates and the "new astrology" of act 3, with the same guarantees as the Astrologer's files.

#### Acceptance Criteria

1. THE Reference report SHALL be `results/dev-report-2026-12-02.json` (complete m = 12 family). THE Export run SHALL read `results/machine-dev-2026-12-02.json` (`BuildConfig.machine_results`), pass its Verdicts to `report.build_dev_report` through `report.machine_dev_verdicts`, and pass the reference gate (Astrologer numbers identical; Holm fields compared like every other field).
2. THE Export run SHALL regenerate, through the machine module, the sky features, each asset's walk-forward and in-sample tree, and the position codes of the first `n_curves` Null draws of each Machine Test (their stored rotation numerators, in drawn order). IF a regenerated walk-forward or in-sample code differs from the stored one, THEN it SHALL publish nothing (exit 6).
3. THE Export run SHALL write `runs/machine/<asset>-<mode>.json` (run schema, `oracle: "machine"`, `dev.sample: "walk_forward"`, futures at 1x/2x/3x), whose trades carry `reason_rule` ({model_id, leaf}) and null event ids, and `chance/machine/<asset>-<mode>.json` (Chance schema, `method: "label_shuffle"`, `cloud.offsets` = rotation numerators, `offsets_kind: "rotation_numerator"`, `n_liquidated`). The cloud gate SHALL check that the Sharpe values of the regenerated draws' returns equal the stored null's first `n_curves` values exactly.
4. `verdicts.json` SHALL carry the two Machine Family certificates and the two descriptive spot ones (after the Astrologer's descriptive ones), `family.n_machine`, no pending member, the Machine's real p-values in `holm_steps`, and `oracle_summary_text.machine` generated from the Machine certificates.
5. THE Export run SHALL write `machine/act3.json` (schema `astral-autopsy/machine-act3`): per asset the final-dev tree's Horoscope as readable rules (Sun-sign conditions named as seasons, Moon arcs in plain words) with how often each fired, the in-sample curve labelled `in_sample` with a caption that it is not a test, a monthly walk-forward summary and the doctrine timeline (B8), the Book trio in its fixed order with doctrines and cell tables, the strong-cell comparison, the prophecy (Sharpe, p, held, sign-keep, drivers, the 671-shift null in plain words), and the reveal (`book_reveal`) stored apart from the Books. Every number in its texts SHALL be a Display string or integer of the same object.
6. `manifest.availability` SHALL state `machine`, `chance_machine` and `machine_act3` as built, and `manifest.inputs` SHALL carry `machine_results_sha256`; `build_id` SHALL include that hash and the scikit-learn version. Without Machine inputs (fixtures, synthetic tests) nothing changes.
7. Budgets (first real Machine export + 25 %, rounded up to the next KB): `runs/machine/*` 185 / 19 KB, `chance/machine/*` 141 / 42 KB, `machine/act3.json` 135 / 27 KB.

### Requirement 22: Picking up the single final evaluation (design R30)

**User Story:** As a visitor after the owner's single final evaluation, I want the test years shown from the final file only, with words that follow from the numbers and from the rule written down before testing.

#### Acceptance Criteria

1. WHEN `results/final-record.json` is absent, THE Export run SHALL write every `test` block as exactly `{"status": "sealed"}` and the manifest's `test_period` as `{"status": "sealed"}`; nothing changes from the sealed export, including `build_id`.
2. WHEN the record is present, THE Export run SHALL check, before anything is built (exit 4 on any failure): the record has the schema `astral-autopsy/final-record`; it names a `results/final-<date>.json` file whose sha256 equals the record's; that file has the schema `astral-autopsy/final`; and the rules, development report and machine-dev files it names have their recorded sha256. THE Export run SHALL never run the final evaluation itself.
3. THE manifest's `test_period` SHALL become `{"status": "evaluated", path, sha256, record_path, record_sha256, date, label_text}`; `build_id` SHALL include the final file's and the record's sha256.
4. Each run file's `test` block SHALL carry the test-period equity (multiples of the stake, 4 decimals) at 1x and, in futures, the 2x and 3x views (marked descriptive), extents, liquidations, summaries and generated texts. Each Chance file's `test` block SHALL carry the null Sharpe values, histogram, median, `above_median`, a bounded cloud (no buy-and-hold curve) and its method and rank texts, and SHALL carry no p-value, no rank count, no Holm field and no detection limit.
5. Each certificate's `test` block SHALL carry `sharpe_display`, `sharpe_value` (3 decimals), `chance_median_display`, `chance_median_value` (3 decimals or null), `above_median`, `alive`, `dev_status` and generated `heading_text`, `cause_text`, `verdict_text` and `short_text`. IF the final file's `alive` does not follow from its development status and its numbers (`report.alive`), or its family membership or status disagree with the certificate, THEN the export SHALL publish nothing (exit 6). A `dev_fail` test SHALL be "Cause of death: chance" whatever its test-period numbers.
6. `verdicts.family.final` SHALL carry `n_tests`, `n_alive`, `n_dev_pass`, `n_above_median`, the above-median rows, `verdict_text` (for example "All 12 are dead. Cause: chance. None passed the first stage, so the test years could not save them."), `above_text` and `intro_text`, generated from the filled certificates only. `above_text` SHALL name every family test whose test-period Sharpe is above its Chance median, SHALL say that the test years have no p-value, no Holm correction and no detection limit, SHALL say that a test which did not pass the first stage changes no verdict, and SHALL contain no forbidden phrase and no winner word ("beats", "wins", "outperforms").
7. `verdicts.lineup_axis` SHALL be recomputed after filling so that it also covers every family test's test-period Sharpe and Chance median.
8. The seal scan and the Budgets SHALL run in their opened form (`opened=True`): opened `test` blocks are not walked, everything outside them is checked as when sealed, and each opened file type gets the allowance `OPENED_BUDGET_EXTRA`.

## Open questions for the owner

1. **Size budgets (budget).** Estimates in design.md ("Size estimates") say three file types may exceed the app spec's per-file Budgets: `manifest.json` (about 13 KB raw / 4 KB gzip against 10 / 3, because 54 file entries with 64-character hashes are needed), the futures run files of `lunar-new-long-full-short` (about 135 KB raw against 120, gzip about 25 KB, within 35), and the Chance files of long-only rules on spot (about 110 KB raw against 100, gzip possibly near 35). The whole data directory is estimated at about 4 MB raw, far below the app's 20 MB total. Requirement 15 makes the export fail rather than trim content. Please choose: (a) raise the per-file raw and gzip Budgets of these file types to the measured size plus 25 % (recommended; the first real export reports the measured sizes), or (b) keep the Budgets and accept smaller content (for example 60 Cloud curves instead of 100, or shorter séance texts), which changes what the site shows.
2. **Death certificates before the final evaluation (product direction).** By the pre-registered rule, a test that fails the development stage can never be alive. The export therefore writes "Cause of death: chance" on `dev_fail` certificates now, with the test-period lines sealed. Please confirm that the site may publish these certificates before the test period is evaluated (recommended), or ask for a neutral "development stage failed; final certificate after the evaluation" wording until then.
3. **Quoting the sources (product direction).** `source_text` copies the "Sources" cell of `docs/astrologer-sources.md`, which quotes effect sizes reported by the cited studies (for example annual return differences in equities). They are attributed to their sources and shown next to the disclaimer. Please confirm verbatim quoting (recommended), or ask for titles and links only.

### Decisions on these questions (2026-12-01, orchestrator, under the owner's rule for technical defaults with a reasoned proposal and no result seen)

1. **Size budgets: (a).** After the first real export, the per-file raw and gzip Budgets of the over-budget file types are raised to the measured size plus 25 %, in the app spec's budget table and in the export's budget constants, in the same change. No content is trimmed. The data total budget is unchanged.
2. **Death certificates now: yes.** The run order asks for act 5 with death certificates. A `dev_fail` test can never be alive under the pre-registered rule, so its certificate is published now, with the test-period lines sealed and the text saying the oracle died at the development stage.
3. **Source quotes: verbatim.** `docs/astrologer-sources.md` is this project's own table; its "Sources" cell is shown verbatim with its attribution, next to the disclaimer.
