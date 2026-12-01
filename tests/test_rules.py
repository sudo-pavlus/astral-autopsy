"""Tests for astral_autopsy.rules. Astronomy-derived positions only.

No market data is loaded anywhere in this file, and no position is requested for a Day on or after
2024-01-01 (every Day index comes from ``dev_days``). Sky-context margins and the reference scans
reach into 2024-2025 for astronomy only.
"""

from __future__ import annotations

import ast
import copy
import dataclasses
import hashlib
import math
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
import yaml
from hypothesis import assume, given, settings
from hypothesis import strategies as st

import rules_synth as synth
from astral_autopsy import rules, sky
from astral_autopsy.rules import (
    AroundWindow,
    AspectWindow,
    EventSpec,
    FromToWindow,
    Rule,
    RuleEvaluationError,
    RuleFileError,
    RuleSet,
    Signal,
)

UTC = timezone.utc
ROOT = Path(__file__).resolve().parents[1]
RULE_FILE = ROOT / "rules" / "astrologer.yaml"
# sha256 of the committed pre-registration blob (working copy verified equal to HEAD before pinning).
ASTROLOGER_SHA256 = "fb3649e65eb4ac49f0fd9598dc305e392cf7c394332519807209116655afb10a"

DEV_FIRST = pd.Timestamp("2020-01-01", tz="UTC")
DEV_LAST = pd.Timestamp("2023-12-31", tz="UTC")
DEV_N = 1461
TEST_PERIOD_START = pd.Timestamp("2024-01-01", tz="UTC")

EPH = settings(max_examples=20, deadline=None)
MAX_EPH_DAYS = 90

LUNAR = "lunar-new-long-full-short"
MERCURY = "mercury-retrograde-short"
ECLIPSE = "lunar-eclipse-bearish-window"
VENUS_JUPITER = "venus-jupiter-benefic-long"
MARS_SATURN = "mars-saturn-hard-aspect-short"
RULE_IDS = (LUNAR, MERCURY, ECLIPSE, VENUS_JUPITER, MARS_SATURN)


# =============================================================================================
# Day helpers: the only place a Day index is built (task 10.4)
# =============================================================================================


def dev_days(start: str | pd.Timestamp, end: str | pd.Timestamp) -> pd.DatetimeIndex:
    """Consecutive UTC Days start..end inclusive; refuses anything outside the Development period."""
    s = pd.Timestamp(start, tz="UTC") if pd.Timestamp(start).tzinfo is None else pd.Timestamp(start)
    e = pd.Timestamp(end, tz="UTC") if pd.Timestamp(end).tzinfo is None else pd.Timestamp(end)
    if e >= TEST_PERIOD_START or s >= TEST_PERIOD_START:
        raise ValueError(f"Test-period Day requested ({s.date()}..{e.date()}); tests use 2020-2023 only")
    if s < DEV_FIRST:
        raise ValueError(f"Day {s.date()} is before the Development period")
    if e < s:
        raise ValueError("end before start")
    return pd.date_range(s, e, freq="D").as_unit("ns")


def dev_slice(i: int, n: int) -> pd.DatetimeIndex:
    """n Days starting i Days after 2020-01-01."""
    return dev_days(DEV_FIRST + pd.Timedelta(days=i), DEV_FIRST + pd.Timedelta(days=i + n - 1))


def _sec(ts: pd.Timestamp | datetime) -> int:
    return int(pd.Timestamp(ts).value // 10**9)


def _tau(days: pd.DatetimeIndex) -> np.ndarray:
    return days.asi8 // 10**9 + 86_400


# =============================================================================================
# Fixtures
# =============================================================================================


@pytest.fixture(scope="session")
def rule_text() -> str:
    return RULE_FILE.read_text()


@pytest.fixture(scope="session")
def ruleset(rule_text: str) -> RuleSet:
    return rules.parse_rule_file(rule_text, source="rules/astrologer.yaml")


@pytest.fixture(scope="session")
def dev_context(ephemeris, ruleset: RuleSet) -> SimpleNamespace:
    days = dev_days(DEV_FIRST, DEV_LAST)
    t = time.perf_counter()
    ctx = rules.build_sky_context(ephemeris, days, ruleset.rules)
    build_s = time.perf_counter() - t
    return SimpleNamespace(ctx=ctx, days=days, rules=ruleset, build_s=build_s)


@pytest.fixture(scope="session")
def dev_signals(dev_context) -> dict[str, Signal]:
    return {r.id: rules.positions(r, dev_context.days, dev_context.ctx) for r in dev_context.rules.rules}


@pytest.fixture(scope="session")
def small_context(ephemeris, ruleset: RuleSet) -> SimpleNamespace:
    days = dev_days("2021-03-01", "2021-05-29")  # 90 Days
    ctx = rules.build_sky_context(ephemeris, days, ruleset.rules)
    return SimpleNamespace(ctx=ctx, days=days)


def _runs_of(mask: np.ndarray) -> list[tuple[int, int]]:
    return synth.ref_runs(list(mask))


# =============================================================================================
# Task 1: types, constants and Signal
# =============================================================================================


def test_constants_exposed() -> None:
    assert rules.POSITIONS == ("LONG", "FLAT", "SHORT")
    assert rules.WINDOW_POSITIONS == ("LONG", "SHORT")
    assert rules.ASSETS == ("BTCUSDT", "ETHUSDT")
    assert rules.ORACLES == ("astrologer", "machine", "chance")
    assert rules.RULE_FILE_VERSION == 1
    assert dict(rules.EVALUATION) == {
        "decision_time": "day_close_utc", "fill": "next_day_open", "outside_windows": "FLAT",
    }
    with pytest.raises(TypeError):
        rules.EVALUATION["fill"] = "x"  # type: ignore[index]
    assert rules.FROM_TO_KINDS == ("moon_phase", "mercury_retrograde", "sun_ingress", "moon_sign_ingress")
    assert rules.AROUND_KINDS == (
        "lunar_eclipse", "moon_phase", "mercury_retrograde", "sun_ingress", "moon_sign_ingress",
    )
    assert rules.FROM_TO_LOOKBACK_DAYS == 400 and rules.SKY_MARGIN_DAYS == 400
    assert rules.MAX_AROUND_DAYS == 30 and rules.MAX_RULE_ORB_DEG == 10.0
    assert rules.CROSSCHECK_GUARD_SECONDS == 600 and rules.SYNTHETIC_WINDOW_PREFIX == "aspect_window"
    assert issubclass(RuleFileError, ValueError) and issubclass(RuleEvaluationError, ValueError)
    for name in ("parse_rule_file", "build_sky_context", "positions"):
        fn = getattr(rules, name)
        assert callable(fn) and fn.__annotations__.get("return")


def test_dataclasses_frozen() -> None:
    spec = EventSpec("moon_phase", "full")
    ft = FromToWindow(spec, EventSpec("moon_phase", "new"), "LONG")
    ar = AroundWindow(EventSpec("lunar_eclipse", None), 3, 3, "SHORT")
    asp = AspectWindow(("jupiter", "venus"), (0.0,), 3.0, "LONG")
    rule = Rule("a", "c", (ft,))
    rs = RuleSet("s", 1, "2026-12-01", "astrologer", ("BTCUSDT",), 3.0, (rule,))
    for obj, field in ((spec, "kind"), (ft, "position"), (ar, "days_before"), (asp, "orb_deg"),
                       (rule, "id"), (rs, "orb_deg")):
        with pytest.raises(dataclasses.FrozenInstanceError):
            setattr(obj, field, None)
    assert rs.get("a") is rule
    with pytest.raises(KeyError, match="'zz'.*known ids.*'a'"):
        rs.get("zz")
    for cls in (rules.SkyContext, Signal):
        assert dataclasses.is_dataclass(cls) and cls.__dataclass_params__.frozen


def test_declared_positions() -> None:
    long = FromToWindow(EventSpec("moon_phase", "new"), EventSpec("moon_phase", "full"), "LONG")
    short = AroundWindow(EventSpec("lunar_eclipse", None), 1, 1, "SHORT")
    assert Rule("a", "c", (long,)).declared_positions == frozenset({"LONG", "FLAT"})
    assert Rule("a", "c", (short,)).declared_positions == frozenset({"SHORT", "FLAT"})
    assert Rule("a", "c", (long, short)).declared_positions == frozenset(rules.POSITIONS)


def _frame(n: int = 3, **over) -> pd.DataFrame:
    days = over.pop("days", None)
    if days is None:
        days = dev_days("2020-01-01", DEV_FIRST + pd.Timedelta(days=n - 1))
    days = days.rename("ts_utc")
    data = {
        "position": pd.Series(over.pop("position", ["LONG", "FLAT", "SHORT"][:n]), index=days, dtype=object),
        "rule_id": pd.Series(over.pop("rule_id", ["r"] * n), index=days, dtype=object),
        "reason_event_id": pd.Series(over.pop("reason", ["x", None, "y"][:n]), index=days, dtype=object),
    }
    return pd.DataFrame(data, index=days)


def test_signal_accepts_valid_frame() -> None:
    f = _frame()
    sig = Signal("r", f)
    assert list(sig.frame.columns) == ["position", "rule_id", "reason_event_id"]
    assert str(sig.frame.index.dtype) == "datetime64[ns, UTC]" and sig.frame.index.name == "ts_utc"


def test_signal_rejects_bad_frames() -> None:
    f = _frame()
    cases = {
        "column order": f[["rule_id", "position", "reason_event_id"]],
        "extra column": f.assign(strength=pd.Series([1, 1, 1], index=f.index, dtype=object)),
        "lowercase": _frame(position=["long", "FLAT", "SHORT"]),
        "nan reason": _frame(reason=["x", float("nan"), "y"]),
        "two rule ids": _frame(rule_id=["r", "r", "q"]),
        "naive index": f.set_axis(f.index.tz_localize(None).rename("ts_utc")),
        "gap": _frame(days=pd.DatetimeIndex(
            [DEV_FIRST, DEV_FIRST + pd.Timedelta(days=1), DEV_FIRST + pd.Timedelta(days=3)])),
        "non-midnight": f.set_axis((f.index + pd.Timedelta(hours=12)).rename("ts_utc")),
        "index name": f.set_axis(f.index.rename("day")),
        "str dtype": f.assign(position=f["position"].astype("string")),
    }
    for name, bad in cases.items():
        with pytest.raises(ValueError):
            Signal("r", bad)
        assert name  # documents the case
    with pytest.raises(ValueError):
        Signal("", _frame(rule_id=["", "", ""]))


def test_to_positions_frame_is_a_copy() -> None:
    f = _frame()
    sig = Signal("r", f)
    f.iloc[0, 0] = "SHORT"  # the caller's frame does not alias the Signal's
    assert sig.frame.iloc[0, 0] == "LONG"
    out = sig.to_positions_frame()
    pd.testing.assert_frame_equal(out, sig.frame)
    out.iloc[0, 0] = "FLAT"
    assert sig.frame.iloc[0, 0] == "LONG"


# =============================================================================================
# Task 2: strict YAML loader
# =============================================================================================


def _bad(text: str, *needles: str, source: str = "<test>") -> RuleFileError:
    with pytest.raises(RuleFileError) as info:
        rules.parse_rule_file(text, source=source)
    msg = str(info.value)
    assert source in msg, msg
    for n in needles:
        assert n in msg, (n, msg)
    return info.value


def test_duplicate_key_rejected(rule_text: str) -> None:
    top = rule_text.replace("oracle: astrologer\n", "oracle: astrologer\noracle: astrologer\n")
    _bad(top, "duplicate key 'oracle'", "line 12", "line 13")
    in_rule = rule_text.replace(
        "  - id: mercury-retrograde-short\n", "  - id: mercury-retrograde-short\n    id: mercury-retrograde-short\n"
    )
    e = _bad(in_rule, "duplicate key 'id'")
    assert str(e).count("line ") == 2
    in_aspect = rule_text.replace(
        "          angles: [0, 60, 120]\n", "          angles: [0, 60, 120]\n          angles: [0, 60]\n"
    )
    e = _bad(in_aspect, "duplicate key 'angles'")
    lines = [int(x.split()[0].rstrip(",")) for x in str(e).split("line ")[1:]]
    assert len(lines) == 2 and lines[1] == lines[0] - 1


def test_non_string_key_rejected(rule_text: str) -> None:
    _bad(rule_text + "1: x\n", "mapping key 1", "not a string", "line")
    _bad(rule_text + "true: x\n", "mapping key True", "not a string")


def test_empty_document_rejected() -> None:
    _bad("", "empty")
    _bad("# only a comment\n", "empty")


def test_multiple_documents_rejected(rule_text: str) -> None:
    _bad(rule_text + "\n---\nversion: 1\n", "one YAML document", "2")


def test_top_level_not_mapping_rejected() -> None:
    _bad("- a\n- b\n", "top level must be a mapping", "list")
    _bad("just a string\n", "top level must be a mapping", "str")


def test_syntax_error_has_line_and_column() -> None:
    _bad("version: 1\nassets: [BTCUSDT\noracle: x\n", "YAML error", "line ", "column ")


def test_no_python_object_construction() -> None:
    _bad("version: !!python/object/apply:os.system ['true']\n", "YAML error")
    _bad("version: !!python/object:builtins.dict {}\n", "YAML error")


# =============================================================================================
# Task 3: schema validation and the frozen file
# =============================================================================================


def test_parse_astrologer_yaml_exactly(ruleset: RuleSet) -> None:
    rs = ruleset
    assert (rs.source, rs.version, rs.preregistered_on, rs.oracle, rs.assets, rs.orb_deg) == (
        "rules/astrologer.yaml", 1, "2026-12-01", "astrologer", ("BTCUSDT", "ETHUSDT"), 3.0,
    )
    mp = lambda s: EventSpec("moon_phase", s)  # noqa: E731
    expected = (
        (LUNAR, (FromToWindow(mp("last_quarter"), mp("first_quarter"), "LONG"),
                 FromToWindow(mp("first_quarter"), mp("last_quarter"), "SHORT"))),
        (MERCURY, (FromToWindow(EventSpec("mercury_retrograde", "start"),
                                EventSpec("mercury_retrograde", "end"), "SHORT"),)),
        (ECLIPSE, (AroundWindow(EventSpec("lunar_eclipse", None), 3, 3, "SHORT"),)),
        (VENUS_JUPITER, (AspectWindow(("jupiter", "venus"), (0.0, 60.0, 120.0), 3.0, "LONG"),)),
        (MARS_SATURN, (AspectWindow(("mars", "saturn"), (0.0, 90.0, 180.0), 3.0, "SHORT"),)),
    )
    assert tuple(r.id for r in rs.rules) == RULE_IDS
    for rule, (rid, windows) in zip(rs.rules, expected):
        assert rule.id == rid
        assert rule.windows == windows
        assert isinstance(rule.claim, str) and rule.claim.strip()
        for w in rule.windows:
            if isinstance(w, AspectWindow):
                assert all(type(a) is float for a in w.angles) and type(w.orb_deg) is float
    assert rs.get(MERCURY).claim == "Returns are lower while Mercury is retrograde."


def test_astrologer_yaml_unchanged() -> None:
    assert hashlib.sha256(RULE_FILE.read_bytes()).hexdigest() == ASTROLOGER_SHA256


def _load(rule_text: str) -> dict:
    return yaml.safe_load(rule_text)


def _dump(m: dict) -> str:
    return yaml.safe_dump(m, sort_keys=False)


def _mut(rule_text: str, fn) -> str:
    m = _load(rule_text)
    fn(m)
    return _dump(m)


def test_schema_errors_top_level(rule_text: str) -> None:
    _bad(_mut(rule_text, lambda m: m.update(extra=1)), "<top level>", "'extra'")
    _bad(_mut(rule_text, lambda m: m.pop("orb_deg")), "<top level>", "'orb_deg'", "missing")
    _bad(_mut(rule_text, lambda m: m.update(version=2)), "version", "2", "[1]")
    _bad(rule_text.replace('preregistered_on: "2026-12-01"', "preregistered_on: 2026-12-01"),
         "preregistered_on", "date", "2026, 12, 1")
    _bad(_mut(rule_text, lambda m: m.update(preregistered_on="2026-02-30")), "preregistered_on", "2026-02-30")
    _bad(_mut(rule_text, lambda m: m.update(oracle="wizard")), "oracle", "'wizard'", "astrologer")
    _bad(_mut(rule_text, lambda m: m.update(assets=[])), "assets", "[]")
    _bad(_mut(rule_text, lambda m: m.update(assets=["BTCUSDT", "BTCUSDT"])), "assets[1]", "'BTCUSDT'", "duplicate")
    _bad(_mut(rule_text, lambda m: m.update(assets=["DOGEUSDT"])), "assets[0]", "'DOGEUSDT'", "ETHUSDT")


def test_schema_errors_evaluation(rule_text: str) -> None:
    for key, value in (("decision_time", "day_open_utc"), ("fill", "same_day_close"), ("outside_windows", "SHORT")):
        def f(m, key=key, value=value):
            m["evaluation"][key] = value
        _bad(_mut(rule_text, f), f"evaluation.{key}", repr(value), "only these semantics are supported")
    _bad(_mut(rule_text, lambda m: m["evaluation"].update(extra="x")), "evaluation", "'extra'",
         "only these semantics")
    _bad(_mut(rule_text, lambda m: m["evaluation"].pop("fill")), "evaluation", "'fill'", "only these semantics")


def test_schema_errors_orb(rule_text: str) -> None:
    for v, shown in ((0, "0"), (10.5, "10.5"), (-1.0, "-1.0")):
        _bad(_mut(rule_text, lambda m, v=v: m.update(orb_deg=v)), "orb_deg", shown)
    _bad(rule_text.replace("orb_deg: 3.0\n\n#", "orb_deg: .nan\n\n#"), "orb_deg", "nan", "finite")
    _bad(rule_text.replace("orb_deg: 3.0\n\n#", "orb_deg: true\n\n#"), "orb_deg", "True", "bool")
    assert rules.parse_rule_file(_mut(rule_text, lambda m: m.update(orb_deg=10))).orb_deg == 10.0


def _rule_mut(rule_text: str, i: int, fn) -> str:
    def g(m):
        fn(m["rules"][i])
    return _mut(rule_text, g)


def test_schema_errors_rules_and_ids(rule_text: str) -> None:
    _bad(_mut(rule_text, lambda m: m.update(rules=[])), "rules", "[]")
    for bad_id in ("Mercury-Short", "-a", "a--b", "a_b", ""):
        _bad(_rule_mut(rule_text, 1, lambda r, b=bad_id: r.update(id=b)), "rules[1].id", repr(bad_id))
    _bad(_rule_mut(rule_text, 2, lambda r: r.update(id=LUNAR)), f"'{LUNAR}'", "rules[0]", "rules[2]")
    _bad(_rule_mut(rule_text, 0, lambda r: r.update(claim="   ")), "rules[0].claim", "'   '")
    _bad(_rule_mut(rule_text, 0, lambda r: r.update(windows=[])), "rules[0].windows", "[]")
    _bad(_rule_mut(rule_text, 0, lambda r: r.update(note="x")), "rules[0]", "'note'")
    _bad(_rule_mut(rule_text, 0, lambda r: r.pop("claim")), "rules[0]", "'claim'")


def _win_mut(rule_text: str, i: int, fn) -> str:
    return _rule_mut(rule_text, i, lambda r: fn(r["windows"][0]))


def test_schema_errors_window_shape_and_position(rule_text: str) -> None:
    _bad(_win_mut(rule_text, 1, lambda w: w.update(days_before=3)), "rules[1].windows[0]", "days_before",
         "allowed shapes")
    _bad(_win_mut(rule_text, 2, lambda w: w.pop("days_after")), "rules[2].windows[0]", "allowed shapes")
    _bad(_win_mut(rule_text, 1, lambda w: w.update(position="FLAT")), "rules[1].windows[0].position", "'FLAT'",
         "already FLAT")
    _bad(_win_mut(rule_text, 1, lambda w: w.update(position="long")), "rules[1].windows[0].position", "'long'",
         "LONG")
    yes = rule_text.replace("        position: SHORT\n\n  - id: lunar-eclipse", "        position: yes\n\n  - id: lunar-eclipse")
    assert yes != rule_text
    _bad(yes, "rules[1].windows[0].position", "True", "bool")


def test_schema_errors_event_specs(rule_text: str) -> None:
    _bad(_win_mut(rule_text, 1, lambda w: w["from"].update(kind="solar_eclipse")),
         "rules[1].windows[0].from.kind", "'solar_eclipse'", "lunar_eclipse")
    _bad(_win_mut(rule_text, 1, lambda w: w["from"].update(subtype="full")),
         "rules[1].windows[0].from.subtype", "'full'", "'start'")
    _bad(_win_mut(rule_text, 1, lambda w: w["from"].update(extra=1)), "rules[1].windows[0].from", "'extra'")
    _bad(_win_mut(rule_text, 1, lambda w: (w["from"].update(kind="aspect", subtype="trine"),
                                           w["to"].update(kind="aspect", subtype="square"))),
         "rules[1].windows[0].from.kind", "'aspect'", "moon_phase")
    _bad(_win_mut(rule_text, 0, lambda w: w["to"].update(kind="sun_ingress", subtype="aries")),
         "rules[0].windows[0].to.kind", "'sun_ingress'", "'moon_phase'")
    _bad(_win_mut(rule_text, 0, lambda w: w["to"].update(subtype="last_quarter")),
         "rules[0].windows[0].to.subtype", "'last_quarter'")
    _bad(_win_mut(rule_text, 1, lambda w: w["from"].pop("subtype")), "rules[1].windows[0].from", "'subtype'")
    _bad(_win_mut(rule_text, 2, lambda w: w["around"].update(kind="aspect")),
         "rules[2].windows[0].around.kind", "'aspect'", "lunar_eclipse")
    _bad(_win_mut(rule_text, 2, lambda w: w["around"].update(subtype="annular")),
         "rules[2].windows[0].around.subtype", "'annular'", "penumbral")


def test_schema_errors_around(rule_text: str) -> None:
    base = rule_text
    t = base.replace("        days_before: 3\n", "        days_before: true\n")
    _bad(t, "rules[2].windows[0].days_before", "True")
    for v in (-1, 31):
        _bad(_win_mut(base, 2, lambda w, v=v: w.update(days_before=v)), "rules[2].windows[0].days_before", str(v), "0..30")
    _bad(_win_mut(base, 2, lambda w: w.update(days_after=2.0)), "rules[2].windows[0].days_after", "2.0")
    _bad(_win_mut(base, 2, lambda w: w.update(days_before=0, days_after=0)), "rules[2].windows[0]",
         "days_before + days_after")
    ok = rules.parse_rule_file(_win_mut(base, 2, lambda w: w.update(days_before=0, days_after=1)))
    assert ok.rules[2].windows[0] == AroundWindow(EventSpec("lunar_eclipse", None), 0, 1, "SHORT")


def test_schema_errors_while_aspect(rule_text: str) -> None:
    wa = lambda fn: _win_mut(rule_text, 3, lambda w: fn(w["while_aspect"]))  # noqa: E731
    p = "rules[3].windows[0].while_aspect"
    _bad(wa(lambda a: a.update(bodies=["jupiter", "vulcan"])), f"{p}.bodies[1]", "'vulcan'", "mars")
    _bad(wa(lambda a: a.update(bodies=["Mars", "venus"])), f"{p}.bodies[0]", "'Mars'")
    _bad(wa(lambda a: a.update(bodies=["venus", "venus"])), f"{p}.bodies", "same body")
    _bad(wa(lambda a: a.update(bodies=["venus", "mars", "sun"])), f"{p}.bodies", "exactly two")
    _bad(wa(lambda a: a.update(angles=[0, 45])), f"{p}.angles[1]", "45", "60.0")
    _bad(wa(lambda a: a.update(angles=[0, True])), f"{p}.angles[1]", "True")
    _bad(wa(lambda a: a.update(angles=[0, 0.0])), f"{p}.angles[1]", "duplicate", "0.0")
    _bad(wa(lambda a: a.update(angles=[])), f"{p}.angles", "[]")
    _bad(wa(lambda a: a.update(orb_deg=0)), f"{p}.orb_deg", "0")
    _bad(wa(lambda a: a.update(orb_deg=10.01)), f"{p}.orb_deg", "10.01")
    _bad(wa(lambda a: a.update(weight=1)), p, "'weight'")
    # Bodies stored sorted; angles sorted floats; missing orb takes the file default.
    ok = rules.parse_rule_file(wa(lambda a: (a.update(bodies=["venus", "jupiter"], angles=[120, 0]), a.pop("orb_deg"))))
    assert ok.rules[3].windows[0] == AspectWindow(("jupiter", "venus"), (0.0, 120.0), 3.0, "LONG")


# --- Property: single mutations are rejected (Req 14.12) ---------------------------------------

_ID = st.from_regex(r"[a-z][a-z0-9]{0,4}(-[a-z0-9]{1,3}){0,2}", fullmatch=True)
_POS = st.sampled_from(rules.WINDOW_POSITIONS)


@st.composite
def _window(draw) -> dict:
    shape = draw(st.sampled_from(("from_to", "around", "aspect")))
    if shape == "from_to":
        kind = draw(st.sampled_from(rules.FROM_TO_KINDS))
        a, b = draw(st.lists(st.sampled_from(sky.SUBTYPES[kind]), min_size=2, max_size=2, unique=True))
        return {"from": {"kind": kind, "subtype": a}, "to": {"kind": kind, "subtype": b}, "position": draw(_POS)}
    if shape == "around":
        kind = draw(st.sampled_from(rules.AROUND_KINDS))
        spec = {"kind": kind}
        if draw(st.booleans()):
            spec["subtype"] = draw(st.sampled_from(sky.SUBTYPES[kind]))
        before = draw(st.integers(0, rules.MAX_AROUND_DAYS))
        after = draw(st.integers(1 if before == 0 else 0, rules.MAX_AROUND_DAYS))
        return {"around": spec, "days_before": before, "days_after": after, "position": draw(_POS)}
    bodies = draw(st.lists(st.sampled_from(sky.SUPPORTED_BODIES), min_size=2, max_size=2, unique=True))
    angles = draw(st.lists(st.sampled_from((0, 60, 90, 120, 180)), min_size=1, max_size=5, unique=True))
    wa = {"bodies": bodies, "angles": angles}
    if draw(st.booleans()):
        wa["orb_deg"] = draw(st.floats(min_value=0.1, max_value=10.0))
    return {"while_aspect": wa, "position": draw(_POS)}


@st.composite
def _rule_file(draw) -> dict:
    ids = draw(st.lists(_ID, min_size=1, max_size=3, unique=True))
    return {
        "version": 1,
        "preregistered_on": "2026-12-01",
        "oracle": draw(st.sampled_from(rules.ORACLES)),
        "assets": draw(st.lists(st.sampled_from(rules.ASSETS), min_size=1, max_size=2, unique=True)),
        "orb_deg": draw(st.floats(min_value=0.1, max_value=10.0)),
        "evaluation": dict(rules.EVALUATION),
        "rules": [
            {"id": i, "claim": draw(st.text("abc xyz", min_size=1).filter(str.strip)),
             "windows": draw(st.lists(_window(), min_size=1, max_size=3))}
            for i in ids
        ],
    }


_MUTATIONS = (
    "unknown_top_key", "unknown_rule_key", "unknown_window_key", "missing_top_key", "missing_rule_key",
    "missing_window_key", "bad_id", "duplicate_id", "unknown_kind", "unknown_subtype", "unknown_body",
    "unknown_angle", "bool_number", "orb_out_of_range",
)


def _apply_mutation(m: dict, name: str, data) -> None:
    rule = data.draw(st.sampled_from(m["rules"]))
    win = data.draw(st.sampled_from(rule["windows"]))
    pick = lambda xs: data.draw(st.sampled_from(xs))  # noqa: E731
    if name == "unknown_top_key":
        m["extra_key"] = 1
    elif name == "unknown_rule_key":
        rule["priority"] = 1
    elif name == "unknown_window_key":
        win["strength"] = 2
    elif name == "missing_top_key":
        m.pop(pick(rules._TOP_KEYS))
    elif name == "missing_rule_key":
        rule.pop(pick(rules._RULE_KEYS))
    elif name == "missing_window_key":
        win.pop(pick(sorted(win)))
    elif name == "bad_id":
        rule["id"] = pick(("Mercury", "-a", "a--b", "a_b", "", "a-", "1a"))
    elif name == "duplicate_id":
        m["rules"].append(copy.deepcopy(rule))
    elif name == "unknown_kind":
        spec = win.get("from") or win.get("around")
        if spec is None:
            rule["windows"].append({"around": {"kind": "solar_eclipse"}, "days_before": 1, "days_after": 1,
                                    "position": "SHORT"})
        else:
            spec["kind"] = pick(("solar_eclipse", "Moon_phase", "comet"))
    elif name == "unknown_subtype":
        rule["windows"].append({"around": {"kind": "lunar_eclipse", "subtype": pick(("annular", "full", "hybrid"))},
                                "days_before": 1, "days_after": 1, "position": "SHORT"})
    elif name == "unknown_body":
        rule["windows"].append({"while_aspect": {"bodies": ["venus", pick(("vulcan", "Mars", "earth"))],
                                                 "angles": [0]}, "position": "LONG"})
    elif name == "unknown_angle":
        rule["windows"].append({"while_aspect": {"bodies": ["venus", "mars"], "angles": [pick((45, 30, 150.5, 360))]},
                                "position": "LONG"})
    elif name == "bool_number":
        where = pick(("version", "orb_deg", "days_before", "angle"))
        if where in ("version", "orb_deg"):
            m[where] = True
        elif where == "days_before":
            rule["windows"].append({"around": {"kind": "lunar_eclipse"}, "days_before": True, "days_after": 1,
                                    "position": "SHORT"})
        else:
            rule["windows"].append({"while_aspect": {"bodies": ["venus", "mars"], "angles": [True]},
                                    "position": "LONG"})
    elif name == "orb_out_of_range":
        bad = pick((0, 0.0, -1.0, 10.5, 1e9))
        if data.draw(st.booleans()):
            m["orb_deg"] = bad
        else:
            rule["windows"].append({"while_aspect": {"bodies": ["venus", "mars"], "angles": [0], "orb_deg": bad},
                                    "position": "LONG"})
    else:  # pragma: no cover
        raise AssertionError(name)


@given(_rule_file(), st.sampled_from(_MUTATIONS), st.data())
def test_prop_parser_rejects_single_mutation(valid: dict, mutation: str, data) -> None:
    rs = rules.parse_rule_file(_dump(valid))
    assert [r.id for r in rs.rules] == [r["id"] for r in valid["rules"]]
    m = copy.deepcopy(valid)
    _apply_mutation(m, mutation, data)
    with pytest.raises(RuleFileError):
        rules.parse_rule_file(_dump(m))


# =============================================================================================
# Task 4: Days and decision instants
# =============================================================================================


def test_days_rejects_bad_input() -> None:
    good = dev_days("2020-01-01", "2020-01-05")
    cases = [
        good.tz_localize(None),
        good.tz_convert("Europe/Berlin"),
        good.delete(2),
        good.insert(2, good[1]),
        good[::-1],
        good + pd.Timedelta(hours=12),
        good[:0],
        list(good),
    ]
    for bad in cases:
        with pytest.raises(ValueError):
            rules._validate_days(bad)
    with pytest.raises(ValueError, match=r"days\[2\]=2020-01-04"):
        rules._validate_days(good.delete(2))
    with pytest.raises(ValueError, match=r"days\[0\]=2020-01-01 12:00"):
        rules._validate_days(good + pd.Timedelta(hours=12))


def test_days_accepts_microsecond_unit() -> None:
    good = dev_days("2020-01-01", "2020-01-05")
    us = good.as_unit("us")
    out = rules._validate_days(us)
    assert str(out.dtype) == "datetime64[ns, UTC]" and out.equals(good)
    assert np.array_equal(rules._decision_instants(us), rules._decision_instants(good))


def test_decision_instant_is_next_midnight() -> None:
    tau = rules._decision_instants(dev_days("2020-01-01", "2020-01-01"))
    assert tau.dtype == np.int64 and tau.tolist() == [1577923200]
    assert datetime.fromtimestamp(1577923200, UTC) == datetime(2020, 1, 2, tzinfo=UTC)


@given(st.integers(0, DEV_N - 1), st.integers(1, 400))
def test_prop_decision_instants_exact(i: int, n: int) -> None:
    n = min(n, DEV_N - i)
    days = dev_slice(i, n)
    tau = rules._decision_instants(days)
    assert tau.dtype == np.int64
    for d, t in zip(days, tau):
        assert int(t) == _sec(d + pd.Timedelta(days=1))
        assert int(t) % 86_400 == 0


# =============================================================================================
# Task 5: pure evaluators (From-to, Around, combining)
# =============================================================================================

_BASE_S = _sec(DEV_FIRST)


@st.composite
def _from_to_case(draw):
    times = draw(st.lists(st.integers(0, 60 * 86_400), min_size=1, max_size=25, unique=True))
    times.sort()
    is_from = draw(st.lists(st.booleans(), min_size=len(times), max_size=len(times)))
    F = [t for t, f in zip(times, is_from) if f]
    T = [t for t, f in zip(times, is_from) if not f]
    first = times[0]
    near = [x + d for x in times for d in (-1, 0, 1)]
    taus = draw(st.lists(st.one_of(st.sampled_from(near), st.integers(0, 61 * 86_400)), min_size=1, max_size=30))
    taus = sorted(t for t in taus if t >= first) or [first]
    off = _BASE_S
    return [f + off for f in F], [t + off for t in T], [t + off for t in taus]


@given(_from_to_case())
def test_prop_from_to_matches_reference(case) -> None:
    F, T, taus = case
    F_ids = [synth.event_id("mercury_retrograde", "start", f) for f in F]
    T_ids = [synth.event_id("mercury_retrograde", "end", t) for t in T]
    active, reason, to_reason, to_time = rules._from_to_state(
        np.array(F, dtype=np.int64), F_ids, np.array(T, dtype=np.int64), T_ids, np.array(taus, dtype=np.int64)
    )
    ref = synth.ref_from_to(F, T, taus)
    for n, (a, fi) in enumerate(ref):
        assert bool(active[n]) == a
        assert reason[n] == (F_ids[fi] if a else None)
        latest_to = [j for j, t in enumerate(T) if t <= taus[n]]
        assert to_reason[n] == (T_ids[latest_to[-1]] if latest_to else None)


@given(st.lists(st.integers(0, 40 * 86_400), min_size=1, max_size=12, unique=True),
       st.integers(0, 5), st.integers(0, 5), st.lists(st.integers(-6 * 86_400, 46 * 86_400), max_size=30),
       st.data())
def test_prop_around_matches_reference(E, b_days, a_days, extra, data) -> None:
    E = sorted(e + _BASE_S for e in E)
    b, a = b_days * 86_400, a_days * 86_400
    near = [e + d for e in E for d in (-b - 1, -b, -b + 1, a - 1, a, a + 1)]
    taus = sorted(set(data.draw(st.lists(st.sampled_from(near), max_size=20)) + [x + _BASE_S for x in extra]))
    assume(taus)
    ids = [synth.event_id("lunar_eclipse", "partial", e) for e in E]
    active, reason = rules._around_state(np.array(E, dtype=np.int64), ids, b, a, np.array(taus, dtype=np.int64))
    for n, (act, bi) in enumerate(synth.ref_around(E, b, a, taus)):
        assert bool(active[n]) == act
        assert reason[n] == (ids[bi] if act else None)


def test_event_at_instant_counts() -> None:
    tau = np.array([_BASE_S + 86_400], dtype=np.int64)
    F = np.array([tau[0]], dtype=np.int64)
    T = np.array([tau[0] - 86_400], dtype=np.int64)
    fid = [synth.event_id("moon_phase", "new", int(F[0]))]
    tid = [synth.event_id("moon_phase", "full", int(T[0]))]
    active, reason, _, _ = rules._from_to_state(F, fid, T, tid, tau)
    assert active.tolist() == [True] and reason[0] == fid[0]
    act2, r2 = rules._around_state(F, fid, 0, 0 + 86_400, tau)
    assert act2.tolist() == [True] and r2[0] == fid[0]


def test_event_one_second_after_instant_does_not_count() -> None:
    tau = np.array([_BASE_S + 86_400], dtype=np.int64)
    F = np.array([tau[0] + 1], dtype=np.int64)
    T = np.array([tau[0] - 86_400], dtype=np.int64)
    active, reason, _, _ = rules._from_to_state(F, ["f"], T, ["t"], tau)
    assert active.tolist() == [False] and reason[0] is None
    act2, _ = rules._around_state(F, ["f"], 0, 86_400, tau)  # days_before 0: e - 0 <= tau fails
    assert act2.tolist() == [False]


def test_from_to_errors() -> None:
    tau = np.array([_BASE_S + 86_400], dtype=np.int64)
    with pytest.raises(RuleEvaluationError, match="no from or to event"):
        rules._from_to_state(np.array([tau[0] + 5]), ["f"], np.array([tau[0] + 9]), ["t"], tau)
    with pytest.raises(RuleEvaluationError, match="share ts"):
        rules._from_to_state(np.array([tau[0] - 5]), ["f"], np.array([tau[0] - 5]), ["t"], tau)


def _around_days(event: datetime, before: int = 3, after: int = 3) -> list[str]:
    days = dev_days("2021-05-10", "2021-06-10")
    e = np.array([_sec(event)], dtype=np.int64)
    active, _ = rules._around_state(e, ["x"], before * 86_400, after * 86_400, _tau(days))
    return [str(d.date()) for d, a in zip(days, active) if a]


def test_around_days_hand_case() -> None:
    # Event at D 04:00 -> Days D-3..D+2 (6); at exactly D 00:00:00 -> Days D-4..D+2 (7).
    got = _around_days(datetime(2021, 5, 26, 4, 0, tzinfo=UTC))
    assert got == ["2021-05-23", "2021-05-24", "2021-05-25", "2021-05-26", "2021-05-27", "2021-05-28"]
    got0 = _around_days(datetime(2021, 5, 26, 0, 0, 0, tzinfo=UTC))
    assert got0 == ["2021-05-22", "2021-05-23", "2021-05-24", "2021-05-25", "2021-05-26", "2021-05-27",
                    "2021-05-28"]


def test_around_overlap_is_union_and_latest_reason() -> None:
    days = dev_days("2021-05-01", "2021-05-31")
    e1, e2 = _sec(datetime(2021, 5, 10, 6, tzinfo=UTC)), _sec(datetime(2021, 5, 13, 6, tzinfo=UTC))
    active, reason = rules._around_state(np.array([e1, e2]), ["e1", "e2"], 3 * 86_400, 3 * 86_400, _tau(days))
    on = [str(d.date()) for d, a in zip(days, active) if a]
    assert on == [f"2021-05-{d:02d}" for d in range(7, 16)]  # 05-07..05-12 union 05-10..05-15
    by_day = {str(d.date()): r for d, r in zip(days, reason)}
    assert by_day["2021-05-07"] == "e1" and by_day["2021-05-09"] == "e1"
    assert by_day["2021-05-10"] == "e2" and by_day["2021-05-15"] == "e2"  # most recently opened window


def test_conflicting_windows_raise() -> None:
    days = dev_days("2021-01-01", "2021-01-03")
    a = (np.array([True, True, False]), np.array(["a", "a", None], dtype=object))
    b = (np.array([False, True, True]), np.array([None, "b", "b"], dtype=object))
    with pytest.raises(RuleEvaluationError, match=r"'my-rule'.*windows \[0, 1\].*2021-01-02"):
        rules._combine([a, b], ["LONG", "SHORT"], rule_id="my-rule", days=days)
    pos, reason = rules._combine([a, b], ["SHORT", "SHORT"], rule_id="my-rule", days=days)
    assert pos.tolist() == ["SHORT", "SHORT", "SHORT"]
    assert reason.tolist() == ["a", "a", "b"]  # first active window in file order


def test_lunar_windows_never_conflict_synthetic() -> None:
    lq, fq = [], []
    t = _BASE_S - 3 * 86_400
    for k in range(40):  # alternating quarter events, ~7.4 days apart with jitter
        (lq if k % 2 == 0 else fq).append(t)
        t += int(7.38 * 86_400) + (k * 7919) % 20_000
    days = dev_days("2020-01-01", "2020-10-01")
    tau = _tau(days)
    lq_ids = [synth.event_id("moon_phase", "last_quarter", x) for x in lq]
    fq_ids = [synth.event_id("moon_phase", "first_quarter", x) for x in fq]
    w_long = rules._from_to_state(np.array(lq), lq_ids, np.array(fq), fq_ids, tau)
    w_short = rules._from_to_state(np.array(fq), fq_ids, np.array(lq), lq_ids, tau)
    assert np.all(w_long[0] ^ w_short[0])  # exactly one active at every instant
    pos, _ = rules._combine([w_long[:2], w_short[:2]], ["LONG", "SHORT"])
    assert "FLAT" not in pos.tolist()


def test_flat_reason_is_last_to_event() -> None:
    days = dev_days("2021-01-01", "2021-01-20")
    tau = _tau(days)
    s = lambda d, h=6: _sec(datetime(2021, 1, d, h, tzinfo=UTC))  # noqa: E731
    # Window A: from 2, to 5. Window B: from 8, to 12 (both FLAT in between).
    wa = rules._from_to_state(np.array([s(2)]), ["A-from"], np.array([s(1, 1), s(5)]), ["A-to0", "A-to"], tau)
    wb = rules._from_to_state(np.array([s(8)]), ["B-from"], np.array([s(1, 2), s(12)]), ["B-to0", "B-to"], tau)
    flat = rules._flat_reasons([(wa[3], wa[2]), (wb[3], wb[2])])
    pos, reason = rules._combine([wa[:2], wb[:2]], ["LONG", "LONG"], flat_reasons=flat)
    by_day = {str(d.date()): (p, r) for d, p, r in zip(days, pos, reason)}
    assert by_day["2021-01-01"] == ("FLAT", "B-to0")  # tau 01-02 00:00 precedes A-from; latest to is B-to0
    assert by_day["2021-01-02"] == ("LONG", "A-from")
    assert by_day["2021-01-06"] == ("FLAT", "A-to")
    assert by_day["2021-01-08"] == ("LONG", "B-from")
    assert by_day["2021-01-15"] == ("FLAT", "B-to")


# =============================================================================================
# Task 6: pure While-aspect evaluation (Runs and reasons)
# =============================================================================================

_VJ = AspectWindow(("jupiter", "venus"), (0.0, 60.0, 120.0), 3.0, "LONG")
_GRID0 = _sec(DEV_FIRST)


def _aspect_case(sep: list[float], crossings: list[tuple[int, str]], tau_k: list[int], window=_VJ):
    lon_a, lon_b = synth.longitudes_for_separation(np.array(sep, dtype=float))
    events = [synth.make_event("aspect", sub, _GRID0 + int(off_s), window.bodies) for off_s, sub in crossings]
    C, C_ids = rules._crossings_for(window, events)
    tau = np.array([_GRID0 + k * 86_400 for k in tau_k], dtype=np.int64)
    return rules._aspect_state(window, lon_a, lon_b, _GRID0, tau, C, C_ids), events


def test_orb_inclusive_at_threshold() -> None:
    lon_a, lon_b = synth.longitudes_for_separation(np.array([63.0, 63.0000001, 57.0, 117.0, 3.0, 0.0]))
    assert rules._aspect_activity(lon_a, lon_b, (0.0, 60.0, 120.0), 3.0).tolist() == [
        True, False, True, True, True, True,
    ]
    assert sky.aspect_orb(lon_a[0], lon_b[0], 60.0) == 3.0


def test_runs_hand_case() -> None:
    s, e = rules._runs(np.array([False, True, True, False, True, False, False, True]))
    assert s.tolist() == [1, 4, 7] and e.tolist() == [2, 4, 7]
    s, e = rules._runs(np.array([True, True]))
    assert s.tolist() == [0] and e.tolist() == [1]
    s, e = rules._runs(np.array([False]))
    assert s.tolist() == [] and e.tolist() == []


def test_triple_crossing_reason_is_earliest() -> None:
    sep = [90.0] * 5 + [61.0] * 26 + [90.0] * 5  # Run on k = 5..30
    cr = [(8 * 86_400 + 100, "sextile"), (15 * 86_400, "sextile"), (25 * 86_400 + 7, "sextile")]
    (active, reason), events = _aspect_case(sep, cr, list(range(36)))
    assert active.tolist() == [False] * 5 + [True] * 26 + [False] * 5
    assert set(reason[5:31]) == {events[0].event_id}
    assert all(r is None for r in reason[:5]) and all(r is None for r in reason[31:])


def test_crossing_after_first_day_is_reason() -> None:
    sep = [90.0] * 5 + [62.0] * 6 + [90.0] * 5  # Run on k = 5..10
    (active, reason), events = _aspect_case(sep, [(9 * 86_400 + 3600, "sextile")], [5, 10])
    assert active.tolist() == [True, True]
    assert reason[0] == reason[1] == events[0].event_id
    # Requesting only the first Day of the Run gives the same reason (Run determined completely).
    (a1, r1), _ = _aspect_case(sep, [(9 * 86_400 + 3600, "sextile")], [5])
    assert r1[0] == events[0].event_id


def test_grazing_run_gets_synthetic_id() -> None:
    sep = [90.0] * 5 + [62.5, 61.0, 62.5] + [90.0] * 5  # Run k = 5..7, no crossing
    (active, reason), _ = _aspect_case(sep, [], [6])
    stamp = (DEV_FIRST + pd.Timedelta(days=5)).strftime("%Y%m%dT%H%M%SZ")
    assert reason[0] == f"aspect_window:sextile:jupiter+venus:{stamp}"
    with pytest.raises(ValueError):
        sky.parse_event_id(reason[0])
    sep2 = [90.0] * 5 + [118.0, 119.0] + [90.0] * 5
    (_, reason2), _ = _aspect_case(sep2, [], [5])
    assert reason2[0].startswith("aspect_window:trine:jupiter+venus:")


def test_crossing_of_unlisted_angle_ignored() -> None:
    sep = [150.0] * 5 + [118.0, 120.5, 122.0] + [150.0] * 5
    # Square crossings of the same pair, and a trine of another pair, never name a VJ Run.
    events = [synth.make_event("aspect", "square", _GRID0 + 6 * 86_400, ("jupiter", "venus")),
              synth.make_event("aspect", "trine", _GRID0 + 6 * 86_400, ("mars", "saturn"))]
    C, C_ids = rules._crossings_for(_VJ, events)
    assert C.size == 0 and C_ids == ()
    (_, reason), _ = _aspect_case(sep, [(6 * 86_400, "square")], [6])
    assert reason[0].startswith("aspect_window:trine:")


def test_run_beyond_context_span_raises() -> None:
    sep = [90.0] * 5 + [61.0] * 3 + [90.0] * 5  # Run k = 5..7
    lon_a, lon_b = synth.longitudes_for_separation(np.array(sep))
    tau = np.array([_GRID0 + 6 * 86_400], dtype=np.int64)
    empty = np.zeros(0, dtype=np.int64)
    ok = rules._aspect_state(_VJ, lon_a, lon_b, _GRID0, tau, empty, (), span=(_GRID0 + 4 * 86_400, _GRID0 + 8 * 86_400))
    assert ok[0].tolist() == [True]  # (tau_start - 1 d, tau_end + 1 d) is open, so these bounds suffice
    with pytest.raises(RuleEvaluationError, match="aspect Run plus one Day"):
        rules._aspect_state(_VJ, lon_a, lon_b, _GRID0, tau, empty, (), span=(_GRID0, _GRID0 + 8 * 86_400 - 1))
    with pytest.raises(RuleEvaluationError, match="aspect Run plus one Day"):
        rules._aspect_state(_VJ, lon_a, lon_b, _GRID0, tau, empty, (), span=(_GRID0 + 5 * 86_400, _GRID0 + 99 * 86_400))


def test_run_at_grid_edge_raises() -> None:
    sep = [61.0] * 4 + [90.0] * 10 + [61.0] * 3
    with pytest.raises(RuleEvaluationError, match="grid edge"):
        _aspect_case(sep, [], [2])
    with pytest.raises(RuleEvaluationError, match="grid edge"):
        _aspect_case(sep, [], [15])
    (active, _), _ = _aspect_case(sep, [], [5, 6, 7])  # Runs at the edges are not touched: fine
    assert not active.any()
    with pytest.raises(RuleEvaluationError, match="outside the longitude grid"):
        _aspect_case(sep, [], [17])


@given(st.lists(st.sampled_from((61.0, 62.9, 90.0, 100.0, 119.0, 1.0)), min_size=12, max_size=80),
       st.lists(st.tuples(st.integers(0, 80 * 86_400), st.sampled_from(("sextile", "trine", "conjunction"))),
                max_size=6, unique_by=lambda t: t[0]),
       st.data())
def test_prop_reason_independent_of_requested_days(sep, crossings, data) -> None:
    sep = [90.0] + sep + [90.0]  # no Run at the grid edge
    n = len(sep)
    i = data.draw(st.integers(1, n - 2))
    j = data.draw(st.integers(i, n - 2))
    (a_full, r_full), _ = _aspect_case(sep, crossings, list(range(1, n - 1)))
    (a_sub, r_sub), _ = _aspect_case(sep, crossings, list(range(i, j + 1)))
    assert a_sub.tolist() == a_full[i - 1 : j].tolist()
    assert list(r_sub) == list(r_full[i - 1 : j])


# =============================================================================================
# Task 8: build_sky_context
# =============================================================================================


def test_context_span_and_pairs(dev_context) -> None:
    ctx = dev_context.ctx
    assert synth.sec_to_dt(ctx.span_start_s) == datetime(2018, 11, 28, tzinfo=UTC)
    assert synth.sec_to_dt(ctx.span_end_s) == datetime(2025, 2, 4, tzinfo=UTC)
    assert ctx.pairs == (("jupiter", "venus"), ("mars", "saturn"))
    assert ctx.orb == 3.0 and ctx.ephemeris is not None
    assert all(ctx.span_start_s <= _sec(e.ts_utc) < ctx.span_end_s for e in ctx.events)
    for (kind, sub), (times, ids) in ctx.event_index.items():
        assert list(times) == sorted(times) and len(times) == len(ids)
        assert all(i.startswith(f"{kind}:{sub}:") for i in ids)


def test_context_detect_called_once(ephemeris, ruleset, monkeypatch) -> None:
    calls = []
    real = sky.detect

    def counting(*args, **kwargs):
        calls.append((args[1:], kwargs))
        return real(*args, **kwargs)

    monkeypatch.setattr(sky, "detect", counting)
    days = dev_days("2021-06-01", "2021-06-05")
    rules.build_sky_context(ephemeris, days, ruleset.rules)
    assert len(calls) == 1
    (t0, t1), kw = calls[0]
    assert t0 == datetime(2020, 4, 28, tzinfo=UTC) and t1 == datetime(2022, 7, 11, tzinfo=UTC)
    assert tuple(kw["pairs"]) == (("jupiter", "venus"), ("mars", "saturn")) and kw["orb"] == 3.0


def test_context_longitudes_cover_years(dev_context, ephemeris) -> None:
    ctx = dev_context.ctx
    assert synth.sec_to_dt(ctx.grid_start_s) == datetime(2018, 1, 1, tzinfo=UTC)
    n_days = (datetime(2026, 1, 1) - datetime(2018, 1, 1)).days
    assert set(ctx.lons) == {"jupiter", "venus", "mars", "saturn"}
    for body, arr in ctx.lons.items():
        assert arr.shape == (n_days,) and np.all((arr >= 0) & (arr < 360))
    # Spot values against the scalar function at year-block starts and ends.
    for k in (0, 364, 365, 2 * 365 + 100, n_days - 1):
        t = synth.sec_to_dt(ctx.grid_start_s + k * 86_400)
        for body in ctx.lons:
            assert abs(sky._wrap180(ctx.lons[body][k] - sky.ecliptic_longitude(ephemeris, body, t))) < 1e-9


def test_context_is_read_only(dev_context) -> None:
    ctx = dev_context.ctx
    with pytest.raises(dataclasses.FrozenInstanceError):
        ctx.orb = 4.0  # type: ignore[misc]
    with pytest.raises(TypeError):
        ctx.lons["mars"] = np.zeros(1)  # type: ignore[index]
    with pytest.raises(TypeError):
        ctx.event_index[("x", "y")] = None  # type: ignore[index]
    with pytest.raises(ValueError):
        ctx.lons["mars"][0] = 1.0
    times, _ = ctx.event_index[("moon_phase", "full")]
    with pytest.raises(ValueError):
        times[0] = 0
    assert isinstance(ctx.events, tuple)


def test_context_outside_coverage_propagates(ruleset) -> None:
    from skyfield.api import load

    ts = load.timescale(builtin=True)
    seg = SimpleNamespace(start_jd=ts.utc(1950, 1, 1).tdb, end_jd=ts.utc(1960, 1, 1).tdb)
    stub = SimpleNamespace(spk=SimpleNamespace(segments=[seg]))
    with pytest.raises(ValueError, match="outside the ephemeris coverage"):
        rules.build_sky_context(stub, dev_days("2020-01-01", "2020-01-10"), ruleset.rules)


def test_context_build_under_30_seconds(dev_context) -> None:
    assert dev_context.build_s < 30.0, dev_context.build_s


def test_context_determinism(ephemeris, ruleset, small_context) -> None:
    again = rules.build_sky_context(ephemeris, small_context.days, ruleset.rules)
    a, b = small_context.ctx, again
    assert (a.span_start_s, a.span_end_s, a.pairs, a.orb, a.grid_start_s) == (
        b.span_start_s, b.span_end_s, b.pairs, b.orb, b.grid_start_s)
    assert a.events == b.events
    assert set(a.lons) == set(b.lons) and all(np.array_equal(a.lons[k], b.lons[k]) for k in a.lons)


# =============================================================================================
# Task 9: positions
# =============================================================================================


def test_positions_needs_outside_context_raise(small_context, ruleset) -> None:
    ctx = small_context.ctx  # span [2020-01-27, 2022-07-04)
    assert synth.sec_to_dt(ctx.span_start_s) == datetime(2020, 1, 27, tzinfo=UTC)
    with pytest.raises(RuleEvaluationError, match=r"'mercury-retrograde-short'.*needs.*span"):
        rules.positions(ruleset.get(MERCURY), dev_days("2021-02-27", "2021-03-05"), ctx)
    with pytest.raises(RuleEvaluationError, match=r"'lunar-new-long-full-short'.*needs"):
        rules.positions(ruleset.get(LUNAR), dev_days("2021-02-27", "2021-03-05"), ctx)
    with pytest.raises(RuleEvaluationError, match=r"'lunar-eclipse-bearish-window'.*Around.*needs"):
        rules.positions(ruleset.get(ECLIPSE), dev_days("2020-01-01", "2020-01-30"), ctx)
    for rid in (VENUS_JUPITER, MARS_SATURN):
        with pytest.raises(RuleEvaluationError, match=f"'{rid}'.*needs"):
            rules.positions(ruleset.get(rid), dev_days("2020-01-01", "2020-01-30"), ctx)
    no_pairs = dataclasses.replace(ctx, pairs=())
    with pytest.raises(RuleEvaluationError, match=r"pair \('jupiter', 'venus'\) is not among"):
        rules.positions(ruleset.get(VENUS_JUPITER), small_context.days, no_pairs)
    # Inside the needs everything works, also at the tight From-to edge.
    rules.positions(ruleset.get(MERCURY), dev_days("2021-03-01", "2021-03-05"), ctx)


def test_crosscheck_detects_corrupted_context(dev_context, ruleset) -> None:
    ctx = dev_context.ctx
    starts = [e for e in ctx.events if e.kind == "mercury_retrograde" and e.subtype == "start"]
    victim = next(e for e in starts if e.ts_utc.year == 2021)  # 2021-01-30 station retrograde
    events = tuple(e for e in ctx.events if e is not victim)
    bad = dataclasses.replace(ctx, events=events, event_index=rules._index_events(events))
    days = dev_days(victim.ts_utc.date() + timedelta(days=3), victim.ts_utc.date() + timedelta(days=8))
    with pytest.raises(RuntimeError, match=r"'mercury-retrograde-short' window 0.*disagrees"):
        rules.positions(ruleset.get(MERCURY), days, bad)
    assert rules.positions(ruleset.get(MERCURY), days, ctx).frame["position"].eq("SHORT").all()


def test_positions_does_not_mutate_inputs(dev_context, ruleset) -> None:
    ctx = dev_context.ctx
    days = dev_days("2022-03-01", "2022-05-31")
    days_copy = days.copy()
    lons_before = {k: v.copy() for k, v in ctx.lons.items()}
    events_before = ctx.events
    for r in ruleset.rules:
        before = copy.deepcopy(r)
        rules.positions(r, days, ctx)
        assert r == before
    assert days.equals(days_copy) and days.name is None
    assert ctx.events is events_before
    assert all(np.array_equal(ctx.lons[k], lons_before[k]) for k in lons_before)


def test_positions_under_1_second(dev_context) -> None:
    for r in dev_context.rules.rules:
        t = time.perf_counter()
        rules.positions(r, dev_context.days, dev_context.ctx)
        assert time.perf_counter() - t < 1.0, r.id


def test_positions_rejects_bad_arguments(dev_context, ruleset) -> None:
    days = dev_days("2021-01-01", "2021-01-05")
    with pytest.raises(TypeError):
        rules.positions("mercury", days, dev_context.ctx)  # type: ignore[arg-type]
    with pytest.raises(TypeError):
        rules.positions(ruleset.get(MERCURY), days, None)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        rules.positions(ruleset.get(MERCURY), days.tz_localize(None), dev_context.ctx)
    us = rules.positions(ruleset.get(MERCURY), days.as_unit("us"), dev_context.ctx).frame
    pd.testing.assert_frame_equal(us, rules.positions(ruleset.get(MERCURY), days, dev_context.ctx).frame)
    assert str(us.index.dtype) == "datetime64[ns, UTC]"


@st.composite
def _dev_range(draw, max_len: int = MAX_EPH_DAYS):
    n = draw(st.integers(1, max_len))
    i = draw(st.integers(0, DEV_N - n))
    return i, n


_rule_id = st.sampled_from(RULE_IDS)


@EPH
@given(_rule_id, _dev_range())
def test_prop_covers_every_day_once(dev_context, rid, rng) -> None:
    days = dev_slice(*rng)
    f = rules.positions(dev_context.rules.get(rid), days, dev_context.ctx).frame
    assert f.index.equals(days) and f.index.is_unique and len(f) == len(days)


@EPH
@given(_rule_id, _dev_range())
def test_prop_positions_allowed(dev_context, rid, rng) -> None:
    f = rules.positions(dev_context.rules.get(rid), dev_slice(*rng), dev_context.ctx).frame
    assert all(type(p) is str and p in rules.POSITIONS for p in f["position"])
    assert set(f["rule_id"]) == {rid}


@EPH
@given(_rule_id, _dev_range())
def test_prop_declared_positions_only(dev_context, rid, rng) -> None:
    rule = dev_context.rules.get(rid)
    f = rules.positions(rule, dev_slice(*rng), dev_context.ctx).frame
    assert set(f["position"]) <= rule.declared_positions


@EPH
@given(_rule_id, _dev_range())
def test_prop_determinism(dev_context, rid, rng) -> None:
    rule = dev_context.rules.get(rid)
    a = rules.positions(rule, dev_slice(*rng), dev_context.ctx).frame
    b = rules.positions(rule, dev_slice(*rng), dev_context.ctx).frame
    pd.testing.assert_frame_equal(a, b, check_exact=True)


@EPH
@given(_rule_id, _dev_range(), st.data())
def test_prop_range_additivity(dev_context, rid, rng, data) -> None:
    i, n = rng
    assume(n >= 2)
    k = data.draw(st.integers(1, n - 1))
    rule, ctx = dev_context.rules.get(rid), dev_context.ctx
    whole = rules.positions(rule, dev_slice(i, n), ctx).frame
    left = rules.positions(rule, dev_slice(i, k), ctx).frame
    right = rules.positions(rule, dev_slice(i + k, n - k), ctx).frame
    pd.testing.assert_frame_equal(pd.concat([left, right]), whole, check_exact=True)


@EPH
@given(st.sampled_from((VENUS_JUPITER, MARS_SATURN)), _dev_range())
def test_prop_while_aspect_matches_instant_orb(dev_context, ephemeris, rid, rng) -> None:
    rule = dev_context.rules.get(rid)
    w = rule.windows[0]
    days = dev_slice(*rng)
    f = rules.positions(rule, days, dev_context.ctx).frame
    for d, pos in zip(days, f["position"]):
        t = (d + pd.Timedelta(days=1)).to_pydatetime()
        la = sky.ecliptic_longitude(ephemeris, w.bodies[0], t)
        lb = sky.ecliptic_longitude(ephemeris, w.bodies[1], t)
        orb = min(sky.aspect_orb(la, lb, g) for g in w.angles)
        assume(abs(orb - w.orb_deg) > 1e-9)
        assert (pos == w.position) == (orb <= w.orb_deg), (rid, d)


@EPH
@given(st.sampled_from((LUNAR, MERCURY)), _dev_range())
def test_prop_from_to_matches_instant_functions(dev_context, ephemeris, rid, rng) -> None:
    ctx = dev_context.ctx
    days = dev_slice(*rng)
    f = rules.positions(dev_context.rules.get(rid), days, ctx).frame
    kinds = {"moon_phase"} if rid == LUNAR else {"mercury_retrograde"}
    ev = np.array(sorted(_sec(e.ts_utc) for e in ctx.events if e.kind in kinds))
    for d, pos in zip(days, f["position"]):
        tau = _sec(d) + 86_400
        if np.min(np.abs(ev - tau)) <= rules.CROSSCHECK_GUARD_SECONDS:
            continue
        t = synth.sec_to_dt(tau)
        if rid == MERCURY:
            assert (pos == "SHORT") == sky.is_retrograde(ephemeris, t), d
        else:
            x = sky.moon_phase_angle(ephemeris, t)
            assert (pos == "LONG") == (x >= 270.0 or x < 90.0), (d, x)
            assert pos != "FLAT"


@EPH
@given(_rule_id, _dev_range())
def test_prop_reasons_traceable(dev_context, rid, rng) -> None:
    ctx = dev_context.ctx
    rule = dev_context.rules.get(rid)
    days = dev_slice(*rng)
    f = rules.positions(rule, days, ctx).frame
    by_id = {e.event_id: e for e in ctx.events}
    from_specs = {(w.start.kind, w.start.subtype) for w in rule.windows if isinstance(w, FromToWindow)}
    to_specs = {(w.end.kind, w.end.subtype) for w in rule.windows if isinstance(w, FromToWindow)}
    for d, pos, reason in zip(days, f["position"], f["reason_event_id"]):
        tau = _sec(d) + 86_400
        if pos == "FLAT":
            if from_specs and len(from_specs) == len(rule.windows):
                e = by_id[reason]
                assert (e.kind, e.subtype) in to_specs and _sec(e.ts_utc) <= tau
            else:
                assert reason is None
            continue
        assert isinstance(reason, str)
        if reason.startswith(rules.SYNTHETIC_WINDOW_PREFIX + ":"):
            with pytest.raises(ValueError):
                sky.parse_event_id(reason)
            assert rid in (VENUS_JUPITER, MARS_SATURN)
            continue
        e = by_id[reason]
        if from_specs:
            assert (e.kind, e.subtype) in from_specs and _sec(e.ts_utc) <= tau
        elif rid == ECLIPSE:
            assert e.kind == "lunar_eclipse" and abs(_sec(e.ts_utc) - tau) <= 3 * 86_400
        else:
            assert e.kind == "aspect" and e.bodies == rule.windows[0].bodies


def test_context_independence(dev_context, small_context, ruleset) -> None:
    for r in ruleset.rules:
        a = rules.positions(r, small_context.days, dev_context.ctx).frame
        b = rules.positions(r, small_context.days, small_context.ctx).frame
        pd.testing.assert_frame_equal(a, b, check_exact=True)


def test_positions_frame_matches_engine_schema(dev_signals, dev_context) -> None:
    # Paper-engine Positions frame rules (Req 3.4-3.8), checked without the engine.
    days = dev_context.days
    ohlcv_index = pd.date_range("2020-01-01", "2023-12-31", freq="D", tz="UTC", name="ts_utc")
    for rid, sig in dev_signals.items():
        f = sig.to_positions_frame()
        assert f.index.equals(ohlcv_index) and f.index.equals(days)
        assert list(f.index) == list(ohlcv_index)
        assert list(f.columns) == ["position", "rule_id", "reason_event_id"]
        assert all(f[c].dtype == object for c in f.columns)
        assert set(f["position"]) <= {"LONG", "FLAT", "SHORT"}
        assert f["rule_id"].nunique() == 1 and f["rule_id"].iloc[0] == rid
        assert all(r is None or type(r) is str for r in f["reason_event_id"])


# =============================================================================================
# Task 10: Development-period sanity check against reality
# =============================================================================================


def _counts(sig: Signal, pos: str | None = None) -> tuple[int, int]:
    p = sig.frame["position"].to_numpy()
    mask = (p != "FLAT") if pos is None else (p == pos)
    return len(_runs_of(mask)), int(mask.sum())


def test_dev_counts_match_reference(dev_signals) -> None:
    # Reference: docs/astrologer-sources.md "Event counts", Development column. Tolerances fixed in design.md.
    w, d = _counts(dev_signals[MERCURY])
    assert w == 13 and abs(d - 288) <= 15, (w, d)
    ecl = dev_signals[ECLIPSE].frame
    reasons = set(ecl.loc[ecl["position"] == "SHORT", "reason_event_id"])
    assert len(reasons) == 10 and all(r.startswith("lunar_eclipse:") for r in reasons)
    assert not any(r.endswith("T000000Z") for r in reasons)
    assert int((ecl["position"] == "SHORT").sum()) == 60
    w, d = _counts(dev_signals[VENUS_JUPITER])
    assert abs(w - 17) <= 1 and abs(d - 96) <= 19, (w, d)
    w, d = _counts(dev_signals[MARS_SATURN])
    assert abs(w - 9) <= 1 and abs(d - 134) <= 11, (w, d)
    lunar = dev_signals[LUNAR].frame["position"]
    assert "FLAT" not in set(lunar)
    share = float((lunar == "LONG").mean())
    assert 0.45 <= share <= 0.55, share
    long_runs, _ = _counts(dev_signals[LUNAR], "LONG")
    assert 48 <= long_runs <= 51, long_runs


def test_dev_aspect_windows_are_active(dev_context, dev_signals) -> None:
    ctx = dev_context.ctx
    first_tau, last_tau = _sec(DEV_FIRST) + 86_400, _sec(DEV_LAST) + 86_400
    checked = 0
    for rid in (VENUS_JUPITER, MARS_SATURN):
        w = dev_context.rules.get(rid).windows[0]
        names = {k for k, v in sky.ASPECT_ANGLES.items() if v in w.angles}
        f = dev_signals[rid].frame
        pos_by_tau = dict(zip(_tau(f.index).tolist(), f["position"]))
        for e in ctx.events:
            if e.kind != "aspect" or e.bodies != w.bodies or e.subtype not in names:
                continue
            if not _sec(DEV_FIRST) <= _sec(e.ts_utc) < _sec(TEST_PERIOD_START):
                continue
            assert e.details["window_clipped"] == 0
            lo = _sec(datetime.fromisoformat(e.details["enter_utc"].replace("Z", "+00:00"))) + 600
            hi = _sec(datetime.fromisoformat(e.details["leave_utc"].replace("Z", "+00:00"))) - 600
            first = max(math.ceil(lo / 86_400) * 86_400, first_tau)
            for tau in range(first, min(hi, last_tau) + 1, 86_400):
                assert pos_by_tau[tau] == w.position, (rid, e.event_id, synth.sec_to_dt(tau))
                checked += 1
    assert checked > 100


# --- Reference dates (task 10.3), checked with an independent brute-force scan of raw Skyfield ---


def _raw(ephemeris):
    """Independent of sky.py: raw Skyfield apparent ecliptic-of-date coordinates, vectorised."""
    from skyfield.api import load

    ts = load.timescale(builtin=True)
    keys = {"moon": "moon", "sun": "sun", "mercury": "mercury"}

    def lonlat(body: str, dts: list[datetime]) -> tuple[np.ndarray, np.ndarray]:
        t = ts.from_datetimes(dts)
        lat, lon, _ = ephemeris["earth"].at(t).observe(ephemeris[keys[body]]).apparent().ecliptic_latlon(epoch="date")
        return lon.degrees, lat.degrees

    return lonlat


def _minutes(a: datetime, b: datetime, step: int = 1) -> list[datetime]:
    n = int((b - a).total_seconds() // (60 * step)) + 1
    return [a + timedelta(minutes=step * i) for i in range(n)]


def _elongation_crossing(lonlat, a: datetime, b: datetime, target: float) -> datetime:
    dts = _minutes(a, b)
    m, _ = lonlat("moon", dts)
    s, _ = lonlat("sun", dts)
    g = np.mod(m - s - target + 180.0, 360.0) - 180.0
    idx = np.nonzero((g[:-1] < 0) & (g[1:] >= 0))[0]
    assert idx.size == 1
    return dts[int(idx[0]) + 1]  # first whole minute after the crossing


def _mercury_station(lonlat, a: datetime, b: datetime, kind: str) -> datetime:
    """Minute of Mercury's longitude extremum (max = station retrograde, min = station direct)."""
    pick = np.argmax if kind == "max" else np.argmin
    hours = _minutes(a, b, 60)
    lon = np.unwrap(np.radians(lonlat("mercury", hours)[0]))
    k = int(pick(lon))
    assert 0 < k < len(hours) - 1
    fine = _minutes(hours[k] - timedelta(hours=2), hours[k] + timedelta(hours=2))
    lon = np.unwrap(np.radians(lonlat("mercury", fine)[0]))
    k2 = int(pick(lon))
    assert 0 < k2 < len(fine) - 1
    return fine[k2]


def _positions_by_day(dev_context, rid: str, start: str, end: str) -> dict[str, str]:
    days = dev_days(start, end)
    f = rules.positions(dev_context.rules.get(rid), days, dev_context.ctx).frame
    return {str(d.date()): p for d, p in zip(days, f["position"])}


def _expected_state_days(start: str, end: str, on: datetime, off: datetime) -> set[str]:
    """Days whose decision instant tau satisfies on <= tau < off."""
    out = set()
    for d in dev_days(start, end):
        tau = (d + pd.Timedelta(days=1)).to_pydatetime()
        if on <= tau < off:
            out.add(str(d.date()))
    return out


def test_reference_first_quarter_2020_01_03(dev_context, ephemeris) -> None:
    lonlat = _raw(ephemeris)
    fq = _elongation_crossing(lonlat, datetime(2020, 1, 2, 12, tzinfo=UTC), datetime(2020, 1, 3, 12, tzinfo=UTC), 90.0)
    # USNO-style value 2020-01-03 04:45 UTC; the raw scan agrees within a few minutes.
    assert abs((fq - datetime(2020, 1, 3, 4, 45, tzinfo=UTC)).total_seconds()) <= 300, fq
    pos = _positions_by_day(dev_context, LUNAR, "2020-01-01", "2020-01-05")
    assert pos["2020-01-02"] == "LONG" and pos["2020-01-03"] == "SHORT"


def test_reference_mercury_retrograde_2020(dev_context, ephemeris) -> None:
    lonlat = _raw(ephemeris)
    sr = _mercury_station(lonlat, datetime(2020, 2, 10, tzinfo=UTC), datetime(2020, 2, 24, tzinfo=UTC), "max")
    sd = _mercury_station(lonlat, datetime(2020, 3, 3, tzinfo=UTC), datetime(2020, 3, 17, tzinfo=UTC), "min")
    assert abs((sr - datetime(2020, 2, 17, 0, 54, tzinfo=UTC)).total_seconds()) <= 300, sr
    assert abs((sd - datetime(2020, 3, 10, 3, 49, tzinfo=UTC)).total_seconds()) <= 300, sd
    pos = _positions_by_day(dev_context, MERCURY, "2020-02-01", "2020-03-31")
    short = {d for d, p in pos.items() if p == "SHORT"}
    assert short == _expected_state_days("2020-02-01", "2020-03-31", sr, sd)
    assert len(short) == 22 and min(short) == "2020-02-17" and max(short) == "2020-03-09"
    assert pos["2020-02-16"] == "FLAT" and pos["2020-03-10"] == "FLAT"


def test_reference_mercury_retrograde_open_at_end_of_2023(dev_context, ephemeris) -> None:
    lonlat = _raw(ephemeris)  # astronomy only: the scan reaches into January 2024, no market data
    sd = _mercury_station(lonlat, datetime(2023, 12, 26, tzinfo=UTC), datetime(2024, 1, 8, tzinfo=UTC), "min")
    assert sd > datetime(2024, 1, 1, tzinfo=UTC), sd
    pos = _positions_by_day(dev_context, MERCURY, "2023-12-01", "2023-12-31")
    assert pos["2023-12-31"] == "SHORT"


def test_reference_lunar_eclipse_2022_05_16(dev_context, ephemeris) -> None:
    lonlat = _raw(ephemeris)
    full = _elongation_crossing(lonlat, datetime(2022, 5, 15, 12, tzinfo=UTC), datetime(2022, 5, 16, 12, tzinfo=UTC), 180.0)
    _, lat = lonlat("moon", [full])
    assert abs(lat[0]) < 0.5  # Moon near a node at opposition: an eclipse (total; NASA greatest ~04:11 UT)
    assert 1 <= full.hour <= 22  # far from midnight: the Day rule gives D-3..D+2
    pos = _positions_by_day(dev_context, ECLIPSE, "2022-05-01", "2022-05-31")
    short = sorted(d for d, p in pos.items() if p == "SHORT")
    assert short == [f"2022-05-{d}" for d in range(13, 19)]
    f = rules.positions(dev_context.rules.get(ECLIPSE), dev_days("2022-05-13", "2022-05-18"), dev_context.ctx).frame
    (reason,) = set(f["reason_event_id"])
    kind, sub, _, ts = sky.parse_event_id(reason)
    assert (kind, sub) == ("lunar_eclipse", "total") and abs((ts - full).total_seconds()) < 3600


def test_no_test_period_days_requested() -> None:
    for bad in (("2023-12-31", "2024-01-01"), ("2024-01-01", "2024-01-02"), ("2025-06-01", "2025-06-30")):
        with pytest.raises(ValueError, match="Test-period"):
            dev_days(*bad)
    with pytest.raises(ValueError):
        dev_days("2019-12-31", "2020-01-05")
    assert dev_days("2023-12-31", "2023-12-31")[-1] == DEV_LAST
    # Every Day index in this file comes from dev_days (one date_range call), except the synthetic
    # OHLCV index of the schema test, which is bounded to the Development period by its literals.
    tree = ast.parse(Path(__file__).read_text())
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
             and n.func.attr in ("date_range", "DatetimeIndex", "bdate_range", "period_range")]
    ranges = [ast.unparse(c) for c in calls if c.func.attr == "date_range"]
    assert len(ranges) == 2 and any("'2023-12-31'" in r for r in ranges), ranges
    for c in calls:
        if c.func.attr == "DatetimeIndex":
            assert "DEV_FIRST" in ast.unparse(c)


# =============================================================================================
# Task 11: purity guards and the test budget
# =============================================================================================


def _rules_tree() -> ast.Module:
    return ast.parse(Path(rules.__file__).read_text())


def test_rules_imports_allowed_only() -> None:
    allowed = {"__future__", "calendar", "math", "re", "collections", "dataclasses", "datetime", "types",
               "typing", "numpy", "pandas", "yaml", "astral_autopsy"}
    forbidden_project = {"sky_ephemeris", "market", "engine", "machine", "report", "seance", "export", "cli"}
    for node in ast.walk(_rules_tree()):
        if isinstance(node, ast.Import):
            mods = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0
            mods = [node.module or ""] + [f"{node.module}.{a.name}" for a in node.names]
        else:
            continue
        for m in mods:
            parts = m.split(".")
            assert parts[0] in allowed, m
            assert not set(parts) & forbidden_project, m
            if parts[0] == "astral_autopsy":
                assert parts[1:2] in ([], ["sky"]), m
            assert not (parts[0] == "numpy" and "random" in parts), m


def test_rules_has_no_io_clock_or_random() -> None:
    bad_names = {"open", "print", "input", "exec", "eval", "__import__", "Path", "logging", "random"}
    bad_attrs = {"now", "utcnow", "today", "time", "perf_counter", "monotonic", "random", "environ",
                 "getenv", "urlopen", "read_text", "write_text"}
    for node in ast.walk(_rules_tree()):
        if isinstance(node, ast.Name):
            assert node.id not in bad_names, node.id
        if isinstance(node, ast.Attribute):
            assert node.attr not in bad_attrs, ast.unparse(node)


def test_rules_has_no_exchange_or_key_code() -> None:
    src = Path(rules.__file__).read_text().lower()
    for bad in ("api_key", "apikey", "secret", "binance", "/order"):
        assert bad not in src, bad


def test_rules_does_not_touch_rule_files(rule_text: str) -> None:
    before = RULE_FILE.read_bytes()
    rules.parse_rule_file(rule_text)
    assert RULE_FILE.read_bytes() == before


# =============================================================================================
# Task 12: traceability additions
# =============================================================================================


def test_public_signatures() -> None:
    import inspect

    p = inspect.signature(rules.positions).parameters
    assert list(p) == ["rule", "days", "sky"]  # one Rule; no mode, leverage or asset (Req 1.5, 1.6)
    b = inspect.signature(rules.build_sky_context).parameters
    assert list(b) == ["ephemeris", "days", "rules", "orb"] and b["orb"].default == sky.DEFAULT_ORB_DEG
    assert b["orb"].kind is inspect.Parameter.KEYWORD_ONLY
    f = inspect.signature(rules.parse_rule_file).parameters
    assert list(f) == ["text", "source"] and f["source"].default == "<string>"


def test_comments_have_no_effect(rule_text: str, ruleset: RuleSet) -> None:
    stripped = "\n".join(line for line in rule_text.splitlines() if not line.lstrip().startswith("#"))
    assert stripped != rule_text
    assert rules.parse_rule_file(stripped, source="rules/astrologer.yaml") == ruleset


def test_parse_determinism(rule_text: str) -> None:
    assert rules.parse_rule_file(rule_text) == rules.parse_rule_file(rule_text)


def test_longitudes_identical_across_contexts(dev_context, small_context) -> None:
    a, b = dev_context.ctx, small_context.ctx
    off = (b.grid_start_s - a.grid_start_s) // 86_400
    for body in b.lons:
        assert np.array_equal(a.lons[body][off : off + len(b.lons[body])], b.lons[body])  # bit-identical


# =============================================================================================
# Task 13: engine round trip (synthetic candles only; no metric is computed or asserted)
# =============================================================================================


def test_signal_runs_through_engine(dev_signals, dev_context) -> None:
    from astral_autopsy import engine

    days = dev_context.days.rename("ts_utc")
    flat = np.full(len(days), 100.0)  # synthetic constant candles, not market data
    ohlcv = pd.DataFrame({"open": flat, "high": flat * 1.01, "low": flat * 0.99, "close": flat,
                          "volume": 1.0}, index=days)
    funding = pd.DataFrame({"funding_rate_sum": np.zeros(len(days)), "n_events": 3}, index=days)
    for rid, sig in dev_signals.items():
        spot = engine.run(ohlcv, sig.to_positions_frame(), None, engine.EngineConfig(mode="spot"))
        assert "SHORT" not in set(spot.held)
        fut = engine.run(ohlcv, sig.to_positions_frame(), funding, engine.EngineConfig(mode="futures"))
        assert len(fut.held) == len(days)


def test_test_budget_settings() -> None:
    assert EPH.max_examples <= 20 and EPH.deadline is None and MAX_EPH_DAYS <= 90
    tree = ast.parse(Path(__file__).read_text())
    for node in ast.walk(tree):
        if isinstance(node, ast.keyword) and node.arg == "max_examples":
            assert isinstance(node.value, ast.Constant) and node.value.value <= 20
