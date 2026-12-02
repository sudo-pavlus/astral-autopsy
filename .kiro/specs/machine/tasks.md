# Tasks: machine

Status of every requirement in `requirements.md`. "done" means implemented and covered by a passing test in
`tests/test_machine.py` or `tests/test_report.py`; "open" means not built or not verified.

No task below may load, compute, print or inspect anything in 2024-01-01..2026-10-31, and no task prints or
asserts a real-data Machine Sharpe, p-value or position count.

- [x] 1. Public API and types (Req 1) — done.
- [x] 2. scikit-learn 1.9.1 pinned, imported only by `machine` (Req 2) — done (`test_sklearn_version_recorded`, `test_only_machine_imports_sklearn`).
- [x] 3. Sky features at the Decision instant, float32, year blocks (Req 3) — done; checked against 2020 sky facts (Req 17.3) when `de421.bsp` is present.
- [x] 4. Open-to-open Labels, two missing at the end (Req 4) — done (example A, engine P&L sign test).
- [x] 5. Depth-3 tree, exact leaf shares checked against `predict_proba` (Req 5) — done. Added this run: `_fit_core` also checks that `apply()` routes exactly `tree_.n_node_samples` training rows to each Leaf, so a routing fault and a share fault give different errors.
- [x] 6. Monthly expanding walk-forward, rows `t <= m_M − 2` (Req 6) — done (properties 16.1, 16.2).
- [x] 7. Position and strength from exact shares (Req 7) — done (example C, property 16.9).
- [x] 8. The Machine's Signal (Req 8) — done (`test_to_signal_and_engine`).
- [x] 9. The Horoscope (Req 9) — done (properties 16.7, 16.8, template tests).
- [x] 10. Window-rotation label null (Req 10) and `report.label_shuffle_null` — done (16.4, 16.5, 16.10).
- [ ] 11. Place in the report and the Holm family (Req 11) — partial: the family keys and guard are done; the CLI does not yet run the Machine's two dev Tests through `build_dev_report` (`cli.py` has no Machine step). Open.
- [x] 12. Test period, continued walk-forward (Req 12, amended) — code done and tested on synthetic dates only (`test_walk_forward_continues_past_a_period_end`); never run. The final-evaluation CLI step is open and belongs to the final run.
- [x] 13. In-sample display (Req 13.1, 13.2, 13.4) — done in `machine`. 13.1's engine run and 13.3's export label belong to the CLI/export step: open.
- [x] 14. Determinism, purity, boundaries (Req 14) — done (in-process and fresh-process determinism, AST/import checks).
- [ ] 15. Runtime budget (Req 15) — open: per-Test timings on the real Development period have not been recorded in this run.
- [x] 16. Correctness properties (Req 16) — done.
- [x] 17. Hand-computed examples A–F and reality checks (Req 17) — done.
- [x] 18. Test budget (Req 18) — done: `tests/test_machine.py` 79 passed in 50 s (calibration deselected).
- [x] 19. Calibration (Req 19) — done, run once on 2026-12-02 (200 machines × 99 draws, seeds `CAL_SEED`): no-effect share p < 0.05 = 0.0250 (bound [0.02, 0.09], passes). Regime/clock measurement (no bound): window_rotation 0.0700, iid_per_window 0.0500, shifted_sky 0.0500. Runtime 643 s.
- [ ] 19a. Intermittent leaf-share mismatch seen once in an earlier calibration run — open, not reproduced. The calibration run above passed; 1500 direct fits showed a worst share error of 1.7e-15 (tolerance 1e-12); repeated, reversed-order and copied-input `_fit_core` calls on calibration windows were bit-identical. Kept as `test_fit_core_reproducible_on_calibration_windows` (fast) and `test_fit_core_reproducible_stress` (`slow`). Root cause unknown.
- [x] 20. The Book of the Machine (Req 20; pre-registration section B) — code and tests done on synthetic data and the 2020 ephemeris checks (`src/astral_autopsy/book.py`, `tests/test_book.py`, 29 passed); `machine.decision_longitudes` added. Interpretations 1–7 in design.md. Never run on real market data.
- [x] 21. The prophecy test (Req 21; pre-registration section C) — code and tests done on synthetic data only (`book.prophecy_test`; C5 sign keep and driver breakdown; C6 guard in both test files). Interpretations 8–10 in design.md. Never run on real data; C3's frozen Book and exploratory test-period test do not exist and must not be built before the dev result says "held".
- [ ] 22. `machine-dev` CLI step — written and tested on synthetic development-length data (`cli.machine_dev_payload`, exit codes 2/3, AST seal check). Open: the real run (next run), its runtime record (Req 15.2–15.4), and merging the two futures Machine Verdicts into the m = 12 Holm family (task 11).
