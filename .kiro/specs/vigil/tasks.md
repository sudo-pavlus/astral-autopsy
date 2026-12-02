# Implementation Plan: vigil

Design: `.kiro/specs/vigil/design.md`. Requirements: `.kiro/specs/vigil/requirements.md`.

Entertainment and educational project. **Not financial advice.** Paper trading only: no API keys, no exchange accounts, no order endpoints.

Rules for every task:

- **Owner decisions first.** Tasks 1–14 start only after the owner has answered open questions 1 (Chance scheme), 3 (settlement source), 4 (Machine publication lag) and 11 (structure steering). If an answer differs from the recommendation, update requirements.md and design.md first, in a separate change, before any code.
- A task is done only when `uv run pytest -q` is green with no skipped or failing Vigil test (`uv run pytest -q -rs tests/test_vigil.py`). The one integration test of Requirement 20.3 may skip with its reason when `de421.bsp` is absent.
- **The seal.** Never load, compute, print or inspect anything in 2024-01-01..2026-10-31. Never pass `unseal_test=True` except in the one store-module function of Requirement 3.3, and never call that function outside the gated CLI path. No task runs `live-update` against real data before task 18.
- **No network in tests.** Every Vigil test runs under the autouse no-network fixture (task 5). Fixtures are synthetic, seeded, and dated after 2026-11-01.
- **No live data before go-live.** No task downloads a real daily Candle file or Funding file. Real downloads happen only in task 18, run by the owner's runner.
- Do not edit `rules/astrologer.yaml`, the Machine's pinned constants, the report's constants or the engine's formulas. If a property test fails on the engine (task 4), stop and report; do not change the engine under this spec.
- Do not touch `src/astral_autopsy/export.py`, `tests/test_export.py` or `web/` until the parallel app/export run is merged (tasks 15–16 wait for it).
- Add no dependency. Python: `uv run ...`. Web: only `npm --prefix web <cmd>`, no new packages.
- Do not run `git commit` or `git push`; the orchestrator commits. The package never runs git.
- If a hand example disagrees with the code, find the cause; do not change an expected value without writing the corrected derivation into design.md and flagging it in the task summary.
- Keep `tests/test_vigil.py` under 30 seconds (`--durations=10`).

## Tasks

Status (run 5, 2026-12-02, go-live preparation; the final evaluation ran once, commit 51ee252): the Pre-live loader
(`vigil_store.load_prelive_sources`, the second and last Seal lift after `final.load_test_market`), the urllib
transport (`vigil_store.UrllibTransport`, allowlist reduced to daily klines and monthly funding on
data.binance.vision plus the JPL de421 URL), the real sky adapters (`vigil.RuleSky`, `vigil.SkyFeatures`,
`vigil.SkySnapshot`), the full Genesis body and the wired `live-update` command are done (design.md, "Changes in
run 5"). Owner items: the steering lines and `rules/vigil.yaml` (both written out in `docs/VIGIL-GO-LIVE.md`), the
Lab-range kline files on the runner (same file, "Open point"), tasks 17–19.

Status (run 3, 2026-12-02): tasks 9–14 done as below (design.md, "Changes in run 3"); tasks 15–19 not started.
Owner items still open: the network transport, the Pre-live loader and the real sky adapters behind it, the steering
lines of task 1, the Requirement 20.3 integration test (not added: it would skip without `de421.bsp`).

Status (run 2, 2026-12-02): tasks 0–8 done as below; tasks 9–19 not started. Changes decided by the owner's
orchestrator for this run override the task text: no `vigil_fetch.py` and no steering change; no unseal anywhere
(the Pre-live loader raises `NotImplementedError("written after the final evaluation")`); `rules/vigil.yaml` is not
created. design.md, "Changes in run 2", records what differs from the design and why.

- [x] 0. Owner decisions (blocking) — defaults recorded in docs/decisions-2026-12-02-vigil.md; owner items open
  (runner, final-evaluation record, branch protection, steering edit of question 11, the real network transport).
  - Present open questions 1–11 of requirements.md to the owner with the recommendations. Record the answers in requirements.md ("Resolved decisions") and adjust design.md where an answer differs.
  - No code in this task.
  - _Requirements: 5.7, 7.2, 9.7, open questions_

- [x] 1. Steering, skeleton and ignore rules (steering part open: owner item)
  - Done: `data/live-cache/` in `.gitignore`; `vigil.py` and `vigil_store.py` with the pinned constants; tests
    `test_constants_pinned`, `test_gitignore_keeps_kiro_and_live`. Not done (owner): the steering lines for
    `vigil.py`, `vigil_store.py` and `data/live-cache/` in `.kiro/steering/structure.md`. No `vigil_fetch.py`.
  - Original text:
  - After the owner approves open question 11: add `vigil.py`, `vigil_fetch.py`, `vigil_store.py` and `data/live-cache/` to `.kiro/steering/structure.md`, and one line to `.kiro/steering/tech.md` naming `vigil_fetch` as the Vigil's only network module and its URL allowlist.
  - Add `data/live-cache/` to `.gitignore`. Check that `.kiro/` and `web/data/live/` are not ignored.
  - Create the three modules with their constants (`DECISION_HORIZON_DAYS = 7`, `MIN_GO_LIVE = 2026-11-01`, exit codes, URL prefixes, forbidden words) and empty typed functions.
  - Tests: `test_constants_pinned`, `test_gitignore_keeps_kiro_and_live`.
  - _Requirements: 12.3, 15.2, 17.2_

- [x] 2. Pre-registration parser and live dates
  - Strict YAML parse of `rules/vigil.yaml` into a frozen `VigilConfig` (reuse the rules module's strict loader approach; no merge keys, no duplicates). Checks: Requirement 1.3, 2.1–2.3, `astrologer_rules.sha256` against the file bytes.
  - Write a test fixture `tests/fixtures/vigil/vigil.yaml` with synthetic dates (`goes_live_on: 2026-12-05`). Do not create `rules/vigil.yaml` yet (task 18).
  - Tests: `test_prereg_strict_parse` (unknown, missing, duplicate keys), `test_live_dates`, `test_example_e1_dates`, `test_astrologer_sha_mismatch_exit_4`.
  - _Requirements: 1.1–1.6, 2.1–2.6, 19.7_

- [x] 3. Coin and Twin
  - `coin_message`, `coin_bit`, `twin_positions(source_codes, days, asset, source_rule_id, salt)` as pure functions; record message and digest for opening Days.
  - Tests: `test_example_e3_coin_vectors` (the two FIPS 180-2 vectors and the exact message string), `test_example_e4_twin` (with injected Coins), `test_prop_twin_structure`, `test_coin_uses_no_random_or_hash` (AST: no `random`, `numpy.random`, `hash(` in the coin code).
  - _Requirements: 5.1–5.6, 19.11_

- [x] 4. Engine prefix stability (gate for settlement) — passed: equity, returns, held, every ledger column, fills
  and the liquidation record are bit-identical for Days `≤ s` (100 Hypothesis cases at 1x/2x/3x with forced crashes,
  plus a hand case with a 3x liquidation on Day 4). Trades are not compared: an open trade's `pnl` and
  `exit_ref_price` at the end of a run depend on the run's last Day by design.
  - Property test only, no engine change: `test_prop_engine_prefix_stable` on random synthetic candles, funding and positions, leverage 1, 2, 3, including forced liquidations. Compare equity, returns, held, ledger rows and fills for Days `≤ s` bit for bit.
  - If it fails: stop, report the first differing field and Day in the task summary, and ask the owner; settlement (task 10) would then need per-Day settlement from stored state instead of re-runs, which is a design change.
  - _Requirements: 19.9, design P6_

- [x] 5. Fetch wrapper and the no-network fixture (changed in run 2)
  - Done: `vigil.fetch(url, transport) -> Fetched | Missing` with the allowlist checked before the transport is called,
    GET semantics left to the transport, timeout 30 s, 5 MB cap, redirects refused, fixed User-Agent, 404 → `Missing`.
    `vigil_store.UpstreamCache` writes fetched files into the cache and verifies them through `market.verify_checksum`.
    Autouse no-network fixture. Tests: `test_fetch_allowlist`, `test_fetch_404_is_missing`,
    `test_fetch_size_cap_and_redirect_refused`, `test_only_existing_network_module_uses_network`.
  - Not done (owner item): the real transport. market.py has no download function and no host list, and its own
    tests forbid any URL and any network import in market.py, so the Vigil cannot reuse one. The package ships no
    default transport; where the one `urllib` transport lives needs an owner decision (steering, question 11).
  - Original text:
  - `vigil_fetch.fetch(url, dest, transport=...) -> Fetched | Missing`: allowlist check before any connection, HTTPS only, GET, timeout, 5 MB cap, no redirects, fixed User-Agent, no credentials. The default transport uses `urllib.request`; tests inject a fake.
  - Autouse fixture in `tests/test_vigil.py` that makes `socket.socket.connect` and `socket.create_connection` raise.
  - Tests: `test_fetch_allowlist` (every allowed pattern accepted, lookalike hosts, `http://`, other paths and `fapi.binance.com` refused before the transport is called), `test_fetch_404_is_missing`, `test_fetch_size_cap_and_redirect_refused`, `test_only_fetch_module_uses_network` (AST over `src/astral_autopsy/`, with `sky_ephemeris` as the one existing exception).
  - _Requirements: 8.1, 8.2, 17.2, 19.4_

- [x] 6. Ledger format, hash chain and atomic writes (plus `verify_tip`: see design.md, "Changes in run 2")
  - Canonical JSON, `entry_hash`, `append`, `verify_chain` (seq, prev, hash, genesis `prev = sha256(vigil.yaml bytes)`), atomic replace of the Ledger and export files.
  - Tests: `test_canonical_json_round_trip_floats` (repr round trip is bit-identical), `test_genesis_binds_prereg`, `test_prop_tamper_detected` (change one field, change the last digit of a float, delete, insert, reorder, truncate a line), `test_atomic_write_leaves_no_partial_file`.
  - _Requirements: 10.1–10.3, 10.5, 10.6, 19.3_

- [x] 7. Synthetic Upstream fixtures, parsing and funding bucketing (the "exit 2 writes nothing" test is at the level
  of `run_asset` plus a test-side writer; the CLI version is task 13)
  - Test helper that writes seeded synthetic daily kline zips, monthly funding zips and valid `.CHECKSUM` sidecars, in the data.binance.vision path layout, for Days after 2026-11-01 (including microsecond timestamps, as the real files after 2025 have). Parse through `market.verify_checksum`, `market.read_month_bytes`, `market.parse_klines`, `market.parse_funding`.
  - Daily funding bucketing for any month (the market module's `daily_funding` is limited to the lab range): same rule, implemented in `vigil`.
  - Tests: `test_funding_bucketing_matches_market` (on `data/sample/` funding files, against `market.daily_funding`), `test_bad_checksum_exit_2_writes_nothing`, `test_microsecond_timestamps_parsed`.
  - _Requirements: 8.3, 8.5, 8.8, 9.2, 19.12_

- [x] 8. The run loop for the Astrologer and its Twins (candles and rule/Twin Decisions only; `funding_month` and
  `settled` Entries are tasks 10, the Machine group task 9)
  - `vigil.step` and the loop of design.md, "One run, per asset", for the rule Players and their Twins, with a stub sky that returns Positions frames. Decisions up to `last candle Day + 7`.
  - Tests: `test_append_only_prefix`, `test_rerun_same_bytes_and_tip`, `test_prop_batching_independent`, `test_missing_file_is_noop`, `test_prop_decision_before_candle` (random arrival orders), `test_never_skips_a_day` (Day d missing, Day d+1 present: nothing after d is appended).
  - _Requirements: 6.1–6.6, 8.4, 8.6, 8.7, 10.5, 11.1–11.3, 19.1, 19.2, 19.8_

- [x] 9. The Machine's monthly models (Machine inputs injected; real Pre-live sources are an owner item)
  - Fit model `M` when `candle(m_M)` is in the chain (or in the Pre-live sources), with `machine.fit_tree`/walk-forward helpers and the pinned settings; `model` Entries; Machine and `chance|machine` Decisions with leaf and horoscope text; `after_day_close` flags.
  - Tests with a small synthetic `min_rows` and a synthetic feature matrix: `test_machine_training_window` (rows `t ≤ m_M − 2`, no candle after `m_M` in the inputs), `test_after_day_close_flags` (E8 for the chosen K), `test_model_entry_matches_learned_rules`, `test_sklearn_version_gate_exit_4`.
  - _Requirements: 4.5, 7.1–7.6, design P8, E8_

- [x] 10. Settlement, provisional layer and replay (replay of 120 Days × 2 assets, stub sky: 1.6 s)
  - `settled` Entries via one `engine.run` per Player and leverage on `[G, s_max]` (relies on task 4), Provisional run with funding 0 on unpublished Days, `vigil.replay` and the exact comparison.
  - Tests: `test_example_e5_final_vs_provisional` (hand values with `Fraction`), `test_provisional_never_in_ledger`, `test_final_part_of_exports_equals_ledger`, `test_replay_equals_stored`, `test_replay_mismatch_exit_3`, `test_liquidation_reported_never_negative` (3x synthetic crash).
  - Measure a full replay on a synthetic 120-Day Ledger with 2 assets and report the time.
  - _Requirements: 4.2, 4.3, 9.1–9.6, 10.4, 19.10_

- [x] 11. Detection limit, texts and language (texts in vigil.py; E7 exact values in design.md, run 3)
  - `mde_series`, `days_needed` (with `Fraction`), active shares from the stub sky over the development period, `seance` templates for the Vigil texts.
  - Tests: `test_example_e6_mde`, `test_example_e7_days_needed`, `test_prop_mde_scaling`, `test_rules_without_claim_say_so`, `test_no_winner_language` (including a fixture where one Player's equity is far above the rest).
  - _Requirements: 14.1–14.7, 15.1–15.4, 19.14_

- [x] 12. Live exports (code and tests only; nothing written into web/data/live/; display strings provisional)
  - `index.json`, `<SYMBOL>.json`, `tomorrow.json`, `detection.json` with the schemas of design.md; Display strings; pending Decisions; `live_build_id`.
  - Tests: `test_exports_schema_fields`, `test_exports_deterministic`, `test_exports_size_120_days` (exports under 1 MB, each Ledger under 1 MB), `test_no_value_before_g`, `test_players_in_file_order`.
  - _Requirements: 10.7, 13.1–13.6, 15.3, 15.4_

- [x] 13. The `live-update` CLI and the gate (stops at the Pre-live loader stub with exit 4; the steps after it are
  tested through `cli.live_update_core`)
  - Add the subcommand to `cli.py` without changing other subcommands. Order: config gate, final-evaluation gate, version gate, chain verification, Pre-live loader (the only `unseal_test=True`), replay, loop, exports, atomic write. Options and exit codes exactly as Requirement 12.
  - Tests: `test_gate_blocks_before_io` (no record: exit 4, no network, no `open`/`Path.open` under any cache or `data/cache/`, no output), `test_unseal_only_in_prelive_loader` (AST), `test_cli_options_and_exit_codes`, `test_cli_refuses_paths`, `test_cli_offline_end_to_end` (fixture Upstream, two runs, byte-identical).
  - _Requirements: 3.1–3.6, 12.1–12.6, 19.6_

- [x] 14. Secret and endpoint scan
  - `test_no_secrets_or_order_endpoints` over the repository's text files with the patterns and the reviewed allowlist of design.md.
  - _Requirements: 17.1, 17.3, 19.5_

- [x] 15. App spec revision for act 6 (run 4, 2026-12-02): app requirements R29 and app design "Act 6"; export
  writes `live/index.json` (not started) and `live/detection.json` (pre-live days needed). Owner review still open.
  Deviation: vigil Req 13.6 said `web/data/live/` is absent before the first run; the orchestrator asked for the
  not-started index and the detection file now, so the export writes them until go-live (hand-over in app design).
  - Original text:
  - Revise `.kiro/specs/app/` requirements, design and tasks: act 6 in the acts list and table of contents (`#vigil`), the live files outside the main manifest (`no-cache` index, hashed files), size budgets, the static phrase check extended with the Vigil's forbidden words, fixtures for "not begun", Provisional tail, pending Decision and a liquidated 3x live run.
  - Owner review of the revised app spec before task 16.
  - _Requirements: 16.1–16.9_

- [x] 16. Act 6 in `web/` (run 4): before-go-live state on real data; live state on stamped synthetic fixtures
  (unit tests and the dev-only `?vigil-fixture` view). Not done: narration (owner's files), live budgets and the
  manifest hand-over at go-live.
  - Implement act 6 per the revised app spec with fixture data only. No new npm package. Build and tests with `npm --prefix web run build` and `npm --prefix web test`.
  - _Requirements: 16.1–16.8_

- [ ] 17. Operations files (after the owner chooses the runner)
  - With owner approval, extend `.github/workflows/vigil-reachability.yml` with the ephemeris URL and the monthly spot kline URL; the owner runs it and reports the summary.
  - Runner A: add `.github/workflows/vigil.yml` as in design.md (actions pinned by commit SHA with their licences recorded, `GITHUB_TOKEN` only, deploy in the same workflow). Runner B: add a `docs/vigil-operations.md` with the owner's steps and the cron line; create no key and no cron entry.
  - README: a short Vigil section with the disclaimer kept in place.
  - _Requirements: 17.4, 17.5, 18.1–18.5_

- [ ] 18. Go-live (after the final evaluation; owner-run)
  - Only after the final evaluation record exists and is committed: fill `rules/vigil.yaml` (σ values copied from the committed development report, the Final evaluation record path and sha256, `goes_live_on`, Salt, the owner's answers), check it with the parser, and hand it to the orchestrator to commit on or before `goes_live_on`, in a commit with no live data.
  - The owner starts the first run on `G`. Check structure only: Genesis entry present, initial Decisions present, exit 0. Do not interpret any live value in a task summary.
  - _Requirements: 1.2, 2.1–2.3, 3.1, 18.4_

- [ ] 19. Traceability and summary
  - Walk every acceptance criterion and confirm a passing test covers it; add any missing test.
  - Task summary lists: measured test time and replay time; the result of the prefix-stability property; the owner's answers to the open questions; the items of design.md "Known limitations" that remain; reachability results once the owner has run the probe.
  - _Requirements: all_
