# Web theatre: decisions

Entertainment and educational project. Not financial advice. Paper trading only.

Binding specs: `.kiro/specs/app/requirements.md` and `design.md`. This file records what the owner
approved, what was installed, and the choices made while building the first part of `web/`.

## Stack (approved by the owner)

Vite + plain TypeScript (strict) + D3 modules + Canvas 2D for the Chance cloud; Vitest for unit tests;
self-hosted OFL fonts Cormorant Garamond and Source Serif 4 from Fontsource npm packages (no request to
Google or any other origin). axe-core is allowed as a test-only devDependency (MPL-2.0, owner decision);
it is installed as a devDependency (4.14.0) and used only by `scripts/axe-scan.mjs`, which injects it into a
test browser; it never reaches the built site.

Node.js: 26 (`web/.nvmrc`, `engines: ">=26 <27"`); built and tested with v26.13.1, npm 11.20.0.

## Installed packages (exact versions, `web/package-lock.json`)

Direct dependencies, each checked with `npm --prefix web view <pkg> license`:

| Package | Version | Licence | Kind | Use |
|---|---|---|---|---|
| d3-scale | 4.0.3 | ISC | runtime | linear and log scales |
| d3-shape | 3.2.1 | ISC | runtime | line and area paths |
| @fontsource/cormorant-garamond | 5.3.0 | OFL-1.1 | font asset | display face (500, 500 italic, 600; latin subset only) |
| @fontsource-variable/source-serif-4 | 5.3.1 | OFL-1.1 | font asset | text face (variable weight; latin subset only) |
| vite | 7.3.8 | MIT | build | dev server and static build |
| typescript | 7.0.2 | Apache-2.0 | build | `tsc --noEmit` strict type check |
| vitest | 5.1.2 | MIT | test | unit tests |
| playwright-core | 1.65.1 | Apache-2.0 | test | screenshot review script `scripts/shoot.mjs` with the system Chromium (no browser download); added by the orchestrator |
| axe-core | 4.14.0 | MPL-2.0 (owner decision: tests only) | test | accessibility scan `scripts/axe-scan.mjs` (WCAG 2.1 A/AA) at 1440 and 375 px; added by the orchestrator |
| @types/d3-scale | 4.0.9 | MIT | build (types only) | types for d3-scale; reason: strict TypeScript |
| @types/d3-shape | 3.2.0 | MIT | build (types only) | types for d3-shape; reason: strict TypeScript |

Transitive runtime packages pulled in by d3-scale and d3-shape, all ISC: d3-array 3.2.5, d3-color 3.1.1,
d3-format 3.1.3, d3-interpolate 3.0.2, d3-path 3.1.1, d3-time 3.1.1, d3-time-format 4.1.1, internmap 2.0.3.

Transitive build and test packages (none reaches the built site): esbuild 0.28.2 (MIT),
@esbuild/linux-x64 0.28.2 (MIT), rollup 4.69.2 (MIT), @rollup/rollup-linux-x64-gnu 4.69.2 (MIT),
postcss 8.5.34 (MIT), nanoid 3.3.20 (MIT), picocolors 1.1.1 (ISC), source-map-js 1.3.0 (BSD-3-Clause),
fdir 6.5.0 (MIT), picomatch 4.0.7 (MIT), tinyglobby 0.2.17 (MIT), @typescript/typescript-linux-x64 7.0.2
(Apache-2.0), chai 6.3.0 (MIT), assertion-error 2.0.1 (MIT), @vitest/mocker 5.1.2 (MIT), @vitest/spy 5.1.2
(MIT), es-module-lexer 2.3.2 (MIT), estree-walker 3.0.3 (MIT), expect-type 1.4.0 (Apache-2.0),
magic-string 1.4.5 (MIT), @jridgewell/resolve-uri 3.1.3, @jridgewell/sourcemap-codec 1.6.0,
@jridgewell/trace-mapping 0.3.31 (MIT), obug 3.0.0 (MIT), std-env 4.3.0 (MIT), tinybench 6.2.5 (MIT),
tinyexec 1.4.0 (MIT), why-is-node-running 3.2.1 (MIT), @types/chai 5.2.3, @types/deep-eql 4.0.2,
@types/estree 1.0.11, @types/d3-path 3.1.1, @types/d3-time 3.0.4 (MIT).

`node web/scripts/check-licenses.mjs --list` prints the installed tree from the lockfile and fails on any
licence outside MIT, ISC, Apache-2.0, BSD-2/3-Clause, 0BSD and OFL-1.1 (axe-core MPL-2.0 is accepted only as a
dev dependency). Result at the time of writing: 50 installed packages, 0 disallowed.

### Deviations from the approved list, with reasons

- **Vite 7.3.8, not the latest Vite 8.4.0.** Vite 8 has a hard dependency on `lightningcss` (MPL-2.0),
  which is outside the allowed licences. Vite 7 uses esbuild and Rollup (both MIT). Vite 7.3.8 is the
  newest 7.x release on the registry.
- **d3-selection and d3-axis are not installed** (they were approved). d3-selection attaches
  `selection.html()`, which assigns `innerHTML`, to its prototype, so it lands in the bundle even when unused
  and the static check (Req 25.6) would have to allowlist an `innerHTML` assignment. The charts are drawn
  with `el.ts` (textContent only) and hand-drawn axes instead. They can be added later if a reason appears.
- **d3-array** is not a direct dependency; it arrives transitively with d3-scale and is not imported.
- **@types/d3-scale, @types/d3-shape** were added (type declarations only, MIT) because strict TypeScript
  needs them for the D3 imports.

## Font files in the build

Only the latin subset files are bundled, referenced from `src/styles/tokens.css`:
`cormorant-garamond-latin-500-normal.woff2` (23.3 KB), `-500-italic` (23.9 KB), `-600-normal` (23.4 KB),
`source-serif-4-latin-wght-normal.woff2` (50.9 KB). Total 118.7 KB of the 160 KB budget, 4 files.
The Source Serif 4 file with the optical-size axis (`opsz`, 122 KB) was not used: with it the fonts would
exceed 160 KB. `check-budgets.mjs` fails the build on any non-latin subset file.

## Other choices made in this run

- **Data in the dev server and the build.** The dev server serves `/data/` read-only from `web/data/` when
  `web/data/manifest.json` exists, otherwise from `web/tests/fixtures/data/` (manifest `fixture: true`,
  so the site shows the "FIXTURE DATA — not results" stamp). `copy-data.mjs` does the same for `dist/data/`
  and prints a warning when it falls back to fixtures. Set `ASTRAL_REQUIRE_DATA=1` for a deploy build so a
  missing export fails the build instead.
- **Dev-only CSP relaxation.** The dev plugin adds `'unsafe-inline'` to `style-src` and `ws: wss:` to
  `connect-src` because Vite's dev client injects `<style>` tags and opens an HMR socket. `vite build` keeps
  the CSP of the design unchanged (checked by a unit test on `index.html`).
- **Step trigger line on narrow screens.** Below 960 px the Stage covers the top 60% of the viewport, so the
  middle of the viewport is hidden under it. There, a Step activates when it crosses the line at 80% of the
  viewport height (the middle of the visible text area) instead of 50%. At 960 px and wider it is the middle
  of the viewport, as Req 5.2 says.
- **Act-1 price chart.** BTCUSDT only, fixed, as the task asked. Price axis ticks come from the log scale
  of the exported extent and are labelled with `Intl.NumberFormat("en-US")`; these are axis labels, not
  results. Mercury retrograde spans pair each `start` event with the next `end` event in file order.
- **Fixture Chance cloud: 75 curves.** See the budget finding below.

## Budget finding (for the export spec)

With the contract's 100 cloud curves at one point per 7 days (210 points), a Chance file in the fixtures
measured about 107 KB raw and 41 KB gzip, over its 100 KB / 35 KB budget, whenever most cloud values are at
or above 1.000x (four digits plus a comma each). The design's estimate of ~4.5 characters per value is
optimistic. The fixtures therefore carry 75 curves (81 KB raw, 29 KB gzip). The export will likely need
fewer curves, a 10-day step, or a larger Chance budget; that is a decision for the owner and the `export`
spec, and this site reads `n_curves`, `of` and `step_days` from the data whatever they are.

## Second run: acts 2 to 5, the trace panel and the closing

### Contract alignment with `.kiro/specs/export/design.md`

- Schema `astral-autopsy/rules` renamed to `astral-autopsy/astrologer-rules` (export R2).
- `manifest.availability` (R3) decides the act-3 and act-4 Machine placeholders; a missing
  `availability` counts as "not built". `manifest.methods` (R24) fills the closing section.
- `sky/index.json` `moon_phase_names` may be `{id, name}` objects (export) or strings (older fixtures).
- `market/dev.json`: price extents are read from `assets[a].extent`, falling back to the top-level
  `extent`; buy-and-hold series carry `extent`, `liquidation`, `funding_paid_display`, `caveat_text`.
- Trades may have `exit_day: null` (open at the end); `by_leverage[L].liquidation_day` is shown.
- Chance `cloud.offsets` and `cloud.buy_and_hold_caveat_text` are typed; the caveat is drawn next to
  the futures reference in act 4 as in act 2.
- Certificate `lines` values may be `null` (shown as a dash); `notes.n_liquidated` and
  `notes.detection_fraction` appear in the Autopsy notes.

### Choices

- **Fixtures are regenerated before every test and build run** (`pretest`, `prebuild` run
  `scripts/make-fixtures.mjs`, which empties `tests/fixtures/data/` first). The generator is
  seeded, so the committed files only change when the script changes. This also means the
  committed fixtures can never drift from their generator.
- **Steps scroll over the Stage below 960 px.** The Steps are opaque cards with a higher z-index
  than the sticky Stage; the Steps column itself is transparent and passes pointer events through.
  Text is never hidden under the Stage (review finding 6) and never sits over a chart.
- **Act-2 controls move** between the Stage (>= 960 px) and a row under the act heading (< 960 px);
  the same DOM node is moved on a `matchMedia` change, so ids stay unique.
- **Playhead modes.** Scrolling drives the playhead until the visitor presses Play, Pause or
  Jump to end; "Follow the scroll" hands it back. In Reduced-motion mode each Step shows a fixed
  share of the period (1/5, 9/20, 7/10, then the whole period). Act 4's transport replays the batched cloud reveal.
- **Trade markers** are HTML buttons over the SVG with a roving tabindex (one tab stop; arrow keys,
  Home and End move between visible markers). 24 px targets, 44 px on coarse pointers.
- **Small wheels** (act 2 corner, trace panel) draw only the bodies of an event at its exported
  `lon10`; signs, leader lines and fine ticks are hidden at that size, and they never rotate.
- **No sign or degree text for event bodies.** Deriving a sign from `lon10` would be deriving a
  result in the browser (app design point 4), so the trace panel names the bodies and draws them.
- **Mobile chart Stage furniture.** The futures caveat is shown in the Stage in a two-line
  scrollable box (and in full in Step 3); the liquidation sentence is in Step 3 and the trade list,
  while the chart keeps its blood-red mark and label.
- **The act-5 menu is a teaser only** (no `menu/index.json` yet); the full disclaimer stands next to
  it, so `index.html` now carries the disclaimer three times.
- **Wheel plate.** The sign band is one engraved hatch over a subtle tonal alternation and a fixed
  candle-lit radial gradient (the gradient does not turn with the ring).

## Contrast

`check-contrast.mjs` recomputed all 27 pairs of the design's table from the token colours: all match within
0.01 and meet their thresholds. The design's estimate for the composite limit `#3a332c` ("about 7.6:1"
against `--c-text`) is actually 8.86:1; the composites the site uses (candle light over `--c-bg`, grain
over `--c-raised`, both stacked) keep `--c-text` at 8.67:1 or more and `--c-gold` at 4.70:1 or more.

## Clarity pass (design round)

- **Plain words first.** Every chart has a one-line plain title above it (`.chart-title`), visible at every
  width; titles that name the rule or the coin are filled from `rule_name` and a fixed coin-name table
  (`ASSET_PLAIN` in `data/lookup.ts`, labels only). On phones act 2 uses a shorter title variant.
- **Vocabulary.** Chance runs are "fake astrologers"; the Sharpe ratio is "a score for steady gains (the
  Sharpe ratio)"; p is "the chance a fake astrologer does as well"; Holm is "the higher bar for many tests";
  buy and hold is "just holding <coin> (reference)"; positions are "betting up (LONG)" and "betting down
  (SHORT)". The precise terms stay in the expands. Equity ticks read ×0.5, ×1, ×2 (prefix, "×1 = what you
  started with"); logarithmic axes are explained in the expands, not named in the visible layer.
- **Direct labels.** The rule's line is labelled "Astrologer: <rule_name>" where the full name fits right of
  the revealed end, else "The Astrologer's rule", so a long label never sits on the curves.
- **Controls.** "Astrologer's rule", "Coin", "Market" (Futures (can bet down) / Spot (buy only)) and
  "Leverage" with a one-line hint. At >= 960 px the rule select has its own row; on phones the market
  select is full width.
- **Plates on phones.** Below 960 px the act-2 and act-4 method plates move out of the Steps into the page
  flow under the act heading (`.method-slot--flow`), above the sticky chart, so the chart never covers them
  and the drawing keeps about its desktop scale. `scripts/shoot.mjs` now measures the smallest rendered plate
  text (computed font size times the drawing's scale) and fails below 14 px, and reports a plate under a
  sticky Stage. Measured: 14 px at 1440, 15.6 px (acts 2, 4) and 14.5 px (act 5) at 375.
- **Narration script.** `web/narration/script.md`, owner-editable; it holds no numbers in digits and no
  result, so it cannot disagree with the data. Nothing plays yet.
