# Requirements Document: machine

## Introduction

Astral Autopsy is an entertainment and educational project. It is **not financial advice**. There is no scientific evidence that astrology predicts returns. The literature reports small, contested lunar-phase and Mercury-retrograde effects in equities, usually explained by investor beliefs and not by causation, and crypto evidence is weak. The project is **paper trading only**: no exchange accounts, no API keys, no order endpoints. Shorts, leverage and funding are simulated from public historical data.

The machine feature is the second oracle. It turns the sky at each Decision instant into a fixed set of numeric features, learns a shallow decision tree that maps those features to the direction of the next open-to-open return, trains it walk-forward only, and prints the learned tree as readable astrology ("IF Mars is retrograde AND the Moon is waning → SHORT"). Its daily positions are a Positions frame with the same schema as an Astrologer rule, so the `engine` and the `report` treat it exactly like one. Its Chance null is 1000 label-rotated walk-forward retrainings. It answers one question: "Can a model that sees only the sky, and only the past, pick the direction of tomorrow's return better than the same model trained on scrambled history?"

**This document is a pre-registration.** It is written before any Machine has been trained, before any prediction, Sharpe ratio or null value exists, and before scikit-learn is installed. Every setting that could be tuned (model class, depth, leaf size, class weighting, feature list, walk-forward windows and cadence, the FLAT rule, the conviction mapping, the null construction and every seed) is fixed in "Pre-registered settings" below. A later change to any of them is a new analysis and must be reported as such.

All of this runs offline in the Python lab. Results reach the static site only through the exported JSON; the browser never trains, predicts or evaluates anything.

The feature provides:

- the Feature matrix: 20 sky-only features per Day, computed at the Decision instant (Requirement 3);
- the Label: the direction of the return from the Day-`t+1` open to the Day-`t+2` open, aligned with the engine fill (Requirement 4);
- the model: a depth-3 decision tree with pinned parameters (Requirement 5);
- monthly expanding-window walk-forward training with a pinned label-availability rule (Requirement 6);
- the prediction-to-position mapping and the conviction strength level (Requirement 7);
- the Machine's `Signal` (Requirement 8);
- the Horoscope: every leaf of every fitted tree as a readable rule that provably matches the model (Requirement 9);
- the label-rotation Chance null, as a `null_fn` for the report (Requirement 10);
- its place in the report's Holm family (Requirement 11);
- the frozen model for the single final evaluation (Requirement 12) and the in-sample display for act 3 (Requirement 13).

Out of scope:

- Any computation on the Test period. Requirement 12 pins how the final evaluation will treat the Machine; no code path of this spec runs it.
- The conviction question's null, family and the engine support for day-to-day leverage (a later `conviction` spec; see paper-engine "Open questions"). This spec only fixes and produces the Machine's strength level.
- Writing `web/data/` (the `export` spec) and narration text (the `seance` spec).
- Hyperparameter search, cross-validation, feature selection, or any other choice made by looking at a result.
- Any claim that the Machine, or the sky, predicts returns.

## Glossary

- **machine module**: The `astral_autopsy.machine` module (`src/astral_autopsy/machine.py`).
- **Day**, **OHLCV frame**, **Positions frame**, **Position code**, **Decision**, **Held position**, **Spot mapping**, **Daily return**: as defined in the paper-engine requirements. `O_i` is the open of Day `i`.
- **Signal**: The rules module's result type (rules Requirement 11). The Machine builds one with the same guarantees.
- **Period**: `dev` = Days 2020-01-01 to 2023-12-31 (`T = 1461`); `test` = Days 2024-01-01 to 2026-10-31 (1035 Days). Bounds from `market.DEV_START`, `DEV_END`, `TEST_START`, `TEST_END`.
- **Decision instant** `τ_t`: The close of Day `t`, 00:00:00 UTC of Day `t+1`, as in the rules spec. Every feature of row `t` is evaluated at `τ_t`.
- **Feature row** `x_t`: The 20 feature values of Day `t`, in the order of `FEATURE_NAMES`, as `float32`.
- **Feature matrix** `X`: The Feature rows of consecutive Days, a `pandas.DataFrame` indexed by `ts_utc` with columns `FEATURE_NAMES`.
- **Label** `y_t`: `1` ("up") if `O_{t+2} > O_{t+1}`, else `0` ("not up"). Defined for `t = 0 .. T − 3` of a Period; undefined (missing) for the last two Days.
- **Label time**: The Label `y_t` uses `O_{t+2}`, which is formed at 00:00 UTC of Day `t+2`, the same instant as `τ_{t+1}`.
- **Known label**: `y_t` is known at Decision instant `τ_s` only when `s >= t + 2` (Requirement 6.2). A price formed at `τ_s` is the fill price of the decision taken at `τ_s` and is not known to it.
- **Model month** `M`: A calendar month in which one fitted tree is used for every Decision. Its **first Day** is `m_M`.
- **Training window** of `M`: The rows `t` with Period start `<= t <= m_M − 2` (Requirement 6.3).
- **Refit**: One tree fitted on one Training window.
- **Leaf**: A terminal node of a fitted tree. Each Leaf has integer **leaf counts** `n1` (training rows with `y = 1`) and `n0` (`y = 0`).
- **Up probability** `p`: The class-balanced up share of a Leaf, `p = (n1 / N1) / (n1 / N1 + n0 / N0)`, where `N1`, `N0` are the class counts of the whole Training window (Requirement 5.4). It is what scikit-learn's `predict_proba` returns for `class_weight="balanced"`, computed here exactly.
- **Confidence** `q`: `max(p, 1 − p)`.
- **Strength**: The conviction level `0` (FLAT), `1`, `2` or `3` of a Decision (Requirement 7.4).
- **Learned rule**: One Leaf written as the conjunction of the conditions on its path, its position and its strength.
- **Horoscope**: The ordered list of Learned rules of one fitted tree.
- **Rotation**: A circular shift of the labels of one Training window, `y'_i = y_{(i − k) mod n}`, `numpy.roll(y, k)`.
- **Rotation numerator** `U`: An integer that fixes one null draw; the Rotation offset in a window of `n` rows is `k = (U × n) // ROTATION_DENOMINATOR`.
- **Null draw**: One complete walk-forward retraining with every Training window's labels rotated by the same Rotation numerator.
- **Test**, **Test key**, **Family**, **N**, **k** (null count), **NullResult**, **Verdict**: as defined in the report requirements.
- **In-sample model**: A tree fitted on every Development-period Label and evaluated on the same Days (act 3 only).
- **Final model**: The same tree as the In-sample model, used unchanged on the Test period at the final evaluation.

## Pre-registered settings

Fixed on the date of the commit that adds this file, before any training, prediction or result. None was chosen by looking at data. Reasons are in design.md ("Pre-registered settings: reasons").

| Setting | Value |
|---|---|
| Model class | `sklearn.tree.DecisionTreeClassifier` (primary; no logistic regression is fitted) |
| `criterion` | `"gini"` |
| `splitter` | `"best"` |
| `max_depth` | `3` (at most 8 Leaves, at most 3 conditions per rule) |
| `min_samples_leaf` | `60` |
| `min_samples_split` | `2` (scikit-learn default; inactive given `min_samples_leaf`) |
| `max_features` | `None` (all features) |
| `max_leaf_nodes` | `None` |
| `min_impurity_decrease` | `0.0` |
| `ccp_alpha` | `0.0` |
| `class_weight` | `"balanced"` |
| `random_state` | `MACHINE_TREE_SEED = 20261201` |
| Features | the 20 `FEATURE_NAMES` of Requirement 3.2, in that order, as `float32` |
| Feature instant | `τ_t` = 00:00:00 UTC of Day `t+1` |
| Retrograde test | sign of `wrap180(lon(τ + 1 h) − lon(τ − 1 h))`, negative = retrograde |
| Aspect pairs, orb | `sky.DEFAULT_PAIRS`; `sky.DEFAULT_ORB_DEG = 3.0`, inclusive (`<=`) |
| Label | `y_t = 1` if `O_{t+2} > O_{t+1}` else `0` (ties are `0`) |
| Known-label rule | the model used at `τ_s` is fitted only on rows `t <= s − 2` |
| Window | expanding, from the Period's first Day |
| Retrain cadence | once per calendar month; the model of month `M` is fitted on rows `t <= m_M − 2` |
| Minimum history | `MIN_TRAIN_ROWS = 365`; first Model month `2021-01` (Training window 2020-01-01 to 2020-12-30, 365 rows) |
| Before the first Model month | `FLAT` (Days 2020-01-01 to 2020-12-31) |
| Direction | `p > 1/2` → `LONG`; `p < 1/2` → `SHORT`; `p = 1/2` exactly → `FLAT`. No other FLAT band |
| Conviction (strength) | `q = max(p, 1 − p)`: `1/2 < q < 11/20` → 1; `11/20 <= q < 3/5` → 2; `q >= 3/5` → 3; `q = 1/2` → 0 (FLAT). Computed exactly with `fractions.Fraction` |
| Verdict leverage | 1x, mode `futures` for the Family; `spot` reported as descriptive |
| Chance null | `label_shuffle` with scheme `window_rotation`: `N_NULL = 1000` Null draws; each draw rotates every Training window's labels by `k = (U × n) // 1 000 000` |
| Rotation numerators | `U` drawn without replacement from `[ROTATION_U_MIN, ROTATION_U_MAX] = [82 192, 917 808]` (so `30 <= k <= n − 30` for every `n >= 365`) |
| Null seed | report Requirement 6: `SeedSequence([REPORT_BASE_SEED, *sha256(test_key)[:16]])`, one `rng.choice` call per Test |
| Family members | `machine|machine|BTCUSDT|futures|1|dev|direction`, `machine|machine|ETHUSDT|futures|1|dev|direction` (already reserved in the report's `DEFAULT_FAMILY`) |
| Test period | **Amended 2026-12-02 (owner):** the same monthly expanding walk-forward continues through the Test period with no tuning (known-label rule unchanged); no frozen single model. See Requirement 12 |
| In-sample | shown in act 3 only, labelled `in_sample`, never a Test, never in a verdict |

## Requirements

### Requirement 1: Public API and types

**User Story:** As the CLI and report author, I want a small typed API, so that I can build the Machine's positions and its null without knowing how the tree is trained.

#### Acceptance Criteria

1. THE machine module SHALL expose the type-hinted functions `sky_features`, `labels`, `refit_plan`, `fit_tree`, `walk_forward`, `to_signal`, `horoscope`, `render_rule`, `rotation_numerators`, `rotation_offset`, `rotate_window_labels`, `null_codes`, `final_model` and `in_sample`, with the signatures in design.md. THE report module SHALL gain one additive function, `label_shuffle_null` (Requirement 10.8), which imports `machine`, as the structure steering's dependency direction (`report` depends on `machine`) requires.
2. THE machine module SHALL define the frozen dataclasses `FittedTree`, `Condition`, `LearnedRule`, `RefitPlan`, `WalkForwardResult` and `InSampleResult` with the fields in design.md; `LearnedRule`, `WalkForwardResult` and `InSampleResult` SHALL have a `to_dict()` method that returns only `dict`, `list`, `str`, `int`, `float`, `bool` and `None` values.
3. THE machine module SHALL expose the constants of "Pre-registered settings" as module-level `UPPER_SNAKE` constants: `FEATURE_NAMES`, `FEATURE_DTYPE`, `TREE_PARAMS` (a read-only mapping), `MACHINE_TREE_SEED`, `MIN_TRAIN_ROWS`, `FIRST_MODEL_MONTH`, `LABEL_LAG_DAYS = 2`, `STRENGTH_EDGES = (Fraction(11, 20), Fraction(3, 5))`, `ROTATION_DENOMINATOR = 1_000_000`, `ROTATION_U_MIN = 82_192`, `ROTATION_U_MAX = 917_808`, `MIN_ROTATION_DAYS = 30`, `MACHINE_RULE_ID = "machine"`, `IN_SAMPLE_RULE_ID = "machine-in-sample"`, `NULL_METHOD = "label_shuffle"` (the value report Requirement 14.2 reserved), `NULL_SCHEME = "window_rotation"`, `ECLIPSE_MARGIN_DAYS = 400`.
4. THE machine module SHALL NOT mutate any input frame, array or event list.
5. THE machine module SHALL raise `ValueError` for invalid arguments, with a message that names the argument and the bad value.

### Requirement 2: Dependency

**User Story:** As the owner, I want the only new dependency named, licensed and pinned, so that I can approve it before any code needs it.

#### Acceptance Criteria

1. THE machine module SHALL use `scikit-learn` (BSD-3-Clause) for `DecisionTreeClassifier` only, and SHALL NOT be implemented until the owner has approved the dependency (see "Open questions for the owner", item 1).
2. WHEN approved, `scikit-learn` SHALL be added with `uv add` at one exact version (`scikit-learn==X.Y.Z`) and recorded in `uv.lock`. Its transitive dependencies (`scipy`, `joblib`, `threadpoolctl`, all BSD-3-Clause) SHALL be listed in the task summary.
3. THE machine module SHALL record the installed `scikit-learn` version in every `WalkForwardResult`, `NullResult` detail block and exported Machine block. Reason: tree tie-breaking and threshold placement are only promised stable within one version.
4. ONLY the machine module SHALL import `sklearn`. The report, engine, rules, sky and market modules SHALL NOT import it.

### Requirement 3: Sky features

**User Story:** As a skeptic, I want the Machine to see exactly the sky and nothing else, measured at the moment of each decision, so that whatever it learns cannot come from prices or from the future of the market.

#### Acceptance Criteria

1. THE `sky_features(ephemeris, days, events) -> pandas.DataFrame` function SHALL take a loaded ephemeris, a `DatetimeIndex` of consecutive UTC Day starts, and a list of `SkyEvent` from `sky.detect`, and SHALL take no market data argument.
2. THE function SHALL return one row per Day, index equal to `days` (named `ts_utc`), dtype `float32`, and exactly these columns in this order (`FEATURE_NAMES`):
   1. `moon_elong_sin`, 2. `moon_elong_cos`: sine and cosine of the Moon's elongation `e = (lon_moon − lon_sun) mod 360` at `τ_t`;
   3. `moon_sign`, 4. `sun_sign`: `floor(lon / 30)` of the Moon and the Sun at `τ_t`, an integer in `0 .. 11` (`0` = Aries);
   5. `retro_mercury`, 6. `retro_venus`, 7. `retro_mars`, 8. `retro_jupiter`, 9. `retro_saturn`: `1` when the body is retrograde at `τ_t`, else `0`;
   10.–18. for each pair of `sky.DEFAULT_PAIRS` in order (`jupiter_venus`, `mars_saturn`, `jupiter_saturn`), three flags `asp_<pair>_conj` (0°), `asp_<pair>_soft` (60° or 120°) and `asp_<pair>_hard` (90° or 180°), each `1` when `sky.aspect_orb(lon_a, lon_b, angle) <= sky.DEFAULT_ORB_DEG` for at least one of its angles at `τ_t`, else `0`;
   19. `days_since_lunar_eclipse`: `(τ_t − ts_utc of the latest lunar_eclipse event with ts_utc <= τ_t)` in days;
   20. `days_to_lunar_eclipse`: `(ts_utc of the earliest lunar_eclipse event with ts_utc > τ_t) − τ_t` in days.
3. THE function SHALL evaluate every feature of row `t` at `τ_t` and at no other instant, except the retrograde flags, which use `τ_t ± 1 h` (3.5).
4. THE function SHALL take longitudes only from `sky.ecliptic_longitudes` (geocentric apparent, tropical ecliptic of date, `[0, 360)`), and SHALL compute the elongation and signs from them with the sky module's normalisation (`[0, 360)`, a value that rounds to 360.0 becomes 0.0).
5. THE function SHALL set `retro_<body>` to `1` exactly when `wrap180(lon(τ_t + 1 h) − lon(τ_t − 1 h)) < 0`, where `wrap180` maps to `(−180, 180]`. This is the sky module's definition behind `is_retrograde` (sky-events Requirement 11.13), applied to each body.
6. THE function SHALL compute longitudes in blocks of one UTC calendar year of Days (all `τ_t`, `τ_t − 1 h` and `τ_t + 1 h` of the Days `t` of that year, in one call per body), so that a Feature row never depends on the requested span (as rules Requirement 12.4).
7. IF `events` contains no `lunar_eclipse` event at or before the first `τ_t`, or none after the last `τ_t`, THEN the function SHALL raise `ValueError` that names the missing side and the event span. Callers SHALL detect events over `[τ_first − ECLIPSE_MARGIN_DAYS, τ_last + ECLIPSE_MARGIN_DAYS)`.
8. THE function SHALL use eclipse events dated after `τ_t` for `days_to_lunar_eclipse`. Eclipses are predictable from the ephemeris in advance, so this is not look-ahead in the market sense; no market data is involved (as rules Requirement 7.2).
9. THE function SHALL cast every value to `float32` exactly once, at the end, and the result SHALL contain no NaN or infinite value.
10. THE Feature matrix SHALL be the same for both assets and both modes, and THE CLI SHALL compute it once per Period.

### Requirement 4: Labels

**User Story:** As a skeptic, I want the Machine to learn the exact return its positions earn, so that its training target and its trading are the same thing.

#### Acceptance Criteria

1. THE `labels(ohlcv) -> pandas.Series` function SHALL return, for every Day `t` of the OHLCV frame, `y_t = 1` if `O_{t+2} > O_{t+1}` and `y_t = 0` otherwise, for `t = 0 .. T − 3`, and a missing value (`pandas.NA`, dtype `Int8`) for `t = T − 2` and `t = T − 1`.
2. THE label SHALL use the `open` column only. Changing `high`, `low`, `close`, volume columns or funding SHALL NOT change any Label.
3. THE label SHALL be the direction of the price move held by the Decision of Day `t`: the engine fills that Decision at `O_{t+1}` and the next Decision at `O_{t+2}` (paper-engine Requirements 4.1, 6.3), so the position of Day `t` earns `O_{t+2} − O_{t+1}` per unit before costs and funding.
4. A tie (`O_{t+2} = O_{t+1}`) SHALL be labelled `0`, compared exactly in `float64`.
5. THE function SHALL compute Labels only from the frame it is given. Labels of the last two Days of a Period SHALL stay missing and SHALL NOT be filled from the next Period. Reason: the Development-period Labels must never need a Test-period price (the market Seal).
6. IF the OHLCV frame fails the paper-engine index and price checks (paper-engine Requirement 3.1 to 3.3), THEN `labels` SHALL raise `ValueError`.

### Requirement 5: Model

**User Story:** As a viewer, I want a model small enough to read as a horoscope, with every setting fixed, so that its astrology is printed exactly and nothing about it was tuned.

#### Acceptance Criteria

1. THE `fit_tree(X, y) -> FittedTree` function SHALL fit `sklearn.tree.DecisionTreeClassifier(**TREE_PARAMS)` on a C-contiguous `float32` matrix with columns `FEATURE_NAMES` and integer labels in `{0, 1}`.
2. THE machine module SHALL use the decision tree as its only model. It SHALL NOT fit, compare or select among other model classes, depths, leaf sizes or feature subsets.
3. IF a Training window has fewer than `MIN_TRAIN_ROWS` rows, or contains only one class, THEN `fit_tree` SHALL raise `ValueError`. (The pinned plan should never produce either case on the Development period: one class would mean 365 Days without a single up move, or without a single non-up move. The check exists to fail loudly, not to be handled.)
4. THE `FittedTree` SHALL store, for every Leaf, the integer leaf counts `n1`, `n0` obtained by applying the fitted tree to its own Training window (`tree.apply`), and the Training window class counts `N1`, `N0`. THE Up probability of a Leaf SHALL be computed from these integers as the exact `Fraction` `p = (n1 × N0) / (n1 × N0 + n0 × N1)`.
5. THE `FittedTree` SHALL check, at construction, that `float(p)` equals scikit-learn's `predict_proba(...)[:, 1]` for the Leaf to within `1e-12` absolute, and SHALL raise `RuntimeError` otherwise.
6. THE machine module SHALL predict a Feature row by `tree.apply` (the Leaf index) and the Leaf's exact Up probability, and SHALL NOT use `predict` to choose a position. Reason: `predict` breaks an exact tie `p = 1/2` towards class `0`, which would be a hidden SHORT bias.
7. THE `FittedTree` SHALL record the Training window (first and last Day), its row count, `N1`, `N0`, the model id (Requirement 6.6) and the scikit-learn version.

### Requirement 6: Walk-forward training

**User Story:** As a skeptic, I want a hard, checkable rule for which labels each model may see, so that no Decision can be informed by a price formed at or after its own decision instant.

#### Acceptance Criteria

1. THE `walk_forward(X, y, *, label_transform=None) -> WalkForwardResult` function SHALL train one tree per Model month and use it for every Decision of that month.
2. THE machine module SHALL treat `y_t` as known at the Decision instant `τ_s` only when `s >= t + LABEL_LAG_DAYS` (`= t + 2`). Reason: `y_t` needs `O_{t+2}`, which is formed at 00:00 UTC of Day `t+2` = `τ_{t+1}`; at `τ_{t+1}` it is the fill price of that very Decision, not an observed price, so the first Decision that may use `y_t` is that of Day `t + 2`.
3. THE model of Model month `M` SHALL be fitted on exactly the rows `t` with Period start `<= t <= m_M − 2` (the Training window), where `m_M` is the first Day of `M`. These rows are known at `τ_{m_M}` and so at every Decision of `M`.
4. THE Training window SHALL be expanding: it starts at the first Day of the Period and SHALL NOT drop old rows.
5. THE `refit_plan(days) -> tuple[RefitPlan, ...]` function SHALL return one entry per Model month from `FIRST_MODEL_MONTH` (`2021-01`) to the last month of `days`, each with `m_M`, the Training window bounds, its row count and the Decision Days of `M`. For the Development period this is 36 entries, the first with a Training window of 2020-01-01 to 2020-12-30 (365 rows) and the last (2023-12) with 2020-01-01 to 2023-11-29.
6. Every fitted tree SHALL carry the model id `wf-YYYY-MM` of its Model month.
7. THE Decisions of every Day before `FIRST_MODEL_MONTH` SHALL be `FLAT`, with strength 0 and no model id.
8. IF a Training window would contain a row with a missing Label, THEN `walk_forward` SHALL raise `ValueError`. With the plan of 6.3 this cannot happen inside a Period.
9. WHEN `label_transform` is given, THE function SHALL apply it to the Labels of each Training window (as a 1D integer array, in time order) before fitting, and SHALL apply nothing else differently. The null (Requirement 10) uses this hook; the real Machine passes `None`.
10. THE `WalkForwardResult` SHALL hold the Position codes (`int8`, length `T`), the strength levels (`int8`, length `T`), the Leaf index and model id of each Day (or None), the fitted trees in Model-month order, and the refit plan.

### Requirement 7: From prediction to position and strength

**User Story:** As the report author, I want the mapping from the model's output to LONG, FLAT, SHORT and to a conviction level fixed before any prediction, so that no threshold can be chosen after the fact.

#### Acceptance Criteria

1. THE machine module SHALL map a Decision with Up probability `p` to `LONG` when `p > 1/2`, `SHORT` when `p < 1/2`, and `FLAT` when `p = 1/2` exactly, comparing `Fraction` values.
2. THE machine module SHALL NOT use any other FLAT band, threshold or abstention rule for the direction question.
3. THE machine module SHALL emit `SHORT` unchanged; the Spot mapping belongs to the engine (paper-engine Requirement 5.1).
4. THE machine module SHALL compute the strength of every Decision from `q = max(p, 1 − p)`, compared exactly with `STRENGTH_EDGES`: `0` when `q = 1/2` (FLAT), `1` when `1/2 < q < 11/20`, `2` when `11/20 <= q < 3/5`, and `3` when `q >= 3/5`. This is the brief's mapping (0.50–0.55 → 1x, 0.55–0.60 → 2x, ≥ 0.60 → 3x) with half-open intervals.
5. THE strength level SHALL be produced as a separate `int8` series and SHALL NOT change the Positions frame or any `direction` Test. Its use as day-to-day leverage waits for the `conviction` spec and the engine change it needs.
6. THE Up probability used for 7.1 and 7.4 is the class-balanced Leaf share of Requirement 5.4. THE machine module SHALL label it in every export as `class_balanced_leaf_share`, so that it is never presented as a calibrated probability.

### Requirement 8: The Machine's Signal

**User Story:** As the engine author, I want the Machine's positions in exactly the Astrologer's format, so that the same engine path, fast path and verdict code apply.

#### Acceptance Criteria

1. THE `to_signal(result, days, *, rule_id=MACHINE_RULE_ID) -> rules.Signal` function SHALL return a `Signal` whose frame satisfies rules Requirement 11.2 to 11.5 and passes `engine.run` input validation.
2. THE `position` of Day `t` SHALL be the Decision of 7.1, with `LONG`/`FLAT`/`SHORT` for codes `+1`/`0`/`−1`.
3. THE `rule_id` SHALL be `machine` for the walk-forward Machine and `machine-in-sample` for the In-sample model.
4. THE `reason_event_id` of a Day with a model SHALL be `machine_leaf:<model id>:<leaf node id>` (for example `machine_leaf:wf-2022-03:5`), and None on Days before `FIRST_MODEL_MONTH`. `sky.parse_event_id` rejects this form, so consumers can tell it from a sky event id. THE seance and trace panel SHALL resolve it to the Learned rule of that Leaf.
5. THE machine module SHALL import `rules` only for the `Signal` type.

### Requirement 9: The Horoscope

**User Story:** As a viewer of act 3, I want the Machine's learned rules printed as astrology, and I want to be sure the printed words are exactly what the model does.

#### Acceptance Criteria

1. THE `horoscope(tree: FittedTree) -> tuple[LearnedRule, ...]` function SHALL return one Learned rule per Leaf, ordered by the depth-first, left-first order of the tree.
2. Each `LearnedRule` SHALL hold: the model id, the Leaf node id, the path conditions as `Condition(feature, op, threshold)` with `op` in `{"<=", ">"}` and the tree's own `float64` threshold, the merged per-feature bounds (lower bound exclusive, upper bound inclusive), the position, the strength, `n1`, `n0`, the exact Up probability as a `"num/den"` string and as a float, and the text.
3. A Learned rule SHALL be satisfied by a Feature row exactly when every path condition holds with the comparison scikit-learn uses: the row's `float32` value compared against the `float64` threshold, `x <= threshold` for the left branch.
4. THE `render_rule(rule) -> str` function SHALL produce `"IF <condition> AND <condition> … → <POSITION>"` from the merged bounds only, deterministically, with no randomness and no free text, using the templates in design.md: retrograde and aspect flags as words ("Mars is retrograde", "Jupiter and Venus are not in a soft aspect"), sign features as sign ranges ("the Moon is in Aries to Cancer"), elongation features as the arc of elongation they allow, with phase words when the arc is a phase half ("the Moon is waxing"), and eclipse distances in days rounded to 0.1 ("a lunar eclipse is less than 12.5 days away"). A Leaf with no conditions (a tree that never split) SHALL render as `"WHATEVER the sky → <POSITION>"`.
5. THE text SHALL show the strength and the Leaf's training counts after the arrow, for example `"→ SHORT (strength 2; 41 up, 63 not up in training)"`.
6. Text and structured bounds SHALL come from the same `LearnedRule`, so the text can never describe a condition the bounds do not contain.
7. THE Horoscope SHALL never claim that a rule predicts the future. THE export SHALL label each Horoscope with its model id and Training window, and the in-sample Horoscope with `in_sample`.

### Requirement 10: The Chance null (label rotation)

**User Story:** As a skeptic, I want the fake machines to be trained exactly like the real one, on history that keeps its regimes and its class balance but has lost its alignment with the sky, so that the Machine cannot beat Chance just because markets trend.

#### Acceptance Criteria

1. THE Chance null of the Machine SHALL consist of `N_NULL = 1000` Null draws. Each draw SHALL rerun the complete walk-forward of Requirement 6 (same refit plan, same `TREE_PARAMS`, same Feature matrix) with `label_transform` set to a Rotation, map the predictions with Requirement 7, and run the resulting Position codes through `engine.returns_fast` with the same `MarketArrays` and `EngineConfig` as the real Machine.
2. THE Rotation of draw `j` in a Training window of `n` rows SHALL be `y' = numpy.roll(y, k)` with `k = (U_j × n) // ROTATION_DENOMINATOR`, in exact integer arithmetic, with the same Rotation numerator `U_j` for every Training window of the draw.
3. THE Rotation numerators SHALL be drawn once per Test, without replacement, by `rotation_numerators(rng, n_null)` = `rng.choice(numpy.arange(ROTATION_U_MIN, ROTATION_U_MAX + 1), size=n_null, replace=False)`, with `rng = numpy.random.default_rng(report.test_seed_sequence(test_key))` (report Requirement 6), and kept in drawn order.
4. FOR every Training window with `n >= MIN_TRAIN_ROWS`, the Rotation offset SHALL satisfy `MIN_ROTATION_DAYS <= k <= n − MIN_ROTATION_DAYS` (30 and `n − 30`). `ROTATION_U_MIN = ceil(30 / 365 × 10^6)` and `ROTATION_U_MAX = 10^6 − ROTATION_U_MIN` are chosen to guarantee this; a check SHALL raise `RuntimeError` if it ever fails.
5. A Rotation SHALL only reorder the Labels of the Training window it is applied to. It SHALL NOT bring in a Label from outside that window, so every null model is fitted only on Labels known at its Model month's Decisions (Requirement 6.2).
6. THE null SHALL use labels rotated within each window and SHALL NOT use i.i.d. permutations of single Days. Reasons are in design.md ("Why rotations of labels"): daily crypto returns have volatility clustering and drift regimes, several features are slow (retrogrades of the outer classical planets, aspects, the Sun's sign), and an i.i.d. shuffle destroys the regime structure of the labels, so the fake machines would learn less persistent patterns than a real Machine trained on regime-structured noise, making the null too narrow (the report's argument in report Requirement 4.1, applied to labels).
7. THE null SHALL NOT read prices, returns or funding to choose Rotation numerators. Prices enter a null draw only through its rotated Labels and through the engine run, exactly as for the real Machine.
8. THE machine module SHALL expose `null_codes(X, y, numerators) -> tuple[numpy.ndarray, numpy.ndarray]`, returning the Position codes and strengths (`int8`, shape `(n, T)`) of the Null draws in the order of `numerators`. THE report module SHALL expose `label_shuffle_null(X, y, *, real_codes) -> Callable`, returning a `null_fn` with the report's signature `null_fn(codes, market, cfg, test_key, *, n_null=N_NULL) -> NullResult`. That `null_fn` SHALL raise `ValueError` if `codes` differs from `real_codes` after the Spot mapping, SHALL draw the numerators (10.3), call `machine.null_codes`, run one batched `engine.returns_fast`, and return a `NullResult` with `method = "label_shuffle"`, the `n_null` Sharpe values in drawn order, the Rotation numerators in `offsets`, `n_admissible = ROTATION_U_MAX − ROTATION_U_MIN + 1`, `n_liquidated`, `min_shift_days = MIN_ROTATION_DAYS`, and the details `{"scheme": "window_rotation", "rotation_denominator": 1000000, "sklearn_version": ...}` (see "Open questions for the owner", item 6).
9. THE Null draws' Position codes SHALL be computed once per Test and kept for the cloud: the first `report.CLOUD_SAMPLE_SIZE` draws' codes SHALL be available to `export` so that it can draw their equity curves without retraining.
10. THE real Machine and every null draw SHALL be FLAT on the same Days before `FIRST_MODEL_MONTH`, so that the Sharpe values of report Requirement 2.5 are measured on the same calendar.

### Requirement 11: Place in the report and the Holm family

**User Story:** As the owner of the multiple-testing budget, I want the Machine to cost exactly the two Tests already reserved for it, so that adding it does not loosen or silently tighten the Astrologer's correction.

#### Acceptance Criteria

1. THE Machine SHALL enter the Family as exactly the two Test keys already in the report's `DEFAULT_FAMILY`: `machine|machine|BTCUSDT|futures|1|dev|direction` and `machine|machine|ETHUSDT|futures|1|dev|direction`.
2. THE Machine's spot-mode Tests (`machine|machine|<asset>|spot|1|dev|direction`) SHALL be computed with the same null and reported as `descriptive` (report Requirement 8.7).
3. THE In-sample model, every per-month model and every conviction quantity SHALL NOT be a member of the `direction` Family.
4. THE Machine's verdicts SHALL be produced by the report's `evaluate_rule` with `oracle = "machine"`, `rule_id = "machine"`, the Machine's Positions frame and the `null_fn` of Requirement 10.8, so that the p-value, Holm, detection limits and Verdict code are shared with the Astrologer.
5. THE Machine's Sharpe SHALL be computed on all `T − 1` Daily returns of the Period, including the FLAT Days of 2020 (report Requirement 2.5).
6. UNTIL the machine module exists, THE report SHALL keep entering the two Machine keys with `p = 1` (report Requirement 8.5); this spec changes nothing in that rule.

### Requirement 12: The Test period (pinned now, run never in this spec; amended 2026-12-02)

**User Story:** As the owner of the pre-registration, I want the Machine's treatment of 2024–2026 fixed now, so that the final evaluation runs the same procedure the development period ran, with no tuning.

Amended by the owner on 2026-12-02, before any Machine result (`docs/preregistration-2026-12-02-machine.md`, A3). The original frozen-final-model design is withdrawn.

#### Acceptance Criteria

1. AT the final evaluation, THE Machine's Test-period Decisions SHALL come from the same monthly expanding walk-forward as Requirement 6, continued from the first Development-period Day through the Test period: the model of each Test-period month is fitted on every row `t <= m_M − 2` (Development and earlier Test-period rows), with the pinned `TREE_PARAMS`, features and mapping, and no other change.
2. ITS Test-period null SHALL be `N_NULL` complete continued walk-forwards with Training-window Labels rotated as Requirement 10, with Rotation numerators drawn for the Test-period Test key (`...|test|direction`); the Sharpe of real and null runs is measured on the Test-period Days only.
3. THE `final_model(X_dev, y_dev) -> FittedTree` function MAY remain for the act-3 in-sample display (Requirement 13), with model id `final-dev`; it SHALL NOT be used for any Test-period Decision.
4. THE machine module SHALL perform no I/O and SHALL contain no call with `unseal_test=True`. The CLI path of this spec SHALL load OHLCV only for `[market.DEV_START, market.DEV_END)`; the Test-period walk-forward is code that is written and unit-tested on synthetic data only, and run never before the final evaluation.
5. THE test suite SHALL NOT load, compute, print or inspect any Test-period price, Label, prediction or result. Test-period sky features are astronomy only and SHALL NOT be computed by any test.

### Requirement 13: In-sample display for act 3

**User Story:** As a viewer of act 3, I want to see how good the Machine looks on the data it was trained on, clearly labelled, so that I learn why in-sample results prove nothing.

#### Acceptance Criteria

1. THE `in_sample(X_dev, y_dev) -> InSampleResult` function SHALL use the Final model to predict every Development-period Day and return a Signal with `rule_id = "machine-in-sample"`, the strengths, the Horoscope and the tree structure, labelled `in_sample`. THE CLI SHALL run that Signal through `engine.run` (futures, 1x) for the act-3 equity curve.
2. THE `InSampleResult` SHALL hold no Test key, p-value, null or verdict field, and THE report SHALL NOT evaluate `machine-in-sample` in any Test.
3. THE export SHALL label the in-sample curve `in_sample` and SHALL place it apart from the walk-forward curve that the verdict uses.
4. THE In-sample model SHALL use exactly the pre-registered `TREE_PARAMS`. It SHALL NOT be made deeper or otherwise changed to look more impressive (see "Open questions for the owner", item 7).

### Requirement 14: Determinism, purity and boundaries

**User Story:** As a maintainer, I want the Machine to be a pure function of the sky, the prices and fixed seeds, so that the exported JSON is reproducible and the Machine cannot trade or call out.

#### Acceptance Criteria

1. THE machine module SHALL perform no file or network I/O, read no clock or environment variable, print nothing, log nothing above DEBUG, and use no global random state (`numpy.random.seed`, `random`).
2. THE machine module SHALL use randomness only through `MACHINE_TREE_SEED` (as the tree's `random_state`) and the report's per-Test Generator (for Rotation numerators).
3. THE machine module SHALL import only the standard library, `numpy`, `pandas`, `sklearn`, `astral_autopsy.sky`, `astral_autopsy.rules` (for `Signal`) and `astral_autopsy.market` (for the Period constants). It SHALL NOT import `sky_ephemeris`, `engine`, `report`, `seance`, `export` or `cli`. It consumes OHLCV frames by schema. (`report` imports `machine`, not the reverse.)
4. THE `sky_features` function SHALL NOT receive, read or import any market data; THE `labels` function SHALL NOT receive any sky data.
5. THE machine module SHALL fit trees in the calling process with scikit-learn's default single-threaded tree builder. WHERE the CLI parallelises Null draws across processes, every draw's result SHALL depend only on its Rotation numerator, so the output SHALL be identical for any number of workers.
6. THE machine module SHALL contain no API keys, secrets, exchange clients, or exchange order, trade or account endpoints.

### Requirement 15: Runtime budget

**User Story:** As the owner, I want 1000 walk-forward retrainings to be routine, so that the Machine's null is rebuilt the same way every time.

#### Acceptance Criteria

1. THE CLI SHALL compute the Feature matrix of a Period once, the Labels once per asset, and the refit plan once, and SHALL reuse them for the real Machine, all Null draws, both modes and the in-sample display.
2. WHEN the null of one Development-period Machine Test (36 Refits × 1000 draws, plus one batched `returns_fast` call) runs on a typical developer laptop in one process, it SHALL finish in under 3 minutes.
3. WHEN all four Development-period Machine Tests (2 assets × 2 modes) run, they SHALL finish in under 12 minutes in one process. The CLI MAY run Null draws in worker processes (14.5).
4. THE first implementation task SHALL measure the time of one `fit_tree` call on 1429 × 20 `float32` rows (the last Development-period Training window) and of one complete Null draw, and SHALL record both in the task summary before any full null is run. IF one draw takes longer than 150 ms, THEN the design's fallback (design.md, "Runtime") SHALL be raised with the owner before proceeding; the pinned settings SHALL NOT be changed to save time.
5. THE Machine's runtime SHALL NOT count toward the report's 2-minute `dev-report` budget (report Requirement 16.1); the Machine has its own CLI step and budget.

### Requirement 16: Correctness properties

**User Story:** As a maintainer, I want the Machine's invariants stated as "for any input" rules, so that they become Hypothesis property tests on synthetic data.

Criteria 1 to 9 quantify over synthetic inputs: Feature matrices of 400 to 800 Days with values drawn from the real feature domains (signs in `0..11`, flags in `{0, 1}`, sin/cos from an angle, eclipse distances in `[0, 200]`), synthetic opens, and, where the pinned `MIN_TRAIN_ROWS = 365` and `FIRST_MODEL_MONTH` would make a case too slow, a test-only override of those two values that is passed explicitly (the production constants are never patched).

#### Acceptance Criteria

1. **Walk-forward never trains on an unknown label.** FOR ANY inputs, every row used to fit the model of a Decision on Day `s` SHALL satisfy `t <= s − 2`, checked by recording the row indices each fit receives.
2. **No look-ahead through prices.** FOR ANY inputs and ANY Day `s`, replacing every open `O_j` with `j >= s + 1` (and every `high`, `low`, `close` of any Day) by other valid values SHALL leave the Decisions and strengths of Days `0 .. s` unchanged.
3. **Determinism.** FOR ANY inputs, two `walk_forward` calls, and two `null_codes` calls (and two `report.label_shuffle_null` evaluations) with the same Test key, SHALL give identical codes, strengths, Leaf ids, Horoscopes and null Sharpe values, in the same process and in a fresh process.
4. **Rotation keeps the class balance.** FOR ANY label window of length `n >= 365` and ANY `U` in `[ROTATION_U_MIN, ROTATION_U_MAX]`, the rotated window SHALL have exactly the same number of `1` and `0` values as the original, and the Rotation offset SHALL lie in `[30, n − 30]`.
5. **Rotation stays inside the window.** FOR ANY inputs, every Label a null model is fitted on SHALL be a Label of a row inside that model's Training window (checked by rotating row indices instead of labels).
6. **Features use no market data.** FOR ANY two synthetic OHLCV frames, the Feature matrix SHALL be identical (it takes none); and `sky_features` SHALL have no parameter that accepts a DataFrame of prices (checked on the signature and by an AST check that `sky_features` and its helpers reference no `market` name and no `open`, `high`, `low`, `close` column).
7. **Printed rules match the model.** FOR ANY fitted tree and EVERY Feature row of its Training window and of the Days it predicts, exactly one Learned rule of its Horoscope SHALL be satisfied (9.3), and that rule's Leaf id, position and strength SHALL equal the model's Leaf id, position and strength for that row.
8. **Text follows the bounds.** FOR ANY Learned rule, `render_rule` SHALL be a function of the merged bounds, position, strength and counts only: two rules with equal values of these fields SHALL render identically, and each bounded feature group (each feature alone, except `moon_elong_sin` and `moon_elong_cos`, which form one "elongation" group) SHALL appear in the text exactly once, in `FEATURE_NAMES` order.
9. **Mapping.** FOR ANY integer leaf counts and class counts, the position SHALL be `LONG`, `FLAT` or `SHORT` exactly as `p > 1/2`, `= 1/2`, `< 1/2`; the strength SHALL be `0` exactly when FLAT; and the strength SHALL be non-decreasing in `q`.
10. **Null uses the real pipeline.** FOR ANY inputs with `U` fixed so that every Rotation offset is 0 (a test-only identity transform), a null draw SHALL give exactly the real Machine's codes and Sharpe.
11. **Moon elongation in range.** FOR ANY Day in a range of at most 90 Days of the Development period, `atan2(moon_elong_sin, moon_elong_cos) mod 360` SHALL agree with `sky.moon_phase_angle(ephemeris, τ_t)` to within 0.01°, and `moon_elong_sin² + moon_elong_cos²` SHALL be within `1e-6` of 1.
12. **Retrograde matches the sky.** FOR ANY Day in a range of at most 90 Days of the Development period, `retro_mercury` SHALL equal `sky.is_retrograde(ephemeris, τ_t)` WHEN `τ_t` is more than 600 seconds from every `mercury_retrograde` event, and every `retro_<body>` SHALL equal the sign test on the scalar `sky.ecliptic_longitude` at `τ_t ± 1 h`.
13. **Aspects match the scalar orb.** FOR ANY Day in a range of at most 90 Days of the Development period, each aspect flag SHALL equal the condition computed with scalar `sky.ecliptic_longitude` and `sky.aspect_orb`.
14. **Span independence.** FOR ANY two Day ranges of the Development period that share a Day, that Day's Feature row SHALL be bit-identical in both results.

### Requirement 17: Hand-computed examples and checks against reality

**User Story:** As a reviewer, I want small cases worked out by hand and features checked against published astronomy, so that the Machine is checked against arithmetic and against the sky, not only against its own code.

#### Acceptance Criteria

1. THE test suite SHALL check the worked examples in design.md: (A) Labels with a tie and the two missing Labels; (B) the refit plan of the Development period (36 Model months, first Training window 365 rows ending 2020-12-30, last ending 2023-11-29; computed from dates only, no prices); (C) Up probabilities, positions and strengths from leaf counts, including the exact tie `p = 1/2`; (D) a Rotation of ten labels; (E) Rotation offsets from `U` at `n = 365` and `n = 1429`; (F) a two-leaf tree on a hand-made matrix with its rendered rule.
2. THE expected values SHALL be computed with `fractions.Fraction` or integers and compared exactly (positions, strengths, offsets, counts) or to within `1e-12` relative (floats).
3. THE test suite SHALL check the Feature matrix against these published 2020 sky facts (dates from standard almanacs, checked at instants at least two Days from each station or boundary): Mercury retrograde on 2020-03-01 and direct on 2020-03-20; Venus retrograde on 2020-06-01 and direct on 2020-07-15; Mars retrograde on 2020-10-15 and direct on 2020-12-15; Jupiter and Saturn retrograde on 2020-07-15 and direct on 2020-10-15; `asp_jupiter_saturn_conj = 1` on 2020-12-21 (the great conjunction); `sun_sign = 0` (Aries) on 2020-04-01 and `11` (Pisces) on 2020-03-10; `days_since_lunar_eclipse < 1` on 2020-01-10 (the penumbral eclipse of 2020-01-10, about 19:10 UTC, is before `τ` = 2020-01-11 00:00); a moon elongation within 10° of 180° on 2020-01-10 (full moon 2020-01-10). These checks need `de421.bsp` and are skipped with an explicit reason only when it is not available locally.
4. IF a reality check fails, THEN the code SHALL be investigated. The reference dates SHALL NOT be adjusted to make the test pass.

### Requirement 18: Test budget

**User Story:** As a maintainer, I want the Machine's tests fast, so that the pytest hook on every `.py` save stays usable.

#### Acceptance Criteria

1. WHEN `tests/test_machine.py` runs on a typical developer laptop, it SHALL finish in under 60 seconds.
2. THE test suite SHALL run Hypothesis property tests that fit trees with at most 25 examples and `deadline=None`, null-related properties with at most 20 Null draws, and ephemeris-based properties with at most 20 examples on Day ranges of at most 90 Days (sky-events Requirement 14).
3. THE unit tests SHALL use synthetic data and `data/sample/` only, and SHALL NOT need `data/cache/`.
4. WHERE `data/cache/` and `de421.bsp` exist, ONE integration test marked `@pytest.mark.integration` SHALL run the Development-period walk-forward for `BTCUSDT` and a 20-draw null, and SHALL check structure only: 36 fitted trees, FLAT before 2021-01, every Horoscope matching its tree (16.7), and the null `method`. It SHALL NOT print or assert any Sharpe, accuracy, p-value or position count. It SHALL NOT count toward the 60-second budget.
5. THE tests that need scikit-learn SHALL NOT be skipped once the dependency is approved and installed; a task SHALL NOT be marked done while any of them is skipped or failing.

### Requirement 19: Calibration of the null on synthetic data

**User Story:** As a skeptic, I want evidence that "p < 0.05" for the Machine means roughly a 5% false-positive rate when the sky carries no information, and a measurement of the trend-through-a-clock weakness, so that open question 2 is decided on a check and not only on an argument.

#### Acceptance Criteria

1. THE test suite SHALL include a calibration test marked `@pytest.mark.calibration`, outside the 60-second budget, with synthetic Feature matrices (the real feature domains, with slow features built as multi-week runs) independent of synthetic i.i.d. returns: over at least 200 seeded synthetic Machines with 99 Null draws each, the share with `p < 0.05` SHALL lie in `[0.02, 0.09]`.
2. THE same test file SHALL include a measurement on synthetic returns with drift regimes (blocks of 40 to 120 Days with opposite drifts, seeded) and a slow "clock" feature independent of the regimes. It SHALL report, without asserting a bound, the share of `p < 0.05` under the window-rotation null, under i.i.d. label permutations per Training window, and under a circular shift of the Feature matrix against unchanged labels and prices. The three shares SHALL be recorded in the task summary for the owner.
3. These tests SHALL use the simplified return model of report Requirement 19.3 (position × asset open-to-open return, no engine), a test-only `MIN_TRAIN_ROWS` and cadence passed explicitly, and fixed seeds. They SHALL use no market file and no ephemeris.

## Resolved decisions

Each is fixed here, before any training, from mechanics and not from results. Reasons in design.md.

1. **Decision tree as the primary (and only) model.** It is the model whose rules are the predictions: every Leaf is an IF–AND rule, so the printed horoscope can be checked against the model on every row (16.7). An L2 logistic regression prints weights, not rules, and its rule-like text would be an approximation.
2. **Depth 3, leaves of at least 60 Days, class-balanced weights.** At most 8 rules of at most 3 conditions; no Leaf rests on fewer than about two months of Days; the class weighting removes the market's up-day share from the Leaves so the tree describes sky states, not drift.
3. **Labels are open-to-open directions, known two Days later.** They equal the engine's P&L sign of the Decision; the model for Day `s` sees rows `t <= s − 2`.
4. **Monthly expanding window from 2020-01-01, first model 2021-01.** Every model has seen at least one full Sun cycle; 2020 is FLAT for the Machine and for every null draw.
5. **No FLAT band.** Only an exact `p = 1/2` is FLAT.
6. **Exact arithmetic for probabilities and strengths.** Rational leaf shares compared as fractions; no float can move a Decision across 1/2, 0.55 or 0.60.
7. **Label rotation within each Training window, proportional offset, 1000 draws.** Keeps class balance exactly and regime structure, never uses an unknown Label, gives 835 617 possible draws.
8. **Continued walk-forward in the Test period (amended 2026-12-02 by the owner).** The same procedure as in `dev`, retraining monthly on known labels, no tuning; the frozen final model was withdrawn before any result.
9. **Two Family members only** (futures 1x, both assets), as already reserved by the report.

## Owner decisions (2026-12-02)

Recorded before any Machine result in `docs/preregistration-2026-12-02-machine.md` (section A): (1) scikit-learn 1.9.1 approved and pinned; (2) the null is the within-window label rotation, N = 1000; (3) continued walk-forward in the Test period (Requirement 12 amended); (4) `class_weight="balanced"` confirmed; (5) 2020 is the warm-up year; (6) the additive report changes are approved; (7) no demonstration tree; (8) `sun_sign` is kept and is described everywhere as a calendar (seasonal) feature; (9) conviction is descriptive only and stays open. The questions below are kept for the record.

### Requirement 20: The Book of the Machine (descriptive, never in a Holm family)

1. THE Book SHALL be computed exactly as `docs/preregistration-2026-12-02-machine.md` section B pins it: 92 cells (7 bodies × 12 signs, 8 Moon phases) at the Decision instant, the open-to-open return of the Decision, `n < 20` silent, benefic/malefic by the sign of the mean, strong at `|t| >= 2`, two Chance Books from circularly shifted returns, the real Book's position drawn from a fixed seed and stored as the reveal, the strong-cell comparison against 1000 Chance Books, and the doctrine timeline from the walk-forward trees.
2. THE Book SHALL use Development-period data only, SHALL be labelled in-sample, descriptive and untested in every export, and SHALL NOT be evaluated as a Test.

### Requirement 21: The prophecy test (a separate pre-registered family)

1. THE prophecy test SHALL be computed exactly as section C of the pre-registration pins it: the 2020–21 Book's votes applied to 2022-01-01..2023-12-31, futures 1x through the engine, the circular-shift null with N = 1000 and the report's constants, seeds from `book|prophecy|<asset>|futures|1|dev2223|direction`, held only if one-sided `p < 0.05`, per asset.
2. THE prophecy keys SHALL NOT enter the report's `DEFAULT_FAMILY`; a unit test SHALL fail if they do or if m changes from 12.
3. IF and only if the Book held for an asset, THE whole-development-period Book for that asset SHALL be frozen and committed before the seal is lifted, and one exploratory test-period prophecy test SHALL be added for it, reported apart from the m = 12 family.

## Open questions for the owner

1. **Approve scikit-learn (blocking for implementation).** License BSD-3-Clause; transitive `scipy`, `joblib`, `threadpoolctl`, all BSD-3-Clause. The exact version to pin is the latest release at approval time; this session had no network access, so no version number was verified here. Proposed command: `uv add scikit-learn==<version>`. If you decline, the fallback is a small in-house exhaustive depth-3 tree in numpy with the same pinned settings (about 150 lines, testable against a brute-force reference); say which you prefer.
2. **The null design.** Proposed: label rotation within each Training window (Requirement 10). Two alternatives, both fixed before results if chosen: (a) i.i.d. label permutations per Training window (simplest; too narrow under regimes, by the report's own argument); (b) a "shifted sky" null that circularly shifts the Feature matrix against unchanged labels and prices. Option (b) is the only one of the three that also reproduces a known weakness of the real Machine: slow features such as `sun_sign` or Jupiter's retrograde flag act as clocks, and a tree trained on real recent labels can ride a market trend that persists into the next month through such a clock. No label null reproduces that effect, so a trend-following Machine could beat a label null without any astrology. Option (b) departs from the steering wording "label-shuffled", so it needs your decision. Design.md, "Why rotations of labels", has the full argument.
3. **Test period: frozen model (proposed) or continued walk-forward.** Frozen: the Machine never trains on 2024–2026, matching "unseen by every oracle", but its 2026 Decisions use a model up to 34 months old. Continued monthly walk-forward on Test-period Labels would be the same procedure as in `dev` and is still free of look-ahead, but it trains on Test-period prices before the end of the Test period.
4. **Class weighting.** Proposed `class_weight="balanced"`. Without it, Leaves follow the up-day share and the Machine would mostly be LONG (buy-and-hold drift, not sky). Its "probability" is then a class-balanced share, not a calibrated probability; the conviction mapping is applied to that share (Requirement 7.6). Please confirm this reading of "predicted probability" in the brief.
5. **2020 as a warm-up year.** The market data starts 2020-01-01, so the Machine trades 2021–2023 only (1095 of 1460 return Days) and its power is lower than the Astrologer's. Confirm, or name a shorter minimum history (for example 6 months, which would let the first models see only half a Sun cycle).
6. **Report changes needed (additive).** (a) `NullResult.max_shift_correlation` has no meaning for a label null; proposed: make it `float | None` and add an optional `details` mapping (scikit-learn version, `ROTATION_DENOMINATOR`). (b) `DevInputs` and `build_dev_report` need a way to receive the Machine's Positions frames and `null_fn`. (c) The Machine gets its own runtime budget (Requirement 15). These belong in a report spec revision; please approve them there.
7. **Act 3, "in-sample equity shoots up".** A depth-3 tree with 60-Day Leaves may not look spectacular in-sample. This spec does not deepen it to impress. If you want the lesson "overfitting looks brilliant", a separate, labelled demonstration tree (for example depth 8, Leaves of 5 Days) could be shown next to it, never tested; it would need its own pre-registered settings. Not built unless you ask.
8. **Sun sign is the calendar.** `sun_sign` changes on about the same dates every year, so a split on it is a split on the month. It is kept because it is a real astrological feature and the brief asks for "every sky feature"; the Horoscope text will show it as a sign range. Confirm, or drop it before any training.
9. **Conviction question.** This spec produces the Machine's strength levels only. The conviction null ("keep directions, shuffle strength levels across days"), its family, and the engine support for day-to-day leverage are left to a `conviction` spec, together with the Astrologer's strength question (rules "Open questions" (a)).
