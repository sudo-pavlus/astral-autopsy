# Design Document: rules

Entertainment and educational project. **Not financial advice.** There is no scientific evidence that astrology
predicts returns. **Paper trading only**: no exchange accounts, no API keys, no order endpoints. This module turns
pre-registered sky states into daily target positions; it reads no market data and makes no claim that any sky state
moves a market.

Requirements: `.kiro/specs/rules/requirements.md` (referenced below as "Req N.M"). Sky API:
`.kiro/specs/sky-events/design.md` and `src/astral_autopsy/sky.py`. Output schema: the Positions frame of
`.kiro/specs/paper-engine/requirements.md` (glossary and Req 3.4–3.8).

## What makes this hard

Written before the rest of the design, as `working-style.md` requires. Each item says what can go wrong and where the
design handles it.

1. **Off-by-one at the decision instant.** Day `t` is decided at its close, 00:00:00 UTC of Day `t+1`. Evaluating at
   00:00 of Day `t` (the Day's start) would act on the sky one Day late; evaluating at noon would give a third answer.
   The rule is evaluated only at `τ_t = t + 1 day`, in integer seconds (Req 5.2, 5.6). Consequence, used in the tests:
   **an event that happens during Day D (after 00:00:00) first affects Day D's row**, and the engine fills it at the
   Day-`D+1` open. An event at exactly 00:00:00 of Day D counts at `τ_{D−1}` (Req 6.2) and affects Day `D−1`'s row.
2. **The state at the first Day.** Sky-events Req 7.4 never synthesises a station at a range boundary, and an event
   before `t0` is not returned by a `detect(t0, t1)` call. A Mercury retrograde that started before the range, an
   eclipse two Days before the range whose window reaches into it, and a 3° aspect window that opened months earlier
   would all be lost or misread by a naive "replay the events inside the range". The design builds one Sky context
   over the range plus a 400-Day margin on each side and cross-checks the From-to state with the sky module's
   single-instant functions (Req 6.3, 6.4, 12.1).
3. **Grazing aspect windows.** Sky-events Req 8.7 emits no `aspect` event when a pair enters the orb and turns back
   before the exact angle. Deriving `while_aspect` windows from `aspect` events would silently lose those windows.
   Activity is computed from the two longitudes at every Decision instant instead (Req 8.1, 8.2). Events are used only
   to name the reason.
4. **The reason id of an aspect window.** A Run can contain one exact crossing, several (a retrograde triple pass),
   or none (a graze), and the crossing usually lies *after* the first active Day. The reason must be the same whatever
   Day range is requested. The design attributes each Run as a whole (Req 10.4, 10.5).
5. **Range additivity of floats.** Two calls over different spans evaluate positions on different time arrays. The
   sky design (item 2) notes that elementwise bit-identity across differently shaped arrays is an assumption. A
   longitude exactly on the 3° threshold could flip. The design computes longitudes in fixed blocks (one UTC calendar
   year each), so the value at an instant never depends on the span (Req 12.4). Events are already range-independent
   (sky-events Req 10.2, 11.17).
6. **PyYAML silently forgives.** Default PyYAML keeps the last of two duplicate keys, reads `on`, `yes` and `no` as
   booleans (YAML 1.1), turns an unquoted `2026-12-01` into a `date`, and Python's `bool` is a subclass of `int`, so
   `days_before: true` would be the integer 1. Each of these could change a pre-registered rule without an error. The
   loader rejects duplicate keys, and every scalar is type-checked against the schema with booleans excluded from
   numbers (Req 2, 3, 4).
7. **Hidden priorities.** If two windows of one rule with different positions were active at once, any choice
   (first wins, SHORT wins, FLAT) would be a priority rule, which the steering forbids. It is an error instead
   (Req 9.3). For the frozen file this never happens (shown below), and the test proves it on the Development period.
8. **Time precision.** pandas stores nanoseconds; `SkyEvent.ts_utc` is whole seconds; events and instants compared as
   floats could mis-order an event that falls exactly at midnight. All comparisons use `int64` seconds since the Unix
   epoch (Req 5.6).
9. **Reference counts were made by daily sampling at an undocumented instant.** Our counts can legitimately differ by
   about one Day per window edge. The tolerance is derived below from the sampling geometry and fixed now, before the
   test is run; it is not widened later (Req 15.4).
10. **Look-ahead, two different meanings.** An Around window becomes active `days_before` Days before its eclipse, and
    an aspect Run's reason can be a crossing dated after the Day. Both use sky information from after the decision
    instant. This is **not look-ahead in the market sense**: eclipse times, stations and aspects are predictable from
    the ephemeris years in advance (almanacs publish them), and no price, volume or funding value enters this module.
    The market no-look-ahead rule (fills strictly after the decision) is enforced by the engine. The rules output is
    deterministic in the sky alone.
11. **Test-period hygiene.** The Sky context for the Development period reaches 400 Days into 2024–2025. That is
    astronomy only: no market data is loaded, and no position is requested for a Test-period Day (Req 15.5).
12. **Performance.** Single-instant sky calls cost roughly 0.3–1 ms each (estimate, Skyfield `apparent()`); one per
    body per Day over a 6-year context is about 10 000 calls and several seconds, repeated for every context. One
    `detect` call and vectorised year-block longitudes keep a context in seconds, and `positions` in milliseconds.

## What a simple solution would miss

`for each event in detect(t0, t1): toggle state` would: start every range FLAT, so a retrograde open at `t0` is lost
(item 2); lose every grazing aspect window (item 3); count "±3 days" as calendar dates or as days after the event only,
without stating which; misread `days_before: yes`; give reason ids that change with `t0`; and depend on a hidden
priority when windows overlap. So this module is not simple. Each point above is a requirement with a test.

## Architecture

```
caller (cli / export / tests)
  text = Path("rules/astrologer.yaml").read_text()         # caller does the I/O
  rs   = rules.parse_rule_file(text, source="rules/astrologer.yaml")
  eph  = sky_ephemeris.load_ephemeris()                      # caller does the I/O
  ctx  = rules.build_sky_context(eph, days, rs.rules)        # one sky.detect + year-block longitudes
  for rule in rs.rules:
      sig = rules.positions(rule, days, ctx)                 # pure, cheap
      engine.run(ohlcv, sig.to_positions_frame(), funding, cfg)
```

- `rules.py` imports `yaml`, `numpy`, `pandas`, the standard library and `astral_autopsy.sky` only (Req 13.2).
- Parsing, context building and evaluation are separate so that the report's thousands of engine runs reuse one
  context and one `Signal` per rule. Chance permutations act on the Signal's positions (report spec), not on the rules.

## Data model

```python
POSITIONS = ("LONG", "FLAT", "SHORT")
WINDOW_POSITIONS = ("LONG", "SHORT")
ASSETS = ("BTCUSDT", "ETHUSDT")
ORACLES = ("astrologer", "machine", "chance")
RULE_FILE_VERSION = 1
EVALUATION = MappingProxyType({"decision_time": "day_close_utc", "fill": "next_day_open", "outside_windows": "FLAT"})
FROM_TO_KINDS = ("moon_phase", "mercury_retrograde", "sun_ingress", "moon_sign_ingress")
AROUND_KINDS = ("lunar_eclipse", "moon_phase", "mercury_retrograde", "sun_ingress", "moon_sign_ingress")
FROM_TO_LOOKBACK_DAYS = 400
SKY_MARGIN_DAYS = 400
MAX_AROUND_DAYS = 30
MAX_RULE_ORB_DEG = 10.0
CROSSCHECK_GUARD_SECONDS = 600
SYNTHETIC_WINDOW_PREFIX = "aspect_window"
RULE_ID_RE = re.compile(r"[a-z][a-z0-9]*(-[a-z0-9]+)*", re.ASCII)   # used with fullmatch

@dataclass(frozen=True, slots=True)
class EventSpec:
    kind: str
    subtype: str | None          # None = every subtype (Around windows only)

@dataclass(frozen=True, slots=True)
class FromToWindow:
    start: EventSpec             # YAML key "from" ("from" is a Python keyword)
    end: EventSpec               # YAML key "to"
    position: str

@dataclass(frozen=True, slots=True)
class AroundWindow:
    event: EventSpec             # YAML key "around"
    days_before: int
    days_after: int
    position: str

@dataclass(frozen=True, slots=True)
class AspectWindow:
    bodies: tuple[str, str]      # sorted alphabetically
    angles: tuple[float, ...]    # sorted ascending, as float
    orb_deg: float               # resolved: window value or file default
    position: str

Window = FromToWindow | AroundWindow | AspectWindow

@dataclass(frozen=True, slots=True)
class Rule:
    id: str
    claim: str
    windows: tuple[Window, ...]
    @property
    def declared_positions(self) -> frozenset[str]: ...   # window positions ∪ {"FLAT"}

@dataclass(frozen=True, slots=True)
class RuleSet:
    source: str
    version: int
    preregistered_on: str
    oracle: str
    assets: tuple[str, ...]
    orb_deg: float
    rules: tuple[Rule, ...]
    def get(self, rule_id: str) -> Rule: ...              # KeyError naming the id and the known ids

@dataclass(frozen=True, slots=True, eq=False)
class SkyContext:
    ephemeris: SpiceKernel
    span_start_s: int            # τ_0 − SKY_MARGIN_DAYS, int seconds since the epoch
    span_end_s: int              # τ_n + SKY_MARGIN_DAYS (exclusive)
    pairs: tuple[tuple[str, str], ...]
    orb: float
    events: tuple[SkyEvent, ...]
    # derived, read-only numpy arrays (flags.writeable = False):
    event_index: Mapping[tuple[str, str], tuple[np.ndarray, tuple[str, ...]]]   # (kind, subtype) -> (ts seconds, ids), sorted
    grid_start_s: int            # 00:00 UTC of Jan 1 of the first year meeting the span
    lons: Mapping[str, np.ndarray]  # body -> longitude at grid_start_s + k * 86 400 for every k of the covered years

@dataclass(frozen=True, slots=True)
class Signal:
    rule_id: str
    frame: pd.DataFrame          # validated in __post_init__ (Req 11.6)
    def to_positions_frame(self) -> pd.DataFrame: ...     # deep copy
```

`SkyContext` uses identity equality (`eq=False`) because a `SpiceKernel` and numpy arrays have no useful `==`.
Determinism (Req 13.3) is tested on its observable parts: `events`, `pairs`, span, and `lons` by `array_equal`.

### Positions frame (output, paper-engine schema)

| name | kind | dtype | value |
|---|---|---|---|
| `ts_utc` | index | `datetime64[ns, UTC]` | the requested Days, unchanged in value and order |
| `position` | column | `object` (Python `str`) | `LONG`, `FLAT` or `SHORT` for the Day-`t` close |
| `rule_id` | column | `object` (Python `str`) | the Rule's id on every row |
| `reason_event_id` | column | `object` (`str` or `None`) | a `SkyEvent.event_id`, a Synthetic window id, or `None` |

`days` with another datetime unit (for example `datetime64[us, UTC]`) is accepted and the index is converted to
nanoseconds, which keeps every value. SHORT is emitted unchanged; the engine maps it to FLAT in spot mode.

## Parsing

### Strict loader (Req 2)

```python
class _StrictLoader(yaml.SafeLoader): ...
def _construct_mapping(loader, node, deep=False):
    # for each (key_node, value_node): key = loader.construct_object(key_node, deep=deep)
    #   non-str key -> RuleFileError(source, key_node.start_mark.line + 1, column + 1)
    #   key already seen -> RuleFileError naming the key and both marks
_StrictLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_mapping)
```

- `yaml.load_all(text, Loader=_StrictLoader)` is consumed into a list; zero documents, more than one, or a
  non-mapping top level raise (Req 2.4).
- `yaml.YAMLError` is caught and re-raised as `RuleFileError` with `source` and the problem mark (Req 2.7).
- The implicit resolvers of `SafeLoader` are kept (they are what the frozen file was written against). Type checks
  happen in the schema pass: a string field receiving `bool`, `int`, `float`, `date` or `None` is an error, so
  `position: yes` or an unquoted date fails loudly instead of being converted (Req 2.5).

### Schema pass (Req 3, 4)

A small recursive validator walks the plain Python structure with a key path (`rules[3].windows[0].while_aspect.angles[1]`)
and builds the frozen dataclasses. Helpers: `_expect_keys(obj, path, required, optional)`, `_str`, `_int` (rejects
`bool`), `_number` (accepts `int` or `float`, rejects `bool`, requires finite), `_list`. Every error is a
`RuleFileError` with `source`, path, value, and the allowed set (Req 4.13).

Window shape is chosen by its key set: exactly `{from, to, position}`, `{around, days_before, days_after, position}`,
or `{while_aspect, position}`. Any other set reports the keys found and the three allowed shapes (Req 4.1).

Angles: each must satisfy `float(a) in sky.ASPECT_ANGLES.values()`; duplicates after conversion to float are an error
(`[0, 0.0]` is a duplicate, Req 4.11).

### What the frozen file parses to

`rules/astrologer.yaml` (unchanged) gives `RuleSet(version=1, preregistered_on="2026-12-01", oracle="astrologer",
assets=("BTCUSDT", "ETHUSDT"), orb_deg=3.0)` with these Rules, in file order:

| id | windows |
|---|---|
| `lunar-new-long-full-short` | FromTo(moon_phase last_quarter → moon_phase first_quarter, LONG); FromTo(moon_phase first_quarter → moon_phase last_quarter, SHORT) |
| `mercury-retrograde-short` | FromTo(mercury_retrograde start → mercury_retrograde end, SHORT) |
| `lunar-eclipse-bearish-window` | Around(lunar_eclipse, any subtype, 3, 3, SHORT) |
| `venus-jupiter-benefic-long` | Aspect(("jupiter", "venus"), (0.0, 60.0, 120.0), 3.0, LONG) |
| `mars-saturn-hard-aspect-short` | Aspect(("mars", "saturn"), (0.0, 90.0, 180.0), 3.0, SHORT) |

The test pins this table exactly (task 3), and pins the file's sha256 so that an edit to the pre-registered file fails
the suite.

**No overlap conflict is possible in this file.** Only the lunar rule has two windows. At any instant the most recent
of {last quarter, first quarter} is one of the two, so exactly one of its windows is active: never FLAT, never both.

## Evaluation

### Instants

`day_s = days.asi8 // 10**9` after conversion to ns (exact, since Days are whole seconds); `tau = day_s + 86_400`
(`int64`). All event times in the context are `int64` seconds from `SkyEvent.ts_utc` (`calendar.timegm`).

### From-to (Req 6)

For a window with `from` times `F` and `to` times `T` (sorted `int64` arrays from `event_index`, restricted to the
context span):

```
i = searchsorted(F, tau, side="right") - 1          # most recent from <= tau, or -1
j = searchsorted(T, tau, side="right") - 1          # most recent to   <= tau, or -1
if any((i < 0) & (j < 0)) -> RuleEvaluationError (Req 6.3)
if any((i >= 0) & (j >= 0) & (F[i] == T[j])) -> RuleEvaluationError (Req 6.2)
active = (i >= 0) & ((j < 0) | (F[i] > T[j]))
reason (active) = from_ids[i];  reason (FLAT, all-From-to rule) = id of max over windows of T[j]
```

**Why the result does not depend on the context's start.** Let `S` be the context start. If at least one of the true
most recent `from` and `to` lies at or after `S`, the answer computed from the context equals the true answer: if only
the `from` is inside, the true `to` is earlier, so active; if only the `to` is inside, the true `from` is earlier, so
inactive; if both are inside, the comparison is exact. If neither is inside, the module raises rather than guess.
`build_sky_context` places `S` 400 Days before `τ_0`, and `positions` checks `S <= τ_0 − FROM_TO_LOOKBACK_DAYS`
(Req 12.5). 400 Days covers the longest gap between consecutive `from`/`to` events of every allowed kind: Mercury
stations (at most about 4 months apart), quarter moons (about 7.4 days), Sun ingresses (about 31 days; a From-to over
Sun signs has events once a year, under 400 Days), Moon ingresses (about 2.5 days). The same argument gives the reason
ids: an active state's `from` and a FLAT state's `to` are always the later of the two, hence inside the context.

**Cross-check against the single-instant functions (Req 6.4).** Once per window per `positions` call, at the first
`τ` at least `CROSSCHECK_GUARD_SECONDS` (10 min) from every `from` and `to` event of the window:

| kind | instant function | active when |
|---|---|---|
| `moon_phase` | `sky.moon_phase_angle(eph, τ)` = elongation `x` | `x` lies in the forward arc `[A_from, A_to)` mod 360, `A = sky.MOON_PHASES[subtype]` |
| `mercury_retrograde` | `sky.is_retrograde(eph, τ)` | from `start` to `end`: retrograde; from `end` to `start`: not retrograde |
| `sun_ingress`, `moon_sign_ingress` | `sky.ecliptic_longitude(eph, body, τ)` = `λ` | `floor(λ / 30)` lies in the forward arc of sign indices `[s_from, s_to)` mod 12 |

The forward arc `[a, b)` mod `m` is `(x − a) mod m < (b − a) mod m`. The 10-minute guard keeps the check away from
event instants, where the event root (accurate to seconds, sky Req 4.4) and the instant function could legitimately
disagree. A disagreement raises `RuntimeError`; it would mean a missed event or a warm-up too short, never a rounding
effect. For the lunar rule: LONG ⟺ elongation in `[270, 360) ∪ [0, 90)` (Req 14.10).

### Around (Req 7)

For selected event times `E` (all subtypes of the kind when `subtype` is None, merged and sorted; ids kept aligned),
with `b = days_before × 86 400` and `a = days_after × 86 400`:

```
lo = searchsorted(E, tau - a, side="left")
hi = searchsorted(E, tau + b, side="right")
active = hi > lo                       # some e with tau - a <= e <= tau + b
reason = ids[hi - 1]                   # latest such e = most recently opened window
```

`τ − a <= e <= τ + b` is the same as `e − b <= τ <= e + a` (Req 7.1). The context must cover
`[τ_0 − a, τ_n + b]` (Req 12.5).

**Exactly which Days are active.** For an event at `e` on Day D with time of day `h`:
- `0 < h`: the active instants are 00:00 of D−2, D−1, D, D+1, D+2, D+3, so the active Days are **D−3 to D+2**: six
  Days, the eclipse Day included. The engine enters at the Day-`D−2` open and exits at the Day-`D+3` open.
- `h = 0` (exactly 00:00:00): seven instants, D−3 to D+3, so Days D−4 to D+2 (Req 7.3).

Worked example, to be checked against the sky output in the tests: the total lunar eclipse of 2022-05-16 (greatest eclipse about 04:11 UTC, from memory) gives SHORT on Days 2022-05-13 to 2022-05-18. With 10 Development-period
eclipses, none within 7 Days of another or of the period edges, the eclipse rule is SHORT on exactly 60 Days.

### While-aspect (Req 8)

For a window with bodies `(A, B)`, angles `G` and orb `o`, on the context's daily grid (instants
`grid_start_s + k × 86 400`):

```
orb_k  = min over g in G of sky.aspect_orb(lons[A][k], lons[B][k], g)      # scalar sky.aspect_orb, exact same function
act_k  = orb_k <= o
runs   = maximal k-intervals [k0, k1] with act_k True
```

`sky.aspect_orb` is called as a scalar per grid point (about 2 900 points × 3 angles per window for the Development
context, tens of milliseconds) so that the comparison uses exactly the sky module's definition and no second
implementation. For a requested `τ`, `k = (τ − grid_start_s) / 86 400` (an exact integer, since both are midnights).

- **Run completeness (Req 10.4, 12.5).** A Run that touches grid index 0 or the last grid index may continue beyond
  the grid; if any requested `τ` lies in such a Run, `positions` raises `RuleEvaluationError`. With a 400-Day margin
  rounded out to whole years this should not happen for 3° windows of the frozen pairs (Venus–Jupiter and
  Mars–Saturn windows last days to a few months, including retrograde passes); the error makes any exception loud.
- **Reason (Req 10.4).** Crossings of the pair whose subtype is in `{sky angle name of g for g in G}`, as sorted
  `int64` times. For the Run `[τ_start, τ_end]`: the earliest crossing with `τ_start − 86 400 < ts < τ_end + 86 400`.
  Why that interval: the instants just outside the Run are out of orb, so the continuous in-orb interval containing
  the Run lies inside `(τ_start − 1 day, τ_end + 1 day)`, and every exact crossing inside it qualifies. With several
  crossings (triple pass), the earliest is the one that "opened" the state. It may lie after `τ`; see item 10.
- **Grazing Runs (Req 10.5).** No crossing in that interval: the reason is
  `aspect_window:<name>:<A>+<B>:<YYYYMMDDTHHMMSSZ of τ_start>`, `<name>` the sky angle name (`conjunction`, …) of the
  listed angle with the smallest orb at `τ_start`, ties to the smaller angle. It is deterministic and
  range-independent because the Run is. `sky.parse_event_id` rejects it (kind `aspect_window` is not an event kind),
  so `seance` and the site can tell a graze from a sky event.
- **Known limitation, Moon pairs only.** If a pair includes the Moon, an orb window can be shorter than one Day and
  fall entirely between two instants. Its crossing could then be attributed to a neighbouring grazing Run of the same
  pair. For planet-only pairs, entering and leaving a 10° orb with an exact crossing takes more than one Day (relative
  speeds are at most about 3.4°/day), so this cannot happen. The frozen file has no Moon pair.

### Combining windows (Req 9)

Each window yields `active` (bool array) and `reason` (object array) over `tau`. Then:

```
pos_of = window positions
if any day has active windows with different positions -> RuleEvaluationError (Req 9.3)
position = FLAT where no window active, else the common position
reason   = reason of the first active window in file order (Req 10.1); FLAT rule per Req 10.6
```

### Positions assembly

`positions(rule, days, sky)`:

1. Validate `days` (Req 5.1); compute `tau`.
2. Check the context covers the rule's needs (Req 12.5) and contains its pairs.
3. Evaluate each window; run the From-to cross-check (Req 6.4).
4. Combine (Req 9), build the frame with the exact dtypes, return `Signal(rule.id, frame)`; `Signal.__post_init__`
   re-validates (Req 11.6).

## Sky context (Req 12)

```python
def build_sky_context(ephemeris, days, rules, *, orb=sky.DEFAULT_ORB_DEG) -> SkyContext
```

1. Validate `days`; `τ_0 = days[0] + 1 day`, `τ_n = days[-1] + 1 day`.
2. Span `[τ_0 − 400 d, τ_n + 400 d)`; pairs = union of `AspectWindow.bodies` over `rules`, first-seen order.
3. `events = sky.detect(ephemeris, span_start, span_end, pairs=pairs, orb=orb)` (one call). Coverage errors from the
   sky module propagate (Req 12.6).
4. `event_index`: group by `(kind, subtype)`, times as `int64` seconds, sorted (they already are), ids aligned.
5. Longitudes: for each UTC calendar year `Y` meeting the span and each body of the pairs,
   `sky.ecliptic_longitudes(ephemeris, body, [all 00:00 UTC instants of Y])`, concatenated in year order. The block
   for year `Y` is the same call in every context, so the value at an instant is span-independent (item 5).

For the Development period: span 2018-11-28 to 2025-02-04, years 2018–2025, `detect` over about 6.2 years
(sky-events Req 13.1 bounds 7 years at 30 s; estimated a few seconds), 4 bodies × 2 922 longitudes.

### Addition to the sky-events API

`sky.py` already has `ecliptic_longitude(ephemeris, body, t) -> float` (scalar). This design adds one public function
to `sky.py`, an additive change that alters no existing behaviour:

```python
def ecliptic_longitudes(ephemeris: SpiceKernel, body: str, times: Sequence[datetime]) -> np.ndarray:
    """Vectorised ecliptic_longitude: geocentric apparent, ecliptic of date, degrees in [0, 360)."""
    body = _check_body(body)
    xs = [_x_from_datetime(_check_instant(ephemeris, t, f"times[{i}]")) for i, t in enumerate(times)]
    out = _lons_at_x(ephemeris, (body,), np.asarray(xs, dtype=float))[body] if xs else np.empty(0)
    out = np.array(out, dtype=float); out.flags.writeable = False
    return out
```

It reuses `_lons_at_x`, the same code path as `ecliptic_longitude` and `detect`. Tests: elementwise agreement with
`ecliptic_longitude` within 1e-9° (bit equality expected but not promised, sky design item 2), empty input, naive
or out-of-coverage time rejected, unknown body rejected. A one-paragraph note is appended to
`.kiro/specs/sky-events/design.md` ("Public API") when it lands. It is written **after** the sky-events session
finishes its tasks 9–15, so the two sessions never edit `sky.py` at the same time. If the coverage check per element
turns out slow, the function validates the first and last time against coverage and checks all are ordered
(implementation detail, recorded in the task summary).

## Error handling

| Condition | Error | Message contains |
|---|---|---|
| YAML syntax error | `RuleFileError` | source, line, column, parser problem |
| duplicate key, non-string key | `RuleFileError` | source, key, line/column of both occurrences |
| 0 or ≥ 2 documents, top level not a mapping | `RuleFileError` | source, what was found |
| unknown / missing key, wrong type, bad value | `RuleFileError` | source, key path, value, allowed values |
| bad or duplicate rule id | `RuleFileError` | the id, the pattern or both list positions |
| `days` not a UTC DatetimeIndex of consecutive Day starts, or empty | `ValueError` | first offending value |
| context does not cover a rule's needs, pair missing | `RuleEvaluationError` | rule id, needed interval, context span |
| no `from`/`to` event at or before an instant; equal `from`/`to` times | `RuleEvaluationError` | rule id, window index, instant |
| windows with different positions active together | `RuleEvaluationError` | rule id, Day, window indices |
| aspect Run reaches the grid edge | `RuleEvaluationError` | rule id, Run start or end, grid span |
| From-to state disagrees with the instant function | `RuntimeError` | rule id, window, instant, both states |
| invalid `Signal` frame | `ValueError` | the failing check |

## Sanity check against the reference counts (Req 15)

The reference (`docs/astrologer-sources.md`, "Event counts", Development column) was made by daily sampling. The
sampling instant is not documented. Our rule samples at 00:00 UTC of Day `t+1` for Day `t`.

**Tolerance, derived from the sampling geometry and fixed now:**

- A continuous active interval of length `ℓ` Days contains `floor(ℓ)` or `ceil(ℓ)` samples at any sampling phase. So
  for each window our Day count differs from the reference's by at most 1, whatever its phase. If the reference
  sampled Mercury by the sign of the daily longitude change (sky-events glossary) instead of the instant state, that
  is a sample near midday, and the same bound holds.
- At each period edge (2020-01-01 and 2023-12-31) a window can straddle the edge, and the two methods may include or
  exclude one edge sample: at most 1 more Day per edge.
- Hence **Days tolerance = number of reference windows + 2**: Mercury ±15 (13 + 2), Venus–Jupiter ±19 (17 + 2),
  Mars–Saturn ±11 (9 + 2).
- The number of windows changes with the sampling phase only if a window or a gap between two windows is shorter than
  one Day, or a window straddles a period edge. Mercury retrogrades last about three weeks and are months apart, so
  **Mercury: 13 exactly**. A 3° aspect window or the gap in a near-graze can be short, so **aspects: ±1 window**.
- Eclipses are discrete events: **10 exactly**, and by Req 7.3 exactly 60 SHORT Days unless one is stamped at
  00:00:00.
- The lunar rule has no reference count. It is LONG while the elongation lies in a 180° arc, so the LONG share over
  49.5 lunations is close to 1/2 (the Moon's varying speed averages out over many cycles): **share in [0.45, 0.55]**,
  **no FLAT Day**, and **48 to 51 LONG Runs** (one per lunation, ±1 per period edge, ±1 for rounding 49.5).

If a count falls outside its tolerance, the code is investigated; the reference and the tolerance are not changed
(Req 15.4). If the investigation shows the reference itself is wrong, that is reported to the owner, not fixed in the
test.

Additional reality checks (dates from memory, to be verified against a published table before they are encoded, as
in the sky-events tasks):

| check | expected |
|---|---|
| First quarter 2020-01-03 ~04:45 UTC | lunar rule LONG on Day 2020-01-02, SHORT on Day 2020-01-03 |
| Mercury station retrograde 2020-02-17 ~00:54 UTC, direct 2020-03-10 ~03:49 UTC | Mercury rule SHORT on Days 2020-02-17 to 2020-03-09 (22 Days), FLAT on 2020-02-16 and 2020-03-10 |
| Mercury retrograde open at the end of 2023 (station direct 2024-01-01 ~03 UTC, from memory) | Day 2023-12-31 is SHORT (its instant 2024-01-01 00:00 precedes the station) |
| Every sky aspect window of the frozen pairs in the Development period | all instants in `[enter_utc + 600 s, leave_utc − 600 s]` active (Req 15.3) |

## Testing strategy

Tests live in `tests/test_rules.py`; pure helpers for synthetic events in `tests/rules_synth.py`. Synthetic
`SkyEvent`s are built with `sky.make_event_id`, so they pass the `SkyEvent` invariants.

### Layers

1. **Parser tests (pure).** The frozen file parses to the table above; its sha256 is pinned; one example per error
   class; Hypothesis mutation test (Req 14.12) over a valid mapping, mutated once, dumped with `yaml.safe_dump`.
2. **Evaluator tests (pure).** From-to and Around evaluators against brute-force reference loops on synthetic sorted
   event times (Req 14.7, 14.8), including events exactly at an instant, at ±1 s, and windows overlapping each other.
   Run detection and reasons on synthetic longitude arrays (grazes, triple crossings, Runs at the grid edge). Window
   combination and conflicts.
3. **Ephemeris property tests.** One session-scoped Development-period context (`dev_context`) and parsed rules.
   Ranges: random sub-ranges of 1 to 90 Days inside 2020-01-01..2023-12-31; `max_examples <= 20`, `deadline=None`.
4. **Fixed Development-period tests.** Counts (Req 15.2), aspect-window agreement (Req 15.3), the reference dates
   above, context independence (Req 14.6) with a second, smaller context.
5. **Guards.** AST import check, no I/O/clock/random names, no key or exchange strings, `rules/astrologer.yaml`
   unchanged (sha256), no Test-period Day requested (a helper that builds `days` refuses any Day ≥ 2024-01-01).

### Correctness properties

| Criterion | Test | Eph |
|---|---|---|
| 14.1 every Day once | `test_prop_covers_every_day_once` | yes |
| 14.2 allowed positions | `test_prop_positions_allowed` | yes |
| 14.3 declared positions | `test_prop_declared_positions_only` | yes |
| 14.4 determinism | `test_prop_determinism` | yes |
| 14.5 range additivity | `test_prop_range_additivity` | yes |
| 14.6 context independence | `test_context_independence` (fixed) | yes |
| 14.7 From-to reference | `test_prop_from_to_matches_reference` | no |
| 14.8 Around reference | `test_prop_around_matches_reference` | no |
| 14.9 instant orb | `test_prop_while_aspect_matches_instant_orb` | yes |
| 14.10 instant functions | `test_prop_from_to_matches_instant_functions` | yes |
| 14.11 traceable reasons | `test_prop_reasons_traceable` | yes |
| 14.12 parser strictness | `test_prop_parser_rejects_single_mutation` | no |

Notes:

- 14.9 compares with scalar `sky.ecliptic_longitude` and `sky.aspect_orb`. Examples where the scalar orb lies within
  1e-9° of the threshold are discarded with `assume` (they are practically never drawn); the claim is about the
  definition, not about bit equality of two Skyfield call shapes.
- 14.10 skips Days within 10 minutes of an event, as the cross-check does.
- 14.5 draws `a < b < c` inside the Development period, `c − a <= 90` Days, one shared context.

### Test budget (Req 16)

Estimates, measured in task 11 with `--durations=25`; counts may go down, never above 20.

| Group | Cost | Estimated |
|---|---|---|
| `dev_context` fixture (one `detect` over ~6.2 years + longitudes) | once | 3–10 s |
| second context for 14.6 (90-Day range + margins, ~2.4 years) | once | 2–4 s |
| ephemeris properties (6 tests × ≤ 20 examples × ~10–50 ms per `positions`) | | 2–6 s |
| 14.10 instant-function checks (≤ 20 examples × ≤ 90 Days × 2 rules scalar calls ~1 ms) | | ~4 s |
| fixed Development tests (5 rules on 1 461 Days, aspect-window check) | | 1–2 s |
| pure tests (Hypothesis default) | | 3–5 s |
| total | | well under 60 s |

## Verification against reality

- Astronomy: reference dates above (quarter moon, Mercury stations, end-of-2023 retrograde, eclipses via the eclipse
  rule's Days), each derived by hand from the decision-instant rule. The sky module already checks its event times
  against published values; these tests check the translation from events to Days.
- Counts: `docs/astrologer-sources.md` Development column, with the tolerance above.
- No financial result is computed in this spec.

## Known limitations

- Aspect activity is sampled once per Day at the decision instant. A window shorter than one Day between two
  instants is invisible, which is the definition (the rule is evaluated only at the decision instant), not an error.
- Reason attribution can be ambiguous for Moon pairs (above); no Moon pair is pre-registered.
- The cross-check runs at one instant per window per call; Req 14.10 covers more instants in the tests.
- Bit-identity of `ecliptic_longitudes` with `ecliptic_longitude` is expected, not promised; nothing relies on it
  except the `assume` margin in 14.9.
- The context includes astronomy for up to 400 Days after the requested range (into 2024–2025 for the Development
  period). It contains no market data.
- Conviction strength is not modelled (open question a).
