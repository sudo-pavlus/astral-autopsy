# Implementation Plan: paper-engine

Design: `.kiro/specs/paper-engine/design.md`. Requirements: `.kiro/specs/paper-engine/requirements.md`.

Entertainment and educational project. **Not financial advice.** Paper trading only: no API keys, no exchange accounts, no order endpoints.

Rules for every task:

- A task is done only when `uv run pytest -q` is green with no skipped or failing engine test. Check with `uv run pytest -q -rs tests/test_engine.py`.
- Synthetic candles and funding only. The engine tests never read `data/sample/` or `data/cache/`, never load the Test period, and never run a backtest on real data. No real-data backtest is part of this plan.
- Add no dependency: numpy, pandas, pytest and Hypothesis come from the sky-events scaffolding. Do not edit `rules/astrologer.yaml`. Do not run `git commit` or `git push`.
- If a hand-computed example disagrees with the engine, find the cause in the code or in the arithmetic of design.md. Do not change an expected value to make a test pass without writing the corrected derivation into design.md and flagging it in the task summary.
- Keep `tests/test_engine.py` under 30 seconds (`uv run pytest -q tests/test_engine.py --durations=10`).

## Tasks

- [ ] 1. Preconditions and skeleton
  - Confirm `pyproject.toml`, `src/astral_autopsy/__init__.py` and `tests/conftest.py` (Hypothesis profiles) exist from the sky-events scaffolding. If not, stop and report instead of creating a competing scaffold.
  - Create `src/astral_autopsy/engine.py` with the constants, `EngineConfig` (with `__post_init__` validation and the `kb`, `ks` properties), `Liquidation`, `MarketArrays` and `EngineResult` dataclasses. `run`, `prepare_market` and `returns_fast` raise `NotImplementedError`.
  - Tests: `test_constants_exposed`, `test_config_defaults`, `test_config_is_frozen`, `test_config_rejects_bad_mode`, `test_config_rejects_bad_leverage` (0, 4, 2.0, `True`, `"2"`), `test_config_rejects_spot_leverage`, `test_config_rejects_bad_costs` (−1e-9, 0.05, NaN, inf, `True`), `test_config_rejects_bad_initial_equity`, `test_cost_factors` (`kb = 0.0015005`, `ks = 0.0014995` for defaults, exact with `Fraction` of the inputs).
  - _Requirements: 1.2–1.5, 2.1–2.6_

- [ ] 2. Synthetic builders and the Reference loop (tests only)
  - `tests/engine_synth.py`: `make_ohlcv(rows)` from `(O, H, Lo, C)` tuples with a 2020-01-01 UTC Day index; `make_positions(index, decisions, rule_id="test-rule", reasons=None)`; `make_funding(index, rates)` in the `daily_funding` schema; the Hypothesis strategies of design.md ("Testing strategy").
  - `tests/engine_reference.py`: `reference_run(...)` exactly as the design's "Reference loop", returning equity, fills (Day, side, action, units, fill price) and the liquidation tuple.
  - Tests: `test_reference_examples_a_to_e` (the Reference loop alone reproduces every number of the worked examples, computed with `Fraction`); `test_prop_synth_ohlc_valid` (generated candles satisfy Req 3.3).
  - This task checks the design's arithmetic before any engine code exists.
  - _Requirements: 14.2, 14.3_

- [ ] 3. Input validation and `prepare_market`
  - Implement `_validate_ohlcv`, `_validate_funding`, `_validate_positions`, `_encode` (with the Spot mapping) and `prepare_market` (read-only arrays, `cum_of` with the leading 0, zeros for funding in spot).
  - Tests, one per case: non-UTC or naive index; missing Day; duplicate Day; one-row frame; missing price column; zero, NaN or inf price; `low > min(open, close)`; positions index shifted by one Day (message names both lengths and the first differing Day); missing positions column; `long`, `None`, NaN and `BUY` positions (message lists the bad values); two rule ids; empty rule id; a non-string `reason_event_id`; futures with `funding=None`; futures funding missing one Day; futures funding NaN; spot with `funding=None` accepted; spot with a broken funding frame accepted and ignored; validation order (Req 3.12); inputs not mutated.
  - _Requirements: 1.6, 1.7, 3.1–3.12, 10.1_

- [ ] 4. Kernel: positions, segments, spot path, all-FLAT
  - Implement `_kernel` steps 1–4, 6, 8 and 9 for the no-liquidation case, and `returns_fast` with `_check_codes`, the 1D/2D handling, chunking at 256 rows and the `market.mode == cfg.mode` check.
  - Tests: `test_example_a_spot_long_round_trip` (returns only, through `returns_fast`); `test_prop_all_flat` (Req 13.9); `test_returns_fast_rejects_bad_codes` (length, ndim, float dtype, value 2); `test_returns_fast_rejects_mode_mismatch`; `test_last_decision_ignored` (changing only the last decision changes nothing).
  - _Requirements: 4.1–4.4, 5.1, 5.3–5.5, 6.1–6.5, 6.8, 6.9, 10.2, 10.3, 12.4_

- [ ] 5. Kernel: closes, flips, funding
  - Implement step 5 (closing factor) and the funding terms; check that spot ignores funding.
  - Tests through `returns_fast`: `test_example_b_short_with_funding`, `test_example_c_flip`; `test_spot_short_is_flat` (an all-SHORT spot run equals all-FLAT); `test_prop_spot_equals_futures_1x_long` (Req 13.14).
  - _Requirements: 4.8, 4.9, 5.2, 5.6, 7.1–7.6_

- [ ] 6. Kernel: liquidation
  - Implement step 7 (checks (a), (b), (c), intraday), the first-Day selection per row, death masking, and the `where=` division.
  - Tests: `test_example_d_3x_intraday_liquidation`, `test_example_d_survives_at_67`, `test_example_e_short_price_doubles`, `test_example_e_gapped_short`; `test_liquidation_boundary_exact` (2x long, zero costs and funding, entry open 100 so `P_liq = 50` exactly: `Lo = 50.0` liquidates, `Lo = 50.000001` does not; the same for a 2x short at `H = 150.0`); `test_close_gap_liquidation` (check (a): a position that would close at an open that gaps through its liquidation price is liquidated, and its closing fill is not executed); `test_close_cost_liquidation` (check (b): costs larger than the remaining equity; `c` near the 0.05 bound and the price just above `P_liq`); `test_no_warnings_on_liquidation` (`np.errstate(all="raise")` and `warnings` as errors); `test_spot_never_liquidates` (spot long through a 99% fall).
  - _Requirements: 6.7, 8.1–8.5, 8.7–8.10, 11.5_

- [ ] 7. `run`: ledger, fills, trades, liquidation record
  - Implement `run` on top of `_kernel`: `held`, `equity`, `returns`, `ledger`, `fills` (loop over fill Days only), `trades` (`signal`, `liquidation`, `open_at_end`), `Liquidation`. Empty frames keep columns and dtypes.
  - Tests: every worked example through `run`, checking the full fills and trades tables, the ledger columns and the liquidation record (Req 14.1); `test_fills_trace_decision_day` (`rule_id` and `reason_event_id` come from the decision Day row); `test_open_at_end_has_no_exit_fill`; `test_dead_account_ignores_later_decisions`; `test_empty_result_schemas`.
  - _Requirements: 1.1, 1.3, 1.4, 4.5–4.7, 4.10, 4.11, 8.6, 9.1–9.6_

- [ ] 8. Correctness properties
  - One `test_prop_*` per criterion of Requirement 13, max 100 examples, `deadline=None`, `T <= 60`: `test_prop_money_conservation`, `test_prop_never_negative`, `test_prop_spot_long_flat_1x`, `test_prop_exposure_at_entry`, `test_prop_liquidation_exactly_at_price`, `test_prop_dead_stays_dead`, `test_prop_fills_at_next_open`, `test_prop_no_look_ahead`, `test_prop_all_flat` (from task 4), `test_prop_determinism`, `test_prop_fast_path_equals_run` (single and batches of up to 8 rows, `numpy.array_equal`), `test_prop_matches_reference_loop`, `test_prop_scale_invariance`, `test_prop_spot_equals_futures_1x_long` (from task 5), `test_prop_inputs_untouched`.
  - Check that the generators actually reach the interesting cases: record with `hypothesis.event` the share of examples with a liquidation, a gapped liquidation, a flip and a funding sign change, and confirm in the task summary that each is above 5% (`uv run pytest tests/test_engine.py --hypothesis-show-statistics`). If not, adjust the generators, not the properties.
  - _Requirements: 10.4–10.7, 11.1, 13.1–13.15_

- [ ] 9. Purity guards and performance
  - AST and source checks of design.md ("Purity guards"); `test_engine_imports_allowed_only`; `test_engine_has_no_io_clock_random_or_logging`; `test_engine_has_no_exchange_or_key_code`.
  - `test_perf_single`, `test_perf_batch`, `test_perf_run` on synthetic 1461-Day candles after one warm-up call. If a target is missed, profile and fix the kernel; do not relax the target without recording the measured times and the reason in the task summary.
  - _Requirements: 11.2–11.4, 12.1–12.4, 15.4_

- [ ] 10. Budget check, traceability and summary
  - `uv run pytest -q tests/test_engine.py --durations=10` under 30 seconds; full `uv run pytest -q -rs` green with nothing skipped.
  - Walk every acceptance criterion in requirements.md and confirm a passing test covers it; add any missing test.
  - Task summary lists: the measured times; the generator coverage shares from task 8; the approximations in design.md "Known limitations"; any design arithmetic that had to be corrected; and the open questions in requirements.md that remain.
  - _Requirements: 15.1–15.4, all_
