# Decisions taken in the web round (2026-12-01)

Taken by the orchestrator (Claude Code) under the owner's rule: technical and statistical defaults that have a
reasoned proposal and no result seen yet are decided without asking, recorded, and listed in the report. None of
these changes a pre-registered rule, the Holm family, the statistical constants or the test-period seal.

Decisions handed down at the start of the round (owner-approved, listed here for completeness): Vite + plain
TypeScript + D3 modules + Canvas, self-hosted OFL fonts, Caravaggio palette; `web/data` committed, CI computes
nothing; act-1 snapshots daily at 00:00 UTC; eclipse window ±72 h; funding assigned to day D; futures priced from
spot candles; axe in tests only.

| # | Decision | Reason | Where |
|---|---|---|---|
| 1 | Over-budget data files get budgets of measured size + 25 % (manifest 17 / 6 KB, Chance files 142 / 55 KB raw / gzip); no content trimmed. | The app budgets were estimates; the measured files are small (all data 2.6 MB raw, 0.48 MB gzip), and trimming would change what the site shows. | export requirements "Decisions", app design budget table, `export.BUDGETS`, `check-budgets.mjs` |
| 2 | Death certificates for `dev_fail` tests are published now, with the test-period block sealed. | Under the pre-registered rule a test that fails the development stage can never be alive; the run order asked for act 5 with certificates. | export requirements "Decisions" |
| 3 | The rule sources are shown verbatim from `docs/astrologer-sources.md`. | It is this project's own table, already attributed. | export requirements "Decisions" |
| 4 | "Constant leverage cannot change Sharpe" softened to "leverage changes risk, not skill; verdicts use 1x". | The sentence is false for the fixed-units engine (consistency review M1, night-report Q13). | `.kiro/steering/product.md`, `docs/BRIEF.md` |
| 5 | Vite 7.3.8 instead of Vite 8 (Kiro's proposal, accepted). | Vite 8 depends on lightningcss (MPL-2.0), outside the allowed runtime/build licences. | `web/DECISIONS.md` |
| 6 | d3-selection and d3-axis not installed; axes hand-drawn (Kiro's proposal, accepted). | d3-selection brings an `innerHTML` assignment into the bundle, which the static check forbids. | `web/DECISIONS.md` |
| 7 | `playwright-core` 1.65.1 (Apache-2.0) as a devDependency, driving the system Chromium (no browser download). | The orchestrator and Kiro must see the site at 1440 and 375 px; the built-in browser pane was hidden and does not run scroll observers. | `web/scripts/shoot.mjs` |
| 8 | `axe-core` 4.14.0 (MPL-2.0) installed as a test-only devDependency; the scan browser bypasses CSP to inject it, the site's CSP is unchanged. | Owner allowed axe in tests; the site's CSP correctly blocks inline scripts. | `web/scripts/axe-scan.mjs` |
| 9 | Chance cloud curve alpha 0.14 (design said 0.10). | At 0.10 the cloud was invisible on real data; at 0.24 it hid the rule's curve. | app design colour tokens, `tokens.css` |
| 10 | Rule display names come from a fixed table in `export.py` keyed by rule id, not from the YAML. | Headings broke the ids at hyphens; `rules/astrologer.yaml` must not change. | `export.RULE_NAMES` |
| 11 | Act 4's y axis is taken from the cloud and the rule only; the liquidated futures buy-and-hold leaves the axis with a blood-red note naming its liquidation day. | The liquidated reference stretched the axis to near zero and flattened the figure the act is about. | `web/src/acts/chance.ts` |
| 12 | Source Serif 4 without the optical-size axis. | With the `opsz` file the fonts exceed the 160 KB budget. | `web/DECISIONS.md` |
