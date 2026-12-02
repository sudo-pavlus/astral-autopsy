# Design Document: export

Entertainment and educational project. **Not financial advice.** There is no scientific evidence that astrology predicts returns. **Paper trading only**: no exchange accounts, no API keys, no order endpoints. The export writes what the lab has already computed for the development period; it never touches the sealed test period.

Requirements: `.kiro/specs/export/requirements.md` ("Req N.M"). Data contract: `.kiro/specs/app/design.md`, "Data contract (`web/data/`)" ("app design") and `.kiro/specs/app/requirements.md` ("app Req N.M"). This design mirrors that contract and lists every place where it had to resolve an ambiguity. No value in this document is a result; examples use placeholders or synthetic numbers.

**R29, act 6 before go-live (run 4, 2026-12-02).** `build_files` also writes `live/detection.json` and then `live/index.json` (which names the detection file by sha256), both in the manifest, schemas `astral-autopsy/live-detection` and `astral-autopsy/live-index`, budgets 8/3 KB and 2/1 KB. Days needed use `vigil.days_needed`, `vigil.claim_per_day`, `vigil.mde` and `vigil.active_share` on development inputs only: sigma is each coin's `detection.sigma_asset` from the Dev report (checked equal across the coin's Tests), the active share is the rule's non-FLAT share of 2020–2023 decision days from its own Positions frame (checked equal across coins), the claims are vigil Req 14.4's (`VIGIL_CLAIMS`, generous reading, annual / 252). Years are `n*/365` and `n*/(365·a)`, rounded half up. The files carry no date, no live value and no test-period value, and pass the seal scan. At go-live the export must stop writing `live/` (app design, "Act 6", hand-over). Tests: `test_live_files_before_go_live`, `test_committed_live_detection_matches_reference`.

## What makes this hard

Written before the design, as `working-style.md` requires.

1. **Two sources for the same number.** The site must show the Sharpe, p-value and verdict that the committed `results/dev-report-2026-12-01.json` holds. If the export recomputes them with a slightly different call (another null seed, another order, another rounding), the site and the committed evidence disagree. A simple export that "just runs the backtest again" would produce numbers nobody has checked. Handled by: statistics only from `report.build_dev_report`; a reference gate that compares with the committed report before writing; a test on the committed `web/data/` (Req 3).
2. **The Cloud must be the same null.** A cloud of 100 freshly drawn shifts would look like Chance but would not be the Chance that produced p. Handled by: the first 100 offsets of `null.offsets` in drawn order, and an exact check that the Sharpe values of those curves equal the first 100 `null.sharpes` (Req 3.3).
3. **Look-ahead and the seal.** The test period must not leak through a market load, a trailing array element, an event, a date in a sentence, or a placeholder zero. Sky snapshots for 2024–2027 are legitimate astronomy, and a few referenced sky events may lie just after 2023-12-31 (an aspect crossing one day after a window that ends on the last development day). A blanket "no 2024 date anywhere" rule would be both too strict and too weak. Handled by an allowlist seal scan, a load-range guard, a static `unseal_test` ban and structural length checks ("Seal guards").
4. **Rounding at boundaries.** Python's `round` is banker's rounding on binary floats (`round(0.125, 2) == 0.12`, `round(2.675, 2) == 2.67`), which is surprising in a certificate. `29.96°` displayed naively reads "30.0° Aries". `-0.0001` formats as `"-0.00"`. Handled by one pinned decimal half-up function on `repr`, longitude rounding before the sign split, and negative-zero normalisation ("Rounding").
5. **Words that agree with numbers.** A sentence built with its own `f"{x:.2f}"` can disagree with the Display string built with `f"{x:.3f}"` then trimmed. Handled by: texts receive only already formatted strings, and a test extracts every number token from every text and finds it among the Display strings of the same object (Req 14.2).
6. **Determinism to the byte.** `json.dumps` writes `NaN`, `-0.0`, unsorted keys and long float reprs; Python `set` order varies across processes (hash seeds); gzip writes a timestamp; `build_id` tempts one to include the date. Handled by canonical serialisation, no sets in any ordered output, `build_id` from inputs only, a cross-process test, and `--check`.
7. **Leverage-dependent trades.** At 3x an account can be liquidated half way; later trades never happen, and the liquidated trade exits on a different day. The contract stores trades once with per-leverage fields. A simple "zip the 1x and 3x trade lists by index" mismatches trades after a liquidation. Handled by a canonical trade list from leverage-independent held segments, matched to each leverage's engine trades by entry day ("Run files").
8. **Futures buy-and-hold is misleading.** With fixed units and no rebalancing, the futures buy-and-hold reference pays funding on a growing notional and is liquidated in 2022 (`docs/dev-results.md`). Shown without a caveat, the reference line looks like "holding Bitcoin with futures went to zero". Handled by a generated caveat next to every futures buy-and-hold series (Req 9.3, 12.6).
9. **Size.** The contract's per-file budgets are tight for three file types (see "Size estimates"). The export must not silently trim content to fit. Handled by a hard budget check that publishes nothing and reports sizes (Req 15), and owner question 1.
10. **Retrograde flags for every planet.** The sky module only exposes Mercury's state. A per-planet flag can disagree with Mercury's ±1 h definition near a station. Handled by a pinned daily definition, a cross-check with Mercury's events away from stations, and almanac references ("Sky files").
11. **Clobbering.** Another session is building `web/` now. An export that empties `web/data/` before writing, or writes over files it did not create, could destroy work. Handled by "Safe writing".
12. **Runtime.** The 20 nulls of 1000 shifts and one `sky.detect` over about six years dominate. Running them twice (report, then export) or once per file would make the export slow. Handled by computing each once and reusing ("Runtime").

## What a simple solution would miss

A simple exporter (loop over rules, call the engine, dump `to_dict()` output, format with f-strings, write into `web/data/`) would: recompute numbers that are never checked against the committed report; draw a new cloud; leak days after 2023 through referenced events and arrays; produce banker's-rounded and negative-zero strings; write texts that can disagree with their numbers; zip trades across leverages incorrectly after a liquidation; differ in bytes between runs; show the futures buy-and-hold without its caveat; and delete or overwrite the web session's files. This is a hard task.

## Decisions (2026-12-01, orchestrator under the owner's rule)

Recorded here as given; not reopened by this spec.

1. **`web/data/` is committed to git; CI computes nothing.** The export runs locally; CI (if any) only verifies the manifest. Consequence: tests can read the committed `web/data/` offline (Req 3.5, 15.3).
2. **Act-1 sky snapshots: one per day at 00:00 UTC** (app open question 5, option 1).
3. **Eclipse window: the closed interval ts ± 72 h at decision instants.** This is what `rules._around_state` implements (`e − 3 d ≤ τ ≤ e + 3 d`, inclusive); `windows_text` states it.
4. **Funding is assigned to day D** (the funding events of UTC day D are charged on day D; market Req 8.1, paper-engine Req 7.4), a documented approximation; `manifest.methods.funding_text` states it.
5. **Futures are priced from spot candles** (klines from `data.binance.vision/data/spot/`, funding from `futures/um`). `manifest.methods.futures_text` and the futures Chance `method_text` say so.
6. **The futures buy-and-hold reference is liquidated in 2022-06** because funding drains a fixed-units position (`docs/dev-results.md`). `market/dev.json` carries a generated `caveat_text` next to every futures buy-and-hold series, and the Chance files carry it next to `buy_and_hold_milli`. **Request to the app spec:** the site shows the caveat whenever it shows that series (this spec cannot edit the app spec; the field exists so that the app can).

## Resolutions of app-spec ambiguities

| # | App-spec point | Resolution in this export |
|---|---|---|
| R1 | Retrograde flags for planets other than Mercury need a sky addition (app design, M8 of the consistency review) | No sky API change. `retro[D] = 1` iff `wrap180(λ(D+1 00:00) − λ(D 00:00)) < 0` with `λ` from `sky.ecliptic_longitudes` (the sign of the daily longitude change, tech.md "Testing"). It describes the motion during day D. Near a station it may differ by one day from Mercury's ±1 h rate (`sky.is_retrograde`); the Machine's feature definition is not affected. |
| R2 | Names of the schemas without an example | `astral-autopsy/sky-index`, `astral-autopsy/market`, `astral-autopsy/astrologer-rules`. Others as in the app design: `manifest`, `sky-year`, `events`, `run`, `chance`, `verdicts`. |
| R3 | How the site learns that Machine, menu and conviction are absent | `manifest.availability` (added): `{"astrologer": "built", "chance_astrologer": "built", "verdicts": "built", "machine": "not_built", "chance_machine": "not_built", "menu": "not_built", "conviction": "not_built"}`. Absent files are not listed in `files`. |
| R4 | Pending Family members in `verdicts.json` | No certificate for a pending member. `family.pending` lists them; `family.text` explains p = 1 until built; added counts `family.n_astrologer`, `family.n_pending` (so that the text's numbers are in the same object). |
| R5 | `held` in a run file is per run, but liquidation depends on leverage | `held` is leverage-independent: the spot-mapped decisions shifted by one day (`held[0] = 0`). The death of an account is given by that leverage's `liquidation` record and by its equity (0 from the liquidation day). |
| R6 | Trade P/L "multiple of stake" vs display "% of equity" | `pnl`, `funding_display`, `costs_display` are fractions of the account equity at the trade's entry (`entry_equity` of `engine.run`), signed by their effect on equity. Display shape "+3.21% of equity". |
| R7 | Trades across leverages | Canonical trades are the maximal runs of equal non-zero `held` codes that exist at one or more leverages; each leverage's engine trades are matched by entry day. Added `by_leverage[L].liquidation_day` when that trade ended by liquidation. |
| R8 | `events[].day` for events outside the period | `day = floor((ts_utc − start_day) / 1 day)`; it may be negative (a window's reason event before 2020-01-01) or `≥ n_days` (a crossing just after 2023-12-31). The site lights only days in `[0, n_days)`. |
| R9 | `lon10` "at the event instant" | Computed with `sky.ecliptic_longitudes` at the event's `ts_utc` (whole seconds) for each of its bodies. A synthetic aspect window's instant is the decision instant in its id (the first in-orb decision of the run). |
| R10 | Which events are in `events/dev.json` | All events of kinds `moon_phase`, `mercury_retrograde`, `lunar_eclipse`, and `aspect` of the rule pairs, with `ts_utc` in the Development period, from the one sky context the rules used; plus every referenced id outside the period; plus synthetic window ids. Not exported: `moon_sign_ingress`, `sun_ingress` (no rule uses them), the Jupiter–Saturn pair (no rule). |
| R11 | Log-scale axes and zero equity after liquidation | Equity stays `0.0` after a liquidation (truthful). Every `extent` is `[min over values > 0, max]` of the rounded values, so a log axis never needs log(0). |
| R12 | Manifest `inputs` vs 190 market files | The manifest carries `market_inputs_sha256` (sha256 of the canonical list of `[relative path, sha256]` pairs) and `n_market_files`, not the list. The full list enters `build_id`. |
| R13 | What `build_id` covers | App list plus the sha256 of `docs/astrologer-sources.md`, of the Reference report and of `de421.bsp`, and the versions of Python (major.minor), numpy, pandas, Skyfield and PyYAML (see "build_id"). |
| R14 | Which offsets the Cloud used | Added `cloud.offsets` (the `n_curves` offsets, drawn order), so the committed data can be checked against the Reference report. |
| R15 | Number of decimated points `W` | `day_index = [0, 7, 14, …] + [T − 1]` if not already last: for T = 1461, 209 + 1 = 210 points. |
| R16 | Detection limit when the permutation gap is not positive (consistency review M12) | Headline falls back to the analytic limit (`detection_kind: "analytic"`), reason added to `notes.warnings`. No headline when neither exists (`lines.detection: null`). The report's numbers are not changed. |
| R17 | Display formats (minus sign, "per day") | Negative numbers use U+2212 "−"; no negative zero. Detection limit display: `"0.27% per active day"` (the limit is per active day, report Req 9). Counts without thousands separators (`"1000"`); prices with comma separators. |
| R18 | Histogram bins "chosen by Python" | Pinned rule in "Histogram": 40 equal bins of width a multiple of 0.001 over the exported 3-decimal values. |
| R19 | Moon phase name from the angle | Name index `((2 × deg + 45) div 90) mod 8` on the exported integer degree: 45 integer degrees per name, New Moon = 338..22. |
| R20 | `rules.json` `source_text` and `source_ref` (the YAML has no source field) | From the "Sources" cell of the rule's row in the "Candidates" table of `docs/astrologer-sources.md`, Markdown removed; `source_ref: "docs/astrologer-sources.md, Candidates table"`. The doc's sha256 enters `build_id`. |
| R21 | Size unit of the budgets | 1 KB = 1024 bytes. Gzip measured with level 6 and `mtime = 0`. |
| R22 | Order of descriptive certificates | Rule file order, then asset order (`BTCUSDT`, `ETHUSDT`). |
| R23 | Spot runs of SHORT-only rules | Always-FLAT spot runs are exported (equity 1.0, no trades, `spot_mapped: true`); their Chance block is untestable (`degenerate_constant`) as the app design states. |
| R24 | Where the method texts live | `manifest.methods` (added): `fills_text`, `costs_text`, `futures_text`, `funding_text`, `leverage_text`. Chance files keep their own `method_text`. |
| R25 | Extra fields | Added (optional, so `schema_version` stays 1 per the app's versioning rule): run `summary[L].final_equity_display`; `liquidation.position`, `liquidation.trade_id`; market `buy_and_hold[*].period`, `liquidation`, `caveat_text`, `funding_paid_display`, `extent`; Chance `cloud.offsets`, `buy_and_hold_caveat_text`; certificate `notes.n_liquidated`, `notes.detection_fraction`; family counts (R4). The app's TypeScript types may ignore them. |
| R27 | The Machine (export Req 21) | What makes it hard: the Cloud must be the null that produced p, but the label null retrains the whole walk-forward per draw (no offsets to shift), so the export regenerates the first 100 draws' codes from their stored numerators through `machine.null_codes` (about 30 s) and checks their Sharpe values against the stored null exactly; a regenerated walk-forward or in-sample code that differs stops the export. Machine trades cite horoscope rules (`reason_rule`), never sky events, so they do not enter `events/dev.json`. The in-sample curve lives only in `machine/act3.json` (app Req 8.3) with `sample: "in_sample"` and a caption that it is not a test. The Book reveal is a separate top-level block (`book_reveal`) so a Book carries nothing that names it real. Act-3 texts are checked by a generic rule: each `*_text` may use only the `*_display` strings and integers of its own object. Moon arcs from `machine._elong_arcs` are worded by `moon_text` (one half: "the Moon wanes, …"; a wrap-around arc longer than half the cycle through its complement; one quadrant name when both ends share it). The manifest omits the results path (its run date matches the seal scan's date pattern) and records the sha256 only. |

## Architecture

```
collect_inputs(cfg, data_root)            I/O and astronomy (export.py, "collect" section)
  market.load_ohlcv / load_funding / daily_funding        dev range only
  market.plan_months / month_path / verify_checksum       input file hashes
  rules.parse_rule_file, docs/astrologer-sources.md       rule set, sources
  sky_ephemeris.load_ephemeris + sha256 of de421.bsp
  rules.build_sky_context(eph, dev_days, rules)            ONE sky.detect
  rules.positions per rule                                  Positions frames
  report.build_dev_report(DevInputs)                        the 20 Tests, 1000 shifts each
  sky_year_lons(eph, year) for 2020..2027                   daily longitudes (+1 day)
  event_longitudes(eph, events + synthetic ids)             lon at each event instant
  reference report JSON + sha256
        │
        ▼  BuildInputs (frozen dataclass; no ephemeris, no file handles)
build_files(inputs) -> dict[path, bytes]  pure: engine runs, clouds, texts, rounding, serialisation
        │
        ▼
validate(files, inputs) -> list[Problem]  schema shapes, seal scan, cloud gate, words-numbers, budgets
reference_gate(inputs) -> list[Problem]   DevReport vs Reference report (run before build_files)
        │
        ▼
publish(files, out) | check(files, out)   I/O: staging check, atomic writes, manifest last, stale removal
```

`cli.py` gains `_add_build` / `_cmd_build`, which only orchestrate these calls (structure.md). Dependency additions: `export` imports `market`, `sky`, `sky_ephemeris` (collect only), `rules`, `engine` and `report`. `build_files` and everything below it never call the ephemeris or read files, so most tests use synthetic `BuildInputs` without the ephemeris.

The text generator is a section of `export.py` (`_texts`), not a `seance` module: structure.md plans `seance.py`, and a later `seance` spec may move the templates there with identical outputs.

### Public API (type-hinted)

```python
DEFAULT_BUILD_CONFIG: BuildConfig

@dataclass(frozen=True) class BuildConfig: ...            # "Build configuration"
@dataclass(frozen=True) class BuildInputs: ...            # see below
@dataclass(frozen=True) class Problem: kind: str; path: str; detail: str

def collect_inputs(cfg: BuildConfig, *, data_root: str | os.PathLike | None = None,
                   repo_root: Path = REPO_ROOT,
                   stats: Callable[[report.DevInputs], report.DevReport] = report.build_dev_report) -> BuildInputs
def sky_year_lons(ephemeris, year: int) -> dict[str, np.ndarray]          # body -> (n_days + 1,) degrees
def event_longitudes(ephemeris, items: Sequence[tuple[str, datetime, tuple[str, ...]]]) -> dict[str, dict[str, float]]
def reference_view(report_dict: Mapping) -> dict                          # formatted comparison view
def reference_gate(inputs: BuildInputs) -> list[Problem]
def build_files(inputs: BuildInputs) -> dict[str, bytes]
def validate(files: Mapping[str, bytes], inputs: BuildInputs) -> list[Problem]
def publish(files: Mapping[str, bytes], out: Path) -> None
def check(files: Mapping[str, bytes], out: Path) -> list[Problem]
def q(x: float, n: int) -> float                                          # "Rounding"
def format_sign_degree(sign: int, deg10: int) -> str                      # act-1 reference formatter
```

`stats` exists only so that the fixture test on `data/sample/` (91 days, which `build_dev_report` rejects by design) can pass a function built from `report.evaluate_rule` and `report.apply_family` with a small `n_null`. The CLI never passes it.

`BuildInputs` fields: `config`; `rule_set` (`rules.RuleSet`), `rules_bytes_sha256`, `sources` (`{rule_id: source_text}`), `sources_sha256`; `ohlcv` and `funding` (`{asset: DataFrame}`, the daily funding frame of `market.daily_funding`); `positions` (`{(rule_id, asset): Positions frame}`); `events` (`tuple[SkyEvent, ...]` of the sky context); `rule_pairs`; `event_lons` (`{event_id: {body: degrees}}`, including synthetic ids); `sky_years` (`{year: {body: array}}`); `dev_report` (`report.DevReport`); `reference` (parsed JSON or `None` in a fixture export) and `reference_sha256`; `market_files` (sorted `[(relpath, sha256)]`); `ephemeris_sha256`; `versions`.

## Build configuration

```python
@dataclass(frozen=True)
class BuildConfig:
    contract_version: int = 1
    fixture: bool = False
    period_start: str = "2020-01-01"              # == market.DEV_START
    period_end_exclusive: str = "2024-01-01"      # == market.DEV_END
    test_start: str = "2024-01-01"                # labels only, == market.TEST_START
    test_end_exclusive: str = "2026-11-01"        # labels only, == market.TEST_END
    assets: tuple[str, ...] = ("BTCUSDT", "ETHUSDT")          # == market.SYMBOLS
    modes: tuple[str, ...] = ("spot", "futures")
    leverages_spot: tuple[int, ...] = (1,)
    leverages_futures: tuple[int, ...] = (1, 2, 3)            # == engine.LEVERAGES
    sky_years: tuple[int, ...] = (2020, 2021, 2022, 2023, 2024, 2025, 2026, 2027)
    sky_instant_utc: str = "00:00:00Z"
    event_kinds: tuple[str, ...] = ("moon_phase", "mercury_retrograde", "lunar_eclipse", "aspect")
    cloud_n_curves: int = 100                     # == report.CLOUD_SAMPLE_SIZE
    cloud_step_days: int = 7
    histogram_bins: int = 40
    stake_usdt: int = 10000                       # == engine.DEFAULT_INITIAL_EQUITY
    rules_path: str = "rules/astrologer.yaml"
    sources_path: str = "docs/astrologer-sources.md"
    reference_report: str | None = "results/dev-report-2026-12-01.json"
```

`config_sha256 = sha256(canonical_json(dataclasses.asdict(cfg)))`. A test checks every `==` comment against the named constant. The CLI uses `DEFAULT_BUILD_CONFIG` only; `fixture=True` configs are built by tests.

## build_id

```python
build_id = sha256(canonical_json({
    "contract_version": 1, "package_version": astral_autopsy.__version__,
    "config_sha256": …, "rules_sha256": …, "sources_sha256": …,
    "reference_report_sha256": … or None, "ephemeris_sha256": …,
    "market_files": [[relpath, sha256], …],          # sorted by relpath, relative to the data root, POSIX
    "versions": {"python": "3.x", "numpy": …, "pandas": …, "skyfield": …, "pyyaml": …},
}))
```

No time, host, user, absolute path or environment value. `relpath` is relative to the market data root, so the same files under another root give the same id. The market file list comes from `market.plan_months(DEV_START, DEV_END, dataset)` and `market.month_path`, each verified with `market.verify_checksum` (which returns the sha256); only development months are planned, so no test-period file is resolved or hashed.

## Pipeline and runtime

| Stage | Work | Estimate (unverified) | Basis |
|---|---|---|---|
| Market | `load_ohlcv`, `load_funding`, `daily_funding` × 2 assets, dev range; checksums of ≈ 190 monthly files | 2–5 s | small CSVs |
| Ephemeris | load + sha256 of 16.8 MB | < 1 s | |
| Sky context | one `rules.build_sky_context` over dev ± 400 days (≈ 6.2 years, 2 pairs), year-block longitudes | 20–90 s | largest uncertainty; `dev-report` ran the same call |
| Positions | 5 × `rules.positions` | < 5 s | |
| Dev report | `report.build_dev_report`: 20 Tests, each one `engine.run` and one batched 1000-row kernel | ≤ 60 s | report task 6 test: one 1000-row null on 1461 days < 3 s |
| Featured runs | 20 × `engine.run` at 1x (+ 10 × 2 at 2x, 3x) + 4 buy-and-hold | < 10 s | Python loop over fill days only |
| Clouds + gate | 20 × `engine.returns_fast` on 100 rows, twice | < 5 s | |
| Sky snapshots | 8 years × 367 instants × 10 bodies through `sky.ecliptic_longitudes` | 5–20 s | per-element validation loop in Python |
| Event longitudes | ≈ 300 events × ≤ 2 bodies, batched per body | < 2 s | |
| Texts, serialisation, sha256, gzip, validation | ≈ 4 MB | < 10 s | |
| **Total** | | **≈ 1–3.5 min** | Req 17.3 limit: 10 min |

Design for runtime: the sky context is built once and its events feed both positions and `events/dev.json` (Req 17.1); the nulls run once inside `build_dev_report`, and the export reuses `Verdict.null.offsets` and `.sharpes` (Req 17.2); the export runs no other null. The real export task records the measured stage times.

## Rounding

```python
def q(x: float, n: int) -> float:
    """Round half-up in decimal on the shortest repr; -0.0 -> 0.0. Raises on NaN/inf."""
    if not math.isfinite(x): raise ValueError(...)
    d = Decimal(repr(float(x))).quantize(Decimal(1).scaleb(-n), rounding=ROUND_HALF_UP)
    v = float(d)
    return 0.0 if v == 0.0 else v

def milli(m: float) -> int:   # equity multiple -> integer thousandths, half-up
    return int(Decimal(repr(float(m))).scaleb(3).quantize(Decimal(1), rounding=ROUND_HALF_UP))
```

| Quantity | Stored | Rule |
|---|---|---|
| Equity multiple `E / stake` (daily) | number | `q(·, 4)` |
| Cloud equity | int | `milli(E / stake)` |
| Close, extent of prices | number | `q(·, 2)` |
| Trade `pnl` (fraction of entry equity) | number | `q(·, 4)` |
| Sharpe (real, null values, `real_x`) | number | `q(·, 3)` |
| Detection fraction | number | `q(·, 6)` |
| Longitude | ints | `lon10 = floor(λ × 10 + 0.5) mod 3600` (float64, numpy, vectorised); `sign = lon10 // 300`, `deg10 = lon10 % 300` |
| Moon phase | int | `deg = floor(φ + 0.5) mod 360`, `φ = norm360(λ_moon − λ_sun)` of the same snapshot |

Every float goes through `q` before serialisation; a serialiser guard raises on any float that is not equal to `q(x, n)` for some declared `n` of its field (the schema checker knows the declared decimals per field).

## Display formats

All formatters take the unrounded value and return `str`. `−` is U+2212. A value that rounds to zero has no sign.

| Formatter | Output shape | Used for |
|---|---|---|
| `fmt_num(x, n)` | `"0.42"`, `"−0.96"` | base |
| `fmt_sharpe(x)` | `fmt_num(x, 2)` | Sharpe, Chance median |
| `fmt_multiple(m)` | `fmt_num(m, 4) + "×"` → `"1.2345×"` | equity |
| `fmt_signed_pct(x, n=2)` | `"+3.21%"`, `"−100.00%"`, `"0.00%"` | total return, P/L, funding, costs |
| `fmt_pct(x, n=2)` | `"53.50%"` | drawdown, stake share |
| `fmt_price(x)` | `"16,547.50"`; `fmt_price_usdt` adds `" USDT"` | fills, liquidation price |
| `fmt_p(k, n)` | `Decimal(k + 1) / Decimal(n + 1)` (precision 28), 4 decimals half-up, `+ " (" + str(k + 1) + " in " + str(n + 1) + ")"` → `"0.0010 (1 in 1001)"` | p-value |
| `fmt_p4(x)` | `fmt_num(x, 4)` → `"1.0000"` | Holm p |
| `fmt_detection(x)` | `fmt_num(100 × x, 2) + "% per active day"` (100 × x in Decimal) | detection limit |
| `fmt_int(i)` | `str(i)` | counts |
| `fmt_day(ts)` | `"YYYY-MM-DD"` (UTC) | days |

`format_sign_degree(sign, deg10)` returns `f"{deg10 // 10}.{deg10 % 10}° {SIGN_NAMES[sign]}"` (the app design's pinned act-1 formatting); a test checks all 3600 inputs.

## Files

Only additions and clarifications to the app design's schemas are spelled out; every other field is exactly as the app design shows. `T = 1461` for the real export.

### `manifest.json` (`astral-autopsy/manifest`)

App schema plus `availability` (R3) and `methods` (R24). Specifics: `package_version = astral_autopsy.__version__`; `fixture = cfg.fixture`; `inputs = {rules_path, rules_sha256, config_sha256, sources_sha256, reference_report_sha256, ephemeris_sha256, market_inputs_sha256, n_market_files, python, numpy, pandas, skyfield, pyyaml}`; `disclaimer.full` = the three bullets of product.md "Mandatory disclaimer" with `**` removed, `disclaimer.short = "Entertainment only. Not financial advice. Paper trading only."`; `periods` from the config (`n_days` computed from the dates); `costs = {commission: 0.001, slippage: 0.0005, display: "0.1% commission + 0.05% slippage per fill"}` from `engine.EngineConfig` defaults; `sky = {covered_start_day: "2020-01-01", covered_end_day: "2027-12-31", instant_utc: "00:00:00Z", frame: "geocentric, tropical ecliptic of date"}`; `files` sorted by `path`.

### `sky/index.json` (`astral-autopsy/sky-index`)

`bodies: [{id, name, glyph}]` in `sky.SUPPORTED_BODIES` order (`glyph = "glyph-" + id`, a symbol id the site's sprite defines); `signs: [{id, name, glyph}]` in `sky.SIGNS` order; `moon_phase_names: [{id, name}]` = new/New Moon, waxing_crescent/Waxing crescent, first_quarter/First quarter, waxing_gibbous/Waxing gibbous, full/Full Moon, waning_gibbous/Waning gibbous, last_quarter/Last quarter, waning_crescent/Waning crescent; `years: [{year, path, start_day, n_days}]`.

### `sky/<year>.json` (`astral-autopsy/sky-year`)

App schema. `sky_year_lons(eph, year)` evaluates `sky.ecliptic_longitudes(eph, body, instants)` for `instants = [Jan 1 00:00 + i days for i in 0..n_days]` (one extra instant, Jan 1 of the next year, for the last day's retrograde flag). `sign`, `deg10` use the first `n_days` values; `retro` (Mercury to Pluto) uses `wrap180(λ[i+1] − λ[i]) < 0` (R1); `moon_phase_deg` and `moon_phase_name` (R19). Sun and Moon have no `retro` entry.

### `events/dev.json` (`astral-autopsy/events`)

App schema. Entry fields: `id`, `synthetic`, `ts_utc` (ISO with `Z`), `day` (R8), `kind`, `subtype`, `bodies`, `lon10` (R9), `label_text`. Selection R10. A synthetic id `aspect_window:<angle>:<a>+<b>:<YYYYMMDDTHHMMSSZ>` is parsed into kind `aspect`, subtype `<angle>`, bodies `(a, b)`, `ts_utc` from the stamp. The orb in its label is the orb of the rule window with that pair.

### `market/dev.json` (`astral-autopsy/market`)

`start_day`, `n_days`, `assets: {<asset>: {close: [T], extent: [min, max]}}` (closes of the spot candles the engine used), `buy_and_hold: {"<asset>|<mode>": {sample: "dev", period: "dev", label: "reference_only", equity: [T], extent, sharpe_display, total_return_display, liquidation: null | {day, text}, funding_paid_display: null | str, caveat_text: null | str}}`.

The buy-and-hold equity comes from `engine.run` with the same all-LONG frame as `report.buy_and_hold` (rule id `buy-and-hold`, 1x); its Sharpe and total return Display strings are formatted from the Dev report object's `buy_and_hold` values, and a test checks that the export's own run gives the same raw values. `funding_paid_display = fmt_pct(sum(ledger.funding over alive days) / stake)` for futures (positive = paid by the long). The app design's top-level `extent: {asset: [min, max]}` is kept as `assets[asset].extent`; to match the app example exactly, the export also writes top-level `extent` with the same values.

### `astrologer/rules.json` (`astral-autopsy/astrologer-rules`)

`preregistered_on`, `rules_sha256`, `rules: [{id, claim, source_text, source_ref, windows_text, declared_positions}]` (R20). `declared_positions` in the order `LONG`, `FLAT`, `SHORT`, filtered to the rule's declared set. `windows_text` templates:

| Window | Template |
|---|---|
| From-to | `"{POS} from each {label(from)} until the next {label(to)}."` e.g. "LONG from each last-quarter Moon until the next first-quarter Moon." |
| Around (eclipse) | `"{POS} from {b} days ({b×24} hours) before to {a} days ({a×24} hours) after each lunar eclipse (penumbral, partial or total), endpoints included, checked at each day's close."` |
| Around (other kinds) | same shape with the event label |
| While-aspect | `"{POS} while {A} and {B} are within {orb}° of a {names joined 'a, b or c'} ({degrees joined}), checked at each day's close."` |
| Always last | `"FLAT otherwise."` |

Labels: moon phases "new Moon", "first-quarter Moon", "full Moon", "last-quarter Moon"; Mercury "Mercury station retrograde" / "Mercury station direct"; ingress kinds "Sun's entry into <Sign>" / "Moon's entry into <Sign>". `{orb}` is `fmt_num(orb, 1)`.

### Run files (`astral-autopsy/run`)

For each rule (file order) × asset × mode:

1. `frame = inputs.positions[(rule_id, asset)]`; `decision = report.position_codes(frame, "futures")` (no spot mapping); `codes = report.position_codes(frame, mode)`.
2. `rule_positions = rle(decision)`; `held = rle([0] + codes[:-1])`; `spot_mapped = mode == "spot" and (decision < 0).any()`.
3. For each leverage L of the mode: `res_L = engine.run(ohlcv, frame, funding, EngineConfig(mode, L))`; `equity[L] = q(res_L.equity / stake, 4)`; `extent[L]` (R11); `summary[L]` from `report.run_metrics(res_L, codes)` (see "Report additions"); `liquidation[L]` from `res_L.liquidation`.
4. Canonical trades (R7): segments of equal non-zero `held` codes; keep those whose entry day is an `entry_day_utc` of some `res_L.trades`. For each kept segment: `entry_day = segment start`, `entry_decision_day = entry_day − 1`, `exit_day = segment end + 1` or `null` if the segment reaches the last day, `exit_decision_day = exit_day − 1` or `null`. Fill price Display strings from the lowest leverage where the trade exists (a test checks they are equal across leverages). `reason_event_id` = engine `entry_reason_event_id`, `exit_reason_event_id` = engine `exit_reason_event_id` of a `signal` exit.
5. `by_leverage[L]`: `{"exists": false}` if no engine trade at L has that entry day; else `exists: true`, `exit_reason`, `pnl = q(pnl / entry_equity, 4)`, `pnl_display = fmt_signed_pct(pnl / entry_equity) + " of equity"`, `funding_display = fmt_signed_pct(−funding / entry_equity) + " of equity"` (spot: `null`), `costs_display = fmt_signed_pct(−(commission + slippage) / entry_equity) + " of equity"`, and `liquidation_day` when `exit_reason == "liquidation"`. Assertions: a `signal` exit has the canonical `exit_day`; an `open_at_end` trade has canonical `exit_day = null`.
6. `untestable`, `untestable_text` from the 1x Verdict of the Test (`report` key with leverage 1).

`summary[L]`: `sharpe_display`, `total_return_display`, `max_drawdown_display`, `final_equity_display`, `trade_count`, `text`. Gate: at L = 1, `summary` raw Sharpe, total return, drawdown and trade count equal the Verdict's `dev` metrics exactly (Req 3.6).

### Chance files (`astral-autopsy/chance`)

For the 1x Verdict `v` of each rule × asset × mode:

- `test_key = v.test_key`; `dev.method = v.null.method`; `n_null`, `n_admissible`; `sharpes = [q(s, 3) for s in v.null.sharpes]`.
- `real_sharpe_display = fmt_sharpe(v.dev["sharpe"])`; `median_display = fmt_sharpe(v.null.summary()["median"])`; `p_display = fmt_p(v.k, v.n_null)`; `rank_text`.
- Cloud: `n = min(cfg.cloud_n_curves, v.n_null)`; `off = v.null.offsets[:n]`; `mkt = engine.prepare_market(ohlcv, funding, cfg1)`; `E = report.null_equity_curves(mkt, codes, cfg1, off)`; gate: `report.sharpe(engine.returns_fast(mkt, report.shift_codes(codes, off), cfg1))` equals `v.null.sharpes[:n]` element for element (`==` on float64). `curves_milli = milli(E[:, day_index] / stake)`; `oracle_milli` from the 1x Featured run equity; `buy_and_hold_milli` from the buy-and-hold equity; `extent_milli` over all positive values (R11); `offsets = off`.
- Futures only: `buy_and_hold_caveat_text` (Decision 6).
- Untestable (`degenerate_constant`): `sharpes: []`, `histogram: null`, `cloud: null`, `untestable: true`, `untestable_text`.

### Histogram

From the exported 3-decimal values `V = sharpes ∪ {real_x}` as `Decimal`: `lo = min(V)` rounded down to 0.01, `hi = max(V)` rounded up to 0.01; `step = ((hi − lo) / bins)` rounded up to 0.001, at least 0.001; `edges[i] = lo + i × step` for `i = 0..bins` (exact 3-decimal values, strictly increasing, `edges[-1] ≥ hi`); bin `i` holds `edges[i] ≤ s < edges[i+1]`, the last bin also holds `s = edges[-1]`; `counts` sum to `n_null`; `real_x = q(real, 3)`. The real Sharpe is not counted.

### `verdicts.json` (`astral-autopsy/verdicts`)

`family = {keys, m, alpha_display: "0.05", family_complete, pending, pending_owner, n_astrologer, n_pending, text}` from the Dev report object's `FamilySummary`. `certificates`: Family members in Family order (those with a Verdict), then descriptive Verdicts in rule file order and asset order (R22). Certificate fields per the app schema:

- `lines`: `dev_sharpe = fmt_sharpe(dev.sharpe)`; `chance_median = fmt_sharpe(null median)` or `null` if untestable; `p = fmt_p(k, n_null)` or `null` if untestable; `p_holm = fmt_p4(p_holm)` for Family members, else `null`; `m = fmt_int(m)`; `detection` and `detection_kind` (R16).
- `texts`: `heading`, `cause_label`, `cause`, `verdict`, `detection`, `rank` ("Text rules").
- `notes`: `k`, `n_null`, `n_admissible`, `n_active`, `n_liquidated`, `method`, `warnings` (report warnings + R16 reason), `detection_fraction = q(headline value, 6)` or `null`.
- `status`, `holm_pass`, `untestable`, `in_family` copied; `alive: null`; `test: {"status": "sealed"}`.

`oracle_summary_text = {"astrologer": <generated>, "machine": null}`.

### Report additions (additive, no statistics change)

`report._run_metrics` (descriptive metrics of a run) is private. The export needs it at 2x and 3x. Add the public alias `run_metrics = _run_metrics` with a docstring, and a test that the alias is the same function. No pinned constant, signature or output changes; the Reference report is unaffected.

## Text rules

### Inputs and determinism

Templates are module constants (`_T`, a dict of `str.format` templates). The renderer `_render(key, **values)` accepts only `str` values (a non-`str` raises `TypeError`), so every number in a text has passed through a formatter. No randomness, no variants chosen by hash; where a template has variants they are picked by a documented key (kind, subtype, position).

### Allowed numbers and the check

The test extracts number tokens with `[+−-]?\d[\d,]*(?:\.\d+)?(?:%|×|°)?` after removing day strings that equal a day field of the same object. Every token must be a Display string or formatted integer of the same object (certificate, run leverage block, Chance block, market series, rule entry, or the file for file-level texts), or a constant of this list: `0.05`, `1`, `1x`, `2x`, `3x`, `2.8`, `30`, `2020`, `2023`, `2024`, `2026`, `1.0000×`. For `rules.json`, the parameters of the parsed rule (days, hours, orb, angle degrees) are allowed too.

### Forbidden phrases (case-insensitive, word boundaries)

`profit`, `profitable`, `works`, `worked`, `predicts`, `prediction`, `guarantee`, `proven`, `proves`, `significant`, `beat the market`, `beats the market`, `move markets`, `moves markets`, `move prices`, `moves prices`, `cannot change sharpe`, `can't change sharpe`, `does not change sharpe`, `doesn't change sharpe`, `leverage cannot`, and `alive, for now` (while sealed). The disclaimer paragraphs are exempt (they are product.md's text, not Generated text).

### Templates

`{…}` are Display strings or formatted integers; names come from the data (`{rule}` = rule id, `{asset_name}` = "Bitcoin (BTCUSDT)" / "Ether (ETHUSDT)", `{mode}` = "spot" / "futures").

Certificates:

| Field | `dev_fail` | `dev_pass` | `descriptive` | `descriptive`, untestable |
|---|---|---|---|---|
| `heading` | `Certificate of death: {rule}, {asset_name}, {mode}, 1x` | `Certificate of survival, development stage: {rule}, {asset_name}, {mode}, 1x` | `Autopsy notes: {rule}, {asset_name}, {mode}, 1x` | same |
| `cause_label` | `Cause of death` | `Status` | `Status` | `Status` |
| `cause` | `chance` | `survived the development stage; the test period is sealed` | `not in the pre-registered family; no verdict` | `untestable in this mode` |
| `verdict` | `Cause of death: chance. From 2020 to 2023 its Sharpe of {S} beat {beats} of {n} shifted calendars (one-sided p = {p}). After the Holm correction across the {m} pre-registered tests, p = {p_holm}, which is not below 0.05. A rule that fails the development stage cannot be alive, whatever the sealed test period shows.` | `It survived the development stage: its Sharpe of {S} beat {beats} of {n} shifted calendars, and its Holm-corrected p = {p_holm} is below 0.05 across {m} pre-registered tests. That is not a verdict. The test period 2024–2026 is sealed and decides; even a pass there would not show a cause.` | `Not in the pre-registered family, so it receives no verdict. Its Sharpe of {S} beat {beats} of {n} shifted calendars (uncorrected p = {p}).` + (if `spot_mapped`) ` In spot mode its SHORT windows are held FLAT.` | `Not in the pre-registered family, and untestable: in spot mode this rule never holds a position (its SHORT windows are held FLAT), so there is nothing to compare with Chance.` |
| `rank` | `Its development Sharpe of {S} beats {beats} of {n} shifted calendars; Chance's median is {med}.` (exhaustive null: `… of all {n} admissible shifted calendars …`) | same | same | `No rank: Chance cannot be measured for a rule that never changes position.` |

`dev_fail` for an untestable Family member (report: untestable in family → `dev_fail`): `verdict = "Cause of death: chance. The rule's positions never changed, so Chance cannot be measured and the test cannot pass the development stage. A rule that fails the development stage cannot be alive, whatever the sealed test period shows."`

Detection (`texts.detection`): permutation: `This autopsy cannot see wounds smaller than {d}: with {n_active} active days and this Chance spread, a smaller true edge would on average fall short of the Holm bar for {m} tests.` analytic: `This autopsy cannot see wounds smaller than {d}: below that size, an edge stays within 2.8 standard errors over {n_active} active days.` none: `No detection limit: the rule never held a position in this mode.`

Family and summaries:

- `family.text`: `{m} pre-registered tests share one Holm correction at 0.05: {n_astrologer} Astrologer tests and {n_pending} Machine tests. The Machine is not built yet, so its tests count with p = 1; when it is built, the corrected p-values of the others can only stay the same or fall.` (When `n_pending = 0`: the first sentence only.) The last clause holds for Holm step-down: lowering one p-value never raises another test's adjusted p-value.
- `oracle_summary_text.astrologer`: none pass: `None of the {n} pre-registered Astrologer tests passes the development stage after the Holm correction; the smallest corrected p is {min_p_holm}.`; some pass: `{k} of the {n} pre-registered Astrologer tests pass the development stage after the Holm correction; their test period is sealed.`
- Run `summary[L].text`: `At {L}x the account ends at {final} (total return {tr}), with a Sharpe of {S}, a worst drawdown of {mdd} and {trades} trades.` + (liquidated) ` It was liquidated on {day}.` + (L > 1) ` Leverage changes risk and can trigger liquidation; verdicts use 1x.`
- `liquidation.text`: `Liquidated on {day} at {L}x: the {position} position's equity reached zero at {price} USDT {where}. Equity stays at zero from that day on.` with `{where}` = `within the day's range` or, if `gapped`, `at the open, which gapped past that level`.
- Run `alt_text[L]`: `Equity of {rule} on {asset_name} ({mode}, {L}x), 2020–2023, log scale: starts at 1.0000× and ends at {final}; lowest {min}, highest {max}.` + liquidation sentence if any. `{min}`, `{max}` are `fmt_multiple` of the extent, added to the block as `extent_display`.
- Chance `method_text`: `circular_shift`: `Chance is the same rule on {n} shifted calendars: its daily positions are moved by a random number of days (at least 30, wrapping around the period), skipping shifts that stay too similar to the original, and run through the same prices and costs.` Exhaustive: `… on all {n} admissible shifted calendars …`. Futures add: ` Futures are simulated on spot candles with the perpetual's historical funding.`
- Chance `alt_text`: `{n_curves} of {n} shifted-calendar equity curves for {rule} on {asset_name} ({mode}, 1x), one point per {step} days, log scale. The rule's own curve ends at {final}; its Sharpe beats {beats} of {n}.`
- `untestable_text`: `Untestable: the rule held the same position on every day in this mode, so shifting its calendar changes nothing and Chance cannot be measured.`
- Futures buy-and-hold `caveat_text`: `Reference only, not part of any verdict. This futures buy-and-hold buys a fixed number of units on the first day and never rebalances, so it is 1x only at entry. Holding the long, it paid {funding_paid} of the stake in funding` + (liquidated) `, and it was liquidated on {day}` + `. Spot buy-and-hold has no funding.`
- `manifest.methods`: `fills_text`: `Each day's position is decided at the day's close (00:00 UTC of the next day) and filled at the next day's open.` `costs_text`: `Every fill pays {commission} commission and {slippage} slippage.` (`"0.1%"`, `"0.05%"` from the config) `futures_text`: `Futures are simulated on Binance spot daily candles (data.binance.vision/data/spot/) with the historical funding of the USDⓈ-M perpetual (data.binance.vision, futures/um). A futures position buys a fixed number of units at entry and is not rebalanced.` `funding_text`: `The funding events of each UTC day are summed and charged on that day to the position held that day; a positive rate is paid by longs and received by shorts. Charging a whole day's events on that day is a documented approximation.` `leverage_text`: `Leverage changes risk and can trigger liquidation: a position is liquidated when its equity reaches zero, checked against the day's low for a long and the day's high for a short. Verdicts use 1x.`

Event `label_text`: moon phases `New Moon` / `First-quarter Moon` / `Full Moon` / `Last-quarter Moon`; `Mercury stations retrograde` / `Mercury stations direct`; `Penumbral lunar eclipse` / `Partial lunar eclipse` / `Total lunar eclipse`; exact aspect `{A}–{B} {subtype}, exact`; synthetic `{A}–{B} within {orb}° of a {subtype}; no exact {subtype} occurred in this window`.

Séance (`seance_text`, by entry reason; no numbers):

| Entry reason | LONG | SHORT |
|---|---|---|
| `moon_phase` `last_quarter` | The Moon wanes toward darkness, and the rule reads a promise in the dark half of the month… the spirits counsel buying. | — |
| `moon_phase` `first_quarter` | — | The Moon swells toward fullness, and the rule fears the bright half… the spirits counsel selling. |
| other `moon_phase` | The Moon turns to its {phase}… the spirits counsel buying. | The Moon turns to its {phase}… the spirits counsel selling. |
| `mercury_retrograde` `start` | Mercury halts and walks backward across the sky… the spirits counsel buying. | Mercury halts and walks backward across the sky… the spirits counsel selling. |
| `lunar_eclipse` | The Earth's shadow creeps across the Moon… the spirits counsel buying. | The Earth's shadow creeps across the Moon… the spirits counsel selling. |
| exact `aspect`, pair jupiter+venus | Venus and Jupiter, the two benefics, meet in a {subtype}… the spirits counsel buying. | Venus and Jupiter meet in a {subtype}… the spirits counsel selling. |
| exact `aspect`, other pair | {A} and {B} meet in a {subtype}… the spirits counsel buying. | {A} and {B} lock in a hard {subtype}… the spirits counsel selling. |
| synthetic aspect window | {A} and {B} lean toward a {subtype} but never touch… still the spirits counsel buying. | … still the spirits counsel selling. |
| none / other kind | Something stirs in the heavens… the spirits counsel buying. | Something stirs in the heavens… the spirits counsel selling. |

The séance voice describes what the rule believes; certificates and numbers say what happened.

## Reference gate

`reference_view(d)` maps a report dictionary (the Dev report object's `to_dict()` or the Reference report JSON) to a flat dictionary of comparison values, using the export's own formatters:

- `meta.rules_sha256`, `meta.constants` (exact), `family.keys`, `family.m`, `family.pending`, `family.family_complete`, `family.pending_owner` (exact);
- per Family key: `holm.rank`, `holm.passes` (exact), `fmt_p4(holm.p_holm)`;
- per Verdict key: `status`, `in_family`, `holm_pass`, `untestable`, `k`, `n_null`, `beats`, `null.method`, `null.n_admissible`, `null.n_liquidated`, `null.offsets` (exact lists), `dev.n_active`, `dev.trade_count`, `dev.liquidated` (exact); `fmt_sharpe(dev.sharpe)`, `q(dev.sharpe, 3)`, `fmt_signed_pct(dev.total_return)`, `fmt_pct(dev.max_drawdown)`, `[q(s, 3) for s in null.sharpes]`, `fmt_sharpe(null.median)`, `fmt_p(k, n_null)`, `fmt_p4(p_holm)` or `None`, the resolved detection headline `(kind, fmt_detection(value))` (R16);
- per buy-and-hold key: `fmt_sharpe(sharpe)`, `fmt_signed_pct(total_return)`.

`reference_gate(inputs)` returns a `Problem` for each key whose two views differ, plus `rules_sha256 != sha256(rules bytes)`. It runs before `build_files`; any problem → exit 6, nothing written. The committed-data test (Req 3.5) builds `reference_view(reference)` and checks each `web/data/` field against it, so the published data and the committed report are tied without needing market data.

## Seal guards

1. **Static:** a test reads `export.py` and `cli.py` (the `build` part) as text and asserts that `unseal_test` does not occur in `export.py` and that `_cmd_build` never mentions it.
2. **Load range:** `collect_inputs` calls `market.load_ohlcv` and `market.load_funding` only with `(DEV_START, DEV_END)` (or the fixture config's narrower range). A test monkeypatches both to record their arguments, runs `collect_inputs` on a synthetic data root, and asserts every `t1 ≤ DEV_END` and no `unseal_test` keyword.
3. **Seal scan** (`validate`, run before publishing and by tests on any file set):
   - every value under a key `test` equals `{"status": "sealed"}`; `manifest.test_period == {"status": "sealed"}`; every certificate `alive is None`;
   - every `period` field equals `"dev"`; every `start_day` outside `sky/` equals `cfg.period_start`; every `n_days` outside `sky/` equals T;
   - every daily array outside `sky/` (`close`, `equity`, `rule_positions`/`held` run-length sums, `curves_milli` rows, `oracle_milli`, `buy_and_hold_milli`, `day_index`) has length T (or W for the cloud) and `day_index[-1] == T − 1`;
   - every string anywhere is scanned for `\d{4}-\d{2}-\d{2}`; a date ≥ `cfg.test_start` is a violation unless its JSON path is allowlisted (Req 2.6): `sky/*`, `manifest.periods.test.*`, `manifest.sky.covered_end_day`, `events[*].ts_utc`, `events[*].id`. Strings under keys ending in `_text` or in `texts` are never allowlisted;
   - every trade day (`entry_*_day`, `exit_*_day`, `liquidation_day`, `liquidation.day`) is `< cfg.test_start`.
   A test injects a violation of each kind into a copy of a fixture build and asserts the scan reports it.

## Validation and budgets

`validate(files, inputs)` returns problems of these kinds: `schema` (a minimal hand-written shape checker per schema: required keys, types, declared decimals; no new dependency), `seal`, `cloud_gate` (Req 3.3), `run_gate` (Req 3.6), `references` (every trade reason id resolves in `events/dev.json`), `text_numbers` (Req 14.2), `text_forbidden` (Req 14.3), `budget`. Any problem → exit 7, nothing written. Budgets (sealed state, R21):

| Path pattern | Raw | Gzip |
|---|---|---|
| `manifest.json` | 10 KB | 3 KB |
| `sky/index.json` | 4 KB | 1 KB |
| `sky/<year>.json` | 40 KB | 12 KB |
| `events/dev.json` | 150 KB | 30 KB |
| `market/dev.json` | 100 KB | 35 KB |
| `astrologer/rules.json` | 10 KB | 4 KB |
| `runs/astrologer/*/*.json` | 120 KB | 35 KB |
| `chance/astrologer/*/*.json` | 100 KB | 35 KB |
| `verdicts.json` | 80 KB | 20 KB |

The fixture export is checked against the same Budgets unscaled (its files are smaller; the check only proves the mechanism).

### Size estimates (raw / gzip, unverified until the first real export)

| File | Estimate | Budget | Basis |
|---|---|---|---|
| `manifest.json` | ≈ 13 KB / 4 KB | 10 / 3 | 54 entries × ≈ 200 B (path, schema, 64-hex sha256) + disclaimer + methods ≈ 2.5 KB; hex digests do not compress (**likely over**) |
| `sky/index.json` | ≈ 2 KB / 0.7 KB | 4 / 1 | |
| `sky/<year>.json` | ≈ 31 KB / 9–11 KB | 40 / 12 | 10 bodies × 365 × (sign ≈ 2.6 + deg10 ≈ 3.7 chars) + 8 retro × 730 B + phase ≈ 2 KB |
| `events/dev.json` | ≈ 85 KB / 15 KB | 150 / 30 | ≈ 200 phases + 26 stations + 10 eclipses + ≈ 60 aspects + referenced/synthetic ≈ 300 × 280 B |
| `market/dev.json` | ≈ 75 KB / 28–33 KB | 100 / 35 | 2 × 1461 closes + 4 × 1461 equity values; digits compress poorly (gzip tight) |
| `astrologer/rules.json` | ≈ 5 KB / 2 KB | 10 / 4 | source cells ≈ 300 chars each |
| run, futures, `lunar-new-long-full-short` | ≈ 135 KB / 25 KB | 120 / 35 | ≈ 99 trades × ≈ 990 B (≈ 460 B in `by_leverage` for 3 leverages) + 3 × 1461 equity × 7.5 B (**likely over raw**) |
| run, futures, other rules | 45–80 KB / 10–18 KB | 120 / 35 | 10–50 trades |
| run, spot | 12–60 KB | 120 / 35 | one leverage |
| Chance, testable | 95–115 KB / 33–40 KB | 100 / 35 | 100 × 210 × 4–5.5 chars (equity of long-only spot rules reaches 5 digits) + 1000 Sharpe values ≈ 7 KB (**may be over raw and gzip**) |
| Chance, untestable | ≈ 1 KB | 100 / 35 | 3 SHORT-only rules × 2 assets in spot |
| `verdicts.json` | ≈ 45 KB / 8 KB | 80 / 20 | 20 certificates × ≈ 2 KB |
| **Total** | **≈ 4 MB / 1.3 MB** | 20 MB / 6.5 MB | |

Owner question 1 decides what happens if the measured sizes confirm the overages. The export never trims.

## Safe writing

`publish(files, out)`:

1. Resolve `out`; refuse (exit 2) inside `data/sample/`, `.kiro/`, `results/`, `rules/`, `src/`, `tests/`, `docs/` of the repository or the working directory (like `cli._check_out_path`).
2. If `out` exists: read `out/manifest.json` if present; refuse (exit 2, listing files) if any file under `out` (except `.gitkeep`) is not listed there, or if that manifest has `fixture: true` or another `schema`. An empty or missing `out` is fine.
3. Write each non-manifest file atomically (temp file in its target directory, `os.replace`), in sorted path order; then `manifest.json` the same way.
4. Delete files listed in the old manifest but not in the new one, then remove directories left empty by that deletion. Nothing outside `out` is touched.

`check(files, out)` compares the set of paths under `out` (minus `.gitkeep`) with `files` and the bytes of each; it writes nothing.

## Astronomy references (for tests)

Dates are UTC, as commonly published in almanac tables; they were written from memory in this session and **must be confirmed against a published table (cited in the test) before the test is relied on**. Tolerances keep one day of margin around each station.

| Check | Reference | Expected in the snapshot |
|---|---|---|
| Full Moon 2020-01-10 19:21 | snapshot 2020-01-11 | phase name `full` (index 4) |
| New Moon 2020-01-24 21:42 | snapshot 2020-01-25 | `new` (index 0) |
| Total lunar eclipse 2026-03-03 (full Moon) | snapshot 2026-03-03 | `full` |
| Total solar eclipse 2027-08-02 (new Moon) | snapshot 2027-08-02 | `new` |
| Mercury retrograde 2020-02-17 → 03-10, 06-18 → 07-12, 10-14 → 11-03 | `retro.mercury` | 1 from station + 2 d to direct − 2 d; 0 on the 3 days before station − 1 d and after direct + 1 d |
| Venus 2020-05-13 → 06-25; Mars 2020-09-09 → 11-14; Jupiter 2020-05-14 → 09-13; Saturn 2020-05-11 → 09-29; Pluto 2020-04-25 → 10-04 | `retro.<body>` | same rule |
| Mercury vs events | development `mercury_retrograde` events | `retro.mercury[D]` equals "between a `start` and the next `end`" at D 12:00 on every day without a station in `[D, D+1)` |
| Sun in Capricorn on 2020-01-01 | `sign.sun` | 9 |
| Phase angle | `sky.moon_phase_angle` at the snapshot instant | within 0.5° before rounding (the same formula) |

## Hand-computed financial case E1

Synthetic futures candles, 4 days, `stake = 10 000`, `c = 0.001`, `s = 0.0005`, 1x. Opens `[100, 100, 110, 120]`, closes equal to the next open (last close 120), highs and lows enclosing them with no liquidation. Daily funding sum `f = 0.0001` on day 1, 0 elsewhere. Decisions: LONG on day 0, FLAT afterwards. So the account holds LONG on day 1 and exits at the day-2 open.

- Buy cost factor `kb = s + c(1 + s) = 0.0015005`; entry notional `= 10 000 / (1 + kb) = 9985.0175`; units `q = 99.850175`; entry fill `100 × 1.0005 = 100.05`; entry costs `= 10 000 − 9985.0175 = 14.9825` (commission 9.99001 + slippage 4.99251).
- Funding on day 1 (held that day, sign as recorded: the long pays): `q × 100 × 0.0001 = 0.9985018`.
- Exit at the day-2 open, fill `110 × 0.9995 = 109.945`: commission `0.001 × q × 109.945 = 10.97803`, slippage `q × 110 × 0.0005 = 5.49176`.
- Equity after exit `= 10 000 − 14.9825 + q × (110 − 100) − 0.9985 − 10.97803 − 5.49176 ≈ 10 966.051`; `pnl ≈ 966.051`.
- Expected export fields: `pnl = 0.0966`, `pnl_display = "+9.66% of equity"`, `funding_display = "−0.01% of equity"` (−0.009985 %), `costs_display = "−0.31% of equity"` (−31.45231 / 10 000 = −0.3145 %), `entry_decision_day` = day 0, `entry_day` = day 1, `exit_decision_day` = day 1, `exit_day` = day 2, `entry_fill_price_display = "100.05"`. The exit fill is 109.945 in exact arithmetic; its float64 product may print as `109.94499999999999` or `109.945…01`, so the test asserts `|fill − 109.945| < 1e-9` and `exit_fill_price_display == fmt_price(fill)` (either `"109.94"` or `"109.95"`) instead of hard-coding the string. This is the boundary case that half-up on `repr` exists to make deterministic, not to make "intuitive".

These numbers were computed by hand in this session from the paper-engine formulas as the engine code implements them (`base = 1/(1 + L·kb)`, fills at `O(1 ± s)`, commission on the fill price, slippage on the reference price). The test must compare them with `engine.run` first; if they disagree, find the cause before changing an expected value.

Display rounding cases: `fmt_sharpe(0.125) == "0.13"` (half-up on `repr`, not banker's); `fmt_sharpe(-0.004) == "0.00"`; `fmt_signed_pct(-1.0) == "−100.00%"`; `fmt_p(0, 1000) == "0.0010 (1 in 1001)"`; `fmt_p(187, 1000) == "0.1878 (188 in 1001)"`; `fmt_price(16547.5) == "16,547.50"`; `q(2.675, 2) == 2.68`; `lon 29.96 → sign 1, deg10 0`; `lon 359.96 → sign 0, deg10 0`.

## Testing strategy

All in `tests/test_export.py`. Three input kinds:

- **Synthetic `BuildInputs`** (fast, no ephemeris): synthetic candles from `tests/engine_synth.py`, hand-made `SkyEvent`s and Positions frames, synthetic sky longitudes, a `DevReport` from `report.evaluate_rule` + `report.apply_family` with `n_null = 50`. Used for most properties.
- **Fixture export on `data/sample/`** (slow, ephemeris, built once per session): `BuildConfig(fixture=True, period 2020-01-01..2020-04-01, sky_years=(2020,), reference_report=None)`, `stats` from `evaluate_rule` + `apply_family` (`n_null = 50`, family = the sample's 10 futures keys). The 91-day period makes the null exhaustive, which covers that branch.
- **Committed data** (fast, added by the real-export task): `web/data/` and `results/dev-report-2026-12-01.json`.

| Property / check | Input | Req |
|---|---|---|
| `test_build_config_matches_constants` | none | 1.2 |
| `test_canonical_json` (sorted keys, separators, newline, `-0.0`, NaN raises) | none | 4.2 |
| `test_prop_q_half_up` (Hypothesis: `q` equals `Decimal` half-up on `repr`; idempotent; no `-0.0`) | none | 5.1 |
| `test_display_cases` (the E1 rounding cases) | none | 5.2, 5.3 |
| `test_prop_fmt_p_matches_fraction` | none | 5.3 |
| `test_prop_lon10_split` (sign/deg10 never 30.0°, wrap at 360) | none | 5.4 |
| `test_format_sign_degree_all_inputs` | none | 5.5 |
| `test_build_id_inputs_only` (monkeypatched clock and hostname raise; same inputs → same id; one changed hash → different id) | synthetic | 4.3, 4.4 |
| `test_prop_byte_identical_in_process` and `test_byte_identical_across_processes` (one `subprocess` building the synthetic inputs and printing file sha256s) | synthetic | 4.5 |
| `test_envelope_and_schema_shapes` | synthetic, fixture | 4.1, 6–13 |
| `test_manifest_last_and_hashes` (written order; `bytes`, `sha256` match; not self-listed) | synthetic | 4.7 |
| `test_disclaimer_matches_product_md` | none | 6.2 |
| `test_availability_not_built` | synthetic | 6.3 |
| `test_no_unseal_in_source`, `test_loads_dev_range_only` | none, synthetic root | 2.1, 2.2 |
| `test_seal_scan_clean` and `test_seal_scan_detects_each_violation` | fixture | 2.3–2.7 |
| `test_rle_covers_every_day`; `test_held_is_shifted_decisions`; `test_prop_spot_never_short_never_leveraged` | synthetic | 11.2, 11.3 |
| `test_hand_case_e1` | synthetic | 11.4, 11.6 |
| `test_liquidated_3x_run` (synthetic crash: `exists: false` after, equity 0, never negative, liquidation text) | synthetic | 11.5, 11.7 |
| `test_trades_match_across_leverages` (fill displays equal, signal exits equal) | synthetic | 11.4 |
| `test_leverage_texts` (2x/3x sentence present; forbidden "cannot change Sharpe") | synthetic | 11.8, 14.3 |
| `test_spot_short_only_rule_is_flat_and_untestable` | synthetic | 11.9, 12.5 |
| `test_cloud_offsets_are_first_drawn` and `test_cloud_sharpes_equal_null` | synthetic, fixture | 3.3, 12.4 |
| `test_histogram_rule` (edges strictly increasing, 3 decimals, counts sum, real not counted) | synthetic | 12.3 |
| `test_run_1x_equals_verdict` | synthetic, fixture | 3.6 |
| `test_trade_reasons_resolve` and `test_synthetic_window_label` | fixture | 8.2, 8.3 |
| `test_events_selection_and_order` | synthetic | 8.1, 8.5 |
| `test_futures_buy_and_hold_caveat` | synthetic | 9.3, 12.6 |
| `test_rules_json_from_yaml_and_sources` (claims verbatim, windows_text for all 5 rules, missing row → code 4) | none | 10 |
| `test_certificate_texts_by_status` (dev_fail, dev_pass, descriptive, untestable, via synthetic Verdicts) | synthetic | 13.5–13.7 |
| `test_detection_fallback` (`non_positive_gap` → analytic; none → null) | synthetic | 13.4 |
| `test_texts_numbers_from_displays` and `test_texts_forbidden_phrases` | synthetic, fixture | 14.2, 14.3 |
| `test_seance_texts_have_no_numbers` | fixture | 14.4 |
| `test_reference_gate` (identical → no problem; one perturbed `k`, Sharpe, offset, status → one problem each) | synthetic dicts | 3.4 |
| `test_sky_year_*` (references table, retro definition, Mercury vs events, phase bins) | ephemeris | 7 |
| `test_budgets_enforced` (an oversized file → problem; nothing published) | synthetic | 15.2 |
| `test_publish_*` (refuses foreign files and fixture manifests; manifest last; stale removal only of listed files; forbidden out dirs; `--check` detects one changed byte) | tmp dirs | 1.4, 1.5, 1.7, 16 |
| `test_cli_build_has_no_tuning_options`, `test_cli_build_family_pending_exits_5` | none | 1.1, 1.3 |
| `test_committed_matches_reference_report`, `test_committed_seal_scan`, `test_committed_budgets`, `test_committed_manifest_hashes` | committed | 3.5, 2.7, 15.3, 4.7 |

Ephemeris tests share one session-scoped fixture export and one session-scoped sky computation; their total stays within 90 s (Req 18.3).

## Known limitations and unverified points

- Runtime and size estimates are reasoning only; nothing was run in this session (no shell was available). The real-export task measures both.
- The astronomy reference dates were written from memory and must be confirmed against a cited table before the tests depending on them count.
- The hand case E1 was computed by hand and has not yet been compared with `engine.run`.
- R1's retrograde flag can differ from Mercury's ±1 h definition by one day next to a station; the act-1 wheel and an act-2 event on the same day may then disagree for that one day.
- Sky snapshots for 2024–2027 are longitudes only; no event is detected there, so the sky-events spec's full-range test (to 2027-02-01) does not need extending (consistency review L13).
- Séance and certificate wording is provisional until a `seance` spec exists; changing it changes the bytes of the data files but not their schema.
- The budgets may be exceeded (owner question 1); the export reports instead of trimming.

## R26: the sky chart (`sky/chart.json`, design round step 4, Req 20)

What makes it hard: stars come in J2000 equatorial coordinates (RA in −180..180°), the planets in the apparent ecliptic of date; a mismatch of frames would put the planets a third of a degree off the ecliptic stars (22 years of precession). Rounding must not depend on the platform. The chart must not change the bytes of any existing file (so it stays out of `BuildConfig` and `build_id`). The licence is the only non-JSON Data file, so every JSON-only step (validation, seal scan, text checks, the site's manifest check) needs an explicit text branch. Bodies' latitudes must stop at 2023-12-31.

- **Conversion.** `sky.j2000_to_ecliptic_of_date(ra, dec, t)` rotates unit vectors with `ecliptic_frame.rotation_at(t)` (precession, nutation, true obliquity), the rotation `frame_latlon(ecliptic_frame)` applies to the planets; `t = star_epoch = 2022-01-01T00:00:00Z`, the middle of the development period. Ignored: proper motion (under 0.02° for the stars shown between the catalogue's J2000 and 2027; Arcturus, about 2.3″ a year, moves about 0.017°), annual aberration (≤ 0.006°), parallax (negligible). Verified against Skyfield's own apparent position of Regulus (`Star` + `observe().apparent()`), within 0.01°, and against J2000 ecliptic coordinates plus general precession for Regulus, Spica and Polaris (`tests/test_sky.py`).
- **Latitudes.** `sky.ecliptic_latitudes(eph, body, times)`: the same `observe().apparent().frame_latlon(ecliptic_frame)` call as the longitudes, latitude kept. Checked: the Moon within ±5.4° (and above 4.9° at its extreme over four years), the Sun under 0.001°, Pluto within ±18°, the Moon under 0.6° at the total lunar eclipse of 2021-05-26 11:19 UTC.
- **Rounding.** `lon10 = floor(lon·10 + 0.5) mod 3600` (as R19), `lat10 = floor(lat·10 + 0.5)`, `mag10` and `bv100` decimal half-up on the catalogue value (`bv` is a string in the catalogue; empty or non-numeric → null).
- **Selection and order.** Stars: catalogue magnitude ≤ 4.5, then unrounded latitude ≥ −40°; sorted by (magnitude, Hipparcos number). Lines: a polyline is kept when one of its vertices has latitude ≥ −40° (the site clips at the edge); constellations in file order. Labels: label points at latitude ≥ −40°, with the catalogue's `rank` (an addition to the requested `{id, name, lon10, lat10}`, used by the site to name only the best-known constellations).
- **Envelope and manifest.** Same envelope and `build_id` as every file; `manifest.inputs.catalogue_path` and `catalogue_sha256` (sha256 of the canonical JSON of `[[file, sha256], …]` for the four vendored files). The licence is `sky/LICENSE-d3-celestial.txt`, schema `astral-autopsy/licence-text`, bytes = the catalogue's LICENSE.
- **Seal.** The chart's `bodies.start_day` must equal the period start and every `lat10` series must have `n_days` values; the licence text is scanned for test-period dates.
- **Budget.** First real export: 74 160 B raw, 14 894 B gzip → 91 KB / 19 KB. Licence 1 480 B → 2 KB / 1 KB.
- **Measured.** 1461 days × 9 bodies of latitudes plus the star conversion take about 1 s of the export.

## R28: the act-5 line-up (`verdicts.json`, design fix of 2026-12)

Act 5 shows the pre-registered family as one chart: a row per family test, Chance's band (5th to 95th percentile, median tick) and the test's own development Sharpe as a dot, on one shared axis. The site only places exported numbers on that axis.

- **Fields, per in-family testable certificate:** `dev_sharpe_value` (`q(dev.sharpe, 3)`), `chance_band = {q05, q50, q95}` (`q(…, 3)`), `chance_band_display = {q05, q50, q95}` (`fmt_sharpe`). Descriptive, untestable or empty-null certificates carry `null` in all three.
- **Quantile method:** `numpy.quantile(null.sharpes, [0.05, 0.5, 0.95], method="linear")` (Hyndman and Fan type 7, numpy's default) on the full-precision stored null Sharpe values of the test (the report's for the Astrologer, the Machine results file's for the Machine), not on the 3-decimal values in the Chance files. q50 is the null median, so `chance_band_display.q50 == lines.chance_median`.
- **Axis:** top-level `lineup_axis = {min, max, min_display, max_display, ticks, ticks_display, label_text, quantile_method}`. `min`/`max` hold every in-family q05, q95, dot and 0, widened outward to a multiple of 0.5 (exact `Fraction` arithmetic); ticks every 0.5. `null` when no in-family certificate has a band.
- **Unchanged:** no other field, file or `build_id` changes; the reference gate is untouched (the new fields derive from the same stored nulls).
- **Tests:** `test_chance_band_uses_numpy_linear_quantiles` (hand-computed cases), `test_prop_chance_band_ordered`, `test_lineup_axis_holds_every_point_and_zero`, `test_committed_lineup_bands_match_reference` (every committed band equals numpy on the Reference report's / Machine results' nulls, q50 equals the certificate's median line, everything inside the axis).

## R30: picking up the single final evaluation (Requirement 22)

What makes it hard: the export must read the test period exactly once, from the owner's final file, and never recompute it; a hash mismatch, a disagreeing `alive` or a different family must stop the publish; words must follow from the numbers (a `dev_fail` test is dead whatever its test years show); the opened blocks must not loosen any seal check outside themselves; and the sealed export must stay byte-identical when there is no record.

- **Inputs.** `load_final()` reads `results/final-record.json` and the `results/final-<date>.json` it names, checks every recorded sha256 (exit 4) and returns `FinalInputs`; absent record → `None`, sealed export unchanged. `build_id` adds `final_sha256` and `final_record_sha256` only when present.
- **Filling.** `fill_test_blocks()` (no I/O) matches each final test to its development test key and writes the run, Chance and certificate `test` blocks (`_final_run_block`, `_final_chance_block`, `_final_cert_block`) with `status: "evaluated"` (the site's contract word, constant `OPENED`). Equity is divided by the stake and rounded to 4 decimals; null Sharpe values to 3; the cloud is the final file's sample, in thousandths, without a buy-and-hold curve. Chance blocks carry no p-value, rank count, Holm field or detection limit. Certificate blocks add `sharpe_value` and `chance_median_value` (3 decimals) for the line-up.
- **Checks.** `_final_cert_block` recomputes `report.alive(dev_pass, sharpe, median)` and compares family membership and development status with the certificate (exit 6 on any disagreement). The words come from `final_certificate_texts(status, alive, …)`.
- **Family line.** `final_family_summary(certs)` counts alive, development passes and above-median tests from the filled certificates only and writes `family.final` (`verdict_text`, `above_text`, `intro_text` and the above-median rows). The above-median note names each test with its Display strings, says the test years have no p-value, Holm correction or detection limit, and, for tests that failed the first stage, that it changes no verdict. It uses "above the middle fake", never a winner word; "significant" is a forbidden phrase of the text generator, so the site supplies the static heading "Descriptive, not significant".
- **Axis.** `lineup_axis` also takes each opened certificate's `sharpe_value` and `chance_median_value` and is recomputed after filling.
- **Seal scan and budgets.** `seal_scan(…, opened=True)` skips opened `test` blocks and the opened manifest `test_period` and checks everything else as when sealed; `budget_problems(…, opened=True)` adds `OPENED_BUDGET_EXTRA` per file type. The committed-data tests choose the opened form from the committed manifest.
- **Not in the data.** There is no test-period buy-and-hold series and no `market/test.json`; the site says so instead of drawing one.
- **Tests:** `test_final_file_fills_the_test_blocks` (synthetic final file: blocks, texts, `family.final`, axis coverage), `test_final_family_summary_words_follow_the_certificates`, `test_final_alive_text_from_numbers`, `test_final_alive_that_disagrees_with_the_numbers_is_refused`, `test_final_record_that_does_not_check_out_is_refused`, `test_build_with_a_bad_final_record_exits_and_writes_nothing`, and the committed-data tests in their opened form.