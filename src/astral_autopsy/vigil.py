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
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Protocol

import pandas as pd

from astral_autopsy import market, rules, vigil_store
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
USER_AGENT = "astral-autopsy-vigil"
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


@dataclass(frozen=True, slots=True)
class Response:
    status: int
    body: bytes
    redirect: str | None = None  # Location of a 3xx answer; never followed


class Transport(Protocol):
    def __call__(self, url: str, *, timeout: float, max_bytes: int, headers: Mapping[str, str]) -> Response: ...


def fetch(url: str, transport: Transport) -> Fetched | Missing:
    """GET one allowlisted public file through ``transport`` (Req 8.1, 8.2).

    The URL is checked before the transport is called. A 404 is ``Missing``; any other non-200
    status, a redirect, an over-size body or a transport error raises ``FetchError`` (exit 2).
    The package ships no default transport (see tasks.md, task 5: owner item).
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


class Upstream(Protocol):
    def candle(self, asset: str, day: date) -> CandleFile | Missing: ...

    def funding(self, asset: str, month: str) -> FundingFile | Missing: ...


# A stub-able sky: Anchor-based Day list -> {rule_id: Positions frame} in rule-file order.
RulePositions = Callable[[pd.DatetimeIndex], Mapping[str, pd.DataFrame]]

_CODE = {"LONG": 1, "FLAT": 0, "SHORT": -1}
_NAME = {1: "LONG", 0: "FLAT", -1: "SHORT"}


@dataclass
class AssetRun:
    asset: str
    entries: list[dict[str, Any]]
    appended: int
    waiting_for: str | None = None
    log: list[str] = field(default_factory=list)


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
) -> AssetRun:
    """One run for one asset (design.md, "One run, per asset"): Astrologer rules and their Twins.

    Pure apart from ``upstream``. Raises ``VigilDataError`` on a bad file: the caller then keeps the
    Ledger of this asset unchanged. ``max_new_candles`` limits how many Days one run takes (tests of
    batching independence); the CLI never passes it.
    """
    run = AssetRun(asset=asset, entries=[dict(e) for e in entries], appended=0)
    if not run.entries:
        if genesis_body.get("asset") != asset:
            raise ValueError("genesis body must name the asset")
        run.entries = vigil_store.append([], "genesis", genesis_body, prereg_bytes=prereg_bytes)
        run.appended = 1
    _append_astrologer(cfg, run, rule_positions)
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
        _append_astrologer(cfg, run, rule_positions)
        taken += 1
    return run
