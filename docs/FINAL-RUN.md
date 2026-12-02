# The final run

Entertainment and educational project. **Not financial advice.** There is no scientific evidence that astrology
predicts returns. **Paper trading only**: no exchange accounts, no API keys, no order endpoints.

This page describes the single evaluation of the sealed test period, 2024-01-01 to 2026-10-31. The owner runs it
once, by hand. Until then no code has loaded, computed or shown any test-period market value. The command exists
and is tested on synthetic data only (`tests/test_final.py`). It has never been run on real data.

## The command

```
uv run python -m astral_autopsy final --i-am-the-owner-and-this-is-the-single-final-run --date YYYY-MM-DD
```

- `--date` is the run date. It names the output file (`results/final-<date>.json`). The clock is never read, and
  the date must be 2026-11-01 or later.
- `--data-root DIR` is optional. The default is the market module's usual resolution: `$ASTRAL_AUTOPSY_DATA`,
  else `data/cache/`.
- The owner flag must be typed in full. Abbreviations are rejected.
- There is no option for N, seeds, family, period, leverage or rules.

## Prerequisites

1. **A clean, committed tree.** `git status` must show nothing: no modified files and no untracked files. The
   command checks this with `git status --porcelain --untracked-files=all` and records `git rev-parse HEAD`.
2. **All suites green** on that commit (`uv run pytest -q`). A skipped or failing test means stop.
3. **The development results are the committed ones**: `results/dev-report-2026-12-02.json` and
   `results/machine-dev-2026-12-02.json`, the files the export already uses.
4. **The test-period cache files are present**, each with its Binance Vision `.CHECKSUM` sidecar, for every month
   2024-01 to 2026-10 and both symbols. The development months 2020-01 to 2023-12 must be there too, because the
   Machine's walk-forward starts on 2020-01-01:
   - `data/cache/raw/<SYMBOL>/<SYMBOL>-1d-YYYY-MM.zip` and `....zip.CHECKSUM`
   - `data/cache/funding/<SYMBOL>/<SYMBOL>-fundingRate-YYYY-MM.zip` and `....zip.CHECKSUM`

   Do not open, list or hash these files beforehand. The market loader checks every file against its sidecar
   when it reads it, and the run stops on the first mismatch or missing month.
5. **`de421.bsp`** is in the ephemeris cache. The sky (astronomy only) is computed before any market file is read.
6. **Time.** The Machine's test-period Chance is 1000 complete walk-forwards from 2020-01 to 2026-10 (70 monthly
   trees each) per asset and mode: 4 × 1000 × 70 = 280 000 tree fits, against 4 × 1000 × 36 for `machine-dev`.
   Expect roughly twice the `machine-dev` runtime. This has not been measured.

## What the command checks, in this order

Nothing is read until the first check passes. No market file is opened until all of them pass. A refusal writes
nothing and exits non-zero with the reason on stderr.

| # | Check | Exit |
|---|---|---|
| 1 | The owner flag is given. Nothing else is read. | 2 |
| 2 | `--date` is given and is an ISO date on or after 2026-11-01. | 2 |
| 3 | No `results/final-record.json` and no `results/final-*.json` exists. | 4 |
| 4 | The git working tree is clean, and HEAD is known. | 4 |
| 5 | `rules/astrologer.yaml` has the sha256 that the development report pinned (`meta.rules_sha256`). | 4 |
| 6 | The development report names `results/machine-dev-2026-12-02.json` with that file's sha256, and holds a `dev_pass` or `dev_fail` status for each of the 12 family keys. | 4 |
| 7 | The rule file holds exactly the five pre-registered rule ids. | 4 |
| 8 | The market loader reads every file without error (after the sky is computed). | 3 |
| 9 | The continued walk-forward reproduces, day for day, the committed development-period Machine codes of `machine-dev`. | 6 |

`final.load_test_market` is the only function in the package that passes `unseal_test=True`, and only the `final`
subcommand calls it. An AST test enforces both.

## What it computes

The statistics were pinned before any result (report Requirement 12.5 and 12.6, machine Requirement 12 as amended,
pre-registration A3). Nothing else is computed.

- **Astrologer**, five rules × BTCUSDT, ETHUSDT × futures and spot, at 1x: the test-period Sharpe, and the
  test-period Chance null. The null uses the development method (circular shifts, `MIN_SHIFT_DAYS = 30`,
  correlation cap 0.5) with the `...|test|direction` key. On 1035 days it takes the exhaustive branch: every
  admissible offset is used once, at most 976 of them.
- **Machine**, both assets × futures and spot, at 1x: the same monthly expanding walk-forward, continued from
  2020-01-01 through 2026-10. Each test-period month's tree is fitted on every row t ≤ m − 2, with no change of any
  setting. Its null is 1000 continued walk-forwards with window-rotated labels, with numerators drawn for the
  `...|test|direction` key. Real and null Sharpe values are measured on the test-period days only.
- For the **12 family members** (futures, 1x): `alive = dev_pass and test_sharpe > median(test null)`, strictly.
  All 12 are `dev_fail` in the development report, so by this rule every `alive` is `false`. The test values are
  still computed and reported as description.
- The **spot runs** are descriptive: `status: descriptive`, `alive: null`.
- **Not computed**: no prophecy test (C4: the prophecy held for neither asset in 2022–2023), no conviction test
  (conviction is descriptive only, decisions of 2026-12-02, item 2), and no test-period p-value, Holm correction
  or detection limit.

The buy-and-hold reference for the test period, in the same mode, is included as `reference_only`.

## What it writes

Two new files. Neither may already exist; both are opened in exclusive-create mode.

1. `results/final-<date>.json`. `meta` holds the disclaimer, the label, the pinned constants, the paths and sha256
   of the rules, the development report and `machine-dev`, git HEAD and the library versions. `tests` holds one
   block per test (24 blocks). Each block has the run's metrics, its daily equity at 1x, the full null (Sharpe
   values in drawn order, offsets or rotation numerators, quantiles, median), a cloud of the first 100 null equity
   curves sampled weekly, and buy-and-hold. `summary` and `machine` hold the counts and model months.
2. `results/final-record.json`: `{schema, path, sha256 (of the results file), git_head, rules, dev_report,
   machine_dev, versions, date}`.

On stdout it prints both paths with their sha256, then the block for `rules/vigil.yaml`:

```
final_evaluation_record:
  path: results/final-record.json
  sha256: <sha256 of results/final-record.json>
```

The Vigil hashes the file named in `path`, which is the record. The record in turn pins the results file.

The output is deterministic: the same commit, data and environment give the same bytes.

## After the run

1. **Commit the two files at once**, with nothing else in the commit, for example
   `git add results/final-<date>.json results/final-record.json` and a message naming the date. Push. Git history
   is the evidence that the run happened once.
2. **The site.** Rebuild the export (`uv run python -m astral_autopsy build --out web/data`) once the export can
   read the final file (see below), and commit `web/data/`.
3. **The Vigil.** Copy the printed `final_evaluation_record` path and sha256 into `rules/vigil.yaml` and commit
   it before `goes_live_on`. `live-update` then passes its final-evaluation gate. The pre-live loader
   (`vigil_store.load_prelive_sources`, still a stub) is written next, followed by go-live. When the pre-live loader
   gains its own `unseal_test=True`, the seal guard in `tests/test_final.py` (one function in the package) has to
   name it as the second allowed function, in the same reviewed change.

## What must never happen after it

- No second run. The command refuses while any `results/final-*.json` exists. Do not delete, rename or regenerate
  either file to get around this.
- No change to any rule, constant, feature, seed, family or null method, and no rerun "with a fix". A defect found
  later is reported next to the result as a defect. It does not lead to a new final run.
- No new test-period statistic presented as a verdict: no p-value hunting, no other leverage, no subset of months.
- No text implying that a strategy is profitable going forward or that the planets move markets.

## What the export must still do (not built yet)

The export currently writes `{"status": "sealed"}` in every `test` block. To show the final results, it must:

1. Read `results/final-record.json` if it exists. Check that `sha256(results file) == record.sha256` and that the
   record's rules, dev report and machine-dev sha256 equal the export's own inputs. Refuse to build on any mismatch.
   If the record is absent, keep every block `{"status": "sealed"}` exactly as today.
2. Load nothing from the market for the test period. Every test-period number comes from the final file, so the
   export never lifts the seal.
3. Fill the certificates: for each family member, `test_period = {status: "evaluated", sharpe, null_median,
   null_n, null_method, alive}` and the verdict's `alive`. Spot certificates and runs get the same numbers labelled
   descriptive.
4. Fill the Chance files' `test` blocks from `tests[*].test.null` (the null Sharpe values for the histogram, and
   their quantiles) and `tests[*].test.cloud` (the first `CLOUD_SAMPLE_SIZE` null equity curves, sampled every
   7th day plus the last day, with their `day_index`).
5. Fill the run files' `test` blocks from `tests[*].test.metrics` (`total_return`, `max_drawdown`, `trade_count`,
   liquidation), `tests[*].test.equity` (the daily equity curve at 1x) and `buy_and_hold`. The final file holds
   only 1x runs. A 2x or 3x test-period view would need engine runs in the export on test-period prices, which
   would lift the seal a second time. Leave those views sealed, or add them to `final` before the run.
6. Generate the death-certificate words from these numbers only (`alive` true or false, Sharpe against the median),
   never from pre-written text.
7. Be tested with a synthetic final file and record in a tmp tree, as `tests/test_final.py` does.
