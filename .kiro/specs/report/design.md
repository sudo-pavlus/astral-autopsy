# Design Document: report

Entertainment and educational project. **Not financial advice.** Paper trading only: no exchange accounts, no API keys, no order endpoints. This module computes statistics on paper-account returns that the engine has already simulated.

This design, like requirements.md, is written before any result exists. It contains no Sharpe ratio, p-value or null value of any real rule, and it must never be updated with one.

## What makes this hard

The arithmetic is short. The ways to get a wrong verdict are not.

1. **Multiple testing.** Five rules × two assets × two modes is 20 chances to find something, plus the Machine later. At α = 0.05 per test, about one false "pass" is expected by luck alone. Holm controls the family-wise error, but only if the family is fixed before results, and only if it has at most 50 members (with N = 1000 the smallest p is 1/1001). Choosing the family after seeing p-values would undo the correction, so the family is an explicit constant with a pending-owner flag, and missing members enter as p = 1.
2. **Serial dependence.** Daily crypto returns are not exchangeable: volatility clusters and the development period contains distinct regimes (2020–2021 rally, 2022 crash). The Astrologer rules hold positions for 7 to about 22 Days at a time. An i.i.d. day shuffle spreads each fake rule's active Days evenly across regimes, so the fake rules' Sharpe values vary much less than a block-structured real rule's would by chance. The null becomes too narrow and the false "pass" rate rises above α. Circular shifts keep the block structure; Requirement 19.2 checks the difference on synthetic regime data instead of trusting the argument.
3. **Periodic rules.** Circular shifts have their own trap. The lunar rule repeats every 29.53 Days, so a shift by 59 Days is almost the same rule. If those shifts stay in the null, a real effect lifts them too, and the rule competes against copies of itself. Excluding small offsets is not enough; offsets near multiples of the period must go as well. The exclusion must use the positions only, never returns, or the null construction itself would peek at the market.
4. **Look-ahead in the null.** A null draw must be built without looking at prices (offsets chosen from positions and a seed only), and must be run through exactly the same engine path as the real rule (same costs, funding, fill timing). A null that skipped costs, or used close-to-close returns while the real rule filled at the next open, would be biased in one direction. For the sky rules, shifting future sky states into the past is not look-ahead, because the sky is known in advance; for the Machine it would be, which is why the Machine gets its own null later.
5. **Zero variance.** In spot mode three of five rules are SHORT-only and become always-FLAT: every return is exactly 0 and the Sharpe formula divides 0 by 0. A constant code series also makes every shift identical to the original. Both need a pinned outcome that can never look like a pass.
6. **Dead accounts.** A liquidated run has a −1 return followed by zeros. Dropping the zeros or restarting the account would change the calendar the Sharpe is measured on and make liquidated runs incomparable with the rest.
7. **Ties and floating point.** Null Sharpe values can tie the real one exactly (for example identical shifted series in degenerate cases). Ties must count against the rule. Holm products near α must be computed exactly, because a float product of `12 × 4 / 1001` could otherwise land on either side of a threshold in a different test.
8. **Seed independence.** If one Generator were shared across tests in a loop, adding a rule or reordering assets would change every later test's null. Each test needs its own stream derived from a stable key.
9. **The dropped last decision.** The engine ignores the last Day's decision and starts every account FLAT on Day 0. A shift therefore preserves the code counts exactly but the held active Days can differ by one between the real run and a null draw. The property test checks the code series; the detection limit uses the real run's held count.
10. **Runtime.** 14 non-degenerate tests × 1000 draws × 1461 Days through the engine. A per-draw `engine.run` (about 50 ms) would take 12 minutes; the batched fast path takes about 1.5 s per test.
11. **Power.** A "cause of death: chance" verdict is only meaningful with the size of wound the test could have seen. The brief's analytic formula ignores the permutation test and the Holm bar; a second, permutation-based limit matched to the actual test is needed, and its translation from Sharpe to %/day must be stated with its approximation.
12. **The seal.** Nothing in this spec may touch 2024–2026. The report module does no I/O at all, so it cannot load the test period; the CLI loads only development dates; `build_dev_report` rejects any frame whose index is not exactly the development days.

## What a simple solution would miss

A simple report (`np.random.permutation(positions)` 1000 times, `np.mean(null >= real)`, `multipletests`, Sharpe with `np.std`) would: use an i.i.d. null that is too narrow under regimes; give p = 0 when no null beats the rule; divide by zero on an always-FLAT rule; share one global random state so nulls change with run order; let shifted copies of periodic rules into the null; compute Holm in floats; pull in `statsmodels`; report no detection limit; and leave the family implicit. Each of these is a requirement with a test, so this is not a simple task.

## Architecture

```
cli dev-report                                    (I/O: market, sky_ephemeris, sky, rules)
  load dev OHLCV + daily funding per asset
  detect sky events, build Positions frame per rule
  -> DevInputs ------------------------------------------------------------+
                                                                           v
report.build_dev_report(inputs)                                   (pure, no I/O)
  _check_dev_index (Req 12.1)
  for asset, mode (leverage 1):
     cfg = EngineConfig(mode); market = engine.prepare_market(ohlcv, funding, cfg)
     buy_and_hold = _buy_and_hold(market, ohlcv, funding, cfg)              Req 10.2
     for rule:
        evaluate_rule(...)                                                  Req 1, 4-11
           real = engine.run(...)                      -> returns, held, trades, liquidation
           codes = spot-mapped position codes
           null = null_fn(codes, market, cfg, test_key)   (circular_shift_null)
               admissible_offsets(codes) -> null_offsets(codes, key) -> shift_codes
               engine.returns_fast(market, shifted batch, cfg) -> sharpe(batch)
           p_value, detection_limits(m = len(DEFAULT_FAMILY))
  apply_family(verdicts, DEFAULT_FAMILY) -> holm -> status                  Req 8, 11.4
  -> DevReport (meta, family, buy_and_hold, verdicts)
cli writes json.dumps(report.to_dict(), sort_keys=True, indent=2, allow_nan=False) + "\n"
```

Dependency direction follows the structure steering: `report` imports `engine` (and `market` for the period constants). It never imports `sky`, `rules` or `sky_ephemeris`; the CLI does that.

## Public API

```python
ANNUALISATION_DAYS = 365
SHARPE_DDOF = 1
RISK_FREE_DAILY = 0.0
N_NULL = 1000
ALPHA = 0.05
MIN_SHIFT_DAYS = 30
MAX_SHIFT_CORRELATION = 0.5          # compared exactly as 2*(T*S_k - s^2) > T*Q - s^2
REPORT_BASE_SEED = 20261201
POWER_Z = 2.8
NULL_QUANTILES = (0.05, 0.25, 0.5, 0.75, 0.95)
CLOUD_SAMPLE_SIZE = 100
ASTROLOGER_RULE_IDS = ("lunar-new-long-full-short", "mercury-retrograde-short",
                       "lunar-eclipse-bearish-window", "venus-jupiter-benefic-long",
                       "mars-saturn-hard-aspect-short")
DEFAULT_FAMILY: tuple[str, ...] = (
    *(f"astrologer|{r}|{a}|futures|1|dev|direction"
      for r in ASTROLOGER_RULE_IDS for a in ("BTCUSDT", "ETHUSDT")),
    "machine|machine|BTCUSDT|futures|1|dev|direction",
    "machine|machine|ETHUSDT|futures|1|dev|direction",
)                                     # 12 tests
DEFAULT_FAMILY_PENDING_OWNER = True   # see requirements.md, "Open questions for the owner" 1

def test_key(oracle, rule_id, asset, mode, leverage, period, question) -> str
def sharpe(returns: np.ndarray) -> float | np.ndarray
def p_value(real: float, null: np.ndarray) -> tuple[float, int, int]           # (p, k, n_null)
def holm(pk: Mapping[str, tuple[int, int]], alpha: float = ALPHA) -> dict[str, HolmResult]
def test_seed_sequence(key: str) -> np.random.SeedSequence
def shift_codes(codes: np.ndarray, offsets: np.ndarray | int) -> np.ndarray      # (T,) or (n, T)
def circular_autocov_sums(codes: np.ndarray) -> np.ndarray                      # S_k, k = 0..T-1, int64
def admissible_offsets(codes: np.ndarray) -> np.ndarray                         # ascending int64
def null_offsets(codes: np.ndarray, key: str, n_null: int = N_NULL) -> tuple[np.ndarray, str, int]
                                                                                # (offsets, method, n_admissible)
def circular_shift_null(codes, market: MarketArrays, cfg: EngineConfig, key: str,
                        *, n_null: int = N_NULL) -> NullResult
def detection_limits(*, null_sharpes, real_returns, n_active, sigma_asset, m, alpha=ALPHA) -> DetectionLimits
def evaluate_rule(*, oracle, rule_id, asset, positions, ohlcv, funding, cfg, period,
                  question="direction", null_fn=circular_shift_null, n_null=N_NULL,
                  family_size=len(DEFAULT_FAMILY), buy_and_hold=None) -> Verdict
def apply_family(verdicts: Sequence[Verdict], family: Sequence[str] = DEFAULT_FAMILY,
                 alpha: float = ALPHA) -> tuple[tuple[Verdict, ...], FamilySummary]
def alive(dev_pass: bool, test_sharpe: float, test_null_median: float) -> bool
def null_equity_curves(market, codes, cfg, offsets, initial_equity) -> np.ndarray   # (n, T)
def build_dev_report(inputs: DevInputs) -> DevReport
```

`n_null` is a keyword so unit tests can use small nulls; `build_dev_report` always passes `N_NULL` and the CLI exposes no option for it.

### Data types

```python
@dataclass(frozen=True)
class NullResult:
    method: str                 # "circular_shift" | "circular_shift_exhaustive" | "degenerate_constant"
                                #  later: "label_shuffle" | "strength_shuffle"
    sharpes: np.ndarray         # (n_null,) float64, drawn order, read-only
    offsets: np.ndarray         # (n_null,) int64, drawn order (empty for degenerate)
    n_admissible: int
    n_liquidated: int
    min_shift_days: int
    max_shift_correlation: float

@dataclass(frozen=True)
class HolmResult:
    p_raw: float; p_holm: float; passes: bool; rank: int    # rank 1 = smallest raw p

@dataclass(frozen=True)
class DetectionLimits:
    n_active: int
    sigma_asset: float
    mde_analytic: float | None          # fraction per active Day
    m: int
    k_max: int
    s_star: float | None
    null_median: float | None
    sd_real: float | None
    mde_perm: float | None              # fraction per active Day
    headline: str | None                # "permutation" | "analytic" | None
    reasons: tuple[str, ...]            # e.g. ("null_too_small",)

@dataclass(frozen=True)
class Verdict:  # fields as in Requirement 11.1
    ...

@dataclass(frozen=True)
class DevInputs:
    ohlcv: Mapping[str, pd.DataFrame]                    # asset -> dev OHLCV
    funding: Mapping[str, pd.DataFrame]                  # asset -> dev daily funding
    positions: Mapping[tuple[str, str], pd.DataFrame]    # (rule_id, asset) -> Positions frame
    rules_path: str                                      # repo-relative
    rules_sha256: str

@dataclass(frozen=True)
class DevReport:
    meta: Mapping; family: FamilySummary; buy_and_hold: Mapping; verdicts: tuple[Verdict, ...]
```

### Verdict JSON (shape, illustrative values only)

```json
{
  "test_key": "astrologer|mercury-retrograde-short|BTCUSDT|futures|1|dev|direction",
  "oracle": "astrologer", "rule_id": "mercury-retrograde-short", "asset": "BTCUSDT",
  "mode": "futures", "leverage": 1, "period": "dev", "question": "direction",
  "dev": {"sharpe": 0.0, "mean_daily_return": 0.0, "sd_daily_return": 0.0, "total_return": 0.0,
          "max_drawdown": 0.0, "n_days": 1460, "n_active": 0, "n_long_days": 0, "n_short_days": 0,
          "trade_count": 0, "liquidated": false, "liquidation_day_utc": null},
  "null": {"method": "circular_shift", "n_null": 1000, "n_admissible": 0, "n_liquidated": 0,
           "min_shift_days": 30, "max_shift_correlation": 0.5,
           "median": 0.0, "mean": 0.0, "sd": 0.0,
           "quantiles": {"0.05": 0.0, "0.25": 0.0, "0.5": 0.0, "0.75": 0.0, "0.95": 0.0},
           "offsets": [], "sharpes": []},
  "p": 1.0, "k": 0, "n_null": 1000, "beats": 0, "rank_pct": 0.0,
  "in_family": true, "p_holm": 1.0, "holm_pass": false,
  "detection": {"n_active": 0, "sigma_asset": 0.0, "mde_analytic": null, "mde_analytic_pct": null,
                "m": 12, "k_max": 3, "s_star": null, "null_median": null, "sd_real": null,
                "mde_perm": null, "mde_perm_pct": null, "headline": null, "reasons": []},
  "buy_and_hold": {"label": "reference_only", "sharpe": 0.0, "total_return": 0.0},
  "untestable": false, "untestable_reason": null, "warnings": [],
  "status": "dev_fail",
  "test_period": {"status": "sealed"},
  "alive": null
}
```

The zeros above are placeholders for the schema, not results.

## Algorithms

### Sharpe (Req 2, 3)

```
x = asarray(returns, float64); require ndim in {1, 2}, last axis >= 2, all finite
mu = x.mean(axis=-1) - RISK_FREE_DAILY
sd = x.std(axis=-1, ddof=1)
all_zero = (x == 0.0).all(axis=-1)
const_nonzero = (sd == 0) & ~all_zero      -> ValueError (Req 3.2)
out = where(all_zero, 0.0, sqrt(365) * mu / sd)   (division only where sd > 0, via np.divide(where=))
```

`sd == 0` is tested exactly. A series that is constant but for rounding has `sd > 0` and gets a finite (possibly large) Sharpe; this cannot come from the engine, whose FLAT returns are exactly 0.0.

Row-vs-batch equality (Req 2.7): numpy's `mean` and `std` use pairwise summation along the reduced axis, which for a C-contiguous 2D array reduced along the last axis gives the same per-row result as the 1D call. This is an assumption about numpy; Req 17.14 tests it. If it ever fails, `sharpe` loops over rows for the 2D case (1000 rows, negligible).

### p-value (Req 7)

`k = int(np.count_nonzero(null >= real))`, `p = (k + 1) / (n + 1)`. With `n = 0`, `p = 1.0`.

### Circular shifts and admissible offsets (Req 4, 5)

`shift_codes(d, k) = np.roll(d, k)`; for an offsets array, `idx = (arange(T)[None, :] - offsets[:, None]) % T; d[idx]` (int8, shape `(n, T)`).

All `S_k = Σ_t d_t d_{(t−k) mod T}` at once, exactly, without a Day loop: `dd = concatenate([d, d]).astype(int64)`; `W = sliding_window_view(dd, T)[:T]` gives `W[j, t] = d[(t + j) mod T]`, and `(W @ d)[j] = Σ_t d_t d_{(t+j) mod T}`. Substituting `u = t + j` shows this equals `S_j` (the lag sum is symmetric, `S_j = S_{T−j}`), so `S = W @ d` directly. For `T = 1461` this is a 1461 × 1461 int64 product (2.1 M multiply-adds, a few ms).

```
s = d.sum(); Q = (d*d).sum(); D = T*Q - s*s           # D > 0 for a non-constant series
keep(k) = MIN_SHIFT_DAYS <= k <= T - MIN_SHIFT_DAYS  and  not (2*(T*S_k - s*s) > D)
admissible = flatnonzero(keep)                         # ascending
```

All of `T × S_k`, `s²`, `T × Q` are below `1461² × 1` ≈ 2.1 M, far from int64 limits.

### Offsets and seeds (Req 5.4, 5.5, 6)

```
words = struct.unpack(">4I", sha256(key.encode()).digest()[:16])
rng = np.random.default_rng(np.random.SeedSequence([REPORT_BASE_SEED, *words]))
if constant(codes):               -> ([], "degenerate_constant", 0)
adm = admissible_offsets(codes)
if len(adm) == 0:                 -> ValueError(key)
if len(adm) >= n_null:            -> (rng.choice(adm, size=n_null, replace=False), "circular_shift", len(adm))
else:                             -> (adm, "circular_shift_exhaustive", len(adm)) + warning
```

The Generator is created inside `null_offsets` from the key every time, so no state is carried between tests.

### circular_shift_null

```
offsets, method, n_adm = null_offsets(codes, key, n_null)
if method == "degenerate_constant": return NullResult(method, empty, empty, 0, 0, ...)
R = engine.returns_fast(market, shift_codes(codes, offsets), cfg)        # (n, T-1), engine chunks at 256
S = sharpe(R)
n_liq = count rows with any(R == -1.0)
```

`codes` are already spot-mapped; the engine maps again, which is idempotent.

### Holm (Req 8)

```
items = sorted(pk.items(), key=lambda kv: (Fraction(kv[1][0] + 1, kv[1][1] + 1), kv[0]))
m = len(items); running = Fraction(0)
for i, (key, (k, n)) in enumerate(items, start=1):
    running = max(running, (m - i + 1) * Fraction(k + 1, n + 1))
    adj = min(Fraction(1), running)
    out[key] = HolmResult(float(Fraction(k+1, n+1)), float(adj), adj < Fraction(1, 20), i)
```

`alpha` is converted with `Fraction(str(alpha))` so `0.05` is exactly `1/20`.

### apply_family

1. Raise if the family has duplicate keys or more than 50 keys.
2. For each family key, take the verdict's `(k, n_null)` if one was computed, else `(0, 0)` (p = 1) and add the key to `pending`.
3. Run `holm`. For family verdicts set `in_family = True`, `p_holm`, `holm_pass`, `status = dev_pass | dev_fail`. Others: `in_family = False`, `p_holm = None`, `holm_pass = None`, `status = "descriptive"`.
4. `FamilySummary(keys, m, alpha, family_complete = not pending, pending = tuple(pending), pending_owner = DEFAULT_FAMILY_PENDING_OWNER)`.

The detection limit's `m` is `len(DEFAULT_FAMILY)` (Req 9.4), fixed before `apply_family`, so it does not depend on which tests happened to run.

### Detection limits (Req 9)

```
mde_analytic = POWER_Z * sigma_asset / sqrt(n_active)                     (None if n_active == 0)
k_max = ceil((n_null + 1) / (20 * m)) - 2       # integer form of ceil(alpha (n+1) / m) - 2, alpha = 1/20
s_star = sort(null)[::-1][k_max]  if 0 <= k_max < n_null else None       # (k_max+1)-th largest
sd_real = std(real_returns, ddof=1)
mde_perm = (s_star - median(null)) * sd_real / sqrt(365) * (T-1) / n_active
```

`median(null)` is `np.median` (average of the two middle values for even `n_null`). If `s_star − median ≤ 0` (possible only for tiny or degenerate nulls), `mde_perm` is still reported as computed and the reason `"non_positive_gap"` is added; it is never clamped.

Interpretation for the death certificate (text in `seance`): "this autopsy cannot see wounds smaller than `mde_perm_pct`% per active day". Both limits concern the mean daily return on active Days; neither depends on leverage.

### Buy-and-hold (Req 10.2)

An all-`LONG` Positions frame with `rule_id = "buy-and-hold"` and `reason_event_id = None`, run through `engine.run` in the same mode at 1x. Its Day 0 is FLAT and its entry fill is on Day 1, like every rule.

### alive (Req 12.5)

`return bool(dev_pass) and test_sharpe > test_null_median`. Pure; no caller in this spec except unit tests on synthetic numbers.

## Worked examples

All expected values are re-derived in the tests with `fractions.Fraction` (or integers). Decimals are rounded for readers.

### (A) Sharpe of four returns

`r = [0.01, −0.02, 0.03, 0.00]`. Mean `0.005`; deviations `0.005, −0.025, 0.025, −0.005`; sum of squares `0.0013`; variance (`ddof = 1`) `0.0013 / 3`. `S = sqrt(365) × 0.005 / sqrt(0.0013/3)`, so `S² = 365 × 0.000025 × 3 / 0.0013 = 1095/52` and `S = 4.588866`. Scaling by `c = 7` gives the same value (Req 17.13).

### (B) p-value with ties

Null `[0.1, 0.5, 0.5, 0.9, −0.2]`, `n = 5`.

| Real Sharpe | k (null ≥ real) | p |
|---|---|---|
| 0.5 | 3 | 4/6 = 2/3 |
| 0.9 | 1 | 2/6 = 1/3 |
| 1.0 | 0 | 1/6 |
| −1.0 | 5 | 6/6 = 1 |

The two tied 0.5 values count against the rule.

### (C) Holm with four tests

`n_null = 1000`, `m = 4`, `α = 0.05`.

| key | k | raw p | (m − i + 1) × p | running max | p_holm | passes |
|---|---|---|---|---|---|---|
| A | 0 | 1/1001 | 4/1001 | 4/1001 | 0.003996 | yes |
| B | 10 | 11/1001 | 33/1001 | 33/1001 | 0.032967 | yes |
| C | 12 | 13/1001 | 26/1001 | 33/1001 | 0.032967 | yes |
| D | 60 | 61/1001 | 61/1001 | 61/1001 | 0.060939 | no |

Row C shows the running maximum: its own product is smaller than B's. The step-down rule gives the same decisions (reject A, B, C; stop at D).

A tie case: two tests with equal raw p (`k = 5`, `n = 1000`, keys `"x"` and `"y"`) and `m = 2`: `"x"` ranks first (`2 × 6/1001 = 12/1001`), `"y"` second (`max(12/1001, 6/1001) = 12/1001`). Both get `12/1001`.

### (D) Circular shift

`d = [1, 1, 0, −1, −1, 0, 0]`, `T = 7`, shift by 2: `[0, 0, 1, 1, 0, −1, −1]`. Counts unchanged (two `+1`, three `0`, two `−1`). `S_2 = Σ d_t d'_t = −1`, `s = 0`, `Q = 4`, `ρ(2) = 7 × (−1) / (7 × 4) = −0.25`. Shift by 7 returns `d`; shift by 3 then 4 equals shift by 0.

### (E) Holm bar `k_max` for `n_null = 1000`

`k_max = ceil(1001 / (20 m)) − 2`; check `m × (k_max + 1) / 1001 < 0.05 ≤ m × (k_max + 2) / 1001`.

| m | k_max | m (k_max + 1) / 1001 | m (k_max + 2) / 1001 |
|---|---|---|---|
| 1 | 49 | 0.049950 | 0.050949 |
| 10 | 4 | 0.049950 | 0.059940 |
| 12 | 3 | 0.047952 | 0.059940 |
| 16 | 2 | 0.047952 | 0.063936 |
| 22 | 1 | 0.043956 | 0.065934 |
| 50 | 0 | 0.049950 | 0.099900 |

For `n_null = 500`, `m = 50`: `k_max = ceil(501/1000) − 2 = −1`, so `s_star = None`, reason `null_too_small`.

With the proposed `m = 12`, a rule passes for certain when at most 3 of its 1000 null values reach its Sharpe.

### (F) Detection limits

- Analytic, using the brief's BTC figure as a synthetic input: `σ = 0.0363`, `n_active = 288`: `mde = 2.8 × 0.0363 / sqrt(288) = 0.0059892`, i.e. 0.599%/day, matching the brief's "≈ 0.6%/day".
- Permutation, synthetic: `T − 1 = 1460`, `n_active = 365`, `median(null) = 0.10`, `s_star = 1.30`, `sd_real = 0.02`: `mde_perm = 1.2 × 0.02 / sqrt(365) × 4 = 0.096 / sqrt(365) = 0.0050249`, i.e. 0.502%/day. Test: `mde_perm² = Fraction(96, 1000)² / 365`.

### (G) Liquidated and always-FLAT runs

- Liquidated: `r = [0.1, −1, 0, 0]`. Mean `−0.225`; sum of squared deviations `0.8075`; `S² = 365 × (9/40)² × 3 / (323/400) = 88695/1292 = 68.6494`, `S = −8.28549`. The series is used as is.
- Always FLAT: `sharpe(zeros(1460)) = 0.0`. Through the engine on synthetic candles: Real Sharpe `0.0`, `method = degenerate_constant`, `n_null = 0`, `p = 1.0`, `untestable = True`, and as a family member `status = dev_fail`.
- Spot SHORT-only rule: the spot mapping makes it all FLAT, giving the same outcome.

## Verification against reality

- **Holm**: example (C) matches the textbook step-down procedure (Holm 1979) computed by hand; Req 17.9 compares against an independent step-down implementation for random families.
- **Calibration** (Req 19.1): with i.i.d. normal returns (`σ = 0.03`, `T = 400`, seeded) and 400 random state-window rules (run lengths uniform in 5..40 Days, states from `{−1, 0, 1}`), the rotation test is close to exact, so the share of `p < 0.05` should be near 5%. Simplified return model `h_t × x_t` with `h` = codes shifted by one Day, `n_null = 199`.
- **Regime check** (Req 19.2): synthetic returns from a two-state regime model (blocks of 40 to 120 Days; calm `σ = 0.01`, drift `+0.002`; stressed `σ = 0.05`, drift `−0.004`), the same kind of random rules with run lengths 20 to 60 Days, `T = 600`, 300 rules, `n_null = 199`. The test computes the `p < 0.05` share under circular shifts and under i.i.d. permutations of the held series, asserts the i.i.d. share is higher, and records both shares in the task summary. Run lengths and regime lengths are synthetic choices, not tuned on market data.
- **Detection limit**: example (F) reproduces the brief's 0.6%/day figure for the Mercury rule from the brief's own inputs.
- **Lunar offsets**: the estimate of about 1050 admissible offsets (Req 5.2) is checked in tasks.md by counting admissible offsets on the real lunar position series. This uses sky positions only, no prices, and prints only the count.

## Testing strategy

`tests/test_report.py`; synthetic builders in `tests/report_synth.py` (code series from runs, synthetic candles reused from `tests/engine_synth.py` when it exists). No test reads `data/cache/`, loads `de421.bsp`, or touches the Test period. The integration test (Req 20.4) is separate and marked.

- **Hand examples**: `test_example_a_sharpe` … `test_example_g_liquidated_and_flat`, one per example above.
- **Properties** (one `test_prop_*` per Req 17 criterion, max 100 examples): `test_prop_p_in_range`, `test_prop_p_monotone`, `test_prop_ties_count_against`, `test_prop_holm_bounds`, `test_prop_holm_monotone_rank`, `test_prop_holm_monotone_others`, `test_prop_holm_order_independent`, `test_prop_holm_equals_step_down`, `test_prop_null_determinism` (plus one subprocess check), `test_prop_null_independent_of_family`, `test_prop_keys_give_different_streams`, `test_prop_sharpe_scale_invariant`, `test_prop_sharpe_batch_equals_single`, `test_prop_all_flat`, `test_prop_shift_preserves_counts`, `test_prop_shift_is_rotation`, `test_prop_admissible_offsets`, `test_prop_null_never_reads_prices`, `test_prop_detection_limit_scaling`, `test_prop_verdict_json_round_trip`.
- **Validation**: one test per `ValueError` (empty or 1-value series, NaN, constant non-zero series, family > 50, duplicate family key, no admissible offset, non-dev index in `build_dev_report`).
- **Purity guards**: AST check that `report.py` imports only stdlib, numpy, pandas, `engine`, `market`; no `open(`, `Path.write`, `datetime.now`, `time.time`, `random`, `np.random.seed`, `os.environ`, `print`, `unseal_test=True`, `api_key`, `/order`.
- **Seal guard for the CLI**: an AST check of `cli.py` that `unseal_test=True` does not appear in the `dev-report` path, and a unit test that `dev-report` with a data root missing the cache exits non-zero and writes no file.
- **Performance**: `test_perf_null_one_test` (synthetic 1461-Day market, `n_null = 1000`, under 3 s including the engine batch) counts toward the 60 s budget.

## Known limitations

- The circular shift treats the period as a circle. Around the wrap point (2023-12-31 → 2020-01-01) one window may be split or joined, and the shifted series puts late-2023 positions next to early-2020 prices. This affects one boundary per draw.
- Admissible-offset exclusion makes the null a subset of rotations, not a group, so the test is approximately (not exactly) valid even under i.i.d. returns. Req 19.1 checks the size empirically.
- The permutation detection limit assumes that adding an effect to active Days leaves `sd(r_real)` unchanged, and it uses the null median as the baseline. It is an approximation, labelled as one.
- The analytic limit ignores serial dependence and the Holm bar; it follows the brief and is shown for comparison.
- `numpy.random.Generator.choice` streams are stable within a numpy version but not promised across versions; the version is recorded in the report meta.
- Sharpe values computed with a different annualisation are not comparable with ours; p-values and statuses are (Req 2.9).

## Implementation notes (added during implementation, before any real result)

Nothing below contains a Sharpe, p-value or null value of a real rule. The development report has not been run on
real market data; the Family is still pending owner confirmation.

### Rules interface (replaces open question 6's assumed `rules.positions_frame(rule, events, index)`)

The rules spec (`.kiro/specs/rules/design.md`) defines:

```python
rs  = rules.parse_rule_file(text, source="rules/astrologer.yaml")
ctx = rules.build_sky_context(ephemeris, days, rs.rules)      # one sky.detect over days ± 400-Day margin
sig = rules.positions(rule, days, ctx)                          # -> Signal(rule_id, frame)
frame = sig.to_positions_frame()                                # paper-engine Positions frame (deep copy)
```

The CLI uses exactly this (warm-up is handled inside `rules`). The report module still never imports `rules`: every
function that takes positions accepts either a Positions frame or any object with a `to_positions_frame()` method
(duck typing, so a `Signal` can be passed directly). `DevInputs.positions` therefore maps `(rule_id, asset)` to a
frame or a `Signal`.

### Deviations from the text above

1. **Constant non-zero series (Req 3.2).** The pseudo-code tested `sd == 0`. The float `sd` of ten equal values
   `0.01` is not exactly 0, because their mean is not exactly 0.01, so that test missed the case Req 3.2 names. The
   code tests exact equality of the values instead. It also raises when `sd` underflows to 0 on a series that is
   not constant, so that 0.0 is never returned for a series that moved. Found by `test_sharpe_constant_nonzero_raises`.
2. **`null_fn` call.** `evaluate_rule` calls `null_fn(codes, market, cfg, test_key, n_null=n_null)`, so a custom
   null must accept the `n_null` keyword (Req 14.1 lists the four positional arguments only).
3. **Family fields before `apply_family`.** `evaluate_rule` returns `in_family = False`, `p_holm = None`,
   `holm_pass = None` and `status = "descriptive"`. `apply_family` sets the final values. `Verdict` also has
   `untestable_reason` (in the JSON shape above, not in the Req 11.1 list). `FamilySummary` also carries the
   per-key `HolmResult`s.
4. **Active Days.** `n_active`, `n_long_days` and `n_short_days` count the non-FLAT values among the decisions of
   Days `0 .. T − 2`, i.e. the positions held on Days `1 .. T − 1` as decided, before any Liquidation (Req glossary).
   After a Liquidation the engine holds FLAT, but these counts do not change.
5. **Buy-and-hold block** also records `mode` and `leverage` (always 1).
6. **`dev-report` refuses to run while `DEFAULT_FAMILY_PENDING_OWNER` is True** (exit code 5, before any load).
   This puts the "no results before the Family is confirmed" rule of tasks.md into code. Other exit codes:
   2 = forbidden `--out`, 3 = market loader failure (no file written), 4 = unreadable rules file. `--out` is
   required, so the command never writes into `web/data/` by default.
7. **Version in meta.** `report` imports the package root `astral_autopsy` for `__version__`, in addition to
   `engine` and `market`.
8. **Small public helpers** not in the API list: `k_max_for`, `beats_and_rank`, `position_codes`, `sigma_asset`,
   `buy_and_hold`, `dev_days`. Unit tests use the private `_build_dev_report(inputs, n_null=...)` as the small-null
   hook; `build_dev_report(inputs)` always uses `N_NULL`.

### Calibration findings (Req 19, synthetic data, seeds fixed in the tests)

| check | rules | n_null | share p < 0.05 circular | share p < 0.05 i.i.d. |
|---|---|---|---|---|
| no effect, i.i.d. normal returns (Req 19.1) | 400 | 199 | 0.0675 | not run |
| regime model as pinned above (calm sd 0.01, stressed sd 0.05) | 300 | 199 | 0.0567 | 0.0567 |
| drift regimes only (same drifts and blocks, sd 0.01 in both) | 300 | 199 | 0.0733 | 0.1567 |

Diagnostic runs with more rules, not part of the suite: pinned model, 2000 rules: circular 0.058 and i.i.d. 0.0615.
Drift-only model, 2000 rules: circular 0.070 and i.i.d. 0.151. A model with strong drift (±1%/day, sd 0.03),
2000 rules: circular 0.063 and i.i.d. 0.168.

What this shows, flagged for the owner:

- **The pinned regime model does not show the i.i.d. null as too narrow.** On that model the stressed regime's
  noise (sd 0.05) swamps the drift difference, and the Sharpe ratio normalises much of the volatility clustering
  away. Both nulls give the same false-positive share. Req 19.2 as written (one model with both volatility
  clustering and drift regimes) is therefore **not** met by the pinned parameters. The suite instead runs
  (a) the pinned model, asserting that the circular null stays in `[0.02, 0.09]`, and (b) a drift-regime variant
  (`test_iid_null_too_narrow_under_regimes`), where i.i.d. clearly over-rejects (about 3×) and circular does not.
  The variant was added **after** the pinned model's outcome was seen. It uses synthetic data only. It changes no
  pinned constant and no rule.
- **The circular-shift null is slightly liberal.** It rejects at about 6–7% at a nominal 5% on these synthetic
  models: 0.070 ± 0.006 over 2000 drift-regime rules. This fits the known limitation above (the admissible offsets
  form a subset of rotations, not a group, and the wrap point splits one window per draw). It stays inside the
  pre-registered `[0.02, 0.09]` band.

### Admissible offsets of the pre-registered rules (positions only, no prices; Development period)

Counted with `admissible_offsets` on the code series from `rules.positions`. No OHLCV or funding was loaded.

| rule | futures | spot |
|---|---|---|
| lunar-new-long-full-short | 1304 | 1304 |
| mercury-retrograde-short | 1328 | constant (degenerate) |
| lunar-eclipse-bearish-window | 1390 | constant (degenerate) |
| venus-jupiter-benefic-long | 1402 | 1402 |
| mars-saturn-hard-aspect-short | 1402 | constant (degenerate) |

The lunar rule has 1304 admissible offsets, against the estimate of about 1050 in Req 5.2. Every non-constant
Test therefore draws 1000 offsets without replacement; the exhaustive branch is not needed on the Development period.

### Measured runtimes (this laptop, synthetic 1461-Day market)

- One rule's 1000-shift null (`circular_shift_null`, one batched `returns_fast`): about 0.1 s, against the
  estimate of 1.5 s.
- `build_dev_report` for 5 rules × 2 assets × 2 modes × N = 1000 on synthetic data: about 1.8 s.
- `tests/test_report.py`: about 11 s in total.
- The 2-minute end-to-end target (Req 16.1) has not been measured, because that would run the real report.
