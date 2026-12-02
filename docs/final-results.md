# Final results: the sealed test period, opened once

The single final evaluation was run once by the owner on 2026-12-02, at commit `beb21d9`:

```bash
uv run python -m astral_autopsy final --i-am-the-owner-and-this-is-the-single-final-run --date 2026-12-02
```

- It ran in about 10 minutes and exited with status 0.
- The output was committed as `51ee252`:
  - `results/final-2026-12-02.json` (sha256 `e3b79d5e…`)
  - `results/final-record.json` (sha256 `98bb4dad…`)
- The record lists every market file read, with its sha256, plus the git HEAD and the rules hash.
- Both drift guards passed. The Astrologer's development-period positions and the Machine's walk-forward codes were
  reproduced day for day from the committed development results.
- **It must never be run again.**

Test period: 2024-01-01 to 2026-10-31, 1035 days. The statistics are pinned in report Requirement 12.5:

- For each family test, the test-period Sharpe at 1x is compared with the median of a test-period Chance built by
  the same method:
  - for the Astrologer, a circular shift with the exhaustive branch, 736 admissible shifts;
  - for the Machine, the continued walk-forward with its window-rotation null, N = 1000.
- `alive` requires `dev_pass` **and** a test-period Sharpe strictly above that median.
- No test-period p-value, Holm correction or detection limit exists, by design.

## The verdict

**0 of 12 alive.** Every family test is dead, and the cause is chance: none passed the development stage
(`docs/dev-results.md`), so under the pre-registered rule the test years could not rescue any of them.

| Test (futures, 1x) | Development | Test Sharpe 2024–2026 | Chance median (test) | Above the median? | Alive |
|---|---|---|---|---|---|
| New Moon long, Full Moon short, BTC | dev_fail | −0.89 | 0.26 | no | no |
| New Moon long, Full Moon short, ETH | dev_fail | −0.60 | 0.33 | no | no |
| Mercury retrograde short, BTC | dev_fail | −0.06 | −0.28 | yes (descriptive) | no |
| Mercury retrograde short, ETH | dev_fail | −0.133 | −0.137 | yes, by 0.004 (descriptive) | no |
| Lunar eclipse bearish window, BTC | dev_fail | −1.00 | −0.09 | no | no |
| Lunar eclipse bearish window, ETH | dev_fail | −0.88 | −0.03 | no | no |
| Venus–Jupiter benefic long, BTC | dev_fail | 0.13 | 0.055 | yes (descriptive) | no |
| Venus–Jupiter benefic long, ETH | dev_fail | −0.02 | 0.007 | no | no |
| Mars–Saturn hard aspect short, BTC | dev_fail | −0.14 | −0.11 | no | no |
| Mars–Saturn hard aspect short, ETH | dev_fail | −0.37 | −0.04 | no | no |
| The Machine, BTC | dev_fail | −0.234 | −0.232 | no (by 0.002) | no |
| The Machine, ETH | dev_fail | −0.79 | −0.25 | no | no |

**The three above-median cases are descriptive and not significant.**

- Being above Chance's median says only that a test did better than half of the fake astrologers on these 1035
  days.
- With twelve tests, about six would land above the median by luck alone; three did.
- No test-period p-value exists, by the pre-registered rule.
- None of the three had passed the development stage, and the pre-registered verdict needs both stages.
- The Mercury ETH case is above its median by 0.004.

**Spot runs (descriptive, not in the family).**

- Several rules never hold a position in spot mode, because short-only rules are flat in spot. Their Sharpe is 0.
- Venus–Jupiter BTC spot: 0.16 against a median of 0.096.
- The Machine BTC spot: 0.31 against 0.29.
- These are not tests.

## Checks

- The orchestrator recomputed the Venus–Jupiter BTC test-period Sharpe by hand from the exported equity curve:
  0.1302, which matches.
- The site was rebuilt from the final file (`a52cbcb`). The export checked the record's hashes, and the reference
  gate passed.
- The prophecy (2020–21 Book → 2022–23) held for neither asset, so no test-period prophecy test was added (machine
  pre-registration C4).
- Conviction is descriptive only (`docs/decisions-2026-12-02-machine-open.md`).
