"""The Machine: a depth-3 decision tree that sees only the sky, trained walk-forward only.

Entertainment and educational project. Not financial advice. There is no scientific evidence that
astrology predicts returns. Paper trading only: no exchange accounts, no API keys, no order
endpoints. The Machine is a statistical model fitted to historical paper-trading labels; nothing
here claims that it, or the sky, predicts returns.

Pure: no file, network, clock or environment access, no printing and no global random state.
Randomness enters only through ``MACHINE_TREE_SEED`` (the tree's ``random_state``) and a
``numpy.random.Generator`` passed in by the caller (the report's per-Test Generator).

Every setting below is pre-registered in ``.kiro/specs/machine/requirements.md`` and
``docs/preregistration-2026-12-02-machine.md``; changing one is a new analysis.
Design: ``.kiro/specs/machine/design.md``.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from fractions import Fraction
from types import MappingProxyType
from typing import Any

import numpy as np
import pandas as pd
import sklearn
from sklearn.tree import DecisionTreeClassifier

from astral_autopsy import rules, sky

# ---------------------------------------------------------------------------- pinned constants (Req 1.3)

FEATURE_NAMES: tuple[str, ...] = (
    "moon_elong_sin", "moon_elong_cos", "moon_sign", "sun_sign",
    "retro_mercury", "retro_venus", "retro_mars", "retro_jupiter", "retro_saturn",
    "asp_jupiter_venus_conj", "asp_jupiter_venus_soft", "asp_jupiter_venus_hard",
    "asp_mars_saturn_conj", "asp_mars_saturn_soft", "asp_mars_saturn_hard",
    "asp_jupiter_saturn_conj", "asp_jupiter_saturn_soft", "asp_jupiter_saturn_hard",
    "days_since_lunar_eclipse", "days_to_lunar_eclipse",
)
FEATURE_DTYPE = np.float32
RETRO_BODIES = ("mercury", "venus", "mars", "jupiter", "saturn")
RETRO_HALF_WINDOW = timedelta(hours=1)  # sky.RATE_HALF_WINDOW_DAYS
ASPECT_GROUPS: Mapping[str, tuple[float, ...]] = MappingProxyType(
    {"conj": (0.0,), "soft": (60.0, 120.0), "hard": (90.0, 180.0)}
)

MACHINE_TREE_SEED = 20261201
TREE_PARAMS: Mapping[str, Any] = MappingProxyType(dict(
    criterion="gini", splitter="best", max_depth=3, min_samples_leaf=60,
    min_samples_split=2, max_features=None, max_leaf_nodes=None,
    min_impurity_decrease=0.0, class_weight="balanced", ccp_alpha=0.0,
    random_state=MACHINE_TREE_SEED,
))
LABEL_LAG_DAYS = 2  # the model used at tau_s sees rows t <= s - 2
MIN_TRAIN_ROWS = 365
FIRST_MODEL_MONTH = "2021-01"
STRENGTH_EDGES = (Fraction(11, 20), Fraction(3, 5))
ROTATION_DENOMINATOR = 1_000_000
ROTATION_U_MIN = 82_192  # ceil(30 / 365 * 1e6)
ROTATION_U_MAX = 917_808  # 1e6 - ROTATION_U_MIN
MIN_ROTATION_DAYS = 30
MACHINE_RULE_ID = "machine"
IN_SAMPLE_RULE_ID = "machine-in-sample"
FINAL_MODEL_ID = "final-dev"
NULL_METHOD = "label_shuffle"
NULL_SCHEME = "window_rotation"
ECLIPSE_MARGIN_DAYS = 400
PROBABILITY_LABEL = "class_balanced_leaf_share"
IN_SAMPLE_LABEL = "in_sample"
SKLEARN_VERSION = sklearn.__version__

POSITION_OF_CODE: Mapping[int, str] = MappingProxyType({1: "LONG", 0: "FLAT", -1: "SHORT"})

_HALF = Fraction(1, 2)
_UTC = timezone.utc
_ONE_DAY = pd.Timedelta(days=1)
_DAY_S = 86_400
_LON_BODIES = ("sun", "moon", "mercury", "venus", "mars", "jupiter", "saturn")
_ELONG = ("moon_elong_sin", "moon_elong_cos")
_TREE_LEAF = -1  # sklearn.tree._tree.TREE_LEAF
_PROBA_TOL = 1e-12


# ---------------------------------------------------------------------------- data types (Req 1.2)


@dataclass(frozen=True)
class RefitPlan:
    """One Model month: the rows its tree is fitted on and the Days it decides."""

    model_id: str  # "wf-2021-01"
    month_start: pd.Timestamp  # m_M
    train_first: int  # always 0 (expanding)
    train_last: int  # index of m_M - 2 Days
    n_train: int  # train_last + 1
    decide_first: int  # index of m_M
    decide_last: int  # index of the month's last Day (or the span's last Day)

    def to_dict(self) -> dict:
        return {
            "model_id": self.model_id, "month_start_utc": _iso(self.month_start),
            "train_first": int(self.train_first), "train_last": int(self.train_last), "n_train": int(self.n_train),
            "decide_first": int(self.decide_first), "decide_last": int(self.decide_last),
        }


@dataclass(frozen=True)
class Condition:
    feature: str
    op: str  # "<=" (left branch) or ">" (right branch)
    threshold: float  # the tree's own float64 threshold


@dataclass(frozen=True, eq=True)
class LearnedRule:
    """One Leaf written as the conjunction of the conditions on its path."""

    model_id: str
    leaf: int
    conditions: tuple[Condition, ...]  # root-to-leaf path order
    bounds: Mapping[str, tuple[float | None, float | None]]  # (lo exclusive, hi inclusive)
    position: str
    strength: int
    n1: int
    n0: int
    p_up: Fraction  # class-balanced leaf share, never a calibrated probability
    text: str

    def matches(self, X: np.ndarray) -> np.ndarray:
        """Rows of a float32 Feature matrix that satisfy every path condition, as scikit-learn compares."""
        Xa = np.asarray(X)
        if Xa.ndim != 2 or Xa.shape[1] != len(FEATURE_NAMES) or Xa.dtype != FEATURE_DTYPE:
            raise ValueError(f"X must be a 2D float32 array with {len(FEATURE_NAMES)} columns")
        ok = np.ones(Xa.shape[0], dtype=bool)
        for c in self.conditions:
            col = Xa[:, FEATURE_NAMES.index(c.feature)].astype(np.float64)
            ok &= (col <= c.threshold) if c.op == "<=" else (col > c.threshold)
        return ok

    def to_dict(self) -> dict:
        return {
            "model_id": self.model_id,
            "leaf": int(self.leaf),
            "conditions": [{"feature": c.feature, "op": c.op, "threshold": float(c.threshold)} for c in self.conditions],
            "bounds": {f: [None if lo is None else float(lo), None if hi is None else float(hi)]
                       for f, (lo, hi) in self.bounds.items()},
            "position": self.position,
            "strength": int(self.strength),
            "n1": int(self.n1),
            "n0": int(self.n0),
            "training_days": int(self.n1 + self.n0),
            "p_up": f"{self.p_up.numerator}/{self.p_up.denominator}",
            "p_up_float": float(self.p_up),
            "probability_label": PROBABILITY_LABEL,
            "text": self.text,
        }


@dataclass(frozen=True, eq=False)
class FittedTree:
    model_id: str
    window: tuple[pd.Timestamp, pd.Timestamp]
    n_train: int
    N1: int
    N0: int
    estimator: DecisionTreeClassifier  # never exported
    leaf_ids: np.ndarray  # int64, ascending node ids of leaves
    leaf_counts: Mapping[int, tuple[int, int]]  # leaf -> (n1, n0)
    leaf_p: Mapping[int, Fraction]
    leaf_code: Mapping[int, int]
    leaf_strength: Mapping[int, int]
    rules: tuple[LearnedRule, ...]
    sklearn_version: str
    code_lut: np.ndarray  # int8 per node id (leaves only meaningful)
    strength_lut: np.ndarray  # int8 per node id

    def __post_init__(self) -> None:
        # Req 5.5: the exact share equals scikit-learn's predict_proba for that Leaf. predict_proba is
        # tree_.value of the Leaf normalised by its sum; fit_tree also checks it on real rows.
        value = self.estimator.tree_.value[:, 0, :]
        for leaf in self.leaf_ids.tolist():
            row = value[leaf]
            proba = float(row[1] / row.sum())
            if abs(float(self.leaf_p[leaf]) - proba) > _PROBA_TOL:
                raise RuntimeError(
                    f"{self.model_id}: leaf {leaf} exact share {self.leaf_p[leaf]} != predict_proba {proba!r}"
                )

    def apply(self, X: np.ndarray) -> np.ndarray:
        """Leaf node id of each row (scikit-learn's ``apply``) for a float32 Feature matrix."""
        return self.estimator.apply(_check_matrix(X, "X"))

    def structure(self) -> dict:
        return _structure(self)

    def to_dict(self) -> dict:
        return {
            "model_id": self.model_id,
            "window_utc": [_iso(self.window[0]), _iso(self.window[1])],
            "n_train": int(self.n_train),
            "N1": int(self.N1),
            "N0": int(self.N0),
            "sklearn_version": self.sklearn_version,
            "probability_label": PROBABILITY_LABEL,
            "rules": [r.to_dict() for r in self.rules],
            "structure": self.structure(),
        }


@dataclass(frozen=True, eq=False)
class WalkForwardResult:
    codes: np.ndarray  # int8, length T
    strength: np.ndarray  # int8, length T
    leaf: np.ndarray  # int32, -1 where no model
    model_index: np.ndarray  # int16, -1 where no model
    trees: tuple[FittedTree, ...]
    plan: tuple[RefitPlan, ...]
    sklearn_version: str

    def model_ids(self) -> list[str | None]:
        return [None if i < 0 else self.trees[i].model_id for i in self.model_index.tolist()]

    def decision_days(self, i: int) -> dict[int, int]:
        """Leaf id -> number of Decision Days on which that Leaf of tree ``i`` fired."""
        lf = self.leaf[self.model_index == i]
        ids, n = np.unique(lf, return_counts=True)
        return {int(a): int(b) for a, b in zip(ids, n)}

    def to_dict(self) -> dict:
        models = []
        for i, t in enumerate(self.trees):
            d = t.to_dict()
            fired = self.decision_days(i)
            for r in d["rules"]:
                r["decision_days"] = fired.get(r["leaf"], 0)
            models.append(d)
        return {
            "label": "walk_forward",
            "probability_label": PROBABILITY_LABEL,
            "sklearn_version": self.sklearn_version,
            "codes": [int(x) for x in self.codes.tolist()],
            "strength": [int(x) for x in self.strength.tolist()],
            "leaf": [int(x) for x in self.leaf.tolist()],
            "model_id": self.model_ids(),
            "plan": [p.to_dict() for p in self.plan],
            "models": models,
        }


@dataclass(frozen=True, eq=False)
class InSampleResult:
    label: str  # always "in_sample"
    signal: rules.Signal
    strength: np.ndarray
    tree: FittedTree
    structure: Mapping[str, Any]
    codes: np.ndarray
    leaf: np.ndarray

    def to_dict(self) -> dict:
        return {
            "label": self.label,
            "rule_id": self.signal.rule_id,
            "probability_label": PROBABILITY_LABEL,
            "codes": [int(x) for x in self.codes.tolist()],
            "strength": [int(x) for x in self.strength.tolist()],
            "leaf": [int(x) for x in self.leaf.tolist()],
            "model": self.tree.to_dict(),
        }


# ---------------------------------------------------------------------------- small helpers


def _iso(ts: Any) -> str:
    return pd.Timestamp(ts).tz_convert("UTC").strftime("%Y-%m-%dT%H:%M:%SZ")


def _ro(a: np.ndarray) -> np.ndarray:
    a = np.array(a, copy=True)
    a.flags.writeable = False
    return a


def _check_days(days: Any, name: str = "days") -> pd.DatetimeIndex:
    if not isinstance(days, pd.DatetimeIndex):
        raise ValueError(f"{name} must be a pandas DatetimeIndex, got {type(days).__name__}")
    if days.tz is None or str(days.tz) != "UTC":
        raise ValueError(f"{name} must be timezone-aware UTC, got tz {days.tz!r}")
    if len(days) == 0:
        raise ValueError(f"{name} is empty")
    bad = np.flatnonzero(days != days.normalize())
    if bad.size:
        raise ValueError(f"{name} holds a value that is not a Day start (00:00 UTC): {days[bad[0]]}")
    steps = np.flatnonzero((days[1:] - days[:-1]) != _ONE_DAY)
    if steps.size:
        i = int(steps[0]) + 1
        raise ValueError(f"{name} is not consecutive Days (gap, duplicate or disorder) at {days[i]}")
    return days


def _norm360(x: Any) -> np.ndarray:
    """Map to [0, 360) exactly as sky._norm360 (a value that rounds to 360.0 becomes 0.0)."""
    a = np.mod(np.asarray(x, dtype=np.float64), 360.0)
    return np.where(a >= 360.0, 0.0, a) + 0.0


def _wrap180(x: Any) -> np.ndarray:
    """Map to (-180, 180] exactly as sky._wrap180."""
    v = np.asarray(x, dtype=np.float64)
    r = np.mod(v, 360.0)
    r = np.where(r > 180.0, r - 360.0, r)
    return np.where((v > -180.0) & (v <= 180.0), v, r) + 0.0


# ---------------------------------------------------------------------------- features (Req 3)


def _eclipse_seconds(events: Sequence[Any]) -> np.ndarray:
    if isinstance(events, (str, bytes)) or not isinstance(events, Sequence):
        raise ValueError(f"events must be a sequence of SkyEvent, got {type(events).__name__}")
    out = []
    for e in events:
        if not isinstance(e, sky.SkyEvent):
            raise ValueError(f"events holds {type(e).__name__}, not SkyEvent")
        if e.kind == sky.KIND_LUNAR_ECLIPSE:
            out.append(int(round(e.ts_utc.timestamp())))
    return np.array(sorted(out), dtype=np.int64)


def _event_span(events: Sequence[Any]) -> str:
    if not events:
        return "no events"
    ts = sorted(e.ts_utc for e in events)
    return f"events span {ts[0].isoformat()} .. {ts[-1].isoformat()}"


def _year_lons(ephemeris: Any, year: int) -> tuple[int, dict[str, np.ndarray]]:
    """Longitudes of the seven bodies at tau_t, tau_t - 1 h and tau_t + 1 h for every Day of one UTC year.

    Returns ``(n, lon)``: ``lon[b][:n]`` at tau_t, ``[n:2n]`` at tau_t - 1 h, ``[2n:]`` at tau_t + 1 h.
    """
    first = datetime(year, 1, 1, tzinfo=_UTC)
    n = (datetime(year + 1, 1, 1, tzinfo=_UTC) - first).days
    taus = [first + timedelta(days=i + 1) for i in range(n)]  # tau_t = 00:00 UTC of Day t+1
    times = taus + [t - RETRO_HALF_WINDOW for t in taus] + [t + RETRO_HALF_WINDOW for t in taus]
    lon = {b: np.asarray(sky.ecliptic_longitudes(ephemeris, b, times), dtype=np.float64) for b in _LON_BODIES}
    return n, lon


def _year_block(ephemeris: Any, year: int) -> np.ndarray:
    """Longitude-based features (columns 0..17) for every Day of one UTC calendar year, float64."""
    n, lon = _year_lons(ephemeris, year)
    at = {b: v[:n] for b, v in lon.items()}
    cols: list[np.ndarray] = []
    e = _norm360(at["moon"] - at["sun"])
    rad = np.radians(e)
    cols += [np.sin(rad), np.cos(rad)]
    cols += [np.minimum(np.floor(at["moon"] / 30.0), 11.0), np.minimum(np.floor(at["sun"] / 30.0), 11.0)]
    for b in RETRO_BODIES:
        cols.append((_wrap180(lon[b][2 * n:] - lon[b][n:2 * n]) < 0.0).astype(np.float64))
    for a, b in sky.DEFAULT_PAIRS:
        d = np.abs(at[a] - at[b])  # == hi - lo of sky.aspect_orb, exactly
        sep = np.minimum(d, 360.0 - d)
        for angles in ASPECT_GROUPS.values():
            hit = np.zeros(n, dtype=bool)
            for ang in angles:
                hit |= np.abs(sep - ang) <= sky.DEFAULT_ORB_DEG
            cols.append(hit.astype(np.float64))
    return np.column_stack(cols)


def sky_features(ephemeris: Any, days: pd.DatetimeIndex, events: Sequence[sky.SkyEvent]) -> pd.DataFrame:
    """The 20 sky-only features of each Day, evaluated at its Decision instant (00:00 UTC of Day t+1).

    Takes no market data. Longitudes come from ``sky.ecliptic_longitudes`` in blocks of whole UTC
    calendar years, so a row never depends on the requested span. ``events`` must contain a lunar
    eclipse at or before the first Decision instant and one after the last.
    """
    days = _check_days(days)
    ecl = _eclipse_seconds(events)
    sec = days.as_unit("ns").asi8 // 10**9
    tau = sec + _DAY_S
    if ecl.size == 0 or ecl[0] > tau[0]:
        raise ValueError(
            f"events: no lunar_eclipse at or before the first decision instant "
            f"{pd.Timestamp(int(tau[0]), unit='s', tz='UTC')} ({_event_span(events)}); "
            f"detect events from {ECLIPSE_MARGIN_DAYS} days before the first Day"
        )
    if ecl[-1] <= tau[-1]:
        raise ValueError(
            f"events: no lunar_eclipse after the last decision instant "
            f"{pd.Timestamp(int(tau[-1]), unit='s', tz='UTC')} ({_event_span(events)}); "
            f"detect events to {ECLIPSE_MARGIN_DAYS} days after the last Day"
        )
    years = days.year.to_numpy()
    out = np.empty((len(days), len(FEATURE_NAMES)), dtype=np.float64)
    for y in np.unique(years).tolist():
        block = _year_block(ephemeris, int(y))
        sel = np.flatnonzero(years == y)
        jan1 = int(pd.Timestamp(datetime(int(y), 1, 1, tzinfo=_UTC)).value // 10**9)
        rows = (sec[sel] - jan1) // _DAY_S
        out[sel, :18] = block[rows]
    j = np.searchsorted(ecl, tau, side="right")  # ecl[j-1] <= tau < ecl[j]
    out[:, 18] = (tau - ecl[j - 1]) / float(_DAY_S)
    out[:, 19] = (ecl[j] - tau) / float(_DAY_S)
    X = out.astype(FEATURE_DTYPE)  # the one cast (Req 3.9)
    if not np.isfinite(X).all():
        raise RuntimeError("sky_features produced a non-finite value")
    idx = pd.DatetimeIndex(days, name="ts_utc")
    return pd.DataFrame(X, index=idx, columns=list(FEATURE_NAMES))


DECISION_LONGITUDE_COLUMNS: tuple[str, ...] = tuple(f"lon_{b}" for b in _LON_BODIES)


def decision_longitudes(ephemeris: Any, days: pd.DatetimeIndex) -> pd.DataFrame:
    """Longitudes (float64 degrees in [0, 360)) of the seven bodies at each Day's Decision instant.

    Added for the Book of the Machine (pre-registration B1): the same year-block call as
    ``sky_features``, so ``floor(lon_sun / 30)`` and ``floor(lon_moon / 30)`` equal its ``sun_sign``
    and ``moon_sign`` bit for bit. Columns ``DECISION_LONGITUDE_COLUMNS``; takes no market data.
    """
    days = _check_days(days)
    sec = days.as_unit("ns").asi8 // 10**9
    years = days.year.to_numpy()
    out = np.empty((len(days), len(_LON_BODIES)), dtype=np.float64)
    for y in np.unique(years).tolist():
        n, lon = _year_lons(ephemeris, int(y))
        sel = np.flatnonzero(years == y)
        jan1 = int(pd.Timestamp(datetime(int(y), 1, 1, tzinfo=_UTC)).value // 10**9)
        rows = (sec[sel] - jan1) // _DAY_S
        for j, b in enumerate(_LON_BODIES):
            out[sel, j] = lon[b][:n][rows]
    idx = pd.DatetimeIndex(days, name="ts_utc")
    return pd.DataFrame(out, index=idx, columns=list(DECISION_LONGITUDE_COLUMNS))


# ---------------------------------------------------------------------------- labels (Req 4)


def _check_ohlcv(ohlcv: Any) -> np.ndarray:
    """The paper-engine index and price checks (paper-engine Req 3.1-3.3), without importing engine."""
    if not isinstance(ohlcv, pd.DataFrame):
        raise ValueError(f"ohlcv must be a pandas DataFrame, got {type(ohlcv).__name__}")
    _check_days(ohlcv.index, "ohlcv index")
    if len(ohlcv.index) < 2:
        raise ValueError(f"ohlcv needs at least 2 Days, got {len(ohlcv.index)}")
    cols = ("open", "high", "low", "close")
    missing = [c for c in cols if c not in ohlcv.columns]
    if missing:
        raise ValueError(f"ohlcv lacks price columns {missing}")
    arr = {}
    for c in cols:
        try:
            a = ohlcv[c].to_numpy(dtype=np.float64)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"ohlcv column {c!r} is not numeric") from exc
        bad = np.flatnonzero(~np.isfinite(a) | ~(a > 0))
        if bad.size:
            raise ValueError(f"ohlcv column {c!r} is not finite and > 0 on {ohlcv.index[bad[0]]}")
        arr[c] = a
    bad = np.flatnonzero((arr["low"] > np.minimum(arr["open"], arr["close"]))
                         | (arr["high"] < np.maximum(arr["open"], arr["close"])))
    if bad.size:
        raise ValueError(f"ohlcv violates low <= min(open, close) <= max(open, close) <= high on {ohlcv.index[bad[0]]}")
    return arr["open"]


def labels(ohlcv: pd.DataFrame) -> pd.Series:
    """y_t = 1 if O_{t+2} > O_{t+1} else 0 (ties 0), Int8; missing for the last two Days."""
    o = _check_ohlcv(ohlcv)
    T = o.size
    vals = np.zeros(T, dtype=np.int8)
    vals[: T - 2] = o[2:] > o[1:-1]
    arr = pd.array(vals, dtype="Int8")
    arr[T - 2:] = pd.NA
    return pd.Series(arr, index=ohlcv.index.copy(), name="label")


# ---------------------------------------------------------------------------- refit plan (Req 6.5)


def _parse_month(s: Any, name: str) -> pd.Timestamp:
    if not isinstance(s, str) or len(s) != 7 or s[4] != "-":
        raise ValueError(f"{name} {s!r} must be a 'YYYY-MM' string")
    try:
        return pd.Timestamp(datetime(int(s[:4]), int(s[5:]), 1, tzinfo=_UTC)).as_unit("ns")
    except ValueError as exc:
        raise ValueError(f"{name} {s!r} is not a valid month") from exc


def _check_pos_int(v: Any, name: str) -> int:
    if isinstance(v, bool) or not isinstance(v, (int, np.integer)) or int(v) < 1:
        raise ValueError(f"{name} {v!r} must be an int >= 1")
    return int(v)


def refit_plan(days: pd.DatetimeIndex, *, first_month: str = FIRST_MODEL_MONTH,
               min_rows: int = MIN_TRAIN_ROWS) -> tuple[RefitPlan, ...]:
    """One entry per Model month from ``first_month`` to the last month of ``days`` (expanding window).

    The span may continue past the Development period (Req 12.1): nothing here knows a Period bound.
    """
    days = _check_days(days)
    first = _parse_month(first_month, "first_month")
    min_rows = _check_pos_int(min_rows, "min_rows")
    d0 = days[0]
    T = len(days)
    plan = []
    for m in pd.date_range(first, days[-1], freq="MS"):
        i = int((m - d0) // _ONE_DAY)
        train_last = i - LABEL_LAG_DAYS
        n_train = train_last + 1
        if i < 0 or n_train < min_rows:
            raise ValueError(
                f"first_month {first_month!r}: Model month {m:%Y-%m} would train on {max(n_train, 0)} rows, "
                f"fewer than min_rows={min_rows}"
            )
        nxt = m + pd.DateOffset(months=1)
        last = min(int((nxt - d0) // _ONE_DAY) - 1, T - 1)
        plan.append(RefitPlan(f"wf-{m:%Y-%m}", m, 0, train_last, n_train, i, last))
    return tuple(plan)


# ---------------------------------------------------------------------------- model (Req 5, 7)


def _leaf_decision(n1: int, n0: int, N1: int, N0: int) -> tuple[Fraction, int, int]:
    """(p, code, strength) of a Leaf from integer counts, in exact arithmetic (Req 5.4, 7.1, 7.4)."""
    for name, v in (("n1", n1), ("n0", n0), ("N1", N1), ("N0", N0)):
        if isinstance(v, bool) or not isinstance(v, (int, np.integer)) or v < 0:
            raise ValueError(f"{name} {v!r} must be an int >= 0")
    den = int(n1) * int(N0) + int(n0) * int(N1)
    if den <= 0:
        raise ValueError(f"leaf counts n1={n1}, n0={n0} with N1={N1}, N0={N0} give no share")
    p = Fraction(int(n1) * int(N0), den)
    code = 1 if p > _HALF else (-1 if p < _HALF else 0)
    q = max(p, 1 - p)
    if q == _HALF:
        strength = 0
    elif q < STRENGTH_EDGES[0]:
        strength = 1
    elif q < STRENGTH_EDGES[1]:
        strength = 2
    else:
        strength = 3
    return p, code, strength


def _check_matrix(X: Any, name: str) -> np.ndarray:
    if not isinstance(X, np.ndarray):
        raise ValueError(f"{name} must be a numpy array, got {type(X).__name__}")
    if X.ndim != 2 or X.shape[1] != len(FEATURE_NAMES):
        raise ValueError(f"{name} must have shape (n, {len(FEATURE_NAMES)}), got {X.shape}")
    if X.dtype != FEATURE_DTYPE:
        raise ValueError(f"{name} must be float32, got {X.dtype}")
    return np.ascontiguousarray(X)


def _check_labels(y: Any, n: int, name: str = "y") -> np.ndarray:
    if not isinstance(y, np.ndarray) or y.ndim != 1:
        raise ValueError(f"{name} must be a 1D numpy integer array")
    if not np.issubdtype(y.dtype, np.integer):
        raise ValueError(f"{name} must have an integer dtype, got {y.dtype}")
    if y.size != n:
        raise ValueError(f"{name} has {y.size} labels for {n} rows")
    if y.size and (y.min() < 0 or y.max() > 1):
        raise ValueError(f"{name} must hold only 0 and 1")
    return y


@dataclass(frozen=True, eq=False)
class _Core:
    est: DecisionTreeClassifier
    N1: int
    N0: int
    leaf_ids: np.ndarray
    counts: Mapping[int, tuple[int, int]]
    p: Mapping[int, Fraction]
    code: Mapping[int, int]
    strength: Mapping[int, int]
    code_lut: np.ndarray
    strength_lut: np.ndarray


def _fit_core(Xw: np.ndarray, yw: np.ndarray, min_rows: int) -> _Core:
    """Fit one tree and compute its exact Leaf shares, positions and strengths (no Horoscope text)."""
    n = Xw.shape[0]
    if n < min_rows:
        raise ValueError(f"X: the Training window has {n} rows, fewer than min_rows={min_rows}")
    N1 = int(np.count_nonzero(yw == 1))
    N0 = n - N1
    if N1 == 0 or N0 == 0:
        raise ValueError(f"y: the Training window holds only one class (N1={N1}, N0={N0})")
    est = DecisionTreeClassifier(**TREE_PARAMS).fit(Xw, yw)
    if est.classes_.tolist() != [0, 1]:  # pragma: no cover - both classes are present
        raise RuntimeError(f"unexpected classes {est.classes_!r}")
    tree = est.tree_
    lw = est.apply(Xw)
    nodes = int(tree.node_count)
    tot = np.bincount(lw, minlength=nodes)
    ones = np.bincount(lw, weights=(yw == 1).astype(np.float64), minlength=nodes)
    leaf_ids = np.flatnonzero(tree.children_left == _TREE_LEAF).astype(np.int64)
    uniq, first_row = np.unique(lw, return_index=True)
    if uniq.tolist() != leaf_ids.tolist():  # pragma: no cover - every leaf holds >= min_samples_leaf rows
        raise RuntimeError("a leaf of the fitted tree holds no training row")
    # The rows apply() routes to each Leaf must be exactly the rows the tree was grown on there; this
    # names a routing disagreement separately from a share mismatch (diagnostic for the calibration run).
    grown = tree.n_node_samples
    off = [L for L in leaf_ids.tolist() if int(tot[L]) != int(grown[L])]
    if off:  # pragma: no cover - never observed
        L = off[0]
        raise RuntimeError(f"leaf {L}: apply() routes {int(tot[L])} training rows, the tree grew it on {int(grown[L])}")
    counts, ps, codes, strengths = {}, {}, {}, {}
    code_lut = np.zeros(nodes, dtype=np.int8)
    strength_lut = np.zeros(nodes, dtype=np.int8)
    for L in leaf_ids.tolist():
        n1 = int(round(float(ones[L])))
        n0 = int(tot[L]) - n1
        p, c, s = _leaf_decision(n1, n0, N1, N0)
        counts[L], ps[L], codes[L], strengths[L] = (n1, n0), p, c, s
        code_lut[L], strength_lut[L] = c, s
    proba = est.predict_proba(Xw[first_row])[:, 1]  # one training row per Leaf (Req 5.5)
    for L, pr in zip(uniq.tolist(), proba.tolist()):
        if abs(float(ps[L]) - pr) > _PROBA_TOL:
            raise RuntimeError(f"leaf {L}: exact share {ps[L]} != predict_proba {pr!r}")
    return _Core(est, N1, N0, leaf_ids, MappingProxyType(counts), MappingProxyType(ps), MappingProxyType(codes),
                 MappingProxyType(strengths), code_lut, strength_lut)


def fit_tree(X: np.ndarray, y: np.ndarray, *, model_id: str, window: tuple[pd.Timestamp, pd.Timestamp],
             min_rows: int = MIN_TRAIN_ROWS) -> FittedTree:
    """Fit ``DecisionTreeClassifier(**TREE_PARAMS)`` on one Training window and print its Horoscope."""
    Xa = _check_matrix(X, "X")
    ya = _check_labels(y, Xa.shape[0])
    if not isinstance(model_id, str) or not model_id:
        raise ValueError(f"model_id {model_id!r} must be a non-empty str")
    if not (isinstance(window, tuple) and len(window) == 2):
        raise ValueError(f"window {window!r} must be a (first Day, last Day) tuple")
    win = (pd.Timestamp(window[0]), pd.Timestamp(window[1]))
    if win[0].tzinfo is None or win[1].tzinfo is None:
        raise ValueError(f"window {window!r} must hold timezone-aware UTC Timestamps")
    core = _fit_core(Xa, ya, _check_pos_int(min_rows, "min_rows"))
    rule_list = _extract_rules(core.est, model_id, core.counts, core.p, core.code, core.strength)
    return FittedTree(
        model_id=model_id, window=win, n_train=int(Xa.shape[0]), N1=core.N1, N0=core.N0, estimator=core.est,
        leaf_ids=_ro(core.leaf_ids), leaf_counts=core.counts, leaf_p=core.p, leaf_code=core.code,
        leaf_strength=core.strength, rules=rule_list, sklearn_version=SKLEARN_VERSION,
        code_lut=_ro(core.code_lut), strength_lut=_ro(core.strength_lut),
    )


# ---------------------------------------------------------------------------- walk-forward (Req 6, 12)


def _prepare(X: Any, y: Any) -> tuple[np.ndarray, np.ndarray, pd.DatetimeIndex]:
    if not isinstance(X, pd.DataFrame):
        raise ValueError(f"X must be a Feature matrix DataFrame, got {type(X).__name__}")
    if tuple(X.columns) != FEATURE_NAMES:
        raise ValueError(f"X columns must be exactly FEATURE_NAMES, got {tuple(X.columns)}")
    bad = [c for c in X.columns if X[c].dtype != FEATURE_DTYPE]
    if bad:
        raise ValueError(f"X columns must be float32; {bad[:3]} are not")
    idx = _check_days(X.index, "X index")
    if not isinstance(y, pd.Series):
        raise ValueError(f"y must be a pandas Series of Labels, got {type(y).__name__}")
    if not y.index.equals(X.index):
        raise ValueError("y index does not equal the X index")
    try:
        yv = y.astype("Int8").to_numpy(dtype=np.int16, na_value=-1)
    except (TypeError, ValueError) as exc:
        raise ValueError("y must hold integer Labels 0, 1 or missing") from exc
    if yv.size and (yv.min() < -1 or yv.max() > 1):
        raise ValueError("y must hold only 0, 1 or missing")
    Xv = np.ascontiguousarray(X.to_numpy(dtype=FEATURE_DTYPE))
    if not np.isfinite(Xv).all():
        raise ValueError("X holds NaN or infinite values")
    return Xv, yv, idx


def _check_plan(plan: Any, T: int) -> tuple[RefitPlan, ...]:
    if not isinstance(plan, tuple) or not all(isinstance(r, RefitPlan) for r in plan):
        raise ValueError("plan must be a tuple of RefitPlan")
    prev_last = -1
    for r in plan:
        if r.train_first != 0 or r.n_train != r.train_last + 1:
            raise ValueError(f"plan {r.model_id}: the window must be expanding from row 0")
        if r.train_last > r.decide_first - LABEL_LAG_DAYS:
            raise ValueError(f"plan {r.model_id}: trains on row {r.train_last}, after Day {r.decide_first} - 2")
        if not (prev_last < r.decide_first <= r.decide_last < T):
            raise ValueError(f"plan {r.model_id}: decision Days {r.decide_first}..{r.decide_last} are out of order")
        prev_last = r.decide_last
    return plan


def _window_labels(yv: np.ndarray, r: RefitPlan, transform: Callable | None) -> np.ndarray:
    yw = yv[: r.n_train]
    miss = np.flatnonzero(yw < 0)
    if miss.size:
        raise ValueError(
            f"y: the Training window of {r.model_id} (rows 0..{r.train_last}) holds a missing Label at row {miss[0]}"
        )
    yw = yw.astype(np.int8)
    if transform is None:
        return yw
    out = transform(yw.copy())
    if not isinstance(out, np.ndarray) or out.shape != yw.shape or not np.issubdtype(out.dtype, np.integer):
        raise ValueError(f"label_transform must return an integer array of shape {yw.shape}")
    if out.size and (out.min() < 0 or out.max() > 1):
        raise ValueError("label_transform must return only 0 and 1")
    return out.astype(np.int8)


def walk_forward(X: pd.DataFrame, y: pd.Series, *, label_transform: Callable[[np.ndarray], np.ndarray] | None = None,
                 plan: tuple[RefitPlan, ...] | None = None, min_rows: int = MIN_TRAIN_ROWS) -> WalkForwardResult:
    """Monthly expanding-window walk-forward: the model of month M is fitted on rows t <= m_M - 2.

    Works on any consecutive span from its first Day, including one that continues past the
    Development period (Req 12.1). ``plan`` and ``min_rows`` exist for short synthetic tests.
    """
    Xv, yv, idx = _prepare(X, y)
    T = len(idx)
    plan = refit_plan(idx, min_rows=min_rows) if plan is None else _check_plan(plan, T)
    min_rows = _check_pos_int(min_rows, "min_rows")
    codes = np.zeros(T, dtype=np.int8)
    strength = np.zeros(T, dtype=np.int8)
    leaf = np.full(T, -1, dtype=np.int32)
    model_index = np.full(T, -1, dtype=np.int16)
    trees = []
    for i, r in enumerate(plan):
        yw = _window_labels(yv, r, label_transform)
        tree = fit_tree(Xv[: r.n_train], yw, model_id=r.model_id, window=(idx[0], idx[r.train_last]),
                        min_rows=min_rows)
        lf = tree.estimator.apply(Xv[r.decide_first: r.decide_last + 1])
        sl = slice(r.decide_first, r.decide_last + 1)
        codes[sl] = tree.code_lut[lf]
        strength[sl] = tree.strength_lut[lf]
        leaf[sl] = lf
        model_index[sl] = i
        trees.append(tree)
    return WalkForwardResult(codes=_ro(codes), strength=_ro(strength), leaf=_ro(leaf), model_index=_ro(model_index),
                             trees=tuple(trees), plan=plan, sklearn_version=SKLEARN_VERSION)


# ---------------------------------------------------------------------------- the Machine's Signal (Req 8)


def _signal(days: pd.DatetimeIndex, codes: np.ndarray, reasons: list[str | None], rule_id: str) -> rules.Signal:
    idx = pd.DatetimeIndex(_check_days(days).as_unit("ns"), name="ts_utc")
    frame = pd.DataFrame(
        {
            "position": pd.Series([POSITION_OF_CODE[int(c)] for c in codes.tolist()], index=idx, dtype=object),
            "rule_id": pd.Series([rule_id] * len(idx), index=idx, dtype=object),
            "reason_event_id": pd.Series(reasons, index=idx, dtype=object),
        },
        index=idx,
    )
    return rules.Signal(rule_id, frame)


def to_signal(result: WalkForwardResult | InSampleResult, days: pd.DatetimeIndex,
              *, rule_id: str | None = None) -> rules.Signal:
    """The Machine's Positions as a ``rules.Signal``; reason ids ``machine_leaf:<model id>:<leaf>``.

    ``rule_id`` defaults to ``machine`` for a walk-forward and ``machine-in-sample`` for the in-sample model.
    """
    if isinstance(result, WalkForwardResult):
        rid = MACHINE_RULE_ID if rule_id is None else rule_id
        ids = result.model_ids()
        codes, leaf = result.codes, result.leaf
    elif isinstance(result, InSampleResult):
        rid = IN_SAMPLE_RULE_ID if rule_id is None else rule_id
        ids = [result.tree.model_id] * result.codes.size
        codes, leaf = result.codes, result.leaf
    else:
        raise ValueError(f"result must be a WalkForwardResult or InSampleResult, got {type(result).__name__}")
    if len(days) != codes.size:
        raise ValueError(f"days has {len(days)} Days for {codes.size} decisions")
    reasons = [None if m is None else f"machine_leaf:{m}:{int(lf)}" for m, lf in zip(ids, leaf.tolist())]
    return _signal(days, codes, reasons, rid)


# ---------------------------------------------------------------------------- Horoscope (Req 9)


def _extract_rules(est: DecisionTreeClassifier, model_id: str, counts: Mapping[int, tuple[int, int]],
                   ps: Mapping[int, Fraction], codes: Mapping[int, int],
                   strengths: Mapping[int, int]) -> tuple[LearnedRule, ...]:
    t = est.tree_
    left, right = t.children_left, t.children_right
    feat, thr = t.feature, t.threshold
    out: list[LearnedRule] = []
    stack: list[tuple[int, tuple[Condition, ...]]] = [(0, ())]
    while stack:  # depth-first, left child first
        node, conds = stack.pop()
        if left[node] == _TREE_LEAF:
            n1, n0 = counts[node]
            rule = LearnedRule(
                model_id=model_id, leaf=int(node), conditions=conds, bounds=_merge_bounds(conds),
                position=POSITION_OF_CODE[codes[node]], strength=int(strengths[node]), n1=n1, n0=n0,
                p_up=ps[node], text="",
            )
            out.append(replace(rule, text=render_rule(rule)))
            continue
        f, th = FEATURE_NAMES[int(feat[node])], float(thr[node])
        stack.append((int(right[node]), conds + (Condition(f, ">", th),)))
        stack.append((int(left[node]), conds + (Condition(f, "<=", th),)))
    return tuple(out)


def _merge_bounds(conds: Sequence[Condition]) -> Mapping[str, tuple[float | None, float | None]]:
    b: dict[str, list[float | None]] = {}
    for c in conds:
        lo, hi = b.setdefault(c.feature, [None, None])
        if c.op == ">":
            b[c.feature][0] = c.threshold if lo is None else max(lo, c.threshold)
        else:
            b[c.feature][1] = c.threshold if hi is None else min(hi, c.threshold)
    return MappingProxyType({f: (b[f][0], b[f][1]) for f in FEATURE_NAMES if f in b})


def horoscope(tree: FittedTree) -> tuple[LearnedRule, ...]:
    """Every Leaf of a fitted tree as a Learned rule, depth-first, left child first."""
    if not isinstance(tree, FittedTree):
        raise ValueError(f"tree must be a FittedTree, got {type(tree).__name__}")
    return _extract_rules(tree.estimator, tree.model_id, tree.leaf_counts, tree.leaf_p, tree.leaf_code,
                          tree.leaf_strength)


def _structure(tree: FittedTree) -> dict:
    t = tree.estimator.tree_
    left, right, feat, thr = t.children_left, t.children_right, t.feature, t.threshold
    totals: dict[int, tuple[int, int]] = {}

    def count(node: int) -> tuple[int, int]:
        if left[node] == _TREE_LEAF:
            totals[node] = tree.leaf_counts[node]
        else:
            a, b = count(int(left[node])), count(int(right[node]))
            totals[node] = (a[0] + b[0], a[1] + b[1])
        return totals[node]

    count(0)
    nodes = []
    stack = [(0, 0)]
    while stack:
        node, depth = stack.pop()
        is_leaf = bool(left[node] == _TREE_LEAF)
        n1, n0 = totals[node]
        d: dict[str, Any] = {"node": node, "depth": depth, "leaf": is_leaf, "n1": int(n1), "n0": int(n0)}
        if is_leaf:
            d.update(feature=None, threshold=None, left=None, right=None,
                     position=POSITION_OF_CODE[tree.leaf_code[node]], strength=int(tree.leaf_strength[node]))
        else:
            d.update(feature=FEATURE_NAMES[int(feat[node])], threshold=float(thr[node]), left=int(left[node]),
                     right=int(right[node]), position=None, strength=None)
            stack.append((int(right[node]), depth + 1))
            stack.append((int(left[node]), depth + 1))
        nodes.append(d)
    return {"model_id": tree.model_id, "max_depth": int(t.max_depth), "n_leaves": int(tree.leaf_ids.size),
            "nodes": nodes}


# ---- rendering templates (design.md "Rendering templates")

_TITLE = {"sun": "the Sun", "moon": "the Moon", "mercury": "Mercury", "venus": "Venus", "mars": "Mars",
          "jupiter": "Jupiter", "saturn": "Saturn"}
SIGN_NAMES = tuple(s.capitalize() for s in sky.SIGNS)
_MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
           "November", "December")
# The Sun enters every sign between the 18th and the 23rd of a month (Aries about 20 March), so each
# Sun sign is a calendar season "late <month> to late <next month>" (checked against de421 in the tests).
SUN_SIGN_SEASONS = tuple(f"late {_MONTHS[(i + 2) % 12]} to late {_MONTHS[(i + 3) % 12]}" for i in range(12))
_ASPECT_WORDS = {
    "conj": ("are conjunct (within 3°)", "are not conjunct"),
    "soft": ("are in a soft aspect (sextile or trine, within 3°)", "are not in a soft aspect"),
    "hard": ("are in a hard aspect (square or opposition, within 3°)", "are not in a hard aspect"),
}
_PHASE_HALVES = (
    ((0.0, 180.0), "the Moon is waxing"),
    ((180.0, 360.0), "the Moon is waning"),
    ((270.0, 450.0), "the Moon is in the new-moon half of its cycle"),
    ((90.0, 270.0), "the Moon is in the full-moon half of its cycle"),
)
PHASE_HALF_TOLERANCE_DEG = 0.5  # arc ends this close to a half boundary print as the phase word
_CARDINALS = ((0.0, "new moon"), (90.0, "first quarter"), (180.0, "full moon"), (270.0, "last quarter"))
_OCTANTS = ("waxing crescent", "waxing gibbous", "waning gibbous", "waning crescent")


def _int_set(lo: float | None, hi: float | None, values: Sequence[int]) -> list[int]:
    return [v for v in values if (lo is None or v > lo) and (hi is None or v <= hi)]


def _join(parts: Sequence[str]) -> str:
    if len(parts) <= 2:
        return " and ".join(parts)
    return ", ".join(parts[:-1]) + " and " + parts[-1]


def _sign_text(feature: str, lo: float | None, hi: float | None) -> str:
    who = _TITLE["moon" if feature == "moon_sign" else "sun"]
    signs = _int_set(lo, hi, range(12))
    if not signs:
        return f"{who} is in no sign"
    names = [SIGN_NAMES[s] for s in signs]
    if len(names) <= 3:
        where = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " or " + names[-1]
        text = f"{who} is in {where}"
    else:
        text = f"{who} is in a sign from {names[0]} to {names[-1]}"
    if feature == "sun_sign":
        a = SUN_SIGN_SEASONS[signs[0]].split(" to ")[0]
        b = SUN_SIGN_SEASONS[signs[-1]].split(" to ")[1]
        text += f" (that is, the calendar season from {a} to {b})"
    return text


def _flag_text(feature: str, lo: float | None, hi: float | None) -> str:
    vals = _int_set(lo, hi, (0, 1))
    if feature.startswith("retro_"):
        body = _TITLE[feature[len("retro_"):]]
        return {(1,): f"{body} is retrograde", (0,): f"{body} is direct"}.get(tuple(vals), f"{body} is direct or retrograde")
    _, a, b, group = feature.split("_")
    pair = f"{_TITLE[a]} and {_TITLE[b]}"
    yes, no = _ASPECT_WORDS[group]
    return {(1,): f"{pair} {yes}", (0,): f"{pair} {no}"}.get(tuple(vals), f"{pair} are or are not in this aspect")


def _range_text(lo: float | None, hi: float | None) -> str:
    if lo is not None and hi is not None:
        return f"more than {lo:.1f} and at most {hi:.1f} days"
    if lo is not None:
        return f"more than {lo:.1f} days"
    return f"at most {hi:.1f} days"


def _pieces(x0: float, x1: float) -> list[tuple[float, float]]:
    out = []
    for shift in (-360.0, 0.0, 360.0):
        a, b = max(x0 + shift, 0.0), min(x1 + shift, 360.0)
        if b > a:
            out.append((a, b))
    return out


def _gt_arcs(feature: str, a: float) -> list[tuple[float, float]]:
    """Elongation arcs where sin e > a (or cos e > a), as pieces of [0, 360]."""
    a = min(1.0, max(-1.0, float(a)))
    if feature == "moon_elong_sin":
        s = math.degrees(math.asin(a))
        return _pieces(s, 180.0 - s)
    c = math.degrees(math.acos(a))
    return _pieces(-c, c)


def _complement(pieces: list[tuple[float, float]]) -> list[tuple[float, float]]:
    out, cur = [], 0.0
    for a, b in sorted(pieces):
        if a > cur:
            out.append((cur, a))
        cur = max(cur, b)
    if cur < 360.0:
        out.append((cur, 360.0))
    return out


def _intersect(A: list[tuple[float, float]], B: list[tuple[float, float]]) -> list[tuple[float, float]]:
    return sorted((max(a0, b0), min(a1, b1)) for a0, a1 in A for b0, b1 in B if min(a1, b1) > max(a0, b0))


def _elong_arcs(bounds: Mapping[str, tuple[float | None, float | None]]) -> list[tuple[float, float]]:
    """Arcs of elongation allowed by the sin/cos bounds; a wrapping arc ends above 360."""
    arcs = [(0.0, 360.0)]
    for f in _ELONG:
        if f in bounds:
            lo, hi = bounds[f]
            if lo is not None:
                arcs = _intersect(arcs, _gt_arcs(f, lo))
            if hi is not None:
                arcs = _intersect(arcs, _complement(_gt_arcs(f, hi)))
    merged: list[list[float]] = []
    for a, b in sorted(arcs):
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    if len(merged) >= 2 and merged[0][0] <= 0.0 and merged[-1][1] >= 360.0:
        first = merged.pop(0)
        merged[-1][1] = first[1] + 360.0
    return [(a, b) for a, b in merged]


def _circ(x: float, y: float) -> float:
    return abs(((x - y + 180.0) % 360.0) - 180.0)


def _phase_name(x: float) -> str:
    x = x % 360.0
    for c, name in _CARDINALS:
        if _circ(x, c) < 0.05:
            return name
    return _OCTANTS[min(int(x // 90.0), 3)]


def _elong_text(bounds: Mapping[str, tuple[float | None, float | None]]) -> str:
    arcs = _elong_arcs(bounds)
    if not arcs:
        return "the Moon's elongation is in an empty arc"
    if len(arcs) == 1:
        a, b = arcs[0]
        for (ca, cb), words in _PHASE_HALVES:
            if _circ(a, ca) <= PHASE_HALF_TOLERANCE_DEG and _circ(b, cb) <= PHASE_HALF_TOLERANCE_DEG and b - a < 360.0:
                return words
    texts = [f"{a % 360.0:.1f}° to {b % 360.0:.1f}° ({_phase_name(a)} to {_phase_name(b)})" for a, b in arcs]
    return "the Moon's elongation runs from " + " or from ".join(texts)


def _render_parts(bounds: Mapping[str, tuple[float | None, float | None]]) -> list[tuple[str, str]]:
    """(group, text) per bounded feature group, in FEATURE_NAMES order; sin and cos form one group."""
    parts: list[tuple[str, str]] = []
    for f in FEATURE_NAMES:
        if f not in bounds:
            continue
        lo, hi = bounds[f]
        if f in _ELONG:
            if not any(g == "elongation" for g, _ in parts):
                parts.append(("elongation", _elong_text(bounds)))
        elif f in ("moon_sign", "sun_sign"):
            parts.append((f, _sign_text(f, lo, hi)))
        elif f == "days_since_lunar_eclipse":
            parts.append((f, f"the last lunar eclipse was {_range_text(lo, hi)} ago"))
        elif f == "days_to_lunar_eclipse":
            parts.append((f, f"a lunar eclipse is {_range_text(lo, hi)} away"))
        else:
            parts.append((f, _flag_text(f, lo, hi)))
    return parts


def render_rule(rule: LearnedRule) -> str:
    """Plain text of a Learned rule from its merged bounds, position, strength and counts only."""
    if not isinstance(rule, LearnedRule):
        raise ValueError(f"rule must be a LearnedRule, got {type(rule).__name__}")
    verb = {"LONG": "goes LONG", "SHORT": "goes SHORT", "FLAT": "stays FLAT"}[rule.position]
    tail = (f"(strength {rule.strength}; fired on {rule.n1 + rule.n0} training days: "
            f"{rule.n1} up, {rule.n0} not up)")
    parts = [t for _, t in _render_parts(rule.bounds)]
    if not parts:
        return f"Whatever the sky, the Machine {verb} {tail}"
    return f"When {_join(parts)}, the Machine {verb} {tail}"


# ---------------------------------------------------------------------------- the Chance null (Req 10)


def rotation_numerators(rng: np.random.Generator, n_null: int) -> np.ndarray:
    """U drawn once per Test, without replacement, from [ROTATION_U_MIN, ROTATION_U_MAX], in drawn order."""
    if not isinstance(rng, np.random.Generator):
        raise ValueError(f"rng must be a numpy Generator, got {type(rng).__name__}")
    n_adm = ROTATION_U_MAX - ROTATION_U_MIN + 1
    if isinstance(n_null, bool) or not isinstance(n_null, (int, np.integer)) or not 1 <= n_null <= n_adm:
        raise ValueError(f"n_null {n_null!r} must be an int in [1, {n_adm}]")
    return rng.choice(np.arange(ROTATION_U_MIN, ROTATION_U_MAX + 1, dtype=np.int64), size=int(n_null),
                      replace=False).astype(np.int64)


def rotation_offset(u: int, n: int) -> int:
    """k = (u * n) // ROTATION_DENOMINATOR in exact integer arithmetic."""
    for name, v in (("u", u), ("n", n)):
        if isinstance(v, bool) or not isinstance(v, (int, np.integer)) or v < 0:
            raise ValueError(f"{name} {v!r} must be an int >= 0")
    return (int(u) * int(n)) // ROTATION_DENOMINATOR


def _check_offset(k: int, n: int) -> None:
    if n >= MIN_TRAIN_ROWS and not MIN_ROTATION_DAYS <= k <= n - MIN_ROTATION_DAYS:
        raise RuntimeError(f"rotation offset {k} for a window of {n} rows is outside [30, n - 30]")


def rotate_window_labels(y_window: np.ndarray, u: int) -> np.ndarray:
    """numpy.roll(y, k) with k = (u * n) // 10**6; reorders only the window's own Labels."""
    if not isinstance(y_window, np.ndarray) or y_window.ndim != 1:
        raise ValueError("y_window must be a 1D numpy array")
    if isinstance(u, bool) or not isinstance(u, (int, np.integer)) or not ROTATION_U_MIN <= u <= ROTATION_U_MAX:
        raise ValueError(f"u {u!r} must be an int in [{ROTATION_U_MIN}, {ROTATION_U_MAX}]")
    n = int(y_window.size)
    k = rotation_offset(int(u), n)
    _check_offset(k, n)
    return np.roll(y_window, k)


def _null_codes_with(X: pd.DataFrame, y: pd.Series, transforms: Sequence[Callable[[np.ndarray], np.ndarray]],
                     *, plan: tuple[RefitPlan, ...] | None = None,
                     min_rows: int = MIN_TRAIN_ROWS) -> tuple[np.ndarray, np.ndarray]:
    """Codes and strengths of one walk-forward per label transform (the real pipeline, minus text)."""
    Xv, yv, idx = _prepare(X, y)
    T = len(idx)
    min_rows = _check_pos_int(min_rows, "min_rows")
    plan = refit_plan(idx, min_rows=min_rows) if plan is None else _check_plan(plan, T)
    n = len(transforms)
    codes = np.zeros((n, T), dtype=np.int8)
    strength = np.zeros((n, T), dtype=np.int8)
    for j, tf in enumerate(transforms):
        for r in plan:
            core = _fit_core(Xv[: r.n_train], _window_labels(yv, r, tf), min_rows)
            lf = core.est.apply(Xv[r.decide_first: r.decide_last + 1])
            codes[j, r.decide_first: r.decide_last + 1] = core.code_lut[lf]
            strength[j, r.decide_first: r.decide_last + 1] = core.strength_lut[lf]
    return codes, strength


def null_codes(X: pd.DataFrame, y: pd.Series, numerators: np.ndarray, *, plan: tuple[RefitPlan, ...] | None = None,
               min_rows: int = MIN_TRAIN_ROWS) -> tuple[np.ndarray, np.ndarray]:
    """Position codes and strengths (int8, shape (n, T)) of the Null draws, in the order of ``numerators``.

    Each draw reruns the complete walk-forward with every Training window's Labels rotated by the
    draw's numerator. Each draw depends only on its numerator.
    """
    U = np.asarray(numerators)
    if U.ndim != 1 or not np.issubdtype(U.dtype, np.integer):
        raise ValueError("numerators must be a 1D integer array")
    if U.size and (U.min() < ROTATION_U_MIN or U.max() > ROTATION_U_MAX):
        raise ValueError(f"numerators must lie in [{ROTATION_U_MIN}, {ROTATION_U_MAX}]")
    transforms = [lambda yw, u=int(u): rotate_window_labels(yw, u) for u in U.tolist()]
    return _null_codes_with(X, y, transforms, plan=plan, min_rows=min_rows)


# ---------------------------------------------------------------------------- in-sample display (Req 12.3, 13)


def final_model(X_dev: pd.DataFrame, y_dev: pd.Series, *, min_rows: int = MIN_TRAIN_ROWS) -> FittedTree:
    """The tree fitted on every known Development-period Label (model id ``final-dev``), for act 3 only.

    Never used for a Test-period Decision (Req 12.3 as amended).
    """
    Xv, yv, idx = _prepare(X_dev, y_dev)
    known = np.flatnonzero(yv >= 0)
    if known.size == 0 or known.tolist() != list(range(known.size)):
        raise ValueError("y_dev must be known on a prefix of the Days (missing only at the end)")
    n = int(known.size)
    return fit_tree(Xv[:n], yv[:n].astype(np.int8), model_id=FINAL_MODEL_ID, window=(idx[0], idx[n - 1]),
                    min_rows=min_rows)


def in_sample(X_dev: pd.DataFrame, y_dev: pd.Series, *, min_rows: int = MIN_TRAIN_ROWS) -> InSampleResult:
    """The final-dev tree predicting the very Days it was fitted on. Labelled in_sample; never a Test."""
    tree = final_model(X_dev, y_dev, min_rows=min_rows)
    Xv, _, idx = _prepare(X_dev, y_dev)
    lf = tree.estimator.apply(Xv)
    codes = tree.code_lut[lf]
    strength = tree.strength_lut[lf]
    reasons = [f"machine_leaf:{tree.model_id}:{int(x)}" for x in lf.tolist()]
    sig = _signal(idx, codes, reasons, IN_SAMPLE_RULE_ID)
    return InSampleResult(label=IN_SAMPLE_LABEL, signal=sig, strength=_ro(strength), tree=tree,
                          structure=MappingProxyType(tree.structure()), codes=_ro(codes),
                          leaf=_ro(lf.astype(np.int32)))
