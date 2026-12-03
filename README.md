<p align="center">
  <img src="docs/readme/hero.jpg" alt="A candle-lit anatomy theatre under an open observatory dome. A brass zodiac wheel lies on the dissection table; an astrologer, a clockwork automaton and blindfolded Fortuna with her wheel stand around it." width="100%">
</p>

<h1 align="center">Astral Autopsy</h1>

<p align="center">
  <em>Three oracles. Four years of Bitcoin. One dissection table.</em><br>
  A candle-lit autopsy of financial astrology, performed with real astronomy, honest statistics and paper trades.
</p>

<p align="center">
  <a href="https://sudo-pavlus.github.io/astral-autopsy/"><b>Enter the night →</b></a>
</p>

<p align="center">
  <img alt="Kiroween 2026" src="https://img.shields.io/badge/Kiroween-2026-6b4fbb?style=flat-square">
  <img alt="Category: Frankenstein" src="https://img.shields.io/badge/category-Frankenstein-c76552?style=flat-square">
  <img alt="Paper trading only" src="https://img.shields.io/badge/paper%20trading-only-e0c278?style=flat-square">
  <img alt="Licence: MIT" src="https://img.shields.io/badge/licence-MIT-86a79e?style=flat-square">
</p>

---

Does the sky move the market? Financial astrologers say so: the full moon brings sell-offs, Mercury retrograde brings
losses, and Venus and Jupiter in harmony bring rallies. **Astral Autopsy** puts those claims on the dissection table.
Every rule was written down and committed *before* a single trade was simulated. Each one then trades
Bitcoin and Ether on paper and has to beat a thousand impostors that know nothing about the sky.

**The verdict: 0 of 12 tests alive.** Not one rule, and not the machine that wrote its own astrology, beat chance.
Then the site hands the scalpel to you: pick your own belief from a menu of 480 rules and read its autopsy.

> [!CAUTION]
> Entertainment and education only. **Not financial advice.** There is no scientific evidence that astrology predicts
> returns. Paper trading only: no exchange accounts, no API keys, no order endpoints.

## The three oracles

<table>
  <tr>
    <td align="center" width="33%"><img src="docs/readme/astrologer.jpg" alt="The Astrologer: a hooded old scholar holding a candle and a brass astrolabe" width="220"></td>
    <td align="center" width="33%"><img src="docs/readme/machine.jpg" alt="The Machine: a clockwork automaton with an orrery inside a glass bell-jar head, writing in a book of glyphs" width="220"></td>
    <td align="center" width="33%"><img src="docs/readme/chance.jpg" alt="Chance as Fortuna: a blindfolded classical goddess letting dice fall in front of a cracked zodiac wheel of fortune" width="220"></td>
  </tr>
  <tr>
    <td valign="top"><b>The Astrologer</b><br>Reads the tradition. Five rules taken from published studies and practitioners, each with its source, frozen in <a href="rules/astrologer.yaml"><code>rules/astrologer.yaml</code></a> before any backtest.</td>
    <td valign="top"><b>The Machine</b><br>Writes a <i>new</i> astrology. A shallow decision tree that sees only the sky, learns walk-forward from prices, and prints what it believes as horoscope rules. Two Holm-family tests, BTC and ETH.</td>
    <td valign="top"><b>Chance</b><br>Blind Fortuna, the patient null. The same rule on 1,000 shifted calendars: identical windows and costs, with timing that means nothing. Every oracle has to beat it.</td>
  </tr>
</table>

## The verdict

The development period (2020–2023) was dissected first. The test period (2024-01-01 to 2026-10-31, 1035 days) was
**sealed in code** and opened exactly once, by the owner, on 2026-12-02. That run must never be repeated; its record
and every market file it read are hashed in [`results/final-record.json`](results/final-record.json).

**0 of 12 alive. Cause of death: chance.** A test is alive only if it beats Chance in development (Holm-corrected
p < 0.05) *and* stays above Chance's median in the test years. None passed the first stage, so the test years could
not rescue any of them.

| Test (futures, 1x) | Dev Sharpe 2020–23 | Test Sharpe 2024–26 | Chance median (test) | Alive |
|---|---|---|---|---|
| New Moon long, Full Moon short · BTC / ETH | 0.32 / −0.30 | −0.89 / −0.60 | 0.26 / 0.33 | no / no |
| Mercury retrograde short · BTC / ETH | −0.96 / 0.13 | −0.06 / −0.133 | −0.28 / −0.137 | no / no |
| Lunar eclipse bearish window · BTC / ETH | 0.11 / −0.09 | −1.00 / −0.88 | −0.09 / −0.03 | no / no |
| Venus–Jupiter benefic long · BTC / ETH | 0.38 / 0.25 | 0.13 / −0.02 | 0.055 / 0.007 | no / no |
| Mars–Saturn hard aspect short · BTC / ETH | 0.15 / −0.12 | −0.14 / −0.37 | −0.11 / −0.04 | no / no |
| The Machine · BTC / ETH | −0.44 / −0.70 | −0.234 / −0.79 | −0.232 / −0.25 | no / no |

- Smallest development p-value *before* any correction: 0.143 (Mercury retrograde, ETH). After Holm over 12 tests,
  nothing comes close.
- Three tests landed above their test-period median (Mercury BTC and ETH, Venus–Jupiter BTC). With twelve tests,
  about six would by luck alone. Those three are descriptive, not significant.
- Every death certificate also states the **detection limit**: the smallest daily effect the test could have seen.
  "No evidence" is not the same as "no effect", and the site says which one it is.

Full tables: [`docs/dev-results.md`](docs/dev-results.md) and [`docs/final-results.md`](docs/final-results.md).

## Seven houses in the night

<p align="center"><img src="docs/readme/houses.jpg" alt="The site's opening map: seven lit houses on a hill under the Milky Way, from the Observatory on the left to the House of the Astrologer, the House of the Machine, the Anatomy Theatre, the House of Chance, a small booth called Your Own Belief and the Vigil tower on the right." width="100%"></p>

The site opens on a night map. Each idea lives in its own house; you walk in, a narrator talks you through it, and
the evidence hangs on the wall. Numerals give the suggested order, but every door is open. Prefer to scroll? *Read
as one page* shows the same story as a single linear page. The browser computes nothing: every number comes from the
Python lab.

1. **The Observatory.** The sky over the price: moon phases, Mercury stations and eclipses drawn above four years of
   Bitcoin, with a sky map that turns as the playhead moves.
2. **The House of the Astrologer.** Each rule's LONG and SHORT windows, every paper trade, and *why did the bot
   trade?*, followed from a fill back to the rule, the sky event and the moment it happened.
3. **The House of the Machine.** The Machine writes its own book of omens from the prices. Two more books are written
   from shuffled prices. Can you tell which one is real?
4. **The House of Chance.** A thousand impostors trade the same rule on shifted calendars. Where does the real one
   fall in the cloud?
5. **The Anatomy Theatre.** Death certificates for all twelve tests, with a cause of death and a detection limit
   for each.
6. **Your Own Belief.** The menu (below).
7. **The Vigil.** After the final, all three oracles keep trading on paper, one day at a time, in public, on a
   hash-chained ledger nobody can quietly rewrite. *Built; goes live after the owner's go-live step.*

Narration is voiced locally with Kokoro-82M and is off until you turn sound on.

## Your own belief: the menu

<p align="center"><img src="docs/readme/menu-pick.jpg" alt="The Your Own Belief booth: a crystal ball between red curtains. The narrator's box says the menu's best-looking rule went from a Sharpe of 0.37 in 2020–2023 to −0.17 in 2024–2026 and lost money." width="100%"></p>

Have a belief of your own? Combine **42 sky states** (moon phases, retrogrades, eclipses, aspects, Sun and Moon
signs) with a bet, a coin and a market, and read a precomputed autopsy: **480 testable rules**, each against 500
shifted calendars of itself. The menu was pre-registered in [`rules/menu.yaml`](rules/menu.yaml) and
[`docs/preregistration-2026-12-03-menu.md`](docs/preregistration-2026-12-03-menu.md) before any menu number
existed.

- None of these rules receives a verdict. If the sky carried no information at all, about **24** of the 480 would
  still show p < 0.05 in 2020–2023 by chance alone; **34** do, and the rules overlap heavily, so that gap means
  little.
- **The best of the menu.** The selection rule was fixed in advance: the futures rule with the smallest development
  p-value. It is *Sun in cardinal signs, long while it holds, short otherwise, on Bitcoin* (p = 0.002), which is
  really a calendar, not a sky event. Its Sharpe went from **0.37** in 2020–2023 to **−0.17** in 2024–2026, and the
  account lost about 60%.
- *A low p-value found by browsing is a reason for a new pre-registered test, not evidence.*

## How the autopsy works

<p align="center"><img src="docs/readme/pipeline.svg" alt="The sky (JPL ephemeris, sky events, pre-registered rules) and the market (Binance Vision candles and funding) feed a paper engine; results face 1,000 Chance calendars and a Holm correction over 12 tests, become death certificates and are exported to the web theatre." width="100%"></p>

- **No look-ahead.** The decision is taken at the day's close and filled at the next day's open, with 0.1%
  commission and 5 bps slippage per fill.
- **Real costs of shorting.** Futures mode pays and receives Binance's historical funding. Leverage of 1x–3x can be
  chosen and liquidates the account; verdicts always use 1x.
- **Strict verdict.** An oracle is *alive* only if it beats Chance with a Holm-corrected p < 0.05 in development
  *and* stays above Chance's median in the test period, which stayed sealed until the single final run.
- **Pre-registration is the evidence.** Rules, statistics, seeds and the test family were each committed before the
  code that could produce a result from them. See the git history.

## Built with Kiro

Kiro wrote the lab from specs, under steering, through a narrowly permitted custom agent, and mostly overnight:

- **Steering** ([`.kiro/steering/`](.kiro/steering/)) fixes the architecture (Python computes, the browser only
  renders), the no-keys/no-orders rule and a working style of naming what is hard before solving it.
- **Specs** ([`.kiro/specs/`](.kiro/specs/)) give EARS requirements, a design and tasks for each feature: sky-events,
  market, rules, paper-engine, report, export, app, machine, menu and vigil. Property-based tests come from the requirements'
  correctness properties.
- **Custom agent** ([`.kiro/agents/lab-builder.json`](.kiro/agents/lab-builder.json)) may run only `uv`, `pytest`,
  the package CLI and `npm --prefix web`. It may not use `curl`, `git push` or `rm -rf`, and may not write the
  pre-registered rules. An orchestrator reviews and commits each step.
- **Headless CLI runs** built the core in one night (sky to market to rules to engine to report, 659 tests green),
  then the Machine, the final run, the Vigil, the houses and the menu. At submission: 1,147 Python tests and 328 web
  tests, plus an axe accessibility scan with zero violations. About 2,100 Kiro credits in all.
  The log of what Kiro got wrong and how it was caught is in [`docs/kiro-usage.md`](docs/kiro-usage.md).

<details>
<summary><b>Run it yourself</b></summary>

Requires [uv](https://docs.astral.sh/uv/), Python ≥ 3.11 and Node.js 26.

```sh
# the site (web/data is committed, so no Python is needed)
npm --prefix web ci
npm --prefix web run dev        # http://localhost:5173/
npm --prefix web run build      # static site in web/dist/, with size, contrast and static checks

# the lab
uv sync
uv run pytest -q -m "not slow"  # fast subset, under a minute
uv run pytest -q                # everything, about 2.5 minutes
uv run python -m astral_autopsy build --out web/data   # re-export (needs the data cache and de421.bsp)
```

The ephemeris tests need `de421.bsp` in `~/.cache/astral_autopsy/` (or `ASTRAL_AUTOPSY_CACHE`). Tests never download
it; without the file they are skipped with a reason.

</details>

<details>
<summary><b>Data and the sealed test period</b></summary>

- **Market:** public read-only files from [data.binance.vision](https://data.binance.vision): spot daily klines and
  USD-M perpetual funding for BTCUSDT and ETHUSDT. Futures are priced on spot candles with the perpetual's historical
  funding, which is a documented approximation.
- **Sky:** NASA JPL `de421.bsp`, read through [Skyfield](https://rhodesmill.org/skyfield/). The star catalogue and
  constellation lines come from [d3-celestial](https://github.com/ofrohn/d3-celestial) (BSD-3-Clause).
- **Seal:** `market.load_ohlcv` and `market.load_funding` refuse any day from 2024-01-01 to 2026-10-31 unless the
  caller writes `unseal_test=True`. No test and no default path does. Only three paths may: the single final run,
  the menu's descriptive test block and the Vigil's pre-live loader, and the last two refuse to run unless
  `results/final-record.json` exists with the hash written by that final run.
- **Committed:** a small sample slice (2020-01 to 2020-03) for offline tests. The full cache and the ephemeris are
  gitignored.

</details>

<details>
<summary><b>The five pre-registered Astrologer rules</b></summary>

| Rule | Window → position (FLAT otherwise) |
|---|---|
| `lunar-new-long-full-short` | last quarter → first quarter: LONG; first quarter → last quarter: SHORT |
| `mercury-retrograde-short` | station retrograde → station direct: SHORT |
| `lunar-eclipse-bearish-window` | 72 h either side of a lunar eclipse: SHORT |
| `venus-jupiter-benefic-long` | Venus–Jupiter at 0°, 60° or 120° within 3°: LONG |
| `mars-saturn-hard-aspect-short` | Mars–Saturn at 0°, 90° or 180° within 3°: SHORT |

Sources and direction notes: [`docs/astrologer-sources.md`](docs/astrologer-sources.md).

</details>

## Licence and credits

MIT. See [`LICENSE`](LICENSE). Skyfield is MIT; the d3-celestial data is BSD-3-Clause. The house paintings and the
README illustrations were generated with Google Gemini for this project. The narration was synthesised locally with
Kokoro-82M (Apache-2.0), voice `bm_george`. Market data and the ephemeris are read-only inputs under their
providers' terms.

<sub>Not financial advice. The literature reports small, contested lunar-phase and Mercury-retrograde effects in
equities, usually explained by investor beliefs rather than the sky. The evidence for crypto is weak.</sub>
