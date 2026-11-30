---
inclusion: always
---

# Tech

## Language and stack

- Python >= 3.11. Repo license: MIT.
- Allowed (versions verified Nov 2026):
  - Skyfield 1.55 (MIT) with de421.bsp (~16.8 MB, downloaded on first run from https://ssd.jpl.nasa.gov/ftp/eph/planets/bsp/de421.bsp, never committed)
  - pandas, numpy, PyYAML
  - Streamlit 1.67 (Apache-2.0)
  - Plotly 7.1 (MIT)
  - pytest, Hypothesis 6.170 (MPL-2.0, test-only)
- Add a new dependency only if its license is MIT-compatible and the user approves.

## Forbidden libraries (license incompatibility)

- pyswisseph: AGPL
- backtesting.py: AGPL
- vectorbt: Commons Clause
- freqtrade: GPL

The backtest engine is our own ~150-line pandas module.

## Determinism and no look-ahead

- Same inputs and same seed give identical outputs. Use seeded `numpy.random.Generator`; never global random state, wall-clock time, or network in core logic.
- All timestamps are UTC. Tropical ecliptic coordinates.
- Signal at day t close fills at day t+1 open. No fill may use data from before its signal's decision time or after its fill.
- Spot long/flat only: fractional size, no leverage, no shorting, balance never negative.
- Defaults: 0.1% commission, 5 bps slippage, both configurable.
- Rules are fixed in YAML before a backtest runs; never tune them on results.
- Binance Vision timestamps after 2025-01-01 are microseconds: if ts > 1e14, divide by 1000.
- Permutation test: N=1000, seeded, reports a p-value.

## Security: no keys, no orders

- No API keys, secrets, or exchange accounts, anywhere in code, config, or tests.
- No exchange order, trade, or account endpoints, ever. Market data is read-only, from data.binance.vision public files.

## Testing

- pytest for unit tests, Hypothesis for property-based tests. Tests must be offline and deterministic (use `data/sample/`).
- Properties to cover: money conservation; no negative balance, leverage, or shorts; fills at next-day open; determinism; event list sorted and de-duplicated; moon phase angle in [0, 360); aspect orb symmetric; retrograde days match the sign of the daily longitude change.
- Run with `pytest -q`.
