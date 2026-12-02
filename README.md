<p align="center">
  <img src="docs/readme/hero.jpg" alt="A candle-lit anatomy theatre under an open observatory dome. A brass zodiac wheel lies on the dissection table; an astrologer, a clockwork automaton and blindfolded Fortuna with her wheel stand around it." width="100%">
</p>

<h1 align="center">Astral Autopsy</h1>

<p align="center">
  <em>Three oracles. Four years of Bitcoin. One dissection table.</em><br>
  A candle-lit autopsy of financial astrology, performed with real astronomy, honest statistics and paper trades.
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
    <td valign="top"><b>The Machine</b><br>Writes a <i>new</i> astrology. A shallow decision tree that sees only the sky, learns walk-forward from prices, and prints what it believes as horoscope rules. <i>Being built.</i></td>
    <td valign="top"><b>Chance</b><br>Blind Fortuna, the patient null. The same rule on 1,000 shifted calendars: identical windows and costs, with timing that means nothing. Every oracle has to beat it.</td>
  </tr>
</table>

## The verdict so far

The development period (2020–2023) has been dissected. The test period (2024 – Oct 2026) is **sealed in code** and
will be opened exactly once, at the end.

| | Result |
|---|---|
| Astrologer tests (5 rules × BTC, ETH) | **10 of 10 dead**. Cause of death: chance |
| Smallest p-value, *before* any correction | 0.143 (Mercury retrograde, ETH) |
| Best Sharpe ratio | 0.38 (Venus–Jupiter, BTC); about a third of Chance's shifted calendars do as well |
| Machine | not yet spoken |
| Test period | sealed |

Every death certificate also states the **detection limit**: the smallest daily effect the test could have seen.
"No evidence" is not the same as "no effect", and the site says which one it is. Full table:
[`docs/dev-results.md`](docs/dev-results.md).

## The performance in five acts

The site is a scroll-driven story in a static web theatre. The browser computes nothing; every number comes from the
Python lab.

1. **The Summoning.** The sky over the price: moon phases, Mercury stations and eclipses drawn above four years of
   Bitcoin.
2. **The Astrologer speaks.** Each rule's LONG and SHORT windows, every paper trade, and *why did the bot trade?*,
   followed from a fill back to the rule, the sky event and the moment it happened.
3. **The Machine dreams.** The Machine writes its own book of omens from the prices. Two more books are written from
   shuffled prices. Can you tell which one is real?
4. **Chance.** A thousand impostors trade the same rule on shifted calendars. Where does the real one fall in the
   cloud?
5. **The Autopsy.** Death certificates, with a cause of death and a detection limit for each.

**Coming:** *The Vigil*. After the final, all three oracles keep trading on paper, one day at a time, in public, with
rules nobody can touch.

## How the autopsy works

```mermaid
flowchart LR
    A["JPL ephemeris<br/>(Skyfield)"] --> B["Sky events<br/>phases, stations,<br/>aspects, eclipses"]
    B --> C["Pre-registered rules<br/>→ daily LONG / FLAT / SHORT"]
    D["Binance Vision<br/>daily candles + funding"] --> E["Paper engine<br/>next-open fills, costs,<br/>funding, liquidation"]
    C --> E
    E --> F["Chance<br/>1,000 shifted calendars"]
    F --> G["Holm correction<br/>m = 12"]
    G --> H["Death certificates<br/>+ detection limits"]
    H --> I["Static JSON → web theatre"]
```

- **No look-ahead.** The decision is taken at the day's close and filled at the next day's open, with 0.1%
  commission and 5 bps slippage per fill.
- **Real costs of shorting.** Futures mode pays and receives Binance's historical funding. Leverage of 1x–3x can be
  chosen and liquidates the account; verdicts always use 1x.
- **Strict verdict.** An oracle is *alive* only if it beats Chance with a Holm-corrected p < 0.05 in development
  *and* stays above Chance's median in the sealed test period.
- **Pre-registration is the evidence.** Rules, statistics, seeds and the test family were each committed before the
  code that could produce a result from them. See the git history.

## Built with Kiro

Kiro wrote the lab from specs, under steering, through a narrowly permitted custom agent, and mostly overnight:

- **Steering** ([`.kiro/steering/`](.kiro/steering/)) fixes the architecture (Python computes, the browser only
  renders), the no-keys/no-orders rule and a working style of naming what is hard before solving it.
- **Specs** ([`.kiro/specs/`](.kiro/specs/)) give EARS requirements, a design and tasks for each feature: sky-events,
  market, rules, paper-engine, report, export, app, machine and menu. Property-based tests come from the requirements'
  correctness properties.
- **Custom agent** ([`.kiro/agents/lab-builder.json`](.kiro/agents/lab-builder.json)) may run only `uv`, `pytest`,
  the package CLI and `npm --prefix web`. It may not use `curl`, `git push` or `rm -rf`, and may not write the
  pre-registered rules. An orchestrator reviews and commits each step.
- **Headless CLI runs** built the core in one night: sky to market to rules to engine to report, at 659 tests green.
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
  caller writes `unseal_test=True`. No test and no default path does. Every verdict carries
  `test_period: sealed` until the single final run.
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

MIT. See [`LICENSE`](LICENSE). Skyfield is MIT; the d3-celestial data is BSD-3-Clause. The README illustrations
were generated with Google Gemini for this project. Market data and the ephemeris are read-only inputs under their
providers' terms.

<sub>Not financial advice. The literature reports small, contested lunar-phase and Mercury-retrograde effects in
equities, usually explained by investor beliefs rather than the sky. The evidence for crypto is weak.</sub>
