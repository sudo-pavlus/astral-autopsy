"""Tests for the Vigil core (spec: .kiro/specs/vigil, tasks 1-8).

Offline and deterministic. Every Upstream file here is synthetic, seeded and dated after
2026-11-01; no test reads data/cache/, the ephemeris or any sealed-period file, and no test lifts
the Seal. The sky is a stub that returns Positions frames.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import inspect
import json
import math
import os
import random
import re
import socket
import zipfile
from datetime import date, datetime, timedelta, timezone
from fractions import Fraction
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from astral_autopsy import engine, machine, market, report, vigil, vigil_store
from astral_autopsy import rules as rules_mod
from astral_autopsy.engine import EngineConfig
from astral_autopsy.vigil import VigilConfigError, VigilDataError
from astral_autopsy.vigil_store import LedgerError, Missing

UTC = timezone.utc
REPO = Path(__file__).resolve().parents[1]
SRC = REPO / "src" / "astral_autopsy"
FIXTURES = REPO / "tests" / "fixtures" / "vigil"
PREREG = FIXTURES / "vigil.yaml"
SAMPLE_ROOT = REPO / "data" / "sample"
G = date(2026, 12, 5)
DAY_MS = 86_400_000
HOUR_MS = 3_600_000


# ------------------------------------------------------------------------------ no network


def _no_network(*args: object, **kwargs: object) -> None:
    raise RuntimeError("network disabled in Vigil tests")


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Req 19.4: any attempt to connect fails loudly."""
    monkeypatch.setattr(socket.socket, "connect", _no_network)
    monkeypatch.setattr(socket, "create_connection", _no_network)

def test_no_network_fixture_active() -> None:
    with pytest.raises(RuntimeError, match="network disabled"):
        socket.create_connection(("data.binance.vision", 443))
    s = socket.socket()
    try:
        with pytest.raises(RuntimeError, match="network disabled"):
            s.connect(("127.0.0.1", 9))
    finally:
        s.close()


# ------------------------------------------------------------------------------ helpers


def prereg_text() -> str:
    return PREREG.read_text(encoding="utf-8")


def cfg() -> vigil.VigilConfig:
    return vigil.parse_config(prereg_text())


def ms_of(d: date, hour: int = 0) -> int:
    return int(datetime(d.year, d.month, d.day, hour, tzinfo=UTC).timestamp()) * 1000


def _zip_with_sidecar(path: Path, member: str, data: bytes, checksum: str = "ok") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as zf:
        info = zipfile.ZipInfo(member, date_time=(2026, 12, 1, 0, 0, 0))  # fixed: byte-identical zips
        zf.writestr(info, data)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if checksum == "bad":
        digest = ("0" if digest[0] != "0" else "1") + digest[1:]
    if checksum != "missing":
        path.with_name(path.name + ".CHECKSUM").write_text(f"{digest}  {path.name}\n")
    return path


def synth_candle(asset: str, d: date) -> tuple[float, float, float, float]:
    """Seeded made-up OHLC for one Day; the seed is the asset and the date, nothing real."""
    seed = int(hashlib.sha256(f"synth|{asset}|{d.isoformat()}".encode()).hexdigest()[:8], 16)
    rng = np.random.default_rng(seed)
    o = float(round(100.0 + 50.0 * rng.random(), 2))
    c = float(round(o * (1 + rng.normal(0, 0.03)), 2))
    h = float(round(max(o, c) * (1 + 0.02 * rng.random()), 2))
    lo = float(round(min(o, c) * (1 - 0.02 * rng.random()), 2))
    return o, h, lo, c


def write_daily_kline(root: Path, asset: str, d: date, *, unit: str = "ms", checksum: str = "ok") -> Path:
    o, h, lo, c = synth_candle(asset, d)
    ot, ct = ms_of(d), ms_of(d) + DAY_MS - 1
    if unit == "us":
        ot, ct = ot * 1000, ct * 1000 + 999
    row = [str(ot), repr(o), repr(h), repr(lo), repr(c), "10.0", str(ct), "1000.0", "50", "5.0", "500.0", "0"]
    rel = vigil_store.vision_relpath("daily_klines", asset, d.isoformat())
    path = root / rel
    return _zip_with_sidecar(path, path.stem + ".csv", (",".join(row) + "\n").encode("ascii"), checksum)


def write_monthly_funding(root: Path, asset: str, month: str, *, unit: str = "ms", checksum: str = "ok") -> Path:
    y, m = (int(x) for x in month.split("-"))
    t0 = date(y, m, 1)
    t1 = date(y + (m == 12), m % 12 + 1, 1)
    rows = ["calc_time,funding_interval_hours,last_funding_rate"]
    s, k = ms_of(t0), 0
    rng = np.random.default_rng(y * 100 + m)
    while s < ms_of(t1):
        v = s + 7  # a few ms of jitter, as in the real files
        if unit == "us":
            v = v * 1000 + 123
        rate = float(round(rng.normal(0.0001, 0.0001), 8))
        rows.append(f"{v},8,{rate!r}")
        s += 8 * HOUR_MS
        k += 1
    rel = vigil_store.vision_relpath("monthly_funding", asset, month)
    path = root / rel
    return _zip_with_sidecar(path, path.stem + ".csv", ("\n".join(rows) + "\n").encode("ascii"), checksum)


STUB_RULES = ("stub-cycle-long-short", "stub-sometimes-short")


def stub_positions(idx: pd.DatetimeIndex) -> dict[str, pd.DataFrame]:
    """A causal stub sky: each Day's position depends only on that Day's date."""
    out = {}
    for rid in STUB_RULES:
        pos, why = [], []
        for ts in idx:
            o = ts.date().toordinal()
            if rid == STUB_RULES[0]:
                p = "LONG" if (o // 4) % 2 == 0 else "SHORT"
            else:
                p = "SHORT" if o % 9 in (2, 3, 4) else "FLAT"
            pos.append(p)
            why.append(None if p == "FLAT" else f"stub-event-{o // 4}")
        out[rid] = pd.DataFrame(
            {"position": pd.Series(pos, dtype=object, index=idx), "rule_id": pd.Series([rid] * len(idx), dtype=object, index=idx),
             "reason_event_id": pd.Series(why, dtype=object, index=idx)},
            index=idx,
        )
    return out


def genesis_body(asset: str) -> dict:
    c = cfg()
    return {
        "asset": asset, "goes_live_on": c.goes_live_on.isoformat(), "live_start": c.live_start.isoformat(),
        "prereg_sha256": hashlib.sha256(PREREG.read_bytes()).hexdigest(),
        "astrologer_sha256": c.astrologer_sha256, "final_evaluation_sha256": c.final_evaluation_sha256,
        "versions": {"sklearn": c.sklearn_version}, "prelive_sources": [],
    }


def do_run(upstream_root: Path, ledger: Path, asset: str = "BTCUSDT", max_new: int | None = None) -> vigil.AssetRun:
    """A miniature live-update for one asset: verify, run, write atomically on success only."""
    prereg = PREREG.read_bytes()
    entries = vigil_store.parse_ledger(ledger.read_bytes(), asset=asset) if ledger.exists() else []
    vigil_store.verify_chain(entries, prereg, asset=asset)
    run = vigil.run_asset(cfg(), prereg, asset, entries, vigil_store.UpstreamCache(upstream_root),
                          stub_positions, genesis_body(asset), max_new_candles=max_new)
    vigil_store.write_atomic(ledger, vigil_store.serialize(run.entries))
    return run


# ---------------------------------------------------------------- task 1: constants, ignore rules


def test_constants_pinned() -> None:
    assert vigil.DECISION_HORIZON_DAYS == 7
    assert vigil.MIN_GO_LIVE == date(2026, 11, 1) == market.TEST_END.date()
    assert (vigil.EXIT_OK, vigil.EXIT_DATA, vigil.EXIT_LEDGER, vigil.EXIT_CONFIG) == (0, 2, 3, 4)
    assert vigil.SALT == "astral-autopsy-vigil-2026"
    assert vigil.PUBLICATION_LAG_DAYS == 0
    assert vigil.CHANCE_SCHEME == "window_twin" and vigil.SETTLEMENT == "monthly_funding_file"
    assert vigil.POWER_Z == 2.8 and vigil.TRADING_DAYS_PER_YEAR == 252
    assert (vigil.COMMISSION, vigil.SLIPPAGE) == (engine.DEFAULT_COMMISSION, engine.DEFAULT_SLIPPAGE)
    assert vigil.INITIAL_EQUITY == engine.DEFAULT_INITIAL_EQUITY
    assert vigil.LEVERAGES == engine.LEVERAGES
    assert vigil.FETCH_TIMEOUT_S == 30 and vigil.FETCH_MAX_BYTES == 5 * 1024 * 1024
    assert vigil.USER_AGENT == "astral-autopsy-vigil"
    assert set(vigil.FORBIDDEN_WORDS) == {"winner", "winning", "wins", "leads", "leader", "ahead", "beats",
                                          "beating", "outperform", "best", "worst", "alive", "cause of death"}
    assert vigil.URL_PREFIXES == (
        "https://data.binance.vision/data/spot/daily/klines/BTCUSDT/1d/",
        "https://data.binance.vision/data/spot/daily/klines/ETHUSDT/1d/",
        "https://data.binance.vision/data/futures/um/monthly/fundingRate/BTCUSDT/",
        "https://data.binance.vision/data/futures/um/monthly/fundingRate/ETHUSDT/",
    )


def _ignored_patterns() -> list[str]:
    lines = (REPO / ".gitignore").read_text(encoding="utf-8").splitlines()
    return [ln.strip() for ln in lines if ln.strip() and not ln.lstrip().startswith("#")]


def test_gitignore_keeps_kiro_and_live() -> None:
    pats = _ignored_patterns()
    assert "data/live-cache/" in pats
    for p in pats:
        assert not p.lstrip("/").startswith((".kiro", "web/data", "*.json", "*.jsonl", "*.yaml")), p
        assert p not in {"web/", "web", "data/", "data", "*"}, p


# ------------------------------------------------------------- task 2: pre-registration and dates


def _with(text: str, old: str, new: str) -> str:
    assert old in text, old
    return text.replace(old, new, 1)


def test_prereg_fixture_parses() -> None:
    c = cfg()
    assert c.goes_live_on == G and c.live_start == date(2026, 12, 6) and c.ends_on is None
    assert c.assets == ("BTCUSDT", "ETHUSDT") and c.salt == vigil.SALT
    assert c.sigma["BTCUSDT"][0] == 0.0363
    assert c.claims["mercury-retrograde-short"].annual == 0.0333


@pytest.mark.parametrize(
    "old, new, pattern",
    [
        ("version: 1\n", "version: 1\nextra: 1\n", "unknown key"),
        ("settlement: monthly_funding_file\n", "", r"missing key\(s\) \['settlement'\]"),
        ("decision_horizon_days: 7\n", "decision_horizon_days: 7\ndecision_horizon_days: 7\n", "duplicate key"),
        ("  salt: \"astral-autopsy-vigil-2026\"\n", "  salt: \"astral-autopsy-vigil-2026\"\n  pepper: x\n", "chance: unknown"),
        ("  publication_lag_days: 0\n", "", r"machine: missing"),
        ("  scheme: window_twin\n", "  scheme: daily_flip\n", "chance.scheme"),
        ("  salt: \"astral-autopsy-vigil-2026\"\n", "  salt: \"other\"\n", "chance.salt"),
        ("  leverages: [1, 2, 3]\n", "  leverages: [1, 2]\n", "engine.leverages"),
        ("  commission: 0.001\n", "  commission: 0.0\n", "engine.commission"),
        ("decision_horizon_days: 7\n", "decision_horizon_days: 8\n", "decision_horizon_days"),
        ("goes_live_on: \"2026-12-05\"", "goes_live_on: 2026-12-05", "quoted date"),
        ("assets: [BTCUSDT, ETHUSDT]", "assets: [BTCUSDT]", "assets"),
        ("ends_on: null", "ends_on: \"2026-12-01\"", "ends_on"),
        ("  power_z: 2.8\n", "  power_z: 3.0\n", "detection.power_z"),
        ("version: 1\n", "<<: {a: 1}\nversion: 1\n", "merge keys"),
    ],
)
def test_prereg_strict_parse(old: str, new: str, pattern: str) -> None:
    with pytest.raises(VigilConfigError, match=pattern):
        vigil.parse_config(_with(prereg_text(), old, new))


def test_live_dates() -> None:
    t = prereg_text()
    with pytest.raises(VigilConfigError, match="live_start"):
        vigil.parse_config(_with(t, 'live_start: "2026-12-06"', 'live_start: "2026-12-07"'))
    with pytest.raises(VigilConfigError, match="preregistered_on"):
        vigil.parse_config(_with(t, 'preregistered_on: "2026-12-04"', 'preregistered_on: "2026-12-06"'))
    for bad in ("2026-10-31", "2024-06-01", "2020-01-01"):
        nxt = (date.fromisoformat(bad) + timedelta(days=1)).isoformat()
        text = _with(_with(_with(t, 'goes_live_on: "2026-12-05"', f'goes_live_on: "{bad}"'),
                           'live_start: "2026-12-06"', f'live_start: "{nxt}"'),
                     'preregistered_on: "2026-12-04"', f'preregistered_on: "{bad}"')
        with pytest.raises(VigilConfigError, match="sealed test period"):
            vigil.parse_config(text)
    ok = _with(_with(_with(t, 'goes_live_on: "2026-12-05"', 'goes_live_on: "2026-11-01"'),
                     'live_start: "2026-12-06"', 'live_start: "2026-11-02"'),
               'preregistered_on: "2026-12-04"', 'preregistered_on: "2026-11-01"')
    c = vigil.parse_config(ok)
    assert c.goes_live_on == date(2026, 11, 1) and c.live_start == date(2026, 11, 2)
    assert c.goes_live_on >= market.TEST_END.date()


def test_example_e1_dates() -> None:
    c = cfg()
    assert c.goes_live_on == date(2026, 12, 5) and c.live_start == date(2026, 12, 6)
    assert not vigil.is_live_day(c, date(2026, 12, 5)) and vigil.is_live_day(c, date(2026, 12, 6))
    # The engine index starts at G (Day 0 FLAT, equity 10 000); the Decision of G fills at the open of L.
    idx = pd.date_range("2026-12-05", periods=3, freq="D", tz="UTC", unit="ns")
    ohlcv = pd.DataFrame({"open": [100.0, 100.0, 100.0], "high": [101.0] * 3, "low": [99.0] * 3,
                          "close": [100.0] * 3}, index=idx)
    pos = pd.DataFrame({"position": ["LONG", "LONG", "LONG"], "rule_id": ["x"] * 3,
                        "reason_event_id": [None] * 3}, index=idx, dtype=object)
    fund = pd.DataFrame({"funding_rate_sum": [0.0] * 3}, index=idx)
    res = engine.run(ohlcv, pos, fund, EngineConfig(mode="futures"))
    assert res.equity.iloc[0] == 10_000.0 and res.held.iloc[0] == "FLAT"
    assert res.fills["fill_day_utc"].iloc[0] == pd.Timestamp("2026-12-06", tz="UTC")
    assert res.fills["decision_day_utc"].iloc[0] == pd.Timestamp("2026-12-05", tz="UTC")
    assert res.returns.index[0] == pd.Timestamp("2026-12-06", tz="UTC")


def test_astrologer_sha_mismatch_exit_4() -> None:
    c = cfg()
    raw = (REPO / "rules" / "astrologer.yaml").read_bytes()
    with pytest.raises(VigilConfigError) as info:
        vigil.check_astrologer_sha(c, raw)
    assert info.value.exit_code == 4 and "sha256" in str(info.value)
    real = hashlib.sha256(raw).hexdigest()
    good = vigil.parse_config(_with(prereg_text(), '"' + "0" * 64 + '"', f'"{real}"'))
    vigil.check_astrologer_sha(good, raw)
    with pytest.raises(VigilConfigError):
        vigil.check_astrologer_sha(good, raw + b"\n")


def test_rules_vigil_yaml_not_created_yet() -> None:
    assert not (REPO / "rules" / "vigil.yaml").exists()  # task 18, owner, at go-live


# -------------------------------------------------------------------------- task 3: coin, twin


def test_example_e3_coin_vectors() -> None:
    assert vigil.coin_digest("abc").startswith("ba7816bf")
    assert vigil.coin_bit("abc") == 1  # 0xba = 186, 186 >> 7 = 1 -> LONG
    v2 = "abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq"
    assert vigil.coin_digest(v2).startswith("248d6a61")
    assert vigil.coin_bit(v2) == 0  # 0x24 = 36 -> 0 -> SHORT
    msg = vigil.coin_message(vigil.SALT, "BTCUSDT", "mercury-retrograde-short", date(2026, 12, 7))
    assert msg == "astral-autopsy-vigil-2026|BTCUSDT|mercury-retrograde-short|2026-12-07"
    assert vigil.coin_bit(msg) == hashlib.sha256(msg.encode("utf-8")).digest()[0] >> 7


def _days(n: int, start: date = G) -> list[date]:
    return [start + timedelta(days=i) for i in range(n)]


def _injected(bits: dict[date, int]):
    def coin(message: str) -> int:
        return bits[date.fromisoformat(message.rsplit("|", 1)[1])]
    return coin


def test_example_e4_twin() -> None:
    F, S, L_ = 0, -1, 1
    days = _days(10)
    src = [F, S, S, S, F, F, S, S, F, F]
    twin, coins = vigil.twin_positions(src, days, "BTCUSDT", "r", vigil.SALT, coin=_injected({days[1]: 1, days[6]: 0}))
    assert twin == [F, L_, L_, L_, F, F, S, S, F, F]
    assert sorted(coins) == [1, 6]
    assert coins[1]["message"] == f"{vigil.SALT}|BTCUSDT|r|{days[1].isoformat()}"
    assert coins[1]["digest"] == hashlib.sha256(coins[1]["message"].encode()).hexdigest()
    days6 = _days(6)
    src = [L_, L_, S, S, S, L_]
    twin, coins = vigil.twin_positions(src, days6, "BTCUSDT", "r", vigil.SALT,
                                       coin=_injected({days6[0]: 0, days6[2]: 0, days6[5]: 1}))
    assert twin == [S, S, S, S, S, L_]
    assert sorted(coins) == [0, 2, 5]
    changes = lambda xs: sum(a != b for a, b in zip(xs, xs[1:]))  # noqa: E731
    assert changes(src) == 2 and changes(twin) == 1  # the asymmetry of option C


@settings(max_examples=100)
@given(st.lists(st.sampled_from([-1, 0, 1]), min_size=1, max_size=80), st.text(max_size=8))
def test_prop_twin_structure(src: list[int], rid: str) -> None:
    days = _days(len(src))
    twin, coins = vigil.twin_positions(src, days, "ETHUSDT", rid or "r", vigil.SALT)
    for i, (s, t) in enumerate(zip(src, twin)):
        assert (s == 0) == (t == 0)  # Req 5.1
        opening = s != 0 and (i == 0 or src[i - 1] != s)
        assert (i in coins) == opening
        if opening:
            assert t == (1 if vigil.coin_bit(coins[i]["message"]) else -1)  # Req 5.2
        elif s != 0:
            assert t == twin[i - 1]  # constant within a Window
        if i and t != twin[i - 1] and t != 0:
            assert opening  # sign changes only at a Window opening


def test_coin_uses_no_random_or_hash() -> None:
    for fn in (vigil.coin_message, vigil.coin_digest, vigil.coin_bit, vigil.twin_positions):
        src = inspect.getsource(fn)
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.Name):
                assert node.id not in {"random", "hash", "time", "datetime"}, (fn.__name__, node.id)
            if isinstance(node, ast.Attribute):
                assert node.attr not in {"random", "default_rng", "now", "today", "utcnow"}, (fn.__name__, node.attr)
    tops = set()
    for node in ast.walk(ast.parse((SRC / "vigil.py").read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            tops |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            tops.add(node.module.split(".")[0])
    assert not tops & {"random", "time", "secrets", "uuid"}


# ------------------------------------------------------------ task 4: engine prefix stability


def _bits(a: np.ndarray) -> np.ndarray:
    return np.ascontiguousarray(a, dtype=np.float64).view(np.int64)


def _same_float(a: pd.Series | np.ndarray, b: pd.Series | np.ndarray) -> bool:
    return np.array_equal(_bits(np.asarray(a, dtype=np.float64)), _bits(np.asarray(b, dtype=np.float64)))


def _first_diff(name: str, full: pd.Series, pre: pd.Series) -> str | None:
    for i in range(len(pre)):
        x, y = full.iloc[i], pre.iloc[i]
        if isinstance(x, float) or isinstance(y, float):
            if np.float64(x).view(np.int64) != np.float64(y).view(np.int64):
                return f"{name} differs on Day {pre.index[i]}: full {x!r}, prefix {y!r}"
        elif x != y:
            return f"{name} differs on Day {pre.index[i]}: full {x!r}, prefix {y!r}"
    return None


@st.composite
def market_case(draw):
    T = draw(st.integers(3, 40))
    seed = draw(st.integers(0, 2**32 - 1))
    rng = np.random.default_rng(seed)
    crash = draw(st.floats(0.0, 0.3))
    r = rng.normal(0, 0.04, T)
    shocks = rng.random(T) < crash
    r[shocks] = rng.choice([-0.45, 0.6, -0.3, 0.4], shocks.sum())
    o = 100.0 * np.cumprod(1 + r)
    c = o * (1 + rng.normal(0, 0.03, T))
    h = np.maximum(o, c) * (1 + np.abs(rng.normal(0, 0.05, T)))
    lo = np.minimum(o, c) * (1 - np.minimum(np.abs(rng.normal(0, 0.05, T)), 0.9))
    lo = np.where(rng.random(T) < crash, np.minimum(o, c) * 0.5, lo)
    h = np.where(rng.random(T) < crash, np.maximum(o, c) * 1.6, h)
    idx = pd.date_range("2026-12-05", periods=T, freq="D", tz="UTC", unit="ns")
    idx.name = "ts_utc"
    ohlcv = pd.DataFrame({"open": o, "high": h, "low": lo, "close": c}, index=idx)
    fund = pd.DataFrame({"funding_rate_sum": rng.normal(0.0003, 0.001, T)}, index=idx)
    codes = draw(st.lists(st.sampled_from(["LONG", "FLAT", "SHORT"]), min_size=T, max_size=T))
    pos = pd.DataFrame({"position": codes, "rule_id": ["r"] * T,
                        "reason_event_id": [f"e{i}" for i in range(T)]}, index=idx, dtype=object)
    s = draw(st.integers(1, T - 1))  # prefix [G, s] has s + 1 >= 2 Days
    lev = draw(st.sampled_from([1, 2, 3]))
    return ohlcv, fund, pos, s, lev


def check_prefix(ohlcv, fund, pos, s, lev) -> list[str]:
    cfg_ = EngineConfig(mode="futures", leverage=lev)
    full = engine.run(ohlcv, pos, fund, cfg_)
    n = s + 1
    pre = engine.run(ohlcv.iloc[:n], pos.iloc[:n], fund.iloc[:n], cfg_)
    problems = []
    for name, a, b in (("equity", full.equity.iloc[:n], pre.equity), ("returns", full.returns.iloc[: n - 1], pre.returns),
                       ("held", full.held.iloc[:n], pre.held)):
        p = _first_diff(name, a, b)
        if p:
            problems.append(p)
    for col in full.ledger.columns:
        p = _first_diff(f"ledger.{col}", full.ledger[col].iloc[:n], pre.ledger[col])
        if p:
            problems.append(p)
    last = ohlcv.index[s]
    ff = full.fills[full.fills["fill_day_utc"] <= last].reset_index(drop=True)
    pf = pre.fills.reset_index(drop=True)
    if len(ff) != len(pf):
        problems.append(f"fills: {len(ff)} rows in the full run up to {last.date()}, {len(pf)} in the prefix")
    else:
        for col in ff.columns:
            p = _first_diff(f"fills.{col}", ff[col], pf[col])
            if p:
                problems.append(p)
    fl = full.liquidation if (full.liquidation is not None and full.liquidation.day_utc <= last) else None
    if fl != pre.liquidation:
        problems.append(f"liquidation: full {fl!r}, prefix {pre.liquidation!r}")
    return problems


@settings(max_examples=100, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(market_case())
def test_prop_engine_prefix_stable(case) -> None:
    problems = check_prefix(*case)
    assert problems == [], problems[0]


def test_engine_prefix_stable_with_forced_liquidation() -> None:
    """A 3x long through a 45 % crash on Day 4: the liquidation appears in both runs from Day 4 on."""
    T = 8
    idx = pd.date_range("2026-12-05", periods=T, freq="D", tz="UTC", unit="ns")
    idx.name = "ts_utc"
    o = np.array([100, 101, 102, 103, 60, 61, 62, 63], dtype=float)
    ohlcv = pd.DataFrame({"open": o, "high": o * 1.01, "low": o * 0.99, "close": o}, index=idx)
    fund = pd.DataFrame({"funding_rate_sum": np.full(T, 0.0001)}, index=idx)
    pos = pd.DataFrame({"position": ["LONG"] * T, "rule_id": ["r"] * T, "reason_event_id": [None] * T},
                       index=idx, dtype=object)
    full = engine.run(ohlcv, pos, fund, EngineConfig(mode="futures", leverage=3))
    assert full.liquidation is not None and full.liquidation.day_utc == idx[4]
    assert (full.equity >= 0).all()
    for s in range(1, T):
        assert check_prefix(ohlcv, fund, pos, s, 3) == []


# ------------------------------------------------------------------------- task 5: fetching


class FakeTransport:
    def __init__(self, status: int = 200, body: bytes = b"zip", redirect: str | None = None,
                 exc: Exception | None = None) -> None:
        self.calls: list[tuple[str, dict]] = []
        self.status, self.body, self.redirect, self.exc = status, body, redirect, exc

    def __call__(self, url: str, *, timeout: float, max_bytes: int, headers) -> vigil.Response:
        self.calls.append((url, {"timeout": timeout, "max_bytes": max_bytes, "headers": dict(headers)}))
        if self.exc is not None:
            raise self.exc
        return vigil.Response(self.status, self.body, self.redirect)


ALLOWED = [
    "https://data.binance.vision/data/spot/daily/klines/BTCUSDT/1d/BTCUSDT-1d-2026-12-05.zip",
    "https://data.binance.vision/data/spot/daily/klines/ETHUSDT/1d/ETHUSDT-1d-2026-12-31.zip.CHECKSUM",
    "https://data.binance.vision/data/futures/um/monthly/fundingRate/BTCUSDT/BTCUSDT-fundingRate-2026-12.zip",
    "https://data.binance.vision/data/futures/um/monthly/fundingRate/ETHUSDT/ETHUSDT-fundingRate-2026-12.zip.CHECKSUM",
]
REFUSED = [
    "https://data.binance.vision/data/spot/monthly/klines/BTCUSDT/1d/BTCUSDT-1d-2026-11.zip",
    "https://data.binance.vision/data/spot/monthly/klines/ETHUSDT/1d/ETHUSDT-1d-2026-11.zip.CHECKSUM",
    "https://data-api.binance.vision/api/v3/klines?symbol=BTCUSDT&interval=1d",
    "http://data.binance.vision/data/spot/daily/klines/BTCUSDT/1d/BTCUSDT-1d-2026-12-05.zip",
    "https://data.binance.vision.example.com/data/spot/daily/klines/BTCUSDT/1d/BTCUSDT-1d-2026-12-05.zip",
    "https://evil-data.binance.vision/data/spot/daily/klines/BTCUSDT/1d/BTCUSDT-1d-2026-12-05.zip",
    "https://user@data.binance.vision/data/spot/daily/klines/BTCUSDT/1d/BTCUSDT-1d-2026-12-05.zip",
    "https://data.binance.vision:443/data/spot/daily/klines/BTCUSDT/1d/BTCUSDT-1d-2026-12-05.zip",
    "https://DATA.binance.vision/data/spot/daily/klines/BTCUSDT/1d/BTCUSDT-1d-2026-12-05.zip",
    "https://data.binance.vision/data/spot/daily/klines/BTCUSDT/1d/BTCUSDT-1d-2026-12-05.zip?x=1",
    "https://data.binance.vision/data/spot/daily/klines/BTCUSDT/1d/BTCUSDT-1d-2026-12-05.zip#a",
    "https://data.binance.vision/data/spot/daily/klines/BTCUSDT/1d/ETHUSDT-1d-2026-12-05.zip",
    "https://data.binance.vision/data/spot/daily/klines/SOLUSDT/1d/SOLUSDT-1d-2026-12-05.zip",
    "https://data.binance.vision/data/spot/daily/klines/BTCUSDT/1h/BTCUSDT-1h-2026-12-05.zip",
    "https://data.binance.vision/data/spot/daily/klines/BTCUSDT/1d/../../../../futures/x.zip",
    "https://data.binance.vision/data/spot/daily/trades/BTCUSDT/BTCUSDT-trades-2026-12-05.zip",
    "https://data.binance.vision/data/futures/um/daily/fundingRate/BTCUSDT/BTCUSDT-fundingRate-2026-12-05.zip",
    "https://data.binance.vision/data/futures/um/monthly/fundingRate/BTCUSDT/BTCUSDT-fundingRate-2026-12.csv",
    "https://fapi.binance.com/fapi/v1/fundingRate?symbol=BTCUSDT",
    "https://api.binance.com/api/v3/klines?symbol=BTCUSDT&interval=1d",
    "https://ssd.jpl.nasa.gov/ftp/eph/planets/bsp/de421.bsp",
    "ftp://data.binance.vision/data/spot/daily/klines/BTCUSDT/1d/BTCUSDT-1d-2026-12-05.zip",
    " https://data.binance.vision/data/spot/daily/klines/BTCUSDT/1d/BTCUSDT-1d-2026-12-05.zip",
    "https://data.binance.vision/data/spot/daily/klines/BTCUSDT/1d/BTCUSDT-1d-2026-12-05.zip\n",
]


def test_fetch_allowlist() -> None:
    for url in ALLOWED:
        assert vigil_store.is_allowed_url(url), url
        assert url.startswith(vigil.URL_PREFIXES)
        t = FakeTransport()
        got = vigil.fetch(url, t)
        assert isinstance(got, vigil_store.Fetched) and got.body == b"zip"
        assert t.calls == [(url, {"timeout": 30, "max_bytes": 5 * 1024 * 1024,
                                  "headers": {"User-Agent": "astral-autopsy-vigil"}})]
    for url in REFUSED:
        t = FakeTransport()
        with pytest.raises(vigil.FetchError, match="refused"):
            vigil.fetch(url, t)
        assert t.calls == [], url
    for kind in vigil_store.VISION_KINDS:
        period = "2026-12-05" if kind == "daily_klines" else "2026-12"
        for sym in ("BTCUSDT", "ETHUSDT"):
            for cs in (False, True):
                assert vigil_store.is_allowed_url(vigil_store.vision_url(kind, sym, period, checksum=cs))
    for bad in (("daily_klines", "BTCUSDT", "2026-02-30"), ("monthly_funding", "BTCUSDT", "2026-13"),
                ("daily_klines", "SOLUSDT", "2026-12-05"), ("daily_klines", "BTCUSDT", "2026-12")):
        with pytest.raises(ValueError):
            vigil_store.vision_relpath(*bad)


def test_fetch_404_is_missing() -> None:
    got = vigil.fetch(ALLOWED[0], FakeTransport(status=404, body=b""))
    assert got == Missing(ALLOWED[0])


def test_fetch_size_cap_and_redirect_refused() -> None:
    with pytest.raises(vigil.FetchError, match="cap"):
        vigil.fetch(ALLOWED[0], FakeTransport(body=b"x" * (5 * 1024 * 1024 + 1)))
    assert isinstance(vigil.fetch(ALLOWED[0], FakeTransport(body=b"x" * (5 * 1024 * 1024))), vigil_store.Fetched)
    with pytest.raises(vigil.FetchError, match="redirect"):
        vigil.fetch(ALLOWED[0], FakeTransport(status=302, redirect="https://example.com/x"))
    with pytest.raises(vigil.FetchError, match="redirect"):
        vigil.fetch(ALLOWED[0], FakeTransport(status=200, redirect="https://data.binance.vision/other"))
    for status in (403, 451, 500, 503):
        with pytest.raises(vigil.FetchError, match=str(status)) as info:
            vigil.fetch(ALLOWED[0], FakeTransport(status=status))
        assert info.value.exit_code == 2
    with pytest.raises(vigil.FetchError, match="TimeoutError"):
        vigil.fetch(ALLOWED[0], FakeTransport(exc=TimeoutError("slow")))


_NET_MODULES = {"socket", "ssl", "urllib", "http", "requests", "httpx", "aiohttp", "urllib3", "websocket",
                "websockets", "ftplib", "smtplib", "ccxt", "binance"}


def _top_imports(path: Path) -> set[str]:
    out = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            out |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            out.add(node.module.split(".")[0])
    return out


def test_only_vigil_store_and_sky_ephemeris_use_network() -> None:
    """Network libraries appear only in sky_ephemeris (its JPL download) and vigil_store (the Vigil's
    transport). vigil.py itself opens nothing: ``vigil.fetch`` calls an injected transport."""
    users = sorted(p.name for p in SRC.glob("*.py") if _top_imports(p) & _NET_MODULES)
    assert users == ["sky_ephemeris.py", "vigil_store.py"], users
    store_net = _top_imports(SRC / "vigil_store.py") & _NET_MODULES
    assert store_net == {"urllib"}, store_net
    text = (SRC / "vigil.py").read_text(encoding="utf-8")
    assert "urlopen" not in text and "import socket" not in text and "urllib" not in text
    assert not (SRC / "vigil_fetch.py").exists()
    from astral_autopsy import sky_ephemeris
    assert vigil_store.DE421_URL == sky_ephemeris.DE421_URL
    assert vigil_store.DE421_MAX_BYTES >= sky_ephemeris.EXPECTED_SIZE_BYTES * (1 + sky_ephemeris.SIZE_TOLERANCE)
    store = (SRC / "vigil_store.py").read_text(encoding="utf-8")
    for host in ("api.binance.com", "fapi.binance.com", "data-api.binance.vision", "http://"):
        assert host not in store, host


# ------------------------------------------------------------ the urllib transport (fake opener)


class FakeHTTPResponse:
    def __init__(self, status: int, body: bytes, url: str, headers: dict | None = None) -> None:
        self.status, self._body, self._url = status, body, url
        self.headers = headers or {}
        self.read_sizes: list[int] = []

    def read(self, n: int = -1) -> bytes:
        self.read_sizes.append(n)
        return self._body if n < 0 else self._body[:n]

    def geturl(self) -> str:
        return self._url

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        return None


class FakeOpener:
    def __init__(self, respond) -> None:
        self.requests: list = []
        self.respond = respond

    def open(self, req, timeout=None):
        self.requests.append((req, timeout))
        return self.respond(req)


def test_transport_plain_get_with_fixed_user_agent() -> None:
    url = ALLOWED[0]
    op = FakeOpener(lambda req: FakeHTTPResponse(200, b"zipbytes", req.full_url))
    t = vigil_store.UrllibTransport(op)
    got = vigil.fetch(url, t)
    assert got == vigil_store.Fetched(url, b"zipbytes")
    ((req, timeout),) = op.requests
    assert req.get_method() == "GET" and req.full_url == url and req.data is None and timeout == 30
    assert dict(req.header_items()) == {"User-agent": "astral-autopsy-vigil"}  # nothing else: no credentials
    assert req.host == "data.binance.vision" and req.type == "https"


def test_transport_refuses_before_opening() -> None:
    op = FakeOpener(lambda req: pytest.fail("the opener must not be called"))
    t = vigil_store.UrllibTransport(op)
    hdr = {"User-Agent": vigil_store.USER_AGENT}
    for url in REFUSED:
        if url == vigil_store.DE421_URL:
            continue
        with pytest.raises(vigil_store.TransportError, match="refused URL"):
            t(url, timeout=30, max_bytes=10, headers=hdr)
    for bad in ({}, {"User-Agent": "x"}, {"User-Agent": vigil_store.USER_AGENT, "Authorization": "x"}):
        with pytest.raises(vigil_store.TransportError, match="headers"):
            t(ALLOWED[0], timeout=30, max_bytes=10, headers=bad)
    assert op.requests == []
    assert vigil_store.is_transport_url(vigil_store.DE421_URL) and not vigil_store.is_allowed_url(vigil_store.DE421_URL)
    with pytest.raises(vigil.FetchError, match="refused"):  # the Upstream fetch never asks for the ephemeris
        vigil.fetch(vigil_store.DE421_URL, t)


def test_transport_redirect_404_and_size_cap() -> None:
    import email.message
    import urllib.error

    def raise_http(code: int, location: str | None = None):
        def respond(req):
            h = email.message.Message()
            if location:
                h["Location"] = location
            raise urllib.error.HTTPError(req.full_url, code, "x", h, None)
        return respond

    url = ALLOWED[0]
    assert vigil.fetch(url, vigil_store.UrllibTransport(FakeOpener(raise_http(404)))) == Missing(url)
    with pytest.raises(vigil.FetchError, match="redirect"):
        vigil.fetch(url, vigil_store.UrllibTransport(FakeOpener(raise_http(302, "https://example.com/x"))))
    with pytest.raises(vigil.FetchError, match="451"):
        vigil.fetch(url, vigil_store.UrllibTransport(FakeOpener(raise_http(451))))
    # a response whose final URL differs (a redirect followed by some other handler) is refused
    moved = FakeOpener(lambda req: FakeHTTPResponse(200, b"x", "https://data.binance.vision/other"))
    with pytest.raises(vigil.FetchError, match="redirect"):
        vigil.fetch(url, vigil_store.UrllibTransport(moved))
    big = FakeHTTPResponse(200, b"x" * (vigil.FETCH_MAX_BYTES + 10), url)
    with pytest.raises(vigil.FetchError, match="cap"):
        vigil.fetch(url, vigil_store.UrllibTransport(FakeOpener(lambda req: big)))
    assert big.read_sizes == [vigil.FETCH_MAX_BYTES + 1]  # never reads more than the cap + 1 byte
    declared = FakeHTTPResponse(200, b"", url, headers={"Content-Length": str(vigil.FETCH_MAX_BYTES + 1)})
    with pytest.raises(vigil.FetchError, match="cap"):
        vigil.fetch(url, vigil_store.UrllibTransport(FakeOpener(lambda req: declared)))
    assert declared.read_sizes == []


def test_default_opener_refuses_redirects_and_proxies() -> None:
    import urllib.request

    op = vigil_store.UrllibTransport()._open()
    kinds = [type(h) for h in op.handlers]
    proxy = [h for h in op.handlers if isinstance(h, urllib.request.ProxyHandler)]
    assert not proxy  # build_opener drops the empty ProxyHandler and adds no default one: no env proxies
    redir = [h for h in op.handlers if isinstance(h, urllib.request.HTTPRedirectHandler)]
    assert len(redir) == 1 and redir[0].redirect_request(None, None, 302, "", {}, "https://x") is None
    assert urllib.request.HTTPSHandler in kinds or any(issubclass(k, urllib.request.HTTPSHandler) for k in kinds)


def test_ensure_ephemeris_through_transport(tmp_path: Path) -> None:
    calls = []

    def t(url, *, timeout, max_bytes, headers):
        calls.append((url, max_bytes, dict(headers)))
        return vigil.Response(200, b"bsp")

    p = vigil_store.ensure_ephemeris(tmp_path, t)
    assert p.read_bytes() == b"bsp" and calls == [(vigil_store.DE421_URL, vigil_store.DE421_MAX_BYTES,
                                                   {"User-Agent": "astral-autopsy-vigil"})]
    vigil_store.ensure_ephemeris(tmp_path, t)
    assert len(calls) == 1  # present: never fetched again
    with pytest.raises(vigil_store.TransportError):
        vigil_store.ensure_ephemeris(tmp_path / "x", lambda url, **kw: vigil.Response(404, b""))
    assert not (tmp_path / "x" / "de421.bsp").exists()


# ------------------------------------------------------- task 6: ledger format and hash chain


@settings(max_examples=100)
@given(st.floats(allow_nan=False, allow_infinity=False))
def test_canonical_json_round_trip_floats(x: float) -> None:
    text = vigil_store.canonical_json({"v": x, "a": [x, -x]})
    back = json.loads(text)
    assert np.float64(back["v"]).view(np.int64) == np.float64(x).view(np.int64)
    assert vigil_store.canonical_json(back) == text


def test_canonical_json_rejects_non_json() -> None:
    for bad in ({"v": float("nan")}, {"v": float("inf")}, {"v": np.int64(1)}, {1: 2}, {"d": date(2026, 12, 5)}):
        with pytest.raises(ValueError):
            vigil_store.canonical_json(bad)
    assert vigil_store.canonical_json({"b": 1, "a": "é"}) == '{"a":"\\u00e9","b":1}'


def _chain(n: int = 8) -> list[dict]:
    prereg = PREREG.read_bytes()
    es = vigil_store.append([], "genesis", {"asset": "BTCUSDT", "prereg_sha256": hashlib.sha256(prereg).hexdigest()},
                            prereg_bytes=prereg)
    for i in range(1, n):
        es = vigil_store.append(es, "candle", {"day_utc": (G + timedelta(days=i - 1)).isoformat(),
                                               "open": 100.125 + i / 3, "close": 0.1 + i, "file": f"f{i}"})
    return es


def test_genesis_binds_prereg() -> None:
    es = _chain(3)
    prereg = PREREG.read_bytes()
    assert es[0]["prev"] == hashlib.sha256(prereg).hexdigest()
    vigil_store.verify_chain(es, prereg, asset="BTCUSDT")
    with pytest.raises(LedgerError, match="pre-registration changed") as info:
        vigil_store.verify_chain(es, prereg + b"# edited\n", asset="BTCUSDT")
    assert info.value.seq == 0 and info.value.exit_code == 3
    with pytest.raises(LedgerError, match="genesis asset"):
        vigil_store.verify_chain(es, prereg, asset="ETHUSDT")
    with pytest.raises(ValueError, match="genesis"):
        vigil_store.append([], "candle", {})


def _tampered(raw: bytes, how: str, rnd: random.Random) -> bytes:
    lines = raw.decode("ascii").splitlines(keepends=True)
    i = rnd.randrange(len(lines))
    if how == "delete":
        del lines[i]
    elif how == "insert":
        lines.insert(i, lines[rnd.randrange(len(lines))])
    elif how == "reorder":
        j = rnd.randrange(len(lines))
        if j == i:
            j = (i + 1) % len(lines)
        lines[i], lines[j] = lines[j], lines[i]
    elif how == "truncate":
        k = rnd.randrange(1, len(lines[i]))
        lines[i] = lines[i][:k]
    elif how == "field":
        obj = json.loads(lines[i])
        key = rnd.choice(sorted(k for k in obj if k != "hash"))
        v = obj[key]
        obj[key] = (v + 1) if isinstance(v, int) else (v + "x" if isinstance(v, str) else (v * 2 + 1 if isinstance(v, float) else None))
        lines[i] = vigil_store.canonical_json(obj) + "\n"
    elif how == "float_digit":
        floats = [i for i, ln in enumerate(lines) if re.search(r":\d+\.\d+[,}]", ln)]
        i = rnd.choice(floats)
        m = list(re.finditer(r"(?<=:)(\d+\.\d*)(\d)(?=[,}])", lines[i]))[0]
        d = m.group(2)
        nd = str((int(d) + 1) % 10) if d != "9" else "8"
        lines[i] = lines[i][: m.start(2)] + nd + lines[i][m.end(2):]
    return "".join(lines).encode("ascii")


@settings(max_examples=100, deadline=None)
@given(st.sampled_from(["field", "float_digit", "delete", "insert", "reorder", "truncate"]), st.integers(0, 10**6))
def test_prop_tamper_detected(how: str, seed: int) -> None:
    es = _chain(8)
    raw = vigil_store.serialize(es)
    bad = _tampered(raw, how, random.Random(seed))
    if bad == raw:
        return  # e.g. a reorder of two identical lines cannot happen; nothing changed
    prereg = PREREG.read_bytes()
    tip, count = es[-1]["hash"], len(es)  # as published in the last index.json (Req 10.7)
    with pytest.raises(LedgerError):
        parsed = vigil_store.parse_ledger(bad, asset="BTCUSDT")
        vigil_store.verify_chain(parsed, prereg, asset="BTCUSDT")
        vigil_store.verify_tip(parsed, asset="BTCUSDT", tip=tip, count=count)


def test_tail_deletion_needs_the_published_tip() -> None:
    """Known limit: a chain cut after a complete Entry is still a valid chain on its own."""
    es = _chain(8)
    prereg = PREREG.read_bytes()
    cut = es[:-2]
    vigil_store.verify_chain(cut, prereg, asset="BTCUSDT")  # passes: the chain cannot see it
    with pytest.raises(LedgerError, match="deleted tail"):
        vigil_store.verify_tip(cut, asset="BTCUSDT", tip=es[-1]["hash"], count=len(es))
    vigil_store.verify_tip(es, asset="BTCUSDT", tip=es[-1]["hash"], count=len(es))
    vigil_store.verify_tip(es, asset="BTCUSDT", tip=None, count=None)


def test_ledger_round_trip_and_canonical_lines() -> None:
    es = _chain(5)
    raw = vigil_store.serialize(es)
    assert vigil_store.parse_ledger(raw, asset="BTCUSDT") == es
    spaced = raw.replace(b'"seq":1,', b'"seq": 1,', 1)
    with pytest.raises(LedgerError, match="canonical"):
        vigil_store.parse_ledger(spaced, asset="BTCUSDT")
    with pytest.raises(LedgerError, match="newline"):
        vigil_store.parse_ledger(raw[:-1], asset="BTCUSDT")


def test_atomic_write_leaves_no_partial_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    a, b = tmp_path / "out" / "a.jsonl", tmp_path / "out" / "b.json"
    vigil_store.write_files_atomic({a: b"old-a\n", b: b"old-b\n"})
    real_replace = os.replace

    def boom(src: str, dst: str) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(OSError, match="disk full"):
        vigil_store.write_files_atomic({a: b"new-a\n", b: b"new-b\n"})
    monkeypatch.setattr(os, "replace", real_replace)
    assert a.read_bytes() == b"old-a\n" and b.read_bytes() == b"old-b\n"
    assert sorted(p.name for p in (tmp_path / "out").iterdir()) == ["a.jsonl", "b.json"]
    # a failure while writing the second temporary file leaves the first target untouched too
    blocker = tmp_path / "out" / "sub"
    blocker.write_text("a file, not a directory")
    with pytest.raises(OSError):
        vigil_store.write_files_atomic({a: b"new-a\n", blocker / "c.json": b"x"})
    assert a.read_bytes() == b"old-a\n"
    assert sorted(p.name for p in (tmp_path / "out").iterdir()) == ["a.jsonl", "b.json", "sub"]


# -------------------------------------------- task 7: synthetic Upstream, parsing, funding buckets


def test_funding_bucketing_matches_market() -> None:
    t0, t1 = datetime(2020, 1, 1, tzinfo=UTC), datetime(2020, 4, 1, tzinfo=UTC)
    for sym in market.SYMBOLS:
        events = market.load_funding(sym, t0, t1, data_root=SAMPLE_ROOT)
        want = market.daily_funding(events, t0, t1)
        got = vigil.daily_funding_any(events, pd.Timestamp(t0), pd.Timestamp(t1))
        pd.testing.assert_frame_equal(got, want, check_exact=True)
        assert _same_float(got["funding_rate_sum"], want["funding_rate_sum"])


def test_funding_month_after_lab_range(tmp_path: Path) -> None:
    for unit in ("ms", "us"):
        root = tmp_path / unit
        p = write_monthly_funding(root, "BTCUSDT", "2026-12", unit=unit)
        f = vigil_store.read_funding_file(p, "BTCUSDT", "2026-12")
        assert f.events.index[0] == pd.Timestamp("2026-12-01", tz="UTC")
        assert f.events.index[-1] == pd.Timestamp("2026-12-31 16:00", tz="UTC")
        days = vigil.funding_month_days(f, G)
        assert [d["day_utc"] for d in days] == [(G + timedelta(days=i)).isoformat() for i in range(27)]
        assert all(d["n_events"] == 3 for d in days)
        first = f.events["funding_rate"].iloc[12:15]  # the three events of 2026-12-05
        assert days[0]["funding_rate_sum"] == float(first.groupby(first.index.floor("D")).sum().iloc[0])
    us = vigil.funding_month_days(vigil_store.read_funding_file(
        tmp_path / "us" / vigil_store.vision_relpath("monthly_funding", "BTCUSDT", "2026-12"), "BTCUSDT", "2026-12"), G)
    ms_ = vigil.funding_month_days(vigil_store.read_funding_file(
        tmp_path / "ms" / vigil_store.vision_relpath("monthly_funding", "BTCUSDT", "2026-12"), "BTCUSDT", "2026-12"), G)
    assert us == ms_


def test_microsecond_timestamps_parsed(tmp_path: Path) -> None:
    d = date(2026, 12, 7)
    a = vigil_store.read_candle_file(write_daily_kline(tmp_path / "ms", "ETHUSDT", d), "ETHUSDT", d)
    b = vigil_store.read_candle_file(write_daily_kline(tmp_path / "us", "ETHUSDT", d, unit="us"), "ETHUSDT", d)
    assert a.day == b.day == d
    assert (a.open, a.high, a.low, a.close) == (b.open, b.high, b.low, b.close) == synth_candle("ETHUSDT", d)
    assert a.name == b.name == "ETHUSDT-1d-2026-12-07.zip"
    with pytest.raises(market.DataValidationError, match="exactly the one Day"):
        vigil_store.read_candle_file(write_daily_kline(tmp_path / "x", "ETHUSDT", d), "ETHUSDT", d + timedelta(days=1))


def test_bad_checksum_exit_2_writes_nothing(tmp_path: Path) -> None:
    up, ledger = tmp_path / "up", tmp_path / "ledger" / "BTCUSDT.jsonl"
    write_daily_kline(up, "BTCUSDT", G)
    do_run(up, ledger)
    before = ledger.read_bytes()
    write_daily_kline(up, "BTCUSDT", G + timedelta(days=1), checksum="bad")
    write_daily_kline(up, "BTCUSDT", G + timedelta(days=2))
    with pytest.raises(VigilDataError, match="sha256 mismatch") as info:
        do_run(up, ledger)
    assert info.value.exit_code == 2
    assert "BTCUSDT-1d-2026-12-06.zip" in str(info.value)
    assert ledger.read_bytes() == before
    (up / vigil_store.vision_relpath("daily_klines", "BTCUSDT", "2026-12-06")).with_suffix(".zip.CHECKSUM").unlink()
    with pytest.raises(VigilDataError, match="checksum file .* is missing"):
        do_run(up, ledger)
    assert ledger.read_bytes() == before


def test_upstream_cache_fetches_and_drops_bad_pair(tmp_path: Path) -> None:
    src = tmp_path / "src"
    good = write_daily_kline(src, "BTCUSDT", G)
    served = {vigil_store.VISION_BASE_URL + p.relative_to(src).as_posix(): p.read_bytes()
              for p in (good, good.with_name(good.name + ".CHECKSUM"))}

    def fetcher(url: str):
        return vigil.fetch(url, lambda u, **kw: vigil.Response(200, served[u]) if u in served else vigil.Response(404, b""))

    cache = vigil_store.UpstreamCache(tmp_path / "cache", fetcher)
    c = cache.candle("BTCUSDT", G)
    assert not isinstance(c, Missing) and c.day == G
    assert (tmp_path / "cache" / good.relative_to(src)).read_bytes() == good.read_bytes()
    miss = cache.candle("BTCUSDT", G + timedelta(days=1))
    assert isinstance(miss, Missing) and miss.url.endswith("BTCUSDT-1d-2026-12-06.zip")
    bad = write_daily_kline(src, "BTCUSDT", G + timedelta(days=2), checksum="bad")
    served.update({vigil_store.VISION_BASE_URL + p.relative_to(src).as_posix(): p.read_bytes()
                   for p in (bad, bad.with_name(bad.name + ".CHECKSUM"))})
    with pytest.raises(market.ChecksumError):
        cache.candle("BTCUSDT", G + timedelta(days=2))
    assert not (tmp_path / "cache" / bad.relative_to(src)).exists()
    offline = vigil_store.UpstreamCache(tmp_path / "cache")
    assert isinstance(offline.candle("BTCUSDT", G + timedelta(days=1)), Missing)


class SealTouched(Exception):
    """Raised by the patched real loaders: a test must never reach real Sealed-period files."""


def _lab_days() -> pd.DatetimeIndex:
    return pd.date_range(pd.Timestamp(market.DEV_START), pd.Timestamp(market.TEST_END), freq="D",
                         inclusive="left", name="ts_utc").as_unit("ns")


def _fake_lab(sym: str) -> pd.DataFrame:
    """Made-up constant candles on the Lab Days (no real value; never read from a file)."""
    idx = _lab_days()
    v = np.full(len(idx), 1.0)
    return pd.DataFrame({"open": v, "high": v * 2, "low": v / 2, "close": v, "volume": v}, index=idx)


@pytest.fixture
def real_loaders_raise(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*a, **k):
        raise SealTouched("a real market loader was reached in a test")
    monkeypatch.setattr(market, "load_ohlcv", boom)
    monkeypatch.setattr(market, "load_funding", boom)
    monkeypatch.setattr(vigil_store, "lab_kline_manifest", boom)


def _record(tmp: Path) -> tuple[Path, str]:
    rec = tmp / "record.json"
    rec.write_bytes(b'{"synthetic": "test fixture, not a final evaluation"}\n')
    return rec, hashlib.sha256(rec.read_bytes()).hexdigest()


def test_prelive_gate_before_any_read(tmp_path: Path, real_loaders_raise) -> None:
    rec, sha = _record(tmp_path)
    calls = []

    def loader(*a, **k):
        calls.append(k)
        return _fake_lab(a[0])
    up = vigil_store.UpstreamCache(tmp_path / "cache")
    for path, h in ((tmp_path / "missing.json", sha), (rec, "0" * 64)):
        with pytest.raises(vigil_store.PreliveGateError) as info:
            vigil_store.load_prelive_sources(date(2026, 11, 3), record_path=path, record_sha256=h, cache=up,
                                             data_root=tmp_path, ohlcv_loader=loader, manifest=lambda r, s: ())
        assert info.value.exit_code == 4
    assert calls == []
    with pytest.raises(SealTouched):  # the defaults are the real loaders: patched here, never run
        vigil_store.load_prelive_sources(date(2026, 11, 1), record_path=rec, record_sha256=sha, cache=up,
                                         data_root=tmp_path)


def test_prelive_sources_join_lab_and_daily_files(tmp_path: Path, real_loaders_raise) -> None:
    rec, sha = _record(tmp_path)
    g = date(2026, 11, 4)
    cache = tmp_path / "cache"
    for a in ("BTCUSDT", "ETHUSDT"):
        _write_days(cache, [date(2026, 11, 1) + timedelta(days=i) for i in range(3)], a)
    calls, man = [], []

    def loader(sym, t0, t1, *, data_root, unseal_test):
        calls.append((sym, t0, t1, Path(data_root), unseal_test))
        return _fake_lab(sym)

    def manifest(root, sym):
        man.append(sym)
        return ((f"klines/{sym}/{sym}-1d-lab.zip", hashlib.sha256(sym.encode()).hexdigest()),)

    pre = vigil_store.load_prelive_sources(g, record_path=rec, record_sha256=sha,
                                           cache=vigil_store.UpstreamCache(cache), data_root=tmp_path,
                                           ohlcv_loader=loader, manifest=manifest)
    assert calls == [(a, market.DEV_START, market.TEST_END, tmp_path, True) for a in ("BTCUSDT", "ETHUSDT")]
    assert man == ["BTCUSDT", "BTCUSDT", "ETHUSDT", "ETHUSDT"]  # hashed before and after each load
    for a in ("BTCUSDT", "ETHUSDT"):
        o = pre.ohlc[a]
        assert list(o.columns) == ["open", "high", "low", "close"] and (o.dtypes == "float64").all()
        assert o.index[0] == pd.Timestamp(market.DEV_START) and o.index[-1] == pd.Timestamp("2026-11-03", tz="UTC")
        assert len(o) == len(_lab_days()) + 3 and o.index.is_monotonic_increasing
        assert tuple(o.loc["2026-11-02"]) == synth_candle(a, date(2026, 11, 2))
        names = [f["name"] for f in pre.files[a]]
        assert names[0] == f"klines/{a}/{a}-1d-lab.zip"
        assert names[1:] == [vigil_store.vision_relpath("daily_klines", a, f"2026-11-0{i}") for i in (1, 2, 3)]
        p = cache / names[2]
        assert pre.files[a][2]["sha256"] == hashlib.sha256(p.read_bytes()).hexdigest()
    # a Day of [TEST_END, G) not published yet: nothing returned, exit 2
    with pytest.raises(vigil_store.PreliveMissing, match="BTCUSDT-1d-2026-11-04.zip") as info:
        vigil_store.load_prelive_sources(date(2026, 11, 5), record_path=rec, record_sha256=sha,
                                         cache=vigil_store.UpstreamCache(cache), data_root=tmp_path,
                                         ohlcv_loader=loader, manifest=manifest)
    assert info.value.exit_code == 2
    # a file that changes during the load is refused
    flips = iter(range(100))
    with pytest.raises(market.ChecksumError, match="changed"):
        vigil_store.load_prelive_sources(g, record_path=rec, record_sha256=sha, cache=vigil_store.UpstreamCache(cache),
                                         data_root=tmp_path, ohlcv_loader=loader,
                                         manifest=lambda r, s: ((s, str(next(flips))),))
    with pytest.raises(market.DataValidationError, match="every Day"):
        vigil_store.load_prelive_sources(g, record_path=rec, record_sha256=sha, cache=vigil_store.UpstreamCache(cache),
                                         data_root=tmp_path, ohlcv_loader=lambda *a, **k: _fake_lab(a[0]).iloc[1:],
                                         manifest=manifest)


def test_lab_kline_manifest_on_synthetic_tree(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The real manifest helper on a made-up two-month span (never the Lab range's real files)."""
    monkeypatch.setattr(market, "DEV_START", datetime(2026, 11, 1, tzinfo=UTC))
    monkeypatch.setattr(market, "TEST_END", datetime(2027, 1, 1, tzinfo=UTC))
    monkeypatch.setattr(market, "LAB_END", datetime(2027, 1, 1, tzinfo=UTC))
    want = []
    for ym in ((2026, 11), (2026, 12)):
        p = tmp_path / market.DATASETS["klines"][0] / "BTCUSDT" / f"BTCUSDT-1d-{ym[0]:04d}-{ym[1]:02d}.zip"
        _zip_with_sidecar(p, p.stem + ".csv", b"x\n")
        assert market.month_path(tmp_path, "klines", "BTCUSDT", ym) == p
        want.append((p.relative_to(tmp_path).as_posix(), hashlib.sha256(p.read_bytes()).hexdigest()))
    assert vigil_store.lab_kline_manifest(tmp_path, "BTCUSDT") == tuple(want)
    p.with_name(p.name + ".CHECKSUM").write_text("0" * 64 + "  " + p.name + "\n")
    with pytest.raises(market.ChecksumError):
        vigil_store.lab_kline_manifest(tmp_path, "BTCUSDT")


def test_prelive_loader_is_the_second_seal_site() -> None:
    """Exactly two functions in the package pass the Seal opt-in: final.load_test_market and
    vigil_store.load_prelive_sources; vigil.py never reads market files."""
    needle = re.compile("unseal_test" + r"\s*=\s*" + "True")
    hits = sorted(p.name for p in SRC.glob("*.py") if needle.search(p.read_text(encoding="utf-8")))
    assert hits == ["final.py", "menu.py", "vigil_store.py"]  # menu: Requirement 14.2, after the record check
    assert "load_ohlcv" not in (SRC / "vigil.py").read_text(encoding="utf-8")
    src = inspect.getsource(vigil_store.load_prelive_sources)
    assert (src.index("_check_final_record(record_path") < src.index("market.resolve_data_root(")
            < src.index("data_root=root, unseal_test" + "=True"))


# ---------------------------------------------------------- task 8: the run loop (Astrologer)


def _write_days(up: Path, days, asset: str = "BTCUSDT") -> None:
    for d in days:
        write_daily_kline(up, asset, d)


def _index_of(entries, type_, day: date):
    for i, e in enumerate(entries):
        if e["type"] == type_ and e.get("day_utc") == day.isoformat():
            return i
    return None


def _decision_index(entries, day: date):
    for i, e in enumerate(entries):
        if e["type"] == "decisions" and any(d["day_utc"] == day.isoformat() for d in e["decisions"]):
            return i
    return None


def test_first_run_structure(tmp_path: Path) -> None:
    up, ledger = tmp_path / "up", tmp_path / "BTCUSDT.jsonl"
    up.mkdir()
    run = do_run(up, ledger)
    es = run.entries
    assert [e["type"] for e in es] == ["genesis", "decisions"]
    days = [d["day_utc"] for d in es[1]["decisions"]]
    assert days == [(G + timedelta(days=i)).isoformat() for i in range(7)]  # G .. G-1+7
    players = list(es[1]["decisions"][0]["players"])
    assert sorted(players) == sorted(vigil.player_ids(STUB_RULES))
    assert run.waiting_for == "BTCUSDT-1d-2026-12-05.zip"
    rec = es[1]["decisions"][0]["players"]
    assert rec[f"chance|{STUB_RULES[0]}"]["coin"]["message"] == f"{vigil.SALT}|BTCUSDT|{STUB_RULES[0]}|2026-12-05"
    assert all(not d["after_day_close"] for d in es[1]["decisions"])
    assert min(date.fromisoformat(d["day_utc"]) for d in es[1]["decisions"]) == G  # nothing before G


def test_append_only_prefix(tmp_path: Path) -> None:
    up, ledger = tmp_path / "up", tmp_path / "BTCUSDT.jsonl"
    _write_days(up, _days(4))
    do_run(up, ledger)
    old = ledger.read_bytes()
    old_entries = vigil_store.parse_ledger(old, asset="BTCUSDT")
    tip = old_entries[-1]["hash"]
    _write_days(up, _days(3, G + timedelta(days=4)))
    run = do_run(up, ledger)
    new = ledger.read_bytes()
    assert new.startswith(old) and len(new) > len(old)
    assert run.entries[len(old_entries) - 1]["hash"] == tip
    assert vigil.last_candle_day(run.entries) == G + timedelta(days=6)


def test_rerun_same_bytes_and_tip(tmp_path: Path) -> None:
    up, ledger = tmp_path / "up", tmp_path / "BTCUSDT.jsonl"
    _write_days(up, _days(5))
    do_run(up, ledger)
    first = ledger.read_bytes()
    run = do_run(up, ledger)
    assert run.appended == 0 and ledger.read_bytes() == first
    other = tmp_path / "again.jsonl"
    do_run(up, other)
    assert other.read_bytes() == first  # same Upstream state, fresh start: byte-identical


@settings(max_examples=20, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(st.integers(1, 8), st.lists(st.integers(1, 3), min_size=1, max_size=8))
def test_prop_batching_independent(tmp_path_factory, k: int, batches: list[int]) -> None:
    tmp = tmp_path_factory.mktemp("batch")
    up = tmp / "up"
    _write_days(up, _days(k))
    one = tmp / "one.jsonl"
    do_run(up, one)
    many = tmp / "many.jsonl"
    for b in batches:
        do_run(up, many, max_new=b)
    while vigil.last_candle_day(vigil_store.parse_ledger(many.read_bytes(), asset="BTCUSDT")) != G + timedelta(days=k - 1):
        do_run(up, many, max_new=1)
    assert many.read_bytes() == one.read_bytes()


def test_missing_file_is_noop(tmp_path: Path) -> None:
    up, ledger = tmp_path / "up", tmp_path / "BTCUSDT.jsonl"
    _write_days(up, _days(2))
    do_run(up, ledger)
    before = ledger.read_bytes()
    run = do_run(up, ledger)
    assert run.appended == 0 and ledger.read_bytes() == before
    assert run.waiting_for == "BTCUSDT-1d-2026-12-07.zip" and run.log == ["waiting for BTCUSDT-1d-2026-12-07.zip"]


def test_never_skips_a_day(tmp_path: Path) -> None:
    up, ledger = tmp_path / "up", tmp_path / "BTCUSDT.jsonl"
    _write_days(up, [G, G + timedelta(days=1), G + timedelta(days=3), G + timedelta(days=4)])  # d = G+2 missing
    run = do_run(up, ledger)
    assert vigil.last_candle_day(run.entries) == G + timedelta(days=1)
    assert _index_of(run.entries, "candle", G + timedelta(days=3)) is None
    assert run.waiting_for == "BTCUSDT-1d-2026-12-07.zip"
    last_decided = vigil.decided_days(run.entries, "astrologer")[-1]
    assert last_decided == G + timedelta(days=1 + 7)


@settings(max_examples=15, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(st.permutations(list(range(10))), st.integers(0, 10**6))
def test_prop_decision_before_candle(tmp_path_factory, order: list[int], seed: int) -> None:
    """Files arrive in a random order; a run follows each arrival (and sometimes a second run)."""
    tmp = tmp_path_factory.mktemp("order")
    up, ledger = tmp / "up", tmp / "BTCUSDT.jsonl"
    up.mkdir()
    rnd = random.Random(seed)
    do_run(up, ledger)
    for i in order:
        write_daily_kline(up, "BTCUSDT", G + timedelta(days=i))
        for _ in range(rnd.choice([1, 1, 2])):
            do_run(up, ledger)
    es = vigil_store.parse_ledger(ledger.read_bytes(), asset="BTCUSDT")
    assert vigil.last_candle_day(es) == G + timedelta(days=9)
    decided = vigil.decided_days(es, "astrologer")
    assert decided == sorted(set(decided)) and decided[0] == G  # each Day exactly once, in order
    for s in decided:
        di = _decision_index(es, s)
        nxt = _index_of(es, "candle", s + timedelta(days=1))
        assert nxt is None or di < nxt  # Req 6.2
        own = _index_of(es, "candle", s)
        rec = next(d for e in es if e["type"] == "decisions" for d in e["decisions"] if d["day_utc"] == s.isoformat())
        assert rec["after_day_close"] == (own is not None and own < di)  # Req 6.4
        assert rec["after_day_close"] is False  # rule Decisions are always published ahead
    ref = tmp / "ref.jsonl"
    do_run(up, ref)
    assert ref.read_bytes() == ledger.read_bytes()  # arrival order does not change the history


# ------------------------------------------------- tasks 9-10: shared in-memory Upstream and Machine


PRELIVE_START = date(2026, 11, 1)  # synthetic Pre-live sources start here: never a sealed Day


def cfg_with_g(g: date) -> vigil.VigilConfig:
    t = prereg_text()
    t = _with(t, 'goes_live_on: "2026-12-05"', f'goes_live_on: "{g.isoformat()}"')
    t = _with(t, 'live_start: "2026-12-06"', f'live_start: "{(g + timedelta(days=1)).isoformat()}"')
    t = _with(t, 'preregistered_on: "2026-12-04"', f'preregistered_on: "{(g - timedelta(days=1)).isoformat()}"')
    return vigil.parse_config(t)


def synth_features(idx: pd.DatetimeIndex) -> pd.DataFrame:
    """A stub Feature matrix: each row depends only on its own date (as machine.sky_features does)."""
    rows = []
    for ts in idx:
        seed = int(hashlib.sha256(f"feat|{ts.date().isoformat()}".encode()).hexdigest()[:8], 16)
        rng = np.random.default_rng(seed)
        rows.append(np.concatenate([rng.normal(0, 1, 4), (rng.random(14) < 0.3).astype(float), rng.random(2) * 100]))
    return pd.DataFrame(np.array(rows, dtype=np.float32).reshape(len(idx), 20), index=idx,
                        columns=list(machine.FEATURE_NAMES))


def synth_prelive(g: date, asset: str = "BTCUSDT") -> pd.DataFrame:
    days = [PRELIVE_START + timedelta(days=i) for i in range((g - PRELIVE_START).days)]
    idx = pd.DatetimeIndex([pd.Timestamp(d) for d in days], tz="UTC").as_unit("ns")
    idx.name = "ts_utc"
    vals = np.array([synth_candle(asset, d) for d in days], dtype=np.float64)
    return pd.DataFrame(vals, index=idx, columns=["open", "high", "low", "close"])


def machine_inputs(g: date, asset: str = "BTCUSDT", calls: list | None = None) -> vigil.MachineInputs:
    def feats(idx: pd.DatetimeIndex) -> pd.DataFrame:
        if calls is not None:
            calls.append(idx)
        return synth_features(idx)
    return vigil.MachineInputs(prelive=synth_prelive(g, asset), features=feats, min_rows=20)


def synth_rate(asset: str, d: date) -> float:
    seed = int(hashlib.sha256(f"fund|{asset}|{d.isoformat()}".encode()).hexdigest()[:8], 16)
    return float(round(np.random.default_rng(seed).normal(0.0003, 0.0002), 8))


class MemUpstream:
    """In-memory Upstream: candles up to ``last``; a funding month exists from its own last Day on.

    ``funding_after_month`` makes a month's Funding file appear only once the run has read the
    candle of the month's last Day, which is how monthly files arrive in real life.
    """

    def __init__(self, asset: str, g: date, last: date, *, candles: dict | None = None,
                 rates: dict | None = None, funding_months: set | None = None, funding_after_month: bool = True):
        self.asset, self.g, self.last = asset, g, last
        self.candles, self.rates = candles or {}, rates or {}
        self.funding_months, self.after = funding_months, funding_after_month
        self.served: set[date] = set()

    def candle(self, asset: str, day: date):
        if day > self.last:
            return Missing(vigil_store.vision_url("daily_klines", asset, day.isoformat()))
        self.served.add(day)
        o, h, lo, c = self.candles.get(day) or synth_candle(asset, day)
        name = f"{asset}-1d-{day.isoformat()}.zip"
        return vigil_store.CandleFile(name=name, sha256=hashlib.sha256(name.encode()).hexdigest(), day=day,
                                      open=o, high=h, low=lo, close=c)

    def funding(self, asset: str, month: str):
        y, m = (int(x) for x in month.split("-"))
        first = date(y, m, 1)
        end = date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)
        ok = (month in self.funding_months) if self.funding_months is not None else (
            (end in self.served) if self.after else True)
        if not ok:
            return Missing(vigil_store.vision_url("monthly_funding", asset, month))
        days = tuple({"day_utc": d.isoformat(), "funding_rate_sum": self.rates.get(d, synth_rate(asset, d)),
                      "n_events": 3}
                     for d in (first + timedelta(days=i) for i in range((end - first).days + 1)) if d >= self.g)
        name = f"{asset}-fundingRate-{month}.zip"
        return vigil.FundingMonth(name=name, sha256=hashlib.sha256(name.encode()).hexdigest(), month=month, days=days)


def genesis_for(c: vigil.VigilConfig, asset: str) -> dict:
    return {"asset": asset, "goes_live_on": c.goes_live_on.isoformat(), "live_start": c.live_start.isoformat(),
            "prereg_sha256": hashlib.sha256(PREREG.read_bytes()).hexdigest(),
            "astrologer_sha256": c.astrologer_sha256, "final_evaluation_sha256": c.final_evaluation_sha256,
            "versions": {"sklearn": c.sklearn_version}, "prelive_sources": []}


def mem_run(c: vigil.VigilConfig, up, asset: str = "BTCUSDT", entries=(), mi=None, max_new=None) -> vigil.AssetRun:
    return vigil.run_asset(c, PREREG.read_bytes(), asset, list(entries), up, stub_positions, genesis_for(c, asset),
                           max_new_candles=max_new, machine_inputs=mi)


def _types(es, t):
    return [e for e in es if e["type"] == t]


def _machine_rec(es, day: date):
    for i, e in enumerate(es):
        if e["type"] == "decisions" and e["group"] == "machine":
            for d in e["decisions"]:
                if d["day_utc"] == day.isoformat():
                    return i, d
    return None, None


# ------------------------------------------------------------------------ task 9: the Machine


def test_machine_training_window() -> None:
    c = cfg()  # G = 2026-12-05
    calls: list = []
    mi = machine_inputs(G, calls=calls)
    run = mem_run(c, MemUpstream("BTCUSDT", G, date(2027, 1, 3)), mi=mi)
    models = {e["model_id"]: e for e in _types(run.entries, "model")}
    assert list(models) == ["wf-2026-12", "wf-2027-01"]
    dec = models["wf-2026-12"]
    assert (dec["train_first_day_utc"], dec["train_last_day_utc"], dec["n_train"]) == ("2026-11-01", "2026-11-29", 29)
    jan = models["wf-2027-01"]
    assert (jan["train_first_day_utc"], jan["train_last_day_utc"], jan["n_train"]) == ("2026-11-01", "2026-12-30", 60)
    # the inputs of model M hold no candle after m_M, and no feature row after m_M - 2
    ohlc, train_days = vigil.training_inputs(c, run.entries, mi, date(2027, 1, 1))
    assert ohlc.index[-1] == pd.Timestamp("2027-01-01", tz="UTC") and train_days[-1] == pd.Timestamp("2026-12-30", tz="UTC")
    assert ohlc.index[0] == pd.Timestamp(PRELIVE_START, tz="UTC") and len(train_days) == 60
    # candles after m_M cannot change model M: perturb them and refit
    bumped = [dict(e, open=e["open"] * 3, high=e["high"] * 3, low=e["low"] * 3, close=e["close"] * 3)
              if e["type"] == "candle" and e["day_utc"] > "2027-01-01" else e for e in run.entries]
    a = vigil.model_body(vigil.fit_model(c, run.entries, mi, date(2027, 1, 1)), date(2027, 1, 1))
    b = vigil.model_body(vigil.fit_model(c, bumped, mi, date(2027, 1, 1)), date(2027, 1, 1))
    assert a == b == {k: v for k, v in jan.items() if k not in ("seq", "type", "prev", "hash")}
    # live rows come from candle Entries: change the candle of 2026-12-20 and the model sees it
    moved = [dict(e, open=e["open"] * 0.5, low=min(e["low"], e["open"] * 0.5)) if e.get("day_utc") == "2026-12-20"
             and e["type"] == "candle" else e for e in run.entries]
    o2, _ = vigil.training_inputs(c, moved, mi, date(2027, 1, 1))
    assert o2.loc["2026-12-20", "open"] != ohlc.loc["2026-12-20", "open"]
    # features asked for training never reach past m_M - 2 of the model being fitted
    fit_calls = [ix for ix in calls if ix[0] == pd.Timestamp(PRELIVE_START, tz="UTC")]
    assert [ix[-1].date() for ix in fit_calls][:2] == [date(2026, 11, 29), date(2026, 12, 30)]


def test_after_day_close_flags() -> None:
    """E8 with K = 0: only the Decision of 2027-01-01 follows its own candle."""
    c = cfg()
    run = mem_run(c, MemUpstream("BTCUSDT", G, date(2027, 1, 3)), mi=machine_inputs(G))
    es = run.entries
    flags = {}
    for e in es:
        if e["type"] == "decisions" and e["group"] == "machine":
            for d in e["decisions"]:
                flags[d["day_utc"]] = d["after_day_close"]
    assert sorted(flags) == [(G + timedelta(days=i)).isoformat() for i in range((date(2027, 1, 31) - G).days + 1)]
    assert [k for k, v in flags.items() if v] == ["2027-01-01"]
    i, rec = _machine_rec(es, date(2027, 1, 1))
    assert rec["players"]["machine|machine"]["model_id"] == "wf-2027-01"
    assert _index_of(es, "candle", date(2027, 1, 1)) < i < _index_of(es, "candle", date(2027, 1, 2))
    j, rec31 = _machine_rec(es, date(2026, 12, 31))
    assert rec31["players"]["machine|machine"]["model_id"] == "wf-2026-12" and j < _index_of(es, "candle", G)
    model_i = next(k for k, e in enumerate(es) if e["type"] == "model" and e["model_id"] == "wf-2027-01")
    assert _index_of(es, "candle", date(2027, 1, 1)) < model_i < i
    for s in [date.fromisoformat(k) for k in flags]:  # Req 6.2 for the Machine group
        k, _ = _machine_rec(es, s)
        nxt = _index_of(es, "candle", s + timedelta(days=1))
        assert nxt is None or k < nxt


def test_model_entry_matches_learned_rules() -> None:
    g = date(2027, 4, 5)
    c = cfg_with_g(g)
    mi = machine_inputs(g)
    run = mem_run(c, MemUpstream("BTCUSDT", g, g + timedelta(days=2)), mi=mi)
    (model,) = _types(run.entries, "model")
    assert model["model_id"] == "wf-2027-04" and model["sklearn_version"] == machine.SKLEARN_VERSION
    # independent fit: rows 2026-11-01 .. 2027-03-30 (m_M - 2), labels O(t+2) > O(t+1)
    pre = synth_prelive(g)
    ohlc = pre.loc[:"2027-04-01"]
    o = ohlc["open"].to_numpy()
    y = (o[2:] > o[1:-1]).astype(np.int64)
    days = ohlc.index[: len(y)]
    assert days[-1] == pd.Timestamp("2027-03-30", tz="UTC")
    tree = machine.fit_tree(synth_features(days).to_numpy(dtype=np.float32), y, model_id="wf-2027-04",
                            window=(days[0], days[-1]), min_rows=20)
    assert model["rules"] == [r.to_dict() for r in tree.rules] and len(tree.rules) >= 2
    assert (model["n_train"], model["N1"], model["N0"]) == (len(y), int(y.sum()), int(len(y) - y.sum()))
    assert model["structure"] == tree.structure()
    by_leaf = {r.leaf: r for r in tree.rules}
    (dec,) = [e for e in run.entries if e["type"] == "decisions" and e["group"] == "machine"]
    live_days = pd.DatetimeIndex([pd.Timestamp(d["day_utc"], tz="UTC") for d in dec["decisions"]]).as_unit("ns")
    leaves = tree.apply(synth_features(live_days).to_numpy(dtype=np.float32))
    assert dec["decisions"][0]["day_utc"] == g.isoformat() and dec["decisions"][-1]["day_utc"] == "2027-04-30"
    for d, lf in zip(dec["decisions"], leaves.tolist()):
        m = d["players"]["machine|machine"]
        assert m["leaf"] == lf and m["text"] == by_leaf[lf].text
        assert m["position"] == machine.POSITION_OF_CODE[int(tree.code_lut[lf])]
        assert (d["players"]["chance|machine"]["position"] == "FLAT") == (m["position"] == "FLAT")


def test_sklearn_version_gate_exit_4() -> None:
    c = cfg()
    vigil.check_versions(c, installed=c.sklearn_version)
    with pytest.raises(VigilConfigError, match="scikit-learn 0.0.0 is installed") as info:
        vigil.check_versions(c, installed="0.0.0")
    assert info.value.exit_code == 4
    with pytest.raises(VigilConfigError, match="Genesis"):
        vigil.check_versions(c, {"asset": "BTCUSDT", "versions": {"sklearn": "1.0"}}, installed=c.sklearn_version)
    assert machine.SKLEARN_VERSION == c.sklearn_version  # the installed version is the pinned one
    vigil.check_versions(c)


def test_machine_batching_independent() -> None:
    c = cfg()
    last = date(2027, 1, 6)
    one = mem_run(c, MemUpstream("BTCUSDT", G, last), mi=machine_inputs(G)).entries
    up = MemUpstream("BTCUSDT", G, last)
    es: list = []
    while vigil.last_candle_day(es) != last:
        es = mem_run(c, up, entries=es, mi=machine_inputs(G), max_new=1).entries
    es = mem_run(c, up, entries=es, mi=machine_inputs(G)).entries
    assert vigil_store.serialize(es) == vigil_store.serialize(one)
    assert [e["month"] for e in _types(one, "funding_month")] == ["2026-12"]
    assert vigil.settled_days(one) == [G + timedelta(days=i) for i in range(1, 27)]  # 12-06 .. 12-31


# --------------------------------------------------- task 10: settlement, provisional, replay


def _e5_upstream(funding: bool) -> MemUpstream:
    d1 = G + timedelta(days=1)
    return MemUpstream("BTCUSDT", G, d1, candles={G: (100.0, 101.0, 99.0, 100.0), d1: (100.0, 103.0, 99.0, 102.0)},
                       rates={d1: 0.0001}, funding_months={"2026-12"} if funding else set())


def test_example_e5_final_vs_provisional() -> None:
    from fractions import Fraction as Fr
    c = cfg()
    prov = mem_run(c, _e5_upstream(False)).entries
    assert vigil.settled_days(prov) == [] and not _types(prov, "funding_month")
    players = vigil.account_ids(STUB_RULES, False)
    _, runs = vigil.engine_runs(c, prov, players, G + timedelta(days=1), provisional_funding=True)
    e_prov = runs[vigil.REFERENCE_ID][1].equity.iloc[1]
    final = mem_run(c, _e5_upstream(True)).entries
    (st_,) = _types(final, "settled")
    ref = st_["players"][vigil.REFERENCE_ID]["1"]
    kb = Fr(0.0005) + Fr(0.001) * (1 + Fr(0.0005))
    base = 1 / (1 + kb)
    q = 10000 * base / 100
    want_final = 10000 * base + q * (102 - 100) - q * 100 * Fr(0.0001)
    want_prov = 10000 * base + q * (102 - 100)
    assert abs(Fr(ref["equity"]) - want_final) < Fr(1, 10**8) and abs(Fr(e_prov) - want_prov) < Fr(1, 10**8)
    assert round(ref["equity"], 3) == 10183.719 and round(e_prov, 3) == 10184.718
    assert abs(Fr(e_prov) - Fr(ref["equity"]) - q * 100 * Fr(0.0001)) < Fr(1, 10**9)  # exactly the Day's funding
    assert ref["held"] == "LONG" and ref["liquidation"] is None and len(ref["fills"]) == 1
    assert abs(Fr(ref["units"]) - q) < Fr(1, 10**9)


def test_provisional_never_in_ledger() -> None:
    c = cfg()
    last = G + timedelta(days=9)
    no_fund = mem_run(c, MemUpstream("BTCUSDT", G, last, funding_months=set())).entries
    assert vigil.settled_days(no_fund) == [] and not _types(no_fund, "funding_month")
    players = vigil.account_ids(STUB_RULES, False)
    _, prov = vigil.engine_runs(c, no_fund, players, last, provisional_funding=True)
    with pytest.raises(ValueError, match="no Final funding"):
        vigil.engine_runs(c, no_fund, players, last)
    later = mem_run(c, MemUpstream("BTCUSDT", G, last, funding_months={"2026-12"}), entries=no_fund).entries
    assert vigil_store.serialize(later).startswith(vigil_store.serialize(no_fund))
    assert vigil.settled_days(later) == [G + timedelta(days=i) for i in range(1, 10)]
    _, fin = vigil.engine_runs(c, later, players, last)
    differs = 0
    for e in _types(later, "settled"):
        i = (date.fromisoformat(e["day_utc"]) - G).days
        for pid in players:
            for lev in (1, 2, 3):
                v = e["players"][pid][str(lev)]
                assert _same_float([v["equity"]], [fin[pid][lev].equity.iloc[i]])
                differs += v["equity"] != prov[pid][lev].equity.iloc[i]
    assert differs > 0  # the Provisional values (funding 0) did not enter the Ledger


def test_provisional_run_final_part_equals_settled() -> None:
    """P10: the run with funding 0 on unpublished Days equals the settled Entries on Final Days."""
    c = cfg()
    up = MemUpstream("BTCUSDT", G, date(2027, 1, 10))
    es = mem_run(c, up, mi=machine_inputs(G)).entries
    assert vigil.settled_days(es)[-1] == date(2026, 12, 31)  # January funding not published yet
    players = vigil.account_ids(STUB_RULES, True)
    _, prov = vigil.engine_runs(c, es, players, date(2027, 1, 10), provisional_funding=True)
    for e in _types(es, "settled"):
        i = (date.fromisoformat(e["day_utc"]) - G).days
        for pid in players:
            for lev in (1, 2, 3):
                assert e["players"][pid][str(lev)] == vigil.day_values(prov[pid][lev], i)


def _rechain(entries: list[dict], prereg: bytes) -> list[dict]:
    out: list = []
    for e in entries:
        body = {k: v for k, v in e.items() if k not in ("seq", "type", "prev", "hash")}
        out = vigil_store.append(out, e["type"], body, prereg_bytes=prereg if not out else None)
    return out


def _staggered_ledger(c, mi_fn, asset: str = "BTCUSDT", last: date = date(2027, 1, 12)) -> list[dict]:
    """Candles arrive in uneven batches; the December funding file arrives late (after 2027-01-04)."""
    es: list = []
    for stop, months in ((G + timedelta(days=3), set()), (date(2026, 12, 31), set()), (date(2027, 1, 4), set()),
                         (date(2027, 1, 4), {"2026-12"}), (last, {"2026-12"})):
        es = mem_run(c, MemUpstream(asset, G, stop, funding_months=months), asset=asset, entries=es,
                     mi=mi_fn()).entries
    return es


def test_replay_equals_stored() -> None:
    c = cfg()
    es = _staggered_ledger(c, lambda: machine_inputs(G))
    types = [e["type"] for e in es]
    fm = types.index("funding_month")
    assert types[fm - 1] != "candle" or es[fm - 1]["day_utc"] == "2027-01-04"  # arrived between runs
    rebuilt = vigil.replay(c, PREREG.read_bytes(), "BTCUSDT", es, stub_positions, machine_inputs(G))
    assert vigil_store.serialize(rebuilt) == vigil_store.serialize(es)
    vigil.check_replay(c, PREREG.read_bytes(), "BTCUSDT", es, stub_positions, machine_inputs(G))


def test_replay_mismatch_exit_3() -> None:
    c = cfg()
    prereg = PREREG.read_bytes()
    es = mem_run(c, MemUpstream("BTCUSDT", G, G + timedelta(days=3), funding_months={"2026-12"}),
                 mi=machine_inputs(G)).entries
    for kind in ("settled", "decisions", "model", "drop_settled"):
        bad = [dict(e) for e in es]
        k = max(i for i, e in enumerate(bad) if e["type"] == kind.replace("drop_", ""))
        if kind == "settled":
            p = bad[k]["players"][vigil.REFERENCE_ID]["1"]
            bad[k] = dict(bad[k], players=dict(bad[k]["players"], **{vigil.REFERENCE_ID: dict(
                bad[k]["players"][vigil.REFERENCE_ID], **{"1": dict(p, equity=p["equity"] + 1e-9)})}))
        elif kind == "decisions":
            recs = [dict(r) for r in bad[k]["decisions"]]
            pid = next(iter(recs[0]["players"]))
            pl = dict(recs[0]["players"])
            pl[pid] = dict(pl[pid], position="LONG" if pl[pid]["position"] != "LONG" else "SHORT")
            recs[0] = dict(recs[0], players=pl)
            bad[k] = dict(bad[k], decisions=recs)
        elif kind == "model":
            bad[k] = dict(bad[k], n_train=bad[k]["n_train"] + 1)
        else:
            del bad[k]
        bad = _rechain(bad, prereg)
        vigil_store.verify_chain(bad, prereg, asset="BTCUSDT")  # a consistent rebuild: the chain alone passes
        with pytest.raises(LedgerError, match="replay") as info:
            vigil.check_replay(c, prereg, "BTCUSDT", bad, stub_positions, machine_inputs(G))
        assert info.value.exit_code == 3


def test_liquidation_reported_never_negative() -> None:
    c = cfg()
    candles = {G + timedelta(days=i): (100.0 + i, 101.0 + i, 99.0 + i, 100.0 + i) for i in range(4)}
    candles[G + timedelta(days=4)] = (100.0, 100.5, 55.0, 60.0)  # a 45 % crash on Day 4
    for i in range(5, 9):
        candles[G + timedelta(days=i)] = (60.0, 61.0, 59.0, 60.5)
    es = mem_run(c, MemUpstream("BTCUSDT", G, G + timedelta(days=8), candles=candles,
                                funding_months={"2026-12"})).entries
    liq_day = (G + timedelta(days=4)).isoformat()
    seen = []
    for e in _types(es, "settled"):
        for pid, levs in e["players"].items():
            for lev, v in levs.items():
                assert v["equity"] >= 0.0
                if v["liquidation"] is not None:
                    seen.append((pid, lev, e["day_utc"]))
    assert (vigil.REFERENCE_ID, "3", liq_day) in seen
    ref3 = [e["players"][vigil.REFERENCE_ID]["3"] for e in _types(es, "settled")]
    k = [e["day_utc"] for e in _types(es, "settled")].index(liq_day)
    assert ref3[k]["liquidation"]["position"] == "LONG" and ref3[k]["equity"] == 0.0
    assert all(v["equity"] == 0.0 and v["liquidation"] is None for v in ref3[k + 1:])
    assert ref3[k - 1]["equity"] > 0 and _types(es, "settled")[-1]["players"][vigil.REFERENCE_ID]["1"]["equity"] > 0


# ------------------------------------------------------ task 11: detection limit, texts, language


def test_example_e6_mde() -> None:
    s = 0.0363
    assert [round(vigil.mde(n, s) * 100, 2) for n in (28, 56, 365)] == [1.92, 1.36, 0.53]
    assert vigil.mde(0, s) is None
    assert vigil.text_mde(56, vigil.mde(56, s)).startswith(
        "After 56 final days with an open position, this vigil cannot see an edge smaller than 1.36% per day")
    # the same limit as an annualised Sharpe ratio: 2.8 * sqrt(365 / n)
    assert round(vigil.mde(56, s) / s * (365 ** 0.5), 1) == 7.1


def test_example_e7_days_needed() -> None:
    from fractions import Fraction as Fr
    exact = lambda sig, ann: (Fr(28, 10) * Fr(sig) / (Fr(ann) / 252)) ** 2  # noqa: E731
    merc = vigil.days_needed(0.0363, 0.0333)
    lunar = vigil.days_needed(0.0363, 0.05)
    assert merc == math.ceil(exact("0.0363", "0.0333")) == 591_619  # design.md E7 rounds 769.17^2 to 591 623
    assert lunar == math.ceil(exact("0.0363", "0.05")) == 262_417  # design.md E7 rounds 512.27^2 to 262 420
    assert abs(merc - 591_623) / 591_623 < 1e-5 and abs(lunar - 262_420) / 262_420 < 2e-5
    assert vigil.claim_per_day(0.0333) == Fr(333, 10000) / 252
    assert round(merc / 365) == 1621 and round(lunar / 365) == 719
    assert round(merc / 365 / (288 / 1461), -2) == 8200  # with the development share of Mercury retrograde days
    eth = vigil.days_needed(0.0474, 0.0333)
    assert abs(eth / merc - (0.0474 / 0.0363) ** 2) < 1e-5
    text = vigil.text_days_needed("mercury-retrograde-short", 0.0333, merc, Fr(merc, 365), Fr(merc, 365) / Fr(288, 1461))
    assert "about 3.33% a year (0.0132% per trading day)" in text and "at least 591,619 days" in text
    assert "about 1,621 years" in text and "about 8,223 calendar years" in text


@settings(max_examples=100)
@given(st.integers(1, 10**6), st.floats(0.001, 0.45))
def test_prop_mde_scaling(n: int, sigma: float) -> None:
    a, b = vigil.mde(n, sigma), vigil.mde(n + 1, sigma)
    assert b < a
    assert math.isclose(vigil.mde(4 * n, sigma), a / 2, rel_tol=1e-12)
    assert math.isclose(vigil.mde(n, 2 * sigma), 2 * a, rel_tol=1e-12)
    assert vigil.mde(n, sigma) == vigil.mde(n, sigma)
    ns, lim = vigil.mde_series([True, False, True] * 3, sigma)
    assert ns == [1, 1, 2, 3, 3, 4, 5, 5, 6] and lim[-1] == vigil.mde(6, sigma)


def test_rules_without_claim_say_so() -> None:
    c = cfg()
    ids = ("lunar-new-long-full-short", "mercury-retrograde-short", "lunar-eclipse-bearish-window")
    share = {ids[0]: Fraction(1), ids[1]: Fraction(288, 1461), ids[2]: Fraction(70, 1461)}
    det = vigil.detection_export(c, {"BTCUSDT": [], "ETHUSDT": []}, vigil.account_ids(ids, True), ids, share, {})
    by = {x["rule_id"]: x for x in det["claims"]}
    assert by["lunar-eclipse-bearish-window"]["text"] == vigil.NO_CLAIM_TEXT
    assert by["machine"]["text"] == vigil.NO_CLAIM_TEXT
    assert by["mercury-retrograde-short"]["assets"]["BTCUSDT"]["n_star"] == 591_619
    assert by["lunar-new-long-full-short"]["assets"]["BTCUSDT"]["years_calendar"] == 262_417 / 365
    assert "No final day with an open position yet" in det["assets"]["BTCUSDT"]["players"][0]["current"]["text"]
    dev = _index_days(date(2020, 1, 1), date(2023, 12, 31))
    want = Fraction(sum(ts.date().toordinal() % 9 in (2, 3, 4) for ts in dev), len(dev))
    assert vigil.active_share(stub_positions, dev) == {STUB_RULES[0]: Fraction(1), STUB_RULES[1]: want}


def _index_days(a: date, b: date) -> pd.DatetimeIndex:
    idx = pd.date_range(a.isoformat(), b.isoformat(), freq="D", tz="UTC", unit="ns")
    idx.name = "ts_utc"
    return idx


def _strings(obj, path="$"):
    if isinstance(obj, str):
        yield path, obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield f"{path}.{k}", k
            yield from _strings(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _strings(v, f"{path}[{i}]")


def _rocket_ledgers() -> dict:
    """Prices rise 8 % a day: the always-LONG accounts end far above the rest."""
    c = cfg()
    out = {}
    for asset in ("BTCUSDT", "ETHUSDT"):
        candles = {}
        for i in range(40):
            o = 100.0 * 1.08 ** i
            candles[G + timedelta(days=i)] = (o, o * 1.08 * 1.01, o * 0.99, o * 1.07)
        out[asset] = mem_run(c, MemUpstream(asset, G, G + timedelta(days=39), candles=candles), asset=asset,
                             mi=machine_inputs(G, asset)).entries
    return out


def _exports(ledgers, c=None) -> dict[str, bytes]:
    c = c or cfg()
    share = vigil.active_share(stub_positions, _index_days(date(2020, 1, 1), date(2023, 12, 31)))
    return vigil.build_exports(c, PREREG.read_bytes(), ledgers, rule_ids=STUB_RULES, with_machine=True,
                               dev_share=share, sky_snapshot=lambda d: {"day_utc": d.isoformat(), "stub": True})


def test_no_winner_language() -> None:
    assert vigil.forbidden_words_in("The Winner is ahead") == ["winner", "ahead"]
    assert vigil.forbidden_words_in("twins keep watch; alive-ness") == ["alive"]
    files = _exports(_rocket_ledgers())
    btc = json.loads(files["BTCUSDT.json"])
    last = {p["id"]: p["equity"]["1"][-1] for p in btc["players"]}
    assert max(last.values()) > 5 * min(v for v in last.values() if v > 0)  # one account far above the rest
    texts = [vigil.text_mde(0, None), vigil.text_mde(9, 0.01), vigil.NO_CLAIM_TEXT,
             vigil.text_rule_decision("r", "2026-12-06", "LONG", "e"), vigil.text_rule_decision("r", "d", "FLAT", None),
             vigil.text_twin_decision("d", "SHORT", "astrologer|r", None), vigil.text_twin_decision("d", "FLAT", "s", None),
             vigil.text_machine_decision("d", "LONG", "wf-2027-01", 3, "IF x THEN LONG"),
             vigil.text_twin_decision("d", "LONG", "astrologer|r", {"message": "m", "digest": "ba" + "0" * 62})]
    assert "the coin decides the twin's side" in texts[-1] and "first bit 1" in texts[-1]
    for name, raw in files.items():
        docs = [json.loads(line) for line in raw.decode().splitlines()]
        for doc in docs:
            for path, s in _strings(doc):
                texts.append(s)
                assert vigil.forbidden_words_in(s) == [], (name, path, s)
    for t in texts:
        assert vigil.forbidden_words_in(t) == [], t
    assert any("cannot see an edge smaller than" in t for t in texts)


# ------------------------------------------------------------------------- task 12: live exports


_CACHE: dict = {}


def ledgers_120() -> dict:
    """A synthetic 120-Day Vigil, two assets, Machine on; monthly funding arrives after each month."""
    if "l120" not in _CACHE:
        c = cfg()
        last = G + timedelta(days=119)
        _CACHE["l120"] = {a: mem_run(c, MemUpstream(a, G, last), asset=a, mi=machine_inputs(G, a)).entries
                          for a in ("BTCUSDT", "ETHUSDT")}
    return _CACHE["l120"]


def test_exports_schema_fields() -> None:
    led = ledgers_120()
    files = _exports(led)
    assert sorted(files) == ["BTCUSDT.json", "ETHUSDT.json", "detection.json", "index.json", "ledger/BTCUSDT.jsonl",
                             "ledger/ETHUSDT.jsonl", "tomorrow.json"]
    docs = {k: json.loads(v) for k, v in files.items() if k.endswith(".json")}
    build = vigil.live_build_id(led)
    for name, d in docs.items():
        assert d["schema_version"] == 1 and d["live_build_id"] == build and d["disclaimer"] == report.DISCLAIMER
    assert {d["schema"] for d in docs.values()} == {"live-index", "live-asset", "live-tomorrow", "live-detection"}
    idx = docs["index.json"]
    assert (idx["goes_live_on"], idx["live_start"], idx["ends_on"]) == ("2026-12-05", "2026-12-06", None)
    assert idx["prereg"]["sha256"] == hashlib.sha256(PREREG.read_bytes()).hexdigest()
    for f in idx["files"]:
        assert hashlib.sha256(files[f["path"]]).hexdigest() == f["sha256"] and len(files[f["path"]]) == f["size"]
    for a in ("BTCUSDT", "ETHUSDT"):
        ia = idx["assets"][a]
        assert ia["entries"] == len(led[a]) and ia["chain_tip"] == led[a][-1]["hash"]
        assert ia["ledger"]["sha256"] == hashlib.sha256(files[f"ledger/{a}.jsonl"]).hexdigest()
        assert (ia["last_candle_day"], ia["last_final_day"]) == ("2027-04-03", "2027-03-31")
        assert vigil.published_tips(files["index.json"])[a] == (ia["chain_tip"], ia["entries"])
    tom = docs["tomorrow.json"]["assets"]["BTCUSDT"]
    assert (tom["decision_day_utc"], tom["decision_instant_utc"], tom["fill"]) == (
        "2027-04-04", "2027-04-05T00:00:00Z", "open of 2027-04-05")
    assert tom["sky"] == {"day_utc": "2027-04-04", "stub": True}
    st_ = {p["id"]: p for p in tom["players"]}
    assert st_["machine|machine"]["status"] == "decided" and st_["machine|machine"]["model_id"] == "wf-2027-04"
    assert all(p["status"] == "decided" and p["text"] for p in tom["players"])
    btc = docs["BTCUSDT.json"]
    assert btc["days"][0] == "2026-12-05" and btc["days"][-1] == "2027-04-03" and len(btc["days"]) == 120
    p0 = btc["players"][0]
    assert set(p0) == {"id", "kind", "twin_of", "equity", "liquidation", "trades", "latest", "held"}
    assert p0["latest"]["1"]["display"].endswith("x") and set(p0["equity"]) == {"1", "2", "3"}
    assert btc["players"][1]["twin_of"] == f"astrologer|{STUB_RULES[0]}"
    det = docs["detection.json"]
    assert det["power_z"] == 2.8 and det["sigma"]["BTCUSDT"]["value"] == 0.0363
    dp = det["assets"]["BTCUSDT"]["players"][0]
    assert len(dp["n"]) == len(dp["mde_pct"]) == len(dp["days"]) == 116  # 2026-12-06 .. 2027-03-31


def test_exports_deterministic() -> None:
    """Same Ledgers -> same bytes (a replayed Ledger is the same Ledger: test_replay_equals_stored)."""
    led = ledgers_120()
    a, b = _exports(led), _exports({k: [dict(e) for e in v] for k, v in led.items()})
    assert a == b


def test_exports_size_120_days() -> None:
    import time
    files = _exports(ledgers_120())
    live = sum(len(v) for k, v in files.items() if not k.startswith("ledger/"))
    assert live < 1_000_000, live
    for k, v in files.items():
        if k.startswith("ledger/"):
            assert len(v) < 1_000_000, (k, len(v))
    c = cfg()
    t0 = time.perf_counter()
    for k, v in ledgers_120().items():
        vigil.check_replay(c, PREREG.read_bytes(), k, v, stub_positions, machine_inputs(G, k))
    dt = time.perf_counter() - t0
    assert dt < 20.0, f"full replay of the 120-Day, 2-asset Ledger took {dt:.2f} s"


def test_final_part_of_exports_equals_ledger() -> None:
    led = ledgers_120()
    files = _exports(led)
    for a, es in led.items():
        doc = json.loads(files[f"{a}.json"])
        settled = {e["day_utc"]: e for e in es if e["type"] == "settled"}
        assert settled and any(doc["provisional"])
        for i, d in enumerate(doc["days"]):
            assert doc["provisional"][i] == (i > 0 and d not in settled)
            if d in settled:
                for p in doc["players"]:
                    for lev in ("1", "2", "3"):
                        assert _same_float([p["equity"][lev][i]], [settled[d]["players"][p["id"]][lev]["equity"]])
                    assert p["held"][i] == settled[d]["players"][p["id"]]["1"]["held"]


_DATE_IN = re.compile(r"(?<![0-9])([0-9]{4}-[0-9]{2}-[0-9]{2})(?![0-9])")


def test_no_value_before_g() -> None:
    files = _exports(ledgers_120())
    for name, raw in files.items():
        for line in raw.decode().splitlines():
            for path, s in _strings(json.loads(line)):
                if path.endswith((".train_first_day_utc", ".train_last_day_utc")):
                    continue  # a model's training range (Req 3.5 allows training counts and ranges)
                for m in _DATE_IN.findall(s):
                    assert m >= G.isoformat(), (name, path, s)
    with pytest.raises(VigilConfigError, match="sealed test period"):
        cfg_with_g(date(2026, 10, 31))


def test_players_in_file_order() -> None:
    files = _exports(ledgers_120())
    want = vigil.account_ids(STUB_RULES, True)
    assert want == [f"astrologer|{STUB_RULES[0]}", f"chance|{STUB_RULES[0]}", f"astrologer|{STUB_RULES[1]}",
                    f"chance|{STUB_RULES[1]}", "machine|machine", "chance|machine", "reference|buy-and-hold"]
    for a in ("BTCUSDT", "ETHUSDT"):
        assert [p["id"] for p in json.loads(files[f"{a}.json"])["players"]] == want
        assert [p["id"] for p in json.loads(files["tomorrow.json"])["assets"][a]["players"]] == want[:-1]
        assert [p["id"] for p in json.loads(files["detection.json"])["assets"][a]["players"]] == want[:-1]
    for name, raw in files.items():
        for line in raw.decode().splitlines():
            for path, s in _strings(json.loads(line)):
                assert not re.search(r"\.(rank|ranking|order|sorted|leaderboard)\b", path), path


# --------------------------------------------------------------------- task 13: live-update CLI

from astral_autopsy import cli  # noqa: E402

RECORD_REL = "results/final-evaluation-synthetic.json"  # a synthetic record inside a tmp tree only


def vroot(tmp: Path, monkeypatch: pytest.MonkeyPatch, *, record: bool) -> tuple[Path, bytes]:
    """A miniature repository in ``tmp``: rules/vigil.yaml (fixture), rules/astrologer.yaml, maybe a record."""
    (tmp / "rules").mkdir(parents=True, exist_ok=True)
    ast_bytes = (REPO / "rules" / "astrologer.yaml").read_bytes()
    (tmp / "rules" / "astrologer.yaml").write_bytes(ast_bytes)
    rec = b'{"synthetic": "test fixture, not a final evaluation"}\n'
    text = _with(prereg_text(), '"' + "0" * 64 + '"', f'"{hashlib.sha256(ast_bytes).hexdigest()}"')
    text = _with(text, "tests/fixtures/vigil/final-evaluation-placeholder.json", RECORD_REL)
    text = _with(text, '"' + "1" * 64 + '"', f'"{hashlib.sha256(rec).hexdigest()}"')
    (tmp / "rules" / "vigil.yaml").write_text(text, encoding="utf-8")
    if record:
        (tmp / "results").mkdir(exist_ok=True)
        (tmp / RECORD_REL).write_bytes(rec)
    monkeypatch.setattr(cli, "_VIGIL_ROOT", tmp)
    monkeypatch.chdir(tmp)

    def sealed(*a, **k):  # the real readers of the Lab range are never reached from a test
        raise market.MissingDataError("sealed in tests: the real market loaders are patched out")
    monkeypatch.setattr(market, "load_ohlcv", sealed)
    monkeypatch.setattr(market, "load_funding", sealed)
    monkeypatch.setattr(vigil_store, "lab_kline_manifest", sealed)
    (tmp / "mkt").mkdir(exist_ok=True)
    monkeypatch.setenv(market.DATA_ENV_VAR, str(tmp / "mkt"))
    return tmp, text.encode("utf-8")


class _Spy:
    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        import builtins
        self.opened: list[str] = []
        self.loader_calls = 0
        real_open, real_path_open = builtins.open, Path.open
        spy = self

        def rec_open(file, *a, **k):
            spy.opened.append(str(file))
            return real_open(file, *a, **k)

        def rec_path_open(self_, *a, **k):
            spy.opened.append(str(self_))
            return real_path_open(self_, *a, **k)

        real_loader = vigil_store.load_prelive_sources

        def loader(*a, **k):
            spy.loader_calls += 1
            return real_loader(*a, **k)

        monkeypatch.setattr(builtins, "open", rec_open)
        monkeypatch.setattr(Path, "open", rec_path_open)
        monkeypatch.setattr(vigil_store, "load_prelive_sources", loader)

    def touched(self, root: Path, *rels: str) -> list[str]:
        bases = [str((root / r).resolve()) for r in rels]
        return [p for p in self.opened if any(str(Path(p).resolve()).startswith(b) for b in bases)]


def test_gate_blocks_before_io(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    root, _ = vroot(tmp_path, monkeypatch, record=False)
    (root / "data" / "live-cache").mkdir(parents=True)
    (root / "data" / "cache").mkdir(parents=True)
    spy = _Spy(monkeypatch)
    for extra in (["--offline"], []):
        assert cli.main(["live-update", *extra]) == 4
        err = capsys.readouterr().err
        assert "final evaluation record results/final-evaluation-synthetic.json is missing" in err
    assert spy.loader_calls == 0
    assert spy.touched(root, "data/live-cache", "data/cache", "web") == []
    assert not (root / "web").exists() and list((root / "data" / "live-cache").iterdir()) == []
    (root / RECORD_REL).parent.mkdir()
    (root / RECORD_REL).write_bytes(b"not the pre-registered record\n")
    assert cli.main(["live-update", "--offline"]) == 4
    assert "does not have the sha256" in capsys.readouterr().err
    assert spy.loader_calls == 0 and spy.touched(root, "data/live-cache", "data/cache", "web") == []


def test_cli_reaches_prelive_loader_only_after_gates(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    """With a synthetic record every gate passes and the loader runs, with the Seal opt-in; the real
    readers are patched to raise, so no Sealed-period file is reached."""
    root, _ = vroot(tmp_path, monkeypatch, record=True)
    seen = []

    def boom(*a, **k):
        seen.append(k.get("unseal_test"))
        raise SealTouched("real loader reached")
    monkeypatch.setattr(market, "load_ohlcv", boom)
    monkeypatch.setattr(vigil_store, "lab_kline_manifest", lambda r, s: ())
    spy = _Spy(monkeypatch)
    with pytest.raises(SealTouched):
        cli.main(["live-update", "--offline"])
    assert spy.loader_calls == 1 and seen == [True]
    assert spy.touched(root, "data/live-cache", "data/cache") == [] and not (root / "web").exists()
    monkeypatch.setattr(vigil_store, "lab_kline_manifest", lambda r, s: (_ for _ in ()).throw(
        market.MissingDataError("no Lab files here")))
    assert cli.main(["live-update", "--offline"]) == 2
    assert "pre-live sources cannot be loaded" in capsys.readouterr().err and not (root / "web").exists()


def test_unseal_only_in_prelive_loader() -> None:
    """Exactly two functions pass the seal opt-in: ``final.load_test_market`` (the single final evaluation,
    guarded by tests/test_final.py) and ``vigil_store.load_prelive_sources``; the loader is called once,
    from the gated CLI path, after every gate."""
    sites, callers = [], []
    for p in sorted(SRC.glob("*.py")):
        tree = ast.parse(p.read_text(encoding="utf-8"))
        for fn in ast.walk(tree):
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for node in ast.walk(fn):
                if isinstance(node, ast.Call):
                    for kw in node.keywords:
                        if kw.arg == "unseal_test" and not (isinstance(kw.value, ast.Constant) and kw.value.value is False):
                            assert isinstance(kw.value, ast.Constant) and kw.value.value is True, (p.name, fn.name)
                            sites.append((p.name, fn.name))
                    f = node.func
                    name = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", None)
                    if name == "load_prelive_sources":
                        callers.append((p.name, fn.name))
    assert sorted(set(sites)) == [("final.py", "load_test_market"), ("menu.py", "load_test_block_market"),
                                  ("vigil_store.py", "load_prelive_sources")]
    assert sites.count(("vigil_store.py", "load_prelive_sources")) == 1  # klines only: no sealed funding
    assert callers == [("cli.py", "_cmd_live_update")]
    src = inspect.getsource(cli._cmd_live_update)
    at = src.index("load_prelive_sources(")
    for gate in ("final_evaluation_sha256", "check_astrologer_sha", "check_versions(cfg)", "verify_chain(",
                 "verify_tip("):
        assert src.index(gate) < at, gate
    assert "market." not in src[:at]


def _ledger_for(cfg_: vigil.VigilConfig, prereg_bytes: bytes, asset: str, days: int) -> list[dict]:
    gen = dict(genesis_for(cfg_, asset), prereg_sha256=hashlib.sha256(prereg_bytes).hexdigest())
    return vigil.run_asset(cfg_, prereg_bytes, asset, [], MemUpstream(asset, cfg_.goes_live_on, G + timedelta(days=days)),
                           stub_positions, gen).entries


def test_cli_options_and_exit_codes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    sub = next(a for a in cli.build_parser()._actions if isinstance(a, argparse._SubParsersAction))
    p = sub.choices["live-update"]
    assert sorted(o for a in p._actions for o in a.option_strings) == sorted(
        ["--cache", "--offline", "--out", "--prereg", "--data-root", "-h", "--help"])
    defaults = {a.dest: a.default for a in p._actions if a.option_strings and a.dest != "help"}
    assert defaults == {"prereg": "rules/vigil.yaml", "out": "web/data/live", "cache": "data/live-cache",
                        "offline": False, "data_root": None}
    root, prereg_bytes = vroot(tmp_path, monkeypatch, record=True)
    c = vigil.parse_config(prereg_bytes.decode())
    out = root / "web" / "data" / "live"
    led = {a: _ledger_for(c, prereg_bytes, a, 3) for a in ("BTCUSDT", "ETHUSDT")}
    files = {out / "ledger" / f"{a}.jsonl": vigil_store.serialize(es) for a, es in led.items()}
    vigil_store.write_files_atomic(files)
    assert cli.main(["live-update", "--offline"]) == 2  # a valid chain passes; the (patched) Lab loader fails
    assert "pre-live sources cannot be loaded" in capsys.readouterr().err
    before = {p_: p_.read_bytes() for p_ in out.rglob("*") if p_.is_file()}
    # exit 3: one changed byte
    path = out / "ledger" / "BTCUSDT.jsonl"
    raw = path.read_bytes()
    path.write_bytes(raw.replace(b'"seq":2,', b'"seq":3,', 1))
    assert cli.main(["live-update", "--offline"]) == 3
    assert "ledger rewrite detected: BTCUSDT" in capsys.readouterr().err
    path.write_bytes(raw)
    # exit 3: a deleted tail, seen only through the published index (verify_tip)
    idx = vigil.build_exports(c, prereg_bytes, led, rule_ids=STUB_RULES, with_machine=False, dev_share={})["index.json"]
    (out / "index.json").write_bytes(idx)
    path.write_bytes(vigil_store.serialize(led["BTCUSDT"][:-1]))
    assert cli.main(["live-update", "--offline"]) == 3
    assert "deleted tail" in capsys.readouterr().err
    path.write_bytes(raw)
    (out / "index.json").unlink()
    # exit 3: the pre-registration file changed after go-live
    (root / "rules" / "vigil.yaml").write_bytes(prereg_bytes.replace(b"version: 1\n", b"version: 1\n# edit\n", 1))
    assert cli.main(["live-update", "--offline"]) == 3
    assert "pre-registration changed" in capsys.readouterr().err
    (root / "rules" / "vigil.yaml").write_bytes(prereg_bytes)
    # exit 4: a bad pre-registration file, a changed astrologer.yaml, another scikit-learn
    (root / "rules" / "vigil.yaml").write_bytes(prereg_bytes + b"extra: 1\n")
    assert cli.main(["live-update", "--offline"]) == 4 and "unknown key" in capsys.readouterr().err
    (root / "rules" / "vigil.yaml").write_bytes(prereg_bytes)
    ast_ = root / "rules" / "astrologer.yaml"
    ast_raw = ast_.read_bytes()
    ast_.write_bytes(ast_raw + b"\n")
    assert cli.main(["live-update", "--offline"]) == 4 and "sha256" in capsys.readouterr().err
    ast_.write_bytes(ast_raw)
    monkeypatch.setattr(machine, "SKLEARN_VERSION", "0.0.0")
    assert cli.main(["live-update", "--offline"]) == 4 and "scikit-learn 0.0.0" in capsys.readouterr().err
    after = {p_: p_.read_bytes() for p_ in out.rglob("*") if p_.is_file()}
    assert after == before  # nothing written on any non-zero exit


def test_cli_refuses_paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    root, _ = vroot(tmp_path, monkeypatch, record=True)
    spy = _Spy(monkeypatch)
    for args, msg in ((["--out", "web/data"], "--out"), (["--out", str(tmp_path / "elsewhere")], "--out"),
                      (["--out", "web/data/live/../x"], "--out"), (["--cache", "web/cache"], "--cache"),
                      (["--cache", ".kiro/c"], "--cache"), (["--cache", "data/sample/c"], "--cache")):
        assert cli.main(["live-update", "--offline", *args]) == 4, args
        assert msg in capsys.readouterr().err
    assert spy.opened == [] and spy.loader_calls == 0


def test_cli_offline_end_to_end(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    """The steps after the gates (``cli.live_update_core``) on a fixture cache: two runs, byte-identical.

    The gated command itself stops at the Pre-live loader stub (test_cli_gate_stops_at_prelive_loader).
    """
    root, prereg_bytes = vroot(tmp_path, monkeypatch, record=True)
    c = vigil.parse_config(prereg_bytes.decode())
    cache = root / "data" / "live-cache"
    for a in ("BTCUSDT", "ETHUSDT"):
        _write_days(cache, _days(3), a)
        write_monthly_funding(cache, a, "2026-12")
    out = root / "web" / "data" / "live"
    dev = _index_days(date(2020, 1, 1), date(2023, 12, 31))
    kw = dict(dev_share=vigil.active_share(stub_positions, dev), sky_snapshot=None, out=out)

    def once() -> dict:
        led = {}
        for a in c.assets:
            p_ = out / "ledger" / f"{a}.jsonl"
            led[a] = vigil_store.parse_ledger(p_.read_bytes(), asset=a) if p_.exists() else []
        mi = {a: machine_inputs(G, a) for a in c.assets}
        code = cli.live_update_core(c, prereg_bytes, led, vigil_store.UpstreamCache(cache), stub_positions, mi,
                                    {a: dict(genesis_for(c, a), prereg_sha256=hashlib.sha256(prereg_bytes).hexdigest())
                                     for a in c.assets}, **kw)
        assert code == 0
        return {p_.relative_to(out).as_posix(): p_.read_bytes() for p_ in sorted(out.rglob("*")) if p_.is_file()}

    first = once()
    for a in c.assets:  # what the gated command would check before these steps
        vigil_store.verify_chain(vigil_store.parse_ledger(first[f"ledger/{a}.jsonl"], asset=a), prereg_bytes, asset=a)
    err = capsys.readouterr().err
    assert "BTCUSDT: " in err and "last candle day 2026-12-07, last final day 2026-12-07" in err
    assert "waiting for BTCUSDT-1d-2026-12-08.zip" in err
    second = once()
    assert second == first and "0 entries appended" in capsys.readouterr().err
    assert sorted(first) == ["BTCUSDT.json", "ETHUSDT.json", "detection.json", "index.json", "ledger/BTCUSDT.jsonl",
                             "ledger/ETHUSDT.jsonl", "tomorrow.json"]
    # a bad file for the next Day: exit 2 and nothing written
    write_daily_kline(cache, "ETHUSDT", G + timedelta(days=3), checksum="bad")
    led = {a: vigil_store.parse_ledger((out / "ledger" / f"{a}.jsonl").read_bytes(), asset=a) for a in c.assets}
    code = cli.live_update_core(c, prereg_bytes, led, vigil_store.UpstreamCache(cache), stub_positions,
                                {a: machine_inputs(G, a) for a in c.assets}, {a: genesis_for(c, a) for a in c.assets},
                                **kw)
    assert code == 2 and "ETHUSDT-1d-2026-12-08.zip" in capsys.readouterr().err
    assert {p_.relative_to(out).as_posix(): p_.read_bytes() for p_ in sorted(out.rglob("*")) if p_.is_file()} == first


# ------------------------------------------------- run 5: wiring, monthly funding, real sky, Genesis


def _serve(src: Path, root_files) -> dict[str, bytes]:
    out = {}
    for p in root_files:
        for q in (p, p.with_name(p.name + ".CHECKSUM")):
            if q.exists():
                out[vigil_store.VISION_BASE_URL + q.relative_to(src).as_posix()] = q.read_bytes()
    return out


class ServingTransport:
    """A fake transport over a dict of URL -> bytes; anything else is a 404. Records every URL asked."""

    def __init__(self, served: dict[str, bytes]) -> None:
        self.served, self.asked = served, []

    def __call__(self, url, *, timeout, max_bytes, headers):
        self.asked.append(url)
        return vigil.Response(200, self.served[url]) if url in self.served else vigil.Response(404, b"")


def _wire_stubs(monkeypatch: pytest.MonkeyPatch, pre: vigil_store.PreliveSources, calls: list) -> None:
    def fake_loader(g, **kw):
        calls.append((g, kw))
        return pre
    monkeypatch.setattr(vigil_store, "load_prelive_sources", fake_loader)
    monkeypatch.setattr(cli, "_live_ephemeris", lambda transport: ("stub-ephemeris", "b" * 64))
    monkeypatch.setattr(vigil, "RuleSky", lambda eph, rule_set: stub_positions)
    monkeypatch.setattr(vigil, "SkyFeatures", lambda eph: synth_features)
    monkeypatch.setattr(vigil, "SkySnapshot", lambda eph: (lambda d: {"day_utc": d.isoformat(), "stub": True}))
    real_mi = vigil.MachineInputs
    monkeypatch.setattr(vigil, "MachineInputs", lambda prelive, features: real_mi(prelive, features, min_rows=20))


def test_cli_live_update_wiring(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    """The gated command end to end with a stub sky and stub Pre-live sources: offline, then online through
    a fake transport, then a changed Pre-live source (exit 3)."""
    root, prereg_bytes = vroot(tmp_path, monkeypatch, record=True)
    cache, out = root / "data" / "live-cache", root / "web" / "data" / "live"
    for a in ("BTCUSDT", "ETHUSDT"):
        _write_days(cache, _days(3), a)
    pre = vigil_store.PreliveSources(
        ohlc={a: synth_prelive(G, a) for a in ("BTCUSDT", "ETHUSDT")},
        files={a: ({"name": f"klines/{a}/{a}-1d-2020-01.zip", "sha256": "c" * 64},) for a in ("BTCUSDT", "ETHUSDT")})
    calls: list = []
    _wire_stubs(monkeypatch, pre, calls)
    assert cli.main(["live-update", "--offline"]) == 0
    err = capsys.readouterr().err
    assert "BTCUSDT: " in err and "last candle day 2026-12-07" in err
    (g, kw), = calls
    assert g == G and kw["record_sha256"] == vigil.parse_config(prereg_bytes.decode()).final_evaluation_sha256
    assert kw["cache"].fetcher is None  # --offline: no fetcher, so no connection
    first = {p.relative_to(out).as_posix(): p.read_bytes() for p in sorted(out.rglob("*")) if p.is_file()}
    gen = json.loads(first["ledger/BTCUSDT.jsonl"].splitlines()[0])
    assert gen["de421_sha256"] == "b" * 64 and gen["prelive_sources"] == list(pre.files["BTCUSDT"])
    assert set(gen["versions"]) == {"astral_autopsy", "numpy", "pandas", "sklearn"}
    assert gen["final_evaluation_sha256"] == kw["record_sha256"] and gen["prereg_sha256"] == hashlib.sha256(prereg_bytes).hexdigest()
    assert json.loads(first["tomorrow.json"])["assets"]["BTCUSDT"]["sky"] == {"day_utc": "2026-12-08", "stub": True}
    assert cli.main(["live-update", "--offline"]) == 0
    again = {p.relative_to(out).as_posix(): p.read_bytes() for p in sorted(out.rglob("*")) if p.is_file()}
    assert again == first
    # online: the next Day's files come through the transport into the cache
    src = tmp_path / "upstream"
    served = _serve(src, [write_daily_kline(src, a, G + timedelta(days=3)) for a in ("BTCUSDT", "ETHUSDT")])
    t = ServingTransport(served)
    monkeypatch.setattr(cli, "_LIVE_TRANSPORT", t)
    assert cli.main(["live-update"]) == 0
    assert set(served) <= set(t.asked) and all(u.startswith("https://data.binance.vision/") for u in t.asked)
    assert calls[-1][1]["cache"].fetcher is not None
    now = {p.relative_to(out).as_posix(): p.read_bytes() for p in sorted(out.rglob("*")) if p.is_file()}
    for a in ("BTCUSDT", "ETHUSDT"):
        assert now[f"ledger/{a}.jsonl"].startswith(first[f"ledger/{a}.jsonl"])
        assert vigil.last_candle_day(vigil_store.parse_ledger(now[f"ledger/{a}.jsonl"], asset=a)) == G + timedelta(days=3)
    # a different Pre-live source than the Genesis entry recorded: exit 3, nothing written
    pre2 = vigil_store.PreliveSources(ohlc=pre.ohlc, files={a: ({"name": "other.zip", "sha256": "d" * 64},)
                                                            for a in ("BTCUSDT", "ETHUSDT")})
    _wire_stubs(monkeypatch, pre2, calls)
    assert cli.main(["live-update", "--offline"]) == 3
    assert "prelive_sources" in capsys.readouterr().err
    assert {p.relative_to(out).as_posix(): p.read_bytes() for p in sorted(out.rglob("*")) if p.is_file()} == now


def test_monthly_funding_provisional_until_file_and_checksum(tmp_path: Path) -> None:
    """Funding is monthly only: every Day of the current month stays Provisional (funding 0 in the exports,
    never in the Ledger) until the month's file and its .CHECKSUM are both published; then it settles."""
    c = cfg()
    src, cache = tmp_path / "upstream", tmp_path / "cache"
    days = [G + timedelta(days=i) for i in range(16)]  # 2026-12-05 .. 2026-12-20
    kl = [write_daily_kline(src, "BTCUSDT", d) for d in days]
    served = _serve(src, kl)
    t = ServingTransport(served)
    up = vigil_store.UpstreamCache(cache, lambda url: vigil.fetch(url, t))
    prereg = PREREG.read_bytes()
    es = vigil.run_asset(c, prereg, "BTCUSDT", [], up, stub_positions, genesis_body("BTCUSDT")).entries
    assert vigil.last_candle_day(es) == days[-1] and vigil.settled_days(es) == []
    assert not [e for e in es if e["type"] in ("funding_month", "settled")]
    fund_url = vigil_store.vision_url("monthly_funding", "BTCUSDT", "2026-12")
    assert fund_url in t.asked
    players = vigil.account_ids(STUB_RULES, False)
    share = vigil.active_share(stub_positions, _index_days(date(2020, 1, 1), date(2023, 12, 31)))
    doc = json.loads(vigil.build_exports(c, prereg, {"BTCUSDT": es}, rule_ids=STUB_RULES, with_machine=False,
                                         dev_share=share)["BTCUSDT.json"])
    assert doc["provisional"] == [False] + [True] * 15 and doc["last_final_day"] is None
    _, zero = vigil.engine_runs(c, es, players, days[-1], provisional_funding=True)
    ref = next(p for p in doc["players"] if p["id"] == vigil.REFERENCE_ID)
    assert ref["equity"]["1"] == zero[vigil.REFERENCE_ID][1].equity.tolist()  # the dashed tail: funding 0
    # the month's zip appears without its checksum: still Provisional, nothing appended, nothing cached
    fz = write_monthly_funding(src, "BTCUSDT", "2026-12")
    served[fund_url] = fz.read_bytes()
    run = vigil.run_asset(c, prereg, "BTCUSDT", es, up, stub_positions, genesis_body("BTCUSDT"))
    assert run.appended == 0 and run.waiting_for_funding == "BTCUSDT-fundingRate-2026-12.zip.CHECKSUM"
    assert not (cache / vigil_store.vision_relpath("monthly_funding", "BTCUSDT", "2026-12")).exists()
    # a later run: the checksum is there too, so December settles (Days 12-06 .. 12-20), append-only
    served[fund_url + ".CHECKSUM"] = fz.with_name(fz.name + ".CHECKSUM").read_bytes()
    later = vigil.run_asset(c, prereg, "BTCUSDT", es, up, stub_positions, genesis_body("BTCUSDT")).entries
    assert vigil_store.serialize(later).startswith(vigil_store.serialize(es))
    assert [e["month"] for e in later if e["type"] == "funding_month"] == ["2026-12"]
    assert vigil.settled_days(later) == days[1:]
    _, fin = vigil.engine_runs(c, later, players, days[-1])
    for e in (e for e in later if e["type"] == "settled"):
        i = (date.fromisoformat(e["day_utc"]) - G).days
        assert e["players"][vigil.REFERENCE_ID]["1"]["equity"] == fin[vigil.REFERENCE_ID][1].equity.iloc[i]
    assert later[-1]["players"][vigil.REFERENCE_ID]["1"]["equity"] != zero[vigil.REFERENCE_ID][1].equity.iloc[-1]
    doc2 = json.loads(vigil.build_exports(c, prereg, {"BTCUSDT": later}, rule_ids=STUB_RULES, with_machine=False,
                                          dev_share=share)["BTCUSDT.json"])
    assert doc2["provisional"] == [False] * 16 and doc2["last_final_day"] == "2026-12-20"
    # January Days stay Provisional while December is Final
    jan = [date(2026, 12, 21) + timedelta(days=i) for i in range(14)]
    served.update(_serve(src, [write_daily_kline(src, "BTCUSDT", d) for d in jan]))
    nxt = vigil.run_asset(c, prereg, "BTCUSDT", later, up, stub_positions, genesis_body("BTCUSDT")).entries
    assert vigil.settled_days(nxt)[-1] == date(2026, 12, 31) and vigil.last_candle_day(nxt) == date(2027, 1, 3)
    doc3 = json.loads(vigil.build_exports(c, prereg, {"BTCUSDT": nxt}, rule_ids=STUB_RULES, with_machine=False,
                                          dev_share=share)["BTCUSDT.json"])
    assert doc3["provisional"][-3:] == [True, True, True] and doc3["provisional"][-4] is False


def test_genesis_body_full() -> None:
    c = cfg()
    prereg = PREREG.read_bytes()
    files = [{"name": "klines/BTCUSDT/BTCUSDT-1d-2020-01.zip", "sha256": "a" * 64},
             {"name": "data/spot/daily/klines/BTCUSDT/1d/BTCUSDT-1d-2026-11-01.zip", "sha256": "b" * 64}]
    v = vigil.runtime_versions()
    body = vigil.genesis_body(c, "BTCUSDT", prereg, versions=v, de421_sha256="e" * 64, prelive_files=files)
    assert sorted(body) == sorted(["asset", "goes_live_on", "live_start", "prereg_sha256", "astrologer_sha256",
                                   "final_evaluation_sha256", "versions", "de421_sha256", "prelive_sources"])
    assert body["prereg_sha256"] == hashlib.sha256(prereg).hexdigest() and body["prelive_sources"] == files
    assert v["sklearn"] == machine.SKLEARN_VERSION and v["numpy"] == np.__version__
    es = vigil_store.append([], "genesis", body, prereg_bytes=prereg)
    vigil.check_genesis_inputs(es, body, asset="BTCUSDT")
    with pytest.raises(LedgerError, match="de421_sha256"):
        vigil.check_genesis_inputs(es, dict(body, de421_sha256="f" * 64), asset="BTCUSDT")
    for bad in (dict(de421_sha256="x"), dict(prelive_files=[]), dict(prelive_files=[{"name": "a", "sha256": "z"}])):
        kw = dict(versions=v, de421_sha256="e" * 64, prelive_files=files, **{})
        kw.update(bad)
        with pytest.raises(ValueError):
            vigil.genesis_body(c, "BTCUSDT", prereg, **kw)
    with pytest.raises(VigilConfigError):
        vigil.genesis_body(c, "BTCUSDT", prereg, versions=dict(v, sklearn="0.0"), de421_sha256="e" * 64,
                           prelive_files=files)


def test_snapshot_from_longitudes_hand_values() -> None:
    from astral_autopsy import sky
    lons = {b: (10.0, 11.0) for b in sky.SUPPORTED_BODIES}
    lons["sun"] = (74.25, 75.2)  # lon10 743 -> Gemini (sign 2), 14.3 degrees
    lons["moon"] = (254.30, 267.0)  # phase 254.30 - 74.25 = 180.05 -> 180 -> Full Moon
    lons["mercury"] = (0.05, 359.6)  # wraps backwards: retrograde
    lons["mars"] = (359.95, 0.4)  # 359.95 rounds to lon10 0 (Aries 0.0); wraps forwards: direct
    s = vigil.snapshot_from_longitudes(date(2026, 12, 23), lons)
    assert s["instant_utc"] == "2026-12-24T00:00:00Z" and s["decision_day_utc"] == "2026-12-23"
    by = {b["body"]: b for b in s["bodies"]}
    assert [b["body"] for b in s["bodies"]] == list(sky.SUPPORTED_BODIES)
    assert (by["sun"]["lon10"], by["sun"]["sign_name"], by["sun"]["display"]) == (743, "Gemini", "14.3\u00b0 Gemini")
    assert by["sun"]["retrograde"] is None and by["moon"]["retrograde"] is None
    assert by["mercury"]["retrograde"] is True and by["mars"]["retrograde"] is False
    assert (by["mars"]["lon10"], by["mars"]["display"]) == (0, "0.0\u00b0 Aries")
    assert s["moon_phase"] == {"deg": 180, "display": "180\u00b0", "key": "full", "name": "Full Moon"}
    assert vigil.forbidden_words_in(json.dumps(s)) == []


# Real sky on synthetic dates after 2026-11-01 (astronomy only; no market data). References: Mercury is
# retrograde from 2026-10-24 to 2026-11-13 (stations), new Moon 2026-12-09 00:52 UTC, full Moon
# 2026-12-24 01:28 UTC (published almanac dates; checked here against the ephemeris to within the day).


def test_real_sky_snapshot_reference_dates(ephemeris) -> None:
    snap = vigil.SkySnapshot(ephemeris)
    full = snap(date(2026, 12, 23))  # instant 2026-12-24 00:00, 1.5 h before the full Moon
    assert full["moon_phase"]["key"] == "full" and abs(full["moon_phase"]["deg"] - 180) <= 2
    new = snap(date(2026, 12, 8))  # instant 2026-12-09 00:00, about 1 h before the new Moon
    assert new["moon_phase"]["key"] == "new" and min(new["moon_phase"]["deg"], 360 - new["moon_phase"]["deg"]) <= 2
    merc = lambda d: next(b for b in snap(d)["bodies"] if b["body"] == "mercury")["retrograde"]  # noqa: E731
    assert merc(date(2026, 11, 5)) is True and merc(date(2026, 11, 20)) is False
    assert json.loads(json.dumps(full)) == full


def test_real_rule_positions_after_go_live(ephemeris) -> None:
    rule_set = rules_mod.parse_rule_file((REPO / "rules" / "astrologer.yaml").read_text(encoding="utf-8"),
                                         source="rules/astrologer.yaml")
    idx = _index_days(date(2026, 11, 1), date(2026, 11, 30))
    rs = vigil.RuleSky(ephemeris, rule_set, pad_days=40)
    frames = rs(idx)
    assert list(frames) == [r.id for r in rule_set.rules]
    merc = frames["mercury-retrograde-short"]["position"]
    assert set(merc.loc["2026-11-01":"2026-11-10"]) == {"SHORT"}
    assert set(merc.loc["2026-11-16":"2026-11-30"]) == {"FLAT"}
    for rid, f in frames.items():
        assert f.index.equals(idx) and set(f["position"]) <= {"LONG", "FLAT", "SHORT"}, rid
    # a value never depends on the cached context: a shorter request and a later start agree
    again = rs(idx[:10])
    fresh = vigil.RuleSky(ephemeris, rule_set, pad_days=5)(idx[12:])
    for rid in frames:
        pd.testing.assert_frame_equal(again[rid], frames[rid].iloc[:10])
        pd.testing.assert_frame_equal(fresh[rid], frames[rid].iloc[12:])


def test_real_sky_features_after_go_live(ephemeris) -> None:
    f = vigil.SkyFeatures(ephemeris, start=pd.Timestamp("2026-11-01", tz="UTC"))
    idx = _index_days(date(2026, 12, 1), date(2027, 1, 31))
    X = f(idx)
    assert tuple(X.columns) == machine.FEATURE_NAMES and X.index.equals(idx) and (X.dtypes == np.float32).all()
    other = vigil.SkyFeatures(ephemeris, start=pd.Timestamp("2027-01-01", tz="UTC"))(idx[31:])
    pd.testing.assert_frame_equal(other, X.iloc[31:])
    assert np.isfinite(X.to_numpy()).all()


# ------------------------------------------------------------------ task 14: secret and endpoint scan

# Built by concatenation so this file does not contain the patterns it looks for.
_J = "".join
SECRET_PATTERNS = (
    _J(["-----BEGIN [A-Z ]*PRIV", "ATE KEY-----"]), _J(["X-MBX-", "APIKEY"]), _J(["api", "_key"]), _J(["api", "Key"]),
    _J(["api", "_secret"]), _J(["secret", "Key"]), _J(["secret", "_key"]), _J(["listen", "Key"]),
    _J(["recv", "Window"]), _J(["signa", "ture="]), _J(["/api/v3/", "order"]), _J(["/api/v3/", "account"]),
    _J(["/api/v3/", "myTrades"]), _J(["/fapi/v1/", "order"]), _J(["/fapi/v2/", "account"]),
    _J(["/fapi/v1/", "userTrades"]), _J(["/sa", "pi/"]), _J(["gh", "p_[A-Za-z0-9]{36}"]), _J(["github", "_pat_"]),
    _J(["AK", "IA[0-9A-Z]{16}"]),
)
SCAN_SKIP_DIRS = {".git", "node_modules", "dist", ".venv", "__pycache__", ".pytest_cache", ".hypothesis",
                  ".ruff_cache", ".mypy_cache"}
SCAN_SKIP_PREFIXES = ("web/dist/", "data/cache/", "data/live-cache/")
# Reviewed allowlist (2026-12-02, run 3): every entry is a block list that names a pattern in order to
# forbid it (guard tests of other modules, purity-guard lines of other specs, and the vigil design's own
# list of these patterns). None is a credential or a call to an endpoint. Pairs of (file, pattern index).
_GUARD_TESTS = ("tests/test_book.py", "tests/test_engine.py", "tests/test_machine.py", "tests/test_market.py",
                "tests/test_report.py", "tests/test_rules.py", "tests/test_sky.py", "tests/test_sky_ephemeris.py")
_SPEC_GUARDS = (".kiro/specs/app/design.md", ".kiro/specs/machine/design.md", ".kiro/specs/paper-engine/design.md",
                ".kiro/specs/report/design.md", ".kiro/specs/rules/tasks.md", ".kiro/specs/sky-events/tasks.md")
SCAN_ALLOWLIST: set[tuple[str, str]] = (
    {(f, SECRET_PATTERNS[2]) for f in _GUARD_TESTS + _SPEC_GUARDS}
    | {("tests/test_market.py", SECRET_PATTERNS[10])}
    | {(".kiro/specs/vigil/design.md", SECRET_PATTERNS[i]) for i in range(1, 17)}
    | {(".kiro/specs/vigil/design.md", SECRET_PATTERNS[18])}
)
_ANY_SECRET = re.compile("|".join(f"(?:{p})" for p in SECRET_PATTERNS))


def _text_files():
    for dirpath, dirnames, filenames in os.walk(REPO):
        dirnames[:] = sorted(d for d in dirnames if d not in SCAN_SKIP_DIRS)
        for f in sorted(filenames):
            p = Path(dirpath) / f
            rel = p.relative_to(REPO).as_posix()
            if rel.startswith(SCAN_SKIP_PREFIXES) or p.stat().st_size > 20_000_000:
                continue
            raw = p.read_bytes()
            if b"\0" in raw[:8192]:
                continue  # binary (zip, bsp, image)
            try:
                yield rel, raw.decode("utf-8")
            except UnicodeDecodeError:
                continue


def test_no_secrets_or_order_endpoints() -> None:
    regs = [(pat, re.compile(pat)) for pat in SECRET_PATTERNS]
    hits, used, scanned = [], set(), 0
    for rel, text in _text_files():
        scanned += 1
        if not _ANY_SECRET.search(text):
            continue
        for pat, r in regs:
            if r.search(text):
                if (rel, pat) in SCAN_ALLOWLIST:
                    used.add((rel, pat))
                else:
                    m = r.search(text)
                    line = text[text.rfind("\n", 0, m.start()) + 1: text.find("\n", m.end())][:160]
                    hits.append(f"{rel} [{pat}]: {line}")
    assert scanned > 50
    assert hits == [], "\n" + "\n".join(hits)
    assert used == SCAN_ALLOWLIST, sorted(SCAN_ALLOWLIST - used)  # no stale allowlist entry
