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
