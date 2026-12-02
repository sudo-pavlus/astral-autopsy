# Design Document: app

Entertainment and educational project. **Not financial advice.** There is no scientific evidence that astrology predicts returns. **Paper trading only**: no exchange accounts, no API keys, no order endpoints. The Site renders results that the Python lab has already computed; it computes nothing.

Requirements: `.kiro/specs/app/requirements.md` (referenced below as "Req N.M"). This design is written before any result exists. Every value in the examples below is a placeholder, not a result.

## What makes this hard

Written before the design, as `working-style.md` requires. Each item says what a simple solution would get wrong and where the design handles it.

1. **JSON size.** About 180 menu Combos, 20 Astrologer runs, the Machine, and for each a null of 1000 runs. Exporting every null equity curve would be 1000 curves × 1461 days × ~200 Tests ≈ 290 M numbers, gigabytes of JSON. Even one Test's full cloud (1.46 M numbers, ~9 MB) is too much for a phone. The contract exports the 1000 null **Sharpe values** (6 KB per Test) and the histogram, and only a **bounded, decimated sample** of null curves: the report's `CLOUD_SAMPLE_SIZE = 100` curves for featured Tests and 30 for Combos, one point per 7 days. Every file has a size budget, checked by a script that fails the Build (Req 22.1). Leverage triples the equity arrays of futures runs; trades share their leverage-independent fields to avoid tripling the trade list. Test-period data roughly doubles the files later; the budgets state both states.
2. **Scroll performance with a cloud of curves.** 100 SVG paths of 209 points each, plus the oracle curve, redrawn on every scroll event, drop frames on a mid-range phone. A simple solution animates the SVG `d` attribute per frame, or binds a scroll handler that calls `getBoundingClientRect` on many elements. The design draws the cloud **once** into a Canvas (additively, in batches during its reveal), and the scroll position only moves a clip or changes `opacity` on layers (Req 18.5, 22.5, 22.6). Step changes use `IntersectionObserver`; the only per-frame scroll work is one `getBoundingClientRect` of the active act inside a `requestAnimationFrame`.
3. **The sky wheel's date lookup beyond the data range, and time zones.** The visitor's clock may be wrong, years ahead, or the Site may still be up after 2027. A simple `new Date(input)` parses `"2026-12-03"` as UTC but `new Date(2026, 11, 3)` as local time, and `toLocaleDateString` gives the local date: a visitor in UTC−8 at 20:00 would get the wrong day, and a visitor in UTC+13 another. The design uses only `YYYY-MM-DD` strings and `Date.UTC` integer day arithmetic, clamps to the Covered range with a visible notice (Req 6.6), and pins the snapshot instant to 00:00 UTC. "Tonight" is approximated: the Moon moves about 13° per day, so the snapshot can be up to half a day from the visitor's evening. Open question 5 offers a second daily snapshot.
4. **Rounding at sign boundaries.** A longitude of 29.96° rounded for display reads "30.0° Aries", which is wrong. The export rounds the full longitude to 0.1° first, then splits it into a sign index and tenths within the sign, so the Site never derives a sign or rounds a degree.
5. **Honest labelling of in-sample versus out-of-sample.** Act 3 is designed to impress with the Machine's in-sample curve. If that curve sits on the same axes as Chance, or its label disappears on a phone, the theatre becomes a false claim. Every curve carries `sample` and `period` in the data (Req 14.1), the in-sample label is inside the plot area at every width (Req 14.2), curves of different samples never share axes outside act 3 (Req 14.4), and the in-sample curve is not exported to any act-4 or act-5 file at all (Req 8.3). The development period of the Astrologer is neither in-sample nor out-of-sample (its rules were fixed in advance); it gets its own label (Req 7.7).
6. **Keeping words consistent with numbers.** If the JavaScript writes "Cause of death: chance" when `p_holm >= 0.05`, the words and the Python verdict can disagree (for example on a tie, a pending Family or an untestable Test). The Site therefore inserts only Generated text and Display strings from the data, never branches on a numeric comparison (Req 4.6), and a static check forbids verdict phrases in the source (Req 4.2, 25.6). A browser test compares every shown number with its Display string (Req 25.5).
7. **Sealed test period.** The Site must ship before the final evaluation and must not leak or imply anything about 2024–2026. A placeholder zero, an empty 2024–2026 axis, or a "coming soon: alive?" teaser would all imply something. Sealed blocks are the exact object `{"status": "sealed"}` and render as a seal (Req 3). The Build does not depend on the state, so the final evaluation is a data-only change.
8. **A polished look without a designer.** The owner dislikes amateur output, and nobody on the project is a designer. Typical amateur signs: too many fonts and colours, default browser controls, glow effects, emoji glyphs, inconsistent spacing, text over busy textures, chart-library default styling, legends instead of direct labels. The design restricts every visual value to Tokens (Req 15.6), uses two typefaces, a 4 px spacing scale, one light source per Stage, SVG glyphs instead of emoji, hand-styled controls, and an explicit screenshot review by the owner before publication (Req 15.8). Zodiac and planet characters (U+2648–2653, U+2609 etc.) render as colour emoji on iOS and Android unless a text font covers them; the design draws them as SVG symbols.
9. **Contrast on a dark night.** Every texture, alpha or light under small coloured text lowers its contrast. In the first (umber) palette muted was 4.56:1 on the background and failed on raised panels; the cosmic night palette of 2026-12-02 gives muted 6.16:1 on bg and 5.59:1 on raised, and the nebula and candle light still take it down to 4.69:1 in the worst stacked case. The contrast table below is the rulebook, and a check recomputes it and the composites (Req 25.7).
10. **Caching on GitHub Pages.** Pages serves files with a short cache lifetime (10 minutes, as far as I know; not verified in this session). A visitor who loads `manifest.json` from one build and a run file from the previous build would combine mismatched numbers. Every request carries the file's content hash as a query string, and every file declares the `build_id` (Req 2.6, 2.7).
11. **Reduced motion and scroll-driven storytelling.** A story that only advances by scrubbing excludes keyboard, screen-reader and reduced-motion users. Every Step state is reachable through Steps alone, and acts with a playhead have play, pause and jump controls (Req 5.6, 18.2).
12. **Deterministic, byte-identical export.** tech.md requires identical JSON for identical inputs. Python's `json.dumps` writes `-0.0`, `NaN` and long float reprs unless told otherwise. The contract requires rounding before serialisation, `-0.0` normalised to `0.0`, `allow_nan=False`, sorted keys, no wall-clock time, and a `build_id` derived from inputs only.

## What a simple solution would miss

A simple version (a chart library with default themes, `fetch('/data/all.json')`, Google Fonts, verdict text in a JavaScript template, `new Date()` local dates, 1000 SVG paths per cloud) would: ship tens of megabytes on first load; break under a project-site base path; leak requests to Google; compute and word verdicts in the browser; show wrong days around midnight; drop frames in act 4; look like a dashboard, not a theatre; and have no sealed state. So this is not a simple task.

## Stack choice (pending owner approval)

### Options compared

| | (A) Vite + vanilla TypeScript + D3 modules | (B) SvelteKit + `@sveltejs/adapter-static` | (C) Astro (static output) with islands |
|---|---|---|---|
| Licences | Vite MIT; TypeScript Apache-2.0; d3-* modules ISC | Svelte MIT; SvelteKit MIT; adapter-static MIT; Vite MIT | Astro MIT; island framework (Svelte MIT or none) |
| Static output | `vite build` → plain files | prerendered single route | default output is static |
| Runtime JS before our code | ~0 KB (D3 modules ≈ 15–25 KB gz for scale, shape, selection, axis) | Svelte runtime is small, plus SvelteKit router and hydration (roughly 20–30 KB gz) | ~0 KB for static parts; the interactive single page still needs an island framework |
| Scroll-driven Steps | `IntersectionObserver` + rAF, hand-written (~100 lines) | same, inside components | same, inside an island |
| Reactive UI state (rule, asset, mode, leverage, menu) | hand-written small store with subscribers | built-in, the strongest point of B | per island; shared state across islands is awkward |
| Concepts to learn | DOM, D3 scales, Canvas | components, stores, SvelteKit routing/prerender, base-path config | content collections, islands, plus the island framework |
| Fit for one long interactive page | good | good | weak: Astro shines for many content pages |

Bundle sizes are estimates from experience with these libraries, not measured in this session.

### Recommendation: (A) Vite + vanilla TypeScript + D3 modules + Canvas 2D

Reasons:

- **Simplest that reaches the bar.** The owner's frontend skills are not stated. (A) has the fewest concepts: TypeScript, the DOM, D3 scales and shapes, Canvas. No framework lifecycle, router or hydration to debug.
- **Smallest bundle** and no framework runtime, which keeps the first view inside 450 KB with fonts and textures (Req 22.2).
- **Charts are custom anyway.** The theatre look rules out library default charts; D3's scale, shape and axis modules are the standard low-level tools, and Canvas handles the cloud.
- **Animation needs no library.** CSS transitions and the Web Animations API cover the motion design. GSAP is excluded by Req 23.6 (its licence is not on the list).
- **Main risk:** hand-written DOM updates for the controls. Mitigation: one small store (`src/state.ts`), one `el()` helper that only sets `textContent` and attributes (Req 21.5), and components that re-render their own subtree from the store.

If the owner prefers a component framework, (B) is the fallback; nothing in the data contract or visual system depends on the choice.

### Dependencies (all pending owner approval; versions to be pinned at approval time)

Versions were not checked against the registry in this session (no network or shell); they are pinned in `web/package-lock.json` when the owner approves.

| Package | Use | Licence | Kind |
|---|---|---|---|
| `vite` | dev server and static build | MIT | build |
| `typescript` | strict type checking | Apache-2.0 | build |
| `d3-scale` | value → pixel scales | ISC | runtime |
| `d3-shape` | line and area paths | ISC | runtime |
| `d3-selection` | SVG element updates | ISC | runtime |
| `d3-axis` | axes | ISC | runtime |
| `vitest` | unit tests | MIT | test |
| `@playwright/test` | browser tests, network log, screenshots, keyboard test | Apache-2.0 | test |
| `@lhci/cli` (optional) | Lighthouse LCP/CLS check (Req 22.3) | Apache-2.0 | test |
| `@axe-core/playwright`, `axe-core` (optional) | accessibility scan (Req 25.9) | **MPL-2.0**, not on the list: open question 9 | test |
| `fonttools` (`pyftsubset`, Python, run once by hand) | font subsetting to WOFF2; outputs are committed, not a build step | MIT | tooling |

Node.js: the current LTS major at approval time, pinned in `web/.nvmrc` and `package.json` `engines`. Package manager: npm (ships with Node, no extra tool). No CSS framework, no state library, no scroll library (scrollama, MIT, would save about 60 lines; not needed).

### Fonts (assets, pending owner approval; SIL OFL 1.1)

| Role | Candidate | Licence | Why |
|---|---|---|---|
| Display (act titles, certificate headings) | **Cormorant Garamond** (Christian Thalmann) | OFL 1.1 | high-contrast Garamond display cut, Baroque feel, many weights |
| Text and numbers | **Source Serif 4** (Adobe, variable, optical sizes) | OFL 1.1 | very legible on dark backgrounds, lining and tabular figures (`lnum`, `tnum`), optical size for small labels |
| Séance voice (optional, quotes only) | **IM Fell English** (Igino Marini, revival of the 17th-century Fell types) | OFL 1.1 | period printing texture for narration, used sparingly |
| Alternatives | EB Garamond (OFL 1.1) instead of Cormorant; Spectral (OFL 1.1) instead of Source Serif 4 | OFL 1.1 | |

Fonts are subset (Latin basic + Latin-1 punctuation, figures, °, ×, →, ℞ is drawn as SVG) and self-hosted as WOFF2 under `web/public/fonts/` with their `OFL.txt`. Budget: at most 4 files, 160 KB total. Fallback stacks use metric overrides (`size-adjust`, `ascent-override`) on Georgia/Times to avoid layout shift (Req 16.6); the override values are measured when the fonts are chosen.

## Architecture

```
Python lab (offline)                                     Browser theatre (static)
  sky, rules, engine, report, machine, seance
        |
  export.build(config) --> web/data/*.json  ----copy---->  dist/data/*.json
        (writes manifest last, with sha256 + bytes)          ^
                                                             | fetch(path + "?v=" + sha256[0:12])
  web/ (Vite root)                                           |
    index.html (static disclaimer, noscript, CSP)       data/loader.ts --> guards.ts (schema, version, build_id)
    src/main.ts ---------------------------------------> state.ts (selection store)
    src/story/scroller.ts (IntersectionObserver, rAF)        |
    src/acts/summoning.ts, astrologer.ts, machine.ts,   components/ wheel, price-chart, equity-chart,
             chance.ts, autopsy.ts, belief.ts                 cloud-canvas, histogram, certificate,
    src/styles/tokens.css, base.css, acts.css                 trace-panel, trade-table, controls
```

Data flow is one-way: the store holds only selections (`rule_id`, `asset`, `mode`, `leverage`, `combo key`, `visitorDate`, `motion`), never results. Components look up their data by the selection and render. Nothing writes back into loaded data.

### Directory layout

```
web/
  index.html            static shell: disclaimer, noscript, CSP meta, act skeletons with headings
  package.json, package-lock.json, .nvmrc, tsconfig.json, vite.config.ts
  ASSETS.md             every font, texture and image with source and licence
  data/                 written by `python -m astral_autopsy build --out web/data`; never hand-edited
  public/fonts/, public/textures/, public/glyphs.svg
  src/
    main.ts, state.ts, el.ts
    data/types.ts       TypeScript mirror of the Data contract
    data/guards.ts      schema / version / build_id checks; minimal shape checks
    data/loader.ts      manifest-first loading, cache keys, lazy loading per act
    data/dates.ts       UTC day strings, day index, clamp (pure functions, unit-tested)
    story/scroller.ts   Steps and playhead
    motion.ts           reduced-motion state, durations, decorative seeded PRNG
    acts/*.ts, components/*.ts
    styles/tokens.css   the only file with raw colour, size, spacing and duration values
  scripts/              Node scripts, no dependencies: copy-data.mjs, verify-manifest.mjs,
                        check-budgets.mjs, check-contrast.mjs, check-static.mjs
  tests/unit/, tests/e2e/, tests/fixtures/data/   (synthetic, fixture: true)
```

`vite.config.ts`: `root: "web"`, `base: "./"` (relative URLs, works under `/<repo>/` or a custom domain, Req 24.1), `publicDir: "public"`, `build.outDir: "dist"`. `web/data/` is not a Vite public dir; `scripts/copy-data.mjs` copies it byte for byte to `dist/data/` after `vite build`, and `verify-manifest.mjs` checks every listed file's size and sha256 (Req 24.2, 24.4). `.gitignore` gains `web/node_modules/` and `web/dist/` when the stack is approved (it must keep `.kiro/` tracked).

## Data contract (`web/data/`)

The Python `export` module writes these files; this section is the contract it must meet. The `export` spec will mirror it. Shapes for the Machine and conviction are **provisional** until the `machine` spec exists.

### General rules

- **Envelope.** Every file is a JSON object with `schema` (`"astral-autopsy/<name>"`), `schema_version` (integer, starts at 1) and `build_id`.
- **build_id.** `sha256` (hex) of the canonical JSON of the export inputs: package version, `contract_version`, the rules file sha256, the build config (periods, assets, modes, leverages, cloud sizes, decimation step), and the sha256 of each market and funding input file. It never contains a time or a host name. Because it depends on inputs only, it can be written into every file before the files are hashed.
- **Serialisation.** UTF-8, `json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)` plus a trailing newline. Values are rounded before serialisation; `-0.0` becomes `0.0`. Missing values are `null`.
- **Days.** A day is a `"YYYY-MM-DD"` string (UTC). Daily arrays start at `start_day` and have one entry per consecutive day; the entry for day `d` is at index `(Date.UTC(d) − Date.UTC(start_day)) / 86 400 000`. Instants are ISO-8601 with `Z`.
- **Equity** is a multiple of the starting stake (open question 7), so `1.0` is the start. The stake (10 000 paper USDT) is stated once in the manifest.
- **Display strings** live next to their numbers, with the suffix `_display`. Python formats them; the Site never formats a result number (Req 1.5).
- **Generated text** fields have the suffix `_text` (or are in a `texts` object). They are produced by `seance`/`export` from the same values. They are plain text, inserted with `textContent`.
- **Codes.** Positions: `1` LONG, `0` FLAT, `-1` SHORT. Leverage keys are the strings `"1"`, `"2"`, `"3"`; spot runs have only `"1"`.
- **Sealed blocks.** Every `test` block is exactly `{"status": "sealed"}` while `manifest.test_period.status == "sealed"`. When evaluated, a test block becomes `{"status": "evaluated", ...}` with the same fields as its `dev` sibling. Sky snapshots for 2024–2027 are astronomy only and are not test-period results.

### Rounding table

| Quantity | Field type | Rounding | Display string format (example shape, not a result) |
|---|---|---|---|
| Equity multiple (daily) | number | 4 decimals | `"1.2345×"` |
| Equity multiple (cloud, decimated) | number | 3 decimals | none |
| Close price | number | 2 decimals | `"16,547.50 USDT"` |
| Fill price | number | 2 decimals | `"16,547.50"` |
| Trade P/L | number (multiple of stake) | 4 decimals | `"+3.21% of equity"` |
| Sharpe (real, null values) | number | 3 decimals | `"0.42"` (2 decimals) |
| p-value | integers `k`, `n_null` | exact | `"0.0010 (1 in 1001)"` |
| Holm p | number | 4 decimals | `"0.0120"` |
| Detection limit | number (fraction per active day) | 6 decimals | `"0.60% per day"` |
| Rank | integers `beats`, `n_null` | exact | inside `rank_text` |
| Longitude | integer tenths of a degree within sign + sign index | 0.1° (rounded on the full longitude first) | site formats `"14.2° Gemini"`, see below |
| Moon phase angle | integer degrees 0..359 | 1° | name index |

**Pinned act-1 formatting** (the only number formatting the Site does): given `sign` (0..11) and `deg10` (0..299), the text is `String(Math.floor(deg10 / 10)) + "." + String(deg10 % 10) + "° " + SIGNS[sign].name`. This is integer-to-string formatting of an already rounded value, mirrored by a Python reference function in the export tests so that both produce the same strings for every value 0..299.

### File list and size budgets

Budgets are per file (raw / gzip) in the sealed state; the evaluated state is allowed 1.8× for files with a `test` block. `check-budgets.mjs` fails the Build above budget. GitHub Pages limits, as GitHub documents them (from memory, re-check at deploy): published site ≤ 1 GB, files ≤ 100 MB, soft bandwidth 100 GB/month. The budgets below keep the site about 50× under the size limit.

| Path | Count | Budget per file raw / gz | Total raw / gz | Loaded |
|---|---|---|---|---|
| `manifest.json` | 1 | 17 KB / 6 KB | 17 KB / 6 KB | first |
| `sky/index.json` | 1 | 4 KB / 1 KB | 4 KB / 1 KB | first |
| `sky/<year>.json` (2020…2027) | 8 | 40 KB / 12 KB | 320 KB / 96 KB | visitor's year only |
| `events/dev.json` | 1 | 150 KB / 30 KB | 150 KB / 30 KB | act 2 |
| `market/dev.json` | 1 | 100 KB / 35 KB | 100 KB / 35 KB | act 2 |
| `astrologer/rules.json` | 1 | 10 KB / 4 KB | 10 KB / 4 KB | act 2 |
| `runs/astrologer/<rule>/<asset>-<mode>.json` | 20 | 120 KB / 35 KB | 2.4 MB / 700 KB | on selection |
| `chance/astrologer/<rule>/<asset>-<mode>.json` | 20 | 142 KB / 55 KB | 2.8 MB / 1.1 MB | act 4, on selection |
| `verdicts.json` | 1 | 80 KB / 20 KB | 80 KB / 20 KB | act 5 |
| `runs/machine/<asset>-<mode>.json` | 4 | 185 KB / 19 KB (measured 151 / 15 KB + 25 %) | about double | acts 3, 4 |
| `machine/act3.json` | 1 | 135 KB / 27 KB (measured 110 / 22 KB + 25 %) | unchanged | act 3 |
| `chance/machine/<asset>-<mode>.json` | 4 | 141 KB / 42 KB (measured 115 / 34 KB + 25 %) | about double | act 4 |
| `menu/index.json` | 1 | 40 KB / 8 KB | 40 KB / 8 KB | act 5 |
| `menu/combos/<combo_id>.json` | ≈180 | 80 KB / 25 KB | 14.4 MB / 4.5 MB | one per selection |
| **Data total** | | | **≤ 20 MB / 6.5 MB** (evaluated ≤ 32 MB) | |

Code and assets: JavaScript ≤ 90 KB gz, CSS ≤ 20 KB gz, HTML ≤ 15 KB gz, fonts ≤ 160 KB, textures and images ≤ 250 KB in total (≤ 120 KB on first view), `glyphs.svg` ≤ 20 KB. First view (Req 22.2): HTML + CSS + JS + 2 fonts + first-view textures + manifest + sky index + one sky year ≈ 15 + 20 + 90 + 90 + 120 + 6 + 1 + 12 ≈ 354 KB, under the 450 KB limit.

Budget change after the first real export (export spec, owner decision 1: measured size plus 25 %, rounded up to the next KB; the data total is unchanged): `manifest.json` 10 KB / 3 KB → 17 KB / 6 KB (measured 13 894 B / 4 591 B: 53 entries with 64-hex digests); `chance/astrologer/*` 100 KB / 35 KB → 142 KB / 55 KB (largest measured 116 002 B raw, 44 747 B gzip, the spot Chance file of a long/short rule whose cloud values reach five digits). The export's `BUDGETS` constant holds the same numbers.

Size estimates behind the budgets (raw): a sky year is 10 bodies × 365 days × ~6.5 chars ≈ 24 KB plus retrograde flags and moon phase ≈ 31 KB; a futures run is 3 leverages × 1461 equity values × ~7 chars ≈ 31 KB plus up to ~100 trades × ~450 bytes ≈ 45 KB; a Chance file is 1000 Sharpe values × ~6 chars ≈ 6 KB plus 100 curves × 209 points × ~6 chars ≈ 125 KB, which is over budget, so cloud values in Chance files are stored as **integers in thousandths of the stake** (`1234` = 1.234×; ~4.5 chars) ≈ 94 KB. A Combo carries 30 cloud curves ≈ 28 KB, its run ≈ 45 KB and its Sharpe values ≈ 6 KB.

### Schemas

Notation: `T` = number of days in the period (1461 for `dev`), `W` = number of decimated cloud points.

**`manifest.json`**

```jsonc
{
  "schema": "astral-autopsy/manifest", "schema_version": 1, "build_id": "<64 hex>",
  "contract_version": 1, "package_version": "0.1.0", "fixture": false,
  "inputs": {"rules_path": "rules/astrologer.yaml", "rules_sha256": "<hex>", "config_sha256": "<hex>",
             "numpy": "x.y.z", "pandas": "x.y.z", "skyfield": "1.55"},
  "disclaimer": {"full": ["<para 1>", "<para 2>", "<para 3>"], "short": "Entertainment only. Not financial advice. Paper trading only."},
  "periods": {"dev": {"start_day": "2020-01-01", "end_day": "2023-12-31", "n_days": 1461},
              "test": {"start_day": "2024-01-01", "end_day": "2026-10-31", "n_days": 1035}},
  "test_period": {"status": "sealed"},
  "stake": {"value": 10000, "unit": "USDT", "display": "10,000 paper USDT"},
  "costs": {"commission": 0.001, "slippage": 0.0005, "display": "0.1% commission + 0.05% slippage per fill"},
  "sky": {"covered_start_day": "2020-01-01", "covered_end_day": "2027-12-31", "instant_utc": "00:00:00Z",
          "frame": "geocentric, tropical ecliptic of date"},
  "files": [{"path": "sky/2026.json", "schema": "astral-autopsy/sky-year", "schema_version": 1,
             "bytes": 31012, "sha256": "<hex>"}]
}
```

The manifest's own entry is not in `files`. The `disclaimer.full` text equals product.md's disclaimer; the static HTML carries the same text (Req 20.3) and a test checks they are equal.

**`sky/index.json`**: `bodies` (ordered `[{id, name, glyph}]`, Sun through Pluto as exported), `signs` (`[{id: "aries", name: "Aries", glyph}]`, 12 entries), `moon_phase_names` (8 names: new, waxing crescent, first quarter, waxing gibbous, full, waning gibbous, last quarter, waning crescent), `years` (`[{year, path}]`).

**`sky/<year>.json`**

```jsonc
{
  "schema": "astral-autopsy/sky-year", "schema_version": 1, "build_id": "…",
  "year": 2026, "start_day": "2026-01-01", "n_days": 365, "instant_utc": "00:00:00Z",
  "sign":  {"sun": [9, 9, …], "moon": […], …},          // int 0..11 per day
  "deg10": {"sun": [102, 112, …], …},                    // int 0..299 per day (tenths within sign)
  "retro": {"mercury": [0, 0, 1, …], "venus": […], …},   // 0/1 per day; Sun and Moon absent
  "moon_phase_deg": [312, …],                             // int 0..359, elongation Moon − Sun
  "moon_phase_name": [7, …]                               // int index into moon_phase_names
}
```

The retrograde flag for planets other than Mercury needs a sky-module function analogous to `is_retrograde` for any body (or the sign of the daily longitude change, computed in Python). That is an addition to the sky-events API for the `export` spec to request; it is not computed in the browser.

**`events/dev.json`**: the sky events referenced by any exported development-period trade or position window, plus every event of the kinds the Astrologer rules use (moon phases, Mercury stations, lunar eclipses, aspects of the rule pairs).

```jsonc
{
  "schema": "astral-autopsy/events", "schema_version": 1, "build_id": "…", "period": "dev",
  "start_day": "2020-01-01",
  "events": [{
    "id": "mercury_retrograde:start:mercury:20200217T…Z",   // sky event_id or synthetic aspect_window id
    "synthetic": false, "ts_utc": "2020-02-17T…Z", "day": 47,
    "kind": "mercury_retrograde", "subtype": "start", "bodies": ["mercury"],
    "lon10": {"mercury": 3421},                              // int 0..3599 at the event instant
    "label_text": "<generated>"                              // e.g. names the event; for synthetic ids says no exact aspect
  }]
}
```

Events are sorted by `ts_utc` as the sky module returns them; the Site groups them by `day` (indexing, not sorting by value).

**`market/dev.json`**: `start_day`, `assets: {BTCUSDT: {close: [T numbers, 2 dp]}, ETHUSDT: {…}}`, `buy_and_hold: {"BTCUSDT|spot": {sample: "dev", label: "reference_only", equity: [T], sharpe_display, total_return_display}, "BTCUSDT|futures": …}` (1x), `extent: {"BTCUSDT": [min, max]}` for price axes.

**`astrologer/rules.json`**: `rules: [{id, claim, source_text, source_ref, windows_text, declared_positions}]` in file order, plus `preregistered_on` and `rules_sha256`.

**`runs/astrologer/<rule>/<asset>-<mode>.json`**

```jsonc
{
  "schema": "astral-autopsy/run", "schema_version": 1, "build_id": "…",
  "oracle": "astrologer", "rule_id": "mercury-retrograde-short", "asset": "BTCUSDT", "mode": "futures",
  "dev": {
    "period": "dev", "sample": "dev", "start_day": "2020-01-01", "n_days": 1461,
    "rule_positions": [[0, 46, 0], [46, 22, -1], …],   // run-length [start_index, length, code] of decisions before spot mapping
    "held":           [[0, 47, 0], [47, 22, -1], …],   // run-length of held positions (after spot mapping and the next-open shift)
    "spot_mapped": false,                               // true when SHORT decisions became FLAT
    "leverages": ["1", "2", "3"],
    "equity": {"1": [1.0, …T values, 4 dp], "2": […], "3": […]},
    "extent": {"1": [min, max], "2": […], "3": […]},     // y-axis extents, exported so the Site does no min/max
    "liquidation": {"1": null, "2": null, "3": {"day": "2021-…", "price_display": "…", "gapped": false, "text": "<generated>"}},
    "summary": {"1": {"sharpe_display": "…", "total_return_display": "…", "max_drawdown_display": "…",
                      "trade_count": 12, "text": "<generated>"}},
    "trades": [{
      "trade_id": 0, "position": "SHORT",
      "entry_decision_day": "…", "entry_day": "…", "exit_decision_day": "…", "exit_day": "…",
      "entry_fill_price_display": "…", "exit_fill_price_display": "…",
      "reason_event_id": "…", "exit_reason_event_id": "…",
      "seance_text": "<generated>",
      "by_leverage": {"1": {"exists": true, "exit_reason": "signal", "pnl": 0.0123, "pnl_display": "…",
                            "funding_display": "…", "costs_display": "…"}, "3": {"exists": true, "exit_reason": "liquidation", …}}
    }],
    "alt_text": {"1": "<generated chart text alternative>", …},
    "untestable": false, "untestable_text": null
  },
  "test": {"status": "sealed"}
}
```

Fields that do not depend on leverage (days, fill prices, reasons, séance text) are stored once per trade. A trade that never opens at higher leverage because the account was already liquidated has `exists: false` for that leverage. The decision-to-fill shift is already applied in `held`; the Site draws `rule_positions` as the rule's windows and `held` as the account's exposure.

**`chance/astrologer/<rule>/<asset>-<mode>.json`** (1x, direction question)

```jsonc
{
  "schema": "astral-autopsy/chance", "schema_version": 1, "build_id": "…",
  "test_key": "astrologer|mercury-retrograde-short|BTCUSDT|futures|1|dev|direction",
  "dev": {
    "period": "dev", "method": "circular_shift", "method_text": "<generated>",
    "n_null": 1000, "n_admissible": 1300, "untestable": false, "untestable_text": null,
    "sharpes": [n_null numbers, 3 dp, drawn order],
    "histogram": {"edges": [41 numbers], "counts": [40 ints], "real_x": 0.0},   // bins chosen by Python
    "real_sharpe_display": "…", "median_display": "…", "p_display": "…", "rank_text": "<generated>",
    "cloud": {"sample": "dev", "n_curves": 100, "of": 1000, "step_days": 7,
              "day_index": [0, 7, …, 1460],                     // W indices into the period; last day always included
              "curves_milli": [[1000, …W ints], …],            // equity × 1000, first n_curves offsets in drawn order
              "oracle_milli": [1000, …W ints],                 // the real rule's curve on the same days (Req 9.3)
              "buy_and_hold_milli": [1000, …W ints],
              "extent_milli": [min, max]},
    "alt_text": "<generated>"
  },
  "test": {"status": "sealed"}
}
```

When the Test is untestable (`degenerate_constant`), `sharpes` is empty, `histogram` and `cloud` are `null`, and `untestable_text` explains why.

**`verdicts.json`**

```jsonc
{
  "schema": "astral-autopsy/verdicts", "schema_version": 1, "build_id": "…",
  "family": {"keys": [12 test keys, in order], "m": 12, "alpha_display": "0.05",
             "family_complete": false, "pending": ["machine|machine|BTCUSDT|futures|1|dev|direction", …],
             "pending_owner": true, "text": "<generated>"},
  "oracle_summary_text": {"astrologer": "<generated>", "machine": null},
  "oracle_summary_display": {"astrologer": {"min_p_raw_display": "0.xxxx", "min_p_holm_display": "x.xxxx"}},   // null values when some test passes
  "certificates": [{
    "test_key": "…", "oracle": "astrologer", "rule_id": "…", "asset": "BTCUSDT", "mode": "futures",
    "leverage": 1, "question": "direction", "in_family": true, "status": "dev_fail",
    "untestable": false, "holm_pass": false, "alive": null,
    "lines": {"dev_sharpe": "…", "chance_median": "…", "p": "…", "p_holm": "…", "m": "12",
              "detection": "…", "detection_kind": "permutation"},
    "texts": {"heading": "<generated>", "cause_label": "<generated>", "cause": "<generated>",
              "verdict": "<generated>", "detection": "<generated>", "rank": "<generated>",
              "short": "<generated: one line for the plate>"},
    "notes": {"k": 0, "n_null": 1000, "n_admissible": 0, "n_active": 0, "method": "circular_shift",
              "warnings": []},
    "test": {"status": "sealed"}
  }]
}
```

When evaluated, `test` becomes `{"status": "evaluated", "sharpe_display", "chance_median_display", "above_median": bool, "text"}` and `alive` becomes a boolean. Certificates for spot Tests (`status: "descriptive"`) appear after the Family, in a "Not in the pre-registered family" group. Conviction certificates (`question: "conviction"`) form a separate list `conviction_certificates` with the same shape (provisional).

**`machine/<asset>.json`** (provisional, futures 1x)

```jsonc
{
  "schema": "astral-autopsy/machine", "schema_version": 1, "build_id": "…", "asset": "BTCUSDT",
  "model_text": "<generated: model class, depth, features, walk-forward windows>",
  "tree": {"nodes": [{"id": 0, "parent": null, "depth": 0, "split_text": "Mars retrograde?", "branch_text": null,
                      "leaf": null}, {"id": 1, "parent": 0, "branch_text": "yes", "leaf": {"position": -1, "text": "…"}}]},
  "horoscope": [{"id": "h1", "text": "IF Mars retrograde AND Moon waning → SHORT"}],
  "in_sample": {"sample": "in_sample", "period": "dev", "start_day": "…", "equity": [T], "extent": [min, max],
                "text": "<generated>"},
  "walk_forward": {"sample": "walk_forward", "period": "dev", "start_day": "…", "equity": [T], "extent": [min, max],
                   "text": "<generated>"},
  "trades": [{…same as run trades, with "reason": {"horoscope_id": "h1"} instead of reason_event_id}],
  "test": {"status": "sealed"}
}
```

The in-sample curve exists only in this file; no `chance/` or `verdicts.json` field refers to it (Req 8.3).

**`chance/machine/<asset>.json`** (provisional): the Chance schema with `method: "label_shuffle"` and the cloud built from walk-forward retrainings on shuffled labels.

**`menu/index.json`**

```jsonc
{
  "schema": "astral-autopsy/menu-index", "schema_version": 1, "build_id": "…",
  "dimensions": [
    {"id": "sky_state", "label": "Sky state", "options": [{"id": "…", "label": "…", "help_text": "…"}]},
    {"id": "mapping", "label": "Position while the state lasts", "options": […]},
    {"id": "asset", "label": "Asset", "options": [{"id": "BTCUSDT", "label": "Bitcoin (BTCUSDT)"}, …]},
    {"id": "mode", "label": "Mode", "options": [{"id": "spot", …}, {"id": "futures", …}]}
  ],
  "combos": {"<sky_state>|<mapping>|<asset>|<mode>": {"id": "c017", "path": "menu/combos/c017.json"}},
  "unavailable": {"<sky_state>|<mapping>|<asset>|<mode>": "<generated reason>"},
  "status_text": "<generated: what 'descriptive' means for these verdicts>"
}
```

The Site disables an option combination that is neither in `combos` nor valid (Req 11.3); it never builds a path itself.

**`menu/combos/<id>.json`**: `{schema: "astral-autopsy/combo", key, labels, run: <run "dev" block>, chance: <chance "dev" block with n_curves = 30>, certificate: <certificate entry with status "descriptive">, test: {"status": "sealed"}}`. Combo trades carry their own referenced events (`events: [...]`, same shape as `events/dev.json`) because menu sky states may use kinds the Astrologer rules do not.

### Versioning

- `schema_version` is per file type. Adding an optional field keeps the version; removing, renaming or changing the meaning, unit or rounding of a field increments it.
- `contract_version` in the manifest increments when any `schema_version` changes.
- The Site declares the versions it supports in `src/data/types.ts` (`SUPPORTED = {"astral-autopsy/run": [1], …}`) and refuses other versions visibly (Req 2.3). Python and TypeScript are updated in the same change.
- `fixture: true` marks synthetic data. The fixture manifests under `web/tests/fixtures/data/` use the same schemas.

## Visual system

### Concept

An anatomy theatre inside an old observatory, at night: the page is a dark, steep auditorium under a cold violet-blue sky; each act's Stage is the dissecting table under one warm candle. Figures (the wheel, curves, certificates) emerge from shadow like engraved star-atlas plates. References: Rembrandt's *The Anatomy Lesson of Dr. Tulp* (1632), engraved star atlases (Bayer's *Uranometria*, 1603; Hevelius's *Firmamentum*, 1690), engraved anatomical plates and 17th-century printed broadsides for type. The look comes from restraint: deep indigo night, one small warm light, gold hairlines, serif type, square plates, a lot of empty dark space.

**Palette change (2026-12-02).** The first palette was the owner's "Caravaggio" desktop theme (umber on near-black). After viewing the built site, the owner asked for "a more cosmic purple-blue theme". The backgrounds, text, muted, verdigris, bruise and blood tokens moved to the cosmic night below; gold stays the Astrologer and the candle, blood red stays for verdicts, causes and liquidations, sage stays LONG. This palette supersedes the hex values first listed in requirements.md Req 15.1 and the "pale umber" of Req 15.2 (Chance is now a pale cool lavender); Req 15.1 and 15.2 were updated to these tokens on 2026-12-02. What the night must not become: no neon glow, no gradient text, no glassmorphism, no rounded pill buttons.

### Colour tokens

```css
--c-bg: #0b0a1a;        --c-bg-darker: #06050f;   --c-raised: #17152e;
--c-text: #dcdcf0;      --c-text-bright: #f4f2ff; --c-muted: #8f8cb8;
--c-gold: #c9a86c;      --c-gold-bright: #e0c278;
--c-blood: #d6725e;     --c-verdigris: #7fb2b4;   --c-bruise: #a98ae6;   --c-sage: #9caa77;
```

Changes from the umber palette: bg `#0f0d0b` → `#0b0a1a`, darker `#090807` → `#06050f`, raised `#211f1d` → `#17152e`, text `#e8d8bb` → `#dcdcf0`, bright `#fff0d1` → `#f4f2ff`, muted `#8c7764` → `#8f8cb8`, blood `#c76552` → `#d6725e` (a little lighter, so that it keeps 4.5:1 over the nebula and the candle light), verdigris `#86a79e` → `#7fb2b4` (cooler), bruise `#b18a9b` → `#a98ae6` (a clear violet). Gold bright and sage are unchanged. Gold changed in a second step (2026-12-02, screenshot review): `#bb9b81` read dusty pink on the violet night, so it moved to a warm candle gold `#c9a86c`; the derived gold alpha tokens moved with it.

Roles:

| Role | Token |
|---|---|
| Page background | `--c-bg` with the faint nebula; Stage surround and vignette edge `--c-bg-darker` |
| Panels, certificates, trace panel, menus | `--c-raised` |
| Body text | `--c-text`; headings and key numbers `--c-text-bright` |
| Secondary text, axis labels, captions | `--c-muted` (normal text on `--c-bg` or `--c-bg-darker`; on `--c-raised` only large text) |
| Astrologer | `--c-gold-bright` line, `--c-gold` labels and hairlines |
| Machine | `--c-verdigris`; in-sample dashed, walk-forward solid |
| Chance | `--c-muted` at alpha 0.16 per cloud curve (`--c-chance-curve`), a pale cool lavender; histogram bars `--c-muted` at alpha 1 |
| Verdict cause, liquidation markers | `--c-blood` |
| Buy-and-hold reference | `--c-text` at alpha 0.5, dotted (`--c-reference`), labelled "reference only" |
| LONG / SHORT windows (bands) | `--c-sage` at alpha 0.12 / `--c-bruise` at alpha 0.13 fills, with full-alpha edge ticks and text labels |
| Sealed state | `--c-gold` wax-seal glyph on `--c-raised` |
| Focus ring | `--c-gold-bright`, 2 px, 2 px offset |
| Night sky | nebula `--c-bruise` at alpha 0.06 and `--c-muted` at alpha 0.05; stars `--c-text-bright` at 0.35, `--c-text` at 0.2, `--c-muted` at 0.3 |

Derived alpha Tokens are defined in `tokens.css` only (`--c-chance-curve: rgb(143 140 184 / 0.16)` etc.).

### Contrast

WCAG 2.x contrast ratios, `(L1 + 0.05) / (L2 + 0.05)` with sRGB relative luminance, rounded to two decimals. `check-contrast.mjs` recomputes every value from `tokens.css` and fails on a difference above 0.01 (Req 25.7); the values below are its output for the 2026-12-02 palette.

Relative luminance used: bg 0.00363, darker 0.00182, raised 0.00916, text 0.72693, bright 0.89957, muted 0.28056, gold 0.41505, gold-bright 0.55787, blood 0.27139, verdigris 0.39648, bruise 0.32325, sage 0.37149.

| Foreground | on bg `#0b0a1a` | on darker `#06050f` | on raised `#17152e` | Allowed use |
|---|---|---|---|---|
| text `#dcdcf0` | 14.49 | 14.99 | 13.13 | all text, all backgrounds |
| bright text `#f4f2ff` | 17.71 | 18.33 | 16.05 | all text, all backgrounds |
| muted `#8f8cb8` | 6.16 | 6.38 | 5.59 | normal text on bg/darker only; on raised only large text (≥ 24 px) or non-text |
| gold `#c9a86c` | 8.67 | 8.97 | 7.86 | all text |
| gold bright `#e0c278` | 11.33 | 11.73 | 10.28 | all text |
| blood red `#d6725e` | 5.99 | 6.20 | 5.43 | normal text on bg/darker; on raised only large text (≥ 24 px) or non-text |
| verdigris `#7fb2b4` | 8.33 | 8.62 | 7.55 | all text |
| bruise `#a98ae6` | 6.96 | 7.20 | 6.31 | all text |
| sage `#9caa77` | 7.86 | 8.13 | 7.12 | all text |

Consequences:

- Every text colour now passes 4.5:1 on all three plain backgrounds. Muted and blood red keep the old restriction on `--c-raised` anyway (large text or non-text only), because raised panels carry the grain and can catch the candle light, and the restriction costs nothing: no muted or blood-red small text sits on a raised panel today.
- The verdict cause (blood red) on a certificate (`--c-raised`) is set at ≥ 24 px display size. Smaller blood-red text on certificates is not allowed; use `--c-text` with a blood-red rule or mark instead.
- Dark text on light fills (buttons in gold bright with `--c-bg-darker` text) has the same ratio as the reverse pair: 11.73.
- Chart lines need 3:1 against their background (Req 19.2): every oracle colour passes on all three backgrounds. Individual Chance cloud curves at alpha 0.16 are deliberately below 3:1; they are a texture whose information (the distribution) is also given by the histogram, the rank text and the table view, so no information depends on seeing one curve. The cloud is drawn in muted, which is darker than gold bright, so even where many curves overlap the cloud stays dimmer than the rule's curve.
- **Composite limit under text.** The nebula, the candle light and the grain may sit under text only while every composite keeps `--c-text` and `--c-text-bright` at ≥ 7:1 and every other text colour allowed on that surface at ≥ 4.5:1 (≥ 3:1 for the large-text-only colours on raised). `check-contrast.mjs` tests the worst cases: candle light over bg; both nebula peaks stacked over bg (pessimistic: the peaks are placed apart); candle light on top of both nebula peaks (lightest composite on bg, about `#2a2533`; blood red 4.56, muted 4.69); grain at its maximum alpha over raised; candle light on grain over raised (about `#2b2738`; bruise 5.15, gold 6.41, blood red as large text 4.43). The grain is cool `--c-muted` at alpha ≤ 0.035 (it was warm gold bright at 0.06 until 2026-12-02, which made certificates look mottled brown).
- **Stars never sit under text.** The starfield is not part of any composite because it is only used where there is no text: the empty top padding of each act, of the opening and of the closing, and behind the act-1 wheel, faded out above the wheel caption. No texture or light sits under muted, blood-red or bruise text beyond the composites tested above (Req 15.5).

### Typography scale

Modular scale, ratio 1.25, base 18 px on desktop and 17 px below 960 px. Sizes use `clamp()` between the two.

| Token | Desktop px | Mobile px | Face | Use |
|---|---|---|---|---|
| `--t-display` | 72 | 44 | Cormorant Garamond 500 | act titles |
| `--t-h2` | 44 | 32 | Cormorant Garamond 500 | section headings |
| `--t-h3` | 28 | 24 | Cormorant Garamond 600 | certificate headings, panel titles |
| `--t-lead` | 23 | 20 | Source Serif 4, opsz auto | narrator lines, Step text (lead) |
| `--t-body` | 18 | 17 | Source Serif 4 | body |
| `--t-small` | 15 | 15 | Source Serif 4 | captions, axis labels |
| `--t-label` | 14 | 14 | Source Serif 4, small caps, +0.08em tracking | control labels, tags (minimum size) |
| `--t-number-xl` | 40 | 32 | Source Serif 4, `lnum tnum` | key certificate numbers |

Line heights: body 1.55, lead 1.45, headings 1.1. Measure: 60–68 characters for Step text (Req 16.7). Numbers in tables, certificates and axes use `font-variant-numeric: lining-nums tabular-nums`; prose may use old-style figures. Séance quotes may use IM Fell English at `--t-lead`, never for numbers. No all-caps runs longer than three words; labels use small caps.

### Spacing, radius, elevation

- Spacing scale (4 px base): `--s-1` 4, `--s-2` 8, `--s-3` 12, `--s-4` 16, `--s-5` 24, `--s-6` 32, `--s-7` 48, `--s-8` 64, `--s-9` 96, `--s-10` 128. Acts are separated by `--s-10`; Steps by at least 70 vh so that each Step owns the Stage for a while.
- Radius: `--r-0` 0 (charts, certificates: engraved plates are square), `--r-1` 2 px (controls).
- Elevation is light, not shadow: raised panels get a 1 px `--c-gold` hairline at alpha 0.35 and an inner gradient; no drop shadows except `--shadow-stage` (a large, soft, dark shadow that deepens the vignette).

### Light and textures

- **Candle light:** a radial gradient (`--c-gold-bright` at alpha ≤ 0.08 → transparent) behind the active Stage element: a small warm pool on a cold night. When a Step activates, the light moves to its subject (transform and opacity only).
- **Night sky:** a fixed layer behind all content with two very soft radial gradients (the nebula: `--c-bruise` at alpha 0.06 toward the upper right, `--c-muted` at alpha 0.05 toward the lower left; the token rule caps them at 0.10) and the page vignette to `--c-bg-darker`. The nebula is near-plain and may sit under text within the composite limit in "Contrast".
- **Starfield:** CSS only (`--tex-stars`): 24 layered radial-gradient dots of 0.5–1.1 px, one per tile, with wide tiles (887–1709 px by 149–283 px, prime sizes) and per-layer offsets (`--tex-stars-pos`), at alpha ≤ 0.35, no image download, no animation. A layer puts at most one or two dots across a 1440 px row, so no row or grid of evenly spaced dots can form (the first version used six tiles of 59–331 px and read as a regular grid). Sparse: about 15–20 stars in an act's 128 px band at 1440 px. Used only where there is no text: a band in the empty top padding of each act, the opening and the closing (faded at both edges by a mask), and behind the act-1 wheel (faded out above the caption, hidden when the Stage shows the price view).
- **Flicker:** decorative only, luminance change ≤ 5%, below 1 Hz, driven by a seeded PRNG in `motion.ts` (the only allowed randomness; it never touches data). Off in Reduced-motion mode.
- **Parchment grain:** a small tiled noise texture (generated for the project by `scripts/make-textures.mjs`, PNG, ≤ 30 KB), fine (drawn 1:1, one device pixel) and cool: `--c-muted` violet-grey at alpha ≤ 0.035 on `--c-raised` panels, kept within the contrast limit above.
- **Engraving:** hatching patterns (SVG patterns made for the project) on the wheel's outer ring, certificate borders and section dividers.
- **Images:** optional public-domain paintings or engravings, desaturated and darkened, only as background figures outside text areas, each listed in `web/ASSETS.md` (open question 8).
- **Glyphs:** zodiac signs, planets and ℞ drawn as one SVG sprite (`glyphs.svg`, made for the project in an engraved line style), each `<use>` with an accessible text equivalent (Req 19.9).

### Charts

- No legend boxes: every series has a direct label at its right end (Req 19.6), plus a distinct line style (Astrologer solid 2 px, Machine walk-forward solid 2 px verdigris, Machine in-sample dashed, buy-and-hold dotted, Chance hairline cloud).
- Gridlines: horizontal only, `--c-muted` at alpha 0.14, non-text. Axes in `--t-small` on a dark halo.
- Equity and price y axes are logarithmic (crypto prices span about 10× over 2020–2023), labelled "log scale". Ticks come from the exported extents.
- The equity start line (1.0×) is a gold hairline.
- Liquidation: a blood-red vertical rule and a small engraved cross mark at the liquidation day, with the exported liquidation text as its label.
- Sealed: a wax seal on a parchment panel where test-period content will appear, with the static line "Sealed until the final evaluation". No axes, no numbers.

### Act 3: The Machine writes a new astrology (Req 27, added 2026-12-02)

What makes it hard: (1) the act is designed to impress with in-sample numbers, so every in-sample element carries its label inside the plate, and the walk-forward curve (the tested one) is the solid line; (2) the Book game must not leak the answer: `book_reveal` sits apart from `books` in the data, the Site renders the Books in file order and only reads `book_reveal` after a pick or "Reveal" (a pure reducer in `src/acts/book-reveal.ts`, unit-tested); (3) the Stage on a phone is at most 375 px tall, so the Stage shows compact plates and the full exported sentences go into each Step's single expand; (4) the in-sample series exists for one market only (`in_sample.mode`, futures); in spot mode the chart says so instead of mixing markets.

Stage views (`data-view`): `rules` (an engraved plate listing the final tree's leaves: position, strength k of 3, days held as an exported integer, a frequency bar whose length is `n_fired / n_dev_days` as a Rendering operation, and on wide screens the leaf's condition clause cut from `rule_text` before ", the Machine bets"); `books` (three Book plates side by side when wide, one at a time with a three-button selector below 960 px; each plate: the first doctrine sentence and a table of its strongest cells in doctrine order, with the label from `cells`; benefic gold, malefic blood red, silent muted; after the reveal the real Book gets a verdigris frame); `money` (SVG, log axis from the exported extents: walk-forward 1x solid verdigris, buy-and-hold dotted reference, in-sample dashed verdigris labelled "trained on the answers (not a test)"); `prophecy` (p display, held text, a kept/flipped/silent bar from the exported integers, the drivers sentence and the first flips of the doctrine timeline on wide screens); `close` (the exported `search_text` on the Machine's emblem).

Data: `machine/act3.json` (horoscope, Books, reveal, in-sample, prophecy, walk-forward timeline), `runs/machine/<asset>-<mode>.json` (walk-forward equity, summary), `market/dev.json` (buy-and-hold). Controls: coin and market only (the store's `asset` and `mode`, shared with acts 2 and 4).

Act 4 fix: Step 3 sets `data-view="mhist"`, a fourth view holding the Machine's own histogram (`chance/machine/<asset>-<mode>.json`) with its marker "The Machine: <real_sharpe_display>", its rank text and p display; the view is chosen by the pure function `chanceView(step, state)` (unit-tested), so scrolling back to Step 2 returns to the Astrologer's histogram.

### Motion tokens

| Token | Value | Use |
|---|---|---|
| `--d-instant` | 100 ms | hover, focus |
| `--d-short` | 200 ms | control state, panel open |
| `--d-medium` | 400 ms | Step change cross-fades |
| `--d-long` | 800 ms | light moving to a new subject |
| `--d-reveal` | 1600 ms | cloud reveal (batched Canvas draw), tree growth per level |
| `--wheel-turn` | 300 s per revolution, linear | act-1 rotation (Req 6.8: ≥ 240 s) |
| `--ease-out` | `cubic-bezier(0.22, 1, 0.36, 1)` | entrances |
| `--ease-in-out` | `cubic-bezier(0.65, 0, 0.35, 1)` | moves |

Rules: animate `transform` and `opacity` only; nothing bounces or overshoots; nothing loops except the wheel and the flicker (both pausable). Reduced-motion mode sets every duration Token to ≤ 150 ms (or 0), stops the wheel and the flicker, and replaces playhead scrubbing with Step states. The mode starts from `prefers-reduced-motion` and the header toggle overrides it for the session (Req 18.3).

### Layout

- **≥ 960 px:** a 12-column grid, max width 1440 px. Steps occupy columns 1–5, the Stage columns 6–12, `position: sticky; top: 0; height: 100vh`.
- **< 960 px:** the Stage is sticky at the top with `height: min(60vh, 100vw)` (the wheel stays square); Steps scroll below on an opaque `--c-bg` card so text never overlaps a chart (Req 17.3). Controls collapse into one row of selects under the Stage.
- **Certificates:** a grid of cards (1 column on mobile, 2 at ≥ 768 px, 3 at ≥ 1280 px), each an engraved plate on `--c-raised`.
- **Trace panel:** a side sheet at ≥ 960 px; a bottom sheet (max 80 vh, scrollable) below. Non-modal (Req 12.6).
- Header: title, table of contents, motion toggle. Footer of each act: short disclaimer (Req 20.2).

## The five acts

### Opening

Static HTML: title, one-line premise, the full disclaimer (Req 20.1), and "Scroll to begin". Works without JavaScript (Req 19.10).

### Act 1: The Summoning

- Load `manifest.json`, `sky/index.json`, then `sky/<year>.json` for the Visitor date.
- Visitor date: `todayUtc = new Date().toISOString().slice(0, 10)`; `clamp(day, covered_start_day, covered_end_day)` compares strings (valid for zero-padded ISO dates); if clamped, show the notice with both dates (Req 6.6). The date input has `min`/`max` set to the Covered range; its value is a `YYYY-MM-DD` string and is never parsed into a local `Date`.
- Index: `i = (Date.UTC(y, m − 1, d) − Date.UTC(year, 0, 1)) / 86 400 000`, an exact integer.
- The wheel: SVG, 12 engraved sign sectors, 0° Aries at 9 o'clock, longitude counter-clockwise; each body a glyph at angle `sign × 30 + deg10 / 10` (a Rendering operation: value to screen angle). The outer ring group rotates (CSS `transform: rotate`) once per 300 s; bodies keep their places relative to the ring. Moon phase drawn as one of 8 exported phase names with its exported angle as the terminator shape, no illumination computed.
- Changing the date cross-fades the bodies (no positional tween, Req 1.3).
- Text list under the wheel: "Mars, retrograde, 14.2° Gemini" for each body (Req 6.10, 19.9).
- Narrator Steps: static, result-neutral copy that introduces the sky, the oracles and the question.

### Act 2: The Astrologer speaks

- Load `astrologer/rules.json`, `market/dev.json`, `events/dev.json`, then the run file for the selection (default: first rule, BTCUSDT, futures, 1x).
- Stage: price (close, log scale) with LONG/SHORT bands from `rule_positions`, trade markers at fill days, equity below on a shared time axis, buy-and-hold reference. A small wheel in the corner lights the bodies of that day's events (from `events[].lon10`).
- Playhead: while the act's scroll section passes, progress `p ∈ [0, 1]` maps to day index `floor(p × (T − 1))`; the charts reveal up to that day with a clip rectangle (transform only). Play, pause and "jump to end" buttons drive the same playhead (Req 5.6). In Reduced-motion mode the Steps show fixed days (start, a few event days chosen in file/event order, end).
- Controls: rule, asset, mode, leverage (Req 13). Spot mode shows the `spot_mapped` note.
- Trade list table below the Stage; each row and each marker opens the trace panel.

### Act 3: The Machine awakens

- WHERE `machine/<asset>.json` exists: Steps grow the tree level by level (SVG, `--d-reveal` per level), then list the horoscope lines, then draw the in-sample curve (dashed verdigris) with the in-sample label inside the plot area, then the walk-forward curve (solid) on the same axes with its label. The narrative sentences about the curves are Generated text (`in_sample.text`, `walk_forward.text`).
- Otherwise: the placeholder (Req 8.5).

### Act 4: Chance enters

- Load the Chance file for the selection (1x).
- Cloud: one Canvas sized to the Stage at `devicePixelRatio` (capped at 2). On reveal, draw curves in batches of 10 per animation frame onto the same canvas without clearing (10 batches ≈ 10 frames); afterwards the canvas is static. The oracle curve and buy-and-hold are SVG on top. Scrolling changes only the layers' opacity and the light. Resizing redraws once, debounced.
- Histogram: SVG bars from exported `edges` and `counts`, a gold (or verdigris) marker at `real_x`, the rank text and p Display string beside it.
- Caption from data: "100 of 1000 shifted calendars shown, one point per 7 days".
- Machine panel WHERE data exists, separate axes (Req 9.6).

### Act 5: The Autopsy

- Load `verdicts.json`. Certificates in Family order, grouped by oracle, then descriptive spot Tests, then (provisional) conviction certificates.
- Each certificate plate shows only: the rule name as heading with the asset and mode, the cause in blood red at ≥ 24 px (generated `cause_label` and `cause`), the development Sharpe against Chance's median (`lines.dev_sharpe`, `lines.chance_median`) and one generated line (`texts.short`). Everything else (the full generated heading, the rule/asset/mode/1x line, the verdict text, p-value, Holm p, detection limit and its sentence, the rank sentence, the test-period block, sealed or evaluated, and the `notes`) sits in the certificate's "The details" expand (`<details class="more">`).
- Every section and Step opens with one or two plain sentences about what the Stage shows now; method detail, extra numbers, caveats and sources sit in one `<details class="more">` per section or Step ("How this works", "The details", "Sources and licences"). Visible text per Step stays at about 40 words or fewer.
- Family status banner from `family.text` when `family_complete` is false or `pending_owner` is true.

### Act 5b: "Do you have a belief?"

- Load `menu/index.json`. Four native `<select>` elements built from `dimensions` in file order. A combination not in `combos` is disabled with its `unavailable` reason (Req 11.3).
- On a complete selection, load the Combo file and render the same components as acts 2, 4 and 5 (equity with leverage, cloud with 30 curves, histogram, certificate with `descriptive` status and `status_text`).
- The full disclaimer sits next to the menu (Req 20.1).

### Closing

Methods in plain words (periods, costs, funding, fill timing, the Chance method, Holm, the detection limit), sources, licences (code MIT; fonts OFL; assets per `ASSETS.md`), build id and data version, and the full disclaimer.

### "Why did the bot trade?" panel

Opened from a marker or a trade-table row (both are `<button>` elements). Content in order (Req 12.2): trade (from the run's trade and the selected leverage's `by_leverage` entry), rule (`rules.json`), sky event (`events` entry by `reason_event_id`, with `label_text` and a small wheel at the event's own `lon10`), séance text. Synthetic aspect-window ids show their `label_text` which states that no exact aspect occurred. Machine trades show the horoscope line instead of an event. Focus moves to the panel heading on open, Escape and the close button close it, and focus returns to the opener.

## State, loading and failure

- `state.ts`: `{ruleId, asset, mode, leverage, comboKey, visitorDay, motion}`. Changing `mode` to `spot` forces `leverage = "1"` and disables the control. Selections persist across acts 2, 4 and 5b (Req 13.5). No result is ever stored in the state.
- `loader.ts`: fetch `manifest.json` with `cache: "no-cache"`; every other file as `path + "?v=" + sha256.slice(0, 12)` from the manifest. Each act registers its files; an `IntersectionObserver` with `rootMargin: "100% 0px"` triggers loading one viewport ahead (Req 22.4). Results are memoised per path.
- `guards.ts`: checks `schema`, `schema_version` against `SUPPORTED`, `build_id` against the manifest, and the presence of the fields a component reads. A failed check renders the in-place error (Req 2.3, 2.4) instead of any number from that file.
- Placeholders reserve the final size (CSS `aspect-ratio`) to keep CLS under 0.1.
- The live region announces the exported `summary.text` or `alt_text` after a control change (Req 19.7).

## Security

- `index.html` meta CSP: `default-src 'self'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'none'`. `frame-ancestors` cannot be set in a meta tag; GitHub Pages does not allow custom headers, so clickjacking protection is not available. This is a known limitation of a static Pages site with no sensitive actions.
- Vite's build emits external module scripts, so no inline script is needed. Inline `style` attributes set from JavaScript through the CSSOM (`el.style.transform`) are allowed by CSP; `style="…"` in HTML is not used.
- `el.ts` sets text with `textContent` only. There is no `innerHTML` anywhere except static SVG sprite references, which the static check allows by an explicit allowlist.
- No storage except `sessionStorage` for the motion toggle and one `localStorage` key for the sound choice (Req 21.7, 26.2); `check-static.mjs` allows that storage only in `src/audio/prefs.ts`, once, and once in the bundle. No service worker, no analytics, no third-party origin.
- The static check (`check-static.mjs`) scans `web/src`, `web/index.html` and `web/dist` (excluding `web/dist/data/`, which holds the Generated texts) for: absolute `http(s)://` URLs outside comments and the allowlisted plain links in the closing section, `fetch(` with a non-relative argument, `eval(`, `new Function`, `innerHTML =`, `Math.random` anywhere (decorative randomness uses the seeded PRNG in `motion.ts`), the forbidden verdict phrases of Req 4.2, and the strings `api_key`, `apikey`, `secret`, `/order`, `/account`, `binance.com`, `data.binance.vision`. The check script excludes its own pattern list from the scan.

## Sound

Decided by the owner in the design round (step 5), Req 26. Nothing in the sound is a result: the narration script states no outcome, and every cue follows something already drawn on screen.

What makes it hard: browser autoplay rules (a context created outside a gesture stays suspended); clicks from abrupt gain changes; toll storms when a visitor scrolls fast past many certificates; two narrations overlapping when a visitor jumps between acts; a voice drowned by the bed or a bed loud enough to annoy; missing files on a static host; and sound carrying meaning that a deaf visitor or a muted laptop would miss. A simple solution (an `<audio loop>` of a drone file and `speechSynthesis`) would autoplay-fail, add megabytes, sound different on every platform, and give no captions.

- **Module `web/src/audio/`.** `engine.ts` (Web Audio graph and cues), `narrator.ts` (one media element, caption cues), `controller.ts` (toggle state, first gesture), `prefs.ts` (the only `localStorage` use, wrapped in try/catch), `bus.ts` (acts announce events; `emitCue` is a no-op without the sound module), `ui.ts` (DOM wiring), `constants.ts` (all gains, frequencies and durations: they are not CSS, so they live in TypeScript, not in tokens.css). No dependency, no audio file for the synthesized sound.
- **Graph.** voices → low-pass → swell gain → drone bus → duck gain → master → destination; seeded noise loop (the site's mulberry32, 2 s) → band-pass 2.4 kHz → air gain → drone bus; cues → cue bus → master; narrator `<audio>` → narration fade → narration bus (0.35) → master. The master is the fade envelope (0 → 1 in 0.6 s on start; → 0 in 0.3 s on stop, then `suspend()`; 0.1 s and suspend when the tab is hidden).
- **Drone.** Three oscillators: A1 55 Hz sawtooth, E2 82.41 Hz sawtooth (+4 cents), A2 110 Hz triangle (−5 cents), low-pass Q 0.7. Swell: an LFO of 0.031 Hz moves the cutoff by ±90 Hz, another of 0.019 Hz moves the level by ±15 % around 0.85; both depths go to 0 in Reduced-motion mode. Colour per act (cutoff, voice gains, air), crossfaded with `setTargetAtTime` (~95 % after 2 s): opening 360 Hz; summoning 380 Hz; astrologer 520 Hz with more of the upper voice (warmer); machine 430 Hz; chance 300 Hz with little bass and more air (colder, thinner); autopsy 220 Hz, mostly A1 (lowest); closing 330 Hz.
- **Levels.** `SYNTH_PEAK` = 0.063 (−24 dBFS). The drone bus is 0.063 / 1.16, where 1.16 bounds the largest sum of voice gains plus air; the cue bus is 0.063 and each cue's partials sum to at most 1. These are bounds by construction, per layer; a toll over the bed can reach about −18 dBFS. The narrator's files are normalised offline to −20 LUFS, true peak −3 dBFS; the narration bus (0.35) puts its peaks near −12 dBFS, above the bed so that it stays intelligible (a deliberate exception to −24 dBFS: a voice at −27 dBFS under a bed at −34 dBFS would be inaudible on laptop speakers). Ducking: the duck gain goes to 0.316 (−10 dB) in 0.3 s while the narrator speaks and back to 1 in 0.8 s.
- **Cues.** Toll: eight sine partials at 0.5, 1, 1.183, 1.506, 2.0, 2.514, 2.662 and 3.011 × 98 Hz (73.4 Hz for the family banner), 8 ms attack, exponential decays of 7 s down to 1.6 s. Chime: E6 and B6 sines, 1.1 s decay, level 0.4. Thud: a sine falling from 70 to 38 Hz in 0.3 s plus a 0.2 s noise knock low-passed at 180 Hz, all under a 400 Hz low-pass, level 0.8. Shimmer: 2093, 2637, 3136 and 3951 Hz entering 70 ms apart, 80 ms attack, 1.6 s decay, level 0.25 in total. Throttles per group: tolls (both kinds) 1.5 s, chime 250 ms, thud 1 s, shimmer 1.5 s. Triggers: a certificate or the family banner at least half in view (once each per visit); act 2's playhead passing a trade entry while Play runs (`Playback.playing`), never in scroll mode; act 2's playhead passing the selected run's liquidation day forward; a method plate starting to play. In Reduced-motion mode only tolls sound.
- **Gesture and memory.** The toggle's click creates the AudioContext. A remembered "on" (key `astral-autopsy:sound`) shows "Sound on" at once, but the context is created and resumed only at the first `pointerdown` or `keydown` anywhere on the page. Without Web Audio the toggle is disabled with a title saying so.
- **Narrator.** `narration/index.json` (sections `opening`, `summoning`, `astrologer`, `machine`, `chance`, `autopsy`, `closing`; plain file names only) is fetched when sound is first turned on. The current section is the one crossing a line at one third of the viewport (an IntersectionObserver with root margin `-33% 0px -67% 0px`). Each section's narration starts at most once per visit; one `<audio>` element plays them, so two never overlap; a new act waits up to 4 s, then the current narration fades out (300 ms) and the new one starts. Captions come from the cue file and follow `timeupdate`; the last begun cue stays shown through the short gaps between sentences. Without its caption file a narration does not play. Skip fades out; Replay restarts the current act. A missing or broken file leaves that narration silent with one `console.debug` line per visit.
- **Narrator control.** A group ("The narrator") with the caption (at most two lines) and Skip/Replay. On wide screens it sits in the header row between the brand and the menus, so it covers no text and no chart (icon-only buttons between 960 and 1279 px); on phones it is a full-width bar at the bottom under the sticky Stage, one row with the caption and two 44 px icon buttons whose words stay for screen readers. The caption region has `role="status"`, `aria-live="off"` and a label, so screen readers are not made to read it twice over the voice. Known limit on phones: while an act's Stage is still scrolling into its sticky place, its bottom edge passes under the bar for a moment; once stuck it is never covered (checked by `scripts/shoot.mjs`). Act 2's sky map is 12rem on wide screens, to the right of the controls and the chart title with the day and the last sky event under it, 4.5rem on phones; the trace panel's map is 14rem. (Updated by the orchestrator after the polish run.)
- **Tests.** `tests/unit/audio-*.test.ts` with fakes of AudioContext, AudioParam and HTMLAudioElement (`audio-fakes.ts`): toggle state and memory, no context before the first gesture, storage that throws or is missing, throttles, click-free envelopes, suspend on stop and on a hidden tab, Reduced-motion mode, act crossfade, ducking, once-per-visit narration, the 4 s hand-over, Skip and Replay, caption sync, missing index, captions and MP3. `scripts/shoot.mjs` adds a sound-on pass (toggle, act I, act II) and fails if the bar overlaps a stuck Stage or overflows. Nobody has listened to the result in this session: levels, timbres and the mix are designed, not heard.

Static build: `npm ci && npm run build` in `web/` runs `tsc --noEmit`, `vite build`, `copy-data.mjs`, `verify-manifest.mjs`, `check-budgets.mjs`, `check-static.mjs`. Output: `web/dist/`.

Optional CI (GitHub Actions; `actions/checkout`, `actions/setup-node`, `actions/upload-pages-artifact`, `actions/deploy-pages`, all MIT, pending approval): on push to the default branch, run the build, the unit tests and the Playwright tests against fixtures, then deploy `web/dist/` to Pages. Permissions: `contents: read`, `pages: write`, `id-token: write`; no other secrets (Req 24.5). Without CI, the owner builds locally and publishes `web/dist/` through a `gh-pages` branch.

Repository settings for the site to stay up until 2027-01-29: public repository (Pages on a free plan), Pages source set to GitHub Actions (or the `gh-pages` branch), no expiring artifact dependency (Pages keeps the last deployment until replaced).

### Open question: is `web/data/` committed or built in CI?

| | Commit `web/data/` (recommended) | Build `web/data/` in CI |
|---|---|---|
| Evidence | git history shows exactly which numbers were published and when, next to the pre-registration commits | the published data is only in the Pages artifact; reproducible in principle, not recorded |
| CI needs | Node only; fast; no Python, no market download, no 16.8 MB ephemeris | Python, uv, `de421.bsp` download, Binance Vision downloads (or a cache), and the full export (all nulls for ~200 Tests) on every push |
| Seal safety | the final evaluation is a deliberate local run and one commit | a CI job with the unseal step could run the final evaluation by accident, or a misconfigured job could publish test results early |
| Determinism | what was reviewed is what is served | numpy/platform differences could change bytes between the local review and CI |
| Repository size | grows by a few MB of compressible JSON per data change (about 20 MB total now, 32 MB after evaluation); fine for a hackathon repo | small |
| Drift | data can lag behind code; `verify-manifest.mjs` and the `build_id` catch mismatched files but not stale ones | data always matches the code at that commit |
| Hand edits | possible in principle; the manifest hashes and a CI check that `build_id` equals a recomputation of the inputs make them visible | not possible |
| Availability until 2027-01-29 | independent of upstream data sources | a rebuild fails if data.binance.vision or the JPL URL is unavailable |

Recommendation: commit `web/data/`, and let CI verify the manifest only. The owner decides (requirements, open question 3).

## Testing strategy

- **Unit (Vitest, offline, fixtures):** `dates.ts` (UTC parsing, clamping on both sides, day index across leap years 2020 and 2024 and year files, the 2027-12-31 end); `guards.ts` (wrong schema, wrong version, wrong build id, missing field); the act-1 formatting function against a table generated by the Python reference for all 300 `deg10` values; state transitions (spot forces 1x); menu availability (no path construction).
- **Browser (Playwright, built Site served locally, fixtures):** network log (Req 25.3, fail on any request outside the origin and base path); reduced-motion (Req 25.4, `page.emulateMedia({reducedMotion: "reduce"})`, then check `document.getAnimations()` is empty after Step changes and the wheel's transform does not change over 2 s); numbers equal Display strings (Req 25.5); keyboard-only walk through every control (Req 25.8); sealed and evaluated fixtures render without code changes (Req 3.3); liquidated 3x run, always-FLAT spot run, untestable Test, pending Machine, missing Combo, synthetic aspect window, out-of-range dates; screenshots at the five viewports with the fixture banner (Req 25.10); optional axe scan (Req 25.9, pending approval); optional Lighthouse run (Req 22.3).
- **Static checks (Node, no dependencies):** budgets, manifest hashes, static patterns, contrast table (Req 22.1, 24.4, 25.6, 25.7).
- **Python side (in the `export` spec, not here):** byte-identical export, schemas, sealed blocks, Display strings equal the Generated texts that quote them, no test-period value while sealed.
- **Not tested automatically:** whether the Site looks polished. That is the owner's screenshot review (Req 15.8).

Fixture data is synthetic: random-looking but seeded numbers generated by a small script in the Python test suite or written by hand, clearly marked `fixture: true`. It never contains real results, and it never contains a real test-period value.

## Known limitations and unverified points

- Contrast values are the output of `check-contrast.mjs`; the starfield is kept out of text areas by placement, which the script cannot verify (it is checked in the screenshot review).
- Library versions, bundle sizes and GitHub Pages cache and size limits are from memory and were not verified in this session (no shell or network).
- The act-1 sky is at 00:00 UTC of the visitor's current UTC date, which lies 0 to 24 hours before the visitor's moment; the Moon can be up to about 13° (one day of its motion) from its position "tonight".
- Retrograde flags for planets other than Mercury need an addition to the sky-events API.
- The Machine, conviction and act-5 menu shapes are provisional.
- A meta CSP cannot set `frame-ancestors`; GitHub Pages cannot set headers.
- CSS scroll-driven animations (`animation-timeline`) are not used because browser support was uneven as far as I know; the rAF playhead works everywhere.

## Sky map (design round, step 4)

Owner: "the sky map of that moment playing alongside, instead of the zodiac signs in the middle". The act-1 zodiac wheel and the small event wheels of act 2 and the trace panel are replaced by one component, `web/src/components/sky-map.ts`, drawn from `sky/chart.json` (export R26) and the existing `sky/<year>.json` files.

What makes it hard: a mirrored sky (a map seen from outside the sphere instead of from Earth); stars and planets in different frames (J2000 catalogue vs. ecliptic of date); the 360° → 0° wrap when gliding between midnights; Canvas sharpness at device pixel ratios; text under 14 px on small maps; labels over bodies; continuous motion under Reduced motion; and the first-view budget (the chart is needed in act 1).

- **Projection.** Azimuthal equidistant, centred on the north ecliptic pole: radius ∝ (90° − latitude), the ecliptic a circle at 90/130 of the edge, the edge at latitude −40° (`limits.lat_min_deg`). Longitude 0° at the left, increasing counter-clockwise, as the wheel did: this is the sky seen from inside, looking up at the pole, so constellations are not mirrored and every earlier position stays where it was.
- **Layers.** Canvas (decorative, `aria-hidden`): constellation lines as one-device-pixel hairlines (`--c-sky-line`), stars brightest first, radius and alpha from the magnitude, a faint tint from B−V (cool < 0, warm 0.60–1.19, red ≥ 1.20). SVG: the plate edge; the ecliptic as a gold graduated circle (ticks every 10°, longer every 30°); on maps ≥ 420 px the degree every 30°, the sign names tangent to the ring and the rank-1 constellation names in small caps (kept out of the ring's label band, clear of each other, and hidden when a body is near); the Sun (warm disc, glow, and an ellipse of about 15° that dims the stars under it); the Moon with its exported phase angle, lit side turned toward the Sun's place on the map; the planets as glyphs on a dark ground with a dot at the exact place, a leader when a glyph steps aside, and the ℞ mark from the exported retro flag. Highlighted (event) bodies are gold. Maps under 90 px draw planets as dots.
- **Motion.** `data/sky-frames.ts` blends two exported midnights linearly (longitude and phase angle the short way round 360°, latitude plainly); nothing else is computed. Act 1 starts at the visitor's day and advances one day per `--d-sky-day` while motion is on, the Stage is on screen and the visitor has not pressed "Pause the moving sky"; the readout shows the day. Act 2's side map follows the playhead's day and glides over `--d-sky-tween` (0 ms in Reduced motion). Reduced motion: act 1 stays on the chosen day and jumps only when it changes.
- **Latitudes.** `sky/chart.json` carries them for 2020–2023 only (owner rule). On other days the planets are drawn on the ecliptic and the caption says so ("planets drawn on the Sun's path"). The Sun is always on the ecliptic (its definition).
- **Accessibility.** The map's SVG is `role="img"` with a title naming the day, the Moon's exported phase name, the bodies and the retrograde ones, led by the event's exported `label_text` on an event day; the title changes once per day, not per frame. The body list stays the text equivalent of the chosen day.
- **Budgets.** `sky/chart.json` 91 KB raw / 19 KB gzip (first export 74 160 B / 14 894 B + 25 %); `sky/LICENSE-d3-celestial.txt` 2 / 1 KB. The chart counts in the first-view data.
- **Licence.** The d3-celestial BSD-3-Clause text is copied into the data as `sky/LICENSE-d3-celestial.txt` (manifest schema `astral-autopsy/licence-text`, never parsed as JSON), reproduced in the closing's "Sources and licences" expand and in `web/ASSETS.md`; a unit test checks the closing's copy word for word.

## Act 5 line-up and narrator docking (design fix, owner review 2026-12)

Owner: the certificate cards "look scattered", and the narrator's caption box covered a card.

What makes it hard: positions on a shared axis must come from exported numbers only (no quantile in the browser); one axis must hold 12 tests whose bands differ; the row must read "inside the crowd" without words while screen readers still get the numbers; the panel must behave like the trace panel (non-modal, heading focus, Escape, focus return) and never coexist with it; on phones a fixed bottom bar sits exactly where the active Step card is, under the sticky Stage.

- **Line-up (`components/lineup.ts`).** One section `#lineup` replaces the Astrologer and Machine certificate grids: a legend line, then a group label and a list per oracle (ids `cert-astrologer-title`, `cert-machine-title` kept for links), one `<button>` per in-family certificate in Family order. Each row: rule name and coin; an SVG strip with tick gridlines (zero dashed), Chance's band `chance_band.q05..q95` (`--c-plate-cloud`), a median tick at `q50`, and the dot at `dev_sharpe_value` (gold, verdigris for the Machine). X positions are percentages of `lineup_axis.min..max` (export R28); tick labels are `ticks_display`. A visually hidden sentence after the visible label gives the numbers as Display strings. Below: the axis label (`label_text`), "Choose a row to read its certificate.", and "The details" with both oracle summaries, the quantile method and a table of the same numbers (score, 5th, median, 95th, raw p, Holm p). Without a valid `lineup_axis` the old grids are drawn. `checkBand` (guards.ts) draws no band unless the three quantiles and the dot are finite, ordered and have Display strings.
- **Certificate panel.** `#cert-panel`, an `aside` labelled by the certificate's heading (an `h2`, `tabindex=-1`, focused on open). Side sheet below the header at ≥ 960 px (`--trace-w`), bottom sheet below (at most `--trace-max-h`, never above the header). Content: `renderCertificate(c, {linesOutside: true})`, so raw p, Holm p and the detection limit are on the plate and "The details" stays. The row is `aria-expanded`/`aria-controls`; choosing it again, Escape or Close closes the panel and returns focus to the row. `components/panels.ts` keeps one panel open: opening the trace panel closes this one and vice versa. The slide-in runs only with `data-motion="full"`.
- **Descriptive spot certificates** stay as cards in their collapsed group.
- **Narrator.** At ≥ 960 px unchanged (docked in the header row). Below 960 px the bar is a second header row: `--header-h` becomes `--header-row-h + --narrator-row-h` while `data-narrator="on"`, so the sticky header, the sticky Stage (`top: var(--header-h)`), anchors and panels all start below it; the caption is clamped to two lines (as on desktop). `shoot.mjs`'s sound pass scrolls to every act and Step, line-up rows and an open panel, and fails if the bar lies outside the header or intersects the visible part of any `.step`, plate, certificate, line-up, panel or `.stage`.
- **Tests.** `tests/unit/lineup.test.ts` (band and axis guards, row order and content, axis percentages, row → panel → focus return with a small fake DOM in `tests/unit/fake-dom.ts`); `axe-scan.mjs` also scans with the panel open.

## Act 6, "The Vigil" (Req 29; vigil Requirements 13–16; Vigil track run 4)

What makes it hard: two states from one page (before go-live now, live later) chosen only by data; the live files are rewritten daily by `live-update`, outside the export's build and manifest; no sentence may suggest a leader; the detection numbers span 10 to a million days, so a linear chart shows nothing; the Provisional tail must be visibly different from Final days; sky positions for a day outside `sky/<year>.json` must still be looked up, not computed.

- **Layout.** A flow act (no sticky Stage): header, a fixture stamp (hidden unless a loaded live file says `fixture: true`), three cards `.vigil-card[data-step]`, each with one or two plain sentences and one `details.more`. JavaScript (`src/acts/vigil.ts`, data layer `src/data/vigil.ts`) runs when the act comes within a viewport.
- **Before go-live (real data now).** The export writes `live/index.json` (schema `astral-autopsy/live-index`: `status: "not_started"`, `text`, `players_text`, `files: [{path: "detection.json", sha256, size}]`, disclaimer) and `live/detection.json` (schema `astral-autopsy/live-detection`: `status`, `power_z`, `sigma` per coin with Display strings, `formula_text`, `few_weeks_text`, `few_weeks` per coin (the limit after 28 active days), `axis` (`scale: "log10"`, `min`, `max`, `ticks`, `ticks_display`, `label_text`, `markers` "four weeks" and "one year"), `rules` in file order with `claim` and per-coin `n_star`, `years_active`, `years_calendar`, their Display strings and `label_text`, or `claim: null` with the no-claim text, and `machine_text`). Both are in the main manifest and carry the build's `build_id`. The chart: per rule and coin, the name, an SVG track (grid, markers, bar at `log10(n*)` on the axis; a Rendering operation) and the exported `label_text` as HTML; tick and marker labels are HTML positioned through a CSS custom property set by the CSSOM. A table view repeats the numbers.
- **Live (after go-live).** `live-update` writes the Vigil's files (vigil design, "Live exports"): `index.json` (schema `live-index`, files by sha256), `<SYMBOL>.json`, `tomorrow.json`, `detection.json`, `ledger/<SYMBOL>.jsonl`. The act reads `index.json` with `no-cache` and the rest by hash. Equity: SVG lines in a fixed account order, split at the last Final day (`splitProvisional`), the tail dashed (`--dash-insample`) with an HTML label; colours gold (Astrologer), verdigris (Machine), bruise (the rule's twin), muted (the Machine's twin), reference grey; legend with the exported `latest` display. Tomorrow: the small sky map fed by `tomorrow.sky`, which must use act 1's integers (`sign`, `deg10`, `retro` per body, `moon_phase_deg`, `moon_phase_name` index); the decisions with their exported texts. Detection: the selected rule account's `mde_pct` line and its `current.text`. Ledger: tips, entry counts and links.
- **Hand-over at go-live (owner step, not automated).** At go-live the export must stop writing `live/` and the manifest must stop listing it (otherwise `verify-manifest` and the budgets would fail on the Vigil's files, and the two writers would overwrite each other). `verify-manifest.mjs` and `check-budgets.mjs` then need a `live/` exemption with the live budgets (vigil Req 13.5: under 1 MB in total, each ledger under 1 MB; the Vigil measured 202 KB for 120 days with a stub sky). The Vigil's `index.json` has no `status` field today; the Site treats a `live-index` document as live.
- **Budgets.** `live/index.json` 2 KB raw / 1 KB gzip, `live/detection.json` 8 / 3 KB (first real export 1 148 / 726 B and 6 179 / 2 032 B, plus 25 %, rounded up).
- **Fixtures.** `make-fixtures.mjs` writes the not-started pair into `tests/fixtures/data/live/` (in the fixture manifest) and the synthetic live set into `tests/fixtures/live-on/` (dates after 2026-11-01, a Provisional tail of 14 days, a pending Machine decision on ETHUSDT, a 3x liquidation on BTCUSDT, a twin with its coin message), every file stamped. The dev server shows them with `?vigil-fixture`; `shoot.mjs` shoots that view as `vigil-live-*.png`.
- **Checks.** `check-static.mjs` scans the `#vigil` section and `src/acts/vigil.ts` for the Vigil's forbidden words; `tests/unit/vigil.test.ts` covers the state choice, the real site's not-started state, the hash-keyed URL, bar order and labels, the log mapping, the split, the fixed account order, the pending decision and the coin, the whole live render, and the words in every act-6 data string.
- **Narration.** None yet; `narration/` is the owner's.
