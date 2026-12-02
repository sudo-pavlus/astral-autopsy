"""Vigil store: the hash-chained Ledger, canonical JSON, atomic writes and the Upstream file reader.

Entertainment and educational project. Not financial advice. Paper trading only: this module reads
public data.binance.vision files that are already on disk (verified against their ``.CHECKSUM``
sidecars through the market module) and writes the Vigil's own files. It opens no connection, holds
no keys and reads no clock.

Design: ``.kiro/specs/vigil/design.md`` ("The ledger", "One run, per asset").
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from astral_autopsy import market

__all__ = [
    "LedgerError",
    "canonical_json",
    "entry_hash",
    "genesis_prev",
    "make_entry",
    "append",
    "verify_chain",
    "verify_tip",
    "serialize",
    "parse_ledger",
    "write_atomic",
    "write_files_atomic",
    "CandleFile",
    "FundingFile",
    "read_candle_file",
    "read_funding_file",
    "load_prelive_sources",
    "VISION_BASE_URL",
    "VISION_KINDS",
    "vision_relpath",
    "vision_url",
    "is_allowed_url",
    "Fetched",
    "Missing",
    "UpstreamCache",
]


class LedgerError(Exception):
    """The Ledger fails verification (exit status 3). ``seq`` is the first bad Entry, or None."""

    exit_code = 3

    def __init__(self, message: str, *, asset: str | None = None, seq: int | None = None) -> None:
        self.asset = asset
        self.seq = seq
        where = f"{asset}: " if asset else ""
        at = f" at seq {seq}" if seq is not None else ""
        super().__init__(f"ledger rewrite detected: {where}{message}{at}")


# ----------------------------------------------------------------------------- canonical JSON


def _check_json_value(v: Any, path: str) -> None:
    if isinstance(v, bool) or v is None or isinstance(v, str):
        return
    if isinstance(v, int):
        return
    if isinstance(v, float):
        if not math.isfinite(v):
            raise ValueError(f"{path}: non-finite float {v!r} cannot enter the Ledger")
        return
    if isinstance(v, Mapping):
        for k, x in v.items():
            if not isinstance(k, str):
                raise ValueError(f"{path}: mapping key {k!r} is not a string")
            _check_json_value(x, f"{path}.{k}")
        return
    if isinstance(v, (list, tuple)):
        for i, x in enumerate(v):
            _check_json_value(x, f"{path}[{i}]")
        return
    raise ValueError(f"{path}: {type(v).__name__} is not a JSON value (convert numpy and dates first)")


def canonical_json(obj: Any) -> str:
    """One line: sorted keys, no spaces, ASCII only, no NaN. Floats use Python's shortest repr."""
    _check_json_value(obj, "$")
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("ascii")).hexdigest()


def entry_hash(entry: Mapping[str, Any]) -> str:
    """sha256 of the canonical JSON of the Entry without its ``hash`` field."""
    return _sha256_text(canonical_json({k: v for k, v in entry.items() if k != "hash"}))


def genesis_prev(prereg_bytes: bytes) -> str:
    """The Genesis entry's ``prev``: sha256 of the exact bytes of the Pre-registration file."""
    return hashlib.sha256(prereg_bytes).hexdigest()


_RESERVED = ("seq", "type", "prev", "hash")


def make_entry(seq: int, prev: str, type_: str, body: Mapping[str, Any]) -> dict[str, Any]:
    clash = [k for k in body if k in _RESERVED]
    if clash:
        raise ValueError(f"entry body may not set {clash}")
    entry: dict[str, Any] = {"seq": seq, "type": type_, "prev": prev, **body}
    entry["hash"] = entry_hash(entry)
    return entry


def append(entries: Sequence[Mapping[str, Any]], type_: str, body: Mapping[str, Any], *,
           prereg_bytes: bytes | None = None) -> list[dict[str, Any]]:
    """Return a new list with one Entry appended (the input is not modified)."""
    out = [dict(e) for e in entries]
    if out:
        prev = out[-1]["hash"]
    else:
        if type_ != "genesis" or prereg_bytes is None:
            raise ValueError("the first Entry must be the genesis entry, with the Pre-registration bytes")
        prev = genesis_prev(prereg_bytes)
    out.append(make_entry(len(out), prev, type_, body))
    return out


ENTRY_TYPES = ("genesis", "candle", "funding_month", "model", "decisions", "settled")


def verify_chain(entries: Sequence[Mapping[str, Any]], prereg_bytes: bytes, *, asset: str,
                 expected_genesis: Mapping[str, Any] | None = None) -> None:
    """Check seq, prev links, hashes, the Genesis binding and (optionally) Genesis values."""
    if not entries:
        return
    prev = genesis_prev(prereg_bytes)
    for i, e in enumerate(entries):
        if not isinstance(e, Mapping):
            raise LedgerError("entry is not an object", asset=asset, seq=i)
        if e.get("seq") != i or isinstance(e.get("seq"), bool):
            raise LedgerError(f"seq {e.get('seq')!r} out of order", asset=asset, seq=i)
        if e.get("type") not in ENTRY_TYPES:
            raise LedgerError(f"unknown entry type {e.get('type')!r}", asset=asset, seq=i)
        if (e["type"] == "genesis") != (i == 0):
            raise LedgerError("genesis must be exactly the first entry", asset=asset, seq=i)
        if e.get("prev") != prev:
            msg = "pre-registration changed" if i == 0 else "prev does not link to the previous entry"
            raise LedgerError(msg, asset=asset, seq=i)
        if e.get("hash") != entry_hash(e):
            raise LedgerError("hash does not match the entry", asset=asset, seq=i)
        prev = e["hash"]
    g = entries[0]
    if g.get("asset") != asset:
        raise LedgerError(f"genesis asset {g.get('asset')!r} is not {asset}", asset=asset, seq=0)
    if g.get("prereg_sha256") != genesis_prev(prereg_bytes):
        raise LedgerError("pre-registration changed", asset=asset, seq=0)
    for k, v in (expected_genesis or {}).items():
        if g.get(k) != v:
            raise LedgerError(f"genesis value {k!r} differs", asset=asset, seq=0)


def verify_tip(entries: Sequence[Mapping[str, Any]], *, asset: str, tip: str | None, count: int | None) -> None:
    """Check the Ledger against the Chain tip and Entry count of the last published ``index.json``.

    The hash chain alone cannot see a deletion of the last Entries (the shorter chain is still
    valid). The published tip and count can (Req 10.7). ``None`` means nothing was published yet.
    """
    if tip is None and count is None:
        return
    if count is None or tip is None:
        raise LedgerError("published index has a tip without a count, or a count without a tip", asset=asset)
    if len(entries) < count:
        raise LedgerError(f"{len(entries)} entries, the published index lists {count} (deleted tail)",
                          asset=asset, seq=len(entries))
    if count and entries[count - 1].get("hash") != tip:
        raise LedgerError("entry at the published tip differs from the published chain tip", asset=asset, seq=count - 1)


def serialize(entries: Sequence[Mapping[str, Any]]) -> bytes:
    return "".join(canonical_json(dict(e)) + "\n" for e in entries).encode("ascii")


def _no_constant(name: str) -> None:
    raise ValueError(f"non-finite JSON constant {name}")


def parse_ledger(raw: bytes, *, asset: str) -> list[dict[str, Any]]:
    """Parse a Ledger file. Every line must be the canonical form of the object it encodes."""
    if raw == b"":
        return []
    if not raw.endswith(b"\n"):
        raise LedgerError("file does not end with a newline (truncated?)", asset=asset)
    out: list[dict[str, Any]] = []
    for i, line in enumerate(raw[:-1].split(b"\n")):
        try:
            text = line.decode("ascii")
            obj = json.loads(text, parse_constant=_no_constant)
        except (UnicodeDecodeError, ValueError) as exc:
            raise LedgerError(f"line {i + 1} is not JSON ({exc})", asset=asset, seq=i) from None
        if not isinstance(obj, dict) or canonical_json(obj) != text:
            raise LedgerError(f"line {i + 1} is not canonical JSON", asset=asset, seq=i)
        out.append(obj)
    return out


# ----------------------------------------------------------------------------- atomic writes


def write_atomic(target: Path, data: bytes) -> None:
    """Write to a temporary file in the target's directory, then replace the target in one step."""
    write_files_atomic({Path(target): data})


def write_files_atomic(files: Mapping[Path, bytes]) -> None:
    """Write every file to a temporary sibling first; replace the targets only when all are written.

    On any error before the replace step no target changes and every temporary file is removed.
    Each target is replaced atomically; the set of targets is not one atomic unit (POSIX has no
    multi-file rename), so a crash during the replace step can leave some targets new and some old.
    """
    temps: list[tuple[str, Path]] = []
    try:
        for target, data in files.items():
            target = Path(target)
            target.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=target.parent)
            temps.append((tmp, target))
            with os.fdopen(fd, "wb") as fh:
                fh.write(data)
                fh.flush()
                os.fsync(fh.fileno())
        for tmp, target in temps:
            os.replace(tmp, target)
    finally:
        for tmp, _ in temps:
            Path(tmp).unlink(missing_ok=True)


# ----------------------------------------------------------------------- Upstream files (on disk)


@dataclass(frozen=True, slots=True)
class CandleFile:
    """One verified daily Candle file: its name, sha256 and the Day's OHLC."""

    name: str
    sha256: str
    day: date
    open: float
    high: float
    low: float
    close: float


@dataclass(frozen=True, slots=True)
class FundingFile:
    """One verified monthly Funding file: its name, sha256 and the parsed events."""

    name: str
    sha256: str
    month: str
    events: pd.DataFrame


def _verified_bytes(path: Path, asset: str) -> tuple[str, bytes]:
    digest = market.verify_checksum(path, symbol=asset)  # before any parsing (Req 8.3)
    return digest, market.read_month_bytes(path, symbol=asset)


def read_candle_file(path: Path, asset: str, day: date) -> CandleFile:
    """Verify, parse and validate one daily kline zip. Raises a ``market.MarketDataError``."""
    path = Path(path)
    digest, raw = _verified_bytes(path, asset)
    try:
        df = market.parse_klines(raw, path.name)
    except market.DataValidationError as exc:
        raise market.DataValidationError(f"{asset}: {exc}") from None
    t0 = pd.Timestamp(day, tz="UTC")
    if len(df) != 1 or df.index[0] != t0:
        raise market.DataValidationError(
            f"{asset}: {path.name} must hold exactly the one Day {day.isoformat()}, found "
            f"{[str(x.date()) for x in df.index[:3]]}"
        )
    market.validate_ohlcv(df, t0, t0 + pd.Timedelta(days=1), asset)
    row = df.iloc[0]
    return CandleFile(
        name=path.name, sha256=digest, day=day, open=float(row["open"]), high=float(row["high"]),
        low=float(row["low"]), close=float(row["close"]),
    )


def read_funding_file(path: Path, asset: str, month: str) -> FundingFile:
    """Verify and parse one monthly funding zip; events keep the market module's snap and sign."""
    path = Path(path)
    digest, raw = _verified_bytes(path, asset)
    try:
        events = market.parse_funding(raw, path.name)
    except market.DataValidationError as exc:
        raise market.DataValidationError(f"{asset}: {exc}") from None
    events = events.sort_index(kind="stable")
    events.index.name = "ts_utc"
    y, m = (int(x) for x in month.split("-"))
    t0 = pd.Timestamp(year=y, month=m, day=1, tz="UTC")
    t1 = t0 + pd.offsets.MonthBegin(1)
    outside = (events.index < t0) | (events.index >= t1)
    if outside.any():
        raise market.DataValidationError(
            f"{asset}: {path.name} holds funding instant {events.index[outside][0].isoformat()} outside {month}"
        )
    market.validate_funding(events, t0, t1, asset)
    return FundingFile(name=path.name, sha256=digest, month=month, events=events)


# --------------------------------------------------------------------------- Pre-live sources


def load_prelive_sources(*_: object, **__: object) -> None:
    """Load the Machine's Pre-live training sources (Req 3.3).

    These sources include the sealed test period. The function is written only after the final
    evaluation exists, so that no code path can read sealed data before it.
    """
    raise NotImplementedError("written after the final evaluation")


# ------------------------------------------------------------- data.binance.vision names (strings)

VISION_BASE_URL = "https://data.binance.vision/"
VISION_KINDS: Mapping[str, str] = {
    "daily_klines": "data/spot/daily/klines/{symbol}/1d/{symbol}-1d-{period}.zip",
    "monthly_klines": "data/spot/monthly/klines/{symbol}/1d/{symbol}-1d-{period}.zip",
    "monthly_funding": "data/futures/um/monthly/fundingRate/{symbol}/{symbol}-fundingRate-{period}.zip",
}
_PERIOD_FMT = {"daily_klines": "%Y-%m-%d", "monthly_klines": "%Y-%m", "monthly_funding": "%Y-%m"}
_PERIOD_RE = {k: re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}" if f == "%Y-%m-%d" else r"[0-9]{4}-[0-9]{2}", re.ASCII)
              for k, f in _PERIOD_FMT.items()}
_SYM = "(?P<s>BTCUSDT|ETHUSDT)"
_URL_RES = tuple(
    re.compile(
        re.escape(VISION_BASE_URL)
        + re.escape(tpl.split("{symbol}")[0])
        + _SYM + re.escape(tpl.split("{symbol}")[1]) + "(?P=s)"
        + re.escape(tpl.split("{symbol}")[2].split("{period}")[0])
        + _PERIOD_RE[kind].pattern + r"\.zip(?:\.CHECKSUM)?",
        re.ASCII,
    )
    for kind, tpl in VISION_KINDS.items()
)


def vision_relpath(kind: str, symbol: str, period: str) -> str:
    """Relative path of one public file, e.g. ``data/spot/daily/klines/BTCUSDT/1d/BTCUSDT-1d-2026-12-05.zip``."""
    if kind not in VISION_KINDS:
        raise ValueError(f"unknown file kind {kind!r}; allowed: {', '.join(VISION_KINDS)}")
    if symbol not in market.SYMBOLS:
        raise ValueError(f"unknown symbol {symbol!r}; allowed symbols: {', '.join(market.SYMBOLS)}")
    if not isinstance(period, str) or not _PERIOD_RE[kind].fullmatch(period):
        raise ValueError(f"period {period!r} does not fit {kind}")
    datetime.strptime(period, _PERIOD_FMT[kind])  # a real calendar day or month
    return VISION_KINDS[kind].format(symbol=symbol, period=period)


def vision_url(kind: str, symbol: str, period: str, *, checksum: bool = False) -> str:
    """HTTPS URL of a public file or its ``.CHECKSUM`` sidecar. Builds a string; opens nothing."""
    return VISION_BASE_URL + vision_relpath(kind, symbol, period) + (".CHECKSUM" if checksum else "")


def is_allowed_url(url: object) -> bool:
    """True only for the exact file patterns of design.md "URL allowlist" on data.binance.vision."""
    return isinstance(url, str) and any(r.fullmatch(url) for r in _URL_RES)


@dataclass(frozen=True, slots=True)
class Fetched:
    url: str
    body: bytes


@dataclass(frozen=True, slots=True)
class Missing:
    url: str


Fetcher = Callable[[str], "Fetched | Missing"]


class UpstreamCache:
    """Upstream files in the cache, which mirrors the URL path under ``root``.

    ``candle`` and ``funding`` return the parsed, checksum-verified file or ``Missing``. With a
    ``fetcher`` (``vigil.fetch`` bound to a transport), a file that is not cached is fetched with its
    sidecar first; without one (``--offline``) only cached files are used. A downloaded pair that
    fails verification is removed from the cache again and the error propagates (exit 2).
    """

    def __init__(self, root: Path, fetcher: Fetcher | None = None) -> None:
        self.root = Path(root)
        self.fetcher = fetcher

    def _ensure(self, kind: str, asset: str, period: str) -> Path | Missing:
        rel = vision_relpath(kind, asset, period)
        path = self.root / rel
        if path.is_file():
            return path
        if self.fetcher is None:
            return Missing(VISION_BASE_URL + rel)
        got = []
        for url in (vision_url(kind, asset, period), vision_url(kind, asset, period, checksum=True)):
            r = self.fetcher(url)
            if isinstance(r, Missing):
                return r
            got.append(r.body)
        sidecar = path.with_name(path.name + ".CHECKSUM")
        write_files_atomic({path: got[0], sidecar: got[1]})
        return path

    def _drop(self, path: Path) -> None:
        if self.fetcher is not None:  # only files this run downloaded could be bad and new
            path.unlink(missing_ok=True)
            path.with_name(path.name + ".CHECKSUM").unlink(missing_ok=True)

    def candle(self, asset: str, day: date) -> CandleFile | Missing:
        p = self._ensure("daily_klines", asset, day.isoformat())
        if isinstance(p, Missing):
            return p
        try:
            return read_candle_file(p, asset, day)
        except market.MarketDataError:
            self._drop(p)
            raise

    def funding(self, asset: str, month: str) -> FundingFile | Missing:
        p = self._ensure("monthly_funding", asset, month)
        if isinstance(p, Missing):
            return p
        try:
            return read_funding_file(p, asset, month)
        except market.MarketDataError:
            self._drop(p)
            raise
