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


# =============================================================================================
# Task 9: Mercury stations and is_retrograde
# =============================================================================================


def _stations(events):
    return [e for e in events if e.kind == "mercury_retrograde"]


def _raw_lon_hourly(ephemeris, key: str, t0: datetime, t1: datetime):
    """Independent brute force: hourly raw Skyfield longitudes via ecliptic_latlon(epoch='date').

    Uses none of sky.py's search code (no grid, no _refine, no frame_latlon path).
    """
    from skyfield.api import load

    ts = load.timescale(builtin=True)
    hours = int((t1 - t0).total_seconds() // 3600) + 1
    t = ts.utc(t0.year, t0.month, t0.day, t0.hour + np.arange(hours))
    _, lon, _ = ephemeris["earth"].at(t).observe(ephemeris[key]).apparent().ecliptic_latlon(epoch="date")
    return t.utc_datetime(), lon.degrees


def _brute_mercury_stations(ephemeris, t0: datetime, t1: datetime):
    """(subtype, hour) of each sign change of the hourly longitude step, wrap-safe."""
    times, lon = _raw_lon_hourly(ephemeris, "mercury", t0, t1)
    step = (np.asarray(lon[1:]) - np.asarray(lon[:-1]) + 180.0) % 360.0 - 180.0
    out = []
    for i in np.nonzero((step[:-1] >= 0) != (step[1:] >= 0))[0]:
        out.append(("start" if step[i] >= 0 else "end", times[i + 1]))
    return out


@EPH
@given(_eph_t0, _span)
def test_prop_retrograde_alternates(ephemeris, t0, span) -> None:
    st_ = _stations(sky.detect(ephemeris, t0, t0 + span, pairs=()))
    subs = [e.subtype for e in st_]
    for a, b in zip(subs, subs[1:]):
        assert a != b
    for e in st_:
        assert e.bodies == ("mercury",) and e.orb == 0.0
        assert _circ(sky.ecliptic_longitude(ephemeris, "mercury", e.ts_utc), e.exact_angle) <= 0.05
        assert e.details["sign"] == SIGNS[int(e.exact_angle // 30)]


def _daily_change(ephemeris, day: datetime) -> float:
    a = sky.ecliptic_longitude(ephemeris, "mercury", day)
    b = sky.ecliptic_longitude(ephemeris, "mercury", day + timedelta(days=1))
    return sky._wrap180(b - a)


def _check_daily_change(ephemeris, events, t0: datetime, t1: datetime) -> int:
    """Req 11.11 on every UTC day fully inside [t0, t1) and bounded by two stations. Returns days checked."""
    st_ = _stations(events)
    checked = 0
    for a, b in zip(st_, st_[1:]):
        day = datetime(a.ts_utc.year, a.ts_utc.month, a.ts_utc.day, tzinfo=UTC) + timedelta(days=1)
        while day + timedelta(days=1) <= b.ts_utc:
            if t0 <= day and day + timedelta(days=1) <= t1:
                change = _daily_change(ephemeris, day)
                if a.subtype == "start":
                    assert change < 0, (day, change)
                else:
                    assert change >= 0, (day, change)
                checked += 1
            day += timedelta(days=1)
    return checked


@EPH
@given(_eph_t0, _span)
def test_prop_retrograde_matches_daily_change(ephemeris, t0, span) -> None:
    t1 = t0 + span
    _check_daily_change(ephemeris, sky.detect(ephemeris, t0, t1, pairs=()), t0, t1)


@settings(max_examples=20, deadline=None)
@given(_eph_t0)
def test_prop_is_retrograde_matches_central_difference(ephemeris, t) -> None:
    h = timedelta(hours=1)
    diff = sky._wrap180(
        sky.ecliptic_longitude(ephemeris, "mercury", t + h) - sky.ecliptic_longitude(ephemeris, "mercury", t - h)
    )
    assert sky.is_retrograde(ephemeris, t) is bool(diff < 0)


def test_is_retrograde_near_stations(ephemeris) -> None:
    st_ = _stations(sky.detect(ephemeris, _dt(2020, 1, 1), _dt(2021, 1, 1), pairs=()))
    assert len(st_) == 6
    for e in st_:
        retro_after = e.subtype == "start"
        for d in (timedelta(minutes=1), timedelta(minutes=10), timedelta(days=1)):
            assert sky.is_retrograde(ephemeris, e.ts_utc + d) is retro_after, (e.event_id, d)
            assert sky.is_retrograde(ephemeris, e.ts_utc - d) is (not retro_after), (e.event_id, d)
    with pytest.raises(ValueError, match="timezone-aware"):
        sky.is_retrograde(ephemeris, datetime(2020, 1, 1))
    with pytest.raises(ValueError, match="coverage"):
        sky.is_retrograde(ephemeris, _dt(2060, 1, 1))


def test_range_inside_retrograde_has_no_synthetic_station(ephemeris) -> None:
    # 2020-02-17 00:54 (start) .. 2020-03-10 03:49 (end): a range strictly inside.
    ev = sky.detect(ephemeris, _dt(2020, 2, 20), _dt(2020, 3, 5), pairs=())
    assert _stations(ev) == []
    assert sky.is_retrograde(ephemeris, _dt(2020, 2, 20)) and sky.is_retrograde(ephemeris, _dt(2020, 3, 5))
    # Ranges that cut a retrograde emit only the station inside.
    assert [e.subtype for e in _stations(sky.detect(ephemeris, _dt(2020, 2, 1), _dt(2020, 3, 1), pairs=()))] == [
        "start"
    ]
    assert [e.subtype for e in _stations(sky.detect(ephemeris, _dt(2020, 3, 1), _dt(2020, 4, 1), pairs=()))] == [
        "end"
    ]


def test_wrap_is_not_retrograde(ephemeris) -> None:
    # Find, with raw hourly longitudes, the hours in 2020-2023 where Mercury crosses 0 deg moving
    # forward; there is at least one. Around each crossing, is_retrograde is False on both sides.
    times, lon = _raw_lon_hourly(ephemeris, "mercury", _dt(2020, 1, 1), _dt(2024, 1, 1))
    lon = np.asarray(lon)
    wraps = np.nonzero((lon[:-1] > 350.0) & (lon[1:] < 10.0))[0]
    assert wraps.size >= 1
    for i in wraps:
        before, after = times[i], times[i + 1]
        assert not sky.is_retrograde(ephemeris, before) and not sky.is_retrograde(ephemeris, after)
        ev = _stations(sky.detect(ephemeris, before - timedelta(days=2), after + timedelta(days=2), pairs=()))
        assert ev == []


def test_reference_mercury_stations_2024(ephemeris) -> None:
    # Published almanac: station retrograde 2024-04-01 22:14 UTC, station direct 2024-04-25 12:54 UTC.
    st_ = _stations(sky.detect(ephemeris, _dt(2024, 3, 25), _dt(2024, 5, 1), pairs=()))
    assert [e.subtype for e in st_] == ["start", "end"]
    assert abs((st_[0].ts_utc - _dt(2024, 4, 1, 22, 14)).total_seconds()) <= 300
    assert abs((st_[1].ts_utc - _dt(2024, 4, 25, 12, 54)).total_seconds()) <= 300


# Published 2020 stations (almanac tables, rounded to the minute; taken from memory, then confirmed
# here against an independent hourly brute-force scan of raw Skyfield longitudes).
_MERCURY_2020 = [
    ("start", _dt(2020, 2, 17, 0, 54)), ("end", _dt(2020, 3, 10, 3, 49)),
    ("start", _dt(2020, 6, 18, 4, 59)), ("end", _dt(2020, 7, 12, 8, 26)),
    ("start", _dt(2020, 10, 14, 1, 5)), ("end", _dt(2020, 11, 3, 17, 50)),
]


def test_reference_mercury_retrogrades_2020(ephemeris) -> None:
    t0, t1 = _dt(2020, 1, 1), _dt(2021, 1, 1)
    st_ = _stations(sky.detect(ephemeris, t0, t1, pairs=()))
    assert [e.subtype for e in st_] == [s for s, _ in _MERCURY_2020]
    for e, (_, ref) in zip(st_, _MERCURY_2020):
        assert e.ts_utc.date() == ref.date()  # design table: same UTC date
        assert abs((e.ts_utc - ref).total_seconds()) <= 300  # and within 5 min of the published minute
    brute = _brute_mercury_stations(ephemeris, t0, t1)
    assert [s for s, _ in brute] == [e.subtype for e in st_]
    for e, (_, hour) in zip(st_, brute):
        assert abs((e.ts_utc - hour).total_seconds()) <= 2 * 3600


def test_mercury_retrograde_count_dev_period(ephemeris) -> None:
    # docs/astrologer-sources.md, Development 2020-2023: 13 Mercury retrograde periods.
    t0, t1 = _dt(2020, 1, 1), _dt(2024, 1, 1)
    st_ = _stations(sky.detect(ephemeris, t0, t1, pairs=()))
    assert not sky.is_retrograde(ephemeris, t0)  # no period open at the start
    assert sum(e.subtype == "start" for e in st_) == 13
    assert st_[0].subtype == "start" and st_[-1].subtype == "start"  # last one ends 2024-01-02
    brute = _brute_mercury_stations(ephemeris, t0, t1)
    assert len(brute) == len(st_) == 25
    for e, (s, hour) in zip(st_, brute):
        assert e.subtype == s and abs((e.ts_utc - hour).total_seconds()) <= 2 * 3600


# =============================================================================================
# Tasks 10 and 11: aspects (exact crossings and orb windows)
# =============================================================================================

_RAW_KEYS = {"sun": "sun", "moon": "moon", "mercury": "mercury", "venus": "venus",
             "mars": "mars barycenter", "jupiter": "jupiter barycenter", "saturn": "saturn barycenter",
             "uranus": "uranus barycenter", "neptune": "neptune barycenter", "pluto": "pluto barycenter"}


def _aspects(events, bodies=None):
    return [e for e in events if e.kind == "aspect" and (bodies is None or e.bodies == bodies)]


def _parse_utc(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


def _window(e):
    return _parse_utc(e.details["enter_utc"]), _parse_utc(e.details["leave_utc"])


def _orb_at(ephemeris, e, t: datetime) -> float:
    a, b = e.bodies
    return sky.aspect_orb(
        sky.ecliptic_longitude(ephemeris, a, t), sky.ecliptic_longitude(ephemeris, b, t), e.exact_angle
    )


def _brute_crossings(ephemeris, a: str, b: str, target: float, t0: datetime, t1: datetime):
    """Hours where D = lon_a - lon_b crosses ``target``: hourly raw longitudes, no sky.py search code."""
    times, la = _raw_lon_hourly(ephemeris, _RAW_KEYS[a], t0, t1)
    _, lb = _raw_lon_hourly(ephemeris, _RAW_KEYS[b], t0, t1)
    g = (np.asarray(la) - np.asarray(lb) - target + 180.0) % 360.0 - 180.0
    idx = np.nonzero(((g[:-1] >= 0) != (g[1:] >= 0)) & (np.abs(g[:-1]) < 45) & (np.abs(g[1:]) < 45))[0]
    return [times[i] for i in idx]


@EPH_MULTI
@given(_eph_t0, _span, _pair, _orb)
def test_prop_aspect_pair_order_independent(ephemeris, t0, span, pair, orb) -> None:
    a = _aspects(sky.detect(ephemeris, t0, t0 + span, pairs=[pair], orb=orb))
    b = _aspects(sky.detect(ephemeris, t0, t0 + span, pairs=[pair[::-1]], orb=orb))
    assert a == b
    for e in a:
        assert e.bodies == tuple(sorted(pair))


@EPH
@given(_eph_t0, _span, _pair_list, _orb)
def test_prop_aspect_accuracy(ephemeris, t0, span, pairs, orb) -> None:
    for e in _aspects(sky.detect(ephemeris, t0, t0 + span, pairs=pairs, orb=orb)):
        assert e.exact_angle == ASPECT_ANGLES[e.subtype] and e.orb == 0.0
        assert list(e.bodies) == sorted(e.bodies)
        assert _orb_at(ephemeris, e, e.ts_utc) <= 0.05
        enter, leave = _window(e)
        assert enter <= e.ts_utc <= leave
        assert e.details["orb_allowance"] == orb
        assert e.details["window_clipped"] in (0, 1)


def test_aspect_accuracy_moon_pairs(ephemeris) -> None:
    pairs = [("moon", "sun"), ("mars", "moon"), ("moon", "venus"), ("jupiter", "moon")]
    ev = _aspects(sky.detect(ephemeris, _dt(2021, 3, 1), _dt(2021, 4, 1), pairs=pairs))
    # Each Moon pair crosses all eight targets about once a month.
    assert len(ev) >= 4 * 7
    for e in ev:
        assert _orb_at(ephemeris, e, e.ts_utc) <= 0.05
        enter, leave = _window(e)
        assert enter < e.ts_utc < leave
        assert e.details["window_clipped"] == 0


def test_conjunction_and_opposition_found(ephemeris) -> None:
    t0, t1 = _dt(2020, 1, 1), _dt(2020, 2, 1)
    ev = sky.detect(ephemeris, t0, t1, pairs=[("moon", "sun")])
    phases = {e.subtype: e.ts_utc for e in _phases(ev)}
    asp = {e.subtype: e.ts_utc for e in _aspects(ev) if e.subtype in ("conjunction", "opposition")}
    assert set(asp) == {"conjunction", "opposition"}
    assert abs((asp["conjunction"] - phases["new"]).total_seconds()) <= 60
    assert abs((asp["opposition"] - phases["full"]).total_seconds()) <= 60


def test_sun_venus_only_conjunctions(ephemeris) -> None:
    # Venus never gets more than ~47 deg from the Sun: only conjunctions are exact (Req 8.7).
    ev = _aspects(sky.detect(ephemeris, _dt(2020, 1, 1), _dt(2022, 1, 1), pairs=[("sun", "venus")]))
    assert len(ev) >= 2
    assert {e.subtype for e in ev} == {"conjunction"}


def test_duplicate_pairs_emit_once(ephemeris) -> None:
    t0, t1 = _dt(2020, 8, 1), _dt(2020, 11, 1)
    once = sky.detect(ephemeris, t0, t1, pairs=[("mars", "saturn")])
    twice = sky.detect(ephemeris, t0, t1, pairs=[("mars", "saturn"), ("saturn", "mars")])
    assert once == twice
    assert len(_aspects(once)) == 2


def test_empty_pairs_keep_other_kinds(ephemeris) -> None:
    t0, t1 = _dt(2020, 1, 1), _dt(2020, 7, 1)
    full = sky.detect(ephemeris, t0, t1)
    empty = sky.detect(ephemeris, t0, t1, pairs=())
    assert _aspects(empty) == [] and _aspects(full)
    assert [e for e in full if e.kind != "aspect"] == empty
    assert {e.kind for e in empty} >= {"moon_phase", "moon_sign_ingress", "sun_ingress", "mercury_retrograde"}


@EPH_MULTI
@given(_eph_t0, _span, _pair, _pair_list)
def test_prop_ids_independent_of_pairs(ephemeris, t0, span, pair, others) -> None:
    canon = tuple(sorted(pair))
    alone = _aspects(sky.detect(ephemeris, t0, t0 + span, pairs=[pair]))
    mixed = _aspects(sky.detect(ephemeris, t0, t0 + span, pairs=others + [pair]), canon)
    assert alone == mixed


def test_reference_great_conjunction_2020(ephemeris) -> None:
    # Published: Jupiter-Saturn great conjunction 2020-12-21 (about 18:20 UTC); none other in 2019-2022.
    ev = _aspects(sky.detect(ephemeris, _dt(2019, 1, 1), _dt(2023, 1, 1), pairs=[("jupiter", "saturn")]))
    conj = [e for e in ev if e.subtype == "conjunction"]
    assert len(conj) == 1
    assert conj[0].ts_utc.date() == _dt(2020, 12, 21).date()
    assert abs((conj[0].ts_utc - _dt(2020, 12, 21, 18, 20)).total_seconds()) <= 180
    brute = _brute_crossings(ephemeris, "jupiter", "saturn", 0.0, _dt(2019, 1, 1), _dt(2023, 1, 1))
    assert len(brute) == 1 and abs((conj[0].ts_utc - brute[0]).total_seconds()) <= 3600


def test_retrograde_triple_crossing(ephemeris) -> None:
    # Mars-Saturn square (D = lon_mars - lon_saturn = 90 deg) crossed three times while Mars loops
    # retrograde. The design's third date from memory (2021-01-23) does not match the ephemeris:
    # the independent hourly brute-force scan below gives 2020-08-24, 2020-09-29 and 2021-01-13.
    t0, t1 = _dt(2020, 8, 1), _dt(2021, 2, 28)
    ev = [e for e in _aspects(sky.detect(ephemeris, t0, t1, pairs=[("mars", "saturn")]))
          if e.subtype == "square" and e.details["crossing_deg"] == 90.0]
    brute = _brute_crossings(ephemeris, "mars", "saturn", 90.0, t0, t1)
    assert [e.ts_utc.date() for e in ev] == [
        _dt(2020, 8, 24).date(), _dt(2020, 9, 29).date(), _dt(2021, 1, 13).date(),
    ]
    assert len(brute) == 3
    for e, h in zip(ev, brute):
        assert abs((e.ts_utc - h).total_seconds()) <= 3600
    assert len({e.event_id for e in ev}) == 3


def test_triple_pass_shares_window(ephemeris) -> None:
    ev = [e for e in _aspects(sky.detect(ephemeris, _dt(2020, 8, 1), _dt(2021, 2, 28), pairs=[("mars", "saturn")]))
          if e.subtype == "square" and e.details["crossing_deg"] == 90.0]
    # The first two crossings lie in one 3-degree window; Mars leaves the orb before the third.
    assert _window(ev[0]) == _window(ev[1])
    assert _window(ev[0])[1] < _window(ev[2])[0]
    assert dict(ev[0].details) == dict(ev[1].details)


def test_aspect_window_counts_dev_period(ephemeris) -> None:
    # docs/astrologer-sources.md, Development 2020-2023, 3-degree orb: Venus-Jupiter 0/60/120: 17
    # windows; Mars-Saturn 0/90/180: 9; Jupiter-Saturn 90/180: 0; Jupiter-Saturn 0: 1 (Nov 2020).
    ev = _aspects(sky.detect(ephemeris, _dt(2020, 1, 1), _dt(2024, 1, 1)))

    def windows(bodies, subtypes):
        return {_window(e) for e in ev if e.bodies == bodies and e.subtype in subtypes}

    assert len(windows(("jupiter", "venus"), {"conjunction", "sextile", "trine"})) == 17
    assert len(windows(("mars", "saturn"), {"conjunction", "square", "opposition"})) == 9
    assert len(windows(("jupiter", "saturn"), {"square", "opposition"})) == 0
    conj = windows(("jupiter", "saturn"), {"conjunction"})
    assert len(conj) == 1 and next(iter(conj))[0].strftime("%Y-%m") == "2020-11"


@EPH_MULTI
@given(_eph_t0, _span, _pair_list, _orb, _orb)
def test_prop_orb_monotonic(ephemeris, t0, span, pairs, o1, o2) -> None:
    o1, o2 = sorted((o1, o2))
    a = _aspects(sky.detect(ephemeris, t0, t0 + span, pairs=pairs, orb=o1))
    b = _aspects(sky.detect(ephemeris, t0, t0 + span, pairs=pairs, orb=o2))
    assert [e.event_id for e in a] == [e.event_id for e in b]
    for x, y in zip(a, b):
        (e1, l1), (e2, l2) = _window(x), _window(y)
        assert e2 <= e1 <= x.ts_utc <= l1 <= l2


def test_window_edges_are_at_orb(ephemeris) -> None:
    pairs = DEFAULT_PAIRS + (("moon", "sun"),)
    ev = _aspects(sky.detect(ephemeris, _dt(2020, 1, 1), _dt(2021, 1, 1), pairs=pairs))
    assert len(ev) > 100
    for e in ev:
        enter, leave = _window(e)
        for t in (enter, leave):
            assert abs(_orb_at(ephemeris, e, t) - 3.0) <= 0.01, (e.event_id, t)


def test_window_independent_of_range(ephemeris) -> None:
    # The great conjunction window opens 2020-11-23; a range starting 2020-12-01 gives the same window.
    p = [("jupiter", "saturn")]
    wide = _aspects(sky.detect(ephemeris, _dt(2020, 6, 1), _dt(2021, 6, 1), pairs=p))
    narrow = _aspects(sky.detect(ephemeris, _dt(2020, 12, 1), _dt(2020, 12, 31), pairs=p))
    assert len(narrow) == 1 and narrow[0] in wide
    enter, leave = _window(narrow[0])
    assert enter < _dt(2020, 12, 1) and leave > _dt(2020, 12, 31)


def test_tiny_orb_window_inside_one_cell(ephemeris) -> None:
    ev = _aspects(sky.detect(ephemeris, _dt(2020, 1, 1), _dt(2020, 2, 1), pairs=[("moon", "sun")], orb=0.01))
    assert len(ev) >= 8
    for e in ev:
        enter, leave = _window(e)
        assert enter <= e.ts_utc <= leave
        assert leave - enter < timedelta(hours=6)  # 0.02 deg at ~12 deg/day is about 2.4 min
        for t in (enter, leave):
            assert abs(_orb_at(ephemeris, e, t) - 0.01) <= 0.001


# =============================================================================================
# Task 12: lunar eclipses
# =============================================================================================

# NASA Five Millennium Canon of Lunar Eclipses, 2020-2023 (date of greatest eclipse, type). Taken
# from memory for the design; cross-checked below against an independent shadow-geometry scan.
_ECLIPSES_2020_2023 = [
    ("2020-01-10", "penumbral"), ("2020-06-05", "penumbral"), ("2020-07-05", "penumbral"),
    ("2020-11-30", "penumbral"), ("2021-05-26", "total"), ("2021-11-19", "partial"),
    ("2022-05-16", "total"), ("2022-11-08", "total"), ("2023-05-05", "penumbral"),
    ("2023-10-28", "partial"),
]


def _eclipses(events):
    return [e for e in events if e.kind == "lunar_eclipse"]


def _geometric_eclipses(ephemeris, t0: datetime, t1: datetime):
    """Independent of eclipselib: at each full moon, scan +-8 h by minute for the least distance of
    the Moon from the anti-Sun point and classify with Chauvenet's shadow radii (1.02 enlargement):
    umbra = 1.02 (pi_moon + pi_sun - s_sun), penumbra = 1.02 (pi_moon + pi_sun + s_sun)."""
    from skyfield.api import load

    ts = load.timescale(builtin=True)
    r_earth, r_sun, r_moon = 6378.137, 696_000.0, 1737.4
    earth, moon, sun = ephemeris["earth"], ephemeris["moon"], ephemeris["sun"]
    out = []
    for full in [e for e in _phases(sky.detect(ephemeris, t0, t1, pairs=())) if e.subtype == "full"]:
        t = ts.from_datetime(full.ts_utc)
        tt = ts.tt_jd(t.tt + np.arange(-480, 481) / 1440.0)
        e = earth.at(tt)
        m, s = e.observe(moon), e.observe(sun)
        sep = 180.0 - m.separation_from(s).degrees
        i = int(np.argmin(sep))
        dm, ds = m.distance().km[i], s.distance().km[i]
        pi_m, pi_s = np.degrees(np.arcsin(r_earth / dm)), np.degrees(np.arcsin(r_earth / ds))
        s_s, s_m = np.degrees(np.arcsin(r_sun / ds)), np.degrees(np.arcsin(r_moon / dm))
        umbra, penumbra = 1.02 * (pi_m + pi_s - s_s), 1.02 * (pi_m + pi_s + s_s)
        if sep[i] < umbra - s_m:
            kind = "total"
        elif sep[i] < umbra + s_m:
            kind = "partial"
        elif sep[i] < penumbra + s_m:
            kind = "penumbral"
        else:
            continue
        out.append((tt[i].utc_datetime(), kind))
    return out


def test_reference_lunar_eclipses_2020_2023(ephemeris) -> None:
    # Also docs/astrologer-sources.md, Development 2020-2023: 10 lunar eclipses.
    t0, t1 = _dt(2020, 1, 1), _dt(2024, 1, 1)
    ev = _eclipses(sky.detect(ephemeris, t0, t1, pairs=()))
    assert [(e.ts_utc.strftime("%Y-%m-%d"), e.subtype) for e in ev] == _ECLIPSES_2020_2023
    assert len(ev) == 10
    geo = _geometric_eclipses(ephemeris, t0, t1)
    assert [k for _, k in geo] == [e.subtype for e in ev]
    for e, (t, _) in zip(ev, geo):
        assert abs((e.ts_utc - t).total_seconds()) <= 120  # minute scan; geocentric vs. shadow-axis minimum
        assert e.bodies == ("moon", "sun") and e.exact_angle == 180.0
        assert 0.0 <= e.orb < 1.0
        assert _circ(sky.moon_phase_angle(ephemeris, e.ts_utc), 180.0) == pytest.approx(e.orb, abs=1e-6)
        assert set(e.details) == {"umbral_magnitude", "penumbral_magnitude"}


def test_reference_total_lunar_eclipses_2025(ephemeris) -> None:
    # Published: total lunar eclipses, greatest eclipse 2025-03-14 06:58 UTC and 2025-09-07 18:11 UTC.
    for ref in (_dt(2025, 3, 14, 6, 58), _dt(2025, 9, 7, 18, 11)):
        ev = _eclipses(sky.detect(ephemeris, ref - timedelta(days=3), ref + timedelta(days=3), pairs=()))
        assert len(ev) == 1 and ev[0].subtype == "total"
        assert abs((ev[0].ts_utc - ref).total_seconds()) <= 180


def test_eclipse_and_full_moon_coexist(ephemeris) -> None:
    ev = sky.detect(ephemeris, _dt(2025, 3, 13), _dt(2025, 3, 15), pairs=())
    ecl = _eclipses(ev)
    full = [e for e in _phases(ev) if e.subtype == "full"]
    assert len(ecl) == 1 and len(full) == 1
    assert ecl[0].event_id != full[0].event_id
    assert abs((ecl[0].ts_utc - full[0].ts_utc).total_seconds()) <= 2 * 3600


def test_eclipse_block_boundary_stability(ephemeris) -> None:
    # Block edges are TT day 360 j after J2000. Edge j = 14 is 2013-10-19 11:58:52 UTC (an eclipse
    # 12 h before it, 2013-10-18 23:50); edge j = 40 is 2039-06-05 11:58:50 UTC (an eclipse 1.3 days
    # after it, 2039-06-06 18:53). Ranges that make detect search one block or both give the same ids.
    cases = [
        ("lunar_eclipse:penumbral:moon+sun:20131018T235016Z", _dt(2013, 10, 18, 23, 50, 16), [
            (_dt(2013, 9, 1), _dt(2013, 11, 30)),
            (_dt(2013, 10, 18, 12), _dt(2013, 10, 19, 12)),
            (_dt(2013, 10, 18, 23), _dt(2013, 10, 19)),
            (_dt(2013, 10, 18, 23, 50), _dt(2013, 10, 18, 23, 51)),
        ]),
        ("lunar_eclipse:partial:moon+sun:20390606T185314Z", _dt(2039, 6, 6, 18, 53, 14), [
            (_dt(2039, 5, 1), _dt(2039, 7, 30)),
            (_dt(2039, 6, 5, 11, 58), _dt(2039, 6, 7)),
            (_dt(2039, 6, 6, 18), _dt(2039, 6, 6, 19)),
            (_dt(2039, 6, 6, 18, 53), _dt(2039, 6, 6, 18, 54)),
        ]),
    ]
    for eid, ts, ranges in cases:
        for t0, t1 in ranges:
            ids = [e.event_id for e in _eclipses(sky.detect(ephemeris, t0, t1, pairs=()))]
            assert ids == [eid], (t0, t1, ids)
        # No second copy of the eclipse from the neighbouring block, a moment later.
        assert _eclipses(sky.detect(ephemeris, ts + timedelta(seconds=1), ts + timedelta(days=1), pairs=())) == []


def test_no_solar_eclipse_anywhere() -> None:
    import inspect

    names = [n for n in dir(sky) if not n.startswith("__")]
    assert not [n for n in names if "solar" in n.lower()]
    values = [v for n in names for v in [getattr(sky, n)] if isinstance(v, str)]
    assert not [v for v in values if "solar" in v.lower()]
    for kind, subs in SUBTYPES.items():
        assert "solar" not in kind and not [s for s in subs if "solar" in s]
    code = inspect.getsource(sky).lower()
    assert "solar_eclipse" not in code and "solar eclipse" not in code


# =============================================================================================
# Task 14: full range, performance, determinism across processes, purity guards
# =============================================================================================

_FULL_T0 = _dt(2020, 1, 1)
_FULL_T1 = _dt(2027, 2, 1)


@pytest.fixture(scope="session")
def full_range_events(ephemeris):
    import time

    start = time.perf_counter()
    events = sky.detect(ephemeris, _FULL_T0, _FULL_T1)
    elapsed = time.perf_counter() - start
    return events, elapsed


def test_full_range_under_30_seconds(full_range_events) -> None:
    events, elapsed = full_range_events
    print(f"full-range detect 2020-01-01..2027-02-01: {elapsed:.2f} s, {len(events)} events")
    assert elapsed < 30.0
    assert {e.kind for e in events} == set(EVENT_KINDS)
    assert all(_FULL_T0 <= e.ts_utc < _FULL_T1 for e in events)
    assert len({e.event_id for e in events}) == len(events)
    assert all(e.details["window_clipped"] == 0 for e in _aspects(events))


def test_sun_ingress_cadence_full_range(full_range_events) -> None:
    events, _ = full_range_events
    sun = [e for e in events if e.kind == "sun_ingress"]
    days = (_FULL_T1 - _FULL_T0).total_seconds() / 86400
    assert days >= 366
    assert len(sun) >= 12 * math.floor(days / 365.25)
    gaps = [(b.ts_utc - a.ts_utc).total_seconds() / 86400 for a, b in zip(sun, sun[1:])]
    assert min(gaps) >= 27
    for a, b in zip(sun, sun[1:]):
        assert SIGNS.index(b.subtype) == (SIGNS.index(a.subtype) + 1) % 12


def test_retrograde_matches_daily_change_full_range(full_range_events, ephemeris) -> None:
    # Vectorized, with raw Skyfield longitudes at every 00:00 UTC (independent of sky.py).
    events, _ = full_range_events
    from skyfield.api import load

    ts = load.timescale(builtin=True)
    n_days = (_FULL_T1 - _FULL_T0).days
    t = ts.utc(2020, 1, 1 + np.arange(n_days + 1))
    _, lon, _ = ephemeris["earth"].at(t).observe(ephemeris["mercury"]).apparent().ecliptic_latlon(epoch="date")
    change = (np.diff(lon.degrees) + 180.0) % 360.0 - 180.0
    st_ = _stations(events)
    checked = 0
    for a, b in zip(st_, st_[1:]):
        first = (a.ts_utc.date() - _FULL_T0.date()).days + 1
        last = (b.ts_utc.date() - _FULL_T0.date()).days - 1  # last day that ends before b
        for d in range(first, last + 1):
            if a.subtype == "start":
                assert change[d] < 0, (a.event_id, d)
            else:
                assert change[d] >= 0, (a.event_id, d)
            checked += 1
    assert checked > 2400


def test_retrograde_alternates_full_range(full_range_events) -> None:
    events, _ = full_range_events
    subs = [e.subtype for e in _stations(events)]
    assert subs[0] == "start"
    assert all(a != b for a, b in zip(subs, subs[1:]))


def test_per_kind_counts_full_range(full_range_events) -> None:
    events, _ = full_range_events
    for year in range(2020, 2027):
        in_year = [e for e in events if e.ts_utc.year == year]
        phases = [e for e in in_year if e.kind == "moon_phase"]
        eclipses = [e for e in in_year if e.kind == "lunar_eclipse"]
        starts = [e for e in in_year if e.kind == "mercury_retrograde" and e.subtype == "start"]
        assert len(phases) in (49, 50), year
        assert 2 <= len(eclipses) <= 5, year
        assert len(starts) in (3, 4), year


_SUBPROCESS_CODE = """
import json, sys
from datetime import datetime, timezone
from skyfield.api import load_file
from astral_autopsy import sky
eph = load_file(sys.argv[1])
ev = sky.detect(eph, datetime(2020, 8, 1, tzinfo=timezone.utc), datetime(2020, 9, 30, tzinfo=timezone.utc),
                pairs=sky.DEFAULT_PAIRS + (("moon", "sun"),))
print(json.dumps([[e.event_id, e.ts_utc.isoformat(), dict(e.details)] for e in ev]))
"""


def test_determinism_across_processes(ephemeris, ephemeris_path) -> None:
    import json
    import subprocess
    import sys

    out = subprocess.run(
        [sys.executable, "-c", _SUBPROCESS_CODE, str(ephemeris_path)],
        check=True, capture_output=True, text=True, timeout=120,
    ).stdout
    theirs = json.loads(out)
    ours = sky.detect(ephemeris, _dt(2020, 8, 1), _dt(2020, 9, 30), pairs=DEFAULT_PAIRS + (("moon", "sun"),))
    assert len(ours) > 30
    assert theirs == [[e.event_id, e.ts_utc.isoformat(), dict(e.details)] for e in ours]


def _sky_tree():
    import ast
    from pathlib import Path

    return ast.parse(Path(sky.__file__).read_text())


def test_sky_imports_allowed_only() -> None:
    import ast

    forbidden_roots = {"pandas", "plotly", "swisseph", "pyswisseph", "random", "requests", "urllib", "socket"}
    project = {"sky_ephemeris", "rules", "market", "machine", "engine", "report", "seance", "export", "cli"}
    for node in ast.walk(_sky_tree()):
        if isinstance(node, ast.Import):
            mods = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            mods = [node.module or ""] + [f"{node.module}.{a.name}" for a in node.names]
            assert node.level == 0, "no relative imports into the project"
        else:
            continue
        for m in mods:
            parts = m.split(".")
            assert parts[0] not in forbidden_roots, m
            assert parts[0] in {"__future__", "math", "re", "collections", "dataclasses", "datetime",
                                "numbers", "types", "typing", "numpy", "skyfield"}, m
            assert not (len(parts) > 1 and parts[0] == "numpy" and parts[1] == "random"), m
            assert not (parts[0] == "astral_autopsy" or set(parts) & project), m


def test_sky_has_no_clock_or_io_calls() -> None:
    import ast

    bad_attrs = {"now", "utcnow", "today", "time", "perf_counter", "monotonic", "urlopen", "random"}
    bad_names = {"open", "print", "input", "exec", "eval", "__import__"}
    for node in ast.walk(_sky_tree()):
        if isinstance(node, ast.Call):
            f = node.func
            if isinstance(f, ast.Name):
                assert f.id not in bad_names, f.id
            elif isinstance(f, ast.Attribute):
                assert f.attr not in bad_attrs, ast.unparse(f)
        if isinstance(node, ast.Name):
            assert node.id not in {"urllib", "requests", "socket"}, node.id


def test_detect_leaves_global_random_state_alone(ephemeris) -> None:
    import random

    py_state = random.getstate()
    np_state = np.random.get_state()
    sky.detect(ephemeris, _dt(2020, 3, 1), _dt(2020, 4, 15))
    assert random.getstate() == py_state
    after = np.random.get_state()
    assert after[0] == np_state[0] and np.array_equal(after[1], np_state[1]) and after[2:] == np_state[2:]


def test_sky_has_no_exchange_or_key_code() -> None:
    from pathlib import Path

    src = Path(sky.__file__).read_text().lower()
    for bad in ("api_key", "apikey", "secret", "binance", "/order", "exchange"):
        assert bad not in src, bad


# =============================================================================================
# Task 15: traceability gaps
# =============================================================================================


def test_detect_signature() -> None:
    import inspect

    params = inspect.signature(sky.detect).parameters
    assert list(params) == ["ephemeris", "t0", "t1", "pairs", "orb"]
    assert params["pairs"].kind is inspect.Parameter.KEYWORD_ONLY
    assert params["orb"].kind is inspect.Parameter.KEYWORD_ONLY
    assert params["pairs"].default == DEFAULT_PAIRS and params["orb"].default == DEFAULT_ORB_DEG


def test_aspect_root_within_one_minute(full_range_events, ephemeris) -> None:
    # Req 4.4 for aspects: the signed difference D - T changes sign between ts - 1 min and ts + 1 min.
    # (The 0.05 deg accuracy check alone would allow days of error for slow pairs.)
    events, _ = full_range_events
    ev = _aspects(events)
    assert len(ev) > 80
    one = timedelta(minutes=1)
    for e in ev:
        a, b = e.bodies
        T = e.details["crossing_deg"]

        def g(t: datetime) -> float:
            return sky._wrap180(
                sky.ecliptic_longitude(ephemeris, a, t) - sky.ecliptic_longitude(ephemeris, b, t) - T
            )

        assert (g(e.ts_utc - one) >= 0) != (g(e.ts_utc + one + timedelta(seconds=1)) >= 0), e.event_id


def test_ingress_root_within_one_minute(ephemeris) -> None:
    # Req 4.4 for ingresses: 0.05 deg is ~5 min of Moon motion, so check the minute directly.
    ev = [e for e in sky.detect(ephemeris, _dt(2020, 1, 1), _dt(2020, 7, 1), pairs=())
          if e.kind in _INGRESS_BODY]
    one = timedelta(minutes=1)
    for e in ev:
        body = _INGRESS_BODY[e.kind]
        before = sky._wrap180(sky.ecliptic_longitude(ephemeris, body, e.ts_utc - one) - e.exact_angle)
        after = sky._wrap180(
            sky.ecliptic_longitude(ephemeris, body, e.ts_utc + one + timedelta(seconds=1)) - e.exact_angle
        )
        assert before < 0 <= after, e.event_id


def test_eclipses_match_eclipselib_directly(ephemeris) -> None:
    # Req 9.1: the same instants and classes as one plain eclipselib call over the whole span.
    # Tolerance 2 s: find_maxima stops at epsilon = 1 s on a grid that starts at the span start, so
    # two eclipselib calls over different spans agree only to about 1 s; truncation adds < 1 s.
    from skyfield import eclipselib
    from skyfield.api import load

    ts = load.timescale(builtin=True)
    t0, t1 = _dt(2020, 1, 1), _dt(2027, 2, 1)
    t, codes, _ = eclipselib.lunar_eclipses(ts.from_datetime(t0), ts.from_datetime(t1), ephemeris)
    ref = [(d, eclipselib.LUNAR_ECLIPSES[int(c)].lower()) for d, c in zip(t.utc_datetime(), codes)]
    ours = _eclipses(sky.detect(ephemeris, t0, t1, pairs=()))
    assert len(ours) == len(ref) == 16
    for e, (d, kind) in zip(ours, ref):
        assert e.subtype == kind
        assert abs((e.ts_utc - d).total_seconds()) < 2.0


def test_test_budget_settings() -> None:
    # Req 14.1 / 14.2: ephemeris property tests use at most 20 examples and ranges of at most 90 days.
    assert EPH.max_examples <= 20 and EPH_MULTI.max_examples <= 20
    assert _MAX_SPAN <= timedelta(days=90)
    import ast
    from pathlib import Path

    tree = ast.parse(Path(__file__).read_text())
    for node in ast.walk(tree):
        if isinstance(node, ast.keyword) and node.arg == "max_examples":
            assert isinstance(node.value, ast.Constant) and node.value.value <= 20


# =============================================================================================
# rules spec task 7: additive vectorised ecliptic_longitudes
# =============================================================================================


def test_ecliptic_longitudes_matches_scalar(ephemeris) -> None:
    # A year of midnights for two bodies. Agreement within 1e-9 deg is required; bit equality is
    # not promised (measured when added: not bit-equal, max difference about 1e-12 deg).
    times = [_dt(2021, 1, 1) + timedelta(days=i) for i in range(365)]
    for body in ("venus", "moon"):
        vec = sky.ecliptic_longitudes(ephemeris, body, times)
        assert vec.shape == (365,) and vec.dtype == np.float64
        assert np.all((vec >= 0.0) & (vec < 360.0))
        scalar = np.array([sky.ecliptic_longitude(ephemeris, body, t) for t in times])
        diff = np.abs(sky._wrap180(vec - scalar))
        assert diff.max() < 1e-9, (body, diff.max())


def test_ecliptic_longitudes_empty(ephemeris) -> None:
    out = sky.ecliptic_longitudes(ephemeris, "mars", [])
    assert out.shape == (0,) and out.dtype == np.float64 and not out.flags.writeable


def test_ecliptic_longitudes_rejects_bad_input(ephemeris) -> None:
    ok = _dt(2020, 1, 1)
    with pytest.raises(ValueError, match="naive"):
        sky.ecliptic_longitudes(ephemeris, "sun", [ok, datetime(2020, 1, 2)])
    with pytest.raises(ValueError, match=r"times\[1\].*outside the ephemeris coverage"):
        sky.ecliptic_longitudes(ephemeris, "sun", [ok, _dt(2060, 1, 1)])
    with pytest.raises(ValueError, match="offset"):
        sky.ecliptic_longitudes(ephemeris, "sun", [datetime(2020, 1, 1, tzinfo=timezone(timedelta(hours=1)))])
    with pytest.raises(ValueError, match="unknown body"):
        sky.ecliptic_longitudes(ephemeris, "Mars", [ok])
    with pytest.raises(ValueError, match="unknown body"):
        sky.ecliptic_longitudes(ephemeris, "vulcan", [ok])
    with pytest.raises(TypeError):
        sky.ecliptic_longitudes(ephemeris, "sun", ok)  # type: ignore[arg-type]


def test_ecliptic_longitudes_read_only(ephemeris) -> None:
    out = sky.ecliptic_longitudes(ephemeris, "jupiter", [_dt(2020, 1, 1), _dt(2020, 1, 2)])
    assert not out.flags.writeable
    with pytest.raises(ValueError):
        out[0] = 1.0


# =============================================================================================
# export: sky chart helpers (ecliptic latitudes of the bodies, bright stars on the ecliptic of date)
# =============================================================================================

# Hipparcos J2000 positions (RA, Dec in degrees) and ecliptic J2000 coordinates of reference stars,
# from the Hipparcos catalogue (ESA 1997) as given by SIMBAD; the J2000 ecliptic longitudes plus
# general precession (50.29"/yr) give the ecliptic-of-date longitudes for 2022-01-01:
#   Regulus  (HIP 49669) lambda 149.83 + 0.31 = 150.14, beta +0.46
#   Spica    (HIP 65474) lambda 203.84 + 0.31 = 204.15, beta -2.05
#   Polaris  (HIP 11767) beta +66.10
_REF_STARS = {
    "regulus": (152.09296, 11.96721, 150.14, 0.46),
    "spica": (201.29825, -11.16132, 204.15, -2.05),
    "polaris": (37.95456, 89.26411, None, 66.10),
}


def test_j2000_to_ecliptic_of_date_reference_stars() -> None:
    names = list(_REF_STARS)
    ra = [_REF_STARS[n][0] for n in names]
    dec = [_REF_STARS[n][1] for n in names]
    lon, lat = sky.j2000_to_ecliptic_of_date(ra, dec, _dt(2022, 1, 1))
    for i, n in enumerate(names):
        _, _, ref_lon, ref_lat = _REF_STARS[n]
        assert abs(lat[i] - ref_lat) < 0.05, (n, lat[i])
        if ref_lon is not None:
            assert abs(sky._wrap180(lon[i] - ref_lon)) < 0.05, (n, lon[i])


def test_j2000_to_ecliptic_of_date_ranges_and_pole() -> None:
    # The north ecliptic pole of J2000 (RA 18h, Dec 66.56 deg) stays within 0.01 deg of the pole of date.
    lon, lat = sky.j2000_to_ecliptic_of_date([270.0, 0.0, 359.999, -45.0], [66.56071, 0.0, -89.9, 10.0], _dt(2022, 1, 1))
    assert lat[0] > 89.99
    assert np.all((lon >= 0.0) & (lon < 360.0)) and np.all((lat >= -90.0) & (lat <= 90.0))
    with pytest.raises(ValueError):
        sky.j2000_to_ecliptic_of_date([1.0, 2.0], [1.0], _dt(2022, 1, 1))
    with pytest.raises(ValueError, match="naive"):
        sky.j2000_to_ecliptic_of_date([1.0], [1.0], datetime(2022, 1, 1))


def test_star_frame_matches_planet_frame(ephemeris) -> None:
    # The same rotation as the planets: Skyfield's own apparent position of Regulus (with aberration,
    # up to about 0.006 deg) agrees with the fixed-direction conversion within 0.01 deg.
    from skyfield.api import Star, load
    from skyfield.framelib import ecliptic_frame

    ra, dec, _, _ = _REF_STARS["regulus"]
    t = load.timescale(builtin=True).from_datetime(_dt(2022, 1, 1))
    lat_s, lon_s, _ = (ephemeris["earth"].at(t).observe(Star(ra_hours=ra / 15.0, dec_degrees=dec))
                       .apparent().frame_latlon(ecliptic_frame))
    lon, lat = sky.j2000_to_ecliptic_of_date([ra], [dec], _dt(2022, 1, 1))
    assert abs(sky._wrap180(lon[0] - lon_s.degrees)) < 0.01
    assert abs(lat[0] - lat_s.degrees) < 0.01


def test_ecliptic_latitudes_bounds(ephemeris) -> None:
    times = [_dt(2020, 1, 1) + timedelta(days=i) for i in range(0, 1461, 3)]
    moon = sky.ecliptic_latitudes(ephemeris, "moon", times)
    assert moon.shape == (len(times),) and not moon.flags.writeable
    assert np.abs(moon).max() <= 5.4 and np.abs(moon).max() > 4.9  # the Moon's orbit is inclined about 5.1 deg
    assert np.abs(sky.ecliptic_latitudes(ephemeris, "sun", times)).max() < 0.001
    assert np.abs(sky.ecliptic_latitudes(ephemeris, "pluto", times)).max() <= 18.0
    assert sky.ecliptic_latitudes(ephemeris, "mars", []).shape == (0,)
    with pytest.raises(ValueError, match="unknown body"):
        sky.ecliptic_latitudes(ephemeris, "vulcan", times[:1])


def test_ecliptic_latitude_at_total_lunar_eclipse(ephemeris) -> None:
    # Total lunar eclipse of 2021-05-26, greatest eclipse 11:18:43 UTC (NASA eclipse catalogue): the Moon
    # stands near a node, so its ecliptic latitude is well under the Moon's radius plus the umbra's (~0.9 deg).
    lat = sky.ecliptic_latitudes(ephemeris, "moon", [_dt(2021, 5, 26, 11, 19, 0)])
    assert abs(lat[0]) < 0.6