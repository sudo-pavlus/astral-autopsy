---
inclusion: always
---

# Structure

```
src/astral_autopsy/
  sky.py      detect(ephemeris, t0, t1) -> list[SkyEvent]; pure, deterministic
  rules.py    apply(rules, events) -> list[Signal]; loads YAML Rule definitions
  market.py   load_ohlcv(symbol, t0, t1) -> DataFrame; read-only, cached CSV
  engine.py   run(ohlcv, signals, cfg) -> (trades, equity_curve)
  report.py   metrics, baselines, permutation test
  seance.py   narrate(trade, event) -> str; template-based
  cli.py      python -m astral_autopsy run --rules rules.yaml --from ... --to ...
app/streamlit_app.py   Streamlit UI (dark spooky theme)
data/sample/           small committed OHLCV slice (no ephemeris files)
tests/                 pytest + Hypothesis, mirrors modules (test_sky.py, ...)
rules/                 example rule YAML files
docs/BRIEF.md          human-written project brief
.kiro/steering/        product.md, tech.md, structure.md
.kiro/specs/<feature>/ requirements (EARS), design, tasks: sky-events, rules, paper-engine, report, app
.kiro/hooks/           hooks (pytest on .py save; block exchange-order/API-key commands)
```

Dependency direction: `sky` and `market` are independent. `rules` depends on `sky` types. `engine` depends on `rules` signals and `market` data. `report` depends on `engine`. `seance` depends on trade and event types. `cli` and the app only orchestrate.

## Naming conventions

- Modules and functions: `snake_case`. Classes and dataclasses: `PascalCase` (`SkyEvent`, `Rule`, `Signal`). Constants: `UPPER_SNAKE`.
- Event kinds and rule actions are fixed strings: `moon_phase`, `moon_sign_ingress`, `mercury_retrograde`, `aspect`, `lunar_eclipse`, `sun_ingress`; `BUY`, `SELL`, `FLAT`.
- Timestamp fields end in `_utc` (`ts_utc`).
- Rule ids are lowercase kebab-case (`full-moon-sell`). Rule files go in `rules/*.yaml`.
- Tests: `tests/test_<module>.py`, functions `test_<behavior>`; property tests are named `test_prop_<property>`.
- Type-hint public functions; keep core modules free of I/O except `market` and `cli`.

## Repository rules

- `.kiro/` must never be gitignored. It is part of the hackathon submission. Check `.gitignore` before adding patterns.
- Do not commit `de421.bsp`, downloaded zips, or full market caches.
- The disclaimer from product.md must stay in the README.
