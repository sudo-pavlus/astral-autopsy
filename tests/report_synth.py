"""Synthetic builders for the report tests: code series from runs, candles, funding, markets.

No market files, no ephemeris. Every random draw uses a seeded numpy Generator.
"""

from __future__ import annotations

from typing import Sequence

import numpy as np
import pandas as pd
from hypothesis import strategies as st

from engine_synth import CODE_TO_POS, day_index, make_funding, make_ohlcv, make_positions

DEV_START = "2020-01-01"
DEV_DAYS = 1461

__all__ = [
    "CODE_TO_POS", "day_index", "make_funding", "make_ohlcv", "make_positions",
    "codes_from_runs", "random_run_codes", "random_walk_ohlcv", "dev_ohlcv", "dev_funding", "positions_from_codes",
    "code_series",
]


def codes_from_runs(runs: Sequence[tuple[int, int]]) -> np.ndarray:
    """[(code, length), ...] -> int8 code series."""
    return np.concatenate([np.full(n, c, dtype=np.int8) for c, n in runs]) if runs else np.zeros(0, np.int8)


def random_run_codes(rng: np.random.Generator, T: int, lo: int, hi: int, states: Sequence[int] = (-1, 0, 1)) -> np.ndarray:
    """State-window codes: run lengths uniform in [lo, hi], each run's state differs from the previous."""
    out: list[int] = []
    prev = None
    while len(out) < T:
        choices = [s for s in states if s != prev]
        s = int(choices[rng.integers(len(choices))])
        out.extend([s] * int(rng.integers(lo, hi + 1)))
        prev = s
    return np.asarray(out[:T], dtype=np.int8)


def random_walk_ohlcv(rng: np.random.Generator, T: int, start: str = DEV_START, sigma: float = 0.03,
                      drift: float = 0.0) -> pd.DataFrame:
    """Valid candles: lognormal closes, opens near the previous close, wicks outside [min, max]."""
    r = rng.normal(drift, sigma, T)
    c = 100.0 * np.exp(np.cumsum(r))
    prev = np.concatenate(([100.0], c[:-1]))
    o = prev * np.exp(rng.normal(0.0, sigma / 10, T))
    hi = np.maximum(o, c) * (1.0 + np.abs(rng.normal(0.0, sigma / 2, T)))
    lo = np.minimum(o, c) * (1.0 - np.minimum(np.abs(rng.normal(0.0, sigma / 2, T)), 0.5))
    return make_ohlcv(np.column_stack([o, hi, lo, c]), start=start)


def dev_ohlcv(seed: int, sigma: float = 0.03) -> pd.DataFrame:
    return random_walk_ohlcv(np.random.default_rng(seed), DEV_DAYS, sigma=sigma)


def dev_funding(seed: int, index: pd.DatetimeIndex | None = None) -> pd.DataFrame:
    idx = day_index(DEV_DAYS) if index is None else index
    rng = np.random.default_rng(seed)
    return make_funding(idx, rng.normal(0.0003, 0.0002, len(idx)))


def positions_from_codes(index: pd.DatetimeIndex, codes: np.ndarray, rule_id: str = "test-rule") -> pd.DataFrame:
    return make_positions(index, [int(c) for c in codes], rule_id=rule_id)


@st.composite
def code_series(draw, min_t: int = 61, max_t: int = 400, max_run: int = 40):
    """Code series of length min_t..max_t over {-1, 0, 1}, built from runs (Req 17 domain)."""
    t = draw(st.integers(min_t, max_t))
    out: list[int] = []
    while len(out) < t:
        out.extend([draw(st.sampled_from([-1, 0, 1]))] * draw(st.integers(1, max_run)))
    return np.asarray(out[:t], dtype=np.int8)
