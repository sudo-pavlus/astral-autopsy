"""Tests of the menu of beliefs (``menu`` module, spec .kiro/specs/menu). Offline and synthetic.

The committed rules/menu.yaml is only parsed (no prices). Every price, funding rate and sky activity
below is generated here from a seeded Generator; no test reaches a market loader. The astronomy
cross-checks at the end use the real ephemeris on development dates only (sky, no prices).
"""

from __future__ import annotations

import hashlib
import inspect
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from astral_autopsy import engine, market, menu, report, rules
from astral_autopsy.engine import EngineConfig

REPO = Path(__file__).resolve().parents[1]
MENU_TEXT = (REPO / menu.MENU_PATH).read_text(encoding="utf-8")
UTC = "UTC"


def _days(start: str, n: int) -> pd.DatetimeIndex:
    return pd.date_range(start, periods=n, freq="D", tz=UTC, name="ts_utc").as_unit("ns")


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


def _act(active: np.ndarray) -> menu.StateActivity:
    a = np.asarray(active, dtype=bool)
    none = np.array([None] * a.size, dtype=object)
    return menu.StateActivity(a, none.copy(), none.copy())


def _random_activity(spec: menu.MenuSpec, n: int, seed: int = 1) -> dict[str, menu.StateActivity]:
    rng = np.random.default_rng(seed)
    out = {}
    for s in spec.states:
        if s.complement_of is not None:
            out[s.id] = _act(~out[s.complement_of].active)
        else:
            runs, a = [], []
            while len(a) < n:
                a += [bool(rng.random() < 0.5)] * int(rng.integers(2, 20))
            out[s.id] = _act(np.array(a[:n]))
    return out


SPEC = menu.parse_menu_file(MENU_TEXT)

# ---------------------------------------------------------------------------- strict parsing (Req 1, 2)


def test_committed_menu_file_parses_strictly():
    assert SPEC.version == 1 and SPEC.preregistered_on == "2026-12-03"
    assert SPEC.n_null == 500 and SPEC.orb_deg == 3.0 and SPEC.min_active_days == 10
    assert SPEC.mappings == menu.MAPPINGS
    assert len(SPEC.states) == 42 and len({s.id for s in SPEC.states}) == 42
    assert [s.id for s in SPEC.states if s.complement_of] == ["waning-moon", "dark-moon", "mercury-direct"]
    assert [s.body for s in SPEC.states if s.shape == "retrograde"] == list(menu.RETRO_BODIES)
    groups = [s.group for s in SPEC.states]
    assert groups == ["moon"] * 10 + ["mercury"] * 3 + ["planets"] * 7 + ["eclipses"] + ["aspects"] * 7 \
        + ["sun_signs"] * 7 + ["moon_signs"] * 7
    for s in SPEC.states:
        assert s.shape == "retrograde" or all(w.position == "LONG" for w in s.windows)


def test_orb_matches_the_astrologer_file_read_only():
    rs = rules.parse_rule_file((REPO / "rules" / "astrologer.yaml").read_text(encoding="utf-8"))
    assert SPEC.orb_deg == rs.orb_deg
    for s in SPEC.states:
        for w in s.windows:
            if isinstance(w, rules.AspectWindow):
                assert w.orb_deg == SPEC.orb_deg


def test_loader_choices_spelled_in_the_file():
    st_ = SPEC.state("mercury-stations").windows[0]
    assert isinstance(st_, rules.AroundWindow) and st_.event == rules.EventSpec("mercury_retrograde", None)
    assert (st_.days_before, st_.days_after) == (3, 3)
    ecl = SPEC.state("lunar-eclipse-window").windows[0]
    assert ecl.event == rules.EventSpec("lunar_eclipse", None)
    sf = SPEC.state("sun-fire").windows
    assert [(w.start.subtype, w.end.subtype) for w in sf] == [("aries", "taurus"), ("leo", "virgo"),
                                                               ("sagittarius", "capricorn")]
    vj = SPEC.state("venus-jupiter-harmonious").windows[0]
    assert vj.bodies == ("jupiter", "venus") and vj.angles == (60.0, 120.0)


def _mutate(old: str, new: str) -> str:
    assert MENU_TEXT.count(old) >= 1, old
    return MENU_TEXT.replace(old, new, 1)


@pytest.mark.parametrize("old,new,needle", [
    ("n_null: 500\n", "n_null: 500\nextra: 1\n", "unknown key"),
    ("n_null: 500\n", "", "missing key"),
    ("orb_deg: 3.0\n", "orb_deg: 3.0\norb_deg: 3.0\n", "duplicate key"),
    ("retrograde: venus", "retrograde: mercury", "not allowed"),
    ("retrograde: venus", "retrograde: venus\n    complement_of: nowhere", "earlier state"),
    ("subtype: first_quarter}, to: {kind: moon_phase, subtype: full}}",
     "subtype: first_quarter}, to: {kind: moon_phase, subtype: fool}}", "not allowed"),
    ("angles: [0]}\n  - id: venus-jupiter-harmonious", "angles: [45]}\n  - id: venus-jupiter-harmonious", "not allowed"),
    ("days_before: 1, days_after: 1}", "days_before: 1, days_after: 1, position: LONG}", "unknown key"),
    ("mappings: [long-in, short-in, long-in-short-out, short-in-long-out]",
     "mappings: [short-in, long-in, long-in-short-out, short-in-long-out]", "in this order"),
    ("  - id: waning-moon\n", "  - id: waxing-moon\n", "duplicate state id"),
    ("    retrograde: mars\n", "    retrograde: mars\n    while_aspect: {bodies: [mars, saturn], angles: [0]}\n",
     "exactly one definition shape"),
])
def test_strict_loader_rejects_with_the_path(old, new, needle):
    with pytest.raises(menu.MenuFileError, match=needle):
        menu.parse_menu_file(_mutate(old, new))


# ---------------------------------------------------------------------------- grid (Req 4)


def test_grid_count_and_unavailable_rules_on_the_real_spec():
    g = menu.grid(SPEC, _random_activity(SPEC, 1461))
    assert g.n_keys == 672 == 42 * 4 * 2 * 2
    assert len(g.combos) == 480 and len(g.unavailable) == 192
    codes = [v["code"] for v in g.unavailable.values()]
    assert codes.count("spot_never_holds") == 84 and codes.count("spot_same_as") == 84 and codes.count("same_as") == 24
    keys = {c.key for c in g.combos}
    assert not keys & set(g.unavailable) and len(keys | set(g.unavailable)) == 672
    assert [c.id for c in g.combos] == [f"c{i:03d}" for i in range(1, 481)]
    assert g.combos[0].key == "waxing-moon|long-in|BTCUSDT|spot" and g.combos[1].key == "waxing-moon|long-in|BTCUSDT|futures"
    u = g.unavailable
    assert u["waning-moon|long-in-short-out|ETHUSDT|futures"] == {"code": "same_as",
                                                                 "same_as": "waxing-moon|short-in-long-out|ETHUSDT|futures"}
    assert u["waning-moon|long-in|BTCUSDT|spot"]["same_as"] == "waxing-moon|short-in-long-out|BTCUSDT|spot"
    assert u["dark-moon|short-in-long-out|BTCUSDT|spot"]["same_as"] == "bright-moon|long-in|BTCUSDT|spot"
    assert u["mars-retrograde|long-in-short-out|BTCUSDT|spot"]["code"] == "spot_same_as"
    assert "waning-moon|long-in|BTCUSDT|futures" in keys and "mercury-direct|short-in|ETHUSDT|futures" in keys
    for k, v in u.items():
        if v["same_as"] is not None:
            assert v["same_as"] in keys or v["code"] == "spot_same_as"


def test_too_rare_too_common_and_code_equality():
    act = _random_activity(SPEC, 400)
    rare = np.zeros(400, dtype=bool)
    rare[100:105] = True
    act["jupiter-saturn-conjunction"] = _act(rare)
    act["pluto-retrograde"] = _act(~rare)  # too common
    act["neptune-retrograde"] = _act(act["uranus-retrograde"].active.copy())  # a duplicate of an earlier state
    g = menu.grid(SPEC, act)
    u = g.unavailable
    assert u["jupiter-saturn-conjunction|long-in|BTCUSDT|futures"]["code"] == "too_rare"
    assert u["jupiter-saturn-conjunction|short-in|BTCUSDT|spot"]["code"] == "spot_never_holds"  # checked first
    assert u["pluto-retrograde|short-in-long-out|ETHUSDT|futures"]["code"] == "too_common"
    assert u["neptune-retrograde|long-in|BTCUSDT|futures"] == {"code": "same_as",
                                                              "same_as": "uranus-retrograde|long-in|BTCUSDT|futures"}
    assert len(g.combos) + len(u) == 672


def test_wrong_complement_raises():
    act = _random_activity(SPEC, 100)
    bad = act["waxing-moon"].active.copy()
    act["waning-moon"] = _act(bad)
    with pytest.raises(menu.MenuError, match="complement_of"):
        menu.check_complements(SPEC, act)


@settings(max_examples=40, deadline=None)
@given(st.lists(st.booleans(), min_size=2, max_size=60))
def test_prop_mapping_positions_and_spot_never_short(bits):
    days = _days("2021-03-01", len(bits))
    act = _act(np.array(bits))
    for mp, (on, off) in menu.MAPPING_POSITIONS.items():
        c = menu.ComboDef("k", "c001", "s", mp, "BTCUSDT", "futures")
        sig = menu.positions(c, act, days)
        want = [on if b else off for b in bits]
        assert sig.frame["position"].tolist() == want
        assert np.array_equal(report.position_codes(sig, "futures"), menu.decision_codes(act, mp, "futures"))
        spot = menu.decision_codes(act, mp, "spot")
        assert spot.min() >= 0 and np.array_equal(spot, report.position_codes(sig, "spot"))


@settings(max_examples=40, deadline=None)
@given(st.lists(st.booleans(), min_size=2, max_size=60))
def test_prop_complement_table(bits):
    a = _act(np.array(bits))
    b = _act(~np.array(bits))
    for (mp, mode), other in menu._COMPLEMENT_SAME_AS.items():
        assert np.array_equal(menu.decision_codes(b, mp, mode), menu.decision_codes(a, other, mode))


# ---------------------------------------------------------------------------- hand-checked states on a synthetic sky


def _ev(kind, subtype, ts, eid):
    return SimpleNamespace(kind=kind, subtype=subtype, ts_utc=pd.Timestamp(ts).to_pydatetime(), event_id=eid)


def _synthetic_ctx(events):
    t0 = int(pd.Timestamp("2018-01-01", tz=UTC).timestamp())
    return rules.SkyContext(ephemeris=None, span_start_s=t0, span_end_s=t0 + 10 * 365 * 86400, pairs=(), orb=3.0,
                            events=tuple(events), event_index=rules._index_events(events), grid_start_s=t0, lons={})


def test_hand_checked_moon_states_on_a_synthetic_sky(monkeypatch):
    # The From-to cross-check evaluates the real instant functions, which need an ephemeris; it is a no-op here.
    monkeypatch.setattr(rules, "_crosscheck", lambda *a, **k: None)
    ev = [_ev("moon_phase", "full", "2019-12-27T00:00:00Z", "full-a"),
          _ev("moon_phase", "new", "2020-01-03T12:00:00Z", "new-a"),
          _ev("moon_phase", "full", "2020-01-10T06:00:00Z", "full-b"),
          _ev("moon_phase", "new", "2020-01-17T00:00:00Z", "new-b")]
    days = _days("2020-01-01", 20)
    sub = menu.MenuSpec("t", 1, "2026-12-03", 5, 3.0, 1, menu.MAPPINGS,
                        tuple(s for s in SPEC.states if s.id in ("waxing-moon", "waning-moon", "new-moon-days")))
    act = menu.state_activity(sub, _synthetic_ctx(ev), days, {})
    wax = act["waxing-moon"].active
    # Day d is decided at 00:00 UTC of d+1: active from 01-03 (new at 12:00) until 01-09; 01-16 decides at the
    # exact New Moon instant 01-17 00:00, which counts (event ts <= instant).
    want = [d in range(2, 9) or d >= 15 for d in range(20)]
    assert wax.tolist() == want
    assert act["waning-moon"].active.tolist() == [not w for w in want]
    assert act["waxing-moon"].in_reason[2] == "new-a" and act["waxing-moon"].out_reason[10] == "full-b"
    nm = act["new-moon-days"].active
    assert np.flatnonzero(nm).tolist() == [1, 2, 14, 15, 16]  # |instant - New Moon| <= 24 h, ends included
    c = menu.ComboDef("waxing-moon|long-in-short-out|BTCUSDT|futures", "c001", "waxing-moon", "long-in-short-out",
                      "BTCUSDT", "futures")
    sig = menu.positions(c, act["waxing-moon"], days)
    assert sig.frame["position"].tolist()[:4] == ["SHORT", "SHORT", "LONG", "LONG"]
    assert sig.frame["reason_event_id"].tolist()[0] == "full-a" and sig.rule_id == "menu-waxing-moon-long-in-short-out"


def test_retrograde_backward_difference_with_wrap():
    days = _days("2022-01-01", 6)
    lons = np.array([358.0, 359.0, 0.5, 359.8, 359.1, 0.3, 1.0])  # T + 1 values at 00:00 UTC
    a = menu.retrograde_activity("venus", lons, days)
    # day d compares lon at tau_d (index d+1) with 24 h earlier (index d)
    assert a.active.tolist() == [False, False, True, True, False, False]
    assert a.in_reason[2] == "retrograde_window:venus:start:20220104T000000Z" and a.in_reason[3] == a.in_reason[2]
    assert a.out_reason[4] == "retrograde_window:venus:end:20220106T000000Z" and a.out_reason[0] is None


@settings(max_examples=40, deadline=None)
@given(st.lists(st.floats(0.0, 359.999), min_size=4, max_size=30), st.integers(0, 100))
def test_prop_retrograde_uses_no_later_longitude(lons, seed):
    n = len(lons) - 1
    days = _days("2022-01-01", n)
    base = menu.retrograde_activity("mars", np.array(lons), days).active
    rng = np.random.default_rng(seed)
    d = int(rng.integers(0, n))
    pert = np.array(lons)
    pert[d + 2:] = rng.uniform(0, 360, pert[d + 2:].size)
    assert np.array_equal(menu.retrograde_activity("mars", pert, days).active[: d + 1], base[: d + 1])
    for i in range(n):
        diff = ((lons[i + 1] - lons[i] + 180.0) % 360.0) - 180.0
        assert bool(base[i]) == (diff < 0)


# ---------------------------------------------------------------------------- evaluation, twins, pick


DAYS = _days("2020-01-01", 240)


def _small_spec() -> menu.MenuSpec:
    keep = ("waxing-moon", "waning-moon", "mars-retrograde")
    return menu.MenuSpec("t", 1, "2026-12-03", 20, 3.0, 10, menu.MAPPINGS,
                         tuple(s for s in SPEC.states if s.id in keep))


def _small_activity(spec):
    rng = np.random.default_rng(7)
    a = np.repeat(rng.random(24) < 0.5, 10)[: len(DAYS)]
    b = np.repeat(rng.random(24) < 0.5, 10)[: len(DAYS)]
    return {"waxing-moon": _act(a), "waning-moon": _act(~a), "mars-retrograde": _act(b)}


def _markets():
    return ({a: _ohlcv(DAYS, 3 + i) for i, a in enumerate(menu.ASSETS)},
            {a: _funding(DAYS, 9 + i) for i, a in enumerate(menu.ASSETS)})


def _astro(spec, act, ohlcv, funding):
    """A synthetic Astrologer rule whose positions equal waxing-moon long-in-short-out, and its dev Verdicts."""
    codes = menu.decision_codes(act["waxing-moon"], "long-in-short-out", "futures")
    pos = pd.DataFrame({"position": np.where(codes == 1, "LONG", "SHORT").astype(object), "rule_id": "lunar-x",
                        "reason_event_id": None}, index=DAYS.copy())
    verdicts = {}
    for a in menu.ASSETS:
        for mode in menu.MODES:
            v = report.evaluate_rule(oracle="astrologer", rule_id="lunar-x", asset=a, positions=pos, ohlcv=ohlcv[a],
                                     funding=funding[a], cfg=EngineConfig(mode=mode), period="dev", n_null=40)
            verdicts[v.test_key] = v.to_dict()
    return {"lunar-x": codes}, verdicts


def _run_dev():
    spec = _small_spec()
    act = _small_activity(spec)
    ohlcv, funding = _markets()
    codes, verdicts = _astro(spec, act, ohlcv, funding)
    return menu.run_dev(spec, act, DAYS, ohlcv, funding, astro_futures_codes=codes, astro_verdicts=verdicts)


def test_twin_reuses_the_preregistered_verdict(monkeypatch):
    spec = _small_spec()
    act = _small_activity(spec)
    ohlcv, funding = _markets()
    codes, verdicts = _astro(spec, act, ohlcv, funding)

    def boom(*a, **k):
        raise AssertionError("a twin must not draw a new null")

    c = menu.ComboDef("waxing-moon|long-in-short-out|ETHUSDT|futures", "c009", "waxing-moon", "long-in-short-out",
                      "ETHUSDT", "futures")
    tk = "astrologer|lunar-x|ETHUSDT|futures|1|dev|direction"
    monkeypatch.setattr(report, "circular_shift_null", boom)
    d = menu.evaluate_dev(c, menu.positions(c, act["waxing-moon"], DAYS), ohlcv["ETHUSDT"], funding["ETHUSDT"],
                          n_null=20, twin=(tk, verdicts[tk]))
    assert d["twin_of"] == tk and d["n_null"] == 40 and d["p"] == verdicts[tk]["p"] and d["k"] == verdicts[tk]["k"]
    assert d["null_sharpes"] == verdicts[tk]["null"]["sharpes"] and d["detection"]["m"] == 1
    assert d["status"] == "descriptive" and d["in_family"] is False and d["alive"] is None


def test_run_dev_certificates_twins_and_determinism():
    a, b = _run_dev(), _run_dev()
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)
    g = a["grid"]
    assert g["n_keys"] == 3 * 4 * 2 * 2 and g["n_combos"] + g["n_unavailable"] == g["n_keys"]
    twins = {c["key"]: c["twin_of"] for c in g["combos"] if c["twin_of"]}
    assert twins == {f"waxing-moon|long-in-short-out|{x}|futures": f"astrologer|lunar-x|{x}|futures|1|dev|direction"
                     for x in menu.ASSETS} | {f"waxing-moon|long-in|{x}|spot": f"astrologer|lunar-x|{x}|spot|1|dev|direction"
                                             for x in menu.ASSETS}
    for key, d in a["dev"].items():
        assert d["detection"]["m"] == 1 and d["p_holm"] is None and d["holm_pass"] is None
        assert d["test_key"].startswith("menu|menu-") and d["test_key"] not in report.DEFAULT_FAMILY
        if d["twin_of"] is None:
            assert d["n_null"] <= 20 and d["null_method"] in ("circular_shift", "circular_shift_exhaustive")
        lev = set(d["equity"]["milli"])
        assert lev == ({"1", "2", "3"} if key.endswith("futures") else {"1"})
        assert d["equity"]["day_index"][-1] == len(DAYS) - 1 and d["equity"]["milli"]["1"][0] == 1000
    # the seed comes from the Combo's own key: re-evaluating one Combo alone gives the same null
    c = next(c for c in g["combos"] if c["twin_of"] is None and c["mode"] == "futures")
    spec = _small_spec()
    act = _small_activity(spec)
    ohlcv, funding = _markets()
    cd = menu.ComboDef(c["key"], c["id"], c["state"], c["mapping"], c["asset"], c["mode"])
    alone = menu.evaluate_dev(cd, menu.positions(cd, act[cd.state], DAYS), ohlcv[cd.asset], funding[cd.asset], n_null=20)
    assert alone["null_sharpes"] == a["dev"][c["key"]]["null_sharpes"]
    mt = a["multiple_testing"]
    sizes = [d["n_null"] for d in a["dev"].values() if not d["untestable"]]
    assert mt["n"] == len(sizes) and mt["expected"] == str(menu.expected_count(sizes)).replace(" ", "")
    assert mt["observed"] == sum(1 for d in a["dev"].values() if not d["untestable"] and d["p"] < 0.05)


@pytest.mark.parametrize("n", [5, 20, 40, 500, 1000, 976])
def test_expected_count_matches_brute_force(n):
    brute = sum(1 for k in range(n + 1) if (k + 1) / (n + 1) < 0.05) / (n + 1)
    assert float(menu.chance_hit_probability(n)) == pytest.approx(brute, abs=1e-15)
    assert menu.chance_hit_probability(500) == report.Fraction(25, 501)


def test_pick_rule_with_ties():
    keys = [("venus-retrograde", "long-in", "ETHUSDT"), ("waxing-moon", "short-in-long-out", "ETHUSDT"),
            ("waxing-moon", "short-in", "ETHUSDT"), ("waxing-moon", "short-in", "BTCUSDT"),
            ("moon-fire", "long-in", "BTCUSDT")]
    combos = [menu.ComboDef(menu.combo_key(s, m, a, "futures"), f"c{i:03d}", s, m, a, "futures")
              for i, (s, m, a) in enumerate(keys)]
    spot = menu.ComboDef("waxing-moon|long-in|BTCUSDT|spot", "c100", "waxing-moon", "long-in", "BTCUSDT", "spot")
    dev = {c.key: {"k": 0, "n_null": 500} for c in combos}
    dev[spot.key] = {"k": 0, "n_null": 1000}  # smaller p, but spot is never a candidate
    dev[combos[4].key] = {"k": 1, "n_null": 1000}  # 2/1001 > 1/501: not the pick
    got = menu.pick(SPEC, dev, [spot, *combos])
    assert got.key == "waxing-moon|short-in|BTCUSDT|futures"  # state order, then mapping order, then BTC
    dev[combos[0].key] = {"k": 0, "n_null": 1000}  # 1/1001: an exact fraction beats every 1/501
    assert menu.pick(SPEC, dev, [spot, *combos]).key == combos[0].key
    assert menu.pick(SPEC, dev, [spot]) is None


# ---------------------------------------------------------------------------- the gate (Req 14)


def _boom(*a, **k):
    raise AssertionError("a market file was reached")


@pytest.fixture
def sealed(monkeypatch):
    for name in ("load_ohlcv", "load_funding", "resolve_data_root", "read_month_bytes", "daily_funding"):
        monkeypatch.setattr(market, name, _boom)
    return monkeypatch


def test_gate_refuses_without_the_record(tmp_path, sealed):
    with pytest.raises(menu.MenuGateError, match="final-record.json"):
        menu.load_test_block_market(tmp_path)


def test_gate_refuses_a_wrong_sha256(tmp_path, sealed):
    (tmp_path / "results").mkdir()
    (tmp_path / menu.FINAL_RECORD_PATH).write_bytes(b'{"not": "the record"}\n')
    with pytest.raises(menu.MenuGateError, match="sha256"):
        menu.load_test_block_market(tmp_path)


def test_gate_accepts_the_pinned_hash_only():
    assert menu.FINAL_RECORD_SHA256 == "98bb4dadec9e16b08ef233abb75be89056924352d3e0b0e598e105c66aae2ac1"


def test_gate_comes_before_any_loader_and_passes_the_opt_in(tmp_path, monkeypatch):
    (tmp_path / "results").mkdir()
    body = b"synthetic record\n"
    (tmp_path / menu.FINAL_RECORD_PATH).write_bytes(body)
    menu.check_final_record(tmp_path, expected_sha256=hashlib.sha256(body).hexdigest())  # the check itself
    src = inspect.getsource(menu.load_test_block_market)
    assert src.index("check_final_record(root)") < src.index("market.resolve_data_root(") < src.index("load_ohlcv")
    seen = []
    monkeypatch.setattr(menu, "check_final_record", lambda root: seen.append("gate"))
    monkeypatch.setattr(market, "resolve_data_root", lambda r: (seen.append("root") or tmp_path, None))
    monkeypatch.setattr(market, "load_ohlcv", lambda s, t0, t1, **k: seen.append(("ohlcv", s, t0, t1, k["unseal_test"])))
    monkeypatch.setattr(market, "load_funding", lambda s, t0, t1, **k: seen.append(("funding", s, k["unseal_test"])))
    monkeypatch.setattr(market, "daily_funding", lambda f, t0, t1: None)
    menu.load_test_block_market(tmp_path)
    assert seen[:2] == ["gate", "root"]
    assert ("ohlcv", "BTCUSDT", market.TEST_START, market.TEST_END, True) in seen


def test_test_block_has_no_p_rank_or_verdict():
    days = _days("2024-01-01", 200)
    act = _act(np.repeat(np.random.default_rng(4).random(20) < 0.5, 10))
    c = menu.ComboDef("mars-retrograde|long-in|BTCUSDT|futures", "c001", "mars-retrograde", "long-in", "BTCUSDT",
                      "futures")
    b = menu.test_block(c, menu.positions(c, act, days), _ohlcv(days, 5), _funding(days, 6), n_null=30)
    assert set(b) == {"status", "period", "start_day", "n_days", "sharpe", "null_median", "null_method", "n_null",
                      "n_admissible", "untestable", "vs_median", "equity"}
    assert b["vs_median"] == ("above" if b["sharpe"] > b["null_median"] else "below")
    again = menu.test_block(c, menu.positions(c, act, days), _ohlcv(days, 5), _funding(days, 6), n_null=30)
    assert again == b
    null = report.circular_shift_null(report.position_codes(menu.positions(c, act, days), "futures"),
                                      engine.prepare_market(_ohlcv(days, 5), _funding(days, 6), EngineConfig("futures")),
                                      EngineConfig("futures"), "menu|menu-mars-retrograde-long-in|BTCUSDT|futures|1|test|direction",
                                      n_null=30)
    assert b["null_median"] == float(np.median(null.sharpes))


# ---------------------------------------------------------------------------- CLI gate and export


def test_cli_menu_test_block_refuses_before_any_file(tmp_path, sealed, monkeypatch, capsys):
    from astral_autopsy import cli

    monkeypatch.setattr(cli, "_MENU_ROOT", tmp_path)
    assert cli.main(["menu", "--date", "2026-12-04", "--test-block"]) == 4
    assert "final-record.json" in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == []
    assert cli.main(["menu", "--date", "4 Dec"]) == 2


def _strings(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from _strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _strings(v)


def _with_test_blocks(res):
    days = _days("2024-01-01", 120)
    spec = _small_spec()
    rng = np.random.default_rng(2)
    act = {"waxing-moon": _act(np.repeat(rng.random(12) < 0.5, 10))}
    act["waning-moon"] = _act(~act["waxing-moon"].active)
    act["mars-retrograde"] = _act(np.repeat(rng.random(12) < 0.5, 10))
    out = dict(res)
    out["test"] = {}
    for c in res["grid"]["combos"]:
        cd = menu.ComboDef(c["key"], c["id"], c["state"], c["mapping"], c["asset"], c["mode"])
        out["test"][c["key"]] = menu.test_block(cd, menu.positions(cd, act[cd.state], days), _ohlcv(days, 1),
                                                _funding(days, 2), n_null=10)
    return out


def test_menu_files_shape_texts_and_no_winner_language():
    from astral_autopsy import export

    res = _run_dev()
    a = export.menu_files(res, build_id="b", menu_sha256="0" * 64, preregistered_on="2026-12-03")
    assert a == export.menu_files(_run_dev(), build_id="b", menu_sha256="0" * 64, preregistered_on="2026-12-03")
    idx = json.loads(a["menu/index.json"])
    assert set(a) == {"menu/index.json"} | {f"menu/combos/{c['id']}.json" for c in res["grid"]["combos"]}
    assert set(idx["combos"]) | set(idx["unavailable"]) == {menu.combo_key(s, m, x, mo) for s in
                                                            ("waxing-moon", "waning-moon", "mars-retrograde")
                                                            for m in menu.MAPPINGS for x in menu.ASSETS for mo in menu.MODES}
    assert idx["pick"]["key"] == res["pick"]["key"] and idx["pick"]["key"].endswith("|futures")
    assert export.MENU_BROWSING_SENTENCE in idx["multiple_testing"]["text"]
    assert export.MENU_BROWSING_SENTENCE in idx["pick"]["before_reveal_text"]
    assert idx["multiple_testing"]["expected_display"] in idx["pick"]["before_reveal_text"]
    assert "significant" not in a["menu/index.json"].decode()
    sealed_files = [json.loads(b) for p, b in a.items() if p.startswith("menu/combos/")]
    assert all(f["test"]["status"] == "sealed" for f in sealed_files)
    b = export.menu_files(_with_test_blocks(res), build_id="b", menu_sha256="0" * 64, preregistered_on="2026-12-03")
    for files in (a, b):
        for path, raw in files.items():
            doc = json.loads(raw)
            for s in _strings(doc):
                assert export.menu_forbidden_in(s) == [], (path, s)
            if path.startswith("menu/combos/"):
                cert = doc["dev"]["certificate"]
                assert cert["status"] == "descriptive" and cert["alive"] is None and cert["holm_pass"] is None
                assert not {"p", "k", "p_display", "beats", "detection"} & set(doc["test"])
    blocks = [json.loads(raw)["test"] for p, raw in b.items() if p.startswith("menu/combos/")]
    assert all(t["status"] == "computed" and t["vs_median"] in ("above", "below", None) for t in blocks)


def test_menu_certificate_carries_the_m1_detection_limit():
    """Every Combo certificate carries its descriptive detection limit (m = 1) from the stored numbers."""
    from astral_autopsy import export

    res = _run_dev()
    files = export.menu_files(res, build_id="b", menu_sha256="0" * 64, preregistered_on="2026-12-03")
    assert export.menu_text_problems(files) == []
    n = 0
    for c in res["grid"]["combos"]:
        det = res["dev"][c["key"]]["detection"]
        assert det["m"] == 1
        cert = json.loads(files[f"menu/combos/{c['id']}.json"])["dev"]["certificate"]
        kind, value, _ = export.resolve_detection(det["headline"], det["mde_perm"], det["mde_analytic"], det["reasons"])
        assert cert["detection_kind"] == kind and cert["detection_m_display"] == "1"
        assert cert["detection_n_active_display"] == export.fmt_int(det["n_active"])
        if kind is None:
            assert cert["detection_display"] is None
            continue
        n += 1
        assert cert["detection_display"] == export.fmt_detection(value)
        assert cert["detection_display"] in cert["detection_text"]
        assert cert["detection_n_active_display"] in cert["detection_text"]
        assert "Holm" not in cert["detection_text"]
        if kind == "permutation":
            assert cert["detection_text"].endswith("fall short of an uncorrected p below 0.05.")
    assert n > 0


def test_menu_detection_kinds_and_m():
    from astral_autopsy import export

    base = {"m": 1, "n_active": 730, "headline": "permutation", "mde_perm": 0.0021, "mde_analytic": 0.0026,
            "reasons": []}
    perm = export.menu_detection(base)
    assert perm["detection_kind"] == "permutation" and perm["detection_display"] == "0.21% per active day"
    assert perm["detection_text"] == ("This autopsy cannot see wounds smaller than 0.21% per active day: with 730 "
                                      "active days and this Chance spread, a smaller true edge would on average fall "
                                      "short of an uncorrected p below 0.05.")
    gap = export.menu_detection({**base, "mde_perm": -0.001, "reasons": ["non_positive_gap"]})
    assert gap["detection_kind"] == "analytic" and gap["detection_display"] == "0.26% per active day"
    assert "2.8 standard errors over 730 active days" in gap["detection_text"]
    none = export.menu_detection({**base, "headline": None, "mde_perm": None, "mde_analytic": None, "n_active": 0})
    assert none["detection_display"] is None and none["detection_kind"] is None
    assert none["detection_text"] == "No detection limit: the rule never held a position in this mode."
    with pytest.raises(export.ExportError):
        export.menu_detection({**base, "m": 3})


def test_winner_words_are_caught():
    from astral_autopsy import export

    assert export.menu_forbidden_in("The best rule of the menu") == ["best"]
    assert export.menu_forbidden_in("a clear Winner") == ["winner"]
    assert export.menu_forbidden_in("the smallest p-value") == []


def test_build_adds_menu_files_only_through_with_menu():
    """build reaches menu_files only through with_menu, and only when load_menu found a results file."""
    import ast

    from astral_autopsy import export

    tree = ast.parse(Path(export.__file__).read_text(encoding="utf-8"))
    callers = set()
    for fn in ast.walk(tree):
        if isinstance(fn, ast.FunctionDef):
            for node in ast.walk(fn):
                if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "menu_files":
                    callers.add(fn.name)
    assert callers == {"with_menu"}
    assert export.load_menu(Path("/nonexistent-root")) is None


def test_menu_files_cloud_trades_events_and_checks():
    from astral_autopsy import export

    res = _with_test_blocks(_run_dev())
    files = export.menu_files(res, build_id="b", menu_sha256="0" * 64, preregistered_on="2026-12-03")
    for path, raw in files.items():
        if not path.startswith("menu/combos/"):
            continue
        dev = json.loads(raw)["dev"]
        cloud = dev["chance"]["cloud"]
        assert cloud["n_curves"] == min(menu.CLOUD_CURVES, dev["chance"]["n_null"])
        assert all(len(c) == len(cloud["day_index"]) for c in cloud["curves_milli"])
        assert len(cloud["oracle_milli"]) == len(cloud["buy_and_hold_milli"]) == len(cloud["day_index"])
        tr = dev["trades"]
        assert len(tr["position"]) == len(tr["seance"]) == len(tr["pnl_display"]) == tr["n"]
        assert all(0 <= s < len(dev["seance_texts"]) for s in tr["seance"]) and len(dev["seance_texts"]) <= 4
        assert dev["events"]["ts_utc"] == sorted(dev["events"]["ts_utc"])
    assert export.menu_text_problems(files) == []
    assert export.menu_seal_scan(files, T=len(DAYS)) == []
    bad = dict(files)
    p = next(k for k in files if k.startswith("menu/combos/"))
    doc = json.loads(files[p])
    doc["test"]["p_display"] = "0.0020 (1 in 501)"
    doc["dev"]["certificate"]["verdict"] += " It beat 999 of them."
    bad[p] = export.canonical_json(doc)
    assert any("p_display" in x.detail for x in export.menu_seal_scan(bad, T=len(DAYS)))
    assert any("999" in x.detail for x in export.menu_text_problems(bad))


@pytest.mark.parametrize("state", [s.id for s in SPEC.states])
def test_seance_phrases_for_every_state(state):
    from astral_autopsy import export

    for phrase in export.menu_seance_phrases(state):
        assert phrase and not any(ch.isdigit() for ch in phrase) and export.menu_forbidden_in(phrase) == []


# ---------------------------------------------------------------------------- astronomy cross-check (real sky, dev only)
#
# Run 2, step 1, before any real menu run. Sky only, no prices, development days 2020-01-01..2023-12-31.

_XC_STATES = ("waxing-moon", "waning-moon", "moon-new-to-first-quarter", "moon-first-quarter-to-full",
              "moon-full-to-last-quarter", "moon-last-quarter-to-new", "bright-moon", "dark-moon",
              "mercury-retrograde", "mercury-direct")


@pytest.fixture(scope="module")
def dev_sky(ephemeris):
    from astral_autopsy import export

    days = report.dev_days()
    wanted = {f"menu-state-{s}" for s in _XC_STATES}
    mrules = tuple(r for r in menu.window_rules(SPEC) if r.id in wanted)
    ctx = rules.build_sky_context(ephemeris, days, mrules, orb=SPEC.orb_deg)
    act = {r.id.removeprefix("menu-state-"): menu.window_activity(rules.positions(r, days, ctx)) for r in mrules}
    astro = rules.parse_rule_file((REPO / "rules/astrologer.yaml").read_text(encoding="utf-8"),
                                  source="rules/astrologer.yaml")
    merc = next(r for r in astro.rules if r.id == "mercury-retrograde-short")
    actx = rules.build_sky_context(ephemeris, days, (merc,))
    merc_pos = rules.positions(merc, days, actx).frame["position"].to_numpy(dtype=object)
    # the act-1 sky index arrays (00:00 UTC of each day), 2020..2024 so that tau of 2023-12-31 is covered
    snap = {y: export._snapshot_arrays(export.sky_year_lons(ephemeris, y)) for y in range(2020, 2025)}
    phase_name = np.concatenate([snap[y]["moon_phase_name"] for y in range(2020, 2025)])
    retro_file = {b: np.concatenate([snap[y]["retro"][b] for y in range(2020, 2024)]).astype(bool)
                  for b in ("venus", "mars")}
    retro_menu = {b: menu.retrograde_activity(b, lon, days).active
                  for b, lon in menu.retro_longitudes(ephemeris, days, ("venus", "mars")).items()}
    return SimpleNamespace(days=days, act=act, merc_pos=merc_pos, phase_name=phase_name,
                           retro_file=retro_file, retro_menu=retro_menu)


def test_mercury_retrograde_state_equals_the_astrologer_rule_day_for_day(dev_sky):
    held = dev_sky.merc_pos == "SHORT"
    assert held.sum() > 200  # about three weeks, three or four times a year
    assert np.array_equal(dev_sky.act["mercury-retrograde"].active, held)
    assert np.array_equal(dev_sky.act["mercury-direct"].active, ~held)


# Sky-index phase names at the decision instant tau_d = 00:00 UTC of day d+1. The names are 45-degree bins
# centred on the principal phases, so a name either fixes a state or is ambiguous (then it is not checked).
_PHASE_STATES = {  # state -> (names that force active, names that force inactive)
    "waxing-moon": ({"waxing_crescent", "first_quarter", "waxing_gibbous"},
                    {"waning_gibbous", "last_quarter", "waning_crescent"}),
    "waning-moon": ({"waning_gibbous", "last_quarter", "waning_crescent"},
                    {"waxing_crescent", "first_quarter", "waxing_gibbous"}),
    "moon-new-to-first-quarter": ({"waxing_crescent"},
                                  {"waxing_gibbous", "full", "waning_gibbous", "last_quarter", "waning_crescent"}),
    "moon-first-quarter-to-full": ({"waxing_gibbous"},
                                   {"waning_gibbous", "last_quarter", "waning_crescent", "new", "waxing_crescent"}),
    "moon-full-to-last-quarter": ({"waning_gibbous"},
                                  {"waning_crescent", "new", "waxing_crescent", "first_quarter", "waxing_gibbous"}),
    "moon-last-quarter-to-new": ({"waning_crescent"},
                                 {"waxing_crescent", "first_quarter", "waxing_gibbous", "full", "waning_gibbous"}),
    "bright-moon": ({"waxing_gibbous", "full", "waning_gibbous"}, {"waning_crescent", "new", "waxing_crescent"}),
    "dark-moon": ({"waning_crescent", "new", "waxing_crescent"}, {"waxing_gibbous", "full", "waning_gibbous"}),
}


@pytest.mark.parametrize("state", sorted(_PHASE_STATES))
def test_lunar_phase_states_agree_with_the_sky_index_phase_names(dev_sky, state):
    from astral_autopsy import export

    names = np.array([n for n, _ in export.MOON_PHASE_NAMES], dtype=object)
    at_tau = names[dev_sky.phase_name[1:len(dev_sky.days) + 1]]  # index d+1 of the 2020-based array is tau_d
    on, off = _PHASE_STATES[state]
    active = dev_sky.act[state].active
    force_on = np.isin(at_tau, sorted(on))
    force_off = np.isin(at_tau, sorted(off))
    assert force_on.sum() > 100 and force_off.sum() > 100
    assert active[force_on].all(), dev_sky.days[force_on & ~active][:5]
    assert not active[force_off].any(), dev_sky.days[force_off & active][:5]


def _runs(active: np.ndarray, days: pd.DatetimeIndex) -> list[tuple[str, str | None]]:
    """(first active day, first inactive day after it) of each active run, as YYYY-MM-DD."""
    out, i, n = [], 0, active.size
    while i < n:
        if active[i]:
            j = i
            while j < n and active[j]:
                j += 1
            out.append((days[i].strftime("%Y-%m-%d"), days[j].strftime("%Y-%m-%d") if j < n else None))
            i = j
        else:
            i += 1
    return out


# Published geocentric stations (UTC) as listed in standard ephemeris tables (quoted from memory of those
# tables, not re-fetched in this session): Venus R 2020-05-13 06:45, D 2020-06-25 06:48; R 2021-12-19 10:36,
# D 2022-01-29 08:46; R 2023-07-22 01:33, D 2023-09-03 01:20. Mars R 2020-09-09 22:22, D 2020-11-14 00:36;
# R 2022-10-30 13:26, D 2023-01-12 20:56. The design allows +-1 day: a station at hour h of day D gives the new
# sign to the backward difference at 00:00 of D+1, so the first active (or inactive) day is D or a neighbour.
_STATIONS = {
    "venus": [("2020-05-13", "2020-06-25"), ("2021-12-19", "2022-01-29"), ("2023-07-22", "2023-09-03")],
    "mars": [("2020-09-09", "2020-11-14"), ("2022-10-30", "2023-01-12")],
}


def _near(a: str | None, b: str) -> bool:
    return a is not None and abs((pd.Timestamp(a) - pd.Timestamp(b)).days) <= 1


@pytest.mark.parametrize("body", ["venus", "mars"])
def test_venus_and_mars_retrograde_match_the_sky_flags_and_published_stations(dev_sky, body):
    m = dev_sky.retro_menu[body]
    assert np.array_equal(m, dev_sky.retro_file[body])  # the act-1 sky file's flag, day for day
    runs = _runs(m, dev_sky.days)
    assert len(runs) == len(_STATIONS[body]), runs
    for (start, end), (r, d) in zip(runs, _STATIONS[body]):
        assert _near(start, r) and _near(end, d), (body, start, end, r, d)


# ---------------------------------------------------------------- pick wording (orchestrator, 2026-12-03)


def test_sun_sign_state_reads_as_a_calendar():
    from astral_autopsy import export as ex
    state = {"id": "sun-cardinal", "group": "sun_signs", "label": "Sun in cardinal signs",
             "help_text": "While the Sun is in a cardinal sign (Aries, Cancer, Libra, Capricorn); about four months a year."}
    text = ex._menu_sun_calendar(state)
    assert text is not None and "is a calendar" in text
    assert "late March–April, late June–July, late September–October, late December–January" in text
    assert not any(ch.isdigit() for ch in text)
    assert ex._menu_sun_calendar({"id": "waxing-moon", "group": "moon", "label": "Waxing Moon", "help_text": "x"}) is None


def test_test_block_says_the_sharpe_change_and_whether_money_was_lost():
    from astral_autopsy import export as ex
    base = {"untestable": False, "vs_median": "above", "sharpe": -0.1676, "null_median": -0.2042, "n_null": 500,
            "equity": {"day_index": [0, 1034], "milli": {"1": [1000, 731]}}}
    out = ex._menu_test_out(base, 0.3742, "above")
    assert out["dev_sharpe_display"] == "0.37"
    assert out["text"].startswith("Its Sharpe went from 0.37 in 2020–2023 to −0.17")
    assert "it lost money" in out["text"] and "still sits a little above" in out["text"]
    assert "description, not a verdict" in out["text"]
    up = dict(base, equity={"day_index": [0, 1034], "milli": {"1": [1000, 1200]}}, vs_median="below")
    out2 = ex._menu_test_out(up, 0.3742, "above")
    assert "lost money" not in out2["text"] and "ended above its starting stake" in out2["text"]
    assert " still " not in out2["text"]  # the side changed, so "still" would be wrong
