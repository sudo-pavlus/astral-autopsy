"""Synthetic sky events and brute-force reference evaluators for tests/test_rules.py.

Pure helpers: no ephemeris, no market data. Events are built with sky.make_event_id so they satisfy the
SkyEvent invariants.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timedelta, timezone

import numpy as np

from astral_autopsy import sky

UTC = timezone.utc
EPOCH = datetime(1970, 1, 1, tzinfo=UTC)

_BODIES = {
    "moon_phase": ("moon", "sun"),
    "lunar_eclipse": ("moon", "sun"),
    "mercury_retrograde": ("mercury",),
    "sun_ingress": ("sun",),
    "moon_sign_ingress": ("moon",),
}


def sec_to_dt(s: int) -> datetime:
    return EPOCH + timedelta(seconds=int(s))


def make_event(kind: str, subtype: str, ts_s: int, bodies: tuple[str, ...] | None = None) -> sky.SkyEvent:
    """A synthetic SkyEvent at ``ts_s`` seconds since the epoch."""
    bodies = bodies or _BODIES[kind]
    ts = sec_to_dt(ts_s)
    angle = sky.ASPECT_ANGLES[subtype] if kind == "aspect" else 0.0
    return sky.SkyEvent(sky.make_event_id(kind, subtype, bodies, ts), ts, kind, subtype, bodies, angle, 0.0, {})


def event_id(kind: str, subtype: str, ts_s: int, bodies: tuple[str, ...] | None = None) -> str:
    return sky.make_event_id(kind, subtype, bodies or _BODIES[kind], sec_to_dt(ts_s))


def ref_from_to(F: Sequence[int], T: Sequence[int], tau: Sequence[int]) -> list[tuple[bool, int | None]]:
    """Brute force: (active, index of the latest `from` <= tau when active) per instant."""
    out = []
    for t in tau:
        f_best = None
        for i, f in enumerate(F):
            if f <= t and (f_best is None or f > F[f_best]):
                f_best = i
        t_best = None
        for j, x in enumerate(T):
            if x <= t and (t_best is None or x > T[t_best]):
                t_best = j
        active = f_best is not None and (t_best is None or F[f_best] > T[t_best])
        out.append((active, f_best if active else None))
    return out


def ref_around(E: Sequence[int], before_s: int, after_s: int, tau: Sequence[int]) -> list[tuple[bool, int | None]]:
    """Brute force: (active, index of the latest qualifying event) per instant."""
    out = []
    for t in tau:
        best = None
        for i, e in enumerate(E):
            if e - before_s <= t <= e + after_s and (best is None or e >= E[best]):
                best = i
        out.append((best is not None, best))
    return out


def ref_runs(active: Sequence[bool]) -> list[tuple[int, int]]:
    """Brute force maximal True intervals, inclusive."""
    runs = []
    start = None
    for k, a in enumerate(active):
        if a and start is None:
            start = k
        if not a and start is not None:
            runs.append((start, k - 1))
            start = None
    if start is not None:
        runs.append((start, len(active) - 1))
    return runs


def longitudes_for_separation(sep_deg: np.ndarray, base_deg: float = 10.0) -> tuple[np.ndarray, np.ndarray]:
    """Two longitude arrays whose separation lon_b - lon_a equals ``sep_deg`` (mod 360)."""
    sep = np.asarray(sep_deg, dtype=float)
    a = np.full(sep.shape, base_deg, dtype=float)
    return a, np.mod(a + sep, 360.0)
