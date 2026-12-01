"""Synthetic candles, positions and funding for the paper-engine tests (no market files)."""

from __future__ import annotations

from typing import Sequence

import numpy as np
import pandas as pd
from hypothesis import strategies as st

START = "2020-01-01"
CODE_TO_POS = {1: "LONG", 0: "FLAT", -1: "SHORT"}


def day_index(n: int, start: str = START) -> pd.DatetimeIndex:
    return pd.date_range(start, periods=n, freq="D", tz="UTC", name="ts_utc").as_unit("ns")


def make_ohlcv(rows: Sequence[Sequence[float]], start: str = START) -> pd.DataFrame:
    arr = np.asarray(rows, dtype=np.float64).reshape(-1, 4)
    df = pd.DataFrame(arr, columns=["open", "high", "low", "close"], index=day_index(len(arr), start))
    df["volume"] = 1.0
    return df


def make_positions(
    index: pd.DatetimeIndex,
    decisions: Sequence,
    rule_id: str = "test-rule",
    reasons: Sequence | None = None,
) -> pd.DataFrame:
    pos = [CODE_TO_POS[d] if not isinstance(d, str) else d for d in decisions]
    if reasons is None:
        reasons = [None] * len(pos)
    return pd.DataFrame(
        {"position": pos, "rule_id": [rule_id] * len(pos), "reason_event_id": list(reasons)},
        index=index,
    )


def make_funding(index: pd.DatetimeIndex, rates: Sequence[float]) -> pd.DataFrame:
    return pd.DataFrame(
        {"funding_rate_sum": np.asarray(rates, dtype=np.float64), "n_events": 3}, index=index
    )


# ---------------------------------------------------------------- Hypothesis strategies

_unit = st.floats(0.0, 1.0, allow_nan=False)


@st.composite
def ohlc_paths(draw, min_t: int = 2, max_t: int = 60):
    """Price path: C_i = C_{i-1} m_i, O_i = C_{i-1} g_i, H and Lo outside [min(O,C), max(O,C)].

    Gap factors are mostly 1 or within 10%, with an occasional large gap (0.3x to 2.5x) and
    wickless days, so that gapped liquidations (the open jumps past the liquidation price) appear
    in a useful share of examples and not only intraday ones.
    """
    t = draw(st.integers(min_t, max_t))
    c_prev = draw(st.floats(1.0, 1000.0))
    rows = []
    for _ in range(t):
        kind = draw(st.integers(0, 9))
        if kind <= 3:
            g = 1.0
        elif kind <= 8:
            g = draw(st.floats(0.9, 1.1))
        else:
            g = draw(st.floats(0.3, 2.5))
        o = c_prev * g
        c = c_prev * draw(st.floats(0.5, 1.6))
        if draw(st.booleans()):
            hi, lo = max(o, c), min(o, c)
        else:
            hi = max(o, c) * draw(st.floats(1.0, 1.5))
            lo = min(o, c) * draw(st.floats(0.5, 1.0))
        rows.append((o, hi, lo, c))
        c_prev = c
    return rows


@st.composite
def decision_runs(draw, t: int):
    out: list[int] = []
    while len(out) < t:
        choices = [c for c in (1, 0, -1) if not out or c != out[-1]]
        code = draw(st.sampled_from(choices))
        out.extend([code] * draw(st.integers(1, 8)))
    return out[:t]


@st.composite
def funding_rates(draw, t: int):
    return [
        draw(st.one_of(st.just(0.0), st.floats(-0.0029, 0.0029, allow_nan=False))) for _ in range(t)
    ]


@st.composite
def configs(draw, mode: str | None = None):
    from astral_autopsy.engine import EngineConfig

    mode = mode or draw(st.sampled_from(["spot", "futures"]))
    lev = 1 if mode == "spot" else draw(st.sampled_from([1, 2, 3]))
    costs = st.one_of(st.just(0.0), st.floats(0.0, 0.01))
    return EngineConfig(
        mode=mode,
        leverage=lev,
        commission=draw(costs),
        slippage=draw(costs),
        initial_equity=draw(st.floats(1.0, 1e7)),
    )


@st.composite
def scenarios(draw, mode: str | None = None, max_t: int = 60):
    """Full engine input: (ohlcv, positions, funding, cfg, decisions, rates)."""
    rows = draw(ohlc_paths(max_t=max_t))
    t = len(rows)
    decisions = draw(decision_runs(t))
    rates = draw(funding_rates(t))
    cfg = draw(configs(mode))
    ohlcv = make_ohlcv(rows)
    reasons = [None if d == 0 else f"ev-{i}" for i, d in enumerate(decisions)]
    positions = make_positions(ohlcv.index, decisions, reasons=reasons)
    funding = make_funding(ohlcv.index, rates)
    return ohlcv, positions, funding, cfg, decisions, rates
