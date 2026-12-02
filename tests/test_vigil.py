"""Tests for the Vigil core (spec: .kiro/specs/vigil, tasks 1-8).

Offline and deterministic. Every Upstream file here is synthetic, seeded and dated after
2026-11-01; no test reads data/cache/, the ephemeris or any sealed-period file, and no test lifts
the Seal. The sky is a stub that returns Positions frames.
"""

from __future__ import annotations

import ast
import hashlib
import inspect
import json
import os
import random
import re
import socket
import zipfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from astral_autopsy import engine, market, vigil, vigil_store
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
        "https://data.binance.vision/data/spot/monthly/klines/BTCUSDT/1d/",
        "https://data.binance.vision/data/spot/monthly/klines/ETHUSDT/1d/",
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
    "https://data.binance.vision/data/spot/monthly/klines/BTCUSDT/1d/BTCUSDT-1d-2026-11.zip",
    "https://data.binance.vision/data/spot/monthly/klines/ETHUSDT/1d/ETHUSDT-1d-2026-11.zip.CHECKSUM",
    "https://data.binance.vision/data/futures/um/monthly/fundingRate/BTCUSDT/BTCUSDT-fundingRate-2026-12.zip",
    "https://data.binance.vision/data/futures/um/monthly/fundingRate/ETHUSDT/ETHUSDT-fundingRate-2026-12.zip.CHECKSUM",
]
REFUSED = [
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


def test_only_existing_network_module_uses_network() -> None:
    """No module imports a network library except sky_ephemeris (the JPL ephemeris download).

    The Vigil has no network module of its own: ``vigil.fetch`` calls an injected transport.
    """
    users = sorted(p.name for p in SRC.glob("*.py") if _top_imports(p) & _NET_MODULES)
    assert users == ["sky_ephemeris.py"], users
    for name in ("vigil.py", "vigil_store.py"):
        text = (SRC / name).read_text(encoding="utf-8")
        assert "urlopen" not in text and "import socket" not in text
    assert not (SRC / "vigil_fetch.py").exists()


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


def test_prelive_loader_not_written_before_final_evaluation() -> None:
    with pytest.raises(NotImplementedError, match="written after the final evaluation"):
        vigil_store.load_prelive_sources()
    needle = re.compile("unseal_test" + r"\s*=\s*" + "True")
    for name in ("vigil.py", "vigil_store.py"):
        assert not needle.search((SRC / name).read_text(encoding="utf-8"))
    assert "load_ohlcv" not in (SRC / "vigil.py").read_text(encoding="utf-8")
    assert "load_ohlcv" not in (SRC / "vigil_store.py").read_text(encoding="utf-8")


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


@settings(max_examples=25, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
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
