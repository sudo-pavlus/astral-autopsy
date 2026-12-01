# Design Document: paper-engine

Entertainment and educational project. **Not financial advice.** Paper trading only: no exchange accounts, no API keys, no order endpoints. This module simulates a paper account on public historical candles and funding rates that other modules have already loaded.

## What makes this hard

The engine is short, but every number the project publishes passes through it, and the report runs it about 200 000 times. The parts that can go wrong:

1. **Off-by-one look-ahead.** The decision for Day `t` is taken at the Day-`t` close and fills at the Day-`t+1` open. A one-row shift in either direction (filling at the Day-`t` open, or marking the new position over Day `t`'s candle) leaks a full day of future returns. In a permutation test this bias would be the same for the real rule and the nulls only if the leak were symmetric, and it is not. Index alignment between the Positions frame, the OHLCV frame and the funding frame is the first thing to validate.
2. **Flip accounting.** LONG→SHORT at one open is two fills. The second fill must be sized on the equity after the first fill's costs, otherwise costs are under-charged and exposure is wrong.
3. **Fixed units versus rebalancing.** The two models give different equity paths, different liquidation days and different Sharpe ratios at `L > 1`. The brief's claim "constant leverage cannot change Sharpe" is only exact for daily rebalancing without costs or liquidation. The choice must be fixed before any result (requirements, "Resolved decisions" 3).
4. **Liquidation on the intraday extreme.** A 3x long can lose all its equity at the low and close higher. A close-only check misses it. The low, the high and the open each need a separate test, and a gap through the liquidation price at the open needs a shortfall so that equity never goes negative.
5. **Death must be absorbing.** After a liquidation, later decisions must not reopen a position, and the return series must not divide by zero.
6. **Funding day boundary.** The market spec assigns the 00:00 UTC funding event of Day D to Day D. The engine must charge it to the position held during Day D (after the D-open fill), not to the one that ended at that open, and must use the marked notional, not the entry notional.
7. **Floating-point drift and fast-path equality.** The report's permutation loop must use a fast path, and that path must give exactly the same returns as `run`. Two separate implementations would agree only approximately and could drift apart over time. One shared kernel avoids that, and a separate slow Reference loop in the tests checks it.
8. **Performance.** 1000 permutations × about 200 combinations × 1461 Days. A pandas row loop (about 1 ms per 100 rows) would take hours. A vectorised kernel over a `(n, T)` batch is needed, and it must avoid Python loops over Days.
9. **Numerical edge cases near zero equity.** Close to the liquidation price, the closed-form equity and the step-by-step equity can differ in sign by rounding. Every comparison that decides a liquidation must be made on one array, once, in the kernel.
10. **Spot must be structurally unable to short or lever.** This should follow from construction (SHORT mapped to FLAT first; leverage 1 enforced by the config), not from checks scattered through the code.

## What a simple solution would miss

A simple engine (`returns = position.shift(1) × close.pct_change() − cost × turnover`) would:

- mark the position from close to close, so a position filled at the Day-`t+1` open would earn the gap from the Day-`t` close to the Day-`t+1` open, which happens before the fill;
- charge costs on a fraction of equity rather than on the traded notional, and charge one fill for a flip;
- apply leverage as `L × return`, which is daily rebalancing in disguise, with no liquidation and an unbounded loss;
- let equity go negative after a large adverse move;
- ignore funding, or charge it on the entry notional on the wrong Day;
- give no trade list, so the séance and the trace panel would have nothing to explain.

So this is not simple. Each point above is a requirement with a test.

## Architecture

```
run(ohlcv, positions, funding, cfg)                     returns_fast(market, codes, cfg)
  _validate_ohlcv / _validate_funding (Req 3)              _check_codes (Req 10.3)
  _validate_positions (Req 3.4-3.8)                         |
  market = prepare_market(...)                              |
  codes  = _encode(positions)  (+ spot mapping)            |
          \                                                /
           ---------------> _kernel(market, codes2d, cfg) <---
                                  |  (all Days at once, numpy, no Day loop)
           <----------------------
  _ledger, _fills, _trades, _liquidation (pandas, loops over fills only)
  -> EngineResult                                         -> returns array
```

`_kernel` is the only place where equity is computed. `run` reshapes its single positions array to `(1, T)`, calls `_kernel`, and builds the frames from the kernel's arrays. `returns_fast` calls `_kernel` on `(1, T)` or `(n, T)` and returns only the returns, in chunks of at most 256 rows to bound memory. Rows are independent, so chunking does not change any bit.

## Public API

```python
POSITIONS = ("LONG", "FLAT", "SHORT")
POSITION_CODES = MappingProxyType({"LONG": 1, "FLAT": 0, "SHORT": -1})
MODES = ("spot", "futures")
LEVERAGES = (1, 2, 3)
DEFAULT_COMMISSION = 0.001
DEFAULT_SLIPPAGE = 0.0005
DEFAULT_INITIAL_EQUITY = 10_000.0

@dataclass(frozen=True, slots=True)
class EngineConfig:
    mode: str
    leverage: int = 1
    commission: float = DEFAULT_COMMISSION
    slippage: float = DEFAULT_SLIPPAGE
    initial_equity: float = DEFAULT_INITIAL_EQUITY
    # __post_init__ validates (Req 2); derived: kb, ks properties

@dataclass(frozen=True, slots=True)
class Liquidation:
    day_utc: pd.Timestamp
    price: float
    position: str           # "LONG" | "SHORT"
    units: float            # signed
    equity_before: float    # E_{j-1}, marked equity at the previous close
    gapped: bool
    shortfall: float        # >= 0; 0.0 unless gapped
    trade_id: int

@dataclass(frozen=True, slots=True)
class MarketArrays:
    index: pd.DatetimeIndex
    open: np.ndarray; high: np.ndarray; low: np.ndarray; close: np.ndarray
    funding: np.ndarray     # f_i, zeros in spot mode
    cum_of: np.ndarray      # G_i = cumsum(open * funding), with G_{-1} = 0 prepended (length T+1)
    mode: str               # the mode it was prepared for

@dataclass(frozen=True, slots=True)
class EngineResult:
    equity: pd.Series       # float64, T values, index ts_utc
    returns: pd.Series      # float64, T-1 values, index ts_utc[1:]
    held: pd.Series         # str, T values
    ledger: pd.DataFrame
    fills: pd.DataFrame
    trades: pd.DataFrame
    liquidation: Liquidation | None
    config: EngineConfig

def run(ohlcv, positions, funding, cfg) -> EngineResult: ...
def prepare_market(ohlcv, funding, cfg) -> MarketArrays: ...
def returns_fast(market, codes, cfg) -> np.ndarray: ...
```

The arrays in `MarketArrays` are made read-only (`flags.writeable = False`). `returns_fast` raises `ValueError` if `market.mode != cfg.mode`, so funding prepared for spot (zeros) can never be used in a futures run.

### Inputs

**Positions frame** (produced by `rules`, later by `machine`; the engine does not import them):

| name | kind | dtype | meaning |
|---|---|---|---|
| `ts_utc` | index | `datetime64[ns, UTC]` | decision Day `t`, equal to the OHLCV index |
| `position` | column | str | `LONG`, `FLAT`, `SHORT` for the Day-`t` close |
| `rule_id` | column | str | one value for the whole frame |
| `reason_event_id` | column | str or None | the `SkyEvent.event_id` that put the rule in this state |

**OHLCV frame:** the `market.load_ohlcv` schema; only `open`, `high`, `low`, `close` are read.

**Daily funding frame:** the `market.daily_funding` schema; only `funding_rate_sum` is read, reindexed to the OHLCV Days.

### Outputs

`ledger` (one row per Day, index `ts_utc`):

| column | meaning |
|---|---|
| `held` | Held position string |
| `units` | signed `q_i` (0 when FLAT or dead) |
| `price_pnl` | `q_{i−1}(O_i − C_{i−1}) + q_i(C_i − O_i)`; on a liquidation Day the second term uses the liquidation price |
| `commission`, `slippage` | sums over that Day's fills |
| `funding` | `F_i = q_i O_i f_i` (positive = paid) |
| `shortfall` | ≥ 0, non-zero only on a gapped liquidation Day |
| `equity_open` | open equity after fills and funding (0 on a gapped liquidation Day) |
| `liq_price` | `P_liq,i`, NaN when FLAT or dead |
| `equity` | `E_i` |

`fills` and `trades`: columns as in Requirement 9. Empty frames keep their columns and dtypes. `trades.pnl` for a closed trade is the equity right after its closing fill minus the equity right before its opening fill; for `open_at_end` it is marked at the last close.

Details pinned during implementation (no requirement fixed them):

- On the liquidation Day `j`, `held` and `ledger.units` show the liquidated position (the old one for checks (a) and (b), the one held during Day `j` for check (c) and intraday). `held` is FLAT from Day `j+1` on.
- `ledger.liq_price` on Day `j` is NaN for checks (a) and (b) (the liquidated position is not held during Day `j`), and `P_liq,j` for check (c) and intraday.
- A check-(b) closing fill is recorded with its full commission and slippage, and `equity_after = 0` (the negative remainder is the reported `shortfall`). Its trade has `exit_reason = liquidation`, `exit_fill_price` = that fill's price, and `exit_decision_day_utc` = the decision Day of that fill. For the other liquidation kinds the exit decision Day is NaT and the exit prices equal the liquidation price.
- An `open_at_end` trade has `exit_day_utc` NaT, `exit_fill_price` NaN and `exit_ref_price` = the last close (the mark).
- A trade's `funding` sums the Days it was held, including a liquidation Day of kind (c) or intraday.

## Accounting model

Notation as in the requirements glossary. `L` is the leverage, `kb = s + c(1+s)` and `ks = s + c(1−s)` the cost factors.

### Timeline of Day `i`

```
open of Day i
  1. gap mark of the old position:   E ← E_{i−1} + q_{i−1} (O_i − C_{i−1})
  2. liquidation check (a): E ≤ 0 and the old position closes now → liquidate at O_i
  3. closing fill (if h_i ≠ h_{i−1} and h_{i−1} ≠ 0): E ← E − |q_{i−1}| O_i k_close
  4. liquidation check (b): E ≤ 0 → liquidate at O_i (fill recorded)
  5. opening fill (if h_i ≠ h_{i−1} and h_i ≠ 0): N = L E / (1 + L k_open); q_i = h_i N / O_i; E ← E − N k_open
  6. funding (futures, h_i ≠ 0): E ← E − q_i O_i f_i                    → E_open,i
  7. liquidation check (c): E_open,i ≤ 0 → liquidate at O_i (gapped)
during Day i
  8. liquidation check (intraday): long Lo_i ≤ P_liq,i or short H_i ≥ P_liq,i → liquidate at P_liq,i, E_i = 0
close of Day i
  9. mark: E_i = E_open,i + q_i (C_i − O_i)
```

A continuing position (`h_i = h_{i−1} ≠ 0`) skips steps 2 to 5; its units stay `q_i = q_{i−1}`.

### Closed form within a segment

Because units are fixed while a position lasts, the equity of a segment that opens at the Day-`a` open with pre-fill equity `E_pre` is linear in the price. With `k = k_open`, `ρ = L / (1 + L k)`, `u = h ρ / O_a` (units per unit of `E_pre`), and the per-unit cumulative funding `S_i = Σ_{j=a..i} O_j f_j = G_i − G_{a−1}`:

```
E(P) on Day i  =  E_pre × [ 1/(1 + L k)  +  u × ((P − O_a) − S_i) ]          for a ≤ i < b
P_liq,i        =  O_a + S_i − h × O_a / L                                    (E(P_liq,i) = 0)
closing factor X_b = 1/(1 + L k) + u × ((O_b − O_a) − S_{b−1})  −  ρ k_close O_b / O_a
```

where `b` is the Day whose open closes the segment. Three consequences:

- **The liquidation price does not depend on costs or on `E_pre`.** Sizing on post-cost equity (Req 5.3) makes exposure exactly `L` times post-cost equity, so a long at `L` is wiped out by a fall of `1/L` from its entry open, plus cumulative funding. For a 1x short with no funding, `P_liq = 2 O_a`.
- **Spot cannot be liquidated.** With `L = 1`, `h = +1` and `f = 0`, `P_liq = O_a − O_a = 0` exactly, and every low is positive.
- **Equity is multiplicative across segments.** Every term is proportional to `E_pre`, so `E_i = E_0 × M_i × e_i`, where `M_i` is the product of the closing factors `X_b` of all segments closed at or before the Day-`i` open, and `e_i` is the bracket above at `P = C_i` (or 1 on a FLAT Day). This is what lets the kernel run without a Day loop.

### Leverage and Sharpe

The product steering says "constant leverage cannot change Sharpe". That is exactly true only for daily rebalancing to `L × equity` with no costs, no funding and no liquidation, where every daily return is `L` times the 1x return.

Under fixed units (our choice), the closed form gives, for a Day `i` strictly inside a segment that opened at Day `a`:

```
r_i = L h (C_i − C_{i−1} − O_i f_i)  /  ( O_a + L h ((C_{i−1} − O_a) − S_{i−1}) )
```

At `L = 1`, long, no funding, this is `C_i / C_{i−1} − 1`. In words: `L` times the price move, divided by an equity that has itself moved by `L` times the price change since entry. So:

- At the start of a segment, `r_i ≈ L × r_i(1x)`.
- As the price moves within a segment, the effective leverage drifts (up when losing, down when winning) and the ratio `r_i(L) / r_i(1x)` drifts with it.
- Entry and exit costs scale by `L` relative to equity, funding scales by `L`, and liquidation truncates the series.

Hence Sharpe at 2x or 3x is close to, but not equal to, Sharpe at 1x, and can differ a lot when a liquidation happens. **The verdict is computed at 1x only, so it does not depend on this.** The `report` and `seance` specs, and any site copy, must not say leverage "cannot change Sharpe"; they can say leverage changes risk and can trigger liquidation, and that the verdict uses 1x. For conviction sizing (later), the shuffled-strength null is run through the same engine, so any mechanical effect of leverage on Sharpe is present in the null too.

## Kernel algorithm

Inputs: `O, H, Lo, C` of shape `(T,)`; `Gm[a] = G_{a−1}` and `G` from `MarketArrays.cum_of`; codes `d` of shape `(n, T)` in `{−1, 0, 1}` after the Spot mapping; `L`, `kb`, `ks`, `E0`. All arrays `float64` except the integer codes and boolean masks. Index arrays `idx = arange(T)`.

```
1. h[:, 0] = 0;  h[:, 1:] = d[:, :-1]                         # held positions before death
   hp = h shifted right by one Day (hp[:, 0] = 0)               # previous held
2. opens  = (h != hp) & (h != 0)
   closes = (hp != 0) & (h != hp)
3. a  = maximum.accumulate(where(opens, idx, 0), axis=1)        # segment start Day (valid where h != 0)
   ap = a shifted right by one Day                              # start of the previous Day's segment
4. per Day, for the current segment (where h != 0):
     k   = where(h > 0, kb, ks);  base = 1 / (1 + L k);  rho = L × base;  Oa = O[a]
     u   = h × rho / Oa
     S   = G − Gm[a]
     Pliq    = Oa + S − h × Oa / L
     e_open  = u × (O − Pliq)          # = base + u × ((O − Oa) − S)
     e_close = u × (C − Pliq)          # = base + u × ((C − Oa) − S)
   (where h == 0: e_open = e_close = 1)
5. per Day, for the segment that closes at this open (where closes):
     X = e_gap − rho_prev × kc_prev × O / Oa_prev,   kc_prev = where(hp > 0, ks, kb)
     where e_gap = u_prev × (O − Pliq_prev), with u_prev, Pliq_prev, rho_prev, Oa_prev the
     previous Day's values (the previous Day's arrays shifted right by one column)
   (where not closes: X = 1)
6. M = cumprod(maximum(X, 0), axis=1)
7. liq flags:
     liq_close_gap  = closes & (e_gap_prev <= 0)                         # check (a)
     liq_close_cost = closes & ~liq_close_gap & (X <= 0)                # check (b)
     liq_open       = (h != 0) & (e_open <= 0)                          # check (c)
     liq_intra      = (h != 0) & ((h > 0) & (Lo <= Pliq) | (h < 0) & (H >= Pliq) | (e_close <= 0))
     any_liq = liq_close_gap | liq_close_cost | liq_open | liq_intra
     j = first True per row (T if none)                                  # argmax with a guard
8. E = E0 × M × e_close;  E[:, j:] = 0 per row                           # via a mask idx >= j
9. r = zeros(n, T−1); np.divide(E[:, 1:], E[:, :-1], out=r, where=E[:, :-1] > 0); r -= 1 where E[:, :-1] > 0
   → r = −1 on Day j (E_j = 0, E_{j−1} > 0) and 0.0 after it
```

Notes:

- **Factored form (changed during implementation).** Steps 4 and 5 first used `base + u × ((P − Oa) − S)`. The property test against the Reference loop found that this form cancels catastrophically when the price has fallen far below the entry open: a spot long held through a fall from 2 to 6e-8 gave `E = 1.4901161305e-08` against the true `1.4901161194e-08` (relative error 7e-9), because `base` and `u (P − Oa)` are both about 1 and nearly cancel. The algebraically equal `u × (P − Pliq)` has no such cancellation (for spot `Pliq = 0` exactly) and makes the liquidation sign test `e ≤ 0` agree exactly with `P ≤ Pliq` for a long. `Pliq` stays finite on FLAT Days inside the kernel (NaN only in the ledger), so no comparison with NaN happens.
- Steps 4 and 5 use fancy indexing `O[a]`, `Gm[a]` with `a` of shape `(n, T)`; no Python loop over Days.
- Values computed for Days after the first liquidation describe a hypothetical account and are discarded by step 8. They never feed a result, because death is absorbing and nothing before `j` depends on anything after it.
- `maximum(X, 0)` in step 6 keeps `M` from changing sign or overflowing on hypothetical post-death paths; it never changes a live value, because a live closing factor is positive.
- Spot equals futures 1x long with zero funding bit for bit: same codes, same `L`, `G = 0` in both.
- The check order inside one Day is (a), (b), (c), intraday. Only the first liquidation Day matters, and on that Day the kind is chosen by this order (for the record and the ledger).
- No transcendental function, no pairwise summation (`cumsum`, `cumprod` and `maximum.accumulate` are sequential along the axis), so a row of a batch is bit-identical to the same row alone. This is an assumption about numpy's accumulate loops and IEEE-754 elementwise arithmetic; Req 13.11 tests it.
- Step 9 uses `where=` so no division by zero happens and no warning is raised (Req 11.5).

`run` gets, for its single row, `h` after death masking, `q = u × E0 × M` (units, per Day), `E`, `e_open × E0 × M` (open equity), `Pliq`, the liquidation Day `j` and its kind, and builds the frames from those arrays. The fills list is built by looping over the Days in `nonzero(opens | closes)` (a few hundred at most), which is outside the kernel and allowed by Req 12.4.

### Ledger formulas (built in `run` from kernel arrays)

For each alive Day `i` (and Day `j` of the liquidation):

- `price_pnl_i = q_{i−1} (O_i − C_{i−1}) + q_i (C_i − O_i)`; on an intraday liquidation Day the second term is `q_j (P_liq,j − O_j)`; on a gapped liquidation Day it is 0.
- `commission_i`, `slippage_i`: from the fills of that Day (`c |q| fill_price` and `|q| O_i s`).
- `funding_i = q_i O_i f_i` (zero in spot, FLAT, or after death; recorded on a gapped liquidation Day of kind (c)).
- `shortfall_j = −(equity at the failing check)` for a gapped liquidation, else 0.

Money conservation (Req 13.1) checks `E_i − E_{i−1} = price_pnl − commission − slippage − funding + shortfall`. The ledger is computed from per-fill and per-Day quantities, not from differences of `E`, so this is a real cross-check of the closed form. On an intraday liquidation Day the identity holds up to rounding because `E_j` is set to 0 exactly.

## Reference loop (test-only specification)

`tests/engine_reference.py` holds a plain Python day loop that follows the "Timeline of Day i" literally, step by step, with explicit cash and units and no closed form:

```python
def reference_run(O, H, Lo, C, f, decisions, mode, L, c, s, E0):
    E, q, h_prev, dead = E0, 0.0, 0, False
    out = [E0]; fills = []; liq = None
    for i in range(1, T):
        h = 0 if dead else (max(decisions[i-1], 0) if mode == "spot" else decisions[i-1])
        if dead: out.append(0.0); continue
        E += q * (O[i] - C[i-1])                                   # 1 gap
        if h != h_prev and h_prev != 0:
            if E <= 0: liq = (i, O[i], "gap"); ...                 # 2
            px = O[i] * (1 - s) if q > 0 else O[i] * (1 + s)
            E -= abs(q) * O[i] * s + c * abs(q) * px; fills.append(...); q = 0.0   # 3
            if E <= 0: liq = (i, O[i], "cost"); ...                # 4
        if h != h_prev and h != 0:
            k = kb if h > 0 else ks
            N = L * E / (1 + L * k); q = h * N / O[i]; E -= N * k; fills.append(...)  # 5
        if mode == "futures" and q != 0: E -= q * O[i] * f[i]      # 6
        if q != 0 and E <= 0: liq = (i, O[i], "open"); ...         # 7
        if q != 0:
            p_liq = O[i] - E / q                                   # 8
            if (q > 0 and Lo[i] <= p_liq) or (q < 0 and H[i] >= p_liq): liq = (i, p_liq, "intra"); ...
        E += q * (C[i] - O[i]); out.append(E); h_prev = h         # 9
```

The engine must match it (Req 13.12): equity within `1e-9` relative, identical fill Days and sides, identical liquidation Day and gapped flag. "Relative" is measured against the running peak of the Reference loop's equity, because the loop accumulates P/L step by step and its absolute error scales with the largest equity reached, not with a current equity that may have shrunk by orders of magnitude. Hypothesis examples in which an open, high or low lies within `1e-9` relative of the Reference loop's liquidation price on any Day are discarded with `assume` (rare), as are examples in which the equity at any liquidation check is within `1e-9` of zero relative to the previous close's equity, except in the dedicated boundary tests, which use exact binary-representable prices. Rounding near the boundary therefore cannot flip one implementation and not the other.

## Worked examples

Defaults where not stated: `E0 = 10 000`, `c = 0.001`, `s = 0.0005`, so `kb = 0.0015005`, `ks = 0.0014995`. Rounded decimals are for readers; the tests compute each expression with `fractions.Fraction` (Req 14.2). Days are 2020-01-01 onward.

### (A) Spot LONG round trip with costs

| Day | O | H | Lo | C | decision |
|---|---|---|---|---|---|
| 0 | 100 | 101 | 99 | 100 | LONG |
| 1 | 100 | 112 | 99 | 110 | LONG |
| 2 | 110 | 121 | 109 | 120 | FLAT |
| 3 | 120 | 121 | 115 | 118 | FLAT |

Held: FLAT, LONG, LONG, FLAT. Mode `spot`.

- Day 1 open, buy: `N = 10 000 / (1 + kb) = 9 985.017481`, `q = N / 100 = 99.850174811`, fill price `100.05`, commission `0.001 × q × 100.05 = 9.990010`, slippage `q × 0.05 = 4.992509`. Equity after = `N` (cash 0).
- `E1 = q × 110 = 10 983.519229`; `E2 = q × 120 = 11 982.020977` (no gaps).
- Day 3 open, sell at `119.94`: commission `0.001 × q × 119.94 = 11.976030`, slippage `q × 0.06 = 5.991010`. `E3 = q × 120 × (1 − ks) = 11 964.053937`.
- Closed form: `E3 = E0 × 1.2 × (1 − ks) / (1 + kb)`.
- Returns: `r1 = 1.1 / (1 + kb) − 1 = 0.0983519229`, `r2 = 120/110 − 1 = 0.0909090909`, `r3 = −ks = −0.0014995`.
- Fills: 2. Trades: 1, `exit_reason = signal`, `pnl = 1 964.053937`, commission `21.966040`, slippage `10.983519`.

### (B) Futures 1x SHORT with funding (zero costs)

`c = s = 0`, mode `futures`, `L = 1`.

| Day | O | H | Lo | C | f | decision |
|---|---|---|---|---|---|---|
| 0 | 100 | 101 | 99 | 100 | 0.0001 | SHORT |
| 1 | 100 | 102 | 95 | 96 | 0.0003 | SHORT |
| 2 | 97 | 98 | 94 | 95 | −0.0002 | FLAT |
| 3 | 95 | 96 | 94 | 95 | 0.0005 | FLAT |

Held: FLAT, SHORT, SHORT, FLAT.

- Day 0: FLAT, no funding (`f0` unused). `E0 = 10 000`.
- Day 1 open: `N = 10 000`, `q = −100`. Funding `F1 = q × O1 × f1 = −100 × 100 × 0.0003 = −3` (received): `E_open1 = 10 003`. `P_liq,1 = 100 + 0.03 + 100 = 200.03` (= `O1 − E_open1 / q`); `H1 = 102`, no liquidation. `E1 = 10 003 + (−100)(96 − 100) = 10 403`.
- Day 2 open: gap `−100 × (97 − 96) = −100` → `10 303`. Funding `F2 = −100 × 97 × (−0.0002) = +1.94` (paid) → `E_open2 = 10 301.06`. `P_liq,2 = 200 + 0.03 − 0.0194 = 200.0106`. `E2 = 10 301.06 + (−100)(95 − 97) = 10 501.06`.
- Day 3 open: gap 0, close at 95, no costs, no funding (`f3` unused, FLAT). `E3 = 10 501.06`.
- Returns: `r1 = 0.0403`, `r2 = 98.06 / 10 403 = 0.0094261`, `r3 = 0`.
- Trade: price P/L `+500`, funding `−1.06` (net received), `pnl = 501.06`. This checks the sign (positive rate: short receives; negative rate: short pays), the entry-Day charge, the exit-Day non-charge and the marked notional (`97`, not `100`, on Day 2).

### (C) Futures 1x LONG → SHORT flip with costs, open at the end

Mode `futures`, `L = 1`, `f = 0` on all Days, default costs.

| Day | O | H | Lo | C | decision |
|---|---|---|---|---|---|
| 0 | 100 | 100 | 100 | 100 | LONG |
| 1 | 100 | 105 | 99 | 104 | SHORT |
| 2 | 104 | 106 | 100 | 102 | SHORT (ignored: last Day) |

Held: FLAT, LONG, SHORT.

- Day 1: as in (A), `q1 = 99.850174811`, `E1 = q1 × 104 = 10 384.418180`.
- Day 2 open, fill 1 (close long, sell at `103.948`): commission `10.379226`, slippage `5.192209`; equity `10 384.418180 × (1 − ks) = 10 368.846745`.
- Day 2 open, fill 2 (open short, sell at `103.948`): `N2 = 10 368.846745 / (1 + ks) = 10 353.321939`, `q2 = −N2 / 104 = −99.551172`; commission `10.348145`, slippage `5.176661`; equity after `= N2`.
- `E2 = N2 + q2 × (102 − 104) = 10 552.424284`.
- Closed form: `E2 = E0 × 1.04 × (1 − ks) × (1 + 2/104) / ((1 + kb)(1 + ks))`.
- Returns: `r1 = 0.0384418180`, `r2 = 0.0161787`.
- Fills: 3 (two on Day 2, close before open). Trades: 2; trade 0 LONG `exit_reason = signal`; trade 1 SHORT `exit_reason = open_at_end`, no exit fill, `exit_day_utc` NaT, `pnl = E2 − 10 368.846745 = 183.577539`.

### (D) Futures 3x LONG liquidated on an intraday low

Mode `futures`, `L = 3`, `f = 0`, default costs.

| Day | O | H | Lo | C | decision |
|---|---|---|---|---|---|
| 0 | 100 | 100 | 100 | 100 | LONG |
| 1 | 100 | 101 | 90 | 95 | LONG |
| 2 | 95 | 96 | **66** | 94 | FLAT |
| 3 | 94 | 95 | 93 | 95 | FLAT |

Held: FLAT, LONG, LONG, FLAT. (Correction, found by the Reference loop before the engine was written: an earlier version of this table had `LONG` as the Day-2 decision, which holds the long through Day 3 and contradicts the Day-3 sell of the surviving variant. The Day-2 decision is `FLAT`; no other number changes.)

- Day 1 open: `N = 3 × 10 000 / (1 + 3 kb) = 29 865.560181`, `q = 298.65560181`, equity after `= N/3 = 9 955.186727` (costs `44.813273`). `P_liq = 100 × (1 − 1/3) = 66.666667` on every Day of the segment (no funding). `Lo1 = 90`, no liquidation. `E1 = q × (95 − 200/3) = 8 461.908718`.
- Day 2: gap 0, `E_open2 = 8 461.908718`, `P_liq,2 = 95 − 8 461.908718 / q = 200/3`. `Lo2 = 66 ≤ 66.667`: liquidated at `200/3`, although `C2 = 94` would have left equity `8 163.25`. `E2 = 0`, `r2 = −1`.
- Day 3: dead. No fill despite the Day-2 FLAT decision; `E3 = 0`, `r3 = 0`.
- `r1 = −0.1538091`. Liquidation record: Day 2020-01-03, price `200/3`, `LONG`, units `298.65560181`, `equity_before = 8 461.908718`, `gapped = False`, `shortfall = 0`, trade 0. Trade `pnl = −10 000`.
- **Surviving variant** (`Lo2 = 67`): no liquidation; `E2 = q × (94 − 200/3) = 8 163.253116`; Day 3 sell at `93.953`: `E3 = E2 − q × 94 × ks = 8 121.156713`.

### (E) Futures 1x SHORT liquidated when the price doubles

Mode `futures`, `L = 1`, `f = 0`, `c = s = 0`. `P_liq = 2 × 100 = 200`.

| Day | O | H | Lo | C | decision |
|---|---|---|---|---|---|
| 0 | 100 | 100 | 100 | 100 | SHORT |
| 1 | 100 | 150 | 100 | 150 | SHORT |
| 2 | 150 | 205 | 150 | 180 | SHORT |
| 3 | 180 | 181 | 170 | 175 | FLAT |

- `q = −100`; `E1 = 10 000 − 100 × 50 = 5 000`. Day 2: `H2 = 205 ≥ 200` → liquidated at 200, `equity_before = 5 000`, `gapped = False`. `E2 = E3 = 0`, `r = [−0.5, −1, 0]`.
- **Gapped variant** (Day 2: `O = 210, H = 215, Lo = 205, C = 212`): gap `−100 × (210 − 150) = −6 000` → equity `−1 000` at the open → check (c) liquidates at `210`, `gapped = True`, `shortfall = 1 000`, `E2 = 0`.

## Validation details

- OHLCV index: `isinstance(idx, pd.DatetimeIndex)`, `idx.tz` is UTC, `(idx == idx.normalize()).all()`, `idx.is_unique`, and `np.diff(idx.asi8) == 86_400 × 10⁹` everywhere.
- Positions alignment: `positions.index.equals(ohlcv.index)`; on failure, report both lengths and the first position where they differ.
- Position strings: `positions["position"].isin(POSITIONS)`; `isin` is exact and case-sensitive. Encoding by `np.select`, then the Spot mapping `np.maximum(codes, 0)`.
- Funding: `funding["funding_rate_sum"].reindex(ohlcv.index)`; any NaN (missing Day) or non-finite value raises.
- Costs: `isinstance(x, (int, float)) and not isinstance(x, bool)`, `math.isfinite(x)`, `0 <= x < 0.05`.

## Testing strategy

All tests live in `tests/test_engine.py`; the Reference loop in `tests/engine_reference.py`; synthetic data builders in `tests/engine_synth.py`. No test reads a market file (Req 15.3).

- **Generators.** A Hypothesis strategy builds a price path as `C_i = C_{i−1} × m_i` with move factors `m_i` in `[0.5, 1.6]`, opens as `C_{i−1} × g_i` with gap factor `g_i` in `{1}` ∪ `[0.9, 1.1]`, and highs and lows outside `[min(O, C), max(O, C)]` by factors in `[1, 1.5]` and `[0.5, 1]`, so 3x positions are liquidated in a reasonable share of examples. Funding in `(−0.003, 0.003)` with some exact zeros. Decisions drawn from `{LONG, FLAT, SHORT}` with runs (segments of random length) so that segments, flips and long holds all appear. Config drawn over both modes, all leverages, costs in `[0, 0.01]`, `initial_equity` in `[1, 1e7]`.
- **Properties.** Each criterion of Requirement 13 is one `test_prop_*` function. Max 100 examples, `deadline=None`, `T <= 60`.
- **Hand examples.** `test_example_a_spot_long_round_trip`, `test_example_b_short_with_funding`, `test_example_c_flip`, `test_example_d_3x_intraday_liquidation`, `test_example_d_survives_at_67`, `test_example_e_short_price_doubles`, `test_example_e_gapped_short`. Each checks equity, returns, fills, trades and the liquidation record against `Fraction` expressions, and the same inputs against the Reference loop.
- **Validation.** One example test per bad input in Requirements 2 and 3.
- **Purity guards.** AST check of imports (only stdlib, `numpy`, `pandas`); no `open`, `datetime.now`, `time.time`, `random`, `numpy.random`, `os.environ`, `logging`, `print`; no `api_key`, `secret`, `binance`, `/order` in the source.
- **Performance.** `test_perf_single` (median of 50 `returns_fast` calls on 1461 Days < 1 ms), `test_perf_batch` (`(1000, 1461)` < 1.5 s), `test_perf_run` (< 50 ms), on synthetic data, after one warm-up call.

## Verification against reality

- Arithmetic: examples (A) to (E) are worked out by hand in this document and re-derived in the tests with exact `Fraction` arithmetic.
- Mechanics: a 1x short liquidated at a doubling (E) and a 3x long liquidated at a 33.3% fall from entry (D) match how a USDⓈ-M position with zero maintenance margin would behave. Real Binance liquidation happens earlier (maintenance margin, fees); this is documented as not modelled (Req 8.10).
- Funding sign: positive rate, long pays (example B) is the Binance convention as recorded by the market spec.

## Known limitations

- Funding attribution is shifted by one 8-hour event per trade (Req 7.4); the number of events charged is right.
- Funding uses the Day-open price for all of that Day's events, not the mark price at 08:00 and 16:00.
- Liquidation uses spot highs and lows and zero maintenance margin. It is later and milder than a real exchange liquidation.
- Effective leverage drifts above `L` on losing positions (fixed units). "Exposure never above `L`" holds at entry only.
- Bit-identity between batch rows and single rows relies on numpy's accumulate loops being sequential; this is tested, not proven.
- Conviction (variable leverage) is not supported yet.
