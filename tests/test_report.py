"""Tests for astral_autopsy.report (spec: .kiro/specs/report).

Entertainment and educational project. Not financial advice. Paper trading only.

Synthetic data only. No test reads data/cache/, loads de421.bsp, or touches the Test period. No
test computes a Sharpe, p-value or null value of a real rule.
"""

from __future__ import annotations

import ast
import json
import logging
import math
import subprocess
import sys
import time
from fractions import Fraction
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml
from hypothesis import HealthCheck, assume, given, settings
from hypothesis import strategies as st

import report_synth as rs
from astral_autopsy import engine
from astral_autopsy import report as R
from astral_autopsy.engine import EngineConfig

REPO = Path(__file__).resolve().parents[1]
REPORT_SRC = REPO / "src" / "astral_autopsy" / "report.py"
CLI_SRC = REPO / "src" / "astral_autopsy" / "cli.py"

PROP = settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
PROP_ENGINE = settings(max_examples=25, deadline=None, suppress_health_check=[HealthCheck.too_slow])

returns_series = st.lists(st.floats(-0.49, 0.49, allow_nan=False), min_size=2, max_size=400)


def rel_close(a: float, b: float, tol: float = 1e-12) -> bool:
    return abs(a - b) <= tol * max(abs(a), abs(b), 1e-300)


# ============================================================================ task 1: constants, family


def test_constants_pinned() -> None:
    assert R.ANNUALISATION_DAYS == 365 and type(R.ANNUALISATION_DAYS) is int
    assert R.SHARPE_DDOF == 1
    assert R.RISK_FREE_DAILY == 0.0
    assert R.N_NULL == 1000
    assert R.ALPHA == 0.05
    assert R.MIN_SHIFT_DAYS == 30
    assert R.MAX_SHIFT_CORRELATION == 0.5
    assert R.REPORT_BASE_SEED == 20261201
    assert R.POWER_Z == 2.8
    assert R.NULL_QUANTILES == (0.05, 0.25, 0.5, 0.75, 0.95)
    assert R.CLOUD_SAMPLE_SIZE == 100
    assert R.DEFAULT_FAMILY_PENDING_OWNER is False  # owner confirmed option (a) on 2026-12-01
    assert len(R.DEFAULT_FAMILY) == 12


def test_default_family_shape() -> None:
    fam = R.DEFAULT_FAMILY
    assert isinstance(fam, tuple) and len(fam) == 12 and len(set(fam)) == 12
    doc = yaml.safe_load((REPO / "rules" / "astrologer.yaml").read_text(encoding="utf-8"))
    file_ids = tuple(r["id"] for r in doc["rules"])
    assert file_ids == R.ASTROLOGER_RULE_IDS
    expected = [f"astrologer|{r}|{a}|futures|1|dev|direction" for r in file_ids for a in ("BTCUSDT", "ETHUSDT")]
    assert list(fam[:10]) == expected
    assert fam[10:] == (
        "machine|machine|BTCUSDT|futures|1|dev|direction",
        "machine|machine|ETHUSDT|futures|1|dev|direction",
    )


def test_test_key_format() -> None:
    k = R.test_key("astrologer", "mercury-retrograde-short", "BTCUSDT", "futures", 1, "dev", "direction")
    assert k == "astrologer|mercury-retrograde-short|BTCUSDT|futures|1|dev|direction"
    for bad in [
        dict(mode="margin"), dict(leverage=4), dict(leverage=True), dict(period="live"),
        dict(question="vibes"), dict(rule_id="a|b"), dict(oracle=""),
    ]:
        args = dict(oracle="astrologer", rule_id="r", asset="BTCUSDT", mode="spot", leverage=1, period="dev",
                    question="direction")
        args.update(bad)
        with pytest.raises(ValueError, match=next(iter(bad))):
            R.test_key(**args)


# ============================================================================ task 2: Sharpe


def test_example_a_sharpe() -> None:
    r = np.array([0.01, -0.02, 0.03, 0.00])
    s2 = Fraction(1095, 52)
    exp = math.sqrt(float(s2))
    assert rel_close(R.sharpe(r), exp)
    assert rel_close(R.sharpe(7 * r), exp)
    assert round(exp, 6) == 4.588866


def test_example_g_liquidated_series() -> None:
    r = np.array([0.1, -1.0, 0.0, 0.0])
    # mean -9/40, sum of squared deviations 323/400, S^2 = 365 (9/40)^2 * 3 / (323/400) = 88695/1292
    assert Fraction(365) * Fraction(9, 40) ** 2 * 3 / Fraction(323, 400) == Fraction(88695, 1292)
    exp = -math.sqrt(88695 / 1292)
    assert rel_close(R.sharpe(r), exp)
    assert round(exp, 5) == -8.28549


def test_sharpe_all_zero_is_zero() -> None:
    for n in (2, 3, 1460):
        v = R.sharpe(np.zeros(n))
        assert v == 0.0 and isinstance(v, float)
    out = R.sharpe(np.zeros((3, 10)))
    assert out.tolist() == [0.0, 0.0, 0.0]


def test_sharpe_constant_nonzero_raises() -> None:
    with pytest.raises(ValueError, match="constant"):
        R.sharpe(np.full(10, 0.01))
    with pytest.raises(ValueError, match="row 1"):
        R.sharpe(np.vstack([np.arange(10) / 100, np.full(10, -0.5)]))


def test_sharpe_rejects_short_nan_inf() -> None:
    for bad in (np.array([]), np.array([0.1]), np.array([0.1, np.nan]), np.array([0.1, np.inf]),
                np.zeros((2, 2, 2))):
        with pytest.raises(ValueError):
            R.sharpe(bad)


@PROP
@given(returns_series, st.floats(1e-3, 1e3))
def test_prop_sharpe_scale_invariant(r: list[float], c: float) -> None:
    x = np.asarray(r)
    assume(np.std(x, ddof=1) > 1e-6)
    assert abs(R.sharpe(c * x) - R.sharpe(x)) <= 1e-9 * max(1.0, abs(R.sharpe(x)))


@PROP
@given(st.integers(1, 30), st.integers(2, 400), st.integers(0, 2**32 - 1), st.floats(0.0, 0.9))
def test_prop_sharpe_batch_equals_single(n: int, t: int, seed: int, zero_share: float) -> None:
    rng = np.random.default_rng(seed)
    a = rng.uniform(-0.49, 0.49, (n, t))
    a[rng.random((n, t)) < zero_share] = 0.0
    a[0] = 0.0  # an all-FLAT row too
    a[:, 0] = np.where(np.arange(n) == 0, 0.0, rng.uniform(-0.49, 0.49, n))
    batch = R.sharpe(a)
    for j in range(n):
        assert batch[j] == R.sharpe(a[j])  # exact


@PROP
@given(st.integers(2, 2000))
def test_prop_all_flat(n: int) -> None:
    assert R.sharpe(np.zeros(n)) == 0.0


@PROP
@given(st.lists(st.one_of(st.just(0.0), st.floats(-0.49, 0.49, allow_nan=False)), min_size=2, max_size=400))
def test_sharpe_never_nan_or_inf(r: list[float]) -> None:
    x = np.asarray(r)
    try:
        v = R.sharpe(x)
    except ValueError:
        assert ((x == x[0]).all() or np.std(x, ddof=1) == 0.0) and not (x == 0).all()
        return
    assert math.isfinite(v)


# ============================================================================ task 3: p-value


def test_example_b_p_value_ties() -> None:
    null = np.array([0.1, 0.5, 0.5, 0.9, -0.2])
    for real, k, p in [(0.5, 3, Fraction(2, 3)), (0.9, 1, Fraction(1, 3)), (1.0, 0, Fraction(1, 6)),
                       (-1.0, 5, Fraction(1))]:
        got = R.p_value(real, null)
        assert got[1:] == (k, 5)
        assert got[0] == float(p)


def test_p_value_empty_null_is_one() -> None:
    assert R.p_value(3.0, np.zeros(0)) == (1.0, 0, 0)
    assert R.beats_and_rank(0, 0) == (0, None)
    assert R.beats_and_rank(3, 10) == (7, 70.0)


def test_p_value_rejects_bad_input() -> None:
    with pytest.raises(ValueError, match="real"):
        R.p_value(float("nan"), np.zeros(3))
    with pytest.raises(ValueError, match="null"):
        R.p_value(0.0, np.array([np.nan]))


nulls = st.lists(st.floats(-5, 5, allow_nan=False), min_size=1, max_size=2000)


@PROP
@given(nulls, st.floats(-6, 6, allow_nan=False))
def test_prop_p_in_range(null: list[float], real: float) -> None:
    p, k, n = R.p_value(real, np.asarray(null))
    assert 1 / (n + 1) <= p <= 1
    assert p == (k + 1) / (n + 1)


@PROP
@given(nulls, st.floats(-6, 6, allow_nan=False), st.floats(-6, 6, allow_nan=False))
def test_prop_p_monotone(null: list[float], a: float, b: float) -> None:
    s1, s2 = min(a, b), max(a, b)
    assert R.p_value(s1, np.asarray(null))[0] >= R.p_value(s2, np.asarray(null))[0]


@PROP
@given(nulls, st.data())
def test_prop_ties_count_against(null: list[float], data: st.DataObject) -> None:
    arr = np.asarray(null)
    real = float(arr[data.draw(st.integers(0, arr.size - 1))])
    _, k, _ = R.p_value(real, arr)
    assert k == int(np.count_nonzero(arr >= real)) and k >= 1


# ============================================================================ task 4: Holm


def test_example_c_holm() -> None:
    out = R.holm({"A": (0, 1000), "B": (10, 1000), "C": (12, 1000), "D": (60, 1000)})
    exp = {"A": (Fraction(4, 1001), True, 1), "B": (Fraction(33, 1001), True, 2),
           "C": (Fraction(33, 1001), True, 3), "D": (Fraction(61, 1001), False, 4)}
    for key, (adj, passes, rank) in exp.items():
        assert rel_close(out[key].p_holm, float(adj))
        assert out[key].passes is passes and out[key].rank == rank
    assert round(out["B"].p_holm, 6) == 0.032967 and round(out["D"].p_holm, 6) == 0.060939
    tie = R.holm({"y": (5, 1000), "x": (5, 1000)})
    assert tie["x"].rank == 1 and tie["y"].rank == 2
    assert tie["x"].p_holm == tie["y"].p_holm == float(Fraction(12, 1001))


def test_holm_rejects_over_50_and_duplicates() -> None:
    R.holm({f"t{i}": (0, 1000) for i in range(50)})
    with pytest.raises(ValueError, match="51 tests"):
        R.holm({f"t{i}": (0, 1000) for i in range(51)})
    with pytest.raises(ValueError, match="duplicate"):
        R.apply_family([], family=["a", "a"])
    with pytest.raises(ValueError, match="51 tests"):
        R.apply_family([], family=[f"t{i}" for i in range(51)])
    with pytest.raises(ValueError, match="k <= n_null"):
        R.holm({"a": (5, 3)})


def test_holm_exact_at_threshold() -> None:
    # m = 1, k = 49, n = 999: p = 50/1000 = 0.05 exactly -> fails (strict <); k = 48 -> 49/1000 passes.
    assert R.holm({"a": (49, 999)})["a"].passes is False
    assert R.holm({"a": (48, 999)})["a"].passes is True


families = st.dictionaries(
    st.text("abcdefgh", min_size=1, max_size=4),
    st.integers(0, 1000).flatmap(lambda n: st.tuples(st.integers(0, n), st.just(n))),
    min_size=1, max_size=50,
)


@PROP
@given(families)
def test_prop_holm_bounds(fam: dict) -> None:
    for key, r in R.holm(fam).items():
        assert r.p_raw <= r.p_holm <= 1.0
        assert r.p_raw == float(Fraction(fam[key][0] + 1, fam[key][1] + 1))


@PROP
@given(families)
def test_prop_holm_monotone_rank(fam: dict) -> None:
    out = R.holm(fam)
    ranked = sorted(out.values(), key=lambda r: r.rank)
    assert [r.rank for r in ranked] == list(range(1, len(fam) + 1))
    assert all(a.p_holm <= b.p_holm for a, b in zip(ranked, ranked[1:]))
    assert all(a.p_raw <= b.p_raw for a, b in zip(ranked, ranked[1:]))


@PROP
@given(families, st.data())
def test_prop_holm_monotone_others(fam: dict, data: st.DataObject) -> None:
    assume(len(fam) >= 2)
    keys = sorted(fam)
    me, other = data.draw(st.sampled_from(keys)), data.draw(st.sampled_from(keys))
    assume(me != other)
    k, n = fam[other]
    lowered = dict(fam)
    lowered[other] = (data.draw(st.integers(0, k)), n)
    assert R.holm(lowered)[me].p_holm <= R.holm(fam)[me].p_holm


@PROP
@given(families, st.randoms(use_true_random=False))
def test_prop_holm_order_independent(fam: dict, rnd) -> None:
    items = list(fam.items())
    rnd.shuffle(items)
    assert R.holm(dict(items)) == R.holm(fam)


def _step_down(fam: dict, alpha: Fraction = Fraction(1, 20)) -> dict[str, bool]:
    """Classic Holm (1979): walk sorted p, reject while (m - i + 1) p_(i) < alpha, stop at first failure."""
    p = {k: Fraction(v[0] + 1, v[1] + 1) for k, v in fam.items()}
    order = sorted(p, key=lambda k: (p[k], k))
    m = len(order)
    out = {k: False for k in fam}
    for i, k in enumerate(order, start=1):
        if (m - i + 1) * p[k] < alpha:
            out[k] = True
        else:
            break
    return out


@PROP
@given(families)
def test_prop_holm_equals_step_down(fam: dict) -> None:
    out = R.holm(fam)
    assert {k: r.passes for k, r in out.items()} == _step_down(fam)


@PROP
@given(st.integers(1, 50), st.integers(0, 3))
def test_prop_holm_passes_near_bar(m: int, extra: int) -> None:
    """Tests that sit right at the k_max bar: k_max passes for sure, k_max + 1 alone at the top fails."""
    k_max = R.k_max_for(1000, m)
    fam = {f"t{i:02d}": (1000, 1000) for i in range(m)}
    if k_max >= 0:
        fam["t00"] = (k_max, 1000)
        assert R.holm(fam)["t00"].passes
    fam["t00"] = (k_max + 1 + extra, 1000)
    assert not R.holm(fam)["t00"].passes


# ============================================================================ task 5: shifts, offsets, seeds


def test_example_d_circular_shift() -> None:
    d = np.array([1, 1, 0, -1, -1, 0, 0], dtype=np.int8)
    s = R.shift_codes(d, 2)
    assert s.tolist() == [0, 0, 1, 1, 0, -1, -1]
    assert sorted(s.tolist()) == sorted(d.tolist())
    S = R.circular_autocov_sums(d)
    assert int(S[2]) == -1 and int(S[0]) == 4
    T, sd, Q = 7, int(d.sum()), int((d.astype(int) ** 2).sum())
    assert Fraction(T * int(S[2]) - sd * sd, T * Q - sd * sd) == Fraction(-1, 4)
    assert R.shift_codes(d, 7).tolist() == d.tolist()
    assert R.shift_codes(R.shift_codes(d, 3), 4).tolist() == d.tolist()
    assert R.shift_codes(d, np.array([2, 0])).tolist() == [s.tolist(), d.tolist()]


def _autocov_loop(d: np.ndarray) -> list[int]:
    T = len(d)
    return [sum(int(d[t]) * int(d[(t - k) % T]) for t in range(T)) for k in range(T)]


@PROP
@given(rs.code_series(min_t=2, max_t=80, max_run=10))
def test_autocov_matches_loop(d: np.ndarray) -> None:
    got = R.circular_autocov_sums(d)
    assert got.dtype == np.int64
    assert got.tolist() == _autocov_loop(d)


@PROP
@given(rs.code_series(), st.integers(-1000, 1000))
def test_prop_shift_preserves_counts(d: np.ndarray, k: int) -> None:
    s = R.shift_codes(d, k)
    for c in (-1, 0, 1):
        assert int((s == c).sum()) == int((d == c).sum())
    batch = R.shift_codes(d, np.array([k, k + 1]))
    for row in batch:
        for c in (-1, 0, 1):
            assert int((row == c).sum()) == int((d == c).sum())


@PROP
@given(rs.code_series(), st.integers(0, 2000), st.integers(0, 2000))
def test_prop_shift_is_rotation(d: np.ndarray, a: int, b: int) -> None:
    T = len(d)
    assert R.shift_codes(R.shift_codes(d, a), b).tolist() == R.shift_codes(d, (a + b) % T).tolist()
    assert R.shift_codes(d, T).tolist() == d.tolist()
    assert R.shift_codes(d, np.array([a]))[0].tolist() == np.roll(d, a).tolist()


def _rho_float(d: np.ndarray, k: int) -> float:
    x = d.astype(float)
    T = len(x)
    s, Q = x.sum(), (x * x).sum()
    Sk = float((x * np.roll(x, k)).sum())
    return (T * Sk - s * s) / (T * Q - s * s)


@PROP
@given(rs.code_series())
def test_prop_admissible_offsets(d: np.ndarray) -> None:
    assume(not (d == d[0]).all())
    T = len(d)
    adm = R.admissible_offsets(d)
    assert adm.dtype == np.int64 and np.all(np.diff(adm) > 0)
    adm_set = set(adm.tolist())
    for k in range(T):
        rho = _rho_float(d, k)
        if k in adm_set:
            assert R.MIN_SHIFT_DAYS <= k <= T - R.MIN_SHIFT_DAYS
            assert rho <= 0.5 + 1e-9
        elif R.MIN_SHIFT_DAYS <= k <= T - R.MIN_SHIFT_DAYS:
            assert rho > 0.5 - 1e-9
    if adm.size:
        off, method, n_adm = R.null_offsets(d, "k", n_null=min(50, adm.size))
        assert n_adm == adm.size
        assert len(set(off.tolist())) == off.size and set(off.tolist()) <= adm_set


@PROP
@given(rs.code_series(min_t=200), st.text(min_size=1, max_size=20))
def test_prop_null_determinism(d: np.ndarray, key: str) -> None:
    assume(not (d == d[0]).all() and R.admissible_offsets(d).size)
    a = R.null_offsets(d, key, n_null=20)
    b = R.null_offsets(d, key, n_null=20)
    assert a[0].tolist() == b[0].tolist() and a[1:] == b[1:]


def _offsets_fixture() -> np.ndarray:
    return rs.random_run_codes(np.random.default_rng(7), 1461, 5, 40)


@pytest.mark.slow  # spawns a fresh interpreter
def test_null_offsets_stable_across_processes() -> None:
    key = "astrologer|x|BTCUSDT|futures|1|dev|direction"
    here = R.null_offsets(_offsets_fixture(), key)[0].tolist()
    code = (
        "import sys, json, numpy as np; sys.path.insert(0, 'tests'); import report_synth as rs; "
        "from astral_autopsy import report as R; "
        "d = rs.random_run_codes(np.random.default_rng(7), 1461, 5, 40); "
        f"print(json.dumps(R.null_offsets(d, {key!r})[0].tolist()))"
    )
    out = subprocess.run([sys.executable, "-c", code], cwd=REPO, capture_output=True, text=True, check=True, timeout=60)
    assert json.loads(out.stdout) == here
    assert len(here) == 1000


@PROP
@given(st.text(min_size=1, max_size=30), st.text(min_size=1, max_size=30))
def test_prop_keys_give_different_streams(k1: str, k2: str) -> None:
    assume(k1 != k2)
    d = _CODES_400
    assert R.null_offsets(d, k1, n_null=50)[0].tolist() != R.null_offsets(d, k2, n_null=50)[0].tolist()


_CODES_400 = rs.random_run_codes(np.random.default_rng(11), 400, 5, 40)


def test_seed_sequence_derivation() -> None:
    import hashlib
    import struct

    key = "astrologer|r|BTCUSDT|spot|1|dev|direction"
    words = struct.unpack(">4I", hashlib.sha256(key.encode()).digest()[:16])
    ss = R.test_seed_sequence(key)
    assert tuple(ss.entropy) == (20261201, *words)


def test_constant_codes_degenerate() -> None:
    for c in (-1, 0, 1):
        d = np.full(200, c, dtype=np.int8)
        off, method, n_adm = R.null_offsets(d, "k")
        assert off.size == 0 and method == "degenerate_constant" and n_adm == 0
        assert R.admissible_offsets(d).size == 0


def test_exhaustive_branch_when_few_offsets() -> None:
    d = rs.random_run_codes(np.random.default_rng(3), 100, 3, 10)
    adm = R.admissible_offsets(d)
    assert 0 < adm.size < 1000
    off, method, n_adm = R.null_offsets(d, "k")
    assert method == "circular_shift_exhaustive"
    assert off.tolist() == adm.tolist() == sorted(off.tolist()) and n_adm == adm.size


def test_no_admissible_offset_raises() -> None:
    d = np.array([1, -1] * 20, dtype=np.int8)  # T = 40 < 2 * MIN_SHIFT_DAYS: no offset in range
    with pytest.raises(ValueError, match="my-key"):
        R.null_offsets(d, "my-key")


def test_seed_uses_no_builtin_hash() -> None:
    tree = ast.parse(REPORT_SRC.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            assert node.func.id != "hash"


# ============================================================================ task 6: null through the engine

FUT = EngineConfig(mode="futures")
SPOT = EngineConfig(mode="spot")


def _market(T: int, seed: int = 1, cfg: EngineConfig = FUT, sigma: float = 0.03):
    rng = np.random.default_rng(seed)
    o = rs.random_walk_ohlcv(rng, T, sigma=sigma)
    f = rs.make_funding(o.index, rng.normal(0.0003, 0.0002, T))
    return o, f, engine.prepare_market(o, f, cfg)


def _eval(codes: np.ndarray, o, f, cfg=FUT, rule_id: str = "test-rule", oracle: str = "astrologer",
          asset: str = "BTCUSDT", n_null: int = 50, **kw) -> R.Verdict:
    return R.evaluate_rule(oracle=oracle, rule_id=rule_id, asset=asset,
                           positions=rs.positions_from_codes(o.index, codes, rule_id), ohlcv=o, funding=f, cfg=cfg,
                           period="dev", n_null=n_null, **kw)


def test_example_e_k_max_table() -> None:
    table = {1: 49, 10: 4, 12: 3, 16: 2, 22: 1, 50: 0}
    for m, k_max in table.items():
        assert R.k_max_for(1000, m) == k_max
        assert Fraction(m * (k_max + 1), 1001) < Fraction(1, 20) <= Fraction(m * (k_max + 2), 1001)
    assert R.k_max_for(500, 50) == -1
    det = R.detection_limits(null_sharpes=np.linspace(-1, 1, 500), real_returns=np.array([0.01, -0.01, 0.02]),
                             n_active=2, sigma_asset=0.03, m=50)
    assert det.s_star is None and det.mde_perm is None and "null_too_small" in det.reasons
    assert det.headline == "analytic"
    # s_star is the (k_max + 1)-th largest value
    null = np.arange(1000, dtype=float)
    det = R.detection_limits(null_sharpes=null, real_returns=np.array([0.01, -0.01, 0.02]), n_active=2,
                             sigma_asset=0.03, m=12)
    assert det.k_max == 3 and det.s_star == 996.0


def test_example_f_detection_limits() -> None:
    # analytic, brief's BTC figure as a synthetic input
    det = R.detection_limits(null_sharpes=np.zeros(0), real_returns=np.array([0.01, -0.01]), n_active=288,
                             sigma_asset=0.0363, m=12)
    exp = math.sqrt(float((Fraction(28, 10) * Fraction(363, 10000)) ** 2 / 288))
    assert rel_close(det.mde_analytic, exp) and round(exp, 7) == 0.0059892
    assert det.to_dict()["mde_analytic_pct"] == pytest.approx(0.59892, abs=1e-5)
    # permutation: median 0.10, s_star 1.30 (m = 12 -> k_max = 3), sd_real 0.02, n_active 365, T - 1 = 1460
    null = np.array([2.0, 1.9, 1.5, 1.3] + [0.1] * 996)
    a = 0.02 * math.sqrt(1459 / 1460)
    r = np.array([a, -a] * 730)
    assert rel_close(float(np.std(r, ddof=1)), 0.02, 1e-14)
    det = R.detection_limits(null_sharpes=null, real_returns=r, n_active=365, sigma_asset=0.03, m=12)
    assert det.s_star == 1.3 and det.null_median == 0.1 and det.k_max == 3
    exp = math.sqrt(float(Fraction(96, 1000) ** 2 / 365))
    assert rel_close(det.mde_perm, exp, 1e-12) and round(exp, 7) == 0.0050249
    assert det.headline == "permutation" and det.reasons == ()


def test_detection_limit_edge_reasons() -> None:
    det = R.detection_limits(null_sharpes=np.zeros(1000), real_returns=np.zeros(10), n_active=0, sigma_asset=0.03, m=12)
    assert det.mde_analytic is None and det.mde_perm is None and det.headline is None
    assert {"no_active_days", "zero_sd_real"} <= set(det.reasons)
    det = R.detection_limits(null_sharpes=np.zeros(1000), real_returns=np.array([0.01, -0.01]), n_active=1,
                             sigma_asset=0.03, m=12)
    assert det.mde_perm == 0.0 and "non_positive_gap" in det.reasons  # reported, never clamped
    with pytest.raises(ValueError, match="m"):
        R.detection_limits(null_sharpes=np.zeros(3), real_returns=np.zeros(3), n_active=1, sigma_asset=0.03, m=51)


def test_example_g_always_flat_through_engine() -> None:
    o, f, _ = _market(200)
    for codes, cfg in [(np.zeros(200, np.int8), FUT), (np.zeros(200, np.int8), SPOT),
                       (rs.random_run_codes(np.random.default_rng(1), 200, 5, 20, states=(0, -1)), SPOT)]:
        v = _eval(codes, o, f, cfg)
        assert v.dev["sharpe"] == 0.0 and v.null.method == "degenerate_constant"
        assert v.n_null == 0 and v.k == 0 and v.p == 1.0 and v.rank_pct is None
        assert v.untestable is True and v.untestable_reason == "constant_positions"
        assert v.dev["n_active"] == 0 and v.detection.headline is None
    # always FLAT in the family -> dev_fail
    v = _eval(np.zeros(200, np.int8), o, f, FUT, rule_id=R.ASTROLOGER_RULE_IDS[0])
    (out,), summ = R.apply_family([v])
    assert out.in_family and out.status == "dev_fail" and out.p_holm == 1.0


def test_constant_long_is_degenerate() -> None:
    o, f, _ = _market(120)
    v = _eval(np.ones(120, np.int8), o, f, FUT)
    assert v.null.method == "degenerate_constant" and v.p == 1.0 and v.untestable
    assert v.dev["n_active"] == 119


def test_real_and_null_use_same_engine_path() -> None:
    o, f, mkt = _market(400, seed=3)
    for cfg in (FUT, SPOT):
        mkt = engine.prepare_market(o, f, cfg)
        codes = rs.random_run_codes(np.random.default_rng(9), 400, 5, 30)
        v = _eval(codes, o, f, cfg)
        mapped = R.position_codes(rs.positions_from_codes(o.index, codes), cfg.mode)
        r0 = engine.returns_fast(mkt, R.shift_codes(mapped, 0), cfg)
        assert R.sharpe(r0) == v.dev["sharpe"]
        batch = engine.returns_fast(mkt, R.shift_codes(mapped, np.array([0, 5, 0])), cfg)
        assert R.sharpe(batch)[0] == v.dev["sharpe"] == R.sharpe(batch)[2]
        # null values recomputed one by one through the same engine path
        for off, s in list(zip(v.null.offsets, v.null.sharpes))[:5]:
            assert R.sharpe(engine.returns_fast(mkt, R.shift_codes(mapped, int(off)), cfg)) == s


def test_null_liquidations_counted() -> None:
    T = 200
    rows = [(100.0, 101.0, 99.0, 100.0)] * T
    rows[150] = (100.0, 101.0, 40.0, 60.0)  # crash day: low 40 hits a 3x long
    o = rs.make_ohlcv(rows)
    f = rs.make_funding(o.index, np.zeros(T))
    cfg = EngineConfig(mode="futures", leverage=3)
    mkt = engine.prepare_market(o, f, cfg)
    codes = rs.codes_from_runs([(0, 10), (1, 20), (0, 20)] * 4)
    null = R.circular_shift_null(codes, mkt, cfg, "k", n_null=100)
    Rm = engine.returns_fast(mkt, R.shift_codes(codes, null.offsets), cfg)
    exp = int(np.count_nonzero((Rm == -1.0).any(axis=1)))
    assert null.n_liquidated == exp > 0
    held = R.shift_codes(codes, null.offsets)[:, 149]  # decision of Day 149 is held on Day 150
    assert exp == int(np.count_nonzero(held == 1))
    v = _eval(codes, o, f, cfg, n_null=100)
    Rv = engine.returns_fast(mkt, R.shift_codes(codes, v.null.offsets), cfg)
    assert v.null.n_liquidated == int(np.count_nonzero((Rv == -1.0).any(axis=1))) > 0


def test_real_liquidation_reported() -> None:
    T = 120
    rows = [(100.0, 101.0, 99.0, 100.0)] * T
    rows[60] = (100.0, 101.0, 40.0, 60.0)
    o = rs.make_ohlcv(rows)
    f = rs.make_funding(o.index, np.zeros(T))
    cfg = EngineConfig(mode="futures", leverage=3)
    codes = rs.codes_from_runs([(0, 50), (1, 70)])
    v = _eval(codes, o, f, cfg, n_null=20)
    res = engine.run(o, rs.positions_from_codes(o.index, codes), f, cfg)
    assert v.dev["liquidated"] is True and v.dev["liquidation_day_utc"] == "2020-03-01T00:00:00Z"
    r = res.returns.to_numpy()
    assert r[59] == -1.0 and (r[60:] == 0).all()
    assert v.dev["sharpe"] == R.sharpe(r)  # full series, not truncated


def test_run_metrics_hand_case() -> None:
    # zero costs, no funding, flat opens equal to previous close: hand-computable equity
    closes = [100, 110, 99, 99, 120, 120]
    rows = [(closes[i - 1] if i else 100, max(closes[i - 1] if i else 100, c), min(closes[i - 1] if i else 100, c), c)
            for i, c in enumerate(closes)]
    o = rs.make_ohlcv(rows)
    f = rs.make_funding(o.index, np.zeros(6))
    cfg = EngineConfig(mode="futures", commission=0.0, slippage=0.0)
    # decisions: LONG on Days 0-1 (held Days 1-2), FLAT, SHORT Day 3 (held Day 4), FLAT
    codes = np.array([1, 1, 0, -1, 0, 0], np.int8)  # T = 6: too short for a null, so engine.run directly
    res = engine.run(o, rs.positions_from_codes(o.index, codes), f, cfg)
    E = res.equity.to_numpy()
    # Day1 long 100->110 (+10%), Day2 long 110->99 (-10%), Day3 flat, Day4 short 99->120 (-21.21%), Day5 flat
    exp_E = [10000, 11000, 9900, 9900, 9900 * (1 - 21 / 99), 9900 * (1 - 21 / 99)]
    assert np.allclose(E, exp_E, rtol=1e-12)
    m = R._run_metrics(res, codes)
    assert m["n_days"] == 5 and m["n_active"] == 3 and m["n_long_days"] == 2 and m["n_short_days"] == 1
    assert m["trade_count"] == 2 and m["liquidated"] is False
    assert rel_close(m["total_return"], exp_E[-1] / 10000 - 1)
    assert rel_close(m["max_drawdown"], 1 - exp_E[-1] / 11000)


def test_buy_and_hold_reference() -> None:
    o, f, _ = _market(300, seed=4)
    for cfg in (FUT, SPOT):
        bh = R.buy_and_hold(o, f, cfg)
        assert bh["label"] == "reference_only" and bh["leverage"] == 1 and bh["mode"] == cfg.mode
        res = engine.run(o, rs.make_positions(o.index, [1] * 300, rule_id="buy-and-hold"), f, cfg)
        assert bh["sharpe"] == R.sharpe(res.returns.to_numpy())
        assert bh["total_return"] == res.equity.iloc[-1] / res.equity.iloc[0] - 1
    v = _eval(rs.random_run_codes(np.random.default_rng(2), 300, 5, 30), o, f, FUT, buy_and_hold=R.buy_and_hold(o, f, FUT))
    # reference only: the verdict's p does not depend on it
    v2 = _eval(rs.random_run_codes(np.random.default_rng(2), 300, 5, 30), o, f, FUT)
    assert (v.p, v.k, v.status) == (v2.p, v2.k, v2.status)


@PROP_ENGINE
@given(rs.code_series(min_t=120, max_t=300), st.integers(0, 2**31), st.integers(0, 2**31))
def test_prop_null_never_reads_prices(codes: np.ndarray, s1: int, s2: int) -> None:
    assume(not (codes == codes[0]).all() and R.admissible_offsets(codes).size)
    T = len(codes)
    _, _, m1 = _market(T, seed=s1)
    _, _, m2 = _market(T, seed=s2, sigma=0.08)
    a = R.circular_shift_null(codes, m1, FUT, "k", n_null=30)
    b = R.circular_shift_null(codes, m2, FUT, "k", n_null=30)
    assert a.offsets.tolist() == b.offsets.tolist() == R.null_offsets(codes, "k", 30)[0].tolist()


@PROP_ENGINE
@given(st.integers(0, 2**31), st.randoms(use_true_random=False))
def test_prop_null_independent_of_family(seed: int, rnd) -> None:
    o, f, _ = _market(200, seed=seed % 1000)
    rng = np.random.default_rng(seed)
    target = rs.random_run_codes(rng, 200, 5, 30)
    alone = _eval(target, o, f, rule_id="target", n_null=30)
    others = [("o1", rs.random_run_codes(rng, 200, 5, 30)), ("o2", rs.random_run_codes(rng, 200, 5, 30)),
              ("target", target)]
    rnd.shuffle(others)
    got = {rid: _eval(c, o, f, rule_id=rid, n_null=30) for rid, c in others}
    t = got["target"]
    assert t.null.offsets.tolist() == alone.null.offsets.tolist()
    assert t.null.sharpes.tolist() == alone.null.sharpes.tolist()
    assert (t.p, t.k, t.n_null) == (alone.p, alone.k, alone.n_null)


@PROP
@given(st.integers(1, 5000), st.integers(1, 5000), st.floats(0.001, 0.2), st.floats(0.1, 10), st.integers(0, 2**31))
def test_prop_detection_limit_scaling(n1: int, n2: int, sigma: float, c: float, seed: int) -> None:
    r = np.array([0.01, -0.02, 0.005])
    d1 = R.detection_limits(null_sharpes=np.zeros(0), real_returns=r, n_active=n1, sigma_asset=sigma, m=12)
    d2 = R.detection_limits(null_sharpes=np.zeros(0), real_returns=r, n_active=n2, sigma_asset=sigma, m=12)
    d3 = R.detection_limits(null_sharpes=np.zeros(0), real_returns=r, n_active=n1, sigma_asset=c * sigma, m=12)
    assert rel_close(d1.mde_analytic / d2.mde_analytic, math.sqrt(n2 / n1), 1e-12)
    assert rel_close(d3.mde_analytic / d1.mde_analytic, c, 1e-12)
    # mde_perm is unchanged when every Sharpe is recomputed with 252 instead of 365 (Req 2.9)
    rng = np.random.default_rng(seed)
    real = rng.normal(0.0005, 0.02, 300)
    null_rows = rng.normal(0.0, 0.02, (1000, 300))  # n_null = 1000 so that m = 12 has k_max = 3
    n_act = int(rng.integers(1, 300))
    base = R.detection_limits(null_sharpes=R.sharpe(null_rows), real_returns=real, n_active=n_act,
                              sigma_asset=0.03, m=12)
    old = R.ANNUALISATION_DAYS
    try:
        R.ANNUALISATION_DAYS = 252
        alt = R.detection_limits(null_sharpes=R.sharpe(null_rows), real_returns=real, n_active=n_act,
                                 sigma_asset=0.03, m=12)
    finally:
        R.ANNUALISATION_DAYS = old
    assert alt.s_star != base.s_star
    assert rel_close(alt.mde_perm, base.mde_perm, 1e-9)


def test_null_equity_curves_match_returns() -> None:
    o, f, mkt = _market(300, seed=5)
    codes = rs.random_run_codes(np.random.default_rng(4), 300, 5, 30)
    null = R.circular_shift_null(codes, mkt, FUT, "k", n_null=40)
    off = null.offsets[: R.CLOUD_SAMPLE_SIZE]
    curves = R.null_equity_curves(mkt, codes, FUT, off, 10_000.0)
    assert curves.shape == (40, 300) and (curves[:, 0] == 10_000.0).all()
    for i in range(3):
        res = engine.run(o, rs.positions_from_codes(o.index, R.shift_codes(codes, int(off[i]))), f, FUT)
        assert np.allclose(curves[i], res.equity.to_numpy(), rtol=1e-10, atol=0)
        r = curves[i, 1:] / curves[i, :-1] - 1
        assert R.sharpe(r) == pytest.approx(null.sharpes[i], rel=1e-9)
    assert R.null_equity_curves(mkt, codes, FUT, np.zeros(0, np.int64)).shape == (0, 300)


def test_evaluate_rule_accepts_custom_null_fn() -> None:
    o, f, _ = _market(200)
    seen = {}

    def label_shuffle(codes, market, cfg, key, *, n_null):
        seen["key"] = key
        s = np.linspace(-1, 1, 10)
        return R.NullResult("label_shuffle", R._ro(s), R._ro(np.zeros(0, np.int64)), 0, 0)

    v = _eval(rs.random_run_codes(np.random.default_rng(1), 200, 5, 20), o, f, null_fn=label_shuffle,
              oracle="machine", rule_id="machine")
    assert v.null.method == "label_shuffle" and v.n_null == 10
    assert seen["key"] == "machine|machine|BTCUSDT|futures|1|dev|direction"
    p, k, n = R.p_value(v.dev["sharpe"], np.linspace(-1, 1, 10))
    assert (v.p, v.k, v.n_null) == (p, k, n)
    assert v.to_dict()["null"]["method"] == "label_shuffle"


def test_exhaustive_null_warns_in_verdict() -> None:
    o, f, _ = _market(100)
    v = _eval(rs.random_run_codes(np.random.default_rng(3), 100, 3, 10), o, f, n_null=1000)
    assert v.null.method == "circular_shift_exhaustive" and v.n_null == v.null.n_admissible < 1000
    assert len(v.warnings) == 1 and "exhaustive" in v.warnings[0]


@pytest.mark.slow  # performance test
def test_perf_null_one_test() -> None:
    o, f, mkt = _market(1461, seed=8)
    codes = rs.random_run_codes(np.random.default_rng(8), 1461, 7, 22)
    t0 = time.perf_counter()
    null = R.circular_shift_null(codes, mkt, FUT, "astrologer|perf|BTCUSDT|futures|1|dev|direction")
    dt = time.perf_counter() - t0
    assert null.n_null == 1000 and null.method == "circular_shift"
    assert dt < 3.0, f"one 1000-draw null took {dt:.2f} s"


# ============================================================================ task 7: family, verdict, JSON, alive


def _fixed_null(sharpes: np.ndarray):
    def fn(codes, market, cfg, key, *, n_null):
        return R.NullResult("circular_shift", R._ro(np.asarray(sharpes, float)), R._ro(np.zeros(len(sharpes), np.int64)),
                            len(sharpes), 0)
    return fn


def test_apply_family_placeholders() -> None:
    o, f, _ = _market(200)
    codes = rs.random_run_codes(np.random.default_rng(1), 200, 5, 20)
    vs = [_eval(codes, o, f, rule_id=r, asset=a) for r in R.ASTROLOGER_RULE_IDS for a in ("BTCUSDT", "ETHUSDT")]
    out, summ = R.apply_family(vs)
    assert summ.family_complete is False and summ.m == 12 and summ.pending_owner is R.DEFAULT_FAMILY_PENDING_OWNER
    assert summ.pending == R.DEFAULT_FAMILY[10:]
    for key in summ.pending:
        assert summ.holm[key].p_raw == 1.0 and summ.holm[key].p_holm == 1.0
    assert all(v.in_family for v in out)
    d = summ.to_dict()
    assert d["keys"] == list(R.DEFAULT_FAMILY) and json.dumps(d, allow_nan=False)


def test_status_values() -> None:
    o, f, _ = _market(200)
    codes = rs.random_run_codes(np.random.default_rng(1), 200, 5, 20)
    r0, r1 = R.ASTROLOGER_RULE_IDS[:2]
    strong = _eval(codes, o, f, rule_id=r0, null_fn=_fixed_null(np.full(1000, -1e6)))
    weak = _eval(codes, o, f, rule_id=r1, null_fn=_fixed_null(np.full(1000, 1e6)))
    spot = _eval(codes, o, f, SPOT, rule_id=r0, null_fn=_fixed_null(np.full(1000, -1e6)))
    flat = _eval(np.zeros(200, np.int8), o, f, rule_id=r1, asset="ETHUSDT")
    out, summ = R.apply_family([strong, weak, spot, flat])
    by = {v.test_key: v for v in out}
    assert by[strong.test_key].status == "dev_pass" and by[strong.test_key].holm_pass is True
    assert by[strong.test_key].p_holm == pytest.approx(12 / 1001)
    assert by[weak.test_key].status == "dev_fail" and by[weak.test_key].holm_pass is False
    assert by[spot.test_key].status == "descriptive" and by[spot.test_key].in_family is False
    assert by[spot.test_key].p_holm is None and by[spot.test_key].holm_pass is None
    assert by[flat.test_key].status == "dev_fail" and by[flat.test_key].untestable
    with pytest.raises(ValueError, match="share the test key"):
        R.apply_family([strong, strong])


def test_test_period_sealed_and_alive_none() -> None:
    o, f, _ = _market(200)
    v = _eval(rs.random_run_codes(np.random.default_rng(1), 200, 5, 20), o, f)
    (v2,), _ = R.apply_family([v], family=[v.test_key])
    for x in (v, v2):
        assert dict(x.test_period) == {"status": "sealed"} and x.alive is None
        d = x.to_dict()
        assert d["test_period"] == {"status": "sealed"} and d["alive"] is None


def _string_values(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from _string_values(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _string_values(v)


def test_verdict_contains_no_text() -> None:
    o, f, _ = _market(100)
    vs = [_eval(rs.random_run_codes(np.random.default_rng(3), 100, 3, 10), o, f, rule_id=R.ASTROLOGER_RULE_IDS[0]),
          _eval(np.zeros(100, np.int8), o, f, SPOT)]
    out, _ = R.apply_family(vs)
    for v in out:
        for s in _string_values(v.to_dict()):
            low = s.lower()
            assert "alive" not in low and "cause of death" not in low, s


@PROP_ENGINE
@given(rs.code_series(min_t=61, max_t=250), st.integers(0, 2**31), st.sampled_from(["spot", "futures"]),
       st.sampled_from([1, 2, 3]))
def test_prop_verdict_json_round_trip(codes: np.ndarray, seed: int, mode: str, lev: int) -> None:
    cfg = EngineConfig(mode=mode, leverage=1 if mode == "spot" else lev)
    o, f, _ = _market(len(codes), seed=seed, cfg=cfg)
    try:
        v = _eval(codes, o, f, cfg, n_null=20)
    except ValueError as exc:
        assert "no admissible" in str(exc)
        return
    (v,), _ = R.apply_family([v], family=[v.test_key])
    d = v.to_dict()
    text = json.dumps(d, allow_nan=False, sort_keys=True)
    assert json.loads(text) == d
    assert set(d) >= {"test_key", "dev", "null", "p", "k", "n_null", "beats", "rank_pct", "in_family", "p_holm",
                      "holm_pass", "detection", "buy_and_hold", "untestable", "warnings", "status", "test_period",
                      "alive"}
    if d["dev"]["liquidation_day_utc"] is not None:
        assert d["dev"]["liquidation_day_utc"].endswith("Z")
    assert d["null"]["n_null"] == len(d["null"]["sharpes"]) == len(d["null"]["offsets"]) == d["n_null"]


def test_alive_truth_table() -> None:
    assert R.alive(False, 5.0, 0.0) is False
    assert R.alive(True, 0.3, 0.3) is False
    assert R.alive(True, 0.31, 0.3) is True
    assert R.alive(True, -1.0, 0.3) is False


def _dev_inputs(rule_ids=R.ASTROLOGER_RULE_IDS[:2], index=None, seed: int = 0) -> R.DevInputs:
    idx = R.dev_days() if index is None else index
    T = len(idx)
    ohlcv, funding, pos = {}, {}, {}
    for i, a in enumerate(("BTCUSDT", "ETHUSDT")):
        rng = np.random.default_rng(seed + i)
        o = rs.random_walk_ohlcv(rng, T, start=str(idx[0].date()))
        ohlcv[a] = o
        funding[a] = rs.make_funding(o.index, rng.normal(0.0003, 0.0002, T))
    for j, rid in enumerate(rule_ids):
        states = (0, 1, -1) if j % 2 == 0 else (0, -1)
        codes = rs.random_run_codes(np.random.default_rng(100 + j), T, 7, 22, states=states)
        for a in ohlcv:
            pos[(rid, a)] = rs.positions_from_codes(ohlcv[a].index, codes, rid)
    return R.DevInputs(ohlcv=ohlcv, funding=funding, positions=pos, rules_path="rules/astrologer.yaml",
                       rules_sha256="0" * 64)


def test_dev_days() -> None:
    d = R.dev_days()
    assert len(d) == 1461 and str(d[0]) == "2020-01-01 00:00:00+00:00" and str(d[-1].date()) == "2023-12-31"
    assert str(d.dtype) == "datetime64[ns, UTC]"


def test_build_dev_report_rejects_non_dev_index() -> None:
    # A synthetic frame built in memory whose last Day is 2024-01-01; nothing is loaded from a file.
    shifted = pd.date_range("2020-01-02", periods=1461, freq="D", tz="UTC", name="ts_utc").as_unit("ns")
    good = _dev_inputs()
    bad_o = dict(good.ohlcv)
    bad_o["ETHUSDT"] = good.ohlcv["ETHUSDT"].set_axis(shifted)
    with pytest.raises(ValueError, match="ohlcv ETHUSDT.*first offending Day 2020-01-02"):
        R._build_dev_report(R.DevInputs(bad_o, good.funding, good.positions, "r", "0"), n_null=5)
    short = R.dev_days()[:-1]
    bad_p = dict(good.positions)
    key = next(iter(bad_p))
    bad_p[key] = bad_p[key].iloc[:-1]
    with pytest.raises(ValueError, match=f"positions {key[0]} {key[1]}.*2023-12-31"):
        R._build_dev_report(R.DevInputs(good.ohlcv, good.funding, bad_p, "r", "0"), n_null=5)
    bad_f = dict(good.funding)
    bad_f["BTCUSDT"] = good.funding["BTCUSDT"].iloc[1:]
    with pytest.raises(ValueError, match="funding BTCUSDT"):
        R._build_dev_report(R.DevInputs(good.ohlcv, bad_f, good.positions, "r", "0"), n_null=5)
    assert len(short) == 1460
    import inspect
    assert list(inspect.signature(R.build_dev_report).parameters) == ["inputs"]


def test_build_dev_report_synthetic() -> None:
    rep = R._build_dev_report(_dev_inputs(), n_null=20)
    assert len(rep.verdicts) == 8  # 2 rules x 2 assets x 2 modes
    keys = [v.test_key for v in rep.verdicts]
    assert len(set(keys)) == 8
    fam = set(R.DEFAULT_FAMILY)
    for v in rep.verdicts:
        assert v.leverage == 1 and v.period == "dev" and v.question == "direction"
        assert (v.test_key in fam) == (v.mode == "futures") == v.in_family
        assert v.status in ({"dev_pass", "dev_fail"} if v.in_family else {"descriptive"})
        assert dict(v.test_period) == {"status": "sealed"} and v.alive is None
        assert v.buy_and_hold["label"] == "reference_only" and v.buy_and_hold["mode"] == v.mode
    # rule 2 is SHORT/FLAT only: spot verdicts are untestable and descriptive
    r1 = R.ASTROLOGER_RULE_IDS[1]
    for v in rep.verdicts:
        if v.rule_id == r1 and v.mode == "spot":
            assert v.untestable and v.status == "descriptive"
    assert rep.family.family_complete is False and len(rep.family.pending) == 8
    assert set(rep.buy_and_hold) == {"BTCUSDT|spot", "BTCUSDT|futures", "ETHUSDT|spot", "ETHUSDT|futures"}
    d = rep.to_dict()
    text = json.dumps(d, allow_nan=False, sort_keys=True, indent=2)
    assert json.loads(text) == d
    meta = d["meta"]
    assert meta["constants"]["N_NULL"] == 1000 and meta["rules_path"] == "rules/astrologer.yaml"
    assert meta["versions"]["numpy"] == np.__version__ and "Not financial advice" in meta["disclaimer"]
    assert meta["period"] == {"name": "dev", "start_utc": "2020-01-01T00:00:00Z",
                              "end_utc_exclusive": "2024-01-01T00:00:00Z"}
    assert meta["family"]["pending_owner"] is R.DEFAULT_FAMILY_PENDING_OWNER
    # determinism of the whole report
    assert json.dumps(R._build_dev_report(_dev_inputs(), n_null=20).to_dict(), sort_keys=True) == \
        json.dumps(d, sort_keys=True)


# ============================================================================ task 8: CLI dev-report

from astral_autopsy import cli  # noqa: E402

PENDING_REASON = "pending owner confirmation of the Holm family"


def _dev_report_options() -> set[str]:
    parser = cli.build_parser()
    sub = next(a for a in parser._actions if isinstance(a, __import__("argparse")._SubParsersAction))
    return {s for a in sub.choices["dev-report"]._actions for s in a.option_strings}


def test_cli_dev_report_has_no_tuning_options() -> None:
    assert _dev_report_options() == {"-h", "--help", "--out", "--data-root", "--rules", "--machine", "--reference"}
    assert "sample" in next(a for a in cli.build_parser()._actions
                            if isinstance(a, __import__("argparse")._SubParsersAction)).choices


def _forbid_loading(monkeypatch: pytest.MonkeyPatch) -> None:
    from astral_autopsy import market, sky_ephemeris

    def boom(*a, **k):
        raise AssertionError("dev-report must not load anything here")

    for mod, name in [(market, "load_ohlcv"), (market, "load_funding"), (sky_ephemeris, "load_ephemeris")]:
        monkeypatch.setattr(mod, name, boom)


def test_cli_refuses_while_family_pending(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _forbid_loading(monkeypatch)
    out = tmp_path / "r.json"
    monkeypatch.setattr(R, "DEFAULT_FAMILY_PENDING_OWNER", True)
    assert cli.main(["dev-report", "--out", str(out)]) == 5
    assert not out.exists()


def test_cli_refuses_forbidden_out_paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _forbid_loading(monkeypatch)
    monkeypatch.setattr(R, "DEFAULT_FAMILY_PENDING_OWNER", False)
    for p in (REPO / "data" / "sample" / "r.json", REPO / ".kiro" / "r.json", REPO / ".kiro" / "specs" / "x" / "r.json"):
        assert cli.main(["dev-report", "--out", str(p)]) == 2
        assert not p.exists()
    monkeypatch.chdir(REPO)
    assert cli.main(["dev-report", "--out", "data/sample/r.json"]) == 2
    assert not (REPO / "data" / "sample" / "r.json").exists()


def test_cli_missing_cache_exits_nonzero_no_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(R, "DEFAULT_FAMILY_PENDING_OWNER", False)
    empty = tmp_path / "empty"
    empty.mkdir()
    out = tmp_path / "out" / "r.json"
    assert cli.main(["dev-report", "--out", str(out), "--data-root", str(empty)]) == 3
    assert not out.exists() and not (tmp_path / "out").exists()
    assert cli.main(["dev-report", "--out", str(out), "--data-root", str(tmp_path / "nope")]) == 3
    assert not out.exists()


def test_cli_never_unseals() -> None:
    for src in (CLI_SRC, REPORT_SRC):
        tree = ast.parse(src.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.keyword) and node.arg == "unseal_test":
                assert not (isinstance(node.value, ast.Constant) and node.value.value is True), src
    text = CLI_SRC.read_text(encoding="utf-8")
    assert "unseal_test" not in text and "TEST_START" not in text and "TEST_END" not in text


def _patch_loaders(monkeypatch: pytest.MonkeyPatch) -> dict:
    """Synthetic development-period frames in place of every loader; nothing is read from data/cache."""
    from astral_autopsy import market, rules, sky_ephemeris

    calls: dict[str, list] = {"ohlcv": [], "funding": []}

    def load_ohlcv(sym, t0, t1, *, data_root=None, unseal_test=False):
        assert unseal_test is False and (t0, t1) == (market.DEV_START, market.DEV_END)
        calls["ohlcv"].append(sym)
        return rs.random_walk_ohlcv(np.random.default_rng(len(sym) + (sym == "ETHUSDT")), 1461)

    def load_funding(sym, t0, t1, *, data_root=None, unseal_test=False):
        assert unseal_test is False and (t0, t1) == (market.DEV_START, market.DEV_END)
        calls["funding"].append(sym)
        return sym

    def daily_funding(raw, t0, t1):
        assert (t0, t1) == (market.DEV_START, market.DEV_END)
        rng = np.random.default_rng(1 if raw == "BTCUSDT" else 2)
        return rs.make_funding(R.dev_days(), rng.normal(0.0003, 0.0002, 1461))

    def build_sky_context(eph, days, rule_list, **kw):
        assert days.equals(R.dev_days())
        return "ctx"

    def positions(rule, days, ctx):
        j = R.ASTROLOGER_RULE_IDS.index(rule.id)
        states = (0, 1, -1) if j == 0 else ((0, 1) if j == 3 else (0, -1))
        codes = rs.random_run_codes(np.random.default_rng(50 + j), len(days), 7, 22, states=states)
        return rules.Signal(rule.id, rs.positions_from_codes(days, codes, rule.id).astype(object))

    small = R._build_dev_report
    monkeypatch.setattr(market, "load_ohlcv", load_ohlcv)
    monkeypatch.setattr(market, "load_funding", load_funding)
    monkeypatch.setattr(market, "daily_funding", daily_funding)
    monkeypatch.setattr(sky_ephemeris, "load_ephemeris", lambda *a, **k: "eph")
    monkeypatch.setattr(rules, "build_sky_context", build_sky_context)
    monkeypatch.setattr(rules, "positions", positions)
    monkeypatch.setattr(R, "build_dev_report", lambda inputs: small(inputs, n_null=20))
    monkeypatch.setattr(R, "DEFAULT_FAMILY_PENDING_OWNER", False)
    return calls


def test_cli_output_deterministic(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                  capsys: pytest.CaptureFixture) -> None:
    calls = _patch_loaders(monkeypatch)
    a, b = tmp_path / "a" / "r.json", tmp_path / "b" / "r.json"
    assert cli.main(["dev-report", "--out", str(a)]) == 0
    assert cli.main(["dev-report", "--out", str(b), "--rules", str(REPO / "rules" / "astrologer.yaml")]) == 0
    assert calls["ohlcv"] == ["BTCUSDT", "ETHUSDT"] * 2
    captured = capsys.readouterr()
    assert captured.out == ""  # no result value on stdout
    ta, tb = a.read_bytes(), b.read_bytes()
    assert ta == tb and ta.endswith(b"}\n")
    text = ta.decode()
    assert str(REPO) not in text and str(tmp_path) not in text and "/home/" not in text
    d = json.loads(text)
    assert len(d["verdicts"]) == 20
    assert d["meta"]["rules_path"] == "rules/astrologer.yaml"
    import hashlib
    assert d["meta"]["rules_sha256"] == hashlib.sha256((REPO / "rules" / "astrologer.yaml").read_bytes()).hexdigest()
    assert [k for k in a.parent.iterdir()] == [a]  # no temp file left behind


def _forbidden_names(tree: ast.AST) -> list[str]:
    bad = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in {
            "open", "print", "eval", "exec", "input", "__import__"
        }:
            bad.append(node.func.id)
        if isinstance(node, ast.Attribute):
            chain = []
            cur = node
            while isinstance(cur, ast.Attribute):
                chain.append(cur.attr)
                cur = cur.value
            if isinstance(cur, ast.Name):
                chain.append(cur.id)
            dotted = ".".join(reversed(chain))
            for f in ("datetime.now", "datetime.utcnow", "time.time", "np.random.seed", "numpy.random.seed",
                      "os.environ", "write_text", "write_bytes", "read_text", "read_bytes", "getpid"):
                if dotted.endswith(f):
                    bad.append(dotted)
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            low = node.value.lower()
            for s in ("api_key", "apikey", "secret", "/order", "/account", "unseal_test"):
                if s in low:
                    bad.append(s)
    return bad


def test_report_module_purity() -> None:
    tree = ast.parse(REPORT_SRC.read_text(encoding="utf-8"))
    stdlib = {"__future__", "hashlib", "math", "struct", "collections", "dataclasses", "fractions", "types", "typing"}
    allowed_pkg = {"astral_autopsy", "astral_autopsy.engine", "astral_autopsy.market"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                top = a.name.split(".")[0]
                assert top in stdlib | {"numpy", "pandas"} or a.name in allowed_pkg, a.name
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            if mod == "astral_autopsy":
                # machine: for label_shuffle_null only (report depends on machine, machine Req 1.1)
                assert {a.name for a in node.names} <= {"engine", "market", "machine"}, mod
            else:
                assert mod.split(".")[0] in stdlib | {"numpy", "pandas"} or mod in allowed_pkg, mod
    assert _forbidden_names(tree) == []
    text = REPORT_SRC.read_text(encoding="utf-8")
    for word in ("scipy", "statsmodels", "import random", "logging", "socket", "urllib"):
        assert word not in text, word


def _integration_ready() -> tuple[bool, str]:
    if R.DEFAULT_FAMILY_PENDING_OWNER:
        return False, PENDING_REASON
    bsp = Path.home() / ".cache" / "astral_autopsy" / "de421.bsp"
    if not (REPO / "data" / "cache").is_dir() or not bsp.is_file():
        return False, "data/cache/ or de421.bsp is missing"
    return True, ""


@pytest.mark.integration
@pytest.mark.skipif(not _integration_ready()[0], reason=_integration_ready()[1] or "ready")
def test_integration_dev_report_structure(tmp_path: Path) -> None:
    """Structure only (Req 20.4): no Sharpe, p-value or detection-limit value is printed or asserted."""
    out = tmp_path / "dev-report.json"
    t0 = time.perf_counter()
    proc = subprocess.run([sys.executable, "-m", "astral_autopsy", "dev-report", "--out", str(out)], cwd=REPO,
                          capture_output=True, text=True, timeout=600)
    dt = time.perf_counter() - t0
    assert proc.returncode == 0, proc.stderr[-2000:]
    assert proc.stdout == ""
    d = json.loads(out.read_text(encoding="utf-8"))
    assert len(d["verdicts"]) == 20
    assert d["family"]["keys"] == list(R.DEFAULT_FAMILY)
    for v in d["verdicts"]:
        assert v["test_period"] == {"status": "sealed"} and v["alive"] is None
        assert isinstance(v["n_null"], int) and isinstance(v["null"]["n_admissible"], int)
    assert dt < 120, f"dev-report took {dt:.0f} s"


# ============================================================================ task 10: traceability gaps


def test_inputs_not_mutated() -> None:
    o, f, mkt = _market(200, seed=6)
    codes = rs.random_run_codes(np.random.default_rng(6), 200, 5, 20)
    pos = rs.positions_from_codes(o.index, codes)
    snap = (o.copy(deep=True), f.copy(deep=True), pos.copy(deep=True), codes.copy())
    cfg = EngineConfig(mode="futures", leverage=2)
    R.evaluate_rule(oracle="astrologer", rule_id="test-rule", asset="BTCUSDT", positions=pos, ohlcv=o, funding=f,
                    cfg=cfg, period="dev", n_null=30)
    R.circular_shift_null(codes, mkt, FUT, "k", n_null=30)
    R.shift_codes(codes, np.array([3, 4]))
    R.admissible_offsets(codes)
    pd.testing.assert_frame_equal(o, snap[0])
    pd.testing.assert_frame_equal(f, snap[1])
    pd.testing.assert_frame_equal(pos, snap[2])
    assert codes.tolist() == snap[3].tolist() and cfg.leverage == 2


def test_null_uses_one_batched_fast_call(monkeypatch: pytest.MonkeyPatch) -> None:
    o, f, _ = _market(300, seed=2)
    counts = {"run": 0, "fast": 0}
    real_run, real_fast = engine.run, engine.returns_fast

    def run(*a, **k):
        counts["run"] += 1
        return real_run(*a, **k)

    def fast(market, codes, cfg):
        counts["fast"] += 1
        assert codes.ndim == 2 and codes.shape[0] == 100
        return real_fast(market, codes, cfg)

    monkeypatch.setattr(engine, "run", run)
    monkeypatch.setattr(engine, "returns_fast", fast)
    _eval(rs.random_run_codes(np.random.default_rng(2), 300, 5, 30), o, f, n_null=100)
    assert counts == {"run": 1, "fast": 1}


def test_conviction_question_accepted() -> None:
    o, f, _ = _market(150)
    v = _eval(rs.random_run_codes(np.random.default_rng(1), 150, 5, 20), o, f, question="conviction", n_null=10)
    assert v.question == "conviction" and v.test_key.endswith("|dev|conviction")


def test_null_summary_fields() -> None:
    o, f, mkt = _market(300, seed=3)
    codes = rs.random_run_codes(np.random.default_rng(3), 300, 5, 30)
    null = R.circular_shift_null(codes, mkt, FUT, "k", n_null=60)
    d = null.to_dict()
    s = null.sharpes
    assert d["n_null"] == 60 and d["method"] == "circular_shift" and d["n_admissible"] == R.admissible_offsets(codes).size
    assert d["min_shift_days"] == 30 and d["max_shift_correlation"] == 0.5
    assert d["median"] == float(np.median(s)) and d["mean"] == float(s.mean()) and d["sd"] == float(s.std(ddof=1))
    assert d["quantiles"] == {str(q): float(np.quantile(s, q, method="linear")) for q in R.NULL_QUANTILES}
    assert d["offsets"] == null.offsets.tolist() and d["sharpes"] == s.tolist()
    assert not null.sharpes.flags.writeable and not null.offsets.flags.writeable


@pytest.mark.slow  # performance test
def test_perf_build_dev_report_synthetic() -> None:
    """Req 16.1 second part on synthetic data: 5 rules x 2 assets x 2 modes x N_NULL = 1000 under 60 s."""
    inp = _dev_inputs(rule_ids=R.ASTROLOGER_RULE_IDS)
    t0 = time.perf_counter()
    rep = R.build_dev_report(inp)
    dt = time.perf_counter() - t0
    assert len(rep.verdicts) == 20
    assert all(v.n_null in (0, 1000) for v in rep.verdicts)
    assert dt < 60, f"build_dev_report took {dt:.1f} s"


def test_cli_logs_progress_at_info(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                   caplog: pytest.LogCaptureFixture) -> None:
    _patch_loaders(monkeypatch)
    with caplog.at_level(logging.INFO, logger="astral_autopsy.cli"):
        assert cli.main(["dev-report", "--out", str(tmp_path / "r.json")]) == 0
    msgs = [r.getMessage() for r in caplog.records if r.levelno == logging.INFO]
    assert any("loading BTCUSDT" in m for m in msgs) and any(m.startswith("wrote ") for m in msgs)
    d = json.loads((tmp_path / "r.json").read_text())
    assert d["meta"]["engine_costs"] == {"commission": 0.001, "slippage": 0.0005, "initial_equity": 10000.0}


# ============================================================================ task 9: calibration (Req 19)
# Simplified return model (no engine): held position h_t = d_{t-1} times the asset return x_t.
# Seeds and synthetic parameters are fixed as in design.md "Verification against reality"; they were
# chosen before the tests were run and are not tuned on the outcome.

CAL_SEED = 20261201
CAL_N_NULL = 199


def _held_returns(codes: np.ndarray, x: np.ndarray) -> np.ndarray:
    """(…, T) codes -> (…, T - 1) returns h_t x_t with h_t = d_{t-1}, t = 1..T-1."""
    return codes[..., :-1].astype(np.float64) * x[1:]


def _circular_p(codes: np.ndarray, x: np.ndarray, key: str) -> float:
    off, method, _ = R.null_offsets(codes, key, CAL_N_NULL)
    real = R.sharpe(_held_returns(codes, x))
    null = R.sharpe(_held_returns(R.shift_codes(codes, off), x))
    return R.p_value(real, null)[0]


def _iid_p(codes: np.ndarray, x: np.ndarray, rng: np.random.Generator) -> float:
    h = codes[:-1].astype(np.float64)
    perms = np.stack([rng.permutation(h) for _ in range(CAL_N_NULL)])
    real = R.sharpe(h * x[1:])
    return R.p_value(real, R.sharpe(perms * x[1:]))[0]


def _regime_returns(rng: np.random.Generator, T: int, sd_calm: float = 0.01, sd_stressed: float = 0.05) -> np.ndarray:
    out = np.empty(0)
    stressed = bool(rng.integers(2))
    while out.size < T:
        n = int(rng.integers(40, 121))
        mu, sd = (-0.004, sd_stressed) if stressed else (0.002, sd_calm)
        out = np.concatenate([out, rng.normal(mu, sd, n)])
        stressed = not stressed
    return out[:T]


CALIBRATION: dict[str, float] = {}


@pytest.mark.slow  # calibration over hundreds of synthetic rules
def test_calibration_no_effect() -> None:
    rng = np.random.default_rng(CAL_SEED)
    ps = []
    for i in range(400):
        codes = rs.random_run_codes(rng, 400, 5, 40)
        x = rng.normal(0.0, 0.03, 400)
        ps.append(_circular_p(codes, x, f"calibration|{i}"))
    share = float(np.mean(np.asarray(ps) < 0.05))
    CALIBRATION["no_effect_circular"] = share
    print(f"\ncalibration (no effect, 400 rules, n_null 199): share p < 0.05 = {share:.4f}")
    assert 0.02 <= share <= 0.09


def _regime_shares(seed: int, sd_stressed: float, prefix: str) -> tuple[float, float]:
    rng = np.random.default_rng(seed)
    circ, iid = [], []
    for i in range(300):
        codes = rs.random_run_codes(rng, 600, 20, 60)
        x = _regime_returns(rng, 600, sd_stressed=sd_stressed)
        circ.append(_circular_p(codes, x, f"{prefix}|{i}"))
        iid.append(_iid_p(codes, x, rng))
    return float(np.mean(np.asarray(circ) < 0.05)), float(np.mean(np.asarray(iid) < 0.05))


@pytest.mark.slow  # calibration over hundreds of synthetic rules
def test_regime_vol_clustering_circular_calibrated() -> None:
    """design.md regime model as pinned (calm sd 0.01, stressed sd 0.05).

    Measured: the stressed-regime noise swamps the drift difference, so i.i.d. and circular nulls
    give the same false-positive share here (see design.md "Calibration findings"). What this model
    does support is checked: the circular-shift null stays calibrated under regimes.
    """
    c_share, i_share = _regime_shares(CAL_SEED + 1, 0.05, "regime")
    CALIBRATION["regime_vol_circular"], CALIBRATION["regime_vol_iid"] = c_share, i_share
    print(f"\nregime model as pinned (300 rules): share p < 0.05 circular = {c_share:.4f}, i.i.d. = {i_share:.4f}")
    assert 0.02 <= c_share <= 0.09


@pytest.mark.slow  # calibration over hundreds of synthetic rules
def test_iid_null_too_narrow_under_regimes() -> None:
    """Drift regimes (same drifts and block lengths as design.md, sd 0.01 in both regimes).

    Flagged: this variant was added after the pinned model showed no difference; see design.md.
    """
    c_share, i_share = _regime_shares(CAL_SEED + 2, 0.01, "drift-regime")
    CALIBRATION["regime_drift_circular"], CALIBRATION["regime_drift_iid"] = c_share, i_share
    print(f"\ndrift regimes (300 rules): share p < 0.05 circular = {c_share:.4f}, i.i.d. = {i_share:.4f}")
    assert i_share > c_share
    assert 0.02 <= c_share <= 0.09


# ============================================================================ machine: label_shuffle_null (machine Req 10.8, A10)
# Synthetic data only; short test-only plan (first Model month 2020-07, 150-row minimum) passed explicitly.

import machine_synth as ms  # noqa: E402
from astral_autopsy import machine as M  # noqa: E402

MKEY = "machine|machine|BTCUSDT|futures|1|dev|direction"


def _machine_case(seed: int = 1, T: int = 500):
    rng = np.random.default_rng(seed)
    X = ms.synthetic_features(rng, T)
    o = ms.synthetic_ohlcv(rng, T)
    y = M.labels(o)
    f = rs.make_funding(o.index, rng.normal(0.0003, 0.0002, T))
    plan = M.refit_plan(X.index, first_month="2020-07", min_rows=150)
    wf = M.walk_forward(X, y, plan=plan, min_rows=150)
    return X, o, y, f, plan, wf


def test_label_shuffle_null_fields() -> None:
    X, o, y, f, plan, wf = _machine_case()
    mkt = engine.prepare_market(o, f, FUT)
    fn = R.label_shuffle_null(X, y, real_codes=wf.codes, plan=plan, min_rows=150)
    null = fn(wf.codes, mkt, FUT, MKEY, n_null=12)
    U = M.rotation_numerators(np.random.default_rng(R.test_seed_sequence(MKEY)), 12)
    assert null.method == "label_shuffle" and null.n_null == 12
    assert null.offsets.tolist() == U.tolist()
    assert null.n_admissible == M.ROTATION_U_MAX - M.ROTATION_U_MIN + 1 == 835_617
    assert null.min_shift_days == 30 and null.max_shift_correlation is None
    assert dict(null.details) == {"scheme": "window_rotation", "rotation_denominator": 1_000_000,
                                  "sklearn_version": M.SKLEARN_VERSION}
    codes, _ = M.null_codes(X, y, U, plan=plan, min_rows=150)
    Rm = engine.returns_fast(mkt, codes, FUT)
    assert null.sharpes.tolist() == R.sharpe(Rm).tolist()
    assert null.n_liquidated == int(np.count_nonzero((Rm == -1.0).any(axis=1)))
    assert null.cloud_codes.shape == (12, 500) and null.cloud_codes.tolist() == codes.tolist()
    assert not null.cloud_codes.flags.writeable and not null.sharpes.flags.writeable
    d = null.to_dict()
    assert json.loads(json.dumps(d, allow_nan=False)) == d
    assert d["max_shift_correlation"] is None and d["details"]["scheme"] == "window_rotation"
    assert "cloud_codes" not in d and d["offsets"] == U.tolist()
    # determinism: a second evaluation with the same key gives the same values
    assert fn(wf.codes, mkt, FUT, MKEY, n_null=12).sharpes.tolist() == null.sharpes.tolist()


def test_label_shuffle_null_spot_mapping_and_mismatch() -> None:
    X, o, y, f, plan, wf = _machine_case(seed=2)
    fn = R.label_shuffle_null(X, y, real_codes=wf.codes, plan=plan, min_rows=150)
    mkt = engine.prepare_market(o, f, SPOT)
    key = MKEY.replace("futures", "spot")
    null = fn(np.maximum(wf.codes, 0).astype(np.int8), mkt, SPOT, key, n_null=5)
    assert null.n_null == 5 and null.offsets.tolist() != M.rotation_numerators(
        np.random.default_rng(R.test_seed_sequence(MKEY)), 5).tolist()
    bad = wf.codes.copy()
    bad[300] = 1 if bad[300] != 1 else -1
    with pytest.raises(ValueError, match="real_codes"):
        fn(bad, engine.prepare_market(o, f, FUT), FUT, MKEY, n_null=5)
    with pytest.raises(ValueError, match="real_codes"):
        R.label_shuffle_null(X, y, real_codes=np.full(500, 2, np.int8))


def test_machine_verdict_through_evaluate_rule() -> None:
    X, o, y, f, plan, wf = _machine_case(seed=3)
    fn = R.label_shuffle_null(X, y, real_codes=wf.codes, plan=plan, min_rows=150)
    v = R.evaluate_rule(oracle="machine", rule_id="machine", asset="BTCUSDT", positions=M.to_signal(wf, X.index),
                        ohlcv=o, funding=f, cfg=FUT, period="dev", null_fn=fn, n_null=8)
    assert v.test_key == MKEY and v.null.method == "label_shuffle" and v.n_null == 8
    (v2,), summ = R.apply_family([v])
    assert v2.in_family and summ.m == 12 and MKEY not in summ.pending
    d = v2.to_dict()
    assert json.loads(json.dumps(d, allow_nan=False, sort_keys=True)) == d
    assert d["null"]["max_shift_correlation"] is None


def test_circular_null_dict_unchanged_by_machine_fields() -> None:
    _, _, mkt = _market(300, seed=3)
    codes = rs.random_run_codes(np.random.default_rng(3), 300, 5, 30)
    d = R.circular_shift_null(codes, mkt, FUT, "k", n_null=20).to_dict()
    assert "details" not in d and "cloud_codes" not in d and d["max_shift_correlation"] == 0.5


def test_book_and_prophecy_keys_never_enter_the_family() -> None:
    """Pre-registration C6: the Book and prophecy tests are a separate family; m stays 12."""
    assert len(R.DEFAULT_FAMILY) == 12
    for k in R.DEFAULT_FAMILY:
        assert not k.startswith("book|") and "prophecy" not in k and "dev2223" not in k


# ============================================================================ machine task 11: the Machine in the m = 12 family
# Synthetic data only: machine-dev payloads are built in memory with n_null = 3; no real result is read.

AKEYS = R.DEFAULT_FAMILY[:10]
MKEYS = R.DEFAULT_FAMILY[10:]
_FAMILY_FIELDS = ("p_holm", "holm_pass", "status")


def _synthetic_longitudes(idx: pd.DatetimeIndex, seed: int = 5) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    t = np.arange(len(idx), dtype=np.float64)
    speed = {"sun": 0.9856, "moon": 13.176, "mercury": 1.2, "venus": 1.1, "mars": 0.524,
             "jupiter": 0.0831, "saturn": 0.0335}
    cols = list(M.DECISION_LONGITUDE_COLUMNS)
    data = {c: np.mod(rng.uniform(0, 360) + speed[c.removeprefix("lon_")] * t, 360.0) for c in cols}
    return pd.DataFrame(data, index=idx, columns=cols)


def _machine_payload(ohlcv: dict, funding: dict, seed: int = 41) -> dict:
    X = ms.synthetic_features(np.random.default_rng(seed), 1461)
    out = cli.machine_dev_payload(ohlcv=dict(ohlcv), funding=dict(funding), X=X,
                                  longitudes=_synthetic_longitudes(R.dev_days()), n_null=3, n_strong=5, n_prophecy=5)
    return json.loads(json.dumps(out, sort_keys=True, allow_nan=False))  # the file round trip


@pytest.fixture(scope="module")
def machine_reports() -> dict:
    inp = _dev_inputs(rule_ids=R.ASTROLOGER_RULE_IDS)
    payload = _machine_payload(inp.ohlcv, inp.funding)
    mv = R.machine_dev_verdicts(payload, n_null=3)
    src = {"path": "results/machine-dev-x.json", "sha256": "1" * 64}
    old = R._build_dev_report(inp, n_null=20)
    new = R._build_dev_report(R.DevInputs(inp.ohlcv, inp.funding, inp.positions, inp.rules_path, inp.rules_sha256,
                                          machine_verdicts=mv, machine_source=src), n_null=20)
    return {"inp": inp, "payload": payload, "mv": mv, "old": old, "new": new}


def test_apply_family_external_members() -> None:
    rng = np.random.default_rng(3)
    pk = {k: (int(rng.integers(0, 1001)), 1000) for k in R.DEFAULT_FAMILY}
    out, summ = R.apply_family([], external=pk)
    assert out == () and summ.family_complete and summ.pending == ()
    assert dict(summ.holm) == R.holm(pk)
    with pytest.raises(ValueError, match="not a member"):
        R.apply_family([], external={"machine|x|BTCUSDT|futures|1|dev|direction": (1, 10)})
    with pytest.raises(ValueError, match="tuple"):
        R.apply_family([], external={MKEYS[0]: [1, 10]})
    with pytest.raises(ValueError, match="k <= n_null"):
        R.apply_family([], external={MKEYS[0]: (11, 10)})


@PROP
@given(st.lists(st.integers(0, 1000), min_size=10, max_size=10), st.lists(st.integers(0, 1000), min_size=2, max_size=2))
def test_prop_holm_never_rises_when_machine_placeholders_are_filled(ka: list[int], km: list[int]) -> None:
    """Replacing the Machine's p = 1 placeholders by real results keeps every raw p of the Astrologer and can
    only lower or keep every Holm-adjusted p (task 11)."""
    astro = {k: (x, 1000) for k, x in zip(AKEYS, ka)}
    old = R.holm({**astro, **{k: (0, 0) for k in MKEYS}})
    new = R.holm({**astro, **{k: (x, 1000) for k, x in zip(MKEYS, km)}})
    for k in AKEYS:
        assert new[k].p_raw == old[k].p_raw
    for k in R.DEFAULT_FAMILY:
        assert new[k].p_holm <= old[k].p_holm


def _strip(v: dict) -> dict:
    return {k: x for k, x in v.items() if k not in _FAMILY_FIELDS}


def test_dev_report_with_machine_synthetic(machine_reports: dict) -> None:
    old, new, mv = machine_reports["old"], machine_reports["new"], machine_reports["mv"]
    d0, d1 = old.to_dict(), new.to_dict()
    assert R.compare_with_reference(d1, d0) == []
    assert d0["family"]["pending"] == list(MKEYS) and not d0["family"]["family_complete"]
    assert d1["family"]["pending"] == [] and d1["family"]["family_complete"]
    assert d1["meta"]["family"]["family_complete"]
    assert "machine_source" not in d0["meta"] and d1["meta"]["machine_source"]["sha256"] == "1" * 64
    # the Astrologer's verdicts are identical up to the family fields; raw p unchanged in the Holm table
    assert len(d1["verdicts"]) == len(d0["verdicts"]) + 4
    for a, b in zip(d0["verdicts"], d1["verdicts"]):
        assert _strip(a) == _strip(b)
        if a["p_holm"] is not None:
            assert b["p_holm"] <= a["p_holm"]
    for k in AKEYS:
        assert d1["family"]["holm"][k]["p_raw"] == d0["family"]["holm"][k]["p_raw"]
    machine_rows = d1["verdicts"][len(d0["verdicts"]):]
    assert [v["test_key"] for v in machine_rows] == [v["test_key"] for v in mv]
    for v in machine_rows:
        assert "family_member" not in v and "holm_applied" not in v
        if v["test_key"] in MKEYS:
            h = d1["family"]["holm"][v["test_key"]]
            assert v["in_family"] and v["p_holm"] == h["p_holm"] and h["p_raw"] == v["p"]
            assert v["status"] == ("dev_pass" if h["passes"] else "dev_fail")
        else:
            assert v["mode"] == "spot" and not v["in_family"] and v["p_holm"] is None
            assert v["status"] == "descriptive"
    # the family's Holm equals a direct Holm over the twelve (k, n_null)
    pk = {v["test_key"]: (v["k"], v["n_null"]) for v in d1["verdicts"] if v["test_key"] in R.DEFAULT_FAMILY}
    assert {k: h.to_dict() for k, h in R.holm(pk).items()} == d1["family"]["holm"]
    assert json.loads(json.dumps(d1, allow_nan=False, sort_keys=True)) == d1


def test_machine_dev_verdicts_rejects_inconsistent_payloads(machine_reports: dict) -> None:
    import copy

    payload = machine_reports["payload"]
    with pytest.raises(ValueError, match="expected 1000"):
        R.machine_dev_verdicts(payload)  # the synthetic payload has n_null = 3, not N_NULL
    cases = [
        ("BTCUSDT", "futures", "k", lambda v: v["k"] + 1, "recompute"),
        ("BTCUSDT", "futures", "holm_applied", lambda v: True, "holm_applied"),
        ("ETHUSDT", "spot", "test_key", lambda v: v["test_key"].replace("spot", "futures"), "test_key"),
        ("ETHUSDT", "futures", "period", lambda v: "test", "period"),
    ]
    for a, mode, name, change, msg in cases:
        bad = copy.deepcopy(payload)
        v = bad["machine"][a]["verdicts"][mode]
        v[name] = change(v)
        with pytest.raises(ValueError, match=msg):
            R.machine_dev_verdicts(bad, n_null=3)
    bad = copy.deepcopy(payload)
    bad["meta"]["period"]["end_utc_exclusive"] = "2026-11-01T00:00:00Z"
    with pytest.raises(ValueError, match="Development period"):
        R.machine_dev_verdicts(bad, n_null=3)
    bad = copy.deepcopy(payload)
    del bad["machine"]["ETHUSDT"]["verdicts"]["spot"]
    with pytest.raises(ValueError, match="exactly the modes"):
        R.machine_dev_verdicts(bad, n_null=3)


def test_dev_report_refuses_machine_results_of_other_data(machine_reports: dict) -> None:
    inp = machine_reports["inp"]
    other = _dev_inputs(rule_ids=R.ASTROLOGER_RULE_IDS[:1], seed=9)
    mv = R.machine_dev_verdicts(_machine_payload(other.ohlcv, other.funding), n_null=3)
    with pytest.raises(ValueError, match="different market data"):
        R._build_dev_report(R.DevInputs(inp.ohlcv, inp.funding, inp.positions, "r", "0", machine_verdicts=mv),
                            n_null=5)
    with pytest.raises(ValueError, match="do not cover"):
        R._build_dev_report(R.DevInputs(inp.ohlcv, inp.funding, inp.positions, "r", "0",
                                        machine_verdicts=machine_reports["mv"][:2]), n_null=5)


def test_compare_with_reference_flags_changes(machine_reports: dict) -> None:
    import copy

    d0, d1 = machine_reports["old"].to_dict(), machine_reports["new"].to_dict()
    bad = copy.deepcopy(d1)
    bad["verdicts"][0]["p"] = bad["verdicts"][0]["p"] / 2
    assert any("field 'p' differs" in p for p in R.compare_with_reference(bad, d0))
    bad = copy.deepcopy(d1)
    bad["family"]["holm"][AKEYS[0]]["p_raw"] = 0.5
    bad["family"]["holm"][AKEYS[0]]["p_holm"] = 2.0
    probs = R.compare_with_reference(bad, d0)
    assert any("raw p changed" in p for p in probs) and any("rose" in p for p in probs)
    bad = copy.deepcopy(d1)
    bad["verdicts"] = bad["verdicts"][1:]
    assert any("missing from the new report" in p for p in R.compare_with_reference(bad, d0))


def test_cli_dev_report_with_machine_and_reference(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import functools
    import hashlib

    from astral_autopsy import market

    _patch_loaders(monkeypatch)
    t0, t1 = market.DEV_START, market.DEV_END
    ohlcv = {s: market.load_ohlcv(s, t0, t1) for s in market.SYMBOLS}
    funding = {s: market.daily_funding(market.load_funding(s, t0, t1), t0, t1) for s in market.SYMBOLS}
    mfile = tmp_path / "machine-dev.json"
    mfile.write_text(json.dumps(_machine_payload(ohlcv, funding), sort_keys=True), encoding="utf-8")
    monkeypatch.setattr(R, "machine_dev_verdicts", functools.partial(R.machine_dev_verdicts, n_null=3))
    old, new = tmp_path / "old.json", tmp_path / "out" / "new.json"
    assert cli.main(["dev-report", "--out", str(old)]) == 0
    assert cli.main(["dev-report", "--out", str(new), "--machine", str(mfile), "--reference", str(old)]) == 0
    d0, d1 = json.loads(old.read_text(encoding="utf-8")), json.loads(new.read_text(encoding="utf-8"))
    assert R.compare_with_reference(d1, d0) == [] and d1["family"]["family_complete"]
    assert d1["meta"]["machine_source"]["sha256"] == hashlib.sha256(mfile.read_bytes()).hexdigest()
    assert str(tmp_path) not in new.read_text(encoding="utf-8")
    # an unusable machine file or a disagreeing reference: exit code, nothing written
    bad = tmp_path / "bad.json"
    bad.write_text("{}", encoding="utf-8")
    out2 = tmp_path / "o2" / "r.json"
    assert cli.main(["dev-report", "--out", str(out2), "--machine", str(bad)]) == 8
    assert cli.main(["dev-report", "--out", str(out2), "--machine", str(tmp_path / "none.json")]) == 8
    d0["verdicts"][0]["k"] += 1
    ref = tmp_path / "ref.json"
    ref.write_text(json.dumps(d0), encoding="utf-8")
    assert cli.main(["dev-report", "--out", str(out2), "--machine", str(mfile), "--reference", str(ref)]) == 10
    assert not out2.exists()
