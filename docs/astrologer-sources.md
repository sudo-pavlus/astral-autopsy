# Astrologer oracle — candidate rules and sources

Status: **candidates, not yet pre-registered.** The final list is frozen in `rules/astrologer.yaml` with its own commit
before any backtest runs. Research done 2026-12-01; every URL below was opened unless marked otherwise.

## Candidates

| Rule id | Claim | State window → position (FLAT otherwise) | Sources |
|---|---|---|---|
| `lunar-new-long-full-short` | Returns are higher around the new moon, lower around the full moon | last quarter → first quarter (new moon half): LONG; first quarter → last quarter (full moon half): SHORT | Yuan, Zheng & Zhu, "Are investors moonstruck?" https://personal.lse.ac.uk/yuan/papers/lunar.pdf (48 countries, 3–5%/yr); Dichev & Janes 2001 via https://www.cfo.com/news/bad-moon-rising/675658/ ; practitioner: https://www.euromoney.com/article/b12kjm6bfrzzqp/full-moon-half-moon-total-eclipse |
| `mercury-retrograde-short` | Returns are lower while Mercury is retrograde | station retrograde → station direct: SHORT | "Long Live Hermes! Mercury Retrograde and Equity Prices" (48 countries, 1973–2019, −3.33%/yr) via https://www.aaii.com/journal/article/17803-mercury-retrograde-adversely-affects-stock-returns ; Merriman: https://www.fxstreet.com/analysis/weekly-column-mercury-retrograde-and-the-stock-market-202408182150 |
| `lunar-eclipse-bearish-window` | Markets dip / crashes cluster near lunar eclipses | lunar eclipse ±3 days: SHORT | Lepori via https://foreignpolicy.com/2009/12/19/how-high-the-moon/ (pools solar + lunar); Puetz via https://fortune.com/2017/08/19/solar-eclipse-stock-market-crash/ ; Skinner: https://www.fxstreet.com/analysis/may-23rd-could-mark-the-start-of-decline-in-stocks-202104260835 |
| `venus-jupiter-benefic-long` | The two "benefics" in harmonious aspect are bullish | Venus–Jupiter 0/60/120° within 3° orb: LONG | https://empiricalastrology.substack.com/p/the-benefic-alliance-of-venus-and (states the assumption; its own test: not significant); https://www.uraniatrust.org/astrology/financial-astrology |
| `mars-saturn-hard-aspect-short` | Mars–Saturn hard aspects bring sharp sell-offs | Mars–Saturn 0/90/180° within 3° orb: SHORT | https://brameshtechanalysis.com/2025/10/04/a-traders-guide-to-financial-astrology-predicting-market-turns-with-cosmic-cycles/ ; Merriman: https://www.fxstreet.com/analysis/weekly-column-the-jupiter-saturn-square-and-its-implications-202407142205 . **Disagreement:** Krohn 1912 and Matlock 1977 (via Urania Trust) report the opposite or mixed |
| `jupiter-saturn-hard-aspect-short` | Jupiter–Saturn hard aspects mark tops | Jupiter–Saturn 90/180° within 3° orb: SHORT | Merriman (FXStreet, 2024-06 and 2024-07 columns) |

Rejected: Sun in Libra/Scorpio season (single 2017 comment), waxing/waning (direction unresolved), Moon-sign rules
(no source with a direction could be opened).

## Direction notes

- Lunar: the only claim with peer-reviewed support, but for equities. Crypto studies find nothing
  (https://research.hacettepe.edu.tr/en/publications/do-lunar-cycles-affect-bitcoin-prices-2/ ,
  https://ecoinometrics.substack.com/p/ecoinometrics-wen-moon).
- Mercury retrograde: the academic study says lower returns (SHORT); practitioners say "choppy", not bearish.
- Eclipse: all sources bearish; the strongest study pools solar and lunar eclipses.

## Event counts 2020-01-01 … 2026-10-31 (Skyfield, de421, daily sampling, 3° orb)

| Rule | Development 2020–2023 | Test 2024–2026 |
|---|---|---|
| Mercury retrograde | 13 periods, 288 days | 9 periods, 190 days |
| Lunar eclipse | 10 | 6 |
| Venus–Jupiter 0/60/120 | 17 windows, 96 days | 16 windows, 99 days |
| Mars–Saturn 0/90/180 | 9 windows, 134 days | 6 windows, 52 days |
| Jupiter–Saturn 90/180 | **0** | 3 windows, 94 days |
| (Jupiter–Saturn 0, for reference) | 1 window (Nov 2020), 54 days | 0 |

Jupiter–Saturn hard aspects never occur in the development period, so that rule cannot be developed or checked
before the test period.

## Not verified

The Mercury-retrograde paper itself (only the AAII summary was read; SSRN 4074620 and the AUT PDF were blocked);
Dichev & Janes original; exact window definitions in Yuan/Zheng/Zhu; Lepori lunar-only results; Crawford/Meridian
lunar rules.
