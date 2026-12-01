"""Synthetic Binance Vision month files for the market tests.

All prices and rates here are made-up numbers (for example open = 100 + i). Nothing is copied from
real data.
"""

from __future__ import annotations

import calendar
import hashlib
import zipfile
from datetime import datetime, timezone
from pathlib import Path

DAY_MS = 86_400_000
HOUR_MS = 3_600_000
SUBDIR = {"klines": ("raw", "1d"), "funding": ("funding", "fundingRate")}


def epoch_ms(year: int, month: int, day: int = 1, hour: int = 0) -> int:
    return int(datetime(year, month, day, hour, tzinfo=timezone.utc).timestamp()) * 1000


def kline_row(open_ms: int, i: int = 0, unit: str = "ms") -> list[str]:
    o, c = 100.0 + i, 101.5 + i
    h, lo = max(o, c) + 2.25, min(o, c) - 1.75
    vol, qvol = 10.0 + i, 1000.0 + 10 * i
    close_ms = open_ms + DAY_MS - 1
    if unit == "us":
        ot, ct = open_ms * 1000, close_ms * 1000 + 999
    else:
        ot, ct = open_ms, close_ms
    return [
        str(ot), repr(o), repr(h), repr(lo), repr(c), repr(vol), str(ct), repr(qvol),
        str(50 + i), repr(vol / 2), repr(qvol / 2), "0",
    ]


def kline_rows(year: int, month: int, unit: str = "ms") -> list[list[str]]:
    n = calendar.monthrange(year, month)[1]
    start = epoch_ms(year, month)
    return [kline_row(start + d * DAY_MS, d, unit) for d in range(n)]


def funding_rows(
    t0_ms: int,
    t1_ms: int,
    interval_h: int = 8,
    jitter_ms: int = 7,
    rate: float = 0.0001,
) -> list[list[str]]:
    """Header plus one event per interval for instants in [t0_ms, t1_ms)."""
    rows = [["calc_time", "funding_interval_hours", "last_funding_rate"]]
    s = t0_ms
    k = 0
    while s < t1_ms:
        r = rate if k % 3 else -rate  # alternate signs so sign handling is exercised
        rows.append([str(s + jitter_ms), str(interval_h), repr(r)])
        s += interval_h * HOUR_MS
        k += 1
    return rows


def month_funding_rows(year: int, month: int, **kw: object) -> list[list[str]]:
    ny, nm = (year + 1, 1) if month == 12 else (year, month + 1)
    return funding_rows(epoch_ms(year, month), epoch_ms(ny, nm), **kw)  # type: ignore[arg-type]


def to_csv_bytes(rows: list[list[str]]) -> bytes:
    return "".join(",".join(r) + "\n" for r in rows).encode("ascii")


def write_month(
    root: Path,
    dataset: str,
    symbol: str,
    ym: tuple[int, int],
    rows: list[list[str]] | bytes,
    fmt: str = "zip",
    checksum: str = "ok",
    member: str | None = None,
    extra_members: tuple[str, ...] = (),
) -> Path:
    """Write one Month file (zip or csv) plus its .CHECKSUM sidecar; return the file path.

    checksum: "ok", "bad" (wrong digest), "missing", "wrong-name", "upper" (upper-case hex).
    """
    subdir, kind = SUBDIR[dataset]
    stem = f"{symbol}-{kind}-{ym[0]:04d}-{ym[1]:02d}"
    folder = Path(root) / subdir / symbol
    folder.mkdir(parents=True, exist_ok=True)
    data = rows if isinstance(rows, bytes) else to_csv_bytes(rows)
    path = folder / f"{stem}.{fmt}"
    if fmt == "zip":
        with zipfile.ZipFile(path, "w") as zf:
            zf.writestr(member or f"{stem}.csv", data)
            for extra in extra_members:
                zf.writestr(extra, b"x\n")
    else:
        path.write_bytes(data)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    name = path.name
    if checksum == "bad":
        digest = ("0" if digest[0] != "0" else "1") + digest[1:]
    elif checksum == "wrong-name":
        name = "other-" + name
    elif checksum == "upper":
        digest = digest.upper()
    if checksum != "missing":
        (folder / f"{path.name}.CHECKSUM").write_text(f"{digest}  {name}\n")
    return path


def write_klines(root: Path, symbol: str, months: list[tuple[int, int]], **kw: object) -> None:
    for ym in months:
        write_month(root, "klines", symbol, ym, kline_rows(*ym), **kw)  # type: ignore[arg-type]


def write_funding(root: Path, symbol: str, months: list[tuple[int, int]], **kw: object) -> None:
    for ym in months:
        write_month(root, "funding", symbol, ym, month_funding_rows(*ym), **kw)  # type: ignore[arg-type]
