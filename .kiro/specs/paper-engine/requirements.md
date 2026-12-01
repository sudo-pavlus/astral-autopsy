# Requirements Document: paper-engine

## Introduction

Astral Autopsy is an entertainment and educational project. It is **not financial advice**. There is no scientific evidence that astrology predicts returns. The literature reports small, contested lunar-phase and Mercury-retrograde effects in equities, usually explained by investor beliefs and not by causation, and crypto evidence is weak. The project is **paper trading only**: no exchange accounts, no API keys, no order endpoints. Shorts, leverage and funding are simulated from public historical data.

The paper-engine feature is the backtester of the quant-finance stitch. It takes the daily candles from the `market` module, a daily target-position series produced by one rule (the future `rules` module, later the `machine`), and the daily funding frame from `market.daily_funding`, and simulates a paper account day by day. It answers one question: "If an account had held these positions, filled at the next day's open, with these costs, what would its equity have been each day?"

All of this runs offline in the Python lab. The `report` module calls the engine thousands of times (1000 Chance permutations for each of about 20 verdict combinations, and for about 180 act-5 menu combinations), so the engine has a fast path that returns only the daily return array. The browser never runs a backtest.

The feature provides:

- `run(ohlcv, positions, funding, cfg) -> EngineResult`: daily equity curve, daily returns, a daily ledger, fills, trades, and the liquidation record;
- `EngineConfig` with mode (`spot` or `futures`), leverage (1, 2, 3), commission, slippage and initial equity;
- `prepare_market(ohlcv, funding, cfg) -> MarketArrays` and `returns_fast(market, codes, cfg) -> numpy.ndarray`, a fast path for one positions array or a batch of them, giving exactly the same returns as `run`;
- the timing, fill-price, cost, sizing, funding, marking and liquidation rules, all pinned here before any backtest;
- input validation;
- a test budget that keeps the engine tests under 30 seconds.

This document is written before any backtest has been run. The choices below are justified by mechanics, not by results, and they are fixed now (see "Resolved decisions").

Out of scope:

- Loading data (the `market` spec) and the test-period Seal. The engine reads no files; it simulates whatever frames it is given.
- Turning sky events into positions (the `rules` spec) and Machine predictions (the `machine` spec).
- Sharpe ratio, Chance nulls, p-values and verdicts (the `report` spec).
- Conviction sizing (leverage that changes with signal strength from day to day). See "Open questions".
- Maintenance margin, liquidation fees, insurance funds, partial fills, order books, intraday bars, mark-price or index-price klines.
- Any claim that a position series is profitable or that sky events move prices.

## Glossary

- **engine module**: The `astral_autopsy.engine` module (`src/astral_autopsy/engine.py`).
- **Day**: A UTC calendar day `[D 00:00, D+1 00:00)`, identified by its start. Day `i` is the `i`-th row of the OHLCV frame, `i = 0 .. T-1`.
- **OHLCV frame**: The frame returned by `market.load_ohlcv`: a `DatetimeIndex` named `ts_utc` (`datetime64[ns, UTC]`) of consecutive Day starts, with at least the `float64` columns `open`, `high`, `low`, `close`. Written `O_i`, `H_i`, `Lo_i`, `C_i` for Day `i`.
- **Daily funding frame**: The frame returned by `market.daily_funding`: Day index `ts_utc`, column `funding_rate_sum` (`f_i` for Day `i`). A positive value means longs pay and shorts receive.
- **Positions frame**: The engine's input from a rule: one row per Day, indexed exactly like the OHLCV frame, with the columns `position` (`LONG`, `FLAT` or `SHORT`), `rule_id` (str) and `reason_event_id` (str or None). Row `t` is the **decision** for Day `t`, taken at the Day-`t` close (00:00 UTC of Day `t+1`).
- **Position code**: The integer form of a position: `LONG = +1`, `FLAT = 0`, `SHORT = -1`.
- **Decision** `d_t`: The position code of row `t` of the Positions frame, after the Spot mapping.
- **Spot mapping**: In `spot` mode, `SHORT` is replaced by `FLAT` before anything else happens.
- **Held position** `h_i`: The position held during Day `i`, from the Day-`i` open to the Day-`i+1` open. `h_0 = FLAT` and `h_i = d_{i-1}` for `i >= 1`, until a Liquidation.
- **Fill**: One execution of units at a Day open. A fill is a **buy** or a **sell**, and **opens** or **closes** a position.
- **Reference price**: The unslipped Day open `O_i`, used for marking, sizing and slippage measurement.
- **Fill price**: `O_i × (1 + s)` for a buy, `O_i × (1 − s)` for a sell.
- **Slippage rate** `s`: `cfg.slippage`, default `0.0005` (5 bps).
- **Commission rate** `c`: `cfg.commission`, default `0.001` (0.1%).
- **Buy cost factor** `kb = s + c(1 + s)`; **Sell cost factor** `ks = s + c(1 − s)`. The total cost of a fill of `q` units, as a fraction of its reference notional `q × O_i`. Opening a long and closing a short are buys; opening a short and closing a long are sells.
- **Leverage** `L`: `cfg.leverage`, in `{1, 2, 3}`. Always 1 in `spot` mode.
- **Units** `q`: Signed quantity of the asset held. Positive for long, negative for short, zero when flat.
- **Reference notional**: `|q| × O_i` at a fill, or `|q| × O_i` on a Day for funding.
- **Equity** `E`: The account value at a reference price `P` while holding `q` units: `E(P) = E_anchor + q × (P − P_anchor)`. In `spot` mode this equals cash plus `q × P` with cash 0 while long. In `futures` mode it is margin balance plus unrealised P/L.
- **Marked equity** `E_i`: Equity at the Day-`i` close, `C_i`. `E_0 = cfg.initial_equity`.
- **Open equity**: Equity at the Day-`i` open after the gap mark, fills and funding of Day `i`.
- **Gap**: The move from `C_{i-1}` to `O_i`. Binance daily candles usually have `O_i = C_{i-1}`, but not always.
- **Daily return** `r_i`: `E_i / E_{i-1} − 1` for `i = 1 .. T-1` (Requirement 6).
- **Adverse extreme**: `Lo_i` for a long, `H_i` for a short.
- **Liquidation price** `P_liq,i`: The reference price at which the open equity of Day `i` would be exactly 0: `P_liq,i = O_i − E_open,i / q_i`.
- **Liquidation**: The event that ends the account when equity reaches 0 (Requirement 8). The account is then **dead**.
- **Shortfall**: The amount by which the computed equity would have been below 0 at a Liquidation, absorbed so that the balance is exactly 0.
- **Segment** (trade): A maximal run of Days with the same non-FLAT held position, from its opening fill to its closing fill, its Liquidation, or the end of the data.
- **Fast path**: `prepare_market` plus `returns_fast` (Requirement 10).
- **Reference loop**: The plain day-by-day algorithm in design.md, implemented in the tests as the executable specification.

## Requirements

### Requirement 1: Public API and result types

**User Story:** As the report author, I want one function with typed inputs and a typed result, so that I can backtest any rule without knowing the accounting.

#### Acceptance Criteria

1. THE engine module SHALL expose `run(ohlcv: pd.DataFrame, positions: pd.DataFrame, funding: pd.DataFrame | None, cfg: EngineConfig) -> EngineResult`, type-hinted.
2. THE engine module SHALL define `EngineConfig` as a frozen dataclass with the fields `mode: str`, `leverage: int = 1`, `commission: float = 0.001`, `slippage: float = 0.0005`, `initial_equity: float = 10_000.0`, validated on construction (Requirement 2).
3. THE engine module SHALL define `EngineResult` as a frozen dataclass with the fields `equity` (Series), `returns` (Series), `held` (Series), `ledger` (DataFrame), `fills` (DataFrame), `trades` (DataFrame), `liquidation` (`Liquidation | None`) and `config` (`EngineConfig`), with the schemas in design.md.
4. THE engine module SHALL define `Liquidation` as a frozen dataclass with the fields `day_utc`, `price`, `position`, `units`, `equity_before`, `gapped`, `shortfall`, `trade_id`.
5. THE engine module SHALL expose the constants `POSITIONS = ("LONG", "FLAT", "SHORT")`, `POSITION_CODES = {"LONG": 1, "FLAT": 0, "SHORT": -1}`, `MODES = ("spot", "futures")`, `LEVERAGES = (1, 2, 3)`, `DEFAULT_COMMISSION = 0.001`, `DEFAULT_SLIPPAGE = 0.0005`, `DEFAULT_INITIAL_EQUITY = 10_000.0`.
6. THE engine module SHALL expose `prepare_market(ohlcv, funding, cfg) -> MarketArrays` and `returns_fast(market: MarketArrays, codes: np.ndarray, cfg: EngineConfig) -> np.ndarray` (Requirement 10).
7. THE engine module SHALL NOT mutate any of its input frames, arrays or the config.

### Requirement 2: Config validation

**User Story:** As a user picking options in act 5, I want impossible configurations rejected, so that a spot account can never be leveraged and a cost can never be negative.

#### Acceptance Criteria

1. IF `mode` is not exactly `"spot"` or `"futures"`, THEN `EngineConfig` SHALL raise `ValueError` naming the value and the allowed modes.
2. IF `leverage` is not an `int` in `{1, 2, 3}` (a `bool` or a `float` such as `2.0` is rejected), THEN `EngineConfig` SHALL raise `ValueError` naming the value.
3. IF `mode` is `"spot"` and `leverage` is not 1, THEN `EngineConfig` SHALL raise `ValueError` stating that spot mode is 1x only.
4. IF `commission` or `slippage` is not a finite real number in `[0, 0.05)`, THEN `EngineConfig` SHALL raise `ValueError` naming the field and the value. Negative costs are rejected; the upper bound catches a percent-versus-fraction error (0.1 instead of 0.001).
5. IF `initial_equity` is not a finite real number greater than 0, THEN `EngineConfig` SHALL raise `ValueError`.
6. THE engine module SHALL read no config value from the environment, a file or the clock.

### Requirement 3: Input validation

**User Story:** As a maintainer, I want misaligned or incomplete inputs rejected before any simulation, so that a one-day shift can never become a silent look-ahead.

#### Acceptance Criteria

1. IF the OHLCV frame does not have a `DatetimeIndex` with UTC timezone whose values are consecutive Day starts with no duplicates, THEN `run` and `prepare_market` SHALL raise `ValueError` naming the first offending Day.
2. IF the OHLCV frame has fewer than 2 rows, THEN `run` and `prepare_market` SHALL raise `ValueError` (no fill is possible with one Day).
3. IF any of `open`, `high`, `low`, `close` is missing, not finite, not greater than 0, or violates `Lo_i <= min(O_i, C_i)` and `H_i >= max(O_i, C_i)`, THEN `run` and `prepare_market` SHALL raise `ValueError` naming the column or the Day. Other OHLCV columns SHALL be ignored.
4. IF the Positions frame index is not equal to the OHLCV index (same length, same values, same order), THEN `run` SHALL raise `ValueError` that names both lengths and the first Day where they differ.
5. IF the Positions frame lacks any of the columns `position`, `rule_id`, `reason_event_id`, THEN `run` SHALL raise `ValueError` naming the missing columns.
6. IF any `position` value is not exactly one of the strings `LONG`, `FLAT`, `SHORT` (including NaN, None, and lowercase `long`), THEN `run` SHALL raise `ValueError` listing the distinct bad values (at most 5) and the first Day with one.
7. IF the `rule_id` column does not hold exactly one distinct non-empty string, THEN `run` SHALL raise `ValueError`. One rule per test: the engine never runs a mixture of rules.
8. IF `reason_event_id` holds a value that is neither a `str` nor None/NaN, THEN `run` SHALL raise `ValueError`.
9. WHILE `mode` is `"futures"`, IF `funding` is None, lacks the column `funding_rate_sum`, does not have a UTC `DatetimeIndex`, lacks any OHLCV Day, or has a non-finite `funding_rate_sum` on an OHLCV Day, THEN `run` and `prepare_market` SHALL raise `ValueError` naming the first missing or bad Day. Rows of `funding` outside the OHLCV Days SHALL be ignored.
10. WHILE `mode` is `"spot"`, THE engine module SHALL accept `funding=None` and SHALL ignore any funding frame it is given, without validating it.
11. WHEN validation fails, THE engine module SHALL raise before simulating and SHALL return no partial result.
12. THE engine module SHALL validate in this order: config (on construction), OHLCV, funding, Positions frame.

### Requirement 4: Timing and fills

**User Story:** As a skeptic, I want every trade to fill strictly after its decision, at a stated price, so that no backtest can use information it would not have had.

#### Acceptance Criteria

1. THE engine module SHALL treat row `t` of the Positions frame as decided at the Day-`t` close, and SHALL execute the resulting fills, if any, at the Day-`t+1` open.
2. THE engine module SHALL set the Held position `h_0 = FLAT` and `h_i = d_{i-1}` for `1 <= i <= T-1`, until a Liquidation.
3. THE engine module SHALL ignore the decision of the last Day, `d_{T-1}`: it has no next open in the frame, so it produces no fill.
4. WHEN `h_i` differs from `h_{i-1}`, THE engine module SHALL fill at the Day-`i` open; WHEN they are equal, it SHALL NOT fill. There is no rebalancing fill.
5. THE engine module SHALL fill a buy at `O_i × (1 + s)` and a sell at `O_i × (1 − s)`, so that slippage always works against the trader.
6. THE engine module SHALL charge commission on each fill as `c × |q| × fill price`, deducted from equity at the fill.
7. THE engine module SHALL record the slippage cost of each fill as `|q| × |fill price − O_i| = |q| × O_i × s`.
8. WHEN the Held position changes between `LONG` and `SHORT`, THE engine module SHALL execute two fills at the same open, in this order: close the old position (all its units), then open the new one sized on the equity after the first fill. Each fill pays its own commission and slippage.
9. WHEN the Held position changes between FLAT and non-FLAT, THE engine module SHALL execute exactly one fill.
10. THE engine module SHALL size and price every fill at the Day-`i` open using only `O_i`, the equity marked at `C_{i-1}`, and the decisions up to Day `i-1`. No fill SHALL depend on `H_i`, `Lo_i`, `C_i`, `f_i`, any later price, or any later decision.
11. WHEN the data ends while a position is open, THE engine module SHALL NOT add a closing fill. The trade is reported as `open_at_end`, marked at the last close.

### Requirement 5: Sizing and modes

**User Story:** As a viewer choosing spot or futures and a leverage, I want the position size defined exactly, so that spot is never short or leveraged and futures exposure at entry equals the chosen leverage.

#### Acceptance Criteria

1. WHILE `mode` is `"spot"`, THE engine module SHALL apply the Spot mapping, hold only LONG or FLAT, never hold negative units, never apply leverage, and never charge funding.
2. WHILE `mode` is `"futures"`, THE engine module SHALL hold LONG, FLAT or SHORT at the configured Leverage `L`.
3. WHEN a position with direction `h` (`+1` long, `−1` short) opens at the Day-`i` open with equity `E_pre` just before the opening fill, THE engine module SHALL set the reference notional to `N = L × E_pre / (1 + L × k)` and the units to `q = h × N / O_i`, where `k = kb` for a long and `k = ks` for a short.
4. THE sizing of 5.3 SHALL make the reference notional at entry equal to exactly `L` times the equity right after the opening fill (marked at `O_i`): `N = L × (E_pre − N × k)`. In `spot` mode (`L = 1`, long) this leaves cash exactly 0.
5. WHILE a position is open, THE engine module SHALL hold its units constant (fixed units, no daily rebalancing). Effective leverage `|q| × P / E(P)` drifts with the price between entry and exit.
6. THE engine module SHALL use the same sizing and equity formula in both modes, so that for any long/flat Positions frame and zero funding, `spot` and `futures` at 1x give the same equity to within `1e-12` relative.

### Requirement 6: Equity marking and the daily return series

**User Story:** As the report author, I want one daily return series with a stated formula and stated first and last days, so that the Sharpe ratio is computed on the same thing for every oracle and every permutation.

#### Acceptance Criteria

1. THE engine module SHALL mark equity once per Day, at the Day close: `E_i = E_open,i + q_i × (C_i − O_i)`, where `E_open,i` is the open equity of Day `i` after the gap mark, the fills and the funding of Day `i`.
2. THE engine module SHALL set `E_0 = cfg.initial_equity` (Day 0 is always FLAT and has no fill).
3. THE engine module SHALL mark the Gap as P/L of the position held before the open: `E + q_{i-1} × (O_i − C_{i-1})`, before any fill of Day `i`.
4. THE `equity` Series SHALL have one value per OHLCV Day (`T` values), indexed like the OHLCV frame.
5. THE `returns` Series SHALL hold `r_i = E_i / E_{i-1} − 1` for `i = 1 .. T-1` (`T − 1` values), indexed by Days 1 to `T-1`. Day 0 has no return, because no decision can be acted on during it.
6. THE engine module SHALL include the costs of a fill in the return of the Day on which the fill happens, and the Gap in the return of the Day whose open ends it.
7. WHEN a Liquidation happens on Day `j`, THE engine module SHALL set `E_j = 0` and `r_j = −1`, and SHALL set `E_i = 0` and `r_i = 0.0` for every `i > j`.
8. WHEN the Positions frame is FLAT on every Day, THE engine module SHALL return `E_i = cfg.initial_equity` for every Day and `r_i = 0.0` exactly for every return.
9. THE daily returns SHALL be simple returns, not log returns. The annualisation factor and the zero-variance case are defined in the `report` spec.

### Requirement 7: Funding

**User Story:** As a user testing a futures short, I want historical funding paid and received on the right days with the recorded sign, so that holding a short is not free.

#### Acceptance Criteria

1. WHILE `mode` is `"futures"` and the Held position on Day `i` is not FLAT, THE engine module SHALL deduct the funding payment `F_i = q_i × O_i × f_i` from equity on Day `i`. With `f_i > 0`, a long pays (`F_i > 0`) and a short receives (`F_i < 0`); with `f_i < 0`, the reverse.
2. THE engine module SHALL use the reference notional at the Day-`i` open, `|q_i| × O_i` (the price at the 00:00 UTC funding instant of Day `i`), not the entry notional.
3. THE engine module SHALL charge Day `i`'s funding to the position held during Day `i`, after that Day's fills: a position opened at the Day-`i` open pays or receives all of Day `i`'s funding, and a position closed at the Day-`i` open pays none of it.
4. THE engine module SHALL use the market spec's Day assignment unchanged (the 00:00, 08:00 and 16:00 UTC events of Day D belong to Day D). With 8-hour funding, a trade held for `n` Days is charged `3n` funding events, as on Binance; the attribution is shifted by one 8-hour period, because the 00:00 event of the entry Day is charged instead of the 00:00 event of the exit Day. This approximation is accepted as documented.
5. THE engine module SHALL charge the whole Day's funding at the open, before the Liquidation check of that Day.
6. THE engine module SHALL charge no funding on FLAT Days, in `spot` mode, or after a Liquidation.

### Requirement 8: Liquidation

**User Story:** As a viewer choosing 3x, I want the account wiped out when equity reaches zero, checked against the day's worst price, so that leverage shows its real danger and the balance is never negative.

#### Acceptance Criteria

1. WHEN a position is open on Day `i` and the account is not already liquidated, THE engine module SHALL compute `P_liq,i = O_i − E_open,i / q_i`.
2. WHEN a long position's `Lo_i <= P_liq,i`, or a short position's `H_i >= P_liq,i`, THE engine module SHALL liquidate it on Day `i` at price `P_liq,i`, with no commission and no slippage, and set equity to exactly 0.
3. IF at the Day-`i` open the equity is at or below 0 at any of these points, THEN THE engine module SHALL liquidate on Day `i` at the open, with price `O_i`, `gapped = True`, and `shortfall` equal to the negative of that equity:
   - (a) a position that closes at the Day-`i` open, after its Gap mark and before its closing fill. The closing fill is then not executed.
   - (b) the same position after its closing fill, when the fill's costs exceed the remaining equity. The fill is recorded.
   - (c) a position held during Day `i` (including one opened at that open), after Day `i`'s funding. This is the same as the open price `O_i` lying at or beyond `P_liq,i`.
4. THE engine module SHALL check the adverse extreme, not only the close: a long whose `Lo_i` reaches `P_liq,i` is liquidated even if `C_i` recovers.
5. WHEN a Liquidation happens, THE engine module SHALL make the account dead: equity 0 on that Day and every later Day, Held position FLAT, no further fills, trades or funding, whatever the later decisions are.
6. THE engine module SHALL report the Liquidation in `EngineResult.liquidation` with the Day, price, position, units, `equity_before` (the marked equity `E_{j−1}` of the previous close, always > 0), `gapped`, `shortfall` (0.0 when not gapped) and the trade id, and SHALL mark that trade's exit reason as `liquidation`.
7. THE marked equity, the open equity after every step, and every value of `equity` SHALL be greater than or equal to 0. IF a computed marked equity is at or below 0 for any reason, THEN THE engine module SHALL treat it as a Liquidation on that Day.
8. WHEN a 1x futures short is opened at `O_a` and the price later rises, THE engine module SHALL liquidate it on the first Day whose high reaches `P_liq,i`. By the sizing of Requirement 5.3, `P_liq,i = O_a × (1 + 1/L) + Σ_{j=a..i} O_j f_j` for a short (and `O_a × (1 − 1/L) + Σ O_j f_j` for a long), independent of the costs. For a 1x short with zero funding, `P_liq = 2 × O_a` exactly: the short is wiped out when the price doubles. Funding received raises that level and funding paid lowers it. The balance never ends negative.
9. WHILE `mode` is `"spot"`, THE engine module SHALL never liquidate: with cash 0 and positive prices, equity is `q × P > 0`.
10. THE engine module SHALL liquidate at equity 0 and SHALL NOT model maintenance margin, liquidation fees or an insurance fund.

### Requirement 9: Fills, trades and the ledger

**User Story:** As the author of the "Why did the bot trade?" panel and the séance narration, I want every fill and trade traced to its decision Day, rule and sky event, so that each trade can be explained.

#### Acceptance Criteria

1. THE `fills` DataFrame SHALL hold one row per fill, in execution order, with `fill_day_utc`, `decision_day_utc`, `side` (`buy` or `sell`), `action` (`open` or `close`), `position` (`LONG` or `SHORT`), `units` (positive), `ref_price`, `fill_price`, `ref_notional`, `commission`, `slippage`, `equity_after`, `trade_id`, `rule_id`, `reason_event_id`.
2. THE engine module SHALL set `decision_day_utc` to the Day before `fill_day_utc`, and `rule_id` and `reason_event_id` to the values of the Positions frame row of `decision_day_utc`.
3. THE `trades` DataFrame SHALL hold one row per Segment, with `trade_id` (0, 1, 2, … in entry order), `rule_id`, `position`, `entry_decision_day_utc`, `entry_day_utc`, `entry_reason_event_id`, `entry_ref_price`, `entry_fill_price`, `units`, `entry_ref_notional`, `entry_equity`, `exit_decision_day_utc`, `exit_day_utc`, `exit_reason_event_id`, `exit_ref_price`, `exit_fill_price`, `exit_reason` (`signal`, `liquidation` or `open_at_end`), `commission`, `slippage`, `funding`, `pnl`.
4. THE `ledger` DataFrame SHALL hold one row per OHLCV Day with `held`, `units`, `price_pnl`, `commission`, `slippage`, `funding`, `shortfall`, `equity_open`, `liq_price` (NaN when FLAT or dead) and `equity`.
5. THE `held` Series SHALL hold the Held position string of each Day, `FLAT` on Day 0 and after a Liquidation.
6. IN spot mode, a decision of `SHORT` SHALL appear in `held`, `fills` and `trades` only as FLAT.

### Requirement 10: Fast path for permutation tests

**User Story:** As the report author running 1000 permutations per rule, I want to pass a positions array (or a batch) and get the daily returns back quickly, with no risk that the fast numbers differ from the full run.

#### Acceptance Criteria

1. `prepare_market(ohlcv, funding, cfg)` SHALL validate the OHLCV and funding inputs once (Requirement 3.1–3.3, 3.9, 3.10) and return a frozen `MarketArrays` holding contiguous `float64` arrays `open`, `high`, `low`, `close`, `funding` (zeros in `spot` mode) and the Day index.
2. `returns_fast(market, codes, cfg)` SHALL accept `codes` as an integer array of Position codes with shape `(T,)` or `(n, T)`, apply the Spot mapping, and return a `float64` array of shape `(T−1,)` or `(n, T−1)` with the Daily returns of Requirement 6.
3. IF `codes` has the wrong length, the wrong number of dimensions, a non-integer dtype, or any value outside `{−1, 0, 1}`, THEN `returns_fast` SHALL raise `ValueError`.
4. FOR ANY valid inputs, `returns_fast(prepare_market(ohlcv, funding, cfg), codes, cfg)` SHALL equal `run(ohlcv, positions, funding, cfg).returns.to_numpy()` exactly (`numpy.array_equal`), where `codes` are the Position codes of `positions`.
5. FOR ANY batch `codes` of shape `(n, T)`, row `j` of `returns_fast(market, codes, cfg)` SHALL equal `returns_fast(market, codes[j], cfg)` exactly.
6. `run` and `returns_fast` SHALL share one simulation kernel, so that Requirement 10.4 holds by construction and not by two implementations agreeing.
7. THE kernel SHALL use only `+`, `−`, `×`, `÷`, comparisons, `cumsum`, `cumprod` and indexing on `float64`, and no transcendental functions, so that batch and single-row results are bit-identical.

### Requirement 11: Determinism, purity and boundaries

**User Story:** As a maintainer, I want the engine to be a pure function, so that the exported JSON is reproducible and the engine cannot trade or call out.

#### Acceptance Criteria

1. FOR ANY valid inputs, two calls of `run` (or `returns_fast`) with equal arguments SHALL return equal results, compared exactly.
2. THE engine module SHALL NOT perform file or network I/O, read the clock or the environment, log, print, or use any random state.
3. THE engine module SHALL import only the standard library, `numpy` and `pandas`, and SHALL NOT import any other project module (`sky`, `sky_ephemeris`, `market`, `rules`, `machine`, `report`, `seance`, `export`, `cli`). It consumes the market and rules outputs by schema only.
4. THE engine module SHALL contain no API keys, secrets, exchange clients, or exchange order, trade or account endpoints.
5. THE engine module SHALL emit no numpy floating-point warnings for valid inputs, including runs with a Liquidation (division by a zero equity after death is avoided, not suppressed after the fact).

### Requirement 12: Performance

**User Story:** As the report author, I want permutation backtests to be cheap, so that 1000 permutations for each of about 200 combinations finish in minutes.

#### Acceptance Criteria

1. WHEN `returns_fast` is called with a 1D `codes` array of 1461 Days (the Development period) on a typical developer laptop, THE median time over 50 calls SHALL be under 1 ms.
2. WHEN `returns_fast` is called with a batch of shape `(1000, 1461)`, THE call SHALL finish in under 1.5 s.
3. WHEN `run` is called on 1461 Days, THE call SHALL finish in under 50 ms. `run` is not meant for permutation loops.
4. THE engine module SHALL NOT loop in Python over Days inside the kernel.

### Requirement 13: Correctness properties

**User Story:** As a maintainer, I want the accounting invariants stated as "for any input" rules, so that they become Hypothesis property tests on synthetic candles with no market files.

Every criterion below quantifies over all valid synthetic inputs: any `T` in `[2, 60]`, any OHLC path satisfying Requirement 3.3 (including large moves that liquidate at 3x), any Positions frame, any funding values with `|f_i| < 0.003`, any valid config.

#### Acceptance Criteria

1. **Money conservation.** FOR ANY inputs and EVERY Day `i >= 1`, `E_i − E_{i−1}` SHALL equal `price_pnl_i − commission_i − slippage_i − funding_i + shortfall_i` from the ledger, to within `1e-9 × max(E_{i−1}, E_i, 1)`; and `E_{T−1} − E_0` SHALL equal the sum of those components over all Days to within `1e-9 × max(E_0, max E)`.
2. **Never negative.** FOR ANY inputs, every value of `equity` and `ledger.equity_open` SHALL be `>= 0`.
3. **Spot is long/flat at 1x.** FOR ANY inputs in `spot` mode, `held` SHALL never be `SHORT`, `units` SHALL be `>= 0`, `|units| × C_i <= E_i × (1 + 1e-12)` on every Day, funding SHALL be 0 on every Day, and `liquidation` SHALL be None.
4. **Exposure at entry.** FOR ANY inputs in `futures` mode, every opening fill SHALL satisfy `ref_notional <= L × equity_after × (1 + 1e-12)`, and SHALL equal `L × equity_after` to within `1e-12` relative.
5. **Liquidation exactly at the price.** FOR ANY inputs, a Liquidation SHALL happen on Day `j` if and only if `j` is the first Day with a position whose open-equity condition (Requirement 8.3) holds or whose adverse extreme reaches `ledger.liq_price` (Requirement 8.2), and the reported price SHALL equal that Day's `liq_price` (or `O_j` when gapped).
6. **Dead stays dead.** FOR ANY inputs with a Liquidation on Day `j`, there SHALL be no fill after Day `j`, `equity` SHALL be 0 from Day `j` on, and `returns` SHALL be `−1` on Day `j` and `0.0` after.
7. **Fills only at next-day opens.** FOR ANY inputs, every fill SHALL have `fill_day_utc = decision_day_utc + 1 Day`, `ref_price = O` of the fill Day, and `fill_price = O × (1 + s)` for a buy or `O × (1 − s)` for a sell; and the number of fills SHALL equal the number of changes of `held` up to the Liquidation, counting a LONG↔SHORT change as two.
8. **No look-ahead.** FOR ANY inputs and ANY cut Day `k >= 1`, replacing `H`, `Lo`, `C`, `f` of Day `k`, all data of later Days, and the decisions of Days `>= k` SHALL leave `E_0 .. E_{k−1}` and every fill on Days `<= k` unchanged (exactly).
9. **All FLAT.** FOR ANY OHLCV, funding and config, an all-FLAT Positions frame SHALL give constant equity equal to `initial_equity`, all returns exactly `0.0`, and no fills.
10. **Determinism.** FOR ANY inputs, two `run` calls SHALL give results equal under `pandas.testing.assert_frame_equal` / `assert_series_equal` with exact checks.
11. **Fast path equals run.** FOR ANY inputs, Requirement 10.4 SHALL hold, and Requirement 10.5 SHALL hold for any batch of up to 8 rows.
12. **Matches the Reference loop.** FOR ANY inputs, `run` SHALL match the Reference loop: equity to within `1e-9` relative, and identical fill Days, sides, Liquidation Day and `gapped` flag.
13. **Scale invariance.** FOR ANY inputs and ANY factor `λ` in `[1e-3, 1e3]`, multiplying `initial_equity` by `λ` SHALL leave `returns` unchanged to within `1e-12` absolute; multiplying all four prices by `λ` SHALL leave `returns` unchanged to within `1e-9` absolute, except where a Liquidation boundary is within `1e-9` relative of the adverse extreme.
14. **Spot equals futures 1x long.** FOR ANY long/flat Positions frame and zero funding, `spot` and `futures` at 1x SHALL give equal `equity` to within `1e-12` relative (Requirement 5.6).
15. **Inputs untouched.** FOR ANY inputs, `run` and `returns_fast` SHALL leave their input frames and arrays unchanged.

### Requirement 14: Hand-computed examples

**User Story:** As a reviewer, I want a few short cases worked out by hand, so that the engine is checked against arithmetic a person can follow, not only against its own reasoning.

#### Acceptance Criteria

1. THE test suite SHALL check the four examples in design.md ("Worked examples"): (A) a spot LONG round trip with default costs; (B) a futures 1x SHORT with funding received and paid; (C) a futures 1x LONG→SHORT flip with default costs and an open position at the end; (D) a futures 3x LONG liquidated on an intraday low while the close recovers, plus its surviving variant. It SHALL also check (E) a 1x short liquidated when the high passes twice the entry open.
2. THE expected values in those tests SHALL be computed from the closed-form expressions in design.md with `fractions.Fraction`, then compared with the engine's `float64` output to within `1e-12` relative. The rounded decimals in design.md are for readers.
3. THE same examples SHALL also pass against the Reference loop, so that the specification and the engine are checked independently.

### Requirement 15: Test budget

**User Story:** As a maintainer, I want the engine tests to stay fast, so that the pytest hook on every `.py` save stays usable.

#### Acceptance Criteria

1. WHEN `tests/test_engine.py` runs on a typical developer laptop, it SHALL finish in under 30 seconds in total, including the performance tests.
2. THE test suite SHALL run every Hypothesis property test of this feature with at most 100 examples and with `T <= 60` Days, and SHALL set `deadline=None` (pandas first-call overhead makes per-example timing noisy).
3. THE test suite SHALL use only synthetic candles and funding built in the tests, and SHALL NOT read `data/sample/`, `data/cache/` or any market file. No test touches the Test period.
4. THE performance tests (Requirement 12) SHALL use synthetic 1461-Day candles, and SHALL count toward the 30-second budget.

## Resolved decisions

Each choice is fixed here before any backtest. None of them was chosen by looking at a result.

1. **Fill at the next open, last decision dropped** (Req 4.1–4.3). The decision for Day `t` uses the sky at the Day-`t` close, so the first tradable price is the Day-`t+1` open. The last row's decision has no next open in the frame, so it is dropped rather than filled at an invented price. Each period (`dev`, `test`) is a separate account that starts FLAT on its first Day; the decision taken on 2023-12-31 is therefore not acted on in either run. This costs one Day per period and keeps the periods independent.
2. **Fill prices and costs** (Req 4.5–4.8). Slippage moves the open against the trader (buy higher, sell lower). Commission is charged on the slipped fill notional, as an exchange charges on the executed price. A LONG↔SHORT flip is two fills (close all, then open), because that is what one would do on an exchange and it charges both legs honestly; netting it into one fill would halve the cost of flips.
3. **Fixed units, not daily rebalancing** (Req 5.5). Reasons: (a) fills then happen only when the rule changes its position, so every fill traces to one decision and one sky event, which the trace panel and the séance need; daily rebalancing would add a fill every Day that no rule decided; (b) it is how a perpetual position is actually held (fixed contract size, leverage drifting with price); (c) spot at 1x is naturally fixed units (hold the coins), so one model serves both modes and spot equals futures-1x-long without funding; (d) it keeps liquidation honest: a rebalanced 1x short de-levers as it loses and is almost never liquidated, which would hide the risk that leverage is meant to show. The cost: effective leverage drifts above `L` on a losing position, and Sharpe is not exactly invariant to `L` (design.md, "Leverage and Sharpe"). Verdicts are computed at 1x, so no verdict depends on this choice.
4. **Sizing on post-cost equity** (Req 5.3, 5.4). `N = L × E_pre / (1 + L k)` makes exposure at entry exactly `L` times the equity that remains after paying the entry costs, and leaves spot cash at exactly 0. Sizing on pre-cost equity would put exposure slightly above `L`.
5. **Marking at the close; simple returns from Day 1** (Req 6). One mark per Day at the close matches daily candles and the decision instant. Day 0 is excluded from the return series because the account cannot act on it; including a structural zero would add the same artificial value to every run and every null. The Gap is charged to the old position, which is the one actually held across it.
6. **Funding notional and days** (Req 7). The marked notional at the Day open is used because it is the price at the 00:00 funding instant and it follows the fixed-units model (Binance charges on the mark price at each event). Funding is charged on the entry Day and not on the exit Day because the market spec assigns the 00:00 event of Day D to Day D, and the position held during Day D is the one after the open fill. Charging at the open before the liquidation check is conservative.
7. **Liquidation at zero equity, at the adverse extreme** (Req 8). The steering file fixes zero equity as the threshold. Checking the low (long) or high (short) catches wipe-outs that recover by the close, which a close-only check would miss. Liquidation fills at the zero-equity price with no costs because nothing is left to pay them from. When the price gaps past that level at the open, the shortfall is absorbed and reported so that the balance is never negative.
8. **One kernel, two entry points** (Req 10). Requiring the fast path to equal `run` exactly is only safe if both call the same code. Independent correctness comes from the Reference loop in the tests (Req 13.12).
9. **One rule per run** (Req 3.7). The engine rejects a Positions frame with more than one `rule_id`, which enforces "no voting or priority stacking" at the boundary.

## Open questions for the owner

- **Conviction sizing.** The Astrologer and Machine conviction mappings need a leverage that changes from Day to Day. Under fixed units, a strength change while the direction stays the same would need a resize fill. Proposal for a later spec revision: an optional `leverage` column in the Positions frame, where a change of target leverage with the same direction triggers one resize fill of the unit difference, with the same costs. Not built now.
- **Exposure property scope.** The tech steering lists "futures exposure never above the chosen leverage". Under fixed units this holds at entry (Req 13.4) but not afterwards: a losing 3x long has effective leverage above 3 before it is liquidated. Please confirm that "at entry" is the intended reading.
- **Spot prices for perpetuals.** Inherited from the market spec: futures mode marks perpetual positions on spot klines. Liquidation prices therefore use spot highs and lows, not the perpetual mark price.
- **Signal type.** The `rules` spec does not exist yet. This spec defines the Positions frame schema; the `rules` and `machine` specs should produce exactly it (or a `Signal` type with a `to_positions_frame()` method). The engine does not import `rules`.
- **Initial equity in the export.** Returns do not depend on `initial_equity` (Req 13.13). The site will show equity in some unit; 10 000 USDT is the default. Confirm.
