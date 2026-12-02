"""The Book of the Machine and the prophecy test (pre-registration 2026-12-02, sections B and C).

Entertainment and educational project. Not financial advice. There is no scientific evidence that
astrology predicts returns. Paper trading only: no exchange accounts, no API keys, no order
endpoints. The Book is an in-sample, descriptive and untested table of mean returns per sky cell;
nothing here claims that a cell, or the sky, predicts returns.

Everything here is computed on the development period 2020-01-01 to 2023-12-31 only. Every public
function refuses an input that holds a Day on or after 2024-01-01 (the Seal), so no Test-period
date can be read. The prophecy test (section C) is a separate pre-registered family of one test per
asset; it never enters the report's Holm family (``report.DEFAULT_FAMILY``, m = 12).

Pure: no file, network, clock or environment access, no printing, no global random state.
Randomness enters only through ``report.test_seed_sequence`` of the pre-registered keys.

Design: ``.kiro/specs/machine/design.md`` ("The Book of the Machine", "The prophecy test").
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction
from types import MappingProxyType
from typing import Any

import numpy as np
import pandas as pd

from astral_autopsy import engine, machine, market, report, sky
from astral_autopsy.engine import EngineConfig

# ---------------------------------------------------------------------------- pinned constants

BOOK_BODIES: tuple[str, ...] = ("sun", "moon", "mercury", "venus", "mars", "jupiter", "saturn")  # B1
MOON_PHASE_NAMES: tuple[str, ...] = (  # the 8 phase names of the sky index, in index order (B1)
    "new", "waxing_crescent", "first_quarter", "waxing_gibbous",
    "full", "waning_gibbous", "last_quarter", "waning_crescent",
)
CELL_COLUMNS: tuple[str, ...] = (*BOOK_BODIES, "moon_phase")
CELLS: tuple[str, ...] = (
    *(f"{b}:{s}" for b in BOOK_BODIES for s in sky.SIGNS),
    *(f"moon_phase:{p}" for p in MOON_PHASE_NAMES),
)  # 92 cells, fixed order
N_CELLS = 92
SILENT_MIN_DAYS = 20  # B3: n < 20 is silent
STRONG_ABS_T = 2.0  # B4: strong if |t| >= 2
N_CHANCE_BOOKS = 2  # B6
N_STRONG_NULL = report.N_NULL  # B7: 1000 Chance Books
MAX_DOCTRINE_SENTENCES = 7  # B5
DESCRIPTIVE_LABEL = "in-sample, descriptive, not tested"  # B5
MIN_SHIFT_DAYS = report.MIN_SHIFT_DAYS  # B6, B7: 30; no correlation cap on a return series
PROPHECY_ALPHA = Fraction(1, 20)  # C2: held only if p < 0.05
PROPHECY_RULE_ID = "book-prophecy"
LABELS = ("benefic", "malefic", "silent")

_DAY = pd.Timedelta(days=1)
BOOK_START = pd.Timestamp(market.DEV_START)  # 2020-01-01
BOOK_END = pd.Timestamp(market.DEV_END) - _DAY  # 2023-12-31, the last Development Day
PROPHECY_LEARN_START = BOOK_START  # C1: from 2020-01-01 ...
PROPHECY_LEARN_END = pd.Timestamp("2021-12-31", tz="UTC")  # ... days with t + 2 <= 2021-12-31
PROPHECY_APPLY_START = pd.Timestamp("2022-01-01", tz="UTC")  # C1: applied 2022-01-01 ..
PROPHECY_APPLY_END = BOOK_END  # .. 2023-12-31
SEAL_START = pd.Timestamp(market.TEST_START)  # 2024-01-01: no input may hold this Day or a later one

# C5: driver breakdown by body speed, defined before any real number.
DRIVER_GROUPS: Mapping[str, tuple[str, ...]] = MappingProxyType({
    "sun": ("sun",),
    "moon": ("moon",),  # the Moon's sign cells and its 8 phase cells
    "fast": ("mercury", "venus", "mars"),
    "slow": ("jupiter", "saturn"),
})
DRIVER_GROUP_NAMES: Mapping[str, str] = MappingProxyType({
    "sun": "the Sun", "moon": "the Moon", "fast": "the fast inner planets (Mercury, Venus, Mars)",
    "slow": "the slow planets (Jupiter, Saturn)",
})

ASSET_NAMES: Mapping[str, str] = MappingProxyType({"BTCUSDT": "Bitcoin", "ETHUSDT": "Ether"})
_TITLE = {"sun": "the Sun", "moon": "the Moon", "mercury": "Mercury", "venus": "Venus", "mars": "Mars",
          "jupiter": "Jupiter", "saturn": "Saturn"}
_PHASE_WORDS = {
    "new": "a new Moon", "waxing_crescent": "a waxing crescent Moon", "first_quarter": "a first-quarter Moon",
    "waxing_gibbous": "a waxing gibbous Moon", "full": "a full Moon", "waning_gibbous": "a waning gibbous Moon",
    "last_quarter": "a last-quarter Moon", "waning_crescent": "a waning crescent Moon",
}
_SIGN_TITLE = tuple(s.capitalize() for s in sky.SIGNS)
_MINUS = "\u2212"

# B8: which bodies a feature of the Machine names. Eclipse distances name no body (interpretation 5).
FEATURE_BODIES: Mapping[str, tuple[str, ...]] = MappingProxyType({
    "moon_elong_sin": ("moon",), "moon_elong_cos": ("moon",), "moon_sign": ("moon",), "sun_sign": ("sun",),
    **{f"retro_{b}": (b,) for b in machine.RETRO_BODIES},
    **{f"asp_{a}_{b}_{g}": (a, b) for a, b in sky.DEFAULT_PAIRS for g in machine.ASPECT_GROUPS},
    "days_since_lunar_eclipse": (), "days_to_lunar_eclipse": (),
})


# ---------------------------------------------------------------------------- seed keys (B6, B7, C2)


def _check_asset(asset: Any) -> str:
    if not isinstance(asset, str) or not asset or "|" in asset:
        raise ValueError(f"asset {asset!r} must be a non-empty str without '|'")
    return asset


def chance_key(asset: str) -> str:
    return f"book|chance|{_check_asset(asset)}|dev|display"


def order_key(asset: str) -> str:
    return f"book|order|{_check_asset(asset)}|dev|display"


def strong_key(asset: str) -> str:
    return f"book|strong|{_check_asset(asset)}|dev|descriptive"


def prophecy_key(asset: str) -> str:
    return f"book|prophecy|{_check_asset(asset)}|futures|1|dev2223|direction"


def book_keys(asset: str) -> tuple[str, ...]:
    """Every seed key of the Book and the prophecy for one asset (none may enter the Holm family)."""
    return chance_key(asset), order_key(asset), strong_key(asset), prophecy_key(asset)


# ---------------------------------------------------------------------------- validation and the Seal


def _check_days(idx: Any, name: str) -> pd.DatetimeIndex:
    if not isinstance(idx, pd.DatetimeIndex) or idx.tz is None or str(idx.tz) != "UTC":
        raise ValueError(f"{name} index must be a UTC DatetimeIndex of consecutive Day starts")
    if len(idx) == 0:
        raise ValueError(f"{name} is empty")
    if (idx != idx.normalize()).any():
        raise ValueError(f"{name} index holds a value that is not a Day start")
    if len(idx) > 1 and ((idx[1:] - idx[:-1]) != _DAY).any():
        raise ValueError(f"{name} index is not consecutive Days")
    if idx[-1] >= SEAL_START:
        raise ValueError(
            f"{name} holds {idx[-1].date()}, on or after {SEAL_START.date()}: the test period is sealed and the "
            "Book never reads it"
        )
    return idx


def _check_cells(cells: Any, name: str = "cells") -> pd.DataFrame:
    if not isinstance(cells, pd.DataFrame) or tuple(cells.columns) != CELL_COLUMNS:
        raise ValueError(f"{name} must be a DataFrame with columns {CELL_COLUMNS}")
    _check_days(cells.index, name)
    v = cells.to_numpy()
    if not np.issubdtype(v.dtype, np.integer):
        raise ValueError(f"{name} must hold integer sign and phase indices")
    if v[:, :7].min() < 0 or v[:, :7].max() > 11 or v[:, 7].min() < 0 or v[:, 7].max() > 7:
        raise ValueError(f"{name}: signs must be in 0..11 and moon_phase in 0..7")
    return cells


def _day(x: Any, name: str) -> pd.Timestamp:
    t = pd.Timestamp(x)
    if t.tzinfo is None or t != t.normalize():
        raise ValueError(f"{name} {x!r} must be a timezone-aware UTC Day start")
    t = t.tz_convert("UTC")
    if t >= SEAL_START:
        raise ValueError(f"{name} {t.date()} is in the sealed test period")
    return t


# ---------------------------------------------------------------------------- cells (B1)


def moon_phase_index(elongation_deg: Any) -> np.ndarray:
    """The sky index's phase name index: ``((2 d + 45) div 90) mod 8`` on ``d = floor(e + 0.5) mod 360``."""
    e = np.asarray(elongation_deg, dtype=np.float64)
    d = np.floor(e + 0.5).astype(np.int64) % 360
    return (((2 * d + 45) // 90) % 8).astype(np.int8)


def sky_cells(longitudes: pd.DataFrame) -> pd.DataFrame:
    """Signs of the seven bodies and the Moon's phase index at each Decision instant (B1).

    ``longitudes`` is ``machine.decision_longitudes(...)``: float64 degrees at tau_t. Signs are
    ``min(floor(lon / 30), 11)`` exactly as the Machine's ``sun_sign`` and ``moon_sign`` features.
    """
    cols = machine.DECISION_LONGITUDE_COLUMNS
    if not isinstance(longitudes, pd.DataFrame) or tuple(longitudes.columns) != cols:
        raise ValueError(f"longitudes must be a DataFrame with columns {cols}")
    _check_days(longitudes.index, "longitudes")
    lon = {b: longitudes[f"lon_{b}"].to_numpy(dtype=np.float64) for b in BOOK_BODIES}
    for b, v in lon.items():
        if not np.isfinite(v).all() or v.min() < 0.0 or v.max() >= 360.0:
            raise ValueError(f"longitudes of {b} must be finite and in [0, 360)")
    data = {b: np.minimum(np.floor(lon[b] / 30.0), 11.0).astype(np.int8) for b in BOOK_BODIES}
    elong = np.mod(lon["moon"] - lon["sun"], 360.0)
    elong = np.where(elong >= 360.0, 0.0, elong)  # as sky._norm360
    data["moon_phase"] = moon_phase_index(elong)
    return pd.DataFrame(data, index=pd.DatetimeIndex(longitudes.index, name="ts_utc"), columns=list(CELL_COLUMNS))


def cell_masks(cells: pd.DataFrame) -> np.ndarray:
    """Boolean (92, T) matrix: cell c holds on Day t, in ``CELLS`` order."""
    c = _check_cells(cells).to_numpy(dtype=np.int64)
    T = c.shape[0]
    out = np.zeros((N_CELLS, T), dtype=bool)
    for j in range(7):
        out[12 * j + c[:, j], np.arange(T)] = True
    out[84 + c[:, 7], np.arange(T)] = True
    return out


# ---------------------------------------------------------------------------- statistic, labels (B2-B4)


def decision_returns(opens: pd.Series) -> pd.Series:
    """r_t = O(t+2) / O(t+1) - 1 (the Decision of Day t, open to open, before costs); NaN on the last two Days."""
    if not isinstance(opens, pd.Series):
        raise ValueError("opens must be a pandas Series")
    _check_days(opens.index, "opens")
    o = opens.to_numpy(dtype=np.float64)
    if not np.isfinite(o).all() or not (o > 0).all():
        raise ValueError("opens must be finite and > 0")
    r = np.full(o.size, np.nan)
    if o.size >= 3:
        r[:-2] = o[2:] / o[1:-1] - 1.0
    return pd.Series(r, index=opens.index.copy(), name="r")


@dataclass(frozen=True)
class CellStat:
    cell: str  # "mars:gemini" or "moon_phase:full"
    body: str  # "mars"; "moon" for a phase cell
    place: str  # sign or phase name
    n: int
    mean: float | None
    sd: float | None
    t_stat: float | None
    label: str  # benefic | malefic | silent
    strong: bool

    @property
    def vote(self) -> int:
        return {"benefic": 1, "malefic": -1}.get(self.label, 0)

    def to_dict(self) -> dict:
        return {"cell": self.cell, "body": self.body, "place": self.place, "n": int(self.n),
                "mean": self.mean, "sd": self.sd, "t_stat": self.t_stat, "label": self.label,
                "strong": bool(self.strong)}


@dataclass(frozen=True)
class Book:
    asset: str
    kind: str  # "real", "chance", "prophecy_learn", "late"
    window: tuple[pd.Timestamp, pd.Timestamp]  # first Day, last Day whose open may be used
    offset: int | None  # circular shift of the returns (Chance Books only)
    n_returns: int  # Days with a known r_t
    cells: tuple[CellStat, ...]  # CELLS order

    @property
    def n_strong(self) -> int:
        return sum(1 for c in self.cells if c.strong)

    def votes(self) -> np.ndarray:
        return np.array([c.vote for c in self.cells], dtype=np.int64)

    def strong_cells(self) -> tuple[CellStat, ...]:
        """Strong cells by |t| descending; ties keep the fixed cell order."""
        s = [c for c in self.cells if c.strong]
        return tuple(sorted(s, key=lambda c: -abs(c.t_stat)))

    def to_dict(self) -> dict:
        return {
            "asset": self.asset, "kind": self.kind,
            "window_utc": [_iso(self.window[0]), _iso(self.window[1])],
            "offset": self.offset, "n_returns": int(self.n_returns), "n_strong": self.n_strong,
            "label": DESCRIPTIVE_LABEL,
            "cells": [c.to_dict() for c in self.cells],
        }


def _iso(ts: pd.Timestamp) -> str:
    return pd.Timestamp(ts).tz_convert("UTC").strftime("%Y-%m-%dT%H:%M:%SZ")


def _f(x: float) -> float | None:
    return float(x) if math.isfinite(x) else None


def _stats(R: np.ndarray, masks: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """(n, mean, sd, t) per cell for each row of R (m, K); masks (92, K). NaN where undefined.

    Two-pass mean and sample s.d. (ddof = 1), the same code path for the real Book and every Chance
    Book, so a Chance Book differs from the real one only by its shifted returns.
    """
    m = R.shape[0]
    n = masks.sum(axis=1).astype(np.int64)
    mean = np.full((m, N_CELLS), np.nan)
    sd = np.full((m, N_CELLS), np.nan)
    for c in range(N_CELLS):
        if n[c] == 0:
            continue
        x = R[:, masks[c]]
        if n[c] >= SILENT_MIN_DAYS and (x == x[:, :1]).all(axis=1).any():
            # Equal values: the float s.d. need not be exactly 0, so test the values (as report.sharpe).
            raise ValueError(f"cell {CELLS[c]} has n = {int(n[c])} >= {SILENT_MIN_DAYS} equal returns: zero s.d.")
        mu = x.mean(axis=1)
        mean[:, c] = mu
        if n[c] >= 2:
            sd[:, c] = np.sqrt(((x - mu[:, None]) ** 2).sum(axis=1) / (n[c] - 1))
    with np.errstate(divide="ignore", invalid="ignore"):
        t = mean / (sd / np.sqrt(n.astype(np.float64)))
    t = np.where(np.isfinite(t), t, np.nan)
    return n, mean, sd, t


def _labels(n: np.ndarray, mean: np.ndarray, sd: np.ndarray, t: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Vote (+1 benefic, -1 malefic, 0 silent) and strong flag per cell, rows of (m, 92)."""
    loud = (n >= SILENT_MIN_DAYS)[None, :]
    bad = loud & ((~np.isfinite(sd)) | (sd == 0.0))
    if bad.any():
        c = int(np.flatnonzero(bad.any(axis=0))[0])
        raise ValueError(f"cell {CELLS[c]} has n = {int(n[c])} >= {SILENT_MIN_DAYS} returns but a zero s.d.")
    vote = np.where(loud & (mean > 0), 1, np.where(loud & (mean < 0), -1, 0)).astype(np.int8)
    strong = (vote != 0) & (np.abs(np.nan_to_num(t)) >= STRONG_ABS_T)
    return vote, strong


def _split(cell: str) -> tuple[str, str]:
    a, b = cell.split(":")
    return ("moon", b) if a == "moon_phase" else (a, b)


def _book(asset: str, kind: str, window: tuple[pd.Timestamp, pd.Timestamp], offset: int | None, n_ret: int,
          n: np.ndarray, mean: np.ndarray, sd: np.ndarray, t: np.ndarray, vote: np.ndarray,
          strong: np.ndarray) -> Book:
    out = []
    for c, cell in enumerate(CELLS):
        body, place = _split(cell)
        lab = {1: "benefic", -1: "malefic", 0: "silent"}[int(vote[c])]
        out.append(CellStat(cell, body, place, int(n[c]), _f(mean[c]), _f(sd[c]), _f(t[c]), lab, bool(strong[c])))
    return Book(asset, kind, window, offset, int(n_ret), tuple(out))


@dataclass(frozen=True, eq=False)
class _Window:
    """The known returns of one learning window and the cells of their Days."""

    asset: str
    window: tuple[pd.Timestamp, pd.Timestamp]
    r: np.ndarray  # (K,) known r_t, in Day order
    masks: np.ndarray  # (92, K)


def _window(cells: pd.DataFrame, opens: pd.Series, start: Any, end: Any, asset: str) -> _Window:
    _check_asset(asset)
    _check_cells(cells)
    s, e = _day(start, "start"), _day(end, "end")
    if e - s < 2 * _DAY:
        raise ValueError(f"window {s.date()}..{e.date()} holds no known return")
    if not isinstance(opens, pd.Series):
        raise ValueError("opens must be a pandas Series")
    _check_days(opens.index, "opens")
    o = opens.loc[s:e]  # only the opens of [start, end] are ever read
    c = cells.loc[s:e]
    n_days = (e - s) // _DAY + 1
    if len(o) != n_days or o.index[0] != s:
        raise ValueError(f"opens must cover every Day of {s.date()}..{e.date()}")
    if not c.index.equals(o.index):
        raise ValueError(f"cells must cover every Day of {s.date()}..{e.date()}")
    r = decision_returns(o).to_numpy()
    K = n_days - 2  # r_t is known for t + 2 <= end
    return _Window(asset, (s, e), r[:K].copy(), cell_masks(c)[:, :K].copy())


def book_from_returns(cells: pd.DataFrame, r: Any, *, asset: str, kind: str = "real",
                      offset: int | None = None) -> Book:
    """The Book of a given return series r_t on the Days of ``cells`` (NaN = not known, ignored)."""
    _check_cells(cells)
    rv = np.asarray(r, dtype=np.float64)
    if rv.shape != (len(cells),):
        raise ValueError(f"r must have one value per Day of cells ({len(cells)}), got shape {rv.shape}")
    known = ~np.isnan(rv)
    if not np.isfinite(rv[known]).all():
        raise ValueError("r holds an infinite value")
    masks = cell_masks(cells)[:, known]
    n, mean, sd, t = _stats(rv[known][None, :], masks)
    vote, strong = _labels(n, mean, sd, t)
    win = (cells.index[0], cells.index[-1])
    return _book(_check_asset(asset), kind, win, offset, int(known.sum()), n, mean[0], sd[0], t[0], vote[0],
                 strong[0])


def _window_book(w: _Window, kind: str, offset: int | None = None) -> Book:
    r = w.r if offset is None else np.roll(w.r, offset)
    n, mean, sd, t = _stats(r[None, :], w.masks)
    vote, strong = _labels(n, mean, sd, t)
    return _book(w.asset, kind, w.window, offset, w.r.size, n, mean[0], sd[0], t[0], vote[0], strong[0])


def learn_book(cells: pd.DataFrame, opens: pd.Series, *, asset: str, start: Any = BOOK_START, end: Any = BOOK_END,
               kind: str = "real") -> Book:
    """The Book learned on the Days t with start <= t and t + 2 <= end (B1-B4); reads only opens of [start, end]."""
    return _window_book(_window(cells, opens, start, end, asset), kind)


# ---------------------------------------------------------------------------- Chance Books (B6, B7)


def shift_offsets(n_returns: int, key: str, n: int) -> np.ndarray:
    """Offsets drawn as the report's circular-shift null, without the correlation cap (B6, B7).

    Admissible: ``MIN_SHIFT_DAYS <= k <= n_returns - MIN_SHIFT_DAYS``; one ``rng.choice`` without
    replacement from ``report.test_seed_sequence(key)``; every admissible offset, ascending, if
    there are fewer than ``n``.
    """
    if isinstance(n, bool) or not isinstance(n, (int, np.integer)) or n < 1:
        raise ValueError(f"n {n!r} must be an int >= 1")
    adm = np.arange(MIN_SHIFT_DAYS, int(n_returns) - MIN_SHIFT_DAYS + 1, dtype=np.int64)
    if adm.size == 0:
        raise ValueError(f"{key}: no admissible offset for {n_returns} returns")
    rng = np.random.default_rng(report.test_seed_sequence(key))
    if adm.size >= n:
        return rng.choice(adm, size=int(n), replace=False).astype(np.int64)
    return adm.copy()


def real_slot(asset: str) -> int:
    """Position (0, 1 or 2) of the real Book among the three displayed Books (B6), from its seed."""
    rng = np.random.default_rng(report.test_seed_sequence(order_key(asset)))
    return int(rng.choice(N_CHANCE_BOOKS + 1))


@dataclass(frozen=True)
class BookTrio:
    """The real Book and the two Chance Books in their fixed display order, with the reveal (B6)."""

    asset: str
    books: tuple[Book, Book, Book]  # display order
    real_slot: int

    def to_dict(self) -> dict:
        return {
            "asset": self.asset, "label": DESCRIPTIVE_LABEL,
            "books": [{"slot": i, "cells": b.to_dict()["cells"], "n_strong": b.n_strong,
                       "sentences": list(doctrine_sentences(b))} for i, b in enumerate(self.books)],
            "reveal": {"real_slot": self.real_slot, "seed_key": order_key(self.asset),
                       "chance_offsets": [b.offset for b in self.books if b.kind == "chance"],
                       "chance_seed_key": chance_key(self.asset)},
        }


def book_trio(cells: pd.DataFrame, opens: pd.Series, *, asset: str) -> BookTrio:
    """The real development Book and two Chance Books on circularly shifted returns (B6)."""
    w = _window(cells, opens, BOOK_START, BOOK_END, asset)
    real = _window_book(w, "real")
    offs = shift_offsets(w.r.size, chance_key(asset), N_CHANCE_BOOKS)
    chance = [_window_book(w, "chance", int(k)) for k in offs.tolist()]
    slot = real_slot(asset)
    books = list(chance)
    books.insert(slot, real)
    return BookTrio(asset, tuple(books), slot)  # type: ignore[arg-type]


@dataclass(frozen=True)
class StrongComparison:
    asset: str
    real_count: int
    chance_counts: np.ndarray  # drawn order
    offsets: np.ndarray
    k: int  # Chance Books with at least as many strong cells
    share: Fraction  # (k + 1) / (N + 1)

    @property
    def median(self) -> float:
        return float(np.median(self.chance_counts))

    def to_dict(self) -> dict:
        return {
            "asset": self.asset, "label": "descriptive, no verdict", "seed_key": strong_key(self.asset),
            "real_count": int(self.real_count), "n_chance": int(self.chance_counts.size),
            "chance_median": self.median, "k": int(self.k),
            "share": f"{self.share.numerator}/{self.share.denominator}", "share_float": float(self.share),
            "chance_counts": [int(x) for x in self.chance_counts.tolist()],
            "offsets": [int(x) for x in self.offsets.tolist()],
        }


def strong_cell_comparison(cells: pd.DataFrame, opens: pd.Series, *, asset: str,
                           n: int = N_STRONG_NULL) -> StrongComparison:
    """Strong cells of the real Book against ``n`` Chance Books on shifted returns (B7). Descriptive."""
    w = _window(cells, opens, BOOK_START, BOOK_END, asset)
    real = _window_book(w, "real")
    offs = shift_offsets(w.r.size, strong_key(asset), n)
    K = w.r.size
    idx = (np.arange(K, dtype=np.int64)[None, :] - offs[:, None]) % K  # np.roll per row
    R = w.r[idx]
    nn, mean, sd, t = _stats(R, w.masks)
    _, strong = _labels(nn, mean, sd, t)
    counts = strong.sum(axis=1).astype(np.int64)
    k = int(np.count_nonzero(counts >= real.n_strong))
    return StrongComparison(asset, real.n_strong, counts, offs, k, Fraction(k + 1, counts.size + 1))


# ---------------------------------------------------------------------------- doctrine text (B5)


def _pct(x: float) -> str:
    s = f"{abs(x) * 100:.2f}%"
    return (_MINUS if x < 0 else "+") + s


def _num(x: float) -> str:
    s = f"{abs(x):.2f}"
    return (_MINUS + s) if x < 0 and s != "0.00" else s


def _share_pct(x: float) -> str:
    s = f"{abs(x) * 100:.1f}%"
    return (_MINUS + s) if x < 0 and s != "0.0%" else s


def cell_sentence(c: CellStat, asset: str) -> str:
    """One astrological sentence for a non-silent cell, with its numbers."""
    if c.label == "silent" or c.mean is None or c.t_stat is None:
        raise ValueError(f"cell {c.cell} is silent; the doctrine speaks only of strong cells")
    who = ASSET_NAMES.get(asset, asset)
    verb = "rises" if c.label == "benefic" else "bleeds"
    nums = f"(mean {_pct(c.mean)} a day over {c.n} days, t = {_num(c.t_stat)})"
    if c.cell.startswith("moon_phase:"):
        return f"Under {_PHASE_WORDS[c.place]}, {who} {verb} {nums}."
    s = sky.SIGNS.index(c.place)
    text = f"When {_TITLE[c.body]} walks through {_SIGN_TITLE[s]}, {who} {verb} {nums}"
    if c.body == "sun":
        text += f"; the Sun's sign is the calendar, so this is the season from {machine.SUN_SIGN_SEASONS[s]}"
    return text + "."


def doctrine_sentences(book: Book) -> tuple[str, ...]:
    """At most 7 sentences from the strong cells, ordered by |t| (B5)."""
    strong = book.strong_cells()[:MAX_DOCTRINE_SENTENCES]
    if not strong:
        who = ASSET_NAMES.get(book.asset, book.asset)
        return (f"No cell of the sky reaches |t| \u2265 2 for {who}: this Book declares no doctrine.",)
    return tuple(cell_sentence(c, book.asset) for c in strong)


def doctrine(book: Book, tree_rules: Sequence[str]) -> dict:
    """The doctrine of a Book: its strong-cell sentences, then the depth-3 tree's rules, labelled (B5)."""
    if isinstance(tree_rules, str) or not all(isinstance(x, str) for x in tree_rules):
        raise ValueError("tree_rules must be a sequence of rule texts")
    return {"asset": book.asset, "label": DESCRIPTIVE_LABEL, "sentences": list(doctrine_sentences(book)),
            "tree_rules": list(tree_rules)}


# ---------------------------------------------------------------------------- doctrine over time (B8)


def body_direction(tree: machine.FittedTree, body: str) -> str:
    """'benefic', 'malefic', 'neutral' or 'absent': the sign of the training-day-weighted positions of
    the tree's rules whose conditions name ``body`` (interpretation 4)."""
    total, seen = 0, False
    for r in tree.rules:
        if any(body in FEATURE_BODIES[c.feature] for c in r.conditions):
            seen = True
            total += {"LONG": 1, "SHORT": -1, "FLAT": 0}[r.position] * (r.n1 + r.n0)
    if not seen:
        return "absent"
    return "benefic" if total > 0 else ("malefic" if total < 0 else "neutral")


def doctrine_timeline(trees: Sequence[machine.FittedTree]) -> dict:
    """For each body that appears in a rule of the monthly trees, its state per month and the changes (B8)."""
    trees = tuple(trees)
    if not all(isinstance(t, machine.FittedTree) for t in trees):
        raise ValueError("trees must be FittedTree values")
    months = [t.model_id.removeprefix("wf-") for t in trees]
    states = {b: [body_direction(t, b) for t in trees] for b in BOOK_BODIES}
    bodies = [b for b in BOOK_BODIES if any(s != "absent" for s in states[b])]
    events = []
    for b in bodies:
        s = states[b]
        for i in range(1, len(s)):
            if s[i] == s[i - 1]:
                continue
            name = _TITLE[b][0].upper() + _TITLE[b][1:]
            if s[i - 1] == "absent":
                kind, text = "appears", f"{name} entered the Machine's rules in {months[i]}, as {s[i]}."
            elif s[i] == "absent":
                kind, text = "disappears", f"{name} left the Machine's rules in {months[i]}."
            else:
                kind, text = "direction_change", f"{name} went from {s[i - 1]} to {s[i]} in {months[i]}."
            events.append({"month": months[i], "body": b, "from": s[i - 1], "to": s[i], "kind": kind, "text": text})
    events.sort(key=lambda e: (e["month"], BOOK_BODIES.index(e["body"])))
    return {"label": "descriptive", "months": months, "bodies": bodies,
            "states": {b: states[b] for b in bodies}, "events": events}


# ---------------------------------------------------------------------------- the prophecy (C1-C5)


def vote_matrix(book: Book, cells: pd.DataFrame) -> np.ndarray:
    """Votes (92, T) int8: the vote of each cell on each Day it holds (C1)."""
    return (cell_masks(cells) * book.votes()[:, None]).astype(np.int8)


def prophecy_codes(book: Book, cells: pd.DataFrame) -> np.ndarray:
    """LONG (+1) if the vote sum is positive, SHORT (-1) if negative, FLAT (0) at zero (C1)."""
    return np.sign(vote_matrix(book, cells).sum(axis=0, dtype=np.int64)).astype(np.int8)


def sign_keep(early: Book, late: Book) -> dict:
    """How many benefic/malefic labels of ``early`` keep their sign in ``late`` (C5)."""
    if len(early.cells) != len(late.cells):
        raise ValueError("books must have the same cells")
    keep = flip = silenced = 0
    for a, b in zip(early.cells, late.cells):
        if a.label == "silent":
            continue
        if b.label == a.label:
            keep += 1
        elif b.label == "silent":
            silenced += 1
        else:
            flip += 1
    return {"n_labelled": keep + flip + silenced, "n_kept": keep, "n_flipped": flip, "n_silent_late": silenced}


def _group_of(cell: str) -> str:
    body, _ = _split(cell)
    return next(g for g, bs in DRIVER_GROUPS.items() if body in bs)


def driver_breakdown(book: Book, cells: pd.DataFrame) -> dict:
    """Share of the vote sum contributed by each body-speed group's cells (C5, defined before any number)."""
    V = vote_matrix(book, cells).astype(np.int64)
    per_cell = V.sum(axis=1)
    cast = np.abs(V).sum(axis=1)
    groups = {g: {"vote_sum": 0, "n_votes": 0} for g in DRIVER_GROUPS}
    for c, cell in enumerate(CELLS):
        g = _group_of(cell)
        groups[g]["vote_sum"] += int(per_cell[c])
        groups[g]["n_votes"] += int(cast[c])
    total = sum(v["vote_sum"] for v in groups.values())
    for v in groups.values():
        v["share"] = None if total == 0 else float(Fraction(v["vote_sum"], total))
    top = None
    if total != 0:
        best = max(abs(v["vote_sum"]) for v in groups.values())
        tops = [g for g, v in groups.items() if abs(v["vote_sum"]) == best]
        top = tops[0] if len(tops) == 1 else None
    if total == 0:
        text = "The votes of 2022\u20132023 cancel out: no group of cells drives the result."
    else:
        parts = ", ".join(f"{DRIVER_GROUP_NAMES[g]} {_share_pct(v['share'])}" for g, v in groups.items())
        text = f"Share of the 2022\u20132023 vote sum: {parts}."
        if top == "slow":
            text += (" The result is driven mostly by the slow planets: Jupiter and Saturn stay in one sign for "
                     "about one and two and a half years, so their cells are date or regime labels.")
        elif top == "sun":
            text += " The result is driven mostly by the Sun's sign, which is the season (the calendar month)."
        elif top == "moon":
            text += " The result is driven mostly by the Moon's cells, the fastest in the sky."
        elif top == "fast":
            text += " The result is driven mostly by the fast inner planets."
    return {"total_vote_sum": int(total), "groups": groups, "largest_group": top, "text": text}


@dataclass(frozen=True)
class ProphecyResult:
    asset: str
    key: str
    learn_book: Book
    late_book: Book
    days: pd.DatetimeIndex
    codes: np.ndarray
    metrics: Mapping[str, Any]
    sharpe: float
    null: report.NullResult
    p: float
    k: int
    n_null: int
    held: bool
    untestable: bool
    sign_keep: Mapping[str, int]
    drivers: Mapping[str, Any]

    def to_dict(self) -> dict:
        return {
            "asset": self.asset, "key": self.key,
            "family": "prophecy (separate pre-registered test; never in the m = 12 Holm family)",
            "learn_window_utc": [_iso(PROPHECY_LEARN_START), _iso(PROPHECY_LEARN_END)],
            "apply_window_utc": [_iso(PROPHECY_APPLY_START), _iso(PROPHECY_APPLY_END)],
            "mode": "futures", "leverage": 1,
            "learn_book": self.learn_book.to_dict(),
            "codes": [int(x) for x in self.codes.tolist()],
            "n_long_days": int(np.count_nonzero(self.codes > 0)),
            "n_short_days": int(np.count_nonzero(self.codes < 0)),
            "n_flat_days": int(np.count_nonzero(self.codes == 0)),
            "metrics": dict(self.metrics),
            "sharpe": self.sharpe, "null": self.null.to_dict(),
            "p": self.p, "k": int(self.k), "n_null": int(self.n_null), "alpha": "1/20",
            "held": bool(self.held), "untestable": bool(self.untestable),
            "next_step": _next_step(self.asset, self.held),
            "sign_keep": dict(self.sign_keep), "late_book": self.late_book.to_dict(),
            "drivers": dict(self.drivers),
        }


def _next_step(asset: str, held: bool) -> str:
    if held:
        return (f"C3: the Book held for {asset}. Freeze the Book learned on the whole development period and "
                "commit it before the seal is lifted; one exploratory test-period prophecy test follows at the "
                "final evaluation, reported apart from the m = 12 family.")
    return (f"C4: the Book did not hold for {asset}. No test-period prophecy test is added; its 2022\u20132023 "
            "result is what Chance also produces.")


def prophecy_test(cells: pd.DataFrame, ohlcv: pd.DataFrame, funding: pd.DataFrame, *, asset: str,
                  n_null: int = report.N_NULL, cfg: EngineConfig | None = None) -> ProphecyResult:
    """C1-C2 and C5 for one asset. Learns on t + 2 <= 2021-12-31, applies to 2022-01-01..2023-12-31.

    ``cfg`` defaults to futures, 1x and the engine's default costs (the same as every other Test).
    """
    _check_asset(asset)
    _check_cells(cells)
    if not isinstance(ohlcv, pd.DataFrame) or not isinstance(funding, pd.DataFrame):
        raise ValueError("ohlcv and funding must be DataFrames")
    _check_days(ohlcv.index, "ohlcv")
    _check_days(funding.index, "funding")
    cfg = EngineConfig(mode="futures", leverage=1) if cfg is None else cfg
    if cfg.mode != "futures" or cfg.leverage != 1:
        raise ValueError("the prophecy test is pre-registered at futures, 1x")
    opens = ohlcv["open"]
    learn = learn_book(cells, opens, asset=asset, start=PROPHECY_LEARN_START, end=PROPHECY_LEARN_END,
                       kind="prophecy_learn")
    a0, a1 = PROPHECY_APPLY_START, PROPHECY_APPLY_END
    apply_cells = cells.loc[a0:a1]
    o = ohlcv.loc[a0:a1]
    f = funding.loc[a0:a1]
    n_days = (a1 - a0) // _DAY + 1
    if len(apply_cells) != n_days or len(o) != n_days or not o.index.equals(apply_cells.index):
        raise ValueError(f"cells and ohlcv must cover every Day of {a0.date()}..{a1.date()}")
    codes = prophecy_codes(learn, apply_cells)
    pos = {1: "LONG", 0: "FLAT", -1: "SHORT"}
    frame = pd.DataFrame(
        {"position": [pos[int(c)] for c in codes.tolist()], "rule_id": [PROPHECY_RULE_ID] * n_days,
         "reason_event_id": [None] * n_days},
        index=o.index.copy(),
    )
    res = engine.run(o, frame, f, cfg)
    metrics = report.run_metrics(res, codes)
    key = prophecy_key(asset)
    mkt = engine.prepare_market(o, f, cfg)
    null = report.circular_shift_null(codes, mkt, cfg, key, n_null=n_null)
    p, k, n = report.p_value(metrics["sharpe"], null.sharpes)
    untestable = null.method == "degenerate_constant"
    held = (not untestable) and Fraction(k + 1, n + 1) < PROPHECY_ALPHA
    late = learn_book(cells, opens, asset=asset, start=PROPHECY_APPLY_START, end=PROPHECY_APPLY_END, kind="late")
    return ProphecyResult(
        asset=asset, key=key, learn_book=learn, late_book=late, days=o.index.copy(), codes=codes,
        metrics=MappingProxyType(metrics), sharpe=float(metrics["sharpe"]), null=null, p=p, k=k, n_null=n,
        held=bool(held), untestable=untestable, sign_keep=MappingProxyType(sign_keep(learn, late)),
        drivers=MappingProxyType(driver_breakdown(learn, apply_cells)),
    )
