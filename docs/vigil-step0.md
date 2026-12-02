# The Vigil, step 0: can the daily data be fetched without keys?

Measured 2026-12-02 around 01:40 UTC **from the orchestrator's machine** (not a US address). A GitHub-hosted runner
(US addresses) has not been measured: that needs a push and Actions enabled, which only the owner can approve.

| URL (public market data, no key) | Result here |
|---|---|
| `data.binance.vision/data/spot/daily/klines/BTCUSDT/1d/BTCUSDT-1d-2026-11-30.zip` and `.CHECKSUM` | 200; published 2026-12-01 01:48 UTC (about 1 h 50 min after the day closed). The file for 2026-12-01 was still 404, as expected. |
| `data.binance.vision/data/futures/um/daily/fundingRate/...` | 404 for every day tried: **funding is published monthly only** on data.binance.vision |
| `data.binance.vision/data/futures/um/monthly/fundingRate/BTCUSDT/BTCUSDT-fundingRate-2026-11.zip` | 200 |
| `data-api.binance.vision/api/v3/klines?symbol=BTCUSDT&interval=1d` (market-data-only endpoint) | 200 |
| `fapi.binance.com/fapi/v1/fundingRate?symbol=BTCUSDT` (public, no key) | 200 here; binance.com hosts are known to answer 451 to US addresses, so this must be measured on a runner |

What this means for a daily job:

- Spot daily candles with checksums are available about two hours after the UTC day closes.
- The futures players need the day's funding. It is not in the daily dump. Either the job reads the public
  `fapi` funding endpoint (works here; likely blocked on US runners), or a futures day is only settled once the
  monthly funding file appears (a lag of up to a month), because the job is append-only and must never rewrite a day.

The test: `.github/workflows/vigil-reachability.yml` (manual `workflow_dispatch` only, read-only permissions, no
secret, public market-data URLs only) prints the status of every URL above to the job summary. To run it: push,
enable Actions, start the workflow by hand once.

If the runner cannot reach the data: the fallback is a daily cron job on the owner's home server that runs
`python -m astral_autopsy live-update` and pushes with a deploy key scoped to this one repository. The owner creates
that key himself and must approve it explicitly; nothing is set up here.

## Result from a GitHub-hosted runner (2026-12-02)

The owner enabled Actions and ran `vigil-reachability` once on a GitHub-hosted runner (run 46944173449, success):

| URL | HTTP |
|---|---|
| `data.binance.vision` spot daily klines 1d, BTCUSDT and ETHUSDT, and their `.CHECKSUM` files | 200 |
| `data.binance.vision` futures/um **monthly** fundingRate 2026-11 | 200 |
| `data.binance.vision` futures/um **daily** fundingRate | 404 (that file type does not exist) |
| `data-api.binance.vision/api/v3/klines` | 200 |
| `api.binance.com`, `fapi.binance.com` | 451 (geoblocked on the runner) |

**Decision:** the Vigil runs on GitHub Actions and uses `data.binance.vision` only: no home-server cron and no
deploy key are needed. The site is served by GitHub Pages at `https://sudo-pavlus.github.io/astral-autopsy/` (base
`/astral-autopsy/`; the site's relative URLs were checked under that path).

**Funding:** funding arrives monthly only. Every futures day of the current month is therefore **provisional**:
it is shown as the dashed tail with funding 0 and is never written to the ledger. It is **settled** (written to the
ledger as final) once that month's funding file and its checksum land on `data.binance.vision`, 1 to about 32 days
after the day. This is what `.kiro/specs/vigil/` Requirement 9 and `vigil.py` already do (the final and provisional
layers; `provisional_funding`), and it matches the recorded default in `docs/decisions-2026-12-02-vigil.md` (3).
The `fapi` endpoint is not an option on the runner (451), so that alternative is closed.
