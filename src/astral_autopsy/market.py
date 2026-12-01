"""Read-only loaders for Binance Vision daily klines and USDⓈ-M perpetual funding rates.

Entertainment and educational project. Not financial advice. Paper trading only: this module reads
public historical files that are already on disk. It never uses the network, holds no keys and knows
no exchange endpoints.

Public contract (see .kiro/specs/market):

- ``load_ohlcv(symbol, t0, t1)``: one row per UTC Day in ``[t0, t1)``.
- ``load_funding(symbol, t0, t1)``: one row per funding event whose snapped instant is in ``[t0, t1)``.
- ``daily_funding(funding, t0, t1)``: events summed per UTC Day (an event belongs to the Day that
  contains its snapped funding instant).

Every file is checked against its ``.CHECKSUM`` sidecar before it is parsed. The test period
(2024-01-01 .. 2026-10-31) is sealed: a range that touches it raises ``SealedPeriodError`` before any
file is resolved, listed, hashed or read, unless the caller explicitly opts in.
"""

from __future__ import annotations

import csv
import hashlib
import io
import logging
import os
import re
import zipfile
from collections.abc import Sequence
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

__all__ = [
    "SYMBOLS",
    "DEV_START",
    "DEV_END",
    "TEST_START",
    "TEST_END",
    "LAB_START",
    "LAB_END",
    "FUNDING_JITTER_TOLERANCE",
    "SAMPLE_MONTHS",
    "DATA_ENV_VAR",
    "DEFAULT_DATA_ROOT",
    "MarketDataError",
    "MissingDataError",
    "ChecksumError",
    "DataValidationError",
    "SealedPeriodError",
    "load_ohlcv",
    "load_funding",
    "daily_funding",
    "regenerate_sample",
    "resolve_data_root",
    "plan_months",
    "month_path",
    "parse_checksum",
    "verify_checksum",
    "read_month_bytes",
    "normalise_epoch_ms",
    "snap_funding_ms",
    "parse_klines",
    "parse_funding",
    "validate_ohlcv",
    "validate_funding",
]

log = logging.getLogger(__name__)

UTC = timezone.utc

SYMBOLS: tuple[str, ...] = ("BTCUSDT", "ETHUSDT")
LAB_START = DEV_START = datetime(2020, 1, 1, tzinfo=UTC)
DEV_END = TEST_START = datetime(2024, 1, 1, tzinfo=UTC)  # DEV_END exclusive, TEST_START inclusive
TEST_END = LAB_END = datetime(2026, 11, 1, tzinfo=UTC)  # exclusive
FUNDING_JITTER_TOLERANCE = timedelta(seconds=60)
SAMPLE_MONTHS: tuple[tuple[int, int], ...] = ((2020, 1), (2020, 2), (2020, 3))
DATA_ENV_VAR = "ASTRAL_AUTOPSY_DATA"
# src/astral_autopsy/market.py -> parents[2] is the repository root (src layout, editable install).
DEFAULT_DATA_ROOT = Path(__file__).resolve().parents[2] / "data" / "cache"

DAY_MS = 86_400_000
HOUR_MS = 3_600_000
MICROSECOND_THRESHOLD = 10**14  # Unit rule: Epoch values above this are microseconds.
EPOCH_MS_MIN = 1_483_228_800_000  # 2017-01-01T00:00Z
EPOCH_MS_MAX = 4_102_444_800_000  # 2100-01-01T00:00Z (exclusive)
FUNDING_RATE_BOUND = 0.05
_JITTER_TOL_MS = int(FUNDING_JITTER_TOLERANCE / timedelta(milliseconds=1))

KLINE_COLUMNS = (
    "open_time",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "close_time",
    "quote_volume",
    "count",
    "taker_buy_volume",
    "taker_buy_quote_volume",
    "ignore",
)
OHLCV_COLUMNS = (
    "open",
    "high",
    "low",
    "close",
    "volume",
    "quote_volume",
    "trade_count",
    "taker_buy_volume",
    "taker_buy_quote_volume",
)
PRICE_COLUMNS = ("open", "high", "low", "close")
VOLUME_COLUMNS = ("volume", "quote_volume", "trade_count", "taker_buy_volume", "taker_buy_quote_volume")
FUNDING_HEADER = ("calc_time", "funding_interval_hours", "last_funding_rate")
FUNDING_COLUMNS = ("funding_rate", "funding_interval_hours", "calc_time_utc")
DAILY_FUNDING_COLUMNS = ("funding_rate_sum", "n_events")

DATASETS = {"klines": ("raw", "1d"), "funding": ("funding", "fundingRate")}

_INT_RE = re.compile(r"^-?[0-9]+$")
_HEX64_RE = re.compile(r"^[0-9a-fA-F]{64}$")
_TS_DTYPE = "datetime64[ns, UTC]"
_SOURCE_COL = "_source"


# --------------------------------------------------------------------------------------------- errors


class MarketDataError(Exception):
    """Base class for problems with the market data or the Seal."""


class MissingDataError(MarketDataError):
    """The Data root or a required Month file does not exist."""


class ChecksumError(MarketDataError):
    """A Checksum file is missing or malformed, or the file's sha256 does not match it."""


class DataValidationError(MarketDataError):
    """A Month file's content is malformed or fails a validation rule."""


class SealedPeriodError(MarketDataError):
    """A request touches the sealed test period without the explicit opt-in."""


# ---------------------------------------------------------------------------- arguments and the Seal


def _check_symbol(symbol: object) -> str:
    if not isinstance(symbol, str) or symbol not in SYMBOLS:
        raise ValueError(f"unknown symbol {symbol!r}; allowed symbols: {', '.join(SYMBOLS)}")
    return symbol


def _check_range(t0: object, t1: object) -> tuple[pd.Timestamp, pd.Timestamp]:
    """Validate a Day-aligned, UTC, half-open range inside the Lab range (Requirement 5)."""
    args = (("t0", t0), ("t1", t1))
    for name, value in args:
        if not isinstance(value, datetime):
            raise TypeError(f"{name} must be a datetime, got {type(value).__name__}")
    for name, value in args:
        assert isinstance(value, datetime)
        offset = value.utcoffset() if value.tzinfo is not None else None
        if offset is None:
            raise ValueError(f"{name}={value!r} is naive; UTC-aware datetimes are required")
        if offset != timedelta(0):
            raise ValueError(
                f"{name}={value!r} has UTC offset {offset}; UTC-aware datetimes are required"
            )
    stamps = []
    for name, value in args:
        ts = pd.Timestamp(value).tz_convert("UTC")
        if ts != ts.normalize():
            raise ValueError(
                f"{name}={ts.isoformat()} is not 00:00:00 UTC; Day starts are required"
            )
        stamps.append(ts)
    a, b = stamps
    if not a < b:
        raise ValueError(f"t0 must be earlier than t1, got t0={a.isoformat()}, t1={b.isoformat()}")
    if a < pd.Timestamp(LAB_START) or b > pd.Timestamp(LAB_END):
        raise ValueError(
            f"requested range [{a.isoformat()}, {b.isoformat()}) is outside the Lab range "
            f"[{LAB_START.isoformat()}, {LAB_END.isoformat()})"
        )
    return a, b


def _check_seal(symbol: str, t0: pd.Timestamp, t1: pd.Timestamp, unseal_test: object) -> None:
    """Refuse any range that touches the test period unless the literal opt-in is given (Req 9)."""
    if not isinstance(unseal_test, bool):
        raise TypeError(f"unseal_test must be a bool, got {type(unseal_test).__name__}")
    touches_test = t0 < pd.Timestamp(TEST_END) and t1 > pd.Timestamp(TEST_START)
    if not touches_test:
        return
    if unseal_test is not True:
        raise SealedPeriodError(
            f"{symbol}: the Seal forbids loading the test period "
            f"[{TEST_START.isoformat()}, {TEST_END.isoformat()}); requested range "
            f"[{t0.isoformat()}, {t1.isoformat()}). The test period is evaluated once, at the end; "
            "only the explicit argument unseal_test (set to the bool True) lifts the Seal."
        )
    log.warning(
        "%s: Seal lifted, loading [%s, %s), which touches the test period",
        symbol,
        t0.isoformat(),
        t1.isoformat(),
    )


# -------------------------------------------------------------------------------------- file access


def resolve_data_root(data_root: str | os.PathLike[str] | None = None) -> tuple[Path, str]:
    """Return ``(path, source_label)``: the argument, else ``$ASTRAL_AUTOPSY_DATA``, else the cache."""
    if data_root is not None:
        path, source = Path(os.fspath(data_root)), "argument data_root"
    elif os.environ.get(DATA_ENV_VAR):
        path, source = Path(os.environ[DATA_ENV_VAR]), f"env {DATA_ENV_VAR}"
    else:
        path, source = DEFAULT_DATA_ROOT, "default"
    if not path.is_dir():
        raise MissingDataError(f"data root {path} (from {source}) does not exist or is not a directory")
    return path, source


def _month_index(ym: tuple[int, int]) -> int:
    return ym[0] * 12 + (ym[1] - 1)


def _from_month_index(i: int) -> tuple[int, int]:
    return i // 12, i % 12 + 1


def plan_months(t0: datetime, t1: datetime, dataset: str) -> list[tuple[int, int]]:
    """Months whose Month files must be read for ``[t0, t1)`` (Requirements 3.2, 7.6, 9.5)."""
    if dataset not in DATASETS:
        raise ValueError(f"unknown dataset {dataset!r}; allowed: {', '.join(DATASETS)}")
    a, b = _check_range(t0, t1)
    last_day = b - pd.Timedelta(days=1)
    first = _month_index((a.year, a.month))
    last = _month_index((last_day.year, last_day.month))
    months = [_from_month_index(i) for i in range(first, last + 1)]
    if dataset == "funding":
        prev = _from_month_index(first - 1)
        if prev >= (LAB_START.year, LAB_START.month):
            months.insert(0, prev)
    return months


def _stem(dataset: str, symbol: str, ym: tuple[int, int]) -> str:
    return f"{symbol}-{DATASETS[dataset][1]}-{ym[0]:04d}-{ym[1]:02d}"


def month_path(root: Path, dataset: str, symbol: str, ym: tuple[int, int]) -> Path:
    """Locate the one ``.zip`` or ``.csv`` Month file for a symbol, dataset and month."""
    _check_symbol(symbol)
    if dataset not in DATASETS:
        raise ValueError(f"unknown dataset {dataset!r}; allowed: {', '.join(DATASETS)}")
    folder = Path(root) / DATASETS[dataset][0] / symbol
    stem = _stem(dataset, symbol, ym)
    zip_path, csv_path = folder / f"{stem}.zip", folder / f"{stem}.csv"
    has_zip, has_csv = zip_path.is_file(), csv_path.is_file()
    if has_zip and has_csv:
        raise DataValidationError(
            f"{symbol}: both {zip_path} and {csv_path} exist for {ym[0]:04d}-{ym[1]:02d}; keep one"
        )
    if not (has_zip or has_csv):
        raise MissingDataError(f"{symbol}: missing month file {zip_path} (or {csv_path.name})")
    return zip_path if has_zip else csv_path


def parse_checksum(text: str, expected_name: str, *, source: str = "<checksum>") -> str:
    """Parse a Binance Vision sidecar ``<64 hex>  <file name>``; return the lowercase digest."""
    lines = text.strip().splitlines()
    tokens = text.split()
    if len(lines) != 1 or len(tokens) != 2 or not _HEX64_RE.match(tokens[0]):
        raise ChecksumError(
            f"checksum file {source} is malformed: expected one line '<64 hex digits>  {expected_name}'"
        )
    if tokens[1] != expected_name:
        raise ChecksumError(
            f"checksum file {source} names {tokens[1]!r}, expected {expected_name!r}"
        )
    return tokens[0].lower()


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_checksum(path: Path, *, symbol: str = "") -> str:
    """Check ``path`` against ``<path>.CHECKSUM``; return the verified lowercase sha256."""
    path = Path(path)
    prefix = f"{symbol}: " if symbol else ""
    sidecar = path.with_name(path.name + ".CHECKSUM")
    if not sidecar.is_file():
        raise ChecksumError(f"{prefix}checksum file {sidecar} is missing")
    try:
        text = sidecar.read_text(encoding="ascii")
    except UnicodeDecodeError as exc:
        raise ChecksumError(f"{prefix}checksum file {sidecar} is not ASCII") from exc
    try:
        expected = parse_checksum(text, path.name, source=str(sidecar))
    except ChecksumError as exc:
        raise ChecksumError(f"{prefix}{exc}") from None
    actual = _sha256_file(path)
    if actual != expected:
        raise ChecksumError(
            f"{prefix}sha256 mismatch for {path}: expected {expected}, actual {actual}"
        )
    return actual


def read_month_bytes(path: Path, *, symbol: str = "") -> bytes:
    """Return the CSV bytes of a Month file; zip members are read in memory, never extracted."""
    path = Path(path)
    prefix = f"{symbol}: " if symbol else ""
    log.debug("%sreading %s", prefix, path)
    if path.suffix == ".csv":
        return path.read_bytes()
    if path.suffix != ".zip":
        raise DataValidationError(f"{prefix}{path} is neither .zip nor .csv")
    expected = path.stem + ".csv"
    try:
        with zipfile.ZipFile(path) as zf:
            names = zf.namelist()
            if names != [expected]:
                raise DataValidationError(
                    f"{prefix}{path} must contain exactly one member {expected!r}, found {names}"
                )
            return zf.read(expected)
    except zipfile.BadZipFile as exc:
        raise DataValidationError(f"{prefix}{path} is not a valid zip file: {exc}") from exc


# ------------------------------------------------------------------------------------ pure parsing


def normalise_epoch_ms(values: object, *, source: str = "<values>", field: str = "epoch") -> np.ndarray:
    """Apply the Unit rule per value (microseconds if > 1e14) with integer floor division only.

    Raises ``DataValidationError`` for any value outside [2017-01-01, 2100-01-01) UTC after
    normalisation (that catches seconds and nanoseconds).
    """
    v = np.asarray(values)
    if v.dtype.kind not in "iu":
        raise TypeError(f"{field} values must be integers, got dtype {v.dtype}")
    v = v.astype(np.int64, copy=False)
    ms = np.where(v > MICROSECOND_THRESHOLD, v // 1000, v)
    bad = (ms < EPOCH_MS_MIN) | (ms >= EPOCH_MS_MAX)
    if bad.any():
        i = int(np.flatnonzero(bad)[0])
        raise DataValidationError(
            f"{source}: {field} value {int(v.flat[i])} at position {i + 1} is outside "
            "[2017-01-01, 2100-01-01) UTC after the ms/us unit rule (seconds or nanoseconds?)"
        )
    return ms.astype(np.int64)


def snap_funding_ms(calc_ms: object) -> tuple[np.ndarray, np.ndarray]:
    """Round millisecond times to the nearest whole UTC hour; return ``(snapped_ms, jitter_ms)``."""
    ms = np.asarray(calc_ms, dtype=np.int64)
    snapped = ((ms + HOUR_MS // 2) // HOUR_MS) * HOUR_MS
    return snapped, ms - snapped


def _ms_to_index(ms: np.ndarray, name: str | None = "ts_utc") -> pd.DatetimeIndex:
    idx = pd.DatetimeIndex(pd.to_datetime(ms, unit="ms", utc=True)).as_unit("ns")
    idx.name = name
    return idx


def _read_rows(raw: bytes, source: str) -> list[list[str]]:
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise DataValidationError(f"{source}: not valid UTF-8: {exc}") from exc
    try:
        return list(csv.reader(io.StringIO(text, newline="")))
    except csv.Error as exc:
        raise DataValidationError(f"{source}: CSV error: {exc}") from exc


def _int_column(rows: list[list[str]], col: int, name: str, source: str, row_offset: int) -> np.ndarray:
    out = np.empty(len(rows), dtype=np.int64)
    for i, row in enumerate(rows):
        s = row[col]
        if not _INT_RE.match(s):
            raise DataValidationError(
                f"{source}: row {i + row_offset}: {name} {s!r} is not an integer"
            )
        try:
            out[i] = int(s)
        except OverflowError as exc:
            raise DataValidationError(f"{source}: row {i + row_offset}: {name} {s!r} overflows") from exc
    return out


def _float_column(rows: list[list[str]], col: int, name: str, source: str, row_offset: int) -> np.ndarray:
    out = np.empty(len(rows), dtype=np.float64)
    for i, row in enumerate(rows):
        try:
            out[i] = float(row[col])  # correctly rounded decimal -> float64
        except ValueError as exc:
            raise DataValidationError(
                f"{source}: row {i + row_offset}: {name} {row[col]!r} is not a number"
            ) from exc
    return out


def parse_klines(raw: bytes, source: str) -> pd.DataFrame:
    """Parse a headerless 12-column Binance daily kline CSV into the OHLCV schema (Requirement 4)."""
    rows = _read_rows(raw, source)
    if not rows:
        raise DataValidationError(f"{source}: no kline rows")
    for i, row in enumerate(rows, start=1):
        if len(row) != len(KLINE_COLUMNS):
            raise DataValidationError(
                f"{source}: row {i} has {len(row)} fields, expected {len(KLINE_COLUMNS)}"
            )
        if any(field == "" for field in row):
            raise DataValidationError(f"{source}: row {i} has an empty field")
    if not _INT_RE.match(rows[0][0]):
        raise DataValidationError(
            f"{source}: row 1 is not numeric (open_time {rows[0][0]!r}); header row not expected"
        )
    col = {name: i for i, name in enumerate(KLINE_COLUMNS)}
    open_raw = _int_column(rows, col["open_time"], "open_time", source, 1)
    close_raw = _int_column(rows, col["close_time"], "close_time", source, 1)
    open_ms = normalise_epoch_ms(open_raw, source=source, field="open_time")
    close_ms = normalise_epoch_ms(close_raw, source=source, field="close_time")
    bad_open = open_ms % DAY_MS != 0
    if bad_open.any():
        i = int(np.flatnonzero(bad_open)[0])
        raise DataValidationError(
            f"{source}: row {i + 1}: open_time {int(open_raw[i])} is not 00:00:00.000 UTC"
        )
    bad_close = close_ms != open_ms + (DAY_MS - 1)
    if bad_close.any():
        i = int(np.flatnonzero(bad_close)[0])
        raise DataValidationError(
            f"{source}: row {i + 1}: close_time {int(close_raw[i])} is not open_time + 86399999 ms"
        )
    data: dict[str, np.ndarray] = {}
    for name in OHLCV_COLUMNS:
        src = "count" if name == "trade_count" else name
        if name == "trade_count":
            data[name] = _int_column(rows, col[src], src, source, 1)
        else:
            data[name] = _float_column(rows, col[src], src, source, 1)
    return pd.DataFrame(data, index=_ms_to_index(open_ms), columns=list(OHLCV_COLUMNS))


def parse_funding(raw: bytes, source: str) -> pd.DataFrame:
    """Parse a Binance funding CSV (with header) into the funding-event schema (Requirement 7)."""
    rows = _read_rows(raw, source)
    header = tuple(rows[0]) if rows else ()
    if header != FUNDING_HEADER:
        raise DataValidationError(
            f"{source}: header {','.join(header)!r} != {','.join(FUNDING_HEADER)!r}"
        )
    body = rows[1:]
    for i, row in enumerate(body, start=2):
        if len(row) != len(FUNDING_HEADER):
            raise DataValidationError(
                f"{source}: row {i} has {len(row)} fields, expected {len(FUNDING_HEADER)}"
            )
    calc_raw = _int_column(body, 0, "calc_time", source, 2)
    interval = _int_column(body, 1, "funding_interval_hours", source, 2)
    rate = _float_column(body, 2, "last_funding_rate", source, 2)
    calc_ms = normalise_epoch_ms(calc_raw, source=source, field="calc_time")
    snapped, jitter = snap_funding_ms(calc_ms)
    bad = np.abs(jitter) > _JITTER_TOL_MS
    if bad.any():
        i = int(np.flatnonzero(bad)[0])
        raise DataValidationError(
            f"{source}: row {i + 2}: calc_time {int(calc_raw[i])} is {int(jitter[i])} ms from the "
            f"nearest whole hour; tolerance is {_JITTER_TOL_MS} ms"
        )
    bad = (interval <= 0) | (24 % np.where(interval > 0, interval, 1) != 0)
    if bad.any():
        i = int(np.flatnonzero(bad)[0])
        raise DataValidationError(
            f"{source}: row {i + 2}: funding_interval_hours {int(interval[i])} is not a positive "
            "divisor of 24"
        )
    return pd.DataFrame(
        {
            "funding_rate": rate,
            "funding_interval_hours": interval,
            "calc_time_utc": _ms_to_index(calc_ms, name=None),
        },
        index=_ms_to_index(snapped),
        columns=list(FUNDING_COLUMNS),
    )


# --------------------------------------------------------------------------------------- validation


def _days(index: pd.Index, limit: int = 5) -> str:
    return ", ".join(ts.strftime("%Y-%m-%d") for ts in index[:limit])


def _sources_at(df: pd.DataFrame, mask: np.ndarray) -> str:
    if _SOURCE_COL not in df.columns:
        return ""
    files = sorted(set(df.loc[mask, _SOURCE_COL]))
    return f" in {', '.join(files)}"


def _expected_days(t0: pd.Timestamp, t1: pd.Timestamp) -> pd.DatetimeIndex:
    idx = pd.date_range(t0, t1, freq="D", inclusive="left", unit="ns", tz="UTC")
    idx.name = "ts_utc"
    return idx


def validate_ohlcv(df: pd.DataFrame, t0: pd.Timestamp, t1: pd.Timestamp, symbol: str) -> None:
    """Check Day coverage and candle sanity for rows already filtered to ``[t0, t1)`` (Req 6).

    An optional ``_source`` column (file path per row) is used only for error messages.
    """
    idx = df.index
    dup = idx.duplicated(keep=False)
    if dup.any():
        days = pd.DatetimeIndex(idx[dup]).unique()
        raise DataValidationError(
            f"{symbol}: duplicated Days {_days(days, 10)}{_sources_at(df, dup)}"
        )
    expected = _expected_days(t0, t1)
    missing = expected.difference(idx)
    if len(missing):
        raise DataValidationError(
            f"{symbol}: {len(missing)} Day(s) missing in [{t0.date()}, {t1.date()}): "
            f"first missing {_days(missing)}"
        )
    prices = df[list(PRICE_COLUMNS)].to_numpy(dtype=np.float64)
    bad = ~np.isfinite(prices).all(axis=1) | (prices <= 0).any(axis=1)
    if bad.any():
        raise DataValidationError(
            f"{symbol}: non-finite or non-positive price on {_days(idx[bad])}{_sources_at(df, bad)}"
        )
    o, h, lo, c = (df[k].to_numpy() for k in PRICE_COLUMNS)
    bad = (lo > np.minimum(o, c)) | (h < np.maximum(o, c)) | (lo > h)
    if bad.any():
        i = int(np.flatnonzero(bad)[0])
        raise DataValidationError(
            f"{symbol}: inconsistent candle on {idx[i].date()}{_sources_at(df, bad)}: "
            f"open={float(o[i])!r} high={float(h[i])!r} low={float(lo[i])!r} close={float(c[i])!r}"
        )
    vols = df[list(VOLUME_COLUMNS)].to_numpy(dtype=np.float64)
    bad = ~np.isfinite(vols).all(axis=1) | (vols < 0).any(axis=1)
    bad |= df["taker_buy_volume"].to_numpy() > df["volume"].to_numpy()
    bad |= df["taker_buy_quote_volume"].to_numpy() > df["quote_volume"].to_numpy()
    if bad.any():
        raise DataValidationError(
            f"{symbol}: negative, NaN or inconsistent volume (taker buy above total) on "
            f"{_days(idx[bad])}{_sources_at(df, bad)}"
        )


def validate_funding(df: pd.DataFrame, t0: pd.Timestamp, t1: pd.Timestamp, symbol: str) -> None:
    """Check rates, duplicates and the gap rule on sorted events filtered to ``[t0, t1)`` (Req 7)."""
    idx = df.index
    if len(idx) == 0:
        raise DataValidationError(f"{symbol}: no funding events in [{t0.isoformat()}, {t1.isoformat()})")
    dup = idx.duplicated(keep=False)
    if dup.any():
        raise DataValidationError(
            f"{symbol}: duplicate funding instant {idx[dup][0].isoformat()}{_sources_at(df, dup)}"
        )
    rate = df["funding_rate"].to_numpy(dtype=np.float64)
    bad = ~np.isfinite(rate) | (np.abs(rate) >= FUNDING_RATE_BOUND)
    if bad.any():
        raise DataValidationError(
            f"{symbol}: funding_rate NaN, infinite or |rate| >= {FUNDING_RATE_BOUND} at "
            f"{idx[bad][0].isoformat()}{_sources_at(df, bad)} (percent instead of fraction?)"
        )
    inst = idx.as_unit("ns").asi8 // 1_000_000  # ms
    hours = df["funding_interval_hours"].to_numpy(dtype=np.int64)
    gap = np.diff(inst)
    ok = (gap == hours[:-1] * HOUR_MS) | (gap == hours[1:] * HOUR_MS)
    if not ok.all():
        i = int(np.flatnonzero(~ok)[0])
        raise DataValidationError(
            f"{symbol}: funding gap {gap[i] / HOUR_MS:g} h between {idx[i].isoformat()} "
            f"(interval {hours[i]} h) and {idx[i + 1].isoformat()} (interval {hours[i + 1]} h)"
            f"{_sources_at(df, np.isin(np.arange(len(idx)), [i, i + 1]))}"
        )
    t0_ms, t1_ms = t0.value // 1_000_000, t1.value // 1_000_000
    if not inst[0] - t0_ms < hours[0] * HOUR_MS:
        raise DataValidationError(
            f"{symbol}: first funding instant {idx[0].isoformat()} is {(inst[0] - t0_ms) / HOUR_MS:g} h "
            f"after t0={t0.isoformat()}, not less than its interval {hours[0]} h"
        )
    if t1_ms - inst[-1] > hours[-1] * HOUR_MS:
        raise DataValidationError(
            f"{symbol}: last funding instant {idx[-1].isoformat()} is {(t1_ms - inst[-1]) / HOUR_MS:g} h "
            f"before t1={t1.isoformat()}, more than its interval {hours[-1]} h"
        )


# ------------------------------------------------------------------------------------------ loaders


def _prepare(symbol: object, t0: object, t1: object, unseal_test: object, data_root: object) -> tuple[str, pd.Timestamp, pd.Timestamp, Path]:
    sym = _check_symbol(symbol)
    a, b = _check_range(t0, t1)
    _check_seal(sym, a, b, unseal_test)
    root, _ = resolve_data_root(data_root)  # type: ignore[arg-type]
    return sym, a, b, root


def _read_verified(root: Path, dataset: str, symbol: str, ym: tuple[int, int]) -> tuple[Path, bytes]:
    path = month_path(root, dataset, symbol, ym)
    verify_checksum(path, symbol=symbol)
    return path, read_month_bytes(path, symbol=symbol)


def load_ohlcv(
    symbol: str,
    t0: datetime,
    t1: datetime,
    *,
    data_root: str | os.PathLike[str] | None = None,
    unseal_test: bool = False,
) -> pd.DataFrame:
    """Daily OHLCV for every UTC Day in ``[t0, t1)``, indexed by ``ts_utc`` (the Day start)."""
    sym, a, b, root = _prepare(symbol, t0, t1, unseal_test, data_root)
    frames = []
    for ym in plan_months(a, b, "klines"):
        path, raw = _read_verified(root, "klines", sym, ym)
        try:
            df = parse_klines(raw, str(path))
        except DataValidationError as exc:
            raise DataValidationError(f"{sym}: {exc}") from None
        wrong = (df.index.year != ym[0]) | (df.index.month != ym[1])
        if wrong.any():
            raise DataValidationError(
                f"{sym}: {path} holds Day {df.index[wrong][0].date()} outside "
                f"{ym[0]:04d}-{ym[1]:02d}"
            )
        frames.append(df.assign(**{_SOURCE_COL: str(path)}))
    out = pd.concat(frames)
    out = out[(out.index >= a) & (out.index < b)]
    out = out.sort_index(kind="stable")
    validate_ohlcv(out, a, b, sym)
    out = out.drop(columns=[_SOURCE_COL])
    out.index.name = "ts_utc"
    return out


def load_funding(
    symbol: str,
    t0: datetime,
    t1: datetime,
    *,
    data_root: str | os.PathLike[str] | None = None,
    unseal_test: bool = False,
) -> pd.DataFrame:
    """Funding events whose snapped Funding instant lies in ``[t0, t1)``, sign as recorded."""
    sym, a, b, root = _prepare(symbol, t0, t1, unseal_test, data_root)
    frames = []
    for ym in plan_months(a, b, "funding"):
        path, raw = _read_verified(root, "funding", sym, ym)
        try:
            df = parse_funding(raw, str(path))
        except DataValidationError as exc:
            raise DataValidationError(f"{sym}: {exc}") from None
        frames.append(df.assign(**{_SOURCE_COL: str(path)}))
    out = pd.concat(frames)
    out = out[(out.index >= a) & (out.index < b)]
    out = out.sort_index(kind="stable")
    validate_funding(out, a, b, sym)
    out = out.drop(columns=[_SOURCE_COL])
    out.index.name = "ts_utc"
    return out


def _check_funding_schema(funding: object) -> pd.DataFrame:
    if not isinstance(funding, pd.DataFrame):
        raise ValueError(f"funding must be a DataFrame from load_funding, got {type(funding).__name__}")
    if tuple(funding.columns) != FUNDING_COLUMNS:
        raise ValueError(f"funding columns {list(funding.columns)} != {list(FUNDING_COLUMNS)}")
    idx = funding.index
    if not isinstance(idx, pd.DatetimeIndex) or str(idx.dtype) != _TS_DTYPE or idx.name != "ts_utc":
        raise ValueError(f"funding index must be a DatetimeIndex 'ts_utc' of dtype {_TS_DTYPE}")
    dtypes = {k: str(v) for k, v in funding.dtypes.items()}
    expected = {"funding_rate": "float64", "funding_interval_hours": "int64", "calc_time_utc": _TS_DTYPE}
    if dtypes != expected:
        raise ValueError(f"funding dtypes {dtypes} != {expected}")
    return funding


def daily_funding(funding: pd.DataFrame, t0: datetime, t1: datetime) -> pd.DataFrame:
    """Sum funding per UTC Day: an event at instant ``s`` belongs to Day ``floor(s, 1 day)``.

    A positive ``funding_rate_sum`` means a long position held that Day pays and a short receives.
    Pure: no I/O and the input frame is not modified.
    """
    a, b = _check_range(t0, t1)
    _check_funding_schema(funding)
    idx = funding.index
    outside = (idx < a) | (idx >= b)
    if outside.any():
        raise ValueError(
            f"funding has event {idx[outside][0].isoformat()} outside [{a.isoformat()}, {b.isoformat()})"
        )
    day = idx.floor("D")
    grouped = funding["funding_rate"].groupby(day)
    out = pd.DataFrame({"funding_rate_sum": grouped.sum(), "n_events": grouped.size()})
    out = out.reindex(_expected_days(a, b))
    missing = out["n_events"].isna().to_numpy()
    if missing.any():
        days = out.index[missing]
        raise DataValidationError(
            f"{len(days)} Day(s) without funding events: {_days(days)}"
        )
    out = out.astype({"funding_rate_sum": "float64", "n_events": "int64"})
    out.index.name = "ts_utc"
    return out


# ----------------------------------------------------------------------------------- sample slice


def regenerate_sample(
    cache_root: Path,
    sample_root: Path,
    *,
    months: Sequence[tuple[int, int]] = SAMPLE_MONTHS,
    symbols: Sequence[str] = SYMBOLS,
) -> list[Path]:
    """Copy verified cache zip members verbatim into ``sample_root`` as ``.csv`` + ``.CHECKSUM``.

    Refuses any month outside the development period before reading a file. All sources are
    verified and read before anything is written. Returns the written paths in a fixed order.
    """
    months = [tuple(m) for m in months]
    for ym in months:
        if len(ym) != 2 or not all(isinstance(x, int) for x in ym) or not 1 <= ym[1] <= 12:
            raise ValueError(f"month {ym!r} must be a (year, month) pair of ints")
        first_day = datetime(ym[0], ym[1], 1, tzinfo=UTC)
        if not DEV_START <= first_day < DEV_END:
            raise SealedPeriodError(
                f"sample month {ym[0]:04d}-{ym[1]:02d} is outside the development period "
                f"[{DEV_START.date()}, {DEV_END.date()}); the sample never includes sealed months"
            )
    syms = [_check_symbol(s) for s in symbols]
    cache_root, sample_root = Path(cache_root), Path(sample_root)
    planned: list[tuple[Path, bytes]] = []
    for sym in syms:
        for dataset, (subdir, _) in DATASETS.items():
            for ym in months:
                stem = _stem(dataset, sym, ym)  # type: ignore[arg-type]
                src = cache_root / subdir / sym / f"{stem}.zip"
                if not src.is_file():
                    raise MissingDataError(f"{sym}: missing cache zip {src}")
                verify_checksum(src, symbol=sym)
                planned.append((sample_root / subdir / sym / f"{stem}.csv", read_month_bytes(src, symbol=sym)))
    written: list[Path] = []
    for dst, data in planned:
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(data)
        sidecar = dst.with_name(dst.name + ".CHECKSUM")
        sidecar.write_bytes(f"{hashlib.sha256(data).hexdigest()}  {dst.name}\n".encode("ascii"))
        written += [dst, sidecar]
    return written
