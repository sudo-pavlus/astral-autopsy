"""Tests for astral_autopsy.machine (spec: .kiro/specs/machine).

Entertainment and educational project. Not financial advice. Paper trading only.

Unit and property tests use synthetic data only (tests/machine_synth.py). Ephemeris tests use
Development-period dates (2020-2021) and astronomy only. No test reads a Test-period price or
computes a Test-period feature, and no test computes a Sharpe, accuracy or p-value of the real
Machine. The integration test checks structure only.
"""

from __future__ import annotations

import ast
import hashlib
import json
import math
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from fractions import Fraction
from pathlib import Path
from types import MappingProxyType

import numpy as np
import pandas as pd
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

import machine_synth as ms
import report_synth as rs
from astral_autopsy import engine, sky
from astral_autopsy import machine as M
from astral_autopsy import report as R
from astral_autopsy.engine import EngineConfig

REPO = Path(__file__).resolve().parents[1]
MACHINE_SRC = REPO / "src" / "astral_autopsy" / "machine.py"
UTC = timezone.utc

PROP_FIT = settings(max_examples=25, deadline=None, suppress_health_check=[HealthCheck.too_slow])
PROP_NULL = settings(max_examples=10, deadline=None, suppress_health_check=[HealthCheck.too_slow])
PROP_EPH = settings(max_examples=20, deadline=None, suppress_health_check=[HealthCheck.too_slow])
PROP_SPAN = settings(max_examples=6, deadline=None, suppress_health_check=[HealthCheck.too_slow])
PROP_FAST = settings(max_examples=200, deadline=None)

# Test-only overrides of the first Model month and the minimum history (passed explicitly, Req 16).
SHORT = dict(first_month="2020-07", min_rows=150)
SHORT_FIRST_DECISION = 182  # index of 2020-07-01 in Days from 2020-01-01

seeds = st.integers(0, 2**31 - 1)
lengths = st.integers(400, 800)


def _case(seed: int, T: int) -> tuple[pd.DataFrame, pd.DataFrame, pd.Series]:
    rng = np.random.default_rng(seed)
    X = ms.synthetic_features(rng, T)
    o = ms.synthetic_ohlcv(rng, T)
    return X, o, M.labels(o)


def _plan(X: pd.DataFrame) -> tuple[M.RefitPlan, ...]:
    return M.refit_plan(X.index, **SHORT)


def _wf(X: pd.DataFrame, y: pd.Series, **kw) -> M.WalkForwardResult:
    return M.walk_forward(X, y, plan=_plan(X), min_rows=SHORT["min_rows"], **kw)


def _fit_window(seed: int, n: int) -> tuple[np.ndarray, np.ndarray, M.FittedTree]:
    X, _, y = _case(seed, n + 2)
    Xv = np.ascontiguousarray(X.to_numpy(np.float32))[:n]
    yv = y.to_numpy(dtype=np.int8, na_value=0)[:n]
    return Xv, yv, M.fit_tree(Xv, yv, model_id="t", window=(X.index[0], X.index[n - 1]), min_rows=60)


def _circ(a: float, b: float) -> float:
    return abs(((a - b + 180.0) % 360.0) - 180.0)


# ============================================================================ constants and API (Req 1, 2)


def test_constants_pinned() -> None:
    assert len(M.FEATURE_NAMES) == 20 and len(set(M.FEATURE_NAMES)) == 20
    assert M.FEATURE_NAMES[:4] == ("moon_elong_sin", "moon_elong_cos", "moon_sign", "sun_sign")
    assert M.FEATURE_NAMES[-2:] == ("days_since_lunar_eclipse", "days_to_lunar_eclipse")
    assert M.FEATURE_DTYPE is np.float32
    assert dict(M.TREE_PARAMS) == dict(
        criterion="gini", splitter="best", max_depth=3, min_samples_leaf=60, min_samples_split=2,
        max_features=None, max_leaf_nodes=None, min_impurity_decrease=0.0, class_weight="balanced",
        ccp_alpha=0.0, random_state=20261201,
    )
    with pytest.raises(TypeError):
        M.TREE_PARAMS["max_depth"] = 4  # type: ignore[index]
    assert M.MACHINE_TREE_SEED == 20261201 and M.MIN_TRAIN_ROWS == 365 and M.FIRST_MODEL_MONTH == "2021-01"
    assert M.LABEL_LAG_DAYS == 2 and M.STRENGTH_EDGES == (Fraction(11, 20), Fraction(3, 5))
    assert M.ROTATION_DENOMINATOR == 1_000_000 and M.MIN_ROTATION_DAYS == 30
    assert M.ROTATION_U_MIN == math.ceil(Fraction(30, 365) * 10**6) == 82_192
    assert M.ROTATION_U_MAX == 10**6 - M.ROTATION_U_MIN == 917_808
    assert (M.MACHINE_RULE_ID, M.IN_SAMPLE_RULE_ID) == ("machine", "machine-in-sample")
    assert (M.NULL_METHOD, M.NULL_SCHEME, M.ECLIPSE_MARGIN_DAYS) == ("label_shuffle", "window_rotation", 400)


def test_public_api_present() -> None:
    for name in ("sky_features", "labels", "refit_plan", "fit_tree", "walk_forward", "to_signal", "horoscope",
                 "render_rule", "rotation_numerators", "rotation_offset", "rotate_window_labels", "null_codes",
                 "final_model", "in_sample"):
        assert callable(getattr(M, name)), name
        assert getattr(M, name).__annotations__, name
    for cls in ("FittedTree", "Condition", "LearnedRule", "RefitPlan", "WalkForwardResult", "InSampleResult"):
        assert getattr(M, cls).__dataclass_params__.frozen, cls
    assert callable(R.label_shuffle_null)


def test_sklearn_version_recorded() -> None:
    import sklearn

    assert M.SKLEARN_VERSION == sklearn.__version__ == "1.9.1"
    X, _, y = _case(1, 420)
    wf = _wf(X, y)
    assert wf.sklearn_version == M.SKLEARN_VERSION
    assert all(t.sklearn_version == M.SKLEARN_VERSION for t in wf.trees)
    assert wf.to_dict()["sklearn_version"] == M.SKLEARN_VERSION


# ============================================================================ hand examples (Req 17.1)


def test_example_a_labels() -> None:
    o = rs.make_ohlcv([(p, p * 1.01, p * 0.99, p) for p in (100.0, 102.0, 101.0, 103.0, 103.0)])
    y = M.labels(o)
    assert str(y.dtype) == "Int8" and y.index.equals(o.index)
    assert y.iloc[:3].tolist() == [0, 1, 0] and y.iloc[3:].isna().all()
    o2 = o.copy()
    o2["high"] *= 1.5
    o2["low"] *= 0.5
    o2["close"] = o2["open"] * 1.2
    o2["high"] = np.maximum(o2["high"], o2["close"])
    assert M.labels(o2).iloc[:3].tolist() == [0, 1, 0]
    o3 = o.copy()
    o3.iloc[4, o3.columns.get_loc("open")] = 104.0
    o3.iloc[4, o3.columns.get_loc("high")] = 110.0
    y3 = M.labels(o3)
    assert y3.iloc[:3].tolist() == [0, 1, 1]  # only y_2 changes


def test_example_b_dev_refit_plan() -> None:
    days = R.dev_days()  # dates only, no prices
    plan = M.refit_plan(days)
    assert len(plan) == 36
    first, last = plan[0], plan[-1]
    assert (first.model_id, first.decide_first, first.train_first, first.train_last, first.n_train) == (
        "wf-2021-01", 366, 0, 364, 365)
    assert str(days[first.train_last].date()) == "2020-12-30" and str(days[first.decide_last].date()) == "2021-01-31"
    assert (last.model_id, last.decide_first, last.train_last, last.n_train, last.decide_last) == (
        "wf-2023-12", 1430, 1428, 1429, 1460)
    assert str(days[last.train_last].date()) == "2023-11-29"
    assert [p.model_id for p in plan[:3]] == ["wf-2021-01", "wf-2021-02", "wf-2021-03"]
    for a, b in zip(plan, plan[1:]):
        assert b.decide_first == a.decide_last + 1
    for p in plan:
        assert p.train_last == p.decide_first - 2 and str(days[p.decide_first].day) == "1"


def test_example_c_leaf_shares() -> None:
    table = [
        (20, 10, Fraction(4, 7), 1, 2),
        (12, 8, Fraction(1, 2), 0, 0),
        (28, 22, Fraction(28, 61), -1, 1),
        (33, 18, Fraction(11, 20), 1, 2),
    ]
    for n1, n0, p, code, strength in table:
        assert M._leaf_decision(n1, n0, 60, 40) == (p, code, strength)
    assert Fraction(1320, 2400) == Fraction(11, 20)
    assert max(Fraction(28, 61), 1 - Fraction(28, 61)) == Fraction(33, 61)
    with pytest.raises(ValueError):
        M._leaf_decision(0, 0, 60, 40)


def test_example_d_rotation_of_ten_labels() -> None:
    y = np.array([1, 1, 0, 0, 1, 0, 1, 0, 0, 1], dtype=np.int8)
    u = 300_000  # (300000 * 10) // 10**6 = 3
    assert M.rotation_offset(u, 10) == 3
    out = M.rotate_window_labels(y, u)
    assert out.tolist() == [0, 0, 1, 1, 1, 0, 0, 1, 0, 1]
    assert int(out.sum()) == int(y.sum()) == 5
    assert out[3] == y[0] and out[0] == y[7]
    assert y.tolist() == [1, 1, 0, 0, 1, 0, 1, 0, 0, 1]  # input untouched


def test_example_e_rotation_offsets() -> None:
    assert M.rotation_offset(82_192, 365) == 30_000_080 // 10**6 == 30
    assert M.rotation_offset(82_192, 1429) == 117
    assert M.rotation_offset(500_000, 365) == 182 and M.rotation_offset(500_000, 1429) == 714
    assert M.rotation_offset(917_808, 365) == 334 and 365 - 334 == 31
    assert M.rotation_offset(917_808, 1429) == 1311 and 1429 - 1311 == 118


def _example_f_matrix() -> tuple[np.ndarray, np.ndarray]:
    X = np.zeros((400, 20), dtype=np.float32)
    j = M.FEATURE_NAMES.index("retro_mars")
    X[240:, j] = 1.0
    y = np.array([1] * 160 + [0] * 80 + [1] * 40 + [0] * 120, dtype=np.int8)
    return X, y


def test_example_f_two_leaf_tree() -> None:
    X, y = _example_f_matrix()
    d = ms.day_index(400)
    tree = M.fit_tree(X, y, model_id="ex-f", window=(d[0], d[-1]))
    assert (tree.N1, tree.N0, tree.n_train) == (200, 200, 400)
    assert tree.leaf_ids.tolist() == [1, 2]
    assert tree.leaf_counts[1] == (160, 80) and tree.leaf_counts[2] == (40, 120)
    assert tree.leaf_p[1] == Fraction(2, 3) and tree.leaf_p[2] == Fraction(1, 4)
    assert (tree.leaf_code[1], tree.leaf_strength[1], tree.leaf_code[2], tree.leaf_strength[2]) == (1, 3, -1, 3)
    texts = [r.text for r in tree.rules]
    assert texts == [
        "When Mars is direct, the Machine goes LONG (strength 3; fired on 240 training days: 160 up, 80 not up)",
        "When Mars is retrograde, the Machine goes SHORT (strength 3; fired on 160 training days: 40 up, 120 not up)",
    ]
    assert tree.rules[0].conditions == (M.Condition("retro_mars", "<=", 0.5),)
    assert dict(tree.rules[1].bounds) == {"retro_mars": (0.5, None)}
    assert M.horoscope(tree) == tree.rules
    assert tree.rules[0].to_dict()["p_up"] == "2/3" and tree.rules[1].to_dict()["p_up_float"] == 0.25


def test_exact_tie_is_flat_not_hidden_short() -> None:
    X = np.zeros((400, 20), dtype=np.float32)
    y = np.array([1, 0] * 200, dtype=np.int8)
    d = ms.day_index(400)
    tree = M.fit_tree(X, y, model_id="tie", window=(d[0], d[-1]))
    assert tree.leaf_ids.tolist() == [0] and tree.leaf_p[0] == Fraction(1, 2)
    assert tree.leaf_code[0] == 0 and tree.leaf_strength[0] == 0
    assert int(tree.estimator.predict(X[:1])[0]) == 0  # what predict would do: class 0, a hidden SHORT
    assert tree.rules[0].text == ("Whatever the sky, the Machine stays FLAT (strength 0; fired on 400 training days: "
                                  "200 up, 200 not up)")


# ============================================================================ labels (Req 4)


def test_labels_match_engine_pnl_sign() -> None:
    rng = np.random.default_rng(3)
    o = rs.random_walk_ohlcv(rng, 40)
    o.iloc[21, o.columns.get_loc("open")] = o["open"].iloc[20]  # an exact tie on Day 21 vs Day 20
    o["high"] = np.maximum(o["high"], o["open"])
    o["low"] = np.minimum(o["low"], o["open"])
    y = M.labels(o)
    cfg = EngineConfig(mode="spot", commission=0.0, slippage=0.0)
    for t in range(0, 38):
        codes = np.zeros(40, dtype=np.int8)
        codes[t] = 1  # one-Day LONG decision on Day t: filled at O_{t+1}, closed at O_{t+2}
        res = engine.run(o, rs.positions_from_codes(o.index, codes), None, cfg)
        pnl = float(res.equity.iloc[-1] - res.equity.iloc[0])
        assert (pnl > 1e-6) == (int(y.iloc[t]) == 1), t  # tolerance: a tie can leave one ulp of float noise
    assert int(y.iloc[19]) == 0  # the tie O_21 == O_20 is labelled 0


@PROP_FIT
@given(seeds, st.integers(3, 300))
def test_prop_labels_use_open_only(seed: int, T: int) -> None:
    rng = np.random.default_rng(seed)
    o = rs.random_walk_ohlcv(rng, T)
    alt = o.copy()
    c = o["open"].to_numpy() * np.exp(rng.normal(0, 0.05, T))
    alt["close"] = c
    alt["high"] = np.maximum(o["open"], c) * (1 + rng.uniform(0, 0.1, T))
    alt["low"] = np.minimum(o["open"], c) * (1 - rng.uniform(0, 0.1, T))
    alt["volume"] = rng.uniform(1, 2, T)
    a, b = M.labels(o), M.labels(alt)
    assert a.equals(b)
    assert a.iloc[-2:].isna().all() and not a.iloc[:-2].isna().any()
    op = o["open"].to_numpy()
    assert a.iloc[:-2].astype(int).tolist() == [int(op[t + 2] > op[t + 1]) for t in range(T - 2)]


def test_labels_reject_invalid_ohlcv() -> None:
    o = rs.random_walk_ohlcv(np.random.default_rng(1), 10)
    with pytest.raises(ValueError, match="consecutive"):
        M.labels(o.drop(o.index[4]))
    bad = o.copy()
    bad.iloc[3, bad.columns.get_loc("low")] = bad["high"].iloc[3] * 2
    with pytest.raises(ValueError, match="low"):
        M.labels(bad)
    bad = o.copy()
    bad.iloc[2, bad.columns.get_loc("open")] = -1.0
    with pytest.raises(ValueError, match="open"):
        M.labels(bad)
    with pytest.raises(ValueError, match="UTC"):
        M.labels(o.tz_localize(None))


# ============================================================================ mapping (Req 7, 16.9)


counts = st.tuples(st.integers(0, 2000), st.integers(0, 2000), st.integers(1, 2000), st.integers(1, 2000))


@PROP_FAST
@given(counts, counts)
def test_prop_mapping(a: tuple, b: tuple) -> None:
    out = []
    for n1, n0, e1, e0 in (a, b):
        N1, N0 = n1 + e1, n0 + e0
        if n1 + n0 == 0:
            with pytest.raises(ValueError):
                M._leaf_decision(n1, n0, N1, N0)
            return
        p, code, s = M._leaf_decision(n1, n0, N1, N0)
        assert p == Fraction(n1 * N0, n1 * N0 + n0 * N1)
        assert code == (1 if p > Fraction(1, 2) else -1 if p < Fraction(1, 2) else 0)
        assert (s == 0) == (code == 0)
        q = max(p, 1 - p)
        assert s == (0 if q == Fraction(1, 2) else 1 if q < Fraction(11, 20) else 2 if q < Fraction(3, 5) else 3)
        out.append((q, s))
    (q1, s1), (q2, s2) = out
    if q1 <= q2:
        assert s1 <= s2
    else:
        assert s1 >= s2


def test_strength_edges_inclusive() -> None:
    assert M._leaf_decision(11, 9, 100, 100)[1:] == (1, 2)  # q = 11/20 exactly -> 2
    assert M._leaf_decision(3, 2, 100, 100)[1:] == (1, 3)  # q = 3/5 exactly -> 3
    assert M._leaf_decision(2, 3, 100, 100)[1:] == (-1, 3)
    assert M._leaf_decision(51, 49, 100, 100)[1:] == (1, 1)


# ============================================================================ model (Req 5)


@PROP_FIT
@given(seeds, st.integers(365, 900))
def test_prop_exact_share_matches_predict_proba(seed: int, n: int) -> None:
    Xv, yv, tree = _fit_window(seed, n)
    lf = tree.estimator.apply(Xv)
    proba = tree.estimator.predict_proba(Xv)[:, 1]
    for L in tree.leaf_ids.tolist():
        rows = lf == L
        assert int(rows.sum()) == sum(tree.leaf_counts[L]) >= 60
        assert int(yv[rows].sum()) == tree.leaf_counts[L][0]
        assert np.all(np.abs(proba[rows] - float(tree.leaf_p[L])) <= 1e-12)
    assert tree.N1 == int(yv.sum()) and tree.N0 == n - tree.N1
    assert len(tree.rules) == tree.leaf_ids.size <= 8


def test_fit_tree_rejects_small_or_one_class() -> None:
    X = np.zeros((400, 20), dtype=np.float32)
    d = ms.day_index(400)
    win = (d[0], d[-1])
    with pytest.raises(ValueError, match="min_rows"):
        M.fit_tree(X[:364], np.array([0, 1] * 182, dtype=np.int8), model_id="m", window=win)
    with pytest.raises(ValueError, match="one class"):
        M.fit_tree(X, np.ones(400, dtype=np.int8), model_id="m", window=win)
    with pytest.raises(ValueError, match="float32"):
        M.fit_tree(X.astype(np.float64), np.array([0, 1] * 200, dtype=np.int8), model_id="m", window=win)
    with pytest.raises(ValueError, match="shape"):
        M.fit_tree(X[:, :19], np.array([0, 1] * 200, dtype=np.int8), model_id="m", window=win)


def test_fitted_tree_checks_predict_proba_at_construction() -> None:
    X, y = _example_f_matrix()
    d = ms.day_index(400)
    tree = M.fit_tree(X, y, model_id="ex-f", window=(d[0], d[-1]))
    from dataclasses import replace

    with pytest.raises(RuntimeError, match="predict_proba"):
        replace(tree, leaf_p=MappingProxyType({1: Fraction(1, 2), 2: Fraction(1, 4)}))


# ============================================================================ walk-forward (Req 6, 12, 16.1-16.3)


@PROP_FIT
@given(seeds, lengths)
def test_prop_walk_forward_known_labels_only(seed: int, T: int) -> None:
    X, _, y = _case(seed, T)
    seen: list[np.ndarray] = []

    def record(yw: np.ndarray) -> np.ndarray:
        seen.append(yw.copy())
        return yw

    wf = _wf(X, y, label_transform=record)
    assert len(seen) == len(wf.plan) == len(wf.trees)
    yv = y.to_numpy(dtype=np.int16, na_value=-1)
    for r, yw in zip(wf.plan, seen):
        last_row = yw.size - 1
        for s in range(r.decide_first, r.decide_last + 1):
            assert last_row <= s - 2
        assert yw.tolist() == yv[: yw.size].tolist()  # exactly the window's own rows, in time order
    days = np.flatnonzero(wf.model_index >= 0)
    for s in days.tolist():
        assert wf.plan[wf.model_index[s]].train_last <= s - 2


@PROP_FIT
@given(seeds, lengths, st.floats(0.0, 1.0))
def test_prop_no_lookahead_through_prices(seed: int, T: int, frac: float) -> None:
    X, o, y = _case(seed, T)
    s = min(int(frac * T), T - 1)
    rng = np.random.default_rng(seed ^ 0x5A5A)
    other = rs.random_walk_ohlcv(rng, T, sigma=0.06)
    op = o["open"].to_numpy().copy()
    op[s + 1:] = other["open"].to_numpy()[s + 1:]
    c = other["close"].to_numpy()
    alt = rs.make_ohlcv(np.column_stack([op, np.maximum(op, c) * 1.02, np.minimum(op, c) * 0.98, c]))
    y2 = M.labels(alt)
    a, b = _wf(X, y), _wf(X, y2)
    assert a.codes[: s + 1].tolist() == b.codes[: s + 1].tolist()
    assert a.strength[: s + 1].tolist() == b.strength[: s + 1].tolist()
    assert a.leaf[: s + 1].tolist() == b.leaf[: s + 1].tolist()


@PROP_NULL
@given(seeds, lengths)
def test_prop_determinism(seed: int, T: int) -> None:
    X, _, y = _case(seed, T)
    a, b = _wf(X, y), _wf(X, y)
    for f in ("codes", "strength", "leaf", "model_index"):
        assert getattr(a, f).tolist() == getattr(b, f).tolist()
    assert [r.text for t in a.trees for r in t.rules] == [r.text for t in b.trees for r in t.rules]
    assert json.dumps(a.to_dict(), sort_keys=True) == json.dumps(b.to_dict(), sort_keys=True)
    U = np.array([100_000, 456_789, 917_808])
    n1, s1 = M.null_codes(X, y, U, plan=_plan(X), min_rows=150)
    n2, s2 = M.null_codes(X, y, U, plan=_plan(X), min_rows=150)
    assert n1.tolist() == n2.tolist() and s1.tolist() == s2.tolist()
    # each draw depends only on its numerator (Req 14.5): order and company do not matter
    n3, _ = M.null_codes(X, y, U[::-1].copy(), plan=_plan(X), min_rows=150)
    assert n3[::-1].tolist() == n1.tolist()


_DETERMINISM_SNIPPET = (
    "import sys, hashlib, numpy as np; sys.path.insert(0, 'tests'); import machine_synth as ms; "
    "from astral_autopsy import machine as M; "
    "rng = np.random.default_rng(42); X = ms.synthetic_features(rng, 600); y = M.labels(ms.synthetic_ohlcv(rng, 600)); "
    "plan = M.refit_plan(X.index, first_month='2020-07', min_rows=150); "
    "wf = M.walk_forward(X, y, plan=plan, min_rows=150); "
    "n, s = M.null_codes(X, y, np.array([123456, 654321]), plan=plan, min_rows=150); "
    "h = hashlib.sha256(); h.update(wf.codes.tobytes()); h.update(wf.strength.tobytes()); h.update(wf.leaf.tobytes()); "
    "h.update(''.join(r.text for t in wf.trees for r in t.rules).encode()); h.update(n.tobytes()); h.update(s.tobytes()); "
    "print(h.hexdigest())"
)


@pytest.mark.slow  # spawns a fresh interpreter
def test_determinism_across_processes() -> None:
    ns: dict = {}
    exec(_DETERMINISM_SNIPPET.replace("print(h.hexdigest())", "out = h.hexdigest()"), ns)  # noqa: S102
    proc = subprocess.run([sys.executable, "-c", _DETERMINISM_SNIPPET], cwd=REPO, capture_output=True, text=True,
                          check=True, timeout=120)
    assert proc.stdout.strip() == ns["out"]


def test_walk_forward_flat_before_first_model_month() -> None:
    X, _, y = _case(5, 500)
    wf = _wf(X, y)
    k = SHORT_FIRST_DECISION
    assert (wf.codes[:k] == 0).all() and (wf.strength[:k] == 0).all()
    assert (wf.leaf[:k] == -1).all() and (wf.model_index[:k] == -1).all()
    assert (wf.model_index[k:] >= 0).all() and (wf.leaf[k:] >= 0).all()
    assert [t.model_id for t in wf.trees] == [p.model_id for p in wf.plan]
    assert wf.trees[0].model_id == "wf-2020-07" and wf.trees[0].n_train == k - 1
    assert wf.codes.dtype == np.int8 and wf.strength.dtype == np.int8 and len(wf.codes) == 500
    assert not wf.codes.flags.writeable
    assert ((wf.codes == 0) == (wf.strength == 0)).all()


def test_walk_forward_rejects_missing_label_in_window() -> None:
    X, _, y = _case(6, 420)
    y2 = y.copy()
    y2.iloc[10] = pd.NA
    with pytest.raises(ValueError, match="missing Label at row 10"):
        _wf(X, y2)


def test_walk_forward_rejects_plan_that_sees_unknown_labels() -> None:
    X, _, y = _case(6, 420)
    r = _plan(X)[0]
    from dataclasses import replace

    bad = (replace(r, train_last=r.decide_first - 1, n_train=r.decide_first),)
    with pytest.raises(ValueError, match="after Day"):
        M.walk_forward(X, y, plan=bad, min_rows=150)


def test_refit_plan_validation() -> None:
    with pytest.raises(ValueError, match="min_rows"):
        M.refit_plan(ms.day_index(500), first_month="2020-03")
    with pytest.raises(ValueError, match="YYYY-MM"):
        M.refit_plan(ms.day_index(500), first_month="2020-7")
    assert M.refit_plan(ms.day_index(200)) == ()  # the span ends before the first Model month


def test_walk_forward_continues_past_a_period_end() -> None:
    """Req 12.1 (amended): the same procedure continues past a Period end with no other change.

    Synthetic random data on a calendar 2016-01-01..2020-06-30 whose "period end" 2019-12-31 stands in
    for DEV_END, so that no Test-period date is involved anywhere.
    """
    long_days = pd.date_range("2016-01-01", "2020-06-30", freq="D")
    T_long = len(long_days)
    T_short = len(pd.date_range("2016-01-01", "2019-12-31", freq="D"))
    rng = np.random.default_rng(11)
    X = ms.synthetic_features(rng, T_long, start="2016-01-01")
    o = ms.synthetic_ohlcv(rng, T_long, start="2016-01-01")
    y_long, y_short = M.labels(o), M.labels(o.iloc[:T_short])
    X_short = X.iloc[:T_short]
    plan_long = M.refit_plan(X.index, first_month="2017-01")
    plan_short = M.refit_plan(X_short.index, first_month="2017-01")
    assert len(plan_long) == len(plan_short) + 6 and plan_long[: len(plan_short)] == plan_short
    a = M.walk_forward(X_short, y_short, plan=plan_short)
    b = M.walk_forward(X, y_long, plan=plan_long)
    for f in ("codes", "strength", "leaf", "model_index"):
        assert getattr(b, f)[:T_short].tolist() == getattr(a, f).tolist()
    after = {r.model_id: r for r in plan_long}["wf-2020-03"]
    assert str(X.index[after.train_last].date()) == "2020-02-28"  # trains on rows after the period end
    assert after.train_last > T_short - 1
    assert (b.model_index[T_short:] >= len(plan_short)).all()
    U = np.array([200_000, 700_000])
    na, _ = M.null_codes(X_short, y_short, U, plan=plan_short)
    nb, _ = M.null_codes(X, y_long, U, plan=plan_long)
    assert nb[:, :T_short].tolist() == na.tolist()


@PROP_NULL
@given(seeds, lengths)
def test_inputs_not_mutated(seed: int, T: int) -> None:
    X, o, y = _case(seed, T)
    snap = (X.copy(deep=True), o.copy(deep=True), y.copy(deep=True))
    M.labels(o)
    wf = _wf(X, y)
    M.null_codes(X, y, np.array([300_000]), plan=_plan(X), min_rows=150)
    M.to_signal(wf, X.index)
    M.in_sample(X, y, min_rows=150)
    pd.testing.assert_frame_equal(X, snap[0])
    pd.testing.assert_frame_equal(o, snap[1])
    pd.testing.assert_series_equal(y, snap[2])


# ============================================================================ Signal (Req 8)


def test_to_signal_and_engine() -> None:
    X, o, y = _case(8, 500)
    wf = _wf(X, y)
    sig = M.to_signal(wf, X.index)
    fr = sig.to_positions_frame()
    assert sig.rule_id == "machine" and set(fr["rule_id"]) == {"machine"}
    assert fr["position"].iloc[:SHORT_FIRST_DECISION].eq("FLAT").all()
    assert fr["reason_event_id"].iloc[:SHORT_FIRST_DECISION].isna().all()
    exp = [{1: "LONG", 0: "FLAT", -1: "SHORT"}[int(c)] for c in wf.codes]
    assert fr["position"].tolist() == exp
    rid = fr["reason_event_id"].iloc[SHORT_FIRST_DECISION]
    assert rid == f"machine_leaf:wf-2020-07:{int(wf.leaf[SHORT_FIRST_DECISION])}"
    with pytest.raises(ValueError):
        sky.parse_event_id(rid)
    assert "SHORT" in set(fr["position"]) or "LONG" in set(fr["position"])
    f = rs.make_funding(o.index, np.full(500, 0.0001))
    for cfg in (EngineConfig(mode="futures"), EngineConfig(mode="spot")):
        res = engine.run(o, fr, f, cfg)
        assert len(res.returns) == 499
        assert R.position_codes(fr, "futures").tolist() == wf.codes.tolist()
    with pytest.raises(ValueError):
        M.to_signal(wf, X.index[:-1])


# ============================================================================ Horoscope (Req 9, 16.7, 16.8)


@PROP_FIT
@given(seeds, lengths)
def test_prop_rules_match_model(seed: int, T: int) -> None:
    X, _, y = _case(seed, T)
    wf = _wf(X, y)
    Xv = np.ascontiguousarray(X.to_numpy(np.float32))
    for i, (tree, r) in enumerate(zip(wf.trees, wf.plan)):
        rows = np.concatenate([np.arange(r.n_train), np.arange(r.decide_first, r.decide_last + 1)])
        sub = Xv[rows]
        hits = np.stack([rule.matches(sub) for rule in tree.rules])
        assert (hits.sum(axis=0) == 1).all()
        which = hits.argmax(axis=0)
        lf = tree.estimator.apply(sub)
        for k, rule in enumerate(tree.rules):
            sel = which == k
            assert (lf[sel] == rule.leaf).all()
            assert rule.position == M.POSITION_OF_CODE[tree.leaf_code[rule.leaf]]
            assert rule.strength == tree.leaf_strength[rule.leaf]
        dec = slice(r.decide_first, r.decide_last + 1)
        assert wf.leaf[dec].tolist() == lf[r.n_train:].tolist()
        assert wf.codes[dec].tolist() == [tree.leaf_code[int(x)] for x in lf[r.n_train:]]
        assert wf.strength[dec].tolist() == [tree.leaf_strength[int(x)] for x in lf[r.n_train:]]


def _groups(bounds) -> list[str]:
    out: list[str] = []
    for f in M.FEATURE_NAMES:
        if f in bounds:
            g = "elongation" if f in ("moon_elong_sin", "moon_elong_cos") else f
            if g not in out:
                out.append(g)
    return out


@PROP_FIT
@given(seeds, st.integers(365, 900))
def test_prop_text_follows_bounds(seed: int, n: int) -> None:
    from dataclasses import replace

    _, _, tree = _fit_window(seed, n)
    for rule in tree.rules:
        assert M.render_rule(rule) == rule.text
        twin = replace(rule, model_id="other", leaf=999, conditions=(), p_up=Fraction(1, 3), text="")
        assert M.render_rule(twin) == rule.text
        parts = M._render_parts(rule.bounds)
        assert [g for g, _ in parts] == _groups(rule.bounds)
        pos = [rule.text.find(t) for _, t in parts]
        assert all(p >= 0 for p in pos) and pos == sorted(pos)
        assert rule.text.endswith(f"(strength {rule.strength}; fired on {rule.n1 + rule.n0} training days: "
                                  f"{rule.n1} up, {rule.n0} not up)")
        assert len(rule.conditions) <= 3
        for f, (lo, hi) in rule.bounds.items():
            gt = [c.threshold for c in rule.conditions if c.feature == f and c.op == ">"]
            le = [c.threshold for c in rule.conditions if c.feature == f and c.op == "<="]
            assert lo == (max(gt) if gt else None) and hi == (min(le) if le else None)
        low = rule.text.lower()
        for word in ("predict", "will ", "profit", "guarantee"):
            assert word not in low


def _rule(bounds: dict, position: str = "LONG", strength: int = 1, n1: int = 70, n0: int = 60) -> M.LearnedRule:
    return M.LearnedRule("m", 3, (), MappingProxyType(bounds), position, strength, n1, n0, Fraction(1, 2), "")


TAIL = "(strength 1; fired on 130 training days: 70 up, 60 not up)"


@pytest.mark.parametrize("bounds, words", [
    ({"retro_mars": (0.5, None)}, "Mars is retrograde"),
    ({"retro_mercury": (None, 0.5)}, "Mercury is direct"),
    ({"asp_jupiter_venus_soft": (None, 0.5)}, "Jupiter and Venus are not in a soft aspect"),
    ({"asp_mars_saturn_hard": (0.5, None)}, "Mars and Saturn are in a hard aspect (square or opposition, within 3°)"),
    ({"asp_jupiter_saturn_conj": (0.5, None)}, "Jupiter and Saturn are conjunct (within 3°)"),
    ({"asp_jupiter_saturn_conj": (None, 0.5)}, "Jupiter and Saturn are not conjunct"),
    ({"moon_sign": (None, 3.5)}, "the Moon is in a sign from Aries to Cancer"),
    ({"moon_sign": (3.5, 4.5)}, "the Moon is in Leo"),
    ({"moon_sign": (8.5, None)}, "the Moon is in Capricorn, Aquarius or Pisces"),
    ({"sun_sign": (0.5, 1.5)}, "the Sun is in Taurus (that is, the calendar season from late April to late May)"),
    ({"sun_sign": (None, 1.5)},
     "the Sun is in Aries or Taurus (that is, the calendar season from late March to late May)"),
    ({"sun_sign": (8.5, 9.5)},
     "the Sun is in Capricorn (that is, the calendar season from late December to late January)"),
    ({"moon_elong_sin": (0.001, None)}, "the Moon is waxing"),
    ({"moon_elong_sin": (None, -0.001)}, "the Moon is waning"),
    ({"moon_elong_cos": (0.002, None)}, "the Moon is in the new-moon half of its cycle"),
    ({"moon_elong_cos": (None, 0.0)}, "the Moon is in the full-moon half of its cycle"),
    ({"moon_elong_sin": (0.4, None), "moon_elong_cos": (None, 0.9)},
     "the Moon's elongation runs from 25.8° to 156.4° (waxing crescent to waxing gibbous)"),
    ({"moon_elong_cos": (0.5, None)}, "the Moon's elongation runs from 300.0° to 60.0° (waning crescent to waxing crescent)"),
    ({"days_since_lunar_eclipse": (None, 12.5)}, "the last lunar eclipse was at most 12.5 days ago"),
    ({"days_since_lunar_eclipse": (12.46, 40.0)}, "the last lunar eclipse was more than 12.5 and at most 40.0 days ago"),
    ({"days_to_lunar_eclipse": (40.0, None)}, "a lunar eclipse is more than 40.0 days away"),
])
def test_render_templates(bounds: dict, words: str) -> None:
    assert M.render_rule(_rule(bounds)) == f"When {words}, the Machine goes LONG {TAIL}"


def test_render_joins_groups_in_feature_order() -> None:
    bounds = {"moon_elong_sin": (None, -0.001), "sun_sign": (3.5, 4.5), "retro_mars": (0.5, None)}
    text = M.render_rule(_rule(bounds, position="SHORT", strength=2, n1=41, n0=63))
    assert text == ("When the Moon is waning, the Sun is in Leo (that is, the calendar season from late July to "
                    "late August) and Mars is retrograde, the Machine goes SHORT (strength 2; fired on 104 training "
                    "days: 41 up, 63 not up)")
    assert M.render_rule(_rule({}, position="FLAT", strength=0)).startswith("Whatever the sky, the Machine stays FLAT")
    two = M.render_rule(_rule({"retro_venus": (0.5, None), "days_to_lunar_eclipse": (None, 3.0)}))
    assert two.startswith("When Venus is retrograde and a lunar eclipse is at most 3.0 days away, the Machine")


def test_learned_rule_to_dict_is_plain() -> None:
    X, _, y = _case(2, 600)
    wf = _wf(X, y)
    d = wf.to_dict()
    text = json.dumps(d, allow_nan=False, sort_keys=True)
    assert json.loads(text) == d
    rule = d["models"][0]["rules"][0]
    assert set(rule) >= {"model_id", "leaf", "conditions", "bounds", "position", "strength", "n1", "n0", "p_up",
                         "p_up_float", "probability_label", "text", "decision_days", "training_days"}
    assert rule["probability_label"] == "class_balanced_leaf_share"
    num, den = map(int, rule["p_up"].split("/"))
    assert rule["p_up_float"] == num / den
    for m, p in zip(d["models"], wf.plan):
        assert sum(r["decision_days"] for r in m["rules"]) == p.decide_last - p.decide_first + 1
        assert m["structure"]["nodes"][0]["node"] == 0
        assert m["window_utc"][0] == "2020-01-01T00:00:00Z"
    assert d["model_id"][:SHORT_FIRST_DECISION] == [None] * SHORT_FIRST_DECISION


# ============================================================================ the Chance null (Req 10, 16.4, 16.5, 16.10)


@PROP_FAST
@given(st.integers(365, 5000), st.integers(M.ROTATION_U_MIN, M.ROTATION_U_MAX), seeds)
def test_prop_rotation_keeps_class_balance(n: int, u: int, seed: int) -> None:
    y = np.random.default_rng(seed).integers(0, 2, n).astype(np.int8)
    k = M.rotation_offset(u, n)
    assert 30 <= k <= n - 30
    out = M.rotate_window_labels(y, u)
    assert int(out.sum()) == int(y.sum()) and out.size == n
    assert out.tolist() == np.roll(y, k).tolist()


@PROP_NULL
@given(seeds, lengths, st.integers(M.ROTATION_U_MIN, M.ROTATION_U_MAX))
def test_prop_rotation_stays_in_window(seed: int, T: int, u: int) -> None:
    X, _, y = _case(seed, T)
    windows: list[int] = []

    def tf(yw: np.ndarray) -> np.ndarray:
        idx = M.rotate_window_labels(np.arange(yw.size), u)  # rotate row indices instead of labels
        assert sorted(idx.tolist()) == list(range(yw.size))
        windows.append(yw.size)
        return M.rotate_window_labels(yw, u)

    wf = _wf(X, y, label_transform=tf)
    assert windows == [r.n_train for r in wf.plan]
    nc, ns_ = M.null_codes(X, y, np.array([u]), plan=_plan(X), min_rows=150)
    assert nc[0].tolist() == wf.codes.tolist() and ns_[0].tolist() == wf.strength.tolist()


def test_rotation_numerators_seeded() -> None:
    key = "machine|machine|BTCUSDT|futures|1|dev|direction"
    U = M.rotation_numerators(np.random.default_rng(R.test_seed_sequence(key)), 1000)
    assert U.dtype == np.int64 and U.size == 1000 and len(set(U.tolist())) == 1000
    assert U.min() >= M.ROTATION_U_MIN and U.max() <= M.ROTATION_U_MAX
    ref = np.random.default_rng(R.test_seed_sequence(key)).choice(
        np.arange(M.ROTATION_U_MIN, M.ROTATION_U_MAX + 1), size=1000, replace=False)
    assert U.tolist() == ref.tolist()
    other = M.rotation_numerators(np.random.default_rng(R.test_seed_sequence(key.replace("BTC", "ETH"))), 1000)
    assert other.tolist() != U.tolist()
    with pytest.raises(ValueError):
        M.rotation_numerators(np.random.default_rng(1), 0)
    with pytest.raises(ValueError):
        M.rotation_numerators(None, 10)  # type: ignore[arg-type]


def test_rotation_validation() -> None:
    with pytest.raises(ValueError, match="u "):
        M.rotate_window_labels(np.zeros(400, np.int8), 0)
    with pytest.raises(ValueError, match="u "):
        M.rotate_window_labels(np.zeros(400, np.int8), M.ROTATION_U_MAX + 1)
    with pytest.raises(RuntimeError, match="outside"):
        M._check_offset(29, 365)
    with pytest.raises(RuntimeError, match="outside"):
        M._check_offset(336, 365)
    M._check_offset(30, 365)
    M._check_offset(5, 100)  # windows below MIN_TRAIN_ROWS exist only in short synthetic tests
    X, _, y = _case(1, 420)
    with pytest.raises(ValueError, match="numerators"):
        M.null_codes(X, y, np.array([1]), plan=_plan(X), min_rows=150)


@PROP_NULL
@given(seeds, lengths)
def test_prop_identity_null_equals_real(seed: int, T: int) -> None:
    X, o, y = _case(seed, T)
    wf = _wf(X, y)
    ident, ident_s = M._null_codes_with(X, y, [lambda yw: yw], plan=_plan(X), min_rows=150)
    assert ident[0].tolist() == wf.codes.tolist() and ident_s[0].tolist() == wf.strength.tolist()
    f = rs.make_funding(o.index, np.random.default_rng(seed).normal(0.0003, 0.0002, T))
    cfg = EngineConfig(mode="futures")
    mkt = engine.prepare_market(o, f, cfg)
    null_fn = R.label_shuffle_null(X, y, real_codes=wf.codes, plan=_plan(X), min_rows=150)
    v = R.evaluate_rule(oracle="machine", rule_id="machine", asset="BTCUSDT", positions=M.to_signal(wf, X.index),
                        ohlcv=o, funding=f, cfg=cfg, period="dev", null_fn=null_fn, n_null=3)
    assert R.sharpe(engine.returns_fast(mkt, ident, cfg))[0] == v.dev["sharpe"]
    assert v.null.method == "label_shuffle" and v.n_null == 3


def test_null_codes_flat_before_first_month_and_shapes() -> None:
    X, _, y = _case(9, 500)
    U = np.array([100_000, 400_000, 800_000])
    c, s = M.null_codes(X, y, U, plan=_plan(X), min_rows=150)
    assert c.shape == s.shape == (3, 500) and c.dtype == s.dtype == np.int8
    assert (c[:, :SHORT_FIRST_DECISION] == 0).all() and (s[:, :SHORT_FIRST_DECISION] == 0).all()
    assert ((c == 0) == (s == 0)).all()


# ============================================================================ in-sample display (Req 12.3, 13)


def test_in_sample_and_final_model() -> None:
    X, o, y = _case(4, 500)
    fm = M.final_model(X, y, min_rows=150)
    assert fm.model_id == "final-dev" and fm.n_train == 498
    assert fm.window == (X.index[0], X.index[497])
    ins = M.in_sample(X, y, min_rows=150)
    assert ins.label == "in_sample" and ins.signal.rule_id == "machine-in-sample"
    assert M.to_signal(ins, X.index).rule_id == "machine-in-sample"
    fr = ins.signal.to_positions_frame()
    assert fr["reason_event_id"].str.startswith("machine_leaf:final-dev:").all()
    Xv = np.ascontiguousarray(X.to_numpy(np.float32))
    assert ins.codes.tolist() == fm.code_lut[fm.estimator.apply(Xv)].tolist()
    assert ins.structure["model_id"] == "final-dev" and ins.structure["max_depth"] <= 3
    d = ins.to_dict()
    assert json.loads(json.dumps(d, allow_nan=False)) == d
    flat_keys: set[str] = set()

    def keys(obj):
        if isinstance(obj, dict):
            for k, v in obj.items():
                flat_keys.add(k)
                keys(v)
        elif isinstance(obj, list):
            for v in obj:
                keys(v)

    keys(d)
    assert not flat_keys & {"test_key", "p", "p_value", "null", "verdict", "holm_pass", "alive", "sharpe"}
    assert d["label"] == "in_sample"
    engine.run(o, fr, rs.make_funding(o.index, np.zeros(500)), EngineConfig(mode="futures"))
    y_bad = y.copy()
    y_bad.iloc[5] = pd.NA
    with pytest.raises(ValueError, match="prefix"):
        M.final_model(X, y_bad, min_rows=150)


# ============================================================================ feature validation (no ephemeris)


def _eclipse(ts: datetime) -> sky.SkyEvent:
    bodies = ("moon", "sun")
    return sky.SkyEvent(sky.make_event_id("lunar_eclipse", "total", bodies, ts), ts, "lunar_eclipse", "total",
                        bodies, 180.0, 0.0, {})


def test_sky_features_validation() -> None:
    days = pd.date_range("2020-03-01", periods=10, freq="D", tz="UTC")
    ev = [_eclipse(datetime(2020, 1, 10, 19, 10, tzinfo=UTC)), _eclipse(datetime(2020, 6, 5, 19, 25, tzinfo=UTC))]
    with pytest.raises(ValueError, match="UTC"):
        M.sky_features(None, days.tz_localize(None), ev)
    with pytest.raises(ValueError, match="consecutive"):
        M.sky_features(None, days.delete(3), ev)
    with pytest.raises(ValueError, match="Day start"):
        M.sky_features(None, days + pd.Timedelta(hours=1), ev)
    with pytest.raises(ValueError, match="at or before the first"):
        M.sky_features(None, days, ev[1:])
    with pytest.raises(ValueError, match="after the last"):
        M.sky_features(None, days, ev[:1])
    with pytest.raises(ValueError, match="no events"):
        M.sky_features(None, days, [])


def test_angle_helpers_match_sky() -> None:
    vals = [-0.0, 0.0, 360.0, 360 - 1e-13, -1e-17, -1e-300, 180.0, -180.0, 540.0, -540.0, 359.9999999999999,
            720.0, 1e-300, -359.99999999999994, 179.99999999999997]
    for v in vals:
        a, b = float(M._norm360(v)), sky._norm360(v)
        assert a == b and math.copysign(1, a) == math.copysign(1, b), v
        a, b = float(M._wrap180(v)), sky._wrap180(v)
        assert a == b and math.copysign(1, a) == math.copysign(1, b), v
    arr = np.linspace(-1000, 1000, 2001)
    assert np.array_equal(M._norm360(arr), sky._norm360(arr)) and np.array_equal(M._wrap180(arr), sky._wrap180(arr))


# ============================================================================ features against the sky (ephemeris)

EV_START, EV_END = datetime(2018, 12, 1, tzinfo=UTC), datetime(2022, 7, 1, tzinfo=UTC)
DAYS_2020_21 = pd.date_range("2020-01-01", "2021-12-31", freq="D", tz="UTC", name="ts_utc").as_unit("ns")


@pytest.fixture(scope="module")
def sky_events(ephemeris):
    return sky.detect(ephemeris, EV_START, EV_END)


@pytest.fixture(scope="module")
def X2(ephemeris, sky_events) -> pd.DataFrame:
    return M.sky_features(ephemeris, DAYS_2020_21, sky_events)


def _tau(day: pd.Timestamp) -> datetime:
    return (day + pd.Timedelta(days=1)).to_pydatetime()


def _row(X: pd.DataFrame, day: str) -> pd.Series:
    return X.loc[pd.Timestamp(day, tz="UTC")]


def test_features_shape_and_domains(X2: pd.DataFrame) -> None:
    assert tuple(X2.columns) == M.FEATURE_NAMES and X2.index.equals(DAYS_2020_21) and X2.index.name == "ts_utc"
    assert all(X2[c].dtype == np.float32 for c in X2.columns)
    assert np.isfinite(X2.to_numpy()).all()
    for c in ("moon_sign", "sun_sign"):
        assert set(X2[c].unique().tolist()) <= set(map(float, range(12)))
    for c in M.FEATURE_NAMES[4:18]:
        assert set(X2[c].unique().tolist()) <= {0.0, 1.0}
    assert (X2["days_since_lunar_eclipse"] >= 0).all() and (X2["days_to_lunar_eclipse"] > 0).all()


def test_reality_2020_sky_facts(X2: pd.DataFrame) -> None:
    """Published 2020 facts (standard almanacs, quoted from memory, not re-checked online)."""
    facts = [
        ("2020-03-01", "retro_mercury", 1), ("2020-03-20", "retro_mercury", 0),
        ("2020-06-01", "retro_venus", 1), ("2020-07-15", "retro_venus", 0),
        ("2020-10-15", "retro_mars", 1), ("2020-12-15", "retro_mars", 0),
        ("2020-07-15", "retro_jupiter", 1), ("2020-10-15", "retro_jupiter", 0),
        ("2020-07-15", "retro_saturn", 1), ("2020-10-15", "retro_saturn", 0),
        ("2020-12-21", "asp_jupiter_saturn_conj", 1),
        ("2020-04-01", "sun_sign", 0), ("2020-03-10", "sun_sign", 11),
    ]
    for day, feature, value in facts:
        assert float(_row(X2, day)[feature]) == value, (day, feature)
    r = _row(X2, "2020-01-10")
    assert float(r["days_since_lunar_eclipse"]) < 1.0
    e = math.degrees(math.atan2(float(r["moon_elong_sin"]), float(r["moon_elong_cos"]))) % 360
    assert abs(e - 180.0) < 10.0


def test_sun_sign_season_text_matches_ephemeris(X2: pd.DataFrame) -> None:
    """Each "late <month> to late <next month>" season holds on the 10th and the 28th of every month."""
    for year in (2020, 2021):
        for month in range(1, 13):
            name = M._MONTHS[month - 1]
            s10 = int(_row(X2, f"{year}-{month:02d}-10")["sun_sign"])
            s28 = int(_row(X2, f"{year}-{month:02d}-28")["sun_sign"])
            assert M.SUN_SIGN_SEASONS[s10].endswith(f"to late {name}"), (year, month)
            assert M.SUN_SIGN_SEASONS[s28].startswith(f"late {name} "), (year, month)


day_ranges = st.tuples(st.integers(0, len(DAYS_2020_21) - 5), st.integers(1, 5))


@PROP_EPH
@given(day_ranges)
def test_prop_moon_elongation(ephemeris, X2: pd.DataFrame, rng_: tuple[int, int]) -> None:
    start, n = rng_
    for i in range(start, start + n):
        s, c = float(X2["moon_elong_sin"].iloc[i]), float(X2["moon_elong_cos"].iloc[i])
        ang = math.degrees(math.atan2(s, c)) % 360.0
        ref = sky.moon_phase_angle(ephemeris, _tau(X2.index[i]))
        assert _circ(ang, ref) <= 0.01
        assert abs(s * s + c * c - 1.0) <= 1e-6


@PROP_EPH
@given(day_ranges)
def test_prop_retrograde_matches_sky(ephemeris, X2: pd.DataFrame, sky_events, rng_: tuple[int, int]) -> None:
    stations = [e.ts_utc for e in sky_events if e.kind == "mercury_retrograde"]
    start, n = rng_
    h = timedelta(hours=1)
    for i in range(start, start + n):
        tau = _tau(X2.index[i])
        for b in M.RETRO_BODIES:
            d = sky._wrap180(sky.ecliptic_longitude(ephemeris, b, tau + h) - sky.ecliptic_longitude(ephemeris, b, tau - h))
            assert float(X2[f"retro_{b}"].iloc[i]) == float(d < 0.0), (X2.index[i], b)
        if all(abs((tau - s).total_seconds()) > 600 for s in stations):
            assert float(X2["retro_mercury"].iloc[i]) == float(sky.is_retrograde(ephemeris, tau))


@PROP_EPH
@given(day_ranges)
def test_prop_aspects_and_signs_match_scalar(ephemeris, X2: pd.DataFrame, rng_: tuple[int, int]) -> None:
    start, n = rng_
    for i in range(start, start + n):
        tau = _tau(X2.index[i])
        lon = {b: sky.ecliptic_longitude(ephemeris, b, tau) for b in ("sun", "moon", "venus", "mars", "jupiter", "saturn")}
        for a, b in sky.DEFAULT_PAIRS:
            for g, angles in M.ASPECT_GROUPS.items():
                exp = any(sky.aspect_orb(lon[a], lon[b], ang) <= sky.DEFAULT_ORB_DEG for ang in angles)
                assert float(X2[f"asp_{a}_{b}_{g}"].iloc[i]) == float(exp), (X2.index[i], a, b, g)
        assert float(X2["moon_sign"].iloc[i]) == min(math.floor(lon["moon"] / 30.0), 11)
        assert float(X2["sun_sign"].iloc[i]) == min(math.floor(lon["sun"] / 30.0), 11)


@PROP_SPAN
@given(st.integers(0, len(DAYS_2020_21) - 91), st.integers(1, 90), st.integers(0, 89), st.integers(1, 90))
def test_prop_feature_span_independence(ephemeris, X2: pd.DataFrame, sky_events, s1: int, n1: int, off: int,
                                        n2: int) -> None:
    s2 = min(s1 + min(off, n1 - 1), len(DAYS_2020_21) - n2)
    a = M.sky_features(ephemeris, DAYS_2020_21[s1:s1 + n1], sky_events)
    b = M.sky_features(ephemeris, DAYS_2020_21[s2:s2 + n2], sky_events)
    shared = a.index.intersection(b.index)
    assert len(shared) >= 1
    for other in (b, X2):
        common = a.index.intersection(other.index)
        assert np.array_equal(a.loc[common].to_numpy().view(np.uint32), other.loc[common].to_numpy().view(np.uint32))


def test_features_identical_for_any_market(ephemeris, X2: pd.DataFrame, sky_events) -> None:
    import inspect

    params = inspect.signature(M.sky_features).parameters
    assert list(params) == ["ephemeris", "days", "events"]
    again = M.sky_features(ephemeris, DAYS_2020_21[:31], sky_events)
    assert np.array_equal(again.to_numpy(), X2.iloc[:31].to_numpy())


# ============================================================================ purity and boundaries (Req 2.4, 14, 16.6)


def _module_tree() -> ast.Module:
    return ast.parse(MACHINE_SRC.read_text(encoding="utf-8"))


def test_machine_imports_only_allowed_modules() -> None:
    stdlib = {"__future__", "math", "collections", "dataclasses", "datetime", "fractions", "types", "typing"}
    for node in ast.walk(_module_tree()):
        if isinstance(node, ast.Import):
            for a in node.names:
                assert a.name.split(".")[0] in stdlib | {"numpy", "pandas", "sklearn"}, a.name
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            if mod == "astral_autopsy":
                assert {a.name for a in node.names} <= {"sky", "rules", "market"}, mod
            else:
                assert mod.split(".")[0] in stdlib | {"numpy", "pandas", "sklearn"}, mod


def test_machine_module_has_no_io_clock_or_keys() -> None:
    bad = []
    for node in ast.walk(_module_tree()):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in {
                "open", "print", "eval", "exec", "input", "__import__"}:
            bad.append(node.func.id)
        if isinstance(node, ast.Attribute):
            chain, cur = [], node
            while isinstance(cur, ast.Attribute):
                chain.append(cur.attr)
                cur = cur.value
            if isinstance(cur, ast.Name):
                chain.append(cur.id)
            dotted = ".".join(reversed(chain))
            for f in ("datetime.now", "datetime.utcnow", "time.time", "random.seed", "os.environ", "write_text",
                      "write_bytes", "read_text", "read_bytes", "default_rng", "Path"):
                if dotted.endswith(f):
                    bad.append(dotted)
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            low = node.value.lower()
            for s in ("api_key", "apikey", "secret", "/order", "/account", "unseal_test", "http://", "https://"):
                if s in low:
                    bad.append(s)
        if isinstance(node, ast.keyword) and node.arg in {"unseal_test", "n_jobs"}:
            bad.append(node.arg)
    assert bad == []
    text = MACHINE_SRC.read_text(encoding="utf-8")
    for word in ("import random", "logging", "socket", "urllib", "requests", "sky_ephemeris", "load_ohlcv",
                 "load_funding"):
        assert word not in text, word


_FEATURE_FUNCS = {"sky_features", "_year_block", "_eclipse_seconds", "_event_span", "_norm360", "_wrap180",
                  "_check_days"}


def test_sky_features_reference_no_market_data() -> None:
    funcs = {n.name: n for n in _module_tree().body if isinstance(n, ast.FunctionDef)}
    assert _FEATURE_FUNCS <= set(funcs)
    forbidden = {"open", "high", "low", "close", "market", "ohlcv", "labels", "volume"}
    for name in _FEATURE_FUNCS:
        fn = funcs[name]
        body = fn.body[1:] if (fn.body and isinstance(fn.body[0], ast.Expr)
                               and isinstance(fn.body[0].value, ast.Constant)) else fn.body
        for stmt in body:
            for node in ast.walk(stmt):
                if isinstance(node, ast.Name):
                    assert node.id not in forbidden, (name, node.id)
                elif isinstance(node, ast.Attribute):
                    assert node.attr not in forbidden, (name, node.attr)
                elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                    assert node.value not in forbidden, (name, node.value)
        assert [a.arg for a in fn.args.args if a.arg in forbidden] == []


def test_only_machine_imports_sklearn() -> None:
    src = REPO / "src" / "astral_autopsy"
    for path in sorted(src.glob("*.py")):
        if path.name == "machine.py":
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                assert not any(a.name.split(".")[0] == "sklearn" for a in node.names), path.name
            elif isinstance(node, ast.ImportFrom):
                assert (node.module or "").split(".")[0] != "sklearn", path.name


def test_machine_never_unseals_and_book_keys_stay_out_of_the_family() -> None:
    assert "unseal_test" not in MACHINE_SRC.read_text(encoding="utf-8")
    assert len(R.DEFAULT_FAMILY) == 12
    assert not any(k.startswith("book|") or "prophecy" in k for k in R.DEFAULT_FAMILY)
    assert [k for k in R.DEFAULT_FAMILY if k.startswith("machine|")] == [
        "machine|machine|BTCUSDT|futures|1|dev|direction", "machine|machine|ETHUSDT|futures|1|dev|direction"]


# ============================================================================ integration (Req 18.4)


def _cache_ready() -> bool:
    return (REPO / "data" / "cache").is_dir()


@pytest.mark.integration
@pytest.mark.skipif(not _cache_ready(), reason="data/cache/ is missing")
def test_integration_dev_walk_forward_structure(ephemeris) -> None:
    """Structure only: no Sharpe, accuracy, p-value or position count is printed or asserted."""
    from astral_autopsy import market

    t0, t1 = market.DEV_START, market.DEV_END
    o = market.load_ohlcv("BTCUSDT", t0, t1)
    f = market.daily_funding(market.load_funding("BTCUSDT", t0, t1), t0, t1)
    days = R.dev_days()
    margin = timedelta(days=M.ECLIPSE_MARGIN_DAYS)
    events = sky.detect(ephemeris, t0 + timedelta(days=1) - margin, t1 + margin)  # tau_first - 400 d, tau_last + 400 d
    X = M.sky_features(ephemeris, days, events)
    y = M.labels(o)
    assert int(y.isna().sum()) == 2 and y.iloc[-2:].isna().all()
    wf = M.walk_forward(X, y)
    assert len(wf.trees) == 36 and wf.trees[0].model_id == "wf-2021-01" and wf.trees[-1].model_id == "wf-2023-12"
    assert (wf.codes[:366] == 0).all() and (wf.model_index[:366] == -1).all() and (wf.model_index[366:] >= 0).all()
    Xv = np.ascontiguousarray(X.to_numpy(np.float32))
    for tree, r in zip(wf.trees, wf.plan):
        rows = Xv[np.r_[0:r.n_train, r.decide_first:r.decide_last + 1]]
        hits = np.stack([rule.matches(rows) for rule in tree.rules])
        assert (hits.sum(axis=0) == 1).all()
        lf = tree.estimator.apply(rows)
        assert all((lf[hits[k]] == rule.leaf).all() for k, rule in enumerate(tree.rules))
    sig = M.to_signal(wf, days)
    cfg = EngineConfig(mode="futures")
    mkt = engine.prepare_market(o, f, cfg)
    key = "machine|machine|BTCUSDT|futures|1|dev|direction"
    null = R.label_shuffle_null(X, y, real_codes=wf.codes)(R.position_codes(sig.frame, "futures"), mkt, cfg, key,
                                                           n_null=20)
    assert null.method == "label_shuffle" and null.n_null == 20 and null.cloud_codes.shape == (20, len(days))
    assert dict(null.details)["scheme"] == "window_rotation"


# ============================================================================ calibration (Req 19)
# Fixed before the first run and never tuned on its outcome. Simplified return model (no engine):
# the decision of Day t earns g_t (the synthetic O_{t+2}/O_{t+1} - 1); y_t = [g_t > 0].

CAL_SEED = 20261202
CAL_MACHINES = 200
CAL_NULL = 99
CAL_T = 600
CAL_MIN_ROWS = 240
CAL_STEP = 60
CAL_REGIME_DRIFT = 0.003
CAL_REGIME_SD = 0.02


def _cal_plan(days: pd.DatetimeIndex) -> tuple[M.RefitPlan, ...]:
    T = len(days)
    return tuple(
        M.RefitPlan(f"cal-{i}", days[m], 0, m - 2, m - 1, m, min(m + CAL_STEP - 1, T - 1))
        for i, m in enumerate(range(CAL_MIN_ROWS + 2, T, CAL_STEP))
    )


def _cal_labels(g: np.ndarray, days: pd.DatetimeIndex) -> pd.Series:
    vals = pd.array(np.concatenate([(g > 0).astype(np.int8), [0, 0]]), dtype="Int8")
    vals[-2:] = pd.NA
    return pd.Series(vals, index=days, name="label")


def _cal_p(real: np.ndarray, null: np.ndarray, g: np.ndarray) -> float:
    n = g.size
    return R.p_value(R.sharpe(real[:n] * g), R.sharpe(null[:, :n] * g))[0]


def _regime_g(rng: np.random.Generator, n: int) -> np.ndarray:
    out: list[float] = []
    sign = 1.0 if rng.integers(2) else -1.0
    while len(out) < n:
        k = int(rng.integers(40, 121))
        out.extend(rng.normal(sign * CAL_REGIME_DRIFT, CAL_REGIME_SD, k).tolist())
        sign = -sign
    return np.asarray(out[:n])


@pytest.mark.calibration
def test_calibration_no_effect(capsys: pytest.CaptureFixture) -> None:
    rng = np.random.default_rng(CAL_SEED)
    days = ms.day_index(CAL_T)
    plan = _cal_plan(days)
    ps = []
    for i in range(CAL_MACHINES):
        X = ms.synthetic_features(rng, CAL_T)
        g = rng.normal(0.0, 0.03, CAL_T - 2)
        y = _cal_labels(g, days)
        real = M.walk_forward(X, y, plan=plan, min_rows=CAL_MIN_ROWS).codes
        U = M.rotation_numerators(np.random.default_rng(R.test_seed_sequence(f"calibration|machine|{i}")), CAL_NULL)
        null, _ = M.null_codes(X, y, U, plan=plan, min_rows=CAL_MIN_ROWS)
        ps.append(_cal_p(real, null, g))
    share = float(np.mean(np.asarray(ps) < 0.05))
    with capsys.disabled():
        print(f"\nmachine calibration, no effect ({CAL_MACHINES} machines, {CAL_NULL} draws): "
              f"share p < 0.05 = {share:.4f}")
    assert 0.02 <= share <= 0.09, share


@pytest.mark.calibration
def test_calibration_regime_clock_measurement(capsys: pytest.CaptureFixture) -> None:
    """Req 19.2: measured and reported, no bound asserted."""
    rng = np.random.default_rng(CAL_SEED + 1)
    days = ms.day_index(CAL_T)
    plan = _cal_plan(days)
    ps: dict[str, list[float]] = {"window_rotation": [], "iid_per_window": [], "shifted_sky": []}
    for i in range(CAL_MACHINES):
        X = ms.synthetic_features(rng, CAL_T)  # independent of the regimes
        g = _regime_g(rng, CAL_T - 2)
        y = _cal_labels(g, days)
        real = M.walk_forward(X, y, plan=plan, min_rows=CAL_MIN_ROWS).codes
        U = M.rotation_numerators(np.random.default_rng(R.test_seed_sequence(f"calibration|regime|{i}")), CAL_NULL)
        rot, _ = M.null_codes(X, y, U, plan=plan, min_rows=CAL_MIN_ROWS)
        gens = [np.random.default_rng([CAL_SEED, i, j]) for j in range(CAL_NULL)]
        iid, _ = M._null_codes_with(X, y, [lambda yw, gen=gen: gen.permutation(yw) for gen in gens], plan=plan,
                                    min_rows=CAL_MIN_ROWS)
        ks = np.random.default_rng([CAL_SEED, i, 10**6]).choice(np.arange(30, CAL_T - 30 + 1), CAL_NULL, replace=False)
        Xa = X.to_numpy()
        shifted = np.vstack([
            M._null_codes_with(pd.DataFrame(np.roll(Xa, int(k), axis=0), index=X.index, columns=X.columns), y, [None],
                               plan=plan, min_rows=CAL_MIN_ROWS)[0]
            for k in ks
        ])
        ps["window_rotation"].append(_cal_p(real, rot, g))
        ps["iid_per_window"].append(_cal_p(real, iid, g))
        ps["shifted_sky"].append(_cal_p(real, shifted, g))
    shares = {k: float(np.mean(np.asarray(v) < 0.05)) for k, v in ps.items()}
    with capsys.disabled():
        print(f"\nmachine regime/clock measurement ({CAL_MACHINES} machines, {CAL_NULL} draws): share p < 0.05 = "
              + ", ".join(f"{k} {v:.4f}" for k, v in shares.items()))
    assert all(0.0 <= v <= 1.0 for v in shares.values())


# ============================================================================ reproducibility stress (calibration)
# An earlier calibration run once raised a leaf share mismatch that moved on a rerun and was not
# reproduced since. This harness refits calibration-shaped windows through the real _fit_core path
# and checks, per Leaf, routing (apply counts == n_node_samples), the exact share against tree_.value
# and predict_proba, and bitwise repeatability of the tree, its LUTs and the null codes.


def _stress(machines: int, draws: int) -> None:
    rng = np.random.default_rng(CAL_SEED)
    days = ms.day_index(CAL_T)
    plan = _cal_plan(days)
    for i in range(machines):
        X = ms.synthetic_features(rng, CAL_T)
        y = _cal_labels(rng.normal(0.0, 0.03, CAL_T - 2), days)
        Xv, yv, _ = M._prepare(X, y)
        U = M.rotation_numerators(np.random.default_rng(R.test_seed_sequence(f"calibration|machine|{i}")), draws)
        for u in U.tolist():
            for r in plan:
                yw = M._window_labels(yv, r, lambda a, u=u: M.rotate_window_labels(a, u))
                a = M._fit_core(Xv[: r.n_train], yw, CAL_MIN_ROWS)
                b = M._fit_core(Xv[: r.n_train].copy(), yw.copy(), CAL_MIN_ROWS)
                ta, tb = a.est.tree_, b.est.tree_
                for f in ("children_left", "children_right", "feature", "threshold", "value", "n_node_samples"):
                    assert np.array_equal(getattr(ta, f), getattr(tb, f)), (i, u, r.model_id, f)
                assert a.code_lut.tolist() == b.code_lut.tolist() and a.strength_lut.tolist() == b.strength_lut.tolist()
                v = ta.value[:, 0, :]
                for L in a.leaf_ids.tolist():
                    n1, n0 = a.counts[L]
                    assert n1 + n0 == int(ta.n_node_samples[L]), (i, u, r.model_id, L)
                    assert abs(float(a.p[L]) - float(v[L, 1] / v[L].sum())) <= 1e-12, (i, u, r.model_id, L)
        n1_, s1_ = M.null_codes(X, y, U, plan=plan, min_rows=CAL_MIN_ROWS)
        n2_, s2_ = M.null_codes(X, y, U[::-1].copy(), plan=plan, min_rows=CAL_MIN_ROWS)
        assert n1_.tolist() == n2_[::-1].tolist() and s1_.tolist() == s2_[::-1].tolist(), i


def test_fit_core_reproducible_on_calibration_windows() -> None:
    _stress(machines=2, draws=3)


@pytest.mark.slow
def test_fit_core_reproducible_stress() -> None:
    _stress(machines=40, draws=20)
