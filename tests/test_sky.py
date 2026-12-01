"""Tests for astral_autopsy.sky. Astronomy only: no market data, no trading result.

Reference dates in 2024-2025 are astronomical checks; they load no market data.
"""

from __future__ import annotations

import dataclasses
import math
from datetime import datetime, timedelta, timezone
from types import MappingProxyType, SimpleNamespace

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from astral_autopsy import sky
from astral_autopsy.sky import (
    ASPECT_ANGLES,
    DEFAULT_ORB_DEG,
    DEFAULT_PAIRS,
    ECLIPSE_TYPES,
    EVENT_KINDS,
    MOON_PHASES,
    SIGNS,
    SUBTYPES,
    SUPPORTED_BODIES,
    SkyEvent,
    make_event_id,
    parse_event_id,
)

UTC = timezone.utc


def _dt(*args: int) -> datetime:
    return datetime(*args, tzinfo=UTC)


def _ev(**over) -> SkyEvent:
    base = dict(
        kind="moon_phase", subtype="full", bodies=("moon", "sun"), ts_utc=_dt(2020, 1, 10, 19, 21, 0),
        exact_angle=180.0, orb=0.0, details={"b": 1.0, "a": "x"},
    )
    base.update(over)
    eid = over.pop("event_id", None) or make_event_id(
        base["kind"], base["subtype"], base["bodies"], base["ts_utc"]
    )
    base.pop("event_id", None)
    return SkyEvent(event_id=eid, **base)


# =============================================================================================
# Task 2: constants, event ids, SkyEvent
# =============================================================================================


def test_constants_exposed() -> None:
    assert EVENT_KINDS == (
        "moon_phase", "moon_sign_ingress", "mercury_retrograde", "aspect", "lunar_eclipse", "sun_ingress",
    )
    assert sky.KIND_MOON_PHASE == "moon_phase"
    assert sky.KIND_SUN_INGRESS == "sun_ingress"
    assert dict(MOON_PHASES) == {"new": 0.0, "first_quarter": 90.0, "full": 180.0, "last_quarter": 270.0}
    assert dict(ASPECT_ANGLES) == {
        "conjunction": 0.0, "sextile": 60.0, "square": 90.0, "trine": 120.0, "opposition": 180.0,
    }
    assert ECLIPSE_TYPES == ("penumbral", "partial", "total")
    assert sky.RETROGRADE_SUBTYPES == ("start", "end")
    assert SIGNS[0] == "aries" and SIGNS[-1] == "pisces" and len(SIGNS) == 12
    assert set(SUBTYPES) == set(EVENT_KINDS)
    assert SUBTYPES["moon_sign_ingress"] == SIGNS == SUBTYPES["sun_ingress"]
    assert SUBTYPES["aspect"] == tuple(ASPECT_ANGLES)
    assert SUPPORTED_BODIES == (
        "sun", "moon", "mercury", "venus", "mars", "jupiter", "saturn", "uranus", "neptune", "pluto",
    )
    assert DEFAULT_ORB_DEG == 3.0
    for mapping in (MOON_PHASES, ASPECT_ANGLES, SUBTYPES):
        assert isinstance(mapping, MappingProxyType)
        with pytest.raises(TypeError):
            mapping["x"] = 1  # type: ignore[index]


def test_default_pairs_exact() -> None:
    assert DEFAULT_PAIRS == (("jupiter", "venus"), ("mars", "saturn"), ("jupiter", "saturn"))
    assert isinstance(DEFAULT_PAIRS, tuple)


def test_skyevent_is_frozen() -> None:
    e = _ev()
    with pytest.raises(dataclasses.FrozenInstanceError):
        e.orb = 1.0  # type: ignore[misc]
    assert not hasattr(e, "__dict__")  # slotted


def test_skyevent_details_read_only() -> None:
    src = {"b": 1.0, "a": "x"}
    e = _ev(details=src)
    assert isinstance(e.details, MappingProxyType)
    assert list(e.details) == ["a", "b"]  # keys sorted
    with pytest.raises(TypeError):
        e.details["a"] = "y"  # type: ignore[index]
    src["a"] = "changed"
    assert e.details["a"] == "x"  # copied, not aliased


def test_skyevent_hashable_and_compares_details() -> None:
    a, b = _ev(), _ev()
    assert a == b and hash(a) == hash(b)
    c = _ev(details={"a": "x", "b": 2.0})
    assert a != c
    assert len({a, b, c}) == 2


def test_skyevent_rejects_inconsistent_id() -> None:
    with pytest.raises(ValueError, match="does not match"):
        _ev(event_id="moon_phase:new:moon+sun:20200110T192100Z")
    with pytest.raises(ValueError):
        _ev(subtype="gibbous")
    with pytest.raises(ValueError):
        _ev(kind="solar_eclipse")
    with pytest.raises(ValueError):
        _ev(kind="aspect", subtype="square", bodies=("saturn", "mars"), exact_angle=90.0)
    with pytest.raises(ValueError):
        _ev(bodies=("Moon", "sun"))


def test_skyevent_rejects_naive_or_non_utc_ts() -> None:
    eid = "moon_phase:full:moon+sun:20200110T192100Z"
    with pytest.raises(ValueError, match="timezone-aware"):
        SkyEvent(eid, datetime(2020, 1, 10, 19, 21), "moon_phase", "full", ("moon", "sun"), 180.0, 0.0, {})
    with pytest.raises(ValueError, match="must be UTC"):
        SkyEvent(
            eid, datetime(2020, 1, 10, 20, 21, tzinfo=timezone(timedelta(hours=1))),
            "moon_phase", "full", ("moon", "sun"), 180.0, 0.0, {},
        )
    with pytest.raises(ValueError, match="whole seconds"):
        SkyEvent(eid, _dt(2020, 1, 10, 19, 21, 0, 5), "moon_phase", "full", ("moon", "sun"), 180.0, 0.0, {})


_kind_subtype = st.sampled_from(EVENT_KINDS).flatmap(
    lambda k: st.tuples(st.just(k), st.sampled_from(SUBTYPES[k]))
)
_bodies = st.one_of(
    st.sampled_from(SUPPORTED_BODIES).map(lambda b: (b,)),
    st.lists(st.sampled_from(SUPPORTED_BODIES), min_size=2, max_size=2, unique=True).map(
        lambda bs: tuple(sorted(bs))
    ),
)
_second_datetimes = st.datetimes(
    min_value=datetime(1900, 1, 1), max_value=datetime(2053, 1, 1)
).map(lambda d: d.replace(microsecond=0, tzinfo=UTC))


@given(_kind_subtype, _bodies, _second_datetimes)
def test_prop_parse_event_id_roundtrip_pure(ks, bodies, ts) -> None:
    kind, subtype = ks
    eid = make_event_id(kind, subtype, bodies, ts)
    assert parse_event_id(eid) == (kind, subtype, bodies, ts)


@pytest.mark.parametrize(
    "bad",
    [
        "moon_phase-new-moon+sun-20200110T192100Z",  # wrong separators
        "moon_phase:new:moon,sun:20200110T192100Z",
        "solar_eclipse:total:moon+sun:20200110T192100Z",  # unknown kind
        "moon_phase:square:moon+sun:20200110T192100Z",  # wrong subtype for kind
        "aspect:square:saturn+mars:20200110T192100Z",  # unsorted bodies
        "aspect:square:mars+mars:20200110T192100Z",  # same body
        "aspect:square:mars+vulcan:20200110T192100Z",  # unknown body
        "moon_phase:new:moon+sun:20250230T000000Z",  # bad date
        "moon_phase:new:moon+sun:20200110T246000Z",  # bad time
        "moon_phase:new:moon+sun:20200110T192100Z trailing",  # trailing text
        "moon_phase:new:moon+sun:20200110T192100Z\n",  # trailing newline
        "moon_phase:new:moon+sun:20200110T192100",  # no Z
        "",
    ],
)
def test_parse_event_id_rejects_malformed(bad: str) -> None:
    with pytest.raises(ValueError) as info:
        parse_event_id(bad)
    assert repr(bad) in str(info.value)


def test_event_id_has_no_extra_fields() -> None:
    ts = _dt(2020, 12, 21, 18, 20, 59, 999999)
    eid = make_event_id("aspect", "conjunction", ("jupiter", "saturn"), ts)
    assert eid == "aspect:conjunction:jupiter+saturn:20201221T182059Z"
    assert eid.count(":") == 3
    # Same four fields from different call sites give the same id.
    assert eid == make_event_id("aspect", "conjunction", ("jupiter", "saturn"), ts.replace(microsecond=0))


# =============================================================================================
# Task 3: angle helpers and aspect_orb (pure)
# =============================================================================================

_any_float = st.one_of(
    st.floats(allow_nan=False, allow_infinity=False, min_value=-1e12, max_value=1e12),
    st.sampled_from([-1e-14, -0.0, 0.0, 360.0, 720.0, -360.0, 359.99999999999994, 1e15, -1e15, 1e-300, -1e-300]),
)
_lon = st.floats(min_value=0.0, max_value=360.0, exclude_max=True, allow_nan=False)
_angle = st.sampled_from(tuple(ASPECT_ANGLES.values()))


@given(_any_float)
def test_prop_norm360_half_open(x: float) -> None:
    y = sky._norm360(x)
    assert isinstance(y, float)
    assert 0.0 <= y < 360.0
    assert math.copysign(1.0, y) == 1.0  # never -0.0
    arr = sky._norm360(np.array([x, -1e-14, 360.0]))
    assert np.all((arr >= 0.0) & (arr < 360.0))


def test_norm360_edge_values() -> None:
    assert sky._norm360(-1e-14) == 0.0
    assert sky._norm360(360.0) == 0.0
    assert sky._norm360(720.0) == 0.0
    assert sky._norm360(-90.0) == 270.0
    assert sky._norm360(370.5) == 10.5


@given(_any_float)
def test_prop_wrap180_range(x: float) -> None:
    y = sky._wrap180(x)
    assert -180.0 < y <= 180.0
    if -180.0 < x <= 180.0:
        assert y == x  # in-range values pass through exactly
    elif abs(x) < 1e6:
        assert math.isclose(math.remainder(y - x, 360.0), 0.0, abs_tol=1e-6)


def test_wrap180_edges() -> None:
    assert sky._wrap180(180.0) == 180.0
    assert sky._wrap180(-180.0) == 180.0
    assert sky._wrap180(540.0) == 180.0
    assert sky._wrap180(359.0) == -1.0
    assert sky._wrap180(-1e-14) == -1e-14


@given(_lon, _lon, _angle)
def test_prop_aspect_orb_symmetric(a: float, b: float, angle: float) -> None:
    assert sky.aspect_orb(a, b, angle) == sky.aspect_orb(b, a, angle)


@given(_lon, _lon, _angle, st.integers(-10, 10), st.integers(-10, 10))
def test_prop_aspect_orb_bounds_and_periodic(a: float, b: float, angle: float, ka: int, kb: int) -> None:
    orb = sky.aspect_orb(a, b, angle)
    assert 0.0 <= orb <= 180.0
    shifted = sky.aspect_orb(a + 360.0 * ka, b + 360.0 * kb, angle)
    assert abs(shifted - orb) <= 1e-9


def test_aspect_orb_hand_cases() -> None:
    assert sky.aspect_orb(10, 350, 0) == 20
    assert sky.aspect_orb(0, 180, 180) == 0
    assert sky.aspect_orb(0, 90, 90) == 0
    assert sky.aspect_orb(359, 61, 60) == 2
    assert sky.aspect_orb(0, 270, 90) == 0
    assert sky.aspect_orb(0, 0, 180) == 180


@pytest.mark.parametrize(
    "args",
    [(math.nan, 0, 0), (0, math.inf, 0), (-math.inf, 0, 90), (0, 0, 45), (0, 0, 30.0), (0, 0, True), ("1", 0, 0)],
)
def test_aspect_orb_rejects_bad_input(args) -> None:
    with pytest.raises(ValueError):
        sky.aspect_orb(*args)


# =============================================================================================
# Task 4: time, frame and coverage helpers
# =============================================================================================


def _stub_kernel(spans, *, explode: bool = True):
    """Object with only ``.spk.segments``; touching positions raises."""

    class _Stub:
        spk = SimpleNamespace(segments=[SimpleNamespace(start_jd=a, end_jd=b) for a, b in spans])

        def __getitem__(self, key):
            raise AssertionError(f"stub ephemeris: position lookup {key!r} attempted")

        def __getattr__(self, name):
            raise AssertionError(f"stub ephemeris: attribute {name!r} accessed")

    return _Stub()


def _expected_coverage(segments) -> tuple[datetime, datetime]:
    from skyfield.api import load

    ts = load.timescale(builtin=True)
    lo = max(s.start_jd for s in segments) + sky.COVERAGE_MARGIN_DAYS
    hi = min(s.end_jd for s in segments) - sky.COVERAGE_MARGIN_DAYS
    a = ts.tdb_jd(lo).utc_datetime()
    b = ts.tdb_jd(hi).utc_datetime()
    if a.microsecond:
        a = a.replace(microsecond=0) + timedelta(seconds=1)
    return a, b.replace(microsecond=0)


def test_coverage_from_segments(ephemeris) -> None:
    start, end = sky.coverage(ephemeris)
    assert (start, end) == _expected_coverage(ephemeris.spk.segments)
    assert start.year == 1899 and end.year == 2053
    for d in (start, end):
        assert d.utcoffset() == timedelta(0) and d.microsecond == 0


def test_coverage_with_stub_kernel() -> None:
    spans = [(2440000.5, 2460000.5), (2441000.25, 2459000.75), (2439000.0, 2470000.0)]
    stub = _stub_kernel(spans)
    start, end = sky.coverage(stub)
    assert (start, end) == _expected_coverage(stub.spk.segments)
    assert start.year == 1971 and end.year == 2020


_FIXED_INSTANTS = [
    _dt(2020, 1, 1), _dt(2021, 6, 10, 10, 43, 7), _dt(2023, 3, 20, 21, 24, 0), _dt(2026, 12, 31, 23, 59, 59),
]


def test_ecliptic_longitude_matches_skyfield(ephemeris) -> None:
    from skyfield.api import load
    from skyfield.framelib import ecliptic_frame

    ts = load.timescale(builtin=True)
    keys = {"sun": "sun", "moon": "moon", "mercury": "mercury", "venus": "venus",
            "mars": "mars barycenter", "jupiter": "jupiter barycenter", "saturn": "saturn barycenter",
            "uranus": "uranus barycenter", "neptune": "neptune barycenter", "pluto": "pluto barycenter"}
    earth = ephemeris["earth"]
    for t in _FIXED_INSTANTS:
        for body in SUPPORTED_BODIES:
            app = earth.at(ts.from_datetime(t)).observe(ephemeris[keys[body]]).apparent()
            lat, lon, _ = app.ecliptic_latlon(epoch="date")
            got = sky.ecliptic_longitude(ephemeris, body, t)
            assert 0.0 <= got < 360.0
            assert abs(sky._wrap180(got - lon.degrees)) < 1e-9, (body, t)


def test_moon_phase_angle_matches_almanac(ephemeris) -> None:
    from skyfield import almanac
    from skyfield.api import load

    ts = load.timescale(builtin=True)
    for t in _FIXED_INSTANTS:
        ref = almanac.moon_phase(ephemeris, ts.from_datetime(t)).degrees
        assert abs(sky._wrap180(sky.moon_phase_angle(ephemeris, t) - ref)) < 1e-9


@settings(max_examples=20, deadline=None)
@given(st.datetimes(min_value=datetime(1900, 1, 1), max_value=datetime(2053, 1, 1)))
def test_prop_moon_phase_angle_in_range(ephemeris, t: datetime) -> None:
    x = sky.moon_phase_angle(ephemeris, t.replace(tzinfo=UTC))
    assert isinstance(x, float) and 0.0 <= x < 360.0


def test_single_instant_functions_validate_t(ephemeris) -> None:
    naive = datetime(2020, 1, 1)
    cet = datetime(2020, 1, 1, tzinfo=timezone(timedelta(hours=1)))
    outside = _dt(2060, 1, 1)
    before = _dt(1890, 1, 1)
    calls = [
        lambda t: sky.moon_phase_angle(ephemeris, t),
        lambda t: sky.ecliptic_longitude(ephemeris, "mars", t),
    ]
    for call in calls:
        with pytest.raises(ValueError, match="timezone-aware"):
            call(naive)
        with pytest.raises(ValueError, match="must be UTC"):
            call(cet)
        for t in (outside, before):
            with pytest.raises(ValueError, match="coverage"):
                call(t)
        with pytest.raises(TypeError):
            call("2020-01-01")
    with pytest.raises(ValueError, match="unknown body"):
        sky.ecliptic_longitude(ephemeris, "Mars", _dt(2020, 1, 1))


# =============================================================================================
# Task 5: detect validation (stub ephemeris: positions cannot be computed)
# =============================================================================================

# TDB JD 2440000.5 .. 2470000.5 is 1968-05-24 .. 2050-07-14.
_STUB_SPANS = [(2440000.5, 2470000.5)]


@pytest.fixture
def stub():
    return _stub_kernel(_STUB_SPANS)


def test_detect_rejects_naive_t0(stub) -> None:
    with pytest.raises(ValueError, match=r"t0.*timezone-aware UTC datetime required"):
        sky.detect(stub, datetime(2020, 1, 1), _dt(2020, 2, 1))


def test_detect_rejects_naive_t1(stub) -> None:
    with pytest.raises(ValueError, match=r"t1.*timezone-aware UTC datetime required"):
        sky.detect(stub, _dt(2020, 1, 1), datetime(2020, 2, 1))


def test_detect_rejects_non_utc_offset(stub) -> None:
    cet = timezone(timedelta(hours=1))
    with pytest.raises(ValueError, match=r"t0 must be UTC.*1:00:00"):
        sky.detect(stub, datetime(2020, 1, 1, tzinfo=cet), _dt(2020, 2, 1))
    with pytest.raises(ValueError, match=r"t1 must be UTC"):
        sky.detect(stub, _dt(2020, 1, 1), datetime(2020, 2, 1, tzinfo=timezone(timedelta(hours=-5))))


def test_detect_accepts_other_zero_offset_tzinfo() -> None:
    from zoneinfo import ZoneInfo

    # Validation passes, so the stub is touched for positions and raises AssertionError.
    stub = _stub_kernel(_STUB_SPANS)
    with pytest.raises(AssertionError, match="stub ephemeris"):
        sky.detect(stub, datetime(2020, 1, 1, tzinfo=ZoneInfo("UTC")), _dt(2020, 1, 2), pairs=())


@pytest.mark.parametrize("bad", ["2020-01-01", 1577836800, None, datetime(2020, 1, 1).date()])
def test_detect_rejects_non_datetime(stub, bad) -> None:
    with pytest.raises(TypeError, match="t0"):
        sky.detect(stub, bad, _dt(2020, 2, 1))
    with pytest.raises(TypeError, match="t1"):
        sky.detect(stub, _dt(2020, 1, 1), bad)


_stub_dt = st.datetimes(min_value=datetime(1960, 1, 1), max_value=datetime(2060, 1, 1)).map(
    lambda d: d.replace(tzinfo=UTC)
)


@given(_stub_dt, _stub_dt)
def test_prop_rejects_bad_ranges(t0: datetime, t1: datetime) -> None:
    stub = _stub_kernel(_STUB_SPANS)
    cov0, cov1 = sky.coverage(stub)
    if t0 >= t1:
        with pytest.raises(ValueError) as info:
            sky.detect(stub, t0, t1)
        assert t0.isoformat() in str(info.value) and t1.isoformat() in str(info.value)
    elif t0 < cov0 or t1 > cov1:
        with pytest.raises(ValueError) as info:
            sky.detect(stub, t0, t1)
        msg = str(info.value)
        for d in (t0, t1, cov0, cov1):
            assert d.isoformat() in msg
    else:
        # Valid range: validation passes and the stub refuses the first position lookup.
        with pytest.raises(AssertionError, match="stub ephemeris"):
            sky.detect(stub, t0, t1, pairs=())


@pytest.mark.parametrize(
    "pairs",
    [
        [("mars", "vulcan")],
        [("Mars", "saturn")],
        [("mars", "mars")],
        [("mars", "saturn", "venus")],
        [("mars",)],
        "mars",
        ["ms"],
        [("mars", "saturn"), ("jupiter", 3)],
        42,
    ],
)
def test_detect_rejects_bad_pairs(stub, pairs) -> None:
    with pytest.raises(ValueError) as info:
        sky.detect(stub, _dt(2020, 1, 1), _dt(2020, 2, 1), pairs=pairs)
    msg = str(info.value)
    assert "supported" in msg
    if isinstance(pairs, list):
        bad = next(p for p in pairs if p not in ([("mars", "saturn")]))
        assert repr(bad) in msg


@pytest.mark.parametrize("orb", [0, 30, -1, 30.0001, math.nan, math.inf, -math.inf, True, "3", None])
def test_detect_rejects_bad_orb(stub, orb) -> None:
    with pytest.raises(ValueError, match=r"orb must be > 0 and < 30 degrees"):
        sky.detect(stub, _dt(2020, 1, 1), _dt(2020, 2, 1), orb=orb)


def test_validation_order(stub) -> None:
    naive = datetime(2020, 1, 1)
    # awareness of t0 before everything else
    with pytest.raises(ValueError, match="t0"):
        sky.detect(stub, naive, datetime(2019, 1, 1), pairs=[("x", "y")], orb=-1)
    # awareness of t1 before ordering, coverage, pairs, orb
    with pytest.raises(ValueError, match="t1.*timezone-aware"):
        sky.detect(stub, _dt(2100, 1, 1), datetime(2019, 1, 1), pairs=[("x", "y")], orb=-1)
    # t0 < t1 before coverage
    with pytest.raises(ValueError, match="earlier than"):
        sky.detect(stub, _dt(2100, 1, 1), _dt(2099, 1, 1), pairs=[("x", "y")], orb=-1)
    # coverage before pairs
    with pytest.raises(ValueError, match="coverage"):
        sky.detect(stub, _dt(2020, 1, 1), _dt(2099, 1, 1), pairs=[("x", "y")], orb=-1)
    # pairs before orb
    with pytest.raises(ValueError, match="bad pair entry"):
        sky.detect(stub, _dt(2020, 1, 1), _dt(2020, 2, 1), pairs=[("x", "y")], orb=-1)
    with pytest.raises(ValueError, match="orb must be"):
        sky.detect(stub, _dt(2020, 1, 1), _dt(2020, 2, 1), pairs=[("mars", "saturn")], orb=-1)


def test_validation_computes_no_positions(stub) -> None:
    # Each call fails validation; the stub raises AssertionError if any position were requested.
    bad_calls = [
        dict(t0=datetime(2020, 1, 1), t1=_dt(2020, 2, 1)),
        dict(t0=_dt(2020, 2, 1), t1=_dt(2020, 1, 1)),
        dict(t0=_dt(1950, 1, 1), t1=_dt(2020, 1, 1)),
        dict(t0=_dt(2020, 1, 1), t1=_dt(2020, 2, 1), pairs=[("sun", "sun")]),
        dict(t0=_dt(2020, 1, 1), t1=_dt(2020, 2, 1), orb=0),
    ]
    for kw in bad_calls:
        t0, t1 = kw.pop("t0"), kw.pop("t1")
        with pytest.raises(ValueError):
            sky.detect(stub, t0, t1, **kw)


def test_detect_does_not_mutate_arguments(ephemeris) -> None:
    pairs = [["saturn", "mars"], ["moon", "sun"]]
    before = [list(p) for p in pairs]
    t0, t1 = _dt(2020, 3, 1), _dt(2020, 3, 5)
    sky.detect(ephemeris, t0, t1, pairs=pairs)
    assert pairs == before
    assert (t0, t1) == (_dt(2020, 3, 1), _dt(2020, 3, 5))


def test_detect_accepts_generator_pairs(ephemeris) -> None:
    gen = (p for p in [("mars", "saturn")])
    assert isinstance(sky.detect(ephemeris, _dt(2020, 3, 1), _dt(2020, 3, 2), pairs=gen), list)


# =============================================================================================
# Task 6: anchored grid and root refinement (synthetic functions, no ephemeris)
# =============================================================================================

_PERIOD = 3.7  # days; roots of sin(2 pi x / P) at x = k P / 2


def _sine(x):
    return np.sin(2.0 * np.pi * np.asarray(x, dtype=float) / _PERIOD)


def _roots_in(fn, x0: float, x1: float, max_abs=None) -> np.ndarray:
    grid = sky._grid(x0, x1)
    g = fn(grid)
    cells = sky._sign_change_cells(g, max_abs)
    return sky._refine(fn, grid[cells], grid[cells + 1])


def test_grid_is_anchored_and_padded() -> None:
    g = sky._grid(10.1, 20.3)
    assert g[0] <= 10.1 - sky.SEARCH_PAD_DAYS and g[-1] >= 20.3 + sky.SEARCH_PAD_DAYS
    assert np.all(np.diff(g) == sky.GRID_STEP_DAYS)
    assert np.all(np.mod(g, sky.GRID_STEP_DAYS) == 0.0)
    assert set(sky._grid(12.0, 15.0)) <= set(g)


def test_refine_accuracy() -> None:
    roots = _roots_in(_sine, 7000.0, 7060.0)
    expected = np.round(roots / (_PERIOD / 2)) * (_PERIOD / 2)
    assert roots.size >= 30
    assert np.max(np.abs(roots - expected)) * 86400.0 < 1.0
    # A wrapped linear ramp (like a longitude): lon = 13.2 deg/day, roots at the 30 deg boundaries.
    rate = 13.2

    def ramp_minus_boundary(x, b):
        return sky._wrap180(sky._norm360(rate * x) - b)

    grid = sky._grid(100.0, 130.0)
    lon = sky._norm360(rate * grid)
    s_idx = np.floor(lon / 30.0).astype(int)
    cells = np.nonzero(s_idx[:-1] != s_idx[1:])[0]
    b = 30.0 * s_idx[cells + 1]
    r = sky._refine(lambda x: ramp_minus_boundary(x, b), grid[cells], grid[cells + 1])
    assert r.size > 10
    exact = np.array([(np.ceil(rate * lo / 30.0) * 30.0) / rate for lo in grid[cells]])
    assert np.max(np.abs(r - exact)) * 86400.0 < 1.0


@given(
    st.floats(min_value=-5000.0, max_value=5000.0),
    st.floats(min_value=0.0, max_value=7.0),
    st.floats(min_value=0.0, max_value=7.0),
    st.floats(min_value=0.0, max_value=7.0),
    st.floats(min_value=0.0, max_value=7.0),
)
def test_prop_refine_independent_of_range(base, pad_a0, pad_a1, pad_b0, pad_b1) -> None:
    core0, core1 = base, base + 10.0
    ra = _roots_in(_sine, core0 - pad_a0, core1 + pad_a1)
    rb = _roots_in(_sine, core0 - pad_b0, core1 + pad_b1)
    in_a = ra[(ra >= core0) & (ra < core1)]
    in_b = rb[(rb >= core0) & (rb < core1)]
    assert in_a.size > 0
    assert in_a.tobytes() == in_b.tobytes()  # bit-identical


def _edge_from_root(fn, root: float, threshold: float, direction: int) -> float:
    """Window edge as in design item 5: walk the anchored grid outward from the root to the first
    sample with |fn| > threshold; bracket between it and the previous inside point (or the root)."""
    step = sky.GRID_STEP_DAYS
    h = lambda x: np.abs(fn(x)) - threshold  # noqa: E731
    k = math.floor(root / step) + (1 if direction > 0 else 0)
    inside = root
    while True:
        x = k * step
        if (x - root) * direction > 0:
            if h(np.array([x]))[0] > 0:
                break
            inside = x
        k += direction
    lo, hi = sorted((inside, x))
    return float(sky._refine(h, [lo], [hi])[0])


@given(
    st.integers(min_value=0, max_value=50),
    st.floats(min_value=0.01, max_value=0.9),
    st.floats(min_value=0.01, max_value=0.9),
)
def test_prop_refine_threshold_monotonic(k: int, o1: float, o2: float) -> None:
    o1, o2 = sorted((o1, o2))
    root = k * _PERIOD / 2
    enter1, leave1 = (_edge_from_root(_sine, root, o1, d) for d in (-1, 1))
    enter2, leave2 = (_edge_from_root(_sine, root, o2, d) for d in (-1, 1))
    assert enter2 <= enter1 <= root <= leave1 <= leave2
    # And the edges are where |sin| equals the threshold.
    half = math.asin(o1) * _PERIOD / (2 * math.pi)
    assert abs((leave1 - root) - half) * 86400 < 1.0 and abs((root - enter1) - half) * 86400 < 1.0


def test_root_on_grid_point() -> None:
    # Root exactly at a sample: f(x) = x - 50.25 (50.25 is a grid point), and the decreasing case.
    for sign in (1.0, -1.0):
        fn = lambda x: sign * (np.asarray(x, dtype=float) - 50.25)  # noqa: E731
        grid = sky._grid(45.0, 55.0)
        assert 50.25 in grid
        cells = sky._sign_change_cells(fn(grid))
        assert cells.size == 1
        root = sky._refine(fn, grid[cells], grid[cells + 1])
        assert root[0] == 50.25


def test_wrap_jump_is_not_a_root() -> None:
    # g = wrap180(D - T) jumps by ~360 where D = T + 180; that sign change must be rejected.
    rate = 20.0  # deg/day: D = 90 at x = 4.5 + 18 k, jumps (D = 270) at x = 13.5 + 18 k
    target = 90.0
    grid = sky._grid(0.0, 72.0)
    g = sky._wrap180(sky._norm360(rate * grid) - target)
    all_cells = sky._sign_change_cells(g)
    good_cells = sky._sign_change_cells(g, max_abs=45.0)
    assert all_cells.size > good_cells.size  # the jumps exist in the raw signal
    roots = sky._refine(
        lambda x: sky._wrap180(sky._norm360(rate * x) - target), grid[good_cells], grid[good_cells + 1]
    )
    # Every accepted root is a true crossing of D = 90 deg.
    assert np.all(np.abs(sky._wrap180(sky._norm360(rate * roots) - target)) < 1e-6)
    assert all_cells.size - good_cells.size == 4  # jumps at 13.5, 31.5, 49.5, 67.5
    assert np.allclose(roots, [4.5, 22.5, 40.5, 58.5], atol=1e-9)


# =============================================================================================
# Task 7: moon phases and the shared event pipeline (ephemeris)
# Budget (Req 14): max_examples <= 20, ranges <= 90 days, deadline=None.
# =============================================================================================

# Fixed lower/upper bounds inside de421 coverage (1899-07-30 .. 2053-10-06), so the strategy is
# independent of the fixture; test_coverage_from_segments pins the real coverage.
_EPH_MIN = datetime(1900, 1, 1)
_EPH_MAX = datetime(2053, 6, 1)
_MAX_SPAN = timedelta(days=90)

_eph_t0 = st.datetimes(min_value=_EPH_MIN, max_value=_EPH_MAX).map(lambda d: d.replace(tzinfo=UTC))
_span = st.timedeltas(min_value=timedelta(seconds=1), max_value=_MAX_SPAN)
_moon_weighted_body = st.one_of(st.just("moon"), st.sampled_from(SUPPORTED_BODIES))
_pair = st.lists(_moon_weighted_body, min_size=2, max_size=2, unique=True).map(tuple)
_pair_list = st.lists(_pair, max_size=3)
_orb = st.floats(min_value=0.01, max_value=29.99)

EPH = settings(max_examples=15, deadline=None)
EPH_MULTI = settings(max_examples=10, deadline=None)


def _circ(a: float, b: float) -> float:
    return abs(sky._wrap180(a - b))


@EPH
@given(_eph_t0, _span, _pair_list, _orb)
def test_prop_sorted(ephemeris, t0, span, pairs, orb) -> None:
    ev = sky.detect(ephemeris, t0, t0 + span, pairs=pairs, orb=orb)
    keys = [(e.ts_utc, e.kind, e.subtype, e.bodies) for e in ev]
    assert keys == sorted(keys)


@EPH
@given(_eph_t0, _span, _pair_list)
def test_prop_no_duplicates(ephemeris, t0, span, pairs) -> None:
    ev = sky.detect(ephemeris, t0, t0 + span, pairs=pairs)
    assert len({e.event_id for e in ev}) == len(ev)
    assert len(set(ev)) == len(ev)


@EPH
@given(_eph_t0, _span, _pair_list)
def test_prop_in_range(ephemeris, t0, span, pairs) -> None:
    t1 = t0 + span
    ev = sky.detect(ephemeris, t0, t1, pairs=pairs)
    assert all(t0 <= e.ts_utc < t1 for e in ev)


@EPH
@given(_eph_t0, _span, _pair_list)
def test_prop_utc_only(ephemeris, t0, span, pairs) -> None:
    for e in sky.detect(ephemeris, t0, t0 + span, pairs=pairs):
        assert e.ts_utc.tzinfo is not None
        assert e.ts_utc.utcoffset() == timedelta(0)
        assert e.ts_utc.microsecond == 0
        assert e.kind in EVENT_KINDS and e.subtype in SUBTYPES[e.kind]


@EPH
@given(_eph_t0, _span, _pair_list)
def test_prop_event_id_roundtrip(ephemeris, t0, span, pairs) -> None:
    for e in sky.detect(ephemeris, t0, t0 + span, pairs=pairs):
        assert parse_event_id(e.event_id) == (e.kind, e.subtype, e.bodies, e.ts_utc.replace(microsecond=0))


@EPH_MULTI
@given(_eph_t0, _span, _pair_list, _orb)
def test_prop_determinism_in_process(ephemeris, t0, span, pairs, orb) -> None:
    a = sky.detect(ephemeris, t0, t0 + span, pairs=pairs, orb=orb)
    b = sky.detect(ephemeris, t0, t0 + span, pairs=list(reversed(pairs)), orb=orb)
    c = sky.detect(ephemeris, t0, t0 + span, pairs=pairs, orb=orb)
    assert a == c
    assert [(e.event_id, e.ts_utc, dict(e.details)) for e in a] == [
        (e.event_id, e.ts_utc, dict(e.details)) for e in c
    ]
    assert a == b  # pair order in the list does not matter either


@EPH_MULTI
@given(_eph_t0, _span, st.floats(min_value=0.0, max_value=1.0), _pair_list)
def test_prop_range_additivity(ephemeris, t0, span, frac, pairs) -> None:
    t1 = t0 + span
    tm = t0 + span * frac
    if not t0 < tm < t1:
        tm = t0 + (t1 - t0) / 2
        if not t0 < tm < t1:
            return  # one-microsecond span cannot be split
    whole = sky.detect(ephemeris, t0, t1, pairs=pairs)
    parts = sky.detect(ephemeris, t0, tm, pairs=pairs) + sky.detect(ephemeris, tm, t1, pairs=pairs)
    assert [e.event_id for e in parts] == [e.event_id for e in whole]
    assert parts == whole  # stricter design claim: full events equal, details included


def test_detect_empty_range_returns_empty(ephemeris) -> None:
    # 2020-01-05 12:00:00..12:00:05 UTC: between the first quarter (01-03) and the full moon (01-10),
    # and no ingress within these five seconds.
    assert sky.detect(ephemeris, _dt(2020, 1, 5, 12, 0, 0), _dt(2020, 1, 5, 12, 0, 5), pairs=()) == []


def _phases(events):
    return [e for e in events if e.kind == "moon_phase"]


@EPH
@given(_eph_t0, _span)
def test_prop_moon_phase_exact_angles(ephemeris, t0, span) -> None:
    for e in _phases(sky.detect(ephemeris, t0, t0 + span, pairs=())):
        assert e.exact_angle in {0.0, 90.0, 180.0, 270.0}
        assert e.exact_angle == MOON_PHASES[e.subtype]
        assert e.bodies == ("moon", "sun") and e.orb == 0.0


@EPH
@given(_eph_t0, _span)
def test_prop_moon_phase_matches_sky(ephemeris, t0, span) -> None:
    for e in _phases(sky.detect(ephemeris, t0, t0 + span, pairs=())):
        assert _circ(sky.moon_phase_angle(ephemeris, e.ts_utc), e.exact_angle) <= 0.05


def test_moon_phases_cyclic_order(ephemeris) -> None:
    ev = _phases(sky.detect(ephemeris, _dt(2020, 1, 1), _dt(2021, 1, 1), pairs=()))
    order = list(MOON_PHASES)
    subs = [e.subtype for e in ev]
    assert len(subs) >= 49
    for a, b in zip(subs, subs[1:]):
        assert order.index(b) == (order.index(a) + 1) % 4
    gaps = [(b.ts_utc - a.ts_utc).total_seconds() / 86400 for a, b in zip(ev, ev[1:])]
    assert min(gaps) > 5.5 and max(gaps) < 8.5


def test_moon_phases_match_almanac_2020(ephemeris) -> None:
    from skyfield import almanac
    from skyfield.api import load
    from skyfield.searchlib import find_discrete

    ts = load.timescale(builtin=True)
    t0, t1 = _dt(2020, 1, 1), _dt(2021, 1, 1)
    times, codes = find_discrete(ts.from_datetime(t0), ts.from_datetime(t1), almanac.moon_phases(ephemeris))
    ref = list(zip(times.utc_datetime(), codes))
    ours = _phases(sky.detect(ephemeris, t0, t1, pairs=()))
    assert len(ours) == len(ref) == 50
    names = list(MOON_PHASES)
    for e, (rt, code) in zip(ours, ref):
        assert e.subtype == names[int(code)]
        assert abs((e.ts_utc - rt).total_seconds()) < 1.0, (e.event_id, rt)


def test_reference_new_moon_2024_04_08(ephemeris) -> None:
    # Published: new moon (total solar eclipse day) 2024-04-08 18:21 UTC.
    ev = [e for e in _phases(sky.detect(ephemeris, _dt(2024, 4, 7), _dt(2024, 4, 10), pairs=()))
          if e.subtype == "new"]
    assert len(ev) == 1
    assert abs((ev[0].ts_utc - _dt(2024, 4, 8, 18, 21)).total_seconds()) <= 180


# =============================================================================================
# Task 8: Moon and Sun sign ingress
# =============================================================================================

_INGRESS_BODY = {"moon_sign_ingress": "moon", "sun_ingress": "sun"}


@EPH
@given(_eph_t0, _span)
def test_prop_ingress_boundaries(ephemeris, t0, span) -> None:
    ev = [e for e in sky.detect(ephemeris, t0, t0 + span, pairs=()) if e.kind in _INGRESS_BODY]
    for e in ev:
        body = _INGRESS_BODY[e.kind]
        assert e.bodies == (body,) and e.orb == 0.0
        idx = SIGNS.index(e.subtype)
        assert e.exact_angle == 30.0 * idx
        assert e.details["sign_index"] == idx and e.details["from_sign"] == SIGNS[(idx - 1) % 12]
        assert _circ(sky.ecliptic_longitude(ephemeris, body, e.ts_utc), e.exact_angle) <= 0.05
        before = sky.ecliptic_longitude(ephemeris, body, e.ts_utc - timedelta(hours=1))
        assert int(before // 30) == (idx - 1) % 12


def test_ingress_wrap_to_aries_once(ephemeris) -> None:
    # Sun reaches 0 deg at the March equinox 2020 (2020-03-20 03:50 UTC, published). The Moon reaches
    # 0 deg on 2020-03-24 near 01:00 UTC (raw Skyfield longitudes: 359.52 deg at 00:00, 11.39 deg a
    # day later), the day of the 2020-03-24 new moon in early Aries.
    ev = sky.detect(ephemeris, _dt(2020, 3, 14), _dt(2020, 3, 26), pairs=())
    sun_aries = [e for e in ev if e.kind == "sun_ingress" and e.subtype == "aries"]
    moon_aries = [e for e in ev if e.kind == "moon_sign_ingress" and e.subtype == "aries"]
    assert len(sun_aries) == 1 and len(moon_aries) == 1
    assert sun_aries[0].ts_utc.date() == _dt(2020, 3, 20).date()
    assert moon_aries[0].ts_utc.date() == _dt(2020, 3, 24).date()
    for e in sun_aries + moon_aries:
        assert e.exact_angle == 0.0 and e.details["from_sign"] == "pisces"
    assert [e.subtype for e in ev if e.kind == "sun_ingress"] == ["aries"]


def test_sun_ingress_matches_seasons_2020_2023(ephemeris) -> None:
    from skyfield import almanac
    from skyfield.api import load
    from skyfield.searchlib import find_discrete

    ts = load.timescale(builtin=True)
    t0, t1 = _dt(2020, 1, 1), _dt(2024, 1, 1)
    times, codes = find_discrete(ts.from_datetime(t0), ts.from_datetime(t1), almanac.seasons(ephemeris))
    season_sign = {0: "aries", 1: "cancer", 2: "libra", 3: "capricorn"}
    sun = [e for e in sky.detect(ephemeris, t0, t1, pairs=()) if e.kind == "sun_ingress"]
    assert len(sun) == 48
    by_sign: dict[str, list[datetime]] = {}
    for e in sun:
        by_sign.setdefault(e.subtype, []).append(e.ts_utc)
    ref: dict[str, list[datetime]] = {}
    for t, c in zip(times.utc_datetime(), codes):
        ref.setdefault(season_sign[int(c)], []).append(t)
    for sign, ref_times in ref.items():
        assert len(ref_times) == 4
        for a, b in zip(by_sign[sign], ref_times):
            assert abs((a - b).total_seconds()) < 1.0, (sign, a, b)


def test_reference_march_equinox_2024(ephemeris) -> None:
    # Published: March equinox 2024-03-20 03:06 UTC.
    ev = [e for e in sky.detect(ephemeris, _dt(2024, 3, 19), _dt(2024, 3, 21), pairs=())
          if e.kind == "sun_ingress"]
    assert len(ev) == 1 and ev[0].subtype == "aries"
    assert abs((ev[0].ts_utc - _dt(2024, 3, 20, 3, 6)).total_seconds()) <= 120


def test_moon_ingress_count_2020(ephemeris) -> None:
    # One ingress every sidereal month / 12 (27.32 d / 12 = 2.28 d): 366 / 2.28 = about 161 in 2020.
    ev = [e for e in sky.detect(ephemeris, _dt(2020, 1, 1), _dt(2021, 1, 1), pairs=())
          if e.kind == "moon_sign_ingress"]
    assert 158 <= len(ev) <= 163
    for a, b in zip(ev, ev[1:]):
        assert SIGNS.index(b.subtype) == (SIGNS.index(a.subtype) + 1) % 12
        assert 1.5 < (b.ts_utc - a.ts_utc).total_seconds() / 86400 < 3.2
