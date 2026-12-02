# Design Document: vigil

Entertainment and educational project. **Not financial advice.** There is no scientific evidence that astrology predicts returns. Paper trading only: no exchange accounts, no API keys, no order endpoints. The Vigil simulates paper accounts on public daily files.

This design, like requirements.md, is written before the Vigil goes live. It contains no live result and no test-period result, and it must never be updated with one.

## What makes this hard

1. **History must be append-only, and that must be checkable.** A daily job that recomputes everything can silently change yesterday (a library update, a re-downloaded file, a bug fix). The Vigil needs per-entry hashes in a chain, a full replay on every run that must reproduce the stored entries exactly, and a refusal to write anything when they differ.
2. **Funding is monthly only.** Step 0 measured that data.binance.vision has no daily funding files. A futures day cannot be final until its month's funding file appears, a lag of 1 to about 32 days. Mixing estimated funding into final history would break append-only; leaving the last weeks blank would leave act 6 almost empty during the hackathon window.
3. **Decisions must come before the data they trade on.** Rules and Chance depend only on the sky and a hash, so they can be published days ahead. The Machine needs `O(m_M)`, the open of the first Day of the month, which is only in the daily file published about 2 hours after that Day ends, which is after the fill instant of that Day's decision (00:00 UTC of the next Day). The order must be pinned and checkable without a clock.
4. **The seal.** The Machine's continued walk-forward trains on 2020 to the present, which includes the sealed 2024–2026 test period. No code path may read it before the final evaluation. The Vigil must refuse to start, before any I/O, unless the final evaluation record exists.
5. **Live start boundaries.** The engine's Day 0 is FLAT and only validated, but it is still a candle that gets read. If the live start were 2026-11-01, Day 0 would be 2026-10-31, a sealed Day. The anchor must be the go-live day `G ≥ 2026-11-01`, with the live start `L = G + 1`.
6. **A fair Chance.** A fresh daily coin flip changes position on about half of the Days and pays about 0.30% of equity per reversal. That is a cost drag of about 42% a year at 1x (Example E2), far more than any rule pays. A Chance built that way loses for a reason unrelated to astrology and would make every rule look good. Matching only direction frequencies does not fix turnover, and for the four one-direction rules it reproduces the rule exactly.
7. **The salt.** A public seeded coin must be fixed before live prices exist, and must not be chosen to favour or disfavour anyone.
8. **Prefix stability of the engine.** Settling Day `s` by running the engine on `[G, s]` and later on `[G, s']` must give bit-identical values for Days `≤ s`, otherwise a re-run "rewrites" history through floating point. The kernel uses `cumsum`, `cumprod` and `maximum.accumulate`, which are sequential in numpy, so prefixes should be stable; this is a property test, not an assumption.
9. **Late, missing and changed files.** Upstream can be late, return 404, serve a file that fails its checksum, or later republish a file. The job must do nothing on a missing file, fail without writing on a bad file, never skip a Day, and never re-read a Day it has already recorded.
10. **Idempotency on an ephemeral runner.** A GitHub runner starts empty each day. The job must re-derive everything it needs from the committed Ledger plus files that it can verify against hashes recorded in the Ledger.
11. **A few weeks prove nothing.** With BTC's daily s.d. of about 3.6%, 56 days can only resolve a mean edge of about 1.36% per day; the literature claims about 0.013% per trading day. The site must say so in numbers computed in Python, and no sentence may suggest a live leader.
12. **Runner reachability.** Step 0 measured from a non-US machine only. GitHub-hosted runners have US addresses; `fapi.binance.com` likely answers 451 there, and data.binance.vision and the JPL ephemeris host are unmeasured from a runner.
13. **GitHub Actions details.** A push made with the workflow's own token does not start other workflows (GitHub documents this for `GITHUB_TOKEN`), so a separate Pages workflow triggered by push would not run. Scheduled runs can be delayed. Both shape the runner design.

## What a simple solution would miss

A simple job ("download today's candle, run the backtest from the live start, overwrite `live.json`, commit") would: let any change silently rewrite past days; mix provisional funding into history or block on it; give the Machine a model that uses the open of the Day it is deciding without recording that; read sealed data before the final evaluation; start Day 0 inside the sealed period; use a daily coin whose costs decide the comparison; depend on the clock and so be impossible to replay in a test; overwrite on a partial download; and print a curve that invites "the Astrologer is ahead". Each of these is a requirement with a test, so this is not a simple task.

## Timeline of one live Day

Measured on 2026-12-02 (step 0): the daily Candle file of 2026-11-30 was published at 2026-12-01 01:48 UTC; the monthly Funding file of 2026-11 existed at 2026-12-02 01:40 UTC. The exact publication hour of monthly funding files is not measured.

```
Day s (UTC)        00:00 ───────────────── 24:00 = 00:00 of s+1 ─── ~02:00 ─────── early next month
                   open of s                decision of s taken      Candle file s     Funding file of month(s)
                   (fill of decision s-1)   fill at open of s+1      published         published
                                                                     -> candle Entry   -> funding_month Entry
                                                                                       -> settled Entries of month(s)
```

Settlement lag (option A): Day 2026-12-01 becomes Final when the Funding file of 2026-12 appears (about 2027-01-01 or 02), a lag of about 31 days; Day 2026-12-31 becomes Final about 1 to 2 days after it ends. Until then the Day is Provisional.

## Architecture

```
runner (Actions cron or home cron)                     not part of the package
  uv run python -m astral_autopsy live-update
  git add web/data/live && commit && push (only on exit 0)
  [Actions only] build site and deploy Pages in the same workflow

cli live-update                                        orchestration
  1 gate: vigil.yaml strict parse, astrologer.yaml sha256, final evaluation record sha256,
          versions (sklearn, numpy, pandas), output paths                 -> exit 4
  2 vigil_store.load_ledgers -> verify chain (seq, prev, hash, genesis)   -> exit 3
  3 vigil_store.load_prelive_sources (verified against genesis; unseal_test=True here only)
  4 vigil.replay(inputs) == stored derived entries                       -> exit 3
  5 loop per asset (vigil_fetch for new files; vigil.step for each new file)
       candle(d) -> model(M) if d == m_M -> decisions up to d + H -> funding_month(M) -> settled(...)
                                                                         -> exit 2 on bad data, 0 on 404
  6 vigil.exports(ledgers) -> index.json, <SYMBOL>.json, tomorrow.json, detection.json
  7 vigil_store.write_atomic(ledgers, exports)

vigil (pure)            players, coin, decisions, model plan, settlement via engine.run,
                        replay, detection limits, generated texts (via seance templates)
vigil_fetch (network)   allowlisted HTTPS GET into the cache, 404 -> Missing, size cap, no redirects
vigil_store (files)     ledger read/verify/append, cache paths, pre-live sources, atomic writes
```

Dependency direction (structure steering, extended; owner approval needed, open question 11): `vigil` depends on `rules`, `sky`, `machine`, `engine`, `report` (constants and `test_key` format only) and `seance`; it does no I/O. `vigil_fetch` depends on nothing in the package. `vigil_store` depends on `market` (parsing and checksum functions) and `vigil` types. `cli` orchestrates. `export.py` is not touched by this spec.

## Pre-registration file

`rules/vigil.yaml`, committed on or before `goes_live_on`. Values marked "owner" are open questions; the values shown are the recommendations.

```yaml
version: 1
preregistered_on: "YYYY-MM-DD"          # <= goes_live_on
goes_live_on: "YYYY-MM-DD"              # G, >= 2026-11-01, after the final evaluation (owner)
live_start: "YYYY-MM-DD"                # L = G + 1
ends_on: null                           # owner: null or a date
assets: [BTCUSDT, ETHUSDT]
astrologer_rules:
  path: rules/astrologer.yaml
  sha256: "<hex>"
machine:
  procedure: docs/preregistration-2026-12-02-machine.md   # section A, rows 2-6
  sklearn_version: "1.9.1"
  publication_lag_days: 0               # owner (open question 4)
chance:
  scheme: window_twin                   # owner (open question 1)
  coin: "sha256(salt|asset|source_rule_id|YYYY-MM-DD)[0] >> 7; 1 = LONG, 0 = SHORT"
  salt: "astral-autopsy-vigil-2026"     # owner (open question 2)
engine:
  mode: futures
  leverages: [1, 2, 3]
  reference_leverage: 1
  commission: 0.001
  slippage: 0.0005
  initial_equity: 10000
settlement: monthly_funding_file        # owner (open question 3)
decision_horizon_days: 7
detection:
  power_z: 2.8                          # report.POWER_Z
  trading_days_per_year: 252
  sigma:                                # copied from the committed development report
    BTCUSDT: {value: <float>, source: "results/dev-report-....json, sigma_asset"}
    ETHUSDT: {value: <float>, source: "..."}
  claims:
    lunar-new-long-full-short: {annual: 0.05, source: "Yuan, Zheng & Zhu, Are investors moonstruck? (3-5%/yr, upper end); docs/astrologer-sources.md"}
    mercury-retrograde-short: {annual: 0.0333, source: "Long Live Hermes! Mercury Retrograde and Equity Prices, via AAII; docs/astrologer-sources.md"}
final_evaluation_record:
  path: "<owner, open question 6>"
  sha256: "<hex>"
```

Why `preregistered_on ≤ goes_live_on` and `L = G + 1`: the first live position is held on `L`, decided at the close of `G`. Committing the file on `G` at the latest means it is public before the first decision instant (00:00 UTC of `L`).

## Players

Per asset, in this fixed file order (never sorted by result):

| Player id | Positions | Notes |
|---|---|---|
| `astrologer\|lunar-new-long-full-short` | rules module | always in a window (LONG or SHORT) |
| `chance\|lunar-new-long-full-short` | Twin | |
| `astrologer\|mercury-retrograde-short` | rules module | SHORT-only |
| `chance\|mercury-retrograde-short` | Twin | |
| `astrologer\|lunar-eclipse-bearish-window` | rules module | SHORT-only |
| `chance\|lunar-eclipse-bearish-window` | Twin | |
| `astrologer\|venus-jupiter-benefic-long` | rules module | LONG-only |
| `chance\|venus-jupiter-benefic-long` | Twin | |
| `astrologer\|mars-saturn-hard-aspect-short` | rules module | SHORT-only |
| `chance\|mars-saturn-hard-aspect-short` | Twin | |
| `machine\|machine` | continued walk-forward | |
| `chance\|machine` | Twin | |
| `reference\|buy-and-hold` | LONG every Day | reference, not a Player in text |

13 accounts × 3 leverages × 2 assets = 78 engine runs per settlement pass, each on at most a few hundred Days. All futures mode, same costs and funding.

Rule positions come from the rules module's Positions-frame function exactly as the dev-report CLI builds them, with the sky detected over `[G − SKY_MARGIN_DAYS, last Day + decision_horizon_days + SKY_MARGIN_DAYS]` as the rules spec requires.

## Chance: options compared

All options use the same Coin (`sha256(message)[0] >> 7`), the same engine, futures, 1x reference, the same costs. They differ in when the Coin is used.

| | A. Plain 50/50 daily flip | B. Frequency-matched daily flip | C. Window-matched Twin (recommended) | D. Turnover-matched Markov flip |
|---|---|---|---|---|
| Definition | Each Day: LONG or SHORT, 50/50 | Each Day: LONG/SHORT/FLAT with the Astrologer's long-run shares | FLAT exactly when the source is FLAT; at each Window opening of the source, LONG/SHORT by Coin, held for the Window | Switch with probability equal to the source's long-run change rate; direction by Coin |
| Exposure (non-FLAT Days) | 100% | matched on average | identical to the source | matched on average |
| Turnover | about 0.5 reversals per Day | `1 − Σp²` changes per Day | identical for separated Windows; lower for back-to-back Windows (see below) | matched on average |
| Cost drag at 1x, 365 Days | about −42% (E2) | Mercury-like shares (S 0.2, F 0.8): about −16% vs the rule's about −1% | same as the source, or a little less | about the source's |
| Timing / volatility exposure | unrelated | unrelated | same Days as the source | unrelated, random |
| One-direction rules | fine | **degenerate**: per-rule shares give P(SHORT) = share, P(LONG) = 0, so the twin is a reshuffled copy that can never go LONG; pooled shares mix rules (against "one rule per test") | fine: the Coin can turn a SHORT-only window LONG | fine |
| What a difference means | mostly costs | mostly costs and timing | **direction only**, which is what the astrological claim is about | direction and timing |
| Owner's options | named | named | the variant the owner suggested (flip only when the source opens a Window) | an extra variant |

**Recommendation: C, the window-matched Twin with a 50/50 Coin.** Reasons:

1. It holds everything fixed except the claim. The rule says "SHORT while Mercury is retrograde"; its Twin is in the market on the same Days, with the same fills on the same opens and the same funding Days, and differs only in the sign. A gap between the two is then about direction, not about costs or exposure.
2. A and B pay costs no rule pays. Their curves fall steadily, so every rule would sit above them for a reason unrelated to astrology. On a live chart a visitor would read that as "astrology beats chance".
3. B is not defined sensibly for the four one-direction rules (see the table), and a pooled B breaks "one rule per test".
4. 50/50 rather than frequency-matched direction, because the question is whether the rule knows the direction. A Twin that copies the rule's direction share copies the rule.
5. It matches the Chance of acts 2–5 in spirit: there the null keeps the rule's windows and moves them in time (circular shift); live, time cannot be shifted, so the Twin keeps the windows and randomises the sign.

**Known asymmetry of C.** When the source has back-to-back Windows of opposite sign (the lunar rule at every quarter Moon, about 24.7 reversals a year, and the Machine), the source reverses at each boundary but the Twin reverses only when consecutive Coins differ, on average half of the time. The Twin then pays about 12 fewer reversals a year, about 3.7% of equity a year at 1x (0.30% each), about 0.6% over 8 weeks. This favours Chance, so it can only make a rule look worse, never better. It cannot be removed without a change to the engine (a forced re-entry), which is out of scope.

**One Twin per source.** Requirements 4.1 and 5 give every Astrologer rule and the Machine their own Twin (6 per asset). A single shared Chance account could not match five different window calendars at once.

### Salt

The Salt is published in the Pre-registration file. Its only role is to make the Coin sequence fixed and public before any live price exists.

- **Recommended: a fixed, meaningful string** (`astral-autopsy-vigil-2026`), written into this design now, before any live data. Future prices are unknown when it is fixed, so it cannot be chosen against them. It could in principle be chosen to make a Twin's early Coins equal or opposite to its rule's directions; writing the string into the spec today, before anyone has computed a single Coin, closes that door, and a test pins the string.
- **Alternative: a value unknown at commit time**, for example the sha256 digest in the `.CHECKSUM` of a Candle file published after the commit. It removes even the theoretical choice, but makes the Coins of the first Days unknown until that file exists, and ties the Coin to market data. Not recommended.

## Machine: monthly retraining and publication lag

The model that decides Day `s` is the walk-forward model of Model month `M(s) = month(s − K)`, with `K = publication_lag_days`, fitted on rows `t ≤ m_M − 2` of the expanding window from 2020-01-01 (machine spec, pre-registration A2, A3). The last label it needs is `y_{m_M − 2} = [O(m_M) > O(m_M − 1)]`, so it can be fitted once the candle of Day `m_M` is known: after the Candle file of `m_M` is published, about 02:00 UTC of `m_M + 1`.

- **K = 0 (recommended): the pre-registered procedure, unchanged.** Model `M` decides Days `m_M .. end of M`. The Decision of Day `m_M` fills at the open of `m_M + 1` (00:00 UTC), but the model needs a file published about 2 h later. That Decision is therefore public only after its fill. It is not look-ahead in the information sense: `O(m_M)` happened 24 h before the decision instant, and the model uses nothing later, which a replay of the Ledger proves. The Entry carries `after_day_close: true`, and act 6 shows "pending" for that Day until it is published. This affects one Day per month per asset.
- **K = 1 or 2:** every Machine Decision is public before its fill (about 22 h or 46 h of slack), but the Day-to-model mapping differs from the pre-registered one by K Days a month. A change to a pre-registered setting, made before any live result.

The recommendation is K = 0 because the owner asked for the pre-registered procedure and because replay, not a timestamp, is the Vigil's proof of no look-ahead.

**Training rows.** Days `< G` come from the Pre-live sources (monthly kline files 2020-01 to the month before `G`, daily Candle files of `G`'s month before `G`), verified against the sha256 list in the Genesis entry. Days `≥ G` come from the Ledger's `candle` Entries. Features are `machine.sky_features` with the eclipse margins the machine spec requires. Labels are `machine.labels` on the joined open series. The model Entry stores the tree structure and `LearnedRule.to_dict()` of every leaf, so the horoscope text of any Decision can be shown and re-checked.

## Settlement: options compared

| | A. Monthly Funding file only (recommended) | B. `fapi` public funding endpoint | C. Hybrid |
|---|---|---|---|
| Source | `data/futures/um/monthly/fundingRate/...zip` with `.CHECKSUM` | `fapi.binance.com/fapi/v1/fundingRate` (public, no key) | B for provisional, A for final |
| Final lag | 1 to about 32 Days | about 2 h | A's lag for final |
| Checksum | yes | no (a JSON response) | final yes |
| Steering | matches tech.md ("from data.binance.vision public files") | **needs a steering change** | needs a steering change |
| Reachability | step 0: 200 from here; runner unmeasured | 200 from here; binance.com hosts are known to answer 451 to US addresses | as B |
| Revisions | file fixed once published | values could differ from the later monthly file; append-only would then hold the first value forever | needs a reconcile rule when they differ |
| Code | one parser (market's) | a second parser and a host outside the allowlist | both |
| What act 6 shows by 2027-01-29 | Final through 2026-12-31 (once the 2026-12 file appears), January Provisional | Final up to yesterday | Final through December, January Provisional with fapi funding |

**Recommendation: A.** It keeps the steering's single data source, every Final input is checksummed, it works from any runner that reaches data.binance.vision, and a Final value can never need correcting. The cost is the lag: during the hackathon window most of the live curve is Provisional. That is acceptable if it is labelled, and the Provisional error is small and bounded: it is exactly the Day's funding, `units × open × funding_rate_sum`, typically about 0.01% three times a day at 1x (Example E5 shows 0.01% of equity for one Day). B and C trade a simpler story for a second source, a likely block on US runners and a steering change.

**Provisional layer (A).** On every run the engine is run once more on `[G, last candle Day]` with Final funding where known and funding 0 on Provisional days. Only the Live exports contain these values, each Day flagged `provisional: true`. Because the engine is causal and prefix-stable, the Final Days of that run equal the `settled` Entries; a test checks it (P10).

## The ledger

One file per asset, `web/data/live/ledger/<SYMBOL>.jsonl`. One Entry per line, canonical JSON (Requirement 10.1). Floats are written with Python's shortest round-trip `repr`, so a value read back is bit-identical.

```
{"seq":0,"type":"genesis","prev":"<sha256 of rules/vigil.yaml bytes>","asset":"BTCUSDT","goes_live_on":"2026-12-05",
 "live_start":"2026-12-06","prereg_sha256":"...","astrologer_sha256":"...","final_evaluation_sha256":"...",
 "versions":{"astral_autopsy":"...","numpy":"...","pandas":"...","sklearn":"1.9.1"},"de421_sha256":"...",
 "prelive_sources":[{"name":"BTCUSDT-1d-2020-01.zip","sha256":"..."}, ...],"hash":"..."}
{"seq":1,"type":"decisions","prev":"...","players":{"astrologer|mercury-retrograde-short":{"day_utc":"2026-12-05",
 "position":"FLAT","reason_event_id":null,"text_key":"..."}, ...},"after_day_close":false,"hash":"..."}
{"seq":9,"type":"candle","prev":"...","day_utc":"2026-12-05","open":...,"high":...,"low":...,"close":...,
 "file":"BTCUSDT-1d-2026-12-05.zip","file_sha256":"...","hash":"..."}
{"seq":40,"type":"model","prev":"...","model_id":"wf-2027-01","train_last_day_utc":"2026-12-30","n_train":...,
 "N1":...,"N0":...,"structure":{...},"rules":[...],"sklearn_version":"1.9.1","hash":"..."}
{"seq":52,"type":"funding_month","prev":"...","month":"2026-12","file":"BTCUSDT-fundingRate-2026-12.zip",
 "file_sha256":"...","days":[{"day_utc":"2026-12-05","funding_rate_sum":...,"n_events":3}, ...],"hash":"..."}
{"seq":53,"type":"settled","prev":"...","day_utc":"2026-12-06","refs":{"candle":"<hash>","funding_month":"<hash>"},
 "players":{"astrologer|mercury-retrograde-short":{"1":{"equity":...,"return":...,"held":"SHORT","units":...,
 "fills":[...],"liquidation":null},"2":{...},"3":{...}}, ...},"hash":"..."}
```

(Day and `seq` values above are illustrative; the shape is the contract.) A `decisions` Entry holds one or more Decision Days for a group of Players: either the Astrologer rules with their Twins, or the Machine with its Twin. Each `(Player, Day)` Decision appears in exactly one Entry.

The Genesis entry's `prev` binds the chain to the exact bytes of the Pre-registration file. `funding_month` Entries store only Days `≥ G`.

### One run, per asset

```
entries = verify_chain(read ledger)                         # seq, prev, hash, genesis values -> exit 3
if entries is empty: entries = [genesis(prelive sources)]  # first run, on or before G
check replay(entries) == entries                           # exit 3 on any difference
append decisions for Days up to (last candle Day or G-1) + H that are not yet decided
loop:
    d = next Day after the last candle Entry (G if none); stop if d > ends_on
    fetch Candle file d -> 404: break (exit 0) | bad: abort asset (exit 2)
    append candle(d)
    if d == m_M for some M and model M not yet in entries: append model(M)
    append decisions for every Player and Day <= d + H whose inputs now exist and that are not yet decided,
        flag after_day_close when the Day's own candle is already in the chain
for each month M of an unsettled candle Day, oldest first:
    fetch Funding file M -> 404: stop | bad: abort asset (exit 2)
    append funding_month(M)
append settled(s) for every s with candle(s) and funding(month s), in Day order (one engine run on [G, s_max])
```

The order of `append` calls is the whole proof of Requirement 6.2: the Decision of Day `s` needs either nothing from the market (rules, their Twins) or the candle of `m_{M(s)} ≤ s` (Machine), so it is appended before the loop reaches `candle(s + 1)`.

### Replay

`vigil.replay` takes only the input Entries (`genesis`, `candle`, `funding_month`), the Pre-registration file, the ephemeris and the Pre-live sources, and rebuilds the full list of Entries by running the loop above over the recorded inputs in their recorded order. The rebuilt list must equal the stored list exactly (same Entries, same order, same bytes). This one check covers: no rewrite, no code drift, no version drift, no look-ahead (the rebuilt Decisions see only what the recorded order allowed).

If a pinned library changes (for example scikit-learn), the replay of `model` Entries may differ; the gate of Requirement 4.5 stops the run before that.

## URL allowlist

The fetch module accepts only these prefixes, followed by the expected file name pattern:

- `https://data.binance.vision/data/spot/daily/klines/{BTCUSDT|ETHUSDT}/1d/` (`<SYMBOL>-1d-YYYY-MM-DD.zip` and `.zip.CHECKSUM`)
- `https://data.binance.vision/data/spot/monthly/klines/{BTCUSDT|ETHUSDT}/1d/` (`<SYMBOL>-1d-YYYY-MM.zip` and `.CHECKSUM`, Pre-live sources only)
- `https://data.binance.vision/data/futures/um/monthly/fundingRate/{BTCUSDT|ETHUSDT}/` (`<SYMBOL>-fundingRate-YYYY-MM.zip` and `.CHECKSUM`)

The ephemeris stays with `sky_ephemeris` (its existing JPL URL). Requests: `GET` only, timeout 30 s, response size cap 5 MB, redirects refused, no headers beyond a fixed `User-Agent: astral-autopsy-vigil`. A 404 is `Missing`; anything else that is not 200 is an error.

The cache (`data/live-cache/`, gitignored) mirrors the URL path. A cached file is reused only if it passes its checksum; a file already recorded in the Ledger is never downloaded again (its values are in the Ledger).

## Live exports

All files are written with `json.dumps(..., sort_keys=True, indent=None, separators=(",", ":"), allow_nan=False)` and a trailing newline. Equity is exported as a multiple of the starting stake with the app data contract's rounding, plus Display strings for every number shown as text.

- `index.json` (`schema: "live-index"`): disclaimer; `goes_live_on`, `live_start`, `ends_on`; per asset `entries`, `chain_tip`, `last_candle_day`, `last_final_day`, `ledger` path and sha256; the list of the other live files with sha256 and size; the Pre-registration file path and sha256; `live_build_id`.
- `<SYMBOL>.json` (`schema: "live-asset"`): `days` from `G`; `provisional` flags; per Player in file order: `id`, `kind`, `twin_of`, `held`, `equity` per leverage, `liquidation` per leverage, trades with reason ids; the latest values as Display strings. No field orders Players by result.
- `tomorrow.json` (`schema: "live-tomorrow"`): the next Decision Day after the last candle Day, its Decision instant, the fill ("open of YYYY-MM-DD"), the sky at the Decision instant (as act 1's snapshot fields), and per asset and Player the position and the reason: rule and event with séance text; model id, leaf and horoscope text; Coin message and digest. A missing Decision: `{"status": "pending", "waits_for": "<file name>"}`.
- `detection.json` (`schema: "live-detection"`): `power_z`, `sigma` per asset with source; per asset and Player the series `n` and `mde_pct` per Final day and the current Display string and text; per Claimed effect the per-day value, the active share `a`, `n*` per asset, years, and the text.

Size: one `settled` Entry is about 13 accounts × 3 leverages × about 80 bytes ≈ 3 KB, so the Ledger grows by about 3 KB per asset per Day (about 0.4 MB per asset for 120 Days). The Live exports without the Ledger stay well under 1 MB for 120 Days (Requirement 13.5 checks it on a synthetic Ledger). The Ledger is linked, not loaded, by the site.

## Detection limit

For a Player with `n` active Final Days: `mde(n) = POWER_Z × σ_asset / √n` per day, with `POWER_Z = 2.8 = z_{0.975} + z_{0.80} = 1.96 + 0.84` (two-sided 5%, 80% power, normal approximation), exactly the report's analytic limit. It shrinks only as `1/√n`; leverage does not change it.

For a Claimed effect `δ` per day: `n* = ceil((POWER_Z × σ_asset / δ)²)` active Days, and `years = n* / (365 × a)` calendar years, with `a` the rule's share of non-FLAT Decision Days over the development period from the sky alone.

Generous reading (open question 8): the cited annual figure divided by 252 is taken as the rule's own daily edge. For the lunar rule the cited figure is a difference between two halves of the cycle, and a long/short rule earns about half of it; for both rules, 252 trading days give a larger per-day figure than 365 calendar days. Each choice makes `δ` larger and `n*` smaller, so "at least `n*` Days" is a true lower bound under the stated approximation. Rules without a published size get the text "No published effect size exists for this rule; the vigil can only report its detection limit."

Generated texts (templates in `seance`, filled from the exported numbers; examples, numbers from E6 and E7):

- "After 56 final days, this vigil cannot see an edge smaller than 1.36% per day for this rule. A few weeks of trading cannot show an effect of the size claimed in the literature."
- "The effect claimed for Mercury retrograde in equities, about 3.33% a year (0.0132% per trading day), would need at least 591,623 retrograde days, about 1,621 years of them, before a test like this could see it."

## Language

Templates contain no comparison between Players. The forbidden-word test (Requirement 15.2) runs over every string value of every Live export built from fixture Ledgers, including a fixture in which one Player has a much higher equity than the others, to check that no template reacts to it.

## Act 6 on the site (for the app spec revision)

Stage: the act-1 wheel set to `tomorrow.json`'s sky, beside a chart of the live equity curves (selected rule, its Twin, Machine, Machine Twin, buy-and-hold reference) and, below, the detection-limit line. Steps: (1) "The oracles keep watch" (what the Vigil is, the live start, the disclaimer short form); (2) tomorrow's Decisions with reasons; (3) the curves, Final solid and Provisional dashed with the provisional label; (4) the detection-limit line and the days-needed sentences; (5) "Check the ledger" (chain tips, links, a three-line static explanation of the hash chain). Controls: asset, rule, leverage (Lookup only). State "not begun" while `data/live/index.json` is absent. The live files are not in the main `manifest.json` (they change daily, the build does not): the site fetches `data/live/index.json` with `cache: "no-cache"` and every other live file by the content hash listed there. The app spec's acts list, data contract, size budgets and static phrase check need a revision before implementation (tasks.md, task 12).

## Operations

### Runner A: GitHub Actions (only if reachability passes)

The reachability workflow must first be extended (owner approval) with the JPL ephemeris URL and the monthly spot kline URL, and run once by hand. Runner A is used only if every Vigil URL answers 200 from the runner.

Sketch of `.github/workflows/vigil.yml` (added by a task after the owner chooses A):

```yaml
on:
  schedule: [{cron: "47 2 * * *"}, {cron: "47 8 * * *"}]   # twice a day; minute 47 avoids the top-of-hour rush
  workflow_dispatch:
permissions: {contents: write, pages: write, id-token: write}
concurrency: {group: vigil, cancel-in-progress: false}
jobs:
  vigil:
    runs-on: ubuntu-latest
    timeout-minutes: 20
    steps:
      - checkout (pinned by commit SHA)
      - setup uv (pinned by commit SHA), restore cache of data/live-cache and de421.bsp
      - uv sync --frozen
      - uv run python -m astral_autopsy live-update        # exit != 0: job fails, nothing committed
      - git add web/data/live; git diff --cached --quiet || git commit -m "vigil: <SYMBOL> <last candle day> ..."; git push
      - build the site and deploy Pages in this same workflow (app spec's deploy steps)
```

Why deploy in the same workflow: a push made with `GITHUB_TOKEN` does not start other workflows, so a Pages workflow triggered by `push` would not run after the Vigil's commit. Whether a branch-based Pages build would run after such a push is unverified; the design does not rely on it. Scheduled workflows run on the default branch only, can be delayed, and GitHub disables them after a long period without repository activity in public repositories; the second daily run and `workflow_dispatch` cover delays.

### Runner B: the owner's home server

Used if a GitHub-hosted runner cannot reach the data. The owner does every step; nothing here is automated.

1. Create a key pair on the server, used for nothing else (for example `ssh-keygen -t ed25519 -f ~/.ssh/astral_vigil_deploy -C astral-vigil`).
2. In the repository settings, add the public key as a deploy key with write access, for this repository only.
3. Clone with that key (an SSH `Host` alias with `IdentityFile ~/.ssh/astral_vigil_deploy` and `IdentitiesOnly yes`), install uv, `uv sync --frozen`.
4. Add a cron entry, for example:
   `47 2,8 * * * cd /srv/astral-autopsy && flock -n /tmp/astral-vigil.lock sh -c 'git pull --ff-only && uv run python -m astral_autopsy live-update && git add web/data/live && { git diff --cached --quiet || git commit -m "vigil: update"; } && git push' >> ~/astral-vigil.log 2>&1`
5. A push with a deploy key is a normal push, so the repository's push-triggered Pages workflow runs.

The private key never enters the repository, a workflow or a secret.

### Owner checklist

1. Push the repository and keep it public until at least 2027-01-29.
2. Enable Actions. Approve the extension of `vigil-reachability.yml` (ephemeris URL, monthly spot klines) and run it once by hand; read the job summary.
3. Enable Pages (deployment from Actions).
4. Protect `main` against force pushes and deletion.
5. Choose runner A or B (open question 5). For B, create the deploy key (above).
6. After the final evaluation: fill in and commit `rules/vigil.yaml` (with the record's path and sha256) on or before `goes_live_on`, in a commit with no live data.
7. Start the first run on `G` (Actions: `workflow_dispatch`; B: run the cron command once by hand) and check that `web/data/live/ledger/*.jsonl` begins with a Genesis entry.

## Secret and endpoint scan

The test scans text files of the repository and fails on any of: `-----BEGIN [A-Z ]*PRIVATE KEY-----`, `X-MBX-APIKEY`, `api_key`, `apiKey`, `api_secret`, `secretKey`, `secret_key`, `listenKey`, `recvWindow`, `signature=`, `/api/v3/order`, `/api/v3/account`, `/api/v3/myTrades`, `/fapi/v1/order`, `/fapi/v2/account`, `/fapi/v1/userTrades`, `/sapi/`, `ghp_[A-Za-z0-9]{36}`, `github_pat_`, `AKIA[0-9A-Z]{16}`. The patterns are built in the test by string concatenation so the test file does not match itself. Files that must name a pattern to block it (for example the `.kiro/hooks/` command filter) are listed in an explicit, reviewed allowlist in the test; any other match fails.

## Correctness properties

- **P1 Append-only.** For any sequence of runs on growing Upstream states, each Ledger before a run is a byte prefix of the Ledger after it.
- **P2 Idempotent.** Two runs on the same Upstream state give byte-identical Ledgers and Live exports; the second appends nothing.
- **P3 Batching-independent.** Processing `k` new Days in one run or in `k` runs gives the same files.
- **P4 Tamper-evident.** Changing, deleting, inserting or reordering any Entry, or any byte of one, makes the next run exit 3 and write nothing.
- **P5 Replay equality.** Rebuilding all derived Entries from the input Entries gives the stored Entries exactly.
- **P6 Prefix stability.** `engine.run` on `[G, s]` and on `[G, s']`, `s ≤ s'`, give bit-identical equity, returns, held positions and fills for Days `≤ s`, at leverage 1, 2 and 3, including liquidations.
- **P7 Decision before candle.** For every Player and Day `s`, its Decision precedes `candle(s + 1)` in the Ledger; `after_day_close` is set exactly when it follows `candle(s)`.
- **P8 Machine sees no future label.** The model of month `M` is fitted on rows `t ≤ m_M − 2` and its training inputs contain no candle after `m_M`.
- **P9 Twin.** A Twin is non-FLAT exactly where its source is, constant within a source Window, and changes sign only at a Window opening.
- **P10 Final/provisional separation.** No Ledger value depends on a funding value of 0 substituted for an unpublished Day; the Final part of the Live exports equals the `settled` Entries.
- **P11 Missing file.** A 404 for the next file leaves the Ledger and exports unchanged except that a first run writes its Genesis and initial Decisions.
- **P12 Seal.** Without a valid Final evaluation record, no network call and no market or cache file access happen.
- **P13 Dates.** `G ≥ 2026-11-01`, `L = G + 1`, and no exported or Ledger value is indexed by a Day before `G`.
- **P14 Detection.** `mde(n)` is strictly decreasing in `n` and scales as `1/√n` and linearly in `σ`; `n*` is the formula of the Detection limit section.
- **P15 Words.** No forbidden word in any string value of the Live exports.
- **P16 No keys, no orders.** The scan and the AST network check pass.

## Hand-computed examples

**E1. Live dates.** Take `G = 2026-12-05` (illustrative). Then `L = 2026-12-06`. The engine index starts at 2026-12-05 (Day 0, FLAT, equity 10 000). The first Decision is the one of Day 2026-12-05, taken at 2026-12-06 00:00 UTC, filled at the open of 2026-12-06. The first live return is that of 2026-12-06. A file with `goes_live_on: 2026-10-31` is rejected (Day 0 would be sealed); `2026-11-01` is accepted.

**E2. Chance costs.** Engine cost factors: `kb = s + c(1 + s) = 0.0005 + 0.001 × 1.0005 = 0.0015005`, `ks = s + c(1 − s) = 0.0014995`. One reversal (close plus open on the same open) costs about `kb + ks = 0.0030` of equity.
- A, 50/50 daily: a reversal on half of the Days, about 0.0015 a Day. Over 56 Days: `exp(56 × ln(1 − 0.0015)) = exp(−0.08406) ≈ 0.919`, about −8.1%. Over 365 Days: `exp(−0.5479) ≈ 0.578`, about −42%.
- Lunar rule: 2 reversals per synodic month, `2 × 365.25 / 29.53 ≈ 24.7` a year, about `24.7 × 0.0030 ≈ 7.4%` a year.
- Mercury rule: about 3.25 retrograde windows a year (13 in 2020–2023), 2 fills each at about 0.0015: about 1.0% a year.
- B with Mercury-like shares (SHORT 0.2, FLAT 0.8): change probability `1 − (0.2² + 0.8²) = 0.32` a Day, one fill each (about 0.0015): about 0.048% a Day, about 16% a year.
- C: equal to the source for separated Windows; for the lunar rule about half the reversals, about 3.7% a year less than the rule.

**E3. Coin test vectors.** With the standard SHA-256 test vectors (FIPS 180-2): `sha256("abc") = ba7816bf…` → first byte `0xba = 186` → `186 >> 7 = 1` → LONG. `sha256("abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq") = 248d6a61…` → `0x24 = 36` → `0` → SHORT. The message for the Mercury Twin on BTCUSDT on 2026-12-07 with the recommended Salt is the exact string `astral-autopsy-vigil-2026|BTCUSDT|mercury-retrograde-short|2026-12-07`; the test checks the string and the bit extraction, not a digest computed by hand.

**E4. Twin construction.** Source positions on Days `s0..s9` (with `s0 = G`): `FLAT, SHORT, SHORT, SHORT, FLAT, FLAT, SHORT, SHORT, FLAT, FLAT`. Windows open on `s1` and `s6`. With Coins `1` on `s1` and `0` on `s6`, the Twin is `FLAT, LONG, LONG, LONG, FLAT, FLAT, SHORT, SHORT, FLAT, FLAT`. Lunar-like source `LONG, LONG, SHORT, SHORT, SHORT, LONG` (`s0 = G` opens a Window because it is the first Day): openings on `s0, s2, s5`; Coins `0, 0, 1` give `SHORT, SHORT, SHORT, SHORT, SHORT, LONG`. The source changes position twice (on `s2` and `s5`), the Twin once (on `s5`), which is the asymmetry of option C.

**E5. One Final Day against its Provisional value.** Day 0 = `G` (any valid candle). Day 1: `O = 100`, `H = 103`, `Lo = 99`, `C = 102`; Decision of Day 0 = LONG; leverage 1; funding of Day 1 `f = 0.0001`. Engine: `base = 1 / (1 + kb) = 1 / 1.0015005 = 0.99850175`; equity after entry `10 000 × base = 9 985.0175`; units `q = 10 000 × base / 100 = 99.850175`; price P/L `q × (C − O) = 199.70035`; funding `q × O × f = 0.99850175`. Final equity at the close: `9 985.0175 + 199.70035 − 0.99850 = 10 183.719`. The liquidation price `Oa + S − Oa / L = 100 + 0.01 − 100 = 0.01` is below the low, so no liquidation. Provisional (funding 0): `10 184.718`. The difference `0.9985` is exactly the Day's funding; equity as a multiple: 1.01837 Final, 1.01847 Provisional.

**E6. Detection limit.** BTC with `σ = 3.63%` (the brief's development-period figure; the Pre-registration file uses the dev report's value): `mde(28) = 2.8 × 3.63 / √28 = 10.164 / 5.2915 = 1.92%` per day; `mde(56) = 10.164 / 7.4833 = 1.36%`; `mde(365) = 10.164 / 19.105 = 0.53%`. The same limit as an annualised Sharpe ratio is about `2.8 × √(365 / n)`: 7.1 after 56 Days, 2.8 after a year.

**E7. Days needed.** Mercury retrograde: `δ = 0.0333 / 252 = 0.000132143` per day; BTC `n* = (0.10164 / 0.000132143)² = 769.17² ≈ 591 623` retrograde Days, about 1 621 years of them; with the development-period active share `a = 288 / 1461 = 0.197`, about 8 200 calendar years. Lunar rule (5%/yr): `δ = 0.05 / 252 = 0.000198413`; `n* = (0.10164 / 0.000198413)² = 512.27² ≈ 262 420` Days, about 719 years (`a = 1`, the rule is always in a Window). ETH (`σ = 4.74%`) multiplies each `n*` by `(4.74 / 3.63)² = 1.705`. The tests recompute these with `Fraction` from the formula and the pinned inputs; the rounded figures here are for the reader.

**E8. Machine month mapping.** Month 2027-01, `m_M = 2027-01-01`. Model `wf-2027-01` is fitted on rows `t ≤ 2026-12-30`; its last label needs `O(2027-01-01)`, in the Candle file of 2027-01-01, published about 02:00 UTC on 2027-01-02.
- K = 0: `wf-2027-01` decides 2027-01-01 to 2027-01-31. The Decision of 2027-01-01 (fill at the open of 2027-01-02, 00:00 UTC) is appended right after `candle(2027-01-01)`, so `after_day_close = true`; the Decisions of 2027-01-02 onward are appended in the same run, before `candle(2027-01-02)`, so `false`.
- K = 1: 2027-01-01 is decided by `wf-2026-12`; `wf-2027-01` decides 2027-01-02 to 2027-02-01; every flag is `false`, and the first Decision of the new model is public about 22 h before its fill.

## Changes in run 2 (2026-12-02, orchestrator's decisions)

These override the sections above where they differ. Defaults for the open questions: `docs/decisions-2026-12-02-vigil.md`.

- **No `vigil_fetch` module, no steering change.** `vigil.fetch(url, transport)` checks the allowlist (`vigil_store.is_allowed_url`, the exact file patterns of "URL allowlist") before it calls the injected transport. `vigil` imports no network library. The orchestrator asked to reuse market.py's download and host list; market.py has neither, and its tests (`test_market_imports_only_stdlib_numpy_pandas`, `test_market_has_no_print_clock_or_secrets`) forbid network imports and any `https://` string in market.py. So no helper was added to market.py, and **no default transport exists yet**. Where the one `urllib` transport lives is an owner decision (open question 11).
- **URL names and the cache reader are in `vigil_store`** (`VISION_KINDS`, `vision_relpath`, `vision_url`, `is_allowed_url`, `UpstreamCache`). Dependency direction: `vigil` imports `vigil_store` (chain functions, file types); `vigil_store` imports only `market`. This reverses the design's "`vigil_store` depends on `vigil` types" to avoid an import cycle.
- **Pre-live loader.** `vigil_store.load_prelive_sources` raises `NotImplementedError("written after the final evaluation")`. No code path names the seal opt-in and no sealed-period file is loaded anywhere. Machine training (task 9) cannot run on real data until this function is written, after the final evaluation.
- **Tail deletion.** The hash chain cannot detect the deletion of the last complete Entries: the shorter chain is valid. `vigil_store.verify_tip(entries, tip=, count=)` checks the Ledger against the Chain tip and Entry count of the last published `index.json` (Req 10.7). The CLI must call it (task 13); P4 holds only with that check.
- **`decisions` Entry shape (task 8):** `{"group": "astrologer", "decisions": [{"day_utc", "after_day_close", "players": {"astrologer|<id>": {"position", "reason_event_id", "text_key"}, "chance|<id>": {"position", "source", "coin": {"message", "digest"} | null}}}]}`. `text_key` is `<rule_id>:<position>` until the séance templates exist (task 11).
- **Funding bucketing** is `vigil.daily_funding_any`, the market module's grouping code without its Lab-range limit; it equals `market.daily_funding` bit for bit on `data/sample/`.

## Changes in run 3 (2026-12-02, tasks 9-14)

- **Fixed step order after every input Entry:** rule-group Decisions, then Machine models and Decisions, then
  funding and settlement (`vigil._after_input`), at the start of a run and after each `candle` Entry. A funding
  month is fetched for the oldest unsettled Day (months from G's month on, because Day 0 is in the engine index).
  With this fixed order one run over k Days and k runs give the same bytes, also with the Machine and settlement
  (`test_machine_batching_independent`).
- **Machine inputs are injected** (`vigil.MachineInputs`: Pre-live OHLC ending on G − 1, a feature function,
  `min_rows`). In real use these are the Pre-live loader's output, `machine.sky_features` and
  `machine.MIN_TRAIN_ROWS`; tests use a stub feature matrix, synthetic Pre-live candles from 2026-11-01 and
  `min_rows = 20`. A model's Decisions cover every Day of its month from G on, appended right after the `model` Entry.
- **Settled Days start at L** (Day G is Day 0, FLAT, equity 10 000, never a `settled` Entry). `settled` values per
  account and leverage: equity, return, held, units, the Day's fills, the liquidation of that Day (or null).
- **Replay** (`vigil.replay`) re-runs `run_asset` with an Upstream that serves the recorded input Entries in their
  recorded order and answers Missing to anything else, until no input is consumed. A Ledger whose chain was
  consistently rebuilt with one changed derived Entry is caught (`test_replay_mismatch_exit_3`).
- **E7 exact values.** The rounded figures above come from `769.17²` and `512.27²`. The exact formula with the pinned
  decimals gives `n* = 591 619` (Mercury, BTC, `(2.8 × 0.0363 × 252 / 0.0333)² = 591 618.7…`) and `n* = 262 417`
  (lunar, `512.2656² = 262 416.04…`). The tests pin the exact values and check the rounded ones within 2e-5.
- **Texts live in `vigil.py`** (no change to `seance`). Forbidden words are matched as whole words, case-insensitive,
  so "twins" does not match "wins".
- **Export display strings** are provisional (`"1.018x"`, `"1.36%"`); aligning them with the app data contract, the
  live manifest and size budgets is the next run's export-layer work. No file was written into `web/data/live/`.
- **CLI.** `live-update` resolves every path against `cli._VIGIL_ROOT` (the repository root; tests point it at a tmp
  tree). Gate order: paths, Pre-registration parse, astrologer sha256, Final evaluation record, transport (exit 4
  "no network transport is configured" unless `--offline`), scikit-learn version, every Ledger's chain, the
  published tip and count (`verify_tip`) and the Genesis version, then the Pre-live loader. The loader stub raises,
  so the command always stops there with exit 4; nothing after it can run. The steps after the gates are
  `cli.live_update_core` (replay check, run, exports, one atomic write, summary lines), tested end to end on a
  fixture cache. Exit 2 is therefore reachable only through `live_update_core` until the loader exists.
- **Secret scan allowlist** (reviewed): guard tests of other modules and purity-guard lines of other specs that name
  `api_key` (and `/api/v3/order` in `tests/test_market.py`) in order to forbid them, and this design's own pattern
  list. Matches are (file, pattern) pairs; a stale entry fails the test.
- **Measured (task 10):** full replay of a synthetic 120-Day Ledger, 2 assets, 13 accounts × 3 leverages, stub sky:
  1.6 s. Sizes: Ledgers 603 KB and 612 KB, Live exports 202 KB in total. With the real sky the replay also recomputes
  rule positions and sky features; that time is not measured.

## Changes in run 5 (2026-12-02, go-live preparation, after the single final evaluation)

- **Pre-live loader** `vigil_store.load_prelive_sources(G, record_path=, record_sha256=, cache=, data_root=)`:
  re-checks the Final evaluation record (exit 4), then per asset hashes the Lab-range monthly kline files against
  their `.CHECKSUM` (`lab_kline_manifest`) before and after one `market.load_ohlcv(..., unseal_test=True)` over
  `[DEV_START, TEST_END)` (klines only: the Machine needs no sealed funding), and reads the daily Candle files of
  `[TEST_END, G)` through the Vigil cache. Returns OHLC to `G − 1` and the `(name, sha256)` list for the Genesis
  entry. A daily file not yet published is `PreliveMissing` (exit 2, nothing written). It is the second and last
  Seal lift in the package; tests pin both by AST and inject loaders, with the real readers patched to raise.
- **Allowlist reduced** to daily spot klines 1d and monthly USD-M funding (each with `.CHECKSUM`) on
  data.binance.vision; monthly klines removed (the Lab range comes from the market data root, see
  `docs/VIGIL-GO-LIVE.md`, "Open point"). The transport (`vigil_store.UrllibTransport`) also allows exactly the JPL
  de421 URL (cap 18 MB) for `vigil_store.ensure_ephemeris`; `vigil.fetch` still refuses it. This replaces the
  sentence "The ephemeris stays with `sky_ephemeris`" of "URL allowlist" for the Vigil's runs; `sky_ephemeris`
  itself is unchanged.
- **Transport**: `urllib.request` GET, HTTPS, no redirect handler (3xx and a changed final URL are refused), no
  proxy handler, Content-Length and read capped at `max_bytes + 1`, only `User-Agent: astral-autopsy-vigil`; it
  re-checks its allowlist and headers before opening. Tested with a fake opener; the no-network fixture stays.
- **Real sky adapters**: `RuleSky` (`rules.positions` on a cached Sky context covering the request plus 366 days),
  `SkyFeatures` (`machine.sky_features` over whole years from 2020-01-01, events with the 400-day eclipse margin),
  `SkySnapshot` (act-1 rounding at the Decision instant: lon10, sign, retrograde over the next day, Moon phase degree
  and name). Tests on dates after 2026-11-01 check span independence and the reference dates (Mercury retrograde
  2026-10-24..11-13, new Moon 2026-12-09 00:52 UTC, full Moon 2026-12-24 01:28 UTC).
- **Genesis**: `vigil.genesis_body` records dates, the three bound sha256 values, package/numpy/pandas/sklearn
  versions, `de421_sha256` and every Pre-live file. `check_genesis_inputs` stops a later run with exit 3 if the
  ephemeris or a Pre-live file differs.
- **CLI**: `live-update` gains `--data-root`; after the gates it loads the Pre-live sources, the ephemeris and the
  adapters and calls `live_update_core`. The "no transport configured" stop is gone (the default transport is
  `UrllibTransport`; `--offline` passes none).
- **Fixed**: `UpstreamCache` removed a cached file that failed verification even when this run had not downloaded
  it; it now removes only files it downloaded itself.

## Test plan

| Property / example | Test (tests/test_vigil.py) |
|---|---|
| P1, Req 19.1 | `test_append_only_prefix` |
| P2, Req 19.2 | `test_rerun_same_bytes_and_tip` |
| P3 | `test_prop_batching_independent` |
| P4, Req 19.3 | `test_prop_tamper_detected` |
| P5 | `test_replay_equals_stored` |
| P6, Req 19.9 | `test_prop_engine_prefix_stable` |
| P7, Req 19.8 | `test_prop_decision_before_candle`, `test_after_day_close_flags` (E8) |
| P8 | `test_machine_training_window` |
| P9, Req 19.11 | `test_prop_twin_structure`, `test_example_e4_twin`, `test_example_e3_coin_vectors` |
| P10, Req 19.10 | `test_provisional_never_in_ledger`, `test_example_e5_final_vs_provisional` |
| P11 | `test_missing_file_is_noop` |
| P12, Req 19.6 | `test_gate_blocks_before_io`, `test_unseal_only_in_prelive_loader` (AST) |
| P13, Req 19.7 | `test_live_dates`, `test_example_e1_dates` |
| P14 | `test_prop_mde_scaling`, `test_example_e6_mde`, `test_example_e7_days_needed` |
| P15, Req 15.2 | `test_no_winner_language` |
| P16, Req 17 | `test_no_secrets_or_order_endpoints`, `test_only_fetch_module_uses_network` (AST) |
| Req 19.4 | autouse `no_network` fixture; `test_fetch_allowlist` with a fake transport |
| Req 19.12 | `test_funding_bucketing_matches_market` on `data/sample/` |
| Req 13.5 | `test_exports_size_120_days` |
| Req 1, 12 | `test_prereg_strict_parse`, `test_cli_options_and_exit_codes`, `test_cli_refuses_paths` |

Fixtures: a synthetic Upstream directory (`tests/fixtures/vigil/`) with zipped daily klines, monthly funding files and valid `.CHECKSUM` sidecars for synthetic prices on Days after 2026-11-01, built by a test helper from seeded numbers (no real live data, no sealed data). A stub sky supplies Positions frames and feature matrices, so the unit tests need no `de421.bsp`.

## Known limitations and unverified points

- **Reachability from a GitHub runner is unmeasured.** Step 0 measured from a non-US machine only; the JPL ephemeris URL and monthly spot klines are not yet in the probe.
- **Monthly funding publication time is unmeasured**; only that the 2026-11 file existed on 2026-12-02 at 01:40 UTC.
- **Prefix stability passed** (P6, task 4) on synthetic data at 1x/2x/3x including liquidations; it is a property test, not a proof for every input.
- **Spot candles with perpetual funding**, as in acts 2–5: the basis between spot and perpetual prices is ignored.
- **No daily/monthly cross-check.** Daily Candle files are not compared with the later monthly kline files.
- **Upstream republication.** If Binance later changes a published file, the Ledger keeps the first version; an audit command is not specified.
- **A permanently bad or missing file stalls the asset's chain.** The job cannot skip a Day; the owner decides what to do (end the Vigil or wait). No automatic fallback.
- **Wall-clock publication** is evidenced only by git push times on GitHub; the Ledger proves order, not time.
- **A consistent rebuild of the whole chain** (every hash recomputed) is detectable only through git history; hence branch protection.
- **The detection limit is the analytic normal approximation** (i.i.d. returns, no autocorrelation, no Holm bar); `σ` is the development-period value and live volatility can differ.
- **The window-matched Twin pays fewer costs than a source with back-to-back Windows** (E2, E4).
- **Runtime of a full replay** (sky features from 2020, one tree per live month, 78 engine runs) is not measured; the budget is checked in task 10.
