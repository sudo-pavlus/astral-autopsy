---
inclusion: always
---

# Product: Astral Autopsy

A séance-powered paper-trading lab that puts astrology on the dissection table. Kiroween 2026 hackathon entry, Frankenstein category.

## Mandatory disclaimer

Must appear in the README, the app UI, and the demo:

- Entertainment and educational project. **Not financial advice.**
- There is no scientific evidence that astrology predicts returns. The literature reports small, contested lunar-phase and Mercury-retrograde effects in equities (usually explained by investor beliefs, not causation). Crypto evidence is weak.
- **Paper trading only.** No exchange accounts, no API keys, no order endpoints.

Never write copy that implies the planets move markets or that a strategy is profitable going forward.

## Purpose and users

- Purpose: let a user pick an astrological rule, backtest it honestly, and see whether it beats chance.
- Users: curious traders, students of quant finance or astronomy, and hackathon judges. No finance or astrology expertise assumed.

## Frankenstein framing

Three incompatible parts stitched into one app:

1. Real astronomy: planetary positions from NASA JPL ephemeris (Skyfield + de421.bsp).
2. Quant finance: a strict, look-ahead-free paper-trading backtester on historical crypto daily candles.
3. A séance: every trade is explained by a spooky, deterministic narration.

## Skeptic Mode

The core feature. Each run is compared against buy-and-hold, seeded random signals, a shifted calendar, and 1000 seeded permutations of the same signals (shuffled or shifted calendars). The report states a p-value. "No evidence" is a valid and expected outcome; present it as the autopsy result, not a failure.

## Séance

Template-based narration, no LLM, deterministic and testable. Example: "The Moon has turned its face away… the spirits counsel selling." Each trade traces to a rule and a sky event ("Why did the bot trade?" panel).

## Tone

Spooky in presentation, honest in substance. Numbers and caveats are plain; the theatre is in the wording only.
