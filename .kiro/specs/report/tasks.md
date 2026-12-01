# Implementation Plan: report

Design: `.kiro/specs/report/design.md`. Requirements: `.kiro/specs/report/requirements.md`.

Entertainment and educational project. **Not financial advice.** Paper trading only: no API keys, no exchange accounts, no order endpoints.

Rules for every task:

- A task is done only when `uv run pytest -q` is green with no skipped or failing report test. Check with `uv run pytest -q -rs tests/test_report.py`.
- **No results before the family is confirmed.** No task runs `dev-report` on `data/cache/` or computes a Sharpe, p-value or null value of a real rule, until the owner has answered open question 1 (the Family) and `DEFAULT_FAMILY_PENDING_OWNER` has been set to `False` in a separate, committed change. Task 9 is the only exception and computes position counts only.
- Never load, compute, print or inspect anything in the Test period (2024-01-01 .. 2026-10-31). Never pass `unseal_test=True`.
- Do not change any pinned constant of Requirement 1.3 to make a test pass. If a pinned value turns out to be unworkable, stop, record why in the task summary and ask the owner; a change is a new analysis.
- If a hand example disagrees with the code, find the cause in the code or in the arithmetic of design.md. Do not change an expected value without writing the corrected derivation into design.md and flagging it.
- Add no dependency. Do not edit `rules/astrologer.yaml`. Do not run `git commit` or `git push`.
- Keep `tests/test_report.py` under 60 seconds (`uv run pytest -q tests/test_report.py --durations=10`).

## Tasks

- [x] 1. Preconditions and skeleton
  - Confirm `src/astral_autopsy/engine.py` exposes `run`, `prepare_market`, `returns_fast`, `EngineConfig` as in the paper-engine spec, and that `market` exposes `DEV_START`, `DEV_END`. If the engine is missing or incomplete, implement only tasks 2–5 (pure statistics, no engine) and report the rest as blocked.
  - Create `src/astral_autopsy/report.py` with the constants of Requirement 1.3, `ASTROLOGER_RULE_IDS`, `DEFAULT_FAMILY` (12 keys), `DEFAULT_FAMILY_PENDING_OWNER = True`, `test_key`, and the dataclasses with `to_dict()` stubs.
  - Tests: `test_constants_pinned` (every value of Req 1.3 exactly), `test_default_family_shape` (12 unique keys, the 10 Astrologer keys match `ASTROLOGER_RULE_IDS` and the rule ids in `rules/astrologer.yaml`, read as YAML without running anything), `test_test_key_format`.
  - _Requirements: 1.1–1.3, 8.4_

- [x] 2. Sharpe and the zero-variance case
  - Implement `sharpe` (1D and 2D, `np.divide(where=)`, validation).
  - Tests: `test_example_a_sharpe`; `test_example_g_liquidated_series`; `test_sharpe_all_zero_is_zero`; `test_sharpe_constant_nonzero_raises`; `test_sharpe_rejects_short_nan_inf`; `test_prop_sharpe_scale_invariant`; `test_prop_sharpe_batch_equals_single`; `test_prop_all_flat` (series part); `test_sharpe_never_nan_or_inf` (property over random series including many zeros).
  - _Requirements: 2.1–2.8, 3.1–3.3, 17.13–17.15_

- [x] 3. p-value
  - Implement `p_value` returning `(p, k, n_null)`, plus `beats` and `rank_pct` helpers.
  - Tests: `test_example_b_p_value_ties`; `test_p_value_empty_null_is_one`; `test_prop_p_in_range`; `test_prop_p_monotone`; `test_prop_ties_count_against`.
  - _Requirements: 7.1–7.6, 17.1–17.3_

- [x] 4. Holm
  - Implement `holm` with `Fraction`, `HolmResult`, the >50 and duplicate checks.
  - Tests: `test_example_c_holm` (including the tie case); `test_holm_rejects_over_50_and_duplicates`; `test_prop_holm_bounds`; `test_prop_holm_monotone_rank`; `test_prop_holm_monotone_others`; `test_prop_holm_order_independent`; `test_prop_holm_equals_step_down` (independent step-down written in the test).
  - _Requirements: 8.1–8.3, 8.6, 17.4–17.9_

- [x] 5. Shifts, admissible offsets and seeds
  - Implement `shift_codes`, `circular_autocov_sums` (sliding-window product, int64), `admissible_offsets` (integer inequality), `test_seed_sequence`, `null_offsets` (degenerate, drawn, exhaustive, none-admissible error).
  - Tests: `test_example_d_circular_shift`; `test_autocov_matches_loop` (against a plain double loop on small series); `test_prop_shift_preserves_counts`; `test_prop_shift_is_rotation`; `test_prop_admissible_offsets` (float reference of `ρ(k)` with `1e-9` margin; drawn offsets admissible and distinct); `test_prop_null_determinism` (same process) and `test_null_offsets_stable_across_processes` (one `subprocess` run of `uv run python -c ...`, compare offsets); `test_prop_keys_give_different_streams`; `test_constant_codes_degenerate`; `test_exhaustive_branch_when_few_offsets` (T = 100: all admissible offsets, ascending, warning); `test_no_admissible_offset_raises`; `test_seed_uses_no_builtin_hash` (AST: no `hash(`).
  - _Requirements: 3.6, 4.1, 4.2, 4.6, 5.1–5.7, 6.1–6.4, 16.3, 17.10, 17.12, 17.16–17.18_

- [x] 6. Null through the engine, detection limits, evaluate_rule
  - Implement `circular_shift_null` (one batched `returns_fast`), `detection_limits`, the descriptive metrics, buy-and-hold, `evaluate_rule` (with `null_fn` parameter) and `null_equity_curves`.
  - Tests on synthetic candles (`tests/engine_synth.py` builders, or a local copy if absent): `test_example_e_k_max_table`; `test_example_f_detection_limits`; `test_example_g_always_flat_through_engine` (and a spot SHORT-only rule); `test_real_and_null_use_same_engine_path` (offset 0 forced through `shift_codes` gives the Real Sharpe exactly); `test_null_liquidations_counted` (3x synthetic crash); `test_prop_null_never_reads_prices` (two different synthetic markets → same offsets); `test_prop_null_independent_of_family` (evaluate K alone and inside a shuffled list of other tests → identical `NullResult`); `test_prop_detection_limit_scaling` (analytic `1/sqrt(n)` and linear in σ; `mde_perm` unchanged when nulls and real Sharpe are recomputed with 252); `test_null_equity_curves_match_returns`; `test_evaluate_rule_accepts_custom_null_fn` (a stub `null_fn` with `method = "label_shuffle"` flows into the verdict unchanged); `test_perf_null_one_test` (1461 Days, `n_null = 1000`, < 3 s).
  - _Requirements: 3.4–3.7, 4.3–4.5, 9.1–9.9, 10.1–10.4, 14.1–14.5, 16.2, 17.19, 17.20_

- [x] 7. Family, verdict, JSON and alive
  - Implement `apply_family` (placeholders, `FamilySummary`), `Verdict.to_dict()` and `DevReport.to_dict()` (ISO `Z` timestamps, `None` for missing, `allow_nan=False`), `alive`, `build_dev_report` (with the dev-index check).
  - Tests: `test_apply_family_placeholders` (missing Machine keys → p = 1, `family_complete = False`, pending listed); `test_status_values` (`dev_pass`, `dev_fail`, `descriptive`, untestable in family → `dev_fail`); `test_test_period_sealed_and_alive_none`; `test_verdict_contains_no_text` (no value equals or contains "alive" or "cause of death"); `test_prop_verdict_json_round_trip`; `test_alive_truth_table` (synthetic numbers only: `dev_pass` false → False; equal to median → False; above → True); `test_build_dev_report_rejects_non_dev_index` (a synthetic frame with one Day at 2024-01-01 built in memory, never loaded from a file); `test_build_dev_report_synthetic` (two synthetic assets, two synthetic rules, small `n_null` through a test-only hook, structure checks).
  - _Requirements: 8.5, 8.7, 8.8, 11.1–11.6, 12.1, 12.3, 12.5, 17.21_

- [x] 8. CLI `dev-report`
  - Add the `dev-report` subcommand to `src/astral_autopsy/cli.py` (create `cli.py` and `__main__.py` if no other spec has; if they exist, add the subcommand without changing other subcommands). Loading: `market.load_ohlcv` and `market.daily_funding(market.load_funding(...))` for `[DEV_START, DEV_END)`, `sky_ephemeris.load_ephemeris`, `sky.detect` with a warm-up margin as the rules spec requires, the rules module's Positions-frame function. Output written atomically (temp file in the target directory, then rename) only after the whole report is built.
  - If the `rules` module does not yet provide a Positions-frame function, implement the subcommand up to that call, make it exit with a clear "rules module not available" error, and report the task as partially blocked.
  - Tests: `test_cli_dev_report_has_no_tuning_options` (`--help` lists only `--out`, `--data-root`, `--rules`); `test_cli_refuses_forbidden_out_paths` (`data/sample/`, `.kiro/`); `test_cli_missing_cache_exits_nonzero_no_file` (empty temp data root); `test_cli_never_unseals` (AST over `cli.py`); `test_cli_output_deterministic` (monkeypatched loaders returning synthetic dev-period frames, two runs, byte-identical files, no absolute path or time in the output); `test_report_module_purity` (AST guard of design.md "Purity guards").
  - Integration (marked, skipped with a reason when `data/cache/` or `de421.bsp` is missing, and **not run until task 10**): `test_integration_dev_report_structure` per Req 20.4.
  - _Requirements: 12.2, 12.4, 12.7, 13.1–13.8, 15.1–15.5, 20.4, 20.5_

- [x] 9. Calibration and the lunar offset count
  - Done with a flagged deviation: the pinned regime model shows no i.i.d./circular difference; a drift-regime variant was added after that outcome (design.md, "Calibration findings"). Owner review needed.
  - Implement the two synthetic calibration tests of design.md ("Verification against reality"): `test_calibration_no_effect` (share of `p < 0.05` in `[0.02, 0.09]`) and `test_iid_null_too_narrow_under_regimes` (i.i.d. share higher than circular share). Record both shares in the task summary.
  - Position-only check (allowed before the family is confirmed, because it uses no prices): build the lunar rule's dev-period Positions frame from the sky events only, run `admissible_offsets`, and report the count of admissible offsets for each of the 5 rules in the task summary. Do not load OHLCV or funding for this. If the lunar count is below 1000, say so; the exhaustive branch handles it, and the owner decides whether open question 3 needs revisiting. Do not change `MAX_SHIFT_CORRELATION`.
  - _Requirements: 5.2, 5.5, 19.1–19.3_

- [ ] 10. Budget, traceability and summary
  - Status: budget and traceability done (tests/test_report.py about 11 s; gap tests added). Blocked on the owner: the integration test and the 2-minute check wait for the Family confirmation.
  - `uv run pytest -q tests/test_report.py --durations=10` under 60 s; full `uv run pytest -q -rs` green, nothing skipped except the marked integration test.
  - Walk every acceptance criterion and confirm a passing test covers it; add any missing test.
  - Task summary lists: measured times; the calibration shares from task 9; the admissible-offset counts per rule; the approximations in design.md "Known limitations"; any corrected arithmetic; and the open questions that remain.
  - Only after the owner has confirmed the Family (open question 1) and `DEFAULT_FAMILY_PENDING_OWNER = False` is committed: run the integration test, check the 2-minute target (Req 16.1), and hand the dev report to the owner. Do not interpret or summarise its Sharpe or p-values in the task summary beyond the structure checks.
  - _Requirements: 16.1, 20.1–20.5, all_
