"""The Vigil (act 6): the pre-registered oracles keep paper trading on new days, in a hash-chained Ledger.

Entertainment and educational project. Not financial advice. There is no scientific evidence that
astrology predicts returns. Paper trading only: no exchange accounts, no API keys, no order
endpoints. The Vigil simulates paper accounts on public daily files; it computes no verdict.

This module is pure: no file access, no clock, no random generator. Network access happens only
through a transport the caller passes to ``fetch``; this module imports no network library.

Design: ``.kiro/specs/vigil/design.md``. Defaults for the open questions:
``docs/decisions-2026-12-02-vigil.md``.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from fractions import Fraction
from typing import Any, Protocol

import numpy as np
import pandas as pd

from astral_autopsy import engine, machine, market, report, rules, sky, vigil_store
from astral_autopsy.vigil_store import CandleFile, Fetched, FundingFile, Missing

# ----------------------------------------------------------------------------------- constants

DECISION_HORIZON_DAYS = 7
MIN_GO_LIVE = date(2026, 11, 1)  # market.TEST_END: the first Day after the sealed test period
SALT = "astral-autopsy-vigil-2026"
CHANCE_SCHEME = "window_twin"
SETTLEMENT = "monthly_funding_file"
PUBLICATION_LAG_DAYS = 0
ASSETS = ("BTCUSDT", "ETHUSDT")
LEVERAGES = (1, 2, 3)
REFERENCE_LEVERAGE = 1
COMMISSION = 0.001
SLIPPAGE = 0.0005
INITIAL_EQUITY = 10000
POWER_Z = 2.8
TRADING_DAYS_PER_YEAR = 252
EXIT_OK, EXIT_DATA, EXIT_LEDGER, EXIT_CONFIG = 0, 2, 3, 4
FORBIDDEN_WORDS = (
    "winner", "winning", "wins", "leads", "leader", "ahead", "beats", "beating", "outperform",
    "best", "worst", "alive", "cause of death",
)
FETCH_TIMEOUT_S = 30
FETCH_MAX_BYTES = 5 * 1024 * 1024
USER_AGENT = vigil_store.USER_AGENT
URL_PREFIXES = tuple(
    vigil_store.VISION_BASE_URL + tpl.split("{symbol}")[0] + sym + tpl.split("{symbol}")[1]
    for tpl in vigil_store.VISION_KINDS.values()
    for sym in ASSETS
)
REFERENCE_ID = "reference|buy-and-hold"
MACHINE_ID = "machine|machine"


# -------------------------------------------------------------------------------------- errors


class VigilError(Exception):
    exit_code = 1


class VigilConfigError(VigilError):
    """The Pre-registration file is invalid, or a gate fails (exit status 4)."""

    exit_code = EXIT_CONFIG


class VigilDataError(VigilError):
    """An Upstream file is bad: checksum, parse, validation or transport error (exit status 2)."""

    exit_code = EXIT_DATA


class FetchError(VigilDataError):
    pass


# ------------------------------------------------------------------------- pre-registration file

_DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", re.ASCII)
_HEX64_RE = re.compile(r"[0-9a-f]{64}", re.ASCII)
_KEYS: Mapping[str, tuple[str, ...]] = {
    "$": ("version", "preregistered_on", "goes_live_on", "live_start", "ends_on", "assets", "astrologer_rules",
          "machine", "chance", "engine", "settlement", "decision_horizon_days", "detection",
          "final_evaluation_record"),
    "astrologer_rules": ("path", "sha256"),
    "machine": ("procedure", "sklearn_version", "publication_lag_days"),
    "chance": ("scheme", "coin", "salt"),
    "engine": ("mode", "leverages", "reference_leverage", "commission", "slippage", "initial_equity"),
    "detection": ("power_z", "trading_days_per_year", "sigma", "claims"),
    "final_evaluation_record": ("path", "sha256"),
}


@dataclass(frozen=True, slots=True)
class Claim:
    annual: float
    source: str


@dataclass(frozen=True, slots=True)
class VigilConfig:
    preregistered_on: date
    goes_live_on: date
    live_start: date
    ends_on: date | None
    assets: tuple[str, ...]
    astrologer_path: str
    astrologer_sha256: str
    machine_procedure: str
    sklearn_version: str
    publication_lag_days: int
    salt: str
    coin: str
    sigma: Mapping[str, tuple[float, str]]
    claims: Mapping[str, Claim]
    final_evaluation_path: str
    final_evaluation_sha256: str
    decision_horizon_days: int = DECISION_HORIZON_DAYS
    leverages: tuple[int, ...] = LEVERAGES


def _fail(path: str, msg: str) -> VigilConfigError:
    return VigilConfigError(f"rules/vigil.yaml: {path}: {msg}")


def _mapping(obj: Any, path: str) -> dict:
    if not isinstance(obj, dict):
        raise _fail(path, f"expected a mapping, got {type(obj).__name__}")
    want = _KEYS[path]
    unknown = [k for k in obj if k not in want]
    if unknown:
        raise _fail(path, f"unknown key(s) {unknown!r}; allowed keys: {list(want)}")
    missing = [k for k in want if k not in obj]
    if missing:
        raise _fail(path, f"missing key(s) {missing!r}")
    return obj


def _str(v: Any, path: str) -> str:
    if type(v) is not str or not v:
        raise _fail(path, f"expected a non-empty string, got {v!r}")
    return v


def _date(v: Any, path: str) -> date:
    if type(v) is not str or not _DATE_RE.fullmatch(v):
        raise _fail(path, f"expected a quoted date 'YYYY-MM-DD', got {v!r}")
    try:
        return date.fromisoformat(v)
    except ValueError:
        raise _fail(path, f"{v!r} is not a calendar date") from None


def _hex(v: Any, path: str) -> str:
    if type(v) is not str or not _HEX64_RE.fullmatch(v):
        raise _fail(path, f"expected 64 lowercase hex digits, got {v!r}")
    return v


def _num(v: Any, path: str) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise _fail(path, f"expected a number, got {v!r}")
    return float(v)


def _pinned(v: Any, want: Any, path: str) -> None:
    if type(v) is not type(want) or v != want:
        raise _fail(path, f"must be {want!r} (pinned), got {v!r}")


def parse_config(text: str) -> VigilConfig:
    """Strictly parse the Pre-registration file (Req 1.3, 2.1-2.3). Raises ``VigilConfigError``."""
    try:
        doc = rules._load_yaml(text, "rules/vigil.yaml")  # strict: no duplicate, merge or non-string keys
    except rules.RuleFileError as exc:
        raise VigilConfigError(str(exc)) from None
    top = _mapping(doc, "$")
    _pinned(top["version"], 1, "version")
    pre = _date(top["preregistered_on"], "preregistered_on")
    g = _date(top["goes_live_on"], "goes_live_on")
    live = _date(top["live_start"], "live_start")
    if g < MIN_GO_LIVE:
        raise _fail("goes_live_on", f"{g} is before {MIN_GO_LIVE}; Day 0 would lie in the sealed test period")
    if live != g + timedelta(days=1):
        raise _fail("live_start", f"must be goes_live_on + 1 day ({g + timedelta(days=1)}), got {live}")
    if pre > g:
        raise _fail("preregistered_on", f"{pre} is after goes_live_on {g}")
    ends = None if top["ends_on"] is None else _date(top["ends_on"], "ends_on")
    if ends is not None and ends < live:
        raise _fail("ends_on", f"{ends} is before live_start {live}")
    if top["assets"] != list(ASSETS):
        raise _fail("assets", f"must be {list(ASSETS)}, got {top['assets']!r}")
    ast_ = _mapping(top["astrologer_rules"], "astrologer_rules")
    mac = _mapping(top["machine"], "machine")
    _pinned(mac["publication_lag_days"], PUBLICATION_LAG_DAYS, "machine.publication_lag_days")
    ch = _mapping(top["chance"], "chance")
    _pinned(ch["scheme"], CHANCE_SCHEME, "chance.scheme")
    _pinned(ch["salt"], SALT, "chance.salt")
    eng = _mapping(top["engine"], "engine")
    _pinned(eng["mode"], "futures", "engine.mode")
    _pinned(eng["leverages"], list(LEVERAGES), "engine.leverages")
    _pinned(eng["reference_leverage"], REFERENCE_LEVERAGE, "engine.reference_leverage")
    _pinned(eng["commission"], COMMISSION, "engine.commission")
    _pinned(eng["slippage"], SLIPPAGE, "engine.slippage")
    _pinned(eng["initial_equity"], INITIAL_EQUITY, "engine.initial_equity")
    _pinned(top["settlement"], SETTLEMENT, "settlement")
    _pinned(top["decision_horizon_days"], DECISION_HORIZON_DAYS, "decision_horizon_days")
    det = _mapping(top["detection"], "detection")
    _pinned(det["power_z"], POWER_Z, "detection.power_z")
    _pinned(det["trading_days_per_year"], TRADING_DAYS_PER_YEAR, "detection.trading_days_per_year")
    sig = det["sigma"]
    if not isinstance(sig, dict) or sorted(sig) != sorted(ASSETS):
        raise _fail("detection.sigma", f"must have exactly the keys {list(ASSETS)}")
    sigma = {}
    for a in ASSETS:
        s = sig[a]
        if not isinstance(s, dict) or sorted(s) != ["source", "value"]:
            raise _fail(f"detection.sigma.{a}", "must have exactly the keys ['value', 'source']")
        v = _num(s["value"], f"detection.sigma.{a}.value")
        if not 0 < v < 1:
            raise _fail(f"detection.sigma.{a}.value", f"{v!r} must be a daily fraction in (0, 1)")
        sigma[a] = (v, _str(s["source"], f"detection.sigma.{a}.source"))
    cl = det["claims"]
    if not isinstance(cl, dict):
        raise _fail("detection.claims", "expected a mapping")
    claims = {}
    for rid, c in cl.items():
        if not rules.RULE_ID_RE.fullmatch(rid):
            raise _fail(f"detection.claims.{rid}", "is not a rule id")
        if not isinstance(c, dict) or sorted(c) != ["annual", "source"]:
            raise _fail(f"detection.claims.{rid}", "must have exactly the keys ['annual', 'source']")
        claims[rid] = Claim(_num(c["annual"], f"detection.claims.{rid}.annual"),
                            _str(c["source"], f"detection.claims.{rid}.source"))
    fer = _mapping(top["final_evaluation_record"], "final_evaluation_record")
    return VigilConfig(
        preregistered_on=pre, goes_live_on=g, live_start=live, ends_on=ends, assets=ASSETS,
        astrologer_path=_str(ast_["path"], "astrologer_rules.path"),
        astrologer_sha256=_hex(ast_["sha256"], "astrologer_rules.sha256"),
        machine_procedure=_str(mac["procedure"], "machine.procedure"),
        sklearn_version=_str(mac["sklearn_version"], "machine.sklearn_version"),
        publication_lag_days=PUBLICATION_LAG_DAYS, salt=SALT, coin=_str(ch["coin"], "chance.coin"),
        sigma=sigma, claims=claims, final_evaluation_path=_str(fer["path"], "final_evaluation_record.path"),
        final_evaluation_sha256=_hex(fer["sha256"], "final_evaluation_record.sha256"),
    )


def check_astrologer_sha(cfg: VigilConfig, astrologer_bytes: bytes) -> None:
    """Gate of Req 1.4: the frozen rule file must have the pre-registered sha256 (exit 4)."""
    actual = hashlib.sha256(astrologer_bytes).hexdigest()
    if actual != cfg.astrologer_sha256:
        raise VigilConfigError(
            f"{cfg.astrologer_path}: sha256 {actual} differs from the pre-registered {cfg.astrologer_sha256}"
        )


def is_live_day(cfg: VigilConfig, day: date) -> bool:
    """Req 2.6: a Day is live only from the Live start on (and up to ``ends_on`` if set)."""
    return cfg.live_start <= day and (cfg.ends_on is None or day <= cfg.ends_on)


# ----------------------------------------------------------------------------------- coin, twin


def coin_message(salt: str, asset: str, source_rule_id: str, day: date) -> str:
    """Req 5.3: ``{salt}|{asset}|{source_rule_id}|{YYYY-MM-DD}``."""
    return f"{salt}|{asset}|{source_rule_id}|{day.isoformat()}"


def coin_digest(message: str) -> str:
    return hashlib.sha256(message.encode("utf-8")).hexdigest()


def coin_bit(message: str) -> int:
    """The Coin: first byte of sha256(message) shifted right by 7. 1 = LONG, 0 = SHORT."""
    return hashlib.sha256(message.encode("utf-8")).digest()[0] >> 7


def twin_positions(
    source_codes: Sequence[int],
    days: Sequence[date],
    asset: str,
    source_rule_id: str,
    salt: str,
    coin: Callable[[str], int] = coin_bit,
) -> tuple[list[int], dict[int, dict[str, str]]]:
    """Window-matched Twin (Req 5.1, 5.2). ``days[0]`` must be the Anchor day G.

    Returns the Twin's codes and, for every Window-opening index, the Coin message and digest.
    """
    if len(source_codes) != len(days):
        raise ValueError("source_codes and days must have the same length")
    out: list[int] = []
    coins: dict[int, dict[str, str]] = {}
    prev_src = 0
    cur = 0
    for i, (c, d) in enumerate(zip(source_codes, days)):
        c = int(c)
        if c not in (-1, 0, 1):
            raise ValueError(f"source code {c!r} is not in {{-1, 0, 1}}")
        if c == 0:
            cur = 0
        elif i == 0 or c != prev_src:
            msg = coin_message(salt, asset, source_rule_id, d)
            cur = 1 if coin(msg) == 1 else -1
            coins[i] = {"message": msg, "digest": coin_digest(msg)}
        out.append(cur)
        prev_src = c
    return out, coins


# ------------------------------------------------------------------------------- daily funding


def daily_funding_any(events: pd.DataFrame, t0: pd.Timestamp, t1: pd.Timestamp) -> pd.DataFrame:
    """``market.daily_funding`` without the Lab-range limit: an event belongs to Day ``floor(s)``.

    Same grouping code as the market module, so the sums are bit-identical. Every Day of
    ``[t0, t1)`` needs at least one event.
    """
    idx = events.index
    outside = (idx < t0) | (idx >= t1)
    if outside.any():
        raise ValueError(f"funding has event {idx[outside][0].isoformat()} outside [{t0}, {t1})")
    grouped = events["funding_rate"].groupby(idx.floor("D"))
    out = pd.DataFrame({"funding_rate_sum": grouped.sum(), "n_events": grouped.size()})
    expected = pd.date_range(t0, t1, freq="D", inclusive="left", unit="ns", tz="UTC")
    expected.name = "ts_utc"
    out = out.reindex(expected)
    missing = out["n_events"].isna().to_numpy()
    if missing.any():
        raise market.DataValidationError(
            f"{int(missing.sum())} Day(s) without funding events, first {out.index[missing][0].date()}"
        )
    out = out.astype({"funding_rate_sum": "float64", "n_events": "int64"})
    out.index.name = "ts_utc"
    return out


def funding_month_days(f: FundingFile, g: date) -> list[dict[str, Any]]:
    """The ``days`` list of a ``funding_month`` Entry: every Day of the month from ``G`` on."""
    y, m = (int(x) for x in f.month.split("-"))
    t0 = pd.Timestamp(year=y, month=m, day=1, tz="UTC")
    t1 = t0 + pd.offsets.MonthBegin(1)
    daily = daily_funding_any(f.events, t0, t1)
    return [
        {"day_utc": ts.date().isoformat(), "funding_rate_sum": float(r.funding_rate_sum), "n_events": int(r.n_events)}
        for ts, r in daily.iterrows() if ts.date() >= g
    ]


# ------------------------------------------------------------------------------------- fetching


Response = vigil_store.Response


class Transport(Protocol):
    def __call__(self, url: str, *, timeout: float, max_bytes: int, headers: Mapping[str, str]) -> Response: ...


def fetch(url: str, transport: Transport) -> Fetched | Missing:
    """GET one allowlisted public file through ``transport`` (Req 8.1, 8.2).

    The URL is checked before the transport is called. A 404 is ``Missing``; any other non-200
    status, a redirect, an over-size body or a transport error raises ``FetchError`` (exit 2).
    The real transport is ``vigil_store.UrllibTransport``; tests inject fakes.
    """
    if not vigil_store.is_allowed_url(url):
        raise FetchError(f"refused URL {url!r}: not on the Vigil allowlist")
    headers = {"User-Agent": USER_AGENT}
    try:
        r = transport(url, timeout=FETCH_TIMEOUT_S, max_bytes=FETCH_MAX_BYTES, headers=headers)
    except FetchError:
        raise
    except Exception as exc:  # timeout, DNS, TLS: a data error, never a silent skip
        raise FetchError(f"{url}: request failed: {type(exc).__name__}: {exc}") from None
    if r.redirect is not None or 300 <= r.status < 400:
        raise FetchError(f"{url}: redirect refused (status {r.status}, location {r.redirect!r})")
    if r.status == 404:
        return Missing(url)
    if r.status != 200:
        raise FetchError(f"{url}: HTTP status {r.status}")
    if len(r.body) > FETCH_MAX_BYTES:
        raise FetchError(f"{url}: response of {len(r.body)} bytes exceeds the {FETCH_MAX_BYTES} byte cap")
    return Fetched(url, r.body)


# ----------------------------------------------------------------------------------- the run loop


@dataclass(frozen=True, slots=True)
class FundingMonth:
    """A Funding file already reduced to the body of its ``funding_month`` Entry (used by replay)."""

    name: str
    sha256: str
    month: str
    days: tuple[Mapping[str, Any], ...]


class Upstream(Protocol):
    def candle(self, asset: str, day: date) -> CandleFile | Missing: ...

    def funding(self, asset: str, month: str) -> FundingFile | FundingMonth | Missing: ...


# A stub-able sky: Anchor-based Day list -> {rule_id: Positions frame} in rule-file order.
RulePositions = Callable[[pd.DatetimeIndex], Mapping[str, pd.DataFrame]]
# A stub-able Feature matrix: Day list -> machine.FEATURE_NAMES float32 frame (machine.sky_features).
FeatureFn = Callable[[pd.DatetimeIndex], pd.DataFrame]

_CODE = {"LONG": 1, "FLAT": 0, "SHORT": -1}
_NAME = {1: "LONG", 0: "FLAT", -1: "SHORT"}
_ONE = timedelta(days=1)


@dataclass(frozen=True, eq=False)
class MachineInputs:
    """What the Machine group needs besides the Ledger (design.md, "Machine: monthly retraining").

    ``prelive``: OHLC of the consecutive Days ``[train_start, G - 1]`` (the Pre-live sources; in a
    real run the expanding window starts on 2020-01-01). ``features``: ``machine.sky_features`` bound
    to the ephemeris and its eclipse events, or a stub in tests. ``min_rows``: the machine module's
    pinned ``MIN_TRAIN_ROWS``; tests pass a small value, as the machine spec allows.
    """

    prelive: pd.DataFrame
    features: FeatureFn
    min_rows: int = machine.MIN_TRAIN_ROWS


@dataclass
class AssetRun:
    asset: str
    entries: list[dict[str, Any]]
    appended: int
    waiting_for: str | None = None
    log: list[str] = field(default_factory=list)
    waiting_for_funding: str | None = None
    rule_ids: tuple[str, ...] = ()


def _days(g: date, last: date) -> list[date]:
    return [g + timedelta(days=i) for i in range((last - g).days + 1)]


def _index(days: Sequence[date]) -> pd.DatetimeIndex:
    idx = pd.DatetimeIndex([pd.Timestamp(d) for d in days], tz="UTC").as_unit("ns")
    idx.name = "ts_utc"
    return idx


def last_candle_day(entries: Sequence[Mapping[str, Any]]) -> date | None:
    for e in reversed(entries):
        if e["type"] == "candle":
            return date.fromisoformat(e["day_utc"])
    return None


def decided_days(entries: Sequence[Mapping[str, Any]], group: str) -> list[date]:
    return [date.fromisoformat(d["day_utc"]) for e in entries
            if e["type"] == "decisions" and e["group"] == group for d in e["decisions"]]


def player_ids(rule_ids: Sequence[str]) -> list[str]:
    """Astrologer group Players in rule-file order, each followed by its Twin (design.md, "Players")."""
    out = []
    for rid in rule_ids:
        out += [f"astrologer|{rid}", f"chance|{rid}"]
    return out


def astrologer_decisions(
    cfg: VigilConfig, asset: str, rule_positions: RulePositions, days: Sequence[date],
    candle_days: frozenset[date],
) -> list[dict[str, Any]]:
    """Decision records of the Astrologer rules and their Twins for ``days`` (all from G on)."""
    g = cfg.goes_live_on
    if not days:
        return []
    full = _days(g, days[-1])
    frames = rule_positions(_index(full))
    out = [{"day_utc": d.isoformat(), "after_day_close": d in candle_days, "players": {}} for d in full]
    for rid, frame in frames.items():
        if not frame.index.equals(_index(full)):
            raise ValueError(f"positions of {rid} do not cover [{g}, {days[-1]}]")
        pos = frame["position"].tolist()
        reasons = frame["reason_event_id"].tolist()
        src = [_CODE[p] for p in pos]
        twin, coins = twin_positions(src, full, asset, rid, cfg.salt)
        for i, rec in enumerate(out):
            rec["players"][f"astrologer|{rid}"] = {
                "position": pos[i],
                "reason_event_id": reasons[i] if isinstance(reasons[i], str) else None,
                "text_key": f"{rid}:{pos[i]}",
            }
            rec["players"][f"chance|{rid}"] = {
                "position": _NAME[twin[i]], "source": f"astrologer|{rid}", "coin": coins.get(i),
            }
    wanted = {d.isoformat() for d in days}
    return [r for r in out if r["day_utc"] in wanted]


def _append_astrologer(cfg: VigilConfig, run: AssetRun, rule_positions: RulePositions) -> None:
    last = last_candle_day(run.entries)
    target = (last or cfg.goes_live_on - timedelta(days=1)) + timedelta(days=cfg.decision_horizon_days)
    if cfg.ends_on is not None:
        target = min(target, cfg.ends_on)
    done = decided_days(run.entries, "astrologer")
    start = (done[-1] + timedelta(days=1)) if done else cfg.goes_live_on
    if start > target:
        return
    candles = frozenset(date.fromisoformat(e["day_utc"]) for e in run.entries if e["type"] == "candle")
    recs = astrologer_decisions(cfg, run.asset, rule_positions, _days(start, target), candles)
    _push(run, "decisions", {"group": "astrologer", "decisions": recs})


def _push(run: AssetRun, type_: str, body: Mapping[str, Any]) -> None:
    run.entries = vigil_store.append(run.entries, type_, body)
    run.appended += 1


def candle_body(c: CandleFile) -> dict[str, Any]:
    return {"day_utc": c.day.isoformat(), "open": c.open, "high": c.high, "low": c.low, "close": c.close,
            "file": c.name, "file_sha256": c.sha256}


def run_asset(
    cfg: VigilConfig,
    prereg_bytes: bytes,
    asset: str,
    entries: Sequence[Mapping[str, Any]],
    upstream: Upstream,
    rule_positions: RulePositions,
    genesis_body: Mapping[str, Any],
    *,
    max_new_candles: int | None = None,
    machine_inputs: MachineInputs | None = None,
) -> AssetRun:
    """One run for one asset (design.md, "One run, per asset").

    Pure apart from ``upstream``. Raises ``VigilDataError`` on a bad file: the caller then keeps the
    Ledger of this asset unchanged. ``max_new_candles`` limits how many Days one run takes (tests of
    batching independence); the CLI never passes it. Without ``machine_inputs`` the Machine group
    (``machine|machine`` and ``chance|machine``) is left out: unit tests of the rule group only.

    After every input Entry the same fixed sequence follows: rule-group Decisions, Machine models
    and Decisions, then funding and settlement. Because the sequence depends only on the Ledger and
    on which files exist, one run over k new Days and k runs give the same bytes.
    """
    run = AssetRun(asset=asset, entries=[dict(e) for e in entries], appended=0)
    if not run.entries:
        if genesis_body.get("asset") != asset:
            raise ValueError("genesis body must name the asset")
        run.entries = vigil_store.append([], "genesis", genesis_body, prereg_bytes=prereg_bytes)
        run.appended = 1
    run.rule_ids = tuple(rule_positions(_index([cfg.goes_live_on])).keys())
    players = account_ids(run.rule_ids, machine_inputs is not None)
    _after_input(cfg, run, rule_positions, machine_inputs, upstream, players)
    taken = 0
    while max_new_candles is None or taken < max_new_candles:
        last = last_candle_day(run.entries)
        d = cfg.goes_live_on if last is None else last + timedelta(days=1)
        if cfg.ends_on is not None and d > cfg.ends_on:
            break
        try:
            got = upstream.candle(asset, d)
        except market.MarketDataError as exc:
            raise VigilDataError(f"{asset}: {exc}") from None
        if isinstance(got, Missing):
            run.waiting_for = got.url.rsplit("/", 1)[-1]
            run.log.append(f"waiting for {run.waiting_for}")
            break
        if got.day != d:
            raise VigilDataError(f"{asset}: Upstream returned Day {got.day} for {d}")
        _push(run, "candle", candle_body(got))
        _after_input(cfg, run, rule_positions, machine_inputs, upstream, players)
        taken += 1
    return run


def _after_input(cfg: VigilConfig, run: AssetRun, rule_positions: RulePositions, mi: MachineInputs | None,
                 upstream: Upstream, players: Sequence[str]) -> None:
    _append_astrologer(cfg, run, rule_positions)
    if mi is not None:
        _append_machine(cfg, run, mi)
    _settle(cfg, run, upstream, players)


# ------------------------------------------------------------------------------ the Machine group


def account_ids(rule_ids: Sequence[str], with_machine: bool) -> list[str]:
    """Every account of one asset in the fixed file order of design.md, "Players" (never by result)."""
    out = player_ids(rule_ids)
    if with_machine:
        out += [MACHINE_ID, "chance|machine"]
    return out + [REFERENCE_ID]


def _month_start(d: date) -> date:
    return date(d.year, d.month, 1)


def _next_month(d: date) -> date:
    return date(d.year + (d.month == 12), d.month % 12 + 1, 1)


def candle_days(entries: Sequence[Mapping[str, Any]]) -> list[date]:
    return [date.fromisoformat(e["day_utc"]) for e in entries if e["type"] == "candle"]


def pending_model_months(cfg: VigilConfig, entries: Sequence[Mapping[str, Any]]) -> list[date]:
    """First Days ``m_M`` of the Model months whose candle ``O(m_M)`` is known and whose model is not built.

    Known means: in the Pre-live sources (Days before G) or in a ``candle`` Entry. Months start with
    the month of G; none starts after ``ends_on``.
    """
    g = cfg.goes_live_on
    last = last_candle_day(entries) or (g - _ONE)
    have = {e["model_id"] for e in entries if e["type"] == "model"}
    out, m = [], _month_start(g)
    while m <= last and (cfg.ends_on is None or m <= cfg.ends_on):
        if f"wf-{m:%Y-%m}" not in have:
            out.append(m)
        m = _next_month(m)
    return out


def _ohlc_frame(rows: Sequence[Mapping[str, Any]]) -> pd.DataFrame:
    idx = _index([date.fromisoformat(r["day_utc"]) for r in rows])
    return pd.DataFrame({k: np.array([float(r[k]) for r in rows], dtype=np.float64)
                         for k in ("open", "high", "low", "close")}, index=idx)


def training_inputs(cfg: VigilConfig, entries: Sequence[Mapping[str, Any]], mi: MachineInputs,
                    m: date) -> tuple[pd.DataFrame, pd.DatetimeIndex]:
    """OHLC of ``[train_start, m_M]`` and the training Days ``[train_start, m_M - 2]`` (Req 7.1, 7.4, P8).

    Rows before G come only from the Pre-live sources, rows from G on only from ``candle`` Entries.
    Nothing after ``m_M`` enters.
    """
    g = cfg.goes_live_on
    pre = mi.prelive
    if not isinstance(pre, pd.DataFrame) or len(pre) == 0:
        raise ValueError("machine_inputs.prelive must be a non-empty OHLC frame")
    if pre.index[-1] != pd.Timestamp(g - _ONE, tz="UTC"):
        raise ValueError(f"the Pre-live sources must end on G - 1 = {g - _ONE}, they end on {pre.index[-1].date()}")
    live = [e for e in entries if e["type"] == "candle" and date.fromisoformat(e["day_utc"]) <= m]
    parts = [pre[["open", "high", "low", "close"]].astype(np.float64)]
    if live:
        parts.append(_ohlc_frame(live))
    ohlc = pd.concat(parts)
    ohlc.index = pd.DatetimeIndex(ohlc.index, name="ts_utc").as_unit("ns")
    ohlc = ohlc.loc[: pd.Timestamp(m, tz="UTC")]
    if ohlc.index[-1] != pd.Timestamp(m, tz="UTC"):
        raise ValueError(f"the candle of {m} is not known yet")
    train_last = pd.Timestamp(m - timedelta(days=machine.LABEL_LAG_DAYS), tz="UTC")
    return ohlc, ohlc.index[ohlc.index <= train_last]


def _features(mi: MachineInputs, days: pd.DatetimeIndex) -> np.ndarray:
    X = mi.features(days)
    if tuple(X.columns) != machine.FEATURE_NAMES or not X.index.equals(days):
        raise ValueError("features must return machine.FEATURE_NAMES columns on exactly the requested Days")
    return np.ascontiguousarray(X.to_numpy(dtype=machine.FEATURE_DTYPE))


def fit_model(cfg: VigilConfig, entries: Sequence[Mapping[str, Any]], mi: MachineInputs, m: date) -> machine.FittedTree:
    """Model ``wf-YYYY-MM``: ``machine.fit_tree`` with the pinned settings on rows ``t <= m_M - 2``."""
    ohlc, train_days = training_inputs(cfg, entries, mi, m)
    y = machine.labels(ohlc)  # y_t = [O(t+2) > O(t+1)]; the last label used needs O(m_M)
    n = len(train_days)
    yv = y.iloc[:n].to_numpy(dtype=np.int64)
    return machine.fit_tree(_features(mi, train_days), yv, model_id=f"wf-{m:%Y-%m}",
                            window=(train_days[0], train_days[-1]), min_rows=mi.min_rows)


def model_body(tree: machine.FittedTree, m: date) -> dict[str, Any]:
    return {
        "model_id": tree.model_id, "month": f"{m:%Y-%m}",
        "train_first_day_utc": tree.window[0].date().isoformat(),
        "train_last_day_utc": tree.window[1].date().isoformat(),
        "n_train": int(tree.n_train), "N1": int(tree.N1), "N0": int(tree.N0),
        "structure": tree.structure(), "rules": [r.to_dict() for r in tree.rules],
        "sklearn_version": tree.sklearn_version,
    }


def _group_positions(entries: Sequence[Mapping[str, Any]], group: str, pid: str) -> list[tuple[date, str]]:
    return [(date.fromisoformat(d["day_utc"]), d["players"][pid]["position"]) for e in entries
            if e["type"] == "decisions" and e["group"] == group for d in e["decisions"]]


def machine_decisions(cfg: VigilConfig, asset: str, entries: Sequence[Mapping[str, Any]], mi: MachineInputs,
                      tree: machine.FittedTree, m: date) -> list[dict[str, Any]]:
    """Machine and ``chance|machine`` Decisions for the Days of month M from G on (Req 6.5, 7.1)."""
    g = cfg.goes_live_on
    end = _next_month(m) - _ONE
    if cfg.ends_on is not None:
        end = min(end, cfg.ends_on)
    days = _days(max(g, m), end)
    if not days:
        return []
    leaves = tree.apply(_features(mi, _index(days)))
    by_leaf = {r.leaf: r for r in tree.rules}
    prior = _group_positions(entries, "machine", MACHINE_ID)
    if prior and prior[-1][0] + _ONE != days[0]:
        raise ValueError(f"machine Decisions would skip from {prior[-1][0]} to {days[0]}")
    codes = [_CODE[p] for _, p in prior] + [int(tree.code_lut[lf]) for lf in leaves.tolist()]
    all_days = [d for d, _ in prior] + days
    twin, coins = twin_positions(codes, all_days, asset, machine.MACHINE_RULE_ID, cfg.salt)
    candles = frozenset(candle_days(entries))
    out = []
    for k, (d, lf) in enumerate(zip(days, leaves.tolist())):
        i = len(prior) + k
        r = by_leaf[int(lf)]
        out.append({"day_utc": d.isoformat(), "after_day_close": d in candles, "players": {
            MACHINE_ID: {"position": _NAME[codes[i]], "model_id": tree.model_id, "leaf": int(lf), "text": r.text},
            "chance|machine": {"position": _NAME[twin[i]], "source": MACHINE_ID, "coin": coins.get(i)},
        }})
    return out


def _append_machine(cfg: VigilConfig, run: AssetRun, mi: MachineInputs) -> None:
    for m in pending_model_months(cfg, run.entries):
        tree = fit_model(cfg, run.entries, mi, m)
        _push(run, "model", model_body(tree, m))
        recs = machine_decisions(cfg, run.asset, run.entries, mi, tree, m)
        if recs:
            _push(run, "decisions", {"group": "machine", "decisions": recs})


def check_versions(cfg: VigilConfig, genesis: Mapping[str, Any] | None = None,
                   installed: str | None = None) -> None:
    """Req 4.5: the installed scikit-learn must be the pre-registered one (and the Genesis one): exit 4."""
    have = machine.SKLEARN_VERSION if installed is None else installed
    want = [("rules/vigil.yaml", cfg.sklearn_version)]
    if genesis is not None and "versions" in genesis:
        want.append((f"the Genesis entry of {genesis.get('asset')}", genesis["versions"].get("sklearn")))
    for where, v in want:
        if v != have:
            raise VigilConfigError(f"scikit-learn {have} is installed, {where} pins {v}; the Machine would change")


# ---------------------------------------------------------------------------------- settlement


def funding_body(f: FundingFile | FundingMonth, g: date) -> dict[str, Any]:
    days = list(f.days) if isinstance(f, FundingMonth) else funding_month_days(f, g)
    return {"month": f.month, "file": f.name, "file_sha256": f.sha256, "days": [dict(d) for d in days]}


def settled_days(entries: Sequence[Mapping[str, Any]]) -> list[date]:
    return [date.fromisoformat(e["day_utc"]) for e in entries if e["type"] == "settled"]


def _funding_by_day(entries: Sequence[Mapping[str, Any]]) -> dict[date, float]:
    return {date.fromisoformat(d["day_utc"]): float(d["funding_rate_sum"]) for e in entries
            if e["type"] == "funding_month" for d in e["days"]}


def _months_between(a: date, b: date) -> list[str]:
    out, m = [], _month_start(a)
    while m <= b:
        out.append(f"{m:%Y-%m}")
        m = _next_month(m)
    return out


def _settle(cfg: VigilConfig, run: AssetRun, upstream: Upstream, players: Sequence[str]) -> None:
    """Append ``funding_month`` and ``settled`` Entries (Req 9.1): oldest unsettled Day first."""
    g, live = cfg.goes_live_on, cfg.live_start
    while True:
        done = settled_days(run.entries)
        last_done = done[-1] if done else g
        todo_all = [d for d in candle_days(run.entries) if d >= live and d > last_done]
        if not todo_all:
            return
        have = {e["month"] for e in run.entries if e["type"] == "funding_month"}
        need = [mm for mm in _months_between(g, todo_all[0]) if mm not in have]
        if need:
            mon = need[0]
            try:
                got = upstream.funding(run.asset, mon)
            except market.MarketDataError as exc:
                raise VigilDataError(f"{run.asset}: {exc}") from None
            if isinstance(got, Missing):
                run.waiting_for_funding = got.url.rsplit("/", 1)[-1]
                return
            if got.month != mon:
                raise VigilDataError(f"{run.asset}: Upstream returned funding month {got.month} for {mon}")
            _push(run, "funding_month", funding_body(got, g))
            continue
        todo = [d for d in todo_all if f"{d:%Y-%m}" in have]
        k = next((i for i in range(len(todo)) if todo[i] != todo_all[i]), len(todo))
        todo = todo[:k]
        for body in settle_bodies(cfg, run.entries, players, todo):
            _push(run, "settled", body)
        if len(todo) == len(todo_all):
            return


def account_positions(entries: Sequence[Mapping[str, Any]], players: Sequence[str],
                      days: Sequence[date]) -> dict[str, pd.DataFrame]:
    """Positions frame of every account on ``days`` (from G), built from the Ledger's Decisions."""
    recs: dict[str, dict[date, Mapping[str, Any]]] = {p: {} for p in players}
    for e in entries:
        if e["type"] != "decisions":
            continue
        for d in e["decisions"]:
            day = date.fromisoformat(d["day_utc"])
            for pid, rec in d["players"].items():
                if pid in recs:
                    recs[pid][day] = rec
    idx = _index(days)
    out = {}
    for pid in players:
        pos, why = [], []
        for day in days:
            if pid == REFERENCE_ID:
                pos.append("LONG")
                why.append(None)
                continue
            rec = recs[pid].get(day)
            if rec is None:
                raise ValueError(f"{pid} has no Decision for {day}")
            pos.append(rec["position"])
            if pid == MACHINE_ID:
                why.append(f"machine_leaf:{rec['model_id']}:{rec['leaf']}")
            else:
                why.append(rec.get("reason_event_id"))
        out[pid] = pd.DataFrame({"position": pd.Series(pos, index=idx, dtype=object),
                                 "rule_id": pd.Series([pid] * len(days), index=idx, dtype=object),
                                 "reason_event_id": pd.Series(why, index=idx, dtype=object)}, index=idx)
    return out


def engine_runs(cfg: VigilConfig, entries: Sequence[Mapping[str, Any]], players: Sequence[str], last: date,
                *, provisional_funding: bool = False) -> tuple[list[date], dict[str, dict[int, engine.EngineResult]]]:
    """One ``engine.run`` per account and leverage on ``[G, last]`` (futures, pinned costs).

    Final funding comes from ``funding_month`` Entries. With ``provisional_funding`` a Day without a
    published funding month gets funding 0 (the Provisional layer, Req 9.4); otherwise every Day
    must have Final funding.
    """
    g = cfg.goes_live_on
    days = _days(g, last)
    by_day = {date.fromisoformat(e["day_utc"]): e for e in entries if e["type"] == "candle"}
    ohlcv = _ohlc_frame([by_day[d] for d in days])
    fund = _funding_by_day(entries)
    if not provisional_funding:
        missing = [d for d in days if d not in fund]
        if missing:
            raise ValueError(f"no Final funding for {missing[0]}")
    f = pd.DataFrame({"funding_rate_sum": [fund.get(d, 0.0) for d in days]}, index=ohlcv.index)
    pos = account_positions(entries, players, days)
    out: dict[str, dict[int, engine.EngineResult]] = {}
    for pid in players:
        out[pid] = {}
        for lev in cfg.leverages:
            ecfg = engine.EngineConfig(mode="futures", leverage=lev, commission=COMMISSION, slippage=SLIPPAGE,
                                       initial_equity=float(INITIAL_EQUITY))
            out[pid][lev] = engine.run(ohlcv, pos[pid], f, ecfg)
    return days, out


def _fill_dict(row: Mapping[str, Any]) -> dict[str, Any]:
    return {"action": str(row["action"]), "side": str(row["side"]), "position": str(row["position"]),
            "units": float(row["units"]), "fill_price": float(row["fill_price"]),
            "commission": float(row["commission"]), "slippage": float(row["slippage"])}


def _liq_dict(liq: engine.Liquidation) -> dict[str, Any]:
    return {"day_utc": liq.day_utc.date().isoformat(), "price": float(liq.price), "position": liq.position,
            "units": float(liq.units), "equity_before": float(liq.equity_before), "gapped": bool(liq.gapped),
            "shortfall": float(liq.shortfall)}


def day_values(res: engine.EngineResult, i: int) -> dict[str, Any]:
    """The settled values of Day index ``i >= 1`` of one engine run."""
    return _RunView(res).day(i)


class _RunView:
    """Plain-Python columns of one engine run, so that many Days can be read without pandas lookups."""

    def __init__(self, res: engine.EngineResult) -> None:
        self.equity = res.equity.to_numpy(dtype=np.float64).tolist()
        self.returns = res.returns.to_numpy(dtype=np.float64).tolist()
        self.held = [str(x) for x in res.held.tolist()]
        self.units = res.ledger["units"].to_numpy(dtype=np.float64).tolist()
        self.index = res.equity.index
        self.fills: dict[pd.Timestamp, list[dict[str, Any]]] = {}
        for r in res.fills.to_dict("records"):
            self.fills.setdefault(pd.Timestamp(r["fill_day_utc"]), []).append(_fill_dict(r))
        self.liq = res.liquidation

    def day(self, i: int) -> dict[str, Any]:
        ts = self.index[i]
        liq = self.liq if (self.liq is not None and self.liq.day_utc == ts) else None
        return {"equity": self.equity[i], "return": self.returns[i - 1], "held": self.held[i],
                "units": self.units[i], "fills": [dict(f) for f in self.fills.get(ts, [])],
                "liquidation": None if liq is None else _liq_dict(liq)}


def settle_bodies(cfg: VigilConfig, entries: Sequence[Mapping[str, Any]], players: Sequence[str],
                  todo: Sequence[date]) -> list[dict[str, Any]]:
    """``settled`` bodies for ``todo`` from one run on ``[G, max(todo)]`` (prefix stability, task 4)."""
    if not todo:
        return []
    days, runs = engine_runs(cfg, entries, players, todo[-1])
    views = {pid: {lev: _RunView(runs[pid][lev]) for lev in cfg.leverages} for pid in players}
    cdays = {date.fromisoformat(e["day_utc"]): e["hash"] for e in entries if e["type"] == "candle"}
    fmon = {e["month"]: e["hash"] for e in entries if e["type"] == "funding_month"}
    first = (todo[0] - cfg.goes_live_on).days
    out = []
    for k, s in enumerate(todo):
        i = first + k
        out.append({
            "day_utc": s.isoformat(), "refs": {"candle": cdays[s], "funding_month": fmon[f"{s:%Y-%m}"]},
            "players": {pid: {str(lev): views[pid][lev].day(i) for lev in cfg.leverages} for pid in players},
        })
    return out


# ------------------------------------------------------------------------------------- replay


class RecordedUpstream:
    """Serves the input Entries of a Ledger in their recorded order, and nothing else.

    A request for anything other than the next recorded input is ``Missing``, as a 404 was when
    the Ledger was written; so the replay reaches the same order of Entries.
    """

    def __init__(self, inputs: Sequence[Mapping[str, Any]]) -> None:
        self.inputs = list(inputs)
        self.i = 0

    def _next(self, type_: str, key: str, value: str) -> Mapping[str, Any] | None:
        if self.i < len(self.inputs) and self.inputs[self.i]["type"] == type_ and self.inputs[self.i][key] == value:
            self.i += 1
            return self.inputs[self.i - 1]
        return None

    def candle(self, asset: str, day: date) -> CandleFile | Missing:
        e = self._next("candle", "day_utc", day.isoformat())
        if e is None:
            return Missing(vigil_store.vision_url("daily_klines", asset, day.isoformat()))
        return CandleFile(name=e["file"], sha256=e["file_sha256"], day=day, open=e["open"], high=e["high"],
                          low=e["low"], close=e["close"])

    def funding(self, asset: str, month: str) -> FundingMonth | Missing:
        e = self._next("funding_month", "month", month)
        if e is None:
            return Missing(vigil_store.vision_url("monthly_funding", asset, month))
        return FundingMonth(name=e["file"], sha256=e["file_sha256"], month=month, days=tuple(e["days"]))


INPUT_TYPES = ("candle", "funding_month")


def replay(cfg: VigilConfig, prereg_bytes: bytes, asset: str, entries: Sequence[Mapping[str, Any]],
           rule_positions: RulePositions, machine_inputs: MachineInputs | None = None) -> list[dict[str, Any]]:
    """Rebuild every Entry from the Genesis entry and the input Entries in their recorded order (P5)."""
    if not entries:
        return []
    inputs = [e for e in entries[1:] if e["type"] in INPUT_TYPES]
    up = RecordedUpstream(inputs)
    rebuilt: list[dict[str, Any]] = [dict(entries[0])]
    for _ in range(len(inputs) + 2):
        before = up.i
        r = run_asset(cfg, prereg_bytes, asset, rebuilt, up, rule_positions, {}, machine_inputs=machine_inputs)
        rebuilt = r.entries
        if up.i == before:
            break
    return rebuilt


def check_replay(cfg: VigilConfig, prereg_bytes: bytes, asset: str, entries: Sequence[Mapping[str, Any]],
                 rule_positions: RulePositions, machine_inputs: MachineInputs | None = None) -> None:
    """Req 10.4: the rebuilt Entries must equal the stored ones exactly, else ``LedgerError`` (exit 3)."""
    rebuilt = replay(cfg, prereg_bytes, asset, entries, rule_positions, machine_inputs)
    for i, (a, b) in enumerate(zip(entries, rebuilt)):
        if vigil_store.canonical_json(dict(a)) != vigil_store.canonical_json(b):
            raise vigil_store.LedgerError("replay differs from the stored entry", asset=asset, seq=i)
    if len(rebuilt) != len(entries):
        raise vigil_store.LedgerError(f"replay rebuilds {len(rebuilt)} entries, the Ledger has {len(entries)}",
                                      asset=asset, seq=min(len(rebuilt), len(entries)))


# --------------------------------------------------------------------------- detection limit (Req 14)


def _frac(x: float | int | str | Fraction) -> Fraction:
    """A pinned decimal as an exact Fraction (0.0363 is 363/10000, not the binary float)."""
    return x if isinstance(x, Fraction) else Fraction(str(x))


def mde(n: int, sigma: float) -> float | None:
    """Detection limit per day after ``n`` active Final Days: ``POWER_Z * sigma / sqrt(n)``; None for n = 0."""
    if isinstance(n, bool) or not isinstance(n, int) or n < 0:
        raise ValueError(f"n {n!r} must be an int >= 0")
    if not 0 < sigma < 1:
        raise ValueError(f"sigma {sigma!r} must be a daily fraction in (0, 1)")
    return None if n == 0 else POWER_Z * sigma / math.sqrt(n)


def mde_series(active: Sequence[bool], sigma: float) -> tuple[list[int], list[float | None]]:
    """``n`` and ``mde(n)`` after each Final Day, from the Player's non-FLAT flags at leverage 1 (Req 14.1)."""
    ns, out, n = [], [], 0
    for a in active:
        n += bool(a)
        ns.append(n)
        out.append(mde(n, sigma))
    return ns, out


def claim_per_day(annual: float | Fraction) -> Fraction:
    """Generous reading (Req 14.4): the cited annual figure / 252 trading days, as the rule's own daily edge."""
    return _frac(annual) / TRADING_DAYS_PER_YEAR


def days_needed(sigma: float | Fraction, annual: float | Fraction) -> int:
    """``n* = ceil((POWER_Z * sigma / delta)^2)`` active Days, in exact arithmetic."""
    d = claim_per_day(annual)
    if d <= 0:
        raise ValueError(f"claimed effect {annual!r} must be > 0")
    x = (_frac(POWER_Z) * _frac(sigma) / d) ** 2
    return math.ceil(x)


def active_share(rule_positions: RulePositions, days: pd.DatetimeIndex) -> dict[str, Fraction]:
    """Share of non-FLAT Decision Days of each rule over ``days`` (the development period), from the sky only."""
    frames = rule_positions(days)
    return {rid: Fraction(int((f["position"] != "FLAT").sum()), len(days)) for rid, f in frames.items()}


# ------------------------------------------------------------------------------- generated texts
# Templates describe positions, reasons and limits only. None compares Players or reacts to a result
# (Req 15.1); the forbidden words are checked on every exported string.

_WORD_RES = tuple(re.compile(r"(?<![a-z])" + re.escape(w) + r"(?![a-z])", re.IGNORECASE) for w in FORBIDDEN_WORDS)


def forbidden_words_in(text: str) -> list[str]:
    return [w for w, r in zip(FORBIDDEN_WORDS, _WORD_RES) if r.search(text)]


def _pct(x: float | Fraction, digits: int = 2) -> str:
    return f"{float(x) * 100:.{digits}f}%"


def _int(n: int) -> str:
    return f"{n:,}"


def _years(x: float | Fraction) -> str:
    return f"{float(x):,.0f}"


NO_CLAIM_TEXT = "No published effect size exists for this rule; the vigil can only report its detection limit."


def text_mde(n: int, limit: float | None) -> str:
    if limit is None:
        return ("No final day with an open position yet; the vigil cannot see any edge so far. "
                "A few weeks of trading cannot show an effect of the size claimed in the literature.")
    return (f"After {_int(n)} final days with an open position, this vigil cannot see an edge smaller than "
            f"{_pct(limit)} per day for this account. A few weeks of trading cannot show an effect of the size "
            f"claimed in the literature.")


def text_days_needed(rule_id: str, annual: float, n_star: int, years_active: Fraction,
                     years_calendar: Fraction) -> str:
    return (f"The effect claimed for {rule_id} in equity studies, about {_pct(_frac(annual))} a year "
            f"({_pct(claim_per_day(annual), 4)} per trading day), would need at least {_int(n_star)} days in the "
            f"rule's window, about {_years(years_active)} years of them (about {_years(years_calendar)} calendar "
            f"years at the rule's share of window days), before a test like this could see it.")


def text_rule_decision(rule_id: str, day: str, position: str, reason_event_id: str | None) -> str:
    if position == "FLAT":
        return f"For {day} the rule {rule_id} stands aside (FLAT): its sky state is absent."
    why = f"the sky event {reason_event_id}" if reason_event_id else "its sky state"
    return f"For {day} the rule {rule_id} holds {position}, because of {why}."


def text_machine_decision(day: str, position: str, model_id: str, leaf: int, horoscope: str) -> str:
    return f"For {day} the Machine holds {position}: model {model_id}, leaf {leaf}. Its learned horoscope: {horoscope}"


def text_twin_decision(day: str, position: str, source: str, coin: Mapping[str, str] | None) -> str:
    if position == "FLAT":
        return f"For {day} the twin of {source} stands aside (FLAT), as its source does."
    if coin is not None:
        bit = int(coin["digest"][:2], 16) >> 7
        return (f"For {day} a window of {source} opens; the coin decides the twin's side: sha256 of "
                f"\"{coin['message']}\" is {coin['digest']}, first bit {bit}, so the twin holds {position}.")
    return f"For {day} the twin of {source} keeps {position}, the side its coin gave when this window opened."


# --------------------------------------------------------------------------------- live exports

SCHEMA_VERSION = 1
LEDGER_DIR = "ledger"


def _dumps(obj: Any) -> bytes:
    return (vigil_store.canonical_json(obj) + "\n").encode("ascii")


def _kind(pid: str) -> tuple[str, str | None]:
    oracle, rid = pid.split("|", 1)
    if oracle == "chance":
        return "chance", (MACHINE_ID if rid == machine.MACHINE_RULE_ID else f"astrologer|{rid}")
    return oracle, None


def live_build_id(ledgers: Mapping[str, Sequence[Mapping[str, Any]]]) -> str:
    tips = "".join(es[-1]["hash"] if es else "" for _, es in sorted(ledgers.items()))
    return hashlib.sha256(tips.encode("ascii")).hexdigest()


def _decision_lookup(entries: Sequence[Mapping[str, Any]]) -> dict[str, dict[str, Mapping[str, Any]]]:
    out: dict[str, dict[str, Mapping[str, Any]]] = {}
    for e in entries:
        if e["type"] == "decisions":
            for d in e["decisions"]:
                for pid, rec in d["players"].items():
                    out.setdefault(pid, {})[d["day_utc"]] = rec
    return out


def decision_text(pid: str, day: str, rec: Mapping[str, Any]) -> str:
    oracle, rid = pid.split("|", 1)
    if oracle == "astrologer":
        return text_rule_decision(rid, day, rec["position"], rec.get("reason_event_id"))
    if pid == MACHINE_ID:
        return text_machine_decision(day, rec["position"], rec["model_id"], rec["leaf"], rec["text"])
    return text_twin_decision(day, rec["position"], rec["source"], rec.get("coin"))


def _trades(res: engine.EngineResult) -> list[dict[str, Any]]:
    def day(v: Any) -> str | None:
        return None if pd.isna(v) else pd.Timestamp(v).date().isoformat()
    return [{"trade_id": int(r["trade_id"]), "position": str(r["position"]), "entry_day_utc": day(r["entry_day_utc"]),
             "entry_reason_event_id": r["entry_reason_event_id"], "exit_day_utc": day(r["exit_day_utc"]),
             "exit_reason": str(r["exit_reason"])} for r in res.trades.to_dict("records")]


def _multiple(equity: float) -> str:
    return f"{equity / INITIAL_EQUITY:.3f}x"


def asset_export(cfg: VigilConfig, asset: str, entries: Sequence[Mapping[str, Any]], players: Sequence[str],
                 common: Mapping[str, Any]) -> dict[str, Any]:
    """``<SYMBOL>.json``: per account in file order, equity per leverage from G, Final and Provisional."""
    g = cfg.goes_live_on
    last = last_candle_day(entries)
    final = {e["day_utc"]: e for e in entries if e["type"] == "settled"}
    days = _days(g, last) if last is not None else []
    runs: dict[str, dict[int, engine.EngineResult]] = {}
    if len(days) >= 2:
        _, runs = engine_runs(cfg, entries, players, last, provisional_funding=True)
    out_players = []
    views = {pid: {lev: _RunView(r) for lev, r in levs.items()} for pid, levs in runs.items()}
    for pid in players:
        kind, twin_of = _kind(pid)
        rec: dict[str, Any] = {"id": pid, "kind": kind, "twin_of": twin_of, "equity": {}, "liquidation": {},
                               "trades": {}, "latest": {}}
        for lev in cfg.leverages:
            L = str(lev)
            eq = [float(INITIAL_EQUITY)] if days else []
            for i, d in enumerate(days[1:], start=1):
                s = final.get(d.isoformat())
                eq.append(s["players"][pid][L]["equity"] if s is not None else views[pid][lev].equity[i])
            res = runs.get(pid, {}).get(lev)
            rec["equity"][L] = eq
            rec["liquidation"][L] = None if res is None or res.liquidation is None else _liq_dict(res.liquidation)
            rec["trades"][L] = [] if res is None else _trades(res)
            rec["latest"][L] = None if not eq else {"equity": eq[-1], "display": _multiple(eq[-1])}
        held = [] if not days else ["FLAT"] + [
            (final[d.isoformat()]["players"][pid]["1"]["held"] if d.isoformat() in final
             else views[pid][1].held[i]) for i, d in enumerate(days[1:], start=1)]
        rec["held"] = held
        out_players.append(rec)
    return {**common, "schema": "live-asset", "asset": asset, "days": [d.isoformat() for d in days],
            "provisional": [False] + [d.isoformat() not in final for d in days[1:]] if days else [],
            "last_candle_day": None if last is None else last.isoformat(),
            "last_final_day": max(final) if final else None, "players": out_players,
            "equity_unit": "account equity in USDT-equivalent paper units; starting stake 10000"}


def tomorrow_export(cfg: VigilConfig, ledgers: Mapping[str, Sequence[Mapping[str, Any]]], players: Sequence[str],
                    sky_snapshot: Callable[[date], Mapping[str, Any]] | None, common: Mapping[str, Any]) -> dict[str, Any]:
    """``tomorrow.json``: the next Decision Day after the last candle Day, per asset, with reasons."""
    assets = {}
    for asset, entries in ledgers.items():
        last = last_candle_day(entries)
        day = cfg.goes_live_on if last is None else last + _ONE
        iso = day.isoformat()
        look = _decision_lookup(entries)
        recs = []
        for pid in players:
            if pid == REFERENCE_ID:
                continue
            if cfg.ends_on is not None and day > cfg.ends_on:
                recs.append({"id": pid, "status": "ended"})
                continue
            r = look.get(pid, {}).get(iso)
            if r is None:
                m = _month_start(day)
                recs.append({"id": pid, "status": "pending", "waits_for": f"{asset}-1d-{m.isoformat()}.zip"})
                continue
            item: dict[str, Any] = {"id": pid, "status": "decided", "position": r["position"],
                                    "text": decision_text(pid, iso, r)}
            if "coin" in r:
                item["coin"] = r["coin"]
                item["source"] = r["source"]
            if pid == MACHINE_ID:
                item.update(model_id=r["model_id"], leaf=r["leaf"])
            if pid.startswith("astrologer|"):
                item["reason_event_id"] = r.get("reason_event_id")
            recs.append(item)
        assets[asset] = {"decision_day_utc": iso, "decision_instant_utc": f"{(day + _ONE).isoformat()}T00:00:00Z",
                         "fill": f"open of {(day + _ONE).isoformat()}",
                         "sky": None if sky_snapshot is None else dict(sky_snapshot(day)), "players": recs}
    return {**common, "schema": "live-tomorrow", "assets": assets}


def detection_export(cfg: VigilConfig, ledgers: Mapping[str, Sequence[Mapping[str, Any]]], players: Sequence[str],
                     rule_ids: Sequence[str], dev_share: Mapping[str, Fraction], common: Mapping[str, Any]) -> dict[str, Any]:
    assets = {}
    for asset, entries in ledgers.items():
        sigma = cfg.sigma[asset][0]
        settled = [e for e in entries if e["type"] == "settled"]
        prs = []
        for pid in players:
            if pid == REFERENCE_ID:
                continue
            active = [e["players"][pid]["1"]["held"] != "FLAT" for e in settled]
            ns, lim = mde_series(active, sigma)
            n, cur = (ns[-1], lim[-1]) if ns else (0, None)
            prs.append({"id": pid, "days": [e["day_utc"] for e in settled], "n": ns,
                        "mde_pct": [None if x is None else x * 100 for x in lim],
                        "current": {"n": n, "mde_pct": None if cur is None else cur * 100,
                                    "display": "none yet" if cur is None else _pct(cur), "text": text_mde(n, cur)}})
        assets[asset] = {"players": prs}
    claims = []
    for rid in rule_ids:
        c = cfg.claims.get(rid)
        if c is None:
            claims.append({"rule_id": rid, "claim": None, "text": NO_CLAIM_TEXT})
            continue
        a = dev_share[rid]
        per = {}
        for asset in ledgers:
            n_star = days_needed(cfg.sigma[asset][0], c.annual)
            ya = Fraction(n_star, 365)
            yc = ya / a if a > 0 else None
            per[asset] = {"n_star": n_star, "n_star_display": _int(n_star), "years_active": float(ya),
                          "years_calendar": None if yc is None else float(yc),
                          "text": text_days_needed(rid, c.annual, n_star, ya, yc if yc is not None else ya)}
        claims.append({"rule_id": rid, "claim": {"annual": c.annual, "source": c.source,
                                                  "per_day": float(claim_per_day(c.annual)),
                                                  "per_day_display": _pct(claim_per_day(c.annual), 4)},
                       "active_share": float(a), "assets": per})
    if any(p == MACHINE_ID for p in players):
        claims.append({"rule_id": machine.MACHINE_RULE_ID, "claim": None, "text": NO_CLAIM_TEXT})
    return {**common, "schema": "live-detection", "power_z": POWER_Z,
            "trading_days_per_year": TRADING_DAYS_PER_YEAR,
            "sigma": {a: {"value": cfg.sigma[a][0], "source": cfg.sigma[a][1]} for a in ledgers},
            "assets": assets, "claims": claims}


def build_exports(cfg: VigilConfig, prereg_bytes: bytes, ledgers: Mapping[str, Sequence[Mapping[str, Any]]], *,
                  rule_ids: Sequence[str], with_machine: bool, dev_share: Mapping[str, Fraction],
                  sky_snapshot: Callable[[date], Mapping[str, Any]] | None = None,
                  prereg_path: str = "rules/vigil.yaml") -> dict[str, bytes]:
    """Every file of ``web/data/live/`` (relative path -> bytes), Ledgers included. Pure and deterministic."""
    players = account_ids(rule_ids, with_machine)
    build = live_build_id(ledgers)
    common = {"schema_version": SCHEMA_VERSION, "live_build_id": build, "disclaimer": report.DISCLAIMER}
    files: dict[str, bytes] = {}
    for asset in cfg.assets:
        if asset in ledgers:
            files[f"{LEDGER_DIR}/{asset}.jsonl"] = vigil_store.serialize(ledgers[asset])
            files[f"{asset}.json"] = _dumps(asset_export(cfg, asset, ledgers[asset], players, common))
    files["tomorrow.json"] = _dumps(tomorrow_export(cfg, ledgers, players, sky_snapshot, common))
    files["detection.json"] = _dumps(detection_export(cfg, ledgers, players, rule_ids, dev_share, common))
    listed = [{"path": p, "sha256": hashlib.sha256(b).hexdigest(), "size": len(b)} for p, b in sorted(files.items())
              if not p.startswith(LEDGER_DIR + "/")]
    assets = {}
    for asset, es in ledgers.items():
        raw = files[f"{LEDGER_DIR}/{asset}.jsonl"]
        st = settled_days(es)
        last = last_candle_day(es)
        assets[asset] = {"entries": len(es), "chain_tip": es[-1]["hash"] if es else None,
                         "last_candle_day": None if last is None else last.isoformat(),
                         "last_final_day": st[-1].isoformat() if st else None,
                         "ledger": {"path": f"{LEDGER_DIR}/{asset}.jsonl", "sha256": hashlib.sha256(raw).hexdigest(),
                                    "size": len(raw)}}
    files["index.json"] = _dumps({**common, "schema": "live-index", "goes_live_on": cfg.goes_live_on.isoformat(),
                                  "live_start": cfg.live_start.isoformat(),
                                  "ends_on": None if cfg.ends_on is None else cfg.ends_on.isoformat(),
                                  "prereg": {"path": prereg_path, "sha256": hashlib.sha256(prereg_bytes).hexdigest()},
                                  "assets": assets, "files": listed})
    return files


def published_tips(index_bytes: bytes | None) -> dict[str, tuple[str | None, int | None]]:
    """Chain tip and Entry count per asset from the last published ``index.json`` (for ``verify_tip``)."""
    if index_bytes is None:
        return {}
    doc = json.loads(index_bytes.decode("ascii"))
    return {a: (v["chain_tip"], v["entries"]) for a, v in doc["assets"].items()}


def update(cfg: VigilConfig, prereg_bytes: bytes, ledgers: Mapping[str, Sequence[Mapping[str, Any]]],
           upstream: Upstream, rule_positions: RulePositions, machine_inputs: Mapping[str, MachineInputs] | None,
           genesis_bodies: Mapping[str, Mapping[str, Any]], *, dev_share: Mapping[str, Fraction],
           sky_snapshot: Callable[[date], Mapping[str, Any]] | None = None,
           prereg_path: str = "rules/vigil.yaml") -> tuple[dict[str, AssetRun], dict[str, bytes]]:
    """Replay check, run and exports for every asset (steps 4-6 of design.md, "Architecture").

    The Ledgers must already have passed ``verify_chain`` and ``verify_tip``. Raises
    ``LedgerError`` (exit 3) or ``VigilDataError`` (exit 2) before returning any file, so a failing
    run writes nothing.
    """
    runs: dict[str, AssetRun] = {}
    for asset in cfg.assets:
        es = list(ledgers.get(asset, []))
        mi = None if machine_inputs is None else machine_inputs[asset]
        check_replay(cfg, prereg_bytes, asset, es, rule_positions, mi)
        runs[asset] = run_asset(cfg, prereg_bytes, asset, es, upstream, rule_positions, genesis_bodies[asset],
                                machine_inputs=mi)
    rule_ids = runs[cfg.assets[0]].rule_ids
    files = build_exports(cfg, prereg_bytes, {a: r.entries for a, r in runs.items()}, rule_ids=rule_ids,
                          with_machine=machine_inputs is not None, dev_share=dev_share, sky_snapshot=sky_snapshot,
                          prereg_path=prereg_path)
    return runs, files


def summary_line(run: AssetRun) -> str:
    """Req 12.2: Entries appended, last candle Day, last Final day (and what the asset waits for)."""
    last = last_candle_day(run.entries)
    st = settled_days(run.entries)
    waits = [w for w in (run.waiting_for, run.waiting_for_funding) if w]
    tail = f"; waiting for {', '.join(waits)}" if waits else ""
    return (f"{run.asset}: {run.appended} entries appended, last candle day "
            f"{last.isoformat() if last else 'none'}, last final day {st[-1].isoformat() if st else 'none'}{tail}")


# ------------------------------------------------------------------------- real sky adapters (run 5)
# The sky the run loop and the exports need, from a loaded ephemeris (astronomy only, no market data).
# Each adapter caches what it computed; a value never depends on the cached span (tests check it on
# synthetic dates after 2026-11-01), so a replay in a new process gives the same bytes.


def _check_idx(idx: pd.DatetimeIndex) -> pd.DatetimeIndex:
    if not isinstance(idx, pd.DatetimeIndex) or len(idx) == 0 or idx.tz is None:
        raise ValueError("expected a non-empty UTC DatetimeIndex of Days")
    return idx


class RuleSky:
    """``RulePositions`` of the frozen Astrologer rules: ``rules.positions`` on a cached Sky context.

    A context covers ``[first requested Day, last requested Day + pad_days]`` (plus the rules module's
    own margin); a request outside every cached context builds a new one.
    """

    def __init__(self, ephemeris: Any, rule_set: rules.RuleSet, *, pad_days: int = 366) -> None:
        self._eph = ephemeris
        self._rules = tuple(rule_set.rules)
        self._pad = pd.Timedelta(days=int(pad_days))
        self._ctx: list[tuple[pd.Timestamp, pd.Timestamp, Any]] = []

    @property
    def rule_ids(self) -> tuple[str, ...]:
        return tuple(r.id for r in self._rules)

    def __call__(self, idx: pd.DatetimeIndex) -> dict[str, pd.DataFrame]:
        idx = _check_idx(idx)
        ctx = next((c for a, b, c in self._ctx if a <= idx[0] and idx[-1] <= b), None)
        if ctx is None:
            last = idx[-1] + self._pad
            days = pd.date_range(idx[0], last, freq="D", name="ts_utc").as_unit("ns")
            ctx = rules.build_sky_context(self._eph, days, self._rules)
            self._ctx.append((idx[0], last, ctx))
        return {r.id: rules.positions(r, idx, ctx).to_positions_frame() for r in self._rules}


class SkyFeatures:
    """``FeatureFn``: ``machine.sky_features`` over whole calendar years from 2020-01-01, cached.

    Events are detected with ``machine.ECLIPSE_MARGIN_DAYS`` on each side, as ``machine-dev`` and
    ``final`` do; rows come from year blocks, so a row does not depend on the cached span.
    """

    def __init__(self, ephemeris: Any, *, start: pd.Timestamp | None = None) -> None:
        self._eph = ephemeris
        self._start = pd.Timestamp(market.DEV_START) if start is None else pd.Timestamp(start)
        self._X: pd.DataFrame | None = None

    def __call__(self, idx: pd.DatetimeIndex) -> pd.DataFrame:
        idx = _check_idx(idx)
        X = self._X
        if X is None or idx[0] < X.index[0] or idx[-1] > X.index[-1]:
            first = min(self._start, idx[0])
            last = pd.Timestamp(year=int(idx[-1].year), month=12, day=31, tz="UTC")
            if X is not None:
                first, last = min(first, X.index[0]), max(last, X.index[-1])
            days = pd.date_range(first, last, freq="D", name="ts_utc").as_unit("ns")
            margin = timedelta(days=machine.ECLIPSE_MARGIN_DAYS)
            t0 = days[0].to_pydatetime() + timedelta(days=1) - margin
            t1 = days[-1].to_pydatetime() + timedelta(days=1) + margin
            X = self._X = machine.sky_features(self._eph, days, sky.detect(self._eph, t0, t1))
        out = X.reindex(idx)
        if out.isna().to_numpy().any():
            raise ValueError("requested Days are not whole UTC days")
        out.index = idx
        return out


SKY_FRAME = "geocentric apparent ecliptic of date (tropical), at the Decision instant 00:00 UTC of Day + 1"
MOON_PHASES = (
    ("new", "New Moon"), ("waxing_crescent", "Waxing crescent"), ("first_quarter", "First quarter"),
    ("waxing_gibbous", "Waxing gibbous"), ("full", "Full Moon"), ("waning_gibbous", "Waning gibbous"),
    ("last_quarter", "Last quarter"), ("waning_crescent", "Waning crescent"),
)  # the act-1 names and index rule (export.MOON_PHASE_NAMES, phase_name_index)
NO_RETRO_BODIES = ("sun", "moon")


def snapshot_from_longitudes(day: date, lons: Mapping[str, Sequence[float]]) -> dict[str, Any]:
    """The ``sky`` of ``tomorrow.json`` from each body's longitudes at ``tau = Day + 1`` and ``tau + 1 day``.

    Rounding as act 1 exports it: ``lon10 = floor(lon * 10 + 0.5) mod 3600``, sign ``lon10 // 300``;
    retrograde when the longitude decreases over the next day; Moon phase angle
    ``floor((moon - sun) mod 360 + 0.5) mod 360`` and name index ``((2 deg + 45) div 90) mod 8``.
    """
    tau = day + _ONE
    bodies = []
    for b in sky.SUPPORTED_BODIES:
        a, z = (float(x) for x in lons[b])
        l10 = int(math.floor(a * 10.0 + 0.5)) % 3600
        sign, deg10 = l10 // 300, l10 % 300
        sign_name = sky.SIGNS[sign].capitalize()
        retro = None if b in NO_RETRO_BODIES else bool(((z - a + 180.0) % 360.0) - 180.0 < 0.0)
        bodies.append({"body": b, "name": b.capitalize(), "lon10": l10, "sign": sign, "sign_name": sign_name,
                       "deg10": deg10, "display": f"{deg10 // 10}.{deg10 % 10}\u00b0 {sign_name}",
                       "retrograde": retro})
    phi = (float(lons["moon"][0]) - float(lons["sun"][0])) % 360.0
    deg = int(math.floor(phi + 0.5)) % 360
    k = ((2 * deg + 45) // 90) % 8
    return {"decision_day_utc": day.isoformat(), "instant_utc": f"{tau.isoformat()}T00:00:00Z", "frame": SKY_FRAME,
            "bodies": bodies, "moon_phase": {"deg": deg, "display": f"{deg}\u00b0", "key": MOON_PHASES[k][0],
                                             "name": MOON_PHASES[k][1]}}


class SkySnapshot:
    """``sky_snapshot`` for ``tomorrow.json``: the sky at the Decision instant of a Day."""

    def __init__(self, ephemeris: Any) -> None:
        self._eph = ephemeris

    def __call__(self, day: date) -> dict[str, Any]:
        from datetime import datetime, timezone

        tau = datetime(day.year, day.month, day.day, tzinfo=timezone.utc) + _ONE
        lons = {b: sky.ecliptic_longitudes(self._eph, b, [tau, tau + _ONE]) for b in sky.SUPPORTED_BODIES}
        return snapshot_from_longitudes(day, lons)


# ------------------------------------------------------------------------------- Genesis (run 5)


def runtime_versions() -> dict[str, str]:
    """The package, numpy, pandas and scikit-learn versions recorded in the Genesis entry (Req 10.2)."""
    import astral_autopsy

    return {"astral_autopsy": astral_autopsy.__version__, "numpy": np.__version__, "pandas": pd.__version__,
            "sklearn": machine.SKLEARN_VERSION}


def genesis_body(cfg: VigilConfig, asset: str, prereg_bytes: bytes, *, versions: Mapping[str, str],
                 de421_sha256: str, prelive_files: Sequence[Mapping[str, str]]) -> dict[str, Any]:
    """The full Genesis body of one asset (Req 10.2): dates, the three bound sha256 values, versions,
    the ephemeris sha256 and every Pre-live file with its sha256 (names and hashes only, no value)."""
    if asset not in cfg.assets:
        raise ValueError(f"unknown asset {asset!r}")
    if not _HEX64_RE.fullmatch(de421_sha256 or ""):
        raise ValueError("de421_sha256 must be 64 lowercase hex digits")
    files = [{"name": str(f["name"]), "sha256": str(f["sha256"])} for f in prelive_files]
    if not files or any(not _HEX64_RE.fullmatch(f["sha256"]) for f in files):
        raise ValueError("prelive_files must be a non-empty list of {name, sha256}")
    if versions.get("sklearn") != cfg.sklearn_version:
        raise VigilConfigError(f"scikit-learn {versions.get('sklearn')} differs from the pinned {cfg.sklearn_version}")
    return {"asset": asset, "goes_live_on": cfg.goes_live_on.isoformat(), "live_start": cfg.live_start.isoformat(),
            "prereg_sha256": hashlib.sha256(prereg_bytes).hexdigest(), "astrologer_sha256": cfg.astrologer_sha256,
            "final_evaluation_sha256": cfg.final_evaluation_sha256, "versions": dict(versions),
            "de421_sha256": de421_sha256, "prelive_sources": files}


def check_genesis_inputs(entries: Sequence[Mapping[str, Any]], body: Mapping[str, Any], *, asset: str) -> None:
    """An existing Ledger's Genesis must name the same ephemeris and Pre-live files as this run (exit 3)."""
    if not entries:
        return
    g = entries[0]
    for k in ("de421_sha256", "prelive_sources"):
        if g.get(k) != body.get(k):
            raise vigil_store.LedgerError(f"genesis value {k!r} differs from this run's inputs", asset=asset, seq=0)
