# Cross-spec consistency review (integration pass)

Entertainment and educational project. **Not financial advice.** Paper trading only.

Scope: every spec under `.kiro/specs/` (sky-events, market, rules, paper-engine, report, machine, app), the code in
`src/astral_autopsy/`, `.kiro/steering/*.md` and `docs/BRIEF.md`. No `requirements.md` and no pre-registered setting
(`rules/astrologer.yaml`, the report's statistical constants, the machine's pre-registered settings) was changed by
this review. No result of any rule was computed; the end-to-end smoke test (`tests/test_pipeline.py`) checks
structure only.

Severity:

- **High**: blocks a correct verdict, or a pre-registered statement cannot be implemented as written.
- **Medium**: will cause rework or a wrong statement when the next module (machine, export, seance, app) is built,
  or the steering promises something the code does not do.
- **Low**: stale text, naming or pointers; no effect on results.

Summary: 32 findings, 2 High, 12 Medium, 18 Low. No plain code bug was found (see the end of this file).

## High

| # | Where | What | Recommended resolution |
|---|---|---|---|
| H1 | `report.DEFAULT_FAMILY` / `DEFAULT_FAMILY_PENDING_OWNER = True`; report Req 8.4 and open question 1; rules open question (b); machine design "The Machine in the Holm family"; app `verdicts.json` example | The Holm family is not confirmed. The specs offer different families: report proposes 12 (10 Astrologer futures + 2 Machine), rules lists 20 + 4 and "doubling to 48" with conviction, machine and app assume 12. `dev-report` exits with code 5 until the flag is flipped, so no development verdict can exist. | Owner picks one family (report option a, b or c) and whether conviction is a separate family (report open question 2). Commit the choice and `DEFAULT_FAMILY_PENDING_OWNER = False` in a separate change before any dev report runs. |
| H2 | product.md and BRIEF "Conviction sizing"; tech.md "Statistics"; rules open question (a); paper-engine open question "Conviction sizing"; machine Req 7.5 | The Astrologer strength mapping is stated as "fixed now", but strength 2 ("two events pointing the same way") and strength 3 ("an eclipse, a retrograde and a hard aspect in the same week") need the states of several rules, which "one rule per test, no voting" forbids. Within the five pre-registered rules most can never reach strength 2 or 3. The engine also has no day-to-day leverage (fixed units), and the report has no `strength_shuffle` null. | Owner decides the reading before any conviction result: (i) strength from within one rule only, (ii) a dedicated pre-registered "combo" rule, or (iii) drop the Astrologer conviction question. Then a `conviction` spec adds the engine resize fill and the strength-shuffle null. |

## Medium

| # | Where | What | Recommended resolution |
|---|---|---|---|
| M1 | product.md "Constant leverage cannot change Sharpe"; paper-engine design "Leverage and Sharpe" | Under the fixed-units engine, Sharpe at 2x/3x is close to but not equal to 1x, and liquidation truncates the series. The steering sentence is false for this engine. Verdicts use 1x, so no verdict is affected. | Owner rewords product.md (for example "leverage changes risk and can trigger liquidation; verdicts use 1x"). Site, README and seance copy must not repeat the sentence. |
| M2 | tech.md "Testing": "futures exposure never above the chosen leverage"; paper-engine Req 13.4 and open question "Exposure property scope" | The engine guarantees exposure = L only at entry. A losing position has effective leverage above L until it closes or is liquidated (also at 1x for shorts). The property tests check entry only. | Owner confirms "at entry" in tech.md, or asks for daily rebalancing (a new engine spec; it would change every fill and the trace panel). |
| M3 | tech.md "Chance: N = 1000"; report Req 12.6 and open question 4 | The Test-period null cannot have 1000 circular shifts: with 1035 Days at most 976 offsets meet `MIN_SHIFT_DAYS`, so it is exhaustive. tech.md ties the "above the median" condition to N = 1000. | Owner accepts the exhaustive Test-period null (report open question 4) and tech.md is updated to say "N = 1000 where 1000 admissible draws exist". |
| M4 | tech.md and product.md "1000 label-shuffled retrainings"; machine Req 10 (`method = "label_shuffle"`, scheme `window_rotation`); app design `chance/machine` "shuffled labels" | The Machine null rotates labels inside each training window. It is not a shuffle, while its `method` string and the app copy say "shuffle". | Owner decides machine open question 2. If rotation stays, keep the reserved `method` value but make every user-facing text say "rotated", and update tech.md. |
| M5 | report.py `NullResult`, `DevInputs`, `_build_dev_report`; report Req 15.3; machine Req 1.1, 10.8, open question 6 | The Machine needs report changes that do not exist yet: `NullResult.max_shift_correlation` is a required float (meaningless for a label null) and there is no `details` field; `DevInputs` has no Machine inputs; `_build_dev_report` hard-codes `oracle="astrologer"`; report Req 15.3 forbids importing `machine` until a later spec. | Write the report spec revision the machine spec asks for (optional `details`, `max_shift_correlation: float | None`, Machine inputs to `DevInputs`, `label_shuffle_null`) and approve it before machine code starts. |
| M6 | structure.md (`seance.py`, `export.py`, `cli build --out web/data`); app requirements and design "Data contract"; report Req 11.6 | There is no `seance` or `export` spec. The app contract depends on them for every display string, rounding rule, generated text, `events/dev.json`, `build_id` and the manifest. The report deliberately holds no text. | Write the `export` spec (mirroring the app data contract) and the `seance` spec before any frontend work that needs real data. |
| M7 | structure.md `.kiro/hooks/`; BRIEF "Kiro usage plan" | `.kiro/hooks/` does not exist. The lab-builder agent may not write there (its write allow-list covers `.kiro/specs/**` only). The fast test subset for the on-save hook now exists (`pytest -q -m "not slow"`). | Owner adds the two hooks from the IDE: PostFileSave on `\.py$` running `uv run pytest -q -m "not slow"`, and the PreToolUse shell guard. |
| M8 | app design `sky/<year>.json` `retro` for every planet; machine Req 3.5; sky.py `is_retrograde` (Mercury only) | Act 1 needs a daily retrograde flag for Venus to Pluto. Sky exposes only Mercury. The machine pins the ±1 h central-difference sign through `sky.ecliptic_longitudes`; the app design also mentions "the sign of the daily longitude change" as an alternative. Two definitions could disagree near stations. | Add one additive sky function (for example `is_retrograde_body(ephemeris, body, times)`) with the machine's ±1 h definition, and use it in both machine and export. |
| M9 | market open question "Spot klines priced against perpetual funding"; `data/sample/README.md` ("not verified"); tech.md "Futures mode (USDⓈ-M perpetual model)" | Futures positions are marked and liquidated on spot candles while paying perpetual funding. Which kline market the cache came from is not recorded. | Owner confirms spot klines are acceptable, or adds `futures/um` klines. Record the download source in `data/sample/README.md` either way. |
| M10 | report Req 19.2; `tests/test_report.py::test_iid_null_too_narrow_under_regimes`; report design "Calibration findings" | Req 19.2 asks for one model with volatility clustering and drift regimes showing the i.i.d. null over-rejects. On the pinned model both nulls gave the same share; the suite checks a drift-only variant that was added after seeing that outcome. The design flags this. The circular null also rejects at about 6–7 % at a nominal 5 %. | Owner reviews the calibration note and either accepts the variant (and amends Req 19.2 in a new, dated revision) or asks for another check. No pinned constant changes. |
| M11 | market Req 8.1, paper-engine Req 7.4; tech.md "The exact day boundary ... is pinned in the paper-engine spec" | The two specs agree (the 00:00, 08:00 and 16:00 events of Day D belong to Day D, so the entry Day's 00:00 event is charged and the exit Day's is not). The rule is pinned in the market spec and only adopted by the engine. Owner acceptance of the one-period attribution shift is still pending. | Owner accepts the documented approximation; tech.md should point to market Req 8.1 and paper-engine Req 7.4. |
| M12 | report.py `detection_limits`; report Req 9.6, 9.7 | When `S_star <= median(null)` the code still computes `mde_perm` (zero or negative) and adds the reason `non_positive_gap`, and the headline stays `permutation`. Req 9.7 does not cover this case, so a death certificate could print a zero or negative "smallest wound". | Pin the case in the seance/export spec (for example, fall back to the analytic headline when `non_positive_gap` is present). Not changed in code because the report statistics are pre-registered. |

## Low

| # | Where | What | Recommended resolution |
|---|---|---|---|
| L1 | product.md "Trading model" example "new → full moon: LONG; full → new: SHORT"; `rules/astrologer.yaml` `lunar-new-long-full-short` | The pre-registered lunar rule is last quarter → first quarter LONG and first quarter → last quarter SHORT (around the new moon). The steering example describes a different rule. | Copy (README, site) describes the pre-registered windows. The example can become an act-5 menu option. |
| L2 | structure.md `engine.py run(ohlcv, signals, funding, cfg) -> (trades, equity_curve)` | The engine takes a Positions frame and returns an `EngineResult` dataclass. | Update structure.md. |
| L3 | structure.md "Dependency direction" | `engine` imports neither `rules` nor `market` (schema only, paper-engine Req 11.3); `machine` will import `rules` for `Signal` (machine Req 8.5); `report` imports `market` (period constants) and the package root (version). | Update the dependency list. |
| L4 | structure.md `cli.py run ... \| build`; BRIEF `run --from 2020-01-01 --to 2026-10-31` | The CLI has `sample` and `dev-report`. The BRIEF example would cross the sealed Test period. | Update structure.md when `export` adds `build`; mark the BRIEF example obsolete. |
| L5 | BRIEF "Modules", "Pipeline", "Correctness properties", MVP (Streamlit, BUY/SELL, priority) | Superseded by "Decisions (2026-12-01)"; rules spec says so, BRIEF itself does not mark them. | Owner marks those sections as superseded. |
| L6 | BRIEF "Detection limit" (log-return s.d. 3.63 %, 4.74 %); report Req 9.2 | The report uses simple close-to-close returns, so the analytic limit will differ slightly from the BRIEF numbers. | Already documented in report Req 9.2; certificates must not quote the BRIEF figures. |
| L7 | sky-events design "Verified in task 4.1": "With the 2-day margin" | Code uses `COVERAGE_MARGIN_DAYS = 7.0` (changed in task 14, stated in item 7). | Edit the stale sentence. |
| L8 | market tasks.md task 1 note; `tests/test_market.py` lines 46–51 | The note says the `integration` marker is not registered; it is in `pyproject.toml`. The test still silences `PytestUnknownMarkWarning`, which is now unnecessary. | Remove the note and the warning filter in a cleanup change. |
| L9 | report Req 14.1 (`null_fn(codes, market, cfg, test_key)`); report design deviation 2 | The code calls `null_fn(..., n_null=n_null)`, so a custom null must accept the keyword. Machine Req 10.8 already uses that form. | Amend Req 14.1 wording in the report revision (M5). |
| L10 | report Req 11.1 field list | `Verdict` also has `untestable_reason` (design and code). | Add it to the list in the report revision. |
| L11 | report Req 1.1 vs design | `null_equity_curves` has an extra optional `initial_equity` argument. | Note in the report revision. |
| L12 | report glossary "Active days ... counted before any Liquidation" vs design deviation 4 | Code counts the decisions of Days 0..T−2, ignoring a liquidation. Same numbers when there is no liquidation. | Pick one wording in the report revision. |
| L13 | app requirements 6.7 and design (`covered_end_day: 2027-12-31`); sky-events Req 13.1 and its full-range test (to 2027-02-01) | Act-1 snapshots are proposed through 2027-12-31, beyond the range whose `detect` runtime and events are tested. Longitudes alone need no `detect`. | If export writes events for 2027, extend the full-range test to the covered end; otherwise state that only longitudes are exported there. |
| L14 | app design `machine/<asset>.json` (`reason: {horoscope_id}`); machine Req 8.4 (`machine_leaf:<model id>:<leaf>`) | Two provisional ways to trace a Machine trade. | Use the machine spec's id in the export spec. |
| L15 | product.md act 4 "1000 fake astrologers ... appear as a pale cloud"; tech.md, report `CLOUD_SAMPLE_SIZE = 100`, app design | The site draws a bounded sample of 100 curves; the 1000 values enter the histogram and p-value. | Copy says "100 of the 1000". |
| L16 | engine `_is_utc` (`str(tz) == "UTC"`) vs rules `_is_utc_tz` (also `Etc/UTC`) | A Day index with `Etc/UTC` passes rules and fails the engine. The pipeline uses the market index (`UTC`), so nothing breaks today. | Accept the same set of UTC zone names in both, in a later engine change with a test. |
| L17 | machine Req 18.4, 19.1 (`@pytest.mark.calibration`) | The `calibration` marker is not registered in `pyproject.toml`. | Register it when `tests/test_machine.py` is added. |
| L18 | `.kiro/specs/machine/`, `.kiro/specs/app/` | No `tasks.md` yet (both specs are requirements + design only). | Write tasks after the owner answers the blocking questions. |

## Checked and consistent

- Day convention: Day = `[D 00:00, D+1 00:00)` UTC everywhere; decision at 00:00 UTC of D+1 (rules Req 5.2, machine `τ_t`), fill at the D+1 open (engine Req 4.1). Positions are not shifted in `rules`; the engine applies the only shift. The smoke test checks `held[i] == decision[i-1]` and `fill_day = decision_day + 1`.
- Positions frame: rules Req 11 output (`ts_utc` index, `position`, `rule_id`, `reason_event_id`, object dtype) passes engine Req 3.4–3.8 unchanged; the report accepts a frame or a `Signal`. Checked end to end on the sample.
- Funding: market `daily_funding` (`funding_rate_sum`, sign as recorded) feeds engine Req 7 directly; spot ignores it.
- Seal: market raises before any file access; `dev-report` loads `[DEV_START, DEV_END)` only and is gated on the family; verdicts carry `test_period == {"status": "sealed"}` and `alive = None`.
- Test keys: report `test_key` format matches the app and machine specs; the two Machine keys are already in `DEFAULT_FAMILY`.
- Microsecond rule (`> 1e14` → divide by 1000) matches tech.md; sky pairs `DEFAULT_PAIRS` match the rules file's pairs (Jupiter–Saturn is detected but has no rule).
- Disclaimer text in `report.DISCLAIMER`, `data/sample/README.md` and the spec introductions matches product.md in substance.

## Code bugs found and fixed

None. The review read `engine.py`, `report.py`, `rules.py` (evaluation and context), `cli.py` and the market loaders,
and the new end-to-end smoke test passed on its first run on the sample (5 rules × 2 assets × 2 modes, n_null = 50,
a synthetic 10-test family). Behaviour that looks questionable but follows a pinned or documented spec decision
(M12, L16) is listed above instead of changed.

## Changes made in this pass (no requirements, no pre-registered settings)

- `tests/test_pipeline.py`: end-to-end smoke test on `data/sample/` (structure and invariants only, no result values
  asserted, printed or logged; failure messages carry no values).
- `pyproject.toml`: registered the `slow` marker.
- `tests/conftest.py`: tests that use the `ephemeris` fixture and tests marked `integration` are marked `slow` at
  collection.
- `tests/test_engine.py`, `tests/test_report.py`: explicit `@pytest.mark.slow` on performance, cross-process and
  calibration tests. No test was deleted or weakened.
- `README.md`: project overview, disclaimer, status, quickstart, data sources, pre-registration, Kiro usage, licence.
