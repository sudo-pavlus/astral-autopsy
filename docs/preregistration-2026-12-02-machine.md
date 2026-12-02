# Machine pre-registration (2026-12-02)

Committed before any Machine model is fitted on market data and before any Book of the Machine or prophecy number
is computed. At the time of this commit no Machine, Book or prophecy result exists (the machine module does not exist
yet; `results/dev-report-2026-12-01.json` holds the two Machine tests as `p = 1` placeholders). Decisions taken by the
orchestrator under the owner's rule for technical and statistical defaults, with the owner's approvals relayed from
the main session; product and pre-registration changes approved by the owner are marked as such.

Nothing here changes `rules/astrologer.yaml`, the Astrologer's five rules, the Holm family of m = 12, the statistical
constants of the report, or the seal on the test period (2024-01-01 to 2026-10-31).

## A. The Machine test (answers to night-report Q11 and machine spec open questions)

| # | Question | Decision | Source |
|---|---|---|---|
| 1 | Dependency | `scikit-learn==1.9.1` (BSD-3-Clause, released 2026-09-10), pinned in `pyproject.toml` and `uv.lock`. Transitive: scipy 1.18.1, joblib 1.6.0, threadpoolctl 3.8.0, cloudpickle 3.1.3 (all BSD-3-Clause), narwhals 2.30.0 (MIT). | owner approval |
| 2 | Procedure | As `.kiro/specs/machine`: depth-3 decision tree with the pinned `TREE_PARAMS`, the 20 sky-only features, monthly expanding walk-forward, 2020 as warm-up (FLAT; first model 2021-01), label `O(t+2) > O(t+1)`, the model for day s sees only rows t ≤ s − 2. Frozen as written. | owner approval |
| 3 | Test period | **Continued walk-forward, no frozen single model.** In the test period the same monthly expanding walk-forward continues, retraining on labels as they become known (t ≤ s − 2), with no tuning and no change of any setting. This replaces the spec's frozen final model (Requirement 12, resolved decision 8, open question 3). Its test-period null is the same window-rotation null applied to the continued walk-forward, with rotation numerators drawn for the `…|test|direction` key. Nothing of the test period is computed before the final evaluation. | owner approval (changes a pre-registered setting before any result) |
| 4 | Class weights | `"balanced"`; the "probability" is the class-balanced leaf share, labelled `class_balanced_leaf_share`, never a calibrated probability. | owner approval |
| 5 | Seeds | Rotation numerators from `report.test_seed_sequence(test_key)`, as the report. Tree `random_state = MACHINE_TREE_SEED = 20261201`. | spec |
| 6 | Features | The spec's 20, including `sun_sign`. The Sun's sign changes on nearly the same dates every year, so a split on it is a split on the calendar month: a "Sun in X" rule is a seasonal (calendar) effect, not an astrological one. The docs and the act-3 text must say this plainly. | owner approval |
| 7 | Chance for the Machine | The spec's within-window label rotation, `N_NULL = 1000` complete walk-forward retrainings. If the runtime is too long, measure and report; N is never cut silently. | owner approval |
| 8 | Holm | The Machine fills the two reserved family slots (BTCUSDT, ETHUSDT, futures, 1x, direction). m = 12 is unchanged and now complete. | spec |
| 9 | Conviction | Probability → 1x/2x/3x as fixed in BRIEF is computed and shown as **descriptive** only. Its family and null are not decided: open question for the owner. | open |
| 10 | Report changes | The additive report changes of the machine design (open question 6): `NullResult.max_shift_correlation` may be `None` for a label null, an optional `details` mapping, a way for `build_dev_report` to receive the Machine's positions and `null_fn`, and the Machine's own runtime budget. | technical default |
| 11 | Act-3 output | The fitted trees printed as readable "horoscope" rules (every leaf as an IF–AND rule that provably matches the model, machine Requirement 9), for every walk-forward month and the last development-period tree, with how often each rule fired. Generated in Python and exported as text. No deeper "demonstration" tree (open question 7): not built. | owner approval |

## B. The Book of the Machine (descriptive; never in any Holm family)

The narrative layer of act 3, "the Machine writes a new astrology". Everything in this section is computed on the
development period 2020-01-01 to 2023-12-31 only. It is in-sample, descriptive and untested, except the prophecy
test of section C.

**B1. Cells.** 92 cells: each of Sun, Moon, Mercury, Venus, Mars, Jupiter, Saturn in each of the 12 tropical signs
(84 cells), plus the Moon in each of the 8 phase names of the sky index (8 cells). Sign and phase are taken at the
decision instant τ_t (00:00 UTC of day t+1), as the Machine's features. Aspects are not cells.

**B2. Statistic.** For a day t, the return is the one the Machine's decision of day t earns, `r_t = O(t+2)/O(t+1) − 1`
(open to open, before costs). For each asset and cell: `n` = number of days t (with a known r_t) in the window on
which the cell holds, `mean` = mean of r_t over those days, `t_stat = mean / (sd / √n)` with the sample standard
deviation (ddof = 1).

**B3. Silent cells.** A cell with `n < 20` days is **silent**. Fixed before any table is computed.

**B4. Labels.** A non-silent cell is **benefic** if `mean > 0`, **malefic** if `mean < 0`, silent if `mean = 0`
exactly. No other threshold. A cell is **strong** if `|t_stat| ≥ 2`.

**B5. Doctrine text.** Generated from the strong cells only, ordered by `|t_stat|`, at most 7 sentences, in
astrological language ("When Mars walks through Gemini, Bitcoin bleeds"), followed by the depth-3 tree's rules as
text, and labelled "in-sample, descriptive, not tested".

**B6. The two Chance Books.** Two further Books built by exactly the same procedure on returns circularly shifted
against the sky calendar, with offsets drawn as the report's circular-shift null (`MIN_SHIFT_DAYS = 30`, the same
correlation cap is not applicable to a return series and is not used), from
`report.test_seed_sequence("book|chance|<asset>|dev|display")`. The three Books are exported in a fixed order; the
position of the real Book among the three is drawn from `report.test_seed_sequence("book|order|<asset>|dev|display")`
and stored in the data as the reveal. The browser only shows it.

**B7. Is there anything there?** For each asset, the number of strong cells in the real Book is compared with the
number of strong cells in each of 1000 Chance Books (offsets drawn without replacement as in B6 from
`report.test_seed_sequence("book|strong|<asset>|dev|descriptive")`). Reported: the real count, the median Chance
count, and the share of Chance Books with at least as many strong cells, `(k + 1) / (N + 1)`. Descriptive, no
verdict.

**B8. Doctrine over time.** From the monthly walk-forward trees (section A), a timeline of the rules: for each body
that appears in a rule, the months in which its implied direction changes (e.g. "Mars went from malefic to benefic
in 2022-03"). Descriptive.

## C. The prophecy test (pre-registered; a separate family, never merged into m = 12)

Approved by the owner. Fixed before any Book or prophecy number is computed.

**C1. Learn and apply.** The prophecy Book is the Book of section B learned on the days t whose return is fully known
by 2021-12-31 (`t + 2 ≤ 2021-12-31`, from 2020-01-01). It is applied to the days 2022-01-01 to 2023-12-31: each day,
every non-silent cell that holds casts a vote, +1 benefic, −1 malefic; the position is LONG if the sum is positive,
SHORT if negative, FLAT if zero. Mode futures, 1x, the same engine, costs and funding as every other test.

**C2. Metric and null.** The annualised Sharpe of that position series over 2022-01-01 to 2023-12-31 (all days,
including FLAT days), compared with Chance: the report's circular-shift null on that position series, `N = 1000`,
`MIN_SHIFT_DAYS = 30`, the same correlation cap `MAX_SHIFT_CORRELATION = 0.5`, seeds from
`report.test_seed_sequence("book|prophecy|<asset>|futures|1|dev2223|direction")`, one-sided
`p = (k + 1) / (N + 1)`. The Book **held** for an asset only if `p < 0.05`. Making money is not the criterion.
Each asset is its own test; this family is separate from the Astrologer/Machine Holm family and from the menu.

**C3. If it held (for an asset).** Freeze one Book learned on the whole development period (days with
`t + 2 ≤ 2023-12-31`) with exactly the same procedure, and commit it before the seal is lifted. Then one separate
**exploratory prophecy** test for that asset on 2024-01-01 to 2026-10-31, run once together with the final
test-period run, with the same metric, the same null and the same pass criterion (`p < 0.05`). It is reported
separately as exploratory and is not in the m = 12 family. The cell threshold, the labelling, the vote and the bodies
are never adjusted after seeing 2022–2023.

**C4. If it did not hold.** No test-period prophecy test is added for that asset. Act 3 states that the Book's
2022–2023 success, or its failure, is what Chance also produces.

**C5. Reporting, whatever the outcome.** Report also how many benefic/malefic labels of the 2020–21 Book keep their
sign in a Book learned on 2022–23 alone, and which kinds of cells drove the result. Slow bodies (Jupiter, Saturn) are
mostly date or regime labels, the Sun's sign is the season and the Moon is fast: if the result is driven by the slow
bodies or the Sun, say so plainly.

**C6. Guard.** A unit test fails if any prophecy or Book key enters the report's `DEFAULT_FAMILY` or changes its
m = 12.

## D. What stays open for the owner

- The conviction question's family and null (A9).
- Whether the two prophecy tests (one per asset) should be corrected for each other (Holm over 2); pre-registered
  here as two separate tests at 0.05, as the owner's rule states.
