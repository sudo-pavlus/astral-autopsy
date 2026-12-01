"""Rules: pre-registered sky-state windows turned into daily target positions.

Entertainment and educational project. Not financial advice. There is no scientific evidence that
astrology predicts returns. Paper trading only: no exchange accounts, no API keys, no order endpoints.
This module turns pre-registered sky states into daily target positions; it reads no market data and
makes no claim that any sky state moves a market.

Pure: no file or network I/O, no clock, no randomness. Callers read the rule file and pass its text.
Day ``t`` is evaluated at its close, 00:00:00 UTC of Day ``t+1``; the engine fills at the Day-``t+1``
open. Positions are never shifted here, and SHORT is emitted unchanged (the engine maps it in spot mode).

Design: ``.kiro/specs/rules/design.md``.
"""

from __future__ import annotations

import calendar
import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Union

import numpy as np
import pandas as pd
import yaml

from astral_autopsy import sky

if TYPE_CHECKING:  # pragma: no cover
    from astral_autopsy.sky import SkyEvent

SpiceKernel = Any  # a loaded Skyfield kernel; rules only passes it on to the sky module

# ---------------------------------------------------------------------------------------------
# Constants (Req 1.3)
# ---------------------------------------------------------------------------------------------

POSITIONS = ("LONG", "FLAT", "SHORT")
WINDOW_POSITIONS = ("LONG", "SHORT")
ASSETS = ("BTCUSDT", "ETHUSDT")
ORACLES = ("astrologer", "machine", "chance")
RULE_FILE_VERSION = 1
EVALUATION: Mapping[str, str] = MappingProxyType(
    {"decision_time": "day_close_utc", "fill": "next_day_open", "outside_windows": "FLAT"}
)
FROM_TO_KINDS = ("moon_phase", "mercury_retrograde", "sun_ingress", "moon_sign_ingress")
AROUND_KINDS = ("lunar_eclipse", "moon_phase", "mercury_retrograde", "sun_ingress", "moon_sign_ingress")
FROM_TO_LOOKBACK_DAYS = 400
SKY_MARGIN_DAYS = 400
MAX_AROUND_DAYS = 30
MAX_RULE_ORB_DEG = 10.0
CROSSCHECK_GUARD_SECONDS = 600
SYNTHETIC_WINDOW_PREFIX = "aspect_window"
RULE_ID_RE = re.compile(r"[a-z][a-z0-9]*(-[a-z0-9]+)*", re.ASCII)  # used with fullmatch

DAY_SECONDS = 86_400
_NS_PER_S = 10**9
_NO_TIME = np.iinfo(np.int64).min
_DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", re.ASCII)
_TOP_KEYS = ("version", "preregistered_on", "oracle", "assets", "orb_deg", "evaluation", "rules")
_RULE_KEYS = ("id", "claim", "windows")
_SHAPE_FROM_TO = frozenset({"from", "to", "position"})
_SHAPE_AROUND = frozenset({"around", "days_before", "days_after", "position"})
_SHAPE_ASPECT = frozenset({"while_aspect", "position"})
_SHAPES_TEXT = "{from, to, position} | {around, days_before, days_after, position} | {while_aspect, position}"
_ANGLE_NAMES: Mapping[float, str] = MappingProxyType({v: k for k, v in sky.ASPECT_ANGLES.items()})
_SIGN_BODY = {"sun_ingress": "sun", "moon_sign_ingress": "moon"}
_KIND_ASPECT = sky.KIND_ASPECT
_UTC = timezone.utc


# ---------------------------------------------------------------------------------------------
# Errors (Req 1.4)
# ---------------------------------------------------------------------------------------------


class RuleFileError(ValueError):
    """A problem in a Rule file: YAML syntax, duplicate keys, schema or value errors."""


class RuleEvaluationError(ValueError):
    """A problem found while evaluating a Rule (coverage, conflicts, missing events)."""


# ---------------------------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class EventSpec:
    kind: str
    subtype: str | None  # None = every subtype (Around windows only)


@dataclass(frozen=True, slots=True)
class FromToWindow:
    start: EventSpec  # YAML key "from"
    end: EventSpec  # YAML key "to"
    position: str


@dataclass(frozen=True, slots=True)
class AroundWindow:
    event: EventSpec  # YAML key "around"
    days_before: int
    days_after: int
    position: str


@dataclass(frozen=True, slots=True)
class AspectWindow:
    bodies: tuple[str, str]  # sorted alphabetically
    angles: tuple[float, ...]  # sorted ascending, as float
    orb_deg: float  # resolved: window value or file default
    position: str


Window = Union[FromToWindow, AroundWindow, AspectWindow]


@dataclass(frozen=True, slots=True)
class Rule:
    id: str
    claim: str
    windows: tuple[Window, ...]

    @property
    def declared_positions(self) -> frozenset[str]:
        """Window positions plus FLAT."""
        return frozenset(w.position for w in self.windows) | {"FLAT"}


@dataclass(frozen=True, slots=True)
class RuleSet:
    source: str
    version: int
    preregistered_on: str
    oracle: str
    assets: tuple[str, ...]
    orb_deg: float
    rules: tuple[Rule, ...]

    def get(self, rule_id: str) -> Rule:
        for r in self.rules:
            if r.id == rule_id:
                return r
        raise KeyError(f"unknown rule id {rule_id!r}; known ids: {tuple(r.id for r in self.rules)}")


@dataclass(frozen=True, slots=True, eq=False)
class SkyContext:
    """Immutable sky bundle for one evaluation span (Req 12). Identity equality."""

    ephemeris: Any
    span_start_s: int
    span_end_s: int  # exclusive
    pairs: tuple[tuple[str, str], ...]
    orb: float
    events: tuple[SkyEvent, ...]
    event_index: Mapping[tuple[str, str], tuple[np.ndarray, tuple[str, ...]]]
    grid_start_s: int
    lons: Mapping[str, np.ndarray]


_FRAME_COLUMNS = ("position", "rule_id", "reason_event_id")


@dataclass(frozen=True, slots=True)
class Signal:
    """One Rule's daily target positions: exactly the paper-engine Positions frame (Req 11)."""

    rule_id: str
    frame: pd.DataFrame

    def __post_init__(self) -> None:
        _validate_signal_frame(self.rule_id, self.frame)
        object.__setattr__(self, "frame", self.frame.copy(deep=True))

    def to_positions_frame(self) -> pd.DataFrame:
        """A deep copy of the frame, ready for ``engine.run``."""
        return self.frame.copy(deep=True)


def _validate_signal_frame(rule_id: Any, frame: Any) -> None:
    if not isinstance(rule_id, str) or not rule_id:
        raise ValueError(f"Signal.rule_id must be a non-empty str, got {rule_id!r}")
    if not isinstance(frame, pd.DataFrame):
        raise ValueError(f"Signal.frame must be a pandas DataFrame, got {type(frame).__name__}")
    idx = frame.index
    if not isinstance(idx, pd.DatetimeIndex) or str(idx.dtype) != "datetime64[ns, UTC]":
        raise ValueError(f"Signal.frame index must be datetime64[ns, UTC], got {idx.dtype}")
    if idx.name != "ts_utc":
        raise ValueError(f"Signal.frame index must be named 'ts_utc', got {idx.name!r}")
    _validate_days(idx)
    if tuple(frame.columns) != _FRAME_COLUMNS:
        raise ValueError(f"Signal.frame columns must be exactly {_FRAME_COLUMNS}, got {tuple(frame.columns)}")
    for col in _FRAME_COLUMNS:
        if frame[col].dtype != object:
            raise ValueError(f"Signal.frame column {col!r} must have object dtype, got {frame[col].dtype}")
    for ts, v in zip(idx, frame["position"].to_numpy()):
        if type(v) is not str or v not in POSITIONS:
            raise ValueError(f"Signal.frame position {v!r} on {ts} is not one of {POSITIONS}")
    for ts, v in zip(idx, frame["rule_id"].to_numpy()):
        if type(v) is not str or v != rule_id:
            raise ValueError(f"Signal.frame rule_id {v!r} on {ts} differs from Signal.rule_id {rule_id!r}")
    for ts, v in zip(idx, frame["reason_event_id"].to_numpy()):
        if v is not None and type(v) is not str:
            raise ValueError(f"Signal.frame reason_event_id {v!r} on {ts} must be a str or None")


# ---------------------------------------------------------------------------------------------
# Strict YAML loader (Req 2)
# ---------------------------------------------------------------------------------------------


class _StrictLoader(yaml.SafeLoader):
    """SafeLoader that rejects duplicate and non-string mapping keys (and merge keys)."""

    rule_source = "<string>"


def _mark(m: Any) -> str:
    return f"line {m.line + 1}, column {m.column + 1}"


def _construct_mapping(loader: _StrictLoader, node: yaml.Node, deep: bool = False) -> dict:
    if not isinstance(node, yaml.MappingNode):
        raise RuleFileError(f"{loader.rule_source}: expected a mapping at {_mark(node.start_mark)}")
    out: dict[str, Any] = {}
    first_mark: dict[str, Any] = {}
    for key_node, value_node in node.value:
        if key_node.tag == "tag:yaml.org,2002:merge":
            raise RuleFileError(
                f"{loader.rule_source}: merge keys ('<<') are not allowed, at {_mark(key_node.start_mark)}"
            )
        key = loader.construct_object(key_node, deep=True)
        if not isinstance(key, str):
            raise RuleFileError(
                f"{loader.rule_source}: mapping key {key!r} ({type(key).__name__}) is not a string, "
                f"at {_mark(key_node.start_mark)}"
            )
        if key in out:
            raise RuleFileError(
                f"{loader.rule_source}: duplicate key {key!r} at {_mark(key_node.start_mark)}; "
                f"first defined at {_mark(first_mark[key])}"
            )
        out[key] = loader.construct_object(value_node, deep=True)
        first_mark[key] = key_node.start_mark
    return out


_StrictLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_mapping)


def _load_yaml(text: str, source: str) -> dict:
    if not isinstance(text, str):
        raise TypeError(f"text must be a str, got {type(text).__name__}")
    loader_cls = type("_SourceLoader", (_StrictLoader,), {"rule_source": source})
    try:
        docs = list(yaml.load_all(text, Loader=loader_cls))  # noqa: S506 - strict SafeLoader subclass
    except RuleFileError:
        raise
    except yaml.MarkedYAMLError as exc:
        m = exc.problem_mark or exc.context_mark
        where = f"line {m.line + 1}, column {m.column + 1}" if m is not None else "unknown location"
        raise RuleFileError(f"{source}: YAML error at {where}: {exc.problem or exc}") from None
    except yaml.YAMLError as exc:
        raise RuleFileError(f"{source}: YAML error: {exc}") from None
    if len(docs) == 0 or (len(docs) == 1 and docs[0] is None):
        raise RuleFileError(f"{source}: the rule file is empty")
    if len(docs) > 1:
        raise RuleFileError(f"{source}: expected one YAML document, found {len(docs)}")
    if not isinstance(docs[0], dict):
        raise RuleFileError(
            f"{source}: the top level must be a mapping, found {type(docs[0]).__name__}: {docs[0]!r}"
        )
    return docs[0]


# ---------------------------------------------------------------------------------------------
# Schema pass (Req 3, 4)
# ---------------------------------------------------------------------------------------------


class _Ctx:
    def __init__(self, source: str) -> None:
        self.source = source

    def fail(self, path: str, msg: str) -> RuleFileError:
        return RuleFileError(f"{self.source}: {path}: {msg}")

    def keys(self, obj: Any, path: str, required: Sequence[str], optional: Sequence[str] = ()) -> dict:
        if not isinstance(obj, dict):
            raise self.fail(path, f"expected a mapping, got {type(obj).__name__}: {obj!r}")
        allowed = tuple(required) + tuple(optional)
        unknown = [k for k in obj if k not in allowed]
        if unknown:
            raise self.fail(path, f"unknown key(s) {unknown!r}; allowed keys: {list(allowed)}")
        missing = [k for k in required if k not in obj]
        if missing:
            raise self.fail(path, f"missing key(s) {missing!r}; required keys: {list(required)}")
        return obj

    def string(self, v: Any, path: str) -> str:
        if type(v) is not str:
            raise self.fail(path, f"expected a string, got {type(v).__name__}: {v!r}")
        return v

    def choice(self, v: Any, path: str, allowed: Sequence[str]) -> str:
        s = self.string(v, path)
        if s not in allowed:
            raise self.fail(path, f"value {s!r} is not allowed; allowed values: {list(allowed)}")
        return s

    def integer(self, v: Any, path: str) -> int:
        if isinstance(v, bool) or type(v) is not int:
            raise self.fail(path, f"expected an integer, got {type(v).__name__}: {v!r}")
        return v

    def number(self, v: Any, path: str) -> float:
        if isinstance(v, bool) or type(v) not in (int, float):
            raise self.fail(path, f"expected a number, got {type(v).__name__}: {v!r}")
        f = float(v)
        if not math.isfinite(f):
            raise self.fail(path, f"expected a finite number, got {v!r}")
        return f

    def lst(self, v: Any, path: str, *, non_empty: bool = True) -> list:
        if not isinstance(v, list):
            raise self.fail(path, f"expected a list, got {type(v).__name__}: {v!r}")
        if non_empty and not v:
            raise self.fail(path, "expected a non-empty list, got []")
        return v

    def orb(self, v: Any, path: str) -> float:
        f = self.number(v, path)
        if not 0.0 < f <= MAX_RULE_ORB_DEG:
            raise self.fail(path, f"orb {v!r} out of range; must satisfy 0 < orb_deg <= {MAX_RULE_ORB_DEG}")
        return f


def _parse_event_spec(c: _Ctx, obj: Any, path: str, kinds: Sequence[str], subtype_required: bool) -> EventSpec:
    c.keys(obj, path, ("kind",), ("subtype",))
    kind = c.choice(obj["kind"], f"{path}.kind", sky.EVENT_KINDS)
    if kind not in kinds:
        raise c.fail(f"{path}.kind", f"kind {kind!r} is not allowed in this window shape; allowed: {list(kinds)}")
    if "subtype" not in obj:
        if subtype_required:
            raise c.fail(path, f"missing key ['subtype']; allowed subtypes of {kind!r}: {list(sky.SUBTYPES[kind])}")
        return EventSpec(kind, None)
    sub = c.string(obj["subtype"], f"{path}.subtype")
    if sub not in sky.SUBTYPES[kind]:
        raise c.fail(
            f"{path}.subtype",
            f"subtype {sub!r} is not allowed for kind {kind!r}; allowed values: {list(sky.SUBTYPES[kind])}",
        )
    return EventSpec(kind, sub)


def _parse_position(c: _Ctx, v: Any, path: str) -> str:
    s = c.string(v, path)
    if s == "FLAT":
        raise c.fail(path, "position 'FLAT' is not allowed: outside windows the position is already FLAT")
    if s not in WINDOW_POSITIONS:
        raise c.fail(path, f"value {s!r} is not allowed; allowed values: {list(WINDOW_POSITIONS)}")
    return s


def _parse_window(c: _Ctx, obj: Any, path: str, default_orb: float) -> Window:
    if not isinstance(obj, dict):
        raise c.fail(path, f"expected a mapping, got {type(obj).__name__}: {obj!r}")
    keys = frozenset(obj)
    if keys == _SHAPE_FROM_TO:
        start = _parse_event_spec(c, obj["from"], f"{path}.from", FROM_TO_KINDS, True)
        end = _parse_event_spec(c, obj["to"], f"{path}.to", FROM_TO_KINDS, True)
        if start.kind != end.kind:
            raise c.fail(f"{path}.to.kind", f"kind {end.kind!r} differs from from.kind {start.kind!r}; must be equal")
        if start.subtype == end.subtype:
            raise c.fail(f"{path}.to.subtype", f"subtype {end.subtype!r} equals from.subtype; must differ")
        return FromToWindow(start, end, _parse_position(c, obj["position"], f"{path}.position"))
    if keys == _SHAPE_AROUND:
        ev = _parse_event_spec(c, obj["around"], f"{path}.around", AROUND_KINDS, False)
        nums = {}
        for k in ("days_before", "days_after"):
            n = c.integer(obj[k], f"{path}.{k}")
            if not 0 <= n <= MAX_AROUND_DAYS:
                raise c.fail(f"{path}.{k}", f"value {n!r} out of range; allowed: 0..{MAX_AROUND_DAYS}")
            nums[k] = n
        if nums["days_before"] + nums["days_after"] < 1:
            raise c.fail(path, "days_before 0 and days_after 0: days_before + days_after must be >= 1")
        return AroundWindow(ev, nums["days_before"], nums["days_after"], _parse_position(c, obj["position"], f"{path}.position"))
    if keys == _SHAPE_ASPECT:
        wp = f"{path}.while_aspect"
        wa = c.keys(obj["while_aspect"], wp, ("bodies", "angles"), ("orb_deg",))
        bodies = c.lst(wa["bodies"], f"{wp}.bodies")
        if len(bodies) != 2:
            raise c.fail(f"{wp}.bodies", f"expected exactly two bodies, got {bodies!r}")
        names = [c.choice(b, f"{wp}.bodies[{i}]", sky.SUPPORTED_BODIES) for i, b in enumerate(bodies)]
        if names[0] == names[1]:
            raise c.fail(f"{wp}.bodies", f"the same body twice: {bodies!r}")
        angles_raw = c.lst(wa["angles"], f"{wp}.angles")
        allowed = tuple(sky.ASPECT_ANGLES.values())
        angles: list[float] = []
        for i, a in enumerate(angles_raw):
            f = c.number(a, f"{wp}.angles[{i}]")
            if f not in allowed:
                raise c.fail(f"{wp}.angles[{i}]", f"angle {a!r} is not allowed; allowed values: {list(allowed)}")
            if f in angles:
                raise c.fail(f"{wp}.angles[{i}]", f"duplicate angle {a!r} in {angles_raw!r}")
            angles.append(f)
        orb = c.orb(wa["orb_deg"], f"{wp}.orb_deg") if "orb_deg" in wa else default_orb
        return AspectWindow(
            tuple(sorted(names)), tuple(sorted(angles)), orb,  # type: ignore[arg-type]
            _parse_position(c, obj["position"], f"{path}.position"),
        )
    raise c.fail(path, f"keys {sorted(keys)} match no window shape; allowed shapes: {_SHAPES_TEXT}")


def parse_rule_file(text: str, *, source: str = "<string>") -> RuleSet:
    """Parse and strictly validate a Rule file's text (Req 2-4). No I/O."""
    raw = _load_yaml(text, source)
    c = _Ctx(source)
    c.keys(raw, "<top level>", _TOP_KEYS)

    version = c.integer(raw["version"], "version")
    if version != RULE_FILE_VERSION:
        raise c.fail("version", f"value {version!r} is not supported; allowed values: [{RULE_FILE_VERSION}]")
    pre = c.string(raw["preregistered_on"], "preregistered_on")
    try:
        if not _DATE_RE.fullmatch(pre):
            raise ValueError
        date.fromisoformat(pre)
    except ValueError:
        raise c.fail("preregistered_on", f"value {pre!r} is not a valid YYYY-MM-DD date") from None
    oracle = c.choice(raw["oracle"], "oracle", ORACLES)
    assets_raw = c.lst(raw["assets"], "assets")
    assets: list[str] = []
    for i, a in enumerate(assets_raw):
        s = c.choice(a, f"assets[{i}]", ASSETS)
        if s in assets:
            raise c.fail(f"assets[{i}]", f"duplicate asset {s!r} in {assets_raw!r}")
        assets.append(s)
    orb = c.orb(raw["orb_deg"], "orb_deg")

    ev = raw["evaluation"]
    sem = f"only these semantics are supported: {dict(EVALUATION)}"
    if not isinstance(ev, dict):
        raise c.fail("evaluation", f"expected a mapping, got {type(ev).__name__}: {ev!r}; {sem}")
    extra = [k for k in ev if k not in EVALUATION]
    if extra:
        raise c.fail("evaluation", f"unknown key(s) {extra!r}; {sem}")
    for k, want in EVALUATION.items():
        if k not in ev:
            raise c.fail("evaluation", f"missing key [{k!r}]; {sem}")
        if type(ev[k]) is not str or ev[k] != want:
            raise c.fail(f"evaluation.{k}", f"value {ev[k]!r} is not supported; {sem}")

    rules_raw = c.lst(raw["rules"], "rules")
    rules: list[Rule] = []
    seen: dict[str, int] = {}
    for ri, r in enumerate(rules_raw):
        rp = f"rules[{ri}]"
        c.keys(r, rp, _RULE_KEYS)
        rid = c.string(r["id"], f"{rp}.id")
        if not RULE_ID_RE.fullmatch(rid):
            raise c.fail(f"{rp}.id", f"id {rid!r} is not lowercase kebab-case (pattern {RULE_ID_RE.pattern})")
        if rid in seen:
            raise c.fail(f"{rp}.id", f"duplicate rule id {rid!r} at rules[{seen[rid]}] and rules[{ri}]")
        seen[rid] = ri
        claim = c.string(r["claim"], f"{rp}.claim")
        if not claim.strip():
            raise c.fail(f"{rp}.claim", f"claim {claim!r} is empty")
        wins_raw = c.lst(r["windows"], f"{rp}.windows")
        wins = tuple(_parse_window(c, w, f"{rp}.windows[{wi}]", orb) for wi, w in enumerate(wins_raw))
        rules.append(Rule(rid, claim, wins))

    return RuleSet(source, version, pre, oracle, tuple(assets), orb, tuple(rules))


# ---------------------------------------------------------------------------------------------
# Days and decision instants (Req 5)
# ---------------------------------------------------------------------------------------------


def _is_utc_tz(tz: Any) -> bool:
    if tz is None:
        return False
    if tz is _UTC:
        return True
    return str(tz) in ("UTC", "Etc/UTC", "utc")


def _validate_days(days: Any) -> pd.DatetimeIndex:
    """Non-empty UTC DatetimeIndex of consecutive Day starts; returned with ns unit."""
    if not isinstance(days, pd.DatetimeIndex):
        raise ValueError(f"days must be a pandas DatetimeIndex, got {type(days).__name__}: {days!r}")
    if len(days) == 0:
        raise ValueError("days must not be empty")
    if not _is_utc_tz(days.tz):
        raise ValueError(f"days must have the UTC timezone, got tz={days.tz!r} (first value {days[0]})")
    d = days.as_unit("ns")
    s = d.asi8
    off = np.nonzero(s % (DAY_SECONDS * _NS_PER_S) != 0)[0]
    if off.size:
        raise ValueError(f"days[{off[0]}]={d[off[0]]} is not 00:00:00 UTC (a Day start)")
    if s.size > 1:
        bad = np.nonzero(np.diff(s) != DAY_SECONDS * _NS_PER_S)[0]
        if bad.size:
            i = int(bad[0]) + 1
            raise ValueError(
                f"days[{i}]={d[i]} is not one Day after days[{i - 1}]={d[i - 1]} "
                "(Days must be consecutive and strictly increasing)"
            )
    return d


def _decision_instants(days: pd.DatetimeIndex) -> np.ndarray:
    """int64 seconds since the epoch of each Day's close (00:00 UTC of the next Day)."""
    return (days.as_unit("ns").asi8 // _NS_PER_S + DAY_SECONDS).astype(np.int64)


def _sec_to_dt(s: int) -> datetime:
    return datetime(1970, 1, 1, tzinfo=_UTC) + timedelta(seconds=int(s))


def _dt_to_sec(dt: datetime) -> int:
    return calendar.timegm(dt.utctimetuple())


def _fmt(s: int) -> str:
    return _sec_to_dt(s).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------------------------------------
# Pure evaluators (Req 6, 7, 9)
# ---------------------------------------------------------------------------------------------


def _from_to_state(
    F: np.ndarray, F_ids: Sequence[str], T: np.ndarray, T_ids: Sequence[str], tau: np.ndarray
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Return (active, from_reason, to_reason, to_time) at each instant.

    ``to_reason`` / ``to_time`` are the latest ``to`` event at or before the instant (None / _NO_TIME if none).
    """
    F = np.asarray(F, dtype=np.int64)
    T = np.asarray(T, dtype=np.int64)
    tau = np.asarray(tau, dtype=np.int64)
    i = np.searchsorted(F, tau, side="right") - 1
    j = np.searchsorted(T, tau, side="right") - 1
    none = (i < 0) & (j < 0)
    if np.any(none):
        k = int(np.nonzero(none)[0][0])
        raise RuleEvaluationError(f"no from or to event at or before instant {_fmt(tau[k])}")
    both = (i >= 0) & (j >= 0)
    fi = F[np.maximum(i, 0)] if F.size else np.zeros(tau.size, dtype=np.int64)
    tj = T[np.maximum(j, 0)] if T.size else np.zeros(tau.size, dtype=np.int64)
    eq = both & (fi == tj)
    if np.any(eq):
        k = int(np.nonzero(eq)[0][0])
        raise RuleEvaluationError(f"a from and a to event share ts {_fmt(fi[k])} (instant {_fmt(tau[k])})")
    active = (i >= 0) & ((j < 0) | (fi > tj))
    from_reason = np.empty(tau.size, dtype=object)
    to_reason = np.empty(tau.size, dtype=object)
    for n in range(tau.size):
        from_reason[n] = F_ids[i[n]] if active[n] else None
        to_reason[n] = T_ids[j[n]] if j[n] >= 0 else None
    to_time = np.where(j >= 0, tj, _NO_TIME).astype(np.int64)
    return active, from_reason, to_reason, to_time


def _flat_reasons(to_results: Sequence[tuple[np.ndarray, np.ndarray]]) -> np.ndarray:
    """Per instant, the id of the most recent ``to`` event over all From-to windows (Req 10.6)."""
    n = to_results[0][0].size
    out = np.empty(n, dtype=object)
    out[:] = None
    best = np.full(n, _NO_TIME, dtype=np.int64)
    for to_time, to_reason in to_results:
        for k in range(n):
            if to_reason[k] is not None and to_time[k] > best[k]:
                best[k] = to_time[k]
                out[k] = to_reason[k]
    return out


def _around_state(
    E: np.ndarray, E_ids: Sequence[str], before_s: int, after_s: int, tau: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """Active where some e satisfies e - before <= tau <= e + after; reason = latest such e."""
    E = np.asarray(E, dtype=np.int64)
    tau = np.asarray(tau, dtype=np.int64)
    lo = np.searchsorted(E, tau - after_s, side="left")
    hi = np.searchsorted(E, tau + before_s, side="right")
    active = hi > lo
    reason = np.empty(tau.size, dtype=object)
    for n in range(tau.size):
        reason[n] = E_ids[hi[n] - 1] if active[n] else None
    return active, reason


def _combine(
    windows_results: Sequence[tuple[np.ndarray, np.ndarray]],
    positions: Sequence[str],
    *,
    rule_id: str = "<rule>",
    days: pd.DatetimeIndex | None = None,
    flat_reasons: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Combine window (active, reason) arrays without priorities (Req 9, 10.1, 10.6)."""
    n = windows_results[0][0].size
    pos = np.full(n, "FLAT", dtype=object)
    reason = np.empty(n, dtype=object)
    reason[:] = None
    act = np.stack([np.asarray(a, dtype=bool) for a, _ in windows_results])
    for d in range(n):
        idx = np.nonzero(act[:, d])[0]
        if idx.size == 0:
            if flat_reasons is not None:
                reason[d] = flat_reasons[d]
            continue
        ps = {positions[w] for w in idx}
        if len(ps) > 1:
            day = str(days[d].date()) if days is not None else f"#{d}"
            raise RuleEvaluationError(
                f"rule {rule_id!r}: windows {[int(w) for w in idx]} with different positions "
                f"{sorted(ps)} are active together on Day {day}; no priority is applied"
            )
        pos[d] = positions[int(idx[0])]
        reason[d] = windows_results[int(idx[0])][1][d]
    return pos, reason


# ---------------------------------------------------------------------------------------------
# While-aspect (Req 8, 10.4, 10.5)
# ---------------------------------------------------------------------------------------------


def _aspect_activity(lon_a: np.ndarray, lon_b: np.ndarray, angles: Sequence[float], orb: float) -> np.ndarray:
    """In-orb flag per grid point, using the scalar ``sky.aspect_orb`` (inclusive ``<=``)."""
    out = np.zeros(len(lon_a), dtype=bool)
    for k in range(len(lon_a)):
        a, b = float(lon_a[k]), float(lon_b[k])
        out[k] = min(sky.aspect_orb(a, b, g) for g in angles) <= orb
    return out


def _runs(active: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Maximal True intervals as inclusive (starts, ends) index arrays."""
    a = np.asarray(active, dtype=bool).astype(np.int8)
    d = np.diff(np.concatenate(([0], a, [0])))
    starts = np.nonzero(d == 1)[0]
    ends = np.nonzero(d == -1)[0] - 1
    return starts.astype(np.int64), ends.astype(np.int64)


def _crossings_for(window: AspectWindow, events: Sequence[SkyEvent]) -> tuple[np.ndarray, tuple[str, ...]]:
    """Exact crossings of the window's pair whose subtype is one of its angles, sorted by time."""
    names = {_ANGLE_NAMES[g] for g in window.angles}
    cr = sorted(
        (_dt_to_sec(e.ts_utc), e.event_id)
        for e in events
        if e.kind == _KIND_ASPECT and e.bodies == window.bodies and e.subtype in names
    )
    return np.array([t for t, _ in cr], dtype=np.int64), tuple(i for _, i in cr)


def _synthetic_id(bodies: tuple[str, str], angles: Sequence[float], lon_a: float, lon_b: float, tau_s: int) -> str:
    orbs = [(sky.aspect_orb(lon_a, lon_b, g), g) for g in sorted(angles)]
    best = min(orbs, key=lambda t: (t[0], t[1]))[1]
    stamp = _sec_to_dt(tau_s).strftime("%Y%m%dT%H%M%SZ")
    return f"{SYNTHETIC_WINDOW_PREFIX}:{_ANGLE_NAMES[best]}:{bodies[0]}+{bodies[1]}:{stamp}"


def _aspect_reasons(
    run_start_s: int,
    run_end_s: int,
    crossings: np.ndarray,
    crossing_ids: Sequence[str],
    synthetic: str,
) -> str:
    """Earliest crossing with run_start - 1 d < ts < run_end + 1 d, else the synthetic id."""
    c = np.asarray(crossings, dtype=np.int64)
    i = int(np.searchsorted(c, run_start_s - DAY_SECONDS, side="right"))
    if i < c.size and c[i] < run_end_s + DAY_SECONDS:
        return crossing_ids[i]
    return synthetic


def _activity_span(
    lon_a: np.ndarray, lon_b: np.ndarray, angles: Sequence[float], orb: float, k_lo: int, k_hi: int
) -> tuple[int, np.ndarray]:
    """Activity on [k_lo, k_hi], extended outward until an inactive point or the grid edge.

    Activity is pointwise in k, so the result does not depend on how far the extension went.
    Returns (offset, act) with act[i] the activity at grid index offset + i.
    """
    n = len(lon_a)
    lo, hi = k_lo, k_hi
    act = _aspect_activity(lon_a[lo : hi + 1], lon_b[lo : hi + 1], angles, orb)
    step = 32
    while act[0] and lo > 0:
        new_lo = max(0, lo - step)
        act = np.concatenate((_aspect_activity(lon_a[new_lo:lo], lon_b[new_lo:lo], angles, orb), act))
        lo = new_lo
        step *= 2
    step = 32
    while act[-1] and hi < n - 1:
        new_hi = min(n - 1, hi + step)
        act = np.concatenate((act, _aspect_activity(lon_a[hi + 1 : new_hi + 1], lon_b[hi + 1 : new_hi + 1], angles, orb)))
        hi = new_hi
        step *= 2
    return lo, act


def _aspect_state(
    window: AspectWindow,
    lon_a: np.ndarray,
    lon_b: np.ndarray,
    grid_start_s: int,
    tau: np.ndarray,
    crossings: np.ndarray,
    crossing_ids: Sequence[str],
    *,
    rule_id: str = "<rule>",
    span: tuple[int, int] | None = None,
) -> tuple[np.ndarray, np.ndarray]:
    """While-aspect (active, reason) at each requested instant, on a daily longitude grid."""
    n = len(lon_a)
    k = (np.asarray(tau, dtype=np.int64) - grid_start_s) // DAY_SECONDS
    if np.any((np.asarray(tau) - grid_start_s) % DAY_SECONDS != 0):
        raise RuleEvaluationError(f"rule {rule_id!r}: instants are not on the daily longitude grid")
    grid_txt = f"[{_fmt(grid_start_s)}, {_fmt(grid_start_s + (n - 1) * DAY_SECONDS)}]"
    if k[0] < 0 or k[-1] > n - 1:
        raise RuleEvaluationError(
            f"rule {rule_id!r}: needed instants [{_fmt(tau[0])}, {_fmt(tau[-1])}] lie outside the "
            f"longitude grid {grid_txt}"
        )
    off, act = _activity_span(lon_a, lon_b, window.angles, window.orb_deg, int(k[0]), int(k[-1]))
    starts, ends = _runs(act)
    starts = starts + off
    ends = ends + off
    active = np.zeros(k.size, dtype=bool)
    reason = np.empty(k.size, dtype=object)
    reason[:] = None
    for s, e in zip(starts, ends):
        sel = (k >= s) & (k <= e)
        if not np.any(sel):
            continue
        rs, re_ = grid_start_s + int(s) * DAY_SECONDS, grid_start_s + int(e) * DAY_SECONDS
        if s == 0 or e == n - 1:
            raise RuleEvaluationError(
                f"rule {rule_id!r}: aspect Run [{_fmt(rs)}, {_fmt(re_)}] reaches the longitude grid edge "
                f"{grid_txt}; its full extent is unknown"
            )
        if span is not None and not (span[0] <= rs - DAY_SECONDS and re_ + DAY_SECONDS <= span[1]):
            raise RuleEvaluationError(
                f"rule {rule_id!r}: needed interval [{_fmt(rs - DAY_SECONDS)}, {_fmt(re_ + DAY_SECONDS)}] "
                f"(aspect Run plus one Day) lies outside the Sky context span [{_fmt(span[0])}, {_fmt(span[1])})"
            )
        synth = _synthetic_id(window.bodies, window.angles, float(lon_a[s]), float(lon_b[s]), rs)
        rid = _aspect_reasons(rs, re_, crossings, crossing_ids, synth)
        active[sel] = True
        reason[sel] = rid
    return active, reason


# ---------------------------------------------------------------------------------------------
# Sky context (Req 12)
# ---------------------------------------------------------------------------------------------


def _ro(a: np.ndarray) -> np.ndarray:
    a = np.array(a, copy=True)
    a.flags.writeable = False
    return a


def _index_events(events: Sequence[SkyEvent]) -> Mapping[tuple[str, str], tuple[np.ndarray, tuple[str, ...]]]:
    groups: dict[tuple[str, str], list[tuple[int, str]]] = {}
    for e in events:
        groups.setdefault((e.kind, e.subtype), []).append((_dt_to_sec(e.ts_utc), e.event_id))
    out = {}
    for key, items in groups.items():
        items.sort()
        out[key] = (_ro(np.array([t for t, _ in items], dtype=np.int64)), tuple(i for _, i in items))
    return MappingProxyType(out)


def _rule_pairs(rules: Sequence[Rule]) -> tuple[tuple[str, str], ...]:
    pairs: list[tuple[str, str]] = []
    for r in rules:
        for w in r.windows:
            if isinstance(w, AspectWindow) and w.bodies not in pairs:
                pairs.append(w.bodies)
    return tuple(pairs)


def _year_midnights(year: int) -> list[datetime]:
    n = 366 if calendar.isleap(year) else 365
    start = datetime(year, 1, 1, tzinfo=_UTC)
    return [start + timedelta(days=i) for i in range(n)]


def build_sky_context(
    ephemeris: SpiceKernel,
    days: pd.DatetimeIndex,
    rules: Sequence[Rule],
    *,
    orb: float = sky.DEFAULT_ORB_DEG,
) -> SkyContext:
    """One ``sky.detect`` over the Days plus SKY_MARGIN_DAYS each side, and year-block longitudes."""
    d = _validate_days(days)
    tau = _decision_instants(d)
    span_start = int(tau[0]) - SKY_MARGIN_DAYS * DAY_SECONDS
    span_end = int(tau[-1]) + SKY_MARGIN_DAYS * DAY_SECONDS
    rules = tuple(rules)
    for r in rules:
        if not isinstance(r, Rule):
            raise TypeError(f"rules must hold Rule objects, got {type(r).__name__}")
    pairs = _rule_pairs(rules)
    events = tuple(sky.detect(ephemeris, _sec_to_dt(span_start), _sec_to_dt(span_end), pairs=pairs, orb=orb))
    y0 = _sec_to_dt(span_start).year
    y1 = _sec_to_dt(span_end - 1).year
    bodies = sorted({b for p in pairs for b in p})
    lons: dict[str, np.ndarray] = {}
    for body in bodies:
        blocks = [sky.ecliptic_longitudes(ephemeris, body, _year_midnights(y)) for y in range(y0, y1 + 1)]
        lons[body] = _ro(np.concatenate(blocks))
    return SkyContext(
        ephemeris=ephemeris,
        span_start_s=span_start,
        span_end_s=span_end,
        pairs=pairs,
        orb=float(orb),
        events=events,
        event_index=_index_events(events),
        grid_start_s=_dt_to_sec(datetime(y0, 1, 1, tzinfo=_UTC)),
        lons=MappingProxyType(lons),
    )


# ---------------------------------------------------------------------------------------------
# positions (Req 5-12)
# ---------------------------------------------------------------------------------------------

_EMPTY = (np.zeros(0, dtype=np.int64), ())


def _select(ctx: SkyContext, spec: EventSpec) -> tuple[np.ndarray, tuple[str, ...]]:
    if spec.subtype is not None:
        return ctx.event_index.get((spec.kind, spec.subtype), _EMPTY)
    times: list[int] = []
    ids: list[str] = []
    for sub in sky.SUBTYPES[spec.kind]:
        t, i = ctx.event_index.get((spec.kind, sub), _EMPTY)
        times.extend(int(x) for x in t)
        ids.extend(i)
    order = sorted(range(len(times)), key=lambda n: (times[n], ids[n]))
    return np.array([times[n] for n in order], dtype=np.int64), tuple(ids[n] for n in order)


def _need(rule: Rule, ctx: SkyContext, lo: int, hi_inclusive: int, what: str) -> None:
    if lo < ctx.span_start_s or hi_inclusive >= ctx.span_end_s:
        raise RuleEvaluationError(
            f"rule {rule.id!r}: {what} needs [{_fmt(lo)}, {_fmt(hi_inclusive)}], outside the Sky context "
            f"span [{_fmt(ctx.span_start_s)}, {_fmt(ctx.span_end_s)})"
        )


def _forward_arc(x: float, a: float, b: float, m: float) -> bool:
    return (x - a) % m < (b - a) % m


def _instant_state(ctx: SkyContext, w: FromToWindow, tau_s: int) -> bool:
    t = _sec_to_dt(tau_s)
    kind = w.start.kind
    if kind == "moon_phase":
        x = sky.moon_phase_angle(ctx.ephemeris, t)
        return _forward_arc(x, sky.MOON_PHASES[w.start.subtype], sky.MOON_PHASES[w.end.subtype], 360.0)
    if kind == "mercury_retrograde":
        retro = sky.is_retrograde(ctx.ephemeris, t)
        return retro if w.start.subtype == "start" else not retro
    lam = sky.ecliptic_longitude(ctx.ephemeris, _SIGN_BODY[kind], t)
    s = min(int(lam // 30.0), 11)
    return _forward_arc(s, sky.SIGNS.index(w.start.subtype), sky.SIGNS.index(w.end.subtype), 12)


def _crosscheck(rule: Rule, wi: int, ctx: SkyContext, w: FromToWindow, F, T, tau, active) -> None:
    ev = np.concatenate((np.asarray(F, dtype=np.int64), np.asarray(T, dtype=np.int64)))
    ev.sort()
    for n, t in enumerate(tau):
        t = int(t)
        j = int(np.searchsorted(ev, t))
        near = []
        if j < ev.size:
            near.append(abs(int(ev[j]) - t))
        if j > 0:
            near.append(abs(int(ev[j - 1]) - t))
        if near and min(near) <= CROSSCHECK_GUARD_SECONDS:
            continue
        inst = _instant_state(ctx, w, t)
        if inst != bool(active[n]):
            raise RuntimeError(
                f"rule {rule.id!r} window {wi}: event-derived state {bool(active[n])} disagrees with the "
                f"instant function state {inst} at {_fmt(t)}"
            )
        return


def positions(rule: Rule, days: pd.DatetimeIndex, sky: SkyContext) -> Signal:  # noqa: A002 - spec name
    """Daily target positions of one Rule, decided at each Day's close (Req 5-11)."""
    ctx = sky
    if not isinstance(rule, Rule):
        raise TypeError(f"rule must be a Rule, got {type(rule).__name__}")
    if not isinstance(ctx, SkyContext):
        raise TypeError(f"sky must be a SkyContext, got {type(ctx).__name__}")
    d = _validate_days(days)
    tau = _decision_instants(d)
    t0, tn = int(tau[0]), int(tau[-1])

    # Coverage of needs (Req 12.5).
    for w in rule.windows:
        if isinstance(w, FromToWindow):
            _need(rule, ctx, t0 - FROM_TO_LOOKBACK_DAYS * DAY_SECONDS, tn, "a From-to window")
        elif isinstance(w, AroundWindow):
            _need(rule, ctx, t0 - w.days_after * DAY_SECONDS, tn + w.days_before * DAY_SECONDS, "an Around window")
        else:
            if w.bodies not in ctx.pairs:
                raise RuleEvaluationError(
                    f"rule {rule.id!r}: pair {w.bodies} is not among the Sky context pairs {ctx.pairs}"
                )
            _need(rule, ctx, t0, tn, "a While-aspect window")

    results: list[tuple[np.ndarray, np.ndarray]] = []
    to_results: list[tuple[np.ndarray, np.ndarray]] = []
    for wi, w in enumerate(rule.windows):
        if isinstance(w, FromToWindow):
            F, F_ids = _select(ctx, w.start)
            T, T_ids = _select(ctx, w.end)
            try:
                active, reason, to_reason, to_time = _from_to_state(F, F_ids, T, T_ids, tau)
            except RuleEvaluationError as exc:
                raise RuleEvaluationError(
                    f"rule {rule.id!r} window {wi}: {exc}; Sky context span "
                    f"[{_fmt(ctx.span_start_s)}, {_fmt(ctx.span_end_s)})"
                ) from None
            _crosscheck(rule, wi, ctx, w, F, T, tau, active)
            to_results.append((to_time, to_reason))
        elif isinstance(w, AroundWindow):
            E, E_ids = _select(ctx, w.event)
            active, reason = _around_state(E, E_ids, w.days_before * DAY_SECONDS, w.days_after * DAY_SECONDS, tau)
        else:
            C, C_ids = _crossings_for(w, ctx.events)
            active, reason = _aspect_state(
                w, ctx.lons[w.bodies[0]], ctx.lons[w.bodies[1]], ctx.grid_start_s, tau, C, C_ids,
                rule_id=rule.id, span=(ctx.span_start_s, ctx.span_end_s),
            )
        results.append((active, reason))

    all_from_to = all(isinstance(w, FromToWindow) for w in rule.windows)
    flat_reasons = _flat_reasons(to_results) if all_from_to else None
    pos, reason = _combine(
        results, [w.position for w in rule.windows], rule_id=rule.id, days=d, flat_reasons=flat_reasons
    )
    frame = pd.DataFrame(
        {
            "position": pd.Series(list(pos), index=d, dtype=object),
            "rule_id": pd.Series([rule.id] * len(d), index=d, dtype=object),
            "reason_event_id": pd.Series(list(reason), index=d, dtype=object),
        },
        index=d,
    )
    frame.index.name = "ts_utc"
    return Signal(rule.id, frame)
