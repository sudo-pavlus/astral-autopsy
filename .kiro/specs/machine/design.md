# Design Document: machine

Entertainment and educational project. **Not financial advice.** Paper trading only: no exchange accounts, no API keys, no order endpoints. The Machine is a statistical model fitted to historical paper-trading labels; nothing here claims that it, or the sky, predicts returns.

This design, like requirements.md, is written before any Machine has been trained. It contains no accuracy, Sharpe ratio, p-value, position count or null value from real data, and it must never be updated with one. All numbers below are dates, sizes, hand examples on made-up inputs, or runtime estimates labelled as estimates.

## What makes this hard

1. **Look-ahead in the label.** The Decision of Day `t` is taken at `τ_t` (00:00 UTC of Day `t+1`) and filled at `O_{t+1}`; the next Decision fills at `O_{t+2}`. The return the Decision earns is therefore `O_{t+2} / O_{t+1} − 1`, and its Label needs a price formed one Day after the decision. A label built from the close of Day `t` (the usual "next-day return" in tutorials) would train on a different quantity than the engine trades, and a label built from `O_{t+1}` alone would include the gap the Decision cannot capture.
2. **The t+2 open timing.** `O_{t+2}` is formed at 00:00 UTC of Day `t+2`, which is exactly `τ_{t+1}`, the decision instant of the next Day. At that instant it is the fill price of the Decision being taken, not an observed price. So `y_t` may first be used by the Decision of Day `t + 2`. An off-by-one here (training on rows `t <= s − 1`) would leak the price the Decision of Day `s − 1` fills at into the model of Day `s`; small, but exactly the kind of leak the verdict must exclude. Monthly refits make the rule simple to state: the model of month `M` sees rows up to `m_M − 2`.
3. **Look-ahead in the walk-forward and in the null.** Every fit, including every one of the 36 000 null fits per Test, must use only Labels known at its Model month. An i.i.d. shuffle or a circular shift of the whole Period's labels moves late labels into early rows, so a null model would train on the future. The null construction must stay inside each Training window.
4. **Period boundaries and the Seal.** The last two Development-period Labels need `O` of 2024-01-01 and 2024-01-02, which are Test-period prices. They must stay missing, not be filled from the next file.
5. **Class imbalance.** Daily up-day shares of crypto are near, but not at, one half, and they differ by regime. An unweighted tree puts the majority class in most Leaves and becomes "always LONG", that is buy-and-hold drift wearing a horoscope. Class weighting fixes that but turns `predict_proba` into a class-balanced share, which the conviction mapping then uses.
6. **Exact ties and thresholds.** Leaf shares are ratios of small integers; `p = 1/2` and `q = 11/20` can occur exactly. scikit-learn's `predict` sends `p = 1/2` to class 0 (a hidden SHORT), and float arithmetic can put `q = 0.55` on either side of the conviction edge. Both must be decided in exact rational arithmetic.
7. **float32 inside scikit-learn.** Trees cast `X` to `float32` before splitting and predicting, while thresholds are `float64`. If the Feature matrix were `float64`, a printed rule evaluated on the `float64` value could disagree with the tree on a value that rounds across a threshold. The Feature matrix is therefore `float32` from the start.
8. **Multiple-testing cost.** Each extra Machine Test enters the Holm family and tightens the bar for every Astrologer rule. With `N = 1000`, the bar for a certain pass is `k <= k_max`: `m = 12` gives `k_max = 3`; `m = 14` (spot Machine Tests added) gives 2; `m = 24` (a combined conviction family) gives 1. The Machine therefore takes exactly the two reserved futures-1x Tests.
9. **Runtime of 1000 retrainings.** 36 monthly refits × 1000 draws × 4 Tests (2 assets × 2 modes) is 144 000 tree fits. Recomputing features or calling `engine.run` per draw would make it hours; caching the Feature matrix and batching the engine keeps it to minutes (estimate below).
10. **Interpretability versus accuracy.** A deeper tree, a forest or a tuned model could fit better; it would also print unreadable rules and invite tuning. The Machine is a pedagogical oracle: its rules must be read on screen and checked against its predictions on every row. Accuracy is not optimised and nothing is cross-validated.
11. **Slow features are clocks.** `sun_sign` repeats with the calendar; Jupiter and Saturn retrograde for about four months a year; aspects last weeks. A tree on real recent labels can learn "the last months were down while Jupiter was retrograde" and profit next month if the trend persists: momentum through a clock, not astrology. No label null reproduces this, which matters for the null design (see "Why rotations of labels") and is open question 2.
12. **Sky features near events.** A station or sign boundary can fall within seconds of `τ_t`. Features must use one fixed definition (the sky module's), be evaluated at exactly `τ_t`, and be computed in fixed yearly blocks so a value never depends on the requested span.
13. **The seal and the in-sample curve.** The act-3 curve is in-sample by construction and will look better than the walk-forward curve. It must never acquire a Test key, and the Test-period treatment must be fixed before any Development-period result is seen.

## What a simple solution would miss

A simple Machine (`DecisionTreeClassifier().fit(X, close.pct_change().shift(-1) > 0)` with `TimeSeriesSplit`, `predict` for positions, `np.random.permutation(y)` for the null) would: train on a label that is not what the engine trades; leak the fill price through a one-Day off-by-one; train null models on future labels; turn every exact tie into SHORT; let `TimeSeriesSplit` folds and default depth become choices tuned on results; break the printed-rule correspondence through float64/float32 rounding; let the null lose the label regimes; and say nothing about the clock effect. Each of these is a requirement with a test, so this is not a simple task.

## Architecture

```
cli machine-report (I/O)                       loads dev OHLCV + funding (Seal closed), ephemeris
  events = sky.detect(eph, τ_first − 400 d, τ_last + 400 d)
  X  = machine.sky_features(eph, dev_days, events)                 once per Period (Req 3.10)
  y[a] = machine.labels(ohlcv[a])                                  once per asset
  wf[a] = machine.walk_forward(X, y[a])                            real Machine
  sig[a] = machine.to_signal(wf[a], dev_days)                      rules.Signal, rule_id "machine"
  for mode in (futures, spot):
     null_fn = report.label_shuffle_null(X, y[a], real_codes=wf[a].codes)
     verdict = report.evaluate_rule(oracle="machine", rule_id="machine", positions=sig[a].frame,
                                    ..., null_fn=null_fn)
                 null_fn: rng = default_rng(report.test_seed_sequence(key))
                          U = machine.rotation_numerators(rng, N_NULL)
                          codes, _ = machine.null_codes(X, y[a], U)           (n, T) int8
                          R = engine.returns_fast(market, codes, cfg); S = report.sharpe(R)
  ins[a] = machine.in_sample(X, y[a]); engine.run(...)   -> act-3 curve, labelled in_sample
  -> verdicts merged into the dev report family (report spec revision, open question 6)
```

Dependencies follow the structure steering: `machine` imports `sky` (features), `rules` (the `Signal` type), `market` (Period constants), `numpy`, `pandas`, `sklearn`. `report` imports `machine` for the null. `machine` never imports `engine` or `report`.

## Pre-registered settings

```python
FEATURE_NAMES = (
    "moon_elong_sin", "moon_elong_cos", "moon_sign", "sun_sign",
    "retro_mercury", "retro_venus", "retro_mars", "retro_jupiter", "retro_saturn",
    "asp_jupiter_venus_conj", "asp_jupiter_venus_soft", "asp_jupiter_venus_hard",
    "asp_mars_saturn_conj", "asp_mars_saturn_soft", "asp_mars_saturn_hard",
    "asp_jupiter_saturn_conj", "asp_jupiter_saturn_soft", "asp_jupiter_saturn_hard",
    "days_since_lunar_eclipse", "days_to_lunar_eclipse",
)                                                    # 20 features
FEATURE_DTYPE = np.float32
RETRO_BODIES = ("mercury", "venus", "mars", "jupiter", "saturn")
RETRO_HALF_WINDOW = timedelta(hours=1)               # sky.RATE_HALF_WINDOW_DAYS
ASPECT_GROUPS = {"conj": (0.0,), "soft": (60.0, 120.0), "hard": (90.0, 180.0)}
# pairs: sky.DEFAULT_PAIRS; orb: sky.DEFAULT_ORB_DEG = 3.0, inclusive

MACHINE_TREE_SEED = 20261201
TREE_PARAMS = MappingProxyType(dict(
    criterion="gini", splitter="best", max_depth=3, min_samples_leaf=60,
    min_samples_split=2, max_features=None, max_leaf_nodes=None,
    min_impurity_decrease=0.0, class_weight="balanced", ccp_alpha=0.0,
    random_state=MACHINE_TREE_SEED,
))
LABEL_LAG_DAYS = 2                                    # model at τ_s sees rows t <= s - 2
MIN_TRAIN_ROWS = 365
FIRST_MODEL_MONTH = "2021-01"
STRENGTH_EDGES = (Fraction(11, 20), Fraction(3, 5))
ROTATION_DENOMINATOR = 1_000_000
ROTATION_U_MIN = 82_192                               # ceil(30/365 * 1e6)
ROTATION_U_MAX = 917_808                              # 1e6 - ROTATION_U_MIN
MIN_ROTATION_DAYS = 30
NULL_METHOD, NULL_SCHEME = "label_shuffle", "window_rotation"
MACHINE_RULE_ID, IN_SAMPLE_RULE_ID = "machine", "machine-in-sample"
ECLIPSE_MARGIN_DAYS = 400
```

### Pre-registered settings: reasons

- **Decision tree, not logistic regression.** The product asks for printed rules of the form "IF Mars retrograde AND Moon waning → SHORT" and for a tree that "grows on screen". A tree's Leaves are such rules, exactly; the correspondence is a property test (Req 16.7). A logistic regression prints a weight per feature; turning that into IF–AND text is an approximation that can disagree with the model. A tree also handles the sign features and flags without one-hot encoding and without a scaling choice. Its weakness, high variance between refits, is limited by the depth and leaf size and is the same for the real Machine and every null draw.
- **`max_depth = 3`.** At most 8 rules with at most 3 conditions each: readable on one screen and narratable. Depth 2 (4 rules) could not express "A AND B AND C"; depth 4 (16 rules) is no longer a horoscope a viewer can read. Not chosen by any fit.
- **`min_samples_leaf = 60`.** About two months of Days per Leaf. The standard error of a share at `n = 60` is about 0.065, so a Leaf can still reach the conviction edges (0.55, 0.60) by chance; smaller Leaves would make strength 3 mostly noise, larger ones would prevent any split in the first Training window of 365 rows (at 60, the 8 Leaves need at least 480 rows, so the first trees are smaller than 8 Leaves, which is accepted).
- **`class_weight = "balanced"`.** Removes the Training window's up-day share from every Leaf, so the tree describes which sky states differ from the window's base rate, not the base rate itself (hard item 5). The real Machine and every null draw use the same weighting, and Rotation keeps the class counts (Req 16.4), so the weights are identical within a Training window across draws.
- **`criterion = "gini"`, `splitter = "best"`, `max_features = None`.** scikit-learn defaults for a deterministic, exhaustive split search. `random_state` still matters: scikit-learn visits features in a random order and keeps the first of equally good splits, so the seed fixes tie-breaking.
- **Features.** The brief: "sees every sky feature". The list is every quantity the sky module can compute and the Astrologer's rule shapes use: the lunar cycle (as sin/cos so 359° and 1° are close), the Moon's and the Sun's signs, retrograde flags for the five classical planets that can be retrograde (the Sun and Moon never are; Uranus, Neptune and Pluto are retrograde about 40% of every year and would add three more clocks), the pre-registered aspect pairs of the sky spec split into conjunction, soft and hard groups (the Astrologer's two aspect rules use exactly these groupings), and the distance to the nearest lunar eclipse on each side. Nothing was added or removed by looking at data. Ordinal signs let a split isolate only contiguous sign ranges (Aries..Cancer); the wrap Pisces→Aries is not contiguous. Accepted for readability.
- **Expanding window, monthly refit, 365-row minimum, first model 2021-01.** Expanding: sky cycles are long (Jupiter 12 years) and data is short, so dropping old rows only adds variance. Monthly: 36 refits per draw, a 30× saving over daily refits, with each model at most 31 Days old. 365 rows: every first model has seen each Sun sign and about three Mercury retrogrades once. The market data starts 2020-01-01 (market Lab range), so 2020 is the warm-up and is FLAT.
- **No FLAT band.** Any band other than the exact tie would be a threshold, and the brief's conviction mapping starts at 0.50, so it implies no abstention band.
- **Rotation numerator range.** `ROTATION_U_MIN = ceil(30/365 × 10^6)` makes the smallest offset 30 Days at the smallest window (365), and `U_MAX = 10^6 − U_MIN` keeps the largest offset at least 30 Days from a full turn. 30 Days matches the report's `MIN_SHIFT_DAYS`. The range has 835 617 values, enough for 1000 draws without replacement.
- **Seeds.** `20261201` is the report's base seed (the pre-registration date). The null's Generator is the report's per-Test Generator, so the Machine's null is independent of every other Test and of run order (report Requirement 6).

## Public API

```python
def sky_features(ephemeris, days: pd.DatetimeIndex, events: Sequence[SkyEvent]) -> pd.DataFrame
def labels(ohlcv: pd.DataFrame) -> pd.Series                         # Int8, NA for last two Days
def refit_plan(days: pd.DatetimeIndex, *, first_month: str = FIRST_MODEL_MONTH,
               min_rows: int = MIN_TRAIN_ROWS) -> tuple[RefitPlan, ...]
def fit_tree(X: np.ndarray, y: np.ndarray, *, model_id: str, window: tuple[pd.Timestamp, pd.Timestamp],
             min_rows: int = MIN_TRAIN_ROWS) -> FittedTree
def walk_forward(X: pd.DataFrame, y: pd.Series, *, label_transform: Callable | None = None,
                 plan: tuple[RefitPlan, ...] | None = None) -> WalkForwardResult
def to_signal(result: WalkForwardResult | InSampleResult, days: pd.DatetimeIndex,
              *, rule_id: str = MACHINE_RULE_ID) -> rules.Signal
def horoscope(tree: FittedTree) -> tuple[LearnedRule, ...]
def render_rule(rule: LearnedRule) -> str
def rotation_numerators(rng: np.random.Generator, n_null: int) -> np.ndarray      # int64, drawn order
def rotation_offset(u: int, n: int) -> int                                         # (u * n) // 1e6
def rotate_window_labels(y_window: np.ndarray, u: int) -> np.ndarray               # np.roll(y, k)
def null_codes(X: pd.DataFrame, y: pd.Series, numerators: np.ndarray,
               *, plan=None) -> tuple[np.ndarray, np.ndarray]                       # (n, T) int8 x 2
def final_model(X_dev: pd.DataFrame, y_dev: pd.Series) -> FittedTree               # model id "final-dev"
def in_sample(X_dev: pd.DataFrame, y_dev: pd.Series) -> InSampleResult

# report.py (additive, report spec revision)
def label_shuffle_null(X, y, *, real_codes: np.ndarray) -> NullFn
```

`plan`, `first_month` and `min_rows` are keyword arguments so that tests can use short synthetic periods; the CLI never passes them, and the production constants are never patched.

### Data types

```python
@dataclass(frozen=True)
class RefitPlan:
    model_id: str              # "wf-2021-01"
    month_start: pd.Timestamp  # m_M
    train_first: int           # row index, always 0 (expanding)
    train_last: int            # index of m_M - 2 Days
    n_train: int               # train_last + 1
    decide_first: int          # index of m_M
    decide_last: int           # index of the month's last Day (or the Period's last Day)

@dataclass(frozen=True)
class Condition:
    feature: str; op: str; threshold: float          # op in {"<=", ">"}, threshold from tree_.threshold

@dataclass(frozen=True)
class LearnedRule:
    model_id: str; leaf: int
    conditions: tuple[Condition, ...]                 # root-to-leaf path order
    bounds: Mapping[str, tuple[float | None, float | None]]   # (lo exclusive, hi inclusive)
    position: str; strength: int
    n1: int; n0: int; p_up: Fraction                  # class-balanced leaf share
    text: str

@dataclass(frozen=True)
class FittedTree:
    model_id: str; window: tuple[pd.Timestamp, pd.Timestamp]; n_train: int; N1: int; N0: int
    estimator: DecisionTreeClassifier                 # never exported
    leaf_ids: np.ndarray                              # int64, ascending node ids of leaves
    leaf_counts: Mapping[int, tuple[int, int]]        # leaf -> (n1, n0)
    leaf_p: Mapping[int, Fraction]; leaf_code: Mapping[int, int]; leaf_strength: Mapping[int, int]
    rules: tuple[LearnedRule, ...]
    sklearn_version: str

@dataclass(frozen=True)
class WalkForwardResult:
    codes: np.ndarray; strength: np.ndarray           # int8, length T
    leaf: np.ndarray                                  # int32, -1 where no model
    model_index: np.ndarray                           # int16, -1 where no model
    trees: tuple[FittedTree, ...]; plan: tuple[RefitPlan, ...]; sklearn_version: str

@dataclass(frozen=True)
class InSampleResult:
    label: str                                        # always "in_sample"
    signal: rules.Signal; strength: np.ndarray; tree: FittedTree; structure: Mapping
```

## Timeline of one Decision

```
Day t                    Day t+1                  Day t+2
|------------------------|------------------------|------------------------|
                        τ_t                      τ_{t+1}                  τ_{t+2}
                 features x_t evaluated     O_{t+2} formed here      first Decision that
                 Decision d_t taken         = fill of d_{t+1}        may train on y_t
                 fill of d_t at O_{t+1}
                         \_____ d_t held, earns O_{t+2}/O_{t+1} - 1 _____/
                                y_t = 1[O_{t+2} > O_{t+1}]
```

So the model used at `τ_s` is fitted on rows `t <= s − 2`. With monthly refits, the model of month `M` (Decisions `s = m_M .. end of M`) is fitted on rows `t <= m_M − 2`, which satisfies `t <= s − 2` for every `s` of the month.

Because the engine marks at the close, the Daily return of Day `t+1` holds the part `C_{t+1} / O_{t+1}` and the Day `t+2` return holds the gap `O_{t+2} / C_{t+1}` (paper-engine Requirement 6.3), both for the position `d_t`. The Label is their product's direction, before costs and funding.

## Algorithms

### Features (Req 3)

```
validate days (UTC, consecutive Day starts)
eclipses = sorted ts of events with kind == lunar_eclipse; check one <= τ_first and one > τ_last
for each calendar year Y of days (ascending):
    taus  = [d + 1 day for d in days if d.year == Y]          # Decision instants
    times = taus + [τ - 1 h for τ in taus] + [τ + 1 h for τ in taus]
    lon[b] = sky.ecliptic_longitudes(eph, b, times) for b in {sun, moon, mercury, venus, mars, jupiter, saturn}
    e      = norm360(lon_moon(τ) - lon_sun(τ))                # degrees, float64
    sin/cos(radians(e)); moon_sign = min(floor(lon_moon/30), 11); sun_sign likewise
    retro_b = wrap180(lon_b(τ+1h) - lon_b(τ-1h)) < 0          # b in RETRO_BODIES
    for (a, b) in DEFAULT_PAIRS, group g: any(aspect_orb(lon_a, lon_b, ang) <= 3.0 for ang in group g)
    since = (τ - latest eclipse <= τ) / 86400 s; to = (earliest eclipse > τ - τ) / 86400 s
X = concat(blocks).astype(float32)                            # one cast (Req 3.9)
```

The yearly block is defined by the year of the Day `t` (so it contains `τ` up to 1 January of `Y+1`). `aspect_orb` is the sky module's scalar function; a vectorised copy of its formula is used for speed and checked against the scalar on every row of the property test (Req 16.13). Two new private helpers mirror `sky._norm360` and `sky._wrap180`; their equality with the sky module's behaviour is tested on edge values (−0.0, 360 − 1e-13, ±180).

Elongation as `sin`/`cos` keeps the cycle continuous. `moon_phase_angle` is not called per Day (it would be a second, unblocked evaluation); Req 16.11 checks agreement.

### Labels (Req 4)

```
o = ohlcv["open"].to_numpy(float64)
up = o[2:] > o[1:-1]                         # length T-2, y_t for t = 0..T-3
y = pd.array(up.astype(int8)) + [NA, NA]     # Int8, index = ohlcv.index
```

### Walk-forward (Req 6)

```
plan = refit_plan(days)
codes = zeros(T, int8); strength = zeros(T, int8); leaf = full(T, -1)
Xv = X.to_numpy()  (float32, C-contiguous)
for r in plan:
    yw = y[0 .. r.train_last]  (int8, no NA, else ValueError)
    if label_transform: yw = label_transform(yw)
    tree = fit_tree(Xv[: r.n_train], yw, model_id=r.model_id, ...)
    lf = tree.estimator.apply(Xv[r.decide_first : r.decide_last + 1])
    codes[...] = leaf_code[lf]; strength[...] = leaf_strength[lf]; leaf[...] = lf
```

`refit_plan` computes `train_last = index(m_M) − LABEL_LAG_DAYS` and asserts `train_last + 1 >= min_rows`. On the Development period: `index(2021-01-01) = 366`, so the first window is rows 0..364 (2020-01-01..2020-12-30, 365 rows); `index(2023-12-01) = 1430`, so the last window is rows 0..1428 (2020-01-01..2023-11-29, 1429 rows).

### fit_tree and exact leaf values (Req 5)

```
est = DecisionTreeClassifier(**TREE_PARAMS).fit(Xw, yw)
lw = est.apply(Xw)
N1 = sum(yw == 1); N0 = sum(yw == 0)
for each leaf L: n1, n0 = counts of yw over lw == L
    p = Fraction(n1 * N0, n1 * N0 + n0 * N1)          # = (n1/N1) / (n1/N1 + n0/N0)
    code = +1 if p > 1/2 else -1 if p < 1/2 else 0
    q = max(p, 1 - p); strength = 0 if q == 1/2 else 1 if q < 11/20 else 2 if q < 3/5 else 3
check |float(p) - est.predict_proba(row of L)[1]| <= 1e-12 for each leaf     (Req 5.5)
rules = horoscope(...)
```

`n1 × N0 + n0 × N1 > 0` always, because a Leaf has at least `min_samples_leaf` rows and both classes are present in the window (Req 5.3).

### Horoscope extraction (Req 9)

Walk `est.tree_` depth-first, left child first. A left edge adds `Condition(f, "<=", thr)`, a right edge `Condition(f, ">", thr)`. Merged bounds per feature: `lo = max` of `>` thresholds, `hi = min` of `<=` thresholds. A row satisfies a rule when, for every condition, `float64(x_f) <= thr` (left) or `float64(x_f) > thr` (right), with `x_f` the row's `float32` value, which is what scikit-learn's `apply` does.

### Rendering templates (Req 9.4)

Groups appear in `FEATURE_NAMES` order, joined with `" AND "`; then `" → "`, the position, and `" (strength s; n1 up, n0 not up in training)"`. Numbers in text are rounded to 0.1; the exact thresholds stay in `bounds` and in the export.

| Feature group | Bound | Text |
|---|---|---|
| `retro_<b>` | `hi < 1` (value 0) / `lo >= 0` (value 1) | "Mars is direct" / "Mars is retrograde" |
| `asp_<a>_<b>_conj` | 0 / 1 | "Jupiter and Saturn are not conjunct" / "Jupiter and Saturn are conjunct (within 3°)" |
| `asp_<a>_<b>_soft` | 0 / 1 | "… are not in a soft aspect" / "… are in a soft aspect (sextile or trine, within 3°)" |
| `asp_<a>_<b>_hard` | 0 / 1 | "… are not in a hard aspect" / "… are in a hard aspect (square or opposition, within 3°)" |
| `moon_sign`, `sun_sign` | integer set `{s : lo < s <= hi}` | "the Moon is in Leo" / "the Sun is in Aries to Cancer" |
| `moon_elong_sin`, `moon_elong_cos` | arcs of `e` allowed by both bounds | "the Moon is waxing" (0°–180°), "waning" (180°–360°), "in the new-moon half of its cycle" (270°–90°), "in the full-moon half of its cycle" (90°–270°); otherwise "the Moon's elongation is 23.6°–156.4° (waxing crescent to waxing gibbous)" |
| `days_since_lunar_eclipse` | `lo`, `hi` | "the last lunar eclipse was more than 12.5 days ago" / "at most 12.5 days ago" |
| `days_to_lunar_eclipse` | `lo`, `hi` | "a lunar eclipse is more than 40.0 days away" / "at most 40.0 days away" |

Body names are capitalised; pairs use the alphabetical order of the feature name. Arcs: `sin e > a` ⇔ `e ∈ (asin a, 180° − asin a)`; `cos e > a` ⇔ `e ∈ (−acos a, acos a)` (mod 360); `<=` is the complement; the arcs of one rule are intersected and printed in ascending start order. Octant names for arc ends: new moon (0°), waxing crescent, first quarter (90°), waxing gibbous, full moon (180°), waning gibbous, last quarter (270°), waning crescent. An empty arc cannot occur for a Leaf that has training rows.

## Why rotations of labels

The question the null answers is: "would the same procedure, trained on history that has no alignment with the sky, earn as much on the real prices?" Three constructions were compared, before any result.

1. **i.i.d. permutation of the labels.** A global permutation puts 2023 labels in 2020 rows, so null models train on the future (hard item 3). A fresh permutation per Training window avoids that, but it destroys the labels' regime structure: in a down-trending year, the real labels come in runs dominated by 0, and a tree fitted on them finds splits on slow features that separate those runs; permuted labels have no runs, so null trees fit only daily noise. The null Machines would then be less persistent than the real Machine, by the same mechanism that makes an i.i.d. day shuffle too narrow for state-window rules (report "What makes this hard", item 2). A per-window permutation also gives every Refit an unrelated label set, so null trees change completely from month to month while the real tree changes little; unstable positions trade more and pay more costs, which pushes the null down and favours the real Machine.
2. **Circular shift of the whole Period's labels.** Keeps regimes and stays stable across refits, but rows `t < k` get labels from the end of the Period: future labels again.
3. **Rotation inside each Training window, with a proportional offset (chosen).** `y' = roll(y_window, k)`, `k = (U × n) // 10^6`. It is a permutation of the window's own Labels, so the class counts are exact and no Label from outside the window is used (Req 10.5, 16.4, 16.5). Runs of labels stay runs, so regime structure is kept, except at one wrap point per window. One `U` per draw gives every Refit of the draw a related alignment: between consecutive Refits the offset grows by about `U × 30 / 10^6` Days (2 to 28 Days), so slow-feature alignments change slowly. Fast features (the Moon) get a new alignment each month, as they would under any null.

A fixed offset `k` for all Refits would be more stable still, but it must satisfy `30 <= k <= n − 30` at the smallest window `n = 365`, which leaves 306 offsets, fewer than the 1000 draws tech.md requires. The proportional offset is the compromise.

**What no label null captures.** Hard item 11: a real Machine can earn from trend persistence through a slow feature, because its recent training labels are the real recent market and the slow feature is still on next month. Every label null replaces those recent labels by labels from another time, so it loses this advantage, and a trend-following Machine could beat it without any astrology. The construction that keeps it is a **shifted sky**: circularly shift the Feature matrix rows against unchanged labels and prices (the Astrologer's shifted-calendar idea). It departs from "label-shuffled" in the steering, so it is offered as open question 2 instead of being chosen here. Requirement 19.2 measures the three nulls' false-positive rates on synthetic regime data so the owner can decide on a measurement.

Shifting labels or features in time is not look-ahead in the market sense for the features (the sky is known in advance), but it would be for labels, which is why the chosen construction rotates only inside each window.

## The Machine in the Holm family

The report's `DEFAULT_FAMILY` already reserves `machine|machine|BTCUSDT|futures|1|dev|direction` and `...|ETHUSDT|...`, so `m = 12` does not change when the Machine is built. Until then they enter with `p = 1` (report Requirement 8.5), which is an upper bound. Spot Machine Tests are descriptive: a SHORT-heavy Machine would be mostly FLAT in spot mode, and adding two near-duplicate Tests would lower `k_max` from 3 to 2 for every member.

| m | k_max (N = 1000) | Family |
|---|---|---|
| 12 | 3 | proposed: 10 Astrologer + 2 Machine |
| 14 | 2 | + 2 spot Machine Tests |
| 24 | 1 | a combined direction + conviction family |

## The Test period (pinned, not run; Requirement 12 as amended 2026-12-02)

The frozen-final-model design is withdrawn (pre-registration A3). The Test period uses the same procedure as the Development period, continued.

- Real Machine: one `walk_forward` over the consecutive span 2020-01-01..2026-10-31, `refit_plan` with the pinned `FIRST_MODEL_MONTH` and `MIN_TRAIN_ROWS`. Each Test-period month M is decided by a tree fitted on every row `t <= m_M − 2`, Development and earlier Test-period rows alike, with the pinned `TREE_PARAMS`, features and mapping. The Development-period Decisions of this run are bit-identical to the Development-period walk-forward, because a model's rows and plan entry do not depend on the span's end (`refit_plan` knows no Period bound; `test_walk_forward_continues_past_a_period_end` checks this on synthetic dates).
- Test null: `N_NULL = 1000` complete continued walk-forwards over the same span, each Training window's Labels rotated by the draw's numerator (Requirement 10), numerators from the Generator of the Test-period key `machine|machine|<asset>|futures|1|test|direction`. The Rotation offset of each window uses that window's own `n`.
- Sharpe of the real run and of every null run is measured on the Test-period Days only, each Period being a separate engine account starting FLAT on its first Day (paper-engine "Resolved decisions" 1).
- `alive` uses report Requirement 12.5 unchanged: dev `holm_pass` and Test-period Sharpe above the median of this null.
- `final_model` (`final-dev`) remains only for the act-3 in-sample display and is never used for a Test-period Decision.
- Seal: the machine module has no Period knowledge and no `unseal_test`; the CLI path of this spec loads OHLCV only for `[DEV_START, DEV_END)`. The continued walk-forward is unit-tested on synthetic dates only and is run once, at the final evaluation. Runtime: the last Test-period window has about 2490 rows; 70 Refits × 1001 runs is roughly twice the Development-period cost per Test (an estimate, not measured).

## The Book of the Machine (Requirement 20; pre-registration section B, binding)

Descriptive act-3 layer, Development period only, labelled in-sample, descriptive and untested. Never a Test, never in a Holm family. Implemented in `src/astral_autopsy/book.py` (pure; no I/O, clock or global random state), tested in `tests/test_book.py`.

### What makes it hard

1. **Look-ahead at window ends.** `r_t` needs `O(t+2)`. A Book learned "up to 2021-12-31" that computed returns on the full frame would use the 2022-01-01 open for `r` of 2021-12-30. The window slices the opens to `[start, end]` *before* computing any return, so `r_t` exists only for `t + 2 <= end`; a property test perturbs every 2022 open and checks the 2020–21 Book is bit-identical, and a second test checks the 2021-12-31 open *is* used (the window is not shorter than pinned).
2. **The Seal.** The development Book's last return needs the 2023-12-31 open; nothing may reach 2024. Every public function of `book` refuses an input frame whose index holds a Day on or after 2024-01-01 (`ValueError`, "sealed"), so no Test-period date can be read, even by accident.
3. **Chance Books must differ only by alignment.** The same code path (`_stats`) computes the real Book and every Chance Book; only the return vector is rotated, so cell counts `n` are identical across the three Books (tested).
4. **Float edge cases.** A loud cell (`n >= 20`) with all-equal returns would give an `sd` that is tiny but not exactly 0 and an absurd `t`; the values are compared (as `report.sharpe` does) and the code raises. `mean = 0` exactly is silent (tested with exact ±0.5 returns).
5. **Three draws, three keys.** The two Chance offsets, the reveal slot and the 1000 strong-cell offsets each come from their own pre-registered key, so none depends on run order.

### Functions

- `sky_cells(machine.decision_longitudes(eph, days))` → int8 frame `sun..saturn` (sign `min(floor(lon/30), 11)`, as the Machine's `sun_sign`/`moon_sign`, checked bit for bit against `machine._year_block`) and `moon_phase` (index 0..7). `machine.decision_longitudes` is a new additive function that reuses the year-block longitude call of `sky_features` (`_year_lons`, factored out unchanged).
- `cell_masks(cells)` → `(92, T)` booleans in `CELLS` order (`sun:aries` … `saturn:pisces`, then `moon_phase:new` … `moon_phase:waning_crescent`).
- `decision_returns(opens)` → `r_t = O(t+2)/O(t+1) − 1`, NaN on the last two Days.
- `learn_book(cells, opens, *, asset, start, end, kind)` and `book_from_returns(cells, r, *, asset)` → `Book` of 92 `CellStat` (`n`, `mean`, `sd` with `ddof = 1`, `t_stat = mean / (sd / √n)`, `label`, `strong`).
- `book_trio(cells, opens, *, asset)` → `BookTrio` (real + two Chance Books in display order, `real_slot`); `real_slot(asset)`; `shift_offsets(K, key, n)`.
- `strong_cell_comparison(cells, opens, *, asset, n=1000)` → real count, the 1000 Chance counts, median, `k`, `(k + 1)/(N + 1)`.
- `doctrine_sentences(book)`, `cell_sentence(cell, asset)`, `doctrine(book, tree_rules)`.
- `doctrine_timeline(trees)`, `body_direction(tree, body)`.

### Interpretations (where section B leaves a choice; the more conservative reading was taken)

1. **Moon phase cells (B1).** "The 8 phase names of the sky index" uses the export's sky-index formula unchanged: `d = floor(e + 0.5) mod 360` of the float64 elongation `e` at `τ_t`, index `((2d + 45) div 90) mod 8`, names `new, waxing_crescent, first_quarter, waxing_gibbous, full, waning_gibbous, last_quarter, waning_crescent`. The formula is re-implemented in `book` (it may not import `export`) and checked on hand values at every boundary.
2. **Window (B2).** "The window" of the development Book is the Days `t` with `2020-01-01 <= t` and `t + 2 <= 2023-12-31` (1459 returns); only opens of `[start, end]` are read.
3. **Strong (B4).** Only a non-silent cell can be strong (`n >= 20`, `mean != 0`, `|t| >= 2`). B4 does not say so explicitly; the reading that never lets a 5-day cell into the doctrine was taken. Silent cells keep their `n`, `mean`, `sd`, `t` for display but never vote.
4. **Chance shifts (B6, B7).** The vector of the `K` known returns is rotated against the cells of the same `K` Days (`r'_t = r_{(t−k) mod K}`, `numpy.roll`, the report's convention); admissible `30 <= k <= K − 30`, no correlation cap (as B6 says); one `rng.choice(adm, size, replace=False)` from the key's Generator, as `report.null_offsets`; every admissible offset if there are fewer than requested (synthetic short windows only; the development window has 1400).
5. **Reveal (B6).** `real_slot = rng.choice(3)` with `rng = default_rng(test_seed_sequence("book|order|<asset>|dev|display"))`, the report's one-`choice`-per-key convention; the two Chance Books fill the other slots in the drawn order of their offsets. The trio export hides `kind` and offsets except inside `reveal`.
6. **Doctrine (B5).** "The depth-3 tree" is the `final-dev` in-sample tree of the same asset (its Horoscope texts). Sentences carry their numbers ("When Mercury walks through Taurus, Bitcoin rises (mean +1.00% a day over 22 days, t = 2.29)."). A Sun cell adds that the Sun's sign is the calendar season (pre-registration A6). The tree rules are attached to the real Book's doctrine only; the Chance Books carry their cell sentences only (attaching the real tree to them would be false). If no cell is strong, one sentence says so.
7. **Timeline (B8).** The implied direction of a body in one monthly tree is the sign of `Σ position × (n1 + n0)` over the Learned rules whose conditions name the body: `benefic` (> 0), `malefic` (< 0), `neutral` (= 0), `absent` (no rule names it). Features name bodies as: `moon_elong_*`, `moon_sign` → Moon; `sun_sign` → Sun; `retro_<b>` → `b`; `asp_<a>_<b>_*` → both; the eclipse distances name no body. A change is any month whose state differs from the previous month's, reported as `direction_change`, `appears` or `disappears`.

### Hand-computed example (tests/test_book.py, `hand`)

30 Days from 2020-01-01; `r = 0.03` for `t = 0..10`, `−0.01` for `t = 11..21`, `−0.02` for `t = 22..27` (28 known returns). Sun Aries, Venus Pisces, Mars Gemini, Saturn Aquarius all 30 Days; Mercury Taurus on Days 0..21, Gemini after; Jupiter Aries on Days 0..18, Taurus after; Moon sign `(i div 3) mod 12`; phase full on Days 0..7, waning gibbous after.

| Cell | n | mean | t | label |
|---|---|---|---|---|
| Sun Aries (and Venus, Mars, Saturn) | 28 | 1/280 | 0.8598 | benefic |
| Mercury Taurus | 22 | 0.01 | √(21/4) = 2.2913 | benefic, **strong** |
| waning gibbous | 20 | −0.007 | −√(0.01862/0.00522) = −1.8887 | malefic (n = 20 is loud) |
| Jupiter Aries | 19 | | | silent (boundary) |
| Mercury Gemini, Jupiter Taurus, full, every Moon sign | ≤ 9 | | | silent |

Votes on its own Days: 5 (Days 0..7), 4 (8..21), 3 (22..29). On three other Days with the cells (Mercury Taurus + waning gibbous), (waning gibbous), (Sun Aries + Mercury Taurus): 0, −1, +2 → FLAT, SHORT, LONG.

## The prophecy test (Requirement 21; pre-registration section C, binding)

A separate pre-registered family of two tests (one per asset, each at 0.05, no Holm across them, per section D). Implemented as `book.prophecy_test(cells, ohlcv, funding, *, asset, n_null=1000)`.

- **Learn (C1):** `learn_book(..., start=2020-01-01, end=2021-12-31)`: Days with `t + 2 <= 2021-12-31` (729 returns).
- **Apply (C1):** every non-silent cell that holds on Day `t` (2022-01-01..2023-12-31, 730 Days) votes ±1; `numpy.sign` of the sum is the position code.
- **Engine and metric (C1, C2):** a Positions frame with `rule_id = "book-prophecy"` through `engine.run` on the OHLCV and daily funding of 2022-01-01..2023-12-31 only, `EngineConfig("futures", 1)` with the default costs (other settings are refused). Sharpe by `report.run_metrics` over the 729 daily returns of that run, FLAT Days included.
- **Null (C2):** `report.circular_shift_null(codes, market, cfg, "book|prophecy|<asset>|futures|1|dev2223|direction", n_null=1000)`: the report's own code, so `MIN_SHIFT_DAYS = 30`, `MAX_SHIFT_CORRELATION = 0.5` and the seed derivation are shared. `report.p_value` gives `p = (k + 1)/(N + 1)`; `held = Fraction(k + 1, N + 1) < 1/20`, compared exactly.
- **C5:** `sign_keep(learn, late)` with `late` = the Book of Days `2022-01-01 <= t`, `t + 2 <= 2023-12-31`; and `driver_breakdown(learn, cells of 2022–23)`.
- **C3/C4:** `next_step` text from `held`. The frozen whole-development Book of C3 is the real Book of the trio (same procedure, `t + 2 <= 2023-12-31`); its commit before the seal is lifted is a later, manual step. No test-period code exists.
- **C6:** `test_guard_book_and_prophecy_keys_stay_out_of_the_family` (tests/test_book.py) and the earlier `test_machine_never_unseals_and_book_keys_stay_out_of_the_family` (tests/test_machine.py).

### Interpretations

8. **Prophecy account.** The 2022–23 run is its own engine account that starts FLAT on 2022-01-01, as each Period is (paper-engine resolved decision 1); the Decision of 2023-12-31 is never filled, so no 2024 open is needed. If the 730 positions are all equal, the circular-shift null is degenerate: the test is reported `untestable` and **not held**.
9. **Sign keep (C5).** "Keeps its sign" = the same label in the 2022–23 Book. A labelled cell that is silent in 2022–23 is counted apart (`n_silent_late`) and does not keep its sign.
10. **Driver breakdown (C5), defined before any real number.** Groups: Sun; Moon (its 12 sign cells and 8 phase cells); fast inner planets (Mercury, Venus, Mars); slow planets (Jupiter, Saturn). For each group, `vote_sum` = the sum over the 730 Days of the votes of that group's cells, `n_votes` = the number of votes cast, and `share = vote_sum / total vote sum` (signed: a share can be negative or above 1 when groups cancel; `None` when the total is 0). The text names a group as "driving" the result only when its `|vote_sum|` is the largest, with no tie; for the slow planets and the Sun it says plainly that they are date/regime labels or the season.

### The `machine-dev` CLI step

`python -m astral_autopsy machine-dev --date YYYY-MM-DD [--out-dir results] [--data-root ...]` loads only `[DEV_START, DEV_END)` market data, the ephemeris, `sky.detect` over `[τ_first − 400 d, τ_last + 400 d)` (Req 3.7; astronomy only), the Feature matrix and the decision longitudes, then `cli.machine_dev_payload` (pure orchestration): per asset the walk-forward, the four dev Tests through `report.evaluate_rule` with `label_shuffle_null` (N = 1000), the in-sample run (labelled `in_sample`), the trio and reveal, the doctrine, the strong-cell comparison, the timeline and the prophecy test. It writes `results/machine-dev-<date>.json` atomically; the date comes from `--date`, never from the clock. The four Machine Verdicts are written before the Holm family is applied (`holm_applied: false`, `family_member` flags the two futures keys); merging them into the m = 12 family is the dev report's job (task 11). Stage timings are logged and stored in `meta.stage_seconds` (Req 15). Tested on synthetic development-length data only (`n_null = 2`, `n_strong = n_prophecy = 10`); never run on real data before the next run.

## Runtime

Estimates, not measurements (scikit-learn is not installed yet; Req 15.4 measures them first).

| Step | Count per Test | Estimated unit cost | Estimate |
|---|---|---|---|
| `fit_tree` (365..1429 rows × 20, depth 3) | 36 × 1000 | 0.5–2 ms | 18–72 s |
| `apply` on window (leaf counts) and on month | 72 × 1000 | ~0.05 ms | ~4 s |
| leaf → code/strength lookup, Fraction work (≤ 8 Leaves) | 36 × 1000 | ~0.05 ms | ~2 s |
| `engine.returns_fast` batch (1000, 1461) | 1 | 1.5 s (paper-engine Req 12.2) | 1.5 s |

About 25–80 s per Test, 2–5 minutes for the four Development-period Tests in one process. The Feature matrix (about 1461 × 20 × 4 bytes = 117 KB per Period) is computed once (`sky.detect` over the padded range plus 7 bodies × 3 instants × 1461 Days of longitudes, a few seconds). A Test's null code matrix is `(1000, 1461)` `int8`, 1.4 MB, kept in memory for the cloud sample.

Design for speed without changing any setting: `float32` C-contiguous `X` (no copy inside scikit-learn), slicing `X[: n_train]` (a view), leaf lookups as `numpy.take` on small arrays, one engine batch per Test. Optional process pool over draws in the CLI; each draw depends only on its `U`, so the output is identical for any worker count (Req 14.5).

Fallback if a draw takes over 150 ms (Req 15.4): first the process pool; then the in-house depth-3 tree of open question 1, which can exploit that only the 30 newest rows change between Refits. Neither changes a pinned setting.

## Worked examples

All expected values are re-derived in the tests with `fractions.Fraction` or integers. The inputs are made up.

### (A) Labels

Opens `[100, 102, 101, 103, 103]` (`T = 5`): `y_0 = [101 > 102] = 0`, `y_1 = [103 > 101] = 1`, `y_2 = [103 > 103] = 0` (tie), `y_3 = y_4 = NA`. Changing any `high`, `low` or `close` leaves them unchanged; changing `O_4` changes only `y_2`.

### (B) Development-period refit plan

36 Model months, `wf-2021-01` to `wf-2023-12`. `wf-2021-01`: `m = 2021-01-01` (index 366), window rows 0..364 (2020-01-01..2020-12-30, 365 rows), Decisions 2021-01-01..2021-01-31. `wf-2023-12`: `m = 2023-12-01` (index 1430), window rows 0..1428 (..2023-11-29, 1429 rows), Decisions 2023-12-01..2023-12-31 (the engine drops the last). Days 2020-01-01..2020-12-31 (366) are FLAT. Computed from dates only.

### (C) Leaf shares, positions and strengths

Training window `N1 = 60`, `N0 = 40`. `p = n1 N0 / (n1 N0 + n0 N1)`.

| n1 | n0 | p | position | q | strength | unweighted share |
|---|---|---|---|---|---|---|
| 20 | 10 | 800/1400 = 4/7 ≈ 0.5714 | LONG | 4/7 | 2 | 2/3 |
| 12 | 8 | 480/960 = 1/2 | FLAT | 1/2 | 0 | 3/5 |
| 28 | 22 | 1120/2440 = 28/61 ≈ 0.4590 | SHORT | 33/61 ≈ 0.5410 | 1 | 0.56 |
| 33 | 18 | 1320/2400 = 11/20 | LONG | 11/20 | 2 (edge, inclusive) | 0.647 |

The second row is the hidden-SHORT case: `predict` would return class 0. The fourth is exactly on the 0.55 edge, where the float `1320/2400` and the decimal 0.55 must not be compared in floating point. (These counts illustrate the arithmetic; real Leaves have at least 60 rows.)

### (D) Rotation of ten labels

`y = [1, 1, 0, 0, 1, 0, 1, 0, 0, 1]`, `k = 3`: `roll(y, 3) = [0, 0, 1, 1, 1, 0, 0, 1, 0, 1]`. Five ones before and after. `y'_3 = y_0`, `y'_0 = y_7` (the wrap).

### (E) Rotation offsets

| U | n = 365 | n = 1429 |
|---|---|---|
| 82 192 (`U_MIN`) | 30 000 080 // 10^6 = 30 | 117 452 368 // 10^6 = 117 |
| 500 000 | 182 | 714 |
| 917 808 (`U_MAX`) | 334 999 920 // 10^6 = 334 (`n − k = 31`) | 1 311 547 632 // 10^6 = 1311 (`n − k = 118`) |

### (F) A two-leaf tree

400 rows; every feature constant except `retro_mars`; 240 rows with `retro_mars = 0` (160 up, 80 not up) and 160 rows with `retro_mars = 1` (40 up, 120 not up). `N1 = N0 = 200`, so the weights are equal. The only possible split is `retro_mars <= 0.5`; neither child can split further. Leaf 1 (left): `p = 160 × 200 / (160 × 200 + 80 × 200) = 2/3`, LONG, `q = 2/3`, strength 3. Leaf 2 (right): `p = 1/4`, SHORT, `q = 3/4`, strength 3. Rendered:

- `IF Mars is direct → LONG (strength 3; 160 up, 80 not up in training)`
- `IF Mars is retrograde → SHORT (strength 3; 40 up, 120 not up in training)`

## Verification against reality

- **Sky features** (Req 17.3): Mercury, Venus, Mars, Jupiter and Saturn retrograde periods of 2020 (Mercury 17 Feb–10 Mar; Venus 13 May–25 Jun; Mars 9 Sep–13 Nov; Jupiter 14 May–13 Sep; Saturn 11 May–29 Sep), checked at instants at least two Days from each station; the Jupiter–Saturn conjunction of 21 Dec 2020; the Sun in Pisces on 10 Mar and in Aries on 1 Apr 2020; the penumbral lunar eclipse and full moon of 10 Jan 2020. Dates are from standard almanacs, quoted from memory in this session and not re-checked online; the tests check them against de421 through the features, and a failure is investigated, never "fixed" by moving a date.
- **Consistency with the sky module** (Req 16.11 to 16.13): elongation against `moon_phase_angle`, Mercury against `is_retrograde`, every flag against scalar `ecliptic_longitude` and `aspect_orb`.
- **Financial alignment**: example (A) and Req 16.2 tie the Label to the engine's fill convention; an extra unit test runs `engine.run` on synthetic candles with a one-Day LONG Decision and checks that its gross P&L sign (before costs) equals `y_t`.
- **Leaf arithmetic**: example (C) by hand; Req 5.5 compares exact shares with scikit-learn's `predict_proba` on every Leaf of every fit.
- **Calibration** (Req 19): synthetic no-effect data for the false-positive rate; synthetic regime data to measure the clock effect for open question 2.

## Testing strategy

`tests/test_machine.py`; synthetic builders in `tests/machine_synth.py` (feature matrices with realistic domains and slow runs, opens from a seeded random walk). No test reads `data/cache/` or touches the Test period. Ephemeris tests use the `ephemeris` fixture of `tests/conftest.py`.

- **Hand examples**: `test_example_a_labels` … `test_example_f_two_leaf_tree`.
- **Properties** (Req 16): `test_prop_walk_forward_known_labels_only` (a recording `label_transform` that captures row indices), `test_prop_no_lookahead_through_prices`, `test_prop_determinism` (plus one subprocess check), `test_prop_rotation_keeps_class_balance`, `test_prop_rotation_stays_in_window`, `test_prop_features_use_no_market_data`, `test_prop_rules_match_model`, `test_prop_text_follows_bounds`, `test_prop_mapping`, `test_prop_identity_null_equals_real`, `test_prop_moon_elongation`, `test_prop_retrograde_matches_sky`, `test_prop_aspects_match_scalar_orb`, `test_prop_feature_span_independence`.
- **Reality checks** (Req 17.3): `test_reality_2020_sky_facts`.
- **Validation**: one test per `ValueError` (non-UTC or gapped days, missing eclipse coverage, window below `min_rows`, one-class window, NA label inside a window, `codes` differing from `real_codes`).
- **Purity guards**: AST check that `machine.py` imports only the allowed modules (Req 14.3), and contains no `open(`, `Path.write`, `datetime.now`, `time.time`, `random`, `np.random.seed`, `os.environ`, `print`, `unseal_test`, `api_key`, `/order`; that `sky_features` and its helpers reference no `open`/`high`/`low`/`close` column names.
- **Calibration** (Req 19): `@pytest.mark.calibration`, outside the 60-second budget.
- **Integration** (Req 18.4): `@pytest.mark.integration`, structure only.

## Known limitations

- The label nulls cannot reproduce trend-following through slow sky features (hard item 11, open question 2).
- Proportional Rotation offsets drift by up to 28 Days between Refits, so null trees are somewhat less stable than the real tree; a fixed offset would allow only 306 draws.
- 2020 is FLAT for the Machine, so its Development-period test uses 1095 trading Days and has less power than the Astrologer's; the report's detection limit shows this through `n_active`.
- The conviction "probability" is a class-balanced Leaf share, not a calibrated probability.
- Ordinal sign features cannot isolate a sign range that wraps from Pisces to Aries in one split.
- Tree tie-breaking and threshold placement are only promised stable within one scikit-learn version; the version is recorded.
- Text thresholds are rounded to 0.1; the exact values are in `bounds` and in the export.
- Funding and costs are not part of the Label; the Label is direction only, so a Leaf can be "right" on direction and still lose after costs.
