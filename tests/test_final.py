"""Tests of the single final evaluation (``final`` module and CLI subcommand). Synthetic data only.

No test loads, computes, prints or inspects any test-period market value: every price, funding rate,
position and feature below is generated here from a seeded Generator, on the calendar only. The real
loader (``final.load_test_market``) and the market loaders are patched to raise wherever a test could
reach them.
"""

from __future__ import annotations

import ast
import hashlib
import json
from dataclasses import replace
from pathlib import Path
from types import MappingProxyType

import numpy as np
import pandas as pd
import pytest

from astral_autopsy import cli, engine, final, machine, market, report
from astral_autopsy.engine import EngineConfig

REPO = Path(__file__).resolve().parents[1]
PKG = REPO / "src" / "astral_autopsy"
DATE = "2026-12-10"
HEAD = "0123456789abcdef0123456789abcdef01234567"
N_MACHINE = 3  # synthetic Machine null size (the pinned N = 1000 is the CLI's only value)

LAB = final.lab_days()
TEST = final.test_days()
N_DEV = len(LAB) - len(TEST)


# ---------------------------------------------------------------------------- synthetic inputs


def _ohlcv(days: pd.DatetimeIndex, seed: int) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    r = rng.normal(0.0, 0.03, len(days))
    close = 100.0 * np.exp(np.cumsum(r))
    open_ = np.r_[100.0, close[:-1]] * np.exp(rng.normal(0.0, 0.002, len(days)))
    hi = np.maximum(open_, close) * (1.0 + rng.uniform(0.0, 0.02, len(days)))
    lo = np.minimum(open_, close) * (1.0 - rng.uniform(0.0, 0.02, len(days)))
    return pd.DataFrame({"open": open_, "high": hi, "low": lo, "close": close, "volume": 1.0}, index=days.copy())


def _funding(days: pd.DatetimeIndex, seed: int) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    return pd.DataFrame({"funding_rate_sum": rng.normal(1e-4, 1e-4, len(days)), "n_events": 3}, index=days.copy())


def _fake_files() -> tuple[tuple[str, str], ...]:
    """Synthetic (path, sha256) of every expected month file: names from the calendar, hashes made up."""
    return tuple(sorted((f"{s}.zip", hashlib.sha256(s.encode()).hexdigest()) for s in final.expected_market_stems()))


def _fake_market() -> final.FinalMarket:
    return final.FinalMarket(
        ohlcv={a: _ohlcv(LAB, 11 + i) for i, a in enumerate(market.SYMBOLS)},
        funding={a: _funding(LAB, 21 + i) for i, a in enumerate(market.SYMBOLS)},
        files=_fake_files(),
    )


DEV = report.dev_days()


def _positions(rule_id: str, seed: int, short_only: bool = False, days: pd.DatetimeIndex = TEST) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    pos: list[str] = []
    while len(pos) < len(days):
        state = "SHORT" if short_only and rng.random() < 0.5 else rng.choice(["LONG", "FLAT", "SHORT"])
        if short_only and state == "LONG":
            state = "FLAT"
        pos += [str(state)] * int(rng.integers(5, 25))
    return pd.DataFrame({"position": pos[: len(days)], "rule_id": rule_id, "reason_event_id": None}, index=days.copy())


def _features(seed: int = 5) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    X = rng.random((len(LAB), len(machine.FEATURE_NAMES))).astype(np.float32)
    return pd.DataFrame(X, index=LAB.copy(), columns=list(machine.FEATURE_NAMES))


def _rule_ids() -> list[str]:
    from astral_autopsy import rules

    return [r.id for r in rules.parse_rule_file((REPO / final.RULES_PATH).read_text(), source=final.RULES_PATH).rules]


def _dev_positions(rid: str, i: int) -> pd.DataFrame:
    return _positions(rid, 300 + i, short_only=(i == 1), days=DEV)


def _fake_sky(rule_set) -> final.FinalSky:
    ids = [r.id for r in rule_set.rules]
    pos = {rid: _positions(rid, 100 + i, short_only=(i == 1)) for i, rid in enumerate(ids)}
    dev = {rid: _dev_positions(rid, i) for i, rid in enumerate(ids)}
    return final.FinalSky(positions=pos, X=_features(), dev_positions=dev)


def _fake_git(root: Path) -> final.GitState:
    return final.GitState(head=HEAD, dirty=())


def _dumps(obj) -> bytes:
    return (json.dumps(obj, sort_keys=True) + "\n").encode()


@pytest.fixture(scope="module")
def dev_codes() -> dict[str, list[int]]:
    """The 'committed' development-period walk-forward codes of the synthetic Machine (dev rows only)."""
    mkt = _fake_market()
    X = _features()
    out = {}
    for a in market.SYMBOLS:
        dev = mkt.ohlcv[a].iloc[:N_DEV]
        wf = machine.walk_forward(X.iloc[:N_DEV], machine.labels(dev))
        out[a] = [int(c) for c in wf.codes.tolist()]
    return out


def _make_root(tmp: Path, dev_codes, *, status: str = "dev_fail", rules_bytes: bytes | None = None,
               codes_override=None) -> Path:
    root = tmp
    (root / "rules").mkdir(parents=True, exist_ok=True)
    (root / "results").mkdir(parents=True, exist_ok=True)
    rb = (REPO / final.RULES_PATH).read_bytes() if rules_bytes is None else rules_bytes
    (root / final.RULES_PATH).write_bytes((REPO / final.RULES_PATH).read_bytes())
    mdev = _dumps({"machine": {a: {"walk_forward": {"codes": (codes_override or dev_codes)[a]}} for a in market.SYMBOLS}})
    (root / final.MACHINE_DEV_PATH).write_bytes(mdev)
    dev = {
        "meta": {"rules_path": final.RULES_PATH, "rules_sha256": hashlib.sha256(rb).hexdigest(),
                 "machine_source": {"path": final.MACHINE_DEV_PATH, "sha256": hashlib.sha256(mdev).hexdigest()}},
        "verdicts": [{"test_key": k, "status": status} for k in report.DEFAULT_FAMILY],
    }
    (root / final.DEV_REPORT_PATH).write_bytes(_dumps(dev))
    from astral_autopsy import export

    for i, rid in enumerate(_rule_ids()):
        rle = export.rle(report.position_codes(_dev_positions(rid, i), "futures"))
        for a in market.SYMBOLS:
            p = root / final.ASTRO_DEV_RUN.format(rule=rid, asset=a)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(_dumps({"dev": {"rule_positions": rle}, "test": {"status": "sealed"}}))
    return root


def _snapshot(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def _boom(*a, **k):
    raise AssertionError("a real market loader or the real sky was reached")


@pytest.fixture
def sealed(monkeypatch):
    """The real loader, the market loaders and the real sky all raise if reached."""
    for name in ("load_ohlcv", "load_funding", "resolve_data_root", "read_month_bytes", "daily_funding"):
        monkeypatch.setattr(market, name, _boom)
    monkeypatch.setattr(final, "load_test_market", _boom)
    monkeypatch.setattr(final, "real_sky", _boom)
    return monkeypatch


def _run(root: Path, **kw) -> dict:
    return final.run_final(root, date_text=DATE, loader=_fake_market, sky_fn=_fake_sky, git=_fake_git,
                           n_null_machine=N_MACHINE, **kw)


@pytest.fixture(scope="module")
def full_run(tmp_path_factory, dev_codes):
    root = _make_root(tmp_path_factory.mktemp("final-a"), dev_codes)
    mp = pytest.MonkeyPatch()
    for name in ("load_ohlcv", "load_funding", "resolve_data_root", "read_month_bytes"):
        mp.setattr(market, name, _boom)
    mp.setattr(final, "load_test_market", _boom)
    try:
        rec = _run(root)
    finally:
        mp.undo()
    return root, rec


# ---------------------------------------------------------------------------- refusal paths (CLI)


def _cli(root: Path, monkeypatch, argv: list[str]) -> int:
    monkeypatch.setattr(cli, "_FINAL_ROOT", root)
    return cli.main(["final", *argv])


def test_refuses_without_owner_flag(tmp_path, sealed, dev_codes, capsys):
    root = _make_root(tmp_path, dev_codes)
    before = _snapshot(root)
    assert _cli(root, sealed, ["--date", DATE]) == 2
    assert "refused" in capsys.readouterr().err
    assert _snapshot(root) == before


def test_refuses_abbreviated_owner_flag(tmp_path, sealed, dev_codes):
    root = _make_root(tmp_path, dev_codes)
    before = _snapshot(root)
    with pytest.raises(SystemExit) as exc:
        _cli(root, sealed, ["--i-am-the-owner", "--date", DATE])
    assert exc.value.code == 2
    assert _snapshot(root) == before


def test_refuses_missing_date(tmp_path, sealed, dev_codes):
    root = _make_root(tmp_path, dev_codes)
    with pytest.raises(SystemExit) as exc:
        _cli(root, sealed, [final.OWNER_FLAG])
    assert exc.value.code == 2


@pytest.mark.parametrize("bad", ["2026-13-01", "20261210", "2026-1-10", "2026-10-31", "today"])
def test_refuses_bad_date(tmp_path, sealed, dev_codes, bad):
    root = _make_root(tmp_path, dev_codes)
    before = _snapshot(root)
    sealed.setattr(final, "git_state", _boom)  # the date gate comes before git
    assert _cli(root, sealed, [final.OWNER_FLAG, "--date", bad]) == 2
    assert _snapshot(root) == before


@pytest.mark.parametrize("existing", [final.RECORD_PATH, "results/final-2026-12-03.json"])
def test_refuses_when_a_final_file_exists(tmp_path, sealed, dev_codes, existing):
    root = _make_root(tmp_path, dev_codes)
    (root / existing).write_text("{}\n")
    before = _snapshot(root)
    sealed.setattr(final, "git_state", _fake_git)
    assert _cli(root, sealed, [final.OWNER_FLAG, "--date", DATE]) == 4
    assert _snapshot(root) == before


def test_refuses_dirty_tree(tmp_path, sealed, dev_codes, capsys):
    root = _make_root(tmp_path, dev_codes)
    before = _snapshot(root)
    sealed.setattr(final, "git_state", lambda r: final.GitState(HEAD, ("?? stray.txt",)))
    assert _cli(root, sealed, [final.OWNER_FLAG, "--date", DATE]) == 4
    assert "not clean" in capsys.readouterr().err
    assert _snapshot(root) == before


def test_refuses_outside_a_git_repository(tmp_path, sealed, dev_codes):
    root = _make_root(tmp_path, dev_codes)  # a tmp dir is not a git work tree: the real git_state refuses
    before = _snapshot(root)
    assert _cli(root, sealed, [final.OWNER_FLAG, "--date", DATE]) == 4
    assert _snapshot(root) == before


def test_refuses_changed_rules(tmp_path, sealed, dev_codes, capsys):
    root = _make_root(tmp_path, dev_codes, rules_bytes=b"version: 1\n")  # dev report pins another sha256
    before = _snapshot(root)
    sealed.setattr(final, "git_state", _fake_git)
    assert _cli(root, sealed, [final.OWNER_FLAG, "--date", DATE]) == 4
    assert "sha256" in capsys.readouterr().err
    assert _snapshot(root) == before


@pytest.mark.parametrize("what", ["no_dev_report", "machine_sha", "family_status"])
def test_refuses_inconsistent_development_results(tmp_path, sealed, dev_codes, what):
    root = _make_root(tmp_path, dev_codes, status="pending" if what == "family_status" else "dev_fail")
    if what == "no_dev_report":
        (root / final.DEV_REPORT_PATH).unlink()
    if what == "machine_sha":
        (root / final.MACHINE_DEV_PATH).write_bytes(b'{"machine": {}}\n')
    before = _snapshot(root)
    sealed.setattr(final, "git_state", _fake_git)
    assert _cli(root, sealed, [final.OWNER_FLAG, "--date", DATE]) == 4
    assert _snapshot(root) == before


def test_gates_pass_then_the_sky_comes_before_any_loader(tmp_path, sealed, dev_codes):
    """With every gate passing, the CLI goes on to the sky (patched to raise here); nothing is written."""
    root = _make_root(tmp_path, dev_codes)
    before = _snapshot(root)
    sealed.setattr(final, "git_state", _fake_git)
    with pytest.raises(AssertionError, match="real market loader or the real sky"):
        _cli(root, sealed, [final.OWNER_FLAG, "--date", DATE])
    assert _snapshot(root) == before


# ---------------------------------------------------------------------------- the full synthetic run


def test_full_synthetic_run_writes_results_and_record(full_run):
    root, rec = full_run
    data = (root / rec["path"]).read_bytes()
    raw_rec = (root / final.RECORD_PATH).read_bytes()
    assert rec["path"] == f"results/final-{DATE}.json"
    assert hashlib.sha256(data).hexdigest() == rec["sha256"]
    assert hashlib.sha256(raw_rec).hexdigest() == rec["record_sha256"]
    on_disk = json.loads(raw_rec)
    assert on_disk["sha256"] == rec["sha256"] and on_disk["path"] == rec["path"]
    assert on_disk["git_head"] == HEAD and on_disk["date"] == DATE
    assert on_disk["rules"]["sha256"] == hashlib.sha256((REPO / final.RULES_PATH).read_bytes()).hexdigest()
    assert set(on_disk["versions"]) >= {"astral_autopsy", "numpy", "pandas", "sklearn", "python"}
    assert sorted(p.name for p in (root / "results").iterdir()) == sorted(
        ["final-record.json", f"final-{DATE}.json", Path(final.DEV_REPORT_PATH).name, Path(final.MACHINE_DEV_PATH).name])


def test_full_synthetic_run_content(full_run):
    root, rec = full_run
    d = json.loads((root / rec["path"]).read_text())
    tests = d["tests"]
    assert len(tests) == 5 * 2 * 2 + 2 * 2
    fam = [t for t in tests if t["in_family"]]
    assert sorted(t["dev_test_key"] for t in fam) == sorted(report.DEFAULT_FAMILY)
    assert all(t["mode"] == "futures" and t["leverage"] == 1 for t in fam)
    for t in tests:
        assert t["test_key"] == t["dev_test_key"].replace("|dev|", "|test|")
        assert not ({"p", "k", "p_holm", "holm_pass", "detection", "beats", "rank_pct"} & (set(t) | set(t["test"])))
        null = t["test"]["null"]
        if t["in_family"]:
            assert t["status"] == "dev_fail" and t["dev_pass"] is False and t["alive"] is False
        else:
            assert t["mode"] == "spot" and t["status"] == "descriptive" and t["alive"] is None
        assert t["test"]["metrics"]["n_days"] == len(TEST) - 1
        if t["oracle"] == "astrologer":
            assert null["method"] in ("circular_shift_exhaustive", "degenerate_constant")  # Req 12.6
            assert null["n_null"] <= len(TEST) - 2 * report.MIN_SHIFT_DAYS + 1
        else:
            assert null["method"] == "label_shuffle" and null["n_null"] == N_MACHINE
            assert null["details"]["continued_walk_forward"] is True
        if null["n_null"]:
            assert t["test"]["null_median"] == pytest.approx(float(np.median(null["sharpes"])), abs=0)
        E = t["test"]["equity"]
        assert len(E) == len(TEST) and E[0] == engine.DEFAULT_INITIAL_EQUITY
        assert E[-1] / E[0] - 1.0 == pytest.approx(t["test"]["metrics"]["total_return"], rel=1e-12, abs=1e-15)
        cloud = t["test"]["cloud"]
        assert cloud["n_curves"] == min(report.CLOUD_SAMPLE_SIZE, null["n_null"]) == len(cloud["curves"])
        assert cloud["day_index"][0] == 0 and cloud["day_index"][-1] == len(TEST) - 1
        assert all(len(c) == len(cloud["day_index"]) and c[0] == E[0] for c in cloud["curves"])
    assert any(t["test"]["null"]["method"] == "degenerate_constant" for t in tests)  # the SHORT-only rule in spot
    assert d["summary"] == {"family_m": 12, "n_dev_pass": 0, "n_alive": 0, "n_descriptive": 12}
    assert d["meta"]["git_head"] == HEAD and d["meta"]["period"]["name"] == "test"
    for a in market.SYMBOLS:
        assert d["machine"][a]["first_test_model"] == "wf-2024-01"
        assert d["machine"][a]["models_test_period"] == 34


def test_second_run_is_refused(full_run, sealed):
    root, _ = full_run
    before = _snapshot(root)
    with pytest.raises(final.FinalRefusal) as exc:
        _run(root)
    assert exc.value.code == 4
    assert _snapshot(root) == before


def test_determinism_identical_bytes(full_run, tmp_path, dev_codes, sealed):
    root_a, rec_a = full_run
    root_b = _make_root(tmp_path, dev_codes)
    rec_b = _run(root_b)
    assert rec_a == rec_b
    assert (root_a / rec_a["path"]).read_bytes() == (root_b / rec_b["path"]).read_bytes()
    assert (root_a / final.RECORD_PATH).read_bytes() == (root_b / final.RECORD_PATH).read_bytes()


def test_prefix_mismatch_writes_nothing(tmp_path, dev_codes, sealed):
    bad = {a: list(c) for a, c in dev_codes.items()}
    i = next(i for i, c in enumerate(bad["ETHUSDT"]) if c != 0)
    bad["ETHUSDT"][i] = -bad["ETHUSDT"][i]
    root = _make_root(tmp_path, dev_codes, codes_override=bad)
    before = _snapshot(root)
    with pytest.raises(final.FinalRefusal) as exc:
        final.run_final(root, date_text=DATE, loader=_fake_market, sky_fn=_fake_sky, git=_fake_git,
                        n_null=5, n_null_machine=1)
    assert exc.value.code == 6
    assert _snapshot(root) == before


# ---------------------------------------------------------------------------- alive


def test_alive_strictness():
    assert report.alive(True, 0.5000001, 0.5) is True
    assert report.alive(True, 0.5, 0.5) is False  # a tie is not above the median
    assert report.alive(True, -0.1, 0.0) is False
    assert report.alive(False, 9.0, -9.0) is False


def test_block_alive_uses_the_test_null_median():
    days = pd.date_range("2021-01-01", periods=200, freq="D", tz="UTC", name="ts_utc").as_unit("ns")
    ohlcv, fund = _ohlcv(days, 3), _funding(days, 4)
    pos = _positions("mercury-retrograde-short", 9)
    pos = pd.DataFrame({"position": pos["position"].to_numpy()[:200], "rule_id": "mercury-retrograde-short",
                        "reason_event_id": None}, index=days.copy())
    v = report.evaluate_rule(oracle="astrologer", rule_id="mercury-retrograde-short", asset="BTCUSDT", positions=pos,
                             ohlcv=ohlcv, funding=fund, cfg=EngineConfig(mode="futures"), period="test", n_null=50)
    key = report.test_key("astrologer", "mercury-retrograde-short", "BTCUSDT", "futures", 1, "dev", "direction")
    med = float(np.median(v.null.sharpes))
    for sharpe, expect in ((med, False), (np.nextafter(med, np.inf), True), (med - 1.0, False)):
        vv = replace(v, dev=MappingProxyType({**dict(v.dev), "sharpe": float(sharpe)}))
        assert final._block(vv, dev_key=key, dev_status={key: "dev_pass"})["alive"] is expect
        assert final._block(vv, dev_key=key, dev_status={key: "dev_fail"})["alive"] is False


# ---------------------------------------------------------------------------- the seal (AST)


def _enclosing(tree: ast.AST) -> dict[ast.AST, str]:
    """Node -> name of its innermost enclosing function ('<module>' at top level)."""
    owner: dict[ast.AST, str] = {}

    def visit(node: ast.AST, name: str) -> None:
        for child in ast.iter_child_nodes(node):
            inner = child.name if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) else name
            owner[child] = inner
            visit(child, inner)

    visit(tree, "<module>")
    return owner


def _calls_with_unseal_true() -> list[tuple[str, str]]:
    """Every ``unseal_test=`` keyword whose value is not the literal False, and every 'unseal_test' dict key."""
    found = []
    for f in sorted(PKG.glob("*.py")):
        tree = ast.parse(f.read_text(encoding="utf-8"))
        owner = _enclosing(tree)
        for node in ast.walk(tree):
            if isinstance(node, ast.keyword) and node.arg == "unseal_test":
                if not (isinstance(node.value, ast.Constant) and node.value.value is False):
                    found.append((f.name, owner[node]))
            if isinstance(node, ast.Dict) and any(isinstance(k, ast.Constant) and k.value == "unseal_test"
                                                  for k in node.keys):
                found.append((f.name, owner[node]))
    return found


def test_ast_seal_is_lifted_in_one_function_only():
    """The Seal is lifted in exactly three functions (the third, ``menu.load_test_block_market``, is the menu's
    gated test-period block, menu Requirement 14.2), all after the final evaluation: ``final.load_test_market``
    (this module's single run) and ``vigil_store.load_prelive_sources`` (the Vigil's Pre-live loader, vigil
    Requirement 3.3, gated on the final evaluation record). Nothing else, anywhere in the package."""
    calls = _calls_with_unseal_true()
    assert sorted(set(calls)) == [("final.py", "load_test_market"), ("menu.py", "load_test_block_market"),
                                  ("vigil_store.py", "load_prelive_sources")]
    assert calls.count(("menu.py", "load_test_block_market")) == 2  # menu Req 14.2: candles and funding
    assert calls.count(("final.py", "load_test_market")) == 2  # load_ohlcv and load_funding
    assert calls.count(("vigil_store.py", "load_prelive_sources")) == 1  # klines only, no sealed funding


def test_ast_only_the_final_subcommand_calls_the_loader():
    refs = []
    for f in sorted(PKG.glob("*.py")):
        tree = ast.parse(f.read_text(encoding="utf-8"))
        owner = _enclosing(tree)
        for node in ast.walk(tree):
            name = node.attr if isinstance(node, ast.Attribute) else node.id if isinstance(node, ast.Name) else None
            if name == "load_test_market":
                refs.append((f.name, owner[node]))
    # The lambda inside _cmd_final is the only reference (the def itself is not a Name).
    assert sorted(set(refs)) == [("cli.py", "_cmd_final")]
    # No test calls it: test files only patch it (monkeypatch.setattr with the string name).
    for f in sorted((REPO / "tests").glob("test_*.py")):
        tree = ast.parse(f.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                fn = node.func
                name = fn.attr if isinstance(fn, ast.Attribute) else fn.id if isinstance(fn, ast.Name) else None
                assert name != "load_test_market", f"{f.name} calls load_test_market"


def test_paths_match_the_export_config():
    from astral_autopsy import export

    assert final.DEV_REPORT_PATH == export.DEFAULT_BUILD_CONFIG.reference_report
    assert final.MACHINE_DEV_PATH == export.DEFAULT_BUILD_CONFIG.machine_results
    assert final.RULES_PATH == export.DEFAULT_BUILD_CONFIG.rules_path
    assert final.CLOUD_STEP_DAYS == export.DEFAULT_BUILD_CONFIG.cloud_step_days


def test_days_are_the_pinned_periods():
    assert len(LAB) == 2496 and len(TEST) == 1035 and N_DEV == 1461
    assert LAB[N_DEV] == pd.Timestamp(market.TEST_START) and TEST[0] == pd.Timestamp(market.TEST_START)
    assert report.dev_days().equals(LAB[:N_DEV])


# ---------------------------------------------------------------------------- the continued walk-forward


def test_continued_walk_forward_matches_development_prefix():
    mkt = _fake_market()
    X = _features()
    a = "BTCUSDT"
    y_full = machine.labels(mkt.ohlcv[a])
    y_dev = machine.labels(mkt.ohlcv[a].iloc[:N_DEV])
    wf_full = machine.walk_forward(X, y_full)
    wf_dev = machine.walk_forward(X.iloc[:N_DEV], y_dev)
    assert len(wf_dev.trees) == 36 and len(wf_full.trees) == 36 + 34
    for f in ("codes", "strength", "leaf"):
        assert np.array_equal(getattr(wf_full, f)[:N_DEV], getattr(wf_dev, f)), f
    assert wf_full.model_ids()[:N_DEV] == wf_dev.model_ids()
    # Every test-period model trains only on rows t <= m_M - 2 (labels known at its first decision).
    for r in wf_full.plan:
        assert r.train_last == r.decide_first - machine.LABEL_LAG_DAYS
    U = np.array([machine.ROTATION_U_MIN, 500_000])
    n_full, _ = machine.null_codes(X, y_full, U)
    n_dev, _ = machine.null_codes(X.iloc[:N_DEV], y_dev, U)
    assert np.array_equal(n_full[:, :N_DEV], n_dev)


def test_label_shuffle_null_period_slice_cuts_draws_to_the_period():
    mkt = _fake_market()
    X = _features()
    a = "ETHUSDT"
    y = machine.labels(mkt.ohlcv[a])
    wf = machine.walk_forward(X, y)
    cut = slice(N_DEV, len(LAB))
    cfg = EngineConfig(mode="futures")
    m = engine.prepare_market(mkt.ohlcv[a].iloc[cut], mkt.funding[a].iloc[cut], cfg)
    key = report.test_key("machine", "machine", a, "futures", 1, "test", "direction")
    fn = report.label_shuffle_null(X, y, real_codes=np.asarray(wf.codes), period_slice=cut)
    res = fn(np.asarray(wf.codes)[cut], m, cfg, key, n_null=2)
    U = machine.rotation_numerators(np.random.default_rng(report.test_seed_sequence(key)), 2)
    assert np.array_equal(res.offsets, U)
    null, _ = machine.null_codes(X, y, U)
    expect = report.sharpe(engine.returns_fast(m, np.ascontiguousarray(null[:, cut]), cfg))
    assert np.array_equal(res.sharpes, expect)
    with pytest.raises(ValueError):
        fn(np.asarray(wf.codes), m, cfg, key, n_null=2)  # full-length codes are not the period's codes


# ---------------------------------------------------------------------------- market files in the record


def test_record_lists_every_market_file_with_its_sha256(full_run):
    root, rec = full_run
    on_disk = json.loads((root / final.RECORD_PATH).read_bytes())
    want = [{"path": p, "sha256": h} for p, h in _fake_files()]
    assert on_disk["market_files"] == want == rec["market_files"]
    stems = final.expected_market_stems()
    # 2 datasets x 2 symbols x 82 months (2020-01..2026-10); funding needs no 2019-12 file (outside the lab)
    assert len(stems) == 2 * 2 * 82 and len(set(stems)) == len(stems)
    d = json.loads((root / rec["path"]).read_text())
    assert d["meta"]["market_files"] == [[p, h] for p, h in _fake_files()]


@pytest.mark.parametrize("what", ["empty", "missing_one", "bad_hash"])
def test_incomplete_market_file_list_writes_nothing(tmp_path, dev_codes, sealed, what):
    files = list(_fake_files())
    if what == "empty":
        files = []
    elif what == "missing_one":
        files = files[1:]
    else:
        files[0] = (files[0][0], "XYZ")
    root = _make_root(tmp_path, dev_codes)
    before = _snapshot(root)

    def loader():
        m = _fake_market()
        return final.FinalMarket(ohlcv=m.ohlcv, funding=m.funding, files=tuple(files))

    with pytest.raises(final.FinalRefusal) as exc:
        final.run_final(root, date_text=DATE, loader=loader, sky_fn=_fake_sky, git=_fake_git, n_null=5,
                        n_null_machine=1)
    assert exc.value.code == 3
    assert _snapshot(root) == before


def _write_month(root: Path, dataset: str, sym: str, ym: tuple[int, int], body: bytes, good: bool = True) -> None:
    folder, kind = market.DATASETS[dataset]
    name = f"{sym}-{kind}-{ym[0]:04d}-{ym[1]:02d}.csv"
    p = root / folder / sym / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(body)
    digest = hashlib.sha256(body if good else b"other").hexdigest()
    (p.parent / (name + ".CHECKSUM")).write_text(f"{digest}  {name}\n")


def test_market_file_manifest_verifies_checksums_on_a_synthetic_tree(tmp_path):
    """Development months only, dummy bytes: the manifest hashes and checks, it never parses."""
    from datetime import datetime, timezone

    t0, t1 = datetime(2020, 1, 1, tzinfo=timezone.utc), datetime(2020, 3, 1, tzinfo=timezone.utc)
    for dataset in market.DATASETS:
        for sym in market.SYMBOLS:
            for ym in market.plan_months(t0, t1, dataset):
                _write_month(tmp_path, dataset, sym, ym, f"{dataset} {sym} {ym}".encode())
    got = final.market_file_manifest(tmp_path, t0, t1)
    assert len(got) == 2 * 2 * 2 and [p for p, _ in got] == sorted(p for p, _ in got)
    for p, h in got:
        assert h == hashlib.sha256((tmp_path / p).read_bytes()).hexdigest()
    _write_month(tmp_path, "klines", "ETHUSDT", (2020, 2), b"tampered", good=False)
    with pytest.raises(market.ChecksumError):
        final.market_file_manifest(tmp_path, t0, t1)


def test_ast_market_file_manifest_is_used_only_by_the_loader():
    refs = []
    for f in sorted(PKG.glob("*.py")):
        tree = ast.parse(f.read_text(encoding="utf-8"))
        owner = _enclosing(tree)
        for node in ast.walk(tree):
            name = node.attr if isinstance(node, ast.Attribute) else node.id if isinstance(node, ast.Name) else None
            if name == "market_file_manifest":
                refs.append((f.name, owner[node]))
    assert sorted(set(refs)) == [("final.py", "load_test_market")]


# ---------------------------------------------------------------------------- the Astrologer's guard


def test_astrologer_guard_mismatch_exits_6_before_any_loader(tmp_path, dev_codes, sealed):
    root = _make_root(tmp_path, dev_codes)
    before = _snapshot(root)
    ids = _rule_ids()

    def drifted_sky(rule_set):
        s = _fake_sky(rule_set)
        dev = dict(s.dev_positions)
        f = dev[ids[2]].copy()
        f.iloc[700, f.columns.get_loc("position")] = "SHORT" if f["position"].iloc[700] != "SHORT" else "LONG"
        dev[ids[2]] = f
        return replace(s, dev_positions=dev)

    with pytest.raises(final.FinalRefusal) as exc:
        final.run_final(root, date_text=DATE, loader=_boom, sky_fn=drifted_sky, git=_fake_git, n_null=5,
                        n_null_machine=1)
    assert exc.value.code == 6 and ids[2] in str(exc.value)
    assert _snapshot(root) == before


def test_astrologer_guard_without_dev_positions_exits_6(tmp_path, dev_codes, sealed):
    root = _make_root(tmp_path, dev_codes)
    before = _snapshot(root)
    with pytest.raises(final.FinalRefusal) as exc:
        final.run_final(root, date_text=DATE, loader=_boom, git=_fake_git, n_null=5, n_null_machine=1,
                        sky_fn=lambda rs: replace(_fake_sky(rs), dev_positions=None))
    assert exc.value.code == 6
    assert _snapshot(root) == before


def test_astrologer_guard_passes_on_equal_positions(tmp_path, dev_codes):
    root = _make_root(tmp_path, dev_codes)
    ids = _rule_ids()
    committed = final.committed_astrologer_dev_codes(root, ids)
    sky_in = _fake_sky(type("RS", (), {"rules": [type("R", (), {"id": r})() for r in ids]})())
    final.astrologer_guard(sky_in, committed)  # no exception
    assert all(len(c) == len(DEV) for c in committed.values())


def test_committed_codes_must_agree_between_assets(tmp_path, dev_codes):
    root = _make_root(tmp_path, dev_codes)
    ids = _rule_ids()
    p = root / final.ASTRO_DEV_RUN.format(rule=ids[0], asset="ETHUSDT")
    p.write_bytes(_dumps({"dev": {"rule_positions": [[0, len(DEV), 0]]}}))
    with pytest.raises(final.FinalRefusal) as exc:
        final.committed_astrologer_dev_codes(root, ids)
    assert exc.value.code == 4


# ---------------------------------------------------------------------------- leverage views (display only)


def test_leverage_views_are_descriptive_engine_runs(full_run):
    root, rec = full_run
    d = json.loads((root / rec["path"]).read_text())
    for t in d["tests"]:
        test = t["test"]
        if t["mode"] == "spot":
            assert "leverage_views" not in test
            continue
        assert sorted(test["leverage_views"]) == ["2", "3"]
        for L, v in test["leverage_views"].items():
            assert set(v) == {"equity", "metrics", "liquidation"}  # no null, no p, no verdict field
            E = v["equity"]
            assert len(E) == len(TEST) and E[0] == engine.DEFAULT_INITIAL_EQUITY and min(E) >= 0.0
            assert E[-1] / E[0] - 1.0 == pytest.approx(v["metrics"]["total_return"], rel=1e-12, abs=1e-15)
            if v["liquidation"] is not None:
                assert v["liquidation"]["day"] >= "2024-01-01" and E[-1] == 0.0
        # the 1x run of the same block is the verdict run; the views never change alive
        assert test["equity"][0] == engine.DEFAULT_INITIAL_EQUITY
    assert "leverage_views" in d["meta"] and "never part of a verdict" in d["meta"]["leverage_views"]
