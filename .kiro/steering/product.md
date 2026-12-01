---
inclusion: always
---

# Product: Astral Autopsy

A séance-powered paper-trading lab that puts astrology on the dissection table. Kiroween 2026 hackathon entry, Frankenstein category.

Source of truth: `docs/BRIEF.md`, section "Decisions (2026-12-01)". It overrides older parts of the brief.

## Mandatory disclaimer

Must appear in the README, the site, and the demo:

- Entertainment and educational project. **Not financial advice.**
- There is no scientific evidence that astrology predicts returns. The literature reports small, contested lunar-phase and Mercury-retrograde effects in equities (usually explained by investor beliefs, not causation). Crypto evidence is weak.
- **Paper trading only.** No exchange accounts, no API keys, no order endpoints. Shorts, leverage and funding are simulated from public historical data.

Never write copy that implies the planets move markets or that a strategy is profitable going forward.

## Purpose and users

- Purpose: put three oracles on the dissection table, test each honestly against chance, and let the user test their own belief the same way.
- Users: curious traders, students of quant finance or astronomy, and hackathon judges. No finance or astrology expertise assumed.

## Frankenstein framing

Three incompatible parts stitched into one app:

1. Real astronomy: planetary positions from NASA JPL ephemeris (Skyfield + de421.bsp).
2. Quant finance: a strict, look-ahead-free paper-trading backtester on historical crypto daily candles and funding rates.
3. A séance: every trade and every verdict is narrated in a spooky, deterministic voice.

## The three oracles

1. **The Astrologer.** Rules taken from financial-astrology tradition and published studies. Each rule is written down, with its source, and committed *before* any backtest (pre-registration). We never invent or tune rules on results.
2. **The Machine.** An interpretable ML model (shallow decision tree or logistic regression) that sees the sky features and learns its own "horoscope" for next-day direction. Trained walk-forward only. Its learned rules are printed as readable astrology ("IF Mars retrograde AND Moon waning → SHORT").
3. **Chance.** The null. 1000 permutations or shifted calendars for rules; 1000 label-shuffled retrainings for the Machine. An oracle is only "alive" if it beats Chance.

Build order: Astrologer + Chance first (MVP), the Machine second. The Machine must not block the MVP.

## Trading model (what the user sees)

- **State-window rules.** A rule describes a sky state and the position held while that state lasts (for example "new → full moon: LONG; full → new: SHORT"; "Mercury retrograde: SHORT"). Entry and exit come from the same rule.
- **One rule per test.** No voting, no priority stacking. A "combo" rule is still one rule with one definition.
- **Positions:** LONG, FLAT, SHORT. Spot mode is long/flat (SHORT becomes FLAT). Futures mode is long/short and pays or receives historical funding.
- **Assets and periods:** BTCUSDT and ETHUSDT daily candles, 2020-01 to 2026-10. Development period 2020–2023. Test period 2024-01 to 2026-10, run once, at the end.
- **Leverage:** a viewer option of 1x, 2x or 3x in futures mode, with liquidation reported when equity hits zero. Verdicts are always computed at 1x.

## The verdict (fixed before any result is seen)

Metric: annualised Sharpe ratio of daily returns. An oracle is **alive** only if both hold:

1. On the development period, its Sharpe beats Chance with a Holm-corrected p < 0.05 across all pre-registered oracles and rules.
2. On the untouched test period, its Sharpe is above the median of Chance.

Anything else is **"cause of death: chance"**. This is a valid and expected result. Present it as the autopsy finding, not as a failure. Buy-and-hold is shown as a reference line, not as part of the verdict.

### Conviction sizing (second question, built with the Machine)

Oracles may scale leverage by signal strength, with mappings fixed now:

- Astrologer: strength 1 (a single event) → 1x; strength 2 (an exact aspect with orb < 1°, or two events pointing the same way) → 2x; strength 3 (a "cosmic storm": an eclipse, a retrograde and a hard aspect in the same week) → 3x.
- Machine: predicted probability of its chosen direction 0.50–0.55 → 1x, 0.55–0.60 → 2x, ≥ 0.60 → 3x.

The report asks two separate questions:

1. **Direction (1x):** does the oracle know which way the market goes? This is the verdict above.
2. **Confidence (conviction-sized):** does the oracle know *when* it is right? Null: keep the directions and shuffle the strength levels across days 1000 times. The real conviction-sized Sharpe must beat that distribution, with the same Holm correction and the same test-period condition. Constant leverage changes risk, not skill: in this engine it can move Sharpe a little (costs, funding, units fixed at entry) and can trigger liquidation, but it cannot turn a rule with no edge into one with an edge. Verdicts use 1x; only informative conviction can earn a better conviction-sized result than its shuffled null.

## The experience: five acts

An interactive, scroll-driven story with a heavy atmosphere: séance theme, a zodiac wheel, animation.

1. **The Summoning.** The real sky for the visitor's date on a slowly turning zodiac wheel (precomputed daily positions, looked up by date). The narrator opens the autopsy.
2. **The Astrologer speaks.** Pre-registered rules play out on 2020–2023 prices. Each sky event lights up the wheel and drops a trade on the chart. Plausible, ordinary.
3. **The Machine awakens.** The decision tree grows on screen and prints its learned horoscope. Its in-sample equity shoots up, and the user should be impressed. The in-sample curve is labelled in-sample and never feeds a verdict.
4. **Chance enters.** 1000 fake astrologers and 1000 label-shuffled machines appear as a pale cloud of equity curves. Where do the two oracles sit inside it?
5. **The Autopsy.** 2024–2026, unseen by every oracle. Each oracle gets a death certificate ("cause of death: chance" or "alive, for now"). Then: "Do you have a belief?" The user picks their own rule from a menu (sky state × position mapping × asset × mode) and gets its precomputed autopsy.

The "Why did the bot trade?" panel traces each trade to its rule, its sky event and its séance text.

## Séance and verdict texts

Template-based narration, no LLM, deterministic and testable. Example: "The Moon has turned its face away… the spirits counsel selling."

Verdict texts are **never pre-written**. They are generated from the computed results (Sharpe, p-value, rank inside Chance, test-period outcome), so the words can never disagree with the numbers.

## Tone

Spooky in presentation, honest in substance. Numbers and caveats are plain; the theatre is in the wording, the visuals and the animation only.
