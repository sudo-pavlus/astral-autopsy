"""Command line entry point: ``python -m astral_autopsy <command> ...``.

Entertainment and educational project. Not financial advice. Paper trading only.

The CLI only orchestrates. Each subcommand registers itself through a ``_add_<name>`` function
that adds a subparser and sets ``func``; other modules' commands (``run``, ``build``) are added the
same way.
"""

from __future__ import annotations

import argparse
import logging
from collections.abc import Sequence
from pathlib import Path


def _cmd_sample(args: argparse.Namespace) -> int:
    from astral_autopsy.market import regenerate_sample

    written = regenerate_sample(Path(args.cache), Path(args.out))
    print(f"wrote {len(written)} files under {args.out}")
    return 0


def _add_sample(subparsers: argparse._SubParsersAction) -> None:
    p = subparsers.add_parser(
        "sample",
        help="regenerate the committed sample slice (development months only) from the cache zips",
    )
    p.add_argument("--cache", default="data/cache", help="cache root with raw/ and funding/ (default: data/cache)")
    p.add_argument("--out", default="data/sample", help="sample root to write (default: data/sample)")
    p.set_defaults(func=_cmd_sample)


# ---------------------------------------------------------------------------- dev-report

_REPO_ROOT = Path(__file__).resolve().parents[2]
_FORBIDDEN_OUT_DIRS = (Path("data") / "sample", Path(".kiro"))
_DEFAULT_RULES = "rules/astrologer.yaml"
_log = logging.getLogger("astral_autopsy.cli")


def _inside(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _check_out_path(out: Path) -> Path:
    target = out.resolve()
    for rel in _FORBIDDEN_OUT_DIRS:
        for base in {_REPO_ROOT, Path.cwd().resolve()}:
            if _inside(target, (base / rel).resolve()):
                raise ValueError(f"--out {out} lies inside {rel}/, which dev-report must never write to")
    return target


def _repo_relative(path: Path) -> str:
    p = path.resolve()
    return p.relative_to(_REPO_ROOT).as_posix() if _inside(p, _REPO_ROOT) else p.name


def _write_atomic(target: Path, text: str) -> None:
    import os
    import tempfile

    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=target.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.replace(tmp, target)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _cmd_dev_report(args: argparse.Namespace) -> int:
    """Development-period report (Req 13). Loads only [DEV_START, DEV_END); never lifts the Seal."""
    import hashlib
    import json

    from astral_autopsy import market, report, rules, sky_ephemeris

    if _log.getEffectiveLevel() > logging.INFO:
        _log.setLevel(logging.INFO)
    if report.DEFAULT_FAMILY_PENDING_OWNER:
        _log.error(
            "the Holm family is pending owner confirmation (report.DEFAULT_FAMILY_PENDING_OWNER is True); "
            "dev-report computes no result until it is confirmed in a separate, committed change"
        )
        return 5
    try:
        target = _check_out_path(Path(args.out))
    except ValueError as exc:
        _log.error("%s", exc)
        return 2
    t0, t1 = market.DEV_START, market.DEV_END

    ohlcv, funding = {}, {}
    try:
        for sym in market.SYMBOLS:
            _log.info("loading %s development candles and funding", sym)
            ohlcv[sym] = market.load_ohlcv(sym, t0, t1, data_root=args.data_root)
            funding[sym] = market.daily_funding(
                market.load_funding(sym, t0, t1, data_root=args.data_root), t0, t1
            )
    except Exception as exc:  # any loader failure: no partial output (Req 13.7)
        _log.error("market data could not be loaded: %s", exc)
        return 3

    rules_path = Path(args.rules)
    try:
        raw = rules_path.read_bytes()
    except OSError as exc:
        _log.error("rules file %s could not be read: %s", rules_path, exc)
        return 4
    rel = _repo_relative(rules_path)
    rule_set = rules.parse_rule_file(raw.decode("utf-8"), source=rel)

    _log.info("loading the ephemeris and detecting sky events")
    eph = sky_ephemeris.load_ephemeris()
    days = report.dev_days()
    ctx = rules.build_sky_context(eph, days, rule_set.rules)
    positions = {}
    for rule in rule_set.rules:
        sig = rules.positions(rule, days, ctx)
        for sym in market.SYMBOLS:
            positions[(rule.id, sym)] = sig.to_positions_frame()

    _log.info("building the development report (%d rules x %d assets x 2 modes)", len(rule_set.rules), len(market.SYMBOLS))
    inputs = report.DevInputs(
        ohlcv=ohlcv, funding=funding, positions=positions, rules_path=rel,
        rules_sha256=hashlib.sha256(raw).hexdigest(),
    )
    rep = report.build_dev_report(inputs)
    text = json.dumps(rep.to_dict(), sort_keys=True, indent=2, allow_nan=False) + "\n"
    _write_atomic(target, text)
    _log.info("wrote %s", target)
    return 0


def _add_dev_report(subparsers: argparse._SubParsersAction) -> None:
    p = subparsers.add_parser(
        "dev-report",
        help="development-period (2020-2023) report of the pre-registered rules; never touches the test period",
    )
    p.add_argument("--out", required=True, help="output JSON file (not inside data/sample/ or .kiro/)")
    p.add_argument("--data-root", default=None, help="market data root (default: the market module's resolution)")
    p.add_argument("--rules", default=_DEFAULT_RULES, help=f"pre-registered rule file (default: {_DEFAULT_RULES})")
    p.set_defaults(func=_cmd_dev_report)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m astral_autopsy",
        description="Astral Autopsy lab. Entertainment and education only; not financial advice.",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="log at DEBUG level")
    subparsers = parser.add_subparsers(dest="command", required=True)
    _add_sample(subparsers)
    _add_dev_report(subparsers)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.WARNING)
    return int(args.func(args))
