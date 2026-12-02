# Machine: decisions on the open questions (2026-12-02)

Taken by the orchestrator under the owner's rule for technical and statistical defaults; the owner delegated these
three. They are recorded after the development-period results were seen, and each says so.

| # | Question | Decision | Reason |
|---|---|---|---|
| 1 | Prophecy null size | Keep the exhaustive enumeration of all 671 admissible circular shifts (smallest possible p = 1/672). This is a **documented deviation** from the pre-registered N = 1000, recorded **after** the development result was seen. | A 730-day series admits only 671 shifts of 30..700 days; the report's established rule then uses each once (`circular_shift_exhaustive`). An exact enumeration is stricter than 1000 random draws with repeats. The outcome does not depend on it: the prophecy failed on both assets (BTC p 0.662, ETH p 0.259), far from 0.05. |
| 2 | Conviction (probability → 1x/2x/3x) | **Descriptive only, permanently.** No test, no family, never part of any verdict. | Adding a test now, after the development results are known, would be a forking path. |
| 3 | The intermittent leaf mismatch | **Stays open**, with the guard in `_fit_core` that names the failure if it returns, and the stress test. | It was seen once under heavy parallel load and never reproduced; a rerun of `machine-dev` in a fresh process was byte-identical. |
