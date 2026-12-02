"""Sky events: discrete, named astronomical events from the JPL ephemeris.

Entertainment and educational project. Not financial advice. There is no scientific evidence that
astrology predicts returns. Paper trading only. This module computes astronomy only and makes no claim
that any event moves a market.

All positions are geocentric apparent, tropical ecliptic of date. All timestamps are UTC.
The module is pure: no file or network I/O, no clock, no randomness. The caller passes in a loaded
ephemeris (see ``astral_autopsy.sky_ephemeris``).

Design: ``.kiro/specs/sky-events/design.md``.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from numbers import Real
from types import MappingProxyType
from typing import TYPE_CHECKING, Any

import numpy as np
from skyfield import eclipselib
from skyfield.api import load
from skyfield.framelib import ecliptic_frame

if TYPE_CHECKING:  # pragma: no cover
    from skyfield.jpllib import SpiceKernel

# ---------------------------------------------------------------------------------------------
# Public constants (Req 1.6, 1.7, 8.3)
# ---------------------------------------------------------------------------------------------

KIND_MOON_PHASE = "moon_phase"
KIND_MOON_SIGN_INGRESS = "moon_sign_ingress"
KIND_MERCURY_RETROGRADE = "mercury_retrograde"
KIND_ASPECT = "aspect"
KIND_LUNAR_ECLIPSE = "lunar_eclipse"
KIND_SUN_INGRESS = "sun_ingress"
EVENT_KINDS = (
    KIND_MOON_PHASE,
    KIND_MOON_SIGN_INGRESS,
    KIND_MERCURY_RETROGRADE,
    KIND_ASPECT,
    KIND_LUNAR_ECLIPSE,
    KIND_SUN_INGRESS,
)

SIGNS = (
    "aries", "taurus", "gemini", "cancer", "leo", "virgo",
    "libra", "scorpio", "sagittarius", "capricorn", "aquarius", "pisces",
)
MOON_PHASES: Mapping[str, float] = MappingProxyType(
    {"new": 0.0, "first_quarter": 90.0, "full": 180.0, "last_quarter": 270.0}
)
ASPECT_ANGLES: Mapping[str, float] = MappingProxyType(
    {"conjunction": 0.0, "sextile": 60.0, "square": 90.0, "trine": 120.0, "opposition": 180.0}
)
ECLIPSE_TYPES = ("penumbral", "partial", "total")
RETROGRADE_SUBTYPES = ("start", "end")
SUBTYPES: Mapping[str, tuple[str, ...]] = MappingProxyType(
    {
        KIND_MOON_PHASE: tuple(MOON_PHASES),
        KIND_MOON_SIGN_INGRESS: SIGNS,
        KIND_MERCURY_RETROGRADE: RETROGRADE_SUBTYPES,
        KIND_ASPECT: tuple(ASPECT_ANGLES),
        KIND_LUNAR_ECLIPSE: ECLIPSE_TYPES,
        KIND_SUN_INGRESS: SIGNS,
    }
)
SUPPORTED_BODIES = (
    "sun", "moon", "mercury", "venus", "mars", "jupiter", "saturn", "uranus", "neptune", "pluto",
)
# Fixed before any backtest; never changed on the basis of results (Req 8.3).
DEFAULT_PAIRS = (("jupiter", "venus"), ("mars", "saturn"), ("jupiter", "saturn"))
DEFAULT_ORB_DEG = 3.0

# ---------------------------------------------------------------------------------------------
# Internal constants (fixed, documented in the design; never tuned on market results)
# ---------------------------------------------------------------------------------------------

GRID_ANCHOR_TT_JD = 2451545.0  # J2000.0 TT
GRID_STEP_DAYS = 0.25
SEARCH_PAD_DAYS = 1.0
REFINE_BISECTIONS = 12  # bracket 6 h / 4096 = 5.27 s, then one secant step
RATE_HALF_WINDOW_DAYS = 1 / 24  # +-1 h central difference (Req 11.13)
COVERAGE_MARGIN_DAYS = 7.0  # > 5 d: eclipselib's find_maxima samples one 5-day step beyond its span
ECLIPSE_BLOCK_DAYS = 360.0
ECLIPSE_BLOCK_MARGIN_DAYS = 20.0
WINDOW_WALK_CHUNK_STEPS = 4  # first chunk; doubles each round. Affects speed only, never results.
DETAIL_FLOAT_DECIMALS = 6

# de421 keys; planetary system barycenters for planets with satellites (Req 8.4).
_BODY_KEYS: Mapping[str, str] = MappingProxyType(
    {
        "sun": "sun",
        "moon": "moon",
        "mercury": "mercury",
        "venus": "venus",
        "mars": "mars barycenter",
        "jupiter": "jupiter barycenter",
        "saturn": "saturn barycenter",
        "uranus": "uranus barycenter",
        "neptune": "neptune barycenter",
        "pluto": "pluto barycenter",
    }
)

# Built once at import from data bundled with Skyfield: no network, no file writes (verified, task 4.1).
_TS = load.timescale(builtin=True)

_ID_RE = re.compile(
    r"(?P<kind>[a-z_]+):(?P<subtype>[a-z_]+):(?P<b1>[a-z]+)(?:\+(?P<b2>[a-z]+))?:(?P<ts>[0-9]{8}T[0-9]{6}Z)",
    re.ASCII,
)
_ID_TS_FORMAT = "%Y%m%dT%H%M%SZ"


# ---------------------------------------------------------------------------------------------
# Datetime validation
# ---------------------------------------------------------------------------------------------


def _check_aware(value: Any, name: str) -> None:
    if not isinstance(value, datetime):
        raise TypeError(f"{name} must be a datetime, got {type(value).__name__}: {value!r}")
    if value.utcoffset() is None:
        raise ValueError(f"{name}: timezone-aware UTC datetime required, got naive {value!r}")


def _check_zero_offset(value: datetime, name: str) -> datetime:
    offset = value.utcoffset()
    if offset != timedelta(0):
        raise ValueError(f"{name} must be UTC (offset 0), got offset {offset} in {value.isoformat()}")
    # Normalize to a plain datetime with timezone.utc (drops pandas/ZoneInfo subtleties).
    return datetime(
        value.year, value.month, value.day, value.hour, value.minute, value.second,
        value.microsecond, tzinfo=timezone.utc,
    )


def _check_utc(value: Any, name: str) -> datetime:
    _check_aware(value, name)
    return _check_zero_offset(value, name)


# ---------------------------------------------------------------------------------------------
# Event ids (Req 10)
# ---------------------------------------------------------------------------------------------


def _check_kind_subtype_bodies(kind: Any, subtype: Any, bodies: Any) -> None:
    if kind not in EVENT_KINDS:
        raise ValueError(f"unknown kind {kind!r}; allowed: {EVENT_KINDS}")
    if subtype not in SUBTYPES[kind]:
        raise ValueError(f"subtype {subtype!r} not allowed for kind {kind!r}; allowed: {SUBTYPES[kind]}")
    if not isinstance(bodies, tuple) or len(bodies) not in (1, 2):
        raise ValueError(f"bodies must be a tuple of one or two body names, got {bodies!r}")
    for b in bodies:
        if b not in SUPPORTED_BODIES:
            raise ValueError(f"unknown body {b!r} in {bodies!r}; supported: {SUPPORTED_BODIES}")
    if len(bodies) == 2 and not bodies[0] < bodies[1]:
        raise ValueError(f"two bodies must be distinct and in alphabetical order, got {bodies!r}")


def make_event_id(kind: str, subtype: str, bodies: tuple[str, ...], ts_utc: datetime) -> str:
    """Build ``<kind>:<subtype>:<body1>[+<body2>]:<YYYYMMDDTHHMMSSZ>`` (seconds truncated)."""
    _check_kind_subtype_bodies(kind, subtype, bodies)
    ts = _check_utc(ts_utc, "ts_utc")
    stamp = (
        f"{ts.year:04d}{ts.month:02d}{ts.day:02d}T{ts.hour:02d}{ts.minute:02d}{ts.second:02d}Z"
    )
    return f"{kind}:{subtype}:{'+'.join(bodies)}:{stamp}"


def parse_event_id(event_id: str) -> tuple[str, str, tuple[str, ...], datetime]:
    """Inverse of :func:`make_event_id`. Raises ``ValueError`` quoting the input if malformed."""
    if not isinstance(event_id, str):
        raise ValueError(f"malformed event id {event_id!r}: not a string")
    m = _ID_RE.fullmatch(event_id)
    if m is None:
        raise ValueError(f"malformed event id {event_id!r}")
    bodies = (m["b1"],) if m["b2"] is None else (m["b1"], m["b2"])
    try:
        _check_kind_subtype_bodies(m["kind"], m["subtype"], bodies)
        ts = datetime.strptime(m["ts"], _ID_TS_FORMAT).replace(tzinfo=timezone.utc)
    except ValueError as exc:
        raise ValueError(f"malformed event id {event_id!r}: {exc}") from None
    if make_event_id(m["kind"], m["subtype"], bodies, ts) != event_id:
        raise ValueError(f"malformed event id {event_id!r}: not in canonical form")
    return m["kind"], m["subtype"], bodies, ts


# ---------------------------------------------------------------------------------------------
# SkyEvent (Req 1)
# ---------------------------------------------------------------------------------------------


def _check_finite_real(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, Real) or not math.isfinite(float(value)):
        raise ValueError(f"{name} must be a finite real number, got {value!r}")
    return float(value)


@dataclass(frozen=True, slots=True)
class SkyEvent:
    """One detected sky event. Immutable; ``details`` is a read-only mapping with sorted keys."""

    event_id: str
    ts_utc: datetime
    kind: str
    subtype: str
    bodies: tuple[str, ...]
    exact_angle: float
    orb: float
    details: Mapping[str, str | float | int] = field(hash=False)

    def __post_init__(self) -> None:
        ts = _check_utc(self.ts_utc, "ts_utc")
        if ts.microsecond != 0:
            raise ValueError(f"ts_utc must be whole seconds, got {ts.isoformat()}")
        _check_kind_subtype_bodies(self.kind, self.subtype, self.bodies)
        exact_angle = _check_finite_real(self.exact_angle, "exact_angle")
        orb = _check_finite_real(self.orb, "orb")
        if not isinstance(self.details, Mapping):
            raise ValueError(f"details must be a mapping, got {type(self.details).__name__}")
        items: dict[str, str | float | int] = {}
        for key in sorted(self.details):
            value = self.details[key]
            if not isinstance(key, str):
                raise ValueError(f"details keys must be str, got {key!r}")
            if isinstance(value, bool) or not isinstance(value, (str, int, float)):
                raise ValueError(f"details[{key!r}] must be str, int or float, got {value!r}")
            if isinstance(value, float) and not math.isfinite(value):
                raise ValueError(f"details[{key!r}] must be finite, got {value!r}")
            items[key] = value
        expected = make_event_id(self.kind, self.subtype, self.bodies, ts)
        if self.event_id != expected:
            raise ValueError(f"event_id {self.event_id!r} does not match its fields ({expected!r})")
        object.__setattr__(self, "ts_utc", ts)
        object.__setattr__(self, "exact_angle", exact_angle)
        object.__setattr__(self, "orb", orb)
        object.__setattr__(self, "details", MappingProxyType(items))


def _event(
    kind: str,
    subtype: str,
    bodies: tuple[str, ...],
    ts_utc: datetime,
    exact_angle: float,
    orb: float,
    details: Mapping[str, str | float | int],
) -> SkyEvent:
    return SkyEvent(
        make_event_id(kind, subtype, bodies, ts_utc), ts_utc, kind, subtype, bodies,
        exact_angle, orb, details,
    )


# ---------------------------------------------------------------------------------------------
# Angle helpers (Req 8.11, 11.4, 11.6, 11.7)
# ---------------------------------------------------------------------------------------------


def _norm360(x: Any) -> Any:
    """Map to [0, 360). ``mod`` can round a tiny negative up to exactly 360.0; that becomes 0.0."""
    scalar = np.ndim(x) == 0
    a = np.mod(np.asarray(x, dtype=float), 360.0)
    a = np.where(a >= 360.0, 0.0, a) + 0.0  # + 0.0 turns -0.0 into 0.0
    return float(a) if scalar else a


def _wrap180(x: Any) -> Any:
    """Map to (-180, 180]. Values already in range pass through bit for bit."""
    scalar = np.ndim(x) == 0
    v = np.asarray(x, dtype=float)
    r = np.mod(v, 360.0)  # [0, 360]
    r = np.where(r > 180.0, r - 360.0, r)  # 360.0 -> 0.0
    out = np.where((v > -180.0) & (v <= 180.0), v, r) + 0.0
    return float(out) if scalar else out


def _round_detail(x: float) -> float:
    return round(float(x), DETAIL_FLOAT_DECIMALS) + 0.0


def _round_deg(x: float) -> float:
    """Round a longitude for ``details`` and keep it in [0, 360) after rounding."""
    return float(_norm360(_round_detail(x)))


def aspect_orb(lon_a: float, lon_b: float, aspect_angle: float) -> float:
    """Orb: |separation - aspect_angle|, separation in [0, 180]. Symmetric by construction."""
    a = _check_finite_real(lon_a, "lon_a")
    b = _check_finite_real(lon_b, "lon_b")
    if (
        isinstance(aspect_angle, bool)
        or not isinstance(aspect_angle, Real)
        or float(aspect_angle) not in ASPECT_ANGLES.values()
    ):
        raise ValueError(
            f"aspect_angle must be one of {tuple(ASPECT_ANGLES.values())}, got {aspect_angle!r}"
        )
    lo, hi = sorted((_norm360(a), _norm360(b)))
    d = hi - lo
    sep = min(d, 360.0 - d)
    return abs(sep - float(aspect_angle))


# ---------------------------------------------------------------------------------------------
# Time, coverage and positions
# ---------------------------------------------------------------------------------------------


def _x_from_datetime(dt: datetime) -> float:
    """TT days since GRID_ANCHOR_TT_JD."""
    t = _TS.from_datetime(dt)
    return float((t.whole - GRID_ANCHOR_TT_JD) + t.tt_fraction)


def _time_from_x(x: Any):
    return _TS.tt_jd(GRID_ANCHOR_TT_JD, np.asarray(x, dtype=float))


def _datetimes_from_x(x: np.ndarray) -> list[datetime]:
    """UTC datetimes truncated to whole seconds (Skyfield first rounds to the microsecond)."""
    x = np.asarray(x, dtype=float)
    if x.size == 0:
        return []
    dts = _time_from_x(x).utc_datetime()
    return [d.replace(microsecond=0) for d in dts]


def coverage(ephemeris: SpiceKernel) -> tuple[datetime, datetime]:
    """Usable UTC span of the loaded kernel: segment intersection shrunk by COVERAGE_MARGIN_DAYS."""
    segments = list(ephemeris.spk.segments)
    if not segments:
        raise ValueError("ephemeris has no segments")
    start_jd = max(float(s.start_jd) for s in segments) + COVERAGE_MARGIN_DAYS
    end_jd = min(float(s.end_jd) for s in segments) - COVERAGE_MARGIN_DAYS
    if not start_jd < end_jd:
        raise ValueError("ephemeris segments have no usable common span")
    start = _TS.tdb_jd(start_jd).utc_datetime()
    end = _TS.tdb_jd(end_jd).utc_datetime()
    if start.microsecond:
        start = start.replace(microsecond=0) + timedelta(seconds=1)
    return start, end.replace(microsecond=0)


def _check_instant(ephemeris: SpiceKernel, t: Any, name: str = "t") -> datetime:
    t = _check_utc(t, name)
    cov0, cov1 = coverage(ephemeris)
    if not cov0 <= t <= cov1:
        raise ValueError(
            f"{name}={t.isoformat()} is outside the ephemeris coverage "
            f"[{cov0.isoformat()}, {cov1.isoformat()}]"
        )
    return t


def _check_body(body: Any) -> str:
    if not isinstance(body, str) or body not in SUPPORTED_BODIES:
        raise ValueError(f"unknown body {body!r}; supported: {SUPPORTED_BODIES}")
    return body


def _apparent_lons(ephemeris: SpiceKernel, bodies: Iterable[str], t) -> dict[str, np.ndarray]:
    """Geocentric apparent ecliptic-of-date longitudes in [0, 360) degrees; one earth.at(t)."""
    earth = ephemeris["earth"].at(t)
    out: dict[str, np.ndarray] = {}
    for body in bodies:
        _, lon, _ = earth.observe(ephemeris[_BODY_KEYS[body]]).apparent().frame_latlon(ecliptic_frame)
        out[body] = _norm360(lon.degrees)
    return out


def _lons_at_x(ephemeris: SpiceKernel, bodies: Iterable[str], x: Any) -> dict[str, np.ndarray]:
    return _apparent_lons(ephemeris, bodies, _time_from_x(np.atleast_1d(np.asarray(x, dtype=float))))


def ecliptic_longitude(ephemeris: SpiceKernel, body: str, t: datetime) -> float:
    """Geocentric apparent ecliptic longitude of ``body`` at ``t``, degrees in [0, 360)."""
    body = _check_body(body)
    t = _check_instant(ephemeris, t)
    return float(_lons_at_x(ephemeris, (body,), _x_from_datetime(t))[body][0])


def ecliptic_longitudes(ephemeris: SpiceKernel, body: str, times: Sequence[datetime]) -> np.ndarray:
    """Vectorised :func:`ecliptic_longitude`: geocentric apparent, ecliptic of date, degrees in [0, 360).

    Added for the ``rules`` spec. Every element is validated like ``t`` of ``ecliptic_longitude``
    (aware, zero offset, inside coverage); coverage is computed once. Returns a read-only array.
    """
    body = _check_body(body)
    if isinstance(times, (str, bytes)) or not isinstance(times, Sequence):
        raise TypeError(f"times must be a sequence of datetimes, got {type(times).__name__}")
    cov0, cov1 = coverage(ephemeris) if len(times) else (None, None)
    xs = []
    for i, t in enumerate(times):
        name = f"times[{i}]"
        t = _check_utc(t, name)
        if not cov0 <= t <= cov1:
            raise ValueError(
                f"{name}={t.isoformat()} is outside the ephemeris coverage "
                f"[{cov0.isoformat()}, {cov1.isoformat()}]"
            )
        xs.append(_x_from_datetime(t))
    if xs:
        out = np.array(_lons_at_x(ephemeris, (body,), np.asarray(xs, dtype=float))[body], dtype=float)
    else:
        out = np.empty(0, dtype=float)
    out.flags.writeable = False
    return out


def moon_phase_angle(ephemeris: SpiceKernel, t: datetime) -> float:
    """Elongation: Moon longitude minus Sun longitude, mod 360, degrees in [0, 360)."""
    t = _check_instant(ephemeris, t)
    lons = _lons_at_x(ephemeris, ("moon", "sun"), _x_from_datetime(t))
    return float(_norm360(lons["moon"][0] - lons["sun"][0]))


# ---------------------------------------------------------------------------------------------
# Sky chart helpers (added for the export's sky/chart.json; additive, used nowhere else)
# ---------------------------------------------------------------------------------------------


def ecliptic_latitudes(ephemeris: SpiceKernel, body: str, times: Sequence[datetime]) -> np.ndarray:
    """Geocentric apparent ecliptic-of-date latitudes of ``body`` at ``times``, degrees in [-90, 90].

    Same frame, validation and positions as :func:`ecliptic_longitudes` (one ``earth.at`` per call,
    ``observe().apparent().frame_latlon(ecliptic_frame)``); only the latitude is returned. Read-only array.
    """
    body = _check_body(body)
    if isinstance(times, (str, bytes)) or not isinstance(times, Sequence):
        raise TypeError(f"times must be a sequence of datetimes, got {type(times).__name__}")
    if not len(times):
        out = np.empty(0, dtype=float)
        out.flags.writeable = False
        return out
    cov0, cov1 = coverage(ephemeris)
    xs = []
    for i, t in enumerate(times):
        name = f"times[{i}]"
        t = _check_utc(t, name)
        if not cov0 <= t <= cov1:
            raise ValueError(
                f"{name}={t.isoformat()} is outside the ephemeris coverage "
                f"[{cov0.isoformat()}, {cov1.isoformat()}]"
            )
        xs.append(_x_from_datetime(t))
    tt = _time_from_x(np.asarray(xs, dtype=float))
    lat, _, _ = ephemeris["earth"].at(tt).observe(ephemeris[_BODY_KEYS[body]]).apparent().frame_latlon(ecliptic_frame)
    out = np.array(lat.degrees, dtype=float) + 0.0
    out.flags.writeable = False
    return out


def j2000_to_ecliptic_of_date(
    ra_deg: Sequence[float] | np.ndarray, dec_deg: Sequence[float] | np.ndarray, t: datetime
) -> tuple[np.ndarray, np.ndarray]:
    """Fixed J2000 (ICRS) directions -> (longitude in [0, 360), latitude) on the ecliptic of date at ``t``.

    Uses Skyfield's ``ecliptic_frame.rotation_at(t)`` (precession, nutation, true obliquity), the same
    rotation that :func:`ecliptic_longitudes` applies to planets, so stars and planets share one frame.
    The directions are treated as fixed: no proper motion, annual aberration or parallax is applied
    (each below 0.02 degrees for the bright stars over the years shown; aberration is at most
    about 0.006 degrees). Pure: no ephemeris, file or clock; the timescale is Skyfield's built-in one.
    """
    ts = _check_utc(t, "t")
    ra = np.radians(np.asarray(ra_deg, dtype=float))
    dec = np.radians(np.asarray(dec_deg, dtype=float))
    if ra.shape != dec.shape or ra.ndim != 1:
        raise ValueError("ra_deg and dec_deg must be 1D sequences of the same length")
    if not (np.all(np.isfinite(ra)) and np.all(np.isfinite(dec))):
        raise ValueError("ra_deg and dec_deg must be finite")
    v = np.stack([np.cos(dec) * np.cos(ra), np.cos(dec) * np.sin(ra), np.sin(dec)])
    rot = np.asarray(ecliptic_frame.rotation_at(_TS.from_datetime(ts)), dtype=float)
    e = rot @ v
    lon = _norm360(np.degrees(np.arctan2(e[1], e[0])))
    lat = np.degrees(np.arcsin(np.clip(e[2], -1.0, 1.0)))
    return np.atleast_1d(lon).astype(float), np.atleast_1d(lat).astype(float) + 0.0


# ---------------------------------------------------------------------------------------------
# Anchored grid and root refinement (design item 2)
# ---------------------------------------------------------------------------------------------


def _grid(x0: float, x1: float) -> np.ndarray:
    """Absolute grid points k * GRID_STEP_DAYS covering [x0 - pad, x1 + pad], snapped outward."""
    k_lo = math.floor((x0 - SEARCH_PAD_DAYS) / GRID_STEP_DAYS)
    k_hi = math.ceil((x1 + SEARCH_PAD_DAYS) / GRID_STEP_DAYS)
    return np.arange(k_lo, k_hi + 1, dtype=np.int64).astype(float) * GRID_STEP_DAYS


def _sign_change_cells(g: np.ndarray, max_abs: float | None = None) -> np.ndarray:
    """Indices i where (g[i] >= 0) != (g[i+1] >= 0); optionally both |g| < max_abs."""
    g = np.asarray(g, dtype=float)
    pos = g >= 0.0
    idx = np.nonzero(pos[:-1] != pos[1:])[0]
    if max_abs is not None:
        keep = (np.abs(g[idx]) < max_abs) & (np.abs(g[idx + 1]) < max_abs)
        idx = idx[keep]
    return idx


def _refine(
    fn: Callable[[np.ndarray], np.ndarray],
    lo: Any,
    hi: Any,
    glo: Any = None,
    ghi: Any = None,
) -> np.ndarray:
    """Vectorized root refinement with a fixed iteration count (no tolerance-based early exit).

    REFINE_BISECTIONS bisections keep ``(g(lo) >= 0) != (g(hi) >= 0)``, then one secant step
    clamped to the final bracket. ``fn`` maps an array of x (one per bracket) to g values.
    """
    lo = np.array(lo, dtype=float, ndmin=1)
    hi = np.array(hi, dtype=float, ndmin=1)
    if lo.size == 0:
        return lo
    glo = np.asarray(fn(lo), dtype=float) if glo is None else np.array(glo, dtype=float, ndmin=1)
    ghi = np.asarray(fn(hi), dtype=float) if ghi is None else np.array(ghi, dtype=float, ndmin=1)
    plo = glo >= 0.0
    if np.any(plo == (ghi >= 0.0)):
        raise ValueError("_refine: a bracket has no sign change")
    for _ in range(REFINE_BISECTIONS):
        mid = 0.5 * (lo + hi)
        gm = np.asarray(fn(mid), dtype=float)
        same = (gm >= 0.0) == plo
        lo = np.where(same, mid, lo)
        glo = np.where(same, gm, glo)
        hi = np.where(same, hi, mid)
        ghi = np.where(same, ghi, gm)
    x = lo + (hi - lo) * (glo / (glo - ghi))
    return np.clip(x, lo, hi)


# ---------------------------------------------------------------------------------------------
# detect: validation
# ---------------------------------------------------------------------------------------------


def _canonical_pairs(pairs: Any) -> tuple[tuple[str, str], ...]:
    """Validate the pair list; return sorted pairs, duplicates dropped in first-seen order."""

    def fail(what: str) -> ValueError:
        return ValueError(f"{what}; supported bodies: {SUPPORTED_BODIES}")

    if isinstance(pairs, (str, bytes)) or not isinstance(pairs, Iterable):
        raise fail(f"pairs must be an iterable of two-body pairs, got {pairs!r}")
    out: list[tuple[str, str]] = []
    for entry in pairs:
        if isinstance(entry, (str, bytes)) or not isinstance(entry, Sequence) or len(entry) != 2:
            raise fail(f"bad pair entry {entry!r}: expected two body names")
        a, b = entry[0], entry[1]
        for body in (a, b):
            if not isinstance(body, str) or body not in SUPPORTED_BODIES:
                raise fail(f"bad pair entry {entry!r}: unknown body {body!r}")
        if a == b:
            raise fail(f"bad pair entry {entry!r}: the same body twice")
        canon = (a, b) if a < b else (b, a)
        if canon not in out:
            out.append(canon)
    return tuple(out)


def _check_orb(orb: Any) -> float:
    message = f"orb must be > 0 and < 30 degrees, got {orb!r}"
    if isinstance(orb, bool) or not isinstance(orb, Real):
        raise ValueError(message)
    value = float(orb)
    if not (math.isfinite(value) and 0.0 < value < 30.0):
        raise ValueError(message)
    return value


# ---------------------------------------------------------------------------------------------
# detect: event kinds
# ---------------------------------------------------------------------------------------------


def _moon_phase_events(
    ephemeris: SpiceKernel, grid: np.ndarray, lons: Mapping[str, np.ndarray]
) -> list[SkyEvent]:
    elong = _norm360(lons["moon"] - lons["sun"])
    q = np.clip(np.floor(elong / 90.0).astype(np.int64), 0, 3)
    cells = np.nonzero(q[:-1] != q[1:])[0]
    if cells.size == 0:
        return []
    bad = q[cells + 1] != (q[cells] + 1) % 4
    if np.any(bad):
        at = _datetimes_from_x(grid[cells[bad][:1]])[0]
        raise RuntimeError(f"moon phase invariant broken: elongation quadrant did not step forward near {at}")
    target = 90.0 * q[cells + 1]

    def g(x: np.ndarray) -> np.ndarray:
        lx = _lons_at_x(ephemeris, ("moon", "sun"), x)
        return _wrap180(_norm360(lx["moon"] - lx["sun"]) - target)

    roots = _refine(
        g, grid[cells], grid[cells + 1],
        _wrap180(elong[cells] - target), _wrap180(elong[cells + 1] - target),
    )
    at_root = _lons_at_x(ephemeris, ("moon", "sun"), roots)
    names = {v: k for k, v in MOON_PHASES.items()}
    events = []
    for i, ts in enumerate(_datetimes_from_x(roots)):
        angle = float(target[i])
        events.append(
            _event(
                KIND_MOON_PHASE, names[angle], ("moon", "sun"), ts, angle, 0.0,
                {
                    "moon_lon_deg": _round_deg(at_root["moon"][i]),
                    "sun_lon_deg": _round_deg(at_root["sun"][i]),
                },
            )
        )
    return events


def _ingress_events(
    ephemeris: SpiceKernel, grid: np.ndarray, lon: np.ndarray, body: str, kind: str
) -> list[SkyEvent]:
    sign = np.clip(np.floor(lon / 30.0).astype(np.int64), 0, 11)
    cells = np.nonzero(sign[:-1] != sign[1:])[0]
    if cells.size == 0:
        return []
    bad = sign[cells + 1] != (sign[cells] + 1) % 12
    if np.any(bad):
        at = _datetimes_from_x(grid[cells[bad][:1]])[0]
        raise RuntimeError(f"{kind} invariant broken: {body} sign did not step forward near {at}")
    boundary = 30.0 * sign[cells + 1]

    def g(x: np.ndarray) -> np.ndarray:
        return _wrap180(_lons_at_x(ephemeris, (body,), x)[body] - boundary)

    roots = _refine(
        g, grid[cells], grid[cells + 1],
        _wrap180(lon[cells] - boundary), _wrap180(lon[cells + 1] - boundary),
    )
    events = []
    for i, ts in enumerate(_datetimes_from_x(roots)):
        s_hi = int(sign[cells[i] + 1])
        s_lo = int(sign[cells[i]])
        events.append(
            _event(
                kind, SIGNS[s_hi], (body,), ts, float(boundary[i]), 0.0,
                {"sign_index": s_hi, "from_sign": SIGNS[s_lo]},
            )
        )
    return events


def _mercury_rate(ephemeris: SpiceKernel, x: Any) -> np.ndarray:
    """Central-difference longitude rate of Mercury, deg/day: wrap180(lon(x+H) - lon(x-H)) / 2H.

    One definition for the station search, ``is_retrograde`` and Req 11.13. ``wrap180`` keeps the
    360 -> 0 wrap from reading as a retrograde (Mercury moves at most ~0.2 deg in 2 h).
    """
    x = np.atleast_1d(np.asarray(x, dtype=float))
    h = RATE_HALF_WINDOW_DAYS
    both = _lons_at_x(ephemeris, ("mercury",), np.concatenate((x + h, x - h)))["mercury"]
    n = x.size
    return _wrap180(both[:n] - both[n:]) / (2.0 * h)


def is_retrograde(ephemeris: SpiceKernel, t: datetime) -> bool:
    """True exactly when Mercury's +-1 h central-difference longitude change at ``t`` is negative."""
    t = _check_instant(ephemeris, t)
    return bool(_mercury_rate(ephemeris, _x_from_datetime(t))[0] < 0.0)


def _mercury_station_events(ephemeris: SpiceKernel, grid: np.ndarray) -> list[SkyEvent]:
    rate = _mercury_rate(ephemeris, grid)
    cells = _sign_change_cells(rate)
    if cells.size == 0:
        return []
    # rate >= 0 -> < 0 is a station retrograde (start); the reverse is a station direct (end).
    starts = rate[cells] >= 0.0
    if np.any(starts[1:] == starts[:-1]):
        i = int(np.nonzero(starts[1:] == starts[:-1])[0][0]) + 1
        at = _datetimes_from_x(grid[cells[i : i + 1]])[0]
        raise RuntimeError(f"mercury_retrograde invariant broken: stations do not alternate near {at}")
    roots = _refine(
        lambda xx: _mercury_rate(ephemeris, xx), grid[cells], grid[cells + 1],
        rate[cells], rate[cells + 1],
    )
    lon = _lons_at_x(ephemeris, ("mercury",), roots)["mercury"]
    events = []
    for i, ts in enumerate(_datetimes_from_x(roots)):
        angle = _round_deg(lon[i])
        events.append(
            _event(
                KIND_MERCURY_RETROGRADE, "start" if starts[i] else "end", ("mercury",), ts, angle, 0.0,
                {"sign": SIGNS[min(int(angle // 30.0), 11)]},
            )
        )
    return events


# Signed-difference targets D = lon_a - lon_b (design item 1) and their aspect names.
_ASPECT_TARGETS: Mapping[float, str] = MappingProxyType(
    {
        0.0: "conjunction", 60.0: "sextile", 90.0: "square", 120.0: "trine",
        180.0: "opposition", 240.0: "trine", 270.0: "square", 300.0: "sextile",
    }
)
_CROSSING_MAX_ABS = 45.0  # |g_T| bound that rejects the +-180 wrap jump of g_T


def _utc_str(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _window_walk(
    abs_g: Callable[[np.ndarray, np.ndarray], np.ndarray],
    roots: np.ndarray,
    targets: np.ndarray,
    orb: float,
    direction: int,
    k_min: int,
    k_max: int,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Walk the anchored grid outward from each root to the first sample with |g_T| >= orb.

    Returns (inside, outside, clipped): ``inside`` is the last sample inside the orb (the root
    itself if the very first sample is outside); ``outside`` is NaN where the walk hit the coverage
    limit first (then ``clipped`` is True). Chunk sizes double each round; the result depends only
    on the first outside sample, not on the chunking.
    """
    step = GRID_STEP_DAYS
    n = roots.size
    if direction > 0:
        k_next = np.floor(roots / step).astype(np.int64) + 1
    else:
        k_next = np.ceil(roots / step).astype(np.int64) - 1
    inside = roots.copy()
    outside = np.full(n, np.nan)
    clipped = np.zeros(n, dtype=bool)
    active = np.arange(n)
    chunk = WINDOW_WALK_CHUNK_STEPS
    while active.size:
        ks = k_next[active, None] + direction * np.arange(chunk, dtype=np.int64)[None, :]
        valid = (ks >= k_min) & (ks <= k_max)
        xs = ks.astype(float) * step
        vals = np.full(ks.shape, -np.inf)
        if np.any(valid):
            tt = np.broadcast_to(targets[active, None], ks.shape)
            vals[valid] = abs_g(xs[valid], tt[valid])
        out = valid & (vals - orb >= 0.0)
        still: list[int] = []
        for row, i in enumerate(active):
            hits = np.nonzero(out[row])[0]
            stop = np.nonzero(~valid[row])[0]
            first_stop = stop[0] if stop.size else chunk
            if hits.size and hits[0] < first_stop:
                j = int(hits[0])
                outside[i] = xs[row, j]
                if j > 0:
                    inside[i] = xs[row, j - 1]
            elif stop.size:
                if first_stop > 0:
                    inside[i] = xs[row, first_stop - 1]
                clipped[i] = True
            else:
                inside[i] = xs[row, -1]
                k_next[i] = ks[row, -1] + direction
                still.append(i)
        active = np.array(still, dtype=np.int64)
        chunk *= 2
    return inside, outside, clipped


def _aspect_events(
    ephemeris: SpiceKernel,
    grid: np.ndarray,
    lons: Mapping[str, np.ndarray],
    pairs: tuple[tuple[str, str], ...],
    orb: float,
    k_limits: tuple[int, int],
) -> list[SkyEvent]:
    events: list[SkyEvent] = []
    target_values = np.array(list(_ASPECT_TARGETS), dtype=float)
    for a, b in pairs:
        diff = _norm360(lons[a] - lons[b])
        cells_list, tgt_list = [], []
        for T in target_values:
            c = _sign_change_cells(_wrap180(diff - T), _CROSSING_MAX_ABS)
            cells_list.append(c)
            tgt_list.append(np.full(c.size, T))
        cells = np.concatenate(cells_list)
        if cells.size == 0:
            continue
        targets = np.concatenate(tgt_list)

        def pair_diff(x: np.ndarray, a: str = a, b: str = b) -> np.ndarray:
            lx = _lons_at_x(ephemeris, (a, b), x)
            return _norm360(lx[a] - lx[b])

        roots = _refine(
            lambda x: _wrap180(pair_diff(x) - targets), grid[cells], grid[cells + 1],
            _wrap180(diff[cells] - targets), _wrap180(diff[cells + 1] - targets),
        )

        def abs_g(x: np.ndarray, tt: np.ndarray) -> np.ndarray:
            return np.abs(_wrap180(pair_diff(x) - tt))

        # Walk both directions, then refine all enter and leave edges in one batch.
        walks = [_window_walk(abs_g, roots, targets, orb, d, *k_limits) for d in (-1, 1)]
        clipped_any = walks[0][2] | walks[1][2]
        edges = [w[0].copy() for w in walks]  # clipped edges stay at the last inside sample
        lo_parts, hi_parts, tt_parts, where = [], [], [], []
        for side, (direction, (inside, outside, clipped)) in enumerate(zip((-1, 1), walks)):
            ok = np.nonzero(~clipped)[0]
            lo_parts.append(inside[ok] if direction > 0 else outside[ok])
            hi_parts.append(outside[ok] if direction > 0 else inside[ok])
            tt_parts.append(targets[ok])
            where.append((side, ok))
        tt_all = np.concatenate(tt_parts)
        if tt_all.size:
            refined = _refine(
                lambda x: abs_g(x, tt_all) - orb, np.concatenate(lo_parts), np.concatenate(hi_parts)
            )
            start = 0
            for side, ok in where:
                edges[side][ok] = refined[start : start + ok.size]
                start += ok.size
        enter, leave = edges
        enter_dt = _datetimes_from_x(enter)
        leave_dt = _datetimes_from_x(leave)
        for i, ts in enumerate(_datetimes_from_x(roots)):
            T = float(targets[i])
            subtype = _ASPECT_TARGETS[T]
            events.append(
                _event(
                    KIND_ASPECT, subtype, (a, b), ts, ASPECT_ANGLES[subtype], 0.0,
                    {
                        "orb_allowance": float(orb),
                        "enter_utc": _utc_str(enter_dt[i]),
                        "leave_utc": _utc_str(leave_dt[i]),
                        "crossing_deg": T,
                        "window_clipped": int(clipped_any[i]),
                    },
                )
            )
    return events


def _lunar_eclipse_events(
    ephemeris: SpiceKernel, grid: np.ndarray, x_cov: tuple[float, float]
) -> list[SkyEvent]:
    """Skyfield's lunar eclipse search on fixed absolute 360-day blocks (design item 6)."""
    events: list[SkyEvent] = []
    j_lo = math.floor(grid[0] / ECLIPSE_BLOCK_DAYS)
    j_hi = math.floor(grid[-1] / ECLIPSE_BLOCK_DAYS)
    for j in range(j_lo, j_hi + 1):
        b0, b1 = j * ECLIPSE_BLOCK_DAYS, (j + 1) * ECLIPSE_BLOCK_DAYS
        lo = max(b0 - ECLIPSE_BLOCK_MARGIN_DAYS, x_cov[0])
        hi = min(b1 + ECLIPSE_BLOCK_MARGIN_DAYS, x_cov[1])
        if not lo < hi:
            continue
        t, codes, info = eclipselib.lunar_eclipses(_time_from_x(lo), _time_from_x(hi), ephemeris)
        if len(codes) == 0:
            continue
        x = (np.asarray(t.whole, dtype=float) - GRID_ANCHOR_TT_JD) + np.asarray(t.tt_fraction, dtype=float)
        keep = np.nonzero((x >= b0) & (x < b1))[0]
        if keep.size == 0:
            continue
        dts = _datetimes_from_x(x[keep])
        at = _lons_at_x(ephemeris, ("moon", "sun"), [_x_from_datetime(d) for d in dts])
        elong = _norm360(at["moon"] - at["sun"])
        for n, i in enumerate(keep):
            details: dict[str, str | float | int] = {}
            for key in ("umbral_magnitude", "penumbral_magnitude"):
                if key in info:
                    details[key] = _round_detail(info[key][i])
            events.append(
                _event(
                    KIND_LUNAR_ECLIPSE, ECLIPSE_TYPES[int(codes[i])], ("moon", "sun"), dts[n], 180.0,
                    _round_detail(abs(_wrap180(elong[n] - 180.0))), details,
                )
            )
    return events


def _sort_key(e: SkyEvent) -> tuple:
    return (e.ts_utc, e.kind, e.subtype, e.bodies)


def _finalize(events: Iterable[SkyEvent], t0: datetime, t1: datetime) -> list[SkyEvent]:
    """Filter to [t0, t1) on datetimes, sort, and dedupe by event_id (first kept)."""
    kept = sorted((e for e in events if t0 <= e.ts_utc < t1), key=_sort_key)
    seen: set[str] = set()
    out: list[SkyEvent] = []
    for e in kept:
        if e.event_id not in seen:
            seen.add(e.event_id)
            out.append(e)
    return out


# ---------------------------------------------------------------------------------------------
# detect
# ---------------------------------------------------------------------------------------------


def detect(
    ephemeris: SpiceKernel,
    t0: datetime,
    t1: datetime,
    *,
    pairs: Iterable[Sequence[str]] = DEFAULT_PAIRS,
    orb: float = DEFAULT_ORB_DEG,
) -> list[SkyEvent]:
    """Return every sky event with ``t0 <= ts_utc < t1``, sorted by (ts_utc, kind, subtype, bodies).

    Pure and deterministic. Validation order (Req 3.7): datetime awareness, ``t0 < t1``, coverage,
    pair list, orb allowance. No position is computed before validation passes.
    """
    # 1. Validate.
    _check_aware(t0, "t0")
    _check_aware(t1, "t1")
    t0 = _check_zero_offset(t0, "t0")
    t1 = _check_zero_offset(t1, "t1")
    if not t0 < t1:
        raise ValueError(f"t0 must be earlier than t1, got t0={t0.isoformat()} t1={t1.isoformat()}")
    cov0, cov1 = coverage(ephemeris)
    if t0 < cov0 or t1 > cov1:
        raise ValueError(
            f"requested range [{t0.isoformat()}, {t1.isoformat()}) is outside the ephemeris "
            f"coverage [{cov0.isoformat()}, {cov1.isoformat()}]"
        )
    canonical_pairs = _canonical_pairs(pairs)
    orb = _check_orb(orb)

    # 2. Sample the padded anchored grid (one earth.at for every body needed).
    grid = _grid(_x_from_datetime(t0), _x_from_datetime(t1))
    needed = ["moon", "sun"] + sorted({b for p in canonical_pairs for b in p} - {"moon", "sun"})
    lons = _lons_at_x(ephemeris, needed, grid)
    x_cov = (_x_from_datetime(cov0), _x_from_datetime(cov1))
    k_limits = (
        math.ceil(x_cov[0] / GRID_STEP_DAYS),
        math.floor(x_cov[1] / GRID_STEP_DAYS),
    )

    # 3. Event kinds.
    events: list[SkyEvent] = []
    events += _moon_phase_events(ephemeris, grid, lons)
    events += _ingress_events(ephemeris, grid, lons["moon"], "moon", KIND_MOON_SIGN_INGRESS)
    events += _ingress_events(ephemeris, grid, lons["sun"], "sun", KIND_SUN_INGRESS)
    events += _mercury_station_events(ephemeris, grid)
    events += _aspect_events(ephemeris, grid, lons, canonical_pairs, orb, k_limits)
    events += _lunar_eclipse_events(ephemeris, grid, x_cov)

    # 4. Filter, sort, dedupe.
    return _finalize(events, t0, t1)
