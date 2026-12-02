# Requirements Document: menu

Entertainment and educational project. **Not financial advice.** There is no scientific evidence that astrology predicts returns. The literature reports small, contested lunar-phase and Mercury-retrograde effects in equities (usually explained by investor beliefs, not causation). Crypto evidence is weak. **Paper trading only**: no exchange accounts, no API keys, no order endpoints. Shorts, leverage and funding are simulated from public historical data.

## Introduction

Act 5b of the site asks the visitor "Do you have a belief?" and lets them pick their own rule from a precomputed menu: **sky state × position mapping × asset × mode**. Every available combination ("Combo") is run offline through the same engine and the same circular-shift Chance null as the Astrologer, and gets a **descriptive** certificate. Combos are never in the pre-registered Holm family, and the page says so, together with how many Combos would show p below 0.05 by chance alone.

This spec covers: the menu definition file (`rules/menu.yaml`), the pure module that turns it into positions (`src/astral_autopsy/menu.py`), the menu Chance null size, the séance and certificate texts for Combos, and the export of `menu/index.json` and `menu/combos/<id>.json`. It changes no pre-registered rule, no report statistic and no site code.

**Amendment of 2026-12-03** (`docs/preregistration-2026-12-03-menu.md`, commit 6b3bd26, binding; it overrides this spec where they differ). The owner answered Open question 1 with yes: every Combo also gets a descriptive **test-period block** (Requirement 14), computed only behind the final-evaluation record check. The note also fixes the **"lowest p of the menu" scene** (the note calls it "the best of the menu"; Requirement 15) and when the browsing caveat is shown (Requirement 7.5). Before the amendment nothing was computed on the test period (2024-01-01 to 2026-10-31); after it, only Requirement 14's block is, and only through the one gated function of Requirement 14.2.

Related specs: `rules` (window semantics, `rules.positions`), `report` (Sharpe, `circular_shift_null`, p-value), `export` (Display formats, Text rules, seal guards, Budgets), `app` (Data contract, act 5b). Design: `.kiro/specs/menu/design.md`.

## Glossary

- **Sky state:** a named condition of the sky, true or false at each decision instant (the close of day t, 00:00 UTC of day t+1). Defined in `rules/menu.yaml` from existing `sky`/`rules` functions only.
- **Active day:** a development day whose decision instant falls inside the Sky state.
- **Mapping:** the positions held on active and inactive days: `long-in` (LONG / FLAT), `short-in` (SHORT / FLAT), `long-in-short-out` (LONG / SHORT), `short-in-long-out` (SHORT / LONG).
- **Combo:** one Sky state × Mapping × asset × mode. One Combo is one rule, evaluated at 1x for its certificate.
- **Combo key:** `"<sky_state>|<mapping>|<asset>|<mode>"`. **Combo id:** `c001` … in menu order.
- **Unavailable combination:** a key of the full grid that has no Combo file, with a generated reason.
- **Complement state:** a Sky state declared as the exact negation of another (`complement_of`).
- **Pre-registered twin:** a Combo whose daily decision codes on the development days equal those of a pre-registered Astrologer Test for the same asset and mode.
- **Menu null:** the report's circular-shift Chance null with `n_null = N_MENU`.
- **Descriptive:** a certificate without a verdict; status `descriptive`, never `alive` or `dev_pass`.

## Requirements

### Requirement 1: Menu definition file (pre-registration)

**User story:** As the owner, I want the menu fixed in a committed file before any menu result exists, so that nobody can curate the menu on results.

1. THE menu SHALL be defined by `rules/menu.yaml` only; `rules/astrologer.yaml` SHALL NOT be read for definitions beyond its `orb_deg` value, which is copied into `rules/menu.yaml` by hand, and SHALL NOT be edited.
2. `rules/menu.yaml` SHALL contain `version`, `preregistered_on`, `n_null`, `orb_deg`, `min_active_days`, `mappings` and `states`, and nothing else; a strict loader SHALL reject unknown, missing and duplicate keys with a message naming the path.
3. WHEN `rules/menu.yaml` is first committed, THE commit SHALL precede any build that writes a `menu/` file; the export SHALL record the file's sha256 in `build_id` and in `manifest.inputs.menu_sha256`.
4. EACH state SHALL have a lowercase kebab-case `id`, a `group`, a `label`, a `help_text`, and exactly one definition shape from Requirement 2; `complement_of` is optional and SHALL name an earlier state.
5. IF a state, mapping or parameter is changed after a menu result was published, THEN the change SHALL be a new `preregistered_on` date and a new commit; the design records this as a new analysis, not a correction.

### Requirement 2: Sky states from existing sky functions

1. THE menu SHALL support exactly these definition shapes: `from_to` (a list of `rules.FromToWindow` pairs), `around` (a `rules.AroundWindow`), `while_aspect` (a `rules.AspectWindow`), and `retrograde` (one planet's daily direction of motion).
2. WHEN a state uses `from_to`, `around` or `while_aspect`, THE activity SHALL be computed by `rules.positions` on a rule built from that window with position LONG, so that its semantics (decision instants, inclusive ends, orb test, reasons) are those of the pre-registered rules.
3. WHEN a state uses `retrograde` for body B, THE state SHALL be active on day d iff `wrap180(λ_B(τ_d) − λ_B(τ_d − 1 day)) < 0`, with `λ` from `sky.ecliptic_longitudes` and `τ_d` the decision instant; it SHALL use no longitude after `τ_d`.
4. THE Mercury retrograde state SHALL use the `from_to` shape on `mercury_retrograde` events (as the Astrologer does), not the `retrograde` shape.
5. THE lunar eclipse state SHALL be active iff a lunar eclipse (any subtype) lies within the closed interval `τ_d ± 72 h`.
6. THE menu SHALL contain the 42 states listed in the design, in that order.
7. EACH `help_text` SHALL say in plain words when the state is active, without a claim about markets.
8. THE menu file spells `from_to` items as `{from, to}`, `around` as `{event, days_before, days_after}` and `while_aspect` as `{bodies, angles}`, without `position`; THE loader SHALL add position `LONG` and validate each item through the `rules` window parser (`rules._parse_window`), so kinds, subtypes, bodies, angles, day counts and orbs are accepted or rejected exactly as in a Rule file. Any other key SHALL be rejected with the path.
9. `around` with `event: {kind: mercury_retrograde}` and no `subtype` SHALL mean both stations (`start` and `end`), as `rules` treats a missing subtype in an Around window. `retrograde: <body>` SHALL accept exactly `venus`, `mars`, `jupiter`, `saturn`, `uranus`, `neptune`, `pluto`.

### Requirement 3: Mappings and spot mode

1. THE menu SHALL offer the four Mappings `long-in`, `short-in`, `long-in-short-out`, `short-in-long-out`, in that order.
2. THE Combo's daily decision position SHALL be the Mapping's position for active days on active days and its position for inactive days on inactive days; `reason_event_id` SHALL be the `rules` reason of that day (or the synthetic retrograde id of Requirement 9.4) for in-state days and the `rules` flat reason (or `None`) for out-of-state days.
3. IN spot mode, SHORT SHALL be held FLAT by the engine's spot mapping (`report.position_codes`), unchanged by this spec.
4. Combos SHALL be evaluated at leverage 1 for their certificate; futures Combos SHALL also export equity and liquidation at 2x and 3x as a viewer option.

### Requirement 4: Unavailable combinations

1. IN spot mode, `short-in` SHALL be unavailable with reason `spot_never_holds`.
2. IN spot mode, `long-in-short-out` SHALL be unavailable with reason `spot_same_as`, naming `<state> · long-in` as the equivalent Combo.
3. FOR a Complement state, every key whose spot-mapped decision series equals a Combo of the state it complements SHALL be unavailable with reason `same_as`, naming that Combo (design: four keys per asset).
4. IF a state has fewer than `min_active_days` active days or fewer than `min_active_days` inactive days in the development period, THEN all its keys SHALL be unavailable with reason `too_rare` or `too_common`.
5. THE export SHALL check that no two available Combos of the same asset and mode have equal decision code series after the spot mapping; IF two do, THEN the later one in menu order SHALL be unavailable with reason `same_as`.
6. Availability SHALL depend only on the menu file and sky positions on the development days, never on prices, returns or any statistic.
7. EVERY key of the full grid SHALL be in exactly one of `combos` and `unavailable` in `menu/index.json`.

### Requirement 5: Menu Chance null

1. THE Menu null SHALL be `report.circular_shift_null` with `n_null = N_MENU = 500`, the report's pinned `MIN_SHIFT_DAYS` and `MAX_SHIFT_CORRELATION`, and the seed of `report.test_seed_sequence(test_key)` with `test_key = report.test_key("menu", "menu-<state>-<mapping>", asset, mode, 1, "dev", "direction")`.
2. `N_MENU` SHALL be read from `rules/menu.yaml` (`n_null: 500`) and fixed before any menu result.
3. WHEN a Combo is a Pre-registered twin, THE Combo SHALL reuse that Test's Verdict from the Dev report (its 1000-shift null, p and detection limit) instead of a Menu null, and its certificate SHALL say so and name the rule.
4. WHEN the admissible offsets are fewer than `N_MENU`, THE null SHALL be exhaustive (`circular_shift_exhaustive`) as in the report, and the certificate SHALL say "all … admissible shifted calendars".
5. THE detection limit of a Combo SHALL be computed with `m = 1` (uncorrected bar at 0.05).
6. THE menu SHALL NOT change any `report` constant, the Family, or any Astrologer Verdict.

### Requirement 6: Never in the Holm family

1. Combo test keys SHALL NOT appear in `verdicts.json` `family.keys` or in any Holm computation.
2. EVERY Combo certificate SHALL have `in_family: false`, `holm_pass: null`, `p_holm: null`, `alive: null` and `status: "descriptive"` (or `descriptive` with `untestable: true`).
3. EVERY Combo certificate verdict text SHALL state that the rule was chosen from a menu, was not pre-registered, is not in the Holm family and receives no verdict.

### Requirement 7: Browsing multiple-testing caveat

1. `menu/index.json` SHALL carry a `multiple_testing` block with: the number of testable Combos `n`, the expected number of Combos with uncorrected p < 0.05 if no sky state carried information `E = Σ_c (k_max(N_c) + 1) / (N_c + 1)`, the observed number with p < 0.05 in the development period, the smallest p any Menu null can give, and a generated `text`.
2. THE `text` SHALL say plainly that with this many rules some will show p below 0.05 by chance alone, give the expected number, say that Combos are strongly dependent (mirror mappings, BTC and ETH, overlapping states) so the actual count can be much higher or lower than expected, and say that no correction across all Combos could pass (Holm's first step needs p < 0.05/n, below the smallest p a Menu null can reach).
3. EVERY Combo file SHALL carry the same `text` next to its certificate.
4. THE word "significant" SHALL NOT appear in any generated menu text (export forbidden list).
5. THE browsing caveat sentence "A low p-value found by browsing is a reason for a new pre-registered test, not evidence." SHALL be shown on the menu and on the pick of Requirement 15. THE pick's file SHALL carry a `before_reveal_text` that says the pick was chosen by browsing `{n}` rules and that about `{E}` of them would show p below 0.05 by chance alone, with `E` the exact expectation of Requirement 7.1 (`expected_display`); THE app shows it before the pick's test years.
6. No menu text SHALL use winner language: the menu forbidden list adds `best`, `winner`, `winning`, `wins`, `won`, `champion`, `top`, `strongest`, `outperform`, `outperforms`, `outperformed` to the export forbidden list (whole words, case-insensitive).

### Requirement 8: Combo results and seal

1. EACH Combo SHALL be run with `engine.run` on the development period only (2020-01-01 to 2023-12-31) with the same costs, funding and fill convention as the featured runs.
2. (Amended.) THE development path of the menu SHALL load no market or funding data after `DEV_END`. WHILE no test-period block exists, every Combo file SHALL contain `test: {"status": "sealed"}`; the only test-period computation is Requirement 14's block.
3. THE export's seal scan SHALL cover `menu/` files, with `events.ts_utc[*]` of Combo files allowlisted as astronomy (an eclipse up to 72 h after the last decision day).
4. THE Combo certificate numbers SHALL come from the Combo's Verdict (or the twin's); THE run Sharpe at 1x SHALL equal the Verdict's development Sharpe exactly.

### Requirement 9: Séance texts

1. EACH Combo trade SHALL carry a séance line chosen by (state, side, position), where side is `in` (entered because the state began) or `out` (entered because the state ended).
2. A séance line SHALL be `"{phrase}… the spirits counsel buying."` or `"… selling."`, with the phrase from the design's per-state table.
3. Séance lines SHALL contain no digits, no result, and no claim that a rule works; the export's forbidden-phrase list SHALL apply, extended by `will rise`, `will fall`, `always`, `never fails`.
4. WHEN a `retrograde` state starts or ends, THE reason id SHALL be a synthetic `retrograde_window:<body>:<start|end>:<YYYYMMDDTHHMMSSZ>` at the first decision instant of the new side, with a `label_text` that says it is the day the planet's daily motion changed direction, not an exact station time.
5. Séance texts SHALL be deterministic: the same inputs give the same strings, chosen by key, never by hash or randomness.

### Requirement 10: Certificate and other texts agree with numbers

1. EVERY number token in a Combo text SHALL be a Display string or formatted integer of the same object, or a constant of the export's allowed list, or a parameter of the state's definition (days, hours, orb, angle).
2. Combo texts SHALL be produced by the export's Text generator (`_render`, `str` values only).
3. Unavailable reasons SHALL be generated from templates with labels only (no numbers).

### Requirement 11: Export files and budgets

1. THE export SHALL write `menu/index.json` (schema `astral-autopsy/menu-index`) and one `menu/combos/<id>.json` (schema `astral-autopsy/combo`) per available Combo, as specified in the design, and set `manifest.availability.menu = "built"`.
2. Combo curves SHALL be exported decimated: equity every 7 days (plus the last day), the Chance cloud as 30 curves every 14 days (plus the last day), with the day indices exported.
3. Combo trades SHALL be exported in a compact columnar form with 1x figures; 2x and 3x SHALL carry equity, summary and liquidation only.
4. THE per-file Budgets SHALL be `menu/index.json` 96 KB / 16 KB and `menu/combos/*.json` 80 KB / 25 KB (raw / gzip); the app's data total SHALL be raised as in the design, pending owner approval (Open question 3).
5. IF a file exceeds its Budget, THEN the build SHALL publish nothing and report the sizes; it SHALL NOT trim content.
6. THE output SHALL be byte-identical for identical inputs, independent of the number of worker processes.

### Requirement 12: Runtime

1. THE full build including the menu SHALL finish within 25 minutes single-process on the owner's machine; a `--jobs N` option MAY run Combos in worker processes with identical output.
2. THE menu SHALL build one Sky context for all menu states and reuse the export's sky-year longitudes for `retrograde` states.
3. THE real build task SHALL record measured stage times and file sizes in the task summary.

### Requirement 13: Tests

1. Tests SHALL be offline and deterministic, using `data/sample/` or synthetic inputs; property tests that need the ephemeris SHALL stay within the `sky-events` test budget.
2. Property tests SHALL cover: mapping algebra and the spot mapping; availability partitions the grid; no duplicate available code series; retrograde activity matches the sign of the daily longitude change and uses no later longitude; séance lines have no digits and no forbidden phrase; the expected count formula; sealed test blocks; byte-identical output across runs and `--jobs` values.
3. Reference checks SHALL compare `retrograde` and aspect states with published dates (design, "Astronomy references") within one day.
4. Tests SHALL cover: strict parsing of the committed `rules/menu.yaml` (parse only, no prices); the grid count and the unavailable rules; positions of hand-checked states on a synthetic sky; twin reuse; the selection rule of Requirement 15 with ties; the gate of Requirement 14 (refuses without the record or with a wrong sha256, before any market file is opened); the seal tests (exactly three functions pass `unseal_test=True`); no winner language; determinism.

### Requirement 14: Test-period block (amendment, owner decision 2026-12-03)

1. EVERY available Combo SHALL get a test-period block over 2024-01-01 to 2026-10-31 holding its test-period Sharpe at 1x (same engine, costs and funding as the development certificate) and the median of a test-period Chance of `N_MENU = 500` circular shifts, built by `report.circular_shift_null` with the key `report.test_key("menu", rule_id, asset, mode, 1, "test", "direction")` (a different seed key from the development null). WHEN fewer than 500 offsets are admissible, THE null SHALL be exhaustive, as in the report.
2. THE block SHALL be computed only WHEN `results/final-record.json` exists and its sha256 is `98bb4dadec9e16b08ef233abb75be89056924352d3e0b0e598e105c66aae2ac1`. Otherwise THE code SHALL refuse before any market file is opened. `unseal_test=True` SHALL appear in exactly one new function, `menu.load_test_block_market`, which performs that check first.
3. THE block SHALL carry no p-value, no count of null values above or below the real one, no correction, no detection limit and no verdict. It SHALL state only whether the test Sharpe is above or below its Chance median (strictly above = "above"; equal or lower = "below"). The test null's Sharpe values SHALL NOT be stored.
4. THE block's positions SHALL come from the same sky path as the development positions, on the test days, with no input from prices.
5. Pre-registered twins SHALL get their own 500-shift block like every other Combo (the note says "every Combo"); see design, "Test-period block", for how this relates to the Autopsy's exhaustive test null.

### Requirement 15: The "lowest p of the menu" scene (the note's "best of the menu")

1. THE candidates SHALL be every available futures Combo at 1x; spot Combos SHALL NOT be candidates.
2. THE pick SHALL be the candidate with the smallest one-sided development p against its own Chance, compared as exact fractions `(k + 1)/(N + 1)` (twins use their 1000-shift p). Ties SHALL be broken by menu order: state order in `rules/menu.yaml`, then mapping order `long-in`, `short-in`, `long-in-short-out`, `short-in-long-out`, then `BTCUSDT` before `ETHUSDT`.
3. No other selection (largest Sharpe, BTC only, after costs, and so on) SHALL be computed or shown as a pick.
4. THE index SHALL carry the pick's key and id, the browsing caveat and the `before_reveal_text` of Requirement 7.5. THE pick SHALL show its development curve and p, then its test-period curve against its test-period Chance median whatever the result.
5. THE scene and its texts SHALL use no winner language (Requirement 7.6).

## Decisions

Technical defaults decided in this spec (the owner may overrule):

1. **N_MENU = 500.** Halves the dominant build stage versus 1000; the smallest p is 1/501; the Monte Carlo standard error of p near 0.05 is about 0.01. The caveat's expected count uses the exact discrete probability, so it does not depend on this choice. Pre-registered twins keep their 1000-shift Verdict.
2. **42 Sky states, 4 Mappings, 2 assets, 2 modes: 672 grid keys, 480 Combos, 192 unavailable** (design "Menu size").
3. **Pre-registered twins reuse the Astrologer Verdict**, so one set of positions never shows two different p-values on the site.
4. **Descriptive detection limit uses m = 1.**
5. **New module `menu.py`** (pure) and a `_menu` section in `export.py`; `structure.md` gains one line. The oracle string `menu` appears only in Combo test keys.
6. **Compact Combo schema** (decimated curves, columnar 1x trades, indexed events) instead of the featured run schema; this is a request to the app spec (design "Requests to the app spec").
7. **The observed count of Combos with p < 0.05 is shown** next to the expected count.
8. **Combo files are self-contained** (own events and séance table), so act 5b loads one file per selection.

## Open questions for the owner

1. **Test period for the menu.** Answered 2026-12-03: yes (Requirement 14, `docs/preregistration-2026-12-03-menu.md`).
4. **Twins' test block.** Requirement 14.5 gives twins their own 500-shift test median, which can differ slightly from the exhaustive test median of the same positions in the Autopsy. The owner may instead ask twins to show the Autopsy's test block; not implemented.
2. **Approve the menu content before it is committed** (pre-registration): the 42 states, including the seven Moon-sign states and the mirror Mappings (`short-in`, `short-in-long-out`), which add Combos that are near mirror images of others and so inflate the browsing count without adding much information. Dropping the two mirror Mappings would give 252 Combos (complement states then add no duplicates).
3. **Approve the size budgets:** `menu/index.json` 40 → 96 KB raw / 8 → 16 KB gzip, the menu total ≈ 14.4 → 20 MB raw / 4.5 → 8 MB gzip, the data total 20 → 26 MB raw / 6.5 → 10 MB gzip (sealed). The per-Combo budget stays 80 KB / 25 KB.
