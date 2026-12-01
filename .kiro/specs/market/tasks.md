# Implementation Plan: market

Entertainment and educational project. **Not financial advice.** Paper trading only: no API keys, no exchange accounts, no order endpoints.

Rules for every task:

- Each task ends with `uv run pytest -q` green, with no skipped or failing market test except the integration test when `data/cache/` is absent.
- Never pass `unseal_test=True`, never load, print or inspect any row from 2024-01-01 onward, and never print real prices or funding rates.
- Do not edit `rules/astrologer.yaml`. Do not run `git commit` or `git push`.
- Add no dependency. pandas, numpy, pytest and Hypothesis come from the sky-events scaffolding.
- Keep `tests/test_market.py` under 10 seconds (check with `uv run pytest -q tests/test_market.py --durations=5`).

## Tasks

- [x] 1. Preconditions and module skeleton
  - Confirm `pyproject.toml` (src layout, uv) and `src/astral_autopsy/__init__.py` exist. If the sky-events tasks have not created them yet, stop and report instead of creating a competing scaffold.
  - Register the `integration` pytest marker in `pyproject.toml` under `[tool.pytest.ini_options]`.
    (Not done: this session was not allowed to edit `pyproject.toml`. `tests/test_market.py` silences the unknown-marker warning until the orchestrator adds `markers = ["integration: needs data/cache (development period only)"]`.)
  - Create `src/astral_autopsy/market.py` with the constants (`SYMBOLS`, `DEV_*`, `TEST_*`, `LAB_*`, `FUNDING_JITTER_TOLERANCE`, `SAMPLE_MONTHS`, `DATA_ENV_VAR`) and the five exception classes.
  - Tests: constants equal the hand-computed epochs in design.md ("Verification against reality"); exception hierarchy.
  - _Requirements: 1.2, 1.4, 13.7_

- [x] 2. Argument validation and the Seal (no I/O)
  - Implement `_check_symbol`, `_check_range`, `_check_seal` in the order of Requirement 5.8.
  - Tests: unknown and lower-case symbols; non-datetime; naive; `+02:00`; `ZoneInfo("UTC")` accepted; non-midnight; `t0 >= t1`; outside the Lab range; `unseal_test="yes"` raises `TypeError`.
  - Property `test_prop_seal_holds`: any Day-aligned range touching `[TEST_START, TEST_END)` with `data_root=<tmp>/does-not-exist` raises `SealedPeriodError` (proves the Seal fires before root resolution). Max 50 examples.
  - _Requirements: 1.3, 5.2–5.8, 9.1–9.4, 12.11_

- [x] 3. Data root resolution
  - Implement `resolve_data_root` (argument, then `ASTRAL_AUTOPSY_DATA`, then `<repo>/data/cache`), returning the source label.
  - Tests with `monkeypatch`: each source wins in order; empty env var ignored; a missing directory raises `MissingDataError` naming path and source.
  - _Requirements: 2.1, 2.2, 2.5, 13.4_

- [x] 4. Month planning
  - Implement `plan_months(t0, t1, dataset)`.
  - Tests: one-day range; range ending exactly at a month start; `t1 = TEST_START` gives no 2024 month; funding adds the previous month except at `LAB_START`; year boundary 2020-12 → 2021-01.
  - _Requirements: 3.2, 7.6, 9.5_

- [x] 5. Checksum parsing and verification
  - Implement `parse_checksum`, `verify_checksum`.
  - Create `tests/market_synth.py` with `write_month(...)` (zip or csv, checksum `ok` / `bad` / `missing` / `wrong-name`).
  - Tests: sha256 of `b"abc"` equals the known digest; upper-case hex accepted; malformed line, wrong file name, missing sidecar and mismatch each raise `ChecksumError` with path and both digests.
  - Property `test_prop_checksum_catches_corruption`: flip any one byte of a synthetic file, expect `ChecksumError`. Max 50 examples, files in a `TemporaryDirectory` inside the test.
  - _Requirements: 3.5–3.8, 12.12, 13.3_

- [x] 6. Month file access
  - Implement `month_path` and `read_month_bytes` (zip member check, in-memory read).
  - Tests: zip and csv both present raises `DataValidationError`; missing file raises `MissingDataError` with the expected path; zip with two members or a wrong member name raises; no file is extracted to disk (directory listing unchanged).
  - _Requirements: 3.1, 3.3, 3.4, 3.9, 3.10_

- [x] 7. Epoch normalisation
  - Implement `normalise_epoch_ms` with integer floor division and the 2017–2100 range check.
  - Tests: `1735689600000000 → 1735689600000`; `1735775999999999 → 1735775999999`; seconds (`1577836800`) and nanoseconds raise.
  - Property `test_prop_unit_rule` (Requirement 12.1), default-sized but capped at 50 examples.
  - _Requirements: 4.2, 4.3, 12.1_

- [x] 8. Kline parsing and schema
  - Implement `parse_klines(raw, source)`.
  - Tests on a hand-built 3-row CSV with known values: exact index (`2020-01-01..03`, `datetime64[ns, UTC]`, name `ts_utc`), exact columns, dtypes and values; a 2025-style microsecond file parses to the same Days; 11-field row, 13-field row, header row, and a non-midnight `open_time` or wrong `close_time` each raise `DataValidationError` naming the row.
  - _Requirements: 4.1–4.7_

- [x] 9. OHLCV validation and `load_ohlcv`
  - Implement `validate_ohlcv` and assemble `load_ohlcv`.
  - Tests on synthetic roots: missing Day, duplicate Day, Day in the wrong month file, NaN, zero price, `low > min(open, close)`, `high < max(open, close)`, negative volume, taker volume above total.
  - Properties: `test_prop_bad_candle_rejected` and `test_prop_gap_or_duplicate_rejected` (Requirements 12.5, 12.6), `deadline=None`, max 30 examples.
  - _Requirements: 1.6, 1.7, 5.1, 6.1–6.7, 12.5, 12.6_

- [x] 10. Funding parsing, snapping and `load_funding`
  - Implement `snap_funding_ms`, `parse_funding`, `validate_funding`, and assemble `load_funding`.
  - Tests: `1735689600015` snaps to `1735689600000`; Jitter of −2 ms on 2020-02-01 00:00 stored in the January synthetic file is returned for `t0 = 2020-02-01`; Jitter of 61 s raises; wrong header; duplicate instant; interval 5 h rejected; an interval change from 8 h to 4 h passes the gap rule; a missing event fails it; `|rate| >= 0.05` and NaN rejected; negative rates kept negative.
  - Properties: `test_prop_snapping` (12.7) and `test_prop_funding_sign_preserved` (12.10), max 50 examples.
  - _Requirements: 7.1–7.11, 12.7, 12.10_

- [x] 11. `daily_funding`
  - Implement the pure aggregation with the calendar Day-assignment rule.
  - Tests: three 8-hour events land on their own Day; a 00:00 event belongs to the Day it starts; a Day with no event raises; an event outside `[t0, t1)` raises `ValueError`; wrong schema raises `ValueError`.
  - Properties: `test_prop_funding_conservation` (12.8), `test_prop_day_assignment` (12.9), `test_prop_daily_funding_pure` (12.14), max 50 examples.
  - _Requirements: 8.1–8.7, 12.8, 12.9, 12.14_

- [x] 12. Sample regeneration and CLI
  - Implement `regenerate_sample`; add the `sample` subcommand to `cli.py` (create a minimal argparse `cli.py` and `__main__.py` only if they do not exist).
  - Tests on a synthetic cache in a temp dir: outputs byte-identical to the zip members; `.csv.CHECKSUM` contents correct; two runs byte-identical; a 2024 month raises `SealedPeriodError` before any read; only `sample_root` is written.
  - _Requirements: 9.8, 10.3–10.6_

- [x] 13. Generate the real Sample slice
  - Run `uv run python -m astral_autopsy sample --cache data/cache --out data/sample`. Check only file names, row counts (31, 29, 31 klines per Symbol; funding counts) and Day coverage. Do not print rows.
  - Confirm from the cache provenance whether the klines are spot or `futures/um`, then write `data/sample/README.md` (source URLs, months, source zip digests copied from the cache `.CHECKSUM` files, "unmodified", disclaimer).
  - Confirm `data/sample/` is not gitignored and `.kiro/` is still not gitignored.
  - _Requirements: 10.1, 10.2, 10.7_

- [x] 14. Sample-backed properties
  - Properties on `data_root=SAMPLE_ROOT`: `test_prop_exact_days` (12.2), `test_prop_range_additivity` for all three functions (12.3), `test_prop_ohlc_invariants` (12.4), `test_prop_determinism` (12.13). Max 50 examples each.
  - Example tests: 2020-02-29 present; 91 rows for `[2020-01-01, 2020-04-01)`; `daily_funding` covers all 91 Days for `[2020-01-01, 2020-04-01)`.
  - _Requirements: 10.8, 12.2–12.4, 12.13_

- [x] 15. Boundaries and guards
  - `ast` checks: `market.py` imports nothing from the forbidden lists (network libraries, other project modules); `sky.py` imports neither `pandas` nor `market`.
  - Literal scan of `src/` and `tests/` for `unseal_test=True` (needle built by concatenation).
  - A socket guard fixture (monkeypatch `socket.socket.connect` to raise) wraps the loader tests.
  - _Requirements: 9.7, 11.1–11.8_

- [x] 16. Integration test over the Development period
  - `@pytest.mark.integration` test, skipped with a reason when `data/cache/` is missing: both Symbols, `[DEV_START, DEV_END)`; 1461 OHLCV rows each; `load_funding` and `daily_funding` pass validation for every Day; `regenerate_sample` into a temp dir matches `data/sample/` byte for byte. No price or rate is printed or asserted.
  - With the cache present, run it and confirm it passes (not skipped). Record in the task summary: the min and max funding Jitter on dev data (timestamps only), whether any `funding_interval_hours` other than 8 appears in dev, and whether the gap rule held.
  - _Requirements: 13.5–13.8_

- [x] 17. Budget check and summary
  - `uv run pytest -q tests/test_market.py --durations=5` under 10 seconds; full `uv run pytest -q` green.
  - Task summary lists: the untested `unseal_test=True` branch, the 2020-01-01 negative-Jitter edge, the interval-semantics result from task 16, and the open questions from requirements.md that remain.
  - _Requirements: 13.1, 13.2_
