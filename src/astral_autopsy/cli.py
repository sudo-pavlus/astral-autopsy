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
        menu_in = export.load_menu()
        if menu_in is not None and not problems:
            with timer("menu"):
                files = export.with_menu(files, inputs, menu_in)
                problems = export.menu_problems(files)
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


# ---------------------------------------------------------------------------- live-update (the Vigil)

_VIGIL_ROOT = _REPO_ROOT  # every live-update path is resolved against this root (tests point it at a tmp tree)
# The network transport for ``vigil.fetch`` and the ephemeris download. None: the default
# ``vigil_store.UrllibTransport()`` (the Vigil's only network code); tests patch in a fake.
_LIVE_TRANSPORT = None
_LIVE_OUT = Path("web") / "data" / "live"
_LIVE_CACHE_FORBIDDEN = (Path("web"), Path(".kiro"), Path("data") / "sample")


def _live_stop(code: int, msg: str) -> int:
    import sys

    print(f"live-update: {msg}", file=sys.stderr)
    return code


def _live_path(p: str) -> Path:
    path = Path(p)
    return (path if path.is_absolute() else _VIGIL_ROOT / path).resolve()


def _cmd_live_update(args: argparse.Namespace) -> int:
    """The Vigil's daily step (vigil spec, Req 12). Gate order: paths, config, astrologer sha256, Final
    evaluation record, transport, versions, Ledger chain and published tip, then the Pre-live loader.

    Nothing under the cache, ``data/cache/`` or the output directory is touched before the Final
    evaluation gate has passed, and nothing is written on a non-zero exit.
    """
    import hashlib

    from astral_autopsy import vigil, vigil_store

    root = _VIGIL_ROOT.resolve()
    out, cache, prereg = _live_path(args.out), _live_path(args.cache), _live_path(args.prereg)
    if not _inside(out, (root / _LIVE_OUT).resolve()):
        return _live_stop(4, f"--out {args.out} must lie inside {_LIVE_OUT.as_posix()}/")
    for rel in _LIVE_CACHE_FORBIDDEN:
        if _inside(cache, (root / rel).resolve()):
            return _live_stop(4, f"--cache {args.cache} must not lie inside {rel.as_posix()}/")
    try:
        prereg_bytes = prereg.read_bytes()
        cfg = vigil.parse_config(prereg_bytes.decode("utf-8"))
    except OSError as exc:
        return _live_stop(4, f"pre-registration file {args.prereg} cannot be read: {exc}")
    except (UnicodeDecodeError, vigil.VigilConfigError) as exc:
        return _live_stop(4, str(exc))
    try:
        vigil.check_astrologer_sha(cfg, _live_path(cfg.astrologer_path).read_bytes())
    except OSError as exc:
        return _live_stop(4, f"{cfg.astrologer_path} cannot be read: {exc}")
    except vigil.VigilConfigError as exc:
        return _live_stop(4, str(exc))
    record = _live_path(cfg.final_evaluation_path)
    if not record.is_file():
        return _live_stop(4, f"final evaluation record {cfg.final_evaluation_path} is missing; the Vigil starts only "
                             "after the final evaluation. Nothing was read and nothing was written.")
    if hashlib.sha256(record.read_bytes()).hexdigest() != cfg.final_evaluation_sha256:
        return _live_stop(4, f"final evaluation record {cfg.final_evaluation_path} does not have the sha256 "
                             "written in the pre-registration file. Nothing was read and nothing was written.")
    try:
        vigil.check_versions(cfg)
    except vigil.VigilConfigError as exc:
        return _live_stop(4, str(exc))
    expected = {"goes_live_on": cfg.goes_live_on.isoformat(), "astrologer_sha256": cfg.astrologer_sha256,
                "final_evaluation_sha256": cfg.final_evaluation_sha256}
    ledgers: dict[str, list] = {}
    try:
        index = out / "index.json"
        try:
            published = vigil.published_tips(index.read_bytes() if index.is_file() else None)
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise vigil_store.LedgerError(f"published index.json cannot be read ({exc})") from None
        for asset in cfg.assets:
            path = out / vigil.LEDGER_DIR / f"{asset}.jsonl"
            entries = vigil_store.parse_ledger(path.read_bytes(), asset=asset) if path.is_file() else []
            vigil_store.verify_chain(entries, prereg_bytes, asset=asset, expected_genesis=expected)
            tip, count = published.get(asset, (None, None))
            vigil_store.verify_tip(entries, asset=asset, tip=tip, count=count)
            if entries:
                vigil.check_versions(cfg, entries[0])
            ledgers[asset] = entries
    except vigil_store.LedgerError as exc:
        return _live_stop(3, str(exc))
    except vigil.VigilConfigError as exc:
        return _live_stop(4, str(exc))
    # The Pre-live sources include the sealed test period: they are read only here, after every gate.
    fetcher = None
    transport = _LIVE_TRANSPORT if _LIVE_TRANSPORT is not None else vigil_store.UrllibTransport()
    if not args.offline:
        def fetcher(url: str):  # noqa: ANN202
            return vigil.fetch(url, transport)
    upstream = vigil_store.UpstreamCache(cache, fetcher)
    try:
        pre = vigil_store.load_prelive_sources(cfg.goes_live_on, record_path=record,
                                               record_sha256=cfg.final_evaluation_sha256, cache=upstream,
                                               data_root=args.data_root, assets=cfg.assets)
    except vigil_store.PreliveGateError as exc:
        return _live_stop(4, f"{exc}. Nothing was written.")
    except vigil_store.PreliveMissing as exc:
        return _live_stop(2, f"{exc}. Nothing was written.")
    except (OSError, ValueError, vigil.VigilDataError, vigil_store.market.MarketDataError) as exc:
        return _live_stop(2, f"pre-live sources cannot be loaded: {exc}. Nothing was written.")
    try:
        eph, de421_sha = _live_ephemeris(None if args.offline else transport)
    except (OSError, ValueError, vigil_store.TransportError, RuntimeError) as exc:
        return _live_stop(4, f"ephemeris: {exc}. Nothing was written.")
    from astral_autopsy import report, rules

    rule_set = rules.parse_rule_file(_live_path(cfg.astrologer_path).read_bytes().decode("utf-8"),
                                     source=cfg.astrologer_path)
    rule_sky = vigil.RuleSky(eph, rule_set)
    features = vigil.SkyFeatures(eph)
    versions = vigil.runtime_versions()
    genesis = {a: vigil.genesis_body(cfg, a, prereg_bytes, versions=versions, de421_sha256=de421_sha,
                                     prelive_files=pre.files[a]) for a in cfg.assets}
    try:
        for a in cfg.assets:
            vigil.check_genesis_inputs(ledgers[a], genesis[a], asset=a)
    except vigil_store.LedgerError as exc:
        return _live_stop(3, str(exc))
    mi = {a: vigil.MachineInputs(prelive=pre.ohlc[a], features=features) for a in cfg.assets}
    dev_share = vigil.active_share(rule_sky, report.dev_days())
    return live_update_core(cfg, prereg_bytes, ledgers, upstream, rule_sky, mi, genesis, dev_share=dev_share,
                            sky_snapshot=vigil.SkySnapshot(eph), out=out, prereg_path=args.prereg)


def _live_ephemeris(transport):  # noqa: ANN001, ANN202
    """The loaded de421 and its sha256. With a transport, a missing file is downloaded through it (the
    Vigil's one network path); without one (``--offline``), it must already be in the sky cache."""
    from astral_autopsy import sky_ephemeris, vigil_store

    cache_dir = sky_ephemeris.resolve_cache_dir()
    path = cache_dir / sky_ephemeris.DE421_FILENAME
    if not path.is_file():
        if transport is None:
            raise ValueError(f"{path} is missing and --offline opens no connection")
        cache_dir.mkdir(parents=True, exist_ok=True)
        vigil_store.ensure_ephemeris(cache_dir, transport)
    eph = sky_ephemeris.load_ephemeris(cache_dir)
    return eph, vigil_store.file_sha256(path)


def live_update_core(cfg, prereg_bytes: bytes, ledgers: dict, upstream, rule_positions, machine_inputs,
                     genesis_bodies: dict, *, dev_share, sky_snapshot, out: Path,
                     prereg_path: str = "rules/vigil.yaml") -> int:
    """Steps after the gates: replay check, run, exports, one atomic write, one summary line per asset."""
    import sys

    from astral_autopsy import vigil, vigil_store

    try:
        runs, files = vigil.update(cfg, prereg_bytes, ledgers, upstream, rule_positions, machine_inputs,
                                   genesis_bodies, dev_share=dev_share, sky_snapshot=sky_snapshot,
                                   prereg_path=prereg_path)
    except vigil_store.LedgerError as exc:
        return _live_stop(3, str(exc))
    except vigil.VigilDataError as exc:
        return _live_stop(2, f"{exc}. Nothing was written.")
    vigil_store.write_files_atomic({out / k: v for k, v in files.items()})
    for run in runs.values():
        for line in run.log:
            print(f"live-update: {run.asset}: {line}", file=sys.stderr)
        print(f"live-update: {vigil.summary_line(run)}", file=sys.stderr)
    return 0


def _add_live_update(subparsers: argparse._SubParsersAction) -> None:
    p = subparsers.add_parser(
        "live-update",
        help="the Vigil's daily step: append new public daily files to the hash-chained Ledger (paper trading only)",
    )
    p.add_argument("--prereg", default="rules/vigil.yaml", help="pre-registration file (default: rules/vigil.yaml)")
    p.add_argument("--out", default="web/data/live", help="live export directory (default: web/data/live)")
    p.add_argument("--cache", default="data/live-cache", help="download cache, gitignored (default: data/live-cache)")
    p.add_argument("--offline", action="store_true", help="use only files already in the cache; open no connection")
    p.add_argument("--data-root", default=None,
                   help="market data root with the Lab-range monthly kline files (default: the market module's "
                        "resolution); read only after the final-evaluation gate")
    p.set_defaults(func=_cmd_live_update)


# ---------------------------------------------------------------------------- final (the single test-period run)

_FINAL_ROOT = _REPO_ROOT  # tests point this at a tmp tree


def _final_stop(code: int, msg: str) -> int:
    import sys

    print(f"final: {msg}", file=sys.stderr)
    return code


def _cmd_final(args: argparse.Namespace) -> int:
    """The single final evaluation (report Req 12.4). Refuses unless the owner flag is given; every gate runs
    before any market file is opened. See docs/FINAL-RUN.md."""
    if args.owner is not True:
        return _final_stop(2, "refused: this is the single final evaluation of the sealed test period. Only the "
                              "owner runs it, once, with --i-am-the-owner-and-this-is-the-single-final-run. "
                              "Nothing was read and nothing was written.")
    from astral_autopsy import final

    if _log.getEffectiveLevel() > logging.INFO:
        _log.setLevel(logging.INFO)
    data_root = args.data_root
    try:
        rec = final.run_final(_FINAL_ROOT, date_text=args.date,
                              loader=lambda: final.load_test_market(data_root))
    except final.FinalRefusal as exc:
        return _final_stop(exc.code, f"refused: {exc}")
    print(f"wrote {rec['path']} sha256 {rec['sha256']}")
    print(f"wrote {rec['record_path']} sha256 {rec['record_sha256']}")
    print("copy into rules/vigil.yaml:")
    print("final_evaluation_record:")
    print(f"  path: {rec['record_path']}")
    print(f"  sha256: {rec['record_sha256']}")
    return 0


def _add_final(subparsers: argparse._SubParsersAction) -> None:
    p = subparsers.add_parser(
        "final",
        allow_abbrev=False,  # the owner flag must be typed in full
        help="THE single final evaluation of the sealed test period 2024-01-01..2026-10-31 (owner only, once)",
        description="The single final evaluation of the sealed test period. Owner only, run once, from a clean "
                    "committed tree. See docs/FINAL-RUN.md. Paper trading only; not financial advice.",
    )
    p.add_argument("--i-am-the-owner-and-this-is-the-single-final-run", dest="owner", action="store_true",
                   help="required; without it the command refuses and reads nothing")
    p.add_argument("--date", required=True, help="run date YYYY-MM-DD for results/final-<date>.json (never the clock)")
    p.add_argument("--data-root", default=None, help="market data root (default: the market module's resolution)")
    p.set_defaults(func=_cmd_final)


# ---------------------------------------------------------------------------- menu (act 5b, descriptive)

_MENU_ROOT = _REPO_ROOT  # tests point this at a tmp tree


def _cmd_menu(args: argparse.Namespace) -> int:
    """The menu's development certificates (and, with --test-block, the gated test-period block) into
    results/menu-<date>.json. The gate runs before anything else is read (menu Req 14.2)."""
    import hashlib
    import json
    import sys
    from datetime import date as _date

    from astral_autopsy import market, menu, report, rules, sky_ephemeris

    root = _MENU_ROOT
    import time

    t_start = time.perf_counter()
    try:
        if _date.fromisoformat(args.date).isoformat() != args.date:
            raise ValueError
    except ValueError:
        print(f"menu: --date {args.date!r} must be YYYY-MM-DD (the clock is never read)", file=sys.stderr)
        return 2
    if args.test_block:
        try:
            menu.check_final_record(root)
        except menu.MenuGateError as exc:
            print(f"menu: {exc}", file=sys.stderr)
            return 4
        return _menu_test_block(root, args, t_start)
    target = root / "results" / f"menu-{args.date}.json"
    if target.exists():
        print(f"menu: {target.name} exists; nothing was written", file=sys.stderr)
        return 4
    menu_raw = (root / menu.MENU_PATH).read_bytes()
    spec = menu.parse_menu_file(menu_raw.decode("utf-8"), source=menu.MENU_PATH)
    astro_raw = (root / _DEFAULT_RULES).read_bytes()
    rule_set = rules.parse_rule_file(astro_raw.decode("utf-8"), source=_DEFAULT_RULES)
    from astral_autopsy import export

    dev_rel = export.DEFAULT_BUILD_CONFIG.reference_report
    dev_raw = (root / dev_rel).read_bytes()
    dev_rep = json.loads(dev_raw.decode("utf-8"))
    if dev_rep["meta"]["rules_sha256"] != hashlib.sha256(astro_raw).hexdigest():
        print(f"menu: {_DEFAULT_RULES} differs from the one {dev_rel} was built from", file=sys.stderr)
        return 4
    verdicts = {v["test_key"]: v for v in dev_rep["verdicts"] if v.get("oracle") == "astrologer"}
    t0, t1 = market.DEV_START, market.DEV_END
    ohlcv = {s: market.load_ohlcv(s, t0, t1, data_root=args.data_root) for s in market.SYMBOLS}
    funding = {s: market.daily_funding(market.load_funding(s, t0, t1, data_root=args.data_root), t0, t1)
               for s in market.SYMBOLS}
    eph = sky_ephemeris.load_ephemeris()
    days = report.dev_days()
    actx = rules.build_sky_context(eph, days, rule_set.rules)
    astro_codes = {r.id: report.position_codes(rules.positions(r, days, actx), "futures") for r in rule_set.rules}
    ctx = rules.build_sky_context(eph, days, menu.window_rules(spec), orb=spec.orb_deg)
    act = menu.state_activity(spec, ctx, days, menu.retro_longitudes(eph, days, menu.retro_bodies(spec)))
    out = menu.run_dev(spec, act, days, ohlcv, funding, astro_futures_codes=astro_codes, astro_verdicts=verdicts)
    out["meta"] = {"schema": "astral-autopsy/menu-results", "menu_sha256": hashlib.sha256(menu_raw).hexdigest(),
                   "preregistered_on": spec.preregistered_on, "n_null": spec.n_null,
                   "dev_report": {"path": dev_rel, "sha256": hashlib.sha256(dev_raw).hexdigest()},
                   "period": {"name": "dev", "start_utc": "2020-01-01T00:00:00Z", "end_utc_exclusive": "2024-01-01T00:00:00Z"}}
    _write_atomic(target, json.dumps(out, sort_keys=True, allow_nan=False) + "\n")
    g = out["grid"]
    mt = out["multiple_testing"]
    print(f"wrote {target.name}: {g['n_keys']} grid keys, {g['n_combos']} Combos, {g['n_unavailable']} unavailable"
          + ("" if g["n_combos"] == 480 else f" (the menu spec expected 480, not {g['n_combos']})"))
    print(f"E = {mt['expected']} = {mt['expected_float']:.4f}; observed p < 0.05: {mt['observed']} of {mt['n']}; "
          f"runtime {time.perf_counter() - t_start:.1f} s")
    return 0


def _menu_test_block(root: Path, args: argparse.Namespace, t_start: float) -> int:
    """The gated test-period block (menu Req 14), after ``check_final_record`` has passed. Reads the development
    results file of the same date (never recomputes it) and writes results/menu-<date>-test.json."""
    import hashlib
    import json
    import sys
    import time

    from astral_autopsy import market, menu, rules, sky_ephemeris

    dev_path = root / "results" / f"menu-{args.date}.json"
    target = root / "results" / f"menu-{args.date}-test.json"
    if not dev_path.is_file():
        print(f"menu: {dev_path.name} is missing; run the development menu first. Nothing was read.", file=sys.stderr)
        return 4
    if target.exists():
        print(f"menu: {target.name} exists; nothing was written", file=sys.stderr)
        return 4
    dev_raw = dev_path.read_bytes()
    dev = json.loads(dev_raw.decode("utf-8"))
    menu_raw = (root / menu.MENU_PATH).read_bytes()
    if dev["meta"]["menu_sha256"] != hashlib.sha256(menu_raw).hexdigest():
        print(f"menu: {menu.MENU_PATH} differs from the one {dev_path.name} was built from", file=sys.stderr)
        return 4
    spec = menu.parse_menu_file(menu_raw.decode("utf-8"), source=menu.MENU_PATH)
    t_ohlcv, t_funding = menu.load_test_block_market(root, args.data_root)
    tdays = t_ohlcv[market.SYMBOLS[0]].index
    eph = sky_ephemeris.load_ephemeris()
    tctx = rules.build_sky_context(eph, tdays, menu.window_rules(spec), orb=spec.orb_deg)
    tact = menu.state_activity(spec, tctx, tdays, menu.retro_longitudes(eph, tdays, menu.retro_bodies(spec)))
    blocks = {}
    for c in dev["grid"]["combos"]:
        cd = menu.ComboDef(c["key"], c["id"], c["state"], c["mapping"], c["asset"], c["mode"])
        blocks[c["key"]] = menu.test_block(cd, menu.positions(cd, tact[cd.state], tdays), t_ohlcv[cd.asset],
                                           t_funding[cd.asset], n_null=spec.n_null)
    out = {"meta": {"schema": "astral-autopsy/menu-test-results", "menu_sha256": dev["meta"]["menu_sha256"],
                    "dev_results": {"path": f"results/{dev_path.name}", "sha256": hashlib.sha256(dev_raw).hexdigest()},
                    "final_record_sha256": menu.FINAL_RECORD_SHA256, "n_null": spec.n_null,
                    "period": {"name": "test", "start_utc": "2024-01-01T00:00:00Z",
                               "end_utc_exclusive": "2026-11-01T00:00:00Z"}},
           "test": blocks}
    _write_atomic(target, json.dumps(out, sort_keys=True, allow_nan=False) + "\n")
    print(f"wrote {target.name}: {len(blocks)} test blocks; runtime {time.perf_counter() - t_start:.1f} s")
    return 0


def _add_menu(subparsers: argparse._SubParsersAction) -> None:
    p = subparsers.add_parser("menu", allow_abbrev=False,
                              help="the menu of beliefs (act 5b): descriptive development certificates; "
                                   "--test-block adds the gated test-period block")
    p.add_argument("--date", required=True, help="run date YYYY-MM-DD for results/menu-<date>.json (never the clock)")
    p.add_argument("--test-block", action="store_true",
                   help="also the test-period block; refused unless results/final-record.json has the pinned sha256")
    p.add_argument("--data-root", default=None, help="market data root (default: the market module's resolution)")
    p.set_defaults(func=_cmd_menu)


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
    _add_live_update(subparsers)
    _add_final(subparsers)
    _add_menu(subparsers)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.WARNING)
    return int(args.func(args))
