"""Tests for astral_autopsy.sky_ephemeris. The download is always faked; the network is blocked."""

from __future__ import annotations

import ast
import logging
import shutil
from pathlib import Path

import pytest

from astral_autopsy import sky_ephemeris as se

REPO = Path(__file__).resolve().parents[1]


@pytest.fixture
def real_bsp(ephemeris_path: Path) -> Path:
    if not ephemeris_path.is_file():
        pytest.skip(f"de421.bsp not found at {ephemeris_path}; these tests need a pre-provisioned file.")
    return ephemeris_path


@pytest.fixture
def no_download(monkeypatch: pytest.MonkeyPatch):
    def fail(url, dest):
        raise AssertionError("download attempted")

    monkeypatch.setattr(se, "_download", fail)


def _parts(cache: Path) -> list[Path]:
    return list(cache.glob("*.part"))


def test_cache_dir_precedence(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path / "home"
    env = tmp_path / "env"
    arg = tmp_path / "arg"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv(se.CACHE_ENV_VAR, raising=False)
    assert se.resolve_cache_dir() == (home / ".cache" / "astral_autopsy").resolve()
    monkeypatch.setenv(se.CACHE_ENV_VAR, str(env))
    assert se.resolve_cache_dir() == env.resolve()
    assert se.resolve_cache_dir(arg) == arg.resolve()
    monkeypatch.setenv(se.CACHE_ENV_VAR, "")  # empty variable counts as unset
    assert se.resolve_cache_dir() == (home / ".cache" / "astral_autopsy").resolve()


def test_existing_file_loads_without_network(tmp_path: Path, real_bsp: Path, no_download) -> None:
    (tmp_path / se.DE421_FILENAME).symlink_to(real_bsp)
    kernel = se.load_ephemeris(tmp_path)
    try:
        assert kernel["earth"] is not None and kernel["moon"] is not None
    finally:
        kernel.close()


def test_missing_file_downloads_once_and_moves_into_place(
    tmp_path: Path, real_bsp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[tuple[str, Path]] = []

    def fake(url: str, dest: Path) -> None:
        calls.append((url, dest))
        assert dest.parent == tmp_path / "cache" and dest.name.endswith(".part")
        shutil.copyfile(real_bsp, dest)

    monkeypatch.setattr(se, "_download", fake)
    cache = tmp_path / "cache"
    kernel = se.load_ephemeris(cache)
    kernel.close()
    assert calls == [(se.DE421_URL, calls[0][1])]
    assert (cache / se.DE421_FILENAME).stat().st_size == se.EXPECTED_SIZE_BYTES
    assert _parts(cache) == []
    # Second call uses the cache.
    monkeypatch.setattr(se, "_download", lambda u, d: pytest.fail("second download"))
    se.load_ephemeris(cache).close()
    assert len(calls) == 1


def test_undersized_download_rejected(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(se, "_download", lambda url, dest: dest.write_bytes(b"x" * 1000))
    with pytest.raises(se.EphemerisError, match="within 5%"):
        se.load_ephemeris(tmp_path)
    assert not (tmp_path / se.DE421_FILENAME).exists() and _parts(tmp_path) == []


def test_non_spk_download_rejected(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def zeros(url, dest):
        with open(dest, "wb") as f:
            f.truncate(se.EXPECTED_SIZE_BYTES)

    monkeypatch.setattr(se, "_download", zeros)
    with pytest.raises(se.EphemerisError, match="not a valid SPK kernel"):
        se.load_ephemeris(tmp_path)
    assert not (tmp_path / se.DE421_FILENAME).exists() and _parts(tmp_path) == []


def test_interrupted_download_leaves_no_partial_file(
    tmp_path: Path, real_bsp: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def half(url, dest):
        data = real_bsp.read_bytes()
        dest.write_bytes(data[: len(data) // 2])
        raise ConnectionResetError("connection dropped")

    monkeypatch.setattr(se, "_download", half)
    with pytest.raises(se.EphemerisError, match="connection dropped"):
        se.load_ephemeris(tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_error_names_url_and_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(url, dest):
        raise OSError("no route to host")

    monkeypatch.setattr(se, "_download", boom)
    with pytest.raises(se.EphemerisError) as info:
        se.load_ephemeris(tmp_path)
    msg = str(info.value)
    assert se.DE421_URL in msg and str(tmp_path / se.DE421_FILENAME) in msg


def test_existing_corrupt_file_not_replaced(tmp_path: Path, no_download) -> None:
    corrupt = tmp_path / se.DE421_FILENAME
    corrupt.write_bytes(b"not an ephemeris")
    with pytest.raises(se.EphemerisError) as info:
        se.load_ephemeris(tmp_path)
    assert str(corrupt) in str(info.value) and "delete it" in str(info.value)
    assert corrupt.read_bytes() == b"not an ephemeris"


@pytest.mark.parametrize("sub", ["src", "src/astral_autopsy", "data/sample", "web", "web/data", ".kiro"])
def test_refuses_cache_inside_repo_dirs(sub: str, no_download) -> None:
    with pytest.raises(ValueError, match="inside the repository"):
        se.resolve_cache_dir(REPO / sub)
    with pytest.raises(ValueError, match="inside the repository"):
        se.load_ephemeris(REPO / sub)


def test_download_sends_no_credentials(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen = []

    class FakeResponse:
        def __init__(self) -> None:
            self.sent = False

        def read(self, n: int = -1) -> bytes:
            if self.sent:
                return b""
            self.sent = True
            return b"payload"

        def __enter__(self):
            return self

        def __exit__(self, *exc) -> None:
            return None

    def fake_urlopen(request, timeout=None):
        seen.append((request, timeout))
        return FakeResponse()

    monkeypatch.setattr(se.urllib.request, "urlopen", fake_urlopen)
    dest = tmp_path / "x.part"
    se._download(se.DE421_URL, dest)
    assert dest.read_bytes() == b"payload"
    (request, timeout), = seen
    assert request.full_url == "https://ssd.jpl.nasa.gov/ftp/eph/planets/bsp/de421.bsp"
    assert request.get_method() == "GET" and request.data is None
    assert not request.has_header("Authorization") and request.headers == {}
    assert request.unredirected_hdrs == {}
    assert timeout == se.DOWNLOAD_TIMEOUT_S


def test_logs_info_and_prints_nothing(
    tmp_path: Path, real_bsp: Path, monkeypatch: pytest.MonkeyPatch, caplog, capsys
) -> None:
    monkeypatch.setattr(se, "_download", lambda url, dest: shutil.copyfile(real_bsp, dest))
    with caplog.at_level(logging.INFO, logger=se.__name__):
        se.load_ephemeris(tmp_path).close()
    messages = [r.getMessage() for r in caplog.records if r.levelno == logging.INFO]
    assert any(m.startswith("downloading") for m in messages)
    assert any(m.startswith("downloaded") for m in messages)
    out = capsys.readouterr()
    assert out.out == "" and out.err == ""


def test_gitignore_excludes_bsp_not_kiro() -> None:
    lines = [ln.strip() for ln in (REPO / ".gitignore").read_text().splitlines()]
    active = [ln for ln in lines if ln and not ln.startswith("#")]
    assert "*.bsp" in active
    assert not [ln for ln in active if ".kiro" in ln]


def test_sky_does_not_import_sky_ephemeris() -> None:
    tree = ast.parse((REPO / "src" / "astral_autopsy" / "sky.py").read_text())
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            assert not [a.name for a in node.names if "sky_ephemeris" in a.name]
        elif isinstance(node, ast.ImportFrom):
            assert "sky_ephemeris" not in (node.module or "")
            assert not [a.name for a in node.names if a.name == "sky_ephemeris"]


def test_only_jpl_url_in_module() -> None:
    src = (REPO / "src" / "astral_autopsy" / "sky_ephemeris.py").read_text()
    urls = {tok for tok in src.replace('"', " ").split() if tok.startswith("http")}
    assert urls == {se.DE421_URL}
    lowered = src.lower()
    for bad in ("api_key", "apikey", "token", "authorization", "password", "binance"):
        assert bad not in lowered
