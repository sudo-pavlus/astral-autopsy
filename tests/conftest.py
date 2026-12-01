"""Shared test fixtures: pre-provisioned ephemeris, network block, Hypothesis profiles.

Tests never download anything. Ephemeris tests skip with an explicit reason when de421.bsp is absent.
"""

from __future__ import annotations

import os
import socket
from pathlib import Path

import pytest
from hypothesis import settings

settings.register_profile("default", derandomize=True)
settings.register_profile("explore", derandomize=False)
settings.load_profile(os.environ.get("HYPOTHESIS_PROFILE", "default"))


@pytest.fixture(scope="session")
def ephemeris_path() -> Path:
    env = os.environ.get("ASTRAL_AUTOPSY_CACHE")
    base = Path(env) if env else Path.home() / ".cache" / "astral_autopsy"
    return base / "de421.bsp"


@pytest.fixture(scope="session")
def ephemeris(ephemeris_path: Path):
    from skyfield.api import load_file

    if not ephemeris_path.is_file():
        pytest.skip(
            f"de421.bsp not found at {ephemeris_path}; ephemeris tests need a pre-provisioned file "
            "(set ASTRAL_AUTOPSY_CACHE or place it in ~/.cache/astral_autopsy/). Tests never download it."
        )
    return load_file(str(ephemeris_path))


def _network_disabled(*args, **kwargs):
    raise RuntimeError("network disabled in tests")


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Mark every test that needs the real ephemeris, and every integration test, as ``slow``.

    The on-save hook runs ``pytest -q -m "not slow"``; the full ``pytest -q`` still runs everything.
    Tests that do not use the fixture but are slow for other reasons carry an explicit
    ``@pytest.mark.slow`` in their module.
    """
    slow = pytest.mark.slow
    for item in items:
        if "ephemeris" in getattr(item, "fixturenames", ()) or item.get_closest_marker("integration"):
            item.add_marker(slow)


@pytest.fixture(autouse=True)
def _block_network(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(socket.socket, "connect", _network_disabled)
    monkeypatch.setattr(socket, "create_connection", _network_disabled)
