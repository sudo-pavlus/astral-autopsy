"""Tests for astral_autopsy.market (spec: .kiro/specs/market).

Unit tests use data/sample/ or synthetic files in temporary directories; no test needs data/cache/
except the integration test, which is skipped when the cache is absent. No test asserts or prints a
real price or funding rate, and no test lifts the Seal.
"""

from __future__ import annotations

import ast
import hashlib
import os
import re
import socket
import sys
import tempfile
import warnings
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

import market_synth as ms
from astral_autopsy import market as m
from astral_autopsy.market import (
    ChecksumError,
    DataValidationError,
    MarketDataError,
    MissingDataError,
    SealedPeriodError,
)

UTC = timezone.utc
REPO = Path(__file__).resolve().parents[1]
SAMPLE_ROOT = REPO / "data" / "sample"
CACHE_ROOT = REPO / "data" / "cache"
SAMPLE_START = datetime(2020, 1, 1, tzinfo=UTC)
SAMPLE_END = datetime(2020, 4, 1, tzinfo=UTC)
SAMPLE_DAYS = 91

# The `integration` marker belongs in pyproject.toml ([tool.pytest.ini_options] markers). This
# session may not edit pyproject.toml, so the unknown-marker warning is silenced here until the
# marker is registered there.
with warnings.catch_warnings():
    warnings.simplefilter("ignore", pytest.PytestUnknownMarkWarning)
    integration = pytest.mark.integration


def d(y: int, mo: int, day: int = 1) -> datetime:
    return datetime(y, mo, day, tzinfo=UTC)


def _no_network(*args: object, **kwargs: object) -> None:
    raise RuntimeError("network disabled in market tests")


@pytest.fixture(autouse=True)
def _socket_guard(monkeypatch: pytest.MonkeyPatch) -> None:
    """Requirement 11.1: any attempt to connect fails loudly."""
    monkeypatch.setattr(socket.socket, "connect", _no_network)
    monkeypatch.setattr(socket, "create_connection", _no_network)


def synth_root(root: Path, months: list[tuple[int, int]], symbol: str = "BTCUSDT") -> Path:
    """Valid klines for `months` and funding for `months` plus the month before the first."""
    ms.write_klines(root, symbol, months)
    first = months[0]
    prev = (first[0] - 1, 12) if first[1] == 1 else (first[0], first[1] - 1)
    fmonths = ([prev] if prev >= (2020, 1) else []) + months
    ms.write_funding(root, symbol, fmonths)
    return root


# ------------------------------------------------------------------ task 1: constants and errors


def test_constants_match_hand_computed_epochs() -> None:
    assert m.SYMBOLS == ("BTCUSDT", "ETHUSDT")
    assert int(m.LAB_START.timestamp() * 1000) == 1577836800000
    assert m.DEV_START == m.LAB_START
    assert int(m.TEST_START.timestamp() * 1000) == 1704067200000
    assert m.DEV_END == m.TEST_START
    assert int(m.LAB_END.timestamp() * 1000) == 1793491200000
    assert m.TEST_END == m.LAB_END
    assert int(datetime(2025, 1, 1, tzinfo=UTC).timestamp() * 1000) == 1735689600000
    for c in (m.DEV_START, m.DEV_END, m.TEST_START, m.TEST_END, m.LAB_START, m.LAB_END):
        assert c.utcoffset() == timedelta(0)
    assert (m.DEV_END - m.DEV_START).days == 366 + 365 + 365 + 365 == 1461
    assert (m.TEST_END - m.TEST_START).days == 366 + 365 + 304 == 1035
    assert (SAMPLE_END - SAMPLE_START).days == 31 + 29 + 31 == SAMPLE_DAYS
    assert m.FUNDING_JITTER_TOLERANCE == timedelta(seconds=60)
    assert m.SAMPLE_MONTHS == ((2020, 1), (2020, 2), (2020, 3))
    assert m.DATA_ENV_VAR == "ASTRAL_AUTOPSY_DATA" != "ASTRAL_AUTOPSY_CACHE"


def test_exception_hierarchy() -> None:
    for cls in (MissingDataError, ChecksumError, DataValidationError, SealedPeriodError):
        assert issubclass(cls, MarketDataError)
    assert issubclass(MarketDataError, Exception)
    assert not issubclass(MarketDataError, ValueError)


# --------------------------------------------------------- task 2: argument validation and Seal


@pytest.mark.parametrize("symbol", ["btcusdt", "SOLUSDT", "", "BTCUSDT ", None, 1])
def test_unknown_symbol_raises_before_io(symbol: object, tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="BTCUSDT, ETHUSDT"):
        m.load_ohlcv(symbol, d(2020, 1), d(2020, 2), data_root=tmp_path / "nope")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="allowed symbols"):
        m.load_funding(symbol, d(2020, 1), d(2020, 2), data_root=tmp_path / "nope")  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "t0, t1, exc, pattern",
    [
        ("2020-01-01", d(2020, 2), TypeError, "t0 must be a datetime"),
        (d(2020, 1), pd.Timestamp("2020-02-01", tz="UTC").date(), TypeError, "t1 must be a datetime"),
        (datetime(2020, 1, 1), d(2020, 2), ValueError, "t0.*naive.*UTC-aware"),
        (d(2020, 1), datetime(2020, 2, 1, tzinfo=timezone(timedelta(hours=2))), ValueError, "t1.*UTC-aware"),
        (datetime(2020, 1, 1, 12, tzinfo=UTC), d(2020, 2), ValueError, "t0.*Day starts"),
        (d(2020, 1), datetime(2020, 2, 1, 0, 0, 0, 1, tzinfo=UTC), ValueError, "t1.*Day starts"),
        (d(2020, 2), d(2020, 2), ValueError, "earlier.*2020-02-01.*2020-02-01"),
        (d(2020, 3), d(2020, 2), ValueError, "earlier"),
        (d(2019, 12), d(2020, 2), ValueError, "Lab range"),
        (d(2026, 10), d(2026, 12), ValueError, "Lab range"),
    ],
)
def test_bad_range_arguments(t0: object, t1: object, exc: type, pattern: str, tmp_path: Path) -> None:
    for loader in (m.load_ohlcv, m.load_funding):
        with pytest.raises(exc, match=pattern):
            loader("BTCUSDT", t0, t1, data_root=tmp_path / "nope")  # type: ignore[arg-type]


def test_utc_equivalent_zones_accepted() -> None:
    a, b = m._check_range(datetime(2020, 1, 1, tzinfo=ZoneInfo("UTC")), pd.Timestamp("2020-01-03", tz="UTC"))
    assert (a, b) == (pd.Timestamp("2020-01-01", tz="UTC"), pd.Timestamp("2020-01-03", tz="UTC"))
    # Europe/London has offset zero in winter: accepted; in summer: rejected.
    m._check_range(datetime(2020, 1, 1, tzinfo=ZoneInfo("Europe/London")), d(2020, 1, 2))
    with pytest.raises(ValueError, match="UTC-aware"):
        m._check_range(datetime(2020, 7, 1, tzinfo=ZoneInfo("Europe/London")), d(2020, 7, 2))


def test_validation_order_symbol_before_types_before_seal(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="symbol"):
        m.load_ohlcv("x", "bad", "bad", data_root=tmp_path)  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="t1"):
        m.load_ohlcv("BTCUSDT", d(2020, 1), "bad", data_root=tmp_path)  # type: ignore[arg-type]
    # Lab range is checked before the Seal.
    with pytest.raises(ValueError, match="Lab range"):
        m.load_ohlcv("BTCUSDT", d(2024, 1), d(2027, 1), data_root=tmp_path)


@pytest.mark.parametrize("flag", ["yes", 1, 0, None, "True"])
def test_unseal_flag_must_be_bool(flag: object, tmp_path: Path) -> None:
    for loader in (m.load_ohlcv, m.load_funding):
        with pytest.raises(TypeError, match="unseal_test"):
            loader("BTCUSDT", d(2023, 12), d(2024, 2), data_root=tmp_path, unseal_test=flag)  # type: ignore[arg-type]


def test_seal_message_and_env_cannot_unseal(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("ASTRAL_AUTOPSY_DATA", str(tmp_path))
    monkeypatch.setenv("UNSEAL_TEST", "1")
    with pytest.raises(SealedPeriodError) as info:
        m.load_ohlcv("ETHUSDT", d(2023, 12, 31), d(2024, 1, 2))
    msg = str(info.value)
    for part in ("Seal", "test period", "2024-01-01", "2026-11-01", "2023-12-31", "unseal_test", "ETHUSDT"):
        assert part in msg


_TEST_DAYS = (m.TEST_END - m.TEST_START).days
_LAB_DAYS = (m.LAB_END - m.LAB_START).days


@settings(max_examples=50)
@given(st.integers(0, _LAB_DAYS - 1), st.integers(1, _LAB_DAYS))
def test_prop_seal_holds(start: int, length: int) -> None:
    t0 = m.LAB_START + timedelta(days=start)
    t1 = min(t0 + timedelta(days=length), m.LAB_END)
    if t1 <= m.TEST_START:  # make the range touch the test period
        t1 = m.TEST_START + timedelta(days=length % _TEST_DAYS + 1)
    with tempfile.TemporaryDirectory() as tmp:
        missing = Path(tmp) / "does-not-exist"
        for loader in (m.load_ohlcv, m.load_funding):
            # SealedPeriodError, not MissingDataError: the Seal fires before the root is resolved.
            with pytest.raises(SealedPeriodError):
                loader("BTCUSDT", t0, t1, data_root=missing)
        assert not missing.exists()


def test_seal_fires_before_any_file_access(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*a: object, **k: object) -> None:
        raise AssertionError("file access before the Seal check")

    for name in ("resolve_data_root", "month_path", "verify_checksum", "read_month_bytes"):
        monkeypatch.setattr(m, name, boom)
    for loader in (m.load_ohlcv, m.load_funding):
        with pytest.raises(SealedPeriodError):
            loader("BTCUSDT", d(2020, 1), m.LAB_END)


def test_range_ending_at_test_start_never_touches_2024(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = synth_root(tmp_path, [(2023, 12)])
    # Sealed months exist but have a wrong checksum: reading them would raise.
    ms.write_month(root, "klines", "BTCUSDT", (2024, 1), ms.kline_rows(2024, 1), checksum="bad")
    ms.write_month(root, "funding", "BTCUSDT", (2024, 1), ms.month_funding_rows(2024, 1), checksum="bad")
    seen: list[str] = []
    real = m.verify_checksum

    def spy(path: Path, **kw: object) -> str:
        seen.append(Path(path).name)
        return real(path, **kw)  # type: ignore[arg-type]

    monkeypatch.setattr(m, "verify_checksum", spy)
    ohlcv = m.load_ohlcv("BTCUSDT", d(2023, 12), m.TEST_START, data_root=root)
    fund = m.load_funding("BTCUSDT", d(2023, 12), m.TEST_START, data_root=root)
    assert len(ohlcv) == 31 and ohlcv.index[-1] == pd.Timestamp("2023-12-31", tz="UTC")
    assert fund.index[-1] == pd.Timestamp("2023-12-31 16:00", tz="UTC")
    assert seen and not any("2024" in s for s in seen)


# ------------------------------------------------------------------------- task 3: data root


def test_data_root_argument_wins(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    other = tmp_path / "env"
    other.mkdir()
    monkeypatch.setenv(m.DATA_ENV_VAR, str(other))
    assert m.resolve_data_root(tmp_path) == (tmp_path, "argument data_root")
    assert m.resolve_data_root(str(tmp_path))[0] == tmp_path


def test_data_root_env_then_default(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv(m.DATA_ENV_VAR, str(tmp_path))
    assert m.resolve_data_root() == (tmp_path, f"env {m.DATA_ENV_VAR}")
    default = tmp_path / "default"
    default.mkdir()
    monkeypatch.setattr(m, "DEFAULT_DATA_ROOT", default)
    monkeypatch.setenv(m.DATA_ENV_VAR, "")  # empty is ignored
    assert m.resolve_data_root() == (default, "default")
    monkeypatch.delenv(m.DATA_ENV_VAR)
    assert m.resolve_data_root() == (default, "default")


def test_default_data_root_is_repo_cache() -> None:
    assert m.DEFAULT_DATA_ROOT == REPO / "data" / "cache"


@pytest.mark.parametrize("source", ["argument", "env", "default"])
def test_missing_data_root_names_path_and_source(
    source: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    missing = tmp_path / "missing"
    monkeypatch.delenv(m.DATA_ENV_VAR, raising=False)
    monkeypatch.setattr(m, "DEFAULT_DATA_ROOT", missing)
    if source == "env":
        monkeypatch.setenv(m.DATA_ENV_VAR, str(missing))
    arg = missing if source == "argument" else None
    with pytest.raises(MissingDataError) as info:
        m.load_ohlcv("BTCUSDT", d(2020, 1), d(2020, 2), data_root=arg)
    assert str(missing) in str(info.value)
    assert {"argument": "argument", "env": "ASTRAL_AUTOPSY_DATA", "default": "default"}[source] in str(info.value)


def test_data_root_file_is_not_a_directory(tmp_path: Path) -> None:
    f = tmp_path / "file"
    f.write_text("x")
    with pytest.raises(MissingDataError, match="not a directory"):
        m.resolve_data_root(f)


# ---------------------------------------------------------------------- task 4: month planning


def test_plan_months_cases() -> None:
    assert m.plan_months(d(2021, 5, 7), d(2021, 5, 8), "klines") == [(2021, 5)]
    assert m.plan_months(d(2021, 5, 7), d(2021, 5, 8), "funding") == [(2021, 4), (2021, 5)]
    assert m.plan_months(d(2021, 1, 1), d(2021, 2, 1), "klines") == [(2021, 1)]
    assert m.plan_months(d(2020, 12, 31), d(2021, 1, 2), "klines") == [(2020, 12), (2021, 1)]
    assert m.plan_months(d(2021, 1, 1), d(2021, 1, 2), "funding") == [(2020, 12), (2021, 1)]
    assert m.plan_months(m.LAB_START, d(2020, 3), "funding") == [(2020, 1), (2020, 2)]
    dev_k = m.plan_months(m.DEV_START, m.DEV_END, "klines")
    dev_f = m.plan_months(m.DEV_START, m.DEV_END, "funding")
    assert dev_k[-1] == dev_f[-1] == (2023, 12) and len(dev_k) == len(dev_f) == 48
    assert all(ym < (2024, 1) for ym in dev_k + dev_f)
    with pytest.raises(ValueError, match="dataset"):
        m.plan_months(d(2021, 1), d(2021, 2), "trades")


# ---------------------------------------------------------------------------- task 5: checksums


def test_sha256_known_digest() -> None:
    assert hashlib.sha256(b"abc").hexdigest() == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"


def test_verify_checksum_ok_and_upper_case(tmp_path: Path) -> None:
    p = tmp_path / "abc.csv"
    p.write_bytes(b"abc")
    digest = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    (tmp_path / "abc.csv.CHECKSUM").write_text(f"{digest.upper()}  abc.csv\n")
    assert m.verify_checksum(p) == digest
    (tmp_path / "abc.csv.CHECKSUM").write_text(f"{digest} abc.csv")  # one space, no newline
    assert m.verify_checksum(p) == digest


@pytest.mark.parametrize(
    "text, pattern",
    [
        ("", "malformed"),
        ("ba7816bf  abc.csv\n", "malformed"),
        ("z" * 64 + "  abc.csv\n", "malformed"),
        ("a" * 64 + "  abc.csv\n" + "a" * 64 + "  abc.csv\n", "malformed"),
        ("a" * 64 + "\n", "malformed"),
        ("a" * 64 + "  other.csv\n", "names 'other.csv'"),
    ],
)
def test_parse_checksum_rejects(text: str, pattern: str) -> None:
    with pytest.raises(ChecksumError, match=pattern):
        m.parse_checksum(text, "abc.csv", source="abc.csv.CHECKSUM")


@pytest.mark.parametrize("kind", ["bad", "missing", "wrong-name"])
def test_checksum_failures_raise(kind: str, tmp_path: Path) -> None:
    p = ms.write_month(tmp_path, "klines", "BTCUSDT", (2020, 1), ms.kline_rows(2020, 1), checksum=kind)
    with pytest.raises(ChecksumError) as info:
        m.load_ohlcv("BTCUSDT", d(2020, 1), d(2020, 2), data_root=tmp_path)
    msg = str(info.value)
    assert "BTCUSDT" in msg
    if kind == "bad":
        actual = hashlib.sha256(p.read_bytes()).hexdigest()
        assert str(p) in msg and actual in msg and "expected" in msg
    else:
        assert f"{p}.CHECKSUM" in msg


@settings(max_examples=50, deadline=None)
@given(st.data())
def test_prop_checksum_catches_corruption(data: st.DataObject) -> None:
    fmt = data.draw(st.sampled_from(["zip", "csv"]))
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        p = ms.write_month(root, "klines", "ETHUSDT", (2020, 2), ms.kline_rows(2020, 2), fmt=fmt)
        raw = bytearray(p.read_bytes())
        i = data.draw(st.integers(0, len(raw) - 1))
        raw[i] ^= data.draw(st.integers(1, 255))
        p.write_bytes(bytes(raw))
        with pytest.raises(ChecksumError, match="sha256 mismatch"):
            m.load_ohlcv("ETHUSDT", d(2020, 2), d(2020, 3), data_root=root)


# ------------------------------------------------------------------------ task 6: month files


def test_zip_and_csv_both_present(tmp_path: Path) -> None:
    rows = ms.kline_rows(2020, 1)
    z = ms.write_month(tmp_path, "klines", "BTCUSDT", (2020, 1), rows, fmt="zip")
    c = ms.write_month(tmp_path, "klines", "BTCUSDT", (2020, 1), rows, fmt="csv")
    with pytest.raises(DataValidationError) as info:
        m.load_ohlcv("BTCUSDT", d(2020, 1), d(2020, 2), data_root=tmp_path)
    assert str(z) in str(info.value) and str(c) in str(info.value)


def test_missing_month_file_names_expected_path(tmp_path: Path) -> None:
    ms.write_klines(tmp_path, "BTCUSDT", [(2020, 1)])
    with pytest.raises(MissingDataError) as info:
        m.load_ohlcv("BTCUSDT", d(2020, 1), d(2020, 3), data_root=tmp_path)
    assert str(tmp_path / "raw" / "BTCUSDT" / "BTCUSDT-1d-2020-02.zip") in str(info.value)


@pytest.mark.parametrize("variant", ["two-members", "wrong-name"])
def test_bad_zip_members(variant: str, tmp_path: Path) -> None:
    kw = {"extra_members": ("extra.csv",)} if variant == "two-members" else {"member": "BTCUSDT-1d-2020-01-x.csv"}
    ms.write_month(tmp_path, "klines", "BTCUSDT", (2020, 1), ms.kline_rows(2020, 1), **kw)  # type: ignore[arg-type]
    with pytest.raises(DataValidationError, match="exactly one member"):
        m.load_ohlcv("BTCUSDT", d(2020, 1), d(2020, 2), data_root=tmp_path)


def test_not_a_zip(tmp_path: Path) -> None:
    ms.write_month(tmp_path, "klines", "BTCUSDT", (2020, 1), ms.kline_rows(2020, 1), fmt="csv")
    src = tmp_path / "raw" / "BTCUSDT" / "BTCUSDT-1d-2020-01.csv"
    dst = src.with_suffix(".zip")
    dst.write_bytes(src.read_bytes())
    (dst.parent / (dst.name + ".CHECKSUM")).write_text(f"{hashlib.sha256(dst.read_bytes()).hexdigest()}  {dst.name}\n")
    src.unlink()
    with pytest.raises(DataValidationError, match="not a valid zip"):
        m.load_ohlcv("BTCUSDT", d(2020, 1), d(2020, 2), data_root=tmp_path)


def test_loaders_extract_and_write_nothing(tmp_path: Path) -> None:
    root = synth_root(tmp_path, [(2020, 1), (2020, 2)])

    def snapshot() -> dict[str, tuple[int, int]]:
        return {str(p): (p.stat().st_size, p.stat().st_mtime_ns) for p in root.rglob("*")}

    before = snapshot()
    m.load_ohlcv("BTCUSDT", d(2020, 1), d(2020, 3), data_root=root)
    m.load_funding("BTCUSDT", d(2020, 2), d(2020, 3), data_root=root)
    assert snapshot() == before


# ---------------------------------------------------------------------- task 7: epoch values


def test_normalise_epoch_examples() -> None:
    out = m.normalise_epoch_ms([1735689600000000, 1735775999999999, 1735689600000, 1577836800000])
    assert out.dtype == np.int64
    assert out.tolist() == [1735689600000, 1735775999999, 1735689600000, 1577836800000]


@pytest.mark.parametrize("value", [1577836800, 1577836800000000000, 0, -1, 4102444800000, 1483228799999])
def test_normalise_epoch_rejects_out_of_range(value: int) -> None:
    with pytest.raises(DataValidationError, match="outside"):
        m.normalise_epoch_ms([value])


def test_normalise_epoch_rejects_float_input() -> None:
    with pytest.raises(TypeError):
        m.normalise_epoch_ms(np.array([1.5e12]))


@settings(max_examples=50)
@given(st.integers(m.EPOCH_MS_MIN, m.EPOCH_MS_MAX - 1), st.integers(0, 999))
def test_prop_unit_rule(ms_value: int, r: int) -> None:
    assert m.normalise_epoch_ms([ms_value]).tolist() == [ms_value]
    assert m.normalise_epoch_ms([ms_value * 1000 + r]).tolist() == [ms_value]


# ----------------------------------------------------------------------- task 8: kline parsing


HAND_CSV = (
    b"1577836800000,100.5,110.25,90.125,105.0,12.5,1577923199999,1300.75,42,6.25,650.375,0\n"
    b"1577923200000,105.0,106.0,99.0,100.0,0.0,1578009599999,0.0,0,0.0,0.0,0\n"
    b"1578009600000,100.0,100.0,100.0,100.0,3.0,1578095999999,300.0,7,3.0,300.0,0\n"
)


def test_parse_klines_hand_built() -> None:
    df = m.parse_klines(HAND_CSV, "hand.csv")
    expected_index = pd.DatetimeIndex(["2020-01-01", "2020-01-02", "2020-01-03"], tz="UTC", name="ts_utc").as_unit("ns")
    pd.testing.assert_index_equal(df.index, expected_index, exact=True)
    assert str(df.index.dtype) == "datetime64[ns, UTC]"
    assert list(df.columns) == list(m.OHLCV_COLUMNS)
    assert all(str(t) == "float64" for c, t in df.dtypes.items() if c != "trade_count")
    assert str(df.dtypes["trade_count"]) == "int64"
    assert df.iloc[0].tolist() == [100.5, 110.25, 90.125, 105.0, 12.5, 1300.75, 42, 6.25, 650.375]
    assert df["trade_count"].tolist() == [42, 0, 7]
    assert df["close"].tolist() == [105.0, 100.0, 100.0]


def test_parse_klines_float_parsing_is_exact() -> None:
    raw = HAND_CSV.replace(b"100.5,", b"7195.24000000,", 1)
    assert m.parse_klines(raw, "x")["open"].iloc[0] == float("7195.24000000")


def test_parse_klines_microsecond_file_gives_same_days() -> None:
    ms_df = m.parse_klines(ms.to_csv_bytes(ms.kline_rows(2025, 1, unit="ms")), "ms.csv")
    us_df = m.parse_klines(ms.to_csv_bytes(ms.kline_rows(2025, 1, unit="us")), "us.csv")
    pd.testing.assert_frame_equal(ms_df, us_df, check_exact=True)
    assert ms_df.index[0] == pd.Timestamp("2025-01-01", tz="UTC") and len(ms_df) == 31


def test_parse_klines_mixed_units_per_value() -> None:
    rows = ms.kline_rows(2024, 12)[-1:] + ms.kline_rows(2025, 1, unit="us")[:1]
    df = m.parse_klines(ms.to_csv_bytes(rows), "mixed.csv")
    assert df.index.tolist() == [pd.Timestamp("2024-12-31", tz="UTC"), pd.Timestamp("2025-01-01", tz="UTC")]


def _with_row(row_no: int, new: bytes) -> bytes:
    lines = HAND_CSV.splitlines(keepends=True)
    lines[row_no - 1] = new
    return b"".join(lines)


@pytest.mark.parametrize(
    "raw, pattern",
    [
        (_with_row(2, b"1577923200000,105.0,106.0,99.0,100.0,0.0,1578009599999,0.0,0,0.0,0.0\n"), "row 2 has 11 fields"),
        (_with_row(3, b"1578009600000,100.0,100.0,100.0,100.0,3.0,1578095999999,300.0,7,3.0,300.0,0,9\n"), "row 3 has 13 fields"),
        (b"open_time,open,high,low,close,volume,close_time,quote_volume,count,tbv,tbqv,ignore\n" + HAND_CSV, "row 1.*header"),
        (_with_row(2, b"1577923200001,105.0,106.0,99.0,100.0,0.0,1578009599999,0.0,0,0.0,0.0,0\n"), "row 2.*open_time"),
        (_with_row(3, b"1578009600000,100.0,100.0,100.0,100.0,3.0,1578095999998,300.0,7,3.0,300.0,0\n"), "row 3.*close_time"),
        (_with_row(1, b"1577836800,100.5,110.25,90.125,105.0,12.5,1577923199,1300.75,42,6.25,650.375,0\n"), "position 1.*outside"),
        (_with_row(2, b"1577923200000,abc,106.0,99.0,100.0,0.0,1578009599999,0.0,0,0.0,0.0,0\n"), "row 2.*open"),
        (_with_row(2, b"1577923200000,105.0,106.0,99.0,100.0,0.0,1578009599999,0.0,1.5,0.0,0.0,0\n"), "row 2.*count"),
        (_with_row(2, b"1577923200000,,106.0,99.0,100.0,0.0,1578009599999,0.0,0,0.0,0.0,0\n"), "row 2 has an empty field"),
        (b"", "no kline rows"),
    ],
)
def test_parse_klines_rejects(raw: bytes, pattern: str) -> None:
    with pytest.raises(DataValidationError, match=pattern):
        m.parse_klines(raw, "bad.csv")


# ------------------------------------------------------------- task 9: OHLCV validation, loader


def _write_mutated_month(root: Path, ym: tuple[int, int], mutate) -> None:  # type: ignore[no-untyped-def]
    rows = ms.kline_rows(*ym)
    rows = mutate(rows)
    ms.write_month(root, "klines", "BTCUSDT", ym, rows)


def _set(rows: list[list[str]], i: int, col: str, value: str) -> list[list[str]]:
    rows = [list(r) for r in rows]
    rows[i][m.KLINE_COLUMNS.index(col)] = value
    return rows


@pytest.mark.parametrize(
    "mutate, pattern",
    [
        (lambda r: r[:4] + r[5:], r"1 Day\(s\) missing.*2021-03-05"),
        (lambda r: r + [r[9]], "duplicated Days 2021-03-10"),
        (lambda r: r + ms.kline_rows(2021, 4)[:1], "holds Day 2021-04-01 outside 2021-03"),
        (lambda r: _set(r, 2, "close", "nan"), "non-finite or non-positive price on 2021-03-03"),
        (lambda r: _set(r, 2, "open", "0.0"), "non-finite or non-positive price"),
        (lambda r: _set(r, 2, "high", "inf"), "non-finite"),
        (lambda r: _set(r, 3, "low", "103.5"), "inconsistent candle on 2021-03-04"),
        (lambda r: _set(r, 3, "high", "103.0"), "inconsistent candle"),
        (lambda r: _set(r, 6, "volume", "-1.0"), "volume.*2021-03-07"),
        (lambda r: _set(r, 6, "quote_volume", "nan"), "volume"),
        (lambda r: _set(r, 6, "taker_buy_volume", "1e9"), "taker buy above total"),
        (lambda r: _set(r, 6, "taker_buy_quote_volume", "1e9"), "taker buy above total"),
        (lambda r: _set(r, 6, "count", "-3"), "volume"),
    ],
)
def test_ohlcv_validation_rejects(mutate, pattern: str, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    _write_mutated_month(tmp_path, (2021, 3), mutate)
    with pytest.raises(DataValidationError, match=pattern) as info:
        m.load_ohlcv("BTCUSDT", d(2021, 3), d(2021, 4), data_root=tmp_path)
    assert "BTCUSDT" in str(info.value)


def test_inconsistent_candle_message_names_prices_and_file(tmp_path: Path) -> None:
    _write_mutated_month(tmp_path, (2021, 3), lambda r: _set(r, 3, "low", "103.5"))
    with pytest.raises(DataValidationError) as info:
        m.load_ohlcv("BTCUSDT", d(2021, 3), d(2021, 4), data_root=tmp_path)
    msg = str(info.value)
    assert "open=103.0" in msg and "low=103.5" in msg and "close=104.5" in msg and "high=" in msg
    assert "BTCUSDT-1d-2021-03.zip" in msg


def test_gap_message_lists_at_most_five(tmp_path: Path) -> None:
    _write_mutated_month(tmp_path, (2021, 3), lambda r: r[:10] + r[20:])
    with pytest.raises(DataValidationError) as info:
        m.load_ohlcv("BTCUSDT", d(2021, 3), d(2021, 4), data_root=tmp_path)
    msg = str(info.value)
    assert "10 Day(s) missing" in msg and "2021-03-15" in msg and "2021-03-16" not in msg


def test_bad_row_outside_range_is_ignored(tmp_path: Path) -> None:
    _write_mutated_month(tmp_path, (2021, 3), lambda r: _set(r, 20, "low", "1e6"))
    out = m.load_ohlcv("BTCUSDT", d(2021, 3, 1), d(2021, 3, 10), data_root=tmp_path)
    assert len(out) == 9


def test_load_ohlcv_schema_and_csv_or_zip(tmp_path: Path) -> None:
    ms.write_month(tmp_path, "klines", "BTCUSDT", (2020, 2), ms.kline_rows(2020, 2), fmt="csv")
    ms.write_month(tmp_path, "klines", "BTCUSDT", (2020, 3), list(reversed(ms.kline_rows(2020, 3))))
    out = m.load_ohlcv("BTCUSDT", d(2020, 2, 27), d(2020, 3, 3), data_root=tmp_path)
    assert out.index.tolist() == list(pd.date_range("2020-02-27", "2020-03-02", freq="D", tz="UTC"))
    assert out.index.name == "ts_utc" and str(out.index.dtype) == "datetime64[ns, UTC]"
    assert list(out.columns) == list(m.OHLCV_COLUMNS)
    assert out.index.is_monotonic_increasing and out.index.is_unique
    assert out.loc["2020-02-29", "open"] == 100.0 + 28  # synthetic: open = 100 + day offset


_MUTATIONS = ("low_above_min", "high_below_max", "low_above_high")


@settings(max_examples=30, deadline=None)
@given(st.integers(0, 30), st.sampled_from(_MUTATIONS), st.floats(0.01, 50.0))
def test_prop_bad_candle_rejected(day: int, kind: str, delta: float) -> None:
    rows = [list(r) for r in ms.kline_rows(2021, 3)]
    o, h, lo, c = (float(rows[day][i]) for i in (1, 2, 3, 4))
    if kind == "low_above_min":
        rows[day][3] = repr(min(o, c) + delta)
    elif kind == "high_below_max":
        rows[day][2] = repr(max(o, c) - delta)
    else:
        rows[day][2], rows[day][3] = repr(lo), repr(h)
    with tempfile.TemporaryDirectory() as tmp:
        ms.write_month(Path(tmp), "klines", "BTCUSDT", (2021, 3), rows)
        with pytest.raises(DataValidationError, match="inconsistent candle"):
            m.load_ohlcv("BTCUSDT", d(2021, 3), d(2021, 4), data_root=Path(tmp))


@settings(max_examples=30, deadline=None)
@given(st.integers(0, 29), st.booleans(), st.integers(0, 29))
def test_prop_gap_or_duplicate_rejected(day: int, remove: bool, pos: int) -> None:
    rows = ms.kline_rows(2021, 4)
    rows = rows[:day] + rows[day + 1:] if remove else rows[:pos] + [rows[day]] + rows[pos:]
    with tempfile.TemporaryDirectory() as tmp:
        ms.write_month(Path(tmp), "klines", "BTCUSDT", (2021, 4), rows)
        with pytest.raises(DataValidationError, match="missing" if remove else "duplicated"):
            m.load_ohlcv("BTCUSDT", d(2021, 4), d(2021, 5), data_root=Path(tmp))


# ------------------------------------------------------------------------------ task 10: funding


def test_snap_known_value() -> None:
    snapped, jitter = m.snap_funding_ms([1735689600015, 1735689599998, 1735689600000])
    assert snapped.tolist() == [1735689600000] * 3
    assert jitter.tolist() == [15, -2, 0]
    assert pd.Timestamp(int(snapped[0]), unit="ms", tz="UTC").floor("D") == pd.Timestamp("2025-01-01", tz="UTC")


def test_negative_jitter_event_in_previous_month_file(tmp_path: Path) -> None:
    jan = ms.month_funding_rows(2020, 1)
    feb0 = ms.epoch_ms(2020, 2)
    jan.append([str(feb0 - 2), "8", "0.0003"])  # Feb 1 00:00 event, calc_time 2 ms early, in Jan file
    feb = ms.month_funding_rows(2020, 2)
    feb = [feb[0]] + feb[2:]  # Feb file lacks it
    ms.write_month(tmp_path, "funding", "BTCUSDT", (2020, 1), jan)
    ms.write_month(tmp_path, "funding", "BTCUSDT", (2020, 2), feb)
    out = m.load_funding("BTCUSDT", d(2020, 2), d(2020, 3), data_root=tmp_path)
    assert out.index[0] == pd.Timestamp("2020-02-01", tz="UTC")
    assert out["calc_time_utc"].iloc[0] == pd.Timestamp(feb0 - 2, unit="ms", tz="UTC")
    assert len(out) == 29 * 3
    # And the Jan request does not include it.
    jan_out = m.load_funding("BTCUSDT", d(2020, 1), d(2020, 2), data_root=tmp_path)
    assert jan_out.index[-1] == pd.Timestamp("2020-01-31 16:00", tz="UTC")


def test_load_funding_schema(tmp_path: Path) -> None:
    synth_root(tmp_path, [(2020, 3)])
    out = m.load_funding("BTCUSDT", d(2020, 3, 2), d(2020, 3, 4), data_root=tmp_path)
    assert list(out.columns) == ["funding_rate", "funding_interval_hours", "calc_time_utc"]
    assert out.index.name == "ts_utc" and str(out.index.dtype) == "datetime64[ns, UTC]"
    assert {k: str(v) for k, v in out.dtypes.items()} == {
        "funding_rate": "float64",
        "funding_interval_hours": "int64",
        "calc_time_utc": "datetime64[ns, UTC]",
    }
    assert out.index.tolist() == list(pd.date_range("2020-03-02", periods=6, freq="8h", tz="UTC"))
    assert ((out["calc_time_utc"] - out.index.to_series()) == pd.Timedelta(milliseconds=7)).all()


def _funding_case(tmp_path: Path, rows: list[list[str]]) -> None:
    ms.write_month(tmp_path, "funding", "BTCUSDT", (2021, 5), [rows[0]])  # previous month: header only
    ms.write_month(tmp_path, "funding", "BTCUSDT", (2021, 6), rows)


def _june(**kw: object) -> list[list[str]]:
    return ms.funding_rows(ms.epoch_ms(2021, 6, 1), ms.epoch_ms(2021, 6, 3), **kw)  # type: ignore[arg-type]


def _load_june(tmp_path: Path) -> pd.DataFrame:
    return m.load_funding("BTCUSDT", d(2021, 6, 1), d(2021, 6, 3), data_root=tmp_path)


def test_negative_rates_kept_negative(tmp_path: Path) -> None:
    rows = _june()
    _funding_case(tmp_path, rows)
    out = _load_june(tmp_path)
    assert out["funding_rate"].tolist() == [float(r[2]) for r in rows[1:]]
    assert (out["funding_rate"] < 0).sum() == 2 and (out["funding_rate"] > 0).sum() == 4


def test_jitter_over_tolerance_raises(tmp_path: Path) -> None:
    rows = _june()
    rows[3][0] = str(int(rows[3][0]) - 7 + 61_000)
    _funding_case(tmp_path, rows)
    with pytest.raises(DataValidationError, match=f"row 4: calc_time {rows[3][0]} is 61000 ms") as info:
        _load_june(tmp_path)
    assert "BTCUSDT-fundingRate-2021-06.zip" in str(info.value)


def test_jitter_at_tolerance_accepted(tmp_path: Path) -> None:
    rows = _june(jitter_ms=-60_000)
    _funding_case(tmp_path, rows)
    assert len(_load_june(tmp_path)) == 6


@pytest.mark.parametrize(
    "header",
    ["calc_time,funding_interval_hours,funding_rate", "calc_time,last_funding_rate,funding_interval_hours", ""],
)
def test_wrong_funding_header(header: str, tmp_path: Path) -> None:
    rows = _june()
    _funding_case(tmp_path, rows)
    body = ms.to_csv_bytes(rows[1:])
    raw = (header + "\n").encode() + body if header else body  # "" -> no header line at all
    ms.write_month(tmp_path, "funding", "BTCUSDT", (2021, 6), raw)
    with pytest.raises(DataValidationError, match="header") as info:
        _load_june(tmp_path)
    assert "BTCUSDT-fundingRate-2021-06.zip" in str(info.value)


def test_duplicate_funding_instant(tmp_path: Path) -> None:
    rows = _june()
    rows.insert(3, [str(int(rows[2][0]) + 5), "8", "0.0001"])
    _funding_case(tmp_path, rows)
    with pytest.raises(DataValidationError, match="duplicate funding instant 2021-06-01T08:00:00"):
        _load_june(tmp_path)


def test_interval_not_divisor_of_24(tmp_path: Path) -> None:
    rows = _june()
    rows[2][1] = "5"
    _funding_case(tmp_path, rows)
    with pytest.raises(DataValidationError, match="funding_interval_hours 5"):
        _load_june(tmp_path)


def test_interval_change_passes_gap_rule(tmp_path: Path) -> None:
    t = ms.epoch_ms(2021, 6, 1)
    rows = ms.funding_rows(t, t + 16 * ms.HOUR_MS, interval_h=8)
    rows += ms.funding_rows(t + 16 * ms.HOUR_MS, ms.epoch_ms(2021, 6, 3), interval_h=4)[1:]
    _funding_case(tmp_path, rows)
    out = _load_june(tmp_path)
    assert out["funding_interval_hours"].tolist()[:3] == [8, 8, 4]
    assert len(out) == 2 + 8  # 00:00 and 08:00 at 8 h, then 16:00 .. 2021-06-02 20:00 at 4 h (32 h / 4)
    daily = m.daily_funding(out, d(2021, 6, 1), d(2021, 6, 3))
    assert daily["n_events"].tolist() == [4, 6]


@pytest.mark.parametrize(
    "drop, pattern",
    [
        (1, "first funding instant 2021-06-01T08:00:00.* not less than its interval 8 h"),
        (3, "funding gap 16 h between 2021-06-01T08:00:00.*2021-06-02T00:00:00"),
        (6, "last funding instant 2021-06-02T08:00:00.*16 h before t1"),
    ],
)
def test_missing_event_fails_gap_rule(drop: int, pattern: str, tmp_path: Path) -> None:
    rows = _june()
    del rows[drop]
    _funding_case(tmp_path, rows)
    with pytest.raises(DataValidationError, match=pattern):
        _load_june(tmp_path)


@pytest.mark.parametrize("rate", ["0.05", "-0.05", "0.5", "nan", "inf"])
def test_bad_rates_rejected(rate: str, tmp_path: Path) -> None:
    rows = _june()
    rows[4][2] = rate
    _funding_case(tmp_path, rows)
    with pytest.raises(DataValidationError, match="funding_rate"):
        _load_june(tmp_path)


def test_rate_just_below_bound_accepted(tmp_path: Path) -> None:
    rows = _june()
    rows[4][2] = "-0.0499"
    _funding_case(tmp_path, rows)
    assert _load_june(tmp_path)["funding_rate"].iloc[3] == -0.0499


@settings(max_examples=50)
@given(st.integers(m.EPOCH_MS_MIN // m.HOUR_MS + 1, m.EPOCH_MS_MAX // m.HOUR_MS - 1), st.integers(-60_000, 60_000))
def test_prop_snapping(hour: int, jitter: int) -> None:
    s = hour * m.HOUR_MS
    snapped, j = m.snap_funding_ms([s + jitter])
    assert snapped.tolist() == [s] and j.tolist() == [jitter]


@settings(max_examples=30, deadline=None)
@given(st.integers(60_001, 1_799_999), st.booleans(), st.integers(1, 5))
def test_prop_snapping_beyond_tolerance_rejected(size: int, negative: bool, k: int) -> None:
    rows = _june(jitter_ms=0)
    rows[k][0] = str(int(rows[k][0]) + (-size if negative else size))
    with tempfile.TemporaryDirectory() as tmp:
        _funding_case(Path(tmp), rows)
        with pytest.raises(DataValidationError, match="nearest whole hour"):
            _load_june(Path(tmp))


@settings(max_examples=50, deadline=None)
@given(st.lists(st.floats(-0.0499, 0.0499, allow_nan=False), min_size=6, max_size=6))
def test_prop_funding_sign_preserved(rates: list[float]) -> None:
    rows = _june()
    for row, r in zip(rows[1:], rates):
        row[2] = repr(r)
    with tempfile.TemporaryDirectory() as tmp:
        _funding_case(Path(tmp), rows)
        got = _load_june(Path(tmp))["funding_rate"].to_numpy()
    want = np.array(rates, dtype=np.float64)
    assert np.array_equal(got, want) and np.array_equal(np.signbit(got), np.signbit(want))


# ------------------------------------------------------------------------- task 11: daily funding


def _events(t0: datetime, days: int, interval_h: int = 8, jitter_ms: int = 3, rates: list[float] | None = None) -> pd.DataFrame:
    t0_ms = int(t0.timestamp() * 1000)
    rows = ms.funding_rows(t0_ms, t0_ms + days * ms.DAY_MS, interval_h=interval_h, jitter_ms=jitter_ms)
    if rates is not None:
        for row, r in zip(rows[1:], rates):
            row[2] = repr(r)
    return m.parse_funding(ms.to_csv_bytes(rows), "synthetic")


def test_daily_funding_three_events_per_day() -> None:
    ev = _events(d(2022, 2, 27), 3, rates=[0.001, 0.002, -0.004, 0.0, 0.0, 0.0, 0.01, 0.01, 0.01])
    out = m.daily_funding(ev, d(2022, 2, 27), d(2022, 3, 2))
    assert out.index.tolist() == list(pd.date_range("2022-02-27", periods=3, freq="D", tz="UTC"))
    assert out.index.name == "ts_utc" and str(out.index.dtype) == "datetime64[ns, UTC]"
    assert list(out.columns) == ["funding_rate_sum", "n_events"]
    assert str(out.dtypes["funding_rate_sum"]) == "float64" and str(out.dtypes["n_events"]) == "int64"
    assert out["n_events"].tolist() == [3, 3, 3]
    assert out["funding_rate_sum"].tolist() == [0.001 + 0.002 + -0.004, 0.0, 0.01 + 0.01 + 0.01]


def test_midnight_event_belongs_to_the_day_it_starts() -> None:
    # calc_time 2 ms before midnight snaps to 00:00 of the next Day and is charged to that Day.
    ev = _events(d(2022, 3, 1), 2, jitter_ms=-2, rates=[0.003, 0.0, 0.0, 0.007, 0.0, 0.0])
    out = m.daily_funding(ev, d(2022, 3, 1), d(2022, 3, 3))
    assert ev["calc_time_utc"].iloc[3] == pd.Timestamp("2022-03-01 23:59:59.998", tz="UTC")
    assert out.loc["2022-03-02", "funding_rate_sum"] == 0.007
    assert out.loc["2022-03-01", "funding_rate_sum"] == 0.003


def test_daily_funding_day_without_event_raises() -> None:
    ev = _events(d(2022, 3, 1), 3)
    ev = ev[ev.index.floor("D") != pd.Timestamp("2022-03-02", tz="UTC")]
    with pytest.raises(DataValidationError, match="2022-03-02"):
        m.daily_funding(ev, d(2022, 3, 1), d(2022, 3, 4))


def test_daily_funding_event_outside_range_raises() -> None:
    ev = _events(d(2022, 3, 1), 3)
    with pytest.raises(ValueError, match="outside"):
        m.daily_funding(ev, d(2022, 3, 1), d(2022, 3, 3))
    with pytest.raises(ValueError, match="outside"):
        m.daily_funding(ev, d(2022, 3, 2), d(2022, 3, 4))


@pytest.mark.parametrize(
    "mangle",
    [
        lambda f: f.drop(columns=["calc_time_utc"]),
        lambda f: f.rename(columns={"funding_rate": "rate"}),
        lambda f: f.astype({"funding_interval_hours": "float64"}),
        lambda f: f.tz_convert("Europe/London"),
        lambda f: f.rename_axis("time"),
        lambda f: f.reset_index(),
        lambda f: f["funding_rate"],
    ],
)
def test_daily_funding_wrong_schema(mangle) -> None:  # type: ignore[no-untyped-def]
    ev = _events(d(2022, 3, 1), 2)
    with pytest.raises(ValueError):
        m.daily_funding(mangle(ev), d(2022, 3, 1), d(2022, 3, 3))


_funding_frames = st.builds(
    lambda start, days, interval, jitter, seed: (start, days, interval, jitter, seed),
    st.integers(0, 1400),
    st.integers(1, 20),
    st.sampled_from([1, 2, 4, 8, 12, 24]),
    st.integers(-60_000, 60_000),
    st.integers(0, 2**32 - 1),
)


def _frame_from(params: tuple[int, int, int, int, int]) -> tuple[pd.DataFrame, datetime, datetime]:
    start, days, interval, jitter, seed = params
    t0 = m.LAB_START + timedelta(days=start)
    n = days * 24 // interval
    rates = np.random.default_rng(seed).uniform(-0.01, 0.01, n).tolist()
    return _events(t0, days, interval, jitter, rates), t0, t0 + timedelta(days=days)


@settings(max_examples=50)
@given(_funding_frames)
def test_prop_funding_conservation(params: tuple[int, int, int, int, int]) -> None:
    ev, t0, t1 = _frame_from(params)
    out = m.daily_funding(ev, t0, t1)
    assert abs(out["funding_rate_sum"].sum() - ev["funding_rate"].sum()) <= 1e-12
    assert out["n_events"].sum() == len(ev)


@settings(max_examples=50)
@given(_funding_frames)
def test_prop_day_assignment(params: tuple[int, int, int, int, int]) -> None:
    ev, t0, t1 = _frame_from(params)
    out = m.daily_funding(ev, t0, t1)
    for day, row in out.iterrows():
        mine = ev[(ev.index >= day) & (ev.index < day + pd.Timedelta(days=1))]
        assert row["n_events"] == len(mine)
        # groupby and Series.sum may add in a different order; the event set is what is checked here.
        assert row["funding_rate_sum"] == pytest.approx(mine["funding_rate"].sum(), rel=0, abs=1e-15)
    assert out["n_events"].sum() == len(ev)  # each event counted in exactly one Day


@settings(max_examples=50)
@given(_funding_frames)
def test_prop_daily_funding_pure(params: tuple[int, int, int, int, int]) -> None:
    ev, t0, t1 = _frame_from(params)
    before = ev.copy(deep=True)
    m.daily_funding(ev, t0, t1)
    pd.testing.assert_frame_equal(ev, before, check_exact=True)
    assert ev.index.name == "ts_utc"


# ----------------------------------------------------------- task 12: sample regeneration and CLI


def _synth_cache(root: Path, months: list[tuple[int, int]]) -> None:
    for sym in m.SYMBOLS:
        ms.write_klines(root, sym, months)
        ms.write_funding(root, sym, months)


def test_regenerate_sample_synthetic(tmp_path: Path) -> None:
    cache, out = tmp_path / "cache", tmp_path / "out"
    months = [(2021, 1), (2021, 2)]
    _synth_cache(cache, months)
    cache_before = {p: p.read_bytes() for p in cache.rglob("*") if p.is_file()}
    written = m.regenerate_sample(cache, out, months=months)
    assert len(written) == 2 * 2 * 2 * 2
    assert all(out in p.parents for p in written)
    assert sorted(p for p in out.rglob("*") if p.is_file()) == sorted(written)
    assert {p: p.read_bytes() for p in cache.rglob("*") if p.is_file()} == cache_before
    import zipfile

    for csv_path in written[::2]:
        subdir, sym = csv_path.parent.parent.name, csv_path.parent.name
        zpath = cache / subdir / sym / (csv_path.stem + ".zip")
        with zipfile.ZipFile(zpath) as zf:
            assert csv_path.read_bytes() == zf.read(csv_path.name)
        sidecar = csv_path.with_name(csv_path.name + ".CHECKSUM")
        assert sidecar.read_text() == f"{hashlib.sha256(csv_path.read_bytes()).hexdigest()}  {csv_path.name}\n"
    first = {p: p.read_bytes() for p in written}
    again = m.regenerate_sample(cache, out, months=months)
    assert again == written and {p: p.read_bytes() for p in again} == first
    # The output is itself a valid Data root.
    assert len(m.load_ohlcv("ETHUSDT", d(2021, 1), d(2021, 3), data_root=out)) == 59
    assert len(m.daily_funding(m.load_funding("ETHUSDT", d(2021, 2), d(2021, 3), data_root=out), d(2021, 2), d(2021, 3))) == 28


@pytest.mark.parametrize("month", [(2024, 1), (2019, 12), (2026, 10)])
def test_regenerate_sample_refuses_sealed_months(month: tuple[int, int], tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*a: object, **k: object) -> None:
        raise AssertionError("read before the Seal check")

    monkeypatch.setattr(m, "verify_checksum", boom)
    monkeypatch.setattr(m, "read_month_bytes", boom)
    with pytest.raises(SealedPeriodError, match="development period"):
        m.regenerate_sample(tmp_path / "missing-cache", tmp_path / "out", months=[(2020, 1), month])
    assert not (tmp_path / "out").exists()


def test_regenerate_sample_bad_checksum_writes_nothing(tmp_path: Path) -> None:
    cache, out = tmp_path / "cache", tmp_path / "out"
    _synth_cache(cache, [(2021, 1)])
    p = cache / "funding" / "ETHUSDT" / "ETHUSDT-fundingRate-2021-01.zip"
    p.write_bytes(p.read_bytes() + b"x")
    with pytest.raises(ChecksumError):
        m.regenerate_sample(cache, out, months=[(2021, 1)])
    assert not out.exists()


def test_cli_sample(tmp_path: Path) -> None:
    from astral_autopsy import cli

    cache, out = tmp_path / "cache", tmp_path / "out"
    _synth_cache(cache, list(m.SAMPLE_MONTHS))
    assert cli.main(["sample", "--cache", str(cache), "--out", str(out)]) == 0
    assert len([p for p in out.rglob("*") if p.is_file()]) == 24
    args = cli.build_parser().parse_args(["sample"])
    assert (args.cache, args.out) == ("data/cache", "data/sample")


# ------------------------------------------------------------- task 14: sample-backed properties


def test_sample_slice_layout() -> None:
    for sym in m.SYMBOLS:
        for subdir, kind in (("raw", "1d"), ("funding", "fundingRate")):
            for y, mo in m.SAMPLE_MONTHS:
                name = f"{sym}-{kind}-{y:04d}-{mo:02d}.csv"
                assert (SAMPLE_ROOT / subdir / sym / name).is_file()
                assert (SAMPLE_ROOT / subdir / sym / f"{name}.CHECKSUM").is_file()
    assert (SAMPLE_ROOT / "README.md").is_file()
    assert "Not financial advice" in (SAMPLE_ROOT / "README.md").read_text()


@pytest.mark.parametrize("symbol", m.SYMBOLS)
def test_sample_full_slice(symbol: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(m.DATA_ENV_VAR, str(SAMPLE_ROOT))
    ohlcv = m.load_ohlcv(symbol, SAMPLE_START, SAMPLE_END)
    assert len(ohlcv) == SAMPLE_DAYS
    assert pd.Timestamp("2020-02-29", tz="UTC") in ohlcv.index
    fund = m.load_funding(symbol, SAMPLE_START, SAMPLE_END)
    daily = m.daily_funding(fund, SAMPLE_START, SAMPLE_END)
    assert len(daily) == SAMPLE_DAYS and (daily["n_events"] >= 1).all()
    assert daily["n_events"].sum() == len(fund)


_sample_days = st.integers(0, SAMPLE_DAYS)


def _sample_range(a: int, b: int) -> tuple[datetime, datetime]:
    a, b = sorted((a, b))
    if a == b:
        b = a + 1 if b < SAMPLE_DAYS else b
        a = b - 1
    return SAMPLE_START + timedelta(days=a), SAMPLE_START + timedelta(days=b)


@settings(max_examples=50, deadline=None)
@given(st.sampled_from(m.SYMBOLS), _sample_days, _sample_days)
def test_prop_exact_days(symbol: str, a: int, b: int) -> None:
    t0, t1 = _sample_range(a, b)
    out = m.load_ohlcv(symbol, t0, t1, data_root=SAMPLE_ROOT)
    assert len(out) == (t1 - t0) // timedelta(days=1)
    expected = pd.DatetimeIndex(pd.date_range(t0, t1, freq="D", inclusive="left"), name="ts_utc", freq=None).as_unit("ns")
    pd.testing.assert_index_equal(out.index, expected, exact=True)


@settings(max_examples=50, deadline=None)
@given(st.sampled_from(m.SYMBOLS), st.integers(0, SAMPLE_DAYS - 2), st.integers(1, SAMPLE_DAYS - 1), st.integers(2, SAMPLE_DAYS))
def test_prop_range_additivity(symbol: str, a: int, mid: int, b: int) -> None:
    a, mid, b = sorted((a, mid, b))
    assume(a < mid < b)
    t0, tm, t1 = (SAMPLE_START + timedelta(days=x) for x in (a, mid, b))
    kw = {"data_root": SAMPLE_ROOT}
    whole = m.load_ohlcv(symbol, t0, t1, **kw)
    pd.testing.assert_frame_equal(pd.concat([m.load_ohlcv(symbol, t0, tm, **kw), m.load_ohlcv(symbol, tm, t1, **kw)]), whole, check_exact=True)
    f_whole = m.load_funding(symbol, t0, t1, **kw)
    f_left, f_right = m.load_funding(symbol, t0, tm, **kw), m.load_funding(symbol, tm, t1, **kw)
    pd.testing.assert_frame_equal(pd.concat([f_left, f_right]), f_whole, check_exact=True)
    pd.testing.assert_frame_equal(
        pd.concat([m.daily_funding(f_left, t0, tm), m.daily_funding(f_right, tm, t1)]),
        m.daily_funding(f_whole, t0, t1),
        check_exact=True,
    )


@settings(max_examples=50, deadline=None)
@given(st.sampled_from(m.SYMBOLS), _sample_days, _sample_days)
def test_prop_ohlc_invariants(symbol: str, a: int, b: int) -> None:
    t0, t1 = _sample_range(a, b)
    out = m.load_ohlcv(symbol, t0, t1, data_root=SAMPLE_ROOT)
    o, h, lo, c = (out[k].to_numpy() for k in ("open", "high", "low", "close"))
    assert (lo <= np.minimum(o, c)).all() and (np.minimum(o, c) <= np.maximum(o, c)).all()
    assert (np.maximum(o, c) <= h).all() and (out[["open", "high", "low", "close"]] > 0).all().all()


@settings(max_examples=50, deadline=None)
@given(st.sampled_from(m.SYMBOLS), _sample_days, _sample_days)
def test_prop_determinism(symbol: str, a: int, b: int) -> None:
    t0, t1 = _sample_range(a, b)
    for loader in (m.load_ohlcv, m.load_funding):
        pd.testing.assert_frame_equal(
            loader(symbol, t0, t1, data_root=SAMPLE_ROOT),
            loader(symbol, t0, t1, data_root=SAMPLE_ROOT),
            check_exact=True,
            check_dtype=True,
        )


# --------------------------------------------------------------------- task 15: boundaries, guards


SRC = REPO / "src" / "astral_autopsy"


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            base = "." * node.level + (node.module or "")
            names.add(base)
            if node.level or (node.module or "").startswith("astral_autopsy"):
                names |= {f"{base}.{a.name}" for a in node.names}
    return names


def test_market_imports_only_stdlib_numpy_pandas() -> None:
    names = _imports(SRC / "market.py")
    tops = {n.split(".")[0] for n in names if not n.startswith(".")}
    assert not any(n.startswith(".") for n in names), names
    forbidden_net = {"socket", "urllib", "http", "requests", "httpx", "aiohttp", "ccxt", "binance", "websocket", "websockets"}
    assert not tops & forbidden_net
    assert not tops & {"astral_autopsy", "random", "time", "skyfield", "sklearn"}
    allowed = set(sys.stdlib_module_names) | {"numpy", "pandas", "__future__"}
    assert tops <= allowed, tops - allowed


def test_market_has_no_print_clock_or_secrets() -> None:
    text = (SRC / "market.py").read_text(encoding="utf-8")
    tree = ast.parse(text)
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            assert node.func.id != "print"
        if isinstance(node, ast.Attribute):
            assert node.attr not in {"now", "utcnow", "today", "default_rng", "seed"}
    lowered = text.lower()
    for needle in ("api_key", "apikey", "secret", "/api/v3/order", "fapi/v1/order", "api.binance.com", "https://"):
        assert needle not in lowered


def test_sky_does_not_import_pandas_or_market() -> None:
    tops = {n.lstrip(".").split(".")[0] for n in _imports(SRC / "sky.py")}
    names = _imports(SRC / "sky.py")
    assert "pandas" not in tops
    assert not any(n.endswith("market") or ".market." in n for n in names)


def test_nothing_lifts_the_seal() -> None:
    # Exactly two functions lift the Seal, both after the test period's single final evaluation:
    # final.load_test_market (report Requirement 12.4; the `final` subcommand behind the owner flag) and
    # vigil_store.load_prelive_sources (vigil Requirement 3.3; the gated `live-update` path, after the final
    # evaluation record check), plus menu.load_test_block_market (menu Requirement 14.2; the menu's test-period
    # block, after the same record check). tests/test_final.py and tests/test_vigil.py pin all three by AST. Anywhere else, and
    # in any test, the opt-in stays forbidden.
    needle = re.compile("unseal_test" + r"\s*=\s*" + "True")
    pkg = REPO / "src" / "astral_autopsy"
    allowed = {pkg / "final.py": 2, pkg / "vigil_store.py": 1, pkg / "menu.py": 2}  # final, menu: candles + funding; vigil: klines
    hits = [
        str(p)
        for base in (REPO / "src", REPO / "tests")
        for p in base.rglob("*.py")
        if p not in allowed and needle.search(p.read_text(encoding="utf-8"))
    ]
    assert hits == []
    for path, n in allowed.items():
        code_hits = [
            line for line in path.read_text(encoding="utf-8").splitlines()
            if needle.search(line) and not line.lstrip().startswith(("#", "``"))
        ]
        assert len(code_hits) == n, (path.name, code_hits)


# ----------------------------------------------------------- task 16: development-period integration


@integration
@pytest.mark.skipif(not CACHE_ROOT.is_dir(), reason="data/cache/ not provisioned; integration test needs the Binance Vision cache")
@pytest.mark.parametrize("symbol", m.SYMBOLS)
def test_integration_dev_period(symbol: str) -> None:
    ohlcv = m.load_ohlcv(symbol, m.DEV_START, m.DEV_END, data_root=CACHE_ROOT)
    assert len(ohlcv) == 1461
    assert ohlcv.index[0] == pd.Timestamp(m.DEV_START) and ohlcv.index[-1] == pd.Timestamp("2023-12-31", tz="UTC")
    fund = m.load_funding(symbol, m.DEV_START, m.DEV_END, data_root=CACHE_ROOT)
    daily = m.daily_funding(fund, m.DEV_START, m.DEV_END)
    assert len(daily) == 1461 and (daily["n_events"] >= 1).all()
    assert fund.index[-1] < pd.Timestamp(m.DEV_END)


@integration
@pytest.mark.skipif(not CACHE_ROOT.is_dir(), reason="data/cache/ not provisioned; integration test needs the Binance Vision cache")
def test_integration_sample_reproducible(tmp_path: Path) -> None:
    written = m.regenerate_sample(CACHE_ROOT, tmp_path)
    assert len(written) == 24
    for p in written:
        committed = SAMPLE_ROOT / p.relative_to(tmp_path)
        assert committed.read_bytes() == p.read_bytes(), committed
