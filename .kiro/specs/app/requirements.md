# Requirements Document: app

## Introduction

Astral Autopsy is an entertainment and educational project. It is **not financial advice**. There is no scientific evidence that astrology predicts returns. The literature reports small, contested lunar-phase and Mercury-retrograde effects in equities, usually explained by investor beliefs and not by causation, and crypto evidence is weak. The project is **paper trading only**: no exchange accounts, no API keys, no order endpoints. Shorts, leverage and funding are simulated from public historical data.

The app feature is the browser theatre: a static, scroll-driven site in `web/` that tells the five-act story of the autopsy and renders the results that the Python lab has already computed. It answers one question for the visitor: "What did each oracle do, how does it compare with Chance, and what does the autopsy conclude?", using only numbers and texts it finds in `web/data/`.

The binding architecture is tech.md, "Architecture: Python lab, browser theatre": all computation happens offline in Python; the `export` step writes static JSON into `web/data/`; the browser computes nothing; the site is hosted on GitHub Pages, makes no requests except for its own files, and must stay up until 2027-01-29.

The feature provides:

- the five acts (The Summoning, The Astrologer speaks, The Machine awakens, Chance enters, The Autopsy), the "Why did the bot trade?" panel and the leverage viewer option;
- the visual system (palette tokens, typography, spacing, motion, textures) for a candlelit anatomy theatre;
- accessibility, mobile layout and performance budgets;
- the JSON data contract between `export` (Python) and the site, with size budgets, versioning and the sealed test period;
- the frontend stack choice, pending owner approval;
- deployment to GitHub Pages.

This document is written before any backtest result exists. It contains no result and the site must render correctly whatever the results turn out to be.

Out of scope:

- Computing anything shown on the site (sky positions, backtests, Sharpe ratios, nulls, p-values, verdicts, texts). Those belong to the Python specs (`sky-events`, `rules`, `paper-engine`, `report`, `machine`, and the `export` and `seance` modules).
- The content of the act-5 menu (which sky states and position mappings it offers). The `rules` spec defers the menu file format to a later revision; this spec only defines how the site reads the menu from the data.
- The Machine's and the conviction question's internals. Their data blocks here are provisional until the `machine` spec exists.
- Free-text rule entry, user accounts, server-side code, analytics.
- Any claim that a strategy is profitable or that the planets move markets.

## Glossary

- **Site**: The static website built from `web/` and published on GitHub Pages.
- **Build**: The frontend build that turns `web/` sources into the static files of the Site (`web/dist/`).
- **Export step**: The Python command `python -m astral_autopsy build --out web/data` (structure steering), implemented by the `export` module. It is the only writer of `web/data/`.
- **Data contract**: The set of Data files, their schemas, rounding, size budgets and versioning defined in design.md, "Data contract".
- **Data file**: One JSON file under `web/data/` written by the Export step.
- **Display string**: A pre-formatted string in a Data file (for example `"0.42"`, `"p = 0.312"`, `"0.61% per day"`) produced by Python from the same value as the neighbouring number field.
- **Generated text**: Any sentence in a Data file produced by the `seance` module or the Export step from computed results: séance narration, death-certificate verdicts, detection-limit sentences, rank sentences, chart text alternatives.
- **Static copy**: Text written into the Site's source (headings, narrator lines, labels, help text). It must read correctly whatever the results are.
- **Lookup**: Selecting a value from a Data file by key or by array index.
- **Rendering operation**: An operation that turns looked-up values into pixels or DOM: mapping values to screen coordinates, computing axis extents, converting a calendar day to an array index, clamping the Visitor date, inserting Display strings and Generated texts into fixed slots, and animation state.
- **Result computation**: Any operation that produces a number, label, rank, order or decision that the visitor reads as a result: arithmetic on returns, prices, equity, Sharpe values, p-values or longitudes; binning; sorting by value; deriving a verdict, a phase or a retrograde state; scaling by leverage.
- **Period**: `dev` (2020-01-01 to 2023-12-31) or `test` (2024-01-01 to 2026-10-31), as in the steering files.
- **Sealed**: The state of every test-period field before the single final evaluation: the field is exactly `{"status": "sealed"}`, and no test-period price, return, equity, Sharpe or verdict exists in any Data file.
- **Test key**: The report spec's key `"{oracle}|{rule_id}|{asset}|{mode}|{leverage}|{period}|{question}"`.
- **Family**: The report spec's pre-registered, ordered list of Test keys for the Holm correction.
- **Featured test**: The Test the Site shows in acts 2 and 4 for the current selection of rule, asset and mode.
- **Combo**: One entry of the act-5 menu: sky state × position mapping × asset × mode, with its precomputed results.
- **Leverage option**: The viewer's choice of 1x, 2x or 3x in futures mode.
- **Visitor date**: The calendar date used for act 1: the current UTC date of the visitor's clock, or a date the visitor picks.
- **Covered range**: The first and last day of the daily sky snapshots in the Data files.
- **Stage**: The sticky graphic area of an act (wheel, charts) that stays in view while its text Steps scroll past.
- **Step**: One block of scrolling text that, when it enters the viewport, sets the Stage to a defined state.
- **Reduced-motion mode**: The Site's behaviour WHEN the visitor's system reports `prefers-reduced-motion: reduce` or the visitor turns motion off with the Site's own control.
- **Token**: A named design value (colour, size, spacing, duration) defined once in CSS custom properties.
- **Contrast ratio**: The WCAG 2.x contrast ratio between two colours.

## Requirements

### Requirement 1: The browser computes nothing

**User Story:** As a skeptic, I want every number on the Site to come from the offline Python lab, so that the browser cannot silently disagree with the tested code.

#### Acceptance Criteria

1. THE Site SHALL obtain every number, label and decision that it presents as a result (sky positions, phases, retrograde states, prices, equity, trades, P/L, liquidations, Sharpe values, null distributions, histograms, ranks, p-values, Holm results, detection limits, statuses, verdicts) by Lookup in the Data files.
2. THE Site SHALL perform only Lookups and Rendering operations, and SHALL NOT perform any Result computation.
3. THE Site SHALL NOT interpolate sky positions between exported snapshots. WHEN a body moves from one exported snapshot to the next, THE Site SHALL change its drawn position in one step (a cross-fade is allowed; a positional tween is not).
4. WHEN the visitor changes the Visitor date, a menu option, the asset, the mode or the Leverage option, THE Site SHALL respond by Lookup only, and SHALL NOT run a backtest, statistic or sky calculation.
5. THE Site SHALL display Display strings as exported and SHALL NOT re-round, re-format or recompute them. Numeric fields SHALL be used only for Rendering operations (for example the y position of a point). WHERE a numeric field is shown as text (the "Show as table" views and the act-1 positions), THE Site SHALL show it with exactly the decimals the Data contract declares for that field, which the Export step has already rounded to, so that the shown text equals the exported value.
6. THE Site SHALL NOT sort results by value, rank them, or choose a default selection by its result. Default selections SHALL follow file order or Family order.

### Requirement 2: Loading data, versions and failure states

**User Story:** As a visitor, I want the Site to fail visibly instead of showing wrong numbers, so that a stale or broken data file never becomes a false finding.

#### Acceptance Criteria

1. THE Site SHALL load `data/manifest.json` first and SHALL locate every other Data file through the manifest (or through `menu/index.json` for Combos).
2. EVERY Data file SHALL carry `schema` (a string naming its type) and `schema_version` (an integer). THE Site SHALL define the schema versions it supports.
3. IF a Data file's `schema` differs from the expected one, or its `schema_version` is not supported, THEN THE Site SHALL NOT render any number from that file and SHALL show, in place of the affected content, a message naming the file, the found version and the supported version.
4. IF a Data file fails to load or to parse, THEN THE Site SHALL show an in-place error message for the affected act with a retry control, and SHALL keep the rest of the Site usable.
5. WHILE a Data file is loading, THE Site SHALL show a placeholder of the final size, so that the layout does not shift when the data arrives.
6. THE Site SHALL request each Data file with a cache key taken from the manifest (the file's content hash), so that a visitor never combines files from two different builds.
7. IF a loaded Data file's `build_id` differs from the manifest's `build_id`, THEN THE Site SHALL treat the file as failed (2.4). (File hashes are checked at build time, Requirement 24.4; the browser compares the declared ids only.)
8. WHERE an optional block is absent (for example the Machine before it is built, or the conviction question), THE Site SHALL show a neutral placeholder that says the block is not available yet, and SHALL NOT show an error.
9. WHEN the manifest declares `fixture: true`, THE Site SHALL show a persistent, visible "FIXTURE DATA — not results" banner on every act.

### Requirement 3: The sealed test period

**User Story:** As the owner of the pre-registration, I want the Site to ship and work before the final evaluation without containing or implying any test-period result.

#### Acceptance Criteria

1. WHILE the manifest's `test_period.status` is `"sealed"`, THE Data files SHALL contain no test-period price, return, equity, trade, null value, Sharpe value, p-value or verdict, and every test-period block SHALL be exactly `{"status": "sealed"}`.
2. WHILE a test-period block is Sealed, THE Site SHALL render it as a sealed state (a visible seal and the static text "Sealed until the final evaluation"), and SHALL NOT render a placeholder number, a zero, an empty chart axis for 2024–2026 data, or any wording that suggests an outcome.
3. WHEN the manifest's `test_period.status` is `"evaluated"`, THE Site SHALL render the test-period blocks from the data with no change to the Site's code.
4. THE Site SHALL behave identically for both states apart from the sealed blocks; the Build SHALL NOT depend on which state the data is in.
5. THE Site SHALL NOT contain a control, flag or URL parameter that reveals or simulates test-period results.
6. THE frontend tests SHALL use only Sealed or synthetic fixture data and SHALL NOT load, compute, print or inspect any real test-period value.

### Requirement 4: Words agree with numbers

**User Story:** As a reader of a death certificate, I want the words to be produced from the same numbers I see, so that the text can never contradict the figures.

#### Acceptance Criteria

1. THE Site SHALL take every verdict text, death-certificate cause, detection-limit sentence ("This autopsy cannot see wounds smaller than X% per day."), rank sentence, liquidation sentence, séance narration and chart text alternative from Generated text in the Data files.
2. THE Site's source and Build output, excluding the copied Data files under `data/`, SHALL NOT contain the phrases "cause of death", "alive, for now", or any sentence that states or implies a result, except as CSS class names or data keys.
3. Static copy SHALL be result-neutral: it SHALL read correctly whether every oracle is alive, every oracle is dead, or the Machine is absent. For example, act 3's Static copy SHALL NOT say that the in-sample curve rises; a sentence about how the curve behaves SHALL come from Generated text.
4. THE Site SHALL show a number inside a sentence only if that number is part of a Generated text or is the Display string of the field the sentence refers to.
5. WHEN a Display string and a Generated text refer to the same value, THE two SHALL show the identical string (checked by the export tests and by Requirement 25.5).
6. THE Site SHALL show a pass/fail word, badge or colour only from an exported boolean or status field (`holm_pass`, `status`, `alive`, `untestable`), never from comparing two numbers in the browser.

### Requirement 5: The story structure

**User Story:** As a visitor with no finance or astrology background, I want a story I can scroll through in order, so that each idea is introduced before it is used.

#### Acceptance Criteria

1. THE Site SHALL be one page with the acts in this order: an opening with the disclaimer, act 1 The Summoning, act 2 The Astrologer speaks, act 3 The Machine awakens, act 4 Chance enters, act 5 The Autopsy (certificates, then "Do you have a belief?"), and a closing section with methods, sources, licences and the disclaimer.
2. Each act SHALL have a Stage and one or more Steps. WHEN a Step's midpoint crosses the middle of the viewport, THE Site SHALL set the Stage to that Step's defined state.
3. THE Site SHALL use the browser's native scrolling. It SHALL NOT hijack, smooth or re-map scroll input, and SHALL NOT block scrolling while an animation runs.
4. Each act SHALL have an anchor (`#summoning`, `#astrologer`, `#machine`, `#chance`, `#autopsy`, `#belief`) and THE Site SHALL provide a table of contents that links to them.
5. WHEN the page is opened at an anchor, THE Site SHALL render that act in the state of its first Step without requiring the visitor to scroll through earlier acts.
6. THE Stage state of every Step SHALL be reachable without continuous scrolling: each act with a scroll-driven playhead (acts 2 and 4) SHALL offer play, pause and "jump to end" controls.
7. THE Site SHALL label every chart with its Period and its sample kind (Requirement 14).

### Requirement 6: Act 1, The Summoning

**User Story:** As a visitor, I want to see the real sky for my date on a turning zodiac wheel, so that the astronomy is concrete before any trading starts.

#### Acceptance Criteria

1. THE Site SHALL draw a zodiac wheel with the 12 tropical signs as 30° sectors, 0° Aries at the left (9 o'clock), and ecliptic longitude increasing counter-clockwise.
2. THE Site SHALL place the Sun, the Moon, Mercury, Venus, Mars, Jupiter and Saturn (and Uranus, Neptune and Pluto WHERE the data contains them) at the longitudes of the daily snapshot for the Visitor date, mark each retrograde body with "℞" from the exported retrograde flag, and show the Moon's phase from the exported phase angle and phase name.
3. THE Site SHALL label the snapshot with its exact instant ("Sky at 00:00 UTC on YYYY-MM-DD") and the frame ("geocentric, tropical").
4. WHEN the Site opens, THE Site SHALL set the Visitor date to the current UTC calendar date of the visitor's clock.
5. THE Site SHALL offer a date input, limited to the Covered range, that sets the Visitor date.
6. IF the Visitor date is before the first or after the last day of the Covered range, THEN THE Site SHALL show the snapshot of the nearest covered day and a visible notice naming the requested date and the date shown.
7. THE Covered range SHALL include every day from 2020-01-01 to at least 2027-01-29 (the Site's required end date); the proposed range is 2020-01-01 to 2027-12-31 (design.md).
8. WHILE Reduced-motion mode is off, THE wheel SHALL rotate as a whole, slowly (one turn in no less than 240 s), without changing any body's position relative to the sign ring.
9. THE Site SHALL provide a visible pause control for the wheel's rotation and for every other animation that lasts more than 5 seconds (WCAG 2.2.2).
10. THE Site SHALL show the bodies' positions also as text (sign and degree, from the exported sign index and tenths-of-a-degree fields with the formatting pinned in design.md) for screen readers and for visitors who cannot read the wheel.
11. THE Site SHALL determine the Visitor date and every day index by comparing and converting `YYYY-MM-DD` strings in UTC, and SHALL NOT use the visitor's local time zone for it.

### Requirement 7: Act 2, The Astrologer speaks

**User Story:** As a visitor, I want to watch a pre-registered rule trade on 2020–2023 prices, so that I see what the rule did before I see how it compares with Chance.

#### Acceptance Criteria

1. THE Site SHALL list the Astrologer rules in file order with each rule's `id`, `claim` and source, all taken from the data.
2. THE Featured test SHALL default to the first rule in file order, `BTCUSDT`, `futures`, leverage 1, and SHALL NOT be chosen by any result.
3. THE Stage SHALL show the asset's daily close price for the development period, the rule's position windows (LONG and SHORT as distinct, labelled bands), the trades as markers at their fill days, the rule's equity curve, and the buy-and-hold reference line labelled "reference only".
4. WHEN the scroll-driven playhead (or the play control) reaches a day, THE Site SHALL reveal prices, windows, trades and equity up to that day only, and SHALL light the bodies of every sky event of that day on a small wheel.
5. THE Site SHALL allow the visitor to change the rule, the asset (`BTCUSDT`, `ETHUSDT`), the mode (`spot`, `futures`) and, in futures mode, the Leverage option (Requirement 13).
6. WHILE the mode is `spot`, THE Site SHALL show that SHORT windows are held FLAT, using a data field, and SHALL show the rule's spot result even when it is always FLAT.
7. THE Site SHALL label the period as "development period 2020–2023; the rules were fixed before any backtest" and SHALL NOT call it in-sample or out-of-sample.

### Requirement 8: Act 3, The Machine awakens

**User Story:** As a visitor, I want to see the Machine learn its own horoscope and be impressed by its in-sample curve, and then see clearly that the in-sample curve is not evidence.

#### Acceptance Criteria

1. WHERE the Machine data exists, THE Site SHALL draw the learned decision tree node by node as the Steps advance, with each split and leaf labelled by its exported astrology wording, and SHALL print the exported horoscope lines ("IF Mars retrograde AND Moon waning → SHORT").
2. WHERE the Machine data exists, THE Site SHALL show the Machine's in-sample equity curve with the in-sample label of Requirement 14, and then its walk-forward equity curve on the same axes, labelled as walk-forward.
3. THE in-sample curve SHALL NOT appear in act 4, act 5, any certificate, any Chance comparison or any verdict field.
4. THE Site SHALL draw the Machine in the Machine colour (cold verdigris) and SHALL distinguish the in-sample curve from the walk-forward curve by line style and by a direct label, not by colour alone.
5. WHERE the Machine data is absent, THE Site SHALL show act 3 as a placeholder ("The Machine has not awakened yet") and acts 4 and 5 SHALL show the Machine's Family members in the state given by the data (pending), without error.

### Requirement 9: Act 4, Chance enters

**User Story:** As a visitor, I want to see the oracle's curve inside a cloud of Chance curves and its Sharpe inside the Chance distribution, so that I can judge for myself whether it stands out.

#### Acceptance Criteria

1. THE Site SHALL draw, for the Featured test at 1x, the exported sample of Chance equity curves as a pale umber cloud, the oracle's own development-period equity curve on top in the oracle's colour, and the buy-and-hold reference line.
2. THE Site SHALL state how many Chance curves are drawn and how many exist (for example "100 of 1000 shifted calendars shown"), and their sampling step (for example "one point per 7 days"), from data fields.
3. THE Site SHALL draw the oracle's curve in the Chance panel from the exported curve that is sampled on the same days as the cloud, so that the oracle and Chance curves are compared at the same resolution.
4. THE Site SHALL draw the exported histogram of the null Sharpe values, a marker at the oracle's Sharpe, and the exported rank sentence and p-value Display string.
5. THE Site SHALL describe the Chance null with the method text from the data (for example "the same rule on 1000 shifted calendars" for `circular_shift`, "1000 label-shuffled retrainings" for `label_shuffle`).
6. WHERE the Machine's Chance data exists, THE Site SHALL show the Machine's real walk-forward curve inside its own label-shuffled cloud, in a separate panel from the Astrologer's.
7. WHEN the Featured test is untestable (`untestable = true`), THE Site SHALL show the exported untestable reason instead of a cloud and histogram.
8. THE Chance cloud and histogram SHALL always be at 1x. WHILE the Leverage option is 2x or 3x, THE Site SHALL label act 4 "Chance comparison at 1x: verdicts are computed at 1x".

### Requirement 10: Act 5, The Autopsy (death certificates)

**User Story:** As a visitor, I want each oracle's verdict on a death certificate with every number it depends on, so that I can see why it is alive or dead.

#### Acceptance Criteria

1. THE Site SHALL show one certificate per Family member, grouped by oracle (Astrologer, Machine) and ordered by Family order, and an oracle-level summary line from Generated text.
2. Each certificate SHALL show, from Display strings: the rule, asset, mode and leverage (1x); the development-period Sharpe; the Chance median; the p-value; the Holm-adjusted p-value and the Family size `m`; the detection limit (headline value and kind); the test-period Sharpe and the test-period Chance median; the verdict Generated text; and the detection-limit Generated text.
3. WHILE the test period is Sealed, each certificate SHALL show the sealed state for its test-period lines (Requirement 3.2) and the verdict Generated text as exported.
4. THE Site SHALL show the Family's `family_complete` and `pending_owner` states, and the list of pending members, from the data, WHEN either is not final.
5. THE Site SHALL render the verdict cause in blood red and SHALL also convey it in text, so that colour is never the only signal.
6. THE Site SHALL show the conviction question's certificate lines WHERE the data contains `question = "conviction"` verdicts, as a second, separately labelled block ("Confidence"), and SHALL NOT merge them with the direction verdict.
7. THE Site SHALL let the visitor open each certificate's full numbers (k, n_null, n_active, method, offsets count, warnings) in an expandable "Autopsy notes" block.

### Requirement 11: Act 5, "Do you have a belief?"

**User Story:** As a visitor with my own belief, I want to pick a rule from a menu and get its precomputed autopsy, so that I can test my belief the same honest way.

#### Acceptance Criteria

1. THE Site SHALL build the menu's options (sky state, position mapping, asset, mode) from `menu/index.json` only, with labels from the data.
2. WHEN the visitor selects a value in every dimension, THE Site SHALL look up the Combo's file in `menu/index.json` and render its autopsy: development-period equity, Chance histogram and cloud sample, the Generated texts, and the test-period block (sealed or evaluated).
3. IF a combination is not in the index, THEN THE Site SHALL disable it in the menu and show the reason given by the data. THE Site SHALL NOT construct a file name for it.
4. THE Site SHALL label every Combo result with the exported status (`descriptive`: not pre-registered, not in the Holm family) and the exported explanation of what that status means for its verdict.
5. WHILE the mode is futures, THE menu result SHALL support the Leverage option (Requirement 13).
6. THE menu SHALL be operable with native form controls (Requirement 19) and SHALL NOT accept free text.

### Requirement 12: "Why did the bot trade?"

**User Story:** As a curious visitor, I want to click any trade and follow it back to its rule, its sky event and its séance text, so that every trade is explained.

#### Acceptance Criteria

1. WHEN the visitor activates a trade (a chart marker or a row of the trade list) by pointer, touch or keyboard, THE Site SHALL open the panel for that trade.
2. THE panel SHALL show, in this order: the trade (position, decision day, fill day, entry and exit fill prices, exit reason, P/L Display string, liquidation if any); the rule (id, claim, source); the sky event (kind, subtype, instant in UTC, bodies, and a Generated label); and the séance text.
3. THE panel SHALL show the sky event on a small wheel at the event's own instant, using the body longitudes exported with the event.
4. WHEN the trade's reason is a synthetic aspect window (no exact crossing), THE Site SHALL show the exported label that says so and SHALL NOT present it as an exact aspect.
5. WHEN a trade has no reason event (for example a Machine trade), THE Site SHALL show the exported reason of that oracle (for example the horoscope line that fired) instead.
6. THE panel SHALL be a non-modal region that keeps focus order logical: it SHALL receive focus when opened, close with Escape and a close button, and return focus to the trade that opened it.
7. THE Site SHALL provide a trade list (a table) for every featured run, so that every trade is reachable without the chart.

### Requirement 13: Asset, mode and the Leverage option

**User Story:** As a viewer, I want to see what leverage would have done to the account, including liquidation, without it changing the verdict.

#### Acceptance Criteria

1. THE Site SHALL offer the Leverage option (1x, 2x, 3x) only WHILE the mode is `futures`. WHILE the mode is `spot`, the option SHALL be disabled and show "Spot is 1x only".
2. WHEN the visitor changes the Leverage option, THE Site SHALL swap the equity curve, trade P/L, liquidation record and their Display strings for the precomputed run of that leverage, by Lookup.
3. WHEN the selected run was liquidated, THE Site SHALL mark the liquidation day on the equity chart, show equity at 0 from that day on, and show the exported liquidation sentence.
4. THE Leverage option SHALL NOT change any certificate, p-value, Chance cloud, histogram or verdict, and THE Site SHALL show "Verdicts are computed at 1x" next to the option.
5. THE Site SHALL keep the chosen asset, mode and leverage when the visitor moves between acts 2, 4 and the menu, unless a choice does not exist there.

### Requirement 14: Honest sample labels

**User Story:** As a skeptic, I want every curve labelled with the data it was fitted and scored on, so that an in-sample curve is never mistaken for evidence.

#### Acceptance Criteria

1. EVERY curve in the Data files SHALL carry `sample`, one of `in_sample`, `walk_forward`, `dev`, `test`, and `period`.
2. WHEN a curve with `sample = "in_sample"` is drawn, THE Site SHALL place the label "IN-SAMPLE: scored on the days it learned from. Not evidence." inside the plot area, visible at every viewport width and while the curve is visible, and SHALL include it in the chart's text alternative.
3. THE Site SHALL label `walk_forward` curves "Walk-forward: each day predicted by a model trained only on earlier days", `dev` curves of the Astrologer "Development period, rules fixed in advance", and `test` curves "Test period 2024–2026, unseen by every oracle".
4. THE Site SHALL NOT draw curves of different `sample` values on the same axes, except the in-sample and walk-forward curves of act 3 (Requirement 8.2).

### Requirement 15: Visual direction and palette

**User Story:** As the owner, I want the Site to look like a candlelit anatomy theatre in my Caravaggio palette, polished and not amateur.

#### Acceptance Criteria

1. THE Site SHALL use exactly these colour Tokens as its base palette (the cosmic night palette of 2026-12-02, design.md "Colour tokens"; it replaced the first umber palette at the owner's request): background `#0b0a1a`, darker `#06050f`, raised `#17152e`, text `#dcdcf0`, bright text `#f4f2ff`, muted `#8f8cb8`, accent gold `#c9a86c` and gold bright `#e0c278`, blood red `#d6725e`, verdigris `#7fb2b4`, bruise `#a98ae6`, sage `#9caa77`. Any other colour SHALL be one of these with an alpha value, and SHALL be defined as a named Token.
2. THE Site SHALL use the oracle colours: the Astrologer in gold, the Machine in cold verdigris, Chance in pale cool lavender (muted `#8f8cb8` at reduced alpha, `--c-chance-curve`), and verdicts in blood red.
3. THE Site SHALL create the chiaroscuro look with dark backgrounds and warm, localised light (radial gradients behind the active Stage element and a vignette), so that figures emerge from shadow.
4. THE Site SHALL use subtle parchment and engraving textures (paper grain, hatching on the wheel and certificates) whose sources are public domain, CC0 or made for the project, with each source and licence listed in `web/ASSETS.md`.
5. THE textures SHALL NOT reduce the Contrast ratio of any text below the levels of Requirement 19.2, and SHALL NOT sit under text set in muted, blood red or bruise (design.md, "Contrast").
6. THE Site SHALL use only Tokens for colour, type size, spacing, radius, shadow and duration; no raw value SHALL appear outside the Token file.
7. THE Site SHALL style every native control (buttons, selects, date input, focus rings, scrollbars where supported) in the palette, so that no default browser styling is visible.
8. THE owner SHALL approve the look from screenshots at the viewports of Requirement 17.4 before the Site is published.

### Requirement 16: Typography and fonts

**User Story:** As a reader, I want a serif display type that fits the period look and text that stays legible on a dark background.

#### Acceptance Criteria

1. THE Site SHALL use a serif display face for headings and a serif text face for body and numbers, chosen from the open-licensed candidates in design.md, pending owner approval.
2. THE Site SHALL self-host every font file as WOFF2 in the Build and SHALL NOT request fonts from Google Fonts or any other origin.
3. THE Site SHALL subset fonts to the characters it uses (Latin, figures, punctuation, °, ×, →) and SHALL keep all font files together within the budget of Requirement 22. Zodiac signs, planets and ℞ SHALL be drawn as project-made SVG symbols, not as font or emoji characters, because many platforms render those code points as colour emoji.
4. THE Site SHALL set numbers in lining, tabular figures wherever numbers are compared (certificates, tables, axes).
5. THE Site SHALL use the type scale of design.md; body text SHALL be at least 17 px on mobile and 18 px on desktop, and no information SHALL be set below 14 px.
6. THE Site SHALL use `font-display: swap` with metric-matched fallbacks, so that font loading causes no visible layout shift (Requirement 22.3).
7. THE Site SHALL keep body text lines between 45 and 75 characters long.

### Requirement 17: Layout, spacing and mobile

**User Story:** As a visitor on a phone, I want the story to work as well as on a desktop.

#### Acceptance Criteria

1. THE Site SHALL use the spacing scale of design.md for all margins, gaps and padding.
2. WHILE the viewport is at least 960 px wide, each act SHALL place the Stage beside the Steps (Stage sticky, Steps scrolling).
3. WHILE the viewport is below 960 px wide, each act SHALL place the Stage at the top (sticky, at most 60% of the viewport height) and the Steps below it with an opaque background, so that text never sits over a chart.
4. THE Site SHALL render without horizontal scrolling and without overlapping text at 360 × 640, 390 × 844, 768 × 1024, 1280 × 800 and 1920 × 1080 CSS pixels.
5. THE Site SHALL make every interactive target at least 44 × 44 CSS pixels on touch viewports.
6. THE Site SHALL remain usable at 200% browser zoom and with text-only zoom to 200% (WCAG 1.4.4, 1.4.10).

### Requirement 18: Motion

**User Story:** As a visitor sensitive to motion, I want the theatre without the motion, and as any visitor I want motion that adds meaning, not noise.

#### Acceptance Criteria

1. THE Site SHALL use only the durations and easings defined as Tokens in design.md.
2. WHILE Reduced-motion mode is on, THE Site SHALL stop the wheel rotation, candle flicker and parallax; SHALL show each Step's Stage state at once (fades of at most 150 ms allowed); and SHALL replace the scroll-driven playhead with the Step states and the jump controls.
3. THE Site SHALL provide its own motion toggle, visible in the header, that switches Reduced-motion mode on and off for the session.
4. THE Site SHALL NOT flash more than 3 times per second, and the candle flicker SHALL change the light's luminance by at most 5% at a frequency below 1 Hz.
5. THE Site SHALL animate only `transform` and `opacity` (and Canvas redraws) during scrolling.
6. THE Site SHALL start no animation that the visitor did not reach by scrolling or start with a control, except the act-1 wheel rotation and candle flicker, which Requirement 6.9 lets the visitor pause.

### Requirement 19: Accessibility

**User Story:** As a visitor who uses a keyboard, a screen reader or a low-vision setting, I want the whole story and every number available to me.

#### Acceptance Criteria

1. THE Site SHALL meet WCAG 2.2 level AA.
2. THE Site SHALL use only the text-on-background pairs marked allowed in design.md, "Contrast": at least 4.5:1 for normal text and 3:1 for large text (at least 24 px, or 18.66 px bold), and at least 3:1 for chart lines, focus rings and control borders against their background.
3. THE Site SHALL NOT apply opacity below 1 to text.
4. THE Site SHALL be fully operable by keyboard in a logical order, with a visible focus ring on every focusable element, a "skip to content" link, and a "skip this act" link at the start of each act.
5. THE Site SHALL give every chart and the wheel an accessible name and a text alternative from Generated text, and SHALL offer a "Show as table" view of the data behind each chart.
6. THE Site SHALL NOT convey any information by colour alone: series SHALL have direct labels and distinct line styles or marker shapes.
7. THE Site SHALL announce changes caused by a control (new rule, leverage, menu result) through a polite live region, with the exported summary sentence.
8. THE Site SHALL use semantic landmarks and headings (one `h1`, one `h2` per act).
9. THE Site SHALL give zodiac and planet glyphs text equivalents ("Mars, retrograde, 14.2° Gemini").
10. THE Site SHALL show its content, the disclaimer and a short explanation WHEN JavaScript is disabled (a `noscript` block), even though the story itself needs JavaScript.

### Requirement 20: The mandatory disclaimer

**User Story:** As the owner, I want the disclaimer from product.md visible on the Site, so that nobody mistakes the theatre for advice.

#### Acceptance Criteria

1. THE Site SHALL show the full disclaimer of product.md, word for word, in the opening section above the first act, in the closing section, and next to the act-5 menu.
2. THE Site SHALL show a one-line short form ("Entertainment only. Not financial advice. Paper trading only.") in a footer visible at the end of every act, linking to the full text.
3. THE disclaimer SHALL be part of the static HTML, so that it is visible without JavaScript and before any data loads.
4. THE Site SHALL NOT contain copy that implies the planets move markets or that any strategy is profitable going forward.

### Requirement 21: Security and privacy

**User Story:** As a visitor, I want a page that sends nothing about me anywhere and cannot touch an exchange.

#### Acceptance Criteria

1. THE Site SHALL make network requests only for its own files under its own origin and base path. It SHALL NOT request fonts, scripts, styles, images, data or anything else from another origin.
2. THE Site SHALL contain no analytics, tracking, cookies, advertising, social embeds, error-reporting services, service workers or third-party iframes.
3. THE Site SHALL contain no API keys, secrets, exchange accounts, or exchange order, trade, account or market-data endpoints. It SHALL NOT call `data.binance.vision`.
4. THE Site SHALL declare a Content Security Policy in a `<meta>` element that allows scripts, styles, fonts, images and `connect-src` from `'self'` only, with `object-src 'none'`, `base-uri 'self'` and `form-action 'none'`.
5. THE Site SHALL NOT use `eval`, `new Function`, inline event handlers or inline scripts, and SHALL NOT insert data strings as HTML (Generated text is inserted as text, never as markup).
6. Links to sources or to the repository SHALL be plain links with `rel="noopener noreferrer"`, SHALL NOT be prefetched, and SHALL be requested only when the visitor follows them.
7. THE Site SHALL use no browser storage, except that the motion toggle MAY be kept in `sessionStorage` and the sound choice (Requirement 26.2) MAY be kept in `localStorage`, under one key, from one module, with every access wrapped so that the Site works without storage.

### Requirement 22: Performance and size budgets

**User Story:** As a visitor on a mid-range phone, I want the story to load fast and scroll smoothly, even with a cloud of curves on screen.

#### Acceptance Criteria

1. THE Build and the Data files SHALL meet the size budgets of design.md ("Size budgets"), checked by an automated step that fails the Build when a budget is exceeded.
2. THE first view (HTML, CSS, JavaScript, fonts, textures and the act-1 data) SHALL transfer at most 450 KB compressed.
3. THE Site SHALL reach a Largest Contentful Paint under 2.5 s and a Cumulative Layout Shift under 0.1 in a Lighthouse mobile run on the built Site.
4. THE Site SHALL load the data of an act only WHEN the visitor approaches it (one viewport ahead), and a Combo file only WHEN the Combo is selected.
5. WHILE the visitor scrolls through act 4 with the Chance cloud visible, THE Site SHALL keep every frame's main-thread work under 16 ms on a mid-range phone profile (Chrome DevTools 4× CPU throttling), by drawing the cloud once to a Canvas layer and not redrawing it per frame.
6. THE Site SHALL NOT create one DOM or SVG element per Chance curve.

### Requirement 23: Frontend stack and dependencies

**User Story:** As the owner, I want a small, permissively licensed frontend stack that builds to plain static files, and I want to approve every dependency.

#### Acceptance Criteria

1. THE Site SHALL build to static HTML, CSS, JavaScript, fonts, images and JSON, with no server-side code.
2. EVERY runtime and build dependency SHALL be licensed MIT, BSD, ISC or Apache-2.0, with the exact licence recorded in design.md. Font files (SIL OFL 1.1) and image assets SHALL be listed separately and approved as assets.
3. THE stack recommended in design.md, and every dependency in it, SHALL be marked "pending owner approval" and SHALL NOT be installed before the owner approves it.
4. THE Build SHALL pin every dependency through a committed lockfile and SHALL pin the Node.js major version.
5. THE Site's source SHALL be TypeScript with strict type checking, and the Data contract SHALL be mirrored as TypeScript types.
6. THE Site SHALL NOT use any library listed as forbidden in tech.md, and SHALL NOT use GSAP or any other library whose licence is not in 23.2.

### Requirement 24: Deployment

**User Story:** As the owner, I want the Site on GitHub Pages at no cost, reproducible from the repository, up until 2027-01-29.

#### Acceptance Criteria

1. THE Build SHALL produce a directory that GitHub Pages can serve as a project site under any base path (relative asset URLs).
2. THE Build SHALL copy `web/data/` into the output unchanged (byte for byte).
3. THE Build SHALL NOT run Python, download market data or the ephemeris, or modify `web/data/`.
4. THE Build SHALL verify that every file listed in the manifest exists with the listed sha256 and size, and SHALL fail otherwise.
5. WHERE continuous integration is used, THE workflow SHALL run the Build, the checks of Requirements 22.1, 24.4 and 25, and deploy with GitHub's Pages actions; it SHALL use no secrets other than the token GitHub provides for Pages deployment.
6. WHETHER `web/data/` is committed to the repository or produced in CI is an open question for the owner (see below). The Site SHALL work the same either way.
7. THE published Site SHALL stay reachable until at least 2027-01-29; the repository settings this needs (public repository, Pages enabled) are listed in design.md.

### Requirement 25: Frontend tests

**User Story:** As a maintainer, I want automated checks that the Site renders the data it is given, makes no outside requests, and never states a result it did not read.

#### Acceptance Criteria

1. THE frontend tests SHALL run offline on synthetic fixture data under `web/tests/fixtures/data/` with `fixture: true` in its manifest, and SHALL NOT need the Python lab.
2. THE fixture data SHALL cover: sealed and evaluated test-period states; a liquidated 3x run; an always-FLAT spot run; an untestable Test; a Family with a pending Machine; a Combo missing from the index; a synthetic aspect-window reason; and a Visitor date outside the Covered range on both sides.
3. A browser test SHALL record every network request while scrolling through all acts and using every control, and SHALL fail on any request outside the Site's origin and base path.
4. A browser test SHALL run with `prefers-reduced-motion: reduce` and check that no element is animating after the Step change and that the wheel does not rotate.
5. A browser test SHALL check, for every certificate and Combo result in the fixtures, that each displayed number equals the corresponding Display string in the fixture, character for character.
6. A static check SHALL fail the Build if the source or the Build output contains the phrases of Requirement 4.2, `eval(`, `new Function`, `innerHTML` assignments of data, an absolute `http(s)://` URL in a request, or `Math.random` anywhere.
7. A check SHALL compute the Contrast ratio of every Token pair listed in design.md and fail if a value differs from the table by more than 0.01 or if an allowed pair falls below its threshold.
8. A keyboard test SHALL reach and operate every control (date input, rule, asset, mode, leverage, play, pause, jump, motion toggle, menu, trade list, trace panel open and close) without a pointer.
9. An automated accessibility scan SHALL report no WCAG 2.2 A or AA violations on each act, WHERE the owner approves the scanning tool (see open question 9).
10. Screenshots of each act at the viewports of Requirement 17.4 SHALL be produced from fixture data for the owner's review (Requirement 15.8); they SHALL carry the fixture banner.

### Requirement 26: Sound and the narrator

**User Story:** As a visitor, I want a quiet, dark soundscape and a narrator who introduces each act, which I can turn on when I want it and which never tells me anything the page does not show.

#### Acceptance Criteria

1. THE Site SHALL synthesize its ambient drone and its cues in the browser with the Web Audio API, with no audio file, no new dependency and no network request for them. The only audio files SHALL be the narrator's pre-rendered MP3s in `narration/`, routed through the same master gain.
2. THE sound SHALL be off by default. THE header SHALL carry a toggle next to the motion toggle, a real button with `aria-pressed`, labelled "Sound off" / "Sound on", in the motion toggle's style with a drawn speaker icon, keyboard operable, at least 44 px on coarse pointers, and fitting the header at 360 px without overflow. THE choice SHALL be remembered per viewer in `localStorage` (Requirement 21.7).
3. THE Site SHALL create its AudioContext only inside a visitor gesture: the first click of the toggle, or, WHEN "on" was remembered, the first pointer or key event on the page. Until then nothing SHALL sound, and the toggle SHALL show the remembered state.
4. THE master level of the synthesized sound SHALL stay at or below about −24 dBFS peak per layer (drone; each cue). Turning sound off SHALL fade to silence in about 300 ms and then suspend the context; the tab becoming hidden SHALL suspend it too. No level change SHALL click (every change is a ramp).
5. THE drone SHALL be slow and consonant (low detuned oscillators around A1 and E2 through a low-pass filter, a very slow swell and a faint band-passed noise), and MAY change colour per act with a crossfade of about 2 s. THE cues SHALL be sparse: a low bell toll when a death certificate scrolls into view (at most one per 1.5 s; the family banner MAY get a deeper toll), a soft chime when Play passes a trade entry in act 2 (at most one per 250 ms, only while playing), a muffled thud when the liquidation mark appears, and a faint shimmer when a method plate plays. No cue SHALL sound on every scroll step.
6. WHILE Reduced-motion mode is on, THE drone SHALL have no swell and only the tolls SHALL remain among the cues.
7. WHILE sound is on, THE Site SHALL play the narration of a section (opening, the five acts, closing) at most once per visit, WHEN the section's top passes the upper third of the viewport. Two narrations SHALL never play at once: entering another act lets the current one go on for 4 s, then fades it out and starts the new one.
8. WHILE a narration plays and afterwards, THE Site SHALL show a keyboard-operable narrator control with "Skip" (fade out and stop) and "Replay" (the current act), placed where it never covers a Stage that is in place: on wide screens over the Steps column, on phones at the bottom, under the sticky Stage.
9. THE Site SHALL show the narration's captions on screen, synced to the cues, in the theatre's type and high contrast, in a labelled region with `aria-live="off"`; with sound off no caption SHALL show. A narration whose captions cannot be loaded SHALL NOT play. Sound SHALL never carry information that is not also on screen.
10. WHILE the narrator speaks, THE drone SHALL duck by about 10 dB (300 ms ramp) and come back afterwards.
11. IF `narration/index.json`, a caption file or an MP3 is missing or fails, THEN THE Site SHALL stay silent for it and work as before, logging at most one debug line. THE Site SHALL NOT use the browser's speech synthesis.
12. THE narration MP3s SHALL total at most 1.5 MB (checked with the size budgets, Requirement 22.1) and SHALL be listed in `web/ASSETS.md`. THE narration SHALL load only after the visitor turns sound on, so it is not part of the first view.
13. Unit tests with fake AudioContext and media elements SHALL cover: the toggle state, no context before the first gesture, the throttles, suspend on a hidden tab, storage failures, once-per-visit narration, Skip and Replay, caption syncing, the ducking calls, and missing files.

### Requirement 27: Act 3, "The Machine writes a new astrology" (added 2026-12-02, Machine track run 6)

**User Story:** As a visitor, I want to see what the Machine learned from the sky, how easily such an astrology is found, and whether it survives on years it did not see, without mistaking anything descriptive for a test.

#### Acceptance Criteria

1. THE act SHALL be a Stage with five Steps like acts 2 and 4: (1) the Machine's horoscope (the final development-period tree's rules, at most 8, each in exported plain words with how often it held); (2) the three Books of each coin with the question "Which one is real?"; (3) the walk-forward money at 1x against just holding the coin, with the in-sample curve as a separate dashed line labelled "trained on the answers (not a test)"; (4) the 2020–2021 doctrine applied to 2022–2023; (5) the exported closing statement and a link to the Machine's certificates in act 5.
2. Each Step SHALL show at most 40 words outside its single expand ("details"). Every number SHALL come from a `_display` or `_text` field or be an exported integer; every sentence about a result SHALL be Generated text from `machine/act3.json`, the Machine's run file or the Machine's Chance file.
3. THE reveal of the real Book SHALL be read from `book_reveal` and SHALL be shown only after the visitor picks a Book or presses "Reveal". The Site SHALL NOT say whether the pick was right; it SHALL show the exported reveal text and the strong-cell comparison text. The reveal region SHALL have `aria-live="off"`; one polite status line SHALL confirm the pick. The picker SHALL be operable by keyboard with a visible focus ring.
4. THE Books Step SHALL be labelled "in-sample, descriptive, not tested". On screens below 960 px the Books SHALL be shown one at a time with a selector.
5. THE in-sample curve SHALL be drawn only on act 3's money chart, dashed, with its label inside the plot area, and only for the market it was fitted on (`in_sample.mode`); otherwise the Stage SHALL say so.
6. Charts in act 3 SHALL have a table view. Colours: verdigris for the Machine; gold SHALL NOT mark the Machine; benefic cells gold, malefic blood red, silent muted (Book tables only, as the tradition's words).
7. Act 4's Step "The Machine's fakes" SHALL show the Machine's own Chance histogram (from `chance/machine/<asset>-<mode>.json`) with the Machine's marker and caption for the selected coin and market, and SHALL switch back to the Astrologer's histogram when the visitor scrolls back up.

### Requirement 29: Act 6, "The Vigil" (added 2026-12-02, Vigil track run 4; vigil Requirement 16)

**User Story:** As a visitor, I want a last act that shows the oracles still at work on new days, honestly labelled, and that tells me plainly how little a few weeks can prove.

#### Acceptance Criteria

1. THE Site SHALL show act 6 after act 5 (and its "Do you have a belief?" section) and before the closing, with the anchor `#vigil` and an entry "VI The Vigil" in the table of contents. Act 5's "Skip this act" SHALL lead to `#vigil`.
2. THE Site SHALL fetch `data/live/index.json` with `cache: "no-cache"` and every other live file by the `files` entry listed in it, as `data/live/<path>?v=<sha256[0:12]>`, from its own origin only. A path with `..`, a leading `/` or a scheme SHALL be refused.
3. THE act SHALL choose its state from `index.json` only: `"not_started"` WHEN the schema is `astral-autopsy/live-index` with `status: "not_started"` (written by the export); `"live"` WHEN the schema is the Vigil's `live-index` with no status or `status: "live"`; otherwise it SHALL show the not-begun copy with no number.
4. Before go-live, THE act SHALL show three Steps, each with one or two plain sentences and one styled expand: what the Vigil will be (the three players, each from the live start on paper; Chance's twins in the market on the same days, a public coin for the direction); how long it would take (a chart of days needed per rule and coin, from `live/detection.json`, on the exported log axis with its exported tick and marker labels, each bar with its exported `label_text`, and a table view); and "The Vigil begins after the sealed years are opened." It SHALL show no live number and no winner language.
5. WHILE live, THE act SHALL show, for the selected coin, rule (file order) and leverage (display option): the five accounts of vigil Requirement 16.2 in a fixed order (rule, its twin, the Machine, the Machine's twin, just holding the coin), Final days solid and the Provisional tail dashed with the label "provisional: funding not yet published"; any liquidation text; the next decision day with the sky on the small sky map and each decision with its exported reason (the coin message for a twin; "not decided yet" and the awaited file for a pending decision); the running detection-limit line with its exported text; and each coin's last candle day, last final day, entry count, chain tip and a link to its ledger.
6. THE act SHALL contain no ranking, no ordering by result and no colour for a leading account. Its static copy (the `#vigil` section of `index.html` and `src/acts/vigil.ts`) and every string of the act-6 data SHALL contain none of the Vigil's forbidden words (vigil Requirement 15.2), checked by `check-static` and by unit tests.
7. Synthetic live fixtures SHALL exist only under `web/tests/fixtures/live-on/`, written by `make-fixtures.mjs`, each with `fixture: true` and `fixture_text: "FIXTURE DATA — not results"`; WHEN any loaded live file says `fixture: true`, the act SHALL show that stamp. The dev server MAY show them with `?vigil-fixture`; a production build never reads them.
8. Act 6 has no narration until the owner adds one to `narration/` (the narration files are not part of this spec's runs).

### Requirement 30: The test years, opened once (added 2026-12-02, after the single final evaluation; export Requirement 22)

**User Story:** As a visitor after the final evaluation, I want to see the test years and the verdict honestly, with the development story still first and no test-period statistic the rule does not allow.

#### Acceptance Criteria

1. Static copy that depends on the test period SHALL be written twice in `index.html`, as `data-when="sealed"` (shown without JavaScript and for fixtures) and `data-when="evaluated"` (hidden); THE Site SHALL show the one that matches `manifest.test_period.status`. THE closing SHALL state the evaluated state and the manifest's `label_text`. Act 6's copy stays unchanged until the Vigil goes live.
2. Act 5 SHALL show one plain intro sentence (the test years were opened once and the verdict is in) and the exported `family.final.verdict_text` under it. THE line-up SHALL draw, on each row, the test-period Sharpe as a hollow ring and the test-period Chance median as a short dashed tick, from the certificate's `test.sharpe_value` and `test.chance_median_value`, with legend entries "2024–2026 score" and "2024–2026 Chance median", the two values in the row's accessible label and two extra table columns. Its expand SHALL show "Descriptive, not significant" with the exported `family.final.above_text`.
3. Acts 2 and 4 SHALL show the test years in a separate small panel after the development story (not appended to the development chart), titled "Test years, opened once: 2024–2026": in act 2 the selected run's test-period money at the selected leverage with its exported label, summary, liquidation and leverage texts; in act 4 the selected rule's test-period Chance cloud, its score and Chance median and its rank and method texts, then the Machine's for the same coin and market. Each panel SHALL say that the test years have no p-value, no Holm correction and no detection limit, and act 2's SHALL say that buy and hold is not drawn because the data has no reference line for those years.
4. WHEN a `test` block is sealed or does not carry its curves, the panels and markers SHALL NOT be drawn and the sealed copy SHALL remain; nothing is filled in.
5. THE Site SHALL write no number in TypeScript and no winner word ("beats", "wins", "outperforms") about the test years; every number is a Display string or an exported value plotted on an exported axis.

## Resolved decisions

These follow directly from the steering files and the brief, so they are fixed here.

1. **The browser computes nothing** (Requirement 1). Allowed client-side operations are listed in the Glossary under Rendering operation; everything else is Result computation.
2. **Verdict and detection-limit texts come from the data** (Requirement 4); Static copy is result-neutral.
3. **Test-period fields are sealed** as `{"status": "sealed"}` until the final evaluation (Requirement 3), and the Site ships in that state first.
4. **No outside requests, including fonts** (Requirements 16.2, 21.1). Fonts are self-hosted WOFF2.
5. **Leverage is a lookup and never changes a verdict** (Requirement 13).
6. **Default selections follow file order or Family order** (Requirement 1.6), so the Site never cherry-picks a rule by its result.
7. **Sky positions are shown as exported, never tweened** (Requirement 1.3).

## Open questions for the owner

1. **Frontend stack (approval needed).** Recommended: Vite + vanilla TypeScript + D3 modules (d3-scale, d3-shape, d3-selection, d3-axis), Canvas 2D for the Chance cloud, no animation library. Alternatives compared in design.md: SvelteKit with the static adapter, and Astro. Please approve the stack and each dependency in the design.md dependency table before anything is installed.
2. **Fonts (approval needed).** All serious candidates are licensed SIL OFL 1.1, which is not in tech.md's MIT/BSD/ISC/Apache-2.0 list. That list is written for libraries; OFL allows bundling and self-hosting. Please approve OFL for font assets and pick one pairing (design.md proposes Cormorant Garamond for display and Source Serif 4 for text and numbers, with IM Fell English as an optional séance face).
3. **Is `web/data/` committed or built in CI?** Trade-offs in design.md, "Deployment". The recommendation is to commit it, so that git history records exactly what was published and CI needs no Python, data download or ephemeris.
4. **Act-5 menu verdict wording.** Combos are not pre-registered and are not in the Holm family (report Requirement 8.7: `descriptive`). With about 180 Combos, a Holm correction across them could never pass (more than 50 tests). Proposal: a Combo's certificate shows its uncorrected p-value, its rank and the test-period comparison, and its Generated text says it cannot be declared alive because it was not pre-registered. Please confirm, or choose another rule; the wording is generated by `seance`, so the choice belongs in the `export`/`seance` spec.
5. **Snapshot instant and Covered range for act 1.** Proposal: one snapshot per day at 00:00 UTC, from 2020-01-01 to 2027-12-31, with the visitor's current UTC date as the default. The Moon can be up to about 13° from its position at the visitor's actual "tonight". Alternative: two snapshots per day (00:00 and 12:00 UTC), roughly doubling the sky files.
6. **Chance cloud sample.** The report spec fixes `CLOUD_SAMPLE_SIZE = 100` curves per Test. Proposal: the export decimates them to one point per 7 days, while the oracle's own curve stays daily. Please confirm 100 curves and the weekly decimation, and say whether a pointwise quantile band over all 1000 curves (which the export would have to compute) is wanted.
7. **Equity unit.** Proposal: show equity as a multiple of the starting stake ("1.23×"), with the paper engine's 10 000 USDT stated once in the methods. Alternative: paper USDT amounts.
8. **Textures and images.** Proposal: textures made for the project (generated noise and hatching) plus, if wanted, public-domain engravings or paintings (for example Rembrandt's *The Anatomy Lesson of Dr. Tulp*, 1632) from sources that release them as public domain or CC0. Please approve any image before it is added; each goes into `web/ASSETS.md`.
9. **Accessibility scanner.** `@axe-core/playwright` and axe-core are licensed MPL-2.0 (not in the list). They would be used in tests only, like Hypothesis on the Python side. Please approve, or accept manual checks plus the contrast check of Requirement 25.7.
10. **Repository visibility and URL.** GitHub Pages on a free account needs a public repository. Please confirm the repository will be public until at least 2027-01-29, and whether a custom domain is wanted (the Build works under any base path).
11. **Machine and conviction blocks.** Their data shapes in design.md are provisional. The `machine` spec may change them; this spec will then be revised before the Site renders them.
12. **Language.** The Site is English only. Please confirm.
