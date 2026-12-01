# Requirements Document: market

## Introduction

Astral Autopsy is an entertainment and educational project. It is **not financial advice**. There is no scientific evidence that astrology predicts returns. The literature reports small, contested lunar-phase and Mercury-retrograde effects in equities, usually explained by investor beliefs and not by causation, and crypto evidence is weak. The project is **paper trading only**: no exchange accounts, no API keys, no order endpoints. Shorts, leverage and funding are simulated from public historical data.

The market feature is the data part of the quant-finance stitch. It reads Binance Vision daily klines and USDⓈ-M perpetual funding rates from local files and returns them as validated pandas DataFrames. The `engine` consumes the OHLCV frame for fills, marks and liquidation checks, and the daily funding frame for funding payments. The `machine` derives its labels from the OHLCV frame. It answers one question: "What did the market do, day by day, between `t0` and `t1`?"

All of this runs offline in the Python lab. Its results reach the static site only through the exported JSON.

The feature provides:

- `load_ohlcv(symbol, t0, t1, *, data_root=None, unseal_test=False) -> pandas.DataFrame`, one row per UTC day;
- `load_funding(symbol, t0, t1, *, data_root=None, unseal_test=False) -> pandas.DataFrame`, one row per funding event;
- `daily_funding(funding, t0, t1) -> pandas.DataFrame`, funding aggregated per UTC day with a stated day-assignment rule;
- sha256 checksum verification of every file read;
- a sealed test period that cannot be loaded by accident;
- a small committed sample slice under `data/sample/` and a reproducible way to regenerate it;
- a test budget that keeps the market test suite under 10 seconds.

Out of scope:

- Downloading data. The cache under `data/cache/` is provisioned outside this feature. `market.py` never uses the network.
- Intraday klines, other symbols, mark-price or index-price klines, order books.
- Applying funding to positions, fills, costs and liquidation (the `paper-engine` spec).
- Any claim that the data, or any sky event, predicts price movement.

## Glossary

- **market module**: The `astral_autopsy.market` module (`src/astral_autopsy/market.py`).
- **Symbol**: One of the fixed strings `BTCUSDT`, `ETHUSDT`.
- **Data root**: The directory that holds the source files, with the subdirectories `raw/<SYMBOL>/` (klines) and `funding/<SYMBOL>/` (funding rates).
- **Cache root**: The default Data root, `data/cache` under the repository. It is gitignored.
- **Sample root**: `data/sample` under the repository. It is committed and is the Data root for unit tests.
- **Month file**: The source file for one Symbol, one dataset and one calendar month: `<SYMBOL>-1d-YYYY-MM.zip` or `.csv` for klines, `<SYMBOL>-fundingRate-YYYY-MM.zip` or `.csv` for funding.
- **Checksum file**: The sidecar `<month file name>.CHECKSUM`, in Binance Vision format: one line, `<64 hex sha256>  <month file name>`.
- **Kline**: One row of a Binance Vision daily kline CSV: 12 columns, no header: `open_time, open, high, low, close, volume, close_time, quote_volume, count, taker_buy_volume, taker_buy_quote_volume, ignore`.
- **Day**: A UTC calendar day `[D 00:00:00, D+1 00:00:00)`. A Kline belongs to the Day that starts at its `open_time`.
- **Epoch value**: An integer timestamp in milliseconds or microseconds since 1970-01-01T00:00:00Z.
- **Unit rule**: An Epoch value greater than `10**14` is in microseconds; otherwise it is in milliseconds.
- **Funding event**: One row of a funding CSV: header `calc_time,funding_interval_hours,last_funding_rate`.
- **Funding instant**: The scheduled whole-hour UTC time of a Funding event, obtained by rounding `calc_time` to the nearest whole hour (Snapping).
- **Jitter**: `calc_time` minus its Funding instant. Observed values are a few milliseconds.
- **Jitter tolerance**: The largest allowed absolute Jitter, `FUNDING_JITTER_TOLERANCE = 60 seconds`.
- **Funding rate sign**: As recorded by Binance USDⓈ-M: a positive rate means longs pay shorts; a negative rate means shorts pay longs.
- **Time range**: The half-open UTC interval `[t0, t1)` passed to a loader. `t0` and `t1` are Day starts.
- **Development period** (`dev`): `[2020-01-01, 2024-01-01)` UTC, that is 2020-01-01 to 2023-12-31 inclusive.
- **Test period** (`test`): `[2024-01-01, 2026-11-01)` UTC, that is 2024-01-01 to 2026-10-31 inclusive.
- **Lab range**: `[2020-01-01, 2026-11-01)` UTC, the union of the two periods.
- **Seal**: The rule that no Day of the Test period is loaded without the explicit opt-in `unseal_test=True`.
- **Sample slice**: The Month files for both Symbols and both datasets for 2020-01, 2020-02 and 2020-03, stored as CSV under the Sample root.

## Requirements

### Requirement 1: Public API, symbols and errors

**User Story:** As an engine author, I want two loaders with a fixed shape and clear error types, so that I can call them without knowing the file layout.

#### Acceptance Criteria

1. THE market module SHALL expose `load_ohlcv(symbol, t0, t1, *, data_root=None, unseal_test=False)`, `load_funding(symbol, t0, t1, *, data_root=None, unseal_test=False)`, and `daily_funding(funding, t0, t1)`, each type-hinted and returning a `pandas.DataFrame`.
2. THE market module SHALL expose the constants `SYMBOLS = ("BTCUSDT", "ETHUSDT")`, `DEV_START`, `DEV_END`, `TEST_START`, `TEST_END`, `LAB_START`, `LAB_END` (UTC-aware `datetime` values, each `*_END` exclusive), and `FUNDING_JITTER_TOLERANCE`.
3. IF `symbol` is not exactly one of `SYMBOLS` (case-sensitive), THEN THE market module SHALL raise `ValueError` that names the given value and lists the allowed Symbols, before any file I/O.
4. THE market module SHALL define the exception classes `MarketDataError` (base), `MissingDataError`, `ChecksumError`, `DataValidationError` and `SealedPeriodError`, each a subclass of `MarketDataError`.
5. THE market module SHALL raise `ValueError` or `TypeError` for invalid arguments and a `MarketDataError` subclass for problems with the data or the Seal.
6. WHEN the market module raises a `MarketDataError`, THE message SHALL name the Symbol, the offending file path (when a file is involved), and the offending Day or row (when one is involved).
7. THE market module SHALL return no partial result when it raises.

### Requirement 2: Data root

**User Story:** As a developer, I want the data location to be configurable with a sensible default, so that tests use the sample and the build uses the cache.

#### Acceptance Criteria

1. THE market module SHALL resolve the Data root as: the `data_root` argument when it is not `None`; else the environment variable `ASTRAL_AUTOPSY_DATA` when it is set and non-empty; else the Cache root, located relative to the installed package source (`<repo>/data/cache`).
2. IF the resolved Data root does not exist or is not a directory, THEN THE market module SHALL raise `MissingDataError` whose message names the path and which of the three sources it came from.
3. THE loaders SHALL treat the Data root as read-only and SHALL NOT create, modify or delete any file under it. The only function of the market module that writes files is `regenerate_sample` (Requirement 10), and it writes only under its `sample_root` argument.
4. THE market module SHALL resolve the Data root only after argument validation and the Seal check have passed (see Requirement 9.4).
5. THE `ASTRAL_AUTOPSY_DATA` variable SHALL be distinct from the `ASTRAL_AUTOPSY_CACHE` variable used for the ephemeris.

### Requirement 3: Source files and checksum verification

**User Story:** As a maintainer, I want every file checked against its published sha256, so that a corrupted or replaced file can never feed a backtest silently.

#### Acceptance Criteria

1. THE market module SHALL read klines from `<root>/raw/<SYMBOL>/<SYMBOL>-1d-YYYY-MM.<ext>` and funding from `<root>/funding/<SYMBOL>/<SYMBOL>-fundingRate-YYYY-MM.<ext>`, where `<ext>` is `zip` or `csv`.
2. THE market module SHALL open only the Month files whose month overlaps the Time range, plus, for funding only, the month before `t0`'s month when that month lies inside the Lab range (see Requirement 7.6).
3. IF a required Month file is missing, THEN THE market module SHALL raise `MissingDataError` naming the expected path.
4. IF both a `.zip` and a `.csv` Month file exist for the same month, THEN THE market module SHALL raise `DataValidationError` naming both paths.
5. BEFORE parsing a Month file, THE market module SHALL compute its sha256 and compare it with the Checksum file.
6. IF the Checksum file is missing, is not one line of the form `<64 hex digits><whitespace><file name>`, or names a different file, THEN THE market module SHALL raise `ChecksumError` naming the Checksum file.
7. IF the computed sha256 differs from the recorded one (compared case-insensitively), THEN THE market module SHALL raise `ChecksumError` whose message contains the file path, the expected digest and the actual digest.
8. THE market module SHALL NOT provide any option that skips or downgrades checksum verification.
9. IF a `.zip` Month file does not contain exactly one member, or that member is not named `<month file stem>.csv`, THEN THE market module SHALL raise `DataValidationError`.
10. THE market module SHALL read zip members in memory and SHALL NOT extract files to disk.

### Requirement 4: Kline parsing, units and the OHLCV schema

**User Story:** As an engine author, I want one row per UTC day with typed columns, so that the day-t close and the day-t+1 open are unambiguous.

#### Acceptance Criteria

1. THE market module SHALL parse kline CSVs as headerless with exactly 12 columns. IF a row has a different number of fields, or the first row is not numeric, THEN THE market module SHALL raise `DataValidationError` naming the file and row number.
2. THE market module SHALL apply the Unit rule to every `open_time` and `close_time` value individually and SHALL convert microseconds to milliseconds by integer floor division by 1000, never through floating point.
3. IF a normalised Epoch value lies outside `[2017-01-01, 2100-01-01)` UTC, THEN THE market module SHALL raise `DataValidationError` (this catches seconds or nanoseconds).
4. IF a normalised `open_time` is not an exact multiple of 86 400 000 ms, or a normalised `close_time` is not `open_time + 86 399 999` ms, THEN THE market module SHALL raise `DataValidationError` naming the row.
5. THE `load_ohlcv` result SHALL have a `DatetimeIndex` named `ts_utc` with dtype `datetime64[ns, UTC]`, holding the Day start (the normalised `open_time`) of each row.
6. THE `load_ohlcv` result SHALL have exactly the columns `open`, `high`, `low`, `close`, `volume`, `quote_volume`, `trade_count`, `taker_buy_volume`, `taker_buy_quote_volume`, in that order, with dtype `float64` for all except `trade_count`, which SHALL be `int64`.
7. THE market module SHALL drop `close_time` and `ignore` after validation and SHALL NOT alter any parsed price or volume value (no rounding, scaling or adjustment).

### Requirement 5: Time range and argument validation

**User Story:** As a pipeline author, I want strict, half-open day ranges, so that adjacent ranges never overlap or leave a gap.

#### Acceptance Criteria

1. THE loaders SHALL return exactly the Days `D` with `t0 <= D < t1`.
2. THE loaders SHALL accept `t0` and `t1` as `datetime` instances (including `pandas.Timestamp`) that are timezone-aware with a UTC offset of zero.
3. IF `t0` or `t1` is not a `datetime`, THEN THE loaders SHALL raise `TypeError` naming the argument.
4. IF `t0` or `t1` is naive, or has a non-zero UTC offset, THEN THE loaders SHALL raise `ValueError` naming the argument and stating that UTC-aware datetimes are required.
5. IF `t0` or `t1` is not exactly 00:00:00.000000 UTC, THEN THE loaders SHALL raise `ValueError` naming the argument and stating that Day starts are required.
6. IF `t0` is not strictly earlier than `t1`, THEN THE loaders SHALL raise `ValueError` whose message contains both values.
7. IF `t0 < LAB_START` or `t1 > LAB_END`, THEN THE loaders SHALL raise `ValueError` whose message contains the requested range and the Lab range.
8. THE loaders SHALL validate in this order: Symbol, argument types, UTC awareness, Day alignment, `t0 < t1`, Lab range, Seal, Data root, files.

### Requirement 6: OHLCV content validation

**User Story:** As a backtest reader, I want impossible or incomplete candles rejected, so that a gap or a typo can never become a fake trade.

#### Acceptance Criteria

1. IF any Day in `[t0, t1)` has no Kline, THEN `load_ohlcv` SHALL raise `DataValidationError` naming the first missing Days (at most 5) and the number missing.
2. IF any Day appears more than once, THEN `load_ohlcv` SHALL raise `DataValidationError` naming the duplicated Days.
3. IF a Month file contains a Kline whose Day is not in that month, THEN `load_ohlcv` SHALL raise `DataValidationError` naming the file and Day.
4. IF any price is NaN, infinite, or not greater than 0, THEN `load_ohlcv` SHALL raise `DataValidationError`.
5. IF any row has `low > min(open, close)`, `high < max(open, close)`, or `low > high`, THEN `load_ohlcv` SHALL raise `DataValidationError` naming the Day and the four prices.
6. IF any of `volume`, `quote_volume`, `trade_count`, `taker_buy_volume`, `taker_buy_quote_volume` is negative or NaN, or a taker-buy volume exceeds its total volume, THEN `load_ohlcv` SHALL raise `DataValidationError`.
7. THE `load_ohlcv` result SHALL be sorted ascending by `ts_utc` with unique index values and one row per Day.

### Requirement 7: Funding events

**User Story:** As an engine author, I want funding events with exact scheduled times and the recorded sign, so that funding is charged on the right day and in the right direction.

#### Acceptance Criteria

1. THE market module SHALL parse funding CSVs with a header row that SHALL equal exactly `calc_time,funding_interval_hours,last_funding_rate`. IF it does not, THEN THE market module SHALL raise `DataValidationError` naming the file and the header found.
2. THE market module SHALL apply the Unit rule and the range check of Requirement 4.3 to every `calc_time`.
3. THE market module SHALL snap every `calc_time` to its Funding instant by rounding to the nearest whole UTC hour. IF the absolute Jitter exceeds `FUNDING_JITTER_TOLERANCE`, THEN THE market module SHALL raise `DataValidationError` naming the file, the raw `calc_time` and the Jitter.
4. THE `load_funding` result SHALL have a `DatetimeIndex` named `ts_utc` (dtype `datetime64[ns, UTC]`) holding the Funding instant, and exactly the columns `funding_rate` (`float64`, equal to `last_funding_rate` as recorded), `funding_interval_hours` (`int64`) and `calc_time_utc` (`datetime64[ns, UTC]`, the normalised raw `calc_time`), in that order.
5. THE market module SHALL preserve the Funding rate sign and value as recorded and SHALL NOT negate, scale or convert it to percent.
6. THE `load_funding` result SHALL contain exactly the Funding events whose Funding instant lies in `[t0, t1)`. Because negative Jitter can place an event for `t0`'s month start in the previous Month file, THE market module SHALL also read the previous month's file when it lies inside the Lab range, and SHALL discard its events whose Funding instant is before `t0`.
7. IF two Funding events have the same Funding instant, THEN `load_funding` SHALL raise `DataValidationError` naming the instant.
8. IF a `funding_interval_hours` value is not a positive integer that divides 24, THEN `load_funding` SHALL raise `DataValidationError`.
9. IF the gap between two consecutive Funding instants is not equal to the `funding_interval_hours` of either of the two events, or the gap from `t0` to the first Funding instant is not less than the first event's interval, or the gap from the last Funding instant to `t1` exceeds the last event's interval, THEN `load_funding` SHALL raise `DataValidationError` naming the two instants and the intervals.
10. IF any `funding_rate` is NaN, infinite, or has absolute value of 0.05 or more, THEN `load_funding` SHALL raise `DataValidationError` (the bound catches a percent-versus-fraction unit error; real BTC and ETH rates are far smaller).
11. THE `load_funding` result SHALL be sorted ascending by `ts_utc`.

### Requirement 8: Daily funding aggregation

**User Story:** As the paper-engine author, I want funding summed per UTC day with an explicit rule, so that the engine charges each day's funding to the position held that day without guessing.

#### Acceptance Criteria

1. THE market module SHALL assign each Funding event to the Day that contains its Funding instant: an event at Funding instant `s` belongs to Day `floor(s, 1 day)`. Thus the events at 00:00, 08:00 and 16:00 UTC of Day D belong to Day D.
2. `daily_funding(funding, t0, t1)` SHALL return a frame with a `DatetimeIndex` named `ts_utc` (dtype `datetime64[ns, UTC]`) holding every Day in `[t0, t1)`, one row each, sorted, and the columns `funding_rate_sum` (`float64`, the sum of `funding_rate` over the Day's events) and `n_events` (`int64`).
3. THE `funding_rate_sum` SHALL keep the Funding rate sign: a positive sum means a long position held on that Day pays and a short position receives.
4. IF any Day in `[t0, t1)` has zero Funding events, THEN `daily_funding` SHALL raise `DataValidationError` naming the Day.
5. IF `funding` contains an event outside `[t0, t1)`, or does not have the `load_funding` schema, THEN `daily_funding` SHALL raise `ValueError`.
6. THE `daily_funding` function SHALL be pure: no file I/O, no network, no mutation of its input.
7. THE `daily_funding` function SHALL use only Funding events inside `[t0, t1)`, so that the daily funding for Days in the Development period never needs a file from the Test period.

### Requirement 9: Sealed test period

**User Story:** As the owner of the pre-registration, I want the test period sealed by default, so that nothing can peek at 2024–2026 by accident before the final evaluation.

#### Acceptance Criteria

1. IF the Time range `[t0, t1)` contains any Day of the Test period and `unseal_test` is not `True`, THEN `load_ohlcv` and `load_funding` SHALL raise `SealedPeriodError` whose message names the Seal, the Test period, the requested range, and the opt-in argument.
2. IF `unseal_test` is not a `bool`, THEN the loaders SHALL raise `TypeError`. Only the literal value `True` SHALL unseal; truthy non-bool values SHALL NOT.
3. THE Seal SHALL NOT be liftable by an environment variable, a config file, or any default.
4. WHEN the Seal check fails, THE loaders SHALL raise before resolving the Data root and before opening, listing, hashing or reading any file.
5. WHEN `t1` equals `TEST_START` (2024-01-01), THE loaders SHALL NOT open any Month file for 2024-01 or later.
6. WHEN `unseal_test` is `True` and the range touches the Test period, THE market module SHALL log one WARNING naming the Symbol and range.
7. THE test suite SHALL NOT pass `unseal_test=True` to any function. The default CLI path SHALL NOT pass it. A future explicit final-evaluation flag is out of scope for this spec.
8. THE sample regeneration (Requirement 10) SHALL have no opt-in and SHALL refuse any month in the Test period.

### Requirement 10: Committed sample slice

**User Story:** As a contributor without the full cache, I want a tiny real slice in the repository, so that every unit test runs offline on real Binance rows.

#### Acceptance Criteria

1. THE repository SHALL contain the Sample slice under `data/sample/`, in the same layout as the Data root, as `.csv` Month files: `raw/<SYMBOL>/<SYMBOL>-1d-2020-0M.csv` and `funding/<SYMBOL>/<SYMBOL>-fundingRate-2020-0M.csv` for both Symbols and `M` in 1..3, each with a `.csv.CHECKSUM` file in Binance Vision format.
2. EACH sample `.csv` SHALL be byte-identical to the single CSV member of the corresponding cache zip.
3. THE market module SHALL expose `regenerate_sample(cache_root, sample_root, *, months=SAMPLE_MONTHS)` that verifies each source zip's checksum, writes the member bytes verbatim and writes the sha256 Checksum file for each output, and SHALL NOT read any other file.
4. IF a requested month lies outside the Development period, THEN `regenerate_sample` SHALL raise `SealedPeriodError` before reading any file.
5. THE CLI SHALL expose `python -m astral_autopsy sample --cache <dir> --out <dir>` that calls `regenerate_sample`, with defaults `data/cache` and `data/sample`.
6. WHEN `regenerate_sample` runs twice on the same cache, THE outputs SHALL be byte-identical.
7. THE Sample root SHALL contain a `README.md` stating the source (data.binance.vision paths), the months, the source zip sha256 digests, that the files are unmodified, and the project disclaimer.
8. THE unit tests SHALL use the Sample root or synthetic files in a temporary directory, and SHALL NOT need `data/cache/`.

### Requirement 11: Offline, read-only, and module boundaries

**User Story:** As a maintainer, I want the data layer to be incapable of trading or calling out, so that the project stays a paper lab.

#### Acceptance Criteria

1. THE market module SHALL NOT perform network access and SHALL NOT import `socket`, `urllib`, `http`, `requests`, `httpx`, `aiohttp` or any exchange client library.
2. THE market module SHALL contain no API keys, secrets, account identifiers, or exchange order, trade or account endpoints.
3. THE market module SHALL NOT read the wall clock or use random state.
4. THE market module SHALL NOT import `sky`, `sky_ephemeris`, `rules`, `machine`, `engine`, `report`, `seance`, `export` or `cli`.
5. THE `sky` module SHALL NOT import `pandas` or `market` (this restates sky-events Requirement 13.2 and is checked by this feature's tests too).
6. THE market module SHALL use only the standard library, `numpy` and `pandas`, and SHALL add no dependency.
7. THE market module SHALL log at DEBUG level for each file read and SHALL NOT print to stdout.
8. THE market module SHALL use the Symbol in file paths only after Requirement 1.3 has accepted it, so that no caller-supplied string reaches the file system.

### Requirement 12: Correctness properties

**User Story:** As a maintainer, I want the key invariants stated as "for any input" rules, so that they become Hypothesis property tests on synthetic data and on the Sample slice.

#### Acceptance Criteria

1. **Unit rule.** FOR ANY millisecond Epoch value `m` in the accepted range and ANY `r` in `[0, 1000)`, normalising `m` SHALL give `m`, and normalising `m * 1000 + r` SHALL give `m`.
2. **Exact days.** FOR ANY Day-aligned `t0 < t1` inside the Sample slice, `load_ohlcv` SHALL return exactly `(t1 - t0) / 1 day` rows whose index equals the consecutive Days from `t0`, all UTC.
3. **Range additivity.** FOR ANY Day-aligned `t0 < tm < t1` inside the Sample slice, concatenating the results for `[t0, tm)` and `[tm, t1)` SHALL equal the result for `[t0, t1)`, for `load_ohlcv`, `load_funding` and `daily_funding`.
4. **OHLC invariants.** FOR ANY row returned by `load_ohlcv`, `low <= min(open, close) <= max(open, close) <= high` and all prices are positive.
5. **Validator rejects bad candles.** FOR ANY valid synthetic Kline set and ANY single mutation that breaks Requirement 6.5, `load_ohlcv` SHALL raise `DataValidationError`.
6. **Gaps and duplicates rejected.** FOR ANY valid synthetic month and ANY removed or duplicated Kline row, `load_ohlcv` SHALL raise `DataValidationError`.
7. **Snapping.** FOR ANY whole-hour instant `s` and ANY Jitter `j` with `|j| <= FUNDING_JITTER_TOLERANCE`, snapping `s + j` SHALL give `s`; FOR ANY `j` with `FUNDING_JITTER_TOLERANCE < |j| < 30 minutes`, `load_funding` SHALL raise `DataValidationError`.
8. **Funding conservation.** FOR ANY valid funding frame and Time range, the sum of `daily_funding(...).funding_rate_sum` SHALL equal the sum of `funding_rate` to within `1e-12` absolute, and the sum of `n_events` SHALL equal the number of events.
9. **Day assignment.** FOR ANY Funding event, it SHALL be counted in exactly one Day, the Day containing its Funding instant.
10. **Sign preserved.** FOR ANY synthetic funding file, every `funding_rate` returned SHALL equal the recorded `last_funding_rate` parsed as `float64`, including its sign.
11. **Seal holds.** FOR ANY Day-aligned range in the Lab range that contains a Test-period Day, both loaders called without the opt-in SHALL raise `SealedPeriodError` and SHALL open no file.
12. **Checksum catches corruption.** FOR ANY synthetic Month file and ANY single byte changed in it, the loader SHALL raise `ChecksumError`.
13. **Determinism.** FOR ANY valid arguments, two calls SHALL return frames equal under `pandas.testing.assert_frame_equal` with exact dtype and value checks.
14. **Purity.** FOR ANY input frame, `daily_funding` SHALL leave the input unchanged.

### Requirement 13: Test budget and integration test

**User Story:** As a maintainer, I want the market tests to stay fast, so that the pytest hook on every `.py` save remains usable.

#### Acceptance Criteria

1. WHEN `tests/test_market.py` runs on a typical developer laptop, it SHALL finish in under 10 seconds in total.
2. THE test suite SHALL run every Hypothesis property test of this feature with at most 50 examples and SHALL set `deadline=None` only where file I/O is involved.
3. THE test suite SHALL build synthetic Month files in a temporary directory created inside the test (not a function-scoped fixture shared across Hypothesis examples).
4. THE test suite SHALL clear `ASTRAL_AUTOPSY_DATA` for every test that relies on the default Data root, and SHALL pass `data_root` explicitly otherwise.
5. WHERE `data/cache/` exists, THE test suite SHALL run one integration test over the full Development period `[DEV_START, DEV_END)` for both Symbols and both datasets, checking structure only: 1461 OHLCV rows per Symbol, every validation passing, and `daily_funding` covering every Day. It SHALL NOT print or assert any price or rate value.
6. WHERE `data/cache/` does not exist, THE integration test SHALL be skipped with an explicit reason. It SHALL NOT be skipped when the cache exists.
7. THE integration test SHALL NOT touch the Test period, SHALL be marked `@pytest.mark.integration`, and SHALL count toward neither the 10-second budget nor the unit suite's offline guarantee.
8. WHERE `data/cache/` exists, THE test suite SHALL check that `regenerate_sample` into a temporary directory reproduces the committed Sample slice byte for byte.

## Resolved decisions

- **Day assignment of funding** (Requirement 8.1). An event belongs to the UTC Day that contains its snapped Funding instant. The 00:00 event of Day D is charged to Day D. The alternative ("held-through": the 00:00 event of D+1 is charged to Day D, because a fill at the D+1 open happens just after the funding snapshot) is slightly more realistic but needs an event from after `t1`, and for the last development Day it would need the 2024-01 file, which the Seal forbids. The two rules differ by one 8-hour period of attribution per day.
- **Snapping to the nearest hour with a 60-second tolerance** (Requirement 7.3). Funding intervals are whole hours, so rounding to the hour handles positive and negative Jitter. The tolerance keeps the rounding from hiding a real timestamp error.
- **Tests never unseal** (Requirement 9.7). The `unseal_test=True` branch is therefore not exercised by any test. The parsing code that only matters after the Seal (microsecond timestamps from 2025) is tested through pure functions on synthetic Epoch values.
- **Zips are the cache.** The structure steering describes `market` as "cached CSV". The zips under `data/cache/` already are that cache; reading them in memory (about 160 small files) is fast, so no extracted-CSV cache is added.

## Open Questions for the owner

- **Spot klines priced against perpetual funding.** The kline files (12 columns, no header, microseconds from 2025) match the Binance spot format. Futures mode will then mark perpetual positions on spot prices and charge perpetual funding, ignoring the spot-perp basis. Is that acceptable, or should `futures/um` klines be added?
- **Funding before 2020-01-01.** The 00:00 event of 2020-01-01 could sit in the 2019-12 funding file if its Jitter is negative. That file is not in the cache. The integration test reports whether any negative Jitter exists; if it does, should 2019-12 be added to the cache?
- **Interval semantics.** Requirement 7.9 accepts a gap equal to the interval of either neighbouring event, because it is not documented whether `funding_interval_hours` describes the period before or after the event. This is unverified against the real files until the integration test runs.
- **Redistribution.** The Sample slice republishes 182 kline rows and about 550 funding rows from data.binance.vision. Please confirm this is acceptable under Binance's terms.
