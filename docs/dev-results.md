# Development-period results (2020-01-01 .. 2023-12-31)

Run on 2026-12-01 with `python -m astral_autopsy dev-report`, right after the Holm family was confirmed (fe95c14).
Full output: `results/dev-report-2026-12-01.json`. The test period (2024-2026) is still sealed.

Family: 5 pre-registered Astrologer rules x BTCUSDT, ETHUSDT, futures, 1x, plus 2 reserved Machine tests (m = 12;
the Machine tests enter with p = 1 until the Machine exists, which can only make the adjusted p-values smaller later).

| Rule | Asset | Sharpe | p (raw) | p (Holm) | Detection limit (perm., %/active day) | Verdict |
|---|---|---|---|---|---|---|
| `lunar-new-long-full-short` | BTC | 0.32 | 0.188 | 1.00 | 0.26 | dev_fail |
| `mercury-retrograde-short` | BTC | -0.96 | 0.887 | 1.00 | 0.59 | dev_fail |
| `lunar-eclipse-bearish-window` | BTC | 0.11 | 0.263 | 1.00 | 1.18 | dev_fail |
| `venus-jupiter-benefic-long` | BTC | 0.38 | 0.312 | 1.00 | 0.84 | dev_fail |
| `mars-saturn-hard-aspect-short` | BTC | 0.15 | 0.219 | 1.00 | 0.72 | dev_fail |
| `lunar-new-long-full-short` | ETH | -0.30 | 0.581 | 1.00 | 0.43 | dev_fail |
| `mercury-retrograde-short` | ETH | 0.13 | 0.143 | 1.00 | 0.53 | dev_fail |
| `lunar-eclipse-bearish-window` | ETH | -0.09 | 0.410 | 1.00 | 1.86 | dev_fail |
| `venus-jupiter-benefic-long` | ETH | 0.25 | 0.494 | 1.00 | 0.92 | dev_fail |
| `mars-saturn-hard-aspect-short` | ETH | -0.12 | 0.404 | 1.00 | 0.99 | dev_fail |

No rule passes; the smallest raw p is 0.143, before any correction. Every rule fails the development stage, so none
can be "alive" after the test period either.

Checks done by hand: Sharpe for `lunar-new-long-full-short` / BTC recomputed from the reported mean and sd
(0.000601 / 0.035396 x sqrt(365) = 0.324, report 0.325).

## Note: futures buy-and-hold reference is liquidated

The futures buy-and-hold reference shows a total return of -100% for both assets (spot: BTC +486%, ETH +1643%).
This is not a code bug: an independent recomputation (units fixed at entry, longs pay funding on the current
notional) gives about 24,400 USDT of funding paid by end-2021 on a 10,000 USDT account and equity reaching zero at the
2022-06-18 low, the same as the engine. It is a consequence of the engine design (units fixed at entry, no daily
rebalancing): "1x" is 1x only on the day of entry. Verdicts are not affected (the rules re-enter often and the Chance
null uses the same engine), but the reference should not be shown as "holding BTC with futures" without that caveat.

## 2026-12-02: the Machine, the complete Holm family, the Book and the prophecy test

Run on 2026-12-02 under the Machine pre-registration (`docs/preregistration-2026-12-02-machine.md`, ff5c406), with
nothing changed after seeing a number:

- `python -m astral_autopsy machine-dev --date 2026-12-02` wrote `results/machine-dev-2026-12-02.json`
  (sha256 `85abc94e…68ea9182`). Runtime 272 s in one process: sky features 7 s, the four label-shuffled nulls
  65.3 / 64.9 / 65.8 / 68.6 s (BTC futures, BTC spot, ETH futures, ETH spot; N = 1000 walk-forward retrainings
  each), walk-forward, Book and prophecy under 0.1 s each. Budget: 3 min per Test, 12 min for the four.
- `python -m astral_autopsy dev-report --machine results/machine-dev-2026-12-02.json --reference
  results/dev-report-2026-12-01.json --out results/dev-report-2026-12-02.json` wrote the new report. The
  `--reference` check passed: every Astrologer verdict (Sharpe, null, raw p, k, detection limit) and both
  buy-and-hold references are identical to the 2026-12-01 file, and no Holm-adjusted p rose. The 2026-12-01 file is
  unchanged.

Only 2020-01-01..2023-12-31 market data were loaded. The test period is still sealed.

### The Machine's development Tests

Walk-forward Sharpe over all 1460 daily returns, including the FLAT warm-up year 2020. Chance: 1000 walk-forward
retrainings with each training window's labels rotated. Spot rows are descriptive and not in the family.

| Test | Sharpe | Chance median | p (raw) | p (Holm, m = 12) | Detection limit (perm., %/active day) | Verdict |
|---|---|---|---|---|---|---|
| Machine BTC futures 1x | -0.44 | -0.20 | 0.712 (k = 712) | 1.00 | 0.30 | dev_fail |
| Machine ETH futures 1x | -0.70 | -0.05 | 0.932 (k = 932) | 1.00 | 0.33 | dev_fail |
| Machine BTC spot 1x | -0.08 | 0.16 | 0.751 | (descriptive) | 0.34 | descriptive |
| Machine ETH spot 1x | -0.04 | 0.49 | 0.940 | (descriptive) | 0.40 | descriptive |

Both futures Tests sit below the Chance median. 54 of the 1000 ETH futures Chance machines were liquidated at 1x
(none for BTC); the real Machine was not.

### Holm over the complete family (m = 12)

| Rank | Test | p (raw) | p (Holm) | Passes |
|---|---|---|---|---|
| 1 | `mercury-retrograde-short` ETH | 0.143 | 1.00 | no |
| 2 | `lunar-new-long-full-short` BTC | 0.188 | 1.00 | no |
| 3 | `mars-saturn-hard-aspect-short` BTC | 0.219 | 1.00 | no |
| 4 | `lunar-eclipse-bearish-window` BTC | 0.263 | 1.00 | no |
| 5 | `venus-jupiter-benefic-long` BTC | 0.312 | 1.00 | no |
| 6 | `mars-saturn-hard-aspect-short` ETH | 0.404 | 1.00 | no |
| 7 | `lunar-eclipse-bearish-window` ETH | 0.410 | 1.00 | no |
| 8 | `venus-jupiter-benefic-long` ETH | 0.494 | 1.00 | no |
| 9 | `lunar-new-long-full-short` ETH | 0.581 | 1.00 | no |
| 10 | Machine BTC | 0.712 | 1.00 | no |
| 11 | `mercury-retrograde-short` BTC | 0.887 | 1.00 | no |
| 12 | Machine ETH | 0.932 | 1.00 | no |

The first Holm step already gives 12 x 0.143 = 1.71, capped at 1, and later steps can only stay at 1. The
adjusted values are the same as in the 2026-12-01 report (where the Machine entered as p = 1). No oracle passes the
development stage, so none can be "alive" after the test period.

### The Book of the Machine (in-sample, descriptive, no verdict)

Strong cells are cells with |t| >= 2 among the 92 sky cells. Chance Books are built on returns circularly shifted
against the sky calendar (1000 shifts).

| Asset | Strong cells, real Book | Chance median | Share of Chance Books with at least as many |
|---|---|---|---|
| BTC | 10 | 10 | 603/1001 = 0.60 |
| ETH | 13 | 12 | 319/1001 = 0.32 |

A real Book has about as many "strong" cells as a Book written on shuffled dates. Which of the three exported Books
is the real one is not written here, so the act-3 reveal is not spoiled: it is stored in
`results/machine-dev-2026-12-02.json` at `book.<asset>.trio.reveal.real_slot`. The doctrine text is also left out of
this file, since it names the real Book's cells.

### The prophecy test (separate pre-registered family, one test per asset, alpha = 0.05)

Book learned on 2020-01-01..2021-12-31, applied as votes on 2022-01-01..2023-12-31, futures 1x.

| Asset | Sharpe 2022-23 | Chance median | p | Held | LONG / SHORT / FLAT days | Labels kept / flipped / silent in 2022-23 (of 73) |
|---|---|---|---|---|---|---|
| BTC | -0.23 | -0.07 | 445/672 = 0.662 | no | 615 / 34 / 81 | 40 / 30 / 3 |
| ETH | -0.02 | -0.09 | 174/672 = 0.259 | no | 710 / 0 / 20 | 38 / 32 / 3 |

The prophecy did not hold for either asset (C4): no test-period prophecy test is added, and no frozen whole-period
Book was built. Chance for the prophecy has 671 draws, not the 1000 the pre-registration text names: a 730-day
series has only 671 admissible circular shifts (30..700 days, none excluded by the correlation cap), and the
report's circular-shift null then uses each of them once (`circular_shift_exhaustive`). The smallest possible p is
1/672, so the test could still pass at 0.05. Only 40 and 38 of the 70 labels that were not silent kept their sign in a Book learned on 2022-23
alone, close to a coin flip. The ETH prophecy is close to always-long: the 2020-21 bull market made almost every
cell benefic.

Drivers (share of the 2022-23 vote sum): BTC: Moon 38.6%, fast inner planets 34.9%, Sun 15.7%, slow planets 10.8%;
the Moon's cells drive it most. ETH: fast inner planets 47.9%, Moon 33.6%, Sun 11.0%, slow planets 7.5%; the fast
inner planets drive it most. Neither result is driven by the slow planets or the Sun. Their labels are still worth
reading plainly: the Sun and slow-planet labels are identical for the two assets, because they are date labels. The
only non-silent Jupiter and Saturn cells are Capricorn, Aquarius (and Jupiter in Pisces), the signs those planets
occupied in 2020-21, so "Jupiter in Aquarius is benefic" just means "2021 was a bull year". A Sun-sign cell is a
calendar month.

### The in-sample Horoscope (final development tree, act 3 only)

One depth-3 tree fitted on every development label (1459 rows) and judged on the same days. It is in-sample, it
never feeds a verdict, and the "probability" is a class-balanced leaf share, not a calibrated probability.

BTC (in-sample Sharpe 0.10, total return -53%, 1116 of 1460 days SHORT): the in-sample curve does not rise for BTC.

- When the Moon's elongation runs from 251.4° to 288.6° (waning gibbous to waning crescent) and a lunar eclipse is at most 80.8 days away, the Machine goes LONG (strength 3; fired on 62 training days: 43 up, 19 not up)
- When the Moon's elongation runs from 251.4° to 288.6° (waning gibbous to waning crescent) and a lunar eclipse is more than 80.8 days away, the Machine goes LONG (strength 1; fired on 92 training days: 51 up, 41 not up)
- When the Moon's elongation runs from 242.5° to 251.4° (waning gibbous to waning gibbous) or from 288.6° to 297.5° (waning crescent to waning crescent), the Machine goes SHORT (strength 3; fired on 74 training days: 29 up, 45 not up)
- When the Moon's elongation runs from 219.1° to 242.5° (waning gibbous to waning gibbous) or from 297.5° to 320.9° (waning crescent to waning crescent), the Machine goes LONG (strength 2; fired on 189 training days: 110 up, 79 not up)
- When the Moon's elongation runs from 320.9° to 219.1° (waning crescent to waning gibbous), the Machine goes SHORT (strength 1; fired on 1042 training days: 511 up, 531 not up)

ETH (in-sample Sharpe 1.52, total return +4742%):

- When the Moon's elongation runs from 251.3° to 271.2° (waning gibbous to waning crescent) and Venus is direct, the Machine goes LONG (strength 1; fired on 77 training days: 44 up, 33 not up)
- When the Moon's elongation runs from 271.2° to 288.7° (waning crescent to waning crescent) and Venus is direct, the Machine goes LONG (strength 3; fired on 63 training days: 43 up, 20 not up)
- When the Moon's elongation runs from 288.7° to 251.3° (waning crescent to waning gibbous), Venus is direct and a lunar eclipse is at most 163.5 days away, the Machine goes LONG (strength 1; fired on 1131 training days: 599 up, 532 not up)
- When the Moon's elongation runs from 288.7° to 251.3° (waning crescent to waning gibbous), Venus is direct and a lunar eclipse is more than 163.5 days away, the Machine goes SHORT (strength 3; fired on 61 training days: 24 up, 37 not up)
- When Venus is retrograde and the last lunar eclipse was at most 84.8 days ago, the Machine goes SHORT (strength 1; fired on 67 training days: 32 up, 35 not up)
- When Venus is retrograde and the last lunar eclipse was more than 84.8 days ago, the Machine goes SHORT (strength 3; fired on 60 training days: 23 up, 37 not up)

Neither final tree splits on the Sun's sign. A range such as "from 320.9° to 219.1°" wraps through 0°: it is every
elongation except 219.1°..320.9°.

### Calibration of the Machine's null (run once on 2026-12-02, before this run)

200 synthetic machines x 99 null draws, seeds `CAL_SEED` (machine tasks, item 19). Share with p < 0.05 when there
is no effect: 0.025 (pre-registered bound [0.02, 0.09], passes). Measurements without a bound: regime/clock
returns 0.070 for the window-rotation null, 0.050 for an iid-per-window shuffle, 0.050 for a shifted sky.

### Spot-check: the Machine's BTC futures Sharpe and p from the raw outputs

The Sharpe is recomputed from the stored walk-forward position codes through the engine's daily returns, and the p
from the stored 1000 null Sharpe values with p = (k + 1) / (N + 1). Development data only:

```python
import json, math
import numpy as np
from astral_autopsy import engine, market

d = json.load(open("results/machine-dev-2026-12-02.json"))
v = d["machine"]["BTCUSDT"]["verdicts"]["futures"]
codes = np.array(d["machine"]["BTCUSDT"]["walk_forward"]["codes"], dtype=np.int8)  # 1 LONG, 0 FLAT, -1 SHORT
t0, t1 = market.DEV_START, market.DEV_END
o = market.load_ohlcv("BTCUSDT", t0, t1)
f = market.daily_funding(market.load_funding("BTCUSDT", t0, t1), t0, t1)
cfg = engine.EngineConfig(mode="futures", leverage=1)
r = engine.returns_fast(engine.prepare_market(o, f, cfg), codes[None, :], cfg)[0]  # 1460 daily returns
s = math.sqrt(365) * r.mean() / r.std(ddof=1)
k = int((np.array(v["null"]["sharpes"]) >= s).sum())
print(s, v["dev"]["sharpe"], (k + 1) / 1001, v["p"])
```

Result on 2026-12-02: Sharpe -0.43894 both ways, k = 712, p = 713/1001 = 0.7123 both ways. Running the same codes
through `engine.run` (the full engine) gives the same daily returns (largest difference 0.0).
