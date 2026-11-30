---
inclusion: always
---

# Structure

Python lab, browser theatre: `src/astral_autopsy/` computes everything offline; `web/` only renders the JSON that the build step writes into `web/data/`.

```
src/astral_autopsy/          the lab (Python)
  sky.py            detect(ephemeris, t0, t1) -> list[SkyEvent]; pure, deterministic
  sky_ephemeris.py  load_ephemeris(cache_dir) -> ephemeris; download + cache of de421.bsp (the only ephemeris I/O)
  market.py         load_ohlcv(symbol, t0, t1), load_funding(symbol, t0, t1) -> DataFrame; read-only, cached CSV
  rules.py          state-window Rule definitions from YAML; one rule -> daily target positions (Signal)
  machine.py        sky features, walk-forward training, learned rules printed as astrology
  engine.py         run(ohlcv, signals, funding, cfg) -> (trades, equity_curve); spot/futures, leverage, liquidation
  report.py         Sharpe and metrics, Chance nulls, p-values, Holm correction, verdicts
  seance.py         narrate(trade, event) -> str; verdict texts generated from results; template-based
  export.py         writes the static JSON files into web/data/
  cli.py            python -m astral_autopsy run ... | build --out web/data
web/                         the theatre (static site for GitHub Pages; framework chosen in the app spec)
  data/             JSON written by the build step; never hand-edited
data/sample/                 small committed OHLCV and funding slices (no ephemeris files)
tests/                       pytest + Hypothesis, mirrors modules (test_sky.py, ...)
rules/                       pre-registered rule YAML files (Astrologer rules, act-5 menu)
docs/BRIEF.md                human-written project brief
.kiro/steering/              product.md, tech.md, structure.md, working-style.md
.kiro/specs/<feature>/       requirements (EARS), design, tasks: sky-events, rules, paper-engine, report, machine, app
.kiro/hooks/                 hooks (pytest on .py save; block exchange-order/API-key commands)
```

Dependency direction:

- `sky`, `sky_ephemeris` and `market` are independent of each other. `sky` receives a loaded ephemeris as an argument and does not import `sky_ephemeris`.
- `rules` depends on `sky` types. `machine` depends on `sky` (features) and `market` (labels).
- `engine` depends on `rules` signals and `market` data. Machine predictions are passed to `engine` as the same `Signal` type.
- `report` depends on `engine` and `machine` (for label-shuffled retraining).
- `seance` depends on trade, event and verdict types.
- `export` depends on `report` and `seance`. `cli` only orchestrates.
- `web/` depends only on the JSON schema in `web/data/`, never on Python code, and contains no result logic.

## Naming conventions

- Modules and functions: `snake_case`. Classes and dataclasses: `PascalCase` (`SkyEvent`, `Rule`, `Signal`). Constants: `UPPER_SNAKE`.
- Fixed strings:
  - Event kinds: `moon_phase`, `moon_sign_ingress`, `mercury_retrograde`, `aspect`, `lunar_eclipse`, `sun_ingress`.
  - Positions: `LONG`, `FLAT`, `SHORT`.
  - Modes: `spot`, `futures`. Leverage: `1`, `2`, `3`.
  - Oracles: `astrologer`, `machine`, `chance`.
  - Periods: `dev` (2020–2023), `test` (2024-01 to 2026-10).
- Timestamp fields end in `_utc` (`ts_utc`).
- Rule ids are lowercase kebab-case (`waxing-moon-long`). Rule files go in `rules/*.yaml`.
- Tests: `tests/test_<module>.py`, functions `test_<behavior>`; property tests are named `test_prop_<property>`.
- Type-hint public functions. Keep core modules free of I/O except `sky_ephemeris`, `market`, `export` and `cli`.

## Repository rules

- `.kiro/` must never be gitignored. It is part of the hackathon submission. Check `.gitignore` before adding patterns.
- Do not commit `de421.bsp`, downloaded zips, or full market or funding caches.
- Pre-registered rule and verdict config files are committed before any result that uses them; git history is the evidence.
- The disclaimer from product.md must stay in the README and on the site.
