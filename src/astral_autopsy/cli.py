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


# ---------------------------------------------------------------------------- build


class _StageTimer:
    """Logs the duration of each export stage at INFO level (Req 1.8, 17.3). Timing only; no data."""

    def __init__(self) -> None:
        import time

        self._clock = time.perf_counter
        self._start = self._clock()
        self.stages: list[tuple[str, float]] = []

    def __call__(self, name: str) -> "_StageTimer":
        self._name = name
        return self

    def __enter__(self) -> None:
        self._t = self._clock()

    def __exit__(self, *exc: object) -> None:
        dt = self._clock() - self._t
        self.stages.append((self._name, dt))
        _log.info("stage %-16s %7.1f s", self._name, dt)

    def total(self) -> float:
        return self._clock() - self._start


def _cmd_build(args: argparse.Namespace) -> int:
    """Write web/data/ from the development-period results (export spec, Req 1). Never lifts the Seal."""
    from astral_autopsy import export, report

    if _log.getEffectiveLevel() > logging.INFO:
        _log.setLevel(logging.INFO)
    if report.DEFAULT_FAMILY_PENDING_OWNER:
        _log.error("the Holm family is pending owner confirmation; the export writes nothing")
        return 5
    out = Path(args.out)
    timer = _StageTimer()
    try:
        if args.check:
            export.check_out_dir(out)
        else:
            export.preflight_out(out)
        inputs = export.collect_inputs(export.DEFAULT_BUILD_CONFIG, data_root=args.data_root, timer=timer)
        with timer("reference gate"):
            problems = export.reference_gate(inputs)
        if problems:
            for p in problems:
                _log.error("reference gate: %s", p.detail)
            _log.error("the Dev report differs from %s; nothing was written", export.DEFAULT_BUILD_CONFIG.reference_report)
            return 6
        with timer("build files"):
            files = export.build_files(inputs)
        with timer("validate"):
            problems = export.validate(files, inputs)
        for path, raw, gz, braw, bgz in export.measure(files):
            _log.info("size %-58s raw %8d / %8s B  gzip %7d / %7s B", path, raw, braw, gz, bgz)
        if problems:
            for p in problems:
                _log.error("%s %s: %s", p.kind, p.path, p.detail)
            _log.error("%d problem(s); nothing was written", len(problems))
            return 7
        if args.check:
            with timer("check"):
                diff = export.check(files, out)
            for p in diff:
                _log.error("check %s: %s", p.path, p.detail)
            _log.info("total %.1f s", timer.total())
            return 9 if diff else 0
        with timer("publish"):
            export.publish(files, out)
    except export.ExportError as exc:
        _log.error("%s", exc)
        return exc.code
    _log.info("wrote %d files to %s in %.1f s", len(files), out, timer.total())
    return 0


def _add_build(subparsers: argparse._SubParsersAction) -> None:
    p = subparsers.add_parser(
        "build",
        help="export the development-period results as the site's static JSON (web/data/); test period sealed",
    )
    p.add_argument("--out", required=True, help="data directory to write (normally web/data)")
    p.add_argument("--data-root", default=None, help="market data root (default: the market module's resolution)")
    p.add_argument("--check", action="store_true", help="build in memory and compare with --out byte for byte")
    p.set_defaults(func=_cmd_build)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m astral_autopsy",
        description="Astral Autopsy lab. Entertainment and education only; not financial advice.",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="log at DEBUG level")
    subparsers = parser.add_subparsers(dest="command", required=True)
    _add_sample(subparsers)
    _add_dev_report(subparsers)
    _add_build(subparsers)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.WARNING)
    return int(args.func(args))
