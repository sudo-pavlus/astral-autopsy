# Design Document: menu

Entertainment and educational project. **Not financial advice.** There is no scientific evidence that astrology predicts returns. **Paper trading only**: no exchange accounts, no API keys, no order endpoints. Every menu result is descriptive, computed on 2020–2023 only; the test period stays sealed.

Requirements: `.kiro/specs/menu/requirements.md` ("Req N.M"). Contract: `.kiro/specs/app/design.md` ("app design"), export rules: `.kiro/specs/export/design.md` ("export design"). No value here is a result; examples are placeholders.

## What makes this hard

Written before the design, as `working-style.md` requires.

1. **Size of the menu.** 42 states × 4 mappings × 2 assets × 2 modes = 672 keys, 480 Combos. The app contract assumed about 180 Combos at 80 KB each. A Combo in the featured run schema (daily equity at three leverages, one object per trade with per-leverage strings, full events) would be 60–200 KB for fast states such as the Moon-sign states (about 160 state changes in four years, 320 trades for `long-in-short-out`), which is 30–60 MB in total. Handled by a compact Combo schema (decimated curves, columnar 1x trades, indexed events) and a measured-size budget.
2. **Runtime.** 480 nulls of 1000 shifts each, plus about 960 `engine.run` calls (futures at 1x, 2x, 3x), would take roughly 10–30 minutes on one core (from the report's "< 3 s per 1000-row null" and the export's "< 10 s for 40 runs"; both upper bounds, not measured for the menu). Handled by N_MENU = 500, one Sky context, reuse of the sky-year longitudes, reuse of the twins' Verdicts, and an optional `--jobs` pool whose output is byte-identical.
3. **The browsing multiple-testing trap.** A visitor who tries 30 Combos and finds one with p = 0.03 has found nothing: about 24 of 480 would show p < 0.05 if no sky state carried any information. The Combos are also strongly dependent (`long-in` and `short-in` of a state are near mirror images; BTC and ETH move together; Moon quarters nest inside Moon halves), so the count of "hits" swings far more than a binomial count. The expectation is still exact by linearity, which is what the page states. A correction across 480 rules can never pass with N = 500 (Holm's first step needs p < 0.05/480 ≈ 0.0001, and the smallest p is 1/501 ≈ 0.002); the page says this too.
4. **Keeping 480 texts consistent with numbers.** Each certificate quotes Sharpe, beats, n and p; the caveat quotes counts. A text that formats its own number can drift from the Display string. Handled by the export's renderer (`str` values only) and its number-token check, extended to the menu files. The forbidden list bans "significant", so the caveat must say "p below 0.05".
5. **Unavailable and duplicate combinations.** SHORT in spot is FLAT, so `short-in` spot never holds a position and `long-in-short-out` spot equals `long-in` spot. A complement state (Waning Moon = not Waxing Moon) produces Combos whose positions equal those of its partner. Some Combos equal a pre-registered Astrologer Test (Waxing Moon `long-in-short-out` futures is the lunar rule). Two Combos with the same positions but different p-values (different N, different seed key) would contradict each other on the same page. Handled by structural rules, a code-series equality check, and twin reuse.
6. **Look-ahead in new state shapes.** The planet-retrograde states are new code. Using the forward difference `λ(τ + 1 d) − λ(τ)` at the decision instant would peek one day ahead. Handled by the backward difference at the decision instant, which is the same number as the sky file's flag for day d (export R1), and a test that perturbs longitudes after `τ_d`.
7. **Rare or ever-present states.** Jupiter–Saturn reach a conjunction once (2020-12-21) and no other major aspect within 2020–2023; a hard Jupiter–Saturn state would be always FLAT. Seasonal states (Sun elements) repeat yearly, so many circular shifts by about a year are too similar and are excluded; the null may become exhaustive. Handled by `min_active_days` and the report's exhaustive branch.
8. **Seal.** Around-windows look up to 72 h ahead for a known eclipse; the referenced eclipse may be dated 2024-01-0x. That is astronomy, not a test-period result, and must be allowlisted precisely, not by a blanket rule.

## What a simple solution would miss

A loop "for every state, mapping, asset, mode: run, null 1000, dump run file" would take tens of minutes, write 30–60 MB, publish duplicates with conflicting p-values, include always-FLAT spot rules, show a menu where 24 rules "beat Chance" without saying that this is expected, and produce séance lines that quote numbers. This is a hard task.

## Menu size

| Dimension | Options | Count |
|---|---|---|
| Sky state | the 42 states below | 42 |
| Mapping | `long-in`, `short-in`, `long-in-short-out`, `short-in-long-out` | 4 |
| Asset | `BTCUSDT`, `ETHUSDT` | 2 |
| Mode | `spot`, `futures` | 2 |
| **Grid keys** | 42 × 4 × 2 × 2 | **672** |

Unavailable by structure:

| Reason | Keys | Count |
|---|---|---|
| `spot_never_holds`: spot `short-in` | 42 states × 2 assets | 84 |
| `spot_same_as`: spot `long-in-short-out` = spot `long-in` | 42 × 2 | 84 |
| `same_as`: complement duplicates (3 complement states × 2 assets × 4 keys) | see "Availability" | 24 |
| **Combos** | 672 − 192 | **480** |

Per asset: 39 ordinary states × 6 (futures 4, spot 2) + 3 complement states × 2 (futures `long-in`, `short-in`) = 240. The `too_rare`/`too_common` and code-equality checks (Req 4.4, 4.5) are expected to remove none; the build reports the final count, and a change from 480 is listed in the build summary, not hidden.

## Module and data flow

```
rules/menu.yaml ── menu.parse_menu_file(text) -> MenuSpec          (pure, strict loader like rules)
                       │
export.collect_inputs ─┤ rules.build_sky_context(eph, dev_days, menu.window_rules(spec))   ONE sky.detect
                       │ sky_years (already collected for act 1)                            retrograde states
                       ▼
menu.state_activity(spec, ctx, dev_days, sky_years) -> {state_id: StateActivity}           (pure)
menu.grid(spec, activity, assets, modes) -> (combos: list[ComboDef], unavailable: dict)  (pure)
menu.positions(combo_def, activity) -> rules.Signal                                       (pure)
                       ▼
export._menu(inputs): per Combo: twin lookup | report.evaluate_rule(n_null=N_MENU, family_size=1)
                      engine.run at 1x (+2x, 3x futures), cloud, texts -> files
```

`menu.py` depends on `rules`, `sky`, `engine` and `report` (as the report does) and is pure except two I/O edges added by the amendment: `check_final_record(root)` (reads one file and hashes it) and `load_test_block_market(root, data_root)` (the gated test-period loader). `export` owns the menu files and texts. `report` is unchanged.

`StateActivity`: `active: np.ndarray[bool]` per development day; `in_reason`, `out_reason: np.ndarray[object]` (event id or `None`); `n_active`, `n_inactive`.

`ComboDef`: `key`, `id`, `state`, `mapping`, `asset`, `mode`, `rule_id = f"menu-{state}-{mapping}"`, `test_key = report.test_key("menu", rule_id, asset, mode, 1, "dev", "direction")`.

## `rules/menu.yaml`

```yaml
version: 1
preregistered_on: "YYYY-MM-DD"       # the commit date; before any menu build
n_null: 500
orb_deg: <copied from rules/astrologer.yaml orb_deg>
min_active_days: 10
mappings: [long-in, short-in, long-in-short-out, short-in-long-out]
states:
  - id: waxing-moon
    group: moon
    label: "Waxing Moon"
    help_text: "From each New Moon until the next Full Moon, about two weeks of every month."
    from_to: [{from: {kind: moon_phase, subtype: new}, to: {kind: moon_phase, subtype: full}}]
  - id: waning-moon
    complement_of: waxing-moon
    ...
  - id: venus-retrograde
    retrograde: venus
  - id: lunar-eclipse-window
    around: {event: {kind: lunar_eclipse}, days_before: 3, days_after: 3}
  - id: mars-saturn-hard
    while_aspect: {bodies: [mars, saturn], angles: [90, 180]}     # orb = file orb_deg
```

The loader builds `rules.FromToWindow`, `AroundWindow`, `AspectWindow` objects (position `LONG`) through the same validation helpers as `rules.parse_rule_file` where they are reusable, and rejects any kind, subtype, body or angle that `rules` rejects. A `complement_of` state must have the exact complement definition (checked on the development days: `active_B == ~active_A` on every day; failure is an error, not a silent drop).

## Sky states

`label` and `help_text` are shown in the menu. Séance phrases (`in` / `out`) are fixed in `export.py`, keyed by state id. Orb `o` = the file's `orb_deg`.

| # | id | Definition | Help text (shape) | Séance in / out |
|---|---|---|---|---|
| 1 | `waxing-moon` | from new to full | From each New Moon until the next Full Moon, about two weeks of every month. | The Moon grows from darkness toward full / The Moon wanes from full toward darkness |
| 2 | `waning-moon` | from full to new; complement of 1 | From each Full Moon until the next New Moon. | The Moon wanes from full toward darkness / The Moon grows from darkness toward full |
| 3 | `moon-new-to-first-quarter` | new → first_quarter | From each New Moon until the next first-quarter Moon, about a week. | A thin new Moon is born / The young Moon reaches its first quarter |
| 4 | `moon-first-quarter-to-full` | first_quarter → full | From each first-quarter Moon until the next Full Moon. | The half Moon swells toward fullness / The Moon reaches its fullness |
| 5 | `moon-full-to-last-quarter` | full → last_quarter | From each Full Moon until the next last-quarter Moon. | The full Moon begins to wane / The waning Moon halves its face |
| 6 | `moon-last-quarter-to-new` | last_quarter → new | From each last-quarter Moon until the next New Moon. | The Moon fades toward its darkest night / The Moon is reborn |
| 7 | `bright-moon` | first_quarter → last_quarter | The bright half of the month: from each first-quarter Moon until the next last-quarter Moon. | The Moon shows more light than dark / The Moon turns more dark than light |
| 8 | `dark-moon` | last_quarter → first_quarter; complement of 7 | The dark half of the month: from each last-quarter Moon until the next first-quarter Moon. | (swapped phrases of 7) |
| 9 | `new-moon-days` | around new, 1 day before, 1 day after | Days whose close is within 24 hours of a New Moon. | The Moon hides its face, newly born / The new Moon's night has passed |
| 10 | `full-moon-days` | around full, 1 / 1 | Days whose close is within 24 hours of a Full Moon. | The full Moon stares down / The full Moon's night has passed |
| 11 | `mercury-retrograde` | mercury_retrograde start → end | While Mercury appears to move backward against the stars, three to four times a year for about three weeks. | Mercury halts and walks backward across the sky / Mercury walks forward again |
| 12 | `mercury-direct` | end → start; complement of 11 | Whenever Mercury is not retrograde. | (swapped phrases of 11) |
| 13 | `mercury-stations` | around mercury_retrograde (both subtypes), 3 / 3 | Days whose close is within 3 days (72 hours) of a Mercury station, when it seems to stand still. | Mercury stands still and trembles / Mercury moves on |
| 14–20 | `venus-retrograde`, `mars-retrograde`, `jupiter-retrograde`, `saturn-retrograde`, `uranus-retrograde`, `neptune-retrograde`, `pluto-retrograde` | `retrograde: <body>` | Days on which {Planet}'s position along the zodiac moved backward since the previous day. {frequency phrase} | {Planet} halts and walks backward across the sky / {Planet} walks forward again |
| 21 | `lunar-eclipse-window` | around lunar_eclipse (all subtypes), 3 / 3 | From 3 days (72 hours) before to 3 days after each lunar eclipse, endpoints included. Eclipses are predicted years ahead, so this is not hindsight. | The Earth's shadow gathers around the Moon / The shadow lifts from the Moon |
| 22 | `venus-jupiter-conjunction` | while_aspect venus+jupiter [0] | While Venus and Jupiter are within {o}° of the same zodiac degree. | Venus and Jupiter, the two benefics, embrace / Venus and Jupiter part |
| 23 | `venus-jupiter-harmonious` | [60, 120] | While Venus and Jupiter are within {o}° of a sextile (60°) or trine (120°). | Venus and Jupiter greet each other in harmony / The benefics' greeting fades |
| 24 | `venus-jupiter-hard` | [90, 180] | … of a square (90°) or opposition (180°). | Venus and Jupiter glare across the sky / The benefics' quarrel fades |
| 25–27 | `mars-saturn-conjunction`, `-harmonious`, `-hard` | same shapes for mars+saturn | same shapes | Mars and Saturn, the two malefics, {embrace / greet each other / lock in a hard aspect} / Mars and Saturn part |
| 28 | `jupiter-saturn-conjunction` | jupiter+saturn [0] | While Jupiter and Saturn are within {o}° of the same zodiac degree (the "Great Conjunction" of December 2020 is the only one in 2020–2023). | Jupiter and Saturn, the great slow lords, meet / Jupiter and Saturn part |
| 29–32 | `sun-fire`, `sun-earth`, `sun-air`, `sun-water` | from_to sun_ingress, one window per sign of the element (e.g. fire: aries → taurus, leo → virgo, sagittarius → capricorn) | While the Sun is in a {element} sign ({signs}), about three months a year. | The Sun walks the {element} signs / The Sun leaves the {element} signs |
| 33–35 | `sun-cardinal`, `sun-fixed`, `sun-mutable` | one window per sign of the modality | While the Sun is in a {modality} sign ({signs}), about four months a year. | The Sun walks the {modality} signs / The Sun leaves the {modality} signs |
| 36–39 | `moon-fire`, `moon-earth`, `moon-air`, `moon-water` | from_to moon_sign_ingress | While the Moon is in a {element} sign ({signs}); the Moon changes sign every two to three days. | The Moon walks the {element} signs / The Moon leaves the {element} signs |
| 40–42 | `moon-cardinal`, `moon-fixed`, `moon-mutable` | moon_sign_ingress | While the Moon is in a {modality} sign ({signs}). | The Moon walks the {modality} signs / The Moon leaves the {modality} signs |

Groups (for `<optgroup>`): `moon` (1–10), `mercury` (11–13), `planets` (14–20), `eclipses` (21), `aspects` (22–28), `sun_signs` (29–35), `moon_signs` (36–42).

Elements: fire = Aries, Leo, Sagittarius; earth = Taurus, Virgo, Capricorn; air = Gemini, Libra, Aquarius; water = Cancer, Scorpio, Pisces. Modalities: cardinal = Aries, Cancer, Libra, Capricorn; fixed = Taurus, Leo, Scorpio, Aquarius; mutable = Gemini, Virgo, Sagittarius, Pisces.

Frequency phrases (help text of 14–20, no claim): Venus "about every year and a half, for about six weeks"; Mars "about every two years, for about two and a half months"; Jupiter, Saturn "every year, for about four months"; Uranus, Neptune, Pluto "every year, for about five months". These are textbook periods; the task that writes the file checks them against the computed activity runs (`tasks.md` 2).

### Retrograde shape (new code, Req 2.3)

`active[d] = wrap180(λ(τ_d) − λ(τ_d − 86 400 s)) < 0`, `wrap180(x) = ((x + 180) mod 360) − 180`, `τ_d` = 00:00 UTC of day d+1. Longitudes come from the export's `sky_years` arrays (00:00 UTC of every day 2020-01-01 … 2028-01-01), so `λ(τ_d)` is index d+1 of the 2020-based concatenation and `λ(τ_d − 1 d)` is index d. This equals the act-1 sky file flag of day d. Reason ids: a run of active days starting at d gets `retrograde_window:<body>:start:<τ_d stamp>`; the first inactive day after a run gets `…:end:<stamp>`. Their events in the Combo file have `synthetic: true` and the label "{Planet} turns backward in the sky (the daily motion changed direction on this day; the exact station time is not computed)". Near a station the flag can differ by one day from an hourly definition; Mercury therefore uses its station events (Req 2.4).

### Activity from `rules.positions`

For from_to, around and while_aspect states, `menu.window_rules(spec)` returns one `rules.Rule(id=f"menu-state-{state}", claim=label, windows=…)` per state with every window's position `LONG`. `rules.positions` returns the Positions frame; `active = position == "LONG"`; `in_reason` = its `reason_event_id` on active days; `out_reason` = its `reason_event_id` on inactive days (the flat reason: the most recent `to` event for from_to; `None` for around and while_aspect). All states share one `rules.build_sky_context` over the development days with `pairs` = the three menu pairs (venus+jupiter, mars+saturn, jupiter+saturn).

## Mappings (Req 3)

| id | Label | active day | inactive day |
|---|---|---|---|
| `long-in` | LONG while it lasts, FLAT otherwise | LONG | FLAT |
| `short-in` | SHORT while it lasts, FLAT otherwise | SHORT | FLAT |
| `long-in-short-out` | LONG while it lasts, SHORT otherwise | LONG | SHORT |
| `short-in-long-out` | SHORT while it lasts, LONG otherwise | SHORT | LONG |

`menu.positions(combo, activity)` returns a `rules.Signal` (`rule_id = combo.rule_id`, `reason_event_id` = `in_reason` on active days, `out_reason` on inactive days). The spot mapping stays in the engine (`report.position_codes`). In spot, `short-in-long-out` holds FLAT while the state lasts and LONG otherwise; its certificate carries the spot note "In spot mode its SHORT windows are held FLAT."

## Availability (Req 4)

Write a mapping as the pair (active position, inactive position) and B = not A. Then B's mapping (x, y) equals A's mapping (y, x).

| B key | Equal A key | Futures | Spot (S → F) |
|---|---|---|---|
| `long-in` (L, F) | A (F, L) | not in the menu → available | = A `short-in-long-out` spot (F, L) → `same_as` |
| `short-in` (S, F) | A (F, S) | not in the menu → available | `spot_never_holds` |
| `long-in-short-out` (L, S) | A `short-in-long-out` (S, L) | `same_as` | `spot_same_as` |
| `short-in-long-out` (S, L) | A `long-in-short-out` (L, S) | `same_as` | (F, L) on B = (L, F) on A = A `long-in` → `same_as` |

So per complement state and asset: 4 `same_as` keys (two futures, two spot); spot `short-in` and spot `long-in-short-out` are counted in the general spot rows. Order of checks: `spot_never_holds`, `spot_same_as`, `too_rare`/`too_common`, structural `same_as`, then the code-equality check over all remaining keys in menu order (Req 4.5). Every reason is a template with labels only:

| Code | Text |
|---|---|
| `spot_never_holds` | `Spot mode cannot hold SHORT: every SHORT day is held FLAT, so this rule would never hold a position.` |
| `spot_same_as` | `In spot mode SHORT is held FLAT, so this is the same rule as "{other_label}".` |
| `same_as` | `This gives exactly the same daily positions as "{other_label}".` |
| `too_rare` | `This sky state occurs on too few days in 2020–2023 for Chance to be measured.` |
| `too_common` | `This sky state lasts through almost all of 2020–2023, so the rule would barely change position.` |

`unavailable[key] = {"code": …, "text": …, "same_as": <combo key> | null}`. Combo label: `"{state label} · {mapping label} · {asset name} · {mode}"`.

## Menu null (Req 5)

### Choice of N

| N | Smallest p | MC s.e. of p at 0.05 | Null stage (480 Combos, upper bound) | Sharpe values per file |
|---|---|---|---|---|
| 200 | 0.0050 | 0.015 | ≤ 5 min | 1.2 KB |
| **500** | **0.0020** | **0.0097** | **≤ 12 min** | **3 KB** |
| 1000 | 0.0010 | 0.0069 | ≤ 24 min | 6 KB |

Upper bounds from the report's "one 1000-row null on 1461 days < 3 s"; actual times are likely 2–4× lower (unmeasured). Size is not the constraint (3 KB of 50 KB); runtime is. N = 500 halves the dominant stage, keeps p resolution far finer than the 0.05 threshold the caveat uses, and gives a histogram as smooth as the featured one at a glance. N = 200 would make p near 0.05 uncertain by ±0.03 (two s.e.), visible to a visitor comparing two Combos. Combos are descriptive, so no Holm bar requires a finer p. Pre-registered twins keep N = 1000.

### Evaluation

For each Combo in menu order:

1. Twin check: if `report.position_codes(signal, mode)` equals `position_codes` of the Astrologer positions for some rule with the same asset (featured Tests exist for both modes), reuse that Verdict `v` (`twin_of = v.test_key`); no new null.
2. Otherwise `v = report.evaluate_rule(oracle="menu", rule_id=…, asset=…, positions=signal, ohlcv, funding, cfg=EngineConfig(mode, 1), period="dev", n_null=N_MENU, family_size=1)`. `v` is not passed to `apply_family`; the export sets the certificate fields of Req 6.2 directly from `in_family = False` (Combo keys are not in `DEFAULT_FAMILY`). The implementation task confirms that `evaluate_rule` leaves `status` as the report's descriptive status for a key outside the Family, or maps it to `"descriptive"` in the export only; no report code changes.
3. Runs: `engine.run` at 1x; futures also 2x and 3x (viewer option). Gate: 1x Sharpe equals `v.dev["sharpe"]`.
4. Cloud: first 30 offsets of `v.null.offsets` (drawn order), `report.null_equity_curves`, the export's cloud gate (Sharpe of those curves equals `v.null.sharpes[:30]`).

### Expected and observed counts (Req 7)

For Combo c with null size `N_c` (500, 1000 for twins, or fewer when exhaustive), `k_max(N_c)` = the largest k with `(k + 1)/(N_c + 1) < 0.05` (`report.k_max_for(N_c, 1)`); under exchangeability P(p_c < 0.05) = `(k_max + 1)/(N_c + 1)` (25/501 ≈ 0.0499 for N = 500). `E = Σ_c` of that over testable Combos, computed in `Fraction`, displayed with one decimal (`fmt_num(E, 1)`). The circular shift is not an exact permutation test, so "about" is part of the text. Observed = number of testable Combos with `p < 0.05`. Untestable Combos are excluded from n, E and observed.

## Texts

All through `export._render` (str values only), number-token check and forbidden list (Req 10, 9.3).

### Index `multiple_testing.text`

`This menu holds {n} rules you can test. None was pre-registered, none is in the Holm family, and none receives a verdict. If no sky state carried any information about prices, about {expected} of these {n} rules would still show a p-value below 0.05 in 2020–2023 by chance alone; {observed} do. The rules overlap heavily (a LONG rule and its SHORT mirror, Bitcoin and Ether, a Moon quarter inside a Moon half), so the real count of chance hits can be far above or below {expected}. No correction across all {n} rules could ever pass: Holm's first step would need a p-value below 0.05/{n}, and the smallest p-value a menu rule can reach is {min_p}. A low p-value found by browsing is a reason for a new pre-registered test, not evidence.`

Display fields beside it: `n_display`, `expected_display`, `observed_display`, `min_p_display` (= `fmt_p(0, N_MENU)`, "0.0020 (1 in 501)"), `n_null_display`. The index's `status_text` (app contract): `Autopsy notes, not verdicts: each rule here is compared with {n_null} shifted calendars of itself on 2020–2023 prices. The test period 2024–2026 is sealed.`

### Combo certificate

Same fields as the export's `descriptive` certificate with these templates:

- `heading`: `Autopsy notes: {combo_label}, 1x`
- `cause_label`: `Status`; `cause`: `chosen from the menu; not pre-registered; no verdict`
- `verdict`: `Chosen from a menu of {n} rules; not pre-registered and not in the Holm family, so it receives no verdict. Its Sharpe of {S} beat {beats} of {n_null} shifted calendars (uncorrected p = {p}).` + spot note when `spot_mapped` + twin note `These are exactly the positions of the pre-registered rule "{rule_name}"; the numbers shown are that rule's, and its certificate in the Autopsy is the one that counts.`
- untestable: export's descriptive untestable text.
- `rank`, `detection`: export templates, with the detection sentence's Holm clause replaced by `… would on average fall short of an uncorrected p below 0.05.` (m = 1).
  Fields on `dev.certificate` (added in the menu round, run 4): `detection_display` (headline value, `export.fmt_detection`, or null), `detection_kind` (`permutation` | `analytic` | null, by `export.resolve_detection`), `detection_m_display` (`"1"`), `detection_n_active_display`, `detection_text`. The numbers are the `detection` object that `menu.evaluate_dev` stored in the menu results (`report.detection_limits`, m = 1, development period only); the export recomputes nothing.
- `caveat_text`: the index `multiple_testing.text` (copied; same Display fields copied into the Combo's `multiple_testing` object).

### Séance

`"{phrase}… the spirits counsel buying."` (LONG) or `"… selling."` (SHORT); `phrase` = the state's `in` phrase when the trade's entry day is the first held day of an active run, else its `out` phrase. Per Combo at most four distinct lines, stored once (`seance_texts`) and referenced by index from trades. A test checks: no digit in any phrase, every state has both phrases, no forbidden phrase, `…` (U+2026) present. The séance describes what the rule believes; certificates say what happened.

## Data contract additions

### `menu/index.json` (`astral-autopsy/menu-index`, schema_version 1)

App contract plus: `dimensions[0].options[*].group`, `groups: [{id, label}]`, `unavailable[key] = {code, text, same_as}`, `combos[key] = {id, path, twin_of: <test_key> | null, untestable: bool}`, `multiple_testing: {n, n_display, expected_display, observed, observed_display, min_p_display, n_null, n_null_display, text}`, `menu_sha256`, `preregistered_on`. Keys of `combos` and `unavailable` are sorted (canonical JSON).

### `menu/combos/<id>.json` (`astral-autopsy/combo`, schema_version 1)

```jsonc
{
  "schema": "astral-autopsy/combo", "schema_version": 1, "build_id": "…",
  "key": "waxing-moon|long-in|BTCUSDT|futures", "id": "c001", "rule_id": "menu-waxing-moon-long-in",
  "labels": {"state": "…", "state_help_text": "…", "mapping": "…", "asset": "…", "mode": "futures", "combo": "…"},
  "twin_of": null,
  "dev": {
    "period": "dev", "sample": "dev", "start_day": "2020-01-01", "n_days": 1461,
    "rule_positions": [[0, 5, 1], …], "held": [[0, 6, 1], …], "spot_mapped": false,   // run-length, as run files
    "leverages": ["1", "2", "3"],
    "equity": {"day_index": [0, 7, …, 1460],                 // W7 = 210
               "milli": {"1": [1000, …], "2": […], "3": […]},
               "extent_milli": {"1": [min, max], …}},
    "liquidation": {"1": null, "2": null, "3": {"day": "…", "position": "…", "text": "…"}},
    "summary": {"1": {"sharpe_display", "total_return_display", "max_drawdown_display", "final_equity_display",
                      "trade_count", "text"}, …},              // computed from daily equity in Python
    "trades": {"n": 123, "position": [1, -1, …], "entry_day": [5, …], "exit_day": [19, …, null],
               "event": [0, 1, …], "seance": [0, 1, …],      // indices into events / seance_texts
               "pnl_display": ["+3.21%", …], "funding_display": […] | null, "costs_display": […],
               "exit_reason": ["signal", …], "units_text": "Trade figures are at 1x, as fractions of equity at entry."},
    "events": {"ts_utc": ["…Z", …], "label": [0, …], "lon10": [3421, …], "synthetic": [false, …],
               "labels": ["Full Moon", …]},
    "seance_texts": ["The Moon grows from darkness toward full… the spirits counsel buying.", …],
    "chance": {"method": "circular_shift", "method_text": "…", "n_null": 500, "n_admissible": 1300,
               "sharpes": [500 numbers, 3 dp], "histogram": {"edges": [41], "counts": [40], "real_x": 0.0},
               "real_sharpe_display": "…", "median_display": "…", "p_display": "…", "rank_text": "…",
               "cloud": {"n_curves": 30, "of": 500, "step_days": 14, "day_index": [0, 14, …, 1460],   // W14 = 106
                         "offsets": […], "curves_milli": [[…]], "oracle_milli": […],
                         "buy_and_hold_milli": […], "extent_milli": [min, max]},
               "untestable": false, "untestable_text": null},
    "certificate": {…export descriptive certificate fields…, "in_family": false, "holm_pass": null, "alive": null},
    "multiple_testing": {…copied from the index…}
  },
  "test": {"status": "sealed"}
}
```

Event index is 0-based into `events` (`ts_utc` sorted ascending, de-duplicated). `day_index` arrays always end at `T − 1`. The trade's `exit_day` is `null` for an open-at-end trade. 2x/3x per-trade figures are not exported; the trade table states `units_text`.

### Requests to the app spec

1. Act 5b renders the compact Combo schema above (decimated equity and cloud, columnar 1x trades) instead of a featured run block.
2. `<optgroup>` from `groups`; disabled options show `unavailable[key].text`; when `same_as` is set, a button selects that Combo.
3. The `multiple_testing.text` is shown above the certificate on every Combo, not behind a toggle.
4. Budget rows updated as in "Sizes".

## Runtime (Req 12)

| Stage | Work | Estimate (unverified) |
|---|---|---|
| Menu Sky context | one `sky.detect` over dev ± 400 days with 3 pairs | 30–120 s |
| State activity | 35 states through `rules.positions` (the 7 Moon-sign states share ≈ 1000 Moon ingress events over the span; `rules` cross-checks instants near events) | 10–180 s |
| Retrograde states | 7 × array differences on `sky_years` | < 1 s |
| Grid, availability, code equality | 672 keys, 1461-day int8 comparisons | < 2 s |
| Engine runs | 240 spot × 1 + 240 futures × 3 = 960 `engine.run` | 1.5–5 min |
| Nulls | ≈ 470 non-twin Combos × one 500-row `returns_fast` + Sharpe | 2–12 min |
| Clouds and gates | 480 × 30 rows | < 1 min |
| Texts, serialisation, validation | ≈ 19 MB | < 1 min |
| **Menu total** | | **≈ 5–20 min**, with `--jobs 4` ≈ 2–6 min |

`--jobs N` (CLI only, not in `BuildConfig`, not in `build_id`) runs the per-Combo stage in a `concurrent.futures.ProcessPoolExecutor`; results are collected by Combo id and assembled in menu order, so bytes do not depend on N. Seeds come from test keys, not from worker order.

## Sizes (Req 11)

Estimates (raw), unverified until the first real build; gzip ≈ 35–40 % of raw for digit arrays (export measurement: 116 002 B → 44 747 B).

| Part | Typical Combo | Worst Combo (Moon-sign `long-in-short-out`, futures) |
|---|---|---|
| Cloud: 30 × 106 points × ≈ 5 chars + oracle and buy-and-hold | 17 KB | 17 KB |
| Equity: 3 × 210 milli values | 3 KB | 3 KB |
| Null Sharpe values (500) + histogram | 4 KB | 4 KB |
| Run-length positions | 0.5 KB | 4 KB |
| Trades (≈ 50 B each at 1x) | 1–5 KB (15–100 trades) | 16 KB (≈ 320 trades) |
| Events (≈ 35 B each) + labels | 1–4 KB | 11 KB |
| Certificate, summaries, texts, caveat, labels | 6 KB | 6 KB |
| **Total** | **≈ 33–40 KB raw / 13–16 KB gz** | **≈ 61 KB raw / 23 KB gz** |

Totals: 480 × ≈ 38 KB ≈ 18 MB raw / ≈ 7 MB gzip; `menu/index.json` ≈ 65 KB raw (480 combo entries ≈ 100 B, 192 unavailable entries ≈ 150 B, 42 help texts ≈ 200 B) / ≈ 12 KB gzip.

| Path | App budget | Proposed |
|---|---|---|
| `menu/index.json` | 40 KB / 8 KB | **96 KB / 16 KB** |
| `menu/combos/<id>.json` | 80 KB / 25 KB | unchanged |
| Menu total | 14.4 MB / 4.5 MB (180 files) | **20 MB / 8 MB** (480 files) |
| Data total (sealed) | 20 MB / 6.5 MB | **26 MB / 10 MB** |

After the first real build, budgets follow the export's rule (measured + 25 %, rounded up to the next KB) if the owner approves (Open question 3). `export.BUDGETS` gains the two menu patterns. GitHub Pages' 1 GB site limit is not at risk; the cost is repository growth per data rebuild.

## Seal (Req 8)

- Market and funding come from the export's already loaded development frames; the menu loads nothing.
- `validate` seal scan covers `menu/`: every `test` equals `{"status": "sealed"}`; `n_days == T`; run-length sums `== T`; `day_index[-1] == T − 1`; trade days `< T`; strings with a date ≥ 2024-01-01 are violations except paths `menu/combos/*:dev.events.ts_utc[*]`. Texts are never allowlisted.
- No Combo, index field or text mentions a test-period number; `multiple_testing` counts are development-period counts and say "in 2020–2023".

## Amendment of 2026-12-03 (Req 7.5, 7.6, 14, 15)

Source: `docs/preregistration-2026-12-03-menu.md` (commit 6b3bd26, binding). Written before any menu code ran.

### What makes the amendment hard

1. **The seal moves.** A third function now lifts it. A gate that runs after a market file is opened, or a second `unseal_test=True` site, would be a leak. Handled by one function, `menu.load_test_block_market(root, data_root)`, whose first statement is `check_final_record(root)` (exists, sha256 equal to the pinned value) and which then calls `market.resolve_data_root` and the two loaders. The seal tests in `test_market.py`, `test_final.py` and `test_vigil.py` allow exactly `final.load_test_market`, `vigil_store.load_prelive_sources` and this function (two keyword sites: candles and funding).
2. **A block that looks like a verdict.** A test p-value, a rank or the null values would let a reader do the Holm-free test the note forbids. Handled by storing only the Sharpe, the median, the null method, its size and `"above"`/`"below"`; the null's Sharpe values are dropped inside the function (`test_block`), and `p`, `k`, `beats` are never computed (the block calls `circular_shift_null` directly, not `evaluate_rule`).
3. **Ties in the pick.** Float p-values tie often (all twins at 1/1001, many Combos at 1/501). Handled by exact `Fraction(k + 1, n + 1)` and a total order key `(p, state index, mapping index, asset index)`.
4. **The caveat must come first.** The page must say how the pick was found before showing its test years. Handled by a generated `before_reveal_text` in the index's `pick` block; the app renders it before the test block (request to the app spec).

### Loader choices already spelled in `rules/menu.yaml`

- Items carry no `position`: the loader adds `LONG` and calls `rules._parse_window` on the Rule-file form (`{from, to, position}`, `{around: <event>, days_before, days_after, position}`, `{while_aspect: {...}, position}`), so validation is the rules module's, unchanged. Each state must have exactly one of `from_to`, `around`, `while_aspect`, `retrograde`.
- `around: {event: {kind: mercury_retrograde}, …}` with no `subtype` means both stations: `rules._select` with `subtype None` merges every subtype of the kind (as for `lunar_eclipse`).
- `retrograde: <body>`: one of Venus to Pluto; activity by the backward difference above, from `sky.ecliptic_longitudes` at 00:00 UTC of days `d0 … dT` (T + 1 values).
- `while_aspect` uses the file's `orb_deg` (3.0); no per-state orb is accepted.

### Grid order and ids

Menu order is state (file order) × mapping (file order) × asset (`BTCUSDT`, `ETHUSDT`) × mode (`spot`, `futures`, the engine's order). Combo ids `c001…` follow that order over available keys.

### Test-period block (Req 14)

```
menu.load_test_block_market(root, data_root)      # check_final_record(root) FIRST, then the only new unseal site
menu.state_activity(spec, test_ctx, test_days, retro_lons_test)   # astronomy only
menu.test_block(combo, signal_test, ohlcv_test, funding_test, n_null=500) ->
    {"status": "computed", "period": "test", "start_day": "2024-01-01", "n_days": 1035,
     "sharpe": float, "null_median": float, "null_method": str, "n_null": int, "n_admissible": int,
     "vs_median": "above" | "below", "equity_milli_1x": [...decimated...]}
```

`vs_median` is `"above"` iff Sharpe > median (the `report.alive` comparison, without the development condition). For a constant code series (degenerate null) the block has `vs_median: null` and `untestable: true`. Twins get their own 500-shift block (Req 14.5); their Autopsy block used the exhaustive null of up to 976 offsets, so the two medians can differ in the last digits. This is listed as Open question 4.

### The "lowest p of the menu" pick (Req 15)

`menu.pick(results)`: over available futures Combos, `min` by `(Fraction(k + 1, n_null + 1), state_index, mapping_index, asset_index)`. An untestable Combo has `n_null = 0`, so p = 1; it stays a candidate (the note says every available futures Combo) and can only be picked if every candidate has p = 1. The index holds `pick: {key, id, p_display, caveat_text, before_reveal_text}`:

`before_reveal_text`: `This rule was not chosen by its stars. It was found by browsing {n} menu rules for the smallest p-value in 2020–2023, and about {expected} of those {n} rules would show a p-value below 0.05 by chance alone. A low p-value found by browsing is a reason for a new pre-registered test, not evidence. Its unseen years, 2024 to 2026, follow.`

The scene's heading is `The menu's smallest p-value`; no text calls it the best.

### Results file (`results/menu-<date>.json`, schema `astral-autopsy/menu-results`)

Written by `python -m astral_autopsy menu --date YYYY-MM-DD` (development only) and, with `--test-block`, by the same command after the gate. It holds `meta` (menu sha256, `preregistered_on`, `n_null`, dev period, dev report sha256), `grid` (`combos` in menu order with id, key, twin_of, untestable; `unavailable`), `multiple_testing` (`n`, `expected` as an exact fraction string and float, `observed`, `min_p`), `pick`, and per Combo `dev` (metrics, p, k, n_null, beats, method, n_admissible, null Sharpe values, detection at m = 1, equity in milli every 7 days at each leverage) and `test` (`{"status": "sealed"}` or the block). The export reads this file; it never recomputes.

### Export of the amendment

`export.menu_files(results, build_id)` returns `{"menu/index.json": bytes, "menu/combos/<id>.json": bytes, …}` from a results file. It is not called by `build` until a real menu results file exists (next run), so every existing output stays byte-identical. Menu budgets (`export.MENU_BUDGETS`) start at the design's estimates and are replaced by measured size + 25 % after the first real menu export.

## Astronomy references (Req 13.3)

Checked within ±1 day of the decision-day activity (from memory of published almanac dates; the test task records the source it checks against, e.g. NASA/JPL Horizons or a published ephemeris table):

| State | Expected active span (UTC days, approximate) |
|---|---|
| `venus-retrograde` | 2020-05-13 → 2020-06-25; 2021-12-19 → 2022-01-29; 2023-07-22 → 2023-09-03 |
| `mars-retrograde` | 2020-09-09 → 2020-11-13; 2022-10-30 → 2023-01-12 |
| `jupiter-saturn-conjunction` | contains 2020-12-21 (exact conjunction about 18:00 UTC) |
| `sun-fire` | starts 2020-03-20 (Sun enters Aries 2020-03-20 about 03:50 UTC) |
| `lunar-eclipse-window` | contains 2021-05-26 (total lunar eclipse) and 2022-11-08 (total) |
| `mercury-retrograde` | identical activity to the Astrologer's Mercury rule (same events) |

These dates are unverified in this session; a failing check is investigated, not loosened.

## Testing strategy

- **Pure unit and property tests (no ephemeris):** mapping algebra (Hypothesis on random bool activity: decision codes, spot mapping, the complement table); availability partitions the grid and the reason table; code-equality check catches injected duplicates; retrograde activity from synthetic longitudes (sign of the backward difference; perturbing `λ` at indices > d+1 does not change `active[d]`); `E` formula against brute force for small N; séance phrase table (no digits, both sides, forbidden list); text number tokens; sealed blocks and seal scan with injected violations; compact schema shapes; determinism across two runs and across `--jobs 1` vs `--jobs 2`.
- **Fixture export on `data/sample/`** (91 days): menu with a small `n_null` (the `stats`-style injection point the export already has), checks file set, schemas, budgets mechanism, twin reuse on a synthetic twin.
- **Ephemeris tests (budget of the `sky-events` spec):** the astronomy references above on short spans only (one year per check).
- **Real build task:** measured stage times, file sizes and the final Combo count, reported in the task summary.
