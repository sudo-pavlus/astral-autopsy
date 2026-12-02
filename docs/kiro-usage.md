# How we used Kiro

A running log for the hackathon write-up. Claude Code (the orchestrator) wrote the prompts, reviewed every result and
committed; Kiro wrote the specs and the code. Kiro ran headless:

```
kiro-cli chat --v3 --no-interactive --trust-workspace --agent lab-builder --model claude-opus-5.5 "<prompt>"
```

## Kiro features used

| Feature | Where | What it did for us |
|---|---|---|
| **Specs** (requirements in EARS, design, tasks) | `.kiro/specs/*` | One spec per module: sky-events, market, rules, paper-engine, report, machine, app, export. Every design starts with "What makes this hard"; every requirements file ends with open questions for the owner. Implementation runs worked through `tasks.md` in order, tests green after each task. |
| **Steering** | `.kiro/steering/` (product, tech, structure, working-style) | Loaded into every run through the agent's `resources`. Carries the non-negotiables: sealed test period, paper trading only, pre-registered rules, honest tone. |
| **Custom agent** with V3 `permissions.rules` | `.kiro/agents/lab-builder.json` | Narrow capabilities: writes only to code/spec/test/web paths, never to `rules/`, `.kiro/steering/`, `.kiro/agents/`, `results/` or `.git/`; shell limited to `uv`, `pytest`, the package CLI, read-only git and (round 2) `npm --prefix web`; `curl`, `wget`, `sudo`, `git commit/push/reset/checkout`, `npx` and `npm publish` denied. A probe run confirmed the denials before any real work. |
| **CLI headless** (`--no-interactive`) | every run | Lets an orchestrator drive Kiro, run independent specs in parallel on disjoint files, and keep a log per run. |
| **Hooks** | not used | `.kiro/hooks/` writes needed an interactive approval in headless mode; a pytest-on-save hook is left for the owner to add in the IDE (the fast `-m "not slow"` subset exists for it). |

## Round 1 (night of 2026-12-01): the Python lab

15 invocations (1 permission probe + 14 real), about 530 credits (summed from the Kiro session files). Result: sky, market, rules, engine, report and CLI,
659 tests; machine and app specs. Details in `docs/NIGHT-REPORT.md` (Turkish).

What Kiro got wrong, and how it was caught:

- **Dates from memory.** Designs quoted a Mars–Saturn square on 2021-01-23 (it was 2021-01-13), plus two other
  remembered dates. Caught by Kiro's own brute-force scan in the tests, which the task asked for.
- **Ephemeris edge.** An eclipse search crashed at the 1899 edge of de421; the coverage margin went to 7 days.
- **Hand-worked example.** The engine design's worked example D was wrong; the reference-loop test (a second, slow
  implementation) caught it, along with a post-liquidation ledger bug.
- **Sharpe of a constant series.** Division by a zero standard deviation; caught by a Hypothesis property.
- **An over-broad claim in the steering.** "Constant leverage cannot change Sharpe" is false for a fixed-units
  engine; Kiro's engine design flagged it, and the sentence was softened in round 2.

## Round 2 (2026-12-01, afternoon): export and the web theatre

Budget: at most 25 invocations / about 700 credits. Agent change: `web/**` writable, `npm --prefix web …` allowed,
`npx` and `npm publish` denied.

| # | Run | Kiro feature | Prompt gist | What Kiro got wrong / how it was caught |
|---|---|---|---|---|
| r01 | export spec | Spec (requirements, design, tasks), steering | Mirror the app spec's data contract; reuse the report's seeded nulls so the Chance cloud is a sample of the same null; a reference gate against the committed dev report; sealed test blocks; decisions already taken listed so Kiro does not reopen them. | Kiro could not edit the app spec (out of its ownership in that run), so it recorded the "futures buy-and-hold caveat everywhere" request in its own design instead. It flagged that three file types would exceed the app budgets and asked rather than trimming content; decided under the owner's rule (measured + 25 %). Astronomy reference dates in the design are from memory; the tasks make confirming them a precondition. |
| r02 | web scaffold + act 1 (parallel with r01) | Custom agent (new `web/**` and `npm --prefix web` permissions), spec (app design as binding), steering | Approved stack; fonts as @fontsource npm packages so nothing is fetched from Google; check scripts (contrast recomputed from the design table, budgets, static scan); seeded fixtures; act 1 complete. | Kiro could not see the page and said so, listing what it was least sure of. Its own checks found the design's contrast estimate for the light composite was off (8.86, not 7.6) and that Vite 8 pulls an MPL-2.0 dependency (it pinned Vite 7). The orchestrator's screenshots (headless system Chromium) found six visual faults: a 75 px horizontal overflow at 375 px, a cropped wheel, a caption over the wheel, colliding y-axis labels, checkerboard sectors and a favicon 404; sent back in r04. |
| r03 | export implementation, 14 tasks | Spec tasks (test-first), custom agent | Work through `tasks.md`; the reference gate against the committed dev report must pass exactly or stop; apply the budget decision if a budget fails. | The first real export failed its own budget check (exit 7), as the spec predicted; Kiro applied the recorded decision instead of trimming content. It admitted that for five tasks it wrote the code before running the new tests, and that astronomy reference dates were from memory (it cross-checked them against Skyfield's almanac instead). It found that the web types expected an old schema name and that the web budget script still had the old budgets: a cross-session mismatch it could not fix inside its ownership, passed to the web run. Orchestrator check: certificate numbers equal `docs/dev-results.md`; 60 sealed `test` blocks; no test-period date outside the sky files and the period definitions. |
| r04 | acts 2–5, trace panel, method section, act-1 fixes | Spec (app + export designs), custom agent | Build the acts against fixtures aligned with the export design; look at screenshots with a script that drives the system Chromium; fix six act-1 findings. | **Kiro gave up on its shell.** Its first five commands were `ls`, `pwd` and `cd … && …` chains, outside the agent's allow list; each was refused in headless mode, and Kiro concluded that every shell call would fail. It never tried the allowed `npm --prefix web …` commands, so nothing was built, tested or screenshotted; it said so plainly. The orchestrator ran the checks: unit tests passed, one TypeScript error (a null passed to `replaceChildren`, fixed by hand), the web budget script still had the old budgets. Screenshots on real data found 14 layout faults (garbled lane labels, trade markers burying the price, axis labels on the lines, an invisible Chance cloud squashed by the liquidated reference, chart-like histogram, mobile cards covering the stage, overflow). The next prompt lists the exact allowed command shapes. |
| r05 | fix 14 screenshot findings + 2 export text changes | Custom agent (allowed command shapes spelled out), spec | Each finding numbered with the screenshot it came from; export: rule display names from a fixed table, no repeated rank sentence. | With the allowed commands spelled out, Kiro used its shell (0 refusals), took and read its own screenshots, and extended the screenshot script to name overflowing elements. It found a third source of the wrong Ⓢ glyph (an export method text) on its own. Its fix for the Chance cloud made the cloud visible but left the rule's own curve invisible, which it did not notice; caught in the orchestrator's second review (r06). It also flagged a design-token drift it had introduced (cloud alpha 0.24 vs 0.10 in the design). |
| r06 | three targeted fixes | Custom agent | The rule's curve invisible in act 4, an off-centre disc behind the wheel, a cramped phone equity pane. | Kiro found real causes rather than patching symptoms: a CSS rule hid the curve on the act's first step; the wheel's rotation origin `50% 50%` meant the corner (500, 500) in a −500..500 viewBox, so the turning ring swung off the fixed plate. Verified by the orchestrator's screenshots. |
| r07 | menu spec (act 5b) | Spec | 480 descriptive combinations, never in the Holm family; the browsing multiple-testing caveat; séance templates; budgets. | The prompt did not repeat the allowed command shapes, so Kiro again tried unlisted commands and worked from file reads only (fine for a spec). It stated which assumptions about `sky.py` it could not check and that reference dates were from memory. It planned a new `rules/menu.yaml` that its own permissions forbid it to write; left for the owner with the open questions. |

After the round the orchestrator ran an axe-core scan (WCAG 2.1 A/AA) at 1440 and 375 px: one finding (option
labels whose accessible name did not contain the visible text), fixed by hand; now 0 violations.

**Round 2 totals:** 7 Kiro invocations, about 579 credits (summed from the session files: r01 49, r02 97, r03 154,
r04 147, r05 92, r06 17, r07 21), inside the budget of 25 invocations / about 700 credits.

### Lessons

- **Spell out the allowed command shapes in every prompt.** In headless mode a refused command looks like a broken
  shell; twice Kiro stopped trying after a few refusals of commands that were never allowed (`ls`, `pwd`, chains).
  When the prompt listed the exact shapes, Kiro used them all and checked its own work.
- **Kiro should see what it builds.** A screenshot script it may run turned "I could not see the page" into fixes
  it verified itself. Its blind run (r04) produced 14 layout faults; the runs with screenshots fixed them.
- **Reviews still find what Kiro does not.** Kiro reported r05's Chance cloud as fixed while the rule's own curve was
  invisible; only an independent look caught it.
- **Cross-session contracts need a single owner.** The export and web runs ran in parallel on disjoint files; the
  mismatches between them (schema names, budgets) surfaced in the export run's report and were routed to the next
  web run.

## Round 3: design (2026-12-02)

Requested by the owner after viewing the site locally: a cosmic purple-blue theme, less text with expands, a short
animated explainer per method, a live sky map instead of the zodiac wheel, and sound. Budget: at most 12 Kiro
invocations / about 700 credits. Same agent (`lab-builder`), same allowed command shapes spelled out in every prompt.
The star and constellation data were downloaded by the orchestrator (Kiro has no network commands) and committed
with source, licence and checksums (`data/catalogue/d3-celestial/SOURCE.md`).

| # | Run | Kiro feature | Prompt gist | What Kiro got wrong / how it was caught |
|---|---|---|---|---|
| s01 | cosmic night palette | Custom agent, spec (app design visual system), BRIEF | Indigo/violet night, cool pale text, keep gold for the Astrologer and blood red for verdicts; CSS-only nebula and starfield; redo the contrast table; avoid stock astrology-app gloss. | The dev server was down during the run (the orchestrator's server had been stopped by the app overnight), so Kiro could not shoot or run axe; it said so plainly instead of claiming the look was right. It found on its own that a layered case (candle light over both nebula peaks) failed for the old blood red and lightened it, and that the page vignette had never been visible. It kept the gold unchanged and the grain warm, and flagged both as risks. The orchestrator's screenshots confirmed them: the gold read dusty pink on violet, the grain made certificates look mottled brown, and the CSS starfield tiled as a visible grid; sent to s02. |
| s02 | less text + theme fixes + two export texts | Custom agent, spec (app requirements/design), export | One or two plain sentences per section, everything else behind a styled `<details class="more">`; certificates reduced to cause, Sharpe against Chance and one line; act-5 headline says the smallest raw p; T1–T4 theme fixes from the s01 review. | With the server back, Kiro shot and read its own screenshots and caught its first starfield attempt still drawing a row of dots; it fixed it with 24 wide layers. It added a unit test that caps visible Step text at 45 words and one expand per Step. It said plainly that it could not open an expand in a browser (the screenshot script cannot click) and that act 2's scroll-driven playhead shifts a little when an expand opens. It chose not to repeat the Sharpe numbers in the certificate's short line and said so. The orchestrator opened expands by keyboard and click at 1440 and 375 (no scroll jump). |
| s03 | four method plates | Custom agent, spec (export Requirement 19), export | One small animated, data-driven plate per method: the Astrologer's window, one Chance slide, the Holm walk, the detection limit; new export fields `family.holm_steps` and `holm_bar_sharpe`; plays once in view, "Play again", final state in Reduced motion. | Kiro checked the brief against the data and corrected it: the pre-registered New Moon rule goes LONG at the last-quarter Moon and SHORT at the first quarter (the half-cycle around each New/Full Moon), not at the New and Full Moons the prompt described; the plate draws the real windows. It used the report's strict Holm rule (12 × p < 0.05) rather than the prompt's `≤`, and made the build fail if the exported staircase ever disagrees with the report. It extended the screenshot script to shoot each plate in its final and its Reduced-motion state. It reported that plate text on phones is 13–14 px, just under the 14 px minimum, and that it only looked at the default rule's month. |
| s04 | clarity pass + narration script | Custom agent, export templates, spec | Owner: "it says the rule, but what is that?". Plain one-line chart titles, every line named for what it is, plain axis units, jargon explained on first use with the precise term in the expand; verdict templates changed in the export; the narration script for seven sections (no numbers, act 5 true whatever the sealed years hold). | Kiro listed every changed string (old → new) and kept the run files byte-identical (the reference gate passed). It extended the screenshot script to measure plate text size and to flag a plate under the sticky chart, and moved the phone plates out from under it. It noticed it had rebuilt the data with the parallel Machine run's uncommitted `report.py` in the tree and said so. It questioned the liquidated futures buy-and-hold (a known funding drain on a fixed-units position, not a bug). Left for the next run: the "Betting up/down" lane labels cover the first weeks, and the rule's direct label sits on its own line (orchestrator's screenshots). |
| s05 | sound + narrator playback + two label fixes | Custom agent, spec (app "Sound" section and requirement) | Web Audio drone and sparse cues (toll, chime, thud, shimmer), off by default, header toggle, remembered per viewer; the pre-rendered narration plays once per act with Skip/Replay, synced captions and the drone ducked; lane and line labels moved off the data. | Kiro said plainly it cannot hear: balance, clicks and loudness are unverified. It added a sound-on pass to the screenshot script (clicks the toggle, checks the narrator bar never covers a Stage in place, follows the hand-over from act I to act II), and narrowed the static check's storage ban to exactly one use in one file instead of removing it. It reported a 13.8 px plate label at 360 px and the narrator bar briefly passing over text while scrolling on desktop. |

### Machine track (parallel, separate budget: at most 10 invocations / about 600 credits)

Pre-registration committed by the orchestrator first (`docs/preregistration-2026-12-02-machine.md`, ff5c406), before
any Machine, Book or prophecy number existed. The two tracks ran at the same time on disjoint files: the design runs
owned `web/`, `export.py` and `sky.py`; the Machine runs owned `machine.py`, `book.py`, `report.py`, `cli.py` and their
tests. Every prompt names the other run's files as off limits.

| # | Run | Kiro feature | Prompt gist | What Kiro got wrong / how it was caught |
|---|---|---|---|---|
| m01 | machine module | Spec (requirements + design, test-first), custom agent | Implement the spec on synthetic data; measure one fit and one null draw before any full null; calibration test; no real-data result. | It measured first (fit 2.2 ms, one null draw 60–67 ms, under the 150 ms limit) and noticed pandas 3's string dtype would break the Signal frames. Its calibration run hit an intermittent leaf mismatch that did not reproduce under 202k direct fits; it spent the rest of the run hunting it and hit the 80-minute limit without writing `tasks.md`. The orchestrator ran the suites (165 passed) and committed the partial work as such. |
| m02 | determinism + docs | Spec (tasks, design) | Root-cause the mismatch first ("a Machine that is not exactly reproducible cannot be pre-registered"), fix the cause, never loosen a check; then calibration and docs. | Kiro could not reproduce it and said so instead of claiming a fix. It ruled out float precision (max gap 1.7e-15 vs a 1e-12 check), seed drift and shared state, and added a guard that names the failure if it returns plus a stress test. Calibration: 0.025 false positives with no effect (bound 0.02–0.09). Left open in the report. |
| s06 | live sky map (export + web) | Spec (export Requirement 20, app "Sky map"), custom agent | Planisphere around the north ecliptic pole from the vendored d3-celestial catalogue (BSD-3), stars and constellation lines converted to the ecliptic of date in Python with Skyfield, daily Moon/planet latitudes for 2020–2023, interpolated in the browser between days; replaces the zodiac wheel in act 1, act 2's side panel and the trace panel. | Kiro checked the frame against independent references (Regulus +0.46°, Spica −2.05°, Polaris +66.10°, the Moon within 0.6° of the ecliptic at the 2021-05-26 eclipse) and kept the catalogue out of `build_id` so no other data file changed. It reported an intermittent build failure in the existing report path (two of its first three builds, different checks each time, nothing written) that it could not explain, the same pattern as the Machine run's mismatch; the orchestrator re-ran the build repeatedly to check (see the design report). It could not delete the now unused `wheel.ts` (no shell delete); the orchestrator removed it. |
