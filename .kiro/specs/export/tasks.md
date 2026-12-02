# Implementation Plan: export

Design: `.kiro/specs/export/design.md`. Requirements: `.kiro/specs/export/requirements.md`. Data contract: `.kiro/specs/app/design.md`, "Data contract (`web/data/`)".

Entertainment and educational project. **Not financial advice.** Paper trading only: no API keys, no exchange accounts, no order endpoints.

Rules for every task:

- Write the task's tests first, see them fail for the right reason, then implement. A task is done only when `uv run pytest -q` is green with no skipped or failing test; check with `uv run pytest -q -rs tests/test_export.py`.
- Never load, compute, print or inspect anything in the test period (2024-01-01 .. 2026-10-31). Never pass `unseal_test`. Sky longitudes for 2024–2027 are astronomy and allowed.
- Do not edit `rules/astrologer.yaml`, `docs/astrologer-sources.md`, `results/dev-report-2026-12-01.json`, any pinned constant of `report`, or any file under `web/` except by running the real export in task 14 into `web/data/`.
- Add no dependency (the shape checker is hand-written; `decimal`, `gzip`, `hashlib`, `json` are standard library). Do not run `git commit` or `git push`.
- If a hand-computed value or an astronomy reference disagrees with the code, find the cause; do not change an expected value without writing the corrected derivation into design.md and flagging it in the task summary.
- Keep the ephemeris-based export tests within 90 s in total (`uv run pytest -q tests/test_export.py --durations=10`).
- Report every unverified point (estimates, references not yet confirmed) in the task summary.

## Tasks

- [ ] 1. Preconditions, skeleton, build configuration and canonical JSON
  - Confirm that `report` exposes `build_dev_report`, `DevInputs`, `DevReport`, `evaluate_rule`, `apply_family`, `null_equity_curves`, `shift_codes`, `sharpe`, `position_codes`, `CLOUD_SAMPLE_SIZE`; `engine` exposes `run`, `prepare_market`, `returns_fast`, `EngineConfig`; `rules` exposes `parse_rule_file`, `build_sky_context`, `positions`, `SYNTHETIC_WINDOW_PREFIX`; `sky` exposes `ecliptic_longitudes`, `moon_phase_angle`, `SUPPORTED_BODIES`, `SIGNS`. Stop and report if one is missing.
  - Create `src/astral_autopsy/export.py` with the module docstring (disclaimer), `BuildConfig`, `DEFAULT_BUILD_CONFIG`, `Problem`, `canonical_json`, the schema-name constants and empty section stubs.
  - Add the public alias `report.run_metrics = report._run_metrics` with a docstring (design "Report additions"); no other report change.
  - Tests: `test_build_config_matches_constants`; `test_canonical_json`; `test_run_metrics_alias_is_same_function`.
  - _Requirements: 1.2, 4.1, 4.2_

- [ ] 2. Rounding and Display formatters
  - Implement `q`, `milli`, `fmt_num`, `fmt_sharpe`, `fmt_multiple`, `fmt_signed_pct`, `fmt_pct`, `fmt_price`, `fmt_price_usdt`, `fmt_p`, `fmt_p4`, `fmt_detection`, `fmt_int`, `fmt_day`, the `lon10`/sign split, the phase-name bins, and `format_sign_degree`.
  - Tests: `test_prop_q_half_up`; `test_display_cases` (every rounding case listed under design "Hand-computed financial case E1"); `test_prop_fmt_p_matches_fraction`; `test_prop_lon10_split`; `test_phase_name_bins` (45 integer degrees per name, 338..22 is New Moon); `test_format_sign_degree_all_inputs`; `test_no_negative_zero_strings` (Hypothesis over small negative values).
  - _Requirements: 5.1–5.5_

- [ ] 3. Text generator
  - Implement `_T` templates and `_render` (str-only values) exactly as design "Text rules", the event labels, the séance table, the forbidden-phrase list and a `numbers_in(text)` helper used by tests and by `validate`.
  - Tests: `test_render_rejects_non_str`; `test_certificate_texts_by_status` (dev_fail, dev_fail untestable, dev_pass, descriptive, descriptive untestable, with placeholder Display strings); `test_texts_forbidden_phrases` (every template rendered with placeholder values; a planted forbidden phrase is caught); `test_seance_texts_have_no_numbers`; `test_family_text_pending_and_complete`.
  - _Requirements: 13.5–13.7, 14.1, 14.3, 14.4_

- [ ] 4. Sky snapshots (ephemeris)
  - Implement `sky_year_lons(eph, year)` (n_days + 1 instants at 00:00 UTC) and the pure `_sky_year_payload(year, lons)` and `_sky_index_payload(cfg)`.
  - First confirm each date of design "Astronomy references" against a published table and cite it in the test docstring; if a date cannot be confirmed, say so in the task summary and keep only the confirmed ones plus the Mercury-vs-events check.
  - Tests (slow, session-scoped lons for 2020 and the two 2026/2027 snapshot days only): `test_sky_year_moon_phase_references`; `test_sky_year_retrograde_references`; `test_sky_year_retro_definition` (flag equals the sign of the wrapped daily change for every body and day of 2020); `test_sky_year_phase_matches_moon_phase_angle`; `test_sky_year_sun_sign_2020_01_01`; `test_sky_year_shape` (366 days in 2020, no `retro` for Sun and Moon, all ints in range). Synthetic-lons tests (fast): `test_sky_payload_wraps_at_360`, `test_sky_index_order`.
  - _Requirements: 5.4, 7.1–7.5, 7.7_

- [ ] 5. Events file
  - Implement `event_longitudes(eph, items)` (batched per body), synthetic-id parsing, the selection of design R10, merging and `_events_payload`.
  - Tests (fast, hand-made `SkyEvent`s and synthetic longitudes): `test_events_selection_and_order` (kinds filtered, ingress kinds absent, Jupiter–Saturn absent, order kept, referenced out-of-period event included with negative or ≥ T `day`); `test_synthetic_window_label`; `test_event_lon10_rounding`. Slow: `test_mercury_retro_flags_match_events` (development Mercury events vs `retro.mercury`, design "Astronomy references").
  - _Requirements: 7.6, 8.1, 8.3–8.5_

- [ ] 6. Synthetic BuildInputs fixture and the market file
  - Write the synthetic `BuildInputs` builder in the test module (synthetic candles from `tests/engine_synth.py` or a local copy, two assets, three synthetic rules including a SHORT-only one, hand-made events, synthetic sky lons, `DevReport` from `evaluate_rule` + `apply_family` with `n_null = 50`).
  - Implement `_market_payload` (closes, extents, buy-and-hold equity from `engine.run` with the all-LONG frame, liquidation, `funding_paid_display`, futures `caveat_text`).
  - Tests: `test_market_buy_and_hold_matches_report` (raw Sharpe and total return equal the `DevReport` buy-and-hold values); `test_futures_buy_and_hold_caveat` (a synthetic funding drain that liquidates: caveat names the day and uses `funding_paid_display`; spot `caveat_text` is null); `test_market_lengths`.
  - _Requirements: 9.1–9.4_

- [ ] 7. Rules file
  - Implement source-table parsing of `docs/astrologer-sources.md`, Markdown removal, `windows_text` templates and `_rules_payload`.
  - Tests: `test_rules_json_from_yaml_and_sources` (5 rules in file order, claims verbatim, `rules_sha256` of the bytes, `declared_positions` order, the exact `windows_text` of each of the 5 rules written out in the test, eclipse text says 72 hours and endpoints included); `test_missing_source_row_fails` (a synthetic doc without one row → error that maps to exit code 4); `test_rules_texts_numbers_from_rule_parameters`.
  - _Requirements: 10.1–10.4, 14.2_

- [ ] 8. Run files
  - Implement run-length encoding, `held`, canonical trades, per-leverage matching, summaries (`report.run_metrics`), liquidation records, alt texts and `_run_payload`.
  - Tests: `test_hand_case_e1` (compare the hand numbers of design E1 with `engine.run` first, then the exported fields); `test_rle_covers_every_day`; `test_held_is_shifted_decisions` (equals engine 1x `held` when no liquidation); `test_prop_spot_never_short_never_leveraged`; `test_liquidated_3x_run` (synthetic crash: liquidation record, `exists: false` afterwards, `liquidation_day`, equity 0 and never negative, extent over positive values); `test_trades_match_across_leverages`; `test_leverage_texts`; `test_spot_short_only_rule_is_flat_and_untestable`; `test_run_1x_equals_verdict` (raw Sharpe, total return, drawdown, trade count).
  - _Requirements: 3.6, 11.1–11.9_

- [ ] 9. Chance files
  - Implement the Cloud (first drawn offsets, `null_equity_curves`, decimation, `milli`), the cloud gate (`returns_fast` + `sharpe` equality), the histogram rule, method/rank/alt texts, futures caveat and the untestable branch.
  - Tests: `test_cloud_offsets_are_first_drawn`; `test_cloud_sharpes_equal_null` (exact float equality); `test_cloud_gate_detects_wrong_offsets` (a deliberately reordered offset list → `cloud_gate` problem); `test_histogram_rule`; `test_day_index_includes_last_day` (T = 1461 gives 210 points, from a synthetic 1461-day frame); `test_untestable_chance_block`; `test_exhaustive_method_text`.
  - _Requirements: 3.2, 3.3, 12.1–12.6_

- [ ] 10. Verdicts file
  - Implement certificates (Family order, then descriptive), lines, texts, notes, the detection fallback (R16), family block with counts, oracle summary.
  - Tests: `test_certificate_order`; `test_pending_members_have_no_certificate`; `test_detection_fallback`; `test_certificate_fields_copied_from_verdict` (`status`, `holm_pass`, `untestable`, `in_family`, `alive is None`, sealed `test`); `test_texts_numbers_from_displays` over the whole synthetic build.
  - _Requirements: 13.1–13.7, 14.2_

- [ ] 11. Manifest, build_id, assembly and determinism
  - Implement `build_id`, `_manifest_payload` (availability, methods, disclaimer from product.md text held as a module constant), `build_files` (all payloads, manifest last with sha256 and bytes).
  - Tests: `test_disclaimer_matches_product_md`; `test_availability_not_built`; `test_build_id_inputs_only`; `test_manifest_last_and_hashes`; `test_envelope_and_schema_shapes`; `test_prop_byte_identical_in_process`; `test_byte_identical_across_processes` (subprocess, synthetic inputs, compares per-file sha256).
  - _Requirements: 4.1–4.7, 6.1–6.5_

- [ ] 12. Validation, seal guards and the reference gate
  - Implement the shape checker, `validate` (schema, seal, cloud_gate, run_gate, references, text_numbers, text_forbidden, budget), `reference_view` and `reference_gate`.
  - Tests: `test_no_unseal_in_source`; `test_loads_dev_range_only` (monkeypatched loaders on a synthetic data root via `collect_inputs` with a fixture config); `test_seal_scan_clean`; `test_seal_scan_detects_each_violation` (one injected violation per rule of design "Seal guards", including a 2024 date inside a `_text` field and a `test` block that is not sealed); `test_trade_reasons_resolve`; `test_budgets_enforced`; `test_reference_gate` (identical views → none; perturbed `k`, Sharpe, one offset, status, `rules_sha256` → one problem each).
  - _Requirements: 2.1–2.7, 3.4, 8.2, 15.1, 15.2_

- [ ] 13. Collect, publish, check and the `build` CLI
  - Implement `collect_inputs` (market dev range, input file hashes, ephemeris sha256, sky context, positions, `stats`, sky years, event longitudes, reference report), `publish`, `check`, `_add_build`/`_cmd_build` with the exit codes of Req 1 and stage timings.
  - Tests: `test_publish_refuses_forbidden_out_dirs`; `test_publish_refuses_foreign_files` (and allows `.gitkeep`); `test_publish_refuses_fixture_manifest`; `test_publish_manifest_last` (monkeypatched `os.replace` records order); `test_publish_removes_only_listed_stale_files`; `test_check_detects_changed_byte_and_extra_file`; `test_cli_build_has_no_tuning_options`; `test_cli_build_family_pending_exits_5`; `test_cli_missing_cache_exits_3_no_files`.
  - Slow fixture export on `data/sample/` (session-scoped, built once): `test_fixture_export_end_to_end` (validate returns no problem; manifest `fixture: true`; every trade reason resolves; cloud gate; seal scan; séance texts present for every trade).
  - _Requirements: 1.1–1.8, 16.1–16.4, 17.1, 17.2, 18.1–18.3_

- [ ] 14. Real export into `web/data/` and the committed-data tests
  - Preconditions: `data/cache/` and `de421.bsp` present; `report.DEFAULT_FAMILY_PENDING_OWNER is False`; `web/data/` holds no file that the export does not own (if it does, stop and report; do not delete another session's files).
  - Run `uv run python -m astral_autopsy build --out web/data` and record the stage times and total (Req 17.3). Then run `uv run python -m astral_autopsy build --out web/data --check` in a new process (byte identity across processes, Req 4.5).
  - If the reference gate fails (exit 6): stop, report the differing keys, do not publish. If a Budget fails (exit 7): stop, report every file's measured raw and gzip size against its Budget for owner question 1; do not trim content or change a Budget.
  - Add the committed-data tests: `test_committed_matches_reference_report` (every certificate, Chance and run 1x field of design "Reference gate" against `reference_view(results/dev-report-2026-12-01.json)`, plus `cloud.offsets` equal to the first `n_curves` offsets), `test_committed_seal_scan`, `test_committed_budgets`, `test_committed_manifest_hashes`, `test_committed_texts_numbers_and_phrases`.
  - Report in the summary: runtime, file sizes against Budgets, the count of trades per run, and any astronomy reference still unconfirmed. Do not print or inspect any test-period value (none exists).
  - _Requirements: 3.5, 4.5, 15.3, 17.3, 18.4, 18.5_

- [x] 15. Sky chart (`sky/chart.json`, R26, Req 20)
  - `sky.ecliptic_latitudes` and `sky.j2000_to_ecliptic_of_date` (additive helpers); `export.SkyChartInputs`, `read_catalogue`, `_sky_chart_payload`, the licence text file, shape and seal checks for both, budgets 91/19 KB and 2/1 KB.
  - Tests: `test_j2000_to_ecliptic_of_date_reference_stars`, `test_star_frame_matches_planet_frame`, `test_ecliptic_latitudes_bounds`, `test_ecliptic_latitude_at_total_lunar_eclipse` (test_sky.py); `test_sky_chart_payload_synthetic`, `test_sky_chart_rounding_helpers`, `test_sky_chart_build_validate_and_seal`, `test_read_catalogue_hashes`, `test_committed_sky_chart` (test_export.py).
  - _Requirements: 20.1–20.7_

- [x] 16. The Machine's development results (R27, Req 21)
  - `MachineInputs`, `machine_inputs` (regeneration and code gate), `verdict_from_dict`, Machine runs and Chance files, `_act3_payload`, `moon_text`, `horoscope_rule`, `machine_gate`, Machine certificates and summary, `family.n_machine`, availability, budgets; reference report switched to `results/dev-report-2026-12-02.json` (gate passed).
  - Tests (synthetic Machine through the real machine module on a 200-day plan): `test_machine_build_validates`, `test_machine_runs_match_verdicts`, `test_machine_cloud_is_the_label_null`, `test_machine_gate_detects_changed_codes`, `test_machine_certificates_and_family`, `test_machine_summary_text_templates`, `test_moon_text_reads_naturally`, `test_machine_act3_payload`, `test_machine_files_absent_without_machine`; committed: `test_committed_machine_matches_results` and the updated reference, manifest and Holm-bar tests.
  - Real export 2026-12-02 (this run): 65 files, 40 s (machine stage 29 s). The app design's budget table still lists the provisional Machine rows; it is not owned by this run and needs the same numbers.
  - _Requirements: 21.1–21.7_
