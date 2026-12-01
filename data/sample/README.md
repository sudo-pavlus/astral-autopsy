# Sample slice: Binance Vision daily klines and funding rates, 2020-01 .. 2020-03

> **Entertainment and educational project. Not financial advice.**
> There is no scientific evidence that astrology predicts returns. The literature reports small,
> contested lunar-phase and Mercury-retrograde effects in equities (usually explained by investor
> beliefs, not causation). Crypto evidence is weak.
> **Paper trading only.** No exchange accounts, no API keys, no order endpoints. Shorts, leverage
> and funding are simulated from public historical data.

This directory is the committed Sample root used by the offline unit tests (`tests/test_market.py`).
It has the same layout as the Data root (`data/cache/`, gitignored):

```
raw/<SYMBOL>/<SYMBOL>-1d-2020-0M.csv               (+ .csv.CHECKSUM)
funding/<SYMBOL>/<SYMBOL>-fundingRate-2020-0M.csv  (+ .csv.CHECKSUM)
```

for `SYMBOL` in `BTCUSDT`, `ETHUSDT` and `M` in 1, 2, 3 (development period only; the test period
2024-01 .. 2026-10 is never sampled).

## Source

Public, read-only files from [data.binance.vision](https://data.binance.vision) (no key):

- Klines: `data/spot/monthly/klines/<SYMBOL>/1d/<SYMBOL>-1d-2020-0M.zip`.
  The cache does not record which kline market it was downloaded from. Spot is inferred from the
  format (12 columns, no header row in every development-period file) and from the market spec; this
  is **not verified** against the download script. If the files turn out to be
  `data/futures/um/monthly/klines/...`, correct this line.
- Funding: `data/futures/um/monthly/fundingRate/<SYMBOL>/<SYMBOL>-fundingRate-2020-0M.zip`.

## Unmodified bytes

Each `.csv` is the single CSV member of the corresponding cache zip, byte for byte (no re-encoding,
no reformatting, no edits). The `.csv.CHECKSUM` files hold the sha256 of the `.csv` in Binance Vision
format. Regenerate with:

```
uv run python -m astral_autopsy sample --cache data/cache --out data/sample
```

which verifies each source zip against its `.CHECKSUM` before copying. The integration test checks
that a fresh regeneration matches these files exactly.

Rows: 31 + 29 + 31 = 91 daily klines per symbol (2020-02-29 included); 93 + 87 + 93 = 273 funding
events per symbol (8-hour interval).

## Source zip sha256 digests (from the cache `.CHECKSUM` files)

| file | sha256 |
|---|---|
| BTCUSDT-1d-2020-01.zip | `b77d84cc335299783f64e6ef845ffbab6cc6198a2c396cc1c2c6f8dd1a9db5a5` |
| BTCUSDT-1d-2020-02.zip | `808ebfc66e77113d4d5f4ead3a5e0eab4404b62548fa786b07830a4d73972152` |
| BTCUSDT-1d-2020-03.zip | `26a062af0efb4dbba71fa3db7a041629ee7cc4cf636ed13a98bf90f8fe0e1d0d` |
| BTCUSDT-fundingRate-2020-01.zip | `7f81b2f3694d13779e7e896b69d60cd61e9444d7b9f9e90df761935e1c1b76e2` |
| BTCUSDT-fundingRate-2020-02.zip | `6599466d108d120c64a078824326c063ed2d4335b3292e52c5e572f79166533a` |
| BTCUSDT-fundingRate-2020-03.zip | `eee845fde6336e29d25889563cba3d2cff2d4d640e51fb1f82ae9b28cedaee77` |
| ETHUSDT-1d-2020-01.zip | `60eb92d3c0010521ae0a80855f59aa1018b390492e5ee2fa9f1916afcf99bfc0` |
| ETHUSDT-1d-2020-02.zip | `a4927f2f99a99becee21abc71c16d4c8f44262f8f7d86c937a16b871071acfc1` |
| ETHUSDT-1d-2020-03.zip | `f9e9b8e0f556d30c624b9f8fc623dd366f29d9da7082c48b3f8ada4105ca81b3` |
| ETHUSDT-fundingRate-2020-01.zip | `0ce8da3b2ee7eceb6616efa215a2a1b1aab7b5b04becebe73634a95ec0abfa90` |
| ETHUSDT-fundingRate-2020-02.zip | `5a1de843dc3f098e86ca3c0979b38591d57d18664a1079588e61def93224fa06` |
| ETHUSDT-fundingRate-2020-03.zip | `0b9edb31ec6aedad0248d54e89b7ea5ff3cc4ab719519751db3de334caf54303` |

Redistribution of these rows under Binance's terms is an open question for the owner (see
`.kiro/specs/market/requirements.md`).
