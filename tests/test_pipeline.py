"""End-to-end smoke test on the committed sample slice (2020-01-01 .. 2020-03-31).

market (data/sample) -> rules positions -> engine (spot and futures, 1x) -> report per-test
computation with a small null and an explicitly synthetic family.

Structure and invariants only. No Sharpe, p-value, return or price is asserted, printed or logged.
Every check is evaluated into a plain bool first and asserted with a message that carries no
result value, so that a failure report cannot leak one either. The gated development report
(`build_dev_report`, `dev-report`) is not run, and no Test-period Day is requested.

Entertainment and educational project. Not financial advice. Paper trading only.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from astral_autopsy import engine, market, report, rules

pytestmark = pytest.mark.slow  # builds a Sky context from the ephemeris (about 2 s per pipeline run)

UTC = timezone.utc
REPO = Path(__file__).resolve().parents[1]
SAMPLE_ROOT = REPO / "data" / "sample"
RULE_FILE = REPO / "rules" / "astrologer.yaml"
SAMPLE_START = datetime(2020, 1, 1, tzinfo=UTC)
SAMPLE_END = datetime(2020, 4, 1, tzinfo=UTC)  # exclusive
SAMPLE_DAYS = 91
SMOKE_N_NULL = 50
MODES = ("spot", "futures")
NULL_METHODS = ("circular_shift", "circular_shift_exhaustive", "degenerate_constant")
SHORT_ONLY_RULES = ("mercury-retrograde-short", "lunar-eclipse-bearish-window", "mars-saturn-hard-aspect-short")
VERDICT_KEYS = {
    "test_key", "oracle", "rule_id", "asset", "mode", "leverage", "period", "question", "dev", "null", "p", "k",
    "n_null", "beats", "rank_pct", "in_family", "p_holm", "holm_pass", "detection", "buy_and_hold", "untestable",
    "untestable_reason", "warnings", "status", "test_period", "alive",
}


def _key(rule_id: str, asset: str, mode: str) -> str:
    return report.test_key("astrologer", rule_id, asset, mode, 1, "dev", "direction")


def _synthetic_family(rule_ids: tuple[str, ...]) -> tuple[str, ...]:
    """A test-only family: every futures Test of this smoke run. Not the pre-registered DEFAULT_FAMILY."""
    return tuple(_key(r, a, "futures") for r in rule_ids for a in market.SYMBOLS)


def _run_pipeline(ephemeris) -> dict:
    """Load the sample, build positions, run the engine and the report. Returns everything, prints nothing."""
    text = RULE_FILE.read_text(encoding="utf-8")
    rule_set = rules.parse_rule_file(text, source="rules/astrologer.yaml")
    ohlcv, funding = {}, {}
    for sym in market.SYMBOLS:
        ohlcv[sym] = market.load_ohlcv(sym, SAMPLE_START, SAMPLE_END, data_root=SAMPLE_ROOT)
        events = market.load_funding(sym, SAMPLE_START, SAMPLE_END, data_root=SAMPLE_ROOT)
        funding[sym] = market.daily_funding(events, SAMPLE_START, SAMPLE_END)
    days = ohlcv[market.SYMBOLS[0]].index
    ctx = rules.build_sky_context(ephemeris, days, rule_set.rules)
    signals = {r.id: rules.positions(r, days, ctx) for r in rule_set.rules}
    rule_ids = tuple(r.id for r in rule_set.rules)
    family = _synthetic_family(rule_ids)

    runs: dict[tuple[str, str, str], engine.EngineResult] = {}
    verdicts: list[report.Verdict] = []
    curves: dict[tuple[str, str, str], np.ndarray] = {}
    for sym in market.SYMBOLS:
        for mode in MODES:
            cfg = engine.EngineConfig(mode=mode, leverage=1)
            bh = report.buy_and_hold(ohlcv[sym], funding[sym], cfg)
            mkt = engine.prepare_market(ohlcv[sym], funding[sym], cfg)
            for rid in rule_ids:
                frame = signals[rid].to_positions_frame()
                runs[(rid, sym, mode)] = engine.run(ohlcv[sym], frame, funding[sym], cfg)
                v = report.evaluate_rule(
                    oracle="astrologer", rule_id=rid, asset=sym, positions=signals[rid], ohlcv=ohlcv[sym],
                    funding=funding[sym], cfg=cfg, period="dev", n_null=SMOKE_N_NULL, family_size=len(family),
                    buy_and_hold=bh,
                )
                verdicts.append(v)
                codes = report.position_codes(frame, mode)
                curves[(rid, sym, mode)] = report.null_equity_curves(mkt, codes, cfg, v.null.offsets[:5])
    final, summary = report.apply_family(verdicts, family)
    return {
        "rule_set": rule_set, "days": days, "ohlcv": ohlcv, "funding": funding, "signals": signals,
        "rule_ids": rule_ids, "family": family, "runs": runs, "verdicts": final, "summary": summary,
        "curves": curves,
    }


@pytest.fixture(scope="module")
def pipeline(ephemeris) -> dict:
    return _run_pipeline(ephemeris)


@pytest.fixture(scope="module")
def pipeline_again(ephemeris) -> dict:
    return _run_pipeline(ephemeris)


def _verdict_json(v: report.Verdict) -> str:
    return json.dumps(v.to_dict(), sort_keys=True, allow_nan=False)


# --------------------------------------------------------------------------------------------- inputs


def test_sample_inputs_aligned(pipeline) -> None:
    days = pipeline["days"]
    ok_days = len(days) == SAMPLE_DAYS and days[0] == pd.Timestamp(SAMPLE_START) and str(days.tz) == "UTC"
    assert ok_days, "sample Days are not 2020-01-01 .. 2020-03-31 in UTC"
    assert days[-1] < pd.Timestamp(market.TEST_START), "the smoke test must stay inside the Development period"
    for sym in market.SYMBOLS:
        assert pipeline["ohlcv"][sym].index.equals(days), f"{sym}: OHLCV Days differ between symbols"
        assert pipeline["funding"][sym].index.equals(days), f"{sym}: daily funding Days differ from OHLCV Days"
        finite = bool(np.isfinite(pipeline["funding"][sym]["funding_rate_sum"].to_numpy()).all())
        assert finite, f"{sym}: daily funding has a non-finite value"


def test_rule_ids_match_report_list(pipeline) -> None:
    assert len(pipeline["rule_ids"]) == 5, "the pre-registered file holds five rules"
    same = tuple(pipeline["rule_ids"]) == report.ASTROLOGER_RULE_IDS
    assert same, "rule ids (in file order) differ from report.ASTROLOGER_RULE_IDS"


def test_positions_frames_match_engine_schema(pipeline) -> None:
    days = pipeline["days"]
    for rid, sig in pipeline["signals"].items():
        f = sig.to_positions_frame()
        ok = (
            f.index.equals(days)
            and list(f.columns) == ["position", "rule_id", "reason_event_id"]
            and set(f["position"].tolist()) <= set(engine.POSITIONS)
            and set(f["rule_id"].tolist()) == {rid}
            and all(x is None or isinstance(x, str) for x in f["reason_event_id"].tolist())
        )
        assert ok, f"{rid}: positions frame does not match the paper-engine schema"
        active = f["position"] != "FLAT"
        traced = all(isinstance(x, str) and x for x in f.loc[active, "reason_event_id"].tolist())
        assert traced, f"{rid}: an active Day has no reason_event_id"


# --------------------------------------------------------------------------------------------- engine


def test_engine_runs_structure(pipeline) -> None:
    days = pipeline["days"]
    T = len(days)
    for (rid, sym, mode), res in pipeline["runs"].items():
        where = f"{rid} {sym} {mode}"
        eq = res.equity.to_numpy()
        r = res.returns.to_numpy()
        shapes = len(eq) == T and len(r) == T - 1 and len(res.held) == T and len(res.ledger) == T
        assert shapes, f"{where}: equity/returns/held/ledger lengths do not match the Days"
        aligned = res.equity.index.equals(days) and res.returns.index.equals(days[1:]) and res.held.index.equals(days)
        assert aligned, f"{where}: result index is not aligned with the Days"
        assert bool(np.isfinite(eq).all() and np.isfinite(r).all()), f"{where}: NaN or infinite equity/returns"
        assert bool((eq >= 0).all()), f"{where}: negative equity"
        assert res.held.iloc[0] == "FLAT", f"{where}: Day 0 must be FLAT"
        if mode == "spot":
            spot_ok = "SHORT" not in set(res.held.tolist()) and res.liquidation is None
            assert spot_ok, f"{where}: spot mode held SHORT or was liquidated"
            assert bool((res.ledger["funding"].to_numpy() == 0.0).all()), f"{where}: spot mode charged funding"
        fills = res.fills
        if len(fills):
            next_open = bool(((fills["fill_day_utc"] - fills["decision_day_utc"]) == pd.Timedelta(days=1)).all())
            assert next_open, f"{where}: a fill is not at the open after its decision Day"
            ref_ok = bool(np.array_equal(fills["ref_price"].to_numpy(), res_open_at(pipeline, sym, fills)))
            assert ref_ok, f"{where}: a fill's reference price is not the fill Day's open"
        held_from_decisions = res.held.iloc[1:].tolist()
        decided = pipeline["signals"][rid].to_positions_frame()["position"].iloc[:-1].tolist()
        if mode == "spot":
            decided = ["FLAT" if x == "SHORT" else x for x in decided]
        if res.liquidation is None:
            assert held_from_decisions == decided, f"{where}: held position is not the previous Day's decision"


def res_open_at(pipeline: dict, sym: str, fills: pd.DataFrame) -> np.ndarray:
    return pipeline["ohlcv"][sym]["open"].reindex(pd.DatetimeIndex(fills["fill_day_utc"])).to_numpy()


def test_fast_path_equals_run_on_sample(pipeline) -> None:
    for (rid, sym, mode), res in pipeline["runs"].items():
        cfg = engine.EngineConfig(mode=mode)
        mkt = engine.prepare_market(pipeline["ohlcv"][sym], pipeline["funding"][sym], cfg)
        codes = report.position_codes(pipeline["signals"][rid], mode)
        same = bool(np.array_equal(engine.returns_fast(mkt, codes, cfg), res.returns.to_numpy()))
        assert same, f"{rid} {sym} {mode}: returns_fast differs from run"


# --------------------------------------------------------------------------------------------- report


def test_verdicts_cover_every_test(pipeline) -> None:
    keys = [v.test_key for v in pipeline["verdicts"]]
    expected = {_key(r, a, m) for r in pipeline["rule_ids"] for a in market.SYMBOLS for m in MODES}
    assert len(keys) == len(set(keys)) == 20, "expected 20 distinct Tests (5 rules x 2 assets x 2 modes)"
    assert set(keys) == expected, "verdict test keys differ from rule x asset x mode"


def test_verdict_invariants(pipeline) -> None:
    T = len(pipeline["days"])
    for v in pipeline["verdicts"]:
        key = v.test_key
        n = v.n_null
        nul = v.null
        counts_ok = (
            isinstance(v.k, int) and isinstance(n, int) and 0 <= v.k <= n <= SMOKE_N_NULL
            and n == nul.n_null == len(nul.sharpes) == len(nul.offsets) and v.beats == n - v.k
        )
        assert counts_ok, f"{key}: k, n_null, beats or null sizes are inconsistent"
        p_ok = 1.0 / (n + 1) <= v.p <= 1.0 and v.p == (v.k + 1) / (n + 1)
        assert p_ok, f"{key}: p is outside [1/(n_null+1), 1] or not (k+1)/(n_null+1)"
        assert nul.method in NULL_METHODS, f"{key}: unexpected null method"
        assert bool(np.isfinite(nul.sharpes).all()), f"{key}: NaN or infinite null Sharpe"
        offs = nul.offsets.tolist()
        offs_ok = len(set(offs)) == len(offs) and all(
            report.MIN_SHIFT_DAYS <= o <= T - report.MIN_SHIFT_DAYS for o in offs
        )
        assert offs_ok, f"{key}: drawn offsets are not distinct and admissible"
        untestable_ok = v.untestable == (nul.method == "degenerate_constant") and (n == 0) == v.untestable
        assert untestable_ok, f"{key}: untestable flag disagrees with the null method"
        if v.untestable:
            assert v.p == 1.0 and v.untestable_reason == "constant_positions", f"{key}: untestable Test is not p = 1"
        if v.mode == "spot" and v.rule_id in SHORT_ONLY_RULES:
            assert v.untestable, f"{key}: a SHORT-only rule in spot mode must be all-FLAT and untestable"
        dev = v.dev
        assert dev["n_days"] == T - 1, f"{key}: dev metrics are not over T - 1 Days"
        finite_dev = all(
            isinstance(dev[name], float) and np.isfinite(dev[name])
            for name in ("sharpe", "mean_daily_return", "sd_daily_return", "total_return", "max_drawdown")
        )
        assert finite_dev, f"{key}: a dev metric is NaN, infinite or not a float"
        assert dev["n_active"] == dev["n_long_days"] + dev["n_short_days"], f"{key}: active-Day counts disagree"
        if v.mode == "spot":
            assert dev["n_short_days"] == 0, f"{key}: spot mode counts SHORT Days"
        assert v.buy_and_hold is not None and v.buy_and_hold["label"] == "reference_only", f"{key}: buy-and-hold label"
        det = v.detection
        assert det.m == len(pipeline["family"]), f"{key}: detection limits use another family size"
        assert det.headline in ("permutation", "analytic", None), f"{key}: unexpected detection headline"


def test_family_and_status(pipeline) -> None:
    family = pipeline["family"]
    summary = pipeline["summary"]
    fam_ok = summary.keys == family and summary.m == len(family) and summary.family_complete and not summary.pending
    assert fam_ok, "synthetic family summary is inconsistent"
    assert family != report.DEFAULT_FAMILY, "the smoke test must not use the pre-registered family"
    for v in pipeline["verdicts"]:
        if v.test_key in family:
            ok = v.in_family and v.status in ("dev_pass", "dev_fail") and v.p_holm is not None
            ok = ok and v.p <= v.p_holm <= 1.0 and v.holm_pass == (v.status == "dev_pass")
        else:
            ok = (not v.in_family) and v.status == "descriptive" and v.p_holm is None and v.holm_pass is None
        assert ok, f"{v.test_key}: family membership, status or Holm fields are inconsistent"


def test_verdicts_json_serialisable_and_sealed(pipeline) -> None:
    for v in pipeline["verdicts"]:
        d = v.to_dict()
        text = json.dumps(d, sort_keys=True, allow_nan=False)
        assert set(d) == VERDICT_KEYS, f"{v.test_key}: verdict dict keys differ from the schema"
        assert json.loads(text) == d, f"{v.test_key}: JSON round trip changed the verdict"
        sealed = d["test_period"] == {"status": "sealed"} and d["alive"] is None
        assert sealed, f"{v.test_key}: the test_period block is not sealed"
        for word in ("cause of death", "alive, for now"):
            assert word not in text.lower(), f"{v.test_key}: verdict holds text; text belongs to seance"


def test_null_equity_curves_structure(pipeline) -> None:
    T = len(pipeline["days"])
    for (rid, sym, mode), cur in pipeline["curves"].items():
        v = next(x for x in pipeline["verdicts"] if x.test_key == _key(rid, sym, mode))
        n = min(5, v.n_null)
        ok = cur.shape == (n, T) and bool(np.isfinite(cur).all()) and bool((cur >= 0).all())
        ok = ok and (n == 0 or bool((cur[:, 0] == engine.DEFAULT_INITIAL_EQUITY).all()))
        assert ok, f"{rid} {sym} {mode}: cloud curves have the wrong shape, a NaN or a negative value"


# --------------------------------------------------------------------------------------------- determinism


def test_smoke_is_not_vacuous(pipeline) -> None:
    has_fills = any(len(res.fills) > 0 for res in pipeline["runs"].values())
    assert has_fills, "no engine run on the sample has a fill; the fill checks would be vacuous"
    has_null = any(v.n_null > 0 for v in pipeline["verdicts"])
    assert has_null, "every Test is degenerate; the null checks would be vacuous"
    futures_short = any(
        "SHORT" in set(res.held.tolist()) for (rid, sym, mode), res in pipeline["runs"].items() if mode == "futures"
    )
    assert futures_short, "no futures run holds SHORT; the futures path would be untested"


def test_pipeline_deterministic(pipeline, pipeline_again) -> None:
    a = [_verdict_json(v) for v in pipeline["verdicts"]]
    b = [_verdict_json(v) for v in pipeline_again["verdicts"]]
    same_verdicts = a == b
    assert same_verdicts, "verdicts differ between two runs"
    for key, res in pipeline["runs"].items():
        other = pipeline_again["runs"][key]
        same = (
            np.array_equal(res.equity.to_numpy(), other.equity.to_numpy())
            and np.array_equal(res.returns.to_numpy(), other.returns.to_numpy())
            and res.fills.equals(other.fills)
            and res.trades.equals(other.trades)
        )
        assert same, f"{key}: engine results differ between two runs"
    for rid, sig in pipeline["signals"].items():
        same = sig.to_positions_frame().equals(pipeline_again["signals"][rid].to_positions_frame())
        assert same, f"{rid}: positions differ between two runs"
