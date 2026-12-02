# Requirements Document: vigil

## Introduction

Astral Autopsy is an entertainment and educational project. It is **not financial advice**. There is no scientific evidence that astrology predicts returns. The literature reports small, contested lunar-phase and Mercury-retrograde effects in equities, usually explained by investor beliefs and not by causation, and crypto evidence is weak. The project is **paper trading only**: no exchange accounts, no API keys, no order endpoints. Shorts, leverage and funding are simulated from public historical data.

The Vigil is act 6. After the single final evaluation of the test period, the three oracles keep paper trading on new days as they happen: the Astrologer's five frozen rules, the Machine with its pre-registered monthly walk-forward, and Chance. A daily job, `python -m astral_autopsy live-update`, downloads the newest public daily candles and monthly funding files, appends the new days to a hash-chained ledger, and writes static JSON into `web/data/live/`. The site shows the live equity curves, tomorrow's decisions with their reasons, and a detection-limit line that says plainly how little a few weeks can prove.

The Vigil is descriptive. It has no verdict, no p-value and no winner. Its purpose is to show the pre-registered machinery running honestly on days nobody has seen, and to show how many days it would take before such a run could say anything.

**This document is part of the Vigil's pre-registration.** It is written before the Vigil goes live and before any live day exists. The pinned values (players, Chance scheme, settlement rule, detection formula, dates) are copied into `rules/vigil.yaml`, which is committed before the live start (Requirement 1). A later change to any pinned value is a new Vigil and must be reported as such.

Sources read for this spec: the steering files, `docs/BRIEF.md`, `docs/vigil-step0.md` (reachability measured on 2026-12-02 from the orchestrator's machine), `.github/workflows/vigil-reachability.yml`, `docs/preregistration-2026-12-02-machine.md`, `docs/astrologer-sources.md`, `rules/astrologer.yaml`, and the modules `market`, `engine`, `rules`, `machine` and `report`.

Scope:

- the pre-registration file and the live dates (Requirements 1, 2);
- the seal and the final-evaluation gate (Requirement 3);
- the players and the Chance scheme (Requirements 4, 5);
- decisions, their publication order and the Machine's monthly retraining (Requirements 6, 7);
- data acquisition, checksums and the late-file rule (Requirement 8);
- settlement of futures days with monthly-only funding, final and provisional layers (Requirement 9);
- the append-only, hash-chained ledger, idempotency and determinism (Requirements 10, 11);
- the `live-update` CLI (Requirement 12);
- the exported JSON for act 6 and the detection-limit calculation (Requirements 13, 14);
- language rules (Requirement 15) and act 6 on the site (Requirement 16);
- security (Requirement 17), operations (Requirement 18), tests (Requirements 19, 20).

Out of scope:

- The final evaluation itself (report Requirement 12). The Vigil only checks that its record exists.
- Any statistical test, p-value, Holm correction, rank or verdict on live days (Resolved decision 2).
- The conviction question on live days.
- Committing, pushing or deploying. The package writes files; the runner (GitHub Actions or the owner's cron) commits them.
- Creating keys, enabling Actions or Pages, branch protection. These are owner actions (Requirement 18), documented and never automated.
- Changing `rules/astrologer.yaml`, the Machine's pre-registered procedure, the report's constants or any act 1–5 result.
- Any claim that a strategy is profitable or that the planets move markets.

## Glossary

- **Vigil**: The live paper-trading continuation described here, and act 6 of the site.
- **live module**: The new pure module `astral_autopsy.vigil` (no file, network or clock access).
- **fetch module**: The new I/O module `astral_autopsy.vigil_fetch`, the only new code that uses the network.
- **store module**: The new I/O module `astral_autopsy.vigil_store`, which reads and writes the Ledger and the Live exports.
- **Pre-registration file**: `rules/vigil.yaml` (Requirement 1).
- **Go-live day** `G`: The UTC day named `goes_live_on` in the Pre-registration file. The Pre-registration file is committed on or before `G`.
- **Live start** `L`: `G + 1 day`, the first UTC day on which a live position is held.
- **Anchor day**: `G`. The engine's Day 0 for the Vigil: FLAT, equity 10 000, its candle only validated. Decisions of Day `G` fill at the open of `L`.
- **Day**, **Decision**, **Decision instant**, **Held position**, **Positions frame**, **Liquidation**: as in the paper-engine and rules specs. The Decision of Day `t` is taken at 00:00 UTC of Day `t + 1` and fills at the open of Day `t + 1`.
- **Sealed period**: `[2024-01-01, 2026-11-01)` UTC, the test period (`market.TEST_START`, `market.TEST_END`).
- **Final evaluation record**: The committed file that the final evaluation writes, named with its sha256 in the Pre-registration file (open question 6).
- **Player**: One paper account per asset with a fixed id (Requirement 4). Player ids use the report's `oracle|rule_id` form, for example `astrologer|mercury-retrograde-short`, `machine|machine`, `chance|mercury-retrograde-short`.
- **Twin**: The Chance Player paired with one Astrologer rule or with the Machine (Requirement 5).
- **Window** (of a Player's Decisions): A maximal run of consecutive Decision Days with the same non-FLAT position. A Window **opens** on Day `s` when the position of `s` is non-FLAT and differs from the position of `s − 1` (or `s = G`).
- **Coin**: The bit `sha256(message)[0] >> 7` of Requirement 5.3.
- **Salt**: The published string in the Pre-registration file that enters every Coin message.
- **Model month** `M`, `m_M`: As in the machine spec: the calendar month whose walk-forward model is fitted on rows `t ≤ m_M − 2`, where `m_M` is the first Day of `M`.
- **Candle file**: `data.binance.vision/data/spot/daily/klines/<SYMBOL>/1d/<SYMBOL>-1d-<YYYY-MM-DD>.zip` with its `.CHECKSUM` sidecar.
- **Funding file**: `data.binance.vision/data/futures/um/monthly/fundingRate/<SYMBOL>/<SYMBOL>-fundingRate-<YYYY-MM>.zip` with its `.CHECKSUM` sidecar. Funding is published monthly only (step 0).
- **Pre-live sources**: The monthly kline files from 2020-01 up to the month before `G`, and the daily Candle files of the month of `G` before `G`, used only to train the Machine. Their names and sha256 are recorded in the Genesis entry.
- **Ledger**: Per asset, the append-only file `web/data/live/ledger/<SYMBOL>.jsonl`, one JSON entry per line, each carrying the hash of the previous entry (Requirement 10).
- **Entry**: One line of the Ledger, of type `genesis`, `candle`, `funding_month`, `model`, `decisions` or `settled`.
- **Chain tip**: The `hash` of the last Entry of a Ledger.
- **Final day**: A live Day whose `settled` Entry exists: its candle and its funding are both known and verified.
- **Provisional day**: A live Day whose candle is known but whose funding month is not yet published. Its values exist only in the Live exports, never in the Ledger.
- **Live exports**: The derived JSON files `web/data/live/*.json`, rewritten on every run from the Ledger (Requirement 13).
- **Upstream state**: The set of files that data.binance.vision serves at the moment of a run.
- **Detection limit** `mde(n)`: `POWER_Z × σ_asset / √n` per day (Requirement 14), with the report's `POWER_Z = 2.8`.
- **Claimed effect** `δ`: A per-day effect size taken from `docs/astrologer-sources.md` (Requirement 14).

## Requirements

### Requirement 1: The pre-registration file

**User Story:** As a skeptic, I want every live setting written down and committed before the first live day, so that nothing about the Vigil can be chosen after seeing live prices.

#### Acceptance Criteria

1. THE repository SHALL contain `rules/vigil.yaml` with exactly the keys of design.md, "Pre-registration file": `version`, `preregistered_on`, `goes_live_on`, `live_start`, `assets`, `astrologer_rules` (path and sha256 of `rules/astrologer.yaml`), `machine` (procedure reference, `publication_lag_days`), `chance` (scheme, salt, coin formula), `engine` (mode, leverages, verdict leverage, costs, initial equity), `settlement`, `decision_horizon_days`, `detection` (σ per asset with source, claimed effects with source), `final_evaluation_record` (path and sha256) and `ends_on`.
2. THE Pre-registration file SHALL be committed on or before `goes_live_on`, in a commit that adds no live data. Git history is the evidence (structure steering).
3. THE live module SHALL parse the Pre-registration file strictly (unknown, missing or duplicate keys are errors) and SHALL raise `VigilConfigError` naming the key for any violation.
4. IF the sha256 of `rules/astrologer.yaml` differs from the value in the Pre-registration file, THEN `live-update` SHALL exit with status 4 before any network or market-file access.
5. THE Pre-registration file SHALL NOT be edited after `goes_live_on`. IF its sha256 differs from the value in the Genesis entry of an existing Ledger, THEN `live-update` SHALL exit with status 3 ("pre-registration changed") and write nothing.
6. THE `live-update` command SHALL have no option that overrides a value of the Pre-registration file.

### Requirement 2: Live dates

**User Story:** As the owner of the sealed test period, I want the live period to start strictly after it, so that the Vigil can never overlap the 2024-01-01..2026-10-31 evaluation.

#### Acceptance Criteria

1. THE Pre-registration file SHALL satisfy `live_start = goes_live_on + 1 day`.
2. THE live module SHALL reject any Pre-registration file with `goes_live_on < 2026-11-01`, so that both the Anchor day and the Live start lie on or after 2026-11-01 and no live Day is in the Sealed period.
3. THE live module SHALL reject any Pre-registration file with `preregistered_on > goes_live_on`.
4. THE engine runs of the Vigil SHALL use the Day index `[G, last Day]`, with Day `G` as Day 0 (FLAT, equity `initial_equity`), so that the first fill is at the open of `L` and the first live return is that of Day `L`.
5. WHERE `ends_on` is set, THE live module SHALL append no `candle` Entry for a Day after `ends_on`, and SHALL keep settling Days up to `ends_on` as their funding arrives.
6. THE live module SHALL treat a Day as live only if `L ≤ Day`; Days before `L` SHALL appear only as Pre-live sources for Machine training.

### Requirement 3: The seal and the final-evaluation gate

**User Story:** As the owner, I want the Vigil unable to touch the sealed period before the final evaluation, because the Machine's continued walk-forward trains on 2024–2026 labels.

#### Acceptance Criteria

1. WHEN `live-update` starts, THE CLI SHALL check, before any network access and before any market file is resolved, listed, hashed or read, that the Final evaluation record exists at the path in the Pre-registration file and has the sha256 written there.
2. IF the Final evaluation record is missing or its sha256 differs, THEN `live-update` SHALL exit with status 4, print which check failed, and write nothing.
3. THE only call in the package that reads Sealed-period market data for the Vigil SHALL be one function in the store module that loads the Pre-live sources for Machine training, SHALL pass `unseal_test=True` at the call site, and SHALL be reachable only after the check of 3.1 has passed.
4. THE Vigil SHALL use Sealed-period data only as Machine training rows. It SHALL NOT compute, store or export any Sealed-period price, return, equity, Sharpe value or statistic.
5. THE Live exports and the Ledger SHALL contain no value indexed by a Sealed-period Day. Model Entries MAY contain training counts (`n_train`, `N1`, `N0`, leaf counts) of windows that include Sealed-period rows.
6. THE test suite SHALL NOT read any Sealed-period file and SHALL check 3.1–3.3 with fixtures and an AST guard (Requirement 19).

### Requirement 4: The players

**User Story:** As a visitor, I want the same oracles I met in acts 2–5, trading under the same rules, so that the live curves mean the same thing as the historical ones.

#### Acceptance Criteria

1. THE Vigil SHALL run, for each asset in `assets` (`BTCUSDT`, `ETHUSDT`), these Players:
   - the five Astrologer rules of `rules/astrologer.yaml`, ids `astrologer|<rule_id>`, positions from the rules module exactly as in the dev and test periods;
   - the Machine, id `machine|machine`, with the pre-registered procedure (depth-3 tree, `TREE_PARAMS`, the 20 sky features, label `O(t+2) > O(t+1)`, expanding monthly walk-forward, model for Day `s` fitted on rows `t ≤ m_M − 2`) continued month by month (Requirement 7);
   - one Twin per Astrologer rule and one Twin for the Machine (Requirement 5), ids `chance|<rule_id>` and `chance|machine`;
   - the reference line `reference|buy-and-hold` (LONG on every Decision Day), shown as a reference and never called a Player in Generated text.
2. EVERY Player SHALL be simulated in mode `futures` through `engine.run` with the costs of the Pre-registration file (commission 0.001, slippage 0.0005, initial equity 10 000), the same candles and the same daily funding.
3. THE live module SHALL compute every Player at leverage 1, 2 and 3. Leverage 1 is the reference line of the Vigil; 2 and 3 exist only for the site's leverage option and are labelled as display options.
4. THE live module SHALL add no Player, rule, voting or combination beyond 4.1.
5. THE Machine Player SHALL use `scikit-learn` at the version recorded in the Genesis entry. IF the installed version differs, THEN `live-update` SHALL exit with status 4.

### Requirement 5: Chance

**User Story:** As a skeptic, I want a Chance that differs from each oracle only in what the oracle claims to know (the direction), so that the comparison is not rigged by costs or exposure.

#### Acceptance Criteria

1. THE Twin of a source Player (an Astrologer rule or the Machine) SHALL be FLAT on exactly the Decision Days on which its source is FLAT, and non-FLAT on exactly the Days on which its source is non-FLAT.
2. WHEN a Window of the source opens on Day `s`, THE Twin SHALL take the position given by the Coin for `s` (1 → LONG, 0 → SHORT), and SHALL hold that position for the whole Window.
3. THE Coin for Day `s` SHALL be `sha256(message)[0] >> 7` with `message = "{salt}|{asset}|{source_rule_id}|{YYYY-MM-DD of s}"` encoded as UTF-8, where `salt` is the Salt of the Pre-registration file.
4. THE Coin SHALL use no random generator, no clock, no market data and no Python `hash()`.
5. THE Twin's Decision for Day `s` SHALL be appended to the Ledger in the same Entry as its source's Decision for `s` (Requirement 6).
6. THE `decisions` Entry SHALL record, for each Twin Decision on a Window-opening Day, the Coin message and the hex digest, so that anyone can re-check the Coin by hand.
7. THE Chance scheme is chosen by the owner (open question 1). The window-matched Twin of 5.1–5.6 is the recommended scheme; WHERE the owner chooses another scheme from design.md, "Chance: options compared", THE criteria 5.1–5.2 SHALL be replaced by that scheme's definition before the Pre-registration file is committed.

### Requirement 6: Decisions and their publication order

**User Story:** As a skeptic, I want every live decision recorded before the market data it trades on exists in the Ledger, so that no fill can depend on information from after its decision.

#### Acceptance Criteria

1. THE Decision of every Player for Day `s` SHALL be a function only of: the Pre-registration file, the ephemeris, the Salt, and (for the Machine and its Twin) candles of Days `≤ m_M` where `M` is the Model month that decides `s`.
2. FOR EVERY Day `s ≥ G` and every Player, THE Player's Decision for Day `s` SHALL appear in exactly one `decisions` Entry, and that Entry SHALL precede, in Ledger order, the `candle` Entry for Day `s + 1`. A `decisions` Entry holds one Player group (the Astrologer rules with their Twins, or the Machine with its Twin) for one or more Days.
3. THE live module SHALL append Astrologer and Chance-of-Astrologer Decisions for every Day up to `last candle Day + decision_horizon_days` (pinned 7), and Machine and `chance|machine` Decisions as soon as the deciding model exists (Requirement 7).
4. WHEN a Decision for Day `s` is appended after the `candle` Entry for Day `s`, THE Decision SHALL carry `"after_day_close": true`. (The candle of Day `s` is published after 00:00 UTC of Day `s + 1`, the fill instant, so the flag marks a Decision that became public only after its fill. It is computed from Ledger order, not from a clock.)
5. EVERY Decision SHALL carry its reason: for an Astrologer rule the rules module's `reason_event_id` and the séance text key; for the Machine the model id, the leaf id and the leaf's horoscope text; for a Twin the source id and, on a Window-opening Day, the Coin message and digest.
6. THE live module SHALL never change a Decision that is already in the Ledger.

### Requirement 7: The Machine's monthly retraining

**User Story:** As the owner, I want the Machine to keep learning exactly as pre-registered, with each month's model fixed and public once trained.

#### Acceptance Criteria

1. THE Day `s` SHALL be decided by the walk-forward model of Model month `M(s) = month of (s − publication_lag_days)`, fitted on rows `t ≤ m_M − 2` of the expanding window from 2020-01-01, with the pinned `TREE_PARAMS` and `MACHINE_TREE_SEED`.
2. THE owner chooses `publication_lag_days` (open question 4). The recommended value is 0, which keeps the pre-registered procedure unchanged; with 0, the Machine's Decision for the first Day of each month is published after that Day's close and carries `after_day_close: true` (6.4).
3. WHEN the `candle` Entry for Day `m_M` is appended (the last label the model needs is `O(m_M)`), THE live module SHALL fit model `M` and append a `model` Entry with the model id `wf-YYYY-MM`, the training range, `n_train`, `N1`, `N0`, the fitted tree's structure, every learned rule as `LearnedRule.to_dict()`, and the sklearn version.
4. THE training rows SHALL come from the Pre-live sources for Days `< G` and from the Ledger's `candle` Entries for Days `≥ G`, and from nothing else.
5. THE sky features SHALL be `machine.sky_features` evaluated at each Day's Decision instant, as in the machine spec.
6. THE live module SHALL NOT tune, refit with other settings, or freeze a model. A model Entry is never replaced.

### Requirement 8: Data acquisition

**User Story:** As the owner, I want the job to read only public files, verify them, and do nothing when a file is not there yet.

#### Acceptance Criteria

1. THE fetch module SHALL request only HTTPS URLs that start with one of the prefixes in design.md, "URL allowlist" (data.binance.vision daily spot klines, monthly spot klines, monthly USDⓈ-M funding rates), and SHALL refuse any other URL before opening a connection.
2. THE fetch module SHALL send no credentials, no API-key header, no cookie, and SHALL NOT follow a redirect to another host.
3. WHEN a Candle file or a Funding file is downloaded, THE store module SHALL verify it against its `.CHECKSUM` sidecar with `market.verify_checksum` before parsing it.
4. WHEN the next needed file returns HTTP 404, THE `live-update` command SHALL append nothing for that asset and dataset beyond what is already complete, SHALL exit with status 0 and SHALL log "waiting for <file>". The next run tries again.
5. IF a file fails its checksum, fails to parse, or fails validation (market Requirements 4, 6, 7), or a request fails with another HTTP status or a timeout, THEN `live-update` SHALL append nothing for that asset in this run, SHALL exit with status 2 and SHALL name the file and the reason.
6. THE live module SHALL process Candle files in Day order and SHALL never skip a Day: a missing Day stops that asset's chain at that Day.
7. THE live module and the store module SHALL read no clock. Which Days to try is derived from the Ledger: the next Day after the last `candle` Entry, and the funding month of the oldest unsettled Day.
8. THE parsing SHALL reuse `market.parse_klines`, `market.parse_funding`, `market.parse_checksum`, `market.verify_checksum` and `market.read_month_bytes`, so the unit rule (microsecond timestamps), the funding snap and the validation rules are the market module's.

### Requirement 9: Settlement: final and provisional

**User Story:** As a visitor, I want to see the live curve up to yesterday, and to know which part is final and which part still waits for funding.

#### Acceptance Criteria

1. A live Day `s` SHALL become Final only when its `candle` Entry exists and the `funding_month` Entry for the month of `s` exists. THE live module SHALL then append one `settled` Entry for `s`, in Day order.
2. THE daily funding of Day `s` SHALL be the sum of the funding rates whose snapped funding instant lies in `[s, s + 1 day)`, as `market.daily_funding` defines it, with the recorded sign (positive: longs pay).
3. THE `settled` Entry for Day `s` SHALL hold, for every Player and leverage, the equity at the close, the daily return, the Held position, the units, the fills of the Day and the Liquidation if any, computed by `engine.run` on the Day index `[G, s]` with Final funding for every Day.
4. THE live module SHALL compute Provisional days by running the engine on `[G, last candle Day]` with Final funding where known and funding 0 for Provisional days, and SHALL write their values only into the Live exports, each Day marked `"provisional": true`.
5. THE Ledger SHALL never contain a Provisional value, and no Final value SHALL be computed from a Provisional input.
6. WHEN a Provisional day becomes Final, THE Live exports SHALL show the Final value; the difference between the two is the Day's funding, which design.md, Example E5, shows by hand.
7. THE settlement source is chosen by the owner (open question 3). The recommended source is the monthly Funding file only (9.1–9.6). WHERE the owner approves the `fapi` public endpoint instead, design.md, "Settlement: options compared", option B or C, SHALL replace 9.1 and the steering's data-source rule SHALL be updated first.

### Requirement 10: The append-only ledger

**User Story:** As a skeptic, I want any rewrite of live history to be detected, so that the past cannot be edited after the fact.

#### Acceptance Criteria

1. EACH Entry SHALL be one line of canonical JSON (`sort_keys=True`, separators `(",", ":")`, `ensure_ascii=True`, `allow_nan=False`), with the fields `seq` (0, 1, 2, …), `type`, `prev` and `hash`, where `hash = sha256` of the canonical JSON of the Entry without its `hash` field, and `prev` is the previous Entry's `hash`.
2. THE Genesis entry (`seq` 0) SHALL have `prev = sha256(bytes of rules/vigil.yaml)` and SHALL record: the asset, `G`, `L`, the sha256 of `rules/vigil.yaml`, `rules/astrologer.yaml` and the Final evaluation record, the package, numpy, pandas and scikit-learn versions, the sha256 of `de421.bsp`, and the list of Pre-live sources with their sha256.
3. WHEN `live-update` starts, THE store module SHALL verify every Ledger: consecutive `seq`, every `prev` link, every `hash`, and the Genesis values of 10.2. IF any check fails, THEN `live-update` SHALL exit with status 3 ("ledger rewrite detected"), name the asset and the first bad `seq`, and write nothing.
4. WHEN `live-update` starts, THE live module SHALL recompute every derived Entry (`model`, `decisions`, `settled`) from the input Entries (`genesis`, `candle`, `funding_month`), the Pre-registration file and the ephemeris, and SHALL compare the result with the stored Entries field by field, exactly. IF any differs, THEN `live-update` SHALL exit with status 3 and write nothing.
5. A run SHALL only append Entries. The bytes of the Ledger before the run SHALL be a prefix of the bytes after the run.
6. THE store module SHALL write a Ledger by appending to a temporary copy and replacing the file atomically, only after every Entry of the run has been built and verified.
7. THE Live exports SHALL include each asset's Chain tip and Entry count, so that a reader can compare the published history with the Ledger file.

### Requirement 11: Idempotency and determinism

**User Story:** As the owner, I want to be able to run the job any number of times without changing anything that is already there.

#### Acceptance Criteria

1. WHEN `live-update` runs twice on the same Upstream state, THE second run SHALL append no Entry, and every file it writes SHALL be byte-identical to the first run's output.
2. WHEN `live-update` runs on an Upstream state with new files, THE resulting Ledger and Live exports SHALL be the same whether the new Days are processed in one run or in several runs (one per Day).
3. THE Ledger and the Live exports SHALL contain no wall-clock time, host name, absolute path or random value.
4. THE same Ledger, Pre-registration file and ephemeris SHALL give byte-identical Live exports on any machine with the pinned versions.

### Requirement 12: The `live-update` command

**User Story:** As the operator, I want one command that does the whole daily step and tells the runner whether there is something to commit.

#### Acceptance Criteria

1. THE CLI SHALL expose `python -m astral_autopsy live-update` with only these options: `--prereg` (default `rules/vigil.yaml`), `--out` (default `web/data/live`), `--cache` (default `data/live-cache`, gitignored), `--offline` (use only files already in the cache; never open a connection).
2. THE command SHALL: run the checks of Requirements 1.4, 3.1 and 10.3–10.4; fetch missing files (unless `--offline`); append new Entries; rewrite the Live exports; and print one summary line per asset (Entries appended, last candle Day, last Final day) to stderr.
3. THE command SHALL exit with status 0 when it finished (with or without new Entries), 2 on a data error (8.5), 3 on a Ledger mismatch (10.3, 10.4, 1.5), 4 on a configuration or gate failure (1.4, 3.2, 4.5).
4. THE command SHALL NOT run `git`, commit, push, or call any deploy API. Committing is the runner's step (Requirement 18).
5. THE command SHALL refuse an `--out` outside `web/data/live` or a `--cache` inside `web/`, `.kiro/` or `data/sample/`.
6. THE command SHALL write nothing on any non-zero exit.

### Requirement 13: Live exports

**User Story:** As the site author, I want small, versioned JSON files with every number and sentence act 6 shows, so that the browser only looks things up.

#### Acceptance Criteria

1. THE store module SHALL write `web/data/live/index.json`, `web/data/live/<SYMBOL>.json` per asset, `web/data/live/tomorrow.json` and `web/data/live/detection.json`, with the schemas of design.md, "Live exports". Each file SHALL carry `schema`, `schema_version` and `live_build_id` (the sha256 of the concatenated Chain tips).
2. THE Live exports SHALL contain, per asset and Player and leverage, the daily equity from `G` to the last candle Day with each Day's `provisional` flag, the Held positions, the trades and any Liquidation; the Final part SHALL equal the Ledger's `settled` values exactly.
3. `tomorrow.json` SHALL contain the next Decision Day after the last candle Day, the sky at its Decision instant (longitudes, signs, retrograde flags, Moon phase angle and name of the seven bodies, as act 1 exports them), and each Player's Decision with its reason text (Requirement 6.5). A Decision that does not exist yet SHALL be exported as `{"status": "pending", "waits_for": "<file>"}`.
4. ALL numbers that the site shows as text SHALL be exported as Display strings next to the numeric field, as the app spec's data contract requires.
5. THE Live exports SHALL stay under 1 MB in total, and each Ledger under 1 MB, for a Vigil of 120 Days, checked by a test on a synthetic 120-Day Ledger.
6. BEFORE the first run (no Ledger), THE `web/data/live/` directory SHALL be absent and the site SHALL show the "not begun" state (Requirement 16.7).

### Requirement 14: The detection-limit line

**User Story:** As a visitor, I want to be told plainly that a few weeks of live trading prove nothing, and how long it would take to see an effect of the size the literature claims.

#### Acceptance Criteria

1. THE live module SHALL compute, for each asset, each Player and each Final day, `n` = the number of Final live Days on which the Player held a non-FLAT position at leverage 1, and `mde(n) = POWER_Z × σ_asset / √n` (per day), with `POWER_Z = 2.8` from the report module and `σ_asset` from the Pre-registration file.
2. `σ_asset` SHALL be the development-period value (close-to-close simple returns, `ddof = 1`) copied from the committed development report into the Pre-registration file. It SHALL NOT be estimated from live Days or from the Sealed period.
3. THE live module SHALL compute, for every Astrologer rule with a Claimed effect in the Pre-registration file, the active Days needed `n* = ceil((POWER_Z × σ_asset / δ)²)`, and the calendar years `n* / (365 × a)`, where `a` is the rule's share of non-FLAT Decision Days over the development period computed from the sky only.
4. THE Claimed effects SHALL be taken from `docs/astrologer-sources.md`, converted to per-day values by dividing the annual figure by 252 (the equity trading days of the cited studies), and read generously (the cited figure taken as the rule's own daily edge), so that `n*` is a lower bound. Pinned values: `lunar-new-long-full-short` 5%/yr (upper end of Yuan, Zheng & Zhu's 3–5%/yr), `mercury-retrograde-short` 3.33%/yr ("Long Live Hermes", via AAII). The other three rules and the Machine have no published size; their texts SHALL say so.
5. THE Live exports SHALL contain the `mde(n)` series and Generated texts that say: the current limit in % per day; that a few weeks of live data cannot show an effect of the claimed size; and "at least N days (about Y years)" for each Claimed effect.
6. THE detection-limit numbers SHALL be computed in Python and exported; the site SHALL compute none of them.
7. THE live module SHALL check Examples E6 and E7 of design.md in tests.

### Requirement 15: Language

**User Story:** As the owner, I want no sentence on the site or in the data to suggest that a live oracle is winning, because a few weeks of data cannot say that.

#### Acceptance Criteria

1. THE Generated texts of the Vigil SHALL describe positions, reasons and limits only. They SHALL NOT compare Players' results, rank them, or name a leader.
2. THE Generated texts and the Live exports SHALL NOT contain the words "winner", "winning", "wins", "leads", "leader", "ahead", "beats", "beating", "outperform", "best", "worst", "alive" or "cause of death" (case-insensitive), checked by a test over every string value.
3. THE Live exports SHALL NOT contain any field that orders Players by a result.
4. EVERY Live export SHALL carry the disclaimer text of the report module.

### Requirement 16: Act 6 on the site

**User Story:** As a visitor, I want a final act that shows the oracles still at work, honestly labelled, after the autopsy.

#### Acceptance Criteria

1. THE Site SHALL add act 6, "The Vigil", after act 5 and before the closing section, with the anchor `#vigil` and an entry in the table of contents.
2. THE act SHALL show, for the selected asset and Astrologer rule, the live equity curves since `L` of that rule, its Twin, the Machine, the Machine's Twin and the buy-and-hold reference, at the selected leverage, by Lookup; Final Days as solid lines and Provisional days as a dashed tail labelled "provisional: funding not yet published".
3. THE act SHALL show the next Decision Day, the sky at its Decision instant on the zodiac wheel of act 1, and each Player's Decision with its exported reason text, including the Coin message and digest for a Twin.
4. THE act SHALL show the detection-limit line (`mde(n)` against Final live Days) with the exported texts of Requirement 14.5.
5. THE act SHALL show each asset's last candle Day, last Final day, Entry count and Chain tip, with a link to the Ledger file and a short static explanation of how to verify the chain.
6. THE act SHALL contain no ranking, no sorting by result, no "winner" badge or colour, and the static copy SHALL follow Requirement 15.2.
7. WHILE `data/live/index.json` is absent, THE act SHALL show a result-neutral "The Vigil has not begun" state and no chart.
8. THE Site SHALL request `data/live/index.json` with `cache: "no-cache"` and every other live file by the content hash listed in it, from its own origin only.
9. THE act-6 implementation SHALL wait until the app spec's parallel run is merged, and the app spec SHALL be revised first (acts list, data contract, size budgets, static checks); see tasks.md.

### Requirement 17: Security

**User Story:** As the owner, I want the Vigil to hold no keys and to be unable to place an order.

#### Acceptance Criteria

1. THE package, the tests, the Pre-registration file, the workflows and the Live exports SHALL contain no API key, secret, token, private key, exchange account or exchange order, trade or account endpoint.
2. THE fetch module SHALL be the only new module that imports `urllib`, `http`, `socket`, `ssl` or any HTTP client, checked by an AST test. `sky_ephemeris` keeps its existing ephemeris download.
3. A test SHALL scan the repository's text files (excluding `.git/`, `node_modules/`, `web/dist/`, `data/cache/`, `data/live-cache/`) for the patterns of design.md, "Secret and endpoint scan", and SHALL fail on any match outside the scan test's own pattern list.
4. THE GitHub Actions workflow of the Vigil, WHERE used, SHALL use only the token GitHub provides, with `permissions: contents: write` (and the Pages permissions if it deploys), and no repository secret.
5. THE home-server variant SHALL use a deploy key scoped to this one repository, created by the owner. No file in the repository SHALL contain a private key, and no code SHALL create, read or install a key.

### Requirement 18: Operations

**User Story:** As the owner, I want to know exactly what I must do once, and what then runs every day by itself.

#### Acceptance Criteria

1. THE design SHALL document two runners: (A) a scheduled GitHub Actions workflow, used only WHEN the reachability workflow shows that a GitHub-hosted runner gets HTTP 200 from data.binance.vision for the daily Candle file, its `.CHECKSUM`, the monthly Funding file and from the ephemeris URL; (B) a cron job on the owner's home server that pushes with a repository-scoped deploy key.
2. THE runner SHALL, after a zero exit of `live-update`, commit only `web/data/live/` with a fixed message format and push; on a non-zero exit it SHALL commit nothing.
3. THE runner SHALL run `live-update` at least twice a day (for example 02:47 and 08:47 UTC), so that a late Candle file or a delayed schedule costs at most a few hours.
4. THE design SHALL list the owner's one-time actions (design.md, "Owner checklist"): push; enable Actions; run the reachability workflow once (extended with the ephemeris URL); enable Pages; protect `main` against force pushes; if runner B is chosen, create the deploy key; commit the Pre-registration file on or before `G`.
5. THE package SHALL NOT create a workflow, a cron entry or a key by itself; the workflow file and the cron line are added by a task only after the owner has chosen the runner.

### Requirement 19: Tests

**User Story:** As a maintainer, I want the owner's guarantees checked by tests that run offline in seconds.

#### Acceptance Criteria

1. **Append-only.** A test SHALL run `live-update --offline` on a fixture cache, then add fixture files for new Days and run again, and SHALL check that the old Ledger bytes are a prefix of the new ones and that the Chain tip before the second run equals the hash of the Entry at the same `seq` after it.
2. **History hash unchanged by a re-run.** A test SHALL run `live-update --offline` twice on the same fixture cache and SHALL check that the Chain tips, the Ledger bytes and every Live export are byte-identical.
3. **Rewrite detected.** A property test SHALL change, delete, insert or reorder any one Entry (or one field of it, including a float in its last digit) and SHALL check that the next run exits with status 3 and writes nothing.
4. **No network in unit tests.** Every Vigil test SHALL run with an autouse fixture that makes `socket.socket.connect` and `socket.create_connection` raise; the fetch module is tested with an injected fake transport.
5. **No secret or key.** The scan of Requirement 17.3 and the AST check of 17.2.
6. **The seal.** A test SHALL run `live-update` without a Final evaluation record and SHALL check exit status 4, no network call, no file opened under the cache or `data/cache/` (recorded through a patched `open` and `Path.open`), and no output. An AST test SHALL check that `unseal_test=True` appears only in the one store-module function of Requirement 3.3, and that this function is called only after the gate.
7. **Live start.** Tests SHALL check that a Pre-registration file with `goes_live_on` of 2026-10-31 or earlier is rejected, that `live_start = goes_live_on + 1`, and that no Ledger or Live export value is indexed by a Day before `G`.
8. **Decision order.** A property test SHALL check Requirement 6.2 on random synthetic Upstream arrival orders, and that 6.4's flag is set exactly on the Days the design says.
9. **Prefix stability.** A property test SHALL check that `engine.run` on `[G, s]` and on `[G, s']`, `s ≤ s'`, give bit-identical equity, returns and fills for Days `≤ s`, for random synthetic candles, funding and positions at leverage 1, 2 and 3.
10. **Final and provisional.** Tests SHALL check that no Provisional value enters the Ledger and that the Final part of the Live exports equals the `settled` Entries.
11. **Twin.** Property tests SHALL check 5.1–5.2 on random source position series, and the Coin test vector of design.md, Example E3.
12. **Funding bucketing.** A test SHALL check that the Vigil's daily funding equals `market.daily_funding` on `data/sample/` funding files.
13. **Hand examples.** Tests SHALL check Examples E1–E8 of design.md.
14. **Language.** The check of Requirement 15.2 on fixture exports.

### Requirement 20: Test budget

**User Story:** As a maintainer, I want the Vigil tests fast enough for the save hook.

#### Acceptance Criteria

1. `tests/test_vigil.py` SHALL finish in under 30 seconds on a typical developer laptop, with Hypothesis at most 100 examples per property and `deadline=None` where the engine is called.
2. THE unit tests SHALL NOT need `de421.bsp` or `data/cache/`: sky-dependent parts are tested with a stub sky (pre-built positions frames and feature matrices) and the Machine with a small synthetic `min_rows`, as the machine spec allows.
3. WHERE `de421.bsp` exists, ONE integration test marked `@pytest.mark.integration` SHALL build `tomorrow.json` for a fixed synthetic date after 2026-11-01 from the real ephemeris and check structure only, and SHALL be skipped with a reason otherwise.

## Resolved decisions

These follow from the steering files, the brief, step 0 and the owner's instructions for this spec.

1. **Paper trading only.** Public data.binance.vision files only; no keys, accounts or order endpoints (tech.md).
2. **No live verdict.** The Vigil computes no p-value, Holm correction, rank or "alive" status. A few weeks of data cannot support one (Requirement 14), and a verdict on a moving window invites optional stopping.
3. **The Vigil starts after the final evaluation.** The Machine's continued walk-forward (pre-registration A3) trains on 2024–2026 labels, which are sealed until then (Requirement 3).
4. **Futures for all Players.** The owner's instruction; it also lets SHORT-only rules trade, where spot mode would make them always FLAT.
5. **One chain per asset.** Candles, funding, models, decisions and settlements share one ordered chain, so the decision-before-candle order (Requirement 6.2) is checkable inside one file.
6. **No clock in the core.** The next files to try follow from the Ledger; a re-run is idempotent and a test can replay any arrival order.

## Open questions for the owner

Each has a recommendation; design.md has the comparison.

1. **Chance scheme.** Recommended: the window-matched Twin with a 50/50 Coin per Window (design.md, "Chance: options compared", option C). Alternatives: a plain 50/50 daily flip (A) or a daily flip with direction frequencies matched to the Astrologer (B). A and B change position far more often than any rule and lose about 0.15% of equity per day to costs at 50/50 (about −8% over 8 weeks, Example E2), so they would make every rule look good for a reason unrelated to astrology; B also collapses into the rule itself for the four one-direction rules.
2. **Salt.** Recommended: the fixed string `astral-autopsy-vigil-2026`, written here before any live data exists. Alternative: a value that is unknown when the Pre-registration file is committed (design.md, "Salt").
3. **Settlement source.** Recommended: Final only from the monthly Funding file, with a Provisional layer that is never written to the Ledger (option A). It keeps the steering's data-source rule and works from any runner, but a Day becomes Final 1 to about 32 days after it ends, so by 2027-01-29 only December 2026 will be Final. Alternatives: the public `fapi` funding endpoint (B; daily, but likely blocked on US runners, and a steering change), or both (C).
4. **Machine publication lag.** Recommended: 0 days (the pre-registered procedure, unchanged); the first Day of each month is then decided by a model that needs that Day's open and is published after its fill, flagged `after_day_close`, and checkable by replay. Alternative: 1 or 2 days, so that every Machine Decision is public before its fill, at the cost of a small change to a pre-registered setting.
5. **Runner.** Recommended: GitHub Actions if the reachability workflow (extended with the ephemeris URL) shows HTTP 200 for every needed URL; otherwise the home-server cron with a deploy key.
6. **Final evaluation record.** The final evaluation's output path is not fixed in any spec yet. Proposed: the committed final test report JSON; its path and sha256 go into the Pre-registration file. Please name the file when the final evaluation exists.
7. **Go-live day and end.** Proposed: `goes_live_on` = the day the Pre-registration file is committed, after the final evaluation; `ends_on` empty (the Vigil runs while the runner runs), or 2027-01-31 if a fixed end is wanted.
8. **Effect-size reading.** Recommended: the generous reading of Requirement 14.4 (cited annual figure / 252 taken as the rule's own daily edge), so that "at least N days" is a true lower bound. A stricter reading (for example half the lunar difference, or / 365) would raise N by a factor of 2 to 4.
9. **Ledger in the public site.** Recommended: publish the Ledger (it contains daily OHLC values of public Binance files, as the site's charts already do) so anyone can verify the chain.
10. **Branch protection.** Recommended: protect `main` against force pushes. A hash chain detects an edit of one Entry; only git history on GitHub shows that the whole chain was not rebuilt.
11. **Structure steering.** The three new modules (`vigil`, `vigil_fetch`, `vigil_store`) and `data/live-cache/` need an entry in `.kiro/steering/structure.md`, and the network rule in tech.md needs one line for `vigil_fetch`. Please approve the edit.
