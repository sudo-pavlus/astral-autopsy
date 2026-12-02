"""The menu of beliefs (act 5b): sky states x mappings x assets x modes, each a descriptive Combo.

Entertainment and educational project. Not financial advice. There is no scientific evidence that
astrology predicts returns. Paper trading only: no exchange accounts, no API keys, no order endpoints.
Every menu result is descriptive: no Combo is in the Holm family and no Combo receives a verdict.

Pure except two I/O edges added by the amendment of 2026-12-03 (docs/preregistration-2026-12-03-menu.md):
``check_final_record`` (reads and hashes one file) and ``load_test_block_market`` (the gated test-period
loader, the only menu function that lifts the market Seal, and only after ``check_final_record``).

Design: ``.kiro/specs/menu/design.md``.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from fractions import Fraction
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from astral_autopsy import engine, market, report, rules, sky
from astral_autopsy.engine import EngineConfig

MENU_PATH = "rules/menu.yaml"
MENU_FILE_VERSION = 1
MAPPINGS: tuple[str, ...] = ("long-in", "short-in", "long-in-short-out", "short-in-long-out")
MAPPING_POSITIONS: Mapping[str, tuple[str, str]] = {  # (active day, inactive day)
    "long-in": ("LONG", "FLAT"),
    "short-in": ("SHORT", "FLAT"),
    "long-in-short-out": ("LONG", "SHORT"),
    "short-in-long-out": ("SHORT", "LONG"),
}
ASSETS: tuple[str, ...] = ("BTCUSDT", "ETHUSDT")
MODES: tuple[str, ...] = ("spot", "futures")  # the engine's order
RETRO_BODIES: tuple[str, ...] = ("venus", "mars", "jupiter", "saturn", "uranus", "neptune", "pluto")
SHAPES: tuple[str, ...] = ("from_to", "around", "while_aspect", "retrograde")
ORACLE = "menu"
LEVERAGES_FUTURES = (1, 2, 3)
EQUITY_STEP_DAYS = 7
CLOUD_CURVES = 30  # menu design "Evaluation" step 4
CLOUD_STEP_DAYS = 14

FINAL_RECORD_PATH = "results/final-record.json"
FINAL_RECORD_SHA256 = "98bb4dadec9e16b08ef233abb75be89056924352d3e0b0e598e105c66aae2ac1"

_TOP_KEYS = ("version", "preregistered_on", "n_null", "orb_deg", "min_active_days", "mappings", "states")
_STATE_KEYS = ("id", "group", "label", "help_text")
_UTC = timezone.utc
_DAY = timedelta(days=1)


class MenuFileError(ValueError):
    """A problem in rules/menu.yaml (YAML, keys, values)."""


class MenuError(ValueError):
    """A problem found while evaluating the menu (complements, coverage)."""


class MenuGateError(Exception):
    """The test-period gate refused: no final evaluation record, or not the pinned one. Nothing was read."""


# ---------------------------------------------------------------------------- data model


@dataclass(frozen=True, slots=True)
class StateDef:
    id: str
    group: str
    label: str
    help_text: str
    shape: str  # one of SHAPES
    windows: tuple[rules.Window, ...]  # empty for "retrograde"
    body: str | None  # the planet for "retrograde"
    complement_of: str | None
    index: int  # position in the file


@dataclass(frozen=True, slots=True)
class MenuSpec:
    source: str
    version: int
    preregistered_on: str
    n_null: int
    orb_deg: float
    min_active_days: int
    mappings: tuple[str, ...]
    states: tuple[StateDef, ...]

    def state(self, state_id: str) -> StateDef:
        for s in self.states:
            if s.id == state_id:
                return s
        raise KeyError(state_id)


@dataclass(frozen=True, slots=True)
class StateActivity:
    active: np.ndarray  # bool per day
    in_reason: np.ndarray  # object: event id or None, used on active days
    out_reason: np.ndarray  # object: event id or None, used on inactive days

    @property
    def n_active(self) -> int:
        return int(np.count_nonzero(self.active))

    @property
    def n_inactive(self) -> int:
        return int(self.active.size - np.count_nonzero(self.active))


@dataclass(frozen=True, slots=True)
class ComboDef:
    key: str
    id: str
    state: str
    mapping: str
    asset: str
    mode: str

    @property
    def rule_id(self) -> str:
        return f"menu-{self.state}-{self.mapping}"

    def test_key(self, period: str = "dev") -> str:
        return report.test_key(ORACLE, self.rule_id, self.asset, self.mode, 1, period, "direction")


@dataclass(frozen=True, slots=True)
class Grid:
    combos: tuple[ComboDef, ...]
    unavailable: Mapping[str, Mapping[str, Any]]  # key -> {"code", "same_as"}
    n_keys: int


def combo_key(state: str, mapping: str, asset: str, mode: str) -> str:
    return f"{state}|{mapping}|{asset}|{mode}"


# ---------------------------------------------------------------------------- strict loader (Req 1, 2)


def parse_menu_file(text: str, *, source: str = MENU_PATH) -> MenuSpec:
    """Parse and strictly validate rules/menu.yaml through the rules module's loader and window parser."""
    try:
        return _parse(text, source)
    except rules.RuleFileError as exc:
        raise MenuFileError(str(exc)) from None


def _parse(text: str, source: str) -> MenuSpec:
    raw = rules._load_yaml(text, source)
    c = rules._Ctx(source)
    c.keys(raw, "<top level>", _TOP_KEYS)
    version = c.integer(raw["version"], "version")
    if version != MENU_FILE_VERSION:
        raise c.fail("version", f"value {version!r} is not supported; allowed values: [{MENU_FILE_VERSION}]")
    pre = c.string(raw["preregistered_on"], "preregistered_on")
    try:
        if not rules._DATE_RE.fullmatch(pre):
            raise ValueError
        datetime.strptime(pre, "%Y-%m-%d")
    except ValueError:
        raise c.fail("preregistered_on", f"value {pre!r} is not a valid YYYY-MM-DD date") from None
    n_null = c.integer(raw["n_null"], "n_null")
    if n_null < 1:
        raise c.fail("n_null", f"value {n_null!r} must be >= 1")
    orb = c.orb(raw["orb_deg"], "orb_deg")
    mad = c.integer(raw["min_active_days"], "min_active_days")
    if mad < 1:
        raise c.fail("min_active_days", f"value {mad!r} must be >= 1")
    maps = c.lst(raw["mappings"], "mappings")
    if [m for m in maps] != list(MAPPINGS):
        raise c.fail("mappings", f"must be exactly {list(MAPPINGS)} in this order, got {maps!r}")
    states_raw = c.lst(raw["states"], "states")
    states: list[StateDef] = []
    seen: dict[str, int] = {}
    for i, s in enumerate(states_raw):
        p = f"states[{i}]"
        if not isinstance(s, dict):
            raise c.fail(p, f"expected a mapping, got {type(s).__name__}: {s!r}")
        shapes = [k for k in SHAPES if k in s]
        if len(shapes) != 1:
            raise c.fail(p, f"exactly one definition shape of {list(SHAPES)} is required, found {shapes!r}")
        shape = shapes[0]
        c.keys(s, p, (*_STATE_KEYS, shape), ("complement_of",))
        sid = c.string(s["id"], f"{p}.id")
        if not rules.RULE_ID_RE.fullmatch(sid):
            raise c.fail(f"{p}.id", f"id {sid!r} is not lowercase kebab-case")
        if sid in seen:
            raise c.fail(f"{p}.id", f"duplicate state id {sid!r} at states[{seen[sid]}] and states[{i}]")
        texts = {}
        for k in ("group", "label", "help_text"):
            v = c.string(s[k], f"{p}.{k}")
            if not v.strip():
                raise c.fail(f"{p}.{k}", "must not be empty")
            texts[k] = v
        comp = None
        if "complement_of" in s:
            comp = c.string(s["complement_of"], f"{p}.complement_of")
            if comp not in seen:
                raise c.fail(f"{p}.complement_of", f"{comp!r} does not name an earlier state")
        windows: tuple[rules.Window, ...] = ()
        body = None
        sp = f"{p}.{shape}"
        if shape == "from_to":
            items = c.lst(s["from_to"], sp)
            ws = []
            for j, it in enumerate(items):
                ip = f"{sp}[{j}]"
                c.keys(it, ip, ("from", "to"))
                ws.append(rules._parse_window(c, {"from": it["from"], "to": it["to"], "position": "LONG"}, ip, orb))
            windows = tuple(ws)
        elif shape == "around":
            it = c.keys(s["around"], sp, ("event", "days_before", "days_after"))
            windows = (rules._parse_window(c, {"around": it["event"], "days_before": it["days_before"],
                                               "days_after": it["days_after"], "position": "LONG"}, sp, orb),)
        elif shape == "while_aspect":
            it = c.keys(s["while_aspect"], sp, ("bodies", "angles"))
            windows = (rules._parse_window(c, {"while_aspect": dict(it), "position": "LONG"}, sp, orb),)
        else:
            body = c.choice(s["retrograde"], sp, RETRO_BODIES)
        seen[sid] = i
        states.append(StateDef(sid, texts["group"], texts["label"], texts["help_text"], shape, windows, body, comp, i))
    return MenuSpec(source, version, pre, n_null, orb, mad, tuple(maps), tuple(states))


# ---------------------------------------------------------------------------- activity (Req 2)


def window_rules(spec: MenuSpec) -> tuple[rules.Rule, ...]:
    """One LONG rule per window state, for ``rules.build_sky_context`` and ``rules.positions``."""
    return tuple(rules.Rule(f"menu-state-{s.id}", s.label, s.windows) for s in spec.states if s.shape != "retrograde")


def retro_bodies(spec: MenuSpec) -> tuple[str, ...]:
    return tuple(s.body for s in spec.states if s.shape == "retrograde")  # type: ignore[misc]


def retro_longitudes(ephemeris: Any, days: pd.DatetimeIndex, bodies: Sequence[str]) -> dict[str, np.ndarray]:
    """Longitudes at 00:00 UTC of days[0] .. days[-1] + 1 day (T + 1 values): pure given the ephemeris."""
    d = rules._validate_days(days)
    times = [t.to_pydatetime() for t in d] + [d[-1].to_pydatetime() + _DAY]
    return {b: np.asarray(sky.ecliptic_longitudes(ephemeris, b, times), dtype=np.float64) for b in bodies}


def _stamp(ts: pd.Timestamp) -> str:
    return ts.strftime("%Y%m%dT%H%M%SZ")


def retrograde_activity(body: str, lons: np.ndarray, days: pd.DatetimeIndex) -> StateActivity:
    """active[d] = wrap180(lon[d+1] - lon[d]) < 0, lon[i] at 00:00 UTC of days[0] + i (Req 2.3).

    lon[d+1] is the decision instant tau_d; nothing after it is read. Reasons are synthetic
    ``retrograde_window:<body>:<start|end>:<tau stamp>`` ids at the first decision of each side (Req 9.4).
    """
    d = rules._validate_days(days)
    lam = np.asarray(lons, dtype=np.float64)
    if lam.shape != (len(d) + 1,):
        raise MenuError(f"{body}: need {len(d) + 1} longitudes, got {lam.shape}")
    diff = np.mod(lam[1:] - lam[:-1] + 180.0, 360.0) - 180.0
    active = diff < 0.0
    tau = d + _DAY
    in_r = np.empty(len(d), dtype=object)
    out_r = np.empty(len(d), dtype=object)
    cur_start: str | None = None
    last_end: str | None = None
    for i in range(len(d)):
        if active[i]:
            if i == 0 or not active[i - 1]:
                cur_start = f"retrograde_window:{body}:start:{_stamp(tau[i])}"
            in_r[i], out_r[i] = cur_start, None
        else:
            if i > 0 and active[i - 1]:
                last_end = f"retrograde_window:{body}:end:{_stamp(tau[i])}"
            in_r[i], out_r[i] = None, last_end
    return StateActivity(active, in_r, out_r)


def window_activity(signal: rules.Signal) -> StateActivity:
    """Activity of a LONG window rule from its Positions frame (Req 2.2)."""
    f = signal.frame
    active = (f["position"].to_numpy(dtype=object) == "LONG")
    reason = f["reason_event_id"].to_numpy(dtype=object)
    in_r = np.where(active, reason, None).astype(object)
    out_r = np.where(~active, reason, None).astype(object)
    return StateActivity(active, in_r, out_r)


def state_activity(spec: MenuSpec, ctx: rules.SkyContext, days: pd.DatetimeIndex,
                   retro_lons: Mapping[str, np.ndarray]) -> dict[str, StateActivity]:
    """Activity of every state on ``days`` (astronomy only), with complements checked day for day."""
    out: dict[str, StateActivity] = {}
    by_id = {r.id: r for r in window_rules(spec)}
    for s in spec.states:
        if s.shape == "retrograde":
            out[s.id] = retrograde_activity(s.body, retro_lons[s.body], days)  # type: ignore[arg-type]
        else:
            out[s.id] = window_activity(rules.positions(by_id[f"menu-state-{s.id}"], days, ctx))
    check_complements(spec, out)
    return out


def check_complements(spec: MenuSpec, activity: Mapping[str, StateActivity]) -> None:
    for s in spec.states:
        if s.complement_of is not None:
            a, b = activity[s.complement_of].active, activity[s.id].active
            if not np.array_equal(b, ~a):
                i = int(np.flatnonzero(b == a)[0])
                raise MenuError(f"state {s.id!r} is declared complement_of {s.complement_of!r} but both are "
                                f"{'active' if a[i] else 'inactive'} on day index {i}")


# ---------------------------------------------------------------------------- positions and grid (Req 3, 4)


def decision_codes(act: StateActivity, mapping: str, mode: str) -> np.ndarray:
    """Decision codes (LONG 1, FLAT 0, SHORT -1) after the spot mapping."""
    code = {"LONG": 1, "FLAT": 0, "SHORT": -1}
    on, off = MAPPING_POSITIONS[mapping]
    c = np.where(act.active, code[on], code[off]).astype(np.int8)
    return np.maximum(c, 0).astype(np.int8) if mode == "spot" else c


def positions(combo: ComboDef, act: StateActivity, days: pd.DatetimeIndex) -> rules.Signal:
    """The Combo's daily target positions as a ``rules.Signal`` (SHORT unchanged; the engine maps spot)."""
    d = rules._validate_days(days)
    if act.active.size != len(d):
        raise MenuError(f"{combo.key}: activity has {act.active.size} days, expected {len(d)}")
    on, off = MAPPING_POSITIONS[combo.mapping]
    pos = np.where(act.active, on, off).astype(object)
    reason = np.where(act.active, act.in_reason, act.out_reason).astype(object)
    frame = pd.DataFrame({
        "position": pd.Series(list(pos), index=d, dtype=object),
        "rule_id": pd.Series([combo.rule_id] * len(d), index=d, dtype=object),
        "reason_event_id": pd.Series([None if r is None else str(r) for r in reason], index=d, dtype=object),
    }, index=d)
    frame.index.name = "ts_utc"
    return rules.Signal(combo.rule_id, frame)


_COMPLEMENT_SAME_AS = {  # B key (mapping, mode) -> A mapping with the same daily positions (design "Availability")
    ("long-in-short-out", "futures"): "short-in-long-out",
    ("short-in-long-out", "futures"): "long-in-short-out",
    ("long-in", "spot"): "short-in-long-out",
    ("short-in-long-out", "spot"): "long-in",
}


def grid(spec: MenuSpec, activity: Mapping[str, StateActivity],
         assets: Sequence[str] = ASSETS, modes: Sequence[str] = MODES) -> Grid:
    """Every key of the full grid, as an available Combo or an unavailable key with a reason (Req 4).

    Reads activity only: no price, return or statistic can change availability (Req 4.6).
    """
    unavailable: dict[str, dict[str, Any]] = {}
    combos: list[ComboDef] = []
    seen_codes: dict[tuple[str, str], list[tuple[bytes, str]]] = {}
    n_keys = 0
    for s in spec.states:
        act = activity[s.id]
        for mp in spec.mappings:
            for a in assets:
                for mode in modes:
                    n_keys += 1
                    key = combo_key(s.id, mp, a, mode)
                    reason: tuple[str, str | None] | None = None
                    if mode == "spot" and mp == "short-in":
                        reason = ("spot_never_holds", None)
                    elif mode == "spot" and mp == "long-in-short-out":
                        reason = ("spot_same_as", combo_key(s.id, "long-in", a, mode))
                    elif act.n_active < spec.min_active_days:
                        reason = ("too_rare", None)
                    elif act.n_inactive < spec.min_active_days:
                        reason = ("too_common", None)
                    elif s.complement_of is not None and (mp, mode) in _COMPLEMENT_SAME_AS:
                        reason = ("same_as", combo_key(s.complement_of, _COMPLEMENT_SAME_AS[(mp, mode)], a, mode))
                    else:
                        codes = decision_codes(act, mp, mode).tobytes()
                        for other_codes, other_key in seen_codes.get((a, mode), []):
                            if other_codes == codes:
                                reason = ("same_as", other_key)
                                break
                        if reason is None:
                            seen_codes.setdefault((a, mode), []).append((codes, key))
                    if reason is None:
                        combos.append(ComboDef(key, f"c{len(combos) + 1:03d}", s.id, mp, a, mode))
                    else:
                        unavailable[key] = {"code": reason[0], "same_as": reason[1]}
    return Grid(tuple(combos), unavailable, n_keys)


# ---------------------------------------------------------------------------- twins and evaluation (Req 5, 8)


def find_twin(codes: np.ndarray, mode: str, astro_futures_codes: Mapping[str, np.ndarray]) -> str | None:
    """The first pre-registered Astrologer rule id (in the given order) with equal codes after the mode mapping."""
    for rid, fc in astro_futures_codes.items():
        c = np.asarray(fc, dtype=np.int8)
        want = np.maximum(c, 0).astype(np.int8) if mode == "spot" else c
        if want.shape == codes.shape and np.array_equal(want, codes):
            return rid
    return None


def _decimate(n: int, step: int) -> list[int]:
    idx = list(range(0, n, step))
    if idx[-1] != n - 1:
        idx.append(n - 1)
    return idx


def _equity_milli(E: np.ndarray, idx: Sequence[int]) -> list[int]:
    e0 = float(E[0])
    return [int(round(1000.0 * float(E[i]) / e0)) for i in idx]


def _null_from_dict(d: Mapping[str, Any]) -> report.NullResult:
    sh = np.asarray(d["sharpes"], dtype=np.float64)
    off = np.asarray(d["offsets"], dtype=np.int64)
    return report.NullResult(d["method"], sh, off, int(d["n_admissible"]), int(d["n_liquidated"]))


def evaluate_dev(combo: ComboDef, signal: rules.Signal, ohlcv: pd.DataFrame, funding: pd.DataFrame | None, *,
                 n_null: int, twin: tuple[str, Mapping[str, Any]] | None = None) -> dict:
    """The Combo's development certificate numbers (Req 5, 8): 1x, same engine; m = 1 detection limit.

    ``twin = (astrologer test key, its dev-report Verdict dict)`` reuses that Verdict's null, p and k; the
    run Sharpe must equal it exactly (Req 8.4).
    """
    cfg = EngineConfig(mode=combo.mode, leverage=1)
    frame = signal.to_positions_frame()
    codes = report.position_codes(frame, combo.mode)
    real = engine.run(ohlcv, frame, funding, cfg)
    metrics = report.run_metrics(real, codes)
    if twin is None:
        v = report.evaluate_rule(oracle=ORACLE, rule_id=combo.rule_id, asset=combo.asset, positions=frame,
                                 ohlcv=ohlcv, funding=funding, cfg=cfg, period="dev", n_null=n_null, family_size=1)
        if v.dev["sharpe"] != metrics["sharpe"]:
            raise MenuError(f"{combo.key}: run Sharpe differs from its Verdict's")
        null, p, k, n, twin_of = v.null, v.p, v.k, v.n_null, None
    else:
        twin_of, vd = twin
        if vd["dev"]["sharpe"] != metrics["sharpe"]:
            raise MenuError(f"{combo.key}: twin {twin_of} has another Sharpe; positions or inputs differ")
        null = _null_from_dict(vd["null"])
        p, k, n = report.p_value(metrics["sharpe"], null.sharpes)
        if (p, k, n) != (vd["p"], vd["k"], vd["n_null"]):
            raise MenuError(f"{combo.key}: twin {twin_of} p does not recompute")
    beats, rank_pct = report.beats_and_rank(k, n)
    cloud = cloud_sample(codes, ohlcv, funding, cfg, null)
    det = report.detection_limits(null_sharpes=null.sharpes, real_returns=real.returns.to_numpy(dtype=np.float64),
                                  n_active=metrics["n_active"], sigma_asset=report.sigma_asset(ohlcv), m=1)
    T = len(ohlcv)
    idx = _decimate(T, EQUITY_STEP_DAYS)
    equity = {"1": _equity_milli(real.equity.to_numpy(dtype=np.float64), idx)}
    extra: dict[str, Any] = {}
    liq_days: dict[str, str | None] = {"1": _liq_day(real)}
    if combo.mode == "futures":
        for lev in (2, 3):
            r = engine.run(ohlcv, frame, funding, EngineConfig(mode="futures", leverage=lev))
            equity[str(lev)] = _equity_milli(r.equity.to_numpy(dtype=np.float64), idx)
            extra[str(lev)] = report.run_metrics(r, codes)
            liq_days[str(lev)] = _liq_day(r)
    return {
        "key": combo.key, "id": combo.id, "test_key": combo.test_key("dev"), "twin_of": twin_of,
        "metrics": report._plain(dict(metrics)), "p": float(p), "k": int(k), "n_null": int(n),
        "beats": int(beats), "rank_pct": report._f(rank_pct), "null_method": null.method,
        "n_admissible": int(null.n_admissible), "null_sharpes": [report._f(x) for x in null.sharpes.tolist()],
        "null_median": report._f(float(np.median(null.sharpes))) if null.sharpes.size else None,
        "untestable": null.method == "degenerate_constant", "detection": det.to_dict(),
        "in_family": False, "p_holm": None, "holm_pass": None, "alive": None, "status": "descriptive",
        "equity": {"day_index": idx, "milli": equity}, "leverage_metrics": report._plain(extra),
        "codes_rle": _rle(codes), "held_rle": _rle(np.array([engine.POSITION_CODES[p] for p in real.held.tolist()], dtype=np.int64)),
        "cloud": cloud, "trades": trade_columns(real, ohlcv.index),
        "liquidation_days": liq_days,
    }


def _liq_day(res: engine.EngineResult) -> str | None:
    return None if res.liquidation is None else res.liquidation.day_utc.strftime("%Y-%m-%d")


def cloud_sample(codes: np.ndarray, ohlcv: pd.DataFrame, funding: pd.DataFrame | None, cfg: EngineConfig,
                 null: report.NullResult, n_curves: int = CLOUD_CURVES) -> dict:
    """The first ``n_curves`` drawn offsets of the Combo's own null, as equity in milli every 14 days.

    Gate (design "Evaluation" step 4): the Sharpe of each curve's daily returns equals the null value of the
    same draw exactly; a mismatch raises, so a cloud can never disagree with its histogram.
    """
    off = np.asarray(null.offsets, dtype=np.int64)[:n_curves]
    T = len(ohlcv)
    idx = _decimate(T, CLOUD_STEP_DAYS)
    if off.size == 0:
        return {"offsets": [], "day_index": idx, "curves_milli": []}
    m = engine.prepare_market(ohlcv, funding, cfg)
    E = report.null_equity_curves(m, codes, cfg, off)
    # Gate on the same returns the curves are built from (a liquidated curve reaches 0, so ratios of E are not used)
    S = report.sharpe(engine.returns_fast(m, report.shift_codes(codes, off), cfg))
    if not np.allclose(S, np.asarray(null.sharpes[: off.size]), rtol=1e-9, atol=1e-12):
        raise MenuError("cloud gate: a cloud curve's Sharpe differs from its null value")
    return {"offsets": [int(x) for x in off.tolist()], "day_index": idx,
            "curves_milli": [[int(round(1000.0 * float(row[i]) / float(row[0]))) for i in idx] for row in E]}


def trade_columns(res: engine.EngineResult, index: pd.DatetimeIndex) -> dict:
    """The 1x trades as columns of day indices and fractions of equity at entry (no text, no format)."""
    tr = res.trades
    pos_of = {d: i for i, d in enumerate(index)}

    def day(v: Any) -> int | None:
        return None if pd.isna(v) else int(pos_of[pd.Timestamp(v)])

    eq = tr["entry_equity"].to_numpy(dtype=np.float64)
    return {
        "n": int(len(tr)),
        "position": [engine.POSITION_CODES[p] for p in tr["position"].tolist()],
        "entry_day": [day(v) for v in tr["entry_day_utc"].tolist()],
        "exit_day": [day(v) for v in tr["exit_day_utc"].tolist()],
        "entry_event": [v if isinstance(v, str) else None for v in tr["entry_reason_event_id"].tolist()],
        "pnl": [float(x) for x in (tr["pnl"].to_numpy(dtype=np.float64) / eq).tolist()],
        "funding": [float(x) for x in (tr["funding"].to_numpy(dtype=np.float64) / eq).tolist()],
        "costs": [float(x) for x in ((tr["commission"].to_numpy(dtype=np.float64)
                                       + tr["slippage"].to_numpy(dtype=np.float64)) / eq).tolist()],
        "exit_reason": [v if isinstance(v, str) else None for v in tr["exit_reason"].tolist()],
    }


def _rle(codes: np.ndarray) -> list[list[int]]:
    out: list[list[int]] = []
    for i, c in enumerate(codes.tolist()):
        if out and out[-1][2] == c:
            out[-1][1] += 1
        else:
            out.append([i, 1, int(c)])
    return out


# ---------------------------------------------------------------------------- browsing caveat and pick (Req 7, 15)


def p_fraction(k: int, n_null: int) -> Fraction:
    return Fraction(int(k) + 1, int(n_null) + 1)


def chance_hit_probability(n_null: int, alpha: float = report.ALPHA) -> Fraction:
    """P(p < alpha) for an exchangeable null of size N: (min(k_max, N) + 1) / (N + 1), at least 0."""
    if n_null < 1:
        return Fraction(0)
    k_max = report.k_max_for(n_null, 1, alpha)
    return Fraction(max(0, min(k_max, n_null) + 1), n_null + 1)


def expected_count(null_sizes: Sequence[int]) -> Fraction:
    """E = sum over testable Combos of P(p < 0.05) (Req 7.1), exact."""
    return sum((chance_hit_probability(n) for n in null_sizes if n > 0), Fraction(0))


def pick(spec: MenuSpec, dev: Mapping[str, Mapping[str, Any]], combos: Sequence[ComboDef]) -> ComboDef | None:
    """The "lowest p of the menu" (Req 15): available futures Combos at 1x, smallest exact one-sided dev p;
    ties by state order, mapping order, then BTCUSDT before ETHUSDT."""
    s_idx = {s.id: s.index for s in spec.states}
    m_idx = {m: i for i, m in enumerate(MAPPINGS)}
    a_idx = {a: i for i, a in enumerate(ASSETS)}
    cands = [c for c in combos if c.mode == "futures"]
    if not cands:
        return None
    return min(cands, key=lambda c: (p_fraction(dev[c.key]["k"], dev[c.key]["n_null"]),
                                     s_idx[c.state], m_idx[c.mapping], a_idx[c.asset]))


# ---------------------------------------------------------------------------- test-period block (Req 14)


def check_final_record(root: Path, *, expected_sha256: str = FINAL_RECORD_SHA256) -> None:
    """Refuse unless results/final-record.json exists with the pinned sha256. Reads that one file only."""
    p = Path(root) / FINAL_RECORD_PATH
    try:
        data = p.read_bytes()
    except OSError as exc:
        raise MenuGateError(f"refused: {FINAL_RECORD_PATH} cannot be read ({exc.__class__.__name__}); the "
                            "test-period block needs the final evaluation record") from None
    got = hashlib.sha256(data).hexdigest()
    if got != expected_sha256:
        raise MenuGateError(f"refused: {FINAL_RECORD_PATH} has sha256 {got}, not the recorded {expected_sha256}")


def load_test_block_market(root: Path, data_root: Any = None) -> tuple[dict[str, pd.DataFrame], dict[str, pd.DataFrame]]:
    """The menu's only Seal lift (Req 14.2): the final-record gate first, then the test-period loaders."""
    check_final_record(root)
    t0, t1 = market.TEST_START, market.TEST_END
    data, _ = market.resolve_data_root(data_root)
    ohlcv, funding = {}, {}
    for sym in market.SYMBOLS:
        ohlcv[sym] = market.load_ohlcv(sym, t0, t1, data_root=data, unseal_test=True)
        funding[sym] = market.daily_funding(market.load_funding(sym, t0, t1, data_root=data, unseal_test=True), t0, t1)
    return ohlcv, funding


def test_block(combo: ComboDef, signal: rules.Signal, ohlcv: pd.DataFrame, funding: pd.DataFrame | None, *,
               n_null: int) -> dict:
    """Test Sharpe at 1x and the median of its own 500-shift test Chance; no p, rank, correction or verdict."""
    cfg = EngineConfig(mode=combo.mode, leverage=1)
    frame = signal.to_positions_frame()
    codes = report.position_codes(frame, combo.mode)
    real = engine.run(ohlcv, frame, funding, cfg)
    s = float(report.sharpe(real.returns.to_numpy(dtype=np.float64)))
    null = report.circular_shift_null(codes, engine.prepare_market(ohlcv, funding, cfg), cfg,
                                      combo.test_key("test"), n_null=n_null)
    untestable = null.method == "degenerate_constant"
    median = None if untestable else float(np.median(null.sharpes))
    idx = _decimate(len(ohlcv), EQUITY_STEP_DAYS)
    return {
        "status": "computed", "period": "test", "start_day": ohlcv.index[0].strftime("%Y-%m-%d"),
        "n_days": int(len(ohlcv)), "sharpe": s, "null_median": median, "null_method": null.method,
        "n_null": int(null.n_null), "n_admissible": int(null.n_admissible), "untestable": untestable,
        "vs_median": None if median is None else ("above" if s > median else "below"),
        "equity": {"day_index": idx, "milli": {"1": _equity_milli(real.equity.to_numpy(dtype=np.float64), idx)}},
    }


test_block.__test__ = False  # type: ignore[attr-defined]


# ---------------------------------------------------------------------------- the whole development menu (pure)


def run_dev(spec: MenuSpec, activity: Mapping[str, StateActivity], days: pd.DatetimeIndex,
            ohlcv: Mapping[str, pd.DataFrame], funding: Mapping[str, pd.DataFrame | None], *,
            astro_futures_codes: Mapping[str, np.ndarray], astro_verdicts: Mapping[str, Mapping[str, Any]],
            n_null: int | None = None, assets: Sequence[str] = ASSETS) -> dict:
    """Grid, every available Combo's development certificate, the browsing counts and the pick."""
    n = spec.n_null if n_null is None else int(n_null)
    g = grid(spec, activity, assets=assets)
    dev: dict[str, dict] = {}
    for c in g.combos:
        act = activity[c.state]
        sig = positions(c, act, days)
        twin = None
        rid = find_twin(decision_codes(act, c.mapping, c.mode), c.mode, astro_futures_codes)
        if rid is not None:
            tk = report.test_key("astrologer", rid, c.asset, c.mode, 1, "dev", "direction")
            if tk not in astro_verdicts:
                raise MenuError(f"{c.key}: twin {tk} has no development Verdict")
            twin = (tk, astro_verdicts[tk])
        dev[c.key] = evaluate_dev(c, sig, ohlcv[c.asset], funding[c.asset], n_null=n, twin=twin)
    testable = [d for d in dev.values() if not d["untestable"]]
    E = expected_count([d["n_null"] for d in testable])
    observed = sum(1 for d in testable if d["p"] < report.ALPHA)
    pk = pick(spec, dev, g.combos)
    min_p = min((p_fraction(0, d["n_null"]) for d in testable), default=None)
    bh = {}
    for a in assets:
        for mode in MODES:
            frame = pd.DataFrame({"position": ["LONG"] * len(ohlcv[a]), "rule_id": [report.BUY_AND_HOLD_RULE_ID]
                                  * len(ohlcv[a]), "reason_event_id": [None] * len(ohlcv[a])}, index=ohlcv[a].index.copy())
            r = engine.run(ohlcv[a], frame, funding[a], EngineConfig(mode=mode, leverage=1))
            bidx = _decimate(len(ohlcv[a]), CLOUD_STEP_DAYS)
            bh[f"{a}|{mode}"] = {"day_index": bidx, "milli": _equity_milli(r.equity.to_numpy(dtype=np.float64), bidx)}
    return {
        "buy_and_hold": bh,
        "states": [{"id": s.id, "group": s.group, "label": s.label, "help_text": s.help_text} for s in spec.states],
        "grid": {"n_keys": g.n_keys, "n_combos": len(g.combos), "n_unavailable": len(g.unavailable),
                 "combos": [{"key": c.key, "id": c.id, "state": c.state, "mapping": c.mapping, "asset": c.asset,
                             "mode": c.mode, "twin_of": dev[c.key]["twin_of"], "untestable": dev[c.key]["untestable"]}
                            for c in g.combos],
                 "unavailable": {k: dict(v) for k, v in sorted(g.unavailable.items())}},
        "multiple_testing": {"n": len(testable), "expected": f"{E.numerator}/{E.denominator}",
                             "expected_float": float(E), "observed": observed, "n_null": n,
                             "min_p": None if min_p is None else float(min_p)},
        "pick": None if pk is None else {"key": pk.key, "id": pk.id},
        "dev": dev,
    }
