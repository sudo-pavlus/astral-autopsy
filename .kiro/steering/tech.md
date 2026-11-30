---
inclusion: always
---

# Tech

## Architecture: Python lab, browser theatre

- **All computation happens in Python, offline:** sky events, Astrologer backtests, Machine walk-forward training, every null distribution, and every combination the user can pick in act 5 (about 180 menu combinations, each with its 1000 permutations).
- A build step exports the results as **static JSON** into `web/data/`.
- **The browser computes nothing.** JavaScript only renders the story, the wheel and the charts, and looks up precomputed results. No backtest, statistic, sky position or verdict is calculated client-side. Changing a menu option, the leverage option or the visitor's date is a lookup, never a computation.
- Hosted as a **static site on GitHub Pages**: no server, free, must stay up until 2027-01-29. Act 1's sky snapshots must therefore cover at least that date.
- Streamlit is dropped. The user-rule form is a precomputed menu, not free text.
- Keep exported JSON small enough for GitHub Pages: export metric distributions (for example the 1000 null Sharpe values) and a bounded sample of null equity curves for the "cloud", not every curve of every combination.

## Language and stack

- Python >= 3.11. Repo license: MIT.
- Allowed in the Python lab (versions verified Nov 2026 unless noted):
  - Skyfield 1.55 (MIT) with de421.bsp (~16.8 MB, downloaded on first run from https://ssd.jpl.nasa.gov/ftp/eph/planets/bsp/de421.bsp, never committed)
  - pandas, numpy, PyYAML
  - scikit-learn (BSD-3-Clause), for the Machine only. Pin the version when it is added.
  - pytest, Hypothesis 6.170 (MPL-2.0, test-only)
- Frontend: the framework and chart libraries are **not decided yet**. They will be chosen in the `app` spec. They must be MIT, BSD, ISC or Apache-2.0 licensed, must build to a static site, and must not compute results.
- Add a new dependency only if its license is MIT-compatible and the user approves.

## Forbidden libraries (license incompatibility)

- pyswisseph: AGPL
- backtesting.py: AGPL
- vectorbt: Commons Clause
- freqtrade: GPL

The backtest engine is our own small pandas module.

## Determinism and no look-ahead

- Same inputs and same seed give identical outputs, including the exported JSON. Use seeded `numpy.random.Generator` (and a fixed `random_state` for scikit-learn); never global random state, wall-clock time, or network in core logic. The build step takes dates from config, not from the clock.
- All timestamps are UTC. Tropical ecliptic coordinates.
- Signal on day t (UTC, decided at the day-t close) fills at the day t+1 open. No fill may use data from after its signal's decision time.
- Rules are fixed in YAML and committed before a backtest runs; never tune them on results. The same holds for the Machine's model class, depth, features, walk-forward windows, and the conviction mappings.
- The test period (2024-01 to 2026-10) is evaluated once, at the end. Until then, builds and experiments use only 2020–2023.
- Binance Vision timestamps after 2025-01-01 are microseconds: if ts > 1e14, divide by 1000. Check funding-rate files for the same issue.

## Trading mechanics

- **Rules:** state windows. A rule maps a sky state to a position held while the state lasts. One rule per test; no voting or priority stacking.
- **Positions:** `LONG`, `FLAT`, `SHORT`.
  - Spot mode: long/flat, 1x only, no funding. A `SHORT` state maps to `FLAT`.
  - Futures mode (USDⓈ-M perpetual model): long/short, leverage 1x, 2x or 3x.
- **Costs:** 0.1% commission and 5 bps slippage per fill, both configurable.
- **Funding:** historical Binance USDⓈ-M perpetual funding rates from data.binance.vision (`futures/um/monthly/fundingRate`, public, no key). Applied daily to open futures positions, longs and shorts, using the recorded sign (positive rate: longs pay, shorts receive). The exact day boundary for funding timestamps is pinned in the `paper-engine` spec.
- **Leverage and liquidation:** leverage is a viewer option, never tuned. Verdicts are computed at 1x. A position is liquidated when equity hits zero; check this against the day's adverse extreme (low for longs, high for shorts), not only the close. Liquidation is reported, and the balance is never negative.
- **Machine:** sees sky features only. Walk-forward training: the model used on day t is fitted only on rows whose labels were known by day t's decision time. Labels must align with the fill convention (return from the t+1 open onward).

## Statistics

- Metric: annualised Sharpe ratio of daily returns. The annualisation factor and the zero-variance case (an always-FLAT run) are pinned in the `report` spec before any result.
- Chance: N = 1000, seeded. Rules: permutations or shifted calendars of the same signals. Machine: 1000 label-shuffled walk-forward retrainings. Conviction: keep directions, shuffle strength levels across days.
- p-value is one-sided: p = (k + 1) / (N + 1), where k is the number of null Sharpe values ≥ the real one.
- Multiple testing: Holm correction at 0.05 across the pre-registered family of oracles and rules. With N = 1000 the smallest possible p is 1/1001, so Holm can only ever pass if the family has at most 50 tests. Keep the pre-registered family within that size.
- Alive = development-period Holm-corrected p < 0.05 **and** test-period Sharpe above the median of the test-period Chance distribution.

## Security: no keys, no orders

- No API keys, secrets, or exchange accounts, anywhere in code, config, tests, or the site.
- No exchange order, trade, or account endpoints, ever. Market and funding data are read-only, from data.binance.vision public files.
- The static site makes no requests other than loading its own files.

## Testing

- pytest for unit tests, Hypothesis for property-based tests. Tests must be offline and deterministic (use `data/sample/`).
- Properties to cover: money conservation including commission, slippage and funding; balance never negative; spot mode never short and never leveraged; futures exposure never above the chosen leverage; liquidation when equity hits zero; fills at next-day open; walk-forward never trains on future labels; determinism; event list sorted and de-duplicated; moon phase angle in [0, 360); aspect orb symmetric; retrograde days match the sign of the daily longitude change; conviction null keeps directions.
- Keep property tests that need the ephemeris cheap (see the `sky-events` spec test budget).
- Run with `pytest -q`.
