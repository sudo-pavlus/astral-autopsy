"""The single final evaluation of the test period (report Req 12.4 to 12.6, machine Req 12, amended).

Entertainment and educational project. Not financial advice. Paper trading only: no exchange accounts,
no API keys, no order endpoints.

This module is built to run exactly once, by the owner, through
``python -m astral_autopsy final --i-am-the-owner-and-this-is-the-single-final-run --date YYYY-MM-DD``
(see ``docs/FINAL-RUN.md``). Every gate runs before any market file is opened:

1. the owner flag (checked by the CLI before this module reads anything);
2. ``--date`` is an ISO date (the clock is never read);
3. no Final evaluation record and no ``results/final-*.json`` exists;
4. the git working tree is clean (``git status --porcelain --untracked-files=all`` is empty);
5. ``rules/astrologer.yaml`` has the sha256 pinned in the development report, the development report
   holds a status for every member of the m = 12 family, and the machine-dev results have the sha256
   the development report recorded for them.

Only then is the sky computed (astronomy, no prices) and the test period loaded, by
``load_test_market``, the only function in the package that passes ``unseal_test=True``; only the
``final`` CLI subcommand calls it, and every test injects a synthetic loader instead.

What is computed, and nothing else (pinned before any result): for every Astrologer rule and the
Machine, per asset, in futures and spot mode at 1x, the test-period Sharpe and the test-period Chance
null built by the development method with the ``...|test|direction`` key (Astrologer: circular shifts,
which take the exhaustive branch on 1035 Days; Machine: the continued walk-forward and its
window-rotation null, N = 1000), the null's median, and, for the 12 family members, ``alive`` by
report Req 12.5. Spot runs are descriptive. There is no prophecy test (pre-registration C4: the
prophecy held for neither asset), no conviction test (decisions 2026-12-02, item 2) and no other
statistic: no test-period p-value, Holm correction or detection limit is computed or written.

The pure part (``evaluate_final``) performs no I/O; ``preflight``, ``load_test_market``, ``real_sky``,
``git_state`` and ``write_final`` are the I/O edges.
"""

from __future__ import annotations

import hashlib
import json
import platform
import subprocess
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from astral_autopsy import engine, market, report
from astral_autopsy.engine import EngineConfig

__all__ = [
    "OWNER_FLAG",
    "RECORD_PATH",
    "RESULTS_DIR",
    "RULES_PATH",
    "DEV_REPORT_PATH",
    "MACHINE_DEV_PATH",
    "FINAL_SCHEMA",
    "RECORD_SCHEMA",
    "FinalRefusal",
    "GitState",
    "Preflight",
    "FinalMarket",
    "FinalSky",
    "lab_days",
    "test_days",
    "git_state",
    "preflight",
    "load_test_market",
    "real_sky",
    "evaluate_final",
    "final_payload",
    "write_final",
    "run_final",
]

OWNER_FLAG = "--i-am-the-owner-and-this-is-the-single-final-run"
RESULTS_DIR = "results"
RECORD_PATH = "results/final-record.json"
RESULTS_GLOB = "final-*.json"
RULES_PATH = "rules/astrologer.yaml"
# The committed development results the export already uses (export.DEFAULT_BUILD_CONFIG; a test checks equality).
DEV_REPORT_PATH = "results/dev-report-2026-12-02.json"
MACHINE_DEV_PATH = "results/machine-dev-2026-12-02.json"
FINAL_SCHEMA = "astral-autopsy/final"
RECORD_SCHEMA = "astral-autopsy/final-record"
MODES = ("futures", "spot")  # futures first: the family mode
MACHINE_ORACLE = "machine"
MACHINE_RULE_ID = "machine"  # == machine.MACHINE_RULE_ID (machine is imported lazily: sklearn is heavy)
CLOUD_STEP_DAYS = 7  # == export.DEFAULT_BUILD_CONFIG.cloud_step_days

FINAL_LABEL = (
    "Test period 2024-01-01..2026-10-31, evaluated once. Each oracle trades its pre-registered rule, unchanged. "
    "For the 12 family members (futures, 1x) 'alive' needs a development-period Holm pass and a test-period "
    "Sharpe strictly above the median of the test-period Chance null (report Req 12.5); every other value is "
    "descriptive. Spot runs are descriptive. No prophecy test (it held for neither asset in 2022-2023) and no "
    "conviction test (descriptive only). No test-period p-value, Holm correction or detection limit is computed."
)
NOT_TESTED = (
    "prophecy: no test-period prophecy test (preregistration-2026-12-02-machine.md C4: held for neither asset)",
    "conviction: descriptive only, never tested (decisions-2026-12-02-machine-open.md, item 2)",
    "test-period p-values, Holm correction and detection limits: not part of the pinned final statistics "
    "(report Req 12.5)",
)
LEVERAGE_VIEWS_NOTE = (
    "Futures tests also hold 2x and 3x equity curves (test.leverage_views) for the site's leverage option: engine "
    "runs of the same positions, descriptive only, with no statistic and no null, never part of a verdict "
    "(report spec, Requirement 12.7)."
)


class FinalRefusal(Exception):
    """A gate failed: the final evaluation stops with ``code`` and has written nothing."""

    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = int(code)


# ---------------------------------------------------------------------------- days


def _days(t0: Any, t1: Any) -> pd.DatetimeIndex:
    return pd.date_range(pd.Timestamp(t0), pd.Timestamp(t1), freq="D", inclusive="left", name="ts_utc").as_unit("ns")


def lab_days() -> pd.DatetimeIndex:
    """[DEV_START, TEST_END): the span of the Machine's continued walk-forward (2496 Days)."""
    return _days(market.DEV_START, market.TEST_END)


def test_days() -> pd.DatetimeIndex:
    """[TEST_START, TEST_END): the test period (1035 Days)."""
    return _days(market.TEST_START, market.TEST_END)


test_days.__test__ = False  # type: ignore[attr-defined]


def _check_index(what: str, idx: pd.Index, exp: pd.DatetimeIndex) -> None:
    ok = isinstance(idx, pd.DatetimeIndex) and idx.tz is not None and len(idx) == len(exp)
    if ok:
        ok = bool((idx.as_unit("ns") == exp).all())
    if not ok:
        raise ValueError(f"{what}: index is not exactly the Days [{exp[0].date()}, {(exp[-1] + pd.Timedelta(days=1)).date()})")


# ---------------------------------------------------------------------------- gates (no market file)


@dataclass(frozen=True)
class GitState:
    head: str
    dirty: tuple[str, ...]  # lines of `git status --porcelain --untracked-files=all`


def git_state(root: Path) -> GitState:
    """HEAD and the porcelain status of the working tree at ``root`` (read-only git commands)."""

    def _git(*args: str) -> str:
        try:
            out = subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True)
        except (OSError, subprocess.CalledProcessError) as exc:
            raise FinalRefusal(4, f"git {' '.join(args)} failed in {root}: {exc}") from None
        return out.stdout

    dirty = tuple(line for line in _git("status", "--porcelain", "--untracked-files=all").splitlines() if line)
    return GitState(head=_git("rev-parse", "HEAD").strip(), dirty=dirty)


@dataclass(frozen=True)
class Preflight:
    """Everything the gates read; no market value."""

    stamp: str
    git_head: str
    rules_text: str
    rules_sha256: str
    dev_report_sha256: str
    machine_dev_sha256: str
    dev_status: Mapping[str, str]  # dev family key -> dev_pass | dev_fail
    machine_dev_codes: Mapping[str, np.ndarray]  # asset -> development-period walk-forward codes


def _sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _read(root: Path, rel: str, what: str) -> bytes:
    try:
        return (root / rel).read_bytes()
    except OSError as exc:
        raise FinalRefusal(4, f"{what} {rel} cannot be read: {exc}") from None


def existing_final_files(root: Path) -> list[str]:
    """Repo-relative paths of a Final evaluation record or any ``results/final-*.json``."""
    found = []
    if (root / RECORD_PATH).exists():
        found.append(RECORD_PATH)
    res = root / RESULTS_DIR
    if res.is_dir():
        found += sorted(f"{RESULTS_DIR}/{p.name}" for p in res.glob(RESULTS_GLOB) if f"{RESULTS_DIR}/{p.name}" != RECORD_PATH)
    return found


def parse_stamp(date_text: Any) -> str:
    if not isinstance(date_text, str):
        raise FinalRefusal(2, "--date YYYY-MM-DD is required (the clock is never read)")
    try:
        d = date.fromisoformat(date_text)
    except ValueError:
        raise FinalRefusal(2, f"--date {date_text!r} must be an ISO date YYYY-MM-DD") from None
    if d.isoformat() != date_text:
        raise FinalRefusal(2, f"--date {date_text!r} must be written exactly as YYYY-MM-DD")
    if d < market.TEST_END.date():
        raise FinalRefusal(2, f"--date {date_text} lies before the end of the test period ({market.TEST_END.date()})")
    return date_text


def preflight(root: Path, *, date_text: Any, git: Callable[[Path], GitState] | None = None) -> Preflight:
    """Every gate after the owner flag, in order; reads only results/, rules/ and git, never market files."""
    git = git_state if git is None else git
    stamp = parse_stamp(date_text)
    found = existing_final_files(root)
    if found:
        raise FinalRefusal(4, f"a final evaluation already exists ({', '.join(found)}); it runs once, never again")
    gs = git(root)
    if gs.dirty:
        raise FinalRefusal(4, f"the git working tree is not clean ({len(gs.dirty)} changed or untracked paths, first: "
                              f"{gs.dirty[0]!r}); commit everything first")
    if not gs.head:
        raise FinalRefusal(4, "git HEAD is unknown")
    rules_raw = _read(root, RULES_PATH, "rules file")
    dev_raw = _read(root, DEV_REPORT_PATH, "development report")
    mdev_raw = _read(root, MACHINE_DEV_PATH, "machine-dev results")
    try:
        dev = json.loads(dev_raw.decode("utf-8"))
        meta = dev["meta"]
        pinned = meta["rules_sha256"]
    except (UnicodeDecodeError, ValueError, KeyError, TypeError) as exc:
        raise FinalRefusal(4, f"development report {DEV_REPORT_PATH} has no meta.rules_sha256 ({exc!r})") from None
    rules_sha = _sha256(rules_raw)
    if rules_sha != pinned:
        raise FinalRefusal(4, f"{RULES_PATH} has sha256 {rules_sha}, the development report pinned {pinned}; "
                              "the pre-registered rules were changed")
    if meta.get("rules_path") != RULES_PATH:
        raise FinalRefusal(4, f"the development report was built from {meta.get('rules_path')!r}, not {RULES_PATH}")
    mdev_sha = _sha256(mdev_raw)
    src = meta.get("machine_source") or {}
    if src.get("path") != MACHINE_DEV_PATH or src.get("sha256") != mdev_sha:
        raise FinalRefusal(4, f"the development report's machine_source {src!r} does not name {MACHINE_DEV_PATH} "
                              f"with sha256 {mdev_sha}")
    status: dict[str, str] = {}
    for v in dev.get("verdicts", []):
        if isinstance(v, Mapping) and v.get("test_key") in report.DEFAULT_FAMILY:
            if v["test_key"] in status:
                raise FinalRefusal(4, f"the development report holds {v['test_key']!r} twice")
            status[v["test_key"]] = v.get("status")
    missing = [k for k in report.DEFAULT_FAMILY if status.get(k) not in ("dev_pass", "dev_fail")]
    if missing:
        raise FinalRefusal(4, f"the development report has no dev_pass/dev_fail status for {missing[:3]!r}")
    try:
        mdev = json.loads(mdev_raw.decode("utf-8"))
        codes = {a: np.asarray(mdev["machine"][a]["walk_forward"]["codes"], dtype=np.int8) for a in market.SYMBOLS}
    except (UnicodeDecodeError, ValueError, KeyError, TypeError) as exc:
        raise FinalRefusal(4, f"machine-dev results {MACHINE_DEV_PATH} hold no walk-forward codes ({exc!r})") from None
    return Preflight(stamp=stamp, git_head=gs.head, rules_text=rules_raw.decode("utf-8"), rules_sha256=rules_sha,
                     dev_report_sha256=_sha256(dev_raw), machine_dev_sha256=mdev_sha, dev_status=status,
                     machine_dev_codes=codes)


# ---------------------------------------------------------------------------- inputs (the seal)


@dataclass(frozen=True)
class FinalMarket:
    """Per asset, the OHLCV and daily funding frames of [DEV_START, TEST_END), and the month files read.

    ``files``: sorted ``(path relative to the data root, sha256)`` of every month file the loaders read, each
    verified against its ``.CHECKSUM`` (``market.verify_checksum``) before and after the load.
    """

    ohlcv: Mapping[str, pd.DataFrame]
    funding: Mapping[str, pd.DataFrame]
    files: tuple[tuple[str, str], ...] = ()


def expected_market_stems(t0: Any = None, t1: Any = None) -> list[str]:
    """Sorted ``<dataset folder>/<symbol>/<stem>`` of every month file the loaders read for [t0, t1) (no I/O)."""
    t0 = market.DEV_START if t0 is None else t0
    t1 = market.TEST_END if t1 is None else t1
    out = []
    for dataset, (folder, kind) in market.DATASETS.items():
        for sym in market.SYMBOLS:
            for ym in market.plan_months(t0, t1, dataset):
                out.append(f"{folder}/{sym}/{sym}-{kind}-{ym[0]:04d}-{ym[1]:02d}")
    return sorted(out)


def market_file_manifest(root: Path, t0: Any = None, t1: Any = None) -> tuple[tuple[str, str], ...]:
    """Sorted ``(relative path, verified sha256)`` of the month files of [t0, t1); hashes, never parses.

    Called by ``load_test_market`` (whole lab span) and by tests on synthetic trees only.
    """
    t0 = market.DEV_START if t0 is None else t0
    t1 = market.TEST_END if t1 is None else t1
    root = Path(root)
    out = []
    for dataset in market.DATASETS:
        for sym in market.SYMBOLS:
            for ym in market.plan_months(t0, t1, dataset):
                p = market.month_path(root, dataset, sym, ym)
                out.append((p.relative_to(root).as_posix(), market.verify_checksum(p, symbol=sym)))
    return tuple(sorted(out))


def load_test_market(data_root: Any = None) -> FinalMarket:
    """THE one place that lifts the market Seal (report Req 12.4). Called only by the ``final`` subcommand.

    Every month file is hashed and checked against its ``.CHECKSUM`` before the load (the loaders check each
    file again as they read it) and once more after it; the two lists must be equal, so the recorded sha256
    values are those of the bytes that were read.
    """
    t0, t1 = market.DEV_START, market.TEST_END
    root, _ = market.resolve_data_root(data_root)
    before = market_file_manifest(root, t0, t1)
    ohlcv, funding = {}, {}
    for sym in market.SYMBOLS:
        ohlcv[sym] = market.load_ohlcv(sym, t0, t1, data_root=root, unseal_test=True)
        funding[sym] = market.daily_funding(
            market.load_funding(sym, t0, t1, data_root=root, unseal_test=True), t0, t1)
    after = market_file_manifest(root, t0, t1)
    if after != before:
        raise market.ChecksumError("a market file changed while the final run read it")
    return FinalMarket(ohlcv=ohlcv, funding=funding, files=before)


def check_market_files(files: Sequence[tuple[str, str]]) -> None:
    """The loader's file list names exactly the expected month files, each once, with a sha256 (else code 3)."""
    stems = sorted(p.rsplit(".", 1)[0] for p, _ in files)
    if stems != expected_market_stems() or len(set(stems)) != len(stems):
        raise FinalRefusal(3, "the market loader did not report exactly the expected month files with their sha256")
    if any(not (isinstance(h, str) and len(h) == 64 and all(c in "0123456789abcdef" for c in h)) for _, h in files):
        raise FinalRefusal(3, "a market file has no lowercase sha256")


@dataclass(frozen=True)
class FinalSky:
    """Astronomy only: the Astrologer's Positions frames (test period, and the development period for the
    guard) and the Machine's lab-span features."""

    positions: Mapping[str, pd.DataFrame]  # rule_id -> Positions frame over test_days() (same for every asset)
    X: pd.DataFrame  # machine.FEATURE_NAMES over lab_days()
    dev_positions: Mapping[str, pd.DataFrame] | None = None  # rule_id -> Positions frame over report.dev_days()


def real_sky(rule_set: Any) -> FinalSky:
    """Sky from the ephemeris, as ``dev-report`` and ``machine-dev`` build it; reads no market file."""
    from astral_autopsy import machine, rules, sky, sky_ephemeris

    eph = sky_ephemeris.load_ephemeris()
    tdays = test_days()
    ctx = rules.build_sky_context(eph, tdays, rule_set.rules)
    positions = {r.id: rules.positions(r, tdays, ctx).to_positions_frame() for r in rule_set.rules}
    ddays = report.dev_days()  # the dev-report path, unchanged: one context over the development Days
    dctx = rules.build_sky_context(eph, ddays, rule_set.rules)
    dev_positions = {r.id: rules.positions(r, ddays, dctx).to_positions_frame() for r in rule_set.rules}
    days = lab_days()
    margin = timedelta(days=machine.ECLIPSE_MARGIN_DAYS)
    first_tau = days[0].to_pydatetime() + timedelta(days=1)
    last_tau = days[-1].to_pydatetime() + timedelta(days=1)
    events = sky.detect(eph, first_tau - margin, last_tau + margin)
    return FinalSky(positions=positions, X=machine.sky_features(eph, days, events), dev_positions=dev_positions)


# The committed development-period positions of each Astrologer rule: the decision codes (futures mapping,
# run-length encoded) of the published run files, written by the export from the dev-report sky path.
ASTRO_DEV_RUN = "web/data/runs/astrologer/{rule}/{asset}-futures.json"


def _unrle(runs: Any, n: int) -> np.ndarray:
    out = np.zeros(n, dtype=np.int8)
    pos = 0
    for s, length, code in runs:
        if int(s) != pos or int(length) < 1 or int(code) not in (-1, 0, 1):
            raise ValueError("malformed run-length encoding")
        out[pos:pos + int(length)] = int(code)
        pos += int(length)
    if pos != n:
        raise ValueError(f"run-length encoding covers {pos} days, expected {n}")
    return out


def committed_astrologer_dev_codes(root: Path, rule_ids: Sequence[str]) -> dict[str, np.ndarray]:
    """rule_id -> committed development-period decision codes (one series; both assets must agree)."""
    n = len(report.dev_days())
    out: dict[str, np.ndarray] = {}
    for rid in rule_ids:
        per_asset = []
        for a in market.SYMBOLS:
            rel = ASTRO_DEV_RUN.format(rule=rid, asset=a)
            try:
                doc = json.loads(_read(root, rel, "committed run file").decode("utf-8"))
                per_asset.append(_unrle(doc["dev"]["rule_positions"], n))
            except (UnicodeDecodeError, ValueError, KeyError, TypeError) as exc:
                raise FinalRefusal(4, f"{rel} holds no development-period rule positions ({exc!r})") from None
        if any(not np.array_equal(per_asset[0], c) for c in per_asset[1:]):
            raise FinalRefusal(4, f"the committed rule positions of {rid} differ between assets")
        out[rid] = per_asset[0]
    return out


def astrologer_guard(sky_in: FinalSky, committed: Mapping[str, np.ndarray]) -> None:
    """Exit 6 unless the recomputed development-period positions equal the committed ones day for day."""
    if sky_in.dev_positions is None:
        raise FinalRefusal(6, "the sky gave no development-period Astrologer positions; nothing was written")
    ddays = report.dev_days()
    for rid, want in committed.items():
        frame = sky_in.dev_positions.get(rid)
        if frame is None:
            raise FinalRefusal(6, f"{rid}: no recomputed development-period positions; nothing was written")
        try:
            _check_index(f"development positions {rid}", frame.index, ddays)
        except ValueError as exc:
            raise FinalRefusal(6, f"{exc}; nothing was written") from None
        got = report.position_codes(frame, "futures")
        if not np.array_equal(np.asarray(got, dtype=np.int8), want):
            i = int(np.flatnonzero(np.asarray(got, dtype=np.int8) != want)[0])
            raise FinalRefusal(6, f"{rid}: the recomputed development-period positions differ from the committed "
                                  f"ones (first on {ddays[i].date()}); nothing was written")


# ---------------------------------------------------------------------------- the pinned computation (pure)


def _block(v: report.Verdict, *, dev_key: str, dev_status: Mapping[str, str]) -> dict:
    d = v.to_dict()
    null = d["null"]
    median = null["median"]
    in_family = dev_key in report.DEFAULT_FAMILY
    out = {
        "test_key": v.test_key,
        "dev_test_key": dev_key,
        "oracle": v.oracle,
        "rule_id": v.rule_id,
        "asset": v.asset,
        "mode": v.mode,
        "leverage": int(v.leverage),
        "in_family": in_family,
        "test": {
            "metrics": d["dev"],  # the run's own metrics; report.Verdict names this field "dev"
            "sharpe": d["dev"]["sharpe"],
            "null": null,
            "null_median": median,
            "untestable": d["untestable"],
            "untestable_reason": d["untestable_reason"],
            "warnings": d["warnings"],
            "buy_and_hold": d["buy_and_hold"],
        },
    }
    if in_family:
        st = dev_status[dev_key]
        dev_pass = st == "dev_pass"
        # A constant test-period code series has no null and so no median: it cannot be above Chance.
        out.update(status=st, dev_pass=dev_pass,
                   alive=False if median is None else report.alive(dev_pass, d["dev"]["sharpe"], median))
    else:
        out.update(status="descriptive", dev_pass=None, alive=None)
    return out


def _curves(block: dict, v: report.Verdict, frame: pd.DataFrame, ohlcv: pd.DataFrame, funding: pd.DataFrame,
            cfg: EngineConfig) -> dict:
    """Add the run's daily equity and the Chance cloud (first CLOUD_SAMPLE_SIZE null draws, every
    CLOUD_STEP_DAYS-th Day and the last) to a test block. Curves of the same runs; no statistic."""
    real = engine.run(ohlcv, frame, funding, cfg)
    E = real.equity.to_numpy(dtype=np.float64)
    T = E.size
    m = engine.prepare_market(ohlcv, funding, cfg)
    if v.null.cloud_codes is not None:  # the Machine's label null keeps the codes of its first draws
        codes = np.asarray(v.null.cloud_codes)
        if codes.shape[0]:
            R = engine.returns_fast(m, np.ascontiguousarray(codes), cfg)
            C = np.empty((codes.shape[0], T))
            C[:, 0] = cfg.initial_equity
            C[:, 1:] = cfg.initial_equity * np.cumprod(1.0 + R, axis=1)
        else:
            C = np.zeros((0, T))
    else:
        offsets = np.asarray(v.null.offsets)[: report.CLOUD_SAMPLE_SIZE]
        C = report.null_equity_curves(m, report.position_codes(frame, cfg.mode), cfg, offsets)
    idx = sorted(set(range(0, T, CLOUD_STEP_DAYS)) | {T - 1})
    block["test"]["equity"] = [float(x) for x in E.tolist()]
    block["test"]["liquidation"] = _liq(real.liquidation)
    block["test"]["cloud"] = {"n_curves": int(C.shape[0]), "step_days": CLOUD_STEP_DAYS, "day_index": idx,
                              "curves": [[float(x) for x in row] for row in C[:, idx].tolist()]}
    if cfg.mode == "futures":
        # Display only (report spec, final section): the viewer's 2x and 3x futures views. Engine runs of the
        # same positions; no statistic, no null, never part of a verdict.
        codes = report.position_codes(frame, cfg.mode)
        views = {}
        for L in LEVERAGE_VIEWS:
            res = engine.run(ohlcv, frame, funding, EngineConfig(mode="futures", leverage=L))
            views[str(L)] = {"equity": [float(x) for x in res.equity.to_numpy(dtype=np.float64).tolist()],
                             "metrics": _plain(report.run_metrics(res, codes)), "liquidation": _liq(res.liquidation)}
        block["test"]["leverage_views"] = views
    return block


LEVERAGE_VIEWS = (2, 3)


def _plain(v: Any) -> Any:
    if isinstance(v, Mapping):
        return {str(k): _plain(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_plain(x) for x in v]
    if isinstance(v, (bool, np.bool_)):
        return bool(v)
    if isinstance(v, (int, np.integer)):
        return int(v)
    if isinstance(v, (float, np.floating)):
        return float(v)
    if isinstance(v, pd.Timestamp):
        return v.strftime("%Y-%m-%d")
    return v


def _liq(liq: Any) -> dict | None:
    if liq is None:
        return None
    return {"day": pd.Timestamp(liq.day_utc).strftime("%Y-%m-%d"), "price": float(liq.price),
            "gapped": bool(liq.gapped), "position": str(liq.position)}


def evaluate_final(
    *,
    rule_ids: Sequence[str],
    dev_status: Mapping[str, str],
    mkt: FinalMarket,
    sky_in: FinalSky,
    machine_dev_codes: Mapping[str, np.ndarray],
    n_null: int = report.N_NULL,
    n_null_machine: int = report.N_NULL,
) -> dict:
    """The pinned final statistics on in-memory frames; no I/O. ``n_null*`` are reduced only by tests."""
    from astral_autopsy import machine

    lab, tdays = lab_days(), test_days()
    cut = slice(len(lab) - len(tdays), len(lab))
    n_dev = cut.start
    _check_index("Machine features", sky_in.X.index, lab)
    tests: list[dict] = []
    for a in market.SYMBOLS:
        _check_index(f"ohlcv {a}", mkt.ohlcv[a].index, lab)
        _check_index(f"funding {a}", mkt.funding[a].index, lab)
    t_ohlcv = {a: mkt.ohlcv[a].iloc[cut] for a in market.SYMBOLS}
    t_fund = {a: mkt.funding[a].iloc[cut] for a in market.SYMBOLS}
    bh = {(a, m): report.buy_and_hold(t_ohlcv[a], t_fund[a], EngineConfig(mode=m, leverage=1))
          for a in market.SYMBOLS for m in MODES}

    for rid in rule_ids:
        frame = sky_in.positions[rid]
        _check_index(f"positions {rid}", frame.index, tdays)
        for a in market.SYMBOLS:
            for mode in MODES:
                cfg = EngineConfig(mode=mode, leverage=1)
                v = report.evaluate_rule(
                    oracle="astrologer", rule_id=rid, asset=a, positions=frame, ohlcv=t_ohlcv[a], funding=t_fund[a],
                    cfg=cfg, period="test", n_null=n_null, buy_and_hold=bh[(a, mode)])
                dev_key = report.test_key("astrologer", rid, a, mode, 1, "dev", "direction")
                tests.append(_curves(_block(v, dev_key=dev_key, dev_status=dev_status), v, frame, t_ohlcv[a],
                                     t_fund[a], cfg))

    machine_meta: dict[str, Any] = {}
    for a in market.SYMBOLS:
        y = machine.labels(mkt.ohlcv[a])
        wf = machine.walk_forward(sky_in.X, y)
        dev_codes = np.asarray(machine_dev_codes[a], dtype=np.int8)
        if dev_codes.shape != (n_dev,) or not np.array_equal(np.asarray(wf.codes[:n_dev]), dev_codes):
            raise FinalRefusal(6, f"{a}: the continued walk-forward does not reproduce the committed development-period "
                                  "Machine codes; nothing was written")
        frame = machine.to_signal(wf, lab).to_positions_frame().iloc[cut]
        for mode in MODES:
            cfg = EngineConfig(mode=mode, leverage=1)
            null_fn = report.label_shuffle_null(sky_in.X, y, real_codes=np.asarray(wf.codes), period_slice=cut)
            v = report.evaluate_rule(
                oracle=MACHINE_ORACLE, rule_id=MACHINE_RULE_ID, asset=a, positions=frame, ohlcv=t_ohlcv[a],
                funding=t_fund[a], cfg=cfg, period="test", null_fn=null_fn, n_null=n_null_machine,
                buy_and_hold=bh[(a, mode)])
            dev_key = report.test_key(MACHINE_ORACLE, MACHINE_RULE_ID, a, mode, 1, "dev", "direction")
            tests.append(_curves(_block(v, dev_key=dev_key, dev_status=dev_status), v, frame, t_ohlcv[a],
                                 t_fund[a], cfg))
        machine_meta[a] = {
            "models_total": len(wf.trees),
            "models_test_period": sum(1 for r in wf.plan if r.decide_first >= n_dev),
            "first_test_model": next((r.model_id for r in wf.plan if r.decide_first >= n_dev), None),
            "dev_prefix_matches_machine_dev": True,
        }

    fam = [t for t in tests if t["in_family"]]
    if sorted(t["dev_test_key"] for t in fam) != sorted(report.DEFAULT_FAMILY):
        raise FinalRefusal(6, "the final tests do not cover exactly the m = 12 family; nothing was written")
    return {
        "tests": tests,
        "summary": {
            "family_m": len(report.DEFAULT_FAMILY),
            "n_dev_pass": sum(1 for t in fam if t["dev_pass"]),
            "n_alive": sum(1 for t in fam if t["alive"]),
            "n_descriptive": sum(1 for t in tests if not t["in_family"]),
        },
        "machine": machine_meta,
        "n_null": {"astrologer_requested": int(n_null), "machine": int(n_null_machine)},
    }


def _versions() -> dict:
    import astral_autopsy
    from astral_autopsy import machine

    return {"astral_autopsy": astral_autopsy.__version__, "numpy": np.__version__, "pandas": pd.__version__,
            "sklearn": machine.SKLEARN_VERSION, "python": platform.python_version()}


def final_payload(pre: Preflight, result: Mapping[str, Any], market_files: Sequence[tuple[str, str]] = ()) -> dict:
    meta = {
        "schema": FINAL_SCHEMA,
        "disclaimer": report.DISCLAIMER,
        "label": FINAL_LABEL,
        "not_tested": list(NOT_TESTED),
        "leverage_views": LEVERAGE_VIEWS_NOTE,
        "market_files": [[p, h] for p, h in sorted(market_files)],
        "date": pre.stamp,
        "period": {"name": "test", "start_utc": "2024-01-01T00:00:00Z", "end_utc_exclusive": "2026-11-01T00:00:00Z"},
        "family": {"dev_keys": list(report.DEFAULT_FAMILY), "m": len(report.DEFAULT_FAMILY),
                   "rule": "alive = dev_pass and test_sharpe > test_null_median (strict); report Req 12.5"},
        "rules": {"path": RULES_PATH, "sha256": pre.rules_sha256},
        "dev_report": {"path": DEV_REPORT_PATH, "sha256": pre.dev_report_sha256},
        "machine_dev": {"path": MACHINE_DEV_PATH, "sha256": pre.machine_dev_sha256},
        "git_head": pre.git_head,
        "constants": {"N_NULL": report.N_NULL, "REPORT_BASE_SEED": report.REPORT_BASE_SEED,
                      "MIN_SHIFT_DAYS": report.MIN_SHIFT_DAYS, "MAX_SHIFT_CORRELATION": report.MAX_SHIFT_CORRELATION,
                      "ANNUALISATION_DAYS": report.ANNUALISATION_DAYS, "SHARPE_DDOF": report.SHARPE_DDOF},
        "engine_costs": {"commission": engine.DEFAULT_COMMISSION, "slippage": engine.DEFAULT_SLIPPAGE,
                         "initial_equity": engine.DEFAULT_INITIAL_EQUITY},
        "versions": _versions(),
    }
    return {"meta": meta, **dict(result)}


def _dumps(obj: Any) -> bytes:
    return (json.dumps(obj, sort_keys=True, indent=1, allow_nan=False) + "\n").encode("utf-8")


def _write_new(target: Path, data: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with open(target, "xb") as fh:  # "x": never overwrite
        fh.write(data)


def write_final(root: Path, pre: Preflight, payload: Mapping[str, Any]) -> dict:
    """Write ``results/final-<date>.json`` then the record; returns the record (with its own sha256 added)."""
    rel = f"{RESULTS_DIR}/final-{pre.stamp}.json"
    data = _dumps(payload)
    record = {
        "schema": RECORD_SCHEMA,
        "path": rel,
        "sha256": _sha256(data),
        "git_head": pre.git_head,
        "rules": {"path": RULES_PATH, "sha256": pre.rules_sha256},
        "dev_report": {"path": DEV_REPORT_PATH, "sha256": pre.dev_report_sha256},
        "machine_dev": {"path": MACHINE_DEV_PATH, "sha256": pre.machine_dev_sha256},
        "market_files": [{"path": p, "sha256": h} for p, h in payload["meta"]["market_files"]],
        "versions": payload["meta"]["versions"],
        "date": pre.stamp,
    }
    rec = _dumps(record)
    if existing_final_files(root):  # re-checked right before writing
        raise FinalRefusal(4, "a final evaluation file appeared during the run; nothing was written")
    _write_new(root / rel, data)
    _write_new(root / RECORD_PATH, rec)
    return {**record, "record_path": RECORD_PATH, "record_sha256": _sha256(rec)}


def run_final(
    root: Path,
    *,
    date_text: Any,
    loader: Callable[[], FinalMarket],
    sky_fn: Callable[[Any], FinalSky] | None = None,
    git: Callable[[Path], GitState] | None = None,
    n_null: int = report.N_NULL,
    n_null_machine: int = report.N_NULL,
) -> dict:
    """Gates, sky, then ``loader()`` (the seal), the pinned statistics, and the two files. Owner flag: CLI."""
    from astral_autopsy import rules

    root = Path(root)
    sky_fn = real_sky if sky_fn is None else sky_fn
    git = git_state if git is None else git
    pre = preflight(root, date_text=date_text, git=git)
    rule_set = rules.parse_rule_file(pre.rules_text, source=RULES_PATH)
    rule_ids = [r.id for r in rule_set.rules]
    if sorted(rule_ids) != sorted(report.ASTROLOGER_RULE_IDS) or len(set(rule_ids)) != len(rule_ids):
        raise FinalRefusal(4, f"{RULES_PATH} holds rules {rule_ids!r}, not the pre-registered family rules")
    sky_in = sky_fn(rule_set)
    # The Astrologer's guard (like the Machine's drift guard), before any test-period market file is opened.
    astrologer_guard(sky_in, committed_astrologer_dev_codes(root, rule_ids))
    try:
        mkt = loader()
    except (market.MarketDataError, OSError, ValueError) as exc:
        raise FinalRefusal(3, f"test-period market data could not be loaded: {exc}") from None
    check_market_files(mkt.files)
    result = evaluate_final(rule_ids=rule_ids, dev_status=pre.dev_status, mkt=mkt, sky_in=sky_in,
                            machine_dev_codes=pre.machine_dev_codes, n_null=n_null, n_null_machine=n_null_machine)
    return write_final(root, pre, final_payload(pre, result, mkt.files))
