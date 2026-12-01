"""Tests for astral_autopsy.engine (paper-engine spec). Synthetic data only; no market files.

Entertainment and educational project. Not financial advice. Paper trading only.
"""

from __future__ import annotations

import ast
import dataclasses
import inspect
import math
import time
import warnings
from fractions import Fraction as Fr

import numpy as np
import pandas as pd
import pytest
from hypothesis import assume, event, given, settings
from hypothesis import strategies as st

from astral_autopsy import engine
from astral_autopsy.engine import EngineConfig
from engine_reference import reference_run
from engine_synth import (
    decision_runs,
    make_funding,
    make_ohlcv,
    make_positions,
    ohlc_paths,
    scenarios,
)

PROP = settings(max_examples=100, deadline=None)

# ------------------------------------------------------------------ exact worked examples

C_ = Fr("0.001")
S_ = Fr("0.0005")
KB = S_ + C_ * (1 + S_)
KS = S_ + C_ * (1 - S_)
E0 = Fr(10_000)


def _ex_a():
    q = E0 / (1 + KB) / 100
    e3 = E0 * Fr(12, 10) * (1 - KS) / (1 + KB)
    return dict(
        rows=[(100, 101, 99, 100), (100, 112, 99, 110), (110, 121, 109, 120), (120, 121, 115, 118)],
        dec=[1, 1, 0, 0], mode="spot", L=1, c=C_, s=S_, f=None,
        equity=[E0, q * 110, q * 120, e3],
        fills=[(1, "buy", "open", q, 100 * (1 + S_), C_ * q * 100 * (1 + S_), q * 100 * S_, q * 100),
               (3, "sell", "close", q, 120 * (1 - S_), C_ * q * 120 * (1 - S_), q * 120 * S_, e3)],
        liq=None,
    )


def _ex_b():
    return dict(
        rows=[(100, 101, 99, 100), (100, 102, 95, 96), (97, 98, 94, 95), (95, 96, 94, 95)],
        dec=[-1, -1, 0, 0], mode="futures", L=1, c=Fr(0), s=Fr(0),
        f=[Fr("0.0001"), Fr("0.0003"), Fr("-0.0002"), Fr("0.0005")],
        equity=[E0, Fr(10403), Fr("10501.06"), Fr("10501.06")],
        fills=[(1, "sell", "open", Fr(100), Fr(100), Fr(0), Fr(0), E0),
               (3, "buy", "close", Fr(100), Fr(95), Fr(0), Fr(0), Fr("10501.06"))],
        liq=None,
        equity_open=[E0, Fr(10003), Fr("10301.06"), Fr("10501.06")],
        funding=[Fr(0), Fr(-3), Fr("1.94"), Fr(0)],
        liq_price=[None, Fr("200.03"), Fr("200.0106"), None],
    )


def _ex_c():
    q1 = E0 / (1 + KB) / 100
    e1 = q1 * 104
    after_close = e1 * (1 - KS)
    n2 = after_close / (1 + KS)
    q2 = n2 / 104
    e2 = E0 * Fr(104, 100) * (1 - KS) * (1 + Fr(2, 104)) / ((1 + KB) * (1 + KS))
    assert e2 == n2 + (-q2) * (102 - 104)
    p = 104 * (1 - S_)
    return dict(
        rows=[(100, 100, 100, 100), (100, 105, 99, 104), (104, 106, 100, 102)],
        dec=[1, -1, -1], mode="futures", L=1, c=C_, s=S_, f=None,
        equity=[E0, e1, e2],
        fills=[(1, "buy", "open", q1, 100 * (1 + S_), C_ * q1 * 100 * (1 + S_), q1 * 100 * S_, q1 * 100),
               (2, "sell", "close", q1, p, C_ * q1 * p, q1 * 104 * S_, after_close),
               (2, "sell", "open", q2, p, C_ * q2 * p, q2 * 104 * S_, n2)],
        liq=None, after_close=after_close,
    )


def _ex_d(lo2=66):
    n = 3 * E0 / (1 + 3 * KB)
    q = n / 100
    e1 = q * (95 - Fr(200, 3))
    d = dict(
        rows=[(100, 100, 100, 100), (100, 101, 90, 95), (95, 96, lo2, 94), (94, 95, 93, 95)],
        dec=[1, 1, 0, 0], mode="futures", L=3, c=C_, s=S_, f=None, q=q,
    )
    if lo2 == 66:
        d.update(equity=[E0, e1, Fr(0), Fr(0)],
                 fills=[(1, "buy", "open", q, 100 * (1 + S_), C_ * q * 100 * (1 + S_), q * 100 * S_, n / 3)],
                 liq=(2, Fr(200, 3), False, Fr(0), 1, q, e1))
    else:
        e2 = q * (94 - Fr(200, 3))
        e3 = e2 - q * 94 * KS
        d.update(equity=[E0, e1, e2, e3],
                 fills=[(1, "buy", "open", q, 100 * (1 + S_), C_ * q * 100 * (1 + S_), q * 100 * S_, n / 3),
                        (3, "sell", "close", q, 94 * (1 - S_), C_ * q * 94 * (1 - S_), q * 94 * S_, e3)],
                 liq=None)
    return d


def _ex_e(gapped=False):
    day2 = (210, 215, 205, 212) if gapped else (150, 205, 150, 180)
    return dict(
        rows=[(100, 100, 100, 100), (100, 150, 100, 150), day2, (180, 181, 170, 175)],
        dec=[-1, -1, -1, 0], mode="futures", L=1, c=Fr(0), s=Fr(0), f=None,
        equity=[E0, Fr(5000), Fr(0), Fr(0)],
        fills=[(1, "sell", "open", Fr(100), Fr(100), Fr(0), Fr(0), E0)],
        liq=(2, Fr(210) if gapped else Fr(200), gapped, Fr(1000) if gapped else Fr(0), -1, Fr(-100), Fr(5000)),
    )


EXAMPLES = {
    "A": _ex_a, "B": _ex_b, "C": _ex_c, "D": _ex_d, "D67": lambda: _ex_d(67),
    "E": _ex_e, "Egap": lambda: _ex_e(True),
}


def _exact_returns(equity):
    out = []
    for prev, cur in zip(equity[:-1], equity[1:]):
        out.append(cur / prev - 1 if prev > 0 else Fr(0))
    return out


def _close(x, exact, rel=1e-12):
    exact = Fr(exact)
    if exact == 0:
        return abs(Fr(float(x))) <= Fr(rel)
    return abs(Fr(float(x)) - exact) <= abs(exact) * Fr(rel)


def _ref_inputs(ex, exact=True):
    conv = Fr if exact else float
    cols = list(zip(*ex["rows"]))
    O, H, Lo, C = ([conv(v) for v in col] for col in cols)
    f = [conv(v) for v in ex["f"]] if ex["f"] else [conv(0)] * len(O)
    return O, H, Lo, C, f


def _ex_frames(ex):
    ohlcv = make_ohlcv(ex["rows"])
    positions = make_positions(ohlcv.index, ex["dec"], reasons=[f"ev-{i}" for i in range(len(ex["dec"]))])
    f = [float(v) for v in ex["f"]] if ex["f"] else [0.0] * len(ex["rows"])
    funding = make_funding(ohlcv.index, f) if ex["mode"] == "futures" else None
    cfg = EngineConfig(mode=ex["mode"], leverage=ex["L"], commission=float(ex["c"]), slippage=float(ex["s"]))
    return ohlcv, positions, funding, cfg


# ------------------------------------------------------------------ task 1: constants and config


def test_constants_exposed():
    assert engine.POSITIONS == ("LONG", "FLAT", "SHORT")
    assert dict(engine.POSITION_CODES) == {"LONG": 1, "FLAT": 0, "SHORT": -1}
    assert engine.MODES == ("spot", "futures")
    assert engine.LEVERAGES == (1, 2, 3)
    assert engine.DEFAULT_COMMISSION == 0.001
    assert engine.DEFAULT_SLIPPAGE == 0.0005
    assert engine.DEFAULT_INITIAL_EQUITY == 10_000.0
    with pytest.raises(TypeError):
        engine.POSITION_CODES["LONG"] = 2  # type: ignore[index]


def test_config_defaults():
    cfg = EngineConfig(mode="spot")
    assert (cfg.mode, cfg.leverage, cfg.commission, cfg.slippage, cfg.initial_equity) == (
        "spot", 1, 0.001, 0.0005, 10_000.0)


def test_config_is_frozen():
    cfg = EngineConfig(mode="futures", leverage=2)
    with pytest.raises(dataclasses.FrozenInstanceError):
        cfg.leverage = 3  # type: ignore[misc]


@pytest.mark.parametrize("mode", ["Spot", "margin", "", None, "futures "])
def test_config_rejects_bad_mode(mode):
    with pytest.raises(ValueError, match="mode"):
        EngineConfig(mode=mode)  # type: ignore[arg-type]


@pytest.mark.parametrize("lev", [0, 4, 2.0, True, "2", -1])
def test_config_rejects_bad_leverage(lev):
    with pytest.raises(ValueError, match="leverage"):
        EngineConfig(mode="futures", leverage=lev)  # type: ignore[arg-type]


@pytest.mark.parametrize("lev", [2, 3])
def test_config_rejects_spot_leverage(lev):
    with pytest.raises(ValueError, match="spot mode is 1x only"):
        EngineConfig(mode="spot", leverage=lev)


@pytest.mark.parametrize("field", ["commission", "slippage"])
@pytest.mark.parametrize("value", [-1e-9, 0.05, 0.1, math.nan, math.inf, True, "0.001", None])
def test_config_rejects_bad_costs(field, value):
    with pytest.raises(ValueError, match=field):
        EngineConfig(mode="futures", **{field: value})


@pytest.mark.parametrize("value", [0, 0.0, -1.0, math.nan, math.inf, True, "10000", None])
def test_config_rejects_bad_initial_equity(value):
    with pytest.raises(ValueError, match="initial_equity"):
        EngineConfig(mode="spot", initial_equity=value)


def test_config_accepts_zero_costs_and_int_equity():
    cfg = EngineConfig(mode="futures", leverage=3, commission=0, slippage=0, initial_equity=1)
    assert cfg.kb == 0.0 and cfg.ks == 0.0 and cfg.initial_equity == 1.0


def test_cost_factors():
    cfg = EngineConfig(mode="spot")
    c, s = Fr(cfg.commission), Fr(cfg.slippage)
    for got, exact in ((cfg.kb, s + c * (1 + s)), (cfg.ks, s + c * (1 - s))):
        assert abs(Fr(got) - exact) <= exact * Fr(1e-15)
    assert _close(cfg.kb, Fr("0.0015005")) and _close(cfg.ks, Fr("0.0014995"))


# ------------------------------------------------------------------ task 2: builders and the Reference loop


@pytest.mark.parametrize("name", list(EXAMPLES))
def test_reference_examples_a_to_e(name):
    ex = EXAMPLES[name]()
    O, H, Lo, C, f = _ref_inputs(ex, exact=True)
    r = reference_run(O, H, Lo, C, f, ex["dec"], ex["mode"], ex["L"], ex["c"], ex["s"], E0)
    assert r.equity == ex["equity"]
    got_fills = [(x.day, x.side, x.action, x.units, x.fill_price, x.commission, x.slippage, x.equity_after)
                 for x in r.fills]
    assert got_fills == ex["fills"]
    if ex["liq"] is None:
        assert r.liquidation is None
    else:
        lq = r.liquidation
        assert (lq.day, lq.price, lq.gapped, lq.shortfall, lq.position, lq.units, lq.equity_before) == ex["liq"]
    if "equity_open" in ex:
        assert r.equity_open == ex["equity_open"]
        assert r.funding == ex["funding"]
    # the same inputs as float64 give the same numbers to 1e-12
    rf = reference_run(*_ref_inputs(ex, exact=False), ex["dec"], ex["mode"], ex["L"],
                       float(ex["c"]), float(ex["s"]), 10_000.0)
    assert all(_close(a, b) for a, b in zip(rf.equity, ex["equity"]))


def test_reference_example_b_liq_prices():
    ex = _ex_b()
    O, H, Lo, C, f = _ref_inputs(ex)
    r = reference_run(O, H, Lo, C, f, ex["dec"], "futures", 1, Fr(0), Fr(0), E0)
    for i in (1, 2):
        assert O[i] - r.equity_open[i] / r.units[i] == ex["liq_price"][i]


@PROP
@given(ohlc_paths())
def test_prop_synth_ohlc_valid(rows):
    df = make_ohlcv(rows)
    o, h, lo, c = (df[k].to_numpy() for k in ("open", "high", "low", "close"))
    assert np.isfinite(df[["open", "high", "low", "close"]].to_numpy()).all()
    assert (df[["open", "high", "low", "close"]].to_numpy() > 0).all()
    assert (lo <= np.minimum(o, c)).all() and (h >= np.maximum(o, c)).all()
    assert str(df.index.tz) == "UTC" and df.index.is_unique and 2 <= len(df) <= 60


# ------------------------------------------------------------------ helpers for engine tests


def _basic(mode="futures", T=5):
    rows = [(100.0 + i, 102.0 + i, 98.0 + i, 101.0 + i) for i in range(T)]
    ohlcv = make_ohlcv(rows)
    positions = make_positions(ohlcv.index, [1, 1, -1, 0, 1][:T] + [0] * max(0, T - 5))
    funding = make_funding(ohlcv.index, [0.0001] * T)
    cfg = EngineConfig(mode=mode, leverage=1)
    return ohlcv, positions, funding, cfg


def _codes(positions):
    return positions["position"].map(dict(engine.POSITION_CODES)).to_numpy(dtype=np.int64)


def _check_conservation(res, rtol=1e-9):
    led = res.ledger
    E = led["equity"].to_numpy()
    comp = (led["price_pnl"] - led["commission"] - led["slippage"] - led["funding"] + led["shortfall"]).to_numpy()
    for i in range(1, len(E)):
        assert abs((E[i] - E[i - 1]) - comp[i]) <= rtol * max(E[i - 1], E[i], 1.0), i
    assert abs((E[-1] - E[0]) - comp[1:].sum()) <= rtol * max(E[0], E.max())


# ------------------------------------------------------------------ task 3: validation and prepare_market


def test_rejects_naive_index():
    o, p, f, cfg = _basic()
    o.index = o.index.tz_localize(None)
    with pytest.raises(ValueError, match="UTC"):
        engine.run(o, p, f, cfg)
    with pytest.raises(ValueError, match="UTC"):
        engine.prepare_market(o, f, cfg)


def test_rejects_non_utc_index():
    o, p, f, cfg = _basic()
    o.index = o.index.tz_convert("Europe/Berlin")
    with pytest.raises(ValueError, match="UTC"):
        engine.prepare_market(o, f, cfg)


def test_rejects_missing_day():
    o, p, f, cfg = _basic()
    o = o.drop(o.index[2])
    with pytest.raises(ValueError, match="2020-01-04"):
        engine.prepare_market(o, f, cfg)


def test_rejects_duplicate_day():
    o, p, f, cfg = _basic()
    o = pd.concat([o.iloc[:3], o.iloc[2:3], o.iloc[3:]])
    with pytest.raises(ValueError, match="2020-01-03"):
        engine.prepare_market(o, f, cfg)


def test_rejects_non_midnight_index():
    o, p, f, cfg = _basic()
    o.index = o.index + pd.Timedelta(hours=1)
    with pytest.raises(ValueError, match="Day start"):
        engine.prepare_market(o, f, cfg)


def test_rejects_one_row():
    o, p, f, cfg = _basic()
    with pytest.raises(ValueError, match="at least 2"):
        engine.run(o.iloc[:1], p.iloc[:1], f, cfg)


@pytest.mark.parametrize("col", ["open", "high", "low", "close"])
def test_rejects_missing_price_column(col):
    o, p, f, cfg = _basic()
    with pytest.raises(ValueError, match=col):
        engine.prepare_market(o.drop(columns=[col]), f, cfg)


@pytest.mark.parametrize("bad", [0.0, -1.0, math.nan, math.inf])
def test_rejects_bad_price(bad):
    o, p, f, cfg = _basic()
    o.loc[o.index[3], "close"] = bad
    with pytest.raises(ValueError, match="close.*2020-01-04"):
        engine.prepare_market(o, f, cfg)


def test_rejects_low_above_open_close():
    o, p, f, cfg = _basic()
    o.loc[o.index[1], "low"] = min(o["open"].iloc[1], o["close"].iloc[1]) + 0.5
    with pytest.raises(ValueError, match="2020-01-02"):
        engine.prepare_market(o, f, cfg)


def test_rejects_high_below_open_close():
    o, p, f, cfg = _basic()
    o.loc[o.index[2], "high"] = max(o["open"].iloc[2], o["close"].iloc[2]) - 0.5
    with pytest.raises(ValueError, match="2020-01-03"):
        engine.prepare_market(o, f, cfg)


def test_ignores_other_ohlcv_columns():
    o, p, f, cfg = _basic()
    o["volume"] = np.nan
    o["junk"] = "x"
    engine.run(o, p, f, cfg)


def test_rejects_positions_shifted_by_one_day():
    o, p, f, cfg = _basic()
    p.index = p.index + pd.Timedelta(days=1)
    with pytest.raises(ValueError, match=r"lengths 5 vs 5.*2020-01-01"):
        engine.run(o, p, f, cfg)


def test_rejects_positions_of_other_length():
    o, p, f, cfg = _basic()
    with pytest.raises(ValueError, match=r"lengths 4 vs 5.*2020-01-05"):
        engine.run(o, p.iloc[:4], f, cfg)


@pytest.mark.parametrize("col", ["position", "rule_id", "reason_event_id"])
def test_rejects_missing_positions_column(col):
    o, p, f, cfg = _basic()
    with pytest.raises(ValueError, match=col):
        engine.run(o, p.drop(columns=[col]), f, cfg)


@pytest.mark.parametrize("bad", ["long", None, np.nan, "BUY"])
def test_rejects_bad_position_values(bad):
    o, p, f, cfg = _basic()
    p["position"] = p["position"].astype(object)
    p.loc[p.index[2], "position"] = bad
    with pytest.raises(ValueError, match=r"2020-01-03") as exc:
        engine.run(o, p, f, cfg)
    assert repr(bad) in str(exc.value) or str(bad) in str(exc.value)


def test_bad_position_message_lists_at_most_five():
    o, p, f, cfg = _basic(T=8)
    p["position"] = ["a", "b", "c", "d", "e", "f", "g", "LONG"]
    with pytest.raises(ValueError) as exc:
        engine.run(o, p, f, cfg)
    assert "'e'" in str(exc.value) and "'f'" not in str(exc.value)


def test_rejects_two_rule_ids():
    o, p, f, cfg = _basic()
    p.loc[p.index[4], "rule_id"] = "other-rule"
    with pytest.raises(ValueError, match="one rule"):
        engine.run(o, p, f, cfg)


def test_rejects_empty_rule_id():
    o, p, f, cfg = _basic()
    p["rule_id"] = ""
    with pytest.raises(ValueError, match="rule_id"):
        engine.run(o, p, f, cfg)


def test_rejects_non_string_reason_event_id():
    o, p, f, cfg = _basic()
    p["reason_event_id"] = p["reason_event_id"].astype(object)
    p.loc[p.index[1], "reason_event_id"] = 7
    with pytest.raises(ValueError, match="reason_event_id"):
        engine.run(o, p, f, cfg)


def test_accepts_nan_reason_event_id():
    o, p, f, cfg = _basic()
    p["reason_event_id"] = [np.nan, "ev-1", None, np.nan, "ev-4"]
    res = engine.run(o, p, f, cfg)
    assert res.fills["reason_event_id"].iloc[0] is None


def test_futures_rejects_missing_funding():
    o, p, f, cfg = _basic()
    with pytest.raises(ValueError, match="funding"):
        engine.run(o, p, None, cfg)


def test_futures_rejects_funding_without_column():
    o, p, f, cfg = _basic()
    with pytest.raises(ValueError, match="funding_rate_sum"):
        engine.prepare_market(o, f.rename(columns={"funding_rate_sum": "rate"}), cfg)


def test_futures_rejects_funding_missing_a_day():
    o, p, f, cfg = _basic()
    with pytest.raises(ValueError, match="2020-01-03"):
        engine.run(o, p, f.drop(f.index[2]), cfg)


def test_futures_rejects_nan_funding():
    o, p, f, cfg = _basic()
    f.loc[f.index[3], "funding_rate_sum"] = np.nan
    with pytest.raises(ValueError, match="2020-01-04"):
        engine.run(o, p, f, cfg)


def test_futures_rejects_naive_funding_index():
    o, p, f, cfg = _basic()
    f.index = f.index.tz_localize(None)
    with pytest.raises(ValueError, match="UTC"):
        engine.run(o, p, f, cfg)


def test_futures_ignores_funding_outside_ohlcv_days():
    o, p, f, cfg = _basic()
    extra = make_funding(pd.date_range("2019-12-25", periods=30, freq="D", tz="UTC"), [0.0001] * 30)
    extra.loc[extra.index[0], "funding_rate_sum"] = np.nan
    a = engine.run(o, p, f, cfg)
    b = engine.run(o, p, extra, cfg)
    pd.testing.assert_series_equal(a.equity, b.equity)


def test_spot_accepts_funding_none():
    o, p, f, _ = _basic()
    res = engine.run(o, p, None, EngineConfig(mode="spot"))
    assert (res.ledger["funding"] == 0).all()


def test_spot_ignores_broken_funding():
    o, p, f, _ = _basic()
    cfg = EngineConfig(mode="spot")
    broken = pd.DataFrame({"x": [1]})
    a = engine.run(o, p, broken, cfg)
    b = engine.run(o, p, None, cfg)
    pd.testing.assert_series_equal(a.equity, b.equity)


def test_validation_order():
    o, p, f, cfg = _basic()
    bad_o = o.drop(columns=["close"])
    bad_p = p.drop(columns=["rule_id"])
    with pytest.raises(ValueError, match="close"):
        engine.run(bad_o, bad_p, None, cfg)  # OHLCV before funding and positions
    with pytest.raises(ValueError, match="funding"):
        engine.run(o, bad_p, None, cfg)  # funding before positions
    with pytest.raises(ValueError, match="rule_id"):
        engine.run(o, bad_p, f, cfg)


def test_prepare_market_arrays():
    o, p, f, cfg = _basic()
    m = engine.prepare_market(o, f, cfg)
    for name in ("open", "high", "low", "close", "funding", "cum_of"):
        arr = getattr(m, name)
        assert arr.dtype == np.float64 and arr.flags.c_contiguous and not arr.flags.writeable
    assert len(m.cum_of) == len(o) + 1 and m.cum_of[0] == 0.0
    np.testing.assert_array_equal(m.cum_of[1:], np.cumsum(o["open"].to_numpy() * 0.0001))
    assert m.mode == "futures" and m.index.equals(o.index)
    ms = engine.prepare_market(o, f, EngineConfig(mode="spot"))
    assert (ms.funding == 0).all() and (ms.cum_of == 0).all()
    with pytest.raises(dataclasses.FrozenInstanceError):
        m.mode = "spot"  # type: ignore[misc]


def test_inputs_not_mutated():
    o, p, f, cfg = _basic()
    o2, p2, f2 = o.copy(deep=True), p.copy(deep=True), f.copy(deep=True)
    engine.run(o, p, f, cfg)
    codes = _codes(p)
    codes2 = codes.copy()
    engine.returns_fast(engine.prepare_market(o, f, cfg), codes, cfg)
    engine.returns_fast(engine.prepare_market(o, f, EngineConfig(mode="spot")), codes, EngineConfig(mode="spot"))
    pd.testing.assert_frame_equal(o, o2)
    pd.testing.assert_frame_equal(p, p2)
    pd.testing.assert_frame_equal(f, f2)
    np.testing.assert_array_equal(codes, codes2)


# ------------------------------------------------------------------ tasks 4-6: kernel through returns_fast


def _fast(ex):
    o, p, f, cfg = _ex_frames(ex)
    return engine.returns_fast(engine.prepare_market(o, f, cfg), np.array(ex["dec"], dtype=np.int64), cfg)


def _assert_returns(got, exact_equity):
    exact = _exact_returns(exact_equity)
    assert len(got) == len(exact)
    for g, e in zip(got, exact):
        assert _close(g, e), (g, float(e))


@pytest.mark.parametrize("name", ["A", "B", "C", "D", "D67", "E", "Egap"])
def test_example_returns_fast(name):
    ex = EXAMPLES[name]()
    _assert_returns(_fast(ex), ex["equity"])


def test_example_a_spot_long_round_trip():
    ex = _ex_a()
    r = _fast(ex)
    _assert_returns(r, ex["equity"])
    # r[0] is Day 1's return (Day 0 has none)
    assert _close(r[0], Fr(11, 10) / (1 + KB) - 1) and _close(r[1], Fr(120, 110) - 1) and _close(r[2], -KS)


@PROP
@given(scenarios())
def test_prop_all_flat(sc):
    ohlcv, _, funding, cfg, _, _ = sc
    positions = make_positions(ohlcv.index, [0] * len(ohlcv))
    res = engine.run(ohlcv, positions, funding, cfg)
    assert (res.equity == cfg.initial_equity).all()
    assert (res.returns.to_numpy() == 0.0).all()
    assert res.fills.empty and res.trades.empty and res.liquidation is None
    fast = engine.returns_fast(engine.prepare_market(ohlcv, funding, cfg), np.zeros(len(ohlcv), np.int64), cfg)
    assert (fast == 0.0).all()


def test_returns_fast_rejects_bad_codes():
    o, p, f, cfg = _basic()
    m = engine.prepare_market(o, f, cfg)
    for bad in (
        np.zeros(4, np.int64),
        np.zeros((1, 1, 5), np.int64),
        np.zeros(5, np.float64),
        np.array([0, 1, 2, 0, 0]),
        np.array([0, -2, 0, 0, 0]),
        np.zeros(5, bool),
        [0, 1, 0, 0, 0],
    ):
        with pytest.raises(ValueError):
            engine.returns_fast(m, bad, cfg)  # type: ignore[arg-type]


def test_returns_fast_rejects_mode_mismatch():
    o, p, f, cfg = _basic()
    m = engine.prepare_market(o, f, EngineConfig(mode="spot"))
    with pytest.raises(ValueError, match="mode"):
        engine.returns_fast(m, _codes(p), cfg)


def test_returns_fast_shapes():
    o, p, f, cfg = _basic()
    m = engine.prepare_market(o, f, cfg)
    assert engine.returns_fast(m, _codes(p), cfg).shape == (4,)
    batch = np.tile(_codes(p), (600, 1))  # more than two chunks of 256 rows
    out = engine.returns_fast(m, batch, cfg)
    assert out.shape == (600, 4) and out.dtype == np.float64
    assert all(np.array_equal(out[i], out[0]) for i in range(600))


def test_last_decision_ignored():
    o, p, f, cfg = _basic()
    a = engine.run(o, p, f, cfg)
    for last in ("LONG", "SHORT", "FLAT"):
        p2 = p.copy()
        p2.loc[p2.index[-1], "position"] = last
        b = engine.run(o, p2, f, cfg)
        pd.testing.assert_series_equal(a.equity, b.equity)
        pd.testing.assert_frame_equal(a.fills, b.fills)


def test_fill_at_next_open_not_same_day():
    # A LONG decided on Day 1 earns nothing on Day 1 and Day 2's gap, only from the Day-2 open.
    rows = [(100, 100, 100, 100), (100, 150, 100, 150), (200, 250, 200, 220), (220, 220, 220, 220)]
    o = make_ohlcv(rows)
    p = make_positions(o.index, [0, 1, 1, 1])
    cfg = EngineConfig(mode="spot", commission=0, slippage=0)
    res = engine.run(o, p, None, cfg)
    assert list(res.equity) == [10_000.0, 10_000.0, 11_000.0, 11_000.0]
    assert res.fills["fill_day_utc"].iloc[0] == o.index[2]


def test_example_b_short_with_funding():
    ex = _ex_b()
    _assert_returns(_fast(ex), ex["equity"])


def test_example_c_flip():
    ex = _ex_c()
    _assert_returns(_fast(ex), ex["equity"])


def test_spot_short_is_flat():
    o, p, f, _ = _basic()
    cfg = EngineConfig(mode="spot")
    m = engine.prepare_market(o, None, cfg)
    T = len(o)
    assert (engine.returns_fast(m, np.full(T, -1), cfg) == 0.0).all()
    res = engine.run(o, make_positions(o.index, [-1] * T), None, cfg)
    assert (res.held == "FLAT").all() and res.fills.empty and (res.equity == cfg.initial_equity).all()
    mixed = engine.run(o, make_positions(o.index, [1, -1, 1, -1, 0]), None, cfg)
    flat = engine.run(o, make_positions(o.index, [1, 0, 1, 0, 0]), None, cfg)
    pd.testing.assert_frame_equal(mixed.ledger, flat.ledger)
    assert "SHORT" not in set(mixed.fills["position"]) | set(mixed.trades["position"])


def test_spot_ignores_funding_values():
    o, p, f, _ = _basic()
    cfg = EngineConfig(mode="spot")
    big = make_funding(o.index, [0.002] * len(o))
    pd.testing.assert_series_equal(engine.run(o, p, big, cfg).equity, engine.run(o, p, None, cfg).equity)


@PROP
@given(scenarios(mode="futures"))
def test_prop_spot_equals_futures_1x_long(sc):
    ohlcv, _, funding, cfg, decisions, _ = sc
    longflat = [max(d, 0) for d in decisions]
    pos = make_positions(ohlcv.index, longflat)
    zero = make_funding(ohlcv.index, [0.0] * len(ohlcv))
    kw = dict(commission=cfg.commission, slippage=cfg.slippage, initial_equity=cfg.initial_equity)
    spot = engine.run(ohlcv, pos, None, EngineConfig(mode="spot", **kw))
    fut = engine.run(ohlcv, pos, zero, EngineConfig(mode="futures", leverage=1, **kw))
    a, b = spot.equity.to_numpy(), fut.equity.to_numpy()
    assert np.all(np.abs(a - b) <= 1e-12 * np.maximum(np.abs(a), np.abs(b)))
    assert fut.liquidation is None


def test_example_d_3x_intraday_liquidation():
    ex = _ex_d()
    r = _fast(ex)
    _assert_returns(r, ex["equity"])
    assert r[1] == -1.0 and r[2] == 0.0


def test_example_d_survives_at_67():
    ex = _ex_d(67)
    _assert_returns(_fast(ex), ex["equity"])


def test_example_e_short_price_doubles():
    ex = _ex_e()
    r = _fast(ex)
    assert list(r) == [-0.5, -1.0, 0.0]


def test_example_e_gapped_short():
    ex = _ex_e(True)
    r = _fast(ex)
    assert list(r) == [-0.5, -1.0, 0.0]
    res = engine.run(*_ex_frames(ex))
    assert res.liquidation.gapped and res.liquidation.price == 210.0
    assert abs(res.liquidation.shortfall - 1000.0) <= 1e-9


@pytest.mark.parametrize("h,extreme,liq", [(1, 50.0, True), (1, 50.000001, False), (-1, 150.0, True), (-1, 149.999999, False)])
def test_liquidation_boundary_exact(h, extreme, liq):
    # 2x, zero costs and funding, entry open 100: P_liq = 50 (long) or 150 (short), exactly.
    if h > 0:
        day1 = (100.0, 100.0, extreme, 60.0)
    else:
        day1 = (100.0, extreme, 100.0, 140.0)
    rows = [(100.0, 100.0, 100.0, 100.0), day1, (day1[3], day1[3], day1[3], day1[3])]
    o = make_ohlcv(rows)
    p = make_positions(o.index, [h, h, h])
    f = make_funding(o.index, [0.0] * 3)
    cfg = EngineConfig(mode="futures", leverage=2, commission=0, slippage=0)
    res = engine.run(o, p, f, cfg)
    assert res.ledger["liq_price"].iloc[1] == (50.0 if h > 0 else 150.0)
    assert (res.liquidation is not None) == liq
    if liq:
        assert res.liquidation.price == res.ledger["liq_price"].iloc[1] and not res.liquidation.gapped
        assert list(res.equity) == [10_000.0, 0.0, 0.0]
    ref = reference_run(*_ref_inputs({"rows": rows, "f": None}, exact=False), [h, h, h], "futures", 2, 0.0, 0.0, 10_000.0)
    assert (ref.liquidation is not None) == liq


def test_close_gap_liquidation():
    # 3x long from 100 (P_liq = 66.67); FLAT decided on Day 2; the Day-3 open gaps to 60.
    rows = [(100, 100, 100, 100), (100, 101, 90, 95), (95, 96, 80, 80), (60, 61, 59, 60)]
    o = make_ohlcv(rows)
    p = make_positions(o.index, [1, 1, 0, 0])
    f = make_funding(o.index, [0.0] * 4)
    cfg = EngineConfig(mode="futures", leverage=3, commission=0, slippage=0)
    res = engine.run(o, p, f, cfg)
    lq = res.liquidation
    assert lq is not None and lq.gapped and lq.price == 60.0 and lq.position == "LONG"
    assert lq.day_utc == o.index[3] and abs(lq.shortfall - 2000.0) <= 1e-9
    assert len(res.fills) == 1 and res.fills["action"].tolist() == ["open"]  # closing fill not executed
    assert res.trades["exit_reason"].tolist() == ["liquidation"]
    assert list(res.equity)[3] == 0.0
    _check_conservation(res)


def test_close_cost_liquidation():
    # Costs near the 0.05 bound; the closing open (68) is just above P_liq (66.67), so the closing
    # fill's costs exceed the remaining equity: check (b), fill recorded, then liquidated at the open.
    c = s = 0.0499
    rows = [(100, 100, 100, 100), (100, 101, 90, 95), (95, 96, 69, 70), (68, 69, 67, 68)]
    o = make_ohlcv(rows)
    p = make_positions(o.index, [1, 1, 0, 0])
    f = make_funding(o.index, [0.0] * 4)
    cfg = EngineConfig(mode="futures", leverage=3, commission=c, slippage=s)
    res = engine.run(o, p, f, cfg)
    cF, sF = Fr(c), Fr(s)
    kb, ks = sF + cF * (1 + sF), sF + cF * (1 - sF)
    n = 3 * E0 / (1 + 3 * kb)
    q = n / 100
    after_gap = n / 3 + q * (68 - 100)
    assert after_gap > 0
    shortfall = q * 68 * ks - after_gap
    lq = res.liquidation
    assert lq is not None and lq.gapped and lq.price == 68.0 and lq.day_utc == o.index[3]
    assert _close(lq.shortfall, shortfall, 1e-9)
    assert res.fills["action"].tolist() == ["open", "close"] and res.fills["equity_after"].iloc[1] == 0.0
    assert res.trades["exit_reason"].tolist() == ["liquidation"]
    ref = reference_run(*_ref_inputs({"rows": rows, "f": None}, exact=False), [1, 1, 0, 0], "futures", 3, c, s, 10_000.0)
    assert ref.liquidation.kind == "cost" and abs(ref.liquidation.shortfall - lq.shortfall) <= 1e-9 * 10_000
    _check_conservation(res)


def test_no_warnings_on_liquidation():
    cases = [EXAMPLES[n]() for n in ("D", "E", "Egap")]
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        with np.errstate(all="raise"):
            for ex in cases:
                o, p, f, cfg = _ex_frames(ex)
                engine.run(o, p, f, cfg)
                m = engine.prepare_market(o, f, cfg)
                engine.returns_fast(m, np.tile(np.array(ex["dec"]), (3, 1)), cfg)


def test_spot_never_liquidates():
    rows = [(100, 100, 100, 100), (100, 100, 1, 1), (1, 1, 0.01, 0.9), (0.9, 1, 0.5, 0.6)]
    o = make_ohlcv(rows)
    res = engine.run(o, make_positions(o.index, [1, 1, 1, 1]), None, EngineConfig(mode="spot"))
    assert res.liquidation is None and (res.equity > 0).all()
    assert (res.ledger["liq_price"].dropna() == 0.0).all()


# ------------------------------------------------------------------ task 7: run, ledger, fills, trades

_TRADE_EXPECT = {
    # name: [(position, exit_reason, pnl), ...]
    "A": lambda ex: [("LONG", "signal", ex["equity"][3] - E0)],
    "B": lambda ex: [("SHORT", "signal", Fr("501.06"))],
    "C": lambda ex: [("LONG", "signal", ex["after_close"] - E0), ("SHORT", "open_at_end", ex["equity"][2] - ex["after_close"])],
    "D": lambda ex: [("LONG", "liquidation", -E0)],
    "D67": lambda ex: [("LONG", "signal", ex["equity"][3] - E0)],
    "E": lambda ex: [("SHORT", "liquidation", -E0)],
    "Egap": lambda ex: [("SHORT", "liquidation", -E0)],
}


@pytest.mark.parametrize("name", list(EXAMPLES))
def test_example_through_run(name):
    ex = EXAMPLES[name]()
    o, p, f, cfg = _ex_frames(ex)
    res = engine.run(o, p, f, cfg)
    assert all(_close(a, b) for a, b in zip(res.equity, ex["equity"]))
    _assert_returns(res.returns.to_numpy(), ex["equity"])
    assert np.array_equal(res.returns.to_numpy(), _fast(ex))
    # fills
    assert len(res.fills) == len(ex["fills"])
    for (_, row), (day, side, action, units, px, comm, slip, eq) in zip(res.fills.iterrows(), ex["fills"]):
        assert row["fill_day_utc"] == o.index[day] and row["decision_day_utc"] == o.index[day - 1]
        assert (row["side"], row["action"]) == (side, action)
        for got, want in ((row["units"], units), (row["fill_price"], px), (row["commission"], comm),
                          (row["slippage"], slip), (row["equity_after"], eq), (row["ref_price"], ex["rows"][day][0]),
                          (row["ref_notional"], units * ex["rows"][day][0])):
            assert _close(got, want), (got, float(want))
        assert row["rule_id"] == "test-rule" and row["reason_event_id"] == f"ev-{day - 1}"
    # trades
    expect = _TRADE_EXPECT[name](ex)
    assert res.trades["trade_id"].tolist() == list(range(len(expect)))
    for (_, tr), (pos, reason, pnl) in zip(res.trades.iterrows(), expect):
        assert (tr["position"], tr["exit_reason"]) == (pos, reason)
        assert _close(tr["pnl"], pnl, 1e-11), (tr["pnl"], float(pnl))
        tf = res.fills[res.fills["trade_id"] == tr["trade_id"]]
        assert _close(tr["commission"], sum(Fr(x) for x in tf["commission"]), 1e-12) or tr["commission"] == 0
    # ledger
    _check_conservation(res)
    assert res.ledger["held"].tolist() == res.held.tolist()
    if "equity_open" in ex:
        for got, want in zip(res.ledger["equity_open"], ex["equity_open"]):
            assert _close(got, want)
        for got, want in zip(res.ledger["funding"], ex["funding"]):
            assert _close(got, want)
        for got, want in zip(res.ledger["liq_price"], ex["liq_price"]):
            assert (math.isnan(got) and want is None) or _close(got, want)
        assert _close(res.trades["funding"].iloc[0], Fr("-1.06"))
    # liquidation record
    if ex["liq"] is None:
        assert res.liquidation is None
    else:
        day, price, gapped, shortfall, pos, units, eq_before = ex["liq"]
        lq = res.liquidation
        assert lq.day_utc == o.index[day] and _close(lq.price, price) and lq.gapped == gapped
        assert _close(lq.shortfall, shortfall, 1e-12) or abs(lq.shortfall - float(shortfall)) <= 1e-9
        assert lq.position == {1: "LONG", -1: "SHORT"}[pos] and _close(lq.units, units)
        assert _close(lq.equity_before, eq_before) and lq.trade_id == 0
        assert res.held.iloc[day] == lq.position and (res.held.iloc[day + 1:] == "FLAT").all()
    # the same inputs against the Reference loop
    ref = reference_run(*_ref_inputs(ex, exact=False), ex["dec"], ex["mode"], ex["L"], float(ex["c"]), float(ex["s"]), 10_000.0)
    assert [(x.day, x.side) for x in ref.fills] == [(o.index.get_loc(d), s_) for d, s_ in zip(res.fills["fill_day_utc"], res.fills["side"])]


def test_example_c_trades_detail():
    ex = _ex_c()
    res = engine.run(*_ex_frames(ex))
    t0, t1 = res.trades.iloc[0], res.trades.iloc[1]
    assert t0["exit_day_utc"] == t1["entry_day_utc"]
    assert pd.isna(t1["exit_day_utc"]) and pd.isna(t1["exit_fill_price"]) and pd.isna(t1["exit_decision_day_utc"])
    assert _close(t1["entry_equity"], ex["after_close"]) and _close(t1["entry_ref_notional"], ex["fills"][2][3] * 104)
    # flip order: close the long, then open the short, at the same open
    assert res.fills["action"].tolist() == ["open", "close", "open"]
    assert res.fills["trade_id"].tolist() == [0, 0, 1]


def test_fills_trace_decision_day():
    o, p, f, cfg = _basic()
    p["reason_event_id"] = ["ev-a", "ev-b", "ev-c", "ev-d", "ev-e"]
    p["rule_id"] = "waxing-moon-long"
    res = engine.run(o, p, f, cfg)
    for _, row in res.fills.iterrows():
        d = row["decision_day_utc"]
        assert row["fill_day_utc"] - d == pd.Timedelta(days=1)
        assert row["reason_event_id"] == p.loc[d, "reason_event_id"]
        assert row["rule_id"] == "waxing-moon-long"
    first = res.trades.iloc[0]
    assert first["entry_reason_event_id"] == "ev-a" and first["exit_reason_event_id"] == "ev-c"


def test_open_at_end_has_no_exit_fill():
    ex = _ex_c()
    res = engine.run(*_ex_frames(ex))
    last = res.trades.iloc[-1]
    assert last["exit_reason"] == "open_at_end"
    assert (res.fills["trade_id"] == last["trade_id"]).sum() == 1
    assert _close(last["pnl"], ex["equity"][2] - ex["after_close"])


def test_dead_account_ignores_later_decisions():
    ex = _ex_d()
    o, p, f, cfg = _ex_frames(ex)
    a = engine.run(o, p, f, cfg)
    p2 = p.copy()
    p2.loc[p2.index[2:], "position"] = ["SHORT", "LONG"]
    b = engine.run(o, p2, f, cfg)
    pd.testing.assert_series_equal(a.equity, b.equity)
    pd.testing.assert_frame_equal(a.fills, b.fills)
    assert a.liquidation == b.liquidation
    assert (b.held.iloc[3:] == "FLAT").all() and (b.ledger["funding"].iloc[3:] == 0).all()


def test_empty_result_schemas():
    o, p, f, cfg = _basic()
    full = engine.run(o, p, f, cfg)
    empty = engine.run(o, make_positions(o.index, [0] * len(o)), f, cfg)
    for a, b in ((full.fills, empty.fills), (full.trades, empty.trades)):
        assert len(b) == 0 and list(a.columns) == list(b.columns)
        assert a.dtypes.to_dict() == b.dtypes.to_dict()
    assert list(full.fills.columns) == list(engine._FILL_COLUMNS)
    assert list(full.trades.columns) == list(engine._TRADE_COLUMNS)
    assert list(full.ledger.columns) == ["held", "units", "price_pnl", "commission", "slippage", "funding",
                                         "shortfall", "equity_open", "liq_price", "equity"]
    assert full.equity.index.equals(o.index) and full.returns.index.equals(o.index[1:])
    assert full.config is cfg


# ------------------------------------------------------------------ task 8: correctness properties


def _codes_of(decisions, mode):
    d = np.asarray(decisions, dtype=np.int64)
    return np.maximum(d, 0) if mode == "spot" else d


@PROP
@given(scenarios())
def test_prop_money_conservation(sc):
    ohlcv, positions, funding, cfg, decisions, rates = sc
    res = engine.run(ohlcv, positions, funding, cfg)
    _check_conservation(res)
    # generator coverage, reported by --hypothesis-show-statistics
    held = res.held.tolist()
    if res.liquidation is not None:
        event("liquidation")
        if res.liquidation.gapped:
            event("gapped liquidation")
    if any({a, b} == {"LONG", "SHORT"} for a, b in zip(held[:-1], held[1:])):
        event("flip")
    if cfg.mode == "futures" and min(rates) < 0 < max(rates):
        event("funding sign change")


@PROP
@given(scenarios())
def test_prop_never_negative(sc):
    ohlcv, positions, funding, cfg, _, _ = sc
    res = engine.run(ohlcv, positions, funding, cfg)
    assert (res.equity >= 0).all() and (res.ledger["equity_open"] >= 0).all()
    assert (res.fills["equity_after"] >= 0).all()


@PROP
@given(scenarios(mode="spot"))
def test_prop_spot_long_flat_1x(sc):
    ohlcv, positions, funding, cfg, _, _ = sc
    res = engine.run(ohlcv, positions, funding, cfg)
    led = res.ledger
    assert "SHORT" not in set(res.held) and (led["units"] >= 0).all()
    assert (led["units"] * ohlcv["close"] <= led["equity"] * (1 + 1e-12)).all()
    assert (led["funding"] == 0).all() and res.liquidation is None
    assert "SHORT" not in set(res.fills["position"])
    # Req 5.4: a spot buy leaves cash exactly 0, so its notional equals the equity after the fill
    op = res.fills[res.fills["action"] == "open"]
    assert (np.abs(op["ref_notional"] - op["equity_after"]) <= 1e-12 * op["equity_after"]).all()


@PROP
@given(scenarios(mode="futures"))
def test_prop_exposure_at_entry(sc):
    ohlcv, positions, funding, cfg, _, _ = sc
    res = engine.run(ohlcv, positions, funding, cfg)
    op = res.fills[res.fills["action"] == "open"]
    L = cfg.leverage
    assert (op["ref_notional"] <= L * op["equity_after"] * (1 + 1e-12)).all()
    assert (np.abs(op["ref_notional"] - L * op["equity_after"]) <= 1e-12 * L * op["equity_after"]).all()


@PROP
@given(scenarios(mode="futures"))
def test_prop_liquidation_exactly_at_price(sc):
    ohlcv, positions, funding, cfg, _, _ = sc
    res = engine.run(ohlcv, positions, funding, cfg)
    led = res.ledger
    lq = res.liquidation
    j = len(ohlcv) if lq is None else ohlcv.index.get_loc(lq.day_utc)
    H, Lo = ohlcv["high"].to_numpy(), ohlcv["low"].to_numpy()
    for i in range(1, j):
        hd = led["held"].iloc[i]
        if hd == "FLAT":
            continue
        pl = led["liq_price"].iloc[i]
        assert led["equity_open"].iloc[i] > 0
        assert not (hd == "LONG" and Lo[i] <= pl) and not (hd == "SHORT" and H[i] >= pl)
    if lq is not None:
        if lq.gapped:
            assert lq.price == ohlcv["open"].iloc[j] and lq.shortfall >= 0
        else:
            pl = led["liq_price"].iloc[j]
            assert lq.price == pl and lq.shortfall == 0.0
            reached = (lq.position == "LONG" and Lo[j] <= pl) or (lq.position == "SHORT" and H[j] >= pl)
            closes_below = led["equity_open"].iloc[j] + lq.units * (ohlcv["close"].iloc[j] - ohlcv["open"].iloc[j]) <= 0
            assert reached or closes_below
        assert lq.equity_before > 0 and lq.equity_before == res.equity.iloc[j - 1]


@PROP
@given(scenarios(mode="futures"))
def test_prop_dead_stays_dead(sc):
    ohlcv, positions, funding, cfg, _, _ = sc
    res = engine.run(ohlcv, positions, funding, cfg)
    lq = res.liquidation
    assume(lq is not None)
    j = ohlcv.index.get_loc(lq.day_utc)
    assert (res.fills["fill_day_utc"] <= lq.day_utc).all()
    assert (res.equity.iloc[j:] == 0.0).all() and (res.equity.iloc[:j] > 0).all()
    r = res.returns.to_numpy()
    assert r[j - 1] == -1.0 and (r[j:] == 0.0).all()
    assert (res.held.iloc[j + 1:] == "FLAT").all() and (res.ledger["funding"].iloc[j + 1:] == 0).all()
    assert res.trades["exit_reason"].tolist().count("liquidation") == 1
    assert res.trades.iloc[-1]["exit_reason"] == "liquidation" and res.trades.iloc[-1]["trade_id"] == lq.trade_id


def _n_changes(a, b):
    if a == b:
        return 0
    return 2 if {a, b} == {"LONG", "SHORT"} else 1


@PROP
@given(scenarios())
def test_prop_fills_at_next_open(sc):
    ohlcv, positions, funding, cfg, _, _ = sc
    res = engine.run(ohlcv, positions, funding, cfg)
    fl = res.fills
    O = ohlcv["open"]
    assert ((fl["fill_day_utc"] - fl["decision_day_utc"]) == pd.Timedelta(days=1)).all()
    for _, row in fl.iterrows():
        o = O.loc[row["fill_day_utc"]]
        assert row["ref_price"] == o
        assert row["fill_price"] == (o * (1 + cfg.slippage) if row["side"] == "buy" else o * (1 - cfg.slippage))
    held = res.held.tolist()
    lq = res.liquidation
    j = len(held) if lq is None else ohlcv.index.get_loc(lq.day_utc)
    before = sum(_n_changes(held[i - 1], held[i]) for i in range(1, j))
    assert (fl["fill_day_utc"] < ohlcv.index[j] if j < len(held) else fl["fill_day_utc"].notna()).sum() == before
    if lq is not None:
        n_j = int((fl["fill_day_utc"] == lq.day_utc).sum())
        if held[j] != held[j - 1]:  # liquidated after this Day's fills (checks (c) and intraday)
            assert n_j == _n_changes(held[j - 1], held[j])
        else:  # the old position: check (a) has no fill, (b) records its closing fill, (c) none
            assert n_j in (0, 1) and (n_j == 0 or lq.gapped)


@st.composite
def _cut_scenarios(draw):
    sc = draw(scenarios())
    ohlcv, positions, funding, cfg, decisions, rates = sc
    T = len(ohlcv)
    k = draw(st.integers(1, T - 1))
    other = draw(ohlc_paths(min_t=T, max_t=T))
    rows = [tuple(r) for r in ohlcv[["open", "high", "low", "close"]].to_numpy()]
    o_k = rows[k][0]
    c_k = other[k][3]
    rows[k] = (o_k, max(o_k, c_k) * draw(st.floats(1.0, 1.5)), min(o_k, c_k) * draw(st.floats(0.5, 1.0)), c_k)
    rows[k + 1:] = other[k + 1:]
    new_dec = decisions[:k] + draw(decision_runs(T - k))
    new_rates = rates[:k] + [draw(st.floats(-0.0029, 0.0029)) for _ in range(T - k)]
    return sc, k, rows, new_dec, new_rates


@PROP
@given(_cut_scenarios())
def test_prop_no_look_ahead(data):
    (ohlcv, positions, funding, cfg, decisions, rates), k, rows, new_dec, new_rates = data
    o2 = make_ohlcv(rows)
    reasons = positions["reason_event_id"].tolist()
    p2 = make_positions(o2.index, new_dec, reasons=reasons[:k] + [None] * (len(rows) - k))
    f2 = make_funding(o2.index, new_rates)
    a = engine.run(ohlcv, positions, funding, cfg)
    b = engine.run(o2, p2, f2, cfg)
    assert np.array_equal(a.equity.to_numpy()[:k], b.equity.to_numpy()[:k])
    cut = ohlcv.index[k]
    fa = a.fills[a.fills["fill_day_utc"] <= cut].reset_index(drop=True)
    fb = b.fills[b.fills["fill_day_utc"] <= cut].reset_index(drop=True)
    pd.testing.assert_frame_equal(fa, fb, check_exact=True)


@PROP
@given(scenarios())
def test_prop_determinism(sc):
    ohlcv, positions, funding, cfg, decisions, _ = sc
    a = engine.run(ohlcv, positions, funding, cfg)
    b = engine.run(ohlcv, positions, funding, cfg)
    for name in ("equity", "returns", "held"):
        pd.testing.assert_series_equal(getattr(a, name), getattr(b, name), check_exact=True)
    for name in ("ledger", "fills", "trades"):
        pd.testing.assert_frame_equal(getattr(a, name), getattr(b, name), check_exact=True)
    assert a.liquidation == b.liquidation
    m = engine.prepare_market(ohlcv, funding, cfg)
    codes = np.asarray(decisions, dtype=np.int64)
    assert np.array_equal(engine.returns_fast(m, codes, cfg), engine.returns_fast(m, codes, cfg))


@PROP
@given(scenarios(), st.data())
def test_prop_fast_path_equals_run(sc, data):
    ohlcv, positions, funding, cfg, decisions, _ = sc
    T = len(ohlcv)
    res = engine.run(ohlcv, positions, funding, cfg)
    m = engine.prepare_market(ohlcv, funding, cfg)
    codes = np.asarray(decisions, dtype=np.int64)
    single = engine.returns_fast(m, codes, cfg)
    assert np.array_equal(single, res.returns.to_numpy())
    n = data.draw(st.integers(1, 8))
    rows = [codes] + [np.asarray(data.draw(decision_runs(T)), dtype=np.int64) for _ in range(n - 1)]
    perm = data.draw(st.permutations(range(n)))
    batch = np.stack([rows[i] for i in perm])
    out = engine.returns_fast(m, batch, cfg)
    for r in range(n):
        assert np.array_equal(out[r], engine.returns_fast(m, batch[r], cfg))


@PROP
@given(scenarios())
def test_prop_matches_reference_loop(sc):
    ohlcv, positions, funding, cfg, decisions, rates = sc
    O, H, Lo, C = (ohlcv[k].tolist() for k in ("open", "high", "low", "close"))
    ref = reference_run(O, H, Lo, C, rates, decisions, cfg.mode, cfg.leverage, cfg.commission,
                        cfg.slippage, cfg.initial_equity)
    assume(ref.min_margin > 1e-9)
    res = engine.run(ohlcv, positions, funding, cfg)
    E = res.equity.to_numpy()
    # The Reference loop adds P/L step by step, so its absolute error scales with the largest
    # equity reached so far, not with the (possibly tiny) current equity.
    peak = np.maximum.accumulate(np.asarray(ref.equity, dtype=float))
    for i in range(len(E)):
        assert abs(E[i] - ref.equity[i]) <= 1e-9 * peak[i], (i, E[i], ref.equity[i])
    assert [(x.day, x.side, x.action) for x in ref.fills] == [
        (ohlcv.index.get_loc(d), s, a) for d, s, a in zip(res.fills["fill_day_utc"], res.fills["side"], res.fills["action"])
    ]
    if ref.liquidation is None:
        assert res.liquidation is None
    else:
        lq = res.liquidation
        assert lq is not None and ohlcv.index.get_loc(lq.day_utc) == ref.liquidation.day
        assert lq.gapped == ref.liquidation.gapped


@PROP
@given(scenarios(), st.floats(1e-3, 1e3))
def test_prop_scale_invariance(sc, lam):
    ohlcv, positions, funding, cfg, decisions, rates = sc
    base = engine.run(ohlcv, positions, funding, cfg).returns.to_numpy()
    cfg_e = dataclasses.replace(cfg, initial_equity=cfg.initial_equity * lam)
    assume(cfg_e.initial_equity > 0 and math.isfinite(cfg_e.initial_equity))
    r_e = engine.run(ohlcv, positions, funding, cfg_e).returns.to_numpy()
    assert np.all(np.abs(r_e - base) <= 1e-12)
    O, H, Lo, C = (ohlcv[k].tolist() for k in ("open", "high", "low", "close"))
    ref = reference_run(O, H, Lo, C, rates, decisions, cfg.mode, cfg.leverage, cfg.commission,
                        cfg.slippage, cfg.initial_equity)
    assume(ref.min_margin > 1e-9)
    scaled = ohlcv.copy()
    scaled[["open", "high", "low", "close"]] = ohlcv[["open", "high", "low", "close"]] * lam
    r_p = engine.run(scaled, positions, funding, cfg).returns.to_numpy()
    assert np.all(np.abs(r_p - base) <= 1e-9)


@PROP
@given(scenarios())
def test_prop_inputs_untouched(sc):
    ohlcv, positions, funding, cfg, decisions, _ = sc
    copies = (ohlcv.copy(deep=True), positions.copy(deep=True), funding.copy(deep=True))
    codes = np.asarray(decisions, dtype=np.int64)
    codes_copy = codes.copy()
    engine.run(ohlcv, positions, funding, cfg)
    m = engine.prepare_market(ohlcv, funding, cfg)
    engine.returns_fast(m, codes, cfg)
    engine.returns_fast(m, np.stack([codes, codes]), cfg)
    pd.testing.assert_frame_equal(ohlcv, copies[0], check_exact=True)
    pd.testing.assert_frame_equal(positions, copies[1], check_exact=True)
    pd.testing.assert_frame_equal(funding, copies[2], check_exact=True)
    assert np.array_equal(codes, codes_copy)


# ------------------------------------------------------------------ task 9: purity guards and performance

_ENGINE_SRC = inspect.getsource(engine)
_ENGINE_AST = ast.parse(_ENGINE_SRC)


def test_engine_imports_allowed_only():
    import sys

    allowed = set(sys.stdlib_module_names) | {"numpy", "pandas"}
    for node in ast.walk(_ENGINE_AST):
        if isinstance(node, ast.Import):
            names = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, "no relative (project) imports"
            names = [node.module or ""]
        else:
            continue
        for name in names:
            assert name.split(".")[0] in allowed, name
            assert not name.startswith("astral_autopsy")


def test_engine_has_no_io_clock_random_or_logging():
    forbidden_names = {"open", "print", "input", "eval", "exec", "__import__"}
    forbidden_modules = {"os", "sys", "time", "datetime", "random", "logging", "socket", "urllib",
                         "http", "requests", "pathlib", "io", "subprocess", "warnings"}
    for node in ast.walk(_ENGINE_AST):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            assert node.func.id not in forbidden_names, node.func.id
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            mods = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""]
            for mod in mods:
                assert mod.split(".")[0] not in forbidden_modules, mod
        if isinstance(node, ast.Attribute):
            assert node.attr not in {"random", "environ", "now", "today", "utcnow", "time", "read_csv", "to_csv"}, node.attr
    for word in ("np.random", "numpy.random", "os.environ", "datetime.now", "time.time"):
        assert word not in _ENGINE_SRC


def test_engine_has_no_exchange_or_key_code():
    low = _ENGINE_SRC.lower()
    for word in ("api_key", "apikey", "secret", "binance", "/order", "http://", "https://", "ccxt", "token"):
        assert word not in low, word


def _perf_market(T=1461, seed=7):
    rng = np.random.default_rng(seed)
    c = 100 * np.cumprod(1 + rng.normal(0, 0.03, T))
    o = np.concatenate(([100.0], c[:-1]))
    hi = np.maximum(o, c) * (1 + rng.uniform(0, 0.03, T))
    lo = np.minimum(o, c) * (1 - rng.uniform(0, 0.03, T))
    ohlcv = make_ohlcv(np.column_stack([o, hi, lo, c]))
    funding = make_funding(ohlcv.index, rng.uniform(-0.0005, 0.0010, T))
    codes = np.repeat(rng.integers(-1, 2, T // 7 + 1), 7)[:T].astype(np.int64)
    return ohlcv, funding, codes, rng


@pytest.mark.slow  # performance test
def test_perf_single():
    ohlcv, funding, codes, _ = _perf_market()
    cfg = EngineConfig(mode="futures", leverage=3)
    m = engine.prepare_market(ohlcv, funding, cfg)
    engine.returns_fast(m, codes, cfg)
    times = []
    for _ in range(50):
        t0 = time.perf_counter()
        engine.returns_fast(m, codes, cfg)
        times.append(time.perf_counter() - t0)
    med = float(np.median(times))
    print(f"returns_fast single 1461 Days: median {med * 1e3:.3f} ms")
    assert med < 1e-3


@pytest.mark.slow  # performance test
def test_perf_batch():
    ohlcv, funding, codes, rng = _perf_market()
    cfg = EngineConfig(mode="futures", leverage=1)
    m = engine.prepare_market(ohlcv, funding, cfg)
    batch = np.stack([rng.permutation(codes) for _ in range(1000)])
    engine.returns_fast(m, batch[:10], cfg)
    t0 = time.perf_counter()
    out = engine.returns_fast(m, batch, cfg)
    dt = time.perf_counter() - t0
    print(f"returns_fast batch (1000, 1461): {dt:.3f} s")
    assert out.shape == (1000, 1460) and dt < 1.5


@pytest.mark.slow  # performance test
def test_perf_run():
    ohlcv, funding, codes, _ = _perf_market()
    cfg = EngineConfig(mode="futures", leverage=2)
    positions = make_positions(ohlcv.index, codes.tolist())
    engine.run(ohlcv, positions, funding, cfg)
    t0 = time.perf_counter()
    engine.run(ohlcv, positions, funding, cfg)
    dt = time.perf_counter() - t0
    print(f"run 1461 Days: {dt * 1e3:.1f} ms")
    assert dt < 0.05
