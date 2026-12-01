import socket

import pytest


def test_package_imports() -> None:
    import astral_autopsy

    assert astral_autopsy.__version__ == "0.1.0"
    assert "Not financial advice" in (astral_autopsy.__doc__ or "")


def test_network_is_blocked() -> None:
    with pytest.raises(RuntimeError, match="network disabled"):
        socket.create_connection(("127.0.0.1", 9))
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        with pytest.raises(RuntimeError, match="network disabled"):
            s.connect(("127.0.0.1", 9))
    finally:
        s.close()


def test_ephemeris_fixture_loads(ephemeris) -> None:
    assert ephemeris["moon"] is not None
    assert ephemeris["earth"] is not None
