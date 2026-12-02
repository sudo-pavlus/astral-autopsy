# Requirements Document: report

## Introduction

Astral Autopsy is an entertainment and educational project. It is **not financial advice**. There is no scientific evidence that astrology predicts returns. The literature reports small, contested lunar-phase and Mercury-retrograde effects in equities, usually explained by investor beliefs and not by causation, and crypto evidence is weak. The project is **paper trading only**: no exchange accounts, no API keys, no order endpoints. Shorts, leverage and funding are simulated from public historical data.

The report feature is the statistics part of the lab. It takes the daily returns that the `engine` produces for one rule, builds the Chance null for that rule, and states how unusual the rule's Sharpe ratio is among the Chance results. It answers one question: "Did this oracle beat Chance on the development period, after correcting for the number of oracles tested, and what is the smallest effect this test could have seen?"

**This document is the pre-registration of the statistics.** It is written before any backtest has been run and before any Sharpe ratio, p-value or null distribution of any rule has been computed. Every choice below has its reason stated, none was chosen by looking at a result, and the commit that adds this file is the record. A later change to any pinned value is a new analysis and must be reported as such.

All of this runs offline in the Python lab. Results reach the static site only through the exported JSON; the browser computes nothing.

Scope (MVP): the Astrologer and Chance, the direction question, at 1x leverage, on the Development period only. The feature provides:

- the Sharpe ratio, with the annualisation factor, `ddof`, risk-free rate and zero-variance case pinned (Requirements 2, 3);
- the Chance null for a state-window rule: circular shifts of the rule's daily position series, with the shift range and the seed derivation pinned (Requirements 4 to 6);
- the one-sided p-value (Requirement 7) and the Holm correction over an explicit family (Requirement 8);
- two detection limits for every rule, asset and mode (Requirement 9);
- the `Verdict` structure, JSON-serialisable, with the test-period block sealed (Requirements 10, 11);
- a `dev-report` CLI subcommand (Requirement 13);
- extension points for the Machine, the conviction question and the act-5 menu (Requirement 14).

Out of scope:

- Running anything on the Test period. The final evaluation is a later, explicit step. This spec only defines its statistics (Requirement 12) so that they are pre-registered too.
- The Machine and its label-shuffled null, the conviction question and its strength-shuffled null. Only their extension points are defined here.
- Verdict and death-certificate text (the `seance` module). This spec only guarantees that every number such a text needs is present.
- Writing `web/data/` (the `export` module) and choosing which null equity curves to draw.
- Any claim that a rule is profitable or that sky events move prices.

## Glossary

- **report module**: The `astral_autopsy.report` module (`src/astral_autopsy/report.py`).
- **Period**: `dev` = `[2020-01-01, 2024-01-01)` UTC (1461 Days); `test` = `[2024-01-01, 2026-11-01)` UTC (1035 Days). Bounds come from `market.DEV_START`, `DEV_END`, `TEST_START`, `TEST_END`.
- **Day**, **OHLCV frame**, **Positions frame**, **Position code**, **Decision**, **Held position**, **Spot mapping**, **Daily return**, **Liquidation**: as defined in the paper-engine requirements.
- **T**: The number of Days in the Period. The engine returns `T − 1` Daily returns (Days 1 to `T − 1`).
- **Code series** `d`: The Position codes of the rule's Positions frame for the Period, length `T`, after the Spot mapping of the mode being tested.
- **Test**: One combination `(oracle, rule_id, asset, mode, leverage, period, question)`. Its **Test key** is the string `"{oracle}|{rule_id}|{asset}|{mode}|{leverage}|{period}|{question}"`, for example `"astrologer|mercury-retrograde-short|BTCUSDT|futures|1|dev|direction"`.
- **Question**: `direction` (positions at 1x, this spec) or `conviction` (later).
- **Sharpe**: The annualised Sharpe ratio of Requirement 2.
- **Real Sharpe** `S`: The Sharpe of the Test's own positions.
- **Circular shift by offset** `k`: The Code series `d'` with `d'_t = d_{(t − k) mod T}` for `t = 0 .. T − 1` (`numpy.roll(d, k)`).
- **Admissible offset**: An offset that Requirement 5 allows in the null.
- **Null**: The list of `N` Sharpe values of circularly shifted Code series, each run through the engine with the same market data and config as the real positions.
- **N**: The number of null draws, `N_NULL = 1000`, unless Requirement 5.5 applies.
- **k** (null count): The number of null Sharpe values `>=` the Real Sharpe.
- **Family**: The explicit, ordered list of Test keys over which the Holm correction is computed.
- **m**: The number of Tests in the Family.
- **α**: The family-wise error rate, `ALPHA = 0.05`.
- **Active days** `n_active`: The number of Days `i` in `1 .. T − 1` on which the real run holds a non-FLAT position (`h_i ≠ 0`), counted before any Liquidation.
- **Asset daily s.d.** `σ_asset`: The sample standard deviation (`ddof = 1`) of the asset's close-to-close simple returns `C_i / C_{i−1} − 1`, `i = 1 .. T − 1`, over the Period.
- **Seal**: The market module's rule that no Test-period Day is loaded without `unseal_test=True`.
- **Cache**: `data/cache/`, the local, gitignored full data set.

## Requirements

### Requirement 1: Public API and types

**User Story:** As the export and CLI author, I want a small set of typed functions and one verdict type, so that I can build the development report without knowing the statistics.

#### Acceptance Criteria

1. THE report module SHALL expose the type-hinted functions `sharpe`, `p_value`, `holm`, `admissible_offsets`, `null_offsets`, `shift_codes`, `test_seed_sequence`, `circular_shift_null`, `detection_limits`, `evaluate_rule`, `apply_family`, `alive`, `build_dev_report` and `null_equity_curves`, with the signatures in design.md.
2. THE report module SHALL define the frozen dataclasses `NullResult`, `DetectionLimits`, `HolmResult`, `Verdict`, `DevInputs` and `DevReport`; all except `DevInputs` SHALL have a `to_dict()` method that returns only `dict`, `list`, `str`, `int`, `float`, `bool` and `None` values.
3. THE report module SHALL expose the constants `ANNUALISATION_DAYS = 365`, `SHARPE_DDOF = 1`, `RISK_FREE_DAILY = 0.0`, `N_NULL = 1000`, `ALPHA = 0.05`, `MIN_SHIFT_DAYS = 30`, `MAX_SHIFT_CORRELATION = 0.5`, `REPORT_BASE_SEED = 20261201`, `POWER_Z = 2.8`, `NULL_QUANTILES = (0.05, 0.25, 0.5, 0.75, 0.95)`, `CLOUD_SAMPLE_SIZE = 100`, `DEFAULT_FAMILY` and `DEFAULT_FAMILY_PENDING_OWNER = True`.
4. THE report module SHALL NOT mutate any input frame, array or config.
5. THE report module SHALL raise `ValueError` for invalid arguments, with a message that names the argument and the bad value.

### Requirement 2: Sharpe ratio (pinned)

**User Story:** As a skeptic, I want the metric defined to the last detail before any result exists, so that nobody can pick the definition that flatters a rule.

#### Acceptance Criteria

1. THE report module SHALL compute the Sharpe of a daily return series `r_1 .. r_n` as `sqrt(ANNUALISATION_DAYS) × mean(r − RISK_FREE_DAILY) / sd(r)`, where `mean` is the arithmetic mean and `sd` the sample standard deviation with `ddof = SHARPE_DDOF = 1`.
2. THE report module SHALL use `ANNUALISATION_DAYS = 365`. Reason: Binance spot and perpetual markets trade every calendar day, the data has one candle per calendar day (1461 in the Development period), and every Day carries a return. 252 is the count of equity trading days; applied to 7-day data it would mislabel the horizon and shrink every Sharpe by `sqrt(252/365) ≈ 0.83`. 365.25 would differ from 365 by 0.03%; 365 is the common crypto convention.
3. THE report module SHALL use `ddof = 1`. Reason: it is the unbiased variance estimator and the pandas default, so a reader can reproduce a value with `Series.std()`. With `n = 1460` it changes a Sharpe by a factor `sqrt(1460/1459) ≈ 1.0003` relative to `ddof = 0`.
4. THE report module SHALL use a risk-free rate of 0 (`RISK_FREE_DAILY = 0.0`). Reason: the engine pays no interest on FLAT equity, so a FLAT Day earns exactly 0, and there is no single risk-free rate for a USDT account.
5. THE report module SHALL compute Sharpe on the full series of `T − 1` Daily returns of the Period, including FLAT Days (return 0.0) and Days after a Liquidation (return 0.0). Reason: every rule and every null draw is then measured on the same calendar, so their Sharpe values are comparable; dropping FLAT Days would reward rules that are rarely active.
6. THE report module SHALL use simple returns as the engine produces them and SHALL NOT convert them to log returns.
7. THE `sharpe` function SHALL accept a 1D array (one series) or a 2D array (one series per row) and SHALL return a float or a 1D array. Row `j` of a 2D result SHALL equal the 1D result for that row exactly.
8. IF the series has fewer than 2 values, or contains a NaN or infinite value, THEN `sharpe` SHALL raise `ValueError`.
9. The choice of `ANNUALISATION_DAYS`, `ddof` and risk-free rate SHALL NOT change any p-value, Holm-adjusted p-value, status or detection limit expressed in %/day: all real and null values are scaled by the same constant and the %/day translation (Requirement 9.6) divides it back out. These constants only change the Sharpe values displayed.

### Requirement 3: Zero variance and dead accounts (pinned)

**User Story:** As the author of an always-FLAT rule (for example a SHORT-only rule in spot mode), I want a defined outcome instead of a division by zero, so that the report never prints NaN or infinity.

#### Acceptance Criteria

1. WHEN every value of a series is exactly equal to 0.0 (an always-FLAT run), THE `sharpe` function SHALL return exactly `0.0`. Reason: a run that never moves carries no evidence for or against a rule; 0.0 is the value of doing nothing, and it can never beat a null that also does nothing.
2. IF every value of a series is exactly equal to the same non-zero value, THEN `sharpe` SHALL raise `ValueError`. Reason: the engine cannot produce such a series (a position always pays an entry cost on its first Day); an infinite Sharpe must never be reported.
3. THE `sharpe` function SHALL never return NaN or an infinite value.
4. WHEN the real run is liquidated, THE report module SHALL compute its Sharpe on the full series as returned by the engine (the `−1` on the Liquidation Day and `0.0` afterwards), SHALL set the verdict's `liquidated` flag and Liquidation Day, and SHALL NOT drop, truncate or re-start the series.
5. WHEN a null draw is liquidated, THE report module SHALL keep its Sharpe in the Null unchanged and SHALL count it in `NullResult.n_liquidated` (a draw is counted when its return series contains the exact value `−1.0`).
6. WHEN the Code series is constant after the Spot mapping (all FLAT, all LONG or all SHORT), THE report module SHALL treat the Null as degenerate: every circular shift equals the original, so THE report module SHALL run no null draws, SHALL set `NullResult.method = "degenerate_constant"`, `n_null = 0`, `k = 0`, and SHALL report `p = (0 + 1) / (0 + 1) = 1.0` (Requirement 7.1). Reason: no shift can tell such a rule apart from itself, so the test has no power; `p = 1` says so.
7. THE verdict of a Test with a constant Code series SHALL carry the flag `untestable = True` and the reason `"constant_positions"`.

### Requirement 4: Chance null for a state-window rule (pinned)

**User Story:** As a skeptic, I want the fake astrologers to look like the real one (same window lengths, same clustering, same number of trading days) and differ only in when the windows fall, so that a rule cannot beat Chance just because its positions come in blocks.

#### Acceptance Criteria

1. THE report module SHALL build the Null of a state-window rule from circular shifts of the rule's Code series (`method = "circular_shift"`), and SHALL NOT use i.i.d. permutations of single Days. Reasons:
   - The Astrologer rules hold positions in multi-day windows (lunar half-cycles of about 15 Days, Mercury retrograde about 22 Days, eclipse windows of 7 Days). Daily crypto returns have volatility clustering and regimes (for example the 2020–2021 rise and the 2022 fall). A block of `n` consecutive Days has a much more variable mean return than `n` scattered Days, so an i.i.d. shuffle produces a null that is too narrow, and a rule whose windows happen to fall in one regime would look significant too often (a false "alive").
   - A circular shift keeps the number of active Days, the LONG and SHORT Day counts, the window lengths, the gaps between windows and the number of position changes (up to one window split or joined at the wrap point), and moves only the calendar alignment. That alignment is exactly what the astrological claim is about.
   - With `T = 1461` there are 1460 non-zero offsets, enough to draw 1000 distinct ones without replacement (Requirement 5).
2. THE report module SHALL build every null Code series only from the real Code series and an offset. It SHALL NOT read any price, return or funding value to choose, filter or order offsets. Reason: no market information may enter the construction of the null.
3. THE report module SHALL shift the Code series of the Period being tested only, and SHALL NOT bring in positions from another Period.
4. THE report module SHALL run every null Code series through `engine.returns_fast` with the same `MarketArrays` and `EngineConfig` as the real run, so that costs, funding and liquidation act on the null exactly as on the real rule.
5. THE report module SHALL compute the Real Sharpe and every null Sharpe with the same `sharpe` function.
6. THE circular shift SHALL preserve the number of non-FLAT values, of LONG values and of SHORT values of the full Code series exactly.
7. Positions of a state-window rule depend only on the sky, which is known in advance from the ephemeris; moving them in time carries no price information. THE report module SHALL therefore not treat a shift that places a later sky state on an earlier Day as look-ahead. This reasoning does not hold for the Machine, whose positions depend on prices through training (Requirement 14.2).

### Requirement 5: Admissible offsets and sample size (pinned)

**User Story:** As a skeptic, I want near-copies of the real rule kept out of the null, so that the null asks "does this calendar alignment beat other alignments?" and not "does the rule beat itself?".

#### Acceptance Criteria

1. THE report module SHALL admit an offset `k` only if `MIN_SHIFT_DAYS <= k <= T − MIN_SHIFT_DAYS`, with `MIN_SHIFT_DAYS = 30`. Reason: a shift of a few Days overlaps most windows with the original and shares the same short-horizon return autocorrelation, so its Sharpe is close to the real one and the null would partly contain the rule itself. 30 Days is longer than the typical window of every pre-registered rule and about one synodic month.
2. THE report module SHALL also exclude every offset `k` whose shifted Code series has a circular Pearson correlation with the original above `MAX_SHIFT_CORRELATION = 0.5`: `ρ(k) = (T × Σ_t d_t d_{(t−k) mod T} − (Σ d)²) / (T × Σ d² − (Σ d)²)`. Reason: the lunar rule repeats every 29.53 Days and the Mercury rule about every 116 Days. A shift close to a multiple of the period is nearly the same rule. About 7% of all shifts lie within one Day of a lunar multiple; if they stayed in, a real lunar effect would lift those null values as well, and the rule could not reach the bar of Requirement 9.4 (`k <= 3` of 1000 for `m = 12`) even if the effect were large. Only positive similarity is excluded: near-inverse shifts are kept, because excluding `|ρ| > 0.5` would remove about half of the lunar rule's offsets and leave fewer than 1000. At `ρ = 0.5` a two-state ±1 rule with balanced LONG and SHORT Days agrees with its shift on 75% of Days. For a square wave of period 29.53 Days the autocorrelation is triangular, so about 25% of offsets have `ρ > 0.5`, which leaves an estimated 1050 admissible offsets for the lunar rule on the Development period. This estimate is close to 1000; the exhaustive branch (5.5) covers the case where it falls short. The count is checked from positions only in tasks.md, never from returns.
3. THE report module SHALL evaluate the inequality `ρ(k) > MAX_SHIFT_CORRELATION` in exact integer arithmetic (`2 × (T × S_k − s²) > T × Q − s²`, with `s = Σ d`, `Q = Σ d²`, `S_k = Σ_t d_t d_{(t−k) mod T}`), so that rounding cannot change which offsets are admitted.
4. WHEN there are at least `N_NULL` admissible offsets, THE report module SHALL draw exactly `N_NULL` distinct offsets without replacement, with `rng.choice(admissible, size=N_NULL, replace=False)` on the ascending array of admissible offsets and the Generator of Requirement 6, and SHALL keep them in drawn order.
5. WHEN there are fewer than `N_NULL` admissible offsets but at least one, THE report module SHALL use every admissible offset exactly once, in ascending order (`method = "circular_shift_exhaustive"`), SHALL set `n_null` to their number, and SHALL record a warning in the verdict. It SHALL NOT draw with replacement. Reason: duplicated offsets would add no information and would make the p-value look more precise than it is.
6. IF a non-constant Code series has no admissible offset, THEN THE report module SHALL raise `ValueError` naming the Test key.
7. THE report module SHALL record `MIN_SHIFT_DAYS`, `MAX_SHIFT_CORRELATION`, the number of admissible offsets and the drawn offsets in `NullResult`.

### Requirement 6: Seeds and determinism (pinned)

**User Story:** As a maintainer, I want each test's null to be reproducible on its own, so that adding, removing or reordering tests never changes another test's null.

#### Acceptance Criteria

1. THE report module SHALL derive the random Generator of a Test only from `REPORT_BASE_SEED = 20261201` and the Test key: `words` = the first 16 bytes of `sha256(test_key.encode("utf-8"))` read as four big-endian unsigned 32-bit integers, `numpy.random.default_rng(numpy.random.SeedSequence([REPORT_BASE_SEED, *words]))`. Reason: the seed is a fixed date (the pre-registration date), and the hash makes each Test's stream independent of every other Test and of run order.
2. THE report module SHALL NOT use Python's built-in `hash`, global random state (`numpy.random.seed`, `random`), the clock, the process id or the environment for any random choice.
3. THE Generator of one Test SHALL be used for that Test's offset draw only and SHALL NOT be shared between Tests.
4. FOR ANY Test, the Null SHALL depend only on the Test key, the Code series, the market arrays and the config, and SHALL NOT depend on which other Tests are evaluated, in which order, or in which process.
5. THE dev report SHALL record the `numpy` version used. Reason: NumPy does not promise identical `Generator.choice` streams across versions; the version is pinned by `uv.lock`, and recording it lets a reader explain a difference.

### Requirement 7: p-value (pinned)

**User Story:** As a reader of a death certificate, I want the p-value defined so that ties and tiny nulls can never make a rule look better than it is.

#### Acceptance Criteria

1. THE report module SHALL compute the one-sided p-value as `p = (k + 1) / (n_null + 1)`, where `k` is the number of null Sharpe values `>=` the Real Sharpe. Ties count against the rule. Reason: the "+1" counts the real rule as one member of its own null, so `p` is never 0 and is a valid p-value under the null.
2. THE report module SHALL compare Sharpe values with exact floating-point `>=`, without a tolerance.
3. THE `p_value` function SHALL return a value in `[1 / (n_null + 1), 1]`.
4. THE report module SHALL store `k` and `n_null` as integers alongside `p`, so that `p` can be recomputed exactly.
5. THE report module SHALL report `beats = n_null − k` (the number of null values strictly below the Real Sharpe) and `rank_pct = 100 × beats / n_null` (or `None` when `n_null = 0`), for the "where does the oracle sit inside Chance" text.
6. The p-value is one-sided (the rule must beat Chance). A rule that does worse than Chance gets a p-value near 1, not a small "significant in the wrong direction" p-value.

### Requirement 8: Holm correction and the Family

**User Story:** As a skeptic, I want the correction for testing many rules defined over an explicit, pre-registered list, so that the family cannot be chosen after the results are known.

#### Acceptance Criteria

1. THE `holm(p_values: Mapping[str, tuple[int, int]], alpha=ALPHA) -> dict[str, HolmResult]` function SHALL take, for every Test key of the Family, its `(k, n_null)` pair, and SHALL return for each the Holm-adjusted p-value and a pass flag.
2. THE `holm` function SHALL sort the Tests by raw p ascending (ties broken by Test key ascending), compute `p_adj_(i) = min(1, max_{j <= i} (m − j + 1) × p_(j))`, and set `passes = p_adj < alpha` (strict, as in the brief's "p < 0.05").
3. THE `holm` function SHALL compute each product `(m − j + 1) × (k + 1) / (n_null + 1)` from integers (`fractions.Fraction`) and convert to float only for output, so that rounding cannot move a value across `alpha`.
4. THE report module SHALL define `DEFAULT_FAMILY` as an ordered tuple of Test keys and SHALL set `DEFAULT_FAMILY_PENDING_OWNER = True` until the owner confirms it (see "Open questions for the owner"). The proposed default is 12 Tests:
   - the 5 pre-registered Astrologer rules × `BTCUSDT`, `ETHUSDT` × `futures` at leverage 1, period `dev`, question `direction` (10 Tests);
   - `machine|machine|BTCUSDT|futures|1|dev|direction` and `machine|machine|ETHUSDT|futures|1|dev|direction` (2 reserved Tests).
   Reason: futures at 1x is the only mode that holds both the LONG and the SHORT windows the rules were written with; in spot mode three of the five rules are SHORT-only and become all-FLAT (untestable, Requirement 3.6), and including them would only make the correction stricter. The Machine Tests are reserved now so that the family size does not change after Astrologer results exist.
5. WHILE a Family member has no result yet (for example the Machine before it is built), THE `apply_family` function SHALL enter it with `p = 1` (`k = n_null = 0`), mark the family as incomplete (`family_complete = False`) and list the pending keys. Reason: Holm is monotone, so a placeholder `p = 1` gives adjusted p-values that are upper bounds of the final ones; a `dev_pass` with placeholders stays a pass when the real values arrive.
6. IF the Family has more than 50 Tests, or contains duplicate keys, THEN `holm` and `apply_family` SHALL raise `ValueError`. Reason: with `N = 1000` the smallest p is `1/1001`, and `m × 1/1001 < 0.05` requires `m <= 50`.
7. THE report module SHALL mark a Test whose key is not in the Family as `in_family = False`, give it `p_holm = None`, and give it the status `descriptive` (Requirement 11.4). Spot-mode Tests and act-5 menu rules are of this kind.
8. THE report module SHALL record the Family (keys in order), `m`, `alpha`, `family_complete` and `pending_owner` in the dev report.

### Requirement 9: Detection limits (pinned)

**User Story:** As a reader, I want every verdict to state the smallest effect the test could have seen, so that "no evidence" is never mistaken for "no effect".

#### Acceptance Criteria

1. THE report module SHALL compute, for every Test, the **analytic detection limit** `mde_analytic = POWER_Z × σ_asset / sqrt(n_active)` as a fraction per active Day, with `POWER_Z = 2.8`. Reason: this is the brief's formula, `2.8 ≈ z_{0.975} + z_{0.80} = 1.96 + 0.84` (two-sided 5%, 80% power) for the mean daily return over `n_active` Days.
2. THE report module SHALL take `σ_asset` as the sample s.d. (`ddof = 1`) of close-to-close simple returns `C_i / C_{i−1} − 1`, `i = 1 .. T − 1`, of the same asset and Period. Reason: the engine marks positions at the close, so these are the daily returns a held position experiences. The brief's figures (BTC 3.63%, ETH 4.74%) were measured on log returns and will differ slightly.
3. WHEN `n_active = 0`, THE report module SHALL set `mde_analytic = None`.
4. THE report module SHALL compute, for every Test with `n_null >= 1`, the **permutation threshold Sharpe** `S_star` as the smallest Real Sharpe that would pass Holm whatever the other Tests show: it needs `m × (k + 1) / (n_null + 1) < α`, so `k_max = ceil(α × (n_null + 1) / m) − 2`, and `S_star` is the `(k_max + 1)`-th largest null Sharpe value; the Real Sharpe must be strictly greater than `S_star`. Reason: `m × p < α` is sufficient for Holm (the adjusted p of a Test is at most `m` times its raw p), so `S_star` is a bar that does not depend on other rules' results. It is the order-statistic form of the null's `1 − α/m` quantile, with no interpolation. `m` is the size of the Default family for every Test, in or out of the Family, so that all certificates use the same bar.
5. WHEN `k_max < 0` (the bar cannot be met with this `n_null` and `m`), THE report module SHALL set `S_star = None` and the reason `"null_too_small"`.
6. THE report module SHALL translate `S_star` into a **permutation detection limit** per active Day: `mde_perm = (S_star − median(null)) × sd(r_real) / sqrt(ANNUALISATION_DAYS) × (T − 1) / n_active`, where `sd(r_real)` is the `ddof = 1` s.d. of the real run's `T − 1` Daily returns. Reason: a Sharpe difference `ΔS` corresponds to a mean daily return difference `ΔS × sd / sqrt(365)` over all `T − 1` Days; an effect that only acts on active Days must be `(T − 1) / n_active` times larger per active Day. The null median is the baseline because the null is centred on what a rule with these windows earns by chance (costs and market drift included), not on 0. This assumes the added effect does not change `sd(r_real)`; it is an approximation and is labelled as one.
7. WHEN `n_active = 0`, `sd(r_real) = 0`, or `S_star` is `None`, THE report module SHALL set `mde_perm = None` with a reason.
8. THE report module SHALL report both limits as fractions and as percent per Day, and SHALL set `headline = "permutation"` when `mde_perm` is not None, else `"analytic"` when `mde_analytic` is not None, else `None`. The death certificate uses the headline value.
9. THE report module SHALL report `k_max`, `S_star`, `m`, `n_active` and `σ_asset` so that each limit can be recomputed from the verdict.

### Requirement 10: Descriptive metrics and the buy-and-hold reference

**User Story:** As a viewer, I want a few familiar numbers next to the verdict, so that I can see what the rule did, without those numbers changing the verdict.

#### Acceptance Criteria

1. THE report module SHALL report for the real run: `sharpe`, `mean_daily_return`, `sd_daily_return` (`ddof = 1`), `total_return = E_{T−1} / E_0 − 1`, `max_drawdown = max_i (1 − E_i / max_{j <= i} E_j)` (0 when equity never falls), `n_days = T − 1`, `n_active`, `n_long_days`, `n_short_days`, `trade_count` (rows of `EngineResult.trades`), `liquidated` and `liquidation_day_utc`.
2. THE report module SHALL compute a buy-and-hold reference per asset, mode and Period: an all-LONG Positions frame run through the same engine and config at 1x, reporting its `sharpe` and `total_return`. Reason: same costs and, in futures mode, the same funding as the rule, so the comparison is like for like.
3. THE buy-and-hold reference SHALL be labelled `reference_only` and SHALL NOT enter any p-value, Holm correction, status or `alive` decision.
4. THE report module SHALL report the Null summary: `n_null`, `n_admissible`, `method`, `median`, `mean`, `sd` (`ddof = 1`, `None` when `n_null < 2`), the `NULL_QUANTILES` computed with `numpy.quantile(..., method="linear")`, `n_liquidated`, the drawn offsets, and the `n_null` Sharpe values in drawn order.

### Requirement 11: The Verdict and its status

**User Story:** As the seance and export author, I want one record per oracle, rule, asset and mode with every number a death certificate needs, so that the words can never disagree with the numbers.

#### Acceptance Criteria

1. THE `Verdict` dataclass SHALL hold: `test_key`, `oracle`, `rule_id`, `asset`, `mode`, `leverage`, `period`, `question`, `dev` (the metrics of Requirement 10.1), `null` (`NullResult`), `p`, `k`, `n_null`, `beats`, `rank_pct`, `in_family`, `p_holm`, `holm_pass`, `detection` (`DetectionLimits`), `buy_and_hold` (Requirement 10.2), `untestable`, `warnings` (tuple of str), `status`, `test_period` and `alive`.
2. `Verdict.to_dict()` SHALL return a JSON-serialisable dict: `json.dumps(v.to_dict(), allow_nan=False, sort_keys=True)` SHALL succeed, timestamps SHALL be ISO-8601 strings ending in `Z`, and no value SHALL be NaN or infinite (missing values are `None`).
3. WHILE the Test period has not been evaluated, THE `test_period` field SHALL be exactly `{"status": "sealed"}` and `alive` SHALL be `None`.
4. THE `status` field SHALL be:
   - `dev_pass` WHEN the Test is in the Family and `p_holm < ALPHA`;
   - `dev_fail` WHEN the Test is in the Family and `p_holm >= ALPHA` (including untestable Tests);
   - `descriptive` WHEN the Test is not in the Family.
5. THE report module SHALL NOT compute or store `alive` from Development-period data alone. `alive` is set only by the final evaluation (Requirement 12.5).
6. THE verdict SHALL hold numbers only. It SHALL NOT contain verdict text, séance text or the words "alive" or "cause of death" as values; the `seance` module generates text from these fields.

### Requirement 12: Periods and the Seal

**User Story:** As the owner of the pre-registration, I want every report in this spec to run on the Development period only, so that the Test period stays unseen until the single final evaluation.

#### Acceptance Criteria

1. THE `build_dev_report(inputs: DevInputs) -> DevReport` function SHALL accept only Development-period data: IF any OHLCV, funding or Positions frame in `inputs` has an index that differs from the consecutive Days `[market.DEV_START, market.DEV_END)`, THEN it SHALL raise `ValueError` naming the asset or rule and the first offending Day. It SHALL have no parameter that selects another Period.
2. THE `dev-report` CLI subcommand SHALL load data only for `[market.DEV_START, market.DEV_END)` and SHALL never call a market loader with `unseal_test=True`.
3. THE functions of the report module (`sharpe`, `p_value`, `holm`, `admissible_offsets`, `null_offsets`, `shift_codes`, `circular_shift_null`, `detection_limits`, `evaluate_rule`, `alive`) SHALL be Period-agnostic and SHALL read no files; they operate on the arrays and frames they are given.
4. ANY future code path that loads Test-period data SHALL go through the market Seal with an explicit `unseal_test=True` written at the call site, SHALL be a separate function and CLI subcommand that is not part of this spec, and SHALL NOT be called by any test or by the default CLI.
5. THE final evaluation statistics are pinned now: for every Family member that is `dev_pass`, the Test-period Sharpe at 1x SHALL be compared with the median of a Test-period Null built by the same method (Requirements 4 to 6, Period `test`, so a different Test key and seed); `alive(dev_pass, test_sharpe, test_null_median)` SHALL return `True` only when `dev_pass` is `True` and `test_sharpe > test_null_median` (strict). Every other Test is "cause of death: chance". The `alive` function itself is pure and is unit-tested on synthetic numbers only.
6. With `T = 1035` Test-period Days, at most 976 offsets meet Requirement 5.1 (and fewer after Requirement 5.2), so the Test-period Null will use the exhaustive branch (Requirement 5.5). This is stated now so that it is not a surprise later. The median does not need a large `n_null` the way a tail p-value does.
7. THE test suite SHALL NOT load, compute, print or inspect any Test-period value.

### Requirement 13: The dev-report CLI

**User Story:** As the owner, I want one command that writes the development-period report for the pre-registered rules, so that the result is produced the same way every time.

#### Acceptance Criteria

1. THE CLI SHALL expose `python -m astral_autopsy dev-report --out <file.json>` with an optional `--data-root <dir>` (default: the market module's Data root resolution) and an optional `--rules <file>` (default `rules/astrologer.yaml`).
2. WHEN run, THE `dev-report` subcommand SHALL load the Development-period OHLCV and daily funding for `BTCUSDT` and `ETHUSDT` through the market module, load the ephemeris through `sky_ephemeris`, detect sky events, build each rule's Positions frame through the rules module, pass them to `build_dev_report` as a `DevInputs`, and write the `DevReport.to_dict()` JSON to `--out`. It SHALL compute the verdicts for every rule in the rules file × `BTCUSDT`, `ETHUSDT` × `spot` and `futures` at leverage 1 (20 Tests for the pre-registered file) and apply the Default family.
3. THE `dev-report` subcommand SHALL have no option for `N`, seeds, offsets range, family, Period, leverage or `unseal_test`. Reason: the pinned values are not command-line choices.
4. THE output file SHALL be byte-identical between two runs on the same inputs in the same environment: `json.dumps(..., sort_keys=True, indent=2, allow_nan=False)`, a trailing newline, no wall-clock time, no host name and no absolute path.
5. THE output SHALL contain a `meta` block with: the disclaimer text, the pinned constants of Requirement 1.3, the engine costs, the Family and its status, the rules file path relative to the repository and its sha256, the Period bounds, and the `numpy`, `pandas` and package versions.
6. THE `dev-report` subcommand SHALL NOT write into `web/data/` by default and SHALL refuse an `--out` path inside `data/sample/` or `.kiro/`.
7. IF the Cache is missing or a market loader raises, THEN THE `dev-report` subcommand SHALL exit with a non-zero status and the loader's message, and SHALL write no partial file.
8. THE `dev-report` subcommand SHALL log progress at INFO level to stderr and SHALL print no result value to stdout.

### Requirement 14: Extension points

**User Story:** As the author of the Machine and conviction specs, I want the report built so that new nulls plug in without changing the p-value, Holm or verdict code.

#### Acceptance Criteria

1. THE `evaluate_rule` function SHALL take the null as a strategy: a callable `null_fn(codes, market, cfg, test_key) -> NullResult`, defaulting to `circular_shift_null`. `p_value`, `holm`, `detection_limits` and the `Verdict` SHALL depend only on `NullResult`, not on how it was built.
2. THE Machine's null (1000 label-shuffled walk-forward retrainings) and the conviction null (directions kept, strength levels shuffled across Days) SHALL be added in later specs as new `null_fn` implementations with `method` values `label_shuffle` and `strength_shuffle`. They SHALL use the seed derivation of Requirement 6 with `question` set to `direction` or `conviction`. The Machine's null must not reuse the argument of Requirement 4.7, because its positions depend on prices.
3. THE `Verdict.question` field SHALL accept `direction` and `conviction`; this spec only produces `direction`.
4. THE act-5 menu rules SHALL be evaluated with the same `evaluate_rule` and SHALL be `descriptive` (not in the Family).
5. THE `null_equity_curves(market, codes, cfg, offsets) -> numpy.ndarray` function SHALL return the equity curves (`initial_equity × cumprod(1 + r)`, with the first Day at `initial_equity`) of the given offsets, so that `export` can draw the Chance cloud from the first `CLOUD_SAMPLE_SIZE` offsets in drawn order without storing all curves.

### Requirement 15: Purity and module boundaries

**User Story:** As a maintainer, I want the statistics free of I/O and side effects, so that the report is reproducible and cannot trade or call out.

#### Acceptance Criteria

1. THE report module SHALL NOT perform file or network I/O, read the clock or the environment, print, log above DEBUG, or use global random state. All loading happens in the CLI (Requirement 13.2), as the structure steering requires for core modules.
2. THE `build_dev_report` function SHALL take every input as an argument (`DevInputs`: per asset the OHLCV frame and the daily funding frame; per rule and asset the Positions frame; the rules file path and sha256 as strings) and SHALL return a `DevReport`; it SHALL NOT write files (the CLI writes the output).
3. THE report module SHALL import only the standard library, `numpy`, `pandas`, `engine`, and `market` (for the Period constants only). It SHALL NOT import `sky_ephemeris`, `sky`, `rules`, `seance`, `export` or `cli`; it consumes Positions frames by schema. It SHALL import `machine` only in a later spec.
4. THE report module SHALL add no dependency and SHALL NOT import `scipy` or `statsmodels`.
5. THE report module SHALL contain no API keys, secrets, exchange clients, or exchange order, trade or account endpoints.

### Requirement 16: Performance

**User Story:** As the owner, I want the full development report to finish quickly, so that rebuilding it is routine.

#### Acceptance Criteria

1. WHEN the `dev-report` subcommand runs for the 5 pre-registered rules × 2 assets × 2 modes × `N_NULL = 1000` on a typical developer laptop with the Cache and `de421.bsp` present, it SHALL finish in under 2 minutes, including sky detection, market loading and all engine runs. `build_dev_report` alone SHALL take under 60 seconds.
2. THE report module SHALL evaluate the null of one Test with one batched `engine.returns_fast` call (or chunks of it) and SHALL NOT call `engine.run` per null draw.
3. THE report module SHALL compute `S_k` for all offsets of one Code series without a Python loop over Days (design.md, "Admissible offsets").

### Requirement 17: Correctness properties

**User Story:** As a maintainer, I want the statistical invariants stated as "for any input" rules, so that they become Hypothesis property tests on synthetic data.

Every criterion below quantifies over synthetic inputs: return series of length 2 to 400 with values in `(−0.5, 0.5)`, null arrays of length 1 to 2000, Code series of length 61 to 400 over `{−1, 0, 1}` built from runs, families of 1 to 50 Tests, and synthetic candles valid for the engine.

#### Acceptance Criteria

1. **p in range.** FOR ANY null array and Real Sharpe, `1/(n_null + 1) <= p <= 1`.
2. **p monotone.** FOR ANY fixed null array, if `S1 <= S2` then `p(S1) >= p(S2)`.
3. **Ties count against the rule.** FOR ANY null array, setting the Real Sharpe equal to a null value counts that value in `k`.
4. **Holm bounds.** FOR ANY family, every `p_holm >= p` of the same Test, and `p_holm <= 1`.
5. **Holm monotone in rank.** FOR ANY family, sorting the Tests by raw p gives non-decreasing `p_holm`.
6. **Holm monotone in other tests.** FOR ANY family and ANY Test, lowering another Test's p never raises this Test's `p_holm`.
7. **Holm order-independent.** FOR ANY family, permuting the input mapping's order gives the same result.
8. **Holm hand example.** The example in design.md SHALL hold exactly.
9. **Holm equals the step-down rule.** FOR ANY family, `passes` SHALL equal the classic step-down procedure evaluated with exact fractions: walk the Tests in sorted order, reject while `(m − i + 1) × p_(i) < α`, and stop at the first failure.
10. **Determinism.** FOR ANY Test key and Code series, two calls of `null_offsets` (and of `circular_shift_null` on the same market) SHALL return identical offsets and identical Sharpe values, in the same process and in a fresh process.
11. **Independence from the family.** FOR ANY two sets of Tests that both contain Test key `K`, the Null of `K` SHALL be identical whichever other Tests are evaluated and in which order.
12. **Different keys, different streams.** FOR ANY two different Test keys with the same Code series of at least 400 Days, the drawn offset sequences SHALL differ.
13. **Scale invariance.** FOR ANY non-constant series and ANY `c` in `[1e-3, 1e3]`, `sharpe(c × r)` SHALL equal `sharpe(r)` to within `1e-9` relative.
14. **Batch equals single.** FOR ANY 2D array, row `j` of `sharpe(array)` SHALL equal `sharpe(array[j])` exactly.
15. **All FLAT.** FOR ANY length, `sharpe(zeros)` SHALL be `0.0`; FOR ANY synthetic market, an all-FLAT Positions frame SHALL give Real Sharpe `0.0`, a `degenerate_constant` null and `p = 1.0`.
16. **Shift preserves counts.** FOR ANY Code series and ANY offset, the shifted series SHALL have exactly the same number of `+1`, `0` and `−1` values.
17. **Shift is a rotation.** FOR ANY Code series and offsets `a`, `b`, shifting by `a` then `b` SHALL equal shifting by `(a + b) mod T`, and shifting by `T` SHALL return the original.
18. **Admissible offsets.** FOR ANY Code series, every admissible offset SHALL satisfy Requirement 5.1 and 5.2 (checked against a float reference of `ρ(k)` with a margin of `1e-9`), and every drawn offset SHALL be admissible and distinct.
19. **Null never reads prices.** FOR ANY Code series and Test key, `null_offsets` SHALL return the same offsets for any two synthetic markets (it takes no market argument; the property is checked through `circular_shift_null` too).
20. **Detection limits.** FOR ANY inputs, `mde_analytic` SHALL scale as `1/sqrt(n_active)` and linearly in `σ_asset`, and `mde_perm` SHALL be unchanged when `ANNUALISATION_DAYS` is replaced by 252 in the computation (Requirement 2.9).
21. **JSON round trip.** FOR ANY verdict built from synthetic data, `json.loads(json.dumps(v.to_dict(), allow_nan=False))` SHALL equal `v.to_dict()`.

### Requirement 18: Hand-computed examples

**User Story:** As a reviewer, I want small cases worked out by hand, so that the statistics are checked against arithmetic a person can follow.

#### Acceptance Criteria

1. THE test suite SHALL check the worked examples in design.md: (A) a Sharpe of four returns; (B) a p-value with ties; (C) a Holm correction of four Tests; (D) a circular shift; (E) the `k_max` table for `n_null = 1000`; (F) both detection limits; (G) a liquidated and an always-FLAT run.
2. THE expected values SHALL be computed from the closed-form expressions with `fractions.Fraction` (or exact integers) and compared with the float output to within `1e-12` relative.

### Requirement 19: Calibration against reality

**User Story:** As a skeptic, I want evidence that the null is calibrated, so that "p < 0.05" means roughly a 5% false-positive rate when there is no effect, and that the choice of circular shifts over i.i.d. shuffles is backed by a check, not only by an argument.

#### Acceptance Criteria

1. THE test suite SHALL include a calibration test on synthetic data with no effect (random state-window rules independent of i.i.d. returns): over at least 400 seeded rules, the share with `p < 0.05` under the circular-shift null SHALL lie in `[0.02, 0.09]`.
2. THE test suite SHALL include a regime test on synthetic returns with volatility clustering and a drift regime (seeded), with random multi-day state-window rules independent of the returns, showing that the false-positive rate of an i.i.d.-permutation null is higher than that of the circular-shift null.
3. These tests SHALL use a simplified return model (position × asset return, no engine) so that they stay within the test budget, and SHALL be deterministic (fixed seeds).

### Requirement 20: Test budget

**User Story:** As a maintainer, I want the report tests fast, so that the pytest hook on every `.py` save stays usable.

#### Acceptance Criteria

1. WHEN `tests/test_report.py` runs on a typical developer laptop, the unit tests SHALL finish in under 60 seconds in total, including the calibration tests.
2. THE test suite SHALL run Hypothesis property tests with at most 100 examples each, and `deadline=None` where the engine is called.
3. THE unit tests SHALL use synthetic data and `data/sample/` only, SHALL accept a smaller `n_null` where a test needs it (the pinned `N_NULL` is used by `build_dev_report` and the CLI), and SHALL NOT need `data/cache/` or `de421.bsp`.
4. WHERE `data/cache/` and `de421.bsp` exist, ONE integration test marked `@pytest.mark.integration` SHALL run `dev-report` into a temporary file and check structure only: 20 verdicts, the Family, `test_period == {"status": "sealed"}` everywhere, `alive is None` everywhere, every `n_null` and `n_admissible` reported, and runtime under 2 minutes. It SHALL NOT print or assert any Sharpe, p-value or detection-limit value. WHERE they do not exist, it SHALL be skipped with an explicit reason; it SHALL NOT be skipped when they exist.
5. THE integration test SHALL NOT count toward the 60-second budget.

## Resolved decisions

Each choice is fixed here before any result. None was chosen by looking at a Sharpe ratio, a p-value or a null distribution.

1. **365, `ddof = 1`, risk-free 0** (Requirement 2). Crypto trades every day; these constants do not affect p-values or statuses (Requirement 2.9).
2. **Zero variance → Sharpe 0, degenerate null → p = 1** (Requirement 3). An always-FLAT or always-same-position rule cannot be distinguished from its shifts; the report says so instead of inventing a number.
3. **Circular shifts, not i.i.d. permutations** (Requirement 4). Keeps window structure; i.i.d. shuffles make the null too narrow under clustering and regimes. Checked by Requirement 19.2.
4. **Admissible offsets: at least 30 Days from 0 and correlation with the original at most 0.5** (Requirement 5). Keeps near-copies, including period multiples of the lunar and Mercury cycles, out of the null.
5. **Without replacement; exhaustive when fewer than 1000 offsets** (Requirement 5.4, 5.5). Never duplicates an offset.
6. **Seed = SeedSequence(20261201, sha256(Test key))** (Requirement 6). Each Test reproducible on its own.
7. **p = (k + 1)/(N + 1), ties against the rule** (Requirement 7).
8. **Holm with exact fractions, strict `<`, placeholders at p = 1** (Requirement 8).
9. **Two detection limits; the headline is the permutation one** (Requirement 9). It is matched to the actual test; the analytic one follows the brief.
10. **Buy-and-hold in the same mode** (Requirement 10.2), reference only.

## Open questions for the owner

1. **The Family — RESOLVED 2026-12-01: the owner confirmed option (a), m = 12, before any development-period result was computed; `DEFAULT_FAMILY_PENDING_OWNER = False`.** Options that were offered:
   - (a) proposed: 5 Astrologer rules × 2 assets × futures 1x + 2 reserved Machine Tests = 12; spot reported as `descriptive`;
   - (b) 5 × 2 × {spot, futures} = 20 + 2 Machine = 22, of which 6 spot Tests are all-FLAT and untestable;
   - (c) (b) without the 6 untestable spot Tests = 14 + 2 = 16.
   All stay within 50. With `m = 12` a Test passes for sure when its Real Sharpe beats all but at most 3 of the 1000 null values. Please confirm before any dev report is run, because the Family must be fixed before results.
2. **Conviction tests: same family or a separate one?** The brief says "same Holm correction". This spec reads that as the same procedure on a separate conviction family, defined in the conviction spec before its results. The alternative is one combined family (for example 12 direction + 12 conviction = 24). Please choose.
3. **Admissible-offset rule.** `MIN_SHIFT_DAYS = 30` and `MAX_SHIFT_CORRELATION = 0.5` go beyond plain shifts. They exist because the lunar and Mercury rules are periodic (Requirement 5.2). Please confirm, or choose plain shifts with only the 30-day exclusion and accept that the lunar rule then cannot pass.
4. **Test-period null size.** The Test period has 1035 Days, so its null will be exhaustive with fewer than 1000 offsets (Requirement 12.6). Confirm that this is acceptable for the "above the median" condition, which tech.md otherwise ties to N = 1000.
5. **Buy-and-hold in futures mode.** Proposed: all-LONG in the same mode, paying funding. Alternative: always show spot buy-and-hold.
6. **Rules interface.** There is no `rules` spec yet. The `dev-report` CLI assumes the rules module will provide, for a loaded rule and a Day index, a Positions frame in the paper-engine schema with the state already correct on the first Day (warm-up handled by `rules`). The exact function name is fixed when the `rules` spec exists; this spec calls it `rules.positions_frame(rule, events, index)`. The report module itself only consumes the frame by schema.
7. **Analytic detection limit.** The brief's formula is a one-sample, two-sided test that ignores serial dependence and uses no comparison group. It is kept as written and shown next to the permutation limit, which is matched to the actual one-sided, Holm-corrected test. Confirm that the death certificate's headline should be the permutation limit.

## Final evaluation (implemented 2026-12, not run)

The single final evaluation of Requirement 12.4 to 12.6 is `astral_autopsy.final` with the CLI subcommand `final`. It is documented for the owner in `docs/FINAL-RUN.md`. It is built and tested on synthetic data only. It has never been run on real data, and no test-period value exists.

1. **Gates before any market file**, in order: the owner flag `--i-am-the-owner-and-this-is-the-single-final-run`, typed in full; an ISO `--date` on or after 2026-11-01, never the clock; no `results/final-record.json` and no `results/final-*.json`; a clean git tree; the sha256 of `rules/astrologer.yaml` equal to the development report's `meta.rules_sha256`; the development report's `machine_source` equal to the committed `machine-dev` file and its sha256; a `dev_pass` or `dev_fail` status for each of the 12 family keys. A refusal writes nothing.
2. **The seal.** `final.load_test_market` is the only function in the package that passes `unseal_test=True` (Requirement 12.4). Only the `final` subcommand references it. `tests/test_final.py` checks both with the AST, and every test injects a synthetic loader.
3. **Statistics, exactly as pinned.** Each Test of the development report is evaluated with its `...|test|direction` key: 5 Astrologer rules and the Machine, × 2 assets × {futures, spot}, at 1x. The Astrologer's null is `circular_shift_null`, which takes the exhaustive branch on 1035 Days (12.6). The Machine's null is `label_shuffle_null(..., period_slice=...)`: the continued walk-forward of machine Requirement 12.1 and 12.2, with Sharpe values measured on the test-period Days only. For the 12 family members, `alive(dev_pass, test_sharpe, median(test null))` is applied (12.5). A family member whose test-period code series is constant has no null and so gets `alive = False`. Spot Tests are `descriptive` with `alive = None`. Nothing else is computed: no test-period p-value, Holm correction, detection limit, prophecy test or conviction test.
4. **Guard against drift.** The continued walk-forward must reproduce the committed `machine-dev` development-period codes day for day. Otherwise the run stops with exit 6 and writes nothing.
5. **Output.** `results/final-<date>.json` (`astral-autopsy/final`) and `results/final-record.json` (`astral-autopsy/final-record`: path and sha256 of the results file, git HEAD, rules, development report and `machine-dev` sha256, versions, date). Both are written with exclusive create. The record's own sha256 is printed for `rules/vigil.yaml` (vigil open question 6).
6. **Additive report change.** `label_shuffle_null` gained the keyword `period_slice` (default `None`, so every development output is unchanged). With a slice, it cuts each null draw's codes to the period, and its `details` gain `continued_walk_forward: true`.
7. **Leverage views (display addition, decided 2026-12 before any test-period number exists).** The site lets a viewer choose 2x or 3x. So that those views are not left sealed, every futures Test of the final file also holds `test.leverage_views["2"|"3"] = {equity, metrics, liquidation}`: engine runs of the same test-period positions at 2x and 3x. They are descriptive only: no statistic, no null, no p-value, never part of `alive` or any verdict, which stay at 1x. Each Test also records its 1x `liquidation`.
8. **Market files in the record.** The record lists every month file the run read (`market_files`: path relative to the data root and sha256). `load_test_market` hashes each file against its `.CHECKSUM` before the load (the loaders check each file again as they read it) and once more after it; the two lists must be equal. `run_final` refuses (exit 3) unless the list names exactly the expected month files for [2020-01-01, 2026-11-01), each with a sha256.
9. **The Astrologer's guard.** Like the Machine's drift guard, before any test-period market file is opened the run recomputes each Astrologer rule's development-period positions through the dev-report sky path (one sky context over the development Days) and requires their decision codes to equal, day for day, the committed `dev.rule_positions` of `web/data/runs/astrologer/<rule>/<asset>-futures.json` (both assets must agree). Otherwise exit 6, nothing written.
