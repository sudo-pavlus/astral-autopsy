# Astral Autopsy

A séance-powered paper-trading lab that puts astrology on the dissection table. Kiroween 2026 hackathon entry,
Frankenstein category.

> **Disclaimer**
>
> - Entertainment and educational project. **Not financial advice.**
> - There is no scientific evidence that astrology predicts returns. The literature reports small, contested
>   lunar-phase and Mercury-retrograde effects in equities (usually explained by investor beliefs, not causation).
>   Crypto evidence is weak.
> - **Paper trading only.** No exchange accounts, no API keys, no order endpoints. Shorts, leverage and funding are
>   simulated from public historical data.

## What it is

The project stitches three unrelated parts together: real astronomy (planetary positions from the NASA JPL
ephemeris), a strict look-ahead-free paper-trading backtester on daily BTCUSDT and ETHUSDT candles, and a séance
that narrates every trade and verdict from templates.

Three oracles are tested against each other:

1. **The Astrologer.** Rules taken from financial-astrology tradition and published studies, written down with their
   sources and committed before any backtest (`rules/astrologer.yaml`, sources in `docs/astrologer-sources.md`).
2. **The Machine.** A shallow decision tree that sees only sky features, is trained walk-forward, and prints what it
   learned as readable astrology. Specified, not built yet.
3. **Chance.** The null. Each Astrologer rule is compared with 1000 circular shifts of its own daily positions, so
   the fake astrologers hold the same window lengths and differ only in when the windows fall.

The autopsy asks whether an oracle beats Chance. An oracle counts as alive only if its development-period
(2020–2023) Sharpe ratio beats Chance with a Holm-corrected p < 0.05 across the pre-registered family of tests, and
its Sharpe on the untouched test period (2024-01 to 2026-10) is above the median of Chance. Every other outcome is
"cause of death: chance", which is a valid and expected finding. Each verdict also states the smallest effect the
test could have detected, so "no evidence" is not read as "no effect".

No result of any rule has been computed yet. Nothing in this repository claims that any rule works.

## The pre-registered rules

`rules/astrologer.yaml` was frozen on 2026-12-01 and has not been edited since. A rule describes a sky state and the
position held while that state lasts; outside its windows the position is FLAT. One rule per test, no voting.

| Rule id | Window and position |
|---|---|
| `lunar-new-long-full-short` | last quarter → first quarter: LONG; first quarter → last quarter: SHORT |
| `mercury-retrograde-short` | Mercury station retrograde → station direct: SHORT |
| `lunar-eclipse-bearish-window` | 72 hours either side of a lunar eclipse: SHORT |
| `venus-jupiter-benefic-long` | Venus–Jupiter at 0°, 60° or 120° within a 3° orb: LONG |
| `mars-saturn-hard-aspect-short` | Mars–Saturn at 0°, 90° or 180° within a 3° orb: SHORT |

The decision for day t is taken at the day-t close (00:00 UTC of day t+1) and fills at the day-t+1 open. Costs are
0.1% commission and 5 bps slippage per fill. Spot mode is long/flat at 1x, so the three SHORT-only rules are FLAT on
every day in spot mode and are reported as untestable there. Futures mode is long/short, pays or receives historical
funding, and offers 1x, 2x or 3x as a viewer option with liquidation when equity reaches zero. Verdicts use 1x only.

## Status

Built and tested (Python lab, `src/astral_autopsy/`):

| Module | What it does |
|---|---|
| `sky`, `sky_ephemeris` | Sky events from de421 (moon phases, Moon and Sun ingresses, Mercury stations, aspects, lunar eclipses), checked against published almanac dates |
| `market` | Reads Binance Vision daily klines and funding rates from a local cache with sha256 verification; the test period is sealed in code |
| `rules` | Strict parser for the rule file; one rule → daily target positions with a traceable `reason_event_id` |
| `engine` | Paper account: spot and futures, leverage, funding, liquidation at the day's adverse extreme, a fast batched path |
| `report` | Sharpe, the circular-shift Chance null, p-values, Holm correction, detection limits, JSON verdicts with the test period sealed |
| `export` | Writes the static data contract in `web/data/` (sky snapshots, runs, Chance clouds, certificates); a reference gate checks every number against the committed development report |
| `cli` | `sample`, `dev-report` and `build --out web/data` |

The static site (`web/`, Vite + TypeScript + D3 modules + Canvas) shows acts 1 (the Summoning), 2 (the Astrologer),
4 (Chance) and 5 (the Autopsy) on the development period; act 3 (the Machine) is a placeholder until the Machine
exists. 746 Python tests and 100 web unit tests pass; the web build also checks sizes, contrast and forbidden patterns.

Results so far (development period 2020–2023 only; `docs/dev-results.md`): the Holm family is 5 Astrologer rules ×
BTC/ETH (futures, 1x) plus 2 reserved Machine tests (m = 12). All 10 Astrologer tests fail the development stage;
the smallest raw p is 0.143. The test period is still sealed.

Not built yet: `machine` and the act-5 menu (`.kiro/specs/machine`, `.kiro/specs/menu`). Open owner questions are
listed in each spec's "Open questions" and in `docs/WEB-REPORT.md`.

## Quickstart

Requires [uv](https://docs.astral.sh/uv/) and Python ≥ 3.11.

```sh
uv sync                              # install the locked environment
uv run pytest -q                     # full suite, about 2 minutes
uv run pytest -q -m "not slow"       # fast subset for the on-save hook, under 30 seconds
uv run python -m astral_autopsy sample   # regenerate data/sample/ from data/cache/ (needs the cache)
uv run python -m astral_autopsy build --out web/data   # re-export the site data (needs the cache and de421)
```

The site (Node.js 26; `web/data/` is committed, so no Python is needed to view it):

```sh
npm --prefix web ci
npm --prefix web run dev       # http://localhost:5173/
npm --prefix web run build     # static site in web/dist/, with size, contrast and static checks
```

The ephemeris tests need `de421.bsp` in `~/.cache/astral_autopsy/` (or the directory in `ASTRAL_AUTOPSY_CACHE`).
Tests never download it; without the file they are skipped with a reason. Outside the tests,
`sky_ephemeris.load_ephemeris()` downloads it once from JPL.

The `slow` marker covers the tests that use the ephemeris, the integration tests, the performance tests, the
cross-process determinism tests and the null calibration tests. Nothing is skipped by it; it only lets the fast
subset deselect them.

## Data

- **Market data:** public, read-only files from [data.binance.vision](https://data.binance.vision): monthly daily
  klines from `data/spot/` and USDT-margined (USD-M) perpetual funding rates (`futures/um/monthly/fundingRate`) for BTCUSDT and ETHUSDT. No key, no
  account. Futures are therefore priced on spot candles, with the perpetual's historical funding (a documented approximation).
- **Ephemeris:** NASA JPL `de421.bsp` (about 16.8 MB) from
  `https://ssd.jpl.nasa.gov/ftp/eph/planets/bsp/de421.bsp`, read through Skyfield.
- **Not committed:** `de421.bsp` and the market cache `data/cache/` (both gitignored). The cache is provisioned
  outside this package; `market.py` never uses the network. Set `ASTRAL_AUTOPSY_DATA` to use another data root.
- **Committed:** `data/sample/`, a small slice (2020-01 to 2020-03, both symbols) copied byte for byte from the
  cache zips with sha256 checksums. Unit tests run offline on it. See `data/sample/README.md`.

## The sealed test period and pre-registration

The test period, 2024-01-01 to 2026-10-31, is evaluated once, at the end.

- `market.load_ohlcv` and `market.load_funding` raise `SealedPeriodError` for any test-period day unless the caller
  writes `unseal_test=True`. No test and no default CLI path passes it.
- Every verdict carries `test_period: {"status": "sealed"}` and `alive: null` until the final evaluation.
- The rules, the Sharpe definition (√365, ddof 1, zero risk-free rate), the null construction, the seeds, the p-value
  and the Holm procedure were committed before any backtest. The Machine's model class, depth, features, walk-forward
  windows and conviction mapping are fixed in its spec before any training.
- Git history is the evidence: each pre-registered file was committed before the code that could produce a result
  from it. A changed rule or constant counts as a new analysis and must be reported as one.

## How Kiro was used

- **Steering** (`.kiro/steering/`): product, tech, structure and working-style files that every session loads. They
  fix the architecture (Python computes everything, the browser only renders static JSON), the no-keys/no-orders
  rule, determinism, the verdict, and the working style (name what is hard first, check against reality, report
  uncertainty).
- **Specs** (`.kiro/specs/<feature>/`): EARS requirements, a design and a task list per feature (sky-events, market,
  rules, paper-engine, report, export; machine and app have requirements and design; menu has a full spec, not built). Property-based tests in
  `tests/` are derived from the requirements' correctness properties.
- **Custom agent** (`.kiro/agents/lab-builder.json`): the lab was written by a `lab-builder` agent with narrow
  permissions. It may read the repo, write code, specs, tests, docs and `web/`, and run only `uv`, `pytest`, the package
  CLI, `npm --prefix web …`, `git status` and `git diff`. It may not write `rules/`, the steering files, its own agent file or `.git/`, and may
  not run `curl`, `wget`, `rm -rf`, `sudo`, `npx`, `npm publish`, `git commit`, `git push`, `git reset` or `git checkout`. A separate
  orchestrator session reviews each step and makes the commits.
- **Hooks:** the planned hooks (pytest on `.py` save, a guard against exchange-order and API-key commands) are not in
  `.kiro/hooks/` yet. The fast subset (`uv run pytest -q -m "not slow"`) exists for the on-save hook.

## Licence

MIT. See `LICENSE`. Skyfield is MIT. Data from data.binance.vision and JPL are read-only inputs under their
providers' terms; whether the committed sample rows may be redistributed is still an open question for the owner.
