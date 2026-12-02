"""Tests of the menu of beliefs (``menu`` module, spec .kiro/specs/menu). Offline and synthetic.

The committed rules/menu.yaml is only parsed (no prices). Every price, funding rate and sky activity
below is generated here from a seeded Generator; no test reaches a market loader or the ephemeris.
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


def test_winner_words_are_caught():
    from astral_autopsy import export

    assert export.menu_forbidden_in("The best rule of the menu") == ["best"]
    assert export.menu_forbidden_in("a clear Winner") == ["winner"]
    assert export.menu_forbidden_in("the smallest p-value") == []


def test_build_does_not_reference_menu_files_yet():
    """The export stays byte-identical until a real menu results file exists: build never calls menu_files."""
    import ast

    from astral_autopsy import export

    tree = ast.parse(Path(export.__file__).read_text(encoding="utf-8"))
    callers = set()
    for fn in ast.walk(tree):
        if isinstance(fn, ast.FunctionDef):
            for node in ast.walk(fn):
                if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "menu_files":
                    callers.add(fn.name)
    assert callers == set()
