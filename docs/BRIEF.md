# Astral Autopsy — Project Brief

> Do the planets move markets? A séance-powered paper-trading lab that puts astrology on the dissection table.

Kiroween 2026 hackathon entry, **Frankenstein** category (stitching seemingly incompatible things into one app).
Deadline: 2026-12-04 14:00 PT. This brief is the human-written input; specs, design and most code are produced with Kiro.

## Disclaimer (must appear in README, steering and the demo)

Entertainment / educational project, **not financial advice**. There is no scientific evidence that astrology
predicts returns. Equity literature reports small, contested lunar-phase and Mercury-retrograde effects (usually
explained as investor-belief channels, not causation); crypto evidence is weak. **Paper trading only**: no exchange
accounts, no API keys, no order endpoints, ever.

## The idea

Three incompatible parts stitched together:

1. **Real astronomy** — planetary positions from NASA JPL ephemeris (Skyfield + de421.bsp).
2. **Quant finance** — a strict, look-ahead-free paper-trading backtester on historical crypto candles.
3. **A séance** — every trade is explained by a spooky, deterministic narration ("The Moon has turned its face away… the spirits counsel selling.").

The power is not profit. The power is an honest lab: users pick an astrological rule, run it, and the **Skeptic Mode**
compares the result against buy-and-hold and 1000 permutations of the same signals (shuffled / shifted calendars),
reporting a p-value. "No evidence" is a valid, interesting outcome — that is the autopsy.

## Pipeline

```
market data (Binance Vision CSV) ─┐
                                  ├─> engine.run(ohlcv, signals, cfg) -> trades, equity
ephemeris ─> sky.detect() ─> rules.apply() ─> signals
                                                        └─> report (metrics, baselines, permutation test)
                                                              └─> séance narration + Streamlit app
```

## Modules (package `astral_autopsy`, Python >= 3.11)

| Module | Contract | Notes |
|---|---|---|
| `sky` | `detect(ephemeris, t0, t1) -> list[SkyEvent]`; `SkyEvent(ts_utc, kind, bodies, exact_angle, orb)` | Pure, deterministic. Kinds: `moon_phase`, `moon_sign_ingress`, `mercury_retrograde` (start/end), `aspect` (0/60/90/120/180°, orb ~3°), `lunar_eclipse`, `sun_ingress`. Tropical ecliptic. Skyfield has moon phases and lunar eclipses built in; **retrograde and planet-planet aspects are hand-written** (sign of daily ecliptic-longitude change; longitude difference with orb). No solar eclipse detection claimed. |
| `rules` | `apply(rules, events) -> list[Signal]`; `Rule(id, event_type, params, window, action BUY/SELL/FLAT, asset, size_fraction, priority)`; `Signal(ts_utc, asset, action, reason_event_id, rule_id)` | Rules live in a YAML file, not in code. Conflicts: higher priority wins; ties resolve to FLAT. Rules are fixed before a backtest runs. |
| `market` | `load_ohlcv(symbol, t0, t1) -> DataFrame` | Read-only. Binance Vision monthly daily-kline zips (data.binance.vision, no key) cached as CSV; a small sample slice is committed under `data/sample/`. Timestamps after 2025-01-01 are microseconds: if ts > 1e14 divide by 1000. |
| `engine` | `run(ohlcv, signals, cfg) -> (trades, equity_curve)` | Own ~150-line pandas engine. Spot long/flat, fractional size, no leverage, no shorting. Signal at day t close, fill at day t+1 open. 0.1% commission + 5 bps slippage (configurable). |
| `report` | metrics + baselines | Total return, max drawdown, trade count, daily Sharpe. Baselines: buy-and-hold, seeded random signals, shifted calendar. **Permutation test, N=1000, seeded, p-value.** |
| `seance` | `narrate(trade, event) -> str` | Template-based, no LLM, deterministic and testable. |
| `cli` | `python -m astral_autopsy run --rules rules.yaml --from 2020-01-01 --to 2026-10-31` | Easy entry point for hooks and tests. |
| `app` | `app/streamlit_app.py` | Dark spooky theme; sky timeline, equity vs baselines, permutation histogram + p-value, "Why did the bot trade?" panel (trade → rule → sky event → séance text). Stretch: zodiac wheel (Plotly polar). |

## Stack (versions verified 2026-11-20..23)

Skyfield 1.55 (MIT) + de421.bsp (~16.8 MB, https://ssd.jpl.nasa.gov/ftp/eph/planets/bsp/de421.bsp, download on first
run, not committed), pandas, numpy, PyYAML, Streamlit 1.67 (Apache-2.0), Plotly 7.1 (MIT), Hypothesis 6.170 (MPL-2.0),
pytest. Repo license MIT.
**Do not use** (license incompatibility): pyswisseph (AGPL), backtesting.py (AGPL), vectorbt (Commons Clause), freqtrade (GPL).

## Correctness properties (for property-based tests)

- Money conservation: cash + position value equals previous value plus realised P/L after commission and slippage.
- Balance never negative; no leverage, no short positions.
- No look-ahead: every fill happens at the open of the day after its signal.
- Determinism: same inputs + same seed give identical outputs.
- Event list is time-sorted with no duplicates; moon phase angle always in [0, 360).
- Aspect orb is symmetric (A-B equals B-A).
- Retrograde days are consistent with the sign of the daily longitude derivative.

## Kiro usage plan (judged: "insufficient Kiro usage" disqualifies)

- `.kiro/steering/` product, tech, structure. `.kiro/specs/<feature>/` requirements (EARS), design, tasks for:
  `sky-events`, `rules`, `paper-engine`, `report`, `app`.
- Hooks: `PostFileSave` on `\.py$` → `pytest -q`; `PreToolUse` on `shell` → block exchange-order/API-key commands
  (legit Binance Vision downloads stay allowed).
- Custom agent for the paper engine with narrow permissions.
- Property-based tests generated from the EARS requirements (Kiro IDE).
- Keep notes for the write-up: which spec/hook/steering helped, at least one real bug PBT caught.

## MVP (time-boxed) and demo

MVP: moon phases + Mercury retrograde + one aspect, two example rules, paper engine, Skeptic Mode, one Streamlit page,
séance narration. Deploy to Streamlit Community Cloud (must stay up until 2027-01-29).
Demo (< 3 min): hook → run a rule with séance narration → equity vs buy-and-hold vs 1000 permutations, p-value →
Kiro specs/PBT/hook/steering → disclaimer.
