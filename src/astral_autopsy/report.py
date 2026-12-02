"""Statistics of the autopsy: Sharpe, the Chance null, p-values, Holm, detection limits, verdicts.

Entertainment and educational project. Not financial advice. There is no scientific evidence that
astrology predicts returns. Paper trading only: no exchange accounts, no API keys, no order
endpoints. This module computes statistics on paper-account returns the engine has simulated.

Pure: no file, network, clock or environment access and no global random state
(see .kiro/specs/report/design.md). Every pinned value below is pre-registered in
.kiro/specs/report/requirements.md; changing one is a new analysis.
"""

from __future__ import annotations

import hashlib
import math
import struct
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from fractions import Fraction
from types import MappingProxyType
from typing import Any

import numpy as np
import pandas as pd

from astral_autopsy import engine, market
from astral_autopsy.engine import EngineConfig, MarketArrays

# ---------------------------------------------------------------------------- pinned constants

ANNUALISATION_DAYS = 365
SHARPE_DDOF = 1
RISK_FREE_DAILY = 0.0
N_NULL = 1000
ALPHA = 0.05
MIN_SHIFT_DAYS = 30
MAX_SHIFT_CORRELATION = 0.5  # compared exactly as 2*(T*S_k - s^2) > T*Q - s^2
REPORT_BASE_SEED = 20261201
POWER_Z = 2.8
NULL_QUANTILES = (0.05, 0.25, 0.5, 0.75, 0.95)
CLOUD_SAMPLE_SIZE = 100
MAX_FAMILY_SIZE = 50

ASTROLOGER_RULE_IDS = (
    "lunar-new-long-full-short",
    "mercury-retrograde-short",
    "lunar-eclipse-bearish-window",
    "venus-jupiter-benefic-long",
    "mars-saturn-hard-aspect-short",
)
DEFAULT_FAMILY: tuple[str, ...] = (
    *(f"astrologer|{r}|{a}|futures|1|dev|direction" for r in ASTROLOGER_RULE_IDS for a in ("BTCUSDT", "ETHUSDT")),
    "machine|machine|BTCUSDT|futures|1|dev|direction",
    "machine|machine|ETHUSDT|futures|1|dev|direction",
)
DEFAULT_FAMILY_PENDING_OWNER = False  # confirmed by the owner on 2026-12-01 (option a, m = 12), before any dev result

QUESTIONS = ("direction", "conviction")
PERIODS = ("dev", "test")
DEV_MODES = ("spot", "futures")
BUY_AND_HOLD_RULE_ID = "buy-and-hold"
DISCLAIMER = (
    "Entertainment and educational project. Not financial advice. There is no scientific evidence "
    "that astrology predicts returns. The literature reports small, contested lunar-phase and "
    "Mercury-retrograde effects in equities (usually explained by investor beliefs, not causation). "
    "Crypto evidence is weak. Paper trading only: no exchange accounts, no API keys, no order "
    "endpoints. Shorts, leverage and funding are simulated from public historical data."
)


# ---------------------------------------------------------------------------- helpers


def test_key(oracle: str, rule_id: str, asset: str, mode: str, leverage: int, period: str, question: str) -> str:
    """The Test key ``"{oracle}|{rule_id}|{asset}|{mode}|{leverage}|{period}|{question}"``."""
    parts = {"oracle": oracle, "rule_id": rule_id, "asset": asset, "mode": mode, "period": period, "question": question}
    for name, v in parts.items():
        if not isinstance(v, str) or not v or "|" in v:
            raise ValueError(f"{name} {v!r} must be a non-empty str without '|'")
    if isinstance(leverage, bool) or not isinstance(leverage, (int, np.integer)) or int(leverage) not in engine.LEVERAGES:
        raise ValueError(f"leverage {leverage!r} must be an int in {engine.LEVERAGES}")
    if mode not in engine.MODES:
        raise ValueError(f"mode {mode!r} is not one of {engine.MODES}")
    if period not in PERIODS:
        raise ValueError(f"period {period!r} is not one of {PERIODS}")
    if question not in QUESTIONS:
        raise ValueError(f"question {question!r} is not one of {QUESTIONS}")
    return f"{oracle}|{rule_id}|{asset}|{mode}|{int(leverage)}|{period}|{question}"


test_key.__test__ = False  # type: ignore[attr-defined]  # not a pytest test when imported


def _ro(a: np.ndarray) -> np.ndarray:
    a = np.array(a, copy=True)
    a.flags.writeable = False
    return a


def _f(x: float | None) -> float | None:
    """A finite float or None (JSON-safe)."""
    if x is None:
        return None
    x = float(x)
    return x if math.isfinite(x) else None


def _iso(ts: pd.Timestamp | None) -> str | None:
    if ts is None or (isinstance(ts, float) and math.isnan(ts)) or ts is pd.NaT:
        return None
    t = pd.Timestamp(ts)
    if t.tzinfo is None:
        raise ValueError(f"timestamp {ts!r} is not timezone-aware")
    return t.tz_convert("UTC").strftime("%Y-%m-%dT%H:%M:%SZ")


def _plain(v: Any) -> Any:
    """Convert a value to plain JSON types (dict, list, str, int, float, bool, None)."""
    if v is None or isinstance(v, (bool, str)):
        return v
    if isinstance(v, (np.bool_,)):
        return bool(v)
    if isinstance(v, (int, np.integer)):
        return int(v)
    if isinstance(v, (float, np.floating)):
        return _f(float(v))
    if isinstance(v, pd.Timestamp):
        return _iso(v)
    if isinstance(v, np.ndarray):
        return [_plain(x) for x in v.tolist()]
    if isinstance(v, Mapping):
        return {str(k): _plain(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_plain(x) for x in v]
    if hasattr(v, "to_dict"):
        return v.to_dict()
    raise ValueError(f"value {v!r} of type {type(v).__name__} is not JSON-serialisable")


# ---------------------------------------------------------------------------- Sharpe (Req 2, 3)


def sharpe(returns: np.ndarray) -> float | np.ndarray:
    """Annualised Sharpe: sqrt(365) * mean(r - rf) / sd(r, ddof=1); an all-zero series gives 0.0.

    Accepts one series (1D) or one series per row (2D). Raises ValueError for fewer than 2
    values, NaN or infinite values, or a constant non-zero series (Req 3.2).
    """
    x = np.asarray(returns, dtype=np.float64)
    if x.ndim not in (1, 2):
        raise ValueError(f"returns must be 1D or 2D, got ndim {x.ndim}")
    if x.shape[-1] < 2:
        raise ValueError(f"returns need at least 2 values per series, got {x.shape[-1]}")
    if not np.isfinite(x).all():
        raise ValueError("returns contain NaN or infinite values")
    x2 = np.ascontiguousarray(x.reshape(1, -1) if x.ndim == 1 else x)
    mu = x2.mean(axis=-1) - RISK_FREE_DAILY
    sd = x2.std(axis=-1, ddof=SHARPE_DDOF)
    all_zero = (x2 == 0.0).all(axis=-1)
    # Req 3.2 is about exactly equal values; the float sd of such a series need not be exactly 0
    # (the mean of ten 0.01 values is not exactly 0.01), so equality is tested on the values.
    const_nonzero = (x2 == x2[:, :1]).all(axis=-1) & ~all_zero
    if const_nonzero.any():
        row = int(np.flatnonzero(const_nonzero)[0])
        raise ValueError(f"returns row {row} is constant and non-zero ({x2[row, 0]!r}); Sharpe would be infinite")
    underflow = (sd == 0.0) & ~all_zero
    if underflow.any():
        row = int(np.flatnonzero(underflow)[0])
        raise ValueError(f"returns row {row} has a sample s.d. that underflows to 0; Sharpe is undefined")
    out = np.zeros(x2.shape[0], dtype=np.float64)
    ok = sd > 0.0
    np.divide(mu, sd, out=out, where=ok)
    out = np.where(ok, math.sqrt(ANNUALISATION_DAYS) * out, 0.0)
    if not np.isfinite(out).all():  # pragma: no cover - guarded above; never report NaN/inf
        raise ValueError("Sharpe is not finite")
    return float(out[0]) if x.ndim == 1 else out


# ---------------------------------------------------------------------------- p-value (Req 7)


def p_value(real: float, null: np.ndarray) -> tuple[float, int, int]:
    """One-sided p = (k + 1) / (n + 1), k = #(null >= real), ties against the rule. Returns (p, k, n)."""
    r = float(real)
    if not math.isfinite(r):
        raise ValueError(f"real Sharpe {real!r} must be finite")
    a = np.asarray(null, dtype=np.float64)
    if a.ndim != 1:
        raise ValueError(f"null must be 1D, got ndim {a.ndim}")
    if not np.isfinite(a).all():
        raise ValueError("null contains NaN or infinite values")
    n = int(a.size)
    k = int(np.count_nonzero(a >= r))
    return float(Fraction(k + 1, n + 1)), k, n


def beats_and_rank(k: int, n_null: int) -> tuple[int, float | None]:
    """(beats, rank_pct): null values strictly below the real one, and 100 * beats / n_null."""
    _check_kn(k, n_null, "k/n_null")
    beats = n_null - k
    return beats, (100.0 * beats / n_null if n_null else None)


def _check_kn(k: Any, n: Any, key: str) -> None:
    for name, v in (("k", k), ("n_null", n)):
        if isinstance(v, bool) or not isinstance(v, (int, np.integer)):
            raise ValueError(f"{key}: {name} {v!r} must be an int")
    if not 0 <= int(k) <= int(n):
        raise ValueError(f"{key}: need 0 <= k <= n_null, got k={k!r}, n_null={n!r}")


# ---------------------------------------------------------------------------- Holm (Req 8)


@dataclass(frozen=True)
class HolmResult:
    p_raw: float
    p_holm: float
    passes: bool
    rank: int  # 1 = smallest raw p

    def to_dict(self) -> dict:
        return {"p_raw": self.p_raw, "p_holm": self.p_holm, "passes": self.passes, "rank": self.rank}


def _alpha_fraction(alpha: float) -> Fraction:
    if isinstance(alpha, bool) or not isinstance(alpha, (int, float)) or not 0 < float(alpha) < 1:
        raise ValueError(f"alpha {alpha!r} must be a number in (0, 1)")
    return Fraction(str(alpha))


def holm(pk: Mapping[str, tuple[int, int]], alpha: float = ALPHA) -> dict[str, HolmResult]:
    """Holm step-down with exact fractions; input is {test_key: (k, n_null)}."""
    a = _alpha_fraction(alpha)
    if not isinstance(pk, Mapping):
        raise ValueError("pk must be a mapping of test key -> (k, n_null)")
    keys = list(pk.keys())
    if len(keys) != len(set(keys)):
        raise ValueError(f"family has duplicate keys: {keys!r}")
    if len(keys) > MAX_FAMILY_SIZE:
        raise ValueError(f"family has {len(keys)} tests; at most {MAX_FAMILY_SIZE} can ever pass with N = {N_NULL}")
    fr: dict[str, Fraction] = {}
    for key, v in pk.items():
        if not isinstance(key, str) or not key:
            raise ValueError(f"test key {key!r} must be a non-empty str")
        if not isinstance(v, tuple) or len(v) != 2:
            raise ValueError(f"{key}: value {v!r} must be a (k, n_null) tuple")
        _check_kn(v[0], v[1], key)
        fr[key] = Fraction(int(v[0]) + 1, int(v[1]) + 1)
    order = sorted(keys, key=lambda kk: (fr[kk], kk))
    m = len(order)
    running = Fraction(0)
    out: dict[str, HolmResult] = {}
    for i, key in enumerate(order, start=1):
        running = max(running, (m - i + 1) * fr[key])
        adj = min(Fraction(1), running)
        out[key] = HolmResult(p_raw=float(fr[key]), p_holm=float(adj), passes=bool(adj < a), rank=i)
    return {k: out[k] for k in keys}


# ---------------------------------------------------------------------------- shifts and offsets (Req 4, 5, 6)


def _check_code_series(codes: Any) -> np.ndarray:
    if not isinstance(codes, np.ndarray) or codes.ndim != 1:
        raise ValueError("codes must be a 1D numpy integer array")
    if not np.issubdtype(codes.dtype, np.integer):
        raise ValueError(f"codes must have an integer dtype, got {codes.dtype}")
    if codes.size < 2:
        raise ValueError(f"codes need at least 2 Days, got {codes.size}")
    if codes.min() < -1 or codes.max() > 1:
        raise ValueError("codes must be in {-1, 0, 1}")
    return codes


def shift_codes(codes: np.ndarray, offsets: np.ndarray | int) -> np.ndarray:
    """Circular shift d'_t = d_{(t - k) mod T} (numpy.roll); (T,) for an int, (n, T) for an array."""
    d = _check_code_series(codes)
    T = d.size
    if isinstance(offsets, (int, np.integer)) and not isinstance(offsets, (bool, np.bool_)):
        return np.roll(d, int(offsets) % T).astype(np.int8)
    off = np.asarray(offsets)
    if off.ndim != 1 or not np.issubdtype(off.dtype, np.integer):
        raise ValueError("offsets must be an int or a 1D integer array")
    idx = (np.arange(T, dtype=np.int64)[None, :] - off.astype(np.int64)[:, None]) % T
    return d.astype(np.int8)[idx]


def circular_autocov_sums(codes: np.ndarray) -> np.ndarray:
    """S_k = sum_t d_t d_{(t-k) mod T} for k = 0..T-1, exact int64, no Python loop over Days."""
    d = _check_code_series(codes).astype(np.int64)
    T = d.size
    W = np.lib.stride_tricks.sliding_window_view(np.concatenate([d, d]), T)[:T]
    return W @ d


def _is_constant(codes: np.ndarray) -> bool:
    return bool((codes == codes[0]).all())


def admissible_offsets(codes: np.ndarray) -> np.ndarray:
    """Offsets k with MIN_SHIFT_DAYS <= k <= T - MIN_SHIFT_DAYS and rho(k) <= MAX_SHIFT_CORRELATION.

    The correlation test is evaluated in exact integers: excluded when 2 (T S_k - s^2) > T Q - s^2.
    Uses positions only, never prices. Ascending int64.
    """
    d = _check_code_series(codes).astype(np.int64)
    T = int(d.size)
    if _is_constant(d):
        return np.zeros(0, dtype=np.int64)
    S = circular_autocov_sums(d)
    s = int(d.sum())
    Q = int((d * d).sum())
    D = T * Q - s * s
    k = np.arange(T, dtype=np.int64)
    in_range = (k >= MIN_SHIFT_DAYS) & (k <= T - MIN_SHIFT_DAYS)
    # MAX_SHIFT_CORRELATION = 0.5 = 1/2  ->  rho > 1/2  <=>  2 (T S_k - s^2) > D
    num, den = Fraction(str(MAX_SHIFT_CORRELATION)).as_integer_ratio()
    too_similar = den * (T * S - s * s) > num * D
    return np.flatnonzero(in_range & ~too_similar).astype(np.int64)


def test_seed_sequence(key: str) -> np.random.SeedSequence:
    """SeedSequence([REPORT_BASE_SEED, *first 16 bytes of sha256(key) as 4 big-endian uint32])."""
    if not isinstance(key, str) or not key:
        raise ValueError(f"test key {key!r} must be a non-empty str")
    words = struct.unpack(">4I", hashlib.sha256(key.encode("utf-8")).digest()[:16])
    return np.random.SeedSequence([REPORT_BASE_SEED, *words])


test_seed_sequence.__test__ = False  # type: ignore[attr-defined]


def null_offsets(codes: np.ndarray, key: str, n_null: int = N_NULL) -> tuple[np.ndarray, str, int]:
    """(offsets, method, n_admissible); a fresh Generator from the key on every call."""
    d = _check_code_series(codes)
    if isinstance(n_null, bool) or not isinstance(n_null, (int, np.integer)) or n_null < 1:
        raise ValueError(f"n_null {n_null!r} must be an int >= 1")
    rng = np.random.default_rng(test_seed_sequence(key))
    if _is_constant(d):
        return np.zeros(0, dtype=np.int64), "degenerate_constant", 0
    adm = admissible_offsets(d)
    if adm.size == 0:
        raise ValueError(f"{key}: no admissible circular-shift offset for a non-constant code series of {d.size} Days")
    if adm.size >= n_null:
        return rng.choice(adm, size=int(n_null), replace=False).astype(np.int64), "circular_shift", int(adm.size)
    return adm.copy(), "circular_shift_exhaustive", int(adm.size)


# ---------------------------------------------------------------------------- null (Req 4)


@dataclass(frozen=True)
class NullResult:
    method: str
    sharpes: np.ndarray  # (n_null,) drawn order, read-only
    offsets: np.ndarray  # (n_null,) drawn order (empty for degenerate)
    n_admissible: int
    n_liquidated: int
    min_shift_days: int = MIN_SHIFT_DAYS
    max_shift_correlation: float | None = MAX_SHIFT_CORRELATION  # None for a label null (machine A10)
    details: Mapping[str, Any] | None = None  # optional method details (label null: scheme, sklearn version)
    cloud_codes: np.ndarray | None = None  # label null: codes of the first CLOUD_SAMPLE_SIZE draws; not exported here

    @property
    def n_null(self) -> int:
        return int(self.sharpes.size)

    def summary(self) -> dict:
        s = np.asarray(self.sharpes, dtype=np.float64)
        n = s.size
        q = {str(p): (float(np.quantile(s, p, method="linear")) if n else None) for p in NULL_QUANTILES}
        return {
            "median": float(np.median(s)) if n else None,
            "mean": float(s.mean()) if n else None,
            "sd": float(s.std(ddof=1)) if n >= 2 else None,
            "quantiles": q,
        }

    def to_dict(self) -> dict:
        out = {
            "method": self.method,
            "n_null": self.n_null,
            "n_admissible": int(self.n_admissible),
            "n_liquidated": int(self.n_liquidated),
            "min_shift_days": int(self.min_shift_days),
            "max_shift_correlation": None if self.max_shift_correlation is None else float(self.max_shift_correlation),
            "offsets": [int(x) for x in self.offsets.tolist()],
            "sharpes": [_f(x) for x in self.sharpes.tolist()],
        }
        if self.details is not None:  # absent for the circular-shift null: its output is unchanged
            out["details"] = _plain(dict(self.details))
        out.update(_plain(self.summary()))
        return out


def _liquidated_rows(R: np.ndarray) -> int:
    return int(np.count_nonzero((R == -1.0).any(axis=-1))) if R.size else 0


def circular_shift_null(
    codes: np.ndarray, market: MarketArrays, cfg: EngineConfig, key: str, *, n_null: int = N_NULL
) -> NullResult:
    """Chance for a state-window rule: shifted code series through one batched engine.returns_fast."""
    offsets, method, n_adm = null_offsets(codes, key, n_null)
    if method == "degenerate_constant":
        return NullResult(method, _ro(np.zeros(0)), _ro(offsets), 0, 0)
    R = engine.returns_fast(market, shift_codes(codes, offsets), cfg)
    S = sharpe(R)
    return NullResult(method, _ro(S), _ro(offsets), n_adm, _liquidated_rows(R))


def null_equity_curves(
    market: MarketArrays, codes: np.ndarray, cfg: EngineConfig, offsets: np.ndarray, initial_equity: float | None = None
) -> np.ndarray:
    """Equity curves (n, T) of the given offsets: E_0 then E_0 * cumprod(1 + r)."""
    e0 = cfg.initial_equity if initial_equity is None else float(initial_equity)
    if not math.isfinite(e0) or e0 <= 0:
        raise ValueError(f"initial_equity {initial_equity!r} must be finite and > 0")
    off = np.asarray(offsets, dtype=np.int64).reshape(-1)
    T = len(market.open)
    if off.size == 0:
        return np.zeros((0, T))
    R = engine.returns_fast(market, shift_codes(codes, off), cfg)
    out = np.empty((off.size, T), dtype=np.float64)
    out[:, 0] = e0
    out[:, 1:] = e0 * np.cumprod(1.0 + R, axis=1)
    return out


def label_shuffle_null(X: pd.DataFrame, y: pd.Series, *, real_codes: np.ndarray, plan: Any = None,
                       min_rows: int | None = None, period_slice: slice | None = None) -> NullFn:
    """Chance for the Machine (machine Req 10.8): label-rotated walk-forward retrainings.

    Returns ``null_fn(codes, market, cfg, test_key, *, n_null=N_NULL) -> NullResult``. The numerators
    are drawn from the report's per-Test Generator; every draw retrains the complete walk-forward on
    the same Feature matrix with each Training window's Labels rotated, and all draws go through one
    batched ``engine.returns_fast``. ``plan`` and ``min_rows`` exist for short synthetic tests only.

    ``period_slice`` (final evaluation, machine Req 12.2): ``X``, ``y`` and ``real_codes`` span the whole
    continued walk-forward, while ``codes`` and ``market`` cover only the Days ``period_slice`` selects;
    each draw's codes are cut to the same Days before the engine run. ``None`` (every development use)
    changes nothing.
    """
    from astral_autopsy import machine  # report depends on machine (structure steering); lazy: sklearn is heavy

    real = np.asarray(real_codes)
    if real.ndim != 1 or not np.issubdtype(real.dtype, np.integer) or (real.size and (real.min() < -1 or real.max() > 1)):
        raise ValueError("real_codes must be a 1D integer array in {-1, 0, 1}")
    if period_slice is not None and (not isinstance(period_slice, slice) or period_slice.step not in (None, 1)):
        raise ValueError(f"period_slice {period_slice!r} must be a contiguous slice")
    cut = slice(None) if period_slice is None else period_slice
    real = _ro(real.astype(np.int8)[cut])
    kw: dict[str, Any] = {}
    if plan is not None:
        kw["plan"] = plan
    if min_rows is not None:
        kw["min_rows"] = min_rows

    def null_fn(codes: np.ndarray, market: MarketArrays, cfg: EngineConfig, key: str, *,
                n_null: int = N_NULL) -> NullResult:
        expected = np.maximum(real, 0).astype(np.int8) if cfg.mode == "spot" else real
        c = np.asarray(codes)
        if c.shape != expected.shape or not np.array_equal(c, expected):
            diff = np.flatnonzero(c != expected) if c.shape == expected.shape else np.array([0])
            raise ValueError(
                f"{key}: codes differ from the Machine's real_codes after the {cfg.mode} mapping "
                f"(first difference at Day {int(diff[0])})"
            )
        rng = np.random.default_rng(test_seed_sequence(key))
        U = machine.rotation_numerators(rng, n_null)
        null, _ = machine.null_codes(X, y, U, **kw)
        null = np.ascontiguousarray(null[:, cut])
        R = engine.returns_fast(market, null, cfg)
        S = sharpe(R)
        details = MappingProxyType({
            "scheme": machine.NULL_SCHEME,
            "rotation_denominator": machine.ROTATION_DENOMINATOR,
            "sklearn_version": machine.SKLEARN_VERSION,
            **({} if period_slice is None else {"continued_walk_forward": True}),
        })
        return NullResult(
            method=machine.NULL_METHOD, sharpes=_ro(S), offsets=_ro(U),
            n_admissible=machine.ROTATION_U_MAX - machine.ROTATION_U_MIN + 1, n_liquidated=_liquidated_rows(R),
            min_shift_days=machine.MIN_ROTATION_DAYS, max_shift_correlation=None, details=details,
            cloud_codes=_ro(null[:CLOUD_SAMPLE_SIZE]),
        )

    return null_fn


# ---------------------------------------------------------------------------- detection limits (Req 9)


@dataclass(frozen=True)
class DetectionLimits:
    n_active: int
    sigma_asset: float
    mde_analytic: float | None
    m: int
    k_max: int
    s_star: float | None
    null_median: float | None
    sd_real: float | None
    mde_perm: float | None
    headline: str | None
    reasons: tuple[str, ...] = ()

    def to_dict(self) -> dict:
        pct = lambda x: None if x is None else 100.0 * x  # noqa: E731
        return {
            "n_active": int(self.n_active),
            "sigma_asset": _f(self.sigma_asset),
            "mde_analytic": _f(self.mde_analytic),
            "mde_analytic_pct": _f(pct(self.mde_analytic)),
            "m": int(self.m),
            "k_max": int(self.k_max),
            "s_star": _f(self.s_star),
            "null_median": _f(self.null_median),
            "sd_real": _f(self.sd_real),
            "mde_perm": _f(self.mde_perm),
            "mde_perm_pct": _f(pct(self.mde_perm)),
            "headline": self.headline,
            "reasons": list(self.reasons),
        }


def k_max_for(n_null: int, m: int, alpha: float = ALPHA) -> int:
    """Largest k with m (k + 1) / (n_null + 1) < alpha: ceil(alpha (n_null + 1) / m) - 2, exact."""
    a = _alpha_fraction(alpha)
    x = a * (int(n_null) + 1) / int(m)
    return -((-x.numerator) // x.denominator) - 2


def detection_limits(
    *,
    null_sharpes: np.ndarray,
    real_returns: np.ndarray,
    n_active: int,
    sigma_asset: float,
    m: int,
    alpha: float = ALPHA,
) -> DetectionLimits:
    """Analytic (brief) and permutation (Holm bar) detection limits, fractions per active Day."""
    if isinstance(n_active, bool) or not isinstance(n_active, (int, np.integer)) or n_active < 0:
        raise ValueError(f"n_active {n_active!r} must be an int >= 0")
    if isinstance(m, bool) or not isinstance(m, (int, np.integer)) or not 1 <= m <= MAX_FAMILY_SIZE:
        raise ValueError(f"m {m!r} must be an int in [1, {MAX_FAMILY_SIZE}]")
    sig = float(sigma_asset)
    if not math.isfinite(sig) or sig < 0:
        raise ValueError(f"sigma_asset {sigma_asset!r} must be finite and >= 0")
    null = np.asarray(null_sharpes, dtype=np.float64).reshape(-1)
    r = np.asarray(real_returns, dtype=np.float64).reshape(-1)
    if r.size < 2 or not np.isfinite(r).all():
        raise ValueError("real_returns need at least 2 finite values")
    if not np.isfinite(null).all():
        raise ValueError("null_sharpes contain NaN or infinite values")
    n_active = int(n_active)
    reasons: list[str] = []
    mde_a = None
    if n_active == 0:
        reasons.append("no_active_days")
    else:
        mde_a = POWER_Z * sig / math.sqrt(n_active)
    n = int(null.size)
    k_max = k_max_for(n, int(m), alpha)
    s_star = None
    if k_max < 0 or k_max >= n:
        reasons.append("null_too_small")
    else:
        s_star = float(np.sort(null)[::-1][k_max])
    median = float(np.median(null)) if n else None
    sd_real = float(np.std(r, ddof=SHARPE_DDOF))
    mde_p = None
    if sd_real == 0.0:
        reasons.append("zero_sd_real")
    if s_star is not None and n_active > 0 and sd_real > 0.0:
        gap = s_star - median
        if gap <= 0:
            reasons.append("non_positive_gap")
        mde_p = gap * sd_real / math.sqrt(ANNUALISATION_DAYS) * (r.size / n_active)
    headline = "permutation" if mde_p is not None else ("analytic" if mde_a is not None else None)
    return DetectionLimits(
        n_active=n_active, sigma_asset=sig, mde_analytic=mde_a, m=int(m), k_max=int(k_max), s_star=s_star,
        null_median=median, sd_real=sd_real, mde_perm=mde_p, headline=headline, reasons=tuple(reasons),
    )


def sigma_asset(ohlcv: pd.DataFrame) -> float:
    """Sample s.d. (ddof=1) of close-to-close simple returns C_i / C_{i-1} - 1 over the frame."""
    c = ohlcv["close"].to_numpy(dtype=np.float64)
    if c.size < 3:
        raise ValueError(f"ohlcv needs at least 3 Days for sigma_asset, got {c.size}")
    return float(np.std(c[1:] / c[:-1] - 1.0, ddof=1))


# ---------------------------------------------------------------------------- verdict (Req 10, 11)

NullFn = Callable[..., NullResult]


@dataclass(frozen=True)
class Verdict:
    test_key: str
    oracle: str
    rule_id: str
    asset: str
    mode: str
    leverage: int
    period: str
    question: str
    dev: Mapping[str, Any]
    null: NullResult
    p: float
    k: int
    n_null: int
    beats: int
    rank_pct: float | None
    in_family: bool
    p_holm: float | None
    holm_pass: bool | None
    detection: DetectionLimits
    buy_and_hold: Mapping[str, Any] | None
    untestable: bool
    untestable_reason: str | None
    warnings: tuple[str, ...]
    status: str
    test_period: Mapping[str, Any] = field(default_factory=lambda: MappingProxyType({"status": "sealed"}))
    alive: bool | None = None

    def to_dict(self) -> dict:
        return {
            "test_key": self.test_key,
            "oracle": self.oracle,
            "rule_id": self.rule_id,
            "asset": self.asset,
            "mode": self.mode,
            "leverage": int(self.leverage),
            "period": self.period,
            "question": self.question,
            "dev": _plain(dict(self.dev)),
            "null": self.null.to_dict(),
            "p": float(self.p),
            "k": int(self.k),
            "n_null": int(self.n_null),
            "beats": int(self.beats),
            "rank_pct": _f(self.rank_pct),
            "in_family": bool(self.in_family),
            "p_holm": _f(self.p_holm),
            "holm_pass": None if self.holm_pass is None else bool(self.holm_pass),
            "detection": self.detection.to_dict(),
            "buy_and_hold": _plain(dict(self.buy_and_hold)) if self.buy_and_hold is not None else None,
            "untestable": bool(self.untestable),
            "untestable_reason": self.untestable_reason,
            "warnings": list(self.warnings),
            "status": self.status,
            "test_period": _plain(dict(self.test_period)),
            "alive": self.alive,
        }


def _as_frame(positions: Any) -> pd.DataFrame:
    """A Positions frame, or a rules.Signal (duck-typed through to_positions_frame)."""
    if isinstance(positions, pd.DataFrame):
        return positions
    to_frame = getattr(positions, "to_positions_frame", None)
    if callable(to_frame):
        frame = to_frame()
        if isinstance(frame, pd.DataFrame):
            return frame
    raise ValueError(f"positions must be a Positions frame or a Signal, got {type(positions).__name__}")


def position_codes(positions: Any, mode: str) -> np.ndarray:
    """Position codes (LONG 1, FLAT 0, SHORT -1) of a Positions frame, after the spot mapping."""
    if mode not in engine.MODES:
        raise ValueError(f"mode {mode!r} is not one of {engine.MODES}")
    frame = _as_frame(positions)
    pos = frame["position"].to_numpy(dtype=object)
    bad = [v for v in pos.tolist() if not (isinstance(v, str) and v in engine.POSITIONS)]
    if bad:
        raise ValueError(f"positions hold values outside {engine.POSITIONS}: {bad[:5]!r}")
    codes = np.select([pos == "LONG", pos == "SHORT"], [1, -1], 0).astype(np.int8)
    return np.maximum(codes, 0).astype(np.int8) if mode == "spot" else codes


def _max_drawdown(E: np.ndarray) -> float:
    peak = np.maximum.accumulate(E)
    dd = np.where(peak > 0, 1.0 - E / np.where(peak > 0, peak, 1.0), 0.0)
    return float(max(0.0, dd.max()))


def _run_metrics(res: engine.EngineResult, codes: np.ndarray) -> dict:
    r = res.returns.to_numpy(dtype=np.float64)
    E = res.equity.to_numpy(dtype=np.float64)
    held = codes[:-1]  # held on Days 1..T-1 by the decisions of Days 0..T-2, before any liquidation
    liq = res.liquidation
    return {
        "sharpe": sharpe(r),
        "mean_daily_return": float(r.mean()),
        "sd_daily_return": float(r.std(ddof=1)),
        "total_return": float(E[-1] / E[0] - 1.0),
        "max_drawdown": _max_drawdown(E),
        "n_days": int(r.size),
        "n_active": int(np.count_nonzero(held)),
        "n_long_days": int(np.count_nonzero(held > 0)),
        "n_short_days": int(np.count_nonzero(held < 0)),
        "trade_count": int(len(res.trades)),
        "liquidated": liq is not None,
        "liquidation_day_utc": _iso(liq.day_utc) if liq is not None else None,
    }


run_metrics = _run_metrics
run_metrics.__doc__ = (
    "Descriptive metrics of one engine run (Sharpe, total return, drawdown, counts); public alias of "
    "_run_metrics for the export at 2x and 3x. Same function, no statistics change."
)


def buy_and_hold(ohlcv: pd.DataFrame, funding: pd.DataFrame | None, cfg: EngineConfig) -> dict:
    """All-LONG reference in the same mode at 1x; reference only, never in a verdict."""
    cfg1 = replace(cfg, leverage=1)
    idx = ohlcv.index
    frame = pd.DataFrame(
        {"position": ["LONG"] * len(idx), "rule_id": [BUY_AND_HOLD_RULE_ID] * len(idx), "reason_event_id": [None] * len(idx)},
        index=idx.copy(),
    )
    res = engine.run(ohlcv, frame, funding, cfg1)
    E = res.equity.to_numpy(dtype=np.float64)
    return {
        "label": "reference_only",
        "mode": cfg1.mode,
        "leverage": 1,
        "sharpe": sharpe(res.returns.to_numpy(dtype=np.float64)),
        "total_return": float(E[-1] / E[0] - 1.0),
    }


def evaluate_rule(
    *,
    oracle: str,
    rule_id: str,
    asset: str,
    positions: Any,
    ohlcv: pd.DataFrame,
    funding: pd.DataFrame | None,
    cfg: EngineConfig,
    period: str,
    question: str = "direction",
    null_fn: NullFn = circular_shift_null,
    n_null: int = N_NULL,
    family_size: int = len(DEFAULT_FAMILY),
    buy_and_hold: Mapping[str, Any] | None = None,
) -> Verdict:
    """One Test: real run, Chance null, p-value, detection limits. Family fields are set by apply_family.

    ``null_fn(codes, market, cfg, test_key, n_null=n_null) -> NullResult``.
    """
    if not isinstance(cfg, EngineConfig):
        raise ValueError("cfg must be an EngineConfig")
    key = test_key(oracle, rule_id, asset, cfg.mode, cfg.leverage, period, question)
    frame = _as_frame(positions)
    rid = list(dict.fromkeys(frame["rule_id"].tolist()))
    if rid != [rule_id]:
        raise ValueError(f"{key}: positions rule_id {rid[:3]!r} does not match rule_id {rule_id!r}")
    real = engine.run(ohlcv, frame, funding, cfg)
    codes = position_codes(frame, cfg.mode)
    mkt = engine.prepare_market(ohlcv, funding, cfg)
    null = null_fn(codes, mkt, cfg, key, n_null=n_null)
    if not isinstance(null, NullResult):
        raise ValueError(f"{key}: null_fn returned {type(null).__name__}, not NullResult")
    metrics = _run_metrics(real, codes)
    p, k, n = p_value(metrics["sharpe"], null.sharpes)
    beats, rank_pct = beats_and_rank(k, n)
    warnings: list[str] = []
    if null.method == "circular_shift_exhaustive":
        warnings.append(f"exhaustive_null: only {null.n_admissible} admissible offsets (< {n_null}); each used once")
    untestable = null.method == "degenerate_constant"
    det = detection_limits(
        null_sharpes=null.sharpes,
        real_returns=real.returns.to_numpy(dtype=np.float64),
        n_active=metrics["n_active"],
        sigma_asset=sigma_asset(ohlcv),
        m=family_size,
    )
    return Verdict(
        test_key=key, oracle=oracle, rule_id=rule_id, asset=asset, mode=cfg.mode, leverage=cfg.leverage,
        period=period, question=question, dev=MappingProxyType(metrics), null=null, p=p, k=k, n_null=n,
        beats=beats, rank_pct=rank_pct, in_family=False, p_holm=None, holm_pass=None, detection=det,
        buy_and_hold=None if buy_and_hold is None else MappingProxyType(dict(buy_and_hold)),
        untestable=untestable, untestable_reason="constant_positions" if untestable else None,
        warnings=tuple(warnings), status="descriptive",
    )


# ---------------------------------------------------------------------------- family (Req 8)


@dataclass(frozen=True)
class FamilySummary:
    keys: tuple[str, ...]
    m: int
    alpha: float
    family_complete: bool
    pending: tuple[str, ...]
    pending_owner: bool
    holm: Mapping[str, HolmResult]

    def to_dict(self) -> dict:
        return {
            "keys": list(self.keys),
            "m": int(self.m),
            "alpha": float(self.alpha),
            "family_complete": bool(self.family_complete),
            "pending": list(self.pending),
            "pending_owner": bool(self.pending_owner),
            "holm": {k: v.to_dict() for k, v in self.holm.items()},
        }


def _check_family(family: Sequence[str]) -> tuple[str, ...]:
    fam = tuple(family)
    if len(fam) != len(set(fam)):
        dup = sorted({k for k in fam if fam.count(k) > 1})
        raise ValueError(f"family has duplicate keys: {dup!r}")
    if len(fam) > MAX_FAMILY_SIZE:
        raise ValueError(f"family has {len(fam)} tests; at most {MAX_FAMILY_SIZE} allowed")
    if not fam:
        raise ValueError("family is empty")
    return fam


def apply_family(
    verdicts: Sequence[Verdict],
    family: Sequence[str] = DEFAULT_FAMILY,
    alpha: float = ALPHA,
    external: Mapping[str, tuple[int, int]] | None = None,
) -> tuple[tuple[Verdict, ...], FamilySummary]:
    """Holm over the family; missing members enter with p = 1 (k = n_null = 0) and are listed as pending.

    ``external`` gives ``(k, n_null)`` of family members whose Verdicts were computed in another step
    (the Machine's ``machine-dev`` results, machine Req 11); they count as present, not pending, and
    their Holm results are in the returned summary's ``holm`` mapping.
    """
    fam = _check_family(family)
    by_key: dict[str, Verdict] = {}
    for v in verdicts:
        if v.test_key in by_key:
            raise ValueError(f"two verdicts share the test key {v.test_key!r}")
        by_key[v.test_key] = v
    ext = dict(external or {})
    for key, v in ext.items():
        if key not in fam:
            raise ValueError(f"external result {key!r} is not a member of the family")
        if key in by_key:
            raise ValueError(f"external result {key!r} duplicates a verdict")
        if not isinstance(v, tuple) or len(v) != 2:
            raise ValueError(f"{key}: external value {v!r} must be a (k, n_null) tuple")
        _check_kn(v[0], v[1], key)
    pk: dict[str, tuple[int, int]] = {}
    pending: list[str] = []
    for key in fam:
        if key in by_key:
            pk[key] = (int(by_key[key].k), int(by_key[key].n_null))
        elif key in ext:
            pk[key] = (int(ext[key][0]), int(ext[key][1]))
        else:
            pk[key] = (0, 0)
            pending.append(key)
    h = holm(pk, alpha)
    out: list[Verdict] = []
    for v in verdicts:
        if v.test_key in h:
            r = h[v.test_key]
            out.append(replace(v, in_family=True, p_holm=r.p_holm, holm_pass=r.passes,
                               status="dev_pass" if r.passes else "dev_fail"))
        else:
            out.append(replace(v, in_family=False, p_holm=None, holm_pass=None, status="descriptive"))
    summary = FamilySummary(
        keys=fam, m=len(fam), alpha=float(alpha), family_complete=not pending, pending=tuple(pending),
        pending_owner=DEFAULT_FAMILY_PENDING_OWNER, holm=MappingProxyType(h),
    )
    return tuple(out), summary


def alive(dev_pass: bool, test_sharpe: float, test_null_median: float) -> bool:
    """Final-evaluation rule (Req 12.5): dev_pass and test Sharpe strictly above the test-null median."""
    return bool(dev_pass) and float(test_sharpe) > float(test_null_median)


# ---------------------------------------------------------------------------- dev report (Req 12, 13)


@dataclass(frozen=True)
class DevInputs:
    ohlcv: Mapping[str, pd.DataFrame]  # asset -> dev OHLCV
    funding: Mapping[str, pd.DataFrame]  # asset -> dev daily funding
    positions: Mapping[tuple[str, str], Any]  # (rule_id, asset) -> Positions frame (or rules.Signal)
    rules_path: str  # repo-relative
    rules_sha256: str
    # The Machine's dev Verdict dicts from machine-dev (machine_dev_verdicts); empty = p = 1 placeholders.
    machine_verdicts: tuple[Mapping[str, Any], ...] = ()
    machine_source: Mapping[str, str] | None = None  # {"path": repo-relative, "sha256": ...}


@dataclass(frozen=True)
class DevReport:
    meta: Mapping[str, Any]
    family: FamilySummary
    buy_and_hold: Mapping[str, Any]
    verdicts: tuple[Verdict, ...]
    machine_verdicts: tuple[Mapping[str, Any], ...] = ()  # Verdict dicts with the family fields applied

    def to_dict(self) -> dict:
        return {
            "meta": _plain(dict(self.meta)),
            "family": self.family.to_dict(),
            "buy_and_hold": _plain(dict(self.buy_and_hold)),
            "verdicts": [v.to_dict() for v in self.verdicts] + [_plain(dict(v)) for v in self.machine_verdicts],
        }


_MACHINE_ONLY_FIELDS = ("family_member", "holm_applied")


def machine_dev_verdicts(payload: Mapping[str, Any], *, n_null: int = N_NULL) -> tuple[dict, ...]:
    """Check and extract the Machine's dev Verdict dicts from a ``machine-dev`` payload (machine Req 11).

    Every Verdict must carry its own key, ``holm_applied: false``, ``n_null`` null Sharpe values, and a
    ``(p, k)`` that recomputes exactly from its Sharpe and null. Returns copies without the two
    machine-dev-only fields, ordered asset by asset, then ``DEV_MODES``.
    """
    from astral_autopsy import machine  # lazy, as label_shuffle_null

    if not isinstance(payload, Mapping) or "machine" not in payload or "meta" not in payload:
        raise ValueError("machine-dev payload must be a mapping with 'machine' and 'meta'")
    period = payload["meta"].get("period")
    exp_period = {"name": "dev", "start_utc": _iso(pd.Timestamp(market.DEV_START)),
                  "end_utc_exclusive": _iso(pd.Timestamp(market.DEV_END))}
    if period != exp_period:
        raise ValueError(f"machine-dev payload period {period!r} is not the Development period {exp_period!r}")
    out: list[dict] = []
    for asset, block in payload["machine"].items():
        verdicts = block.get("verdicts") if isinstance(block, Mapping) else None
        if not isinstance(verdicts, Mapping) or set(verdicts) != set(DEV_MODES):
            raise ValueError(f"machine-dev {asset}: verdicts must hold exactly the modes {DEV_MODES}")
        for mode in DEV_MODES:
            v = dict(verdicts[mode])
            key = test_key("machine", machine.MACHINE_RULE_ID, asset, mode, 1, "dev", "direction")
            where = f"machine-dev {key}"
            expected = {"test_key": key, "oracle": "machine", "rule_id": machine.MACHINE_RULE_ID, "asset": asset,
                        "mode": mode, "leverage": 1, "period": "dev", "question": "direction",
                        "holm_applied": False, "family_member": key in DEFAULT_FAMILY, "in_family": False,
                        "p_holm": None, "holm_pass": None, "test_period": {"status": "sealed"}, "alive": None}
            for f, want in expected.items():
                if v.get(f) != want:
                    raise ValueError(f"{where}: field {f!r} is {v.get(f)!r}, expected {want!r}")
            null = v.get("null") or {}
            if null.get("method") != machine.NULL_METHOD:
                raise ValueError(f"{where}: null method {null.get('method')!r} is not {machine.NULL_METHOD!r}")
            sh = null.get("sharpes")
            if not isinstance(sh, list) or len(sh) != n_null or v.get("n_null") != n_null:
                raise ValueError(f"{where}: expected {n_null} null Sharpe values")
            if any(x is None for x in sh):
                raise ValueError(f"{where}: null Sharpe values must be finite")
            p, k, n = p_value(v["dev"]["sharpe"], np.asarray(sh, dtype=np.float64))
            if (p, k, n) != (v.get("p"), v.get("k"), v.get("n_null")):
                raise ValueError(f"{where}: (p, k, n_null) = {(v.get('p'), v.get('k'), v.get('n_null'))!r} does "
                                 f"not recompute from its Sharpe and null ({(p, k, n)!r})")
            for f in _MACHINE_ONLY_FIELDS:
                v.pop(f)
            out.append(v)
    return tuple(out)


def compare_with_reference(new: Mapping[str, Any], ref: Mapping[str, Any]) -> list[str]:
    """Problems between a new dev report dict and an earlier one (task 11 check); empty = consistent.

    Every Verdict of the reference other than the Machine's placeholders must be identical in the new
    report except ``p_holm``, ``holm_pass`` and ``status``; buy-and-hold and the family keys must be
    identical; every Holm-adjusted p of the family may only fall or stay equal.
    """
    problems: list[str] = []
    if new["family"]["keys"] != ref["family"]["keys"]:
        problems.append("family keys differ")
    if new["buy_and_hold"] != ref["buy_and_hold"]:
        problems.append("buy-and-hold references differ")
    new_v = {v["test_key"]: v for v in new["verdicts"]}
    family_fields = {"p_holm", "holm_pass", "status"}
    for rv in ref["verdicts"]:
        key = rv["test_key"]
        nv = new_v.get(key)
        if nv is None:
            problems.append(f"{key}: missing from the new report")
            continue
        for f in sorted(set(rv) | set(nv)):
            if f not in family_fields and rv.get(f) != nv.get(f):
                problems.append(f"{key}: field {f!r} differs")
    for key, rh in ref["family"]["holm"].items():
        nh = new["family"]["holm"].get(key)
        if nh is None:
            problems.append(f"{key}: missing from the new Holm table")
            continue
        if not key.startswith("machine|") and nh["p_raw"] != rh["p_raw"]:
            problems.append(f"{key}: raw p changed from {rh['p_raw']!r} to {nh['p_raw']!r}")
        if nh["p_holm"] > rh["p_holm"]:
            problems.append(f"{key}: Holm-adjusted p rose from {rh['p_holm']!r} to {nh['p_holm']!r}")
    return problems


def dev_days() -> pd.DatetimeIndex:
    """The consecutive Development-period Days [DEV_START, DEV_END) (1461 Days)."""
    return pd.date_range(
        pd.Timestamp(market.DEV_START), pd.Timestamp(market.DEV_END), freq="D", inclusive="left", name="ts_utc"
    ).as_unit("ns")


def _check_dev_index(what: str, idx: pd.Index) -> None:
    exp = dev_days()
    if not isinstance(idx, pd.DatetimeIndex) or idx.tz is None:
        raise ValueError(f"{what}: index must be a UTC DatetimeIndex of the Development Days")
    try:
        if len(idx) == len(exp) and bool((idx.as_unit("ns") == exp).all()):
            return
    except (TypeError, ValueError):
        pass
    n = min(len(idx), len(exp))
    diff = [i for i in range(n) if idx[i] != exp[i]]
    if diff:
        first = idx[diff[0]]
    elif len(idx) > len(exp):
        first = idx[len(exp)]
    else:
        first = exp[len(idx)]
    raise ValueError(
        f"{what}: index is not exactly the Development Days [{exp[0].date()}, {market.DEV_END.date()}); "
        f"first offending Day {first}"
    )


def _versions() -> dict:
    import astral_autopsy

    return {"numpy": np.__version__, "pandas": pd.__version__, "astral_autopsy": astral_autopsy.__version__}


def _build_dev_report(inputs: DevInputs, *, n_null: int) -> DevReport:
    if not isinstance(inputs, DevInputs):
        raise ValueError("inputs must be a DevInputs")
    assets = tuple(inputs.ohlcv.keys())
    for a in assets:
        _check_dev_index(f"ohlcv {a}", inputs.ohlcv[a].index)
        if a not in inputs.funding:
            raise ValueError(f"funding for asset {a!r} is missing")
        _check_dev_index(f"funding {a}", inputs.funding[a].index)
    rule_ids: list[str] = []
    for (rid, a), pos in inputs.positions.items():
        if a not in inputs.ohlcv:
            raise ValueError(f"positions for rule {rid!r} name asset {a!r} with no OHLCV")
        _check_dev_index(f"positions {rid} {a}", _as_frame(pos).index)
        if rid not in rule_ids:
            rule_ids.append(rid)
    verdicts: list[Verdict] = []
    bh: dict[str, dict] = {}
    for a in assets:
        for mode in DEV_MODES:
            cfg = EngineConfig(mode=mode, leverage=1)
            ref = buy_and_hold(inputs.ohlcv[a], inputs.funding[a], cfg)
            bh[f"{a}|{mode}"] = ref
            for rid in rule_ids:
                if (rid, a) not in inputs.positions:
                    continue
                verdicts.append(
                    evaluate_rule(
                        oracle="astrologer", rule_id=rid, asset=a, positions=inputs.positions[(rid, a)],
                        ohlcv=inputs.ohlcv[a], funding=inputs.funding[a], cfg=cfg, period="dev",
                        n_null=n_null, buy_and_hold=ref,
                    )
                )
    final, summary = apply_family(verdicts, DEFAULT_FAMILY, external=_machine_external(inputs, assets, bh))
    machine_final = tuple(_with_family(v, summary) for v in inputs.machine_verdicts)
    cfg0 = EngineConfig(mode="futures")
    meta = {
        "disclaimer": DISCLAIMER,
        "constants": {
            "ANNUALISATION_DAYS": ANNUALISATION_DAYS, "SHARPE_DDOF": SHARPE_DDOF, "RISK_FREE_DAILY": RISK_FREE_DAILY,
            "N_NULL": N_NULL, "ALPHA": ALPHA, "MIN_SHIFT_DAYS": MIN_SHIFT_DAYS,
            "MAX_SHIFT_CORRELATION": MAX_SHIFT_CORRELATION, "REPORT_BASE_SEED": REPORT_BASE_SEED,
            "POWER_Z": POWER_Z, "NULL_QUANTILES": list(NULL_QUANTILES), "CLOUD_SAMPLE_SIZE": CLOUD_SAMPLE_SIZE,
        },
        "engine_costs": {"commission": cfg0.commission, "slippage": cfg0.slippage, "initial_equity": cfg0.initial_equity},
        "family": {"keys": list(summary.keys), "m": summary.m, "pending_owner": DEFAULT_FAMILY_PENDING_OWNER,
                   "family_complete": summary.family_complete},
        "rules_path": inputs.rules_path,
        "rules_sha256": inputs.rules_sha256,
        "period": {"name": "dev", "start_utc": _iso(pd.Timestamp(market.DEV_START)),
                   "end_utc_exclusive": _iso(pd.Timestamp(market.DEV_END))},
        "versions": _versions(),
    }
    if inputs.machine_source is not None:
        meta["machine_source"] = dict(inputs.machine_source)
    return DevReport(meta=MappingProxyType(meta), family=summary, buy_and_hold=MappingProxyType(bh), verdicts=final,
                     machine_verdicts=machine_final)


def _machine_external(inputs: DevInputs, assets: tuple[str, ...], bh: Mapping[str, Any]) -> dict[str, tuple[int, int]]:
    """(k, n_null) of the Machine's family members; checks they were run on the same market data."""
    ext: dict[str, tuple[int, int]] = {}
    seen: set[str] = set()
    for v in inputs.machine_verdicts:
        key = v["test_key"]
        if key in seen:
            raise ValueError(f"two Machine verdicts share the test key {key!r}")
        seen.add(key)
        if v["asset"] not in assets:
            raise ValueError(f"{key}: asset {v['asset']!r} has no OHLCV in this report")
        ref = _plain(bh[f"{v['asset']}|{v['mode']}"])
        if _plain(v.get("buy_and_hold")) != ref:
            raise ValueError(f"{key}: its buy-and-hold reference differs from this report's; the Machine was run "
                             "on different market data")
        if v["dev"]["n_days"] != len(dev_days()) - 1:
            raise ValueError(f"{key}: {v['dev']['n_days']} Daily returns, expected {len(dev_days()) - 1}")
        if key in DEFAULT_FAMILY:
            ext[key] = (int(v["k"]), int(v["n_null"]))
    if inputs.machine_verdicts and seen != {
        test_key("machine", "machine", a, mode, 1, "dev", "direction") for a in assets for mode in DEV_MODES
    }:
        raise ValueError(f"Machine verdicts {sorted(seen)!r} do not cover every asset and mode of this report")
    return ext


def _with_family(v: Mapping[str, Any], summary: FamilySummary) -> dict:
    out = dict(v)
    h = summary.holm.get(out["test_key"])
    if h is not None:
        out.update(in_family=True, p_holm=h.p_holm, holm_pass=h.passes, status="dev_pass" if h.passes else "dev_fail")
    else:
        out.update(in_family=False, p_holm=None, holm_pass=None, status="descriptive")
    return out


def build_dev_report(inputs: DevInputs) -> DevReport:
    """The Development-period report of every rule x asset x {spot, futures} at 1x, N_NULL draws each."""
    return _build_dev_report(inputs, n_null=N_NULL)
