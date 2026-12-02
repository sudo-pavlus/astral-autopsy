# Implementation Plan: menu

Entertainment and educational project. **Not financial advice.** **Paper trading only**: no exchange accounts, no API keys, no order endpoints. No task computes, prints or inspects anything on the test period (2024-01-01 to 2026-10-31). `rules/astrologer.yaml` is never edited.

Test-first: each task writes its failing tests before the code. Run `uv run pytest -q`; a task is done only when no test is skipped or failing. Requirements: `requirements.md` ("Req"); design: `design.md`.

- [x] 0. Owner approvals before any menu file is committed
  - Answered 2026-12-03 in `docs/preregistration-2026-12-03-menu.md` (commit 6b3bd26): test block yes, menu content approved. Budgets: measured + 25 % after the first real menu export.
  - _Req 1.3, 1.5_

- [ ] 1. Menu file loader (`menu.parse_menu_file`), tests first
  - Tests `tests/test_menu.py`: strict keys (unknown, missing, duplicate → error naming the path); each shape builds the expected `rules` window objects with position `LONG`; invalid kind, subtype, body, angle, orb rejected with the `rules` messages; `retrograde` accepts only Venus to Pluto; `complement_of` must name an earlier state; ids kebab-case and unique; `n_null`, `min_active_days` positive ints.
  - Implement `MenuSpec`, `StateDef`, `parse_menu_file(text, source)`; no I/O.
  - _Req 1.2, 1.4, 2.1_

- [x] 2. Write `rules/menu.yaml` (after task 0), tests first
  - Done by the owner's commit 6b3bd26. The file is never edited; `tests/test_menu.py` parses it (no prices).
  - Tests: the committed file parses; exactly 42 states in the design's order and groups; 4 Mappings in order; `n_null == 500`; `orb_deg` equals `rules/astrologer.yaml`'s value (read only); every `help_text` contains no forbidden phrase and its number tokens are parameters of its definition.
  - Write the file; record `preregistered_on`. The orchestrator commits it before task 8 runs on real data.
  - _Req 1.1, 1.3, 2.6, 2.7, 3.1_

- [ ] 3. Mappings and retrograde activity (pure), tests first
  - Property tests (Hypothesis, no ephemeris): `test_prop_mapping_positions` (active/inactive → the table's positions; reasons from in/out arrays); `test_prop_spot_never_short`; `test_prop_retrograde_backward_difference` (synthetic longitudes with wrap at 360°; `active[d]` unchanged when longitudes after index d+1 are perturbed); `test_prop_complement_table` (for random activity A and B = ¬A, the design's equality table holds after the spot mapping).
  - Implement `menu.retrograde_activity`, `menu.positions` → `rules.Signal`, synthetic `retrograde_window` ids.
  - _Req 2.3, 3.2, 3.3, 9.4_

- [ ] 4. Grid and availability (pure), tests first
  - Tests: every grid key is in exactly one of combos / unavailable (`test_prop_availability_partition`); 672 keys, 480 Combos, 192 unavailable for the real spec with synthetic non-degenerate activity; reason codes per the design's order; `too_rare` / `too_common` with `min_active_days`; an injected duplicate code series becomes `same_as` the earlier Combo; a wrong `complement_of` definition raises; Combo ids `c001…` in menu order; availability reads no price (the function takes no market argument).
  - Implement `menu.grid`, reason templates in `export`.
  - _Req 4.1–4.7_

- [ ] 5. State activity from `rules.positions` (ephemeris, within the `sky-events` test budget), tests first
  - Tests on short spans (one year each): `mercury-retrograde` equals the Astrologer Mercury rule's activity; the astronomy references in the design (Venus and Mars retrogrades, Jupiter–Saturn conjunction, Sun into Aries, lunar eclipses) within ±1 day, with the reference source written in the test docstring; each complement state equals the negation of its partner.
  - Implement `menu.window_rules`, `menu.state_activity` (one `build_sky_context` with the three pairs; retrograde from `sky_years`).
  - Report in the task summary any reference that could not be checked.
  - _Req 2.2–2.5, 12.2, 13.3_

- [ ] 6. Expected count and texts, tests first
  - Tests: `E` equals a brute-force count over all p values for N in {5, 20, 500} and an exhaustive N; `min_p_display == fmt_p(0, 500)`; the caveat, certificate, unavailable and séance templates render with `str` values only; every number token is a Display string of its object or an allowed constant (`0.05/{n}` handled); no "significant" or other forbidden phrase; séance phrases contain no digit and have both sides for all 42 states; twin note present only when `twin_of` is set.
  - Implement the templates in the export's Text generator section.
  - _Req 6.3, 7.1–7.4, 9.1–9.3, 9.5, 10.1–10.3_

- [ ] 7. Combo evaluation and files (`export._menu`), tests first
  - Tests with synthetic `BuildInputs` and a small `n_null`: twin reuse (a Combo with the Astrologer's codes takes its Verdict, `twin_of` set, no new null); non-twin Verdict seeded by its `menu|…` test key and reproducible; certificate fields `in_family false`, `holm_pass null`, `p_holm null`, `alive null`, status descriptive; 1x Sharpe gate; cloud gate; compact schema shapes (day indices end at T − 1, event indices valid, `ts_utc` sorted and unique, ≤ 4 séance texts); spot Combos have only leverage "1"; `manifest.availability.menu == "built"`; Combo keys absent from `verdicts.json` family.
  - Implement; extend `validate` (schemas, seal scan with the `events.ts_utc` allowlist, budgets `menu/index.json` 96/16 and `menu/combos/*` 80/25 pending owner approval).
  - _Req 5.1–5.6, 6.1, 6.2, 8.1–8.4, 11.1–11.3, 11.5_

- [ ] 8. Determinism, jobs and seal guards, tests first
  - Tests: two fixture builds give identical bytes; `--jobs 1` and `--jobs 2` give identical bytes; the load-range guard records no market call beyond `DEV_END`; injected seal violations in a `menu/` file are reported; `menu_sha256` enters `build_id`.
  - Implement `--jobs` in `cli` (orchestration only) and the process pool in `export`.
  - _Req 8.2, 8.3, 11.6, 12.1_

- [ ] 9. Real development build and measurement
  - Run the build on the development period only (`uv run python -m astral_autopsy build --out web/data`, with the committed `rules/menu.yaml`). Do not inspect, print or compute anything on 2024–2026.
  - Record in the task summary: stage times, the final Combo count (480 expected), sizes of `menu/index.json` and the largest and median Combo files (raw and gzip), the data total. If a Budget fails, publish nothing and report the sizes to the owner (Open question 3); do not trim.
  - _Req 11.4, 11.5, 12.1, 12.3_

- [ ] 10. Documentation
  - `structure.md`: add `menu.py` (pure; menu definitions → Signals) to the module list; `rules/menu.yaml` under `rules/`. Send the design's "Requests to the app spec" to the app spec owner.
  - _Decision 5, 6_

## Amendment tasks (2026-12-03; menu round, run 1 of 3 unless noted)

- [x] A1. Spec update for the amendment (Req 2.8, 2.9, 7.5, 7.6, 14, 15; design "Amendment of 2026-12-03").
- [x] A2. `menu.py`: strict loader, grid with structural unavailability, positions, development evaluation with twin reuse, `pick`, `expected_count`, gated `load_test_block_market` and `test_block`; tests on synthetic data and the committed menu file (parse only).
- [x] A3. Seal tests: `test_market.py`, `test_final.py`, `test_vigil.py` allow exactly three functions; a gate test that refuses before any market file.
- [ ] A4. `export.menu_files` from a results file, plain-word `_display`/`_text` fields, no winner language; not wired into `build` (byte-identical existing output).
  - Run 1: index, certificate, Chance values, decimated equity, test block, pick and caveat done and tested. Still open: the Chance cloud (30 curves), columnar trades, events and séance lines (Req 9, 11.2, 11.3), number-token check on menu texts, and the `validate` seal scan and budgets for `menu/`.
- [x] A5. CLI `menu --date YYYY-MM-DD [--test-block]` writing `results/menu-<date>.json`; not run on real data in run 1.
- [ ] A6 (run 2). Real development menu run; final Combo count; sizes; budgets measured + 25 %; wire `menu_files` into `build`.
- [ ] A7 (run 3, owner). Gated test-block run.
