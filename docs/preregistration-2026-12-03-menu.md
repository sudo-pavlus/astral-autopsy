# Pre-registration: the menu (act 5b, "Your own belief"), 2026-12-03

Not financial advice. Paper trading only. Everything in the menu is descriptive. No Combo is in the Holm family, and no
Combo receives a verdict.

## What is fixed here, and when

This note is committed together with `rules/menu.yaml`, before any menu code runs and before any menu number exists.
The owner approved the content on 2026-12-03.

Already known at this point (stated so that nobody has to infer it):
- The development and test-period results of the 12 pre-registered tests. The final evaluation ran once, on
  2026-12-02 (`results/final-2026-12-02.json`).
- The menu itself was specified on 2026-12-01 (`.kiro/specs/menu/`), before any result. Its 42 states are the ones that
  spec lists, unchanged. No state was added, removed or reworded after any result was seen.

## The menu

- **Size.** 42 sky states × 4 mappings × 2 assets (BTCUSDT, ETHUSDT) × 2 modes (futures, spot): 672 grid keys. The
  menu spec expects 480 testable Combos; the unavailable keys are structural (spot never holds a short, complement
  duplicates and similar). The build reports the final count. If it differs from 480, the build says so rather than
  hiding it.
- **Chance.** `n_null: 500` circular shifts per Combo, using the report's method and constraints. The smallest
  possible p is 1/501. Pre-registered twins (a Combo whose positions equal an Astrologer test) reuse that test's
  1000-shift result.
- **Evaluation.** 1x, the same engine, the same costs and the same funding as the Astrologer. Each Combo gets a
  development-period certificate with its Sharpe, its one-sided p against its own Chance, and its descriptive
  detection limit (m = 1).

## Amendment to the menu spec: a test-period block (owner's decision, 2026-12-03)

The menu spec kept Combos sealed and left open question 1 ("test period for the menu") to the owner. The final
evaluation has now been run, and the owner chose **yes**:

- Every Combo also gets a **test-period block**, 2024-01-01 to 2026-10-31. It holds the test Sharpe and the median of a
  test-period Chance of 500 circular shifts, built the same way with a different seed key.
- The block is computed only when `results/final-record.json` exists with the sha256 recorded in the final run. The
  code refuses otherwise. `unseal_test=True` is allowed only in the menu's test-block path, behind that check.
- The block carries no p-value, no correction, no detection limit and no verdict. It shows only "above or below its
  Chance median".

## The "best of the menu" scene (selection rule fixed now)

The point of the scene: anyone who browses enough sky states will find one that looks good in 2020–2023. Does it hold
up afterwards?

1. **Candidates.** Every available futures Combo at 1x. Spot Combos are not candidates.
2. **The pick.** The candidate with the smallest one-sided development p-value against its own Chance. Ties are broken
   by menu order: state order in `rules/menu.yaml`, then mapping order (`long-in`, `short-in`, `long-in-short-out`,
   `short-in-long-out`), then BTCUSDT before ETHUSDT.
3. **What is shown.**
   - The pick's development curve and p.
   - Then its test-period curve against its test-period Chance median, whatever the result.
   - The page states, before revealing the test years, that the pick was chosen by browsing 480 rules and that about
     E of them would show p < 0.05 by chance alone. E is the exact expectation from the menu spec.
4. **No other selection** (best Sharpe, best of BTC only, best after costs, and so on) is computed or shown as "the
   best". The visitor can still browse any Combo, and each one shows its own development and test blocks.

## Texts

- No winner language anywhere in the menu.
- The browsing caveat from the menu spec ("A low p-value found by browsing is a reason for a new pre-registered test,
  not evidence.") is shown on the menu and on the pick.
