# The Vigil: go-live preparation

Entertainment and educational project. **Not financial advice.** There is no scientific evidence that astrology
predicts returns. **Paper trading only:** no exchange accounts, no API keys, no order endpoints. The Vigil reads
public daily files from `data.binance.vision` and simulates paper accounts.

Status (2026-12-02, run 5): the code is ready; the Vigil is **not live**. Nothing under `rules/` exists for it yet,
`live-update` has never run against the network, and no workflow runs it. The owner does the steps below.

The single final evaluation has run once (commit `51ee252`): `results/final-2026-12-02.json`, record
`results/final-record.json` with sha256 `98bb4dadec9e16b08ef233abb75be89056924352d3e0b0e598e105c66aae2ac1`.
`live-update` refuses to read anything before it has checked that record (exit 4).

## 1. `rules/vigil.yaml` (the owner commits it, on or before `G`)

Fill the three date `<FILL ...>` values (the orchestrator filled the rules sha256 and the two sigma values: the report's development-period `sigma_asset`, the same values `web/data/live/detection.json` uses), check the file with the parser (step 4 of the checklist), and commit it in a
commit that contains no live data. After `G` this file is never edited: its sha256 is the `prev` of every Ledger's
Genesis entry, and any change stops every later run with exit 3.

```yaml
# Pre-registration of the Vigil (act 6). Fixed before the first live Day; never edited after goes_live_on.
# Not financial advice. Paper trading only.
version: 1
preregistered_on: "<FILL: the commit date, YYYY-MM-DD, on or before goes_live_on>"
goes_live_on: "<FILL: G, YYYY-MM-DD, on or after 2026-11-01>"
live_start: "<FILL: G + 1 day, YYYY-MM-DD>"
ends_on: null
assets: [BTCUSDT, ETHUSDT]
astrologer_rules:
  path: rules/astrologer.yaml
  sha256: "fb3649e65eb4ac49f0fd9598dc305e392cf7c394332519807209116655afb10a"  # filled by the orchestrator: equals meta.rules_sha256 of results/dev-report-2026-12-02.json
machine:
  procedure: docs/preregistration-2026-12-02-machine.md
  sklearn_version: "1.9.1"
  publication_lag_days: 0
chance:
  scheme: window_twin
  coin: "sha256(salt|asset|source_rule_id|YYYY-MM-DD)[0] >> 7; 1 = LONG, 0 = SHORT"
  salt: "astral-autopsy-vigil-2026"
engine:
  mode: futures
  leverages: [1, 2, 3]
  reference_leverage: 1
  commission: 0.001
  slippage: 0.0005
  initial_equity: 10000
settlement: monthly_funding_file
decision_horizon_days: 7
detection:
  power_z: 2.8
  trading_days_per_year: 252
  sigma:
    BTCUSDT: {value: 0.035452, source: "results/dev-report-2026-12-02.json, development period 2020-2023"}
    ETHUSDT: {value: 0.046358, source: "results/dev-report-2026-12-02.json, development period 2020-2023"}
  claims:
    lunar-new-long-full-short: {annual: 0.05, source: "docs/astrologer-sources.md (lunar-phase studies, equities)"}
    mercury-retrograde-short: {annual: 0.0333, source: "docs/astrologer-sources.md (Mercury-retrograde studies, equities)"}
final_evaluation_record:
  path: results/final-record.json
  sha256: "98bb4dadec9e16b08ef233abb75be89056924352d3e0b0e598e105c66aae2ac1"
```

Notes on the fields:

- Every key above is required; an unknown, missing or duplicate key is exit 4. Pinned values (salt, scheme,
  costs, leverages, horizon, `power_z`, 252, `publication_lag_days: 0`, `settlement`) must be written exactly as
  shown. Dates must be quoted.
- **The players** follow from the file and are not listed in it: per asset, in this fixed order, each rule of
  `rules/astrologer.yaml` (`lunar-new-long-full-short`, `mercury-retrograde-short`, `lunar-eclipse-bearish-window`,
  `venus-jupiter-benefic-long`, `mars-saturn-hard-aspect-short`) followed by its Twin (`chance|<rule>`), then
  `machine|machine` and `chance|machine`, then the reference `reference|buy-and-hold`. 13 accounts, each at 1x, 2x
  and 3x. The order is the file order, never a ranking.
- `sigma`: copy the daily standard deviation of each asset from the committed development report; the values in
  the test fixture (`0.0363`, `0.0474`) are placeholders from design.md and must not be reused unchecked.
- `claims`: rules without a published effect size are left out; the site then says so. Check both figures
  against `docs/astrologer-sources.md` before committing.
- The record sha256 above is the value given by the owner. `live-update` recomputes it from the file bytes on
  every run.

## 2. Steering lines for the owner to approve

These lines are **not** in `.kiro/steering/` yet; this run did not edit steering. Proposed text, verbatim:

In `.kiro/steering/structure.md`, in the module list under `src/astral_autopsy/`, after `cli.py`:

```
  vigil.py          the Vigil (act 6): pre-registration parser, run loop, Twins, settlement, live exports; pure
  vigil_store.py    the Vigil's Ledger, atomic writes, Upstream files, Pre-live loader and its one network transport
```

In `.kiro/steering/structure.md`, in the "Repository rules" list:

```
- Do not commit `data/live-cache/` (the Vigil's download cache); `web/data/live/` is written only by `live-update`.
```

In `.kiro/steering/tech.md`, section "Security: no keys, no orders", as a new bullet:

```
- `vigil_store` is the Vigil's only network code (`UrllibTransport`): HTTPS GET only, no redirects, 30 s timeout,
  5 MB cap (18 MB for the ephemeris), a fixed generic User-Agent, no credentials, no proxy. Allowlist:
  `https://data.binance.vision/data/spot/daily/klines/{BTCUSDT|ETHUSDT}/1d/<SYMBOL>-1d-YYYY-MM-DD.zip` and its
  `.CHECKSUM`, `https://data.binance.vision/data/futures/um/monthly/fundingRate/{BTCUSDT|ETHUSDT}/<SYMBOL>-fundingRate-YYYY-MM.zip`
  and its `.CHECKSUM`, and `https://ssd.jpl.nasa.gov/ftp/eph/planets/bsp/de421.bsp`. Never `api.binance.com`,
  `fapi.binance.com` or `data-api.binance.vision`.
```

In `.kiro/steering/tech.md`, section "Determinism and no look-ahead", after the test-period bullet:

```
- After the single final evaluation, the Seal is lifted in exactly two functions: `final.load_test_market` and
  `vigil_store.load_prelive_sources` (Machine training rows only, gated on the final evaluation record's sha256).
```

## 3. The workflow (`.github/workflows/vigil.yml`, written by the orchestrator)

Until the owner approves the steering lines and commits `rules/vigil.yaml`, the workflow is `workflow_dispatch`
only (no `schedule`). After approval, a daily `schedule` (suggested 03:30 UTC, after the daily kline files appear
around 02:00 UTC) may be added.

What one run does:

1. Check out the repository (`permissions: contents: write`, `pages: write`, `id-token: write`; `GITHUB_TOKEN`
   only, no other secret). Actions pinned by commit SHA.
2. `uv sync --frozen`, so numpy, pandas and scikit-learn are the locked versions (`scikit-learn 1.9.1`; another
   version stops the run with exit 4).
3. Restore two caches: `data/live-cache/` (the Vigil's downloads) and the sky cache with `de421.bsp`. If `de421.bsp`
   is absent, `live-update` downloads it through its transport (the JPL URL is on the allowlist).
4. Provide the market data root with the Lab-range **monthly kline files 2020-01 .. 2026-10** and their `.CHECKSUM`
   files (see "Open point" below), and pass it with `--data-root` or `ASTRAL_AUTOPSY_DATA`.
5. Run `uv run python -m astral_autopsy live-update`. Gate order: paths, pre-registration file, astrologer sha256,
   final evaluation record sha256, scikit-learn version, every Ledger's chain and the published tip, then the
   Pre-live loader (the only Vigil read of sealed data, for Machine training rows), the ephemeris, the replay check,
   the new Days, the exports, one atomic write.
6. Exit 0: commit `web/data/live/` ("vigil: <date>") and deploy the site. Exit 2 (a bad or not-yet-published
   file), 3 (Ledger mismatch) or 4 (configuration or gate): commit nothing and fail the job; the summary line names
   the cause.

Each day the run appends at most: the new candle Entries, Decisions up to 7 Days ahead, a `model` Entry on the first
Day of a month, a `funding_month` Entry when the previous month's funding file and its `.CHECKSUM` are both
published, and the `settled` Entries that file makes Final. Funding is monthly only on the runner: every Day of the
current month stays Provisional (the dashed tail, funding 0, never in the Ledger) until that file lands, 1 to about
32 days later.

### Open point: the Lab-range kline files on the runner

The Machine's continued walk-forward trains on every Day from 2020-01-01 to `G − 1`. The Pre-live loader reads
2020-01-01 .. 2026-10-31 from the market data root (monthly kline files, verified against their `.CHECKSUM` before
and after the load, each sha256 recorded in the Genesis entry) and the Days 2026-11-01 .. `G − 1` from daily kline
files fetched into `data/live-cache/`. The reduced allowlist has **no monthly kline URL**, so the runner cannot
download the Lab range itself. The owner chooses one of:

- (a) restore the owner's existing `data/cache/raw/` into the runner from a private Actions cache or artifact
  (not committed; the Genesis sha256 list proves which bytes were used), or
- (b) approve adding `https://data.binance.vision/data/spot/monthly/klines/{BTCUSDT|ETHUSDT}/1d/` (and
  `.CHECKSUM`) back to the allowlist, after one reachability run, and a small download step.

Until this is decided, the first online run on the runner fails with exit 2 ("pre-live sources cannot be loaded")
and writes nothing.

## 4. First-run checklist

1. Approve the steering lines (section 2), or tell the orchestrator what to change.
2. Decide the open point (section 3).
3. Fill and commit `rules/vigil.yaml` (section 1) on or before `G`, in a commit with no live data.
4. Check the file locally: `uv run python -m astral_autopsy live-update --offline` with an empty
   `data/live-cache/` must stop with a clear message and write nothing; a parser error is exit 4 and names the key.
5. **Dry run offline on fixtures.** `uv run pytest -q tests/test_vigil.py` runs the whole command offline on
   synthetic files dated after 2026-11-01 (two runs, byte-identical; a late funding file; a changed Pre-live source,
   exit 3). Then, on the owner's machine with the real Lab cache and the daily files of 2026-11-01 .. `G − 1` already
   in `data/live-cache/`, run `live-update --offline --out <a scratch dir inside web/data/live/>` once and check
   structure only: a Genesis entry per asset with `de421_sha256`, `versions` and `prelive_sources`, the initial
   Decisions, exit 0. Delete the scratch output; do not interpret any value.
6. On `G` (after about 02:00 UTC, when the daily file of `G − 1` is published), start **one** `workflow_dispatch`
   run. Check: exit 0, `web/data/live/ledger/BTCUSDT.jsonl` and `ETHUSDT.jsonl` exist, line 1 is the Genesis entry,
   `index.json` lists both chain tips. Only then add the schedule.

## 5. What must never happen

- **Rewriting the Ledger.** No edit, deletion, reordering or truncation of `web/data/live/ledger/*.jsonl`, and no
  force push over it. A run only appends; the next run detects any rewrite (hash chain, published tip and count,
  full replay) and stops with exit 3. A mistake is answered by a new, documented Vigil with a new pre-registration,
  never by editing this one.
- **Changing a rule after go-live.** `rules/astrologer.yaml`, `rules/vigil.yaml`, the Machine's procedure and
  scikit-learn version, the salt, the costs and the leverages stay as committed. Any change stops the run (exit 3
  or 4). Nothing is tuned on live results.
- **Reading the sealed period for anything but Machine training rows.** No test-period price, return, Sharpe or
  statistic is computed, stored or exported by the Vigil.
- **Keys or order endpoints.** No API key, no exchange account, no `api.binance.com`, `fapi.binance.com` or
  `data-api.binance.vision` request, no secret other than the workflow's own `GITHUB_TOKEN`.
- **Running `final` again.** It runs once; it already ran.

## Open owner decisions found while preparing go-live (orchestrator, 2026-12-02)

1. **Historical prices on the runner.** The Machine's continued walk-forward and the pre-live loader need the
   daily candles and funding from 2020-01 to 2026-10, which live only in the git-ignored `data/cache/` on the
   owner's machine. The runner allowlist currently has daily klines and monthly funding only. Two options:
   (a) re-allow `data.binance.vision` **monthly** spot klines (same host, same checksums; add them to
   `vigil-reachability` first and check for 200), so the runner downloads the history itself on its first run
   and keeps it in the Actions cache; or (b) restore the cache from a private source. Recommendation: (a), the
   same public host and checksum rule as everything else.
2. **`final.py`'s docstring** still says `load_test_market` is the only function that lifts the seal. It is left
   unchanged on purpose: it is the code that produced the committed final record. The seal tests now allow
   exactly two functions (`final.load_test_market`, `vigil_store.load_prelive_sources`).
