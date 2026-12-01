"""Paper-trading engine: simulate one rule's daily target positions on daily candles.

Entertainment and educational project. Not financial advice. Paper trading only: no exchange
accounts, no API keys, no order endpoints. The engine reads no files; it simulates the frames it
is given (see .kiro/specs/paper-engine/design.md).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from types import MappingProxyType

import numpy as np
import pandas as pd

POSITIONS = ("LONG", "FLAT", "SHORT")
POSITION_CODES = MappingProxyType({"LONG": 1, "FLAT": 0, "SHORT": -1})
MODES = ("spot", "futures")
LEVERAGES = (1, 2, 3)
DEFAULT_COMMISSION = 0.001
DEFAULT_SLIPPAGE = 0.0005
DEFAULT_INITIAL_EQUITY = 10_000.0

_MAX_COST = 0.05


def _is_real(x: object) -> bool:
    return isinstance(x, (int, float, np.integer, np.floating)) and not isinstance(x, (bool, np.bool_))


@dataclass(frozen=True, slots=True)
class EngineConfig:
    mode: str
    leverage: int = 1
    commission: float = DEFAULT_COMMISSION
    slippage: float = DEFAULT_SLIPPAGE
    initial_equity: float = DEFAULT_INITIAL_EQUITY

    def __post_init__(self) -> None:
        if not isinstance(self.mode, str) or self.mode not in MODES:
            raise ValueError(f"mode {self.mode!r} is not one of {MODES}")
        lev = self.leverage
        if (
            not isinstance(lev, (int, np.integer))
            or isinstance(lev, (bool, np.bool_))
            or int(lev) not in LEVERAGES
        ):
            raise ValueError(f"leverage {lev!r} must be an int in {LEVERAGES}")
        object.__setattr__(self, "leverage", int(lev))
        if self.mode == "spot" and self.leverage != 1:
            raise ValueError(f"spot mode is 1x only, got leverage {self.leverage}")
        for name in ("commission", "slippage"):
            v = getattr(self, name)
            if not _is_real(v) or not math.isfinite(v) or not (0 <= v < _MAX_COST):
                raise ValueError(f"{name} {v!r} must be a finite real number in [0, {_MAX_COST})")
            object.__setattr__(self, name, float(v))
        e0 = self.initial_equity
        if not _is_real(e0) or not math.isfinite(e0) or not e0 > 0:
            raise ValueError(f"initial_equity {e0!r} must be a finite real number > 0")
        object.__setattr__(self, "initial_equity", float(e0))

    @property
    def kb(self) -> float:
        """Buy cost factor s + c(1 + s)."""
        return self.slippage + self.commission * (1.0 + self.slippage)

    @property
    def ks(self) -> float:
        """Sell cost factor s + c(1 - s)."""
        return self.slippage + self.commission * (1.0 - self.slippage)


@dataclass(frozen=True, slots=True)
class Liquidation:
    day_utc: pd.Timestamp
    price: float
    position: str
    units: float
    equity_before: float
    gapped: bool
    shortfall: float
    trade_id: int


@dataclass(frozen=True, slots=True)
class MarketArrays:
    index: pd.DatetimeIndex
    open: np.ndarray
    high: np.ndarray
    low: np.ndarray
    close: np.ndarray
    funding: np.ndarray
    cum_of: np.ndarray
    mode: str


@dataclass(frozen=True, slots=True)
class EngineResult:
    equity: pd.Series
    returns: pd.Series
    held: pd.Series
    ledger: pd.DataFrame
    fills: pd.DataFrame
    trades: pd.DataFrame
    liquidation: Liquidation | None
    config: EngineConfig


# ---------------------------------------------------------------------------- validation

_PRICE_COLUMNS = ("open", "high", "low", "close")
_POSITION_COLUMNS = ("position", "rule_id", "reason_event_id")
_ONE_DAY = pd.Timedelta(days=1)
_CHUNK = 256


def _is_utc(idx: pd.DatetimeIndex) -> bool:
    return idx.tz is not None and str(idx.tz) == "UTC"


def _day(idx: pd.Index, i: int) -> str:
    return str(idx[i].date()) if isinstance(idx[i], pd.Timestamp) else repr(idx[i])


def _validate_ohlcv(ohlcv: pd.DataFrame) -> None:
    if not isinstance(ohlcv, pd.DataFrame):
        raise ValueError("ohlcv must be a pandas DataFrame")
    idx = ohlcv.index
    if not isinstance(idx, pd.DatetimeIndex) or not _is_utc(idx):
        raise ValueError("ohlcv index must be a UTC DatetimeIndex of consecutive Day starts")
    if len(idx) < 2:
        raise ValueError(f"ohlcv needs at least 2 Days for a fill, got {len(idx)}")
    not_midnight = np.flatnonzero(idx != idx.normalize())
    if not_midnight.size:
        raise ValueError(f"ohlcv index is not a Day start at {idx[not_midnight[0]]}")
    steps = np.flatnonzero((idx[1:] - idx[:-1]) != _ONE_DAY)
    if steps.size:
        i = int(steps[0]) + 1
        raise ValueError(
            f"ohlcv index is not consecutive Days (duplicate, gap or disorder) at {_day(idx, i)}"
        )
    missing = [c for c in _PRICE_COLUMNS if c not in ohlcv.columns]
    if missing:
        raise ValueError(f"ohlcv lacks price columns {missing}")
    arrays = {}
    for col in _PRICE_COLUMNS:
        try:
            arr = ohlcv[col].to_numpy(dtype=np.float64)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"ohlcv column {col!r} is not numeric") from exc
        bad = np.flatnonzero(~np.isfinite(arr) | ~(arr > 0))
        if bad.size:
            raise ValueError(f"ohlcv column {col!r} is not finite and > 0 on {_day(idx, int(bad[0]))}")
        arrays[col] = arr
    o, h, lo, c = (arrays[k] for k in _PRICE_COLUMNS)
    bad = np.flatnonzero((lo > np.minimum(o, c)) | (h < np.maximum(o, c)))
    if bad.size:
        raise ValueError(
            f"ohlcv violates low <= min(open, close) <= max(open, close) <= high on {_day(idx, int(bad[0]))}"
        )


def _funding_array(funding: pd.DataFrame | None, idx: pd.DatetimeIndex, mode: str) -> np.ndarray:
    if mode == "spot":
        return np.zeros(len(idx), dtype=np.float64)
    if funding is None:
        raise ValueError("futures mode needs a daily funding frame, got None")
    if not isinstance(funding, pd.DataFrame) or "funding_rate_sum" not in funding.columns:
        raise ValueError("funding frame lacks the column 'funding_rate_sum'")
    if not isinstance(funding.index, pd.DatetimeIndex) or not _is_utc(funding.index):
        raise ValueError("funding index must be a UTC DatetimeIndex")
    if not funding.index.is_unique:
        raise ValueError("funding index has duplicate Days")
    try:
        f = funding["funding_rate_sum"].reindex(idx).to_numpy(dtype=np.float64)
    except (TypeError, ValueError) as exc:
        raise ValueError("funding column 'funding_rate_sum' is not numeric") from exc
    bad = np.flatnonzero(~np.isfinite(f))
    if bad.size:
        raise ValueError(f"funding is missing or not finite on {_day(idx, int(bad[0]))}")
    return f


def _validate_positions(positions: pd.DataFrame, idx: pd.DatetimeIndex) -> None:
    if not isinstance(positions, pd.DataFrame):
        raise ValueError("positions must be a pandas DataFrame")
    pidx = positions.index
    if not pidx.equals(idx):
        first = next((i for i in range(min(len(pidx), len(idx))) if pidx[i] != idx[i]), min(len(pidx), len(idx)))
        where = _day(idx, first) if first < len(idx) else _day(pidx, first)
        raise ValueError(
            f"positions index does not equal the ohlcv index: lengths {len(pidx)} vs {len(idx)}, "
            f"first difference at row {first} ({where})"
        )
    missing = [c for c in _POSITION_COLUMNS if c not in positions.columns]
    if missing:
        raise ValueError(f"positions lack columns {missing}")
    pos = positions["position"]
    ok = np.array([isinstance(v, str) and v in POSITIONS for v in pos.tolist()], dtype=bool)
    if not ok.all():
        bad_vals: list = []
        for v in pos[~ok].tolist():
            if not any(v is b or v == b for b in bad_vals):
                bad_vals.append(v)
        first = int(np.flatnonzero(~ok)[0])
        raise ValueError(
            f"positions hold values outside {POSITIONS}: {bad_vals[:5]!r}, first on {_day(idx, first)}"
        )
    rule_ids = list(dict.fromkeys(positions["rule_id"].tolist()))
    if len(rule_ids) != 1 or not isinstance(rule_ids[0], str) or not rule_ids[0]:
        raise ValueError(f"positions must hold exactly one non-empty rule_id (one rule per test), got {rule_ids[:5]!r}")
    for i, v in enumerate(positions["reason_event_id"].tolist()):
        if v is None or isinstance(v, str):
            continue
        if isinstance(v, float) and math.isnan(v):
            continue
        raise ValueError(f"reason_event_id must be a str or None, got {v!r} on {_day(idx, i)}")


def _encode(positions: pd.DataFrame, mode: str) -> np.ndarray:
    pos = positions["position"].to_numpy(dtype=object)
    codes = np.select([pos == "LONG", pos == "SHORT"], [1, -1], 0).astype(np.int8)
    return np.maximum(codes, 0) if mode == "spot" else codes


def _readonly(a: np.ndarray) -> np.ndarray:
    a = np.ascontiguousarray(a, dtype=np.float64).copy()
    a.flags.writeable = False
    return a


def prepare_market(ohlcv: pd.DataFrame, funding: pd.DataFrame | None, cfg: EngineConfig) -> MarketArrays:
    """Validate the candles (and, in futures mode, the funding) once and return read-only arrays."""
    if not isinstance(cfg, EngineConfig):
        raise ValueError("cfg must be an EngineConfig")
    _validate_ohlcv(ohlcv)
    idx = ohlcv.index
    f = _funding_array(funding, idx, cfg.mode)
    o, h, lo, c = (ohlcv[k].to_numpy(dtype=np.float64) for k in _PRICE_COLUMNS)
    cum = np.empty(len(idx) + 1, dtype=np.float64)
    cum[0] = 0.0
    np.cumsum(o * f, out=cum[1:])
    return MarketArrays(
        index=idx.copy(),
        open=_readonly(o),
        high=_readonly(h),
        low=_readonly(lo),
        close=_readonly(c),
        funding=_readonly(f),
        cum_of=_readonly(cum),
        mode=cfg.mode,
    )


# ---------------------------------------------------------------------------- kernel


def _shift(a: np.ndarray, fill: float) -> np.ndarray:
    out = np.empty_like(a)
    out[:, 0] = fill
    out[:, 1:] = a[:, :-1]
    return out


# Liquidation kinds, in the order they are checked within one Day.
_KIND_NONE, _KIND_GAP, _KIND_COST, _KIND_OPEN, _KIND_INTRA = 0, 1, 2, 3, 4


def _kernel(m: MarketArrays, d: np.ndarray, cfg: EngineConfig, full: bool = False) -> dict:
    """Simulate every row of the (n, T) decision codes at once; no Python loop over Days.

    See design.md "Kernel algorithm". Values after a row's first liquidation Day describe a
    hypothetical account and are masked out before anything is returned.
    """
    n, T = d.shape
    L = float(cfg.leverage)
    kb, ks = cfg.kb, cfg.ks
    O, H, Lo, C = m.open, m.high, m.low, m.close
    G, Gm = m.cum_of[1:], m.cum_of
    idx = np.arange(T)

    # 1-2. held positions, opens and closes
    h = np.zeros((n, T), dtype=np.int8)
    h[:, 1:] = d[:, :-1]
    hp = np.zeros((n, T), dtype=np.int8)
    hp[:, 1:] = h[:, :-1]
    held = h != 0
    changed = h != hp
    opens = changed & held
    closes = changed & (hp != 0)

    # 3. segment start Day
    a = np.maximum.accumulate(np.where(opens, idx, 0), axis=1)

    # 4. current segment, per Day
    long_ = h > 0
    k = np.where(long_, kb, ks)
    base = 1.0 / (1.0 + L * k)
    rho = L * base
    Oa = O[a]
    u = h * rho / Oa
    S = G - Gm[a]
    Pliq = Oa + S - h * Oa / L
    # E(P) / E_pre = base + u((P - Oa) - S) = u (P - Pliq). The second form is used because it
    # avoids cancellation when the price is far from the entry open (spot: Pliq = 0 exactly).
    e_open = np.where(held, u * (O - Pliq), 1.0)
    e_close = np.where(held, u * (C - Pliq), 1.0)

    # 5. closing factor of the segment that closes at this open
    u_p, Oa_p, Pliq_p, rho_p = (_shift(x, 1.0) for x in (u, Oa, Pliq, rho))
    kc = np.where(hp > 0, ks, kb)
    e_gap = u_p * (O - Pliq_p)
    X = np.where(closes, e_gap - rho_p * kc * O / Oa_p, 1.0)

    # 6. multiplicative equity across segments
    M = np.cumprod(np.maximum(X, 0.0), axis=1)

    # 7. liquidation checks, in order (a), (b), (c), intraday
    liq_gap = closes & (e_gap <= 0.0)
    liq_cost = closes & ~liq_gap & (X <= 0.0)
    liq_open = held & (e_open <= 0.0)
    liq_intra = held & ((long_ & (Lo <= Pliq)) | ((h < 0) & (H >= Pliq)) | (e_close <= 0.0))
    any_liq = liq_gap | liq_cost | liq_open | liq_intra
    has = any_liq.any(axis=1)
    j = np.where(has, np.argmax(any_liq, axis=1), T)

    # 8. equity, with death masking
    dead = idx[None, :] >= j[:, None]
    E = cfg.initial_equity * M * e_close
    E[dead] = 0.0

    # 9. simple returns, no division by a zero equity
    prev = E[:, :-1]
    alive = prev > 0.0
    r = np.zeros((n, T - 1), dtype=np.float64)
    np.divide(E[:, 1:], prev, out=r, where=alive)
    np.subtract(r, 1.0, out=r, where=alive)

    out = {"returns": r}
    if full:
        rows = np.arange(n)
        jj = np.minimum(j, T - 1)
        kind = np.where(
            ~has,
            _KIND_NONE,
            np.where(
                liq_gap[rows, jj],
                _KIND_GAP,
                np.where(liq_cost[rows, jj], _KIND_COST, np.where(liq_open[rows, jj], _KIND_OPEN, _KIND_INTRA)),
            ),
        )
        out.update(
            h=h, hp=hp, opens=opens, closes=closes, a=a, u=u, base=base, e_open=e_open,
            e_close=e_close, e_gap=e_gap, X=X, M=M, Pliq=Pliq, E=E, j=j, kind=kind,
        )
    return out


def _check_codes(codes: np.ndarray, T: int) -> np.ndarray:
    if not isinstance(codes, np.ndarray):
        raise ValueError("codes must be a numpy integer array")
    if codes.ndim not in (1, 2):
        raise ValueError(f"codes must have shape (T,) or (n, T), got ndim {codes.ndim}")
    if not np.issubdtype(codes.dtype, np.integer):
        raise ValueError(f"codes must have an integer dtype, got {codes.dtype}")
    if codes.shape[-1] != T:
        raise ValueError(f"codes have length {codes.shape[-1]}, the market has {T} Days")
    if codes.size and (codes.min() < -1 or codes.max() > 1):
        raise ValueError("codes must be in {-1, 0, 1}")
    return codes


def returns_fast(market: MarketArrays, codes: np.ndarray, cfg: EngineConfig) -> np.ndarray:
    """Daily returns for one positions-code array (T,) or a batch (n, T); same kernel as `run`."""
    if not isinstance(market, MarketArrays):
        raise ValueError("market must come from prepare_market")
    if not isinstance(cfg, EngineConfig):
        raise ValueError("cfg must be an EngineConfig")
    if market.mode != cfg.mode:
        raise ValueError(f"market was prepared for mode {market.mode!r}, cfg mode is {cfg.mode!r}")
    T = len(market.open)
    _check_codes(codes, T)
    d = codes.reshape(1, T) if codes.ndim == 1 else codes
    d = d.astype(np.int8)  # a copy: the caller's array is never touched
    if cfg.mode == "spot":
        np.maximum(d, 0, out=d)
    out = np.empty((d.shape[0], T - 1), dtype=np.float64)
    for start in range(0, d.shape[0], _CHUNK):
        out[start : start + _CHUNK] = _kernel(market, d[start : start + _CHUNK], cfg)["returns"]
    return out[0] if codes.ndim == 1 else out


_POS_NAME = {1: "LONG", 0: "FLAT", -1: "SHORT"}

_FILL_COLUMNS = {
    "fill_day_utc": "dt", "decision_day_utc": "dt", "side": object, "action": object,
    "position": object, "units": np.float64, "ref_price": np.float64, "fill_price": np.float64,
    "ref_notional": np.float64, "commission": np.float64, "slippage": np.float64,
    "equity_after": np.float64, "trade_id": np.int64, "rule_id": object, "reason_event_id": object,
}
_TRADE_COLUMNS = {
    "trade_id": np.int64, "rule_id": object, "position": object, "entry_decision_day_utc": "dt",
    "entry_day_utc": "dt", "entry_reason_event_id": object, "entry_ref_price": np.float64,
    "entry_fill_price": np.float64, "units": np.float64, "entry_ref_notional": np.float64,
    "entry_equity": np.float64, "exit_decision_day_utc": "dt", "exit_day_utc": "dt",
    "exit_reason_event_id": object, "exit_ref_price": np.float64, "exit_fill_price": np.float64,
    "exit_reason": object, "commission": np.float64, "slippage": np.float64,
    "funding": np.float64, "pnl": np.float64,
}


def _frame(records: list[dict], schema: dict, dt_dtype) -> pd.DataFrame:
    cols = {}
    for name, kind in schema.items():
        vals = [r[name] for r in records]
        if kind == "dt":
            cols[name] = pd.Series(pd.DatetimeIndex(vals, dtype=dt_dtype) if vals else pd.DatetimeIndex([], dtype=dt_dtype))
        elif kind is object:
            cols[name] = pd.Series(vals, dtype=object)
        else:
            cols[name] = pd.Series(np.asarray(vals, dtype=kind) if vals else np.empty(0, dtype=kind))
    return pd.DataFrame(cols, index=pd.RangeIndex(len(records)))


def _reason(v: object) -> str | None:
    return v if isinstance(v, str) else None


def run(
    ohlcv: pd.DataFrame, positions: pd.DataFrame, funding: pd.DataFrame | None, cfg: EngineConfig
) -> EngineResult:
    """Simulate one rule's Positions frame on daily candles; see design.md for every formula."""
    market = prepare_market(ohlcv, funding, cfg)
    idx = market.index
    _validate_positions(positions, idx)
    codes = _encode(positions, cfg.mode)
    T = len(idx)
    k = _kernel(market, codes.reshape(1, T), cfg, full=True)
    row = {name: (val[0] if isinstance(val, np.ndarray) and val.ndim == 2 else val) for name, val in k.items()}
    j, kind = int(k["j"][0]), int(k["kind"][0])
    O, H, Lo, C, f = market.open, market.high, market.low, market.close, market.funding
    E0, c, s = cfg.initial_equity, cfg.commission, cfg.slippage
    h, M, E = row["h"].astype(np.int64), row["M"], row["E"]
    rule_id = str(positions["rule_id"].iloc[0])
    reasons = [_reason(v) for v in positions["reason_event_id"].tolist()]
    alive = np.arange(T) < j
    gapped_liq = kind in (_KIND_GAP, _KIND_COST, _KIND_OPEN)

    # held positions and units per Day (the liquidation Day shows the liquidated position)
    held_code = np.where(alive, h, 0)
    q = np.where(alive & (h != 0), row["u"] * E0 * M, 0.0)
    if j < T:
        if kind in (_KIND_GAP, _KIND_COST):
            held_code[j] = row["hp"][j]
            q[j] = q[j - 1]
        else:
            held_code[j] = h[j]
            q[j] = row["u"][j] * E0 * M[j]

    # fills (loop over fill Days only)
    fills: list[dict] = []
    trades: list[dict] = []
    day_comm = np.zeros(T)
    day_slip = np.zeros(T)
    shortfall = np.zeros(T)
    liquidation: Liquidation | None = None
    events = np.flatnonzero(row["opens"] | row["closes"])
    events = events[events <= j] if j < T else events
    open_trade: dict | None = None

    def add_fill(i: int, action: str, pos: int, units: float, eq_after: float) -> dict:
        buy = (pos > 0) == (action == "open")
        px = O[i] * (1.0 + s) if buy else O[i] * (1.0 - s)
        rec = {
            "fill_day_utc": idx[i], "decision_day_utc": idx[i - 1], "side": "buy" if buy else "sell",
            "action": action, "position": _POS_NAME[pos], "units": units, "ref_price": O[i],
            "fill_price": px, "ref_notional": units * O[i], "commission": c * units * px,
            "slippage": units * O[i] * s, "equity_after": max(eq_after, 0.0),
            "trade_id": len(trades) - (0 if action == "open" else 1), "rule_id": rule_id,
            "reason_event_id": reasons[i - 1],
        }
        fills.append(rec)
        day_comm[i] += rec["commission"]
        day_slip[i] += rec["slippage"]
        return rec

    for i in (int(x) for x in events):
        if row["closes"][i] and not (i == j and kind == _KIND_GAP):
            pos = int(row["hp"][i])
            eq_after = E0 * M[i - 1] * row["X"][i] if (i == j and kind == _KIND_COST) else E0 * M[i]
            rec = add_fill(i, "close", pos, abs(q[i - 1]), eq_after)
            if not (i == j and kind == _KIND_COST):
                open_trade.update(
                    exit_decision_day_utc=idx[i - 1], exit_day_utc=idx[i],
                    exit_reason_event_id=reasons[i - 1], exit_ref_price=O[i], exit_fill_price=rec["fill_price"],
                    exit_reason="signal",
                )
                open_trade["pnl"] = rec["equity_after"] - open_trade["entry_equity"]
                open_trade["_fills"].append(rec)
                open_trade = None
            else:
                open_trade["_fills"].append(rec)
                open_trade["_cost_fill"] = rec
        if row["opens"][i] and not (i == j and kind in (_KIND_GAP, _KIND_COST)):
            pos = int(h[i])
            e_pre = E0 * M[i]
            rec = add_fill(i, "open", pos, abs(q[i]), e_pre * row["base"][i])
            open_trade = {
                "trade_id": len(trades), "rule_id": rule_id, "position": _POS_NAME[pos],
                "entry_decision_day_utc": idx[i - 1], "entry_day_utc": idx[i],
                "entry_reason_event_id": reasons[i - 1], "entry_ref_price": O[i],
                "entry_fill_price": rec["fill_price"], "units": rec["units"],
                "entry_ref_notional": rec["ref_notional"], "entry_equity": e_pre,
                "exit_decision_day_utc": pd.NaT, "exit_day_utc": pd.NaT, "exit_reason_event_id": None,
                "exit_ref_price": np.nan, "exit_fill_price": np.nan, "exit_reason": "open_at_end",
                "pnl": np.nan, "_fills": [rec], "_start": i,
            }
            trades.append(open_trade)

    # liquidation record
    liq_price = np.where(alive & (h != 0), row["Pliq"], np.nan)
    if j < T:
        pos = int(held_code[j])
        if kind == _KIND_GAP:
            price, short = O[j], -(E0 * M[j - 1] * row["e_gap"][j])
        elif kind == _KIND_COST:
            price, short = O[j], -(E0 * M[j - 1] * row["X"][j])
        elif kind == _KIND_OPEN:
            price, short = O[j], -(E0 * M[j] * row["e_open"][j])
            liq_price[j] = row["Pliq"][j]
        else:
            price, short = row["Pliq"][j], 0.0
            liq_price[j] = row["Pliq"][j]
        short = max(short, 0.0)
        shortfall[j] = short
        tr = open_trade
        liquidation = Liquidation(
            day_utc=idx[j], price=float(price), position=_POS_NAME[pos], units=float(q[j]),
            equity_before=float(E[j - 1]), gapped=gapped_liq, shortfall=float(short),
            trade_id=int(tr["trade_id"]),
        )
        cost_fill = tr.pop("_cost_fill", None)
        tr.update(
            exit_day_utc=idx[j], exit_ref_price=float(price), exit_reason="liquidation",
            exit_fill_price=float(price) if cost_fill is None else cost_fill["fill_price"],
            exit_decision_day_utc=pd.NaT if cost_fill is None else idx[j - 1],
            exit_reason_event_id=None if cost_fill is None else reasons[j - 1],
            pnl=-tr["entry_equity"],
        )
        open_trade = None
    if open_trade is not None:
        open_trade["exit_ref_price"] = C[T - 1]
        open_trade["pnl"] = E[T - 1] - open_trade["entry_equity"]

    # ledger
    q_prev = np.concatenate(([0.0], q[:-1]))
    if j + 1 < T:
        q_prev[j + 1 :] = 0.0  # the account is dead after Day j
    gap_pnl = q_prev * (O - np.concatenate(([O[0]], C[:-1])))
    day_pnl = q * (C - O)
    fund = q * O * f if cfg.mode == "futures" else np.zeros(T)
    equity_open = np.where(alive, E0 * M * row["e_open"], 0.0)
    equity_open[0] = E0
    if j < T:
        if kind in (_KIND_GAP, _KIND_COST):
            day_pnl[j] = 0.0
            fund[j] = 0.0
        elif kind == _KIND_OPEN:
            day_pnl[j] = 0.0
        else:
            day_pnl[j] = q[j] * (row["Pliq"][j] - O[j])
            equity_open[j] = E0 * M[j] * row["e_open"][j]
    for tr in trades:
        end = T - 1 if tr["exit_reason"] == "open_at_end" else idx.get_loc(tr["exit_day_utc"])
        last = end if tr["exit_reason"] != "signal" else end - 1
        tr["funding"] = float(fund[tr["_start"] : last + 1].sum())
        tr["commission"] = float(sum(x["commission"] for x in tr["_fills"]))
        tr["slippage"] = float(sum(x["slippage"] for x in tr["_fills"]))
        del tr["_fills"], tr["_start"]

    held_str = pd.Series([_POS_NAME[int(x)] for x in held_code], index=idx.copy(), dtype=object, name="held")
    ledger = pd.DataFrame(
        {
            "held": held_str.to_numpy(), "units": q, "price_pnl": gap_pnl + day_pnl, "commission": day_comm,
            "slippage": day_slip, "funding": fund, "shortfall": shortfall, "equity_open": equity_open,
            "liq_price": liq_price, "equity": E.copy(),
        },
        index=idx.copy(),
    )
    ledger["held"] = ledger["held"].astype(object)
    return EngineResult(
        equity=pd.Series(E.copy(), index=idx.copy(), name="equity"),
        returns=pd.Series(k["returns"][0].copy(), index=idx[1:].copy(), name="returns"),
        held=held_str,
        ledger=ledger,
        fills=_frame(fills, _FILL_COLUMNS, idx.dtype),
        trades=_frame(trades, _TRADE_COLUMNS, idx.dtype),
        liquidation=liquidation,
        config=cfg,
    )
