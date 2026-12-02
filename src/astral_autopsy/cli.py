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
    machine_verdicts: tuple = ()
    machine_source = None
    if args.machine is not None:
        mpath = Path(args.machine)
        try:
            mraw = mpath.read_bytes()
            machine_verdicts = report.machine_dev_verdicts(json.loads(mraw.decode("utf-8")))
        except (OSError, ValueError, KeyError, TypeError) as exc:
            _log.error("machine-dev results %s could not be used: %s", mpath, exc)
            return 8
        machine_source = {"path": _repo_relative(mpath), "sha256": hashlib.sha256(mraw).hexdigest()}
    inputs = report.DevInputs(
        ohlcv=ohlcv, funding=funding, positions=positions, rules_path=rel,
        rules_sha256=hashlib.sha256(raw).hexdigest(), machine_verdicts=machine_verdicts,
        machine_source=machine_source,
    )
    try:
        rep = report.build_dev_report(inputs)
    except ValueError as exc:
        if args.machine is None:
            raise
        _log.error("machine-dev results %s do not fit this report: %s", args.machine, exc)
        return 8
    d = rep.to_dict()
    if args.reference is not None:
        try:
            ref = json.loads(Path(args.reference).read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            _log.error("reference report %s could not be read: %s", args.reference, exc)
            return 10
        problems = report.compare_with_reference(d, ref)
        for p in problems:
            _log.error("reference check: %s", p)
        if problems:
            _log.error("the new report disagrees with %s; nothing was written", args.reference)
            return 10
        _log.info("reference check passed against %s (Astrologer verdicts identical; no Holm p rose)",
                  args.reference)
    text = json.dumps(d, sort_keys=True, indent=2, allow_nan=False) + "\n"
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
    p.add_argument("--machine", default=None,
                   help="machine-dev results JSON; its two futures 1x Tests complete the m = 12 Holm family "
                        "(default: none, the Machine enters with p = 1)")
    p.add_argument("--reference", default=None,
                   help="earlier dev report JSON; write nothing unless every Astrologer verdict is identical "
                        "and no Holm-adjusted p rose")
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


# ---------------------------------------------------------------------------- machine-dev

MACHINE_DEV_LABEL = (
    "Development period 2020-01-01..2023-12-31 only; the test period is sealed and was not read. The Machine's "
    "four Tests are Verdicts before the Holm family is applied (its two futures keys join the m = 12 family in "
    "the dev report). The Book, its Chance Books, the strong-cell comparison and the timeline are in-sample, "
    "descriptive and untested. The prophecy test is a separate pre-registered family, one test per asset."
)


def machine_dev_payload(
    *,
    ohlcv: dict,
    funding: dict,
    X,
    longitudes,
    n_null: int | None = None,
    n_strong: int | None = None,
    n_prophecy: int | None = None,
    timer: "_StageTimer | None" = None,
) -> dict:
    """Orchestrate the Machine, the Book and the prophecy on development-period frames (no I/O).

    ``n_null``, ``n_strong`` and ``n_prophecy`` default to the pre-registered N = 1000; the CLI never
    passes them. Every frame must cover exactly the Development Days.
    """
    import contextlib

    import numpy as np
    import pandas as pd

    from astral_autopsy import book, engine, machine, report
    from astral_autopsy.engine import EngineConfig

    n_null = report.N_NULL if n_null is None else n_null
    n_strong = book.N_STRONG_NULL if n_strong is None else n_strong
    n_prophecy = report.N_NULL if n_prophecy is None else n_prophecy
    stage = timer if timer is not None else (lambda name: contextlib.nullcontext())
    days = report.dev_days()
    report._check_dev_index("X", X.index)
    report._check_dev_index("longitudes", longitudes.index)
    cells = book.sky_cells(longitudes)
    out: dict = {"machine": {}, "book": {}, "prophecy": {}}
    for a in ohlcv:
        report._check_dev_index(f"ohlcv {a}", ohlcv[a].index)
        report._check_dev_index(f"funding {a}", funding[a].index)
        y = machine.labels(ohlcv[a])
        with stage(f"{a} walk-forward"):
            wf = machine.walk_forward(X, y)
        sig = machine.to_signal(wf, days)
        verdicts = {}
        for mode in ("futures", "spot"):
            cfg = EngineConfig(mode=mode, leverage=1)
            with stage(f"{a} {mode} null"):
                v = report.evaluate_rule(
                    oracle="machine", rule_id=machine.MACHINE_RULE_ID, asset=a, positions=sig, ohlcv=ohlcv[a],
                    funding=funding[a], cfg=cfg, period="dev", null_fn=report.label_shuffle_null(
                        X, y, real_codes=np.asarray(wf.codes)), n_null=n_null,
                    buy_and_hold=report.buy_and_hold(ohlcv[a], funding[a], cfg),
                )
            d = v.to_dict()
            d["family_member"] = v.test_key in report.DEFAULT_FAMILY
            d["holm_applied"] = False
            verdicts[mode] = d
        ins = machine.in_sample(X, y)
        cfg_f = EngineConfig(mode="futures", leverage=1)
        res = engine.run(ohlcv[a], ins.signal.to_positions_frame(), funding[a], cfg_f)
        ins_d = ins.to_dict()
        ins_d["metrics"] = report.run_metrics(res, np.asarray(ins.codes))
        out["machine"][a] = {"walk_forward": wf.to_dict(), "verdicts": verdicts, "in_sample": ins_d}
        opens = ohlcv[a]["open"]
        with stage(f"{a} book"):
            trio = book.book_trio(cells, opens, asset=a)
            real = trio.books[trio.real_slot]
            strong = book.strong_cell_comparison(cells, opens, asset=a, n=n_strong)
        out["book"][a] = {
            "trio": trio.to_dict(),
            "doctrine": book.doctrine(real, [r.text for r in ins.tree.rules]),
            "doctrine_tree_model_id": ins.tree.model_id,
            "strong_cells": strong.to_dict(),
            "timeline": book.doctrine_timeline(wf.trees),
        }
        with stage(f"{a} prophecy"):
            out["prophecy"][a] = book.prophecy_test(cells, ohlcv[a], funding[a], asset=a,
                                                    n_null=n_prophecy).to_dict()
    out["meta"] = {
        "disclaimer": report.DISCLAIMER,
        "label": MACHINE_DEV_LABEL,
        "period": {"name": "dev", "start_utc": "2020-01-01T00:00:00Z", "end_utc_exclusive": "2024-01-01T00:00:00Z"},
        "n_null": int(n_null), "n_strong": int(n_strong), "n_prophecy": int(n_prophecy),
        "preregistration": "docs/preregistration-2026-12-02-machine.md",
        "constants": {
            "SILENT_MIN_DAYS": book.SILENT_MIN_DAYS, "STRONG_ABS_T": book.STRONG_ABS_T,
            "MIN_SHIFT_DAYS": book.MIN_SHIFT_DAYS, "MAX_SHIFT_CORRELATION": report.MAX_SHIFT_CORRELATION,
            "PROPHECY_ALPHA": "1/20", "REPORT_BASE_SEED": report.REPORT_BASE_SEED,
            "MACHINE_TREE_SEED": machine.MACHINE_TREE_SEED,
        },
        "seed_keys": {a: list(book.book_keys(a)) for a in ohlcv},
        "family": {"keys": list(report.DEFAULT_FAMILY), "m": len(report.DEFAULT_FAMILY)},
        "versions": {"numpy": np.__version__, "pandas": pd.__version__, "sklearn": machine.SKLEARN_VERSION},
    }
    return out


def _cmd_machine_dev(args: argparse.Namespace) -> int:
    """The Machine, the Book and the prophecy on the Development period (loads only [DEV_START, DEV_END))."""
    import json
    from datetime import date, timedelta

    from astral_autopsy import machine, market, report, sky, sky_ephemeris

    if _log.getEffectiveLevel() > logging.INFO:
        _log.setLevel(logging.INFO)
    try:
        stamp = date.fromisoformat(args.date).isoformat()
    except ValueError:
        _log.error("--date %r must be an ISO date YYYY-MM-DD", args.date)
        return 2
    try:
        target = _check_out_path(Path(args.out_dir) / f"machine-dev-{stamp}.json")
    except ValueError as exc:
        _log.error("%s", exc)
        return 2
    t0, t1 = market.DEV_START, market.DEV_END
    ohlcv, funding = {}, {}
    try:
        for sym in market.SYMBOLS:
            _log.info("loading %s development candles and funding", sym)
            ohlcv[sym] = market.load_ohlcv(sym, t0, t1, data_root=args.data_root)
            funding[sym] = market.daily_funding(market.load_funding(sym, t0, t1, data_root=args.data_root), t0, t1)
    except Exception as exc:  # any loader failure: no partial output
        _log.error("market data could not be loaded: %s", exc)
        return 3
    timer = _StageTimer()
    with timer("sky"):
        eph = sky_ephemeris.load_ephemeris()
        days = report.dev_days()
        margin = timedelta(days=machine.ECLIPSE_MARGIN_DAYS)
        first_tau = days[0].to_pydatetime() + timedelta(days=1)
        last_tau = days[-1].to_pydatetime() + timedelta(days=1)
        events = sky.detect(eph, first_tau - margin, last_tau + margin)
        X = machine.sky_features(eph, days, events)
        lons = machine.decision_longitudes(eph, days)
    payload = machine_dev_payload(ohlcv=ohlcv, funding=funding, X=X, longitudes=lons, timer=timer)
    payload["meta"]["stage_seconds"] = {name: round(s, 1) for name, s in timer.stages}
    _write_atomic(target, json.dumps(payload, sort_keys=True, indent=1, allow_nan=False) + "\n")
    _log.info("wrote %s in %.1f s", target, timer.total())
    return 0


def _add_machine_dev(subparsers: argparse._SubParsersAction) -> None:
    p = subparsers.add_parser(
        "machine-dev",
        help="the Machine, the Book of the Machine and the prophecy test on 2020-2023; never touches the test period",
    )
    p.add_argument("--date", required=True, help="run date YYYY-MM-DD for the file name (never read from the clock)")
    p.add_argument("--out-dir", default="results", help="directory of machine-dev-<date>.json (default: results)")
    p.add_argument("--data-root", default=None, help="market data root (default: the market module's resolution)")
    p.set_defaults(func=_cmd_machine_dev)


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
    _add_machine_dev(subparsers)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.WARNING)
    return int(args.func(args))
