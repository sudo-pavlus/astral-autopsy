# Design Document: market

Entertainment and educational project. **Not financial advice.** Paper trading only: no exchange accounts, no API keys, no order endpoints. This module only reads public historical files that are already on disk.

## What makes this hard

The data set is small (about 2 500 daily rows and 7 500 funding rows per symbol over the whole Lab range), so performance is not the problem. Correctness at the edges is.

1. **Unit switch at a month boundary.** Kline `open_time` and `close_time` are milliseconds up to 2024-12 and microseconds from 2025-01 (`1735689600000000`). A loader that assumes one unit per run, or divides in floating point, gets dates in 57 000 AD or off-by-one-millisecond close times. The switch falls inside the Test period, so the dev-period data never exercises it: it must be tested on synthetic Epoch values.
2. **Funding Jitter around 00:00 UTC.** `calc_time` is a few milliseconds after the scheduled instant (`1735689600015`). Flooring to the day works for positive Jitter, but a Jitter of −2 ms at midnight would put the event on the previous Day and in the previous month's file. We snap to the nearest whole hour and read the previous month's funding file too.
3. **Funding day assignment.** The engine charges funding per Day, so the rule "which Day owns the 00:00 event" decides whether the 00:00 funding is charged to the position that ends at the open or the one that starts at it. A fill at the open and the funding snapshot happen at the same instant. We pin the calendar rule (Requirement 8.1) and state the alternative in requirements.md.
4. **Funding interval changes.** `funding_interval_hours` may not always be 8. A gap check that hard-codes 8 h fails on real data. A check that ignores the interval misses missing events. We check each gap against the interval of either neighbour.
5. **Range boundaries.** `[t0, t1)` is half-open. With `t1 = 2024-01-01` the loader must not open the 2024-01 file, not even to hash it. Off-by-one month planning is the most likely way to break the Seal.
6. **UTC handling.** There is no DST in UTC, but Python and pandas accept naive datetimes, `+00:00` offsets, `ZoneInfo("UTC")`, and `Europe/London` (zero offset in winter only). We accept any aware datetime whose offset is zero at that instant, and reject everything else, including non-midnight times.
7. **Checksum format.** Binance `.CHECKSUM` files hold `<hex>  <filename>` (sha256sum format, two spaces). A parser that compares the whole line, ignores the file name, or is case-sensitive will either always fail or never fail.
8. **pandas dtype drift.** `pd.to_datetime(..., unit="ms")` may return a resolution other than nanoseconds in newer pandas versions, and `read_csv` float parsing can differ from Python's `float()` in the last bit. We pin the index unit with `.as_unit("ns")` and convert prices from strings with `astype("float64")`.
9. **Accidental peeking.** The test period must stay unseen. A loader that checks the Seal after it opens files, or that lets an env var unseal, defeats pre-registration.

## What a simple solution would miss

A simple loader (`glob` the zips, `pd.concat(pd.read_csv(...))`, divide timestamps by 1000 when large, slice by date) would:

- silently accept a missing day or a duplicated row, and the engine would then fill a "next-day open" two days later;
- accept a corrupted or replaced zip;
- slice with inclusive bounds and double-count the boundary day when two ranges are joined;
- floor funding timestamps and misplace an event with negative Jitter;
- read every file in the directory, including the Test period, before slicing;
- return a naive index, so a later `tz_localize` or comparison with a UTC-aware signal index raises or, worse, silently shifts.

So this is not simple, and the design treats each of the points above as a requirement with a test.

## Architecture

```
load_ohlcv / load_funding (public)
  1. _check_symbol            Req 1.3
  2. _check_range             Req 5   -> (t0, t1) as pd.Timestamp UTC
  3. _check_seal              Req 9   (before any I/O)
  4. resolve_data_root        Req 2
  5. plan_months              Req 3.2, 7.6
  6. for each month: month_path -> verify_checksum -> read_month_bytes   Req 3
  7. parse_klines / parse_funding (pure, bytes -> DataFrame)             Req 4, 7
  8. concat, filter to [t0, t1), validate_ohlcv / validate_funding       Req 6, 7
daily_funding (pure)           Req 8
regenerate_sample (dev tool)   Req 10
```

Steps 1 to 3 do no I/O. Steps 7, 8 and `daily_funding` are pure functions on bytes or frames, so the property tests can call them without files. All file access goes through `month_path`, `verify_checksum` and `read_month_bytes`.

No caching layer: reading about 100 small zips takes well under a second.

## Public API

```python
SYMBOLS: tuple[str, ...] = ("BTCUSDT", "ETHUSDT")
LAB_START  = DEV_START = datetime(2020, 1, 1, tzinfo=UTC)
DEV_END    = TEST_START = datetime(2024, 1, 1, tzinfo=UTC)   # exclusive / inclusive
TEST_END   = LAB_END    = datetime(2026, 11, 1, tzinfo=UTC)  # exclusive
FUNDING_JITTER_TOLERANCE = timedelta(seconds=60)
SAMPLE_MONTHS = ((2020, 1), (2020, 2), (2020, 3))
DATA_ENV_VAR = "ASTRAL_AUTOPSY_DATA"

def load_ohlcv(symbol: str, t0: datetime, t1: datetime, *,
               data_root: str | os.PathLike | None = None,
               unseal_test: bool = False) -> pd.DataFrame: ...
def load_funding(symbol: str, t0: datetime, t1: datetime, *,
                 data_root: str | os.PathLike | None = None,
                 unseal_test: bool = False) -> pd.DataFrame: ...
def daily_funding(funding: pd.DataFrame, t0: datetime, t1: datetime) -> pd.DataFrame: ...
def regenerate_sample(cache_root: Path, sample_root: Path, *,
                      months: Sequence[tuple[int, int]] = SAMPLE_MONTHS,
                      symbols: Sequence[str] = SYMBOLS) -> list[Path]: ...
```

Helpers that tests call directly (public, but not part of the engine-facing contract): `normalise_epoch_ms`, `snap_funding_ms`, `parse_klines`, `parse_funding`, `parse_checksum`, `plan_months`.

### Errors

```python
class MarketDataError(Exception): ...
class MissingDataError(MarketDataError): ...     # root or month file missing
class ChecksumError(MarketDataError): ...        # sidecar missing/malformed/mismatch
class DataValidationError(MarketDataError): ...  # content problems
class SealedPeriodError(MarketDataError): ...    # Seal
```

Argument problems raise `ValueError` or `TypeError`, as in the sky-events spec.

## Schemas

### OHLCV (`load_ohlcv`)

| name | kind | dtype | source |
|---|---|---|---|
| `ts_utc` | index | `datetime64[ns, UTC]` | `open_time`, normalised to ms; a Day start |
| `open`, `high`, `low`, `close` | column | `float64` | as recorded |
| `volume` | column | `float64` | base-asset volume |
| `quote_volume` | column | `float64` | |
| `trade_count` | column | `int64` | `count` (renamed: `df.count` is a DataFrame method) |
| `taker_buy_volume`, `taker_buy_quote_volume` | column | `float64` | |

Row for Day D: open at D 00:00:00.000, close at D 23:59:59.999. The engine reads the day-t close for decisions and the day-(t+1) open for fills; both live in this frame.

### Funding events (`load_funding`)

| name | kind | dtype | source |
|---|---|---|---|
| `ts_utc` | index | `datetime64[ns, UTC]` | snapped Funding instant |
| `funding_rate` | column | `float64` | `last_funding_rate`, sign as recorded |
| `funding_interval_hours` | column | `int64` | as recorded |
| `calc_time_utc` | column | `datetime64[ns, UTC]` | raw `calc_time`, normalised to ms (kept for traceability) |

### Daily funding (`daily_funding`)

| name | kind | dtype | meaning |
|---|---|---|---|
| `ts_utc` | index | `datetime64[ns, UTC]` | Day start, every Day of `[t0, t1)` |
| `funding_rate_sum` | column | `float64` | sum of the Day's `funding_rate` |
| `n_events` | column | `int64` | number of events, at least 1 |

**Day-assignment rule:** an event with Funding instant `s` belongs to Day `floor(s, 1 day)`. With 8-hour funding, Day D holds the events at 00:00, 08:00 and 16:00 UTC of D.

**How the engine should use it (guidance for the paper-engine spec, not enforced here):** the position held on Day D (filled at the D open) pays `notional × funding_rate_sum` if long and receives it if short, where a positive sum means longs pay. Binance charges each event on the mark price at that instant; a single daily notional is an approximation the paper-engine spec must state.

## Algorithms

### Argument checks (`_check_range`)

1. `isinstance(x, datetime)`, else `TypeError`.
2. `x.tzinfo is not None and x.utcoffset() == timedelta(0)`, else `ValueError` ("UTC-aware datetimes are required").
3. Convert to `pd.Timestamp(x).tz_convert("UTC")`; require `ts == ts.normalize()` (midnight, zero microseconds), else `ValueError`.
4. `t0 < t1`, then `LAB_START <= t0` and `t1 <= LAB_END`.

### Seal (`_check_seal`)

```python
if not isinstance(unseal_test, bool): raise TypeError
touches_test = t0 < TEST_END and t1 > TEST_START
if touches_test and unseal_test is not True: raise SealedPeriodError(...)
if touches_test: log.warning(...)
```

It runs before `resolve_data_root`, so a sealed request against a non-existent root raises `SealedPeriodError`, not `MissingDataError`. Tests use that ordering to prove that no I/O happened (Requirement 12.11). No environment variable or config is consulted.

### Data root (`resolve_data_root`)

Argument, then `os.environ.get("ASTRAL_AUTOPSY_DATA")` if non-empty, then `Path(__file__).resolve().parents[2] / "data" / "cache"`. With the src layout, `parents[2]` of `src/astral_autopsy/market.py` is the repository root; uv installs the project in editable mode, so this holds for `uv run`. The returned tuple carries the source label (`argument`, `env ASTRAL_AUTOPSY_DATA`, `default`) for error messages.

### Month planning (`plan_months`)

```python
first = (t0.year, t0.month)
last  = month_of(t1 - 1 day)          # t1 = 2024-01-01 -> (2023, 12)
months = consecutive months first..last
if dataset == "funding" and prev(first) >= (2020, 1):
    months = [prev(first)] + months
```

The previous funding month is always before `t0`, so it never crosses the Seal in the forward direction.

### File access

- `month_path(root, dataset, symbol, ym)`: build `<root>/raw|funding/<SYMBOL>/<name>.zip|.csv`; both present → `DataValidationError`; neither → `MissingDataError`.
- `parse_checksum(text, expected_name)`: `text.strip().split()` must give exactly two tokens; token 0 must match `[0-9a-fA-F]{64}`; token 1 must equal `expected_name`. Returns the lowercase digest.
- `verify_checksum(path)`: read `<path>.CHECKSUM`; hash `path` with `hashlib.sha256` in 1 MiB chunks; compare lowercase hex.
- `read_month_bytes(path)`: for `.csv`, the bytes; for `.zip`, `zipfile.ZipFile(path).namelist()` must equal `[stem + ".csv"]`, then `read()` that member.

The file is hashed and read in two passes. The files are small, and keeping hashing separate makes the order "verify, then parse" easy to see and test.

### Epoch normalisation (`normalise_epoch_ms`)

```python
v = np.asarray(values, dtype=np.int64)
ms = np.where(v > 10**14, v // 1000, v)
check LAB_EPOCH_MIN <= ms < LAB_EPOCH_MAX   # 2017-01-01 .. 2100-01-01
```

Integer floor division only. Applied per value, so a file or a concatenation that mixes units is still handled. Mixed units inside one file are accepted; nothing in the spec requires a file to be uniform.

### Kline parsing (`parse_klines(raw, source)`)

1. `pd.read_csv(io.BytesIO(raw), header=None, dtype=str, keep_default_na=False)`; wrap `pandas.errors.ParserError` in `DataValidationError`.
2. Require 12 columns and no empty field. A non-numeric first row (a header) fails the integer conversion and is reported with "header row not expected".
3. Convert `open_time`, `close_time`, `count` with `astype("int64")`; prices and volumes with `astype("float64")` (Python float parsing, exact round-trip).
4. Normalise both times; check `open_ms % 86_400_000 == 0` and `close_ms == open_ms + 86_399_999`.
5. Build the index with `pd.to_datetime(open_ms, unit="ms", utc=True).as_unit("ns")`, name `ts_utc`; drop `close_time` and `ignore`; rename `count` to `trade_count`.

### OHLCV validation (`validate_ohlcv(df, t0, t1, symbol)`)

Per file: every Day is inside the file's month (Requirement 6.3). After concatenation and the `[t0, t1)` filter: duplicates (Requirement 6.2), then `df.index.equals(pd.date_range(t0, t1, freq="D", inclusive="left", unit="ns"))` with a diff for the message (Requirement 6.1), then finiteness, positivity, OHLC consistency, volumes. The checks are vectorised masks; the message lists at most 5 offending Days.

### Funding parsing and validation

1. `pd.read_csv(..., dtype=str, keep_default_na=False)`; `list(df.columns) == ["calc_time", "funding_interval_hours", "last_funding_rate"]`.
2. `calc_ms = normalise_epoch_ms(calc_time)`; `snapped = ((calc_ms + 1_800_000) // 3_600_000) * 3_600_000`; `|calc_ms - snapped| <= 60_000`, else error with the raw value.
3. `funding_rate = last_funding_rate.astype("float64")`; finite and `abs < 0.05`.
4. `funding_interval_hours` integer in `{1, 2, 3, 4, 6, 8, 12, 24}`.
5. After concatenation: sort by Funding instant, filter `[t0, t1)`, reject duplicates, then the gap rule: for consecutive events `a < b`, `(b - a)` in hours must equal `interval_a` or `interval_b`; `first - t0 < interval_first`; `t1 - last <= interval_last`.

### Daily aggregation (`daily_funding`)

```python
check schema; check all index values in [t0, t1)
day = funding.index.floor("D")
g = funding["funding_rate"].groupby(day)
out = pd.DataFrame({"funding_rate_sum": g.sum(), "n_events": g.size().astype("int64")})
out = out.reindex(pd.date_range(t0, t1, freq="D", inclusive="left", unit="ns"))
missing = out["n_events"].isna()  -> DataValidationError naming the Days
```

Works on a copy; never mutates the input.

### Sample regeneration (`regenerate_sample`)

For each Symbol, dataset and month in `months`: reject any month outside the Development period with `SealedPeriodError` before any read; require the cache `.zip`; `verify_checksum`; `read_month_bytes`; write `<sample_root>/<subdir>/<stem>.csv` verbatim (`write_bytes`); write `<stem>.csv.CHECKSUM` as `f"{sha256}  {stem}.csv\n"`. Returns the written paths in a fixed order. Output depends only on the input bytes, so two runs are byte-identical.

The CLI adds `python -m astral_autopsy sample --cache data/cache --out data/sample`. If `cli.py` does not exist yet when this task runs, the task creates a minimal `argparse` entry point with this one subcommand and `__main__.py`; otherwise it adds the subcommand.

`data/sample/README.md` is written by hand once (not by the function) and records: the source URLs (klines presumably from `https://data.binance.vision/data/spot/monthly/klines/<SYMBOL>/1d/...`, to be confirmed against the cache provenance before writing; funding from `.../futures/um/monthly/fundingRate/<SYMBOL>/...`), the months, the source zip digests (copied from the cache `.CHECKSUM` files), "unmodified bytes", and the disclaimer.

## Testing strategy

All tests live in `tests/test_market.py`. Synthetic file builders live in `tests/market_synth.py` (imported with pytest's default `prepend` import mode). Synthetic prices are made-up numbers (for example open = 100 + i), never copies of real data.

- **Builders.** `kline_rows(year, month, unit="ms")` returns valid rows for every Day of a month; `funding_rows(t0, t1, interval_h=8, jitter_ms=...)`; `write_month(root, dataset, symbol, ym, rows, fmt="zip"|"csv", checksum="ok"|"bad"|"missing"|"wrong-name")`.
- **Hypothesis inside temporary directories.** Property tests that need files create a `tempfile.TemporaryDirectory()` inside the test body, so each example starts clean (Requirement 13.3).
- **Pure-function properties** (Requirements 12.1, 12.7, 12.8, 12.9, 12.10, 12.14) run on arrays and frames with no files.
- **Sample-backed properties** (Requirements 12.2, 12.3, 12.4, 12.13) draw Day-aligned ranges inside `[2020-01-01, 2020-04-01)` and pass `data_root=SAMPLE_ROOT`.
- **Seal properties** (Requirement 12.11) draw ranges that touch the Test period and pass `data_root=<tmp>/does-not-exist`; the expected error is `SealedPeriodError`. A separate example test builds a synthetic root with a valid 2023-12 and a 2024-01 file whose checksum is wrong, then loads `[2023-12-01, 2024-01-01)` successfully (Requirement 9.5).
- **No-unseal guard** (Requirement 9.7): a test scans `tests/` and `src/` for the literal `unseal_test=True` (the needle is built by string concatenation so the test file does not match itself) and fails on any hit.
- **Boundary checks** (Requirement 11): parse `market.py` and `sky.py` with `ast` and check their imports; no module is imported for side effects.
- **Integration** (Requirement 13.5 to 13.8): `@pytest.mark.integration`, skipped when `data/cache/` is missing. The `integration` marker is registered in `pyproject.toml`.

Hypothesis settings: at most 50 examples for every property in this feature; `deadline=None` only on tests that write files.

## Verification against reality

These are hand-computed and used as fixed expectations in tests:

| fact | value |
|---|---|
| 2020-01-01T00:00Z | `1577836800000` ms |
| 2024-01-01T00:00Z (Test start) | `1704067200000` ms |
| 2025-01-01T00:00Z | `1735689600000` ms, `1735689600000000` µs |
| 2026-11-01T00:00Z (Lab end) | `1793491200000` ms |
| Days in the Development period | 366 + 365 + 365 + 365 = 1461 |
| Days in the Test period | 366 + 365 + 304 = 1035 |
| Days in the Sample slice | 31 + 29 (leap year) + 31 = 91 |
| `calc_time 1735689600015` | Funding instant 2025-01-01T00:00Z, Jitter +15 ms, Day 2025-01-01 |
| sha256 of `b"abc"` | `ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad` |

The Sample slice includes 2020-02-29, which checks leap-day handling against real rows. No test asserts any real price or funding rate.

## Known limitations

- The `unseal_test=True` branch is not tested (Requirement 9.7). It is one `if` statement.
- The 2020-01-01 00:00 funding event is missed if it has negative Jitter, because 2019-12 is not in the cache. The integration task checks the sign of Jitter on dev data and reports it.
- The gap rule's reading of `funding_interval_hours` is an assumption until the integration test passes on the real files.
