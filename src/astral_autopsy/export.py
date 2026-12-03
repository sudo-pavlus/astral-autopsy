"""Export: the lab's development-period results as the static JSON files of the web theatre.

Entertainment and educational project. Not financial advice. There is no scientific evidence that
astrology predicts returns. The literature reports small, contested lunar-phase and Mercury-retrograde
effects in equities (usually explained by investor beliefs, not causation). Crypto evidence is weak.
Paper trading only: no exchange accounts, no API keys, no order endpoints. Shorts, leverage and
funding are simulated from public historical data.

The export never touches the sealed test period: it loads market data for the development period
only, and every ``test`` block it writes is ``{"status": "sealed"}``. Statistics come from the
``report`` module (``report.build_dev_report``), equity and trades from ``engine.run``; this module
rounds, formats, words and serialises them.

Sections: configuration and serialisation; rounding and Display formats; the Text generator; sky
snapshots; events; market; rules; runs; Chance; verdicts; manifest and assembly; validation, seal
guards and the reference gate; collect, publish and check (the only I/O).

Design: ``.kiro/specs/export/design.md``. Data contract: ``.kiro/specs/app/design.md``.
"""

from __future__ import annotations

import bisect
import calendar
import dataclasses
import gzip
import hashlib
import json
import math
import os
import re
import string
import sys
import tempfile
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP, Decimal, localcontext
from fractions import Fraction
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from astral_autopsy import engine, market, report, rules, sky

UTC = timezone.utc
REPO_ROOT = Path(__file__).resolve().parents[2]
MINUS = "\u2212"
KB = 1024

# =============================================================================== configuration

SCHEMA_PREFIX = "astral-autopsy/"
SCHEMA_VERSION = 1
CONTRACT_VERSION = 1
SCHEMA_MANIFEST = "astral-autopsy/manifest"
SCHEMA_SKY_INDEX = "astral-autopsy/sky-index"
SCHEMA_SKY_YEAR = "astral-autopsy/sky-year"
SCHEMA_EVENTS = "astral-autopsy/events"
SCHEMA_MARKET = "astral-autopsy/market"
SCHEMA_RULES = "astral-autopsy/astrologer-rules"
SCHEMA_RUN = "astral-autopsy/run"
SCHEMA_CHANCE = "astral-autopsy/chance"
SCHEMA_VERDICTS = "astral-autopsy/verdicts"
SCHEMA_SKY_CHART = "astral-autopsy/sky-chart"
SCHEMA_MACHINE_ACT3 = "astral-autopsy/machine-act3"
MACHINE_ACT3_PATH = "machine/act3.json"
# The d3-celestial licence travels as plain text next to the chart (BSD-3-Clause, clause 2). It is the
# only Data file that is not JSON: it has no envelope, and its bytes are the catalogue's LICENSE file.
SCHEMA_LICENCE = "astral-autopsy/licence-text"
CHART_PATH = "sky/chart.json"
LICENCE_PATH = "sky/LICENSE-d3-celestial.txt"
TEXT_SCHEMAS = frozenset({SCHEMA_LICENCE})

# Sky chart (design R26): fixed before any chart was drawn; astronomy only, never tuned on a result.
# Kept out of BuildConfig on purpose: adding them there would change config_sha256 and therefore the
# build_id of every existing Data file.
CATALOGUE_DIR = "data/catalogue/d3-celestial"
CATALOGUE_FILES = ("stars.6.json", "constellations.lines.json", "constellations.json", "LICENSE")
CHART_FRAME = "geocentric apparent ecliptic of date"
CHART_STAR_EPOCH = "2022-01-01T00:00:00Z"
CHART_MAG_MAX = 4.5
CHART_LAT_MIN_DEG = -40.0
CHART_BODIES = ("moon", "mercury", "venus", "mars", "jupiter", "saturn", "uranus", "neptune", "pluto")
CHART_NOTES = (
    "Stars and constellation lines come from d3-celestial (BSD-3-Clause, see sky/LICENSE-d3-celestial.txt), "
    "whose star data derive from XHIP (Anderson and Francis 2012). Their J2000 positions were converted once, "
    "at star_epoch, to the ecliptic of date with Skyfield's ecliptic_frame (precession and nutation), the frame "
    "of the planets in the sky-year files. Proper motion, annual aberration and parallax are ignored; each "
    "moves a bright star by less than 0.02 degrees here. Values are tenths of a degree (lon10, lat10), tenths "
    "of a magnitude (mag10) and the B-V colour index times 100 (bv100, null when unknown). bodies.lat10 holds "
    "the ecliptic latitudes of the Moon and the planets at 00:00 UTC of each development-period day; their "
    "longitudes, retrograde flags and the Moon's phase are in the sky-year files."
)

SEALED: Mapping[str, str] = {"status": "sealed"}

# Per-file Budgets (raw KB, gzip KB), sealed state; 1 KB = 1024 bytes (design R21). Mirrors the app
# design's budget table; a change here must be made there in the same change (owner decision 1).
# manifest.json and chance/astrologer/* were raised after the first real export to the measured size
# plus 25 %, rounded up to the next KB (manifest 10/3 -> 17/6, Chance 100/35 -> 142/55). sky/chart.json
# (R26) was set the same way from its first real export: 74 160 B raw / 14 894 B gzip -> 91 / 19 KB.
LIVE_INDEX_BUDGET = (2, 1)  # raw KB, gzip KB; first real export 1 148 / 728 B, plus 25 %, rounded up
LIVE_DETECTION_BUDGET = (8, 3)  # first real export 6 190 / 2 018 B, plus 25 %, rounded up
BUDGETS: tuple[tuple[str, int, int], ...] = (
    (r"manifest\.json", 17, 6),
    (r"sky/index\.json", 4, 1),
    (r"sky/\d{4}\.json", 40, 12),
    (r"events/dev\.json", 150, 30),
    (r"market/dev\.json", 100, 35),
    (r"astrologer/rules\.json", 10, 4),
    (r"runs/astrologer/[^/]+/[^/]+\.json", 120, 35),
    (r"chance/astrologer/[^/]+/[^/]+\.json", 142, 55),
    (r"verdicts\.json", 80, 20),
    (r"sky/chart\.json", 91, 19),
    (r"sky/LICENSE-d3-celestial\.txt", 2, 1),
    # The Machine (design R27): set from the first real Machine export, measured size plus 25 %, rounded up to
    # the next KB (largest measured: run 150 762 / 14 819 B, Chance 114 697 / 33 830 B, act 3 110 026 / 21 825 B).
    (r"runs/machine/[^/]+\.json", 185, 19),
    (r"chance/machine/[^/]+\.json", 141, 42),
    (r"machine/act3\.json", 135, 27),
    # Act 6 before go-live (app R29): set from the first real export, measured size plus 25 %, rounded up.
    (r"live/index\.json", LIVE_INDEX_BUDGET[0], LIVE_INDEX_BUDGET[1]),
    (r"live/detection\.json", LIVE_DETECTION_BUDGET[0], LIVE_DETECTION_BUDGET[1]),
)
GZIP_LEVEL = 6

# product.md "Mandatory disclaimer", the three bullets with Markdown emphasis removed (Req 6.2).
DISCLAIMER_FULL: tuple[str, ...] = (
    "Entertainment and educational project. Not financial advice.",
    "There is no scientific evidence that astrology predicts returns. The literature reports small, "
    "contested lunar-phase and Mercury-retrograde effects in equities (usually explained by investor "
    "beliefs, not causation). Crypto evidence is weak.",
    "Paper trading only. No exchange accounts, no API keys, no order endpoints. Shorts, leverage and "
    "funding are simulated from public historical data.",
)
DISCLAIMER_SHORT = "Entertainment only. Not financial advice. Paper trading only."

AVAILABILITY: Mapping[str, str] = {
    "astrologer": "built", "chance_astrologer": "built", "verdicts": "built",
    "machine": "not_built", "chance_machine": "not_built", "menu": "not_built", "conviction": "not_built",
}
# With the Machine's development results (design R27): its runs, its Chance and the act-3 file exist.
AVAILABILITY_MACHINE: Mapping[str, str] = {
    **AVAILABILITY, "machine": "built", "chance_machine": "built", "machine_act3": "built",
}
MACHINE_NAME = "The Machine"
MACHINE_RULE_ID = "machine"  # == machine.MACHINE_RULE_ID (the machine module is imported lazily: sklearn is heavy)

ASSET_NAMES: Mapping[str, str] = {"BTCUSDT": "Bitcoin (BTCUSDT)", "ETHUSDT": "Ether (ETHUSDT)"}

# Human display names of the pre-registered rules, keyed by rule id. A fixed table here, not read from
# rules/astrologer.yaml (which is frozen); it changes no rule, only how the Site titles it.
RULE_NAMES: Mapping[str, str] = {
    "lunar-new-long-full-short": "New Moon long, Full Moon short",
    "mercury-retrograde-short": "Mercury retrograde short",
    "lunar-eclipse-bearish-window": "Lunar eclipse bearish window",
    "venus-jupiter-benefic-long": "Venus\u2013Jupiter benefic long",
    "mars-saturn-hard-aspect-short": "Mars\u2013Saturn hard aspect short",
}


def rule_name(rule_id: str) -> str:
    """Display name of a rule: the fixed table, else the id with hyphens as spaces, first letter capitalised."""
    if rule_id in RULE_NAMES:
        return RULE_NAMES[rule_id]
    words = rule_id.replace("-", " ")
    return words[:1].upper() + words[1:]


def oracle_rule_name(oracle: str, rule_id: str) -> str:
    """Display name of a Test's rule: "The Machine" for the Machine, else :func:`rule_name`."""
    return MACHINE_NAME if oracle == "machine" else rule_name(rule_id)


def machine_reason(reason_id: Any) -> dict[str, Any] | None:
    """``{"model_id", "leaf"}`` of a Machine reason id ``machine_leaf:<model id>:<leaf>`` (None for none)."""
    if not isinstance(reason_id, str):
        return None
    parts = reason_id.split(":")
    if len(parts) != 3 or parts[0] != "machine_leaf":
        raise ValueError(f"not a Machine reason id: {reason_id!r}")
    return {"model_id": parts[1], "leaf": int(parts[2])}
SIGN_NAMES = tuple(s.capitalize() for s in sky.SIGNS)
BODY_NAMES = {b: b.capitalize() for b in sky.SUPPORTED_BODIES}
MOON_PHASE_NAMES = (
    ("new", "New Moon"), ("waxing_crescent", "Waxing crescent"), ("first_quarter", "First quarter"),
    ("waxing_gibbous", "Waxing gibbous"), ("full", "Full Moon"), ("waning_gibbous", "Waning gibbous"),
    ("last_quarter", "Last quarter"), ("waning_crescent", "Waning crescent"),
)
NO_RETRO_BODIES = ("sun", "moon")


@dataclass(frozen=True)
class BuildConfig:
    """The pinned build configuration (design "Build configuration"); the CLI uses only the default."""

    contract_version: int = 1
    fixture: bool = False
    period_start: str = "2020-01-01"  # == market.DEV_START
    period_end_exclusive: str = "2024-01-01"  # == market.DEV_END
    test_start: str = "2024-01-01"  # labels only, == market.TEST_START
    test_end_exclusive: str = "2026-11-01"  # labels only, == market.TEST_END
    assets: tuple[str, ...] = ("BTCUSDT", "ETHUSDT")  # == market.SYMBOLS
    modes: tuple[str, ...] = ("spot", "futures")
    leverages_spot: tuple[int, ...] = (1,)
    leverages_futures: tuple[int, ...] = (1, 2, 3)  # == engine.LEVERAGES
    sky_years: tuple[int, ...] = (2020, 2021, 2022, 2023, 2024, 2025, 2026, 2027)
    sky_instant_utc: str = "00:00:00Z"
    event_kinds: tuple[str, ...] = ("moon_phase", "mercury_retrograde", "lunar_eclipse", "aspect")
    cloud_n_curves: int = 100  # == report.CLOUD_SAMPLE_SIZE
    cloud_step_days: int = 7
    histogram_bins: int = 40
    stake_usdt: int = 10000  # == engine.DEFAULT_INITIAL_EQUITY
    rules_path: str = "rules/astrologer.yaml"
    sources_path: str = "docs/astrologer-sources.md"
    reference_report: str | None = "results/dev-report-2026-12-02.json"
    machine_results: str | None = "results/machine-dev-2026-12-02.json"

    @property
    def start(self) -> datetime:
        return _parse_day(self.period_start)

    @property
    def end(self) -> datetime:
        return _parse_day(self.period_end_exclusive)

    @property
    def n_days(self) -> int:
        return (self.end - self.start).days

    def leverages(self, mode: str) -> tuple[int, ...]:
        return self.leverages_spot if mode == "spot" else self.leverages_futures


DEFAULT_BUILD_CONFIG = BuildConfig()


@dataclass(frozen=True)
class Problem:
    """One reason not to publish: ``kind`` (schema, seal, cloud_gate, ...), file ``path``, ``detail``."""

    kind: str
    path: str
    detail: str


class ExportError(Exception):
    """An export failure with the CLI exit code (Req 1): 2 out dir, 3 market, 4 inputs, 6 gate, 7 checks."""

    def __init__(self, code: int, message: str, problems: Sequence[Problem] = ()) -> None:
        super().__init__(message)
        self.code = int(code)
        self.problems = tuple(problems)


def _parse_day(s: str) -> datetime:
    d = date.fromisoformat(s)
    return datetime(d.year, d.month, d.day, tzinfo=UTC)


@dataclass(frozen=True)
class SkyChartInputs:
    """Inputs of ``sky/chart.json`` (design R26): the parsed catalogue and the bodies' latitudes.

    ``stars``, ``lines`` and ``names`` are the parsed d3-celestial GeoJSON documents; ``licence`` the
    exact bytes of its LICENSE; ``body_lats`` maps each of ``CHART_BODIES`` to its ecliptic latitudes
    (degrees) at 00:00 UTC of each day of the export period, from ``sky.ecliptic_latitudes``.
    """

    stars: Mapping[str, Any]
    lines: Mapping[str, Any]
    names: Mapping[str, Any]
    licence: bytes
    catalogue_sha256: str
    body_lats: Mapping[str, np.ndarray]


@dataclass(frozen=True)
class MachineInputs:
    """The Machine's development results for the export (design R27); no ephemeris, no file handle.

    ``payload`` is the committed ``machine-dev`` JSON (walk-forward, in-sample tree, Book, prophecy);
    the frames and codes below were regenerated from the sky through the machine module in
    ``collect_inputs`` and checked there against the payload's stored codes. ``cloud_codes`` holds, per
    ``"<asset>|<mode>"``, the position codes (n, T) of the first n Null draws of that Test, in drawn
    order (the same draws whose Sharpe values the report stores).
    """

    payload: Mapping[str, Any]
    sha256: str
    path: str
    positions: Mapping[str, pd.DataFrame]
    in_sample_positions: Mapping[str, pd.DataFrame]
    cloud_codes: Mapping[str, np.ndarray]
    sklearn_version: str


@dataclass(frozen=True)
class BuildInputs:
    """Everything ``build_files`` needs; no ephemeris and no file handles (design "Public API")."""

    config: BuildConfig
    rule_set: rules.RuleSet
    rules_bytes_sha256: str
    sources: Mapping[str, str]
    sources_sha256: str
    ohlcv: Mapping[str, pd.DataFrame]
    funding: Mapping[str, pd.DataFrame]
    positions: Mapping[tuple[str, str], pd.DataFrame]
    events: tuple[sky.SkyEvent, ...]
    rule_pairs: tuple[tuple[str, str], ...]
    event_lons: Mapping[str, Mapping[str, float]]
    sky_years: Mapping[int, Mapping[str, np.ndarray]]
    dev_report: report.DevReport
    reference: Mapping[str, Any] | None
    reference_sha256: str | None
    market_files: tuple[tuple[str, str], ...]
    ephemeris_sha256: str
    versions: Mapping[str, str]
    sky_chart: SkyChartInputs | None = None
    machine: MachineInputs | None = None
    final: "FinalInputs | None" = None

    @property
    def stake(self) -> float:
        return float(self.config.stake_usdt)

    def machine_verdicts(self) -> tuple[report.Verdict, ...]:
        """The Machine's dev Verdicts (family fields applied) as ``report.Verdict`` values."""
        return tuple(verdict_from_dict(d) for d in self.dev_report.machine_verdicts)

    def all_verdicts(self) -> tuple[report.Verdict, ...]:
        return tuple(self.dev_report.verdicts) + self.machine_verdicts()

    def verdict(self, rule_id: str, asset: str, mode: str, leverage: int = 1) -> report.Verdict:
        oracle = "machine" if rule_id == MACHINE_RULE_ID else "astrologer"
        key = report.test_key(oracle, rule_id, asset, mode, leverage, "dev", "direction")
        for v in self.all_verdicts() if oracle == "machine" else self.dev_report.verdicts:
            if v.test_key == key:
                return v
        raise KeyError(f"no Verdict for {key}")

    def frame(self, rule_id: str, asset: str) -> pd.DataFrame:
        """The Positions frame of a rule (or of the Machine's walk-forward) on an asset."""
        if rule_id == MACHINE_RULE_ID:
            if self.machine is None:
                raise KeyError("the Machine is not part of these inputs")
            return self.machine.positions[asset]
        return self.positions[(rule_id, asset)]

    def pair_orbs(self) -> dict[tuple[str, str], float]:
        out: dict[tuple[str, str], float] = {}
        for r in self.rule_set.rules:
            for w in r.windows:
                if isinstance(w, rules.AspectWindow):
                    out.setdefault(tuple(w.bodies), float(w.orb_deg))
        return out


def verdict_from_dict(d: Mapping[str, Any]) -> report.Verdict:
    """A ``report.Verdict`` from its ``to_dict()`` form (the Machine's Verdicts arrive as dicts, report Req 11).

    Every field is copied; nothing is recomputed. ``summary()`` of the rebuilt null equals the stored one
    because the Sharpe values round-trip exactly through JSON.
    """
    n, det = d["null"], d["detection"]
    null = report.NullResult(
        method=n["method"], sharpes=report._ro(np.asarray(n["sharpes"], dtype=np.float64)),
        offsets=report._ro(np.asarray(n["offsets"], dtype=np.int64)), n_admissible=int(n["n_admissible"]),
        n_liquidated=int(n["n_liquidated"]), min_shift_days=int(n["min_shift_days"]),
        max_shift_correlation=n["max_shift_correlation"], details=n.get("details"),
    )
    detection = report.DetectionLimits(
        n_active=int(det["n_active"]), sigma_asset=det["sigma_asset"], mde_analytic=det["mde_analytic"],
        m=int(det["m"]), k_max=int(det["k_max"]), s_star=det["s_star"], null_median=det["null_median"],
        sd_real=det["sd_real"], mde_perm=det["mde_perm"], headline=det["headline"], reasons=tuple(det["reasons"]),
    )
    return report.Verdict(
        test_key=d["test_key"], oracle=d["oracle"], rule_id=d["rule_id"], asset=d["asset"], mode=d["mode"],
        leverage=int(d["leverage"]), period=d["period"], question=d["question"], dev=dict(d["dev"]), null=null,
        p=float(d["p"]), k=int(d["k"]), n_null=int(d["n_null"]), beats=int(d["beats"]), rank_pct=d["rank_pct"],
        in_family=bool(d["in_family"]), p_holm=d["p_holm"], holm_pass=d["holm_pass"], detection=detection,
        buy_and_hold=d["buy_and_hold"], untestable=bool(d["untestable"]), untestable_reason=d["untestable_reason"],
        warnings=tuple(d["warnings"]), status=d["status"],
    )


def _normalise(v: Any) -> Any:
    """Plain JSON values: str keys only, finite floats with -0.0 -> 0.0, lists for tuples."""
    if v is None or isinstance(v, (bool, str)):
        return v
    if isinstance(v, np.bool_):
        return bool(v)
    if isinstance(v, (int, np.integer)):
        return int(v)
    if isinstance(v, (float, np.floating)):
        x = float(v)
        if not math.isfinite(x):
            raise ValueError(f"non-finite float {x!r} cannot be serialised")
        return 0.0 if x == 0.0 else x
    if isinstance(v, Mapping):
        out = {}
        for k, x in v.items():
            if not isinstance(k, str):
                raise TypeError(f"JSON object keys must be str, got {k!r}")
            out[k] = _normalise(x)
        return out
    if isinstance(v, (list, tuple)):
        return [_normalise(x) for x in v]
    raise TypeError(f"value of type {type(v).__name__} is not JSON-serialisable")


def canonical_json(obj: Any) -> bytes:
    """Canonical serialisation (Req 4.2): sorted keys, compact separators, UTF-8, one trailing newline."""
    text = json.dumps(_normalise(obj), sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return (text + "\n").encode("utf-8")


def sha256_hex(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


# =============================================================================== rounding and Display formats


def _dec(x: float) -> Decimal:
    x = float(x)
    if not math.isfinite(x):
        raise ValueError(f"cannot round non-finite value {x!r}")
    return Decimal(repr(x))


def _quant(d: Decimal, n: int) -> Decimal:
    with localcontext() as ctx:
        ctx.prec = 60
        return d.quantize(Decimal(1).scaleb(-n), rounding=ROUND_HALF_UP)


def q(x: float, n: int) -> float:
    """Round half-up in decimal on the shortest repr; -0.0 -> 0.0. Raises on NaN/inf."""
    v = float(_quant(_dec(x), n))
    return 0.0 if v == 0.0 else v


def milli(m: float) -> int:
    """Equity multiple -> integer thousandths, half-up on the shortest repr."""
    with localcontext() as ctx:
        ctx.prec = 60
        return int(_dec(m).scaleb(3).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def _signed(d: Decimal, n: int, plus: bool = False) -> str:
    s = format(abs(d), "f") if d == 0 else format(d, "f")
    if d < 0:
        return MINUS + s[1:]
    if plus and d > 0:
        return "+" + s
    return s


def fmt_num(x: float, n: int) -> str:
    """``"0.42"``, ``"−0.96"``; U+2212 for negatives, no negative zero."""
    return _signed(_quant(_dec(x), n), n)


def fmt_sharpe(x: float) -> str:
    return fmt_num(x, 2)


def fmt_multiple(m: float) -> str:
    return fmt_num(m, 4) + "×"


def _pct_dec(x: float, n: int) -> Decimal:
    with localcontext() as ctx:
        ctx.prec = 60
        return _quant(_dec(x) * 100, n)


def fmt_signed_pct(x: float, n: int = 2) -> str:
    """``"+3.21%"``, ``"−100.00%"``, ``"0.00%"``."""
    return _signed(_pct_dec(x, n), n, plus=True) + "%"


def fmt_pct(x: float, n: int = 2) -> str:
    """``"53.50%"`` (no plus sign)."""
    return _signed(_pct_dec(x, n), n) + "%"


def fmt_price(x: float) -> str:
    """``"16,547.50"``."""
    d = _quant(_dec(x), 2)
    s = format(abs(d), ",.2f")
    return (MINUS + s) if d < 0 else s


def fmt_price_usdt(x: float) -> str:
    return fmt_price(x) + " USDT"


def fmt_p(k: int, n: int) -> str:
    """``"0.0010 (1 in 1001)"``: (k + 1) / (n + 1) in Decimal, 4 decimals half-up."""
    if isinstance(k, bool) or isinstance(n, bool) or not 0 <= int(k) <= int(n):
        raise ValueError(f"need integers 0 <= k <= n, got k={k!r}, n={n!r}")
    with localcontext() as ctx:
        ctx.prec = 28
        v = (Decimal(int(k) + 1) / Decimal(int(n) + 1)).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
    return f"{format(v, 'f')} ({int(k) + 1} in {int(n) + 1})"


def fmt_p_value(k: int, n: int) -> str:
    """``"0.0010"``: the 4-decimal value of :func:`fmt_p` without its count, for one-line texts."""
    return fmt_p(k, n).split(" ", 1)[0]


def fmt_p4(x: float) -> str:
    return fmt_num(x, 4)


def fmt_detection(x: float) -> str:
    return _signed(_pct_dec(x, 2), 2) + "% per active day"


def fmt_int(i: int) -> str:
    if isinstance(i, bool) or not isinstance(i, (int, np.integer)):
        raise TypeError(f"fmt_int needs an int, got {i!r}")
    return str(int(i))


def fmt_day(ts: Any) -> str:
    """``"YYYY-MM-DD"`` of a UTC instant."""
    t = pd.Timestamp(ts)
    if t.tzinfo is None:
        raise ValueError(f"timestamp {ts!r} is not timezone-aware")
    return t.tz_convert("UTC").strftime("%Y-%m-%d")


def fmt_instant(ts: Any) -> str:
    t = pd.Timestamp(ts)
    if t.tzinfo is None:
        raise ValueError(f"timestamp {ts!r} is not timezone-aware")
    return t.tz_convert("UTC").strftime("%Y-%m-%dT%H:%M:%SZ")


def lon10_array(lons: np.ndarray) -> np.ndarray:
    """``floor(lon × 10 + 0.5) mod 3600`` in float64, vectorised (Req 5.4)."""
    a = np.asarray(lons, dtype=np.float64)
    return (np.floor(a * 10.0 + 0.5).astype(np.int64)) % 3600


def lon10_split(lon: float) -> tuple[int, int, int]:
    """``(lon10, sign, deg10)``: the full longitude is rounded first, then split."""
    v = int(lon10_array(np.array([float(lon)]))[0])
    return v, v // 300, v % 300


def moon_phase_deg(phi: float | np.ndarray) -> Any:
    """Integer degree ``floor(φ + 0.5) mod 360``."""
    a = np.asarray(phi, dtype=np.float64)
    out = np.floor(a + 0.5).astype(np.int64) % 360
    return int(out) if out.ndim == 0 else out


def phase_name_index(deg: int | np.ndarray) -> Any:
    """``((2 × deg + 45) div 90) mod 8`` on the exported integer degree (R19)."""
    a = np.asarray(deg, dtype=np.int64)
    out = ((2 * a + 45) // 90) % 8
    return int(out) if out.ndim == 0 else out


def format_sign_degree(sign: int, deg10: int) -> str:
    """The pinned act-1 text, e.g. ``"14.2° Gemini"`` (the Site's only number formatting)."""
    if not (isinstance(sign, int) and 0 <= sign < 12 and isinstance(deg10, int) and 0 <= deg10 < 300):
        raise ValueError(f"need sign in 0..11 and deg10 in 0..299, got {sign!r}, {deg10!r}")
    return f"{deg10 // 10}.{deg10 % 10}° {SIGN_NAMES[sign]}"


def _wrap180(x: np.ndarray) -> np.ndarray:
    r = np.mod(np.asarray(x, dtype=np.float64), 360.0)
    return np.where(r > 180.0, r - 360.0, r)


def _norm360(x: np.ndarray) -> np.ndarray:
    a = np.mod(np.asarray(x, dtype=np.float64), 360.0)
    return np.where(a >= 360.0, 0.0, a)


def _deg_text(x: float) -> str:
    return (str(int(x)) if float(x).is_integer() else fmt_num(x, 1)) + "°"


# =============================================================================== Text generator

ELLIPSIS = "\u2026"
_BUY = f"{ELLIPSIS} the spirits counsel buying."
_SELL = f"{ELLIPSIS} the spirits counsel selling."

_T: Mapping[str, str] = {
    # ---- certificates
    "heading_dev_fail": "Certificate of death: {rule}, {asset_name}, {mode}, 1x",
    "heading_dev_pass": "Certificate of survival, development stage: {rule}, {asset_name}, {mode}, 1x",
    "heading_descriptive": "Autopsy notes: {rule}, {asset_name}, {mode}, 1x",
    "cause_label_dev_fail": "Cause of death",
    "cause_label_other": "Status",
    "cause_dev_fail": "chance",
    "cause_dev_pass": "survived the first stage; the sealed years decide",
    "cause_descriptive": "not on the list written down before testing; no verdict",
    "cause_untestable": "untestable in this mode",
    "verdict_dev_fail": (
        "Cause of death: chance. From {y0} to {y1}, the chance that a fake astrologer does at least as well "
        "(its one-sided p against Chance) is {p}. Because {m} pre-registered tests were run, the bar is raised "
        "(the Holm correction): the corrected p = {p_holm}, and it needed to be below 0.05. A rule that "
        "fails the development stage cannot be alive, whatever the sealed test period shows."
    ),
    "verdict_dev_fail_untestable": (
        "Cause of death: chance. The rule's positions never changed, so Chance cannot be measured and the "
        "test cannot pass the development stage. A rule that fails the development stage cannot be alive, "
        "whatever the sealed test period shows."
    ),
    "verdict_dev_pass": (
        "It survived the development stage: its one-sided p against Chance is {p}, and its Holm-corrected "
        "p = {p_holm} is below 0.05 across {m} pre-registered tests. That is not a "
        "verdict. The test period {t0}\u2013{t1} is sealed and decides; even a pass there would not show a cause."
    ),
    "verdict_descriptive": (
        "Not in the pre-registered family, so it receives no verdict. Its one-sided p against Chance, "
        "uncorrected, is {p}."
    ),
    "verdict_spot_mapped": " In spot mode its SHORT windows are held FLAT.",
    "verdict_descriptive_untestable": (
        "Not in the pre-registered family, and untestable: in spot mode this rule never holds a position "
        "(its SHORT windows are held FLAT), so there is nothing to compare with Chance."
    ),
    "rank": (
        "Its score for steady gains (Sharpe ratio) of {S} beats {beats} of {n} fake astrologers (the same "
        "bets on shifted calendars); the middle fake astrologer scores {med}."
    ),
    "rank_exhaustive": (
        "Its score for steady gains (Sharpe ratio) of {S} beats {beats} of all {n} admissible fake astrologers "
        "(every allowed shifted calendar); the middle fake astrologer scores {med}."
    ),
    "rank_untestable": "No rank: Chance cannot be measured for a rule that never changes position.",
    "detection_permutation": (
        "This autopsy cannot see wounds smaller than {d}: with {n_active} active days and this Chance "
        "spread, a smaller true edge would on average fall short of the Holm bar for {m} tests."
    ),
    "detection_analytic": (
        "This autopsy cannot see wounds smaller than {d}: below that size, an edge stays within 2.8 "
        "standard errors over {n_active} active days."
    ),
    "detection_none": "No detection limit: the rule never held a position in this mode.",
    # ---- family and summaries
    "family_first": (
        "{m} pre-registered tests share one Holm correction at 0.05: {n_astrologer} Astrologer tests and "
        "{n_pending} Machine tests."
    ),
    "family_pending": (
        " The Machine is not built yet, so its tests count with p = 1; when it is built, the corrected "
        "p-values of the others can only stay the same or fall."
    ),
    "summary_none_pass": (
        "None of the {n} Astrologer tests written down before testing clears the bar. The lowest p (the "
        "chance a fake astrologer does as well) is {min_p}; with the higher bar for {m} tests (Holm), the "
        "lowest is {min_p_holm}. To pass, the corrected p must be under 0.05."
    ),
    "summary_none_pass_all_one": (
        "None of the {n} Astrologer tests written down before testing clears the bar. The lowest p (the "
        "chance a fake astrologer does as well) is {min_p}; with the higher bar for {m} tests (Holm), every "
        "p is {min_p_holm}. To pass, the corrected p must be under 0.05."
    ),
    "summary_none_pass_untestable": (
        "None of the {n} Astrologer tests written down before testing clears the bar."
    ),
    # ---- certificate one-liners (texts.short)
    "short_family": (
        "It beat {beats} of {n} fake astrologers. Chance a fake does as well: p = {p}; with the higher bar "
        "for many tests (Holm): {p_holm}, which must be under 0.05 to pass."
    ),
    "short_family_exhaustive": (
        "It beat {beats} of all {n} admissible fake astrologers. Chance a fake does as well: p = {p}; with "
        "the higher bar for many tests (Holm): {p_holm}, which must be under 0.05 to pass."
    ),
    "short_descriptive": (
        "It beat {beats} of {n} fake astrologers. Chance a fake does as well: p = {p}, with no higher bar; no verdict."
    ),
    "short_descriptive_exhaustive": (
        "It beat {beats} of all {n} admissible fake astrologers. Chance a fake does as well: p = {p}, with no "
        "higher bar; no verdict."
    ),
    "short_untestable": "Its bets never change in this mode, so there is nothing for the fake astrologers to shift.",
    "summary_some_pass": (
        "{k} of the {n} Astrologer tests written down before testing clear the higher bar for many tests "
        "(Holm) on the development years; their sealed years are still unopened."
    ),
    # ---- runs
    "run_summary": (
        "At {L}x the account ends at {final} (total return {tr}), with a Sharpe of {S}, a worst drawdown "
        "of {mdd} and {trades} trades."
    ),
    "run_summary_liquidated": " It was liquidated on {day}.",
    "run_summary_leverage": " Leverage changes risk and can trigger liquidation; verdicts use 1x.",
    "liquidation_range": (
        "Liquidated on {day} at {L}x: the {position} position's equity reached zero at {price} USDT "
        "within the day's range. Equity stays at zero from that day on."
    ),
    "liquidation_gapped": (
        "Liquidated on {day} at {L}x: the {position} position's equity reached zero at {price} USDT at the "
        "open, which gapped past that level. Equity stays at zero from that day on."
    ),
    "run_alt": (
        "Equity of {rule} on {asset_name} ({mode}, {L}x), {years}, log scale: starts at 1.0000× and ends "
        "at {final}; lowest {min}, highest {max}."
    ),
    "run_alt_liquidated": " The account was liquidated on {day}.",
    "untestable": (
        "Untestable: the rule held the same position on every day in this mode, so shifting its calendar "
        "changes nothing and Chance cannot be measured."
    ),
    # ---- Chance
    "chance_method": (
        "Chance is the same rule on {n} shifted calendars: its daily positions are moved by a random number "
        "of days (at least {min_shift}, wrapping around the period), skipping shifts that stay too similar "
        "to the original, and run through the same prices and costs."
    ),
    "chance_method_exhaustive": (
        "Chance is the same rule on all {n} admissible shifted calendars: its daily positions are moved by "
        "each number of days (at least {min_shift}, wrapping around the period) that does not stay too "
        "similar to the original, and run through the same prices and costs."
    ),
    "chance_method_degenerate": (
        "Chance is the same rule on shifted calendars, but in this mode the rule holds the same position "
        "on every day, so every shifted calendar is identical to it."
    ),
    "chance_method_futures": " Futures are simulated on spot candles with the perpetual's historical funding.",
    "chance_alt": (
        "{n_curves} of {n} shifted-calendar equity curves for {rule} on {asset_name} ({mode}, 1x), one point "
        "per {step} days, log scale. The rule's own curve ends at {final}; its Sharpe beats {beats} of {n}."
    ),
    "chance_alt_untestable": (
        "No Chance cloud for {rule} on {asset_name} ({mode}, 1x): the rule never changes position in this mode."
    ),
    # ---- market
    "caveat_bh": (
        "Reference only, not part of any verdict. This futures buy-and-hold buys a fixed number of units on "
        "the first day and never rebalances, so it is 1x only at entry. Holding the long, it paid "
        "{funding_paid} of the stake in funding"
    ),
    "caveat_bh_liquidated": ", and it was liquidated on {day}",
    "caveat_bh_tail": ". Spot buy-and-hold has no funding.",
    # ---- manifest methods
    "methods_fills": (
        "Each day's position is decided at the day's close (midnight UTC, the start of the next day) and "
        "filled at the next day's open."
    ),
    "methods_costs": "Every fill pays {commission} commission and {slippage} slippage.",
    "methods_futures": (
        "Futures are simulated on Binance spot daily candles (data.binance.vision/data/spot/) with the "
        "historical funding of the USDT-margined (USD-M) perpetual (data.binance.vision, futures/um). A futures position "
        "buys a fixed number of units at entry and is not rebalanced."
    ),
    "methods_funding": (
        "The funding events of each UTC day are summed and charged on that day to the position held that "
        "day; a positive rate is paid by longs and received by shorts. Charging a whole day's events on "
        "that day is a documented approximation."
    ),
    "methods_leverage": (
        "Leverage changes risk and can trigger liquidation: a position is liquidated when its equity reaches "
        "zero, checked against the day's low for a long and the day's high for a short. Verdicts use 1x."
    ),
    # ---- events
    "label_moon_new": "New Moon",
    "label_moon_first_quarter": "First-quarter Moon",
    "label_moon_full": "Full Moon",
    "label_moon_last_quarter": "Last-quarter Moon",
    "label_mercury_start": "Mercury stations retrograde",
    "label_mercury_end": "Mercury stations direct",
    "label_eclipse_penumbral": "Penumbral lunar eclipse",
    "label_eclipse_partial": "Partial lunar eclipse",
    "label_eclipse_total": "Total lunar eclipse",
    "label_aspect": "{A}\u2013{B} {subtype}, exact",
    "label_synthetic": "{A}\u2013{B} within {orb} of a {subtype}; no exact {subtype} occurred in this window",
    "label_other": "{kind} {subtype}",
    # ---- rules windows
    "windows_from_to": "{POS} from each {start} until the next {end}.",
    "windows_around_eclipse": (
        "{POS} from {b} days ({bh} hours) before to {a} days ({ah} hours) after each {event} (penumbral, "
        "partial or total), endpoints included, checked at each day's close."
    ),
    "windows_around": (
        "{POS} from {b} days ({bh} hours) before to {a} days ({ah} hours) after each {event}, endpoints "
        "included, checked at each day's close."
    ),
    "windows_aspect": (
        "{POS} while {A} and {B} are within {orb} of a {names} ({degrees}), checked at each day's close."
    ),
    "windows_flat": "FLAT otherwise.",
    # ---- séance (no numbers)
    "seance_wane_long": "The Moon wanes toward darkness, and the rule reads a promise in the dark half of the month" + _BUY,
    "seance_wax_short": "The Moon swells toward fullness, and the rule fears the bright half" + _SELL,
    "seance_phase_long": "The Moon turns to its {phase}" + _BUY,
    "seance_phase_short": "The Moon turns to its {phase}" + _SELL,
    "seance_mercury_long": "Mercury halts and walks backward across the sky" + _BUY,
    "seance_mercury_short": "Mercury halts and walks backward across the sky" + _SELL,
    "seance_mercury_direct_long": "Mercury halts and walks forward again across the sky" + _BUY,
    "seance_mercury_direct_short": "Mercury halts and walks forward again across the sky" + _SELL,
    "seance_eclipse_long": "The Earth's shadow creeps across the Moon" + _BUY,
    "seance_eclipse_short": "The Earth's shadow creeps across the Moon" + _SELL,
    "seance_benefic_long": "Venus and Jupiter, the two benefics, meet in a {subtype}" + _BUY,
    "seance_benefic_short": "Venus and Jupiter meet in a {subtype}" + _SELL,
    "seance_aspect_long": "{A} and {B} meet in a {subtype}" + _BUY,
    "seance_aspect_short": "{A} and {B} lock in a hard {subtype}" + _SELL,
    "seance_synthetic_long": f"{{A}} and {{B}} lean toward a {{subtype}} but never touch{ELLIPSIS} still the spirits counsel buying.",
    "seance_synthetic_short": f"{{A}} and {{B}} lean toward a {{subtype}} but never touch{ELLIPSIS} still the spirits counsel selling.",
    "seance_none_long": "Something stirs in the heavens" + _BUY,
    "seance_none_short": "Something stirs in the heavens" + _SELL,
    # ---- the Machine (design R27)
    "seance_machine_long": "The Machine reads its own horoscope in the sky" + _BUY,
    "seance_machine_short": "The Machine reads its own horoscope in the sky" + _SELL,
    "verdict_dev_fail_machine": (
        "Cause of death: chance. From {y0} to {y1}, the chance that a fake machine (the same training on price "
        "moves rotated out of line with the sky) does at least as well (its one-sided p against Chance) is {p}. "
        "Because {m} pre-registered tests were run, the bar is raised (the Holm correction): the corrected "
        "p = {p_holm}, and it needed to be below 0.05. An oracle that fails the development stage cannot be "
        "alive, whatever the sealed test period shows."
    ),
    "verdict_spot_mapped_machine": " In spot mode its SHORT days are held FLAT.",
    "rank_machine": (
        "Its score for steady gains (Sharpe ratio) of {S} beats {beats} of {n} fake machines (the same training "
        "on rotated price moves); the middle fake machine scores {med}."
    ),
    "short_family_machine": (
        "It beat {beats} of {n} fake machines. Chance a fake does as well: p = {p}; with the higher bar for "
        "many tests (Holm): {p_holm}, which must be under 0.05 to pass."
    ),
    "short_descriptive_machine": (
        "It beat {beats} of {n} fake machines. Chance a fake does as well: p = {p}, with no higher bar; no verdict."
    ),
    "family_machine": (
        "{m} pre-registered tests share one Holm correction at 0.05: {n_astrologer} Astrologer tests and "
        "{n_machine} Machine tests."
    ),
    "summary_machine_two": "Neither Machine test written down before testing clears the bar.",
    "summary_machine_many": "None of the {n} Machine tests written down before testing clears the bar.",
    "summary_machine_tail": (
        " The smallest p (the chance a fake machine does as well) is {min_p}; with the higher bar for {m} tests "
        "(Holm), every p is {min_p_holm}. To pass, the corrected p must be under 0.05."
    ),
    "summary_machine_tail_some": (
        " The lowest p (the chance a fake machine does as well) is {min_p}; with the higher bar for {m} tests "
        "(Holm), the lowest is {min_p_holm}. To pass, the corrected p must be under 0.05."
    ),
    "summary_machine_pass": (
        "{k} of the {n} Machine tests written down before testing clear the higher bar for many tests (Holm) on "
        "the development years; their sealed years are still unopened."
    ),
    "chance_method_machine": (
        "Chance for the Machine is the same Machine retrained {n} times from scratch, each time with the up-or-down "
        "labels of every monthly training window rotated by a random number of days (at least {min_shift}, "
        "wrapping around the window), so that they no longer line up with the sky. Each fake machine trades the "
        "same prices with the same costs."
    ),
    "chance_liquidated_machine": " {n_liq} of the {n} fake machines were liquidated at 1x.",
    "chance_alt_machine": (
        "{n_curves} of {n} fake-machine equity curves for the Machine on {asset_name} ({mode}, 1x), one point per "
        "{step} days, log scale. The Machine's own curve ends at {final}; its Sharpe beats {beats} of {n}."
    ),
}

_FORMATTER = string.Formatter()


def template_fields(key: str | None = None) -> tuple[str, ...]:
    """Field names of one template (or of all templates), in first-use order."""
    keys = [key] if key is not None else list(_T)
    out: list[str] = []
    for k in keys:
        for _, name, _, _ in _FORMATTER.parse(_T[k]):
            if name and name not in out:
                out.append(name)
    return tuple(out)


def _render(key: str, **values: str) -> str:
    """Fill a template; only ``str`` values are accepted, so every number passed a formatter."""
    for name, v in values.items():
        if not isinstance(v, str):
            raise TypeError(f"template {key!r}: value {name!r} must be a str, got {type(v).__name__}")
    need = set(template_fields(key))
    missing = need - set(values)
    extra = set(values) - need
    if missing or extra:
        raise KeyError(f"template {key!r}: missing {sorted(missing)}, unexpected {sorted(extra)}")
    return _T[key].format(**values)


FORBIDDEN_PHRASES: tuple[str, ...] = (
    "profit", "profitable", "works", "worked", "predicts", "prediction", "guarantee", "proven", "proves",
    "significant", "beat the market", "beats the market", "move markets", "moves markets", "move prices",
    "moves prices", "cannot change sharpe", "can't change sharpe", "does not change sharpe",
    "doesn't change sharpe", "leverage cannot", "alive, for now",
)
_FORBIDDEN_RE = [(p, re.compile(r"(?<!\w)" + re.escape(p) + r"(?!\w)", re.IGNORECASE)) for p in FORBIDDEN_PHRASES]
NUMBER_RE = re.compile(r"(?<![\w.])[+\u2212-]?\d(?:[\d,]*\d)?(?:\.\d+)?(?:%|×|°|x\b)?")
DAY_RE = re.compile(r"\d{4}-\d{2}-\d{2}")
TEXT_CONSTANTS = frozenset({"0.05", "1", "1x", "2x", "3x", "2.8", "30", "2020", "2023", "2024", "2026", "1.0000×"})


def forbidden_in(text: str) -> list[str]:
    """Forbidden phrases found in ``text`` (case-insensitive, word boundaries), in list order."""
    return [p for p, rx in _FORBIDDEN_RE if rx.search(text)]


def numbers_in(text: str, days: Iterable[str] = ()) -> list[str]:
    """Number tokens of a text, after removing the given day strings."""
    for d in sorted(set(days), key=len, reverse=True):
        text = text.replace(d, " ")
    return NUMBER_RE.findall(text)


def _years_text(cfg: BuildConfig) -> str:
    return f"{cfg.start.year}\u2013{(cfg.end - timedelta(days=1)).year}"


def certificate_texts(
    status: str, *, rule: str, asset: str, mode: str, S: str, beats: str, n: str, p: str, m: str,
    p_holm: str, med: str, exhaustive: bool, spot_mapped: bool, untestable: bool,
    cfg: BuildConfig = DEFAULT_BUILD_CONFIG, oracle: str = "astrologer",
) -> dict[str, str]:
    """heading, cause_label, cause, verdict and rank texts of one certificate (design "Text rules")."""
    an = ASSET_NAMES[asset]
    mach = oracle == "machine"
    y0, y1 = str(cfg.start.year), str((cfg.end - timedelta(days=1)).year)
    t0 = str(_parse_day(cfg.test_start).year)
    t1 = str((_parse_day(cfg.test_end_exclusive) - timedelta(days=1)).year)
    if untestable:
        rank = _render("rank_untestable")
    elif mach:
        rank = _render("rank_machine", S=S, beats=beats, n=n, med=med)
    else:
        rank = _render("rank_exhaustive" if exhaustive else "rank", S=S, beats=beats, n=n, med=med)
    if status == "dev_fail":
        out = {
            "heading": _render("heading_dev_fail", rule=rule, asset_name=an, mode=mode),
            "cause_label": _render("cause_label_dev_fail"),
            "cause": _render("cause_dev_fail"),
            "verdict": _render("verdict_dev_fail_untestable") if untestable else _render(
                "verdict_dev_fail_machine" if mach else "verdict_dev_fail", y0=y0, y1=y1, p=p, m=m, p_holm=p_holm),
        }
    elif status == "dev_pass":
        if untestable:
            raise ValueError("an untestable Test cannot pass the development stage")
        out = {
            "heading": _render("heading_dev_pass", rule=rule, asset_name=an, mode=mode),
            "cause_label": _render("cause_label_other"),
            "cause": _render("cause_dev_pass"),
            "verdict": _render("verdict_dev_pass", p=p, p_holm=p_holm, m=m, t0=t0, t1=t1),
        }
    elif status == "descriptive":
        if untestable:
            verdict, cause = _render("verdict_descriptive_untestable"), _render("cause_untestable")
        else:
            verdict = _render("verdict_descriptive", p=p)
            if spot_mapped:
                verdict += _render("verdict_spot_mapped_machine" if mach else "verdict_spot_mapped")
            cause = _render("cause_descriptive")
        out = {
            "heading": _render("heading_descriptive", rule=rule, asset_name=an, mode=mode),
            "cause_label": _render("cause_label_other"),
            "cause": cause,
            "verdict": verdict,
        }
    else:
        raise ValueError(f"unknown status {status!r}")
    out["rank"] = rank
    return out


def short_text(*, in_family: bool, untestable: bool, exhaustive: bool, beats: str, n: str, p: str,
               p_holm: str, oracle: str = "astrologer") -> str:
    """``texts.short``: the one line shown on the certificate plate, from the same Display values."""
    if untestable:
        return _render("short_untestable")
    if oracle == "machine":
        if in_family and p_holm:
            return _render("short_family_machine", beats=beats, n=n, p=p, p_holm=p_holm)
        return _render("short_descriptive_machine", beats=beats, n=n, p=p)
    suffix = "_exhaustive" if exhaustive else ""
    if in_family and p_holm:
        return _render("short_family" + suffix, beats=beats, n=n, p=p, p_holm=p_holm)
    return _render("short_descriptive" + suffix, beats=beats, n=n, p=p)


def summary_text(*, n: str, m: str, min_p: str | None, min_p_holm: str | None) -> str:
    """``oracle_summary_text.astrologer`` when no Astrologer test passes the development stage."""
    if min_p is None or min_p_holm is None:
        return _render("summary_none_pass_untestable", n=n)
    key = "summary_none_pass_all_one" if min_p_holm == fmt_p4(1.0) else "summary_none_pass"
    return _render(key, n=n, m=m, min_p=min_p, min_p_holm=min_p_holm)


def detection_text(kind: str | None, *, d: str, n_active: str, m: str) -> str:
    if kind == "permutation":
        return _render("detection_permutation", d=d, n_active=n_active, m=m)
    if kind == "analytic":
        return _render("detection_analytic", d=d, n_active=n_active)
    return _render("detection_none")


def family_text(*, m: str, n_astrologer: str, n_pending: str, n_machine: str | None = None) -> str:
    """The Family sentence. ``n_machine`` (the Machine tests in the Family) defaults to ``n_pending``, the
    first export's case where every Machine test was pending."""
    if n_machine is None:
        t = _render("family_first", m=m, n_astrologer=n_astrologer, n_pending=n_pending)
    else:
        t = _render("family_machine", m=m, n_astrologer=n_astrologer, n_machine=n_machine)
    if n_pending != "0":
        t += _render("family_pending")
    return t


def machine_summary_text(*, n: str, m: str, n_pass: int, min_p: str | None, min_p_holm: str | None) -> str:
    """``oracle_summary_text.machine``, plain words first, from the Machine certificates' Display strings."""
    if n_pass > 0:
        return _render("summary_machine_pass", k=fmt_int(n_pass), n=n)
    head = _render("summary_machine_two") if n == "2" else _render("summary_machine_many", n=n)
    if min_p is None or min_p_holm is None:
        return head
    key = "summary_machine_tail" if min_p_holm == fmt_p4(1.0) else "summary_machine_tail_some"
    return head + _render(key, min_p=min_p, m=m, min_p_holm=min_p_holm)


_PHASE_WORDS = {"new": "new phase", "first_quarter": "first quarter", "full": "full phase", "last_quarter": "last quarter"}


def seance_text(kind: str | None, subtype: str | None, bodies: Sequence[str], position: str) -> str:
    """The séance line of a trade, chosen by its entry reason (kind, subtype, position); no numbers."""
    side = {"LONG": "long", "SHORT": "short"}[position]
    names = [BODY_NAMES.get(b, b) for b in bodies]
    if kind == "machine":
        return _render(f"seance_machine_{side}")
    if kind == "moon_phase" and subtype in _PHASE_WORDS:
        if subtype == "last_quarter" and side == "long":
            return _render("seance_wane_long")
        if subtype == "first_quarter" and side == "short":
            return _render("seance_wax_short")
        return _render(f"seance_phase_{side}", phase=_PHASE_WORDS[subtype])
    if kind == "mercury_retrograde":
        return _render(f"seance_mercury_{side}" if subtype == "start" else f"seance_mercury_direct_{side}")
    if kind == "lunar_eclipse":
        return _render(f"seance_eclipse_{side}")
    if kind == "aspect" and len(names) == 2 and subtype:
        if tuple(bodies) == ("jupiter", "venus"):
            return _render(f"seance_benefic_{side}", subtype=subtype)
        return _render(f"seance_aspect_{side}", A=names[0], B=names[1], subtype=subtype)
    if kind == "synthetic" and len(names) == 2 and subtype:
        return _render(f"seance_synthetic_{side}", A=names[0], B=names[1], subtype=subtype)
    return _render(f"seance_none_{side}")


def event_label(kind: str, subtype: str, bodies: Sequence[str], *, synthetic: bool = False, orb: float | None = None) -> str:
    """``label_text`` of an event entry (design "Text rules", event labels)."""
    names = [BODY_NAMES.get(b, b) for b in bodies]
    if synthetic:
        if orb is None:
            raise ValueError("a synthetic aspect window needs the orb of its rule window")
        return _render("label_synthetic", A=names[0], B=names[1], orb=fmt_num(orb, 1) + "°", subtype=subtype)
    if kind == "moon_phase":
        return _render(f"label_moon_{subtype}")
    if kind == "mercury_retrograde":
        return _render(f"label_mercury_{subtype}")
    if kind == "lunar_eclipse":
        return _render(f"label_eclipse_{subtype}")
    if kind == "aspect":
        return _render("label_aspect", A=names[0], B=names[1], subtype=subtype)
    return _render("label_other", kind=kind.replace("_", " "), subtype=subtype.replace("_", " "))


# =============================================================================== sky snapshots


def _year_instants(year: int, extra: int = 1) -> list[datetime]:
    n = 366 if calendar.isleap(year) else 365
    start = datetime(year, 1, 1, tzinfo=UTC)
    return [start + timedelta(days=i) for i in range(n + extra)]


def sky_year_lons(ephemeris: Any, year: int) -> dict[str, np.ndarray]:
    """Body -> (n_days + 1,) geocentric apparent ecliptic-of-date longitudes at 00:00 UTC of each day.

    The extra instant (1 January of the next year) gives the last day's retrograde flag.
    """
    instants = _year_instants(year)
    return {b: np.asarray(sky.ecliptic_longitudes(ephemeris, b, instants)) for b in sky.SUPPORTED_BODIES}


def _snapshot_arrays(lons: Mapping[str, np.ndarray]) -> dict[str, Any]:
    """sign, deg10, retro, moon phase of the first n values of (n + 1,) longitude arrays."""
    arrs = {b: np.asarray(lons[b], dtype=np.float64) for b in sky.SUPPORTED_BODIES}
    n = arrs["sun"].size - 1
    if n < 1 or any(a.shape != (n + 1,) for a in arrs.values()):
        raise ValueError("every body needs the same (n_days + 1,) longitude array")
    sign, deg10, retro = {}, {}, {}
    for b in sky.SUPPORTED_BODIES:
        l10 = lon10_array(arrs[b][:n])
        sign[b] = [int(v) for v in (l10 // 300)]
        deg10[b] = [int(v) for v in (l10 % 300)]
        if b not in NO_RETRO_BODIES:
            retro[b] = [int(v) for v in (_wrap180(arrs[b][1:] - arrs[b][:-1]) < 0.0)]
    phi = _norm360(arrs["moon"][:n] - arrs["sun"][:n])
    deg = moon_phase_deg(phi)
    return {
        "sign": sign, "deg10": deg10, "retro": retro,
        "moon_phase_deg": [int(v) for v in deg], "moon_phase_name": [int(v) for v in phase_name_index(deg)],
    }


def _sky_year_payload(year: int, lons: Mapping[str, np.ndarray]) -> dict[str, Any]:
    n = 366 if calendar.isleap(year) else 365
    arrays = _snapshot_arrays(lons)
    if len(arrays["moon_phase_deg"]) != n:
        raise ValueError(f"sky year {year}: expected {n + 1} instants per body")
    return {"year": int(year), "start_day": f"{year:04d}-01-01", "n_days": n, "instant_utc": "00:00:00Z", **arrays}


def _sky_index_payload(cfg: BuildConfig) -> dict[str, Any]:
    return {
        "bodies": [{"id": b, "name": BODY_NAMES[b], "glyph": f"glyph-{b}"} for b in sky.SUPPORTED_BODIES],
        "signs": [{"id": s, "name": SIGN_NAMES[i], "glyph": f"glyph-{s}"} for i, s in enumerate(sky.SIGNS)],
        "moon_phase_names": [{"id": i, "name": nm} for i, nm in MOON_PHASE_NAMES],
        "years": [
            {"year": y, "path": f"sky/{y}.json", "start_day": f"{y:04d}-01-01",
             "n_days": 366 if calendar.isleap(y) else 365}
            for y in cfg.sky_years
        ],
    }


# ------------------------------------------------------------------ sky chart (sky/chart.json, R26)


def lat10_array(lats: np.ndarray) -> np.ndarray:
    """``floor(lat × 10 + 0.5)`` as integers (tenths of a degree), the rounding of :func:`lon10_array`."""
    return np.floor(np.asarray(lats, dtype=np.float64) * 10.0 + 0.5).astype(np.int64)


def _tenths(x: Any) -> int:
    """Decimal half-up of the shortest repr (or of the string itself) to tenths, as an integer."""
    d = Decimal(x) if isinstance(x, str) else _dec(float(x))
    with localcontext() as ctx:
        ctx.prec = 60
        return int((d * 10).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def _hundredths(s: Any) -> int | None:
    """B−V as integer hundredths, or None when the catalogue has no number."""
    if s is None or isinstance(s, bool):
        return None
    try:
        d = Decimal(str(s).strip())
    except ArithmeticError:
        return None
    if not d.is_finite():
        return None
    with localcontext() as ctx:
        ctx.prec = 60
        return int((d * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def _features(doc: Mapping[str, Any], name: str) -> list[Mapping[str, Any]]:
    feats = doc.get("features") if isinstance(doc, Mapping) else None
    if not isinstance(feats, list):
        raise ValueError(f"{name}: not a GeoJSON FeatureCollection")
    return feats


def _convert(points: Sequence[Sequence[float]]) -> tuple[np.ndarray, np.ndarray]:
    if not points:
        return np.empty(0), np.empty(0)
    a = np.asarray(points, dtype=np.float64)
    return sky.j2000_to_ecliptic_of_date(a[:, 0], a[:, 1], _parse_instant(CHART_STAR_EPOCH))


def _parse_instant(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


def _sky_chart_payload(cfg: BuildConfig, chart: SkyChartInputs) -> dict[str, Any]:
    """sky/chart.json: bright stars, constellation lines and labels on the ecliptic of date, plus the bodies'
    daily ecliptic latitudes over the export period (development period only)."""
    # ---- stars: magnitude limit first (on the catalogue value), then the latitude limit (unrounded)
    rows = []
    for f in _features(chart.stars, "stars.6.json"):
        mag = f["properties"]["mag"]
        if float(mag) <= CHART_MAG_MAX:
            ra, dec = f["geometry"]["coordinates"][:2]
            rows.append((float(mag), int(f["id"]), float(ra), float(dec), f["properties"].get("bv")))
    rows.sort(key=lambda r: (r[0], r[1]))  # brightest first; ties by Hipparcos number
    lon, lat = _convert([(r[2], r[3]) for r in rows])
    l10, b10 = lon10_array(lon), lat10_array(lat)
    stars = [
        [int(l10[i]), int(b10[i]), _tenths(r[0]), _hundredths(r[4])]
        for i, r in enumerate(rows) if lat[i] >= CHART_LAT_MIN_DEG
    ]
    # ---- constellation names and label points
    names: dict[str, str] = {}
    labels = []
    feats = _features(chart.names, "constellations.json")
    lon_l, lat_l = _convert([tuple(f["geometry"]["coordinates"][:2]) for f in feats])
    for i, f in enumerate(feats):
        cid, nm = str(f["id"]), str(f["properties"]["name"])
        names[cid] = nm
        if lat_l[i] >= CHART_LAT_MIN_DEG:
            labels.append({"id": cid, "name": nm, "lon10": int(lon10_array(lon_l[i:i + 1])[0]),
                           "lat10": int(lat10_array(lat_l[i:i + 1])[0]),
                           "rank": int(f["properties"].get("rank", 3))})
    # ---- stick figures: keep a line when one of its vertices reaches the map (lat >= the edge)
    lines = []
    for f in _features(chart.lines, "constellations.lines.json"):
        geom = f["geometry"]
        parts = geom["coordinates"] if geom["type"] == "MultiLineString" else [geom["coordinates"]]
        segs = []
        for part in parts:
            lo, la = _convert([tuple(p[:2]) for p in part])
            if lo.size >= 2 and (la >= CHART_LAT_MIN_DEG).any():
                segs.append([[int(a), int(b)] for a, b in zip(lon10_array(lo), lat10_array(la))])
        if segs:
            cid = str(f["id"])
            lines.append({"id": cid, "name": names.get(cid, cid), "segments": segs})
    # ---- bodies: daily latitudes, export period only
    lat10 = {}
    for b in CHART_BODIES:
        a = np.asarray(chart.body_lats[b], dtype=np.float64)
        if a.shape != (cfg.n_days,):
            raise ValueError(f"sky chart: {b} needs {cfg.n_days} daily latitudes, got {a.shape}")
        lat10[b] = [int(v) for v in lat10_array(a)]
    return {
        "frame": CHART_FRAME, "star_epoch": CHART_STAR_EPOCH, "notes": CHART_NOTES,
        "source": {"name": "d3-celestial by Olaf Frohn", "licence": "BSD-3-Clause", "licence_path": LICENCE_PATH,
                   "catalogue_sha256": chart.catalogue_sha256},
        "limits": {"mag_max": CHART_MAG_MAX, "lat_min_deg": CHART_LAT_MIN_DEG},
        "stars": stars, "lines": lines, "labels": labels,
        "bodies": {"start_day": cfg.period_start, "n_days": cfg.n_days, "instant_utc": cfg.sky_instant_utc,
                   "lat10": lat10},
    }


# =============================================================================== events

_SYNTH_RE = re.compile(
    re.escape(rules.SYNTHETIC_WINDOW_PREFIX)
    + r":(?P<angle>[a-z]+):(?P<a>[a-z]+)\+(?P<b>[a-z]+):(?P<ts>[0-9]{8}T[0-9]{6}Z)",
    re.ASCII,
)


def is_synthetic_id(event_id: str) -> bool:
    return isinstance(event_id, str) and event_id.startswith(rules.SYNTHETIC_WINDOW_PREFIX + ":")


def parse_synthetic_id(event_id: str) -> tuple[str, str, tuple[str, str], datetime]:
    """``aspect_window:<angle>:<a>+<b>:<stamp>`` -> ("aspect", angle, (a, b), instant)."""
    m = _SYNTH_RE.fullmatch(event_id or "")
    if m is None:
        raise ValueError(f"malformed synthetic aspect-window id {event_id!r}")
    a, b, angle = m["a"], m["b"], m["angle"]
    if not a < b or a not in sky.SUPPORTED_BODIES or b not in sky.SUPPORTED_BODIES or angle not in sky.ASPECT_ANGLES:
        raise ValueError(f"malformed synthetic aspect-window id {event_id!r}")
    ts = datetime.strptime(m["ts"], "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
    return "aspect", angle, (a, b), ts


def describe_event_id(event_id: str) -> tuple[str, str, tuple[str, ...], datetime, bool]:
    """(kind, subtype, bodies, instant, synthetic) of a sky event id or a synthetic window id."""
    if is_synthetic_id(event_id):
        k, s, b, t = parse_synthetic_id(event_id)
        return k, s, b, t, True
    k, s, b, t = sky.parse_event_id(event_id)
    return k, s, b, t, False


def event_longitudes(
    ephemeris: Any, items: Sequence[tuple[str, datetime, tuple[str, ...]]]
) -> dict[str, dict[str, float]]:
    """``{event_id: {body: degrees}}`` at each item's instant, one batched call per body."""
    per_body: dict[str, list[tuple[str, datetime]]] = {}
    for eid, ts, bodies in items:
        for b in bodies:
            per_body.setdefault(b, []).append((eid, ts))
    out: dict[str, dict[str, float]] = {eid: {} for eid, _, _ in items}
    for b in sorted(per_body):
        pairs = per_body[b]
        lons = sky.ecliptic_longitudes(ephemeris, b, [t for _, t in pairs])
        for (eid, _), lam in zip(pairs, lons):
            out[eid][b] = float(lam)
    return out


def _day_of(cfg: BuildConfig, ts: datetime) -> int:
    return int((ts - cfg.start) // timedelta(days=1))


def _event_entry(cfg: BuildConfig, eid: str, lons: Mapping[str, Mapping[str, float]],
                 pair_orbs: Mapping[tuple[str, str], float]) -> dict[str, Any]:
    kind, subtype, bodies, ts, synthetic = describe_event_id(eid)
    at = lons[eid]
    return {
        "id": eid, "synthetic": synthetic, "ts_utc": fmt_instant(ts), "day": _day_of(cfg, ts),
        "kind": kind, "subtype": subtype, "bodies": list(bodies),
        "lon10": {b: lon10_split(at[b])[0] for b in bodies},
        "label_text": event_label(kind, subtype, bodies, synthetic=synthetic,
                                  orb=pair_orbs.get(tuple(bodies)) if synthetic else None),
    }


def _selected_events(cfg: BuildConfig, events: Sequence[sky.SkyEvent],
                     rule_pairs: Sequence[tuple[str, str]]) -> list[sky.SkyEvent]:
    pairs = {tuple(p) for p in rule_pairs}
    out = []
    for e in events:
        if e.kind not in cfg.event_kinds or not cfg.start <= e.ts_utc < cfg.end:
            continue
        if e.kind == "aspect" and tuple(e.bodies) not in pairs:
            continue
        out.append(e)
    return out


def _events_payload(
    cfg: BuildConfig,
    events: Sequence[sky.SkyEvent],
    rule_pairs: Sequence[tuple[str, str]],
    pair_orbs: Mapping[tuple[str, str], float],
    referenced: Iterable[str],
    lons: Mapping[str, Mapping[str, float]],
) -> dict[str, Any]:
    """events/dev.json: selection R10 in sky.detect order, extras merged by (ts_utc, id)."""
    base = _selected_events(cfg, events, rule_pairs)
    base_ids = [e.event_id for e in base]
    seen = set(base_ids)
    extras = []
    for eid in sorted(set(referenced)):
        if eid in seen:
            continue
        extras.append((describe_event_id(eid)[3], eid))
    extras.sort()
    merged: list[str] = []
    j = 0
    for e in base:
        while j < len(extras) and extras[j] < (e.ts_utc, e.event_id):
            merged.append(extras[j][1])
            j += 1
        merged.append(e.event_id)
    merged.extend(eid for _, eid in extras[j:])
    return {
        "period": "dev", "start_day": cfg.period_start,
        "events": [_event_entry(cfg, eid, lons, pair_orbs) for eid in merged],
    }


# =============================================================================== market


def _all_long_frame(ohlcv: pd.DataFrame) -> pd.DataFrame:
    """The same all-LONG frame as ``report.buy_and_hold``."""
    idx = ohlcv.index
    return pd.DataFrame(
        {"position": ["LONG"] * len(idx), "rule_id": [report.BUY_AND_HOLD_RULE_ID] * len(idx),
         "reason_event_id": [None] * len(idx)},
        index=idx.copy(),
    )


def _bh_runs(inputs: BuildInputs) -> dict[str, engine.EngineResult]:
    """Buy-and-hold engine runs at 1x, keyed ``"<asset>|<mode>"`` (reference only)."""
    out = {}
    for a in inputs.config.assets:
        for mode in inputs.config.modes:
            out[f"{a}|{mode}"] = engine.run(
                inputs.ohlcv[a], _all_long_frame(inputs.ohlcv[a]), inputs.funding[a],
                engine.EngineConfig(mode=mode, leverage=1, initial_equity=inputs.stake),
            )
    return out


def _equity_multiples(res: engine.EngineResult, stake: float) -> np.ndarray:
    return res.equity.to_numpy(dtype=np.float64) / stake


def _extent(values: Sequence[float]) -> list[float]:
    """``[min over values > 0, max]`` (R11), so a log axis never needs log(0)."""
    pos = [v for v in values if v > 0]
    if not pos:
        raise ValueError("an extent needs at least one positive value")
    return [min(pos), max(values)]


def _liquidation_text(day: str, L: int, position: str, price: str, gapped: bool) -> str:
    return _render("liquidation_gapped" if gapped else "liquidation_range",
                   day=day, L=str(L), position=position, price=price)


def _liquidation_record(liq: engine.Liquidation | None, L: int, trade_id: int | None = None) -> dict | None:
    if liq is None:
        return None
    day = fmt_day(liq.day_utc)
    price = fmt_price(liq.price)
    rec = {"day": day, "price_display": price, "gapped": bool(liq.gapped), "position": liq.position,
           "text": _liquidation_text(day, L, liq.position, price, bool(liq.gapped))}
    if trade_id is not None:
        rec["trade_id"] = int(trade_id)
    return rec


def _funding_paid(res: engine.EngineResult, stake: float) -> float:
    """Funding paid by the position over the alive days, as a share of the stake (positive = paid)."""
    fund = res.ledger["funding"].to_numpy(dtype=np.float64)
    if res.liquidation is not None:
        j = res.ledger.index.get_loc(res.liquidation.day_utc)
        fund = fund[:j]
    return float(fund.sum()) / stake


def _bh_caveat(funding_paid: str, liq_day: str | None) -> str:
    t = _render("caveat_bh", funding_paid=funding_paid)
    if liq_day is not None:
        t += _render("caveat_bh_liquidated", day=liq_day)
    return t + _render("caveat_bh_tail")


def _bh_series(inputs: BuildInputs, key: str, res: engine.EngineResult) -> dict[str, Any]:
    ref = inputs.dev_report.buy_and_hold[key]
    mode = key.split("|")[1]
    eq = [q(x, 4) for x in _equity_multiples(res, inputs.stake)]
    liq = _liquidation_record(res.liquidation, 1)
    paid = fmt_pct(_funding_paid(res, inputs.stake)) if mode == "futures" else None
    return {
        "sample": "dev", "period": "dev", "label": "reference_only",
        "equity": eq, "extent": _extent(eq),
        "sharpe_display": fmt_sharpe(ref["sharpe"]),
        "total_return_display": fmt_signed_pct(ref["total_return"]),
        "liquidation": liq,
        "funding_paid_display": paid,
        "caveat_text": _bh_caveat(paid, liq["day"] if liq else None) if mode == "futures" else None,
    }


def _market_payload(inputs: BuildInputs, bh: Mapping[str, engine.EngineResult]) -> dict[str, Any]:
    cfg = inputs.config
    assets, extent = {}, {}
    for a in cfg.assets:
        close = [q(x, 2) for x in inputs.ohlcv[a]["close"].to_numpy(dtype=np.float64)]
        extent[a] = [min(close), max(close)]
        assets[a] = {"close": close, "extent": list(extent[a])}
    return {
        "period": "dev", "start_day": cfg.period_start, "n_days": cfg.n_days,
        "assets": assets, "extent": extent,
        "buy_and_hold": {key: _bh_series(inputs, key, res) for key, res in bh.items()},
    }


# =============================================================================== rules

SOURCE_REF = "docs/astrologer-sources.md, Candidates table"
_PHASE_LABEL = {"new": "new Moon", "first_quarter": "first-quarter Moon", "full": "full Moon",
                "last_quarter": "last-quarter Moon"}


def strip_markdown(cell: str) -> str:
    """Remove Markdown emphasis, code spans and link syntax; collapse whitespace."""
    s = re.sub(r"\[([^\]]*)\]\(([^)]*)\)", r"\1 (\2)", cell)
    s = s.replace("**", "").replace("__", "").replace("`", "")
    s = re.sub(r"(?<!\w)\*(\S[^*]*?)\*(?!\w)", r"\1", s)
    return re.sub(r"\s+", " ", s).strip()


def parse_sources(text: str, rule_ids: Sequence[str]) -> dict[str, str]:
    """``{rule_id: source_text}`` from the "Sources" cell of the "Candidates" table (R20)."""
    lines = text.splitlines()
    try:
        start = next(i for i, ln in enumerate(lines) if ln.strip().lower() == "## candidates")
    except StopIteration:
        raise ExportError(4, "docs/astrologer-sources.md has no '## Candidates' section") from None
    table: list[list[str]] = []
    for ln in lines[start + 1:]:
        if ln.startswith("## "):
            break
        if ln.strip().startswith("|"):
            table.append([c.strip() for c in ln.strip().strip("|").split("|")])
    if len(table) < 2:
        raise ExportError(4, "the Candidates table of docs/astrologer-sources.md is empty")
    header = [strip_markdown(c).lower() for c in table[0]]
    if "rule id" not in header or "sources" not in header:
        raise ExportError(4, "the Candidates table needs 'Rule id' and 'Sources' columns")
    ci, cs = header.index("rule id"), header.index("sources")
    rows: dict[str, str] = {}
    for row in table[1:]:
        if all(set(c) <= set("-: ") for c in row):
            continue
        if len(row) != len(header):
            raise ExportError(4, f"a Candidates table row has {len(row)} cells, the header {len(header)}")
        rows[strip_markdown(row[ci])] = strip_markdown(row[cs])
    missing = [r for r in rule_ids if not rows.get(r)]
    if missing:
        raise ExportError(4, f"docs/astrologer-sources.md has no Sources row for rule(s) {missing}")
    return {r: rows[r] for r in rule_ids}


def _spec_label(spec: rules.EventSpec) -> str:
    k, s = spec.kind, spec.subtype
    if k == "moon_phase" and s is not None:
        return _PHASE_LABEL[s]
    if k == "mercury_retrograde" and s is not None:
        return "Mercury station retrograde" if s == "start" else "Mercury station direct"
    if k == "sun_ingress":
        return f"Sun's entry into {SIGN_NAMES[sky.SIGNS.index(s)]}" if s else "Sun's sign ingress"
    if k == "moon_sign_ingress":
        return f"Moon's entry into {SIGN_NAMES[sky.SIGNS.index(s)]}" if s else "Moon's sign ingress"
    if k == "lunar_eclipse":
        return f"{s} lunar eclipse" if s else "lunar eclipse"
    if k == "moon_phase":
        return "Moon phase"
    return "Mercury station"


def _join_or(items: Sequence[str]) -> str:
    items = list(items)
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " or " + items[-1]


_ANGLE_NAME = {v: k for k, v in sky.ASPECT_ANGLES.items()}


def _window_text(w: Any) -> str:
    if isinstance(w, rules.FromToWindow):
        return _render("windows_from_to", POS=w.position, start=_spec_label(w.start), end=_spec_label(w.end))
    if isinstance(w, rules.AroundWindow):
        vals = dict(POS=w.position, b=fmt_int(w.days_before), bh=fmt_int(24 * w.days_before),
                    a=fmt_int(w.days_after), ah=fmt_int(24 * w.days_after), event=_spec_label(w.event))
        if w.event.kind == "lunar_eclipse" and w.event.subtype is None:
            return _render("windows_around_eclipse", **vals)
        return _render("windows_around", **vals)
    if isinstance(w, rules.AspectWindow):
        return _render("windows_aspect", POS=w.position, A=BODY_NAMES[w.bodies[0]], B=BODY_NAMES[w.bodies[1]],
                       orb=fmt_num(w.orb_deg, 1) + "°", names=_join_or([_ANGLE_NAME[g] for g in w.angles]),
                       degrees=_join_or([_deg_text(g) for g in w.angles]))
    raise TypeError(f"unknown window type {type(w).__name__}")


def windows_text(rule: rules.Rule) -> str:
    """Plain words for a rule's windows, from the parsed rule (Req 10.2)."""
    return " ".join([_window_text(w) for w in rule.windows] + [_render("windows_flat")])


def rule_parameter_tokens(rule: rules.Rule) -> set[str]:
    """Number tokens the rule's own parameters allow in its texts (days, hours, orb, angles)."""
    out: set[str] = set()
    for w in rule.windows:
        if isinstance(w, rules.AroundWindow):
            out |= {fmt_int(w.days_before), fmt_int(w.days_after), fmt_int(24 * w.days_before),
                    fmt_int(24 * w.days_after)}
        elif isinstance(w, rules.AspectWindow):
            out.add(fmt_num(w.orb_deg, 1) + "°")
            out |= {_deg_text(g) for g in w.angles}
    return out


def _rules_payload(rule_set: rules.RuleSet, rules_sha256: str, sources: Mapping[str, str]) -> dict[str, Any]:
    return {
        "preregistered_on": rule_set.preregistered_on,
        "rules_sha256": rules_sha256,
        "rules": [
            {
                "id": r.id, "rule_name": rule_name(r.id), "claim": r.claim, "source_text": sources[r.id], "source_ref": SOURCE_REF,
                "windows_text": windows_text(r),
                "declared_positions": [p for p in ("LONG", "FLAT", "SHORT") if p in r.declared_positions],
            }
            for r in rule_set.rules
        ],
    }


# =============================================================================== runs


def rle(codes: Sequence[int] | np.ndarray) -> list[list[int]]:
    """Run-length encoding ``[start_index, length, code]`` of maximal runs; covers every day once."""
    c = np.asarray(codes, dtype=np.int64)
    if c.ndim != 1 or c.size == 0:
        raise ValueError("rle needs a non-empty 1D code series")
    change = np.flatnonzero(np.diff(c)) + 1
    starts = np.concatenate(([0], change))
    ends = np.concatenate((change, [c.size]))
    return [[int(s), int(e - s), int(c[s])] for s, e in zip(starts, ends)]


def _segments(held: np.ndarray) -> list[tuple[int, int, int]]:
    """Maximal runs of equal non-zero held codes as (start, end inclusive, code)."""
    return [(s, s + n - 1, code) for s, n, code in rle(held) if code != 0]


def _reason_meta(event_id: Any) -> tuple[str | None, str | None, tuple[str, ...]]:
    if not isinstance(event_id, str):
        return None, None, ()
    try:
        kind, subtype, bodies, _, synthetic = describe_event_id(event_id)
    except ValueError:
        return None, None, ()
    return ("synthetic" if synthetic else kind), subtype, bodies


def _reason(v: Any) -> str | None:
    return v if isinstance(v, str) else None


def _years_label(start: datetime, end_exclusive: datetime) -> str:
    y0, y1 = start.year, (end_exclusive - timedelta(days=1)).year
    return str(y0) if y0 == y1 else f"{y0}\u2013{y1}"


def _run_dev_block(
    *, rule_id: str, asset: str, mode: str, frame: pd.DataFrame, ohlcv: pd.DataFrame, funding: pd.DataFrame | None,
    leverages: Sequence[int], stake: float, years: str,
    results: Mapping[int, engine.EngineResult] | None = None, name: str | None = None, machine: bool = False,
) -> tuple[dict[str, Any], dict[int, engine.EngineResult]]:
    """The ``dev`` block of a run file (without the untestable fields) and the engine results per leverage.

    ``machine``: the reasons are the Machine's horoscope rules (``machine_leaf:<model id>:<leaf>``), not sky
    events; a trade then carries ``reason_rule`` ({model_id, leaf}) and null event ids (design R27).
    """
    idx = ohlcv.index
    T = len(idx)
    shown = name if name is not None else rule_id
    decision = report.position_codes(frame, "futures")
    codes = report.position_codes(frame, mode)
    held = np.concatenate(([0], codes[:-1])).astype(np.int64)
    if results is None:
        results = {L: engine.run(ohlcv, frame, funding, engine.EngineConfig(mode=mode, leverage=L, initial_equity=stake))
                   for L in leverages}
    results = {int(L): results[L] for L in leverages}
    an = ASSET_NAMES.get(asset, asset)

    # engine trades per leverage, keyed by entry day index
    by_entry: dict[int, dict[int, dict]] = {}
    for L, res in results.items():
        m: dict[int, dict] = {}
        for tr in res.trades.to_dict("records"):
            m[int(idx.get_loc(tr["entry_day_utc"]))] = tr
        by_entry[L] = m

    trades: list[dict[str, Any]] = []
    canon_of: dict[tuple[int, int], int] = {}  # (L, engine trade_id) -> canonical id
    for s, e, code in _segments(held):
        present = [L for L in results if s in by_entry[L]]
        if not present:
            continue
        tid = len(trades)
        exit_day = e + 1 if e + 1 < T else None
        first = by_entry[present[0]][s]
        signal_exit = next((by_entry[L][s] for L in present if by_entry[L][s]["exit_reason"] == "signal"), None)
        entry = {
            "trade_id": tid, "position": "LONG" if code > 0 else "SHORT",
            "entry_decision_day": fmt_day(idx[s - 1]), "entry_day": fmt_day(idx[s]),
            "exit_decision_day": fmt_day(idx[exit_day - 1]) if exit_day is not None else None,
            "exit_day": fmt_day(idx[exit_day]) if exit_day is not None else None,
            "entry_fill_price_display": fmt_price(first["entry_fill_price"]),
            "exit_fill_price_display": fmt_price(signal_exit["exit_fill_price"]) if signal_exit is not None else None,
            "reason_event_id": _reason(first["entry_reason_event_id"]),
            "exit_reason_event_id": _reason(signal_exit["exit_reason_event_id"]) if signal_exit is not None else None,
        }
        if machine:
            entry["reason_rule"] = machine_reason(entry["reason_event_id"])
            entry["reason_event_id"] = None
            entry["exit_reason_event_id"] = None
            entry["seance_text"] = seance_text("machine", None, (), entry["position"])
        else:
            kind, subtype, bodies = _reason_meta(entry["reason_event_id"])
            entry["seance_text"] = seance_text(kind, subtype, bodies, entry["position"])
        bl: dict[str, Any] = {}
        for L in results:
            tr = by_entry[L].get(s)
            if tr is None:
                bl[str(L)] = {"exists": False}
                continue
            if fmt_price(tr["entry_fill_price"]) != entry["entry_fill_price_display"]:
                raise AssertionError(f"{rule_id} {asset} {mode}: entry fill differs across leverages on {entry['entry_day']}")
            if tr["exit_reason"] == "signal" and (exit_day is None or tr["exit_day_utc"] != idx[exit_day]):
                raise AssertionError(f"{rule_id} {asset} {mode} {L}x: signal exit off the canonical exit day")
            if tr["exit_reason"] == "open_at_end" and exit_day is not None:
                raise AssertionError(f"{rule_id} {asset} {mode} {L}x: open trade but the segment ends")
            ee = float(tr["entry_equity"])
            rec: dict[str, Any] = {
                "exists": True, "exit_reason": tr["exit_reason"],
                "pnl": q(tr["pnl"] / ee, 4),
                "pnl_display": fmt_signed_pct(tr["pnl"] / ee) + " of equity",
                "funding_display": (fmt_signed_pct(-tr["funding"] / ee) + " of equity") if mode == "futures" else None,
                "costs_display": fmt_signed_pct(-(tr["commission"] + tr["slippage"]) / ee) + " of equity",
            }
            if tr["exit_reason"] == "liquidation":
                rec["liquidation_day"] = fmt_day(tr["exit_day_utc"])
            bl[str(L)] = rec
            canon_of[(L, int(tr["trade_id"]))] = tid
        entry["by_leverage"] = bl
        trades.append(entry)
    for L in results:
        if len(by_entry[L]) != sum(1 for t in trades if t["by_leverage"][str(L)]["exists"]):
            raise AssertionError(f"{rule_id} {asset} {mode} {L}x: an engine trade has no held segment")

    equity, extent, extent_display, liquidation, summary, alt = {}, {}, {}, {}, {}, {}
    for L, res in results.items():
        k = str(L)
        mult = _equity_multiples(res, stake)
        eq = [q(x, 4) for x in mult]
        equity[k] = eq
        extent[k] = _extent(eq)
        extent_display[k] = [fmt_multiple(extent[k][0]), fmt_multiple(extent[k][1])]
        liq = res.liquidation
        liquidation[k] = _liquidation_record(liq, L, canon_of[(L, int(liq.trade_id))] if liq is not None else None)
        met = report.run_metrics(res, codes)
        final = fmt_multiple(mult[-1])
        s = {
            "sharpe_display": fmt_sharpe(met["sharpe"]),
            "total_return_display": fmt_signed_pct(met["total_return"]),
            "max_drawdown_display": fmt_pct(met["max_drawdown"]),
            "final_equity_display": final,
            "trade_count": int(met["trade_count"]),
        }
        text = _render("run_summary", L=k, final=final, tr=s["total_return_display"], S=s["sharpe_display"],
                       mdd=s["max_drawdown_display"], trades=fmt_int(s["trade_count"]))
        a_text = _render("run_alt", rule=shown, asset_name=an, mode=mode, L=k, years=years, final=final,
                         min=extent_display[k][0], max=extent_display[k][1])
        if liq is not None:
            text += _render("run_summary_liquidated", day=liquidation[k]["day"])
            a_text += _render("run_alt_liquidated", day=liquidation[k]["day"])
        if L > 1:
            text += _render("run_summary_leverage")
        s["text"] = text
        summary[k] = s
        alt[k] = a_text
    dev = {
        "period": "dev", "sample": "dev", "start_day": fmt_day(idx[0]), "n_days": T,
        "rule_positions": rle(decision), "held": rle(held),
        "spot_mapped": bool(mode == "spot" and (decision < 0).any()),
        "leverages": [str(L) for L in results],
        "equity": equity, "extent": extent, "extent_display": extent_display,
        "liquidation": liquidation, "summary": summary, "trades": trades, "alt_text": alt,
    }
    return dev, dict(results)


def _run_payload(inputs: BuildInputs, rule_id: str, asset: str, mode: str
                 ) -> tuple[dict[str, Any], dict[int, engine.EngineResult]]:
    cfg = inputs.config
    dev, results = _run_dev_block(
        rule_id=rule_id, asset=asset, mode=mode, frame=inputs.positions[(rule_id, asset)], ohlcv=inputs.ohlcv[asset],
        funding=inputs.funding[asset], leverages=cfg.leverages(mode), stake=inputs.stake,
        years=_years_label(cfg.start, cfg.end),
    )
    v = inputs.verdict(rule_id, asset, mode)
    dev["untestable"] = bool(v.untestable)
    dev["untestable_text"] = _render("untestable") if v.untestable else None
    doc = {"oracle": "astrologer", "rule_id": rule_id, "rule_name": rule_name(rule_id), "asset": asset,
           "mode": mode, "dev": dev, "test": dict(SEALED)}
    return doc, results


# =============================================================================== Chance


def day_index(T: int, step: int) -> list[int]:
    """Decimated days ``[0, step, 2 step, ...]`` plus the last day (R15)."""
    idx = list(range(0, T, step))
    if idx[-1] != T - 1:
        idx.append(T - 1)
    return idx


def histogram(sharpes: Sequence[float], real_x: float, bins: int) -> dict[str, Any]:
    """Pinned bin rule (design "Histogram") over the exported 3-decimal values; the real one is not counted."""
    vals = [Decimal(repr(float(s))) for s in sharpes]
    rx = Decimal(repr(float(real_x)))
    allv = vals + [rx]
    lo = min(allv).quantize(Decimal("0.01"), rounding=ROUND_FLOOR)
    hi = max(allv).quantize(Decimal("0.01"), rounding=ROUND_CEILING)
    step = ((hi - lo) / bins).quantize(Decimal("0.001"), rounding=ROUND_CEILING)
    step = max(step, Decimal("0.001"))
    edges = [lo + i * step for i in range(bins + 1)]
    counts = [0] * bins
    for v in vals:
        i = bisect.bisect_right(edges, v) - 1
        counts[min(max(i, 0), bins - 1)] += 1
    return {"edges": [q(float(e), 3) for e in edges], "counts": counts, "real_x": q(float(rx), 3)}


def _chance_payload(inputs: BuildInputs, rule_id: str, asset: str, mode: str,
                    run_1x: engine.EngineResult, bh: engine.EngineResult, bh_series: Mapping[str, Any]) -> dict[str, Any]:
    cfg = inputs.config
    v = inputs.verdict(rule_id, asset, mode)
    an = ASSET_NAMES.get(asset, asset)
    method = v.null.method
    n_null = int(v.n_null)
    real_disp = fmt_sharpe(v.dev["sharpe"])
    dev: dict[str, Any] = {
        "period": "dev", "method": method, "n_null": n_null, "n_admissible": int(v.null.n_admissible),
        "beats": int(v.beats), "untestable": bool(v.untestable), "real_sharpe_display": real_disp,
    }
    if mode == "futures":
        dev["buy_and_hold_caveat_text"] = bh_series["caveat_text"]
        dev["buy_and_hold_funding_paid_display"] = bh_series["funding_paid_display"]
        dev["buy_and_hold_liquidation_day"] = bh_series["liquidation"]["day"] if bh_series["liquidation"] else None
    else:
        dev["buy_and_hold_caveat_text"] = None
        dev["buy_and_hold_funding_paid_display"] = None
        dev["buy_and_hold_liquidation_day"] = None
    if method == "degenerate_constant":
        dev.update({
            "method_text": _render("chance_method_degenerate"), "untestable_text": _render("untestable"),
            "sharpes": [], "histogram": None, "median_display": None, "p_display": None,
            "rank_text": _render("rank_untestable"), "cloud": None,
            "alt_text": _render("chance_alt_untestable", rule=rule_id, asset_name=an, mode=mode),
        })
        return {"test_key": v.test_key, "rule_name": rule_name(rule_id), "dev": dev, "test": dict(SEALED)}
    exhaustive = method == "circular_shift_exhaustive"
    sh = [q(s, 3) for s in v.null.sharpes.tolist()]
    med = fmt_sharpe(v.null.summary()["median"])
    n_txt, beats_txt = fmt_int(n_null), fmt_int(int(v.beats))
    mt = _render("chance_method_exhaustive" if exhaustive else "chance_method", n=n_txt,
                 min_shift=fmt_int(report.MIN_SHIFT_DAYS))
    if mode == "futures":
        mt += _render("chance_method_futures")
    # Cloud: the first n_curves offsets in drawn order, the same null that produced p (Req 3.3).
    n = min(cfg.cloud_n_curves, n_null)
    off = np.asarray(v.null.offsets[:n], dtype=np.int64)
    cfg1 = engine.EngineConfig(mode=mode, leverage=1, initial_equity=inputs.stake)
    mkt = engine.prepare_market(inputs.ohlcv[asset], inputs.funding[asset], cfg1)
    codes = report.position_codes(inputs.positions[(rule_id, asset)], mode)
    E = report.null_equity_curves(mkt, codes, cfg1, off)
    T = cfg.n_days
    di = day_index(T, cfg.cloud_step_days)
    curves = [[milli(E[r, d] / inputs.stake) for d in di] for r in range(n)]
    orc_m = _equity_multiples(run_1x, inputs.stake)
    bh_m = _equity_multiples(bh, inputs.stake)
    oracle = [milli(orc_m[d]) for d in di]
    bhm = [milli(bh_m[d]) for d in di]
    allpos = [x for row in curves for x in row] + oracle + bhm
    final = fmt_multiple(orc_m[-1])
    dev.update({
        "method_text": mt, "untestable_text": None, "sharpes": sh,
        "histogram": histogram(sh, q(v.dev["sharpe"], 3), cfg.histogram_bins),
        "median_display": med, "p_display": fmt_p(int(v.k), n_null),
        "rank_text": _render("rank_exhaustive" if exhaustive else "rank", S=real_disp, beats=beats_txt, n=n_txt, med=med),
        "cloud": {
            "sample": "dev", "n_curves": n, "of": n_null, "step_days": cfg.cloud_step_days, "day_index": di,
            "curves_milli": curves, "oracle_milli": oracle, "buy_and_hold_milli": bhm,
            "extent_milli": [int(v_) for v_ in _extent(allpos)], "offsets": [int(x) for x in off],
            "oracle_final_display": final,
        },
        "alt_text": _render("chance_alt", n_curves=fmt_int(n), n=n_txt, rule=rule_id, asset_name=an, mode=mode,
                            step=fmt_int(cfg.cloud_step_days), final=final, beats=beats_txt),
    })
    return {"test_key": v.test_key, "rule_name": rule_name(rule_id), "dev": dev, "test": dict(SEALED)}


# =============================================================================== verdicts


def resolve_detection(headline: str | None, mde_perm: float | None, mde_analytic: float | None,
                      reasons: Sequence[str]) -> tuple[str | None, float | None, list[str]]:
    """Headline detection limit (R16): permutation unless its gap or value is not positive, then analytic."""
    warn: list[str] = []
    if headline == "permutation" and mde_perm is not None:
        if "non_positive_gap" in reasons or not mde_perm > 0:
            warn.append("non_positive_gap" if "non_positive_gap" in reasons else "non_positive_permutation_limit")
            if mde_analytic is not None:
                return "analytic", float(mde_analytic), warn
            return None, None, warn
        return "permutation", float(mde_perm), warn
    if mde_analytic is not None and headline in ("analytic", "permutation"):
        return "analytic", float(mde_analytic), warn
    return None, None, warn


def _certificate(inputs: BuildInputs, v: report.Verdict, m: int) -> dict[str, Any]:
    det = v.detection
    kind, value, warn = resolve_detection(det.headline, det.mde_perm, det.mde_analytic, det.reasons)
    untestable = bool(v.untestable)
    S = fmt_sharpe(v.dev["sharpe"])
    med = fmt_sharpe(v.null.summary()["median"]) if not untestable else None
    p = fmt_p(int(v.k), int(v.n_null)) if not untestable else None
    p_holm = fmt_p4(v.p_holm) if v.in_family and v.p_holm is not None else None
    frame = inputs.frame(v.rule_id, v.asset)
    spot_mapped = bool(v.mode == "spot" and (report.position_codes(frame, "futures") < 0).any())
    name = oracle_rule_name(v.oracle, v.rule_id)
    texts = certificate_texts(
        v.status, rule=name, asset=v.asset, mode=v.mode, S=S, beats=fmt_int(int(v.beats)),
        n=fmt_int(int(v.n_null)), p=p or "", m=fmt_int(m), p_holm=p_holm or "", med=med or "",
        exhaustive=v.null.method == "circular_shift_exhaustive", spot_mapped=spot_mapped, untestable=untestable,
        cfg=inputs.config, oracle=v.oracle,
    )
    d = fmt_detection(value) if value is not None else None
    bar = None
    band = None
    if v.in_family and not untestable and int(v.n_null) > 0:
        bar = holm_bar_sharpe(v.null.sharpes, m, inputs.dev_report.family.alpha)
        band = chance_band(v.null.sharpes)
    texts["detection"] = detection_text(kind, d=d or "", n_active=fmt_int(int(det.n_active)), m=fmt_int(m))
    texts["short"] = short_text(
        in_family=bool(v.in_family), untestable=untestable, exhaustive=v.null.method == "circular_shift_exhaustive",
        beats=fmt_int(int(v.beats)), n=fmt_int(int(v.n_null)),
        p=fmt_p_value(int(v.k), int(v.n_null)) if not untestable else "", p_holm=p_holm or "", oracle=v.oracle,
    )
    return {
        "test_key": v.test_key, "oracle": v.oracle, "rule_id": v.rule_id, "rule_name": name,
        "asset": v.asset, "mode": v.mode,
        "leverage": int(v.leverage), "question": v.question, "in_family": bool(v.in_family), "status": v.status,
        "untestable": untestable, "holm_pass": None if v.holm_pass is None else bool(v.holm_pass), "alive": None,
        "holm_bar_sharpe": q(bar, 3) if bar is not None else None,
        "holm_bar_sharpe_display": fmt_sharpe(bar) if bar is not None else None,
        "dev_sharpe_value": q(float(v.dev["sharpe"]), 3) if band is not None else None,
        "chance_band": band["values"] if band is not None else None,
        "chance_band_display": band["display"] if band is not None else None,
        "lines": {"dev_sharpe": S, "chance_median": med, "p": p, "p_holm": p_holm, "m": fmt_int(m),
                  "detection": d, "detection_kind": kind},
        "texts": texts,
        "notes": {
            "k": int(v.k), "n_null": int(v.n_null), "beats": int(v.beats), "n_admissible": int(v.null.n_admissible),
            "n_active": int(det.n_active), "n_liquidated": int(v.null.n_liquidated), "method": v.null.method,
            "warnings": list(v.warnings) + warn,
            "detection_fraction": q(value, 6) if value is not None else None,
        },
        "test": dict(SEALED),
    }


def fmt_threshold(alpha: float, divisor: int) -> str:
    """``"0.0042"``: alpha / divisor in Decimal, 4 decimals half-up (the Holm staircase, Req 19.1)."""
    if isinstance(divisor, bool) or not isinstance(divisor, int) or divisor < 1:
        raise ValueError(f"divisor {divisor!r} must be a positive int")
    with localcontext() as ctx:
        ctx.prec = 28
        v = (Decimal(str(alpha)) / Decimal(divisor)).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
    return format(v, "f")


def holm_steps(fam: report.FamilySummary, kn: Mapping[str, tuple[int, int]]) -> list[dict[str, Any]]:
    """The Holm walk of the Family (Req 19.1, 19.2), in the report's own rank order (raw p, then key; pending at p = 1).

    ``passes`` is copied from the report's Holm result; nothing is re-decided here. The threshold of rank i is
    alpha / (m - i + 1). ``stops_here`` marks the first member that does not pass: every member after it fails too.
    The function checks that the staircase agrees with the report (p below the threshold before the stop, not
    below it at the stop) and raises otherwise.
    """
    m = int(fam.m)
    a = Fraction(str(fam.alpha))
    pending = set(fam.pending)
    order = sorted(fam.keys, key=lambda key: fam.holm[key].rank)
    out: list[dict[str, Any]] = []
    stopped = False
    for key in order:
        r = fam.holm[key]
        rank = int(r.rank)
        divisor = m - rank + 1
        k, n = (0, 0) if key in pending else kn[key]
        p = Fraction(int(k) + 1, int(n) + 1)
        if float(p) != r.p_raw:
            raise AssertionError(f"{key}: raw p {float(p)} differs from the report's {r.p_raw}")
        thr = a / divisor
        stops = (not r.passes) and not stopped
        if r.passes and (stopped or not p < thr):
            raise AssertionError(f"{key}: the report passes it but the staircase does not")
        if stops and p < thr:
            raise AssertionError(f"{key}: first failure in the report, but p is below its threshold")
        stopped = stopped or stops
        parts = key.split("|")
        oracle, rid, asset = parts[0], parts[1], parts[2]
        out.append({
            "test_key": key, "rank": rank, "oracle": oracle,
            "rule_name": "The Machine" if oracle == "machine" else rule_name(rid), "asset": asset,
            "p": q(float(p), 4), "p_display": fmt_p_value(int(k), int(n)),
            "divisor": divisor, "threshold": q(float(thr), 6), "threshold_display": fmt_threshold(fam.alpha, divisor),
            "passes": bool(r.passes), "stops_here": bool(stops), "pending": key in pending,
        })
    return out


def holm_bar_sharpe(null_sharpes: Sequence[float] | np.ndarray, m: int, alpha: float) -> float | None:
    """The smallest null Sharpe value s for which a rule with Sharpe s would clear the first Holm step (Req 19.3).

    With the report's p formula p(s) = (k + 1) / (n + 1), k = #(null >= s), the first Holm step is passed when
    m * p(s) < alpha (the report's strict rule ``p_holm < alpha``). k only grows as s falls, so the passing null
    values form the top of the sorted null; the bar is the lowest of them. Returns None for an empty null or when
    no null value passes (then only a Sharpe above every Chance value would).
    """
    a = Fraction(str(alpha))
    vals = np.asarray(null_sharpes, dtype=np.float64)
    n = int(vals.size)
    if n == 0 or m < 1:
        return None
    bar: float | None = None
    for v in np.unique(vals)[::-1]:
        k = int(np.count_nonzero(vals >= v))
        if Fraction(k + 1, n + 1) * m < a:
            bar = float(v)
        else:
            break
    return bar


# The act-5 line-up (export R28): the Chance band of each in-family Test and one shared axis.
BAND_QUANTILES: tuple[tuple[str, float], ...] = (("q05", 0.05), ("q50", 0.50), ("q95", 0.95))
BAND_QUANTILE_METHOD = "linear"  # numpy.quantile's default (Hyndman and Fan type 7)
LINEUP_TICK_STEP = 0.5


def chance_band(null_sharpes: Sequence[float] | np.ndarray) -> dict[str, dict[str, Any]] | None:
    """The 5th, 50th and 95th percentile of a Test's stored null Sharpe values (R28).

    Computed with ``numpy.quantile(..., method="linear")`` on the full-precision null, then rounded to 3 decimals
    (``values``) and formatted as Sharpe Display strings (``display``). The q50 equals the null median that the
    certificate's ``lines.chance_median`` shows. Returns None for an empty null.
    """
    vals = np.asarray(null_sharpes, dtype=np.float64)
    if vals.size == 0:
        return None
    qs = np.quantile(vals, [p for _, p in BAND_QUANTILES], method=BAND_QUANTILE_METHOD)
    values = {name: q(float(x), 3) for (name, _), x in zip(BAND_QUANTILES, qs)}
    display = {name: fmt_sharpe(float(x)) for (name, _), x in zip(BAND_QUANTILES, qs)}
    return {"values": values, "display": display}


def lineup_axis(certs: Sequence[Mapping[str, Any]], step: float = LINEUP_TICK_STEP) -> dict[str, Any] | None:
    """One shared Sharpe axis for the line-up (R28): every band end and every real Sharpe of the in-family
    certificates, and zero, widened outward to a multiple of ``step``; ticks at every ``step``."""
    pts = [0.0]
    for c in certs:
        if c.get("chance_band") is None or c.get("dev_sharpe_value") is None:
            continue
        pts += [float(c["chance_band"]["q05"]), float(c["chance_band"]["q95"]), float(c["dev_sharpe_value"])]
        tb = c.get("test")
        if isinstance(tb, Mapping) and tb.get("status") == OPENED:  # R30: the opened test years share the axis
            pts += [float(v) for v in (tb.get("sharpe_value"), tb.get("chance_median_value")) if v is not None]
    if len(pts) == 1:
        return None
    st = Fraction(str(step))
    lo = Fraction(math.floor(Fraction(str(min(pts))) / st)) * st
    hi = Fraction(math.ceil(Fraction(str(max(pts))) / st)) * st
    if lo == hi:
        lo, hi = lo - st, hi + st
    n = int((hi - lo) / st)
    ticks = [float(lo + i * st) for i in range(n + 1)]
    return {
        "min": float(lo), "max": float(hi), "min_display": fmt_sharpe(float(lo)), "max_display": fmt_sharpe(float(hi)),
        "ticks": [q(t, 3) for t in ticks], "ticks_display": [fmt_sharpe(t) for t in ticks],
        "label_text": "score for steady gains (Sharpe ratio)",
        "quantile_method": "numpy.quantile, method \"linear\" (type 7), on the full-precision null Sharpe values",
    }


def _ordered_verdicts(inputs: BuildInputs) -> list[report.Verdict]:
    """Family members in Family order, then the descriptive Astrologer Tests (rule file, asset, mode order),
    then the descriptive Machine Tests (asset, mode order)."""
    fam = inputs.dev_report.family
    allv = inputs.all_verdicts()
    by_key = {v.test_key: v for v in allv}
    out = [by_key[k] for k in fam.keys if k in by_key]
    rix = {r.id: i for i, r in enumerate(inputs.rule_set.rules)}
    aix = {a: i for i, a in enumerate(inputs.config.assets)}
    mix = {mo: i for i, mo in enumerate(inputs.config.modes)}
    rest = [v for v in allv if v.test_key not in fam.keys]
    rest.sort(key=lambda v: (v.oracle == "machine", rix.get(v.rule_id, len(rix)), aix[v.asset], mix[v.mode]))
    return out + rest


def _oracle_summary(certs: Sequence[Mapping[str, Any]], oracle: str) -> tuple[list, int, str | None, str | None]:
    """(in-family certificates of the oracle, number passing, smallest raw p display, smallest Holm p display)."""
    fam = [c for c in certs if c["in_family"] and c["oracle"] == oracle]
    n_pass = sum(1 for c in fam if c["holm_pass"])
    testable = [c for c in fam if not c["untestable"] and c["notes"]["n_null"]]
    raw = min(testable, key=lambda c: Fraction(c["notes"]["k"] + 1, c["notes"]["n_null"] + 1), default=None)
    if raw is None:
        return fam, n_pass, None, None
    holm_min = min(Fraction(c["lines"]["p_holm"]) for c in fam if c["lines"]["p_holm"] is not None)
    return fam, n_pass, fmt_p_value(raw["notes"]["k"], raw["notes"]["n_null"]), fmt_p4(float(holm_min))


def _verdicts_payload(inputs: BuildInputs) -> dict[str, Any]:
    fam = inputs.dev_report.family
    m = int(fam.m)
    n_astro = sum(1 for k in fam.keys if k.startswith("astrologer|"))
    n_mach = sum(1 for k in fam.keys if k.startswith("machine|"))
    n_pend = len(fam.pending)
    certs = [_certificate(inputs, v, m) for v in _ordered_verdicts(inputs)]
    astro = [c for c in certs if c["in_family"] and c["oracle"] == "astrologer"]
    n_pass = sum(1 for c in astro if c["holm_pass"])
    summary_display: dict[str, Any] = {"min_p_raw_display": None, "min_p_holm_display": None}
    if n_pass == 0:
        min_p = min((v.p_holm for v in inputs.dev_report.verdicts if v.in_family and v.oracle == "astrologer"),
                    default=1.0)
        testable = [c for c in astro if not c["untestable"] and c["notes"]["n_null"]]
        raw = min(testable, key=lambda c: Fraction(c["notes"]["k"] + 1, c["notes"]["n_null"] + 1), default=None)
        min_p_raw = fmt_p_value(raw["notes"]["k"], raw["notes"]["n_null"]) if raw is not None else None
        min_p_holm = fmt_p4(min_p) if raw is not None else None
        summary_display = {"min_p_raw_display": min_p_raw, "min_p_holm_display": min_p_holm}
        summary = summary_text(n=fmt_int(len(astro)), m=fmt_int(m), min_p=min_p_raw, min_p_holm=min_p_holm)
    else:
        summary = _render("summary_some_pass", k=fmt_int(n_pass), n=fmt_int(len(astro)))
    texts: dict[str, Any] = {"astrologer": summary, "machine": None}
    displays: dict[str, Any] = {"astrologer": summary_display}
    counts: dict[str, Any] = {"astrologer": {"n_tests": len(astro), "n_pass": n_pass}}
    mfam, m_pass, m_raw, m_holm = _oracle_summary(certs, "machine")
    if mfam:
        texts["machine"] = machine_summary_text(n=fmt_int(len(mfam)), m=fmt_int(m), n_pass=m_pass,
                                                min_p=m_raw if m_pass == 0 else None,
                                                min_p_holm=m_holm if m_pass == 0 else None)
        displays["machine"] = {"min_p_raw_display": m_raw if m_pass == 0 else None,
                               "min_p_holm_display": m_holm if m_pass == 0 else None}
        counts["machine"] = {"n_tests": len(mfam), "n_pass": m_pass}
    kn = {v.test_key: (int(v.k), int(v.n_null)) for v in inputs.all_verdicts() if v.in_family}
    return {
        "family": {
            "keys": list(fam.keys), "m": m, "alpha_display": "0.05", "family_complete": bool(fam.family_complete),
            "pending": list(fam.pending), "pending_owner": bool(fam.pending_owner),
            "n_astrologer": n_astro, "n_pending": n_pend, "n_machine": n_mach,
            "holm_steps": holm_steps(fam, kn),
            "text": family_text(m=fmt_int(m), n_astrologer=fmt_int(n_astro), n_pending=fmt_int(n_pend),
                                n_machine=fmt_int(n_mach) if n_pend == 0 else None),
        },
        "oracle_summary_text": texts,
        "oracle_summary_display": displays,
        "oracle_summary_counts": counts,
        "lineup_axis": lineup_axis([c for c in certs if c["in_family"]]),
        "certificates": certs,
    }


# =============================================================================== the Machine (design R27)


def machine_run_path(asset: str, mode: str) -> str:
    return f"runs/machine/{asset}-{mode}.json"


def machine_chance_path(asset: str, mode: str) -> str:
    return f"chance/machine/{asset}-{mode}.json"


def _machine_run_payload(inputs: BuildInputs, asset: str, mode: str
                         ) -> tuple[dict[str, Any], dict[int, engine.EngineResult]]:
    """``runs/machine/<asset>-<mode>.json``: the walk-forward positions through the engine at each leverage."""
    cfg = inputs.config
    dev, results = _run_dev_block(
        rule_id=MACHINE_RULE_ID, asset=asset, mode=mode, frame=inputs.frame(MACHINE_RULE_ID, asset),
        ohlcv=inputs.ohlcv[asset], funding=inputs.funding[asset], leverages=cfg.leverages(mode), stake=inputs.stake,
        years=_years_label(cfg.start, cfg.end), name=MACHINE_NAME, machine=True,
    )
    v = inputs.verdict(MACHINE_RULE_ID, asset, mode)
    dev["sample"] = "walk_forward"
    dev["untestable"] = bool(v.untestable)
    dev["untestable_text"] = _render("untestable") if v.untestable else None
    doc = {"oracle": "machine", "rule_id": MACHINE_RULE_ID, "rule_name": MACHINE_NAME, "asset": asset,
           "mode": mode, "dev": dev, "test": dict(SEALED)}
    return doc, results


def machine_null_returns(inputs: BuildInputs, asset: str, mode: str) -> tuple[np.ndarray, np.ndarray]:
    """Daily returns (n, T - 1) and equity (n, T) of the Cloud's Null draws, exactly as the label null ran them:
    the draws' own codes through one batched ``engine.returns_fast`` at 1x."""
    if inputs.machine is None:
        raise KeyError("the Machine is not part of these inputs")
    cfg1 = engine.EngineConfig(mode=mode, leverage=1, initial_equity=inputs.stake)
    mkt = engine.prepare_market(inputs.ohlcv[asset], inputs.funding[asset], cfg1)
    codes = np.asarray(inputs.machine.cloud_codes[f"{asset}|{mode}"])
    R = engine.returns_fast(mkt, codes, cfg1)
    E = np.empty((codes.shape[0], codes.shape[1]), dtype=np.float64)
    E[:, 0] = inputs.stake
    E[:, 1:] = inputs.stake * np.cumprod(1.0 + R, axis=1)  # as report.null_equity_curves
    return R, E


def _machine_chance_payload(inputs: BuildInputs, asset: str, mode: str, run_1x: engine.EngineResult,
                            bh: engine.EngineResult, bh_series: Mapping[str, Any]) -> dict[str, Any]:
    """``chance/machine/<asset>-<mode>.json``: the Chance schema with the label-rotation null (1x)."""
    cfg = inputs.config
    v = inputs.verdict(MACHINE_RULE_ID, asset, mode)
    if v.untestable or v.n_null == 0:
        raise ValueError(f"{v.test_key}: the Machine's Chance has no draws")
    an = ASSET_NAMES.get(asset, asset)
    n_null = int(v.n_null)
    real_disp = fmt_sharpe(v.dev["sharpe"])
    n_txt, beats_txt = fmt_int(n_null), fmt_int(int(v.beats))
    n_liq = int(v.null.n_liquidated)
    mt = _render("chance_method_machine", n=n_txt, min_shift=fmt_int(int(v.null.min_shift_days)))
    if mode == "futures":
        mt += _render("chance_method_futures")
    if n_liq:
        mt += _render("chance_liquidated_machine", n_liq=fmt_int(n_liq), n=n_txt)
    n = min(cfg.cloud_n_curves, n_null)
    _, E = machine_null_returns(inputs, asset, mode)
    if E.shape[0] != n:
        raise ValueError(f"{v.test_key}: {E.shape[0]} cloud draws were regenerated, expected {n}")
    di = day_index(cfg.n_days, cfg.cloud_step_days)
    curves = [[milli(E[r, d] / inputs.stake) for d in di] for r in range(n)]
    orc_m = _equity_multiples(run_1x, inputs.stake)
    bh_m = _equity_multiples(bh, inputs.stake)
    oracle = [milli(orc_m[d]) for d in di]
    bhm = [milli(bh_m[d]) for d in di]
    allpos = [x for row in curves for x in row] + oracle + bhm
    final = fmt_multiple(orc_m[-1])
    sh = [q(s, 3) for s in v.null.sharpes.tolist()]
    med = fmt_sharpe(v.null.summary()["median"])
    fut = mode == "futures"
    dev = {
        "period": "dev", "method": v.null.method, "n_null": n_null, "n_admissible": int(v.null.n_admissible),
        "n_liquidated": n_liq, "beats": int(v.beats), "untestable": False, "real_sharpe_display": real_disp,
        "buy_and_hold_caveat_text": bh_series["caveat_text"] if fut else None,
        "buy_and_hold_funding_paid_display": bh_series["funding_paid_display"] if fut else None,
        "buy_and_hold_liquidation_day": (bh_series["liquidation"]["day"] if bh_series["liquidation"] else None)
        if fut else None,
        "method_text": mt, "untestable_text": None, "sharpes": sh,
        "histogram": histogram(sh, q(v.dev["sharpe"], 3), cfg.histogram_bins),
        "median_display": med, "p_display": fmt_p(int(v.k), n_null),
        "rank_text": _render("rank_machine", S=real_disp, beats=beats_txt, n=n_txt, med=med),
        "cloud": {
            "sample": "dev", "n_curves": n, "of": n_null, "step_days": cfg.cloud_step_days, "day_index": di,
            "curves_milli": curves, "oracle_milli": oracle, "buy_and_hold_milli": bhm,
            "extent_milli": [int(x) for x in _extent(allpos)], "offsets": [int(x) for x in v.null.offsets[:n]],
            "offsets_kind": "rotation_numerator", "oracle_final_display": final,
        },
        "alt_text": _render("chance_alt_machine", n_curves=fmt_int(n), n=n_txt, asset_name=an, mode=mode,
                            step=fmt_int(cfg.cloud_step_days), final=final, beats=beats_txt),
    }
    return {"test_key": v.test_key, "oracle": "machine", "rule_name": MACHINE_NAME, "dev": dev, "test": dict(SEALED)}


# ---- act 3: the Machine writes a new astrology (machine/act3.json)

_WHO = {"BTCUSDT": "Bitcoin", "ETHUSDT": "Ether"}
_TITLE = {"sun": "the Sun", "moon": "the Moon", "mercury": "Mercury", "venus": "Venus", "mars": "Mars",
          "jupiter": "Jupiter", "saturn": "Saturn"}
_PHASE_CELL = {
    "new": "a new Moon", "waxing_crescent": "a waxing crescent Moon", "first_quarter": "a first-quarter Moon",
    "waxing_gibbous": "a waxing gibbous Moon", "full": "a full Moon", "waning_gibbous": "a waning gibbous Moon",
    "last_quarter": "a last-quarter Moon", "waning_crescent": "a waning crescent Moon",
}
_QUADRANTS = ("waxing crescent", "waxing gibbous", "waning gibbous", "waning crescent")
_VERB = {"LONG": "bets on a rise (LONG)", "SHORT": "bets on a fall (SHORT)", "FLAT": "stays out of the market (FLAT)"}
_GROUP_NAMES = {"sun": "the Sun", "moon": "the Moon", "fast": "the fast inner planets (Mercury, Venus, Mars)",
                "slow": "the slow planets (Jupiter, Saturn)"}
_EPS_DEG = 1e-9


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def _deg1(x: float) -> str:
    return f"{float(x) % 360.0:.1f}°"


def _quadrant(x: float) -> str:
    return _QUADRANTS[min(int((float(x) % 360.0) // 90.0), 3)]


def _arc_names(a: float, b: float) -> str:
    """Quadrant name(s) of the arc [a, b): one name when both ends lie in the same quadrant."""
    first, last = _quadrant(a), _quadrant(b - 1e-6)
    return first if first == last else f"{first} to {last}"


def _half_of(arcs: Sequence[tuple[float, float]]) -> str | None:
    if all(a >= -_EPS_DEG and b <= 180.0 + _EPS_DEG for a, b in arcs):
        return "waxes"
    if all(a >= 180.0 - _EPS_DEG and b <= 360.0 + _EPS_DEG for a, b in arcs):
        return "wanes"
    return None


def moon_text(arcs: Sequence[tuple[float, float]]) -> tuple[str, list[str]]:
    """Plain words for the Moon's elongation arcs of a rule (from ``machine._elong_arcs``), and their numbers.

    Arcs that lie in one half of the cycle read "while the Moon wanes, ..."; a wrap-around arc longer than half
    the cycle is read through its complement ("anywhere except ..."); one quadrant name is not repeated.
    """
    arcs = [(float(a), float(b)) for a, b in arcs]
    if not arcs:
        return "the Moon's angle from the Sun is in an empty range", []
    if len(arcs) == 1:
        a, b = arcs[0]
        for (ca, cb), word in (((0.0, 180.0), "waxes"), ((180.0, 360.0), "wanes")):
            if abs(a - ca) <= 0.5 and abs(b - cb) <= 0.5:
                return f"the Moon {word}", []
        if b - a > 180.0:
            c0, c1 = b % 360.0, a % 360.0
            if c1 < c0:
                c1 += 360.0
            nums = [_deg1(c0), _deg1(c1)]
            half = _half_of([(c0, c1)])
            other = {"wanes": "it waxes, or it wanes outside that stretch",
                     "waxes": "it wanes, or it waxes outside that stretch"}.get(half or "", "outside that stretch")
            return (f"the Moon is anywhere except {nums[0]} to {nums[1]} from the Sun ({other})", nums)
    nums = [s for a, b in arcs for s in (_deg1(a), _deg1(b))]
    ranges = " or ".join(f"{_deg1(a)} to {_deg1(b)}" for a, b in arcs)
    names: list[str] = []
    for a, b in arcs:
        nm = _arc_names(a, b)
        if nm not in names:
            names.append(nm)
    half = _half_of(arcs)
    lead = f"the Moon {half}, " if half else "the Moon is "
    return f"{lead}{ranges} from the Sun ({' or '.join(names)})", nums


def horoscope_rule(rule: Mapping[str, Any], *, n_fired: int, n_dev_days: int) -> dict[str, Any]:
    """One readable horoscope rule of a fitted tree (from its exported bounds), with how often it fired."""
    from astral_autopsy import machine

    bounds = {f: (lo, hi) for f, (lo, hi) in rule["bounds"].items()}
    parts: list[str] = []
    nums: list[str] = []
    uses_sun = "sun_sign" in bounds
    for group, text in machine._render_parts(bounds):
        if group == "elongation":
            t, n = moon_text(machine._elong_arcs(bounds))
            parts.append(t)
            nums += n
            continue
        parts.append(text)
        if group in ("days_since_lunar_eclipse", "days_to_lunar_eclipse"):
            lo, hi = bounds[group]
            nums += [f"{x:.1f}" for x in (lo, hi) if x is not None]
        elif group.startswith("asp_"):
            nums.append(_deg_text(sky.DEFAULT_ORB_DEG))
    n_up, n_not = int(rule["n1"]), int(rule["n0"])
    s = int(rule["strength"])
    head = f"When {machine._join(parts)}, the Machine" if parts else "Whatever the sky shows, the Machine"
    text = (f"{head} {_VERB[rule['position']]}, with strength {s} of 3. It held on {n_fired} of "
            f"the {n_dev_days} development days; of its {n_up + n_not} training days, {n_up} went up.")
    return {
        "leaf": int(rule["leaf"]), "position": rule["position"], "strength": s, "strength_max": 3,
        "n_fired": int(n_fired), "n_dev_days": int(n_dev_days), "n_training_days": n_up + n_not, "n_up": n_up,
        "n_not_up": n_not, "sun_sign": bool(uses_sun), "conditions_display": nums, "rule_text": text,
    }


def _cell_name(cell: str) -> str:
    body, place = cell.split(":")
    if body == "moon_phase":
        return _PHASE_CELL[place]
    return f"{_TITLE[body]} in {SIGN_NAMES[sky.SIGNS.index(place)]}"


def _book_sentence(c: Mapping[str, Any], asset: str) -> dict[str, Any]:
    """One doctrine sentence of a strong cell, plain words first, with its own Display strings (B5)."""
    from astral_autopsy import machine

    body, place = c["cell"].split(":")
    verb = "rises" if c["label"] == "benefic" else "bleeds"
    who = _WHO.get(asset, asset)
    mean_d, t_d = fmt_signed_pct(c["mean"]), fmt_num(c["t_stat"], 2)
    if body == "moon_phase":
        head = f"Under {_PHASE_CELL[place]}, {who} {verb}"
    else:
        head = f"When {_TITLE[body]} walks through {SIGN_NAMES[sky.SIGNS.index(place)]}, {who} {verb}"
    text = f"{head}: on those {int(c['n'])} days it moved {mean_d} a day on average (t = {t_d})."
    if body == "sun":
        text += (" The Sun's sign is the calendar: this is the season from "
                 f"{machine.SUN_SIGN_SEASONS[sky.SIGNS.index(place)]}, not an astrological effect.")
    return {"cell": c["cell"], "n": int(c["n"]), "mean_display": mean_d, "t_display": t_d, "sentence_text": text}


def _book_block(book: Mapping[str, Any], asset: str, max_sentences: int, t_strong: float) -> dict[str, Any]:
    cells = book["cells"]
    rows = [{"cell": c["cell"], "n": int(c["n"]),
             "mean_display": fmt_signed_pct(c["mean"]) if c["mean"] is not None else None,
             "label": c["label"], "strong": bool(c["strong"])} for c in cells]
    strong = sorted((c for c in cells if c["strong"]), key=lambda c: -abs(c["t_stat"]))[:max_sentences]
    thr = _deg_text(t_strong)[:-1]
    out = {"book_number": int(book["slot"]) + 1, "n_strong": int(book["n_strong"]), "t_threshold_display": thr,
           "cells": rows, "doctrine": [_book_sentence(c, asset) for c in strong]}
    out["doctrine_empty_text"] = None if strong else (
        f"No cell reaches |t| of at least {thr}: this Book declares no doctrine.")
    return out


def _median_display(x: float) -> str:
    return fmt_int(int(x)) if float(x).is_integer() else fmt_num(x, 1)


def _strong_block(sc: Mapping[str, Any], t_strong: float) -> dict[str, Any]:
    real, k, n = int(sc["real_count"]), int(sc["k"]), int(sc["n_chance"])
    share = Fraction(k + 1, n + 1)
    thr = _deg_text(t_strong)[:-1]
    med = _median_display(sc["chance_median"])
    share_d = fmt_num(float(share), 2)
    tail = (" By this count the real Book is ordinary among Books written on shifted dates." if share >= Fraction(1, 20)
            else " Few Books written on shifted dates reach as many; this comparison is descriptive, not a test.")
    text = (f"The real Book has {real} strong cells (|t| of at least {thr}). Books written the same way on prices "
            f"shifted against the sky have a median of {med}; {k + 1} in {n + 1} reach at least as many, a share of "
            f"{share_d}.{tail}")
    return {"real_count": real, "k_plus_one": k + 1, "n_plus_one": n + 1, "n_chance": n, "median_display": med,
            "share_display": share_d, "t_threshold_display": thr, "comparison_text": text}


def _timeline_block(tl: Mapping[str, Any], n_models: int) -> dict[str, Any]:
    events = []
    for e in tl["events"]:
        name = _cap(_TITLE[e["body"]])
        month = e["month"]
        if e["kind"] == "appears":
            t = f"{name} entered the Machine's rules in {month}, as {e['to']}."
        elif e["kind"] == "disappears":
            t = f"{name} left the Machine's rules in {month}."
        else:
            t = f"{name} went from {e['from']} to {e['to']} in {month}."
        events.append({"month_display": month, "body": e["body"], "from": e["from"], "to": e["to"],
                       "kind": e["kind"], "event_text": t})
    n_ev = len(events)
    gloss = " (benefic: the rules that name it lean LONG; malefic: they lean SHORT)."
    text = (f"Over the {n_models} monthly versions the doctrine changed {n_ev} times: a body entered or left the "
            f"rules, or turned from benefic to malefic or back{gloss}" if n_ev else
            f"Over the {n_models} monthly versions the doctrine never changed{gloss}")
    return {"n_models": n_models, "n_events": n_ev, "events": events, "timeline_text": text}


def _walk_forward_block(wf: Mapping[str, Any], timeline: Mapping[str, Any]) -> dict[str, Any]:
    from astral_autopsy import book as B

    months, counts, eclipse_months = [], {b: 0 for b in B.BOOK_BODIES}, 0
    for mdl in wf["models"]:
        feats = [c["feature"] for r in mdl["rules"] for c in r["conditions"]]
        bodies = [b for b in B.BOOK_BODIES if any(b in B.FEATURE_BODIES[f] for f in feats)]
        ecl = any(f.endswith("lunar_eclipse") for f in feats)
        for b in bodies:
            counts[b] += 1
        eclipse_months += int(ecl)
        pos = [r["position"] for r in mdl["rules"]]
        months.append({"month_display": mdl["model_id"].removeprefix("wf-"), "n_rules": len(pos),
                       "n_long": pos.count("LONG"), "n_short": pos.count("SHORT"), "bodies": bodies,
                       "eclipse": bool(ecl)})
    n = len(months)
    sizes = [m["n_rules"] for m in months]
    lo, hi = min(sizes), max(sizes)
    first, last = months[0]["month_display"], months[-1]["month_display"]
    each = f"Each version had {lo} rules." if lo == hi else f"Each version had {lo} to {hi} rules."
    summary = (f"From {first} to {last} the Machine rewrote its horoscope {n} times, once a month, each time on "
               f"every label known by then. {each}")
    named = [(b, counts[b]) for b in B.BOOK_BODIES if counts[b]]
    parts = [f"{_TITLE[b]} in {c}" for b, c in named] + ([f"the lunar eclipse calendar in {eclipse_months}"]
                                                          if eclipse_months else [])
    bodies_text = f"How many of the {n} versions name each part of the sky: " + ", ".join(parts) + "."
    return {
        "n_models": n, "first_month_display": first, "last_month_display": last, "min_rules": lo, "max_rules": hi,
        "months": months,
        "body_counts": [{"body": b, "n_months": c} for b, c in named],
        "n_eclipse_months": eclipse_months,
        "counts_display": [fmt_int(c) for _, c in named],
        "summary_text": summary, "bodies_text": bodies_text,
        "timeline": _timeline_block(timeline, n),
    }


def _prophecy_block(p: Mapping[str, Any], asset: str) -> dict[str, Any]:
    who = _WHO.get(asset, asset)
    learn_d, apply_d = "2020\u20132021", "2022\u20132023"
    null = p["null"]
    k, n = int(p["k"]), int(p["n_null"])
    S, med = fmt_sharpe(p["sharpe"]), fmt_sharpe(null["median"])
    p_val = fmt_p_value(k, n)
    main = (f"Learned on {learn_d} and applied to {apply_d} (futures, 1x), the Book's votes on {who} score a "
            f"Sharpe of {S}; the middle fake prophecy scores {med}. The chance that a fake does at least as well is "
            f"p = {p_val}.")
    held = bool(p["held"])
    held_text = (f"It held for {who} on {apply_d}: p is below 0.05. That is the development years only; the sealed "
                 "years decide." if held else
                 f"It did not hold: p needed to be below 0.05. So no test-period prophecy is added for {who}; its "
                 f"{apply_d} result is what Chance also produces.")
    L, Sd, F = int(p["n_long_days"]), int(p["n_short_days"]), int(p["n_flat_days"])
    N = L + Sd + F
    labels = [c["label"] for c in p["learn_book"]["cells"]]
    nb, nl = labels.count("benefic"), labels.count("benefic") + labels.count("malefic")
    days_text = (f"It bet on a rise (LONG) on {L} days, on a fall (SHORT) on {Sd} and stayed out (FLAT) on {F} of "
                 f"the {N} days; {nb} of the {nl} cells the {learn_d} Book labelled were benefic.")
    sk = p["sign_keep"]
    kept, flip, sil, lab = int(sk["n_kept"]), int(sk["n_flipped"]), int(sk["n_silent_late"]), int(sk["n_labelled"])
    r = Fraction(kept, lab) if lab else Fraction(0)
    coin = ("about as often as a coin flip would" if Fraction(2, 5) <= r <= Fraction(3, 5)
            else "more often than a coin flip would" if r > Fraction(3, 5) else "less often than a coin flip would")
    keep_text = (f"Of the {lab} cells that the {learn_d} Book labelled, {kept} kept their label in a Book learned on "
                 f"{apply_d} alone, {flip} flipped and {sil} fell silent: they kept it {coin}.")
    groups = p["drivers"]["groups"]
    order = ("sun", "moon", "fast", "slow")
    shares = [fmt_pct(groups[g]["share"], 1) if groups[g]["share"] is not None else None for g in order]
    top = p["drivers"]["largest_group"]
    if any(s is None for s in shares):
        drivers_text = f"The votes of {apply_d} cancel out: no group of cells drives the result."
    else:
        drivers_text = f"Share of the {apply_d} votes: " + ", ".join(
            f"{_GROUP_NAMES[g]} {s}" for g, s in zip(order, shares)) + "."
        drivers_text += {
            "moon": " The Moon's cells drive it most. Neither the slow planets nor the Sun drive it.",
            "fast": " The fast inner planets drive it most. Neither the slow planets nor the Sun drive it.",
            "sun": (" It is driven mostly by the Sun's sign, which is the calendar month: a season, not an "
                    "astrological effect."),
            "slow": (" It is driven mostly by the slow planets, whose cells are date labels: Jupiter and Saturn stay "
                     "in one sign for about one and two and a half years."),
        }.get(top or "", " No single group of cells drives it.")
    n_adm, mins = int(null["n_admissible"]), int(null["min_shift_days"])
    maxs = N - mins
    planned = report.N_NULL
    if null["method"] == "circular_shift_exhaustive" and n_adm == maxs - mins + 1:
        null_text = (f"Chance here has {n} fake prophecies, not {planned}: a series of {N} days admits only {n_adm} "
                     f"circular shifts of {mins} to {maxs} days, and each is used once, so the smallest possible p is "
                     f"1/{n + 1}.")
    elif null["method"] == "circular_shift_exhaustive":
        null_text = (f"Chance here has {n} fake prophecies, not {planned}: a series of {N} days admits only {n_adm} "
                     f"circular shifts of at least {mins} days that are not too similar to it, and each is used "
                     f"once, so the smallest possible p is 1/{n + 1}.")
    else:
        null_text = f"Chance here has {n} fake prophecies: the same votes on shifted calendars."
    return {
        "family_text": "A separate pre-registered test, one per coin, never part of the twelve-test Holm family.",
        "learn_display": learn_d, "apply_display": apply_d, "mode": "futures", "leverage": "1",
        "sharpe_display": S, "median_display": med, "p_display": fmt_p(k, n), "p_value_display": p_val,
        "k": k, "n_null": n, "n_plus_one": n + 1, "n_planned": planned, "n_admissible": n_adm,
        "min_shift": mins, "max_shift": maxs, "method": null["method"], "held": held,
        "n_long_days": L, "n_short_days": Sd, "n_flat_days": F, "n_apply_days": N, "n_benefic_learn": nb,
        "n_labelled_learn": nl, "n_kept": kept, "n_flipped": flip, "n_silent_late": sil, "n_labelled": lab,
        "shares_display": [s for s in shares if s is not None], "largest_group": top,
        "prophecy_text": main, "held_text": held_text, "days_text": days_text, "keep_text": keep_text,
        "drivers_text": drivers_text, "null_text": null_text,
    }


def _in_sample_block(inputs: BuildInputs, asset: str, res: engine.EngineResult) -> dict[str, Any]:
    cfg = inputs.config
    mult = _equity_multiples(res, inputs.stake)
    eq = [q(x, 4) for x in mult]
    codes = report.position_codes(inputs.machine.in_sample_positions[asset], "futures")
    met = report.run_metrics(res, codes)
    who = _WHO.get(asset, asset)
    final, tr, S = fmt_multiple(mult[-1]), fmt_signed_pct(met["total_return"]), fmt_sharpe(met["sharpe"])
    wf = fmt_sharpe(inputs.verdict(MACHINE_RULE_ID, asset, "futures").dev["sharpe"])
    rises = (f"For {who} the in-sample curve rises: this is what fitting the same days produces, not a forecast."
             if met["total_return"] > 0 else
             f"For {who} the in-sample curve does not rise, even on the days the tree learned from.")
    ext = _extent(eq)
    return {
        "sample": "in_sample", "label": "in_sample", "mode": "futures", "leverage": "1",
        "start_day": cfg.period_start, "n_days": cfg.n_days, "equity": eq, "extent": ext,
        "extent_display": [fmt_multiple(ext[0]), fmt_multiple(ext[1])],
        "final_equity_display": final, "total_return_display": tr, "sharpe_display": S,
        "walk_forward_sharpe_display": wf,
        "caption_text": "In-sample: fitted and scored on the same days. It is not a test and never feeds a verdict.",
        "note_text": (f"Fitted on every development day with a known label and scored on those same days, the final "
                      f"tree ends at {final} ({tr}) with a Sharpe of {S}. {rises} Walk-forward, where each day is "
                      f"decided by a tree that never saw it, the Machine scores {wf} (futures, 1x)."),
    }


def _act3_payload(inputs: BuildInputs, in_sample_runs: Mapping[str, engine.EngineResult]) -> dict[str, Any]:
    """``machine/act3.json``: the Machine's new astrology (pre-registration B, C; machine Req 9, 13)."""
    from astral_autopsy import book as B
    from astral_autopsy import machine

    cfg = inputs.config
    pl = inputs.machine.payload
    T = cfg.n_days
    assets: dict[str, Any] = {}
    reveal: dict[str, Any] = {}
    first_month = machine.FIRST_MODEL_MONTH
    for a in cfg.assets:
        m = pl["machine"][a]
        ins = m["in_sample"]
        leaf = np.asarray(ins["leaf"], dtype=np.int64)
        model = ins["model"]
        rules_ = [horoscope_rule(r, n_fired=int(np.count_nonzero(leaf == int(r["leaf"]))), n_dev_days=T)
                  for r in model["rules"]]
        n_rows = int(model["n_train"])
        bk = pl["book"][a]
        trio = bk["trio"]
        books = [_book_block(b, a, B.MAX_DOCTRINE_SENTENCES, B.STRONG_ABS_T) for b in trio["books"]]
        slot = int(trio["reveal"]["real_slot"])
        offs = [int(x) for x in trio["reveal"]["chance_offsets"]]
        reveal[a] = {
            "real_book_number": slot + 1, "chance_offsets_display": [fmt_int(x) for x in offs],
            "reveal_text": (f"Book {slot + 1} is the real one. The other two were written the same way on prices "
                            "shifted against the sky by " + " and ".join(fmt_int(x) for x in offs) + " days."),
        }
        assets[a] = {
            "asset_name": ASSET_NAMES.get(a, a),
            "horoscope": {
                "model_id": model["model_id"], "n_rows": n_rows, "n_rules": len(rules_),
                "intro_text": (f"The tree fitted on all {n_rows} development days with a known label writes "
                               f"{len(rules_)} rules. They are in-sample, descriptive and untested."),
                "rules": rules_,
            },
            "in_sample": _in_sample_block(inputs, a, in_sample_runs[a]),
            "walk_forward": _walk_forward_block(m["walk_forward"], bk["timeline"]),
            "book": {"books": books, "strong_cells": _strong_block(bk["strong_cells"], B.STRONG_ABS_T)},
            "prophecy": _prophecy_block(pl["prophecy"][a], a),
        }
    return {
        "label_text": ("In-sample and descriptive unless a line says it was tested. The Machine's walk-forward tests "
                       "are in its run, Chance and certificate files."),
        "search_text": ("Any search through enough combinations of sky and price finds an astrology. The Chance "
                        "Books and the 2022\u20132023 check show whether this one is more than that."),
        "check_display": "2022\u20132023",
        "model_text": (f"The Machine is a decision tree three levels deep that sees only the sky: {len(machine.FEATURE_NAMES)} "
                       "sky features at each day's close, such as the Moon's angle from the Sun, the signs of the Sun "
                       "and the Moon, which planets are retrograde, the aspects of three planet pairs and the days to "
                       f"and from a lunar eclipse. It is retrained once a month from {first_month} on every label "
                       "known by then, and it stays FLAT through its warm-up year 2020."),
        "n_features": len(machine.FEATURE_NAMES), "first_month_display": first_month,
        "moon_angle_text": ("The Moon's angle from the Sun (its elongation) is 0° at new Moon, 90° at first quarter, "
                            "180° at full Moon and 270° at last quarter: from 0° to 180° the Moon waxes, from 180° to "
                            "360° it wanes."),
        "moon_angle_display": ["0°", "90°", "180°", "270°", "360°"],
        "sun_sign_text": ("A rule on the Sun's sign is a rule on the calendar: the Sun enters each sign on nearly the "
                          "same date every year, so it names a season, not an astrological effect."),
        "probability_text": ("A rule's strength comes from the class-balanced share of up days among its training "
                             "days, not from a calibrated probability: strength 1 below 55%, 2 from 55% to 60%, 3 "
                             "from 60%."),
        "probability_display": ["1", "2", "3", "55%", "60%"],
        "books_text": ("Each coin has three Books, in a fixed order: one written on the real prices and two written "
                       "the same way on prices shifted against the sky. Which one is real is stored apart and shown "
                       "only on request."),
        "assets": assets,
        "book_reveal": reveal,
        "test": dict(SEALED),
    }


# =============================================================================== act 6: the Vigil before go-live
# (vigil Req 13.6, 14.3-14.4 and 16.7; app R29). Until the owner starts the Vigil, the export writes two files into
# web/data/live/: an index that says "not started" and the pre-live detection limits. Both come from the
# development period only (the report's sigma and the rules' own positions); no live day and no test-period value
# exists. After go-live the Vigil's live-update owns web/data/live/ and this export stops writing it (app design,
# "Act 6"); the hand-over is an owner step, not automated here.

SCHEMA_LIVE_INDEX = "astral-autopsy/live-index"
SCHEMA_LIVE_DETECTION = "astral-autopsy/live-detection"
LIVE_INDEX_PATH = "live/index.json"
LIVE_DETECTION_PATH = "live/detection.json"
# The Claimed effects pinned in vigil Requirement 14.4 (docs/astrologer-sources.md, the generous reading).
VIGIL_CLAIMS: Mapping[str, tuple[str, str]] = {
    "lunar-new-long-full-short": ("0.05", "upper end of the 3\u20135% a year of Yuan, Zheng and Zhu (2006), "
                                          "docs/astrologer-sources.md"),
    "mercury-retrograde-short": ("0.0333", "3.33% a year, \"Long Live Hermes\" via AAII, docs/astrologer-sources.md"),
}
# Plain words for "days in the rule's window", per rule with a claim (labels of the detection chart).
VIGIL_WINDOW_WORDS: Mapping[str, str] = {
    "lunar-new-long-full-short": "of trading every day (this rule is always in the market)",
    "mercury-retrograde-short": "of Mercury retrogrades",
}
VIGIL_FEW_WEEKS_DAYS = 28
VIGIL_NOT_STARTED_TEXT = "The Vigil has not begun. It begins after the sealed years are opened."
VIGIL_FEW_WEEKS_TEXT = "A few weeks of new days prove nothing about an effect as small as the studies claim."


def _half_up_int(x: Fraction) -> int:
    return int(math.floor(x + Fraction(1, 2)))


def _int_display(n: int) -> str:
    return f"{int(n):,}"


def _live_detection_payload(inputs: BuildInputs) -> dict[str, Any]:
    """``live/detection.json`` before go-live: days needed per rule and asset (vigil Req 14.3-14.4, E7).

    Uses the Vigil's own pure functions (``vigil.days_needed``, ``vigil.claim_per_day``, ``vigil.mde``,
    ``vigil.active_share``) on development-period inputs only: sigma is each asset's development-period
    ``sigma_asset`` from the report (close-to-close simple returns, ddof 1), and the active share is the rule's
    share of non-FLAT decision days over 2020-2023, from its own positions (the sky only).
    """
    from astral_autopsy import vigil

    cfg = inputs.config
    dev_days = pd.date_range(cfg.start, periods=cfg.n_days, freq="D")
    sigma = {a: float(inputs.verdict(inputs.rule_set.rules[0].id, a, "futures").detection.sigma_asset)
             for a in cfg.assets}
    for r in inputs.rule_set.rules:  # one sigma per asset: every Test of an asset reports the same value
        for a in cfg.assets:
            if float(inputs.verdict(r.id, a, "futures").detection.sigma_asset) != sigma[a]:
                raise ValueError(f"sigma_asset of {r.id} on {a} differs from the asset's")
    rules_out, bars = [], []
    for r in inputs.rule_set.rules:
        shares = {}
        for a in cfg.assets:
            frame = inputs.positions[(r.id, a)]
            if len(frame) != len(dev_days):
                raise ValueError(f"positions of {r.id} on {a} do not cover the development period")
            shares[a] = vigil.active_share(lambda days, f=frame: {r.id: f}, dev_days)[r.id]
        if len(set(shares.values())) != 1:
            raise ValueError(f"the active share of {r.id} differs between assets; the rule should depend on the sky only")
        share = shares[cfg.assets[0]]
        claim = VIGIL_CLAIMS.get(r.id)
        item: dict[str, Any] = {"rule_id": r.id, "rule_name": rule_name(r.id),
                                "active_share": q(float(share), 4), "active_share_display": fmt_pct(float(share), 1)}
        if claim is None:
            item.update(claim=None, assets=None, text=vigil.NO_CLAIM_TEXT)
            rules_out.append(item)
            continue
        annual, source = claim
        per_day = vigil.claim_per_day(annual)
        item["claim"] = {"annual": float(annual), "annual_display": fmt_pct(float(annual), 2) + " a year",
                         "per_day": q(float(per_day), 8), "per_day_display": fmt_pct(float(per_day), 4) + " a day",
                         "source_text": source}
        per_asset = {}
        for a in cfg.assets:
            n_star = vigil.days_needed(sigma[a], annual)
            ya = Fraction(n_star, 365)
            yc = ya / share if share > 0 else None
            ya_d = _int_display(_half_up_int(ya))
            yc_d = None if yc is None else _int_display(_half_up_int(yc))
            words = VIGIL_WINDOW_WORDS.get(r.id, "in the rule's window")
            label = f"{_int_display(n_star)} days: about {ya_d} years {words}"
            if yc is not None and share != 1:
                label += f", about {yc_d} calendar years"
            per_asset[a] = {
                "n_star": int(n_star), "n_star_display": _int_display(n_star),
                "years_active": q(float(ya), 2), "years_active_display": ya_d,
                "years_calendar": None if yc is None else q(float(yc), 2), "years_calendar_display": yc_d,
                "label_text": label,
                "text": vigil.text_days_needed(r.id, float(annual), n_star, ya, yc if yc is not None else ya),
            }
            bars.append({"rule_id": r.id, "asset": a, "n_star": int(n_star)})
        item["assets"] = per_asset
        item["text"] = None
        rules_out.append(item)
    few = {}
    for a in cfg.assets:
        m = vigil.mde(VIGIL_FEW_WEEKS_DAYS, sigma[a])
        few[a] = {"n": VIGIL_FEW_WEEKS_DAYS, "mde": q(m, 6), "mde_display": fmt_pct(m, 2) + " a day",
                  "text": (f"After {VIGIL_FEW_WEEKS_DAYS} days with an open position, the smallest edge this kind of "
                           f"test could see on {ASSET_NAMES.get(a, a)} is about {fmt_pct(m, 2)} a day.")}
    top = max(b["n_star"] for b in bars) if bars else 10
    k_max = max(2, math.ceil(math.log10(top)))
    ticks = [10 ** k for k in range(1, k_max + 1)]
    return {
        "status": "not_started",
        "power_z": vigil.POWER_Z, "trading_days_per_year": vigil.TRADING_DAYS_PER_YEAR,
        "sigma": {a: {"value": q(sigma[a], 6), "display": fmt_pct(sigma[a], 2) + " a day",
                      "source_text": "development period 2020\u20132023, close-to-close daily returns (the report's sigma_asset)"}
                  for a in cfg.assets},
        "formula_text": ("Days needed = (2.8 \u00d7 the coin's daily spread / the claimed daily edge)\u00b2, counted "
                         "in days the rule holds a position; 2.8 is the report's power factor, about an 80% chance "
                         "to see an edge of that size. The claimed edge is the study's yearly figure divided by 252 "
                         "trading days and read generously, as the rule's own edge, so these are lower bounds."),
        "few_weeks_text": VIGIL_FEW_WEEKS_TEXT,
        "few_weeks": few,
        "axis": {"scale": "log10", "min": 10, "max": 10 ** k_max, "ticks": ticks,
                 "ticks_display": [_int_display(t) for t in ticks], "label_text": "days needed (log scale)",
                 "markers": [{"n": VIGIL_FEW_WEEKS_DAYS, "label_text": "four weeks"},
                             {"n": 365, "label_text": "one year"}]},
        "rules": rules_out,
        "machine_text": "The Machine has no published effect size either; the Vigil can only report its detection limit.",
        "disclaimer": {"full": list(DISCLAIMER_FULL), "short": DISCLAIMER_SHORT},
    }


def _live_index_payload(detection_bytes: bytes) -> dict[str, Any]:
    """``live/index.json`` before go-live (vigil Req 16.7): the status, a plain sentence, the detection file."""
    return {
        "status": "not_started",
        "text": VIGIL_NOT_STARTED_TEXT,
        "players_text": ("Three players: the Astrologer's five rules, the Machine, and Chance. Chance gets one twin "
                         "per player: the twin is in the market on exactly the same days, and a public coin picks "
                         "its direction each time a window opens."),
        "files": [{"path": LIVE_DETECTION_PATH.removeprefix("live/"), "sha256": sha256_hex(detection_bytes),
                   "size": len(detection_bytes)}],
        "disclaimer": {"full": list(DISCLAIMER_FULL), "short": DISCLAIMER_SHORT},
    }


# =============================================================================== the final file (design R30)
# After the single final evaluation (``python -m astral_autopsy final``, docs/FINAL-RUN.md) the export fills the
# ``test`` blocks of the run, Chance and certificate files from ``results/final-<date>.json``. It loads no market
# data for that: every number comes from the final file, which ``results/final-record.json`` names with its
# sha256. Without a record every ``test`` block stays exactly {"status": "sealed"} and the build is unchanged.

FINAL_RECORD_PATH = "results/final-record.json"
FINAL_RECORD_SCHEMA = "astral-autopsy/final-record"
FINAL_SCHEMA = "astral-autopsy/final"
OPENED = "evaluated"  # the Site's contract name (web/src/data/types.ts, EvaluatedBlock)
# Budget allowance per file in the opened state (raw KB, gzip KB), added to the sealed Budget. Provisional: set
# before any final file exists, from the size of the test-period arrays (1035 daily values per leverage, the
# Chance values and cloud); to be reset from the first real opened export, measured size plus 25 %.
OPENED_BUDGET_EXTRA: tuple[tuple[str, int, int], ...] = (
    (r"runs/astrologer/[^/]+/[^/]+\.json", 80, 30),
    (r"runs/machine/[^/]+\.json", 80, 30),
    (r"chance/astrologer/[^/]+/[^/]+\.json", 90, 40),
    (r"chance/machine/[^/]+\.json", 90, 40),
    (r"verdicts\.json", 40, 10),
    (r"manifest\.json", 2, 1),
)


@dataclass(frozen=True)
class FinalInputs:
    """The final file and its record, read and hash-checked by :func:`load_final`."""

    doc: Mapping[str, Any]
    path: str
    sha256: str
    record_sha256: str
    date: str


def load_final(repo_root: Path | None = None) -> FinalInputs | None:
    """``None`` when there is no Final evaluation record; else the final file, after every hash check.

    Checks (ExportError 4 on any failure, before anything is built or written): the record parses and has the
    record schema; it names a ``results/final-*.json`` file whose sha256 equals the record's; the final file has
    the final schema, and the rules, development report and machine-dev files it names have the recorded sha256.
    """
    root = REPO_ROOT if repo_root is None else Path(repo_root)
    rec_path = root / FINAL_RECORD_PATH
    if not rec_path.exists():
        return None
    try:
        rec_bytes = rec_path.read_bytes()
        rec = json.loads(rec_bytes.decode("utf-8"))
        if not isinstance(rec, dict) or rec.get("schema") != FINAL_RECORD_SCHEMA:
            raise ValueError(f"{FINAL_RECORD_PATH} does not have the schema {FINAL_RECORD_SCHEMA}")
        rel = rec.get("path")
        if not (isinstance(rel, str) and re.fullmatch(r"results/final-\d{4}-\d{2}-\d{2}\.json", rel)):
            raise ValueError(f"{FINAL_RECORD_PATH} names no results/final-<date>.json file")
        data = (root / rel).read_bytes()
        if sha256_hex(data) != rec.get("sha256"):
            raise ValueError(f"{rel} does not have the sha256 written in {FINAL_RECORD_PATH}")
        doc = json.loads(data.decode("utf-8"))
        meta = doc.get("meta", {}) if isinstance(doc, dict) else {}
        if meta.get("schema") != FINAL_SCHEMA or not isinstance(doc.get("tests"), list):
            raise ValueError(f"{rel} is not a final file ({FINAL_SCHEMA})")
        for k in ("rules", "dev_report", "machine_dev"):
            ref = rec.get(k) or {}
            if meta.get(k) != ref or sha256_hex((root / ref["path"]).read_bytes()) != ref["sha256"]:
                raise ValueError(f"the {k} file named by {FINAL_RECORD_PATH} does not have its recorded sha256")
    except (OSError, ValueError, KeyError, TypeError, UnicodeDecodeError) as exc:
        raise ExportError(4, f"the final evaluation record does not check out: {exc}") from exc
    return FinalInputs(doc=doc, path=rel, sha256=rec["sha256"], record_sha256=sha256_hex(rec_bytes),
                       date=str(rec.get("date")))


def _final_manifest_block(fin: FinalInputs) -> dict[str, Any]:
    return {"status": OPENED, "path": fin.path, "sha256": fin.sha256, "record_path": FINAL_RECORD_PATH,
            "record_sha256": fin.record_sha256, "date": fin.date,
            "label_text": ("The test period was opened once, by the single final evaluation. Every test-period "
                           "number on this site comes from that file; nothing was tuned after it.")}


def _test_years(cfg: BuildConfig) -> str:
    return _years_label(_parse_day(cfg.test_start), _parse_day(cfg.test_end_exclusive))


def _final_liq(liq: Mapping[str, Any] | None, L: str) -> dict[str, Any] | None:
    if liq is None:
        return None
    price = fmt_price(float(liq["price"]))
    return {"day": liq["day"], "price_display": price, "gapped": bool(liq["gapped"]), "position": liq["position"],
            "text": _liquidation_text(liq["day"], int(L), liq["position"], price, bool(liq["gapped"]))}


def _final_run_block(t: Mapping[str, Any], cfg: BuildConfig, stake: float) -> dict[str, Any]:
    test = t["test"]
    series = {"1": (test["equity"], test["metrics"], test.get("liquidation"))}
    if t["mode"] == "futures":
        for L, v in sorted((test.get("leverage_views") or {}).items()):
            series[str(L)] = (v["equity"], v["metrics"], v.get("liquidation"))
    years = _test_years(cfg)
    name = oracle_rule_name(t["oracle"], t["rule_id"])
    an = ASSET_NAMES.get(t["asset"], t["asset"])
    n = len(test["equity"])
    equity, extent, extent_display, liquidation, summary = {}, {}, {}, {}, {}
    for L, (eq_raw, met, liq) in series.items():
        if len(eq_raw) != n:
            raise ExportError(6, f"{t['test_key']}: the {L}x test-period curve has another length")
        mult = np.asarray(eq_raw, dtype=np.float64) / stake
        eq = [q(x, 4) for x in mult]
        equity[L], extent[L] = eq, _extent(eq)
        extent_display[L] = [fmt_multiple(extent[L][0]), fmt_multiple(extent[L][1])]
        liquidation[L] = _final_liq(liq, L)
        final_d = fmt_multiple(mult[-1])
        s: dict[str, Any] = {
            "sharpe_display": fmt_sharpe(met["sharpe"]), "total_return_display": fmt_signed_pct(met["total_return"]),
            "max_drawdown_display": fmt_pct(met["max_drawdown"]), "final_equity_display": final_d,
            "trade_count": int(met["trade_count"]), "min_display": extent_display[L][0],
            "max_display": extent_display[L][1], "liquidation_day": liq["day"] if liq else None,
            "descriptive": L != "1",
        }
        text = _render("run_summary", L=L, final=final_d, tr=s["total_return_display"], S=s["sharpe_display"],
                       mdd=s["max_drawdown_display"], trades=fmt_int(s["trade_count"]))
        alt = _render("run_alt", rule=name, asset_name=an, mode=t["mode"], L=L, years=years, final=final_d,
                      min=s["min_display"], max=s["max_display"])
        if liq:
            text += _render("run_summary_liquidated", day=liq["day"])
            alt += _render("run_alt_liquidated", day=liq["day"])
        if L != "1":
            text += _render("run_summary_leverage")
        s["text"], s["alt_text"] = text, alt
        summary[L] = s
    out = {
        "status": OPENED, "period": "test", "sample": "test", "start_day": cfg.test_start, "n_days": n,
        "leverages": list(series), "equity": equity, "extent": extent, "extent_display": extent_display,
        "liquidation": liquidation, "summary": summary, "untestable": bool(test["untestable"]),
        "label_text": (
            (f"Test period {years}, evaluated once. The Machine kept its pre-registered procedure: each month it "
             "retrained only on days already past, with no tuning.")
            if t["oracle"] == "machine" else
            (f"Test period {years}, evaluated once and never seen before the rule was fixed; the rule trades its "
             "positions written down before testing, unchanged.")),
        "leverage_text": ("The 2x and 3x views show risk only: they are descriptive, have no Chance and never "
                          "enter a verdict, which uses 1x.") if len(series) > 1 else None,
    }
    return out


def _who(oracle: str) -> str:
    return "machine" if oracle == "machine" else "astrologer"


def _above(sharpe: float, median: float | None) -> bool | None:
    return None if median is None else bool(float(sharpe) > float(median))


def _final_chance_block(t: Mapping[str, Any], cfg: BuildConfig, stake: float) -> dict[str, Any]:
    test = t["test"]
    null = test["null"]
    n_null = int(null["n_null"])
    median = test["null_median"]
    S = fmt_sharpe(test["sharpe"])
    years = _test_years(cfg)
    who = _who(t["oracle"])
    an = ASSET_NAMES.get(t["asset"], t["asset"])
    out: dict[str, Any] = {"status": OPENED, "period": "test", "method": null["method"], "n_null": n_null,
                           "untestable": bool(test["untestable"]) or median is None, "real_sharpe_display": S}
    if out["untestable"]:
        out.update(sharpes=[], histogram=None, median_display=None, above_median=None, cloud=None,
                   method_text=(f"On {years} the rule holds the same position on every day in this mode, so every "
                                "shifted calendar is identical to it and Chance cannot be measured."),
                   rank_text=f"Its Sharpe ratio on {years} is {S}; there is no middle fake {who} to compare with.")
        return out
    med = fmt_sharpe(median)
    sh = [q(s, 3) for s in null["sharpes"]]
    above = _above(test["sharpe"], median)
    if t["oracle"] == "machine":
        mt = (f"Chance on {years} is the same Machine retrained {fmt_int(n_null)} times, its labels rotated out of "
              "line with the sky, continued through the test period with the same prices and costs.")
    else:
        mt = (f"Chance on {years} is the same rule on {fmt_int(n_null)} shifted calendars of the test period "
              "(every admissible shift), run through the same prices and costs.")
    rank = (f"Its Sharpe ratio on {years} is {S}; the middle fake {who} scores {med}. It is "
            + ("above the middle." if above else "not above the middle."))
    c = test["cloud"]
    E = np.asarray(test["equity"], dtype=np.float64) / stake
    di = [int(i) for i in c["day_index"]]
    curves = [[milli(float(x) / stake) for x in row] for row in c["curves"]]
    oracle = [milli(float(E[d])) for d in di]
    allpos = [x for row in curves for x in row] + oracle
    final_d = fmt_multiple(E[-1])
    cloud = {"sample": "test", "n_curves": int(c["n_curves"]), "of": n_null, "step_days": int(c["step_days"]),
             "day_index": di, "curves_milli": curves, "oracle_milli": oracle, "buy_and_hold_milli": None,
             "extent_milli": [int(v) for v in _extent(allpos)], "oracle_final_display": final_d}
    cloud["alt_text"] = (f"{fmt_int(cloud['n_curves'])} of {fmt_int(n_null)} fake-{who} equity curves on {an} "
                         f"({t['mode']}, 1x), {years}, one point per {fmt_int(cloud['step_days'])} days, log scale. "
                         f"The oracle's own curve ends at {final_d}.")
    out.update(sharpes=sh, histogram=histogram(sh, q(test["sharpe"], 3), cfg.histogram_bins), median_display=med,
               above_median=above, cloud=cloud, method_text=mt, rank_text=rank)
    return out


def final_certificate_texts(*, status: str, alive: bool | None, oracle: str, rule: str, asset: str, mode: str,
                            S: str, med: str | None, cfg: BuildConfig = DEFAULT_BUILD_CONFIG) -> dict[str, str]:
    """Test-period words of a certificate, generated from the numbers and the development status only."""
    an = ASSET_NAMES.get(asset, asset)
    years = _test_years(cfg)
    who = _who(oracle)
    there = (f"its Sharpe ratio is {S}; the middle fake {who} scores {med}." if med is not None else
             f"its Sharpe ratio is {S}; Chance cannot be measured for it there.")
    if status == "dev_fail":
        return {
            "heading_text": _render("heading_dev_fail", rule=rule, asset_name=an, mode=mode),
            "cause_text": "chance",
            "verdict_text": (f"Cause of death: chance. It failed the development stage, so the unseen years {years} "
                             f"cannot revive it. On those years {there}"),
            "short_text": f"Cause of death: chance. On {years} {there}",
        }
    if status == "dev_pass" and alive:
        return {
            "heading_text": f"Certificate of survival: {rule}, {an}, {mode}, 1x",
            "cause_text": "alive, so far",
            "verdict_text": (f"Alive, so far. It passed the development stage, and on the unseen years {years} its "
                             f"Sharpe ratio of {S} is above the middle fake {who}'s {med}. Both conditions written "
                             "down before testing hold. That does not show a cause, and it says nothing about the "
                             "years to come."),
            "short_text": f"Alive, so far. On {years} its Sharpe ratio of {S} is above the middle fake's {med}.",
        }
    if status == "dev_pass":
        why = (f"its Sharpe ratio of {S} is not above the middle fake {who}'s {med}." if med is not None else
               f"Chance cannot be measured there, so its Sharpe ratio of {S} cannot be above it.")
        return {
            "heading_text": _render("heading_dev_fail", rule=rule, asset_name=an, mode=mode),
            "cause_text": "chance",
            "verdict_text": (f"Cause of death: chance. It passed the development stage, but on the unseen years "
                             f"{years} {why}"),
            "short_text": f"Cause of death: chance. On {years} {why}",
        }
    if status == "descriptive":
        return {
            "heading_text": _render("heading_descriptive", rule=rule, asset_name=an, mode=mode),
            "cause_text": "not on the list written down before testing; no verdict",
            "verdict_text": f"Not in the pre-registered family, so it receives no verdict. On the unseen years {years} {there}",
            "short_text": f"No verdict. On {years} {there}",
        }
    raise ValueError(f"unknown status {status!r}")


def _final_cert_block(t: Mapping[str, Any], cert: Mapping[str, Any], cfg: BuildConfig) -> dict[str, Any]:
    test = t["test"]
    median = test["null_median"]
    S = fmt_sharpe(test["sharpe"])
    med = fmt_sharpe(median) if median is not None else None
    in_family = bool(t["in_family"])
    if in_family != bool(cert["in_family"]):
        raise ExportError(6, f"{cert['test_key']}: the final file and the certificate disagree on the family")
    if in_family:
        if t["status"] != cert["status"] or t["dev_pass"] is not (cert["status"] == "dev_pass"):
            raise ExportError(6, f"{cert['test_key']}: the final file's development status is not the certificate's")
        want = False if median is None else report.alive(t["dev_pass"], test["sharpe"], median)
        if t["alive"] is not want:
            raise ExportError(6, f"{cert['test_key']}: the final file's alive does not follow from its numbers")
        status, alive = cert["status"], bool(t["alive"])
    else:
        if t["status"] != "descriptive" or t["alive"] is not None:
            raise ExportError(6, f"{cert['test_key']}: a descriptive test carries a verdict in the final file")
        status, alive = "descriptive", None
    texts = final_certificate_texts(status=status, alive=alive, oracle=t["oracle"], rule=cert["rule_name"],
                                    asset=t["asset"], mode=t["mode"], S=S, med=med, cfg=cfg)
    return {"status": OPENED, "test_key": t["test_key"], "period": "test", "sharpe_display": S,
            "sharpe_value": q(float(test["sharpe"]), 3),
            "chance_median_display": med, "chance_median_value": None if median is None else q(float(median), 3),
            "above_median": _above(test["sharpe"], median), "alive": alive,
            "dev_status": status, "n_null": int(test["null"]["n_null"]), **texts}


def _and_list(items: Sequence[str]) -> str:
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def final_family_summary(certs: Sequence[Mapping[str, Any]], cfg: BuildConfig = DEFAULT_BUILD_CONFIG
                         ) -> dict[str, Any]:
    """The act-5 verdict line and the descriptive above-median note (R30), from the filled certificates only.

    Counts and words follow from each certificate's test block (``alive``, ``dev_status``, ``above_median``);
    nothing is decided here that the certificates do not already say.
    """
    fam = [c for c in certs if c["in_family"] and isinstance(c.get("test"), Mapping)
           and c["test"].get("status") == OPENED]
    n = len(fam)
    n_alive = sum(1 for c in fam if c["test"].get("alive") is True)
    n_pass = sum(1 for c in fam if c["test"].get("dev_status") == "dev_pass")
    years = _test_years(cfg)
    N = fmt_int(n)
    if n_alive == 0 and n_pass == 0:
        verdict = (f"All {N} are dead. Cause: chance. None passed the first stage, so the test years could not "
                   "save them.")
    elif n_alive == 0:
        verdict = (f"All {N} are dead. Cause: chance. {fmt_int(n_pass)} passed the first stage, but none scored "
                   f"above the middle fake on {years}.")
    else:
        verdict = (f"{fmt_int(n_alive)} of {N} alive, so far; {fmt_int(n - n_alive)} dead, cause: chance. "
                   "Alive says nothing about the years to come.")
    above = [c for c in fam if c["test"].get("above_median") is True]
    above_fail = [c for c in above if c["test"].get("dev_status") != "dev_pass"]
    rows = [{"test_key": c["test_key"], "rule_name": c["rule_name"], "asset": c["asset"], "mode": c["mode"],
             "dev_status": c["test"].get("dev_status"), "sharpe_display": c["test"]["sharpe_display"],
             "chance_median_display": c["test"]["chance_median_display"]} for c in above]
    if above:
        named = _and_list([f"{c['rule_name']} on {ASSET_NAMES.get(c['asset'], c['asset'])} (its score "
                           f"{c['test']['sharpe_display']}, the middle fake {c['test']['chance_median_display']})"
                           for c in above])
        note = (f"On {years}, {fmt_int(len(above))} of {N} test-period scores land "
                f"above the middle fake's: {named}. By the rule written down before testing, the test years have "
                "no p-value, no Holm correction and no detection limit; they only ask whether a test that already "
                "passed the first stage stays above the middle fake.")
        if above_fail:
            note += (f" {'This test' if len(above_fail) == 1 else 'These tests'} did not pass the first stage, so "
                     "landing above the middle is description, not evidence, and changes no verdict.")
    else:
        note = (f"On {years}, none of the {N} test-period scores lands above the middle fake's. This is "
                "description only: the test years have no p-value, no Holm correction and no detection limit.")
    return {"n_tests": n, "n_alive": n_alive, "n_dev_pass": n_pass, "n_above_median": len(above),
            "above_median": rows, "verdict_text": verdict, "above_text": note,
            "intro_text": "The test years were opened once, and the verdict is in."}


def fill_test_blocks(docs: dict[str, tuple[str, dict]], inputs: BuildInputs) -> None:
    """Fill the ``test`` blocks of runs, Chance and certificates from the final file (in place; no I/O)."""
    fin = inputs.final
    assert fin is not None
    cfg, stake = inputs.config, inputs.stake
    by_dev_key: dict[str, Mapping[str, Any]] = {}
    for t in fin.doc["tests"]:
        if t["test_key"] != t["dev_test_key"].replace("|dev|", "|test|") or t["dev_test_key"] in by_dev_key:
            raise ExportError(6, f"the final file's test {t.get('test_key')!r} is malformed or repeated")
        by_dev_key[t["dev_test_key"]] = t

    def find(oracle: str, rule_id: str, asset: str, mode: str) -> Mapping[str, Any]:
        key = report.test_key(oracle, rule_id, asset, mode, 1, "dev", "direction")
        if key not in by_dev_key:
            raise ExportError(6, f"the final file has no test for {key}")
        return by_dev_key[key]

    for path, (schema, doc) in docs.items():
        if schema not in (SCHEMA_RUN, SCHEMA_CHANCE):
            continue
        rule_id, asset, mode = _parse_run_path(path)
        oracle = "machine" if rule_id == MACHINE_RULE_ID else "astrologer"
        t = find(oracle, rule_id, asset, mode)
        doc["test"] = _final_run_block(t, cfg, stake) if schema == SCHEMA_RUN else _final_chance_block(t, cfg, stake)
    _, vdoc = docs["verdicts.json"]
    for c in vdoc["certificates"]:
        t = by_dev_key.get(c["test_key"])
        if t is None:
            raise ExportError(6, f"the final file has no test for {c['test_key']}")
        c["test"] = _final_cert_block(t, c, cfg)
        c["alive"] = c["test"]["alive"]
    vdoc["family"]["final"] = final_family_summary(vdoc["certificates"], cfg)
    # the line-up's shared axis also covers the test-period scores and Chance medians (R30)
    vdoc["lineup_axis"] = lineup_axis([c for c in vdoc["certificates"] if c["in_family"]])


# =============================================================================== manifest and assembly


def config_sha256(cfg: BuildConfig) -> str:
    return sha256_hex(canonical_json(dataclasses.asdict(cfg)))


def market_inputs_sha256(market_files: Sequence[tuple[str, str]]) -> str:
    return sha256_hex(canonical_json([[p, h] for p, h in market_files]))


def build_id(inputs: BuildInputs) -> str:
    """sha256 of the canonical JSON of the export inputs (design "build_id"); no time, host or path."""
    import astral_autopsy

    extra: dict[str, Any] = {}
    if inputs.machine is not None:  # the Machine's results are an input (design R27); absent: unchanged ids
        extra = {"machine_results_sha256": inputs.machine.sha256, "sklearn": inputs.machine.sklearn_version}
    if inputs.final is not None:  # the final file is an input (design R30); absent: unchanged ids
        extra["final_sha256"] = inputs.final.sha256
        extra["final_record_sha256"] = inputs.final.record_sha256
    return sha256_hex(canonical_json({
        "contract_version": inputs.config.contract_version, "package_version": astral_autopsy.__version__,
        "config_sha256": config_sha256(inputs.config), "rules_sha256": inputs.rules_bytes_sha256,
        "sources_sha256": inputs.sources_sha256, "reference_report_sha256": inputs.reference_sha256,
        "ephemeris_sha256": inputs.ephemeris_sha256,
        "market_files": [[p, h] for p, h in sorted(inputs.market_files)],
        "versions": dict(inputs.versions), **extra,
    }))


def _pct_text(x: float) -> str:
    """``0.001 -> "0.1%"``: a cost rate as a percentage with its significant decimals."""
    d = (_dec(x) * 100).normalize()
    return format(d, "f") + "%"


def _manifest_payload(inputs: BuildInputs, files: Sequence[dict[str, Any]]) -> dict[str, Any]:
    import astral_autopsy

    cfg = inputs.config
    ec = engine.EngineConfig(mode="futures")
    test0, test1 = _parse_day(cfg.test_start), _parse_day(cfg.test_end_exclusive)
    last_sky = max(cfg.sky_years)
    commission, slippage = _pct_text(ec.commission), _pct_text(ec.slippage)
    return {
        "contract_version": cfg.contract_version, "package_version": astral_autopsy.__version__,
        "fixture": bool(cfg.fixture),
        "inputs": {
            "rules_path": cfg.rules_path, "rules_sha256": inputs.rules_bytes_sha256,
            "config_sha256": config_sha256(cfg), "sources_sha256": inputs.sources_sha256,
            "reference_report_sha256": inputs.reference_sha256, "ephemeris_sha256": inputs.ephemeris_sha256,
            "market_inputs_sha256": market_inputs_sha256(sorted(inputs.market_files)),
            "n_market_files": len(inputs.market_files), **{k: str(v) for k, v in inputs.versions.items()},
            **({"catalogue_path": CATALOGUE_DIR, "catalogue_sha256": inputs.sky_chart.catalogue_sha256}
               if inputs.sky_chart is not None else {}),
            **({"machine_results_sha256": inputs.machine.sha256,
                "sklearn": inputs.machine.sklearn_version} if inputs.machine is not None else {}),
        },
        "disclaimer": {"full": list(DISCLAIMER_FULL), "short": DISCLAIMER_SHORT},
        "periods": {
            "dev": {"start_day": cfg.period_start, "end_day": fmt_day(cfg.end - timedelta(days=1)), "n_days": cfg.n_days},
            "test": {"start_day": cfg.test_start, "end_day": fmt_day(test1 - timedelta(days=1)),
                     "n_days": (test1 - test0).days},
        },
        "test_period": dict(SEALED) if inputs.final is None else _final_manifest_block(inputs.final),
        "stake": {"value": int(cfg.stake_usdt), "unit": "USDT", "display": f"{cfg.stake_usdt:,} paper USDT"},
        "costs": {"commission": ec.commission, "slippage": ec.slippage,
                  "display": f"{commission} commission + {slippage} slippage per fill"},
        "sky": {"covered_start_day": f"{min(cfg.sky_years):04d}-01-01", "covered_end_day": f"{last_sky:04d}-12-31",
                "instant_utc": cfg.sky_instant_utc, "frame": "geocentric, tropical ecliptic of date"},
        "availability": dict(AVAILABILITY_MACHINE if inputs.machine is not None else AVAILABILITY),
        "methods": {
            "fills_text": _render("methods_fills"),
            "costs_text": _render("methods_costs", commission=commission, slippage=slippage),
            "futures_text": _render("methods_futures"),
            "funding_text": _render("methods_funding"),
            "leverage_text": _render("methods_leverage"),
        },
        "files": list(files),
    }


def _envelope(schema: str, bid: str, payload: Mapping[str, Any]) -> dict[str, Any]:
    if any(k in payload for k in ("schema", "schema_version", "build_id")):
        raise ValueError("payloads must not set envelope fields")
    return {"schema": schema, "schema_version": SCHEMA_VERSION, "build_id": bid, **payload}


def referenced_event_ids(docs: Iterable[Mapping[str, Any]]) -> list[str]:
    ids: set[str] = set()
    for doc in docs:
        for t in doc["dev"]["trades"]:
            for k in ("reason_event_id", "exit_reason_event_id"):
                if t[k] is not None:
                    ids.add(t[k])
    return sorted(ids)


def build_files(inputs: BuildInputs) -> dict[str, bytes]:
    """Every Data file in memory, path -> exact bytes; manifest last (pure: no file, clock or network)."""
    cfg = inputs.config
    bid = build_id(inputs)
    docs: dict[str, tuple[str, dict]] = {}
    docs["sky/index.json"] = (SCHEMA_SKY_INDEX, _sky_index_payload(cfg))
    for y in cfg.sky_years:
        docs[f"sky/{y}.json"] = (SCHEMA_SKY_YEAR, _sky_year_payload(y, inputs.sky_years[y]))
    bh = _bh_runs(inputs)
    market_doc = _market_payload(inputs, bh)
    docs["market/dev.json"] = (SCHEMA_MARKET, market_doc)
    docs["astrologer/rules.json"] = (SCHEMA_RULES, _rules_payload(inputs.rule_set, inputs.rules_bytes_sha256, inputs.sources))
    run_docs = []
    for r in inputs.rule_set.rules:
        for a in cfg.assets:
            for mode in cfg.modes:
                doc, results = _run_payload(inputs, r.id, a, mode)
                run_docs.append(doc)
                docs[f"runs/astrologer/{r.id}/{a}-{mode}.json"] = (SCHEMA_RUN, doc)
                key = f"{a}|{mode}"
                docs[f"chance/astrologer/{r.id}/{a}-{mode}.json"] = (
                    SCHEMA_CHANCE, _chance_payload(inputs, r.id, a, mode, results[1], bh[key],
                                                   market_doc["buy_and_hold"][key]))
    docs["events/dev.json"] = (SCHEMA_EVENTS, _events_payload(
        cfg, inputs.events, inputs.rule_pairs, inputs.pair_orbs(), referenced_event_ids(run_docs), inputs.event_lons))
    if inputs.machine is not None:
        for a in cfg.assets:
            for mode in cfg.modes:
                doc, results = _machine_run_payload(inputs, a, mode)
                docs[machine_run_path(a, mode)] = (SCHEMA_RUN, doc)
                key = f"{a}|{mode}"
                docs[machine_chance_path(a, mode)] = (SCHEMA_CHANCE, _machine_chance_payload(
                    inputs, a, mode, results[1], bh[key], market_doc["buy_and_hold"][key]))
        ins_runs = {a: engine.run(inputs.ohlcv[a], inputs.machine.in_sample_positions[a], inputs.funding[a],
                                  engine.EngineConfig(mode="futures", leverage=1, initial_equity=inputs.stake))
                    for a in cfg.assets}
        docs[MACHINE_ACT3_PATH] = (SCHEMA_MACHINE_ACT3, _act3_payload(inputs, ins_runs))
    docs["verdicts.json"] = (SCHEMA_VERDICTS, _verdicts_payload(inputs))
    if inputs.final is not None:
        fill_test_blocks(docs, inputs)
    if inputs.sky_chart is not None:
        docs[CHART_PATH] = (SCHEMA_SKY_CHART, _sky_chart_payload(cfg, inputs.sky_chart))
    out: dict[str, bytes] = {}
    if inputs.sky_chart is not None:
        out[LICENCE_PATH] = bytes(inputs.sky_chart.licence)
    for path in sorted(docs):
        schema, payload = docs[path]
        out[path] = canonical_json(_envelope(schema, bid, payload))
    # act 6 before go-live (app R29): the detection file first, the index names it by its hash
    out[LIVE_DETECTION_PATH] = canonical_json(_envelope(SCHEMA_LIVE_DETECTION, bid, _live_detection_payload(inputs)))
    out[LIVE_INDEX_PATH] = canonical_json(_envelope(SCHEMA_LIVE_INDEX, bid, _live_index_payload(out[LIVE_DETECTION_PATH])))
    entries = [{"path": p, "schema": schema_for(p), "schema_version": SCHEMA_VERSION, "bytes": len(out[p]),
                "sha256": sha256_hex(out[p])} for p in sorted(out)]
    out["manifest.json"] = canonical_json(_envelope(SCHEMA_MANIFEST, bid, _manifest_payload(inputs, entries)))
    return out


# =============================================================================== validation

_SCHEMA_OF = (
    (r"manifest\.json", SCHEMA_MANIFEST), (r"sky/index\.json", SCHEMA_SKY_INDEX), (r"sky/\d{4}\.json", SCHEMA_SKY_YEAR),
    (r"events/dev\.json", SCHEMA_EVENTS), (r"market/dev\.json", SCHEMA_MARKET),
    (r"astrologer/rules\.json", SCHEMA_RULES), (r"runs/astrologer/[^/]+/[^/]+\.json", SCHEMA_RUN),
    (r"chance/astrologer/[^/]+/[^/]+\.json", SCHEMA_CHANCE), (r"verdicts\.json", SCHEMA_VERDICTS),
    (r"sky/chart\.json", SCHEMA_SKY_CHART), (r"sky/LICENSE-d3-celestial\.txt", SCHEMA_LICENCE),
    (r"runs/machine/[^/]+\.json", SCHEMA_RUN), (r"chance/machine/[^/]+\.json", SCHEMA_CHANCE),
    (r"machine/act3\.json", SCHEMA_MACHINE_ACT3),
    (r"live/index\.json", "astral-autopsy/live-index"), (r"live/detection\.json", "astral-autopsy/live-detection"),
    (r"menu/index\.json", "astral-autopsy/menu-index"), (r"menu/combos/c\d{3}\.json", "astral-autopsy/combo"),
)
_REQUIRED: Mapping[str, tuple[str, ...]] = {
    "astral-autopsy/live-index": ("status", "text", "players_text", "files", "disclaimer"),
    "astral-autopsy/live-detection": ("status", "power_z", "sigma", "formula_text", "few_weeks_text", "few_weeks",
                                      "axis", "rules", "machine_text", "disclaimer"),
    SCHEMA_MACHINE_ACT3: ("label_text", "search_text", "model_text", "moon_angle_text", "sun_sign_text",
                          "probability_text", "books_text", "assets", "book_reveal", "test"),
    SCHEMA_SKY_CHART: ("frame", "star_epoch", "notes", "source", "limits", "stars", "lines", "labels", "bodies"),
    SCHEMA_MANIFEST: ("contract_version", "package_version", "fixture", "inputs", "disclaimer", "periods",
                      "test_period", "stake", "costs", "sky", "availability", "methods", "files"),
    SCHEMA_SKY_INDEX: ("bodies", "signs", "moon_phase_names", "years"),
    SCHEMA_SKY_YEAR: ("year", "start_day", "n_days", "instant_utc", "sign", "deg10", "retro", "moon_phase_deg",
                      "moon_phase_name"),
    SCHEMA_EVENTS: ("period", "start_day", "events"),
    SCHEMA_MARKET: ("period", "start_day", "n_days", "assets", "extent", "buy_and_hold"),
    SCHEMA_RULES: ("preregistered_on", "rules_sha256", "rules"),
    SCHEMA_RUN: ("oracle", "rule_id", "rule_name", "asset", "mode", "dev", "test"),
    SCHEMA_CHANCE: ("test_key", "rule_name", "dev", "test"),
    SCHEMA_VERDICTS: ("family", "oracle_summary_text", "certificates"),
}
_REQUIRED_DEV: Mapping[str, tuple[str, ...]] = {
    SCHEMA_RUN: ("period", "sample", "start_day", "n_days", "rule_positions", "held", "spot_mapped", "leverages",
                 "equity", "extent", "liquidation", "summary", "trades", "alt_text", "untestable", "untestable_text"),
    SCHEMA_CHANCE: ("period", "method", "method_text", "n_null", "n_admissible", "untestable", "untestable_text",
                    "sharpes", "histogram", "real_sharpe_display", "median_display", "p_display", "rank_text",
                    "cloud", "alt_text"),
}
_TRADE_KEYS = ("trade_id", "position", "entry_decision_day", "entry_day", "exit_decision_day", "exit_day",
               "entry_fill_price_display", "exit_fill_price_display", "reason_event_id", "exit_reason_event_id",
               "seance_text", "by_leverage")
_CERT_KEYS = ("test_key", "oracle", "rule_id", "rule_name", "asset", "mode", "leverage", "question", "in_family", "status",
              "untestable", "holm_pass", "alive", "lines", "texts", "notes", "test")


def schema_for(path: str) -> str | None:
    for rx, schema in _SCHEMA_OF:
        if re.fullmatch(rx, path):
            return schema
    return None


def _decimals_ok(values: Iterable[Any], n: int) -> bool:
    return all(isinstance(v, float) and q(v, n) == v for v in values)


def _check_shapes(path: str, doc: Any, problems: list[Problem]) -> None:
    def bad(detail: str) -> None:
        problems.append(Problem("schema", path, detail))

    schema = schema_for(path)
    if schema is None:
        return bad("no schema is defined for this path")
    if not isinstance(doc, dict):
        return bad("the file is not a JSON object")
    if doc.get("schema") != schema or doc.get("schema_version") != SCHEMA_VERSION:
        bad(f"envelope must be schema {schema!r}, schema_version {SCHEMA_VERSION}")
    if not (isinstance(doc.get("build_id"), str) and re.fullmatch(r"[0-9a-f]{64}", doc["build_id"])):
        bad("build_id must be 64 lowercase hex digits")
    missing = [k for k in _REQUIRED[schema] if k not in doc]
    if missing:
        return bad(f"missing keys {missing}")
    if schema in _REQUIRED_DEV:
        miss = [k for k in _REQUIRED_DEV[schema] if k not in doc["dev"]]
        if miss:
            return bad(f"dev block misses keys {miss}")
    if schema == SCHEMA_RUN:
        d = doc["dev"]
        for L in d["leverages"]:
            if not _decimals_ok(d["equity"][L], 4):
                bad(f"equity[{L}] values must be floats rounded to 4 decimals")
            for k in ("sharpe_display", "total_return_display", "max_drawdown_display", "final_equity_display",
                      "trade_count", "text"):
                if k not in d["summary"][L]:
                    bad(f"summary[{L}] misses {k}")
        for t in d["trades"]:
            if any(k not in t for k in _TRADE_KEYS) or set(t["by_leverage"]) != set(d["leverages"]):
                bad(f"trade {t.get('trade_id')} misses fields or leverages")
            elif not _decimals_ok([b["pnl"] for b in t["by_leverage"].values() if b.get("exists")], 4):
                bad(f"trade {t['trade_id']}: pnl must be rounded to 4 decimals")
    elif schema == SCHEMA_CHANCE:
        d = doc["dev"]
        if not _decimals_ok(d["sharpes"], 3):
            bad("sharpes must be floats rounded to 3 decimals")
        if d["histogram"] is not None and not _decimals_ok(d["histogram"]["edges"] + [d["histogram"]["real_x"]], 3):
            bad("histogram edges must be rounded to 3 decimals")
        if d["cloud"] is not None:
            c = d["cloud"]
            ints = [x for row in c["curves_milli"] for x in row] + c["oracle_milli"] + c["buy_and_hold_milli"]
            if not all(type(x) is int for x in ints):
                bad("cloud values must be integers (thousandths of the stake)")
    elif schema == SCHEMA_MARKET:
        for a, v in doc["assets"].items():
            if not _decimals_ok(v["close"], 2):
                bad(f"close of {a} must be rounded to 2 decimals")
        for key, s in doc["buy_and_hold"].items():
            if not _decimals_ok(s["equity"], 4):
                bad(f"buy_and_hold {key} equity must be rounded to 4 decimals")
    elif schema == SCHEMA_VERDICTS:
        for c in doc["certificates"]:
            if any(k not in c for k in _CERT_KEYS):
                bad(f"certificate {c.get('test_key')} misses fields")
            df = c.get("notes", {}).get("detection_fraction")
            if df is not None and not _decimals_ok([df], 6):
                bad(f"certificate {c.get('test_key')}: detection_fraction must be rounded to 6 decimals")
    elif schema == SCHEMA_SKY_YEAR:
        vals = [x for arr in list(doc["sign"].values()) + list(doc["deg10"].values()) + list(doc["retro"].values())
                for x in arr] + doc["moon_phase_deg"] + doc["moon_phase_name"]
        if not all(type(x) is int for x in vals):
            bad("sky values must be integers")
    elif schema == SCHEMA_MACHINE_ACT3:
        for a, blk in doc["assets"].items():
            miss = [k for k in ("asset_name", "horoscope", "in_sample", "walk_forward", "book", "prophecy") if k not in blk]
            if miss:
                bad(f"assets.{a} misses keys {miss}")
                continue
            if blk["in_sample"].get("sample") != "in_sample" or not _decimals_ok(blk["in_sample"]["equity"], 4):
                bad(f"assets.{a}.in_sample must be labelled in_sample with equity rounded to 4 decimals")
            if len(blk["book"]["books"]) != 3 or any("real_slot" in b or "offset" in b for b in blk["book"]["books"]):
                bad(f"assets.{a}.book must hold three Books without the reveal")
            if a not in doc["book_reveal"]:
                bad(f"book_reveal misses {a}")
    elif schema == SCHEMA_SKY_CHART:
        ints = [x for s in doc["stars"] for x in s[:3]] + [x for ln in doc["lines"] for seg in ln["segments"]
                                                           for p in seg for x in p]
        ints += [x for arr in doc["bodies"]["lat10"].values() for x in arr]
        if not all(type(x) is int for x in ints) or not all(len(s) == 4 and (s[3] is None or type(s[3]) is int)
                                                             for s in doc["stars"]):
            bad("chart values must be integers ([lon10, lat10, mag10, bv100 or null])")
        if [s[2] for s in doc["stars"]] != sorted(s[2] for s in doc["stars"]):
            bad("stars must be sorted by magnitude, brightest first")
        if any(not 0 <= s[0] < 3600 or not -400 <= s[1] <= 900 for s in doc["stars"]):
            bad("a star lies outside the map (lon10 0..3599, lat10 -400..900)")
        if set(doc["bodies"]["lat10"]) != set(CHART_BODIES):
            bad(f"bodies.lat10 must hold exactly {list(CHART_BODIES)}")


def _check_manifest(files: Mapping[str, bytes], docs: Mapping[str, Any], problems: list[Problem]) -> None:
    man = docs.get("manifest.json")
    if not isinstance(man, dict) or "files" not in man:
        problems.append(Problem("schema", "manifest.json", "manifest.json is missing"))
        return
    listed = [f.get("path") for f in man["files"]]
    if listed != sorted(listed) or len(set(listed)) != len(listed):
        problems.append(Problem("schema", "manifest.json", "files must be sorted by path, without duplicates"))
    others = sorted(p for p in files if p != "manifest.json")
    if listed != others:
        problems.append(Problem("schema", "manifest.json", "files must list every other Data file and only those"))
    for f in man["files"]:
        p = f.get("path")
        if p in files and (f.get("bytes") != len(files[p]) or f.get("sha256") != sha256_hex(files[p])
                           or f.get("schema") != schema_for(p) or f.get("schema_version") != SCHEMA_VERSION):
            problems.append(Problem("schema", "manifest.json", f"entry for {p} does not match its bytes or schema"))
    ids = {d.get("build_id") for d in docs.values() if isinstance(d, dict)}
    if len(ids) != 1:
        problems.append(Problem("schema", "manifest.json", "files carry different build_id values"))


# ------------------------------------------------------------------ seal scan

_TRADE_DAY_KEYS = ("entry_decision_day", "entry_day", "exit_decision_day", "exit_day", "liquidation_day")


def _jpath(path: tuple) -> str:
    out = ""
    for p in path:
        out += f"[{p}]" if isinstance(p, int) else (f".{p}" if out else str(p))
    return out


def _date_allowed(file: str, path: tuple) -> bool:
    if any(isinstance(p, str) and (p.endswith("_text") or p == "texts") for p in path):
        return False
    if file.startswith("sky/"):
        return True
    if file == "manifest.json":
        return path[:2] == ("periods", "test") or path == ("sky", "covered_end_day")
    if file == "events/dev.json":
        return len(path) == 3 and path[0] == "events" and path[2] in ("ts_utc", "id")
    if file == "astrologer/rules.json":
        return path == ("preregistered_on",)  # the pre-registration date (Req 10.1), not test-period data
    return False


def _rle_total(rle_: Any) -> int:
    return sum(int(x[1]) for x in rle_) if isinstance(rle_, list) else -1


def seal_scan(files: Mapping[str, bytes], cfg: BuildConfig, *, opened: bool = False) -> list[Problem]:
    """Seal guards (design "Seal guards"): sealed blocks, dev-only periods, lengths and no test-period date.

    ``opened`` (a checked final file is an input, design R30): a ``test`` block may also be an opened block
    (``status: "opened"``), which is not walked (its test-period days and values are its purpose), and a
    certificate's ``alive`` may be a bool. Everything outside the test blocks is checked as when sealed.
    """
    T = cfg.n_days
    problems: list[Problem] = []

    def bad(file: str, path: tuple, detail: str) -> None:
        problems.append(Problem("seal", file, f"{_jpath(path) or '<root>'}: {detail}"))

    for file, b in files.items():
        if schema_for(file) in TEXT_SCHEMAS:
            for d in DAY_RE.findall(b.decode("utf-8", errors="replace")):
                if d >= cfg.test_start:
                    bad(file, (), "a test-period date appears in a text file")
            continue
        doc = json.loads(b)
        in_sky = file.startswith("sky/")
        test_labels = file == "manifest.json"

        def walk(node: Any, path: tuple) -> None:
            if isinstance(node, dict):
                for k, v in node.items():
                    p = path + (k,)
                    labels = test_labels and p[:2] == ("periods", "test")
                    if opened and (k == "test" or p == ("test_period",)) and isinstance(v, dict) \
                            and v.get("status") == OPENED:
                        continue
                    if k == "test" and not labels and v != SEALED:
                        bad(file, p, "a test block must be exactly {\"status\": \"sealed\"}")
                    if k == "period" and v != "dev":
                        bad(file, p, "period must be \"dev\"")
                    if k == "start_day" and not in_sky and not labels and v != cfg.period_start:
                        bad(file, p, f"start_day must be {cfg.period_start}")
                    if k == "n_days" and not in_sky and not labels and v != T:
                        bad(file, p, f"n_days must be {T}")
                    if k in _TRADE_DAY_KEYS and v is not None and not (isinstance(v, str) and v < cfg.test_start):
                        bad(file, p, "a trade day must lie before the test period")
                    if k == "alive" and v is not None and not (opened and isinstance(v, bool)):
                        bad(file, p, "alive must be null while the test period is sealed")
                    walk(v, p)
            elif isinstance(node, list):
                for i, v in enumerate(node):
                    walk(v, path + (i,))
            elif isinstance(node, str):
                for d in DAY_RE.findall(node):
                    if d >= cfg.test_start and not _date_allowed(file, path):
                        bad(file, path, "a test-period date appears outside the allowlist")

        walk(doc, ())
        schema = schema_for(file)
        tp = doc.get("test_period")
        if file == "manifest.json" and tp != SEALED and not (opened and isinstance(tp, dict) and tp.get("status") == OPENED):
            bad(file, ("test_period",), "the manifest test_period must be sealed")
        if schema == SCHEMA_SKY_CHART:
            bod = doc.get("bodies") or {}
            if bod.get("start_day") != cfg.period_start or bod.get("n_days") != T:
                bad(file, ("bodies",), f"the bodies' latitudes must cover [{cfg.period_start}, +{T} days) only")
            for b, arr in (bod.get("lat10") or {}).items():
                if len(arr) != T:
                    bad(file, ("bodies", "lat10", b), f"must have {T} values (no day after the period)")
        if schema == SCHEMA_RUN:
            d = doc.get("dev", {})
            for key in ("rule_positions", "held"):
                if _rle_total(d.get(key)) != T:
                    bad(file, ("dev", key), f"run-length encoding must cover {T} days")
            for L, eq in d.get("equity", {}).items():
                if len(eq) != T:
                    bad(file, ("dev", "equity", L), f"equity must have {T} values")
            for L, liq in d.get("liquidation", {}).items():
                if liq is not None and not liq.get("day", "9999") < cfg.test_start:
                    bad(file, ("dev", "liquidation", L, "day"), "a liquidation day must lie before the test period")
        elif schema == SCHEMA_MARKET:
            for a, v in doc.get("assets", {}).items():
                if len(v.get("close", [])) != T:
                    bad(file, ("assets", a, "close"), f"close must have {T} values")
            for key, s in doc.get("buy_and_hold", {}).items():
                if len(s.get("equity", [])) != T:
                    bad(file, ("buy_and_hold", key, "equity"), f"equity must have {T} values")
                liq = s.get("liquidation")
                if liq is not None and not liq.get("day", "9999") < cfg.test_start:
                    bad(file, ("buy_and_hold", key, "liquidation", "day"), "liquidation day after the period")
        elif schema == SCHEMA_MACHINE_ACT3:
            for a, blk in (doc.get("assets") or {}).items():
                eq = (blk.get("in_sample") or {}).get("equity", [])
                if len(eq) != T:
                    bad(file, ("assets", a, "in_sample", "equity"), f"in-sample equity must have {T} values")
        elif schema == SCHEMA_CHANCE:
            c = (doc.get("dev") or {}).get("cloud")
            if c is not None:
                di = c.get("day_index", [])
                W = len(di)
                if not di or di[-1] != T - 1 or W != len(day_index(T, cfg.cloud_step_days)):
                    bad(file, ("dev", "cloud", "day_index"), f"day_index must end at day {T - 1}")
                for i, row in enumerate(c.get("curves_milli", [])):
                    if len(row) != W:
                        bad(file, ("dev", "cloud", "curves_milli", i), f"a cloud curve must have {W} points")
                for k in ("oracle_milli", "buy_and_hold_milli"):
                    if len(c.get(k, [])) != W:
                        bad(file, ("dev", "cloud", k), f"must have {W} points")
    return problems


# ------------------------------------------------------------------ gates


def cloud_gate(files: Mapping[str, bytes], inputs: BuildInputs) -> list[Problem]:
    """The Cloud is the first n_curves offsets of the Test's null, and its Sharpe values equal the null's (Req 3.3)."""
    problems = []
    for path in sorted(p for p in files if schema_for(p) == SCHEMA_CHANCE):
        doc = json.loads(files[path])
        rule_id, asset, mode = _parse_run_path(path)
        v = inputs.verdict(rule_id, asset, mode)
        c = doc["dev"]["cloud"]
        if v.untestable:
            if c is not None:
                problems.append(Problem("cloud_gate", path, "an untestable Test must have no cloud"))
            continue
        n = min(inputs.config.cloud_n_curves, int(v.n_null))
        off = np.asarray(c["offsets"], dtype=np.int64) if c is not None else np.zeros(0, dtype=np.int64)
        if c is None or c["n_curves"] != n or off.tolist() != [int(x) for x in v.null.offsets[:n]]:
            problems.append(Problem("cloud_gate", path, "cloud offsets are not the first n_curves drawn offsets"))
            continue
        if rule_id == MACHINE_RULE_ID:
            # the label null: the regenerated draws' own codes, through the same batched engine call
            R, _ = machine_null_returns(inputs, asset, mode)
            S = np.asarray(report.sharpe(R))
            if R.shape[0] != n or S.tolist() != np.asarray(v.null.sharpes[:n]).tolist():
                problems.append(Problem("cloud_gate", path, "cloud Sharpe values differ from the null's"))
            continue
        cfg1 = engine.EngineConfig(mode=mode, leverage=1, initial_equity=inputs.stake)
        mkt = engine.prepare_market(inputs.ohlcv[asset], inputs.funding[asset], cfg1)
        codes = report.position_codes(inputs.positions[(rule_id, asset)], mode)
        S = np.asarray(report.sharpe(engine.returns_fast(mkt, report.shift_codes(codes, off), cfg1)))
        if S.tolist() != np.asarray(v.null.sharpes[:n]).tolist():
            problems.append(Problem("cloud_gate", path, "cloud Sharpe values differ from the null's"))
    return problems


def _parse_run_path(path: str) -> tuple[str, str, str]:
    """(rule id, asset, mode) of a run or Chance path; the Machine's rule id is ``machine``."""
    m = re.fullmatch(r"(?:runs|chance)/machine/([A-Z]+)-(spot|futures)\.json", path)
    if m is not None:
        return MACHINE_RULE_ID, m[1], m[2]
    m = re.fullmatch(r"(?:runs|chance)/astrologer/([^/]+)/([A-Z]+)-(spot|futures)\.json", path)
    if m is None:
        raise ValueError(f"not a run or Chance path: {path}")
    return m[1], m[2], m[3]


def machine_gate(files: Mapping[str, bytes], inputs: BuildInputs) -> list[Problem]:
    """The Machine's regenerated walk-forward and in-sample codes equal the committed machine-dev codes, and the
    in-sample run's metrics equal the stored ones (design R27)."""
    if inputs.machine is None:
        return [Problem("machine_gate", p, "Machine files without Machine inputs") for p in sorted(files)
                if p.startswith(("runs/machine/", "chance/machine/", "machine/"))]
    problems = []
    pl = inputs.machine.payload["machine"]
    for a in inputs.config.assets:
        codes = report.position_codes(inputs.machine.positions[a], "futures").tolist()
        if codes != pl[a]["walk_forward"]["codes"]:
            problems.append(Problem("machine_gate", machine_run_path(a, "futures"),
                                    "walk-forward codes differ from the machine-dev results"))
        ins = inputs.machine.in_sample_positions[a]
        icodes = report.position_codes(ins, "futures")
        if icodes.tolist() != pl[a]["in_sample"]["codes"]:
            problems.append(Problem("machine_gate", MACHINE_ACT3_PATH, f"{a}: in-sample codes differ"))
            continue
        res = engine.run(inputs.ohlcv[a], ins, inputs.funding[a],
                         engine.EngineConfig(mode="futures", leverage=1, initial_equity=inputs.stake))
        met = report.run_metrics(res, icodes)
        want = pl[a]["in_sample"]["metrics"]
        if any(met[k] != want[k] for k in ("sharpe", "total_return", "max_drawdown", "trade_count")):
            problems.append(Problem("machine_gate", MACHINE_ACT3_PATH, f"{a}: in-sample metrics differ"))
    for p in (MACHINE_ACT3_PATH, *(f(a, mo) for f in (machine_run_path, machine_chance_path)
                                   for a in inputs.config.assets for mo in inputs.config.modes)):
        if p not in files:
            problems.append(Problem("machine_gate", p, "a Machine file is missing"))
    return problems


def run_gate(files: Mapping[str, bytes], inputs: BuildInputs) -> list[Problem]:
    """Featured runs at 1x and the buy-and-hold references equal the Dev report object exactly (Req 3.6, 9.2)."""
    problems = []
    for path in sorted(p for p in files if schema_for(p) == SCHEMA_RUN):
        doc = json.loads(files[path])
        rule_id, asset, mode = _parse_run_path(path)
        v = inputs.verdict(rule_id, asset, mode)
        frame = inputs.frame(rule_id, asset)
        res = engine.run(inputs.ohlcv[asset], frame, inputs.funding[asset],
                         engine.EngineConfig(mode=mode, leverage=1, initial_equity=inputs.stake))
        met = report.run_metrics(res, report.position_codes(frame, mode))
        if any(met[k] != v.dev[k] for k in ("sharpe", "total_return", "max_drawdown", "trade_count")):
            problems.append(Problem("run_gate", path, "1x metrics differ from the Verdict's development metrics"))
            continue
        s = doc["dev"]["summary"]["1"]
        if (s["sharpe_display"], s["total_return_display"], s["max_drawdown_display"], s["trade_count"]) != (
                fmt_sharpe(v.dev["sharpe"]), fmt_signed_pct(v.dev["total_return"]), fmt_pct(v.dev["max_drawdown"]),
                int(v.dev["trade_count"])):
            problems.append(Problem("run_gate", path, "1x summary Display strings differ from the Verdict's"))
    if "market/dev.json" in files:
        mdoc = json.loads(files["market/dev.json"])
        for key, res in _bh_runs(inputs).items():
            ref = inputs.dev_report.buy_and_hold[key]
            E = res.equity.to_numpy(dtype=np.float64)
            if report.sharpe(res.returns.to_numpy(dtype=np.float64)) != ref["sharpe"] or float(E[-1] / E[0] - 1.0) != ref["total_return"]:
                problems.append(Problem("run_gate", "market/dev.json", f"buy-and-hold {key} differs from the report"))
            s = mdoc["buy_and_hold"].get(key, {})
            if s.get("sharpe_display") != fmt_sharpe(ref["sharpe"]) or s.get("total_return_display") != fmt_signed_pct(ref["total_return"]):
                problems.append(Problem("run_gate", "market/dev.json", f"buy-and-hold {key} Display strings differ"))
    return problems


def reference_problems(files: Mapping[str, bytes]) -> list[Problem]:
    """Every trade reason id resolves to exactly one entry of events/dev.json (Req 8.2)."""
    if "events/dev.json" not in files:
        return [Problem("references", "events/dev.json", "events/dev.json is missing")]
    ids = [e["id"] for e in json.loads(files["events/dev.json"])["events"]]
    problems = []
    if len(ids) != len(set(ids)):
        problems.append(Problem("references", "events/dev.json", "event ids are not unique"))
    known = set(ids)
    for path in sorted(p for p in files if schema_for(p) == SCHEMA_RUN):
        for t in json.loads(files[path])["dev"]["trades"]:
            for k in ("reason_event_id", "exit_reason_event_id"):
                if t[k] is not None and t[k] not in known:
                    problems.append(Problem("references", path, f"trade {t['trade_id']} {k} does not resolve"))
    return problems


# ------------------------------------------------------------------ words and numbers


def _toks(*displays: Any) -> set[str]:
    out: set[str] = set()
    for d in displays:
        if isinstance(d, str):
            out.update(numbers_in(d))
        elif isinstance(d, bool) or d is None:
            continue
        elif isinstance(d, int):
            out.add(str(d))
    return out


TextScope = tuple[str, str, frozenset, frozenset, bool]  # (json path, text, allowed, days, constants allowed)


def text_scopes(path: str, doc: Mapping[str, Any], rule_set: rules.RuleSet | None = None) -> list[TextScope]:
    """Every Generated text of a file with the Display strings and integers of its own object (Req 14.2)."""
    schema = schema_for(path)
    out: list[TextScope] = []

    def add(jp: str, text: Any, allowed: set[str], days: Iterable[str] = (), constants: bool = True) -> None:
        if isinstance(text, str):
            out.append((jp, text, frozenset(allowed), frozenset(d for d in days if d), constants))

    rule_tokens: dict[str, set[str]] = {}
    if rule_set is not None:
        for r in rule_set.rules:
            rule_tokens[r.id] = rule_parameter_tokens(r)
    all_rule_tokens = set().union(*rule_tokens.values()) if rule_tokens else set()
    if schema == SCHEMA_MANIFEST:
        allowed = _toks(doc["costs"]["display"], doc["stake"]["display"])
        for k, t in doc["methods"].items():
            add(f"methods.{k}", t, allowed)
    elif schema == SCHEMA_EVENTS:
        for i, e in enumerate(doc["events"]):
            add(f"events[{i}].label_text", e["label_text"], all_rule_tokens)
    elif schema == SCHEMA_RULES:
        for i, r in enumerate(doc["rules"]):
            add(f"rules[{i}].windows_text", r["windows_text"], rule_tokens.get(r["id"], set()))
    elif schema == SCHEMA_MARKET:
        for key, s in doc["buy_and_hold"].items():
            liq = s.get("liquidation") or {}
            allowed = _toks(s.get("funding_paid_display"), s["sharpe_display"], s["total_return_display"],
                            liq.get("price_display"))
            add(f"buy_and_hold.{key}.caveat_text", s.get("caveat_text"), allowed, [liq.get("day")])
            add(f"buy_and_hold.{key}.liquidation.text", liq.get("text"), allowed, [liq.get("day")])
    elif schema == SCHEMA_RUN:
        d = doc["dev"]
        for L in d["leverages"]:
            s, liq = d["summary"][L], d["liquidation"][L] or {}
            allowed = _toks(s["sharpe_display"], s["total_return_display"], s["max_drawdown_display"],
                            s["final_equity_display"], s["trade_count"], *d.get("extent_display", {}).get(L, []),
                            liq.get("price_display"))
            days = [liq.get("day")]
            add(f"dev.summary.{L}.text", s["text"], allowed, days)
            add(f"dev.alt_text.{L}", d["alt_text"][L], allowed, days)
            add(f"dev.liquidation.{L}.text", liq.get("text"), allowed, days)
        add("dev.untestable_text", d["untestable_text"], set())
        for t in d["trades"]:
            add(f"dev.trades[{t['trade_id']}].seance_text", t["seance_text"], set(), constants=False)
    elif schema == SCHEMA_CHANCE:
        d = doc["dev"]
        c = d.get("cloud") or {}
        allowed = _toks(d["real_sharpe_display"], d["median_display"], d["p_display"], d["n_null"], d["n_admissible"],
                        d.get("beats"), c.get("n_curves"), c.get("of"), c.get("step_days"),
                        c.get("oracle_final_display"), d.get("buy_and_hold_funding_paid_display"), d.get("n_liquidated"))
        days = [d.get("buy_and_hold_liquidation_day")]
        for k in ("method_text", "rank_text", "alt_text", "untestable_text", "buy_and_hold_caveat_text"):
            add(f"dev.{k}", d.get(k), allowed, days)
    elif schema == SCHEMA_VERDICTS:
        fam = doc["family"]
        add("family.text", fam["text"], _toks(fam["m"], fam["n_astrologer"], fam["n_pending"], fam.get("n_machine")))
        counts = doc.get("oracle_summary_counts", {})
        sdisp = doc.get("oracle_summary_display", {})
        p_holms = [c["lines"]["p_holm"] for c in doc["certificates"]]
        for k, t in doc["oracle_summary_text"].items():
            cn = counts.get(k, {})
            sd = sdisp.get(k, {})
            add(f"oracle_summary_text.{k}", t, _toks(cn.get("n_tests"), cn.get("n_pass"), fam["m"], *p_holms,
                                                      sd.get("min_p_raw_display"), sd.get("min_p_holm_display")))
        for i, c in enumerate(doc["certificates"]):
            n = c["notes"]
            allowed = _toks(*c["lines"].values(), n["k"], n["n_null"], n.get("beats"), n["n_admissible"],
                            n["n_active"], n.get("n_liquidated"))
            for k, t in c["texts"].items():
                add(f"certificates[{i}].texts.{k}", t, allowed)
    elif schema == SCHEMA_MACHINE_ACT3:
        _object_scopes(doc, "", add)
    if schema in (SCHEMA_RUN, SCHEMA_CHANCE) and isinstance(doc.get("test"), dict) and doc["test"].get("status") == OPENED:
        _opened_scopes(doc["test"], "test", add)
    if schema == SCHEMA_VERDICTS:
        for i, c in enumerate(doc["certificates"]):
            if isinstance(c.get("test"), dict) and c["test"].get("status") == OPENED:
                _opened_scopes(c["test"], f"certificates[{i}].test", add)
    if schema == SCHEMA_MANIFEST and isinstance(doc.get("test_period"), dict) and doc["test_period"].get("status") == OPENED:
        _opened_scopes(doc["test_period"], "test_period", add)
    return out


def _opened_scopes(node: Any, jp: str, add: Callable[..., None]) -> None:
    """``*_text`` strings of an opened test block, scoped to their object: its Display strings, ints and days."""
    if isinstance(node, dict):
        allowed = _object_tokens(node)
        days = [v for k, v in node.items() if (k == "day" or k.endswith("_day")) and isinstance(v, str)]
        for k, v in node.items():
            p = f"{jp}.{k}"
            if k.endswith("_text") and isinstance(v, str):
                add(p, v, allowed, days)
            else:
                _opened_scopes(v, p, add)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            _opened_scopes(v, f"{jp}[{i}]", add)


def _object_tokens(d: Mapping[str, Any]) -> set[str]:
    """The numbers an object's own texts may use: its ``*_display`` strings (or lists of them) and its ints."""
    out: set[str] = set()
    for k, v in d.items():
        if k.endswith("_display"):
            for s in (v if isinstance(v, list) else [v]):
                if isinstance(s, str):
                    out.update(numbers_in(s))
        elif isinstance(v, int) and not isinstance(v, bool):
            out.add(str(v))
    return out


def _object_scopes(node: Any, jp: str, add: Callable[..., None]) -> None:
    """Every ``*_text`` string of a nested document, scoped to the object that holds it (act 3, design R27)."""
    if isinstance(node, dict):
        allowed = _object_tokens(node)
        for k, v in node.items():
            p = f"{jp}.{k}" if jp else k
            if k.endswith("_text") and isinstance(v, str):
                add(p, v, allowed)
            else:
                _object_scopes(v, p, add)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            _object_scopes(v, f"{jp}[{i}]", add)


def text_problems(files: Mapping[str, bytes], rule_set: rules.RuleSet | None) -> list[Problem]:
    """text_numbers (Req 14.2) and text_forbidden (Req 14.3) over every Generated text."""
    problems = []
    for path in sorted(files):
        if path.startswith("sky/") or schema_for(path) in TEXT_SCHEMAS:
            continue
        for jp, text, allowed, days, constants in text_scopes(path, json.loads(files[path]), rule_set):
            ok = allowed | TEXT_CONSTANTS if constants else allowed
            stray = [t for t in numbers_in(text, days) if t not in ok]
            if stray:
                problems.append(Problem("text_numbers", path, f"{jp}: numbers {stray} are not Display strings of its object"))
            found = forbidden_in(text)
            if found:
                problems.append(Problem("text_forbidden", path, f"{jp}: forbidden phrases {found}"))
    return problems


# ------------------------------------------------------------------ budgets


def gzip_size(b: bytes) -> int:
    return len(gzip.compress(b, compresslevel=GZIP_LEVEL, mtime=0))


def budget_for(path: str, *, opened: bool = False) -> tuple[int, int] | None:
    for rx, raw, gz in MENU_BUDGETS:
        if re.fullmatch(rx, path):
            return raw * KB, gz * KB
    for rx, raw, gz in BUDGETS:
        if re.fullmatch(rx, path):
            if opened:
                for rx2, raw2, gz2 in OPENED_BUDGET_EXTRA:
                    if re.fullmatch(rx2, path):
                        raw, gz = raw + raw2, gz + gz2
            return raw * KB, gz * KB
    return None


def measure(files: Mapping[str, bytes], *, opened: bool = False) -> list[tuple[str, int, int, int | None, int | None]]:
    """(path, raw bytes, gzip bytes, raw budget, gzip budget) for every file."""
    out = []
    for p in sorted(files):
        b = budget_for(p, opened=opened)
        out.append((p, len(files[p]), gzip_size(files[p]), b[0] if b else None, b[1] if b else None))
    return out


def budget_problems(files: Mapping[str, bytes], *, opened: bool = False) -> list[Problem]:
    problems = []
    for p, raw, gz, braw, bgz in measure(files, opened=opened):
        if braw is None:
            problems.append(Problem("budget", p, "no Budget is defined for this file type"))
        elif raw > braw or gz > bgz:
            problems.append(Problem("budget", p, f"raw {raw} B / gzip {gz} B exceeds the Budget {braw} B / {bgz} B"))
    return problems


def validate(files: Mapping[str, bytes], inputs: BuildInputs) -> list[Problem]:
    """Every check before publishing: schema, seal, cloud_gate, run_gate, references, texts, budget."""
    problems: list[Problem] = []
    docs = {}
    for p, b in files.items():
        if schema_for(p) in TEXT_SCHEMAS:
            try:
                if not b.decode("utf-8").strip():
                    problems.append(Problem("schema", p, "the text file is empty"))
            except UnicodeDecodeError:
                problems.append(Problem("schema", p, "the text file is not UTF-8"))
            continue
        try:
            docs[p] = json.loads(b)
        except ValueError:
            problems.append(Problem("schema", p, "not valid JSON"))
            continue
        if b != canonical_json(docs[p]):
            problems.append(Problem("schema", p, "bytes are not the canonical serialisation"))
        _check_shapes(p, docs[p], problems)
    _check_manifest(files, docs, problems)
    if problems:
        return problems
    problems += seal_scan(files, inputs.config, opened=inputs.final is not None)
    problems += cloud_gate(files, inputs)
    problems += run_gate(files, inputs)
    problems += machine_gate(files, inputs)
    problems += reference_problems(files)
    problems += text_problems(files, inputs.rule_set)
    problems += budget_problems(files, opened=inputs.final is not None)
    return problems


# ------------------------------------------------------------------ reference gate


def _detection_headline(det: Mapping[str, Any]) -> list | None:
    kind, value, _ = resolve_detection(det.get("headline"), det.get("mde_perm"), det.get("mde_analytic"),
                                       det.get("reasons", ()))
    return None if kind is None else [kind, fmt_detection(value)]


def reference_view(d: Mapping[str, Any]) -> dict[str, Any]:
    """A flat comparison view of a report dictionary (the Dev report's ``to_dict()`` or the Reference report)."""
    v: dict[str, Any] = {}
    meta, fam = d["meta"], d["family"]
    v["meta.rules_sha256"] = meta["rules_sha256"]
    v["meta.constants"] = meta["constants"]
    for k in ("keys", "m", "pending", "family_complete", "pending_owner"):
        v[f"family.{k}"] = fam[k]
    for key, h in fam["holm"].items():
        v[f"holm.{key}.rank"] = h["rank"]
        v[f"holm.{key}.passes"] = h["passes"]
        v[f"holm.{key}.p_holm"] = fmt_p4(h["p_holm"])
    for x in d["verdicts"]:
        p = f"verdict.{x['test_key']}."
        for k in ("status", "in_family", "holm_pass", "untestable", "k", "n_null", "beats"):
            v[p + k] = x[k]
        nul, dev = x["null"], x["dev"]
        for k in ("method", "n_admissible", "n_liquidated", "offsets"):
            v[p + "null." + k] = nul[k]
        for k in ("n_active", "trade_count", "liquidated"):
            v[p + "dev." + k] = dev[k]
        v[p + "dev.sharpe_display"] = fmt_sharpe(dev["sharpe"])
        v[p + "dev.sharpe_q3"] = q(dev["sharpe"], 3)
        v[p + "dev.total_return_display"] = fmt_signed_pct(dev["total_return"])
        v[p + "dev.max_drawdown_display"] = fmt_pct(dev["max_drawdown"])
        v[p + "null.sharpes_q3"] = [q(s, 3) for s in nul["sharpes"]]
        v[p + "null.median_display"] = fmt_sharpe(nul["median"]) if nul["median"] is not None else None
        try:
            v[p + "p_display"] = fmt_p(int(x["k"]), int(x["n_null"]))
        except ValueError:
            v[p + "p_display"] = f"invalid k={x['k']!r} n_null={x['n_null']!r}"
        v[p + "p_holm_display"] = fmt_p4(x["p_holm"]) if x["p_holm"] is not None else None
        v[p + "detection"] = _detection_headline(x["detection"])
    for key, b in d["buy_and_hold"].items():
        v[f"buy_and_hold.{key}.sharpe_display"] = fmt_sharpe(b["sharpe"])
        v[f"buy_and_hold.{key}.total_return_display"] = fmt_signed_pct(b["total_return"])
    return v


def compare_views(a: Mapping[str, Any], b: Mapping[str, Any]) -> list[str]:
    """Keys whose values differ (or exist in only one view), sorted."""
    return sorted(k for k in set(a) | set(b) if a.get(k, _MISSING) != b.get(k, _MISSING))


_MISSING = object()


def reference_gate(inputs: BuildInputs) -> list[Problem]:
    """Dev report object vs the committed Reference report, before anything is written (Req 3.4)."""
    if inputs.reference is None:
        return []
    ref = inputs.config.reference_report or "reference"
    problems = [Problem("reference", ref, f"differs: {k}")
                for k in compare_views(reference_view(inputs.dev_report.to_dict()), reference_view(inputs.reference))]
    if inputs.reference.get("meta", {}).get("rules_sha256") != inputs.rules_bytes_sha256:
        problems.append(Problem("reference", ref, "differs: rules_sha256 of the rules file bytes"))
    return problems


# =============================================================================== collect, publish, check (I/O)


class _NoTimer:
    def __call__(self, name: str) -> "_NoTimer":
        return self

    def __enter__(self) -> None:
        return None

    def __exit__(self, *exc: Any) -> None:
        return None


def _ephemeris_file() -> Path:
    from astral_autopsy import sky_ephemeris

    return sky_ephemeris.resolve_cache_dir() / sky_ephemeris.DE421_FILENAME


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def market_file_hashes(cfg: BuildConfig, root: Path) -> tuple[tuple[str, str], ...]:
    """Sorted ``(path relative to the data root, verified sha256)`` of every development-period month file."""
    out = []
    for dataset in ("klines", "funding"):
        for sym in cfg.assets:
            for ym in market.plan_months(cfg.start, cfg.end, dataset):
                p = market.month_path(root, dataset, sym, ym)
                out.append((p.relative_to(root).as_posix(), market.verify_checksum(p, symbol=sym)))
    return tuple(sorted(out))


def _check_config(cfg: BuildConfig) -> None:
    if not isinstance(cfg, BuildConfig):
        raise ExportError(4, "the build configuration must be a BuildConfig")
    if not (market.DEV_START <= cfg.start < cfg.end <= market.DEV_END):
        raise ExportError(4, f"the export period [{cfg.period_start}, {cfg.period_end_exclusive}) must lie inside "
                             f"the development period [{market.DEV_START.date()}, {market.DEV_END.date()})")
    if cfg.test_start != market.TEST_START.date().isoformat() or cfg.test_end_exclusive != market.TEST_END.date().isoformat():
        raise ExportError(4, "the test-period labels must equal market.TEST_START and market.TEST_END")
    if not cfg.fixture and cfg != DEFAULT_BUILD_CONFIG:
        raise ExportError(4, "a non-fixture export uses DEFAULT_BUILD_CONFIG only")


def _versions() -> dict[str, str]:
    import skyfield
    import yaml

    return {"python": f"{sys.version_info.major}.{sys.version_info.minor}", "numpy": np.__version__,
            "pandas": pd.__version__, "skyfield": skyfield.__version__, "pyyaml": yaml.__version__}


def collect_inputs(
    cfg: BuildConfig,
    *,
    data_root: str | os.PathLike | None = None,
    repo_root: Path | None = None,
    stats: Callable[[report.DevInputs], report.DevReport] = report.build_dev_report,
    timer: Callable[[str], Any] | None = None,
) -> BuildInputs:
    """Read every input (development-period market data only), detect the sky once, run the report once.

    A Final evaluation record, when present, is checked first (:func:`load_final`); the final file's numbers are
    an input, and no test-period market file is read for them.
    """
    from astral_autopsy import sky_ephemeris

    _check_config(cfg)
    repo_root = REPO_ROOT if repo_root is None else Path(repo_root)
    fin = load_final(repo_root) if not cfg.fixture else None
    stage = timer or _NoTimer()
    t0, t1 = cfg.start, cfg.end
    ohlcv: dict[str, pd.DataFrame] = {}
    funding: dict[str, pd.DataFrame] = {}
    with stage("market"):
        try:
            for sym in cfg.assets:
                ohlcv[sym] = market.load_ohlcv(sym, t0, t1, data_root=data_root)
                funding[sym] = market.daily_funding(market.load_funding(sym, t0, t1, data_root=data_root), t0, t1)
            root, _ = market.resolve_data_root(data_root)
            files = market_file_hashes(cfg, root)
        except Exception as exc:  # any loader failure: nothing is written (Req 1.6)
            raise ExportError(3, f"market data could not be loaded: {exc}") from exc
    with stage("inputs"):
        try:
            raw = (repo_root / cfg.rules_path).read_bytes()
            rule_set = rules.parse_rule_file(raw.decode("utf-8"), source=cfg.rules_path)
            src_bytes = (repo_root / cfg.sources_path).read_bytes()
            sources = parse_sources(src_bytes.decode("utf-8"), [r.id for r in rule_set.rules])
            reference, ref_sha = None, None
            if cfg.reference_report is not None:
                ref_bytes = (repo_root / cfg.reference_report).read_bytes()
                reference, ref_sha = json.loads(ref_bytes), sha256_hex(ref_bytes)
            mpayload, msha, mverdicts = None, None, ()
            if cfg.machine_results is not None:
                mbytes = (repo_root / cfg.machine_results).read_bytes()
                mpayload, msha = json.loads(mbytes), sha256_hex(mbytes)
                mverdicts = report.machine_dev_verdicts(mpayload)
        except ExportError:
            raise
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise ExportError(4, f"an input file could not be read or failed its checks: {exc}") from exc
    with stage("ephemeris"):
        eph_path = _ephemeris_file()
        if not eph_path.is_file():
            raise ExportError(4, f"the ephemeris {eph_path} is missing; the export never downloads it")
        try:
            eph = sky_ephemeris.load_ephemeris(eph_path.parent)
            eph_sha = _file_sha256(eph_path)
        except (OSError, ValueError, sky_ephemeris.EphemerisError) as exc:
            raise ExportError(4, f"the ephemeris could not be loaded: {exc}") from exc
    days = pd.date_range(pd.Timestamp(t0), pd.Timestamp(t1), freq="D", inclusive="left", name="ts_utc").as_unit("ns")
    with stage("sky context"):
        ctx = rules.build_sky_context(eph, days, rule_set.rules)
    with stage("positions"):
        positions: dict[tuple[str, str], pd.DataFrame] = {}
        for rule in rule_set.rules:
            sig = rules.positions(rule, days, ctx)
            for sym in cfg.assets:
                positions[(rule.id, sym)] = sig.to_positions_frame()
    with stage("dev report"):
        msource = {"path": cfg.machine_results, "sha256": msha} if mpayload is not None else None
        try:
            dev = stats(report.DevInputs(ohlcv=ohlcv, funding=funding, positions=positions, rules_path=cfg.rules_path,
                                         rules_sha256=sha256_hex(raw), machine_verdicts=mverdicts,
                                         machine_source=msource))
        except ValueError as exc:
            if mpayload is None:
                raise
            raise ExportError(4, f"the machine-dev results do not fit this report: {exc}") from exc
    mach = None
    if mpayload is not None:
        with stage("machine"):
            mach = machine_inputs(cfg, mpayload, msha, eph, days, ohlcv)
    with stage("sky snapshots"):
        sky_years = {y: sky_year_lons(eph, y) for y in cfg.sky_years}
    with stage("sky chart"):
        try:
            cat = read_catalogue(repo_root / CATALOGUE_DIR)
        except (OSError, ValueError) as exc:
            raise ExportError(4, f"the star catalogue {CATALOGUE_DIR} could not be read: {exc}") from exc
        instants = [d.to_pydatetime() for d in days]
        sky_chart = SkyChartInputs(
            **cat, body_lats={b: np.asarray(sky.ecliptic_latitudes(eph, b, instants)) for b in CHART_BODIES})
    with stage("event longitudes"):
        ids: dict[str, tuple[datetime, tuple[str, ...]]] = {}
        for e in _selected_events(cfg, ctx.events, ctx.pairs):
            ids[e.event_id] = (e.ts_utc, tuple(e.bodies))
        for f in positions.values():
            for x in f["reason_event_id"].tolist():
                if isinstance(x, str) and x not in ids:
                    _, _, bodies, ts, _ = describe_event_id(x)
                    ids[x] = (ts, tuple(bodies))
        lons = event_longitudes(eph, [(k, ts, b) for k, (ts, b) in sorted(ids.items())])
    return BuildInputs(
        config=cfg, rule_set=rule_set, rules_bytes_sha256=sha256_hex(raw), sources=sources,
        sources_sha256=sha256_hex(src_bytes), ohlcv=ohlcv, funding=funding, positions=positions,
        events=tuple(ctx.events), rule_pairs=tuple(ctx.pairs), event_lons=lons, sky_years=sky_years,
        dev_report=dev, reference=reference, reference_sha256=ref_sha, market_files=files,
        ephemeris_sha256=eph_sha, versions=_versions(), sky_chart=sky_chart, machine=mach, final=fin,
    )


def machine_inputs(cfg: BuildConfig, payload: Mapping[str, Any], sha: str, eph: Any, days: pd.DatetimeIndex,
                   ohlcv: Mapping[str, pd.DataFrame]) -> MachineInputs:
    """Regenerate the Machine from the sky (design R27) and check it against the committed machine-dev results.

    The features, walk-forward, in-sample tree and the first ``cloud_n_curves`` Null draws of each Test are
    recomputed through the machine module exactly as ``machine-dev`` computed them (same events span, labels,
    plan, seeds and numerators). Any code that differs from the stored codes stops the export (code 6).
    """
    from astral_autopsy import machine

    margin = timedelta(days=machine.ECLIPSE_MARGIN_DAYS)
    first_tau = days[0].to_pydatetime() + timedelta(days=1)
    last_tau = days[-1].to_pydatetime() + timedelta(days=1)
    events = sky.detect(eph, first_tau - margin, last_tau + margin)
    X = machine.sky_features(eph, days, events)
    positions, in_sample, clouds = {}, {}, {}
    for a in cfg.assets:
        block = payload["machine"][a]
        y = machine.labels(ohlcv[a])
        wf = machine.walk_forward(X, y)
        if wf.codes.tolist() != block["walk_forward"]["codes"]:
            raise ExportError(6, f"{a}: the regenerated walk-forward differs from {cfg.machine_results}")
        positions[a] = machine.to_signal(wf, days).to_positions_frame()
        ins = machine.in_sample(X, y)
        if ins.codes.tolist() != block["in_sample"]["codes"]:
            raise ExportError(6, f"{a}: the regenerated in-sample tree differs from {cfg.machine_results}")
        in_sample[a] = ins.signal.to_positions_frame()
        for mode in cfg.modes:
            null = block["verdicts"][mode]["null"]
            n = min(cfg.cloud_n_curves, len(null["sharpes"]))
            codes, _ = machine.null_codes(X, y, np.asarray(null["offsets"][:n], dtype=np.int64))
            clouds[f"{a}|{mode}"] = report._ro(codes)
    return MachineInputs(payload=payload, sha256=sha, path=str(cfg.machine_results), positions=positions,
                         in_sample_positions=in_sample, cloud_codes=clouds, sklearn_version=machine.SKLEARN_VERSION)


def read_catalogue(folder: Path) -> dict[str, Any]:
    """The vendored d3-celestial files (``SkyChartInputs`` fields except ``body_lats``).

    ``catalogue_sha256`` is the sha256 of the canonical JSON of ``[[file name, sha256 of its bytes], ...]``
    in ``CATALOGUE_FILES`` order.
    """
    folder = Path(folder)
    raw = {name: (folder / name).read_bytes() for name in CATALOGUE_FILES}
    docs = {name: json.loads(raw[name]) for name in CATALOGUE_FILES if name.endswith(".json")}
    return {
        "stars": docs["stars.6.json"], "lines": docs["constellations.lines.json"], "names": docs["constellations.json"],
        "licence": raw["LICENSE"],
        "catalogue_sha256": sha256_hex(canonical_json([[n, sha256_hex(raw[n])] for n in CATALOGUE_FILES])),
    }


FORBIDDEN_OUT_DIRS = ("data/sample", ".kiro", "results", "rules", "src", "tests", "docs")


def _inside(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def check_out_dir(out: Path) -> Path:
    """Resolve ``--out``; refuse (code 2) inside a protected directory of the repository or the working dir."""
    target = Path(out).resolve()
    for base in (REPO_ROOT, Path.cwd().resolve()):
        for rel in FORBIDDEN_OUT_DIRS:
            if _inside(target, (base / rel).resolve()):
                raise ExportError(2, f"--out {out} lies inside {rel}/, which the export must never write to")
    return target


def _present_files(out: Path) -> list[str]:
    if not out.exists():
        return []
    if not out.is_dir():
        raise ExportError(2, f"--out {out} is not a directory")
    return sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file() and p.name != ".gitkeep")


def _owned_files(out: Path) -> tuple[list[str], set[str]]:
    """(foreign files, files listed by the previous non-fixture manifest)."""
    present = _present_files(out)
    if not present:
        return [], set()
    listed: set[str] = set()
    man = out / "manifest.json"
    if man.is_file():
        try:
            doc = json.loads(man.read_bytes())
        except ValueError:
            return present, set()
        if not isinstance(doc, dict) or doc.get("schema") != SCHEMA_MANIFEST or doc.get("fixture") is not False:
            raise ExportError(2, f"{man} was not written by a non-fixture export run; refusing to overwrite {out}")
        listed = {f["path"] for f in doc.get("files", []) if isinstance(f, dict) and isinstance(f.get("path"), str)}
    owned = listed | ({"manifest.json"} if listed or man.is_file() else set())
    return [p for p in present if p not in owned], listed


def preflight_out(out: Path) -> Path:
    """Refuse a protected or foreign-occupied ``--out`` before any work (Req 1.4, 1.5)."""
    target = check_out_dir(out)
    foreign, _ = _owned_files(target)
    if foreign:
        raise ExportError(2, f"{out} holds files the export did not write: {foreign}")
    return target


def _write_atomic(target: Path, data: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=target.parent)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.replace(tmp, target)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def publish(files: Mapping[str, bytes], out: Path) -> None:
    """Atomic writes in sorted path order, ``manifest.json`` last; then remove only stale listed files (Req 16)."""
    target = check_out_dir(out)
    if "manifest.json" not in files or any(schema_for(p) is None for p in files):
        raise ExportError(7, "publish needs a complete file set with known paths")
    foreign, old = _owned_files(target)
    if foreign:
        raise ExportError(2, f"{out} holds files the export did not write: {foreign}")
    target.mkdir(parents=True, exist_ok=True)
    for path in sorted(p for p in files if p != "manifest.json"):
        _write_atomic(target / path, files[path])
    _write_atomic(target / "manifest.json", files["manifest.json"])
    for path in sorted(old - set(files)):
        f = target / path
        if f.is_file() and _inside(f.resolve(), target):
            f.unlink()
            d = f.parent
            while d != target and _inside(d, target) and not any(d.iterdir()):
                d.rmdir()
                d = d.parent


def check(files: Mapping[str, bytes], out: Path) -> list[Problem]:
    """Compare the in-memory files with ``out`` byte for byte; writes nothing (Req 1.7)."""
    target = Path(out).resolve()
    present = set(_present_files(target)) if target.exists() else set()
    problems = []
    for p in sorted(present - set(files)):
        problems.append(Problem("check", p, "file in the out directory is not produced by this export"))
    for p in sorted(set(files) - present):
        problems.append(Problem("check", p, "file is missing from the out directory"))
    for p in sorted(present & set(files)):
        if (target / p).read_bytes() != files[p]:
            problems.append(Problem("check", p, "bytes differ"))
    return problems


# =============================================================================== the menu of beliefs (act 5b)
#
# menu spec, design "Amendment of 2026-12-03". ``menu_files`` turns a menu results mapping
# (results/menu-<date>.json, written by ``python -m astral_autopsy menu``) into the menu's static files. It is
# not called by ``build`` until a real menu results file exists, so every existing output stays byte-identical.
# Every number in a text passes a Display formatter first; no text uses winner language (menu Req 7.6).

MENU_INDEX_SCHEMA = "astral-autopsy/menu-index"
MENU_COMBO_SCHEMA = "astral-autopsy/combo"
# Provisional (menu design "Sizes"); replaced by the first real menu export's measured size + 25 %, rounded up.
MENU_BUDGETS: tuple[tuple[str, int, int], ...] = (
    # First real menu export (run 2, 2026-12-03): index 118 070 / 9 902 B; largest Combo 71 644 / 22 044 B (c456),
    # median 29 393 / 9 614 B; plus 25 %, rounded up to the next KB.
    (r"menu/index\.json", 145, 13),
    (r"menu/combos/c\d{3}\.json", 88, 27),
)
MENU_FORBIDDEN_WORDS: tuple[str, ...] = (
    "best", "winner", "winners", "winning", "wins", "won", "champion", "top", "strongest", "outperform",
    "outperforms", "outperformed",
)
_MENU_FORBIDDEN_RE = [(w, re.compile(r"(?<!\w)" + re.escape(w) + r"(?!\w)", re.IGNORECASE)) for w in MENU_FORBIDDEN_WORDS]
MENU_BROWSING_SENTENCE = "A low p-value found by browsing is a reason for a new pre-registered test, not evidence."
MENU_MAPPING_LABELS = {
    "long-in": "LONG while it lasts, FLAT otherwise",
    "short-in": "SHORT while it lasts, FLAT otherwise",
    "long-in-short-out": "LONG while it lasts, SHORT otherwise",
    "short-in-long-out": "SHORT while it lasts, LONG otherwise",
}
MENU_ASSET_LABELS = {"BTCUSDT": "Bitcoin (BTCUSDT)", "ETHUSDT": "Ether (ETHUSDT)"}
MENU_UNAVAILABLE_TEXTS = {
    "spot_never_holds": "Spot mode cannot hold SHORT: every SHORT day is held FLAT, so this rule would never hold "
                        "a position.",
    "spot_same_as": "In spot mode SHORT is held FLAT, so this is the same rule as \"{other_label}\".",
    "same_as": "This gives exactly the same daily positions as \"{other_label}\".",
    "too_rare": "This sky state occurs on too few days in 2020–2023 for Chance to be measured.",
    "too_common": "This sky state lasts through almost all of 2020–2023, so the rule would barely change position.",
}
_MENU_T = {
    "caveat": (
        "This menu holds {n} rules you can test. None was pre-registered, none is in the Holm family, and none "
        "receives a verdict. If no sky state carried any information about prices, about {expected} of these {n} "
        "rules would still show a p-value below 0.05 in 2020–2023 by chance alone; {observed} do. The rules "
        "overlap heavily (a LONG rule and its SHORT mirror, Bitcoin and Ether, a Moon quarter inside a Moon half), "
        "so the real count of chance hits can be far above or below {expected}. No correction across all {n} rules "
        "could ever pass: Holm's first step would need a p-value below 0.05/{n}, and the smallest p-value a menu "
        "rule can reach is {min_p}. " + MENU_BROWSING_SENTENCE
    ),
    "status": "Autopsy notes, not verdicts: each rule here is compared with {n_null} shifted calendars of itself on "
              "2020–2023 prices.",
    "heading": "Autopsy notes: {combo_label}, 1x",
    "verdict": "Chosen from a menu of {n} rules; not pre-registered and not in the Holm family, so it receives no "
               "verdict. Its Sharpe of {sharpe} beat {beats} of {n_null} shifted calendars (uncorrected p = {p}).",
    "untestable": "Chosen from a menu of {n} rules; not pre-registered and not in the Holm family, so it receives "
                  "no verdict. Its positions never change in 2020–2023, so Chance cannot be measured.",
    "twin": "These are exactly the positions of the pre-registered rule \"{rule_name}\"; the numbers shown are that "
            "rule's, and its certificate in the Autopsy is the one that counts.",
    "spot_note": "In spot mode its SHORT windows are held FLAT.",
    "twin_test": "For 2024 to 2026 the Autopsy shows the same positions against every admissible shifted calendar, "
                 "and this block against {n_null} of them, so the two medians can differ slightly.",
    "pick_heading": "The menu's smallest p-value",
    "before_reveal": "This rule was not chosen by its stars. It was found by browsing {n} menu rules for the "
                     "smallest p-value in 2020–2023, and about {expected} of those {n} rules would show a p-value "
                     "below 0.05 by chance alone. " + MENU_BROWSING_SENTENCE + " Its unseen years, 2024 to 2026, "
                     "follow.",
    "test_sealed": "The years 2024 to 2026 are sealed for this rule.",
    "test_block": "Its Sharpe went from {dev_sharpe} in 2020–2023 to {sharpe} in the unseen years 2024 to 2026; "
                  "{money} It{still} sits{little} {side} the median of its own {n_null} shifted calendars ({median}). "
                  "This is a description, not a verdict: no p-value and no correction is computed for these years.",
    "test_money_lost": "over those years it lost money: the account ended below its starting stake.",
    "test_money_made": "over those years the account ended above its starting stake.",
    "test_money_flat": "over those years the account ended at its starting stake.",
    "sun_calendar": "\"{label}\" is a calendar, not a moving sky event: the Sun is in these signs on about the same "
                    "dates every year ({seasons}). The menu's Sun-sign states are seasons.",
    "test_untestable": "In the unseen years 2024 to 2026 its positions never change, so there is no Chance median "
                       "to compare with.",
    # The export's detection templates with the Holm clause replaced (menu design "Combo certificate", m = 1)
    "detection_permutation": (
        "This autopsy cannot see wounds smaller than {d}: with {n_active} active days and this Chance spread, a "
        "smaller true edge would on average fall short of an uncorrected p below 0.05."
    ),
    "detection_analytic": _T["detection_analytic"],
    "detection_none": _T["detection_none"],
}


def menu_forbidden_in(text: str) -> list[str]:
    """Forbidden phrases (export list) and winner words (menu list) found in ``text``."""
    return forbidden_in(text) + [w for w, rx in _MENU_FORBIDDEN_RE if rx.search(text)]


def _menu_render(key: str, **values: str) -> str:
    for name, v in values.items():
        if not isinstance(v, str):
            raise TypeError(f"menu template {key!r}: value {name!r} must be a str, got {type(v).__name__}")
    need = {f for _, f, _, _ in string.Formatter().parse(_MENU_T[key]) if f}
    if need != set(values):
        raise KeyError(f"menu template {key!r}: needs {sorted(need)}, got {sorted(values)}")
    text = _MENU_T[key].format(**values)
    bad = menu_forbidden_in(text)
    if bad:
        raise ValueError(f"menu template {key!r}: forbidden wording {bad!r}")
    return text


def _menu_label(states: Mapping[str, Mapping[str, str]], key: str) -> str:
    s, mp, a, mode = key.split("|")
    return f"{states[s]['label']} · {MENU_MAPPING_LABELS[mp]} · {MENU_ASSET_LABELS[a]} · {mode}"


_ELEMENT_SIGNS = {"fire": "fire", "earth": "earth", "air": "air", "water": "water", "cardinal": "cardinal",
                  "fixed": "fixed", "mutable": "mutable"}
_MENU_SEANCE_FIXED: Mapping[str, tuple[str, str]] = {
    "waxing-moon": ("The Moon grows from darkness toward full", "The Moon wanes from full toward darkness"),
    "waning-moon": ("The Moon wanes from full toward darkness", "The Moon grows from darkness toward full"),
    "moon-new-to-first-quarter": ("A thin new Moon is born", "The young Moon reaches its first quarter"),
    "moon-first-quarter-to-full": ("The half Moon swells toward fullness", "The Moon reaches its fullness"),
    "moon-full-to-last-quarter": ("The full Moon begins to wane", "The waning Moon halves its face"),
    "moon-last-quarter-to-new": ("The Moon fades toward its darkest night", "The Moon is reborn"),
    "bright-moon": ("The Moon shows more light than dark", "The Moon turns more dark than light"),
    "dark-moon": ("The Moon turns more dark than light", "The Moon shows more light than dark"),
    "new-moon-days": ("The Moon hides its face, newly born", "The new Moon's night has passed"),
    "full-moon-days": ("The full Moon stares down", "The full Moon's night has passed"),
    "mercury-retrograde": ("Mercury halts and walks backward across the sky", "Mercury walks forward again"),
    "mercury-direct": ("Mercury walks forward again", "Mercury halts and walks backward across the sky"),
    "mercury-stations": ("Mercury stands still and trembles", "Mercury moves on"),
    "lunar-eclipse-window": ("The Earth's shadow gathers around the Moon", "The shadow lifts from the Moon"),
    "venus-jupiter-conjunction": ("Venus and Jupiter, the two benefics, embrace", "Venus and Jupiter part"),
    "venus-jupiter-harmonious": ("Venus and Jupiter greet each other in harmony", "The benefics' greeting fades"),
    "venus-jupiter-hard": ("Venus and Jupiter glare across the sky", "The benefics' quarrel fades"),
    "mars-saturn-conjunction": ("Mars and Saturn, the two malefics, embrace", "Mars and Saturn part"),
    "mars-saturn-harmonious": ("Mars and Saturn, the two malefics, greet each other", "Mars and Saturn part"),
    "mars-saturn-hard": ("Mars and Saturn, the two malefics, lock in a hard aspect", "Mars and Saturn part"),
    "jupiter-saturn-conjunction": ("Jupiter and Saturn, the great slow lords, meet", "Jupiter and Saturn part"),
}


def menu_seance_phrases(state_id: str) -> tuple[str, str]:
    """The state's (in, out) séance phrases (menu design "Sky states"); no digits, fixed in code."""
    if state_id in _MENU_SEANCE_FIXED:
        return _MENU_SEANCE_FIXED[state_id]
    body, _, rest = state_id.partition("-")
    if rest == "retrograde":
        name = BODY_NAMES[body]
        return f"{name} halts and walks backward across the sky", f"{name} walks forward again"
    if body in ("sun", "moon") and rest in _ELEMENT_SIGNS:
        who = "The Sun" if body == "sun" else "The Moon"
        return f"{who} walks the {rest} signs", f"{who} leaves the {rest} signs"
    raise KeyError(f"no séance phrases for menu state {state_id!r}")


def _menu_seance_line(phrase: str, code: int) -> str:
    return phrase + (_BUY if code > 0 else _SELL)


def menu_event_label(event_id: str, orb: float) -> tuple[str, str, bool]:
    """(ts_utc, label, synthetic) of a trade reason id: sky event, aspect window or retrograde window."""
    if event_id.startswith("retrograde_window:"):
        _, body, side, stamp = event_id.split(":")
        ts = datetime.strptime(stamp, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
        name = BODY_NAMES[body]
        label = (f"{name} turns backward in the sky (the daily motion changed direction on this day; the exact "
                 "station time is not computed)" if side == "start" else
                 f"{name} turns forward again (the daily motion changed direction on this day; the exact station "
                 "time is not computed)")
        return fmt_instant(ts), label, True
    kind, subtype, bodies, ts, synthetic = describe_event_id(event_id)
    if not synthetic and kind in ("moon_sign_ingress", "sun_ingress"):
        who = "The Moon" if kind == "moon_sign_ingress" else "The Sun"
        return fmt_instant(ts), f"{who} enters {subtype.capitalize()}", False
    return fmt_instant(ts), event_label(kind, subtype, bodies, synthetic=synthetic, orb=orb if synthetic else None), synthetic


def menu_detection(det: Mapping[str, Any]) -> dict[str, Any]:
    """A Combo's descriptive detection limit (m = 1) as certificate fields, from the numbers that
    ``report.detection_limits`` stored in the menu results; the headline rule is ``resolve_detection``'s."""
    if int(det["m"]) != 1:
        raise ExportError(4, f"menu detection limit has m = {det['m']}, the pre-registration fixes m = 1")
    kind, value, _ = resolve_detection(det["headline"], det["mde_perm"], det["mde_analytic"], det["reasons"])
    d = fmt_detection(value) if value is not None else None
    n_active = fmt_int(int(det["n_active"]))
    if kind == "permutation":
        text = _menu_render("detection_permutation", d=d or "", n_active=n_active)
    elif kind == "analytic":
        text = _menu_render("detection_analytic", d=d or "", n_active=n_active)
    else:
        text = _menu_render("detection_none")
    return {"detection_display": d, "detection_kind": kind, "detection_m_display": fmt_int(1),
            "detection_n_active_display": n_active, "detection_text": text}


def _menu_trades_events(d: Mapping[str, Any], state: str, mapping: str, orb: float
                        ) -> tuple[dict[str, Any], dict[str, Any], list[str]]:
    tr = d["trades"]
    ids = sorted({e for e in tr["entry_event"] if e}, key=lambda e: (menu_event_label(e, orb)[0], e))
    meta = [menu_event_label(e, orb) for e in ids]
    labels = list(dict.fromkeys(m[1] for m in meta))
    events = {"ts_utc": [m[0] for m in meta], "label": [labels.index(m[1]) for m in meta],
              "synthetic": [m[2] for m in meta], "labels": labels}
    pos_of = {e: i for i, e in enumerate(ids)}
    on_code = {"LONG": 1, "FLAT": 0, "SHORT": -1}[_MENU_MAPPING_ON[mapping]]
    p_in, p_out = menu_seance_phrases(state)
    lines: list[str] = []
    seance = []
    for code in tr["position"]:
        line = _menu_seance_line(p_in if code == on_code else p_out, code)
        if line not in lines:
            lines.append(line)
        seance.append(lines.index(line))
    trades = {"n": int(tr["n"]), "position": list(tr["position"]), "entry_day": list(tr["entry_day"]),
              "exit_day": list(tr["exit_day"]), "event": [pos_of.get(e) if e else None for e in tr["entry_event"]],
              "seance": seance, "pnl_display": [fmt_signed_pct(x) for x in tr["pnl"]],
              "funding_display": [fmt_signed_pct(x) for x in tr["funding"]],
              "costs_display": [fmt_pct(x) for x in tr["costs"]], "exit_reason": list(tr["exit_reason"]),
              "units_text": "Trade figures are at 1x, as fractions of equity at entry."}
    return trades, events, lines


_MENU_MAPPING_ON = {"long-in": "LONG", "short-in": "SHORT", "long-in-short-out": "LONG", "short-in-long-out": "SHORT"}


def _menu_cloud(d: Mapping[str, Any], bh: Mapping[str, Any]) -> dict[str, Any]:
    c = d["cloud"]
    eq_idx = d["equity"]["day_index"]
    one = d["equity"]["milli"]["1"]
    at = {i: v for i, v in zip(eq_idx, one)}
    oracle = [at[i] for i in c["day_index"]]
    allv = [v for row in c["curves_milli"] for v in row] + oracle + list(bh["milli"])
    pos = [v for v in allv if v > 0] or [1]
    return {"n_curves": len(c["curves_milli"]), "of": int(d["n_null"]), "step_days": 14, "day_index": c["day_index"],
            "offsets": c["offsets"], "curves_milli": c["curves_milli"], "oracle_milli": oracle,
            "buy_and_hold_milli": list(bh["milli"]), "extent_milli": [min(pos), max(allv)]}


# The Sun's sign dates (tropical zodiac, any year, to within a day or two): a calendar, used only in words.
SUN_SIGN_SEASONS = {
    "Aries": "late March–April", "Taurus": "late April–May", "Gemini": "late May–June",
    "Cancer": "late June–July", "Leo": "late July–August", "Virgo": "late August–September",
    "Libra": "late September–October", "Scorpio": "late October–November", "Sagittarius": "late November–December",
    "Capricorn": "late December–January", "Aquarius": "late January–February", "Pisces": "late February–March",
}


def _menu_sun_calendar(state: Mapping[str, Any]) -> str | None:
    """For a Sun-sign state, the sentence that says it is a calendar; ``None`` for every other state.

    The signs are read from the state's pre-registered help text ("... (Aries, Cancer, Libra, Capricorn) ...").
    """
    if state.get("group") != "sun_signs":
        return None
    m = re.search(r"\(([^)]*)\)", state["help_text"])
    signs = [x.strip() for x in m.group(1).split(",")] if m else []
    if not signs or any(x not in SUN_SIGN_SEASONS for x in signs):
        raise ExportError(f"menu: cannot read the Sun signs of state {state['id']!r} from its help text")
    return _menu_render("sun_calendar", label=state["label"], seasons=", ".join(SUN_SIGN_SEASONS[x] for x in signs))


def _menu_test_out(test: Mapping[str, Any] | None, dev_sharpe: float | None = None,
                   dev_side: str | None = None) -> dict[str, Any]:
    if test is None:
        return {"status": "sealed", "text": _menu_render("test_sealed")}
    if test["untestable"]:
        return {"status": "computed", "vs_median": None, "sharpe_display": fmt_sharpe(test["sharpe"]),
                "text": _menu_render("test_untestable"), "equity": test["equity"]}
    return {"status": "computed", "vs_median": test["vs_median"], "sharpe_display": fmt_sharpe(test["sharpe"]),
            "dev_sharpe_display": fmt_sharpe(dev_sharpe) if dev_sharpe is not None else None,
            "null_median_display": fmt_sharpe(test["null_median"]), "n_null_display": fmt_int(int(test["n_null"])),
            "equity": test["equity"],
            "text": _menu_render(
                "test_block", sharpe=fmt_sharpe(test["sharpe"]), side=test["vs_median"],
                dev_sharpe=fmt_sharpe(dev_sharpe) if dev_sharpe is not None else "—",
                money=_menu_render(_menu_money_key(test)),
                still=" still" if dev_side is not None and dev_side == test["vs_median"] else "",
                little=" a little" if abs(float(test["sharpe"]) - float(test["null_median"])) < 0.1 else "",
                n_null=fmt_int(int(test["n_null"])), median=fmt_sharpe(test["null_median"]))}


def _menu_money_key(test: Mapping[str, Any]) -> str:
    """Whether the 1x account ended below, above or at its stake over the test years (from the exported curve)."""
    end = int(test["equity"]["milli"]["1"][-1])
    return "test_money_lost" if end < 1000 else "test_money_made" if end > 1000 else "test_money_flat"


def menu_files(results: Mapping[str, Any], *, build_id: str, menu_sha256: str, preregistered_on: str,
               rule_names: Mapping[str, str] | None = None, orb: float = 3.0) -> dict[str, bytes]:
    """``{"menu/index.json": bytes, "menu/combos/<id>.json": bytes, ...}`` from a menu results mapping."""
    states = {s["id"]: s for s in results["states"]}
    grid_ = results["grid"]
    mt = results["multiple_testing"]
    n_txt = fmt_int(int(mt["n"]))
    num, _, den = str(mt["expected"]).partition("/")
    expected_txt = fmt_num(float(Fraction(int(num), int(den or 1))), 1)
    n_null_txt = fmt_int(int(mt["n_null"]))
    min_p = mt.get("min_p")
    min_p_txt = fmt_p(0, int(round(1 / min_p)) - 1) if min_p else fmt_p(0, int(mt["n_null"]))
    caveat = _menu_render("caveat", n=n_txt, expected=expected_txt, observed=fmt_int(int(mt["observed"])),
                          min_p=min_p_txt)
    tests = results.get("test") if isinstance(results.get("test"), Mapping) else {}
    files: dict[str, bytes] = {}
    combos_idx = {}
    for c in grid_["combos"]:
        d = results["dev"][c["key"]]
        label = _menu_label(states, c["key"])
        if d["untestable"]:
            verdict = _menu_render("untestable", n=n_txt)
        else:
            verdict = _menu_render("verdict", n=n_txt, sharpe=fmt_sharpe(d["metrics"]["sharpe"]),
                                   beats=fmt_int(int(d["beats"])), n_null=fmt_int(int(d["n_null"])),
                                   p=fmt_p(int(d["k"]), int(d["n_null"])))
        if c["mode"] == "spot" and c["mapping"] == "short-in-long-out":
            verdict += " " + _menu_render("spot_note")
        if c["twin_of"]:
            rid = c["twin_of"].split("|")[1]
            verdict += " " + _menu_render("twin", rule_name=(rule_names or {}).get(rid, rid))
            if tests.get(c["key"]) is not None:
                verdict += " " + _menu_render("twin_test", n_null=fmt_int(int(tests[c["key"]]["n_null"])))
        s, mp, a, mode = c["key"].split("|")
        trades, events, seance_texts = _menu_trades_events(d, s, mp, orb)
        cert_displays = {"n_display": n_txt, "sharpe_display": fmt_sharpe(d["metrics"]["sharpe"]),
                         "beats_display": fmt_int(int(d["beats"])), "n_null_display": fmt_int(int(d["n_null"])),
                         "p_display": None if d["untestable"] else fmt_p(int(d["k"]), int(d["n_null"])),
                         **menu_detection(d["detection"])}
        if tests.get(c["key"]) is not None:
            cert_displays["test_n_null_display"] = fmt_int(int(tests[c["key"]]["n_null"]))
        doc = {
            "schema": MENU_COMBO_SCHEMA, "schema_version": 1, "build_id": build_id, "key": c["key"], "id": c["id"],
            "rule_id": f"menu-{s}-{mp}", "twin_of": c["twin_of"],
            "labels": {"state": states[s]["label"], "state_help_text": states[s]["help_text"],
                       "state_calendar_text": _menu_sun_calendar(states[s]),
                       "mapping": MENU_MAPPING_LABELS[mp], "asset": MENU_ASSET_LABELS[a], "mode": mode, "combo": label},
            "dev": {
                "period": "dev", "start_day": "2020-01-01", "n_days": int(d["metrics"]["n_days"]) + 1,
                "rule_positions": d["codes_rle"], "held": d["held_rle"], "spot_mapped": mode == "spot",
                "leverages": sorted(d["equity"]["milli"]), "equity": d["equity"],
                "liquidation_days": d["liquidation_days"],
                "sharpe_display": fmt_sharpe(d["metrics"]["sharpe"]),
                "trades": trades, "events": events, "seance_texts": seance_texts,
                "chance": {"method": d["null_method"], "n_null": int(d["n_null"]),
                           "n_admissible": int(d["n_admissible"]),
                           "sharpes": [q(x, 3) for x in d["null_sharpes"]],
                           "median_display": None if d["null_median"] is None else fmt_sharpe(d["null_median"]),
                           "p_display": None if d["untestable"] else fmt_p(int(d["k"]), int(d["n_null"])),
                           "untestable": bool(d["untestable"]),
                           "cloud": _menu_cloud(d, results["buy_and_hold"][f"{a}|{mode}"])},
                "certificate": {"status": "descriptive", "in_family": False, "holm_pass": None, "p_holm": None,
                                "alive": None, "heading": _menu_render("heading", combo_label=label),
                                "verdict": verdict, **cert_displays},
                "multiple_testing": {"text": caveat, "n_display": n_txt, "expected_display": expected_txt,
                                     "observed_display": fmt_int(int(mt["observed"])), "min_p_display": min_p_txt},
            },
            "test": _menu_test_out(
                tests.get(c["key"]), None if d["untestable"] else float(d["metrics"]["sharpe"]),
                None if d["untestable"] or d["null_median"] is None
                else ("above" if float(d["metrics"]["sharpe"]) > float(d["null_median"]) else "below")),
        }
        path = f"menu/combos/{c['id']}.json"
        files[path] = canonical_json(doc)
        combos_idx[c["key"]] = {"id": c["id"], "path": path, "twin_of": c["twin_of"], "untestable": c["untestable"]}
    unavailable = {}
    for key, u in grid_["unavailable"].items():
        other = u.get("same_as")
        tmpl = MENU_UNAVAILABLE_TEXTS[u["code"]]
        unavailable[key] = {"code": u["code"], "same_as": other,
                            "text": tmpl.format(other_label=_menu_label(states, other)) if other else tmpl}
    pick = results.get("pick")
    pick_out = None
    if pick is not None:
        d = results["dev"][pick["key"]]
        pick_out = {"key": pick["key"], "id": pick["id"], "heading": _menu_render("pick_heading"),
                    "p_display": fmt_p(int(d["k"]), int(d["n_null"])), "caveat_text": MENU_BROWSING_SENTENCE,
                    "n_display": n_txt, "expected_display": expected_txt,
                    "before_reveal_text": _menu_render("before_reveal", n=n_txt, expected=expected_txt),
                    "calendar_text": _menu_sun_calendar(states[pick["key"].split("|")[0]])}
    index = {
        "schema": MENU_INDEX_SCHEMA, "schema_version": 1, "build_id": build_id, "menu_sha256": menu_sha256,
        "preregistered_on": preregistered_on,
        "groups": [{"id": g} for g in dict.fromkeys(s["group"] for s in results["states"])],
        "dimensions": [
            {"id": "sky_state", "label": "Sky state",
             "options": [{"id": s["id"], "label": s["label"], "help_text": s["help_text"], "group": s["group"]}
                         for s in results["states"]]},
            {"id": "mapping", "label": "Position while the state lasts",
             "options": [{"id": k, "label": v} for k, v in MENU_MAPPING_LABELS.items()]},
            {"id": "asset", "label": "Asset", "options": [{"id": k, "label": v} for k, v in MENU_ASSET_LABELS.items()]},
            {"id": "mode", "label": "Mode", "options": [{"id": "spot", "label": "spot"},
                                                        {"id": "futures", "label": "futures"}]},
        ],
        "combos": combos_idx, "unavailable": unavailable,
        "multiple_testing": {"n": int(mt["n"]), "n_display": n_txt, "expected_display": expected_txt,
                             "observed": int(mt["observed"]), "observed_display": fmt_int(int(mt["observed"])),
                             "min_p_display": min_p_txt, "n_null": int(mt["n_null"]), "n_null_display": n_null_txt,
                             "text": caveat},
        "status_text": _menu_render("status", n_null=n_null_txt), "n_null_display": n_null_txt,
        "pick": pick_out,
    }
    files["menu/index.json"] = canonical_json(index)
    return dict(sorted(files.items()))


# ------------------------------------------------------------------ menu: inputs, validation, build wiring (run 2)

MENU_RESULTS_PATH = "results/menu-2026-12-03.json"
MENU_TEST_RESULTS_PATH = "results/menu-2026-12-03-test.json"
MENU_DEV_DAYS = 1461
# First real build with the menu (run 2): manifest 100 853 / 29 387 B, plus 25 %, rounded up to the next KB.
MENU_MANIFEST_BUDGET = (124, 36)
_MENU_TEXT_KEYS = ("text", "verdict", "heading", "before_reveal_text", "caveat_text", "units_text")


@dataclass(frozen=True)
class MenuInputs:
    results: Mapping[str, Any]
    sha256: str
    test_sha256: str | None
    menu_sha256: str
    preregistered_on: str
    orb: float


def load_menu(repo_root: Path | None = None) -> MenuInputs | None:
    """None when there is no menu results file (the build is then unchanged); else the results, with the
    test-period blocks merged in when the gated test file exists and names these development results."""
    from astral_autopsy import menu

    root = REPO_ROOT if repo_root is None else Path(repo_root)
    path = root / MENU_RESULTS_PATH
    if not path.exists():
        return None
    raw = path.read_bytes()
    res = dict(json.loads(raw.decode("utf-8")))
    menu_raw = (root / menu.MENU_PATH).read_bytes()
    if res["meta"]["menu_sha256"] != sha256_hex(menu_raw):
        raise ExportError(4, f"{menu.MENU_PATH} differs from the one {MENU_RESULTS_PATH} was built from")
    spec = menu.parse_menu_file(menu_raw.decode("utf-8"), source=menu.MENU_PATH)
    tpath = root / MENU_TEST_RESULTS_PATH
    tsha = None
    if tpath.exists():
        traw = tpath.read_bytes()
        tdoc = json.loads(traw.decode("utf-8"))
        if tdoc["meta"]["dev_results"]["sha256"] != sha256_hex(raw):
            raise ExportError(4, f"{MENU_TEST_RESULTS_PATH} was not built from {MENU_RESULTS_PATH}")
        res["test"] = tdoc["test"]
        tsha = sha256_hex(traw)
    return MenuInputs(res, sha256_hex(raw), tsha, res["meta"]["menu_sha256"], spec.preregistered_on, spec.orb_deg)


def with_menu(files: Mapping[str, bytes], inputs: BuildInputs, m: MenuInputs) -> dict[str, bytes]:
    """The built files plus the menu files, with the manifest regenerated (same build_id; every other file's
    bytes unchanged). The manifest's availability says menu built and its inputs name the menu results."""
    bid = json.loads(files["manifest.json"])["build_id"]
    names = {r.id: rule_name(r.id) for r in inputs.rule_set.rules}
    out = {p: b for p, b in files.items() if p != "manifest.json"}
    out.update(menu_files(m.results, build_id=bid, menu_sha256=m.menu_sha256, preregistered_on=m.preregistered_on,
                          rule_names=names, orb=m.orb))
    entries = [{"path": p, "schema": schema_for(p), "schema_version": SCHEMA_VERSION, "bytes": len(out[p]),
                "sha256": sha256_hex(out[p])} for p in sorted(out)]
    payload = _manifest_payload(inputs, entries)
    payload["availability"] = {**payload["availability"], "menu": "built"}
    payload["inputs"] = {**payload["inputs"], "menu_results_sha256": m.sha256,
                         **({"menu_test_results_sha256": m.test_sha256} if m.test_sha256 else {})}
    out["manifest.json"] = canonical_json(_envelope(SCHEMA_MANIFEST, bid, payload))
    return dict(sorted(out.items()))


def _menu_allowed(node: Mapping[str, Any]) -> set[str]:
    out = set(TEXT_CONSTANTS)
    for k, v in node.items():
        if k.endswith("_display"):
            for s in (v if isinstance(v, list) else [v]):
                if isinstance(s, str):
                    out.update(numbers_in(s))
    return out


def menu_text_problems(files: Mapping[str, bytes]) -> list[Problem]:
    """Every number token in a menu text is a Display string of the object holding the text (or a fixed
    constant); séance lines have no digits; no forbidden or winner wording anywhere."""
    problems: list[Problem] = []

    def walk(path: str, node: Any, jp: str, labels: set[str]) -> None:
        if isinstance(node, dict):
            allowed = _menu_allowed(node) | labels
            for k, v in node.items():
                p = f"{jp}.{k}" if jp else k
                if isinstance(v, str):
                    bad = menu_forbidden_in(v)
                    if bad:
                        problems.append(Problem("text", path, f"{p}: forbidden wording {bad}"))
                    if (k in _MENU_TEXT_KEYS or k.endswith("_text")) and k != "help_text":  # help: rules/menu.yaml
                        extra = [t for t in numbers_in(v) if t not in allowed]
                        if extra:
                            problems.append(Problem("text", path, f"{p}: number(s) {extra} are not Display strings"))
                elif k == "seance_texts":
                    for i, s in enumerate(v):
                        if re.search(r"\d", s) or menu_forbidden_in(s) or ELLIPSIS not in s:
                            problems.append(Problem("text", path, f"{p}[{i}]: séance line {s!r}"))
                else:
                    walk(path, v, p, labels)
        elif isinstance(node, list):
            for i, v in enumerate(node):
                walk(path, v, f"{jp}[{i}]", labels)

    for path, raw in files.items():
        if not path.startswith("menu/"):
            continue
        doc = json.loads(raw)
        labels: set[str] = set()
        if isinstance(doc.get("labels"), dict):
            for s in doc["labels"].values():
                if isinstance(s, str):
                    labels.update(numbers_in(s))
        walk(path, doc, "", labels)
    return problems


_MENU_TEST_KEYS = {"status", "text", "vs_median", "sharpe_display", "null_median_display", "n_null_display",
                   "equity", "dev_sharpe_display"}


def menu_seal_scan(files: Mapping[str, bytes], T: int = MENU_DEV_DAYS) -> list[Problem]:
    """Development blocks hold only development days; a test block is sealed or the descriptive block (no p,
    rank, null values or verdict). Dates >= 2024-01-01 are allowed only in dev.events.ts_utc."""
    problems: list[Problem] = []

    def dates(node: Any, jp: str, path: str) -> None:
        if isinstance(node, dict):
            for k, v in node.items():
                dates(v, f"{jp}.{k}", path)
        elif isinstance(node, list):
            for i, v in enumerate(node):
                dates(v, f"{jp}[{i}]", path)
        elif isinstance(node, str):
            for d in DAY_RE.findall(node):
                if d >= "2024-01-01" and not re.fullmatch(r"\.dev\.events\.ts_utc\[\d+\]", jp):
                    problems.append(Problem("seal", path, f"{jp}: date {d} in a development block"))

    for path, raw in files.items():
        if not path.startswith("menu/combos/"):
            continue
        doc = json.loads(raw)
        dev = doc["dev"]
        dates(dev, ".dev", path)
        if dev["n_days"] != T:
            problems.append(Problem("seal", path, f"dev.n_days {dev['n_days']} != {T}"))
        for k in ("rule_positions", "held"):
            if _rle_total(dev[k]) != T:
                problems.append(Problem("seal", path, f"dev.{k} does not cover {T} days"))
        for k, idx in (("equity", dev["equity"]["day_index"]), ("cloud", dev["chance"]["cloud"]["day_index"])):
            if idx[-1] != T - 1:
                problems.append(Problem("seal", path, f"{k} day_index does not end at {T - 1}"))
        tr = dev["trades"]
        if any(x is not None and not 0 <= x < T for x in tr["entry_day"] + tr["exit_day"]):
            problems.append(Problem("seal", path, "a trade day lies outside the development days"))
        ev = dev["events"]
        if ev["ts_utc"] != sorted(ev["ts_utc"]):
            problems.append(Problem("seal", path, "events are not sorted and unique"))
        if any(e is not None and not 0 <= e < len(ev["ts_utc"]) for e in tr["event"]):
            problems.append(Problem("seal", path, "a trade names a missing event"))
        if len(dev["seance_texts"]) > 4:
            problems.append(Problem("seal", path, "more than four séance lines"))
        test = doc["test"]
        if test.get("status") == "sealed":
            continue
        extra = set(test) - _MENU_TEST_KEYS
        if test.get("status") != "computed" or extra:
            problems.append(Problem("seal", path, f"test block has fields {sorted(extra)} or a wrong status"))
    return problems


def menu_problems(files: Mapping[str, bytes]) -> list[Problem]:
    """Canonical bytes, texts, seal scan and Budgets of the menu files (validate covers every other file)."""
    problems: list[Problem] = []
    for p, b in files.items():
        if p.startswith("menu/") and b != canonical_json(json.loads(b)):
            problems.append(Problem("schema", p, "bytes are not the canonical serialisation"))
    problems += menu_text_problems(files)
    problems += menu_seal_scan(files)
    for p, raw, gz, braw, bgz in measure({k: v for k, v in files.items() if k.startswith("menu/") or
                                          k == "manifest.json"}):
        if p == "manifest.json":  # it lists the 481 menu files: its own Budget when the menu is built
            braw, bgz = MENU_MANIFEST_BUDGET[0] * KB, MENU_MANIFEST_BUDGET[1] * KB
        if braw is None:
            problems.append(Problem("budget", p, "no Budget is defined for this file type"))
        elif raw > braw or gz > bgz:
            problems.append(Problem("budget", p, f"raw {raw} B / gzip {gz} B exceeds the Budget {braw} B / {bgz} B"))
    return problems
