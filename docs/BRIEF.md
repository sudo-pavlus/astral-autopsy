# Astral Autopsy — Project Brief

> Do the planets move markets? A séance-powered paper-trading lab that puts astrology on the dissection table.

Kiroween 2026 hackathon entry, **Frankenstein** category (stitching seemingly incompatible things into one app).
Deadline: 2026-12-04 14:00 PT. This brief is the human-written input; specs, design and most code are produced with Kiro.

## Disclaimer (must appear in README, steering and the demo)

Entertainment / educational project, **not financial advice**. There is no scientific evidence that astrology
predicts returns. Equity literature reports small, contested lunar-phase and Mercury-retrograde effects (usually
explained as investor-belief channels, not causation); crypto evidence is weak. **Paper trading only**: no exchange
accounts, no API keys, no order endpoints, ever.

## Decisions (2026-12-01) — these override anything below that conflicts

**Three oracles compete.**
1. **The Astrologer** — rules taken from financial-astrology tradition and published studies, written down and
   committed *before* any backtest (pre-registration). We do not invent or tune them.
2. **The Machine** — an interpretable ML model (shallow decision tree / logistic regression) that sees every sky
   feature and learns its own "horoscope" for next-day direction. Trained walk-forward only. Its learned rules are
   printed as readable astrology ("IF Mars retrograde AND Moon waning → SHORT").
3. **Chance** — the null: 1000 permutations / shifted calendars for rules, 1000 label-shuffled retrainings for the
   Machine. An oracle is only "alive" if it beats Chance.

Build order: Astrologer + Chance first (MVP), Machine second (it must not block the MVP).

**Machine pre-registration (2026-12-02, owner-approved, before any Machine result):** scikit-learn 1.9.1; depth-3
tree on 20 sky-only features, monthly expanding walk-forward, 2020 warm-up, balanced classes, within-window label
rotation null (N = 1000); in the test period the same monthly walk-forward simply continues (no frozen model, no
tuning). The Sun's sign is effectively the calendar month, so a "Sun in X" rule is a seasonal effect, not an
astrological one. Act 3 adds a descriptive **Book of the Machine** (planet-in-sign and Moon-phase cells, next-day
returns, two look-alike Books made from Chance) and one **prophecy test** per asset: the 2020–21 Book applied to
2022–23 must beat Chance at p < 0.05, in its own family, never in the m = 12 Holm family. Only if it holds does a
frozen whole-period Book get one exploratory test-period run. Details: `docs/preregistration-2026-12-02-machine.md`.

**Trading mechanics.**
- Rule shape: **state window** — a rule describes a sky state and the position held while that state lasts
  (e.g. new→full moon LONG, full→new SHORT; Mercury retrograde active SHORT). Entry and exit come from the same rule.
- One rule per test; no voting, no priority stacking. A "combo" rule is still one rule.
- Positions: **LONG, FLAT and SHORT** (spot mode = long/flat, futures mode = long/short). Short costs are modelled.
- Timing: signal on day t (UTC) → fill at day t+1 open. Daily candles. Commission 0.1% + 5 bps slippage.
- Data: BTCUSDT and ETHUSDT daily, 2020-01..2026-10. Develop on 2020–2023, test 2024–2026 once, at the end.

**Experience.** An **interactive, scroll-driven story** in which the three oracles clash, with a **heavy atmosphere**
(séance theme, zodiac wheel, animation). Five acts:
1. *The Summoning* — tonight's real sky on a slowly turning zodiac wheel; the narrator opens the autopsy.
2. *The Astrologer speaks* — pre-registered rules play out on 2020–2023 prices; each sky event lights up the wheel and
   drops a trade on the chart. Plausible, ordinary.
3. *The Machine awakens* — the decision tree grows on screen and prints its learned "horoscope"; in-sample equity
   shoots up. The user should be impressed.
4. *Chance enters* — 1000 fake astrologers and 1000 label-shuffled machines appear as a pale cloud of equity curves;
   where do the two oracles sit inside it?
5. *The Autopsy* — 2024–2026, unseen by every oracle; each gets a death certificate ("cause of death: chance" or
   "alive, for now"). Then: "Do you have a belief?" — the user picks their own rule and gets its autopsy.
Verdict texts are **never pre-written**: they are generated from the computed results.

**Architecture: Python lab, browser theatre (single-language logic).** All computation happens in Python, offline:
sky events, Astrologer backtests, Machine walk-forward training, all null distributions, and every combination the
user can pick in act 5 (a menu: sky state × position mapping × asset × mode, roughly 180 combos, each with its 1000
permutations). Results are exported as static JSON. The browser **computes nothing** — JavaScript only renders the
story, the wheel, the charts and looks up precomputed results. Hosted as a static site on GitHub Pages (free, no
server, must stay up until 2027-01-29). Streamlit is dropped. The user-rule form is a menu, not free text.

**Visual direction.** First version (from the owner's own taste): the owner's desktop theme is "Caravaggio",
Baroque chiaroscuro, warm candlelight on near-black, and the site was built as a **candlelit anatomy theatre**
(Rembrandt's *The Anatomy Lesson of Dr. Tulp*) in that umber palette (background #0f0d0b, text #e8d8bb, gold
#bb9b81 / #e0c278, blood red #c76552, verdigris #86a79e, bruise #b18a9b, sage #9caa77).
**Changed 2026-12-02, at the owner's request after viewing the site ("a more cosmic purple-blue theme"):** the
anatomy theatre now stands in an old observatory at night. Deep indigo-violet night backgrounds (#0b0a1a, raised
#17152e), cool pale text, a faint nebula and a static CSS starfield kept away from text. One warm candle stays: gold
is still the Astrologer, blood red still marks verdicts, causes and liquidations, the Machine is a cooler verdigris,
SHORT windows a clear violet, LONG sage, Chance a pale cool lavender cloud. Engraved hairlines, hatching, square
plates, serif type, wax seal and certificates stay; no neon glow, gradient text, glassmorphism or pill buttons. The
token values are in `.kiro/specs/app/design.md`, "Colour tokens". The bar is "polished, not amateur" — the owner
explicitly dislikes amateur-looking output.

**Short cost:** historical Binance USDⓈ-M perpetual funding rates (data.binance.vision, futures/um/monthly/fundingRate,
no key), applied daily to open positions (shorts pay or receive as recorded; longs in futures mode too).
**Leverage:** user-selectable 1x, 2x or 3x in futures mode, with liquidation when equity hits zero (reported, never a
negative balance). The oracles' verdicts are computed at **1x**; leverage is a viewer option, never tuned.
**Verdict ("alive") — fixed now, before any result is seen:** metric is the annualised Sharpe ratio of daily returns.
An oracle is alive only if (a) its development-period (2020–2023) Sharpe beats Chance with a Holm-corrected p < 0.05
across all oracles/rules tested, and (b) on the untouched 2024–2026 test period its Sharpe is above the median of
Chance. Anything else is "cause of death: chance".

**Conviction sizing (second question).** Oracles may scale leverage by how strong the sky signal is. The mapping is
fixed now, before any result:
- Astrologer: strength 1 = a single event → 1x; strength 2 = an exact aspect (orb < 1°) or two events pointing the
  same way → 2x; strength 3 = a "cosmic storm" (eclipse, a retrograde and a hard aspect in the same week) → 3x.
- Machine: predicted probability of its chosen direction 0.50–0.55 → 1x, 0.55–0.60 → 2x, ≥ 0.60 → 3x.
The verdict asks two separate questions:
1. **Direction (1x):** does the oracle know which way the market goes? (the verdict above)
2. **Confidence (conviction-sized):** does the oracle know *when* it is right? Null: keep the directions, shuffle the
   strength levels across days 1000 times; the real conviction-sized Sharpe must beat that distribution (same Holm
   correction, same test-period condition). Constant leverage changes risk, not skill (in the fixed-units engine it
   can move Sharpe a little and can trigger liquidation); verdicts use 1x; only informative conviction can beat its null.
Build after the MVP, together with the Machine.

**Detection limit (power) — reported for every oracle/rule.** "No evidence" is not "no effect". Each verdict states
the smallest effect the test could have detected, so readers can tell the two apart. Measured 2026-12-01 on the
development period: BTC daily log-return s.d. 3.63% (mean 0.12%), ETH 4.74%. A rule active on n days can only resolve
a mean daily difference of roughly 2.8 × s.d. / √n (two-sided 5%, 80% power); e.g. Mercury retrograde, 288 days →
≈ 0.6%/day, versus ≈ 0.013%/day reported for equities. The report computes this per rule from the actual window days
(and from the permutation distribution for the Sharpe-based verdict) and prints it on the death certificate:
"Cause of death: chance. This autopsy cannot see wounds smaller than X% per day." Amplifying signals or leverage does
not change it; only more market days do.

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
