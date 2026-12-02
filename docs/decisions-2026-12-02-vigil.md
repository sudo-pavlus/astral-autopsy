# Vigil decisions (2026-12-02)

Taken by the orchestrator under the owner's rule for technical and statistical defaults (reasoned proposal, no
result seen: no live day exists). They become binding only when `rules/vigil.yaml` is committed on or before the
go-live day, as `.kiro/specs/vigil/` requires; until then the owner can change any of them. Items that need the
owner (push, Actions, Pages, deploy key, branch protection, steering changes, the final-evaluation file) are listed
in `docs/DESIGN-REPORT.md` and are not decided here.

| # | Question (spec open question) | Decision | Reason |
|---|---|---|---|
| 1 | Chance in the Vigil | One **twin** per Astrologer rule and for the Machine: in the market on exactly the days its oracle is, direction by a public 50/50 coin at each new position. Not a fresh daily flip, not a frequency-matched daily flip. | A daily flip reverses about every other day at about 0.30 % per reversal (about −42 % a year in costs alone), so every rule would beat Chance for reasons that have nothing to do with the sky; a frequency-matched flip has the same turnover problem and can never take the other side for one-direction rules. The twin's known bias (fewer reversals for the lunar rule and the Machine) favours Chance, so it can only make an oracle look worse. The owner named two options; this third one is recorded with its reason. |
| 2 | Coin salt | The fixed public string `astral-autopsy-vigil-2026`, coin = SHA-256 of the date and the salt as the spec defines. | Fixed before any live price; anyone can recompute every flip. |
| 3 | Settling futures days | Final only with the monthly funding file and its checksum (1 to about 32 days after the day); newer days are a dashed "provisional" tail with funding at zero, never written to the ledger. | Uses only the data source already allowed by `tech.md` and verifiable with checksums; the `fapi` endpoint would need a steering change and is probably blocked on US runners. |
| 4 | Machine model hand-over lag | 0 days (the pre-registered procedure unchanged); the first decision of each month is flagged as published after its fill, and the ledger replay proves it used no later data. | A 1-day lag would change a pre-registered setting. |
| 5 | End of the Vigil | No end date. | A living bot; the detection-limit line, not a deadline, says what the days can show. |
| 6 | Reading published effect sizes | The generous reading (annual effect / 252 as the rule's own daily edge), so "at least N days" is a true lower bound. | The honest direction: it can only understate how long one must wait. |
| 7 | Publishing the ledger | `web/data/live/ledger/`, public, so anyone can check the hash chain. | Verifiability. |
