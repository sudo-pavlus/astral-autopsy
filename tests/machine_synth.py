"""Synthetic builders for the Machine tests: feature matrices with real domains, labels, candles.

No market files, no ephemeris. Every random draw uses a seeded numpy Generator. Slow features are
built as multi-week runs, as in the real sky (retrogrades, aspects, the Sun's sign).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from astral_autopsy import machine as M
from report_synth import random_walk_ohlcv

__all__ = ["day_index", "runs", "synthetic_features", "synthetic_ohlcv", "synthetic_labels", "random_walk_ohlcv"]


def day_index(T: int, start: str = "2020-01-01") -> pd.DatetimeIndex:
    return pd.date_range(start, periods=T, freq="D", tz="UTC", name="ts_utc").as_unit("ns")


def runs(rng: np.random.Generator, T: int, on: tuple[int, int], off: tuple[int, int]) -> np.ndarray:
    """0/1 series of alternating runs: 1-runs of length in ``on``, 0-runs in ``off`` (inclusive)."""
    out: list[int] = []
    state = int(rng.integers(2))
    while len(out) < T:
        lo, hi = on if state else off
        out.extend([state] * int(rng.integers(lo, hi + 1)))
        state = 1 - state
    return np.asarray(out[:T], dtype=np.float64)


def synthetic_features(rng: np.random.Generator, T: int, start: str = "2020-01-01") -> pd.DataFrame:
    """A float32 Feature matrix with FEATURE_NAMES columns and the real feature domains."""
    t = np.arange(T, dtype=np.float64)
    cols: dict[str, np.ndarray] = {}
    e = (rng.uniform(0, 360) + 12.19 * t) % 360.0
    cols["moon_elong_sin"] = np.sin(np.radians(e))
    cols["moon_elong_cos"] = np.cos(np.radians(e))
    cols["moon_sign"] = np.minimum(np.floor(((rng.uniform(0, 360) + 13.18 * t) % 360.0) / 30.0), 11)
    cols["sun_sign"] = np.minimum(np.floor(((rng.uniform(0, 360) + 0.9856 * t) % 360.0) / 30.0), 11)
    retro = {"mercury": ((19, 24), (80, 110)), "venus": ((40, 44), (500, 560)), "mars": ((60, 80), (600, 700)),
             "jupiter": ((115, 125), (240, 280)), "saturn": ((135, 145), (220, 240))}
    for b, (on, off) in retro.items():
        cols[f"retro_{b}"] = runs(rng, T, on, off)
    for pair in ("jupiter_venus", "mars_saturn", "jupiter_saturn"):
        for g in ("conj", "soft", "hard"):
            cols[f"asp_{pair}_{g}"] = runs(rng, T, (5, 40), (60, 300))
    # lunar eclipses about every 173 days (with jitter); one before Day 0 and one after the last Day
    ecl = [-float(rng.uniform(1, 170))]
    while ecl[-1] <= T:
        ecl.append(ecl[-1] + float(rng.uniform(150, 190)))
    ecl_a = np.asarray(ecl)
    tau = t + 1.0
    j = np.searchsorted(ecl_a, tau, side="right")
    cols["days_since_lunar_eclipse"] = tau - ecl_a[j - 1]
    cols["days_to_lunar_eclipse"] = ecl_a[j] - tau
    data = np.column_stack([cols[f] for f in M.FEATURE_NAMES]).astype(np.float32)
    return pd.DataFrame(data, index=day_index(T, start), columns=list(M.FEATURE_NAMES))


def synthetic_ohlcv(rng: np.random.Generator, T: int, start: str = "2020-01-01", sigma: float = 0.03) -> pd.DataFrame:
    return random_walk_ohlcv(rng, T, start=start, sigma=sigma)


def synthetic_labels(rng: np.random.Generator, T: int, start: str = "2020-01-01") -> pd.Series:
    """Labels of a synthetic random-walk candle series (two missing at the end)."""
    return M.labels(synthetic_ohlcv(rng, T, start))
