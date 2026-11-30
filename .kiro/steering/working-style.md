---
inclusion: always
---

# Working style

Before you design or implement anything non-trivial:

1. **Name what makes it hard.** List the parts that can go wrong: edge cases, numerical precision, time zones,
   boundary conditions, look-ahead leaks, performance. Write them down before writing code.
2. **Say what a simple solution would miss.** If you conclude the task is simple, state why that is true for this
   case. If you are not sure, treat it as hard.
3. **Check against reality, not against your own reasoning.** Verify astronomical results against a reference
   (known moon phase dates, known Mercury retrograde stations) and financial results against a hand-computed case.
4. **Report uncertainty plainly.** If something is unverified, untested or approximated, say so in the task summary.
   Do not mark a task done while a test is skipped or failing.
5. **Prefer small, verified steps** over one large change.
