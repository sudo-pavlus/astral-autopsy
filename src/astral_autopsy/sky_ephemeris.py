"""Load and cache the JPL ``de421.bsp`` ephemeris. The only ephemeris I/O in the project.

Entertainment and educational project. Not financial advice. Paper trading only: this module talks to
one public NASA JPL URL, sends no credentials, and has nothing to do with any exchange.

Design: ``.kiro/specs/sky-events/design.md`` ("sky_ephemeris design").
"""

from __future__ import annotations

import logging
import os
import shutil
import tempfile
import urllib.request
from pathlib import Path

from skyfield.api import load_file
from skyfield.jpllib import SpiceKernel

DE421_URL = "https://ssd.jpl.nasa.gov/ftp/eph/planets/bsp/de421.bsp"
DE421_FILENAME = "de421.bsp"
EXPECTED_SIZE_BYTES = 16_788_480  # measured on the real file (tasks.md 1.6)
SIZE_TOLERANCE = 0.05
CACHE_ENV_VAR = "ASTRAL_AUTOPSY_CACHE"
DOWNLOAD_TIMEOUT_S = 60

# NAIF ids that detect() needs: barycenters 1-10 (mercury..pluto systems, sun), mercury, venus,
# moon and earth bodies.
REQUIRED_TARGETS = frozenset({1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 199, 299, 301, 399})

_REPO_ROOT = Path(__file__).resolve().parents[2]
_FORBIDDEN_DIRS = ("src", "data/sample", "web", ".kiro")

log = logging.getLogger(__name__)


class EphemerisError(RuntimeError):
    """Download or integrity check failed. The message names the URL and the cache path."""


def resolve_cache_dir(cache_dir: Path | None = None) -> Path:
    """Cache directory: ``cache_dir`` > ``$ASTRAL_AUTOPSY_CACHE`` > ``~/.cache/astral_autopsy``.

    Raises ``ValueError`` if it resolves inside the repository's src/, data/sample/, web/ or .kiro/.
    """
    if cache_dir is not None:
        path = Path(cache_dir)
    elif os.environ.get(CACHE_ENV_VAR):
        path = Path(os.environ[CACHE_ENV_VAR])
    else:
        path = Path.home() / ".cache" / "astral_autopsy"
    path = path.expanduser().resolve()
    for sub in _FORBIDDEN_DIRS:
        forbidden = (_REPO_ROOT / sub).resolve()
        if path == forbidden or forbidden in path.parents:
            raise ValueError(
                f"refusing ephemeris cache {path}: it lies inside the repository directory {forbidden}"
            )
    return path


def _download(url: str, dest: Path) -> None:
    """Stream ``url`` into ``dest``. Plain GET, no credentials, no custom headers."""
    request = urllib.request.Request(url)
    with urllib.request.urlopen(request, timeout=DOWNLOAD_TIMEOUT_S) as response, open(dest, "wb") as out:
        shutil.copyfileobj(response, out)


def _verify(path: Path) -> None:
    """Size within SIZE_TOLERANCE of EXPECTED_SIZE_BYTES, loads as SPK, has the required segments."""
    size = path.stat().st_size
    if abs(size - EXPECTED_SIZE_BYTES) > SIZE_TOLERANCE * EXPECTED_SIZE_BYTES:
        raise ValueError(f"size {size} bytes is not within 5% of {EXPECTED_SIZE_BYTES}")
    try:
        kernel = SpiceKernel(str(path))  # load_file() dispatches on the extension; .part is not .bsp
    except Exception as exc:  # jplephem raises various errors for non-SPK files
        raise ValueError(f"not a valid SPK kernel ({type(exc).__name__}: {exc})") from None
    try:
        targets = {int(s.target) for s in kernel.spk.segments}
    finally:
        kernel.close()
    missing = REQUIRED_TARGETS - targets
    if missing:
        raise ValueError(f"kernel lacks segments for NAIF ids {sorted(missing)}")


def load_ephemeris(cache_dir: Path | None = None) -> SpiceKernel:
    """Return the loaded ``de421.bsp``, downloading it once into the cache if it is missing."""
    cache = resolve_cache_dir(cache_dir)
    final = cache / DE421_FILENAME
    if final.exists():
        try:
            _verify(final)
        except (OSError, ValueError) as exc:
            raise EphemerisError(
                f"cached ephemeris {final} failed the integrity check: {exc}. It was not replaced; "
                f"delete it to download again from {DE421_URL}"
            ) from None
        return load_file(str(final))

    cache.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=cache, prefix="de421.", suffix=".part")
    os.close(fd)
    tmp = Path(tmp_name)
    try:
        log.info("downloading %s to %s", DE421_URL, final)
        try:
            _download(DE421_URL, tmp)
            _verify(tmp)
        except Exception as exc:
            raise EphemerisError(
                f"could not fetch a valid ephemeris from {DE421_URL} into {final}: {exc}"
            ) from exc
        os.replace(tmp, final)
        log.info("downloaded %s (%d bytes)", final, final.stat().st_size)
    finally:
        if tmp.exists():
            tmp.unlink()
    return load_file(str(final))
