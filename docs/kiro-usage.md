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
| m03 | the Book and the prophecy test (code only) | Spec (pre-registration sections B and C as binding text), custom agent | Implement exactly what was pre-registered, test-first with hand-computed cases; write the CLI step but run nothing on real data; list every interpretation. | Kiro listed eleven interpretations it had to make (Moon-phase cell formula, learning window edge, prophecy account start) and wrote them into the design before any number existed. It made every Book function refuse a day from 2024 on. It said the 2020 reference dates in its ephemeris test were from memory, cross-checked only against de421. |
| m04 | the real development-period run | Custom agent, CLI | Run machine-dev, complete the m = 12 Holm with a new report file (the old one untouched, the Astrologer's raw p identical), update the dev results, give a spot-check recipe. | Runtime 272 s (budget 12 min). It found and reported, without changing anything, that the prophecy null has only 671 admissible shifts for a 730-day series (the report's exhaustive rule), not the pre-registered 1000; and that the BTC in-sample curve does not "shoot up" as act 3's story assumed. It noted ETH's prophecy was LONG on every day. The orchestrator recomputed p from the stored null list (713/1001) and bracketed the Sharpe by hand (−0.31 without costs, about −0.58 with flat per-unit costs and funding; engine −0.44). |
| s07 | final polish | Custom agent | Act 2's sky map as a real side panel, degree labels off the bodies, the narrator bar off text and charts, dead wheel code removed, the trace panel's map looked at. | Kiro extended the screenshot script to play act 2, click a trade and shoot the open trace panel, and found a phone layout fault there (long cost labels squeezed values to one letter per line) that no earlier shot showed. It could not delete files, so a throwaway search test became a real guard against the wheel's styles coming back; the orchestrator renamed it. It ran out of time before updating the narrator's position in the app design; the orchestrator did. |
| m05 | Machine export to `web/data` | Spec (export), custom agent | Machine certificates, complete family, Machine runs and Chance under the Astrologer's schemas, `machine/act3.json` (horoscope, Books with a separate reveal, prophecy, timeline), reference gate switched to the 2026-12-02 report; acts 4–5 kept correct. | The export regenerates the first 100 null draws and the walk-forward trees through the machine module and refuses to publish unless they equal the stored results. Kiro rewrote the wrap-around Moon ranges in plain words, kept the real Book's slot out of the Books themselves, and found that a results path containing "2026-12-02" trips the test-period date guard, so it recorded only the file's hash. It said it never saw act 4's Machine step rendered; the orchestrator's targeted screenshot showed that step still draws the Astrologer's histogram (sent to the next run). |
| m06 | act 3 on the site + the act-4 Machine step | Spec (app Requirement 27, act-3 design), custom agent | "The Machine writes a new astrology": the final tree's rules in plain words, the three Books with "Which one is real?" and a reveal read only after a pick, the walk-forward money against the dashed in-sample line, the prophecy against Chance, the closing statement; the act-4 Machine step shows the Machine's own histogram. | Kiro renamed "The prophecy breaks" to "Does the prophecy hold?" because a fixed title must not assume a result. Its screenshot script clicks a Book and checks the reveal, and checks the act-4 switch both ways. It hit the 60-minute limit before seeing four act-3 Steps on a phone and left a data-peek test it could not delete (renamed by the orchestrator to a real-data guard); the orchestrator's shots at 375 show them readable. Total Machine track: 6 invocations, about 424 credits. |

**Round 3 totals:** design 7 invocations / about 757 credits (budget 15 / 900); Machine 6 / about 424 (10 / 600);
Vigil 1 / about 36 (6 / 400); together 14 invocations, about 1217 credits (ceiling about 2400).

### After the pause (2026-12-02, from 10:48)

The orchestrator's scratchpad (Kiro runner scripts and logs) was wiped while the laptop was away, so the first two
launches after the pause silently never started; caught after 40 minutes by the missing logs, the scripts were
recreated and both runs relaunched. No credits were spent by the failed launches. The design track may borrow the
Machine track's unused credits (owner, via the main session).

| # | Run | Kiro feature | Prompt gist | What Kiro got wrong / how it was caught |
|---|---|---|---|---|
| d01 | act-5 line-up + narrator box | Spec (app, export), custom agent | Replace the scattered certificate cards with one line-up chart (12 rows, Chance band 5–95 % with median tick, gold/verdigris dot, row → side panel/bottom sheet with the certificate, focus returns); the narrator box must never cover content, with a failing screenshot check. | Kiro put the band quantiles in the export (numpy linear, tested against the stored nulls) instead of the browser, and added a guard that falls back to the card grid if the data is invalid. It made opening the certificate panel close the trace panel so only one is open. It extended the screenshot check to 33 scroll positions per width and the axe scan to the open panel. It said its row → panel unit test uses a hand-written DOM stand-in (no browser library without approval) and that the same flow passes in real Chromium. |
| v02 | Vigil core, tasks 0–8 | Spec (tasks, test-first), custom agent | Reuse market.py's download functions (no steering change), no unseal anywhere, stub the pre-live loader. | Kiro found the prompt's premise false: market.py has no downloader (the lab's data came by scp) and its own test forbids any URL in it, so it reverted its helpers and shipped `fetch` with an injected transport only; a real downloader needs the owner's steering approval. Its tamper property test found a gap in the plain hash chain (deleting the last entries leaves a valid shorter chain) and it added a tip check against the published index. The engine prefix-stability gate passed. |
| v03 | Vigil tasks 9–14 | Spec (tasks, test-first), custom agent | Machine monthly models, settlement with a provisional tail, replay, detection limit, exports (code only), the `live-update` CLI with its gates and the tip check, the secret scan; still no downloader and no unseal. | Kiro recomputed the design's rounded example values exactly (591,619 and 262,417 days) and pinned those. Because the gated CLI always stops at the pre-live stub, its end-to-end test runs the steps after the gates; it said so. Replay of a synthetic 120-day ledger: 1.6 s. The orchestrator checked that no `unseal_test=True` exists anywhere in `src/`. |
| v04 | act 6 on the site | Spec (app R29, export), custom agent | Before go-live: the players, Chance's twins and the days needed for the claimed effects (from development-period spreads); the live view built against stamped fixtures, dev-only. | The run was cut by a laptop suspend near its end (SIGTERM) and its log was lost with the scratchpad, so the orchestrator treated the output as unverified and re-ran every acceptance check: web 201 tests, build and check clean, export and Vigil 197 tests, axe 0 (also with the panel open), screenshots clean, a fresh build byte-identical to `web/data`, no test-period date and no winner language in `web/data/live/`, the fixture view reachable only on the dev server. Tasks 15–16 were marked done by Kiro and matched the result. |

**Totals after the pause:** design 8 invocations / about 834 credits (borrowing from the Machine's unused credits, as
the owner allowed); Machine 6 / about 424; Vigil 4 / about 246; together 18 invocations, about 1504 credits
(ceiling about 2400).

### Final-run round (2026-12-02 evening; budget 6 invocations / about 500 credits)

The orchestrator wrote the GitHub Pages workflow itself (Kiro's agent cannot write `.github/`): every action
pinned to a full commit SHA (actions/setup-node v7.1.0 rather than v7.2.0, released the same day), contents read for
the build, pages and id-token write for the deploy job only, no secrets, `ASTRAL_REQUIRE_DATA=1`. The build was
served under `/astral-autopsy/` and the screenshot script ran against it: no 404, every data, live and narration
request under the subpath (`docs/screenshots/design/08-pages-subpath-*.jpg`). The act-6 narration was rendered by
the orchestrator in the chosen voice (bm_george, candle); `render.py --only` now keeps the other sections.

| # | Run | Kiro feature | Prompt gist | What Kiro got wrong / how it was caught |
|---|---|---|---|---|
| k02 | the final evaluation command, built and never run | Spec (report Requirement 12.4–12.6, machine A3, vigil record), custom agent | `final` refuses without the full owner flag, with an existing final file, with a dirty tree or changed rules; one function with `unseal_test=True`; only the pinned statistics; writes the results and a record with its sha256; tests on synthetic data only. | Kiro turned off argparse's prefix matching so an abbreviated owner flag is refused, and added a drift guard: the continued Machine walk-forward must reproduce the committed development codes or the run stops. It edited the Vigil's seal test to exempt `final.py` and said so; the round-1 market test that forbade the opt-in anywhere then failed in the orchestrator's full run, and the orchestrator narrowed it to exactly `final.py`'s two loader calls (report Requirement 12.4 anticipated this one exception). |
| k03 | final hardening + the export's pickup | Spec (report final section), custom agent | Market-file checksums in the record, an Astrologer drift guard, 2x/3x test-period equity as display only, the export fills the sealed blocks from a checked final file and stays byte-identical without one. | Kiro chose the guard's source honestly (the published run files, because no `results/` file holds daily positions) and said the evaluated-state size budget is an estimate to be reset from the first real export. It did not update the export spec, and the run/Chance charts do not yet draw test-period curves (the data is exported). The orchestrator re-checked: the build is byte-identical to `web/data`, `unseal_test=True` appears only in `final.py`, full suite 1032 passed, web 205 passed. |

**This round:** 2 invocations, about 106 credits. **All rounds since round 3 began:** design about 834, Machine
about 424, Vigil about 246, final round about 106: about 1610 credits in 20 invocations (ceiling about 2400).

### After the final evaluation (2026-12-02 night; budget 5 invocations / about 400 credits)

The owner ran `final` once (51ee252). The orchestrator rebuilt `web/data` from it (a52cbcb) and wrote
`docs/final-results.md`, the Vigil workflow (`.github/workflows/vigil.yml`, manual start only, schedule commented
out) and the Pages chaining (a push by the default token starts no other workflow).

| # | Run | Kiro feature | Prompt gist | What Kiro got wrong / how it was caught |
|---|---|---|---|---|
| f01 | the site after the final | Spec (app R30, export R22/R30), custom agent | Act 5 verdict line, test scores on the line-up, the three above-median cases as "descriptive, not significant", test-year panels in acts 2 and 4 without p, Holm or detection limit; sealed wording kept for data without a final. | Kiro found that three export tests still assumed sealed data and were failing since the orchestrator's data rebuild (a52cbcb, committed without rerunning the Python suite: the orchestrator's miss) and fixed them. It kept "significant" out of generated text by the export's own ban and put that heading in static copy. The orchestrator's review caught one dishonest label: the test-period run text said "unseen by every oracle … positions written down before testing, unchanged" for the Machine too, which retrained monthly; fixed to an oracle-specific sentence. |
| v05 | Vigil go-live preparation | Spec (vigil), custom agent | The pre-live loader as the second and last seal site, the HTTPS transport restricted to data.binance.vision and de421, the real sky adapters and Genesis, the monthly-funding provisional test, `docs/VIGIL-GO-LIVE.md`; no `rules/` edit, no go-live. | Kiro found a real gap: the runner has no source for the 2020–2026 history the Machine's walk-forward needs (it lives in the git-ignored cache), so the first online run would exit 2; it listed the two options instead of re-allowing monthly klines on its own. It fixed a cache bug outside the brief (a failed verification could delete an older valid file) and said so. It could not compute the rules sha256 or read σ with its commands; the orchestrator filled both from the committed report. |

**This round:** 2 invocations, about 136 credits. **Total since round 3 began:** about 1746 credits in 22 invocations
(ceiling about 2400).

### Houses redesign (2026-12-03; owner's decision; budget 6 invocations / about 500 credits)

The orchestrator copied the three README portraits into `web/public/houses/portraits/` and made placeholder
images and hotspots so the code could be built; the main session replaced them with the Gemini illustrations and
the real hotspot rectangles while the first run was working.

| # | Run | Kiro feature | Prompt gist | What Kiro got wrong / how it was caught |
|---|---|---|---|---|
| h01 | hub, routing, room shell, linear mode | Spec (app `houses.md`), custom agent | The current page stays the source and becomes the linear mode (`#/read`); houses mode shows the hub, a room shows only its act section in normal flow so stages, observers and panels keep working; zoom with View Transitions, Esc/back/hash routing, focus management, hotspot guard with a door-list fallback. | Kiro wrote down the hard parts before coding, and when the real hotspot file and a 1376×768 map replaced the placeholders mid-run it adapted the guard and layout to the new shape instead of forcing the old one. It gave the illustrations their own budget rather than breaking the first-view one, and said so. It listed what it had not seen: the zoom mid-flight, Safari/Firefox, the narrator still speaking on the hub after leaving a room, labels covering the buildings, a tight phone header. |
