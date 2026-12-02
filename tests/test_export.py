"""Tests for the export module (``.kiro/specs/export``).

Entertainment and educational project. Not financial advice. Paper trading only.

Offline and deterministic. Inputs are synthetic, ``data/sample/``, the cached ephemeris (``slow``),
the Reference report and the committed ``web/data/``. No test loads, computes, prints or inspects a
test-period market value or result; failure messages carry no result value.
"""

from __future__ import annotations

import dataclasses
import json
import math
import os
import re
from datetime import datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction
from pathlib import Path

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from astral_autopsy import engine, export, market, report, sky

REPO = Path(__file__).resolve().parents[1]
MINUS = "\u2212"


# =============================================================================== task 1


def test_build_config_matches_constants() -> None:
    cfg = export.DEFAULT_BUILD_CONFIG
    assert cfg.contract_version == 1 and cfg.fixture is False
    assert cfg.period_start == market.DEV_START.date().isoformat()
    assert cfg.period_end_exclusive == market.DEV_END.date().isoformat()
    assert cfg.test_start == market.TEST_START.date().isoformat()
    assert cfg.test_end_exclusive == market.TEST_END.date().isoformat()
    assert cfg.assets == market.SYMBOLS
    assert cfg.modes == engine.MODES == ("spot", "futures")
    assert cfg.leverages_spot == (1,)
    assert cfg.leverages_futures == engine.LEVERAGES
    assert cfg.sky_years == tuple(range(2020, 2028))
    assert cfg.cloud_n_curves == report.CLOUD_SAMPLE_SIZE
    assert cfg.stake_usdt == engine.DEFAULT_INITIAL_EQUITY
    assert cfg.event_kinds == ("moon_phase", "mercury_retrograde", "lunar_eclipse", "aspect")
    assert cfg.rules_path == "rules/astrologer.yaml"
    assert cfg.sources_path == "docs/astrologer-sources.md"
    assert cfg.reference_report == "results/dev-report-2026-12-02.json"
    assert cfg.machine_results == "results/machine-dev-2026-12-02.json"
    assert dataclasses.is_dataclass(cfg) and type(cfg).__dataclass_params__.frozen


def test_canonical_json() -> None:
    b = export.canonical_json({"b": 1, "a": [1.5, -0.0, None, "é"], "c": {"z": True, "y": 0.0}})
    assert b == '{"a":[1.5,0.0,null,"é"],"b":1,"c":{"y":0.0,"z":true}}\n'.encode("utf-8")
    assert b.endswith(b"\n") and b.count(b"\n") == 1
    for bad in (float("nan"), float("inf"), -float("inf")):
        with pytest.raises(ValueError):
            export.canonical_json({"x": bad})
    with pytest.raises(TypeError):
        export.canonical_json({"x": object()})
    with pytest.raises(TypeError):
        export.canonical_json({1: "non-str key"})


def test_run_metrics_alias_is_same_function() -> None:
    assert report.run_metrics is report._run_metrics
    assert report.run_metrics.__doc__


# =============================================================================== task 2


finite = st.floats(min_value=-1e9, max_value=1e9, allow_nan=False, allow_infinity=False)


@given(finite, st.integers(0, 6))
def test_prop_q_half_up(x: float, n: int) -> None:
    v = export.q(x, n)
    want = float(Decimal(repr(x)).quantize(Decimal(1).scaleb(-n), rounding=ROUND_HALF_UP))
    assert v == want or (v == 0.0 and want == 0.0)
    assert math.copysign(1.0, v) > 0 or v != 0.0  # no -0.0
    assert export.q(v, n) == v  # idempotent


def test_display_cases() -> None:
    assert export.fmt_sharpe(0.125) == "0.13"  # half-up on repr, not banker's
    assert export.fmt_sharpe(-0.004) == "0.00"
    assert export.fmt_sharpe(-0.96) == f"{MINUS}0.96"
    assert export.fmt_signed_pct(-1.0) == f"{MINUS}100.00%"
    assert export.fmt_signed_pct(0.0321) == "+3.21%"
    assert export.fmt_signed_pct(0.0) == "0.00%"
    assert export.fmt_signed_pct(-0.00001) == "0.00%"
    assert export.fmt_pct(0.535) == "53.50%"
    assert export.fmt_p(0, 1000) == "0.0010 (1 in 1001)"
    assert export.fmt_p(187, 1000) == "0.1878 (188 in 1001)"
    assert export.fmt_p4(1.0) == "1.0000"
    assert export.fmt_price(16547.5) == "16,547.50"
    assert export.fmt_price_usdt(16547.5) == "16,547.50 USDT"
    assert export.fmt_multiple(1.23454) == "1.2345×"
    assert export.fmt_multiple(1.23455) == "1.2346×"
    assert export.fmt_detection(0.0026566) == "0.27% per active day"
    assert export.fmt_int(1000) == "1000"
    assert export.q(2.675, 2) == 2.68
    assert export.q(-0.0001, 2) == 0.0 and math.copysign(1.0, export.q(-0.0001, 2)) == 1.0
    assert export.milli(1.2345) == 1235 and export.milli(0.0) == 0
    assert export.lon10_split(29.96) == (300, 1, 0)
    assert export.lon10_split(359.96) == (0, 0, 0)
    assert export.lon10_split(0.04) == (0, 0, 0)
    assert export.lon10_split(14.25) == (143, 0, 143)
    assert export.fmt_day(market.DEV_START) == "2020-01-01"


@given(st.integers(0, 5000), st.integers(0, 5000))
def test_prop_fmt_p_matches_fraction(a: int, b: int) -> None:
    k, n = min(a, b), max(a, b)
    s = export.fmt_p(k, n)
    head, tail = s.split(" (", 1)
    assert tail == f"{k + 1} in {n + 1})"
    exact = Fraction(k + 1, n + 1)
    # head is exact half-up at 4 decimals
    scaled = exact * 10000
    lo = math.floor(scaled)
    rounded = lo + (1 if scaled - lo >= Fraction(1, 2) else 0)
    assert Decimal(head) == Decimal(rounded) / Decimal(10000)
    assert len(head.split(".")[1]) == 4


@given(st.floats(min_value=0.0, max_value=360.0, exclude_max=True, allow_nan=False))
def test_prop_lon10_split(lon: float) -> None:
    lon10, sign, deg10 = export.lon10_split(lon)
    assert 0 <= lon10 < 3600 and 0 <= sign < 12 and 0 <= deg10 < 300
    assert sign * 300 + deg10 == lon10
    assert lon10 == math.floor(lon * 10 + 0.5) % 3600
    arr = export.lon10_array(np.array([lon, lon]))
    assert arr.tolist() == [lon10, lon10]
    # the display never reads 30.0 degrees of a sign
    assert not export.format_sign_degree(sign, deg10).startswith("30.")


def test_phase_name_bins() -> None:
    names = [export.phase_name_index(d) for d in range(360)]
    for i in range(8):
        assert names.count(i) == 45
    assert all(names[d] == 0 for d in list(range(338, 360)) + list(range(0, 23)))
    assert names[337] == 7 and names[23] == 1 and names[180] == 4 and names[90] == 2 and names[270] == 6
    assert export.moon_phase_deg(359.6) == 0 and export.moon_phase_deg(0.4) == 0 and export.moon_phase_deg(0.5) == 1


def test_format_sign_degree_all_inputs() -> None:
    signs = [s.capitalize() for s in sky.SIGNS]
    for s in range(12):
        for d in range(300):
            want = str(d // 10) + "." + str(d % 10) + "° " + signs[s]
            assert export.format_sign_degree(s, d) == want
    with pytest.raises(ValueError):
        export.format_sign_degree(12, 0)
    with pytest.raises(ValueError):
        export.format_sign_degree(0, 300)


@given(st.floats(min_value=-0.004999, max_value=-1e-12, allow_nan=False))
def test_no_negative_zero_strings(x: float) -> None:
    outs = [export.fmt_sharpe(x), export.fmt_num(x, 2), export.fmt_signed_pct(x / 100), export.fmt_pct(x / 100),
            export.fmt_p4(x / 100), export.fmt_multiple(x / 100)]
    for s in outs:
        assert "-" not in s
        assert not re.search(f"{MINUS}0\\.0+(?!\\d*[1-9])", s), s


# =============================================================================== task 3


def test_render_rejects_non_str() -> None:
    with pytest.raises(TypeError):
        export._render("run_summary", L="2", final="1.0000×", tr="+0.00%", S="0.00", mdd="0.00%", trades=3)
    assert export._render("cause_dev_fail") == "chance"


def _fake_cert_inputs(**over):
    base = dict(rule="some-rule", asset="BTCUSDT", mode="futures", S="0.42", beats="869", n="1000",
                p="0.1319 (132 in 1001)", m="12", p_holm="1.0000", med="0.58", exhaustive=False,
                spot_mapped=False, untestable=False)
    base.update(over)
    return base


def test_certificate_texts_by_status() -> None:
    t = export.certificate_texts("dev_fail", **_fake_cert_inputs())
    assert t["cause_label"] == "Cause of death" and t["cause"] == "chance"
    assert t["heading"] == "Certificate of death: some-rule, Bitcoin (BTCUSDT), futures, 1x"
    assert t["verdict"].startswith("Cause of death: chance.")
    assert "cannot be alive, whatever the sealed test period shows" in t["verdict"]
    assert "0.1319 (132 in 1001)" in t["verdict"] and "1.0000" in t["verdict"]
    # The rank lives only in texts.rank (export change B); the verdict keeps the p-values and Holm.
    assert "869 of 1000" not in t["verdict"] and "shifted calendars" not in t["verdict"]
    assert "0.42" in t["rank"] and "869 of 1000" in t["rank"]

    t = export.certificate_texts("dev_fail", **_fake_cert_inputs(untestable=True))
    assert "never changed" in t["verdict"] and "cannot be alive" in t["verdict"]
    assert t["rank"].startswith("No rank")

    t = export.certificate_texts("dev_pass", **_fake_cert_inputs(p_holm="0.0120"))
    assert t["heading"].startswith("Certificate of survival, development stage:")
    assert "sealed and decides" in t["verdict"] and "That is not a verdict." in t["verdict"]
    assert "0.0120" in t["verdict"] and "0.1319 (132 in 1001)" in t["verdict"]
    assert "869 of 1000" not in t["verdict"]
    assert "alive" not in t["verdict"].lower()

    t = export.certificate_texts("descriptive", **_fake_cert_inputs(mode="spot", spot_mapped=True))
    assert t["heading"].startswith("Autopsy notes:")
    assert "receives no verdict" in t["verdict"] and "held FLAT" in t["verdict"]
    assert "uncorrected, is 0.1319 (132 in 1001)" in t["verdict"]
    assert "869 of 1000" not in t["verdict"]

    t = export.certificate_texts("descriptive", **_fake_cert_inputs(mode="spot", untestable=True))
    assert t["cause"] == "untestable in this mode" and "receives no verdict" not in t["verdict"]
    assert "Not in the pre-registered family, and untestable" in t["verdict"]

    t = export.certificate_texts("dev_fail", **_fake_cert_inputs(exhaustive=True, n="61"))
    assert "of all 61 admissible fake astrologers" in t["rank"]
    with pytest.raises(ValueError):
        export.certificate_texts("alive", **_fake_cert_inputs())


def test_rule_name_table_and_fallback() -> None:
    assert export.rule_name("lunar-new-long-full-short") == "New Moon long, Full Moon short"
    assert export.rule_name("mercury-retrograde-short") == "Mercury retrograde short"
    assert export.rule_name("lunar-eclipse-bearish-window") == "Lunar eclipse bearish window"
    assert export.rule_name("venus-jupiter-benefic-long") == "Venus\u2013Jupiter benefic long"
    assert export.rule_name("mars-saturn-hard-aspect-short") == "Mars\u2013Saturn hard aspect short"
    assert export.rule_name("some-rule") == "Some rule"
    for name in export.RULE_NAMES.values():
        assert not export.numbers_in(name) and not export.forbidden_in(name)


def test_rule_names_cover_the_preregistered_rules() -> None:
    import yaml

    doc = yaml.safe_load((REPO / "rules" / "astrologer.yaml").read_text(encoding="utf-8"))
    assert {r["id"] for r in doc["rules"]} == set(export.RULE_NAMES)


def _render_all_templates() -> list[str]:
    out = []
    placeholder = {name: "0.00" for name in export.template_fields()}
    for key in export._T:
        fields = export.template_fields(key)
        out.append(export._render(key, **{f: placeholder[f] for f in fields}))
    return out


def test_texts_forbidden_phrases() -> None:
    texts = _render_all_templates()
    assert len(texts) == len(export._T) > 30
    for t in texts:
        assert export.forbidden_in(t) == [], t
    assert export.forbidden_in("This rule works, as the planets move markets.") == ["works", "move markets"]
    assert export.forbidden_in("Leverage cannot change Sharpe") != []
    assert export.forbidden_in("alive, for now") == ["alive, for now"]
    assert export.forbidden_in("a networks of profitability") == []  # word boundaries


def test_seance_texts_have_no_numbers() -> None:
    kinds = [
        ("moon_phase", "last_quarter", ("moon", "sun")), ("moon_phase", "first_quarter", ("moon", "sun")),
        ("moon_phase", "full", ("moon", "sun")), ("moon_phase", "new", ("moon", "sun")),
        ("mercury_retrograde", "start", ("mercury",)), ("mercury_retrograde", "end", ("mercury",)),
        ("lunar_eclipse", "total", ("moon", "sun")), ("aspect", "trine", ("jupiter", "venus")),
        ("aspect", "square", ("mars", "saturn")), ("synthetic", "opposition", ("mars", "saturn")), (None, None, ()),
    ]
    seen = set()
    for kind, sub, bodies in kinds:
        for pos in ("LONG", "SHORT"):
            t = export.seance_text(kind, sub, bodies, pos)
            assert t and export.numbers_in(t) == [], t
            assert t.endswith(("buying.", "selling."))
            assert ("buying" in t) == (pos == "LONG")
            seen.add(t)
    assert len(seen) > 10


def test_family_text_pending_and_complete() -> None:
    t = export.family_text(m="12", n_astrologer="10", n_pending="2")
    assert t.startswith("12 pre-registered tests share one Holm correction at 0.05: 10 Astrologer tests and 2 Machine tests.")
    assert "p = 1" in t and "can only stay the same or fall" in t
    t0 = export.family_text(m="10", n_astrologer="10", n_pending="0")
    assert t0 == "10 pre-registered tests share one Holm correction at 0.05: 10 Astrologer tests and 0 Machine tests."
    assert export.numbers_in("Sharpe 0.42, p = 0.1319 (132 in 1001) at 2x; 1,234.50 USDT in 2020, ok") == [
        "0.42", "0.1319", "132", "1001", "2x", "1,234.50", "2020"]


# =============================================================================== task 4
#
# Astronomy references (design "Astronomy references"). The dates were written from memory; this
# session had no access to a published almanac table, so they are NOT confirmed against a published
# source. They were cross-checked here against independent computations: Skyfield's almanac
# (find_discrete + almanac.moon_phases) for the Moon phases, and a daily sign scan of raw Skyfield
# longitudes for the stations. The sky-events tests already confirm the 2020 Mercury stations and the
# 2020-2023 lunar eclipses the same way. Tolerance: one day of margin around each station.

UTC_ = timezone.utc
DT = datetime


def _day_idx(year: int, month: int, day: int) -> int:
    return (DT(year, month, day, tzinfo=UTC_) - DT(year, 1, 1, tzinfo=UTC_)).days


@pytest.fixture(scope="session")
def sky2020(ephemeris):
    lons = export.sky_year_lons(ephemeris, 2020)
    return lons, export._sky_year_payload(2020, lons)


@pytest.fixture(scope="session")
def sky_reference_days(ephemeris):
    """Snapshots of 2026-03-03 and 2027-08-02 only (2 instants each, not whole years)."""
    out = {}
    for y, m, d in ((2026, 3, 3), (2027, 8, 2)):
        t = [DT(y, m, d, tzinfo=UTC_), DT(y, m, d, tzinfo=UTC_) + timedelta(days=1)]
        lons = {b: sky.ecliptic_longitudes(ephemeris, b, t) for b in sky.SUPPORTED_BODIES}
        out[(y, m, d)] = export._snapshot_arrays(lons)
    return out


def test_sky_year_moon_phase_references(sky2020, sky_reference_days) -> None:
    """Full Moon 2020-01-10 19:21 UTC -> snapshot 2020-01-11 is 'full'; New Moon 2020-01-24 21:42 UTC
    -> snapshot 2020-01-25 is 'new'; total lunar eclipse 2026-03-03 (full Moon, 11:38 UTC by Skyfield's
    almanac) -> 'full'; total solar eclipse 2027-08-02 (new Moon, 10:05 UTC by Skyfield's almanac) -> 'new'."""
    _, p = sky2020
    assert p["moon_phase_name"][_day_idx(2020, 1, 11)] == 4
    assert p["moon_phase_name"][_day_idx(2020, 1, 25)] == 0
    assert sky_reference_days[(2026, 3, 3)]["moon_phase_name"][0] == 4
    assert sky_reference_days[(2027, 8, 2)]["moon_phase_name"][0] == 0


# (body, station retrograde day, station direct day), UTC dates, 2020.
_RETRO_2020 = [
    ("mercury", (2, 17), (3, 10)), ("mercury", (6, 18), (7, 12)), ("mercury", (10, 14), (11, 3)),
    ("venus", (5, 13), (6, 25)), ("mars", (9, 9), (11, 14)), ("jupiter", (5, 14), (9, 13)),
    ("saturn", (5, 11), (9, 29)), ("pluto", (4, 25), (10, 4)),
]


def test_sky_year_retrograde_references(sky2020) -> None:
    _, p = sky2020
    for body, (sm, sd), (dm, dd) in _RETRO_2020:
        s, d = _day_idx(2020, sm, sd), _day_idx(2020, dm, dd)
        flags = p["retro"][body]
        assert all(flags[i] == 1 for i in range(s + 2, d - 1)), body
        assert all(flags[i] == 0 for i in range(s - 4, s - 1)), body
        assert all(flags[i] == 0 for i in range(d + 2, d + 5)), body


def test_sky_year_retro_definition(sky2020) -> None:
    lons, p = sky2020
    for body in sky.SUPPORTED_BODIES:
        lam = np.asarray(lons[body])
        assert lam.shape == (367,)
        if body in ("sun", "moon"):
            assert body not in p["retro"]
            continue
        delta = np.mod(lam[1:] - lam[:-1], 360.0)
        delta = np.where(delta > 180.0, delta - 360.0, delta)
        assert p["retro"][body] == [int(x < 0) for x in delta], body


def test_sky_year_phase_matches_moon_phase_angle(ephemeris, sky2020) -> None:
    _, p = sky2020
    for i in (0, 45, 100, 200, 365):
        t = DT(2020, 1, 1, tzinfo=UTC_) + timedelta(days=i)
        ang = sky.moon_phase_angle(ephemeris, t)
        diff = abs(((p["moon_phase_deg"][i] - ang) + 180.0) % 360.0 - 180.0)
        assert diff <= 0.5 + 1e-9


def test_sky_year_sun_sign_2020_01_01(sky2020) -> None:
    _, p = sky2020
    assert p["sign"]["sun"][0] == 9  # Capricorn


def test_sky_year_shape(sky2020) -> None:
    _, p = sky2020
    assert p["year"] == 2020 and p["n_days"] == 366 and p["start_day"] == "2020-01-01"
    assert p["instant_utc"] == "00:00:00Z"
    assert list(p["sign"]) == list(sky.SUPPORTED_BODIES) == list(p["deg10"])
    assert list(p["retro"]) == [b for b in sky.SUPPORTED_BODIES if b not in ("sun", "moon")]
    for b in sky.SUPPORTED_BODIES:
        assert len(p["sign"][b]) == len(p["deg10"][b]) == 366
        assert all(type(v) is int and 0 <= v < 12 for v in p["sign"][b])
        assert all(type(v) is int and 0 <= v < 300 for v in p["deg10"][b])
    for b, f in p["retro"].items():
        assert len(f) == 366 and set(f) <= {0, 1}
    assert len(p["moon_phase_deg"]) == len(p["moon_phase_name"]) == 366
    assert all(type(v) is int and 0 <= v < 360 for v in p["moon_phase_deg"])
    assert all(type(v) is int and 0 <= v < 8 for v in p["moon_phase_name"])


def _synthetic_lons(year: int, moon_offset: float = 0.0) -> dict[str, np.ndarray]:
    n = 367 if year % 4 == 0 else 366
    i = np.arange(n, dtype=np.float64)
    out = {}
    for k, b in enumerate(sky.SUPPORTED_BODIES):
        speed = {"sun": 0.9856, "moon": 13.18}.get(b, 0.5 / (k + 1))
        out[b] = np.mod(280.0 + 7.0 * k + speed * i + (moon_offset if b == "moon" else 0.0), 360.0)
    out["mars"] = np.mod(100.0 + 3.0 * np.sin(i / 20.0), 360.0)  # retrograde stretches
    return out


def test_sky_payload_wraps_at_360() -> None:
    lons = _synthetic_lons(2021)
    lons["venus"] = np.mod(359.9 + 0.1 * np.arange(366), 360.0)  # 359.9, 0.0, 0.1, ... crosses 360 directly
    lons["venus"][0] = 359.96
    p = export._sky_year_payload(2021, lons)
    assert p["sign"]["venus"][0] == 0 and p["deg10"]["venus"][0] == 0  # 359.96 -> 0.0 Aries, never 30.0 Pisces
    assert p["retro"]["venus"][0] == 0 and p["retro"]["venus"][1] == 0  # the wrap is direct motion
    mars = lons["mars"]
    want = [int(x) for x in (np.mod(mars[1:] - mars[:-1] + 180.0, 360.0) - 180.0 < 0)]
    assert p["retro"]["mars"] == want and 0 < sum(want) < 365
    assert p["n_days"] == 365


def test_sky_index_order() -> None:
    cfg = export.DEFAULT_BUILD_CONFIG
    p = export._sky_index_payload(cfg)
    assert [b["id"] for b in p["bodies"]] == list(sky.SUPPORTED_BODIES)
    assert [s["id"] for s in p["signs"]] == list(sky.SIGNS)
    assert p["signs"][0] == {"id": "aries", "name": "Aries", "glyph": "glyph-aries"}
    assert [m["id"] for m in p["moon_phase_names"]] == [
        "new", "waxing_crescent", "first_quarter", "waxing_gibbous", "full", "waning_gibbous",
        "last_quarter", "waning_crescent"]
    assert [y["year"] for y in p["years"]] == list(range(2020, 2028))
    assert p["years"][0] == {"year": 2020, "path": "sky/2020.json", "start_day": "2020-01-01", "n_days": 366}
    assert p["years"][-1]["n_days"] == 365


# =============================================================================== task 5


def _ev(kind: str, subtype: str, bodies: tuple[str, ...], ts) -> sky.SkyEvent:
    return sky.SkyEvent(sky.make_event_id(kind, subtype, bodies, ts), ts, kind, subtype, bodies, 0.0, 0.0, {})


def _t(*a) -> datetime:
    return DT(*a, tzinfo=UTC_)


def _hand_events() -> list[sky.SkyEvent]:
    evs = [
        _ev("moon_phase", "last_quarter", ("moon", "sun"), _t(2019, 12, 26, 5)),  # before the period
        _ev("moon_phase", "first_quarter", ("moon", "sun"), _t(2020, 1, 3, 4, 45)),
        _ev("moon_sign_ingress", "aries", ("moon",), _t(2020, 1, 4)),
        _ev("aspect", "conjunction", ("jupiter", "saturn"), _t(2020, 1, 5)),
        _ev("mercury_retrograde", "start", ("mercury",), _t(2020, 1, 6, 12)),
        _ev("lunar_eclipse", "penumbral", ("moon", "sun"), _t(2020, 1, 10, 19, 10)),
        _ev("moon_phase", "full", ("moon", "sun"), _t(2020, 1, 10, 19, 21)),
        _ev("sun_ingress", "aquarius", ("sun",), _t(2020, 1, 20, 9)),
        _ev("aspect", "trine", ("jupiter", "venus"), _t(2020, 1, 22)),
        _ev("moon_phase", "new", ("moon", "sun"), _t(2020, 1, 24, 21, 42)),
        _ev("aspect", "square", ("mars", "saturn"), _t(2020, 2, 2)),  # after a 32-day period
    ]
    return sorted(evs, key=lambda e: (e.ts_utc, e.kind, e.subtype, e.bodies))


def _lons_for(ids_bodies) -> dict:
    return {i: {b: (37.25 + 10 * k) % 360 for k, b in enumerate(bodies)} for i, bodies in ids_bodies}


def test_events_selection_and_order() -> None:
    cfg = dataclasses.replace(export.DEFAULT_BUILD_CONFIG, fixture=True, period_end_exclusive="2020-02-01")
    evs = _hand_events()
    synth = "aspect_window:sextile:jupiter+venus:20200115T000000Z"
    referenced = [evs[0].event_id, evs[-1].event_id, synth]
    lons = _lons_for([(e.event_id, e.bodies) for e in evs] + [(synth, ("jupiter", "venus"))])
    p = export._events_payload(cfg, evs, (("jupiter", "venus"), ("mars", "saturn")), {("jupiter", "venus"): 3.0,
                               ("mars", "saturn"): 3.0}, referenced, lons)
    ids = [e["id"] for e in p["events"]]
    kinds = {e["kind"] for e in p["events"]}
    assert "moon_sign_ingress" not in kinds and "sun_ingress" not in kinds
    assert not any("jupiter+saturn" in i for i in ids)
    in_period = [e.event_id for e in evs if e.kind in cfg.event_kinds and e.bodies != ("jupiter", "saturn")
                 and _t(2020, 1, 1) <= e.ts_utc < _t(2020, 2, 1)]
    assert [i for i in ids if i in in_period] == in_period  # sky.detect order kept
    assert ids[0] == evs[0].event_id and ids[-1] == evs[-1].event_id  # referenced outside, merged by time
    assert synth in ids
    first = p["events"][0]
    assert first["day"] < 0 and p["events"][-1]["day"] >= 31
    assert p["period"] == "dev" and p["start_day"] == "2020-01-01"
    ts = [e["ts_utc"] for e in p["events"]]
    assert ts == sorted(ts)
    assert len(ids) == len(set(ids))


def test_synthetic_window_label() -> None:
    cfg = dataclasses.replace(export.DEFAULT_BUILD_CONFIG, fixture=True, period_end_exclusive="2020-02-01")
    synth = "aspect_window:opposition:mars+saturn:20200115T000000Z"
    p = export._events_payload(cfg, [], (("mars", "saturn"),), {("mars", "saturn"): 3.0}, [synth],
                               _lons_for([(synth, ("mars", "saturn"))]))
    (e,) = p["events"]
    assert e["synthetic"] is True and e["kind"] == "aspect" and e["subtype"] == "opposition"
    assert e["bodies"] == ["mars", "saturn"] and e["ts_utc"] == "2020-01-15T00:00:00Z" and e["day"] == 14
    assert e["label_text"] == "Mars\u2013Saturn within 3.0° of a opposition; no exact opposition occurred in this window"
    assert export.parse_synthetic_id(synth) == ("aspect", "opposition", ("mars", "saturn"), _t(2020, 1, 15))
    with pytest.raises(ValueError):
        export.parse_synthetic_id("aspect_window:trine:venus+jupiter:20200115T000000Z")


def test_event_lon10_rounding() -> None:
    cfg = dataclasses.replace(export.DEFAULT_BUILD_CONFIG, fixture=True, period_end_exclusive="2020-02-01")
    e = _ev("moon_phase", "full", ("moon", "sun"), _t(2020, 1, 10, 19, 21))
    p = export._events_payload(cfg, [e], (), {}, [], {e.event_id: {"moon": 359.96, "sun": 29.94}})
    assert p["events"][0]["lon10"] == {"moon": 0, "sun": 299}
    assert p["events"][0]["label_text"] == "Full Moon" and p["events"][0]["synthetic"] is False
    with pytest.raises(KeyError):
        export._events_payload(cfg, [e], (), {}, [], {})


@pytest.fixture(scope="session")
def dev_sky_years(ephemeris, sky2020):
    out = {2020: sky2020[1]}
    for y in (2021, 2022, 2023):
        out[y] = export._sky_year_payload(y, export.sky_year_lons(ephemeris, y))
    return out


def test_mercury_retro_flags_match_events(ephemeris, dev_sky_years) -> None:
    """Development-period Mercury stations (sky.detect, 2020-2023) against retro.mercury of
    sky/2020..2023.json, on every day whose [D 00:00, D+1 00:00) holds no station."""
    evs = [e for e in sky.detect(ephemeris, _t(2020, 1, 1), _t(2024, 1, 1), pairs=())
           if e.kind == "mercury_retrograde"]
    assert len(evs) == 25 and evs[0].subtype == "start"  # 13 retrograde periods start in 2020-2023
    stations = [e.ts_utc for e in evs]
    flags = [f for y in (2020, 2021, 2022, 2023) for f in dev_sky_years[y]["retro"]["mercury"]]
    assert len(flags) == 1461
    checked = 0
    for i in range(1461):
        d0 = _t(2020, 1, 1) + timedelta(days=i)
        if any(d0 <= s < d0 + timedelta(days=1) for s in stations):
            continue
        noon = d0 + timedelta(hours=12)
        last = [e for e in evs if e.ts_utc <= noon]
        state = bool(last) and last[-1].subtype == "start"
        assert flags[i] == int(state), i
        checked += 1
    assert checked == 1461 - 25


# =============================================================================== task 6: synthetic BuildInputs

SYNTH_T = 200
SYNTH_N_NULL = 50


def _synth_rule_set():
    from astral_autopsy import rules as R

    r1 = R.Rule("synth-moon-long-short", "Synthetic: long in the dark half, short in the bright half.", (
        R.FromToWindow(R.EventSpec("moon_phase", "last_quarter"), R.EventSpec("moon_phase", "first_quarter"), "LONG"),
        R.FromToWindow(R.EventSpec("moon_phase", "first_quarter"), R.EventSpec("moon_phase", "last_quarter"), "SHORT"),
    ))
    r2 = R.Rule("synth-eclipse-short", "Synthetic: short around a lunar eclipse.", (
        R.AroundWindow(R.EventSpec("lunar_eclipse", None), 3, 3, "SHORT"),
    ))
    r3 = R.Rule("synth-benefic-long", "Synthetic: long while Jupiter and Venus are in a soft aspect.", (
        R.AspectWindow(("jupiter", "venus"), (0.0, 60.0, 120.0), 3.0, "LONG"),
    ))
    return R.RuleSet("<synthetic>", 1, "2026-12-01", "astrologer", ("BTCUSDT", "ETHUSDT"), 3.0, (r1, r2, r3))


def _synth_events(T: int):
    """Moon phases every 7.4 days from 2019-12-20, one eclipse, three exact Jupiter-Venus aspects."""
    evs = []
    names = ("last_quarter", "new", "first_quarter", "full")
    t = _t(2019, 12, 20, 6, 30)
    i = 0
    while t < _t(2020, 1, 1) + timedelta(days=T + 10):
        evs.append(_ev("moon_phase", names[i % 4], ("moon", "sun"), t))
        t += timedelta(days=7, hours=9, minutes=11)
        i += 1
    evs.append(_ev("lunar_eclipse", "penumbral", ("moon", "sun"), _t(2020, 2, 9, 7, 10)))
    evs.append(_ev("lunar_eclipse", "partial", ("moon", "sun"), _t(2020, 5, 7, 3, 0)))
    for d, sub in ((30, "conjunction"), (95, "trine"), (150, "sextile")):
        evs.append(_ev("aspect", sub, ("jupiter", "venus"), _t(2020, 1, 1, 15) + timedelta(days=d)))
    return sorted(evs, key=lambda e: (e.ts_utc, e.kind, e.subtype, e.bodies))


def _synth_positions(days, evs):
    """Hand-made Positions frames, decided at each day's close (00:00 UTC of the next day)."""
    from engine_synth import make_positions

    phases = [e for e in evs if e.kind == "moon_phase"]
    ecl = [e for e in evs if e.kind == "lunar_eclipse"]
    asp = [e for e in evs if e.kind == "aspect"]
    out = {}
    pos1, rs1, pos2, rs2, pos3, rs3 = [], [], [], [], [], []
    for d in days:
        tau = d.to_pydatetime() + timedelta(days=1)
        last_from = [e for e in phases if e.ts_utc <= tau and e.subtype in ("last_quarter", "first_quarter")][-1]
        pos1.append("LONG" if last_from.subtype == "last_quarter" else "SHORT")
        rs1.append(last_from.event_id)
        near = [e for e in ecl if abs((e.ts_utc - tau).total_seconds()) <= 3 * 86400]
        pos2.append("SHORT" if near else "FLAT")
        rs2.append(near[-1].event_id if near else None)
        win = [e for e in asp if abs((e.ts_utc - tau).total_seconds()) <= 4 * 86400]
        lone = 60 <= (d - days[0]).days <= 64  # a window with no exact crossing
        pos3.append("LONG" if (win or lone) else "FLAT")
        if win:
            rs3.append(win[0].event_id)
        elif lone:
            rs3.append("aspect_window:trine:jupiter+venus:" + (days[0] + timedelta(days=61)).strftime("%Y%m%dT%H%M%SZ"))
        else:
            rs3.append(None)
    for rid, pos, rs in (("synth-moon-long-short", pos1, rs1), ("synth-eclipse-short", pos2, rs2),
                         ("synth-benefic-long", pos3, rs3)):
        out[rid] = make_positions(days, pos, rule_id=rid, reasons=rs)
    return out


def _synth_dev_report(ohlcv, funding, positions, rule_ids, assets, n_null=SYNTH_N_NULL, family=None):
    family = family or tuple(report.test_key("astrologer", r, a, "futures", 1, "dev", "direction")
                             for r in rule_ids for a in assets)
    verdicts, bh = [], {}
    for a in assets:
        for mode in ("spot", "futures"):
            cfg = engine.EngineConfig(mode=mode, leverage=1)
            ref = report.buy_and_hold(ohlcv[a], funding[a], cfg)
            bh[f"{a}|{mode}"] = ref
            for rid in rule_ids:
                verdicts.append(report.evaluate_rule(
                    oracle="astrologer", rule_id=rid, asset=a, positions=positions[(rid, a)], ohlcv=ohlcv[a],
                    funding=funding[a], cfg=cfg, period="dev", n_null=n_null, family_size=len(family),
                    buy_and_hold=ref))
    final, summary = report.apply_family(verdicts, family)
    meta = {"rules_sha256": "0" * 64, "constants": {"N_NULL": n_null}}
    return report.DevReport(meta=meta, family=summary, buy_and_hold=bh, verdicts=final)


def make_synth(T: int = SYNTH_T, *, funding_rate: float | None = None, ohlcv_override=None, rule_ids=None,
               n_null: int = SYNTH_N_NULL):
    from report_synth import day_index, make_funding, random_walk_ohlcv

    days = day_index(T)
    cfg = dataclasses.replace(export.DEFAULT_BUILD_CONFIG, fixture=True, sky_years=(2020,),
                              period_end_exclusive=(days[-1] + timedelta(days=1)).strftime("%Y-%m-%d"),
                              reference_report=None, machine_results=None)
    rs = _synth_rule_set()
    if rule_ids is not None:
        rs = dataclasses.replace(rs, rules=tuple(r for r in rs.rules if r.id in rule_ids))
    evs = _synth_events(T)
    frames = _synth_positions(days, evs)
    ohlcv, funding = {}, {}
    for k, a in enumerate(cfg.assets):
        ohlcv[a] = random_walk_ohlcv(np.random.default_rng(11 + k), T, sigma=0.03)
        rates = np.random.default_rng(21 + k).normal(0.0002, 0.0002, T)
        if funding_rate is not None and k == 0:
            rates = np.full(T, funding_rate)
        funding[a] = make_funding(days, rates)
    if ohlcv_override is not None:
        ohlcv.update(ohlcv_override)
    rule_list = tuple(r.id for r in rs.rules)
    positions = {(r, a): frames[r].copy() for r in rule_list for a in cfg.assets}
    dev = _synth_dev_report(ohlcv, funding, positions, rule_list, cfg.assets, n_null=n_null)
    ids = set()
    for f in positions.values():
        ids.update(x for x in f["reason_event_id"].tolist() if isinstance(x, str))
    ids.update(e.event_id for e in evs)
    lons = {}
    for n, eid in enumerate(sorted(ids)):
        kind, sub, bodies, ts, synthetic = export.describe_event_id(eid)
        lons[eid] = {b: (13.7 * n + 41.3 * j) % 360.0 for j, b in enumerate(bodies)}
    return export.BuildInputs(
        config=cfg, rule_set=rs, rules_bytes_sha256="a" * 64, sources={r: f"Synthetic source for {r}." for r in rule_list},
        sources_sha256="b" * 64, ohlcv=ohlcv, funding=funding, positions=positions, events=tuple(evs),
        rule_pairs=(("jupiter", "venus"),), event_lons=lons, sky_years={2020: _synthetic_lons(2020)},
        dev_report=dev, reference=None, reference_sha256=None,
        market_files=(("raw/BTCUSDT/x.zip", "c" * 64),), ephemeris_sha256="d" * 64,
        versions={"python": "3.x", "numpy": "n", "pandas": "p", "skyfield": "s", "pyyaml": "y"},
    )


@pytest.fixture(scope="session")
def synth():
    return make_synth()


@pytest.fixture(scope="session")
def synth_drain():
    """BTCUSDT funding of 2% a day: the futures buy-and-hold is drained and liquidated."""
    return make_synth(funding_rate=0.02, rule_ids=("synth-moon-long-short",))


def test_market_buy_and_hold_matches_report(synth) -> None:
    bh = export._bh_runs(synth)
    p = export._market_payload(synth, bh)
    for key, res in bh.items():
        ref = synth.dev_report.buy_and_hold[key]
        E = res.equity.to_numpy()
        assert report.sharpe(res.returns.to_numpy()) == ref["sharpe"]
        assert float(E[-1] / E[0] - 1.0) == ref["total_return"]
        s = p["buy_and_hold"][key]
        assert s["sharpe_display"] == export.fmt_sharpe(ref["sharpe"])
        assert s["total_return_display"] == export.fmt_signed_pct(ref["total_return"])
        assert s["sample"] == "dev" and s["period"] == "dev" and s["label"] == "reference_only"
        assert s["equity"] == [export.q(x / 10000.0, 4) for x in E]
        assert s["equity"][0] == 1.0
    assert sorted(p["buy_and_hold"]) == ["BTCUSDT|futures", "BTCUSDT|spot", "ETHUSDT|futures", "ETHUSDT|spot"]


def test_futures_buy_and_hold_caveat(synth_drain) -> None:
    bh = export._bh_runs(synth_drain)
    p = export._market_payload(synth_drain, bh)
    fut = p["buy_and_hold"]["BTCUSDT|futures"]
    liq = bh["BTCUSDT|futures"].liquidation
    assert liq is not None
    day = export.fmt_day(liq.day_utc)
    assert fut["liquidation"]["day"] == day and day in fut["liquidation"]["text"]
    assert fut["funding_paid_display"] and fut["funding_paid_display"] in fut["caveat_text"]
    assert f"liquidated on {day}" in fut["caveat_text"]
    assert fut["caveat_text"].startswith("Reference only, not part of any verdict.")
    assert "1x only at entry" in fut["caveat_text"]
    i = (liq.day_utc - synth_drain.ohlcv["BTCUSDT"].index[0]).days
    assert all(v == 0.0 for v in fut["equity"][i:]) and min(fut["equity"]) >= 0.0
    assert fut["extent"][0] > 0.0
    for key in ("BTCUSDT|spot", "ETHUSDT|spot"):
        assert p["buy_and_hold"][key]["caveat_text"] is None
        assert p["buy_and_hold"][key]["funding_paid_display"] is None
    eth = p["buy_and_hold"]["ETHUSDT|futures"]
    assert eth["liquidation"] is None and "liquidated" not in eth["caveat_text"]


def test_market_lengths(synth) -> None:
    p = export._market_payload(synth, export._bh_runs(synth))
    assert p["start_day"] == "2020-01-01" and p["n_days"] == SYNTH_T and p["period"] == "dev"
    for a in synth.config.assets:
        c = p["assets"][a]["close"]
        assert len(c) == SYNTH_T and c == [export.q(x, 2) for x in synth.ohlcv[a]["close"]]
        assert p["assets"][a]["extent"] == [min(c), max(c)] == p["extent"][a]
    for s in p["buy_and_hold"].values():
        assert len(s["equity"]) == SYNTH_T


# =============================================================================== task 7

RULE_FILE = REPO / "rules" / "astrologer.yaml"
SOURCES_DOC = REPO / "docs" / "astrologer-sources.md"

WINDOWS_TEXT = {
    "lunar-new-long-full-short": (
        "LONG from each last-quarter Moon until the next first-quarter Moon. "
        "SHORT from each first-quarter Moon until the next last-quarter Moon. FLAT otherwise."),
    "mercury-retrograde-short": (
        "SHORT from each Mercury station retrograde until the next Mercury station direct. FLAT otherwise."),
    "lunar-eclipse-bearish-window": (
        "SHORT from 3 days (72 hours) before to 3 days (72 hours) after each lunar eclipse (penumbral, "
        "partial or total), endpoints included, checked at each day's close. FLAT otherwise."),
    "venus-jupiter-benefic-long": (
        "LONG while Jupiter and Venus are within 3.0° of a conjunction, sextile or trine (0°, 60° or 120°), "
        "checked at each day's close. FLAT otherwise."),
    "mars-saturn-hard-aspect-short": (
        "SHORT while Mars and Saturn are within 3.0° of a conjunction, square or opposition (0°, 90° or 180°), "
        "checked at each day's close. FLAT otherwise."),
}


def _real_rules():
    from astral_autopsy import rules as R

    raw = RULE_FILE.read_bytes()
    return raw, R.parse_rule_file(raw.decode("utf-8"), source="rules/astrologer.yaml")


def test_rules_json_from_yaml_and_sources() -> None:
    import hashlib

    import yaml

    raw, rs = _real_rules()
    sources = export.parse_sources(SOURCES_DOC.read_text(encoding="utf-8"), [r.id for r in rs.rules])
    p = export._rules_payload(rs, hashlib.sha256(raw).hexdigest(), sources)
    doc = yaml.safe_load(raw)
    assert [r["id"] for r in p["rules"]] == [r["id"] for r in doc["rules"]] == list(report.ASTROLOGER_RULE_IDS)
    assert [r["claim"] for r in p["rules"]] == [r["claim"] for r in doc["rules"]]
    assert p["rules_sha256"] == hashlib.sha256(raw).hexdigest() and p["preregistered_on"] == "2026-12-01"
    for r in p["rules"]:
        assert r["windows_text"] == WINDOWS_TEXT[r["id"]], r["id"]
        assert r["source_ref"] == "docs/astrologer-sources.md, Candidates table"
        assert r["source_text"] and "**" not in r["source_text"] and "`" not in r["source_text"]
    dp = {r["id"]: r["declared_positions"] for r in p["rules"]}
    assert dp["lunar-new-long-full-short"] == ["LONG", "FLAT", "SHORT"]
    assert dp["mercury-retrograde-short"] == ["FLAT", "SHORT"]
    assert dp["venus-jupiter-benefic-long"] == ["LONG", "FLAT"]
    ecl = next(r for r in p["rules"] if r["id"] == "lunar-eclipse-bearish-window")
    assert "72 hours" in ecl["windows_text"] and "endpoints included" in ecl["windows_text"]
    venus = next(r for r in p["rules"] if r["id"] == "venus-jupiter-benefic-long")
    assert venus["source_text"].startswith("https://empiricalastrology.substack.com/p/the-benefic-alliance-of-venus-and")
    mars = next(r for r in p["rules"] if r["id"] == "mars-saturn-hard-aspect-short")
    assert "Disagreement: Krohn 1912" in mars["source_text"]


def test_missing_source_row_fails() -> None:
    text = SOURCES_DOC.read_text(encoding="utf-8")
    broken = "\n".join(line for line in text.splitlines() if "mercury-retrograde-short" not in line)
    with pytest.raises(export.ExportError) as ei:
        export.parse_sources(broken, list(report.ASTROLOGER_RULE_IDS))
    assert ei.value.code == 4 and "mercury-retrograde-short" in str(ei.value)
    with pytest.raises(export.ExportError) as ei:
        export.parse_sources("# no table here\n", ["x"])
    assert ei.value.code == 4


def test_rules_texts_numbers_from_rule_parameters() -> None:
    raw, rs = _real_rules()
    for r in rs.rules:
        allowed = export.rule_parameter_tokens(r) | export.TEXT_CONSTANTS
        toks = export.numbers_in(export.windows_text(r))
        assert all(t in allowed for t in toks), (r.id, toks)
    ecl = rs.get("lunar-eclipse-bearish-window")
    assert {"3", "72"} <= export.rule_parameter_tokens(ecl)
    assert {"3.0°", "0°", "60°", "120°"} <= export.rule_parameter_tokens(rs.get("venus-jupiter-benefic-long"))


# =============================================================================== task 8


def _decode_rle(rle) -> list[int]:
    out: list[int] = []
    for start, length, code in rle:
        assert start == len(out) and length > 0
        out.extend([code] * length)
    return out


def _e1():
    from engine_synth import make_funding, make_ohlcv, make_positions

    opens = [100.0, 100.0, 110.0, 120.0]
    closes = [100.0, 110.0, 120.0, 120.0]
    rows = [(o, max(o, c) * 1.01, min(o, c) * 0.99, c) for o, c in zip(opens, closes)]
    ohlcv = make_ohlcv(rows)
    frame = make_positions(ohlcv.index, [1, 0, 0, 0], rule_id="e1", reasons=["ev-0", "ev-1", None, None])
    funding = make_funding(ohlcv.index, [0.0, 0.0001, 0.0, 0.0])
    return ohlcv, frame, funding


def test_hand_case_e1() -> None:
    """Design "Hand-computed financial case E1", first against engine.run, then the exported fields."""
    ohlcv, frame, funding = _e1()
    cfg = engine.EngineConfig(mode="futures", leverage=1)
    res = engine.run(ohlcv, frame, funding, cfg)
    (tr,) = res.trades.to_dict("records")
    kb = 0.0005 + 0.001 * 1.0005
    assert abs(kb - 0.0015005) < 1e-15
    units = 10000 / (1 + kb) / 100
    assert abs(tr["units"] - 99.850175) < 1e-6 and abs(units - tr["units"]) < 1e-9
    assert abs(tr["entry_fill_price"] - 100.05) < 1e-9
    assert abs(tr["funding"] - 0.9985018) < 1e-6
    assert abs(tr["exit_fill_price"] - 109.945) < 1e-9
    assert abs(tr["commission"] - (9.99001 + 10.97803)) < 1e-4
    assert abs(tr["slippage"] - (4.99251 + 5.49176)) < 1e-4
    assert abs(tr["pnl"] - 966.051) < 1e-3 and tr["exit_reason"] == "signal"
    assert abs(res.equity.iloc[2] - 10966.051) < 1e-3

    dev, _ = export._run_dev_block(rule_id="e1", asset="BTCUSDT", mode="futures", frame=frame, ohlcv=ohlcv,
                                   funding=funding, leverages=(1,), stake=10000.0, years="2020")
    (t,) = dev["trades"]
    b = t["by_leverage"]["1"]
    assert b == {"exists": True, "exit_reason": "signal", "pnl": 0.0966, "pnl_display": "+9.66% of equity",
                 "funding_display": f"{MINUS}0.01% of equity", "costs_display": f"{MINUS}0.31% of equity"}
    assert (t["entry_decision_day"], t["entry_day"], t["exit_decision_day"], t["exit_day"]) == (
        "2020-01-01", "2020-01-02", "2020-01-02", "2020-01-03")
    assert t["entry_fill_price_display"] == "100.05"
    assert t["exit_fill_price_display"] == export.fmt_price(tr["exit_fill_price"])
    assert t["exit_fill_price_display"] in ("109.94", "109.95")
    assert t["reason_event_id"] == "ev-0" and t["exit_reason_event_id"] == "ev-1" and t["position"] == "LONG"
    assert dev["held"] == [[0, 1, 0], [1, 1, 1], [2, 2, 0]] and dev["rule_positions"] == [[0, 1, 1], [1, 3, 0]]
    assert dev["equity"]["1"][0] == 1.0 and dev["equity"]["1"][2] == export.q(res.equity.iloc[2] / 10000, 4)


@pytest.fixture(scope="session")
def synth_files(synth):
    return export.build_files(synth)


def _run_doc(files, rule, asset, mode):
    return json.loads(files[f"runs/astrologer/{rule}/{asset}-{mode}.json"])


def _synth_runs(files):
    for path, b in files.items():
        if path.startswith("runs/"):
            yield path, json.loads(b)


def test_rle_covers_every_day(synth_files) -> None:
    n = 0
    for _, doc in _synth_runs(synth_files):
        d = doc["dev"]
        for key in ("rule_positions", "held"):
            codes = _decode_rle(d[key])
            assert len(codes) == d["n_days"] == SYNTH_T
            assert all(a[2] != b[2] for a, b in zip(d[key], d[key][1:]))  # maximal runs
        n += 1
    assert n == 3 * 2 * 2


def test_held_is_shifted_decisions(synth, synth_files) -> None:
    for path, doc in _synth_runs(synth_files):
        d = doc["dev"]
        dec = _decode_rle(d["rule_positions"])
        held = _decode_rle(d["held"])
        mapped = [max(c, 0) for c in dec] if doc["mode"] == "spot" else dec
        assert held == [0] + mapped[:-1], path
        frame = synth.positions[(doc["rule_id"], doc["asset"])]
        res = engine.run(synth.ohlcv[doc["asset"]], frame, synth.funding[doc["asset"]],
                         engine.EngineConfig(mode=doc["mode"], leverage=1))
        if res.liquidation is None:
            assert held == [engine.POSITION_CODES[x] for x in res.held.tolist()], path


@settings(max_examples=25, deadline=None)
@given(st.data())
def test_prop_spot_never_short_never_leveraged(data) -> None:
    from hypothesis import assume

    from engine_synth import scenarios

    ohlcv, positions, funding, _, _, _ = data.draw(scenarios(mode="spot", max_t=30))
    assume(len(ohlcv) >= 3)
    res = engine.run(ohlcv, positions, funding, engine.EngineConfig(mode="spot"))
    try:
        report.sharpe(res.returns.to_numpy())
    except ValueError:
        assume(False)  # constant non-zero returns: Sharpe is undefined (report Req 3.2), not an export case
    dev, _ = export._run_dev_block(rule_id="test-rule", asset="BTCUSDT", mode="spot", frame=positions, ohlcv=ohlcv,
                                   funding=funding, leverages=(1,), stake=10000.0, years="2020")
    assert dev["leverages"] == ["1"] and list(dev["equity"]) == ["1"]
    assert all(c >= 0 for c in _decode_rle(dev["held"]))
    assert all(t["position"] == "LONG" and list(t["by_leverage"]) == ["1"] for t in dev["trades"])
    assert all(v >= 0.0 for v in dev["equity"]["1"])
    assert all(t["by_leverage"]["1"].get("funding_display") is None for t in dev["trades"])


def _crash_inputs():
    """BTCUSDT falls 45% inside one day in the third LONG window of the moon rule: 3x dies there."""
    from report_synth import random_walk_ohlcv

    base = random_walk_ohlcv(np.random.default_rng(5), SYNTH_T, sigma=0.01)
    frame = _synth_positions(base.index, _synth_events(SYNTH_T))["synth-moon-long-short"]
    pos = frame["position"].tolist()
    longs = [i for i in range(1, SYNTH_T) if pos[i - 1] == "LONG" and (i < 2 or pos[i - 2] != "LONG")]
    crash = longs[2] + 2  # held LONG from longs[2] on; the crash comes two days in
    df = base.copy()
    cols = ["open", "high", "low", "close"]
    df.loc[df.index[crash:], cols] = df.loc[df.index[crash:], cols].to_numpy() * 0.55
    o = base["close"].iloc[crash - 1]
    c = df["close"].iloc[crash]
    df.iloc[crash, df.columns.get_loc("open")] = o
    df.iloc[crash, df.columns.get_loc("high")] = max(o, c) * 1.001
    df.iloc[crash, df.columns.get_loc("low")] = min(o, c) * 0.999
    return make_synth(ohlcv_override={"BTCUSDT": df}, rule_ids=("synth-moon-long-short",)), crash


def test_liquidated_3x_run() -> None:
    inp, crash = _crash_inputs()
    files = export.build_files(inp)
    d = _run_doc(files, "synth-moon-long-short", "BTCUSDT", "futures")["dev"]
    liq = d["liquidation"]["3"]
    assert liq is not None and d["liquidation"]["1"] is None
    day = liq["day"]
    i = (datetime.fromisoformat(day) - datetime(2020, 1, 1)).days
    assert i == crash
    assert all(v == 0.0 for v in d["equity"]["3"][i:]) and min(d["equity"]["3"]) >= 0.0
    assert d["extent"]["3"][0] > 0.0
    assert liq["text"].startswith(f"Liquidated on {day} at 3x: the LONG position") and liq["price_display"] in liq["text"]
    dead = [t for t in d["trades"] if t["by_leverage"]["3"].get("liquidation_day") == day]
    assert len(dead) == 1 and dead[0]["by_leverage"]["3"]["exit_reason"] == "liquidation"
    assert dead[0]["by_leverage"]["3"]["pnl"] == -1.0
    assert liq["trade_id"] == dead[0]["trade_id"]
    after = [t for t in d["trades"] if t["entry_day"] > day]
    assert after and all(t["by_leverage"]["3"] == {"exists": False} for t in after)
    assert all(t["by_leverage"]["1"]["exists"] for t in after)
    assert f"It was liquidated on {day}." in d["summary"]["3"]["text"]
    assert f"liquidated on {day}" in d["alt_text"]["3"]


def test_trades_match_across_leverages(synth) -> None:
    rid, a = "synth-moon-long-short", "BTCUSDT"
    frame = synth.positions[(rid, a)]
    res = {L: engine.run(synth.ohlcv[a], frame, synth.funding[a], engine.EngineConfig(mode="futures", leverage=L))
           for L in (1, 2, 3)}
    dev, _ = export._run_dev_block(rule_id=rid, asset=a, mode="futures", frame=frame, ohlcv=synth.ohlcv[a],
                                   funding=synth.funding[a], leverages=(1, 2, 3), stake=10000.0, years="2020",
                                   results=res)
    for t in dev["trades"]:
        for L in (1, 2, 3):
            tr = res[L].trades
            m = tr[tr["entry_day_utc"].dt.strftime("%Y-%m-%d") == t["entry_day"]]
            if not t["by_leverage"][str(L)]["exists"]:
                assert m.empty
                continue
            assert len(m) == 1
            assert export.fmt_price(m["entry_fill_price"].iloc[0]) == t["entry_fill_price_display"]
            if m["exit_reason"].iloc[0] == "signal":
                assert export.fmt_price(m["exit_fill_price"].iloc[0]) == t["exit_fill_price_display"]
                assert export.fmt_day(m["exit_day_utc"].iloc[0]) == t["exit_day"]
    assert len(dev["trades"]) == len(res[1].trades)


def test_leverage_texts(synth_files) -> None:
    for _, doc in _synth_runs(synth_files):
        for L, s in doc["dev"]["summary"].items():
            has = "Leverage changes risk and can trigger liquidation; verdicts use 1x." in s["text"]
            assert has == (L != "1")
            assert export.forbidden_in(s["text"]) == []
            assert s["text"].startswith(f"At {L}x the account ends at {s['final_equity_display']}")


def test_spot_short_only_rule_is_flat_and_untestable(synth_files) -> None:
    for a in ("BTCUSDT", "ETHUSDT"):
        d = _run_doc(synth_files, "synth-eclipse-short", a, "spot")["dev"]
        assert d["spot_mapped"] is True and d["trades"] == [] and d["leverages"] == ["1"]
        assert set(d["equity"]["1"]) == {1.0}
        assert _decode_rle(d["held"]) == [0] * SYNTH_T and -1 in _decode_rle(d["rule_positions"])
        assert d["untestable"] is True and d["untestable_text"].startswith("Untestable:")
        c = json.loads(synth_files[f"chance/astrologer/synth-eclipse-short/{a}-spot.json"])["dev"]
        assert c["untestable"] is True and c["sharpes"] == [] and c["histogram"] is None and c["cloud"] is None
        assert c["method"] == "degenerate_constant"
    d = _run_doc(synth_files, "synth-eclipse-short", "BTCUSDT", "futures")["dev"]
    assert d["spot_mapped"] is False and d["untestable"] is False and d["untestable_text"] is None


def test_run_1x_equals_verdict(synth, synth_files) -> None:
    for _, doc in _synth_runs(synth_files):
        v = synth.verdict(doc["rule_id"], doc["asset"], doc["mode"])
        frame = synth.positions[(doc["rule_id"], doc["asset"])]
        res = engine.run(synth.ohlcv[doc["asset"]], frame, synth.funding[doc["asset"]],
                         engine.EngineConfig(mode=doc["mode"], leverage=1))
        m = report.run_metrics(res, report.position_codes(frame, doc["mode"]))
        for k in ("sharpe", "total_return", "max_drawdown", "trade_count"):
            assert m[k] == v.dev[k]
        s = doc["dev"]["summary"]["1"]
        assert s["sharpe_display"] == export.fmt_sharpe(v.dev["sharpe"])
        assert s["total_return_display"] == export.fmt_signed_pct(v.dev["total_return"])
        assert s["max_drawdown_display"] == export.fmt_pct(v.dev["max_drawdown"])
        assert s["trade_count"] == v.dev["trade_count"] == len(doc["dev"]["trades"])


# =============================================================================== task 9


def _chance_docs(files):
    for path, b in files.items():
        if path.startswith("chance/"):
            yield path, json.loads(b)


def _rule_of(path):
    _, _, rule, name = path.split("/")
    asset, mode = name[:-5].split("-")
    return rule, asset, mode


def test_cloud_offsets_are_first_drawn(synth, synth_files) -> None:
    n_test = 0
    for path, doc in _chance_docs(synth_files):
        rule, asset, mode = _rule_of(path)
        v = synth.verdict(rule, asset, mode)
        assert doc["test_key"] == v.test_key
        c = doc["dev"]["cloud"]
        if v.untestable:
            assert c is None
            continue
        n = min(100, v.n_null)
        assert c["n_curves"] == n == len(c["curves_milli"]) and c["of"] == v.n_null
        assert c["offsets"] == [int(x) for x in v.null.offsets[:n]]
        assert doc["dev"]["sharpes"] == [export.q(x, 3) for x in v.null.sharpes]
        assert doc["dev"]["n_null"] == v.n_null and doc["dev"]["n_admissible"] == v.null.n_admissible
        n_test += 1
    assert n_test >= 8


def test_cloud_sharpes_equal_null(synth, synth_files) -> None:
    for path, doc in _chance_docs(synth_files):
        rule, asset, mode = _rule_of(path)
        v = synth.verdict(rule, asset, mode)
        if v.untestable:
            continue
        c = doc["dev"]["cloud"]
        cfg1 = engine.EngineConfig(mode=mode, leverage=1)
        mkt = engine.prepare_market(synth.ohlcv[asset], synth.funding[asset], cfg1)
        codes = report.position_codes(synth.positions[(rule, asset)], mode)
        off = np.asarray(c["offsets"], dtype=np.int64)
        S = report.sharpe(engine.returns_fast(mkt, report.shift_codes(codes, off), cfg1))
        assert S.tolist() == v.null.sharpes[: len(off)].tolist()  # exact float equality
        E = report.null_equity_curves(mkt, codes, cfg1, off)
        assert c["curves_milli"] == [[export.milli(E[r, d] / 10000.0) for d in c["day_index"]] for r in range(len(off))]
        assert all(len(row) == len(c["day_index"]) for row in c["curves_milli"])
        assert len(c["oracle_milli"]) == len(c["buy_and_hold_milli"]) == len(c["day_index"])
        assert c["oracle_milli"][0] == c["buy_and_hold_milli"][0] == 1000
    assert export.cloud_gate(synth_files, synth) == []


def test_cloud_gate_detects_wrong_offsets(synth, synth_files) -> None:
    path = "chance/astrologer/synth-moon-long-short/BTCUSDT-futures.json"
    doc = json.loads(synth_files[path])
    doc["dev"]["cloud"]["offsets"] = doc["dev"]["cloud"]["offsets"][::-1]
    bad = dict(synth_files)
    bad[path] = export.canonical_json(doc)
    probs = export.cloud_gate(bad, synth)
    assert [p.kind for p in probs] == ["cloud_gate"] and probs[0].path == path


def test_histogram_rule(synth_files) -> None:
    for _, doc in _chance_docs(synth_files):
        h = doc["dev"]["histogram"]
        if h is None:
            continue
        e = h["edges"]
        assert len(e) == 41 and len(h["counts"]) == 40
        assert all(b > a for a, b in zip(e, e[1:]))
        assert all(export.q(x, 3) == x for x in e)
        assert sum(h["counts"]) == doc["dev"]["n_null"] == len(doc["dev"]["sharpes"])
        assert e[0] <= min(doc["dev"]["sharpes"] + [h["real_x"]]) and e[-1] >= max(doc["dev"]["sharpes"] + [h["real_x"]])
    h = export.histogram([0.1, 0.2, 0.2, 0.35], 0.5, 4)
    assert h == {"edges": [0.1, 0.2, 0.3, 0.4, 0.5], "counts": [1, 2, 1, 0], "real_x": 0.5}  # 0.35 is in [0.3, 0.4)
    h = export.histogram([-0.004, 0.0], 0.0, 4)
    assert h["edges"] == [-0.01, -0.007, -0.004, -0.001, 0.002] and h["counts"] == [0, 0, 1, 1]  # -0.004 in [-0.004, -0.001), 0.0 in [-0.001, 0.002)
    h = export.histogram([0.3, 0.3], 0.3, 2)
    assert h["edges"] == [0.3, 0.301, 0.302] and h["counts"] == [2, 0]


def test_day_index_includes_last_day() -> None:
    di = export.day_index(1461, 7)
    assert len(di) == 210 and di[:3] == [0, 7, 14] and di[-2:] == [1456, 1460]
    assert export.day_index(15, 7) == [0, 7, 14]
    inp = make_synth(1461, rule_ids=("synth-moon-long-short",))
    files = export.build_files(inp)
    c = json.loads(files["chance/astrologer/synth-moon-long-short/BTCUSDT-futures.json"])["dev"]["cloud"]
    assert c["day_index"] == di and all(len(r) == 210 for r in c["curves_milli"]) and len(c["oracle_milli"]) == 210


def test_untestable_chance_block(synth_files) -> None:
    doc = json.loads(synth_files["chance/astrologer/synth-eclipse-short/ETHUSDT-spot.json"])
    d = doc["dev"]
    assert d["untestable"] is True and d["untestable_text"].startswith("Untestable:")
    assert d["sharpes"] == [] and d["histogram"] is None and d["cloud"] is None
    assert d["p_display"] is None and d["median_display"] is None and d["n_null"] == 0
    assert d["rank_text"].startswith("No rank") and doc["test"] == {"status": "sealed"}
    fut = json.loads(synth_files["chance/astrologer/synth-eclipse-short/ETHUSDT-futures.json"])["dev"]
    assert fut["untestable"] is False and fut["untestable_text"] is None
    assert fut["buy_and_hold_caveat_text"].startswith("Reference only") and d["buy_and_hold_caveat_text"] is None
    assert fut["method_text"].endswith("Futures are simulated on spot candles with the perpetual's historical funding.")


def test_exhaustive_method_text() -> None:
    inp = make_synth(rule_ids=("synth-moon-long-short",), n_null=1000)
    v = inp.verdict("synth-moon-long-short", "BTCUSDT", "spot")
    assert v.null.method == "circular_shift_exhaustive" and v.n_null < 1000
    files = export.build_files(inp)
    d = json.loads(files["chance/astrologer/synth-moon-long-short/BTCUSDT-spot.json"])["dev"]
    n = str(v.n_null)
    assert d["method_text"].startswith(f"Chance is the same rule on all {n} admissible shifted calendars")
    assert f"of all {n} admissible fake astrologers" in d["rank_text"]
    assert d["cloud"]["n_curves"] == min(100, v.n_null)


# =============================================================================== task 10


def _verdicts(files):
    return json.loads(files["verdicts.json"])


def test_certificate_order(synth, synth_files) -> None:
    doc = _verdicts(synth_files)
    keys = [c["test_key"] for c in doc["certificates"]]
    fam = list(synth.dev_report.family.keys)
    assert keys[: len(fam)] == fam and doc["family"]["keys"] == fam
    rules_order = [r.id for r in synth.rule_set.rules]
    rest = keys[len(fam):]
    want = [report.test_key("astrologer", r, a, "spot", 1, "dev", "direction") for r in rules_order
            for a in ("BTCUSDT", "ETHUSDT")]
    assert rest == want
    assert all(c["status"] == "descriptive" for c in doc["certificates"][len(fam):])
    assert doc["oracle_summary_text"]["machine"] is None


def test_pending_members_have_no_certificate(synth) -> None:
    fam = tuple(synth.dev_report.family.keys) + ("machine|machine|BTCUSDT|futures|1|dev|direction",
                                                  "machine|machine|ETHUSDT|futures|1|dev|direction")
    final, summary = report.apply_family(synth.dev_report.verdicts, fam)
    inp = dataclasses.replace(synth, dev_report=dataclasses.replace(synth.dev_report, verdicts=final, family=summary))
    doc = export._verdicts_payload(inp)
    keys = [c["test_key"] for c in doc["certificates"]]
    assert not any(k.startswith("machine|") for k in keys)
    assert doc["family"]["pending"] == list(fam[-2:]) and doc["family"]["n_pending"] == 2
    assert doc["family"]["n_astrologer"] == 6 and doc["family"]["m"] == 8
    assert "count with p = 1" in doc["family"]["text"] and doc["family"]["family_complete"] is False
    assert doc["family"]["text"].startswith("8 pre-registered tests share one Holm correction at 0.05: 6 Astrologer")


def _with_detection(v, **kw):
    return dataclasses.replace(v, detection=dataclasses.replace(v.detection, **kw))


def test_detection_fallback(synth) -> None:
    v = next(x for x in synth.dev_report.verdicts if x.in_family and not x.untestable)
    m = synth.dev_report.family.m
    # with n_null = 50 and m = 6 the permutation limit does not exist (null_too_small), so it is set here
    assert v.detection.headline == "analytic" and "null_too_small" in v.detection.reasons
    v = _with_detection(v, headline="permutation", mde_perm=0.0021, reasons=())
    c = export._certificate(synth, v, m)
    assert c["lines"]["detection_kind"] == "permutation"
    assert c["lines"]["detection"] == export.fmt_detection(v.detection.mde_perm)
    assert c["notes"]["detection_fraction"] == export.q(v.detection.mde_perm, 6)
    gap = _with_detection(v, mde_perm=-0.001, reasons=("non_positive_gap",))
    c = export._certificate(synth, gap, m)
    assert c["lines"]["detection_kind"] == "analytic"
    assert c["lines"]["detection"] == export.fmt_detection(v.detection.mde_analytic)
    assert "non_positive_gap" in c["notes"]["warnings"] and "2.8 standard errors" in c["texts"]["detection"]
    none = _with_detection(v, mde_perm=None, mde_analytic=None, headline=None)
    c = export._certificate(synth, none, m)
    assert c["lines"]["detection"] is None and c["lines"]["detection_kind"] is None
    assert c["texts"]["detection"] == "No detection limit: the rule never held a position in this mode."
    assert c["notes"]["detection_fraction"] is None


def test_certificate_fields_copied_from_verdict(synth, synth_files) -> None:
    by_key = {v.test_key: v for v in synth.dev_report.verdicts}
    certs = _verdicts(synth_files)["certificates"]
    assert len(certs) == len(by_key)
    for c in certs:
        v = by_key[c["test_key"]]
        assert (c["status"], c["holm_pass"], c["untestable"], c["in_family"]) == (
            v.status, v.holm_pass, v.untestable, v.in_family)
        assert c["alive"] is None and c["test"] == {"status": "sealed"}
        assert c["lines"]["dev_sharpe"] == export.fmt_sharpe(v.dev["sharpe"])
        assert c["lines"]["m"] == str(synth.dev_report.family.m)
        assert c["notes"]["k"] == v.k and c["notes"]["n_null"] == v.n_null and c["notes"]["beats"] == v.beats
        if v.untestable:
            assert c["lines"]["p"] is None and c["lines"]["chance_median"] is None
        else:
            assert c["lines"]["p"] == export.fmt_p(v.k, v.n_null)
        if v.in_family:
            assert c["lines"]["p_holm"] == export.fmt_p4(v.p_holm)
            want = "Cause of death" if v.status == "dev_fail" else "Status"
            assert c["texts"]["cause_label"] == want
        else:
            assert c["lines"]["p_holm"] is None
            assert "Not in the pre-registered family" in c["texts"]["verdict"]


def test_texts_numbers_from_displays(synth, synth_files) -> None:
    probs = export.text_problems(synth_files, synth.rule_set)
    assert probs == []
    n = sum(len(export.text_scopes(p, json.loads(b), synth.rule_set)) for p, b in synth_files.items())
    assert n > 100
    # a planted number that no Display string of the object carries is caught
    doc = _verdicts(synth_files)
    doc["certificates"][0]["texts"]["verdict"] += " Its Sharpe was 9.87."
    bad = dict(synth_files)
    bad["verdicts.json"] = export.canonical_json(doc)
    probs = export.text_problems(bad, synth.rule_set)
    assert [p.kind for p in probs] == ["text_numbers"] and "9.87" in probs[0].detail


# =============================================================================== task 11


def _product_disclaimer() -> list[str]:
    text = (REPO / ".kiro" / "steering" / "product.md").read_text(encoding="utf-8")
    sec = text.split("## Mandatory disclaimer", 1)[1].split("\n## ", 1)[0]
    return [ln[2:].replace("**", "").strip() for ln in sec.splitlines() if ln.startswith("- ")]


def test_disclaimer_matches_product_md(synth_files) -> None:
    paras = _product_disclaimer()
    assert len(paras) == 3 and list(export.DISCLAIMER_FULL) == paras
    man = json.loads(synth_files["manifest.json"])
    assert man["disclaimer"]["full"] == paras
    assert man["disclaimer"]["short"] == "Entertainment only. Not financial advice. Paper trading only."


def test_availability_not_built(synth_files) -> None:
    man = json.loads(synth_files["manifest.json"])
    assert man["availability"] == {
        "astrologer": "built", "chance_astrologer": "built", "verdicts": "built", "machine": "not_built",
        "chance_machine": "not_built", "menu": "not_built", "conviction": "not_built"}
    assert not any(p.startswith(("machine/", "menu/", "chance/machine/")) for p in synth_files)
    m = man["methods"]
    assert set(m) == {"fills_text", "costs_text", "futures_text", "funding_text", "leverage_text"}
    assert m["costs_text"] == "Every fill pays 0.1% commission and 0.05% slippage."
    assert "data.binance.vision/data/spot/" in m["futures_text"] and "futures/um" in m["futures_text"]
    assert "documented approximation" in m["funding_text"] and "Verdicts use 1x." in m["leverage_text"]
    assert man["stake"] == {"value": 10000, "unit": "USDT", "display": "10,000 paper USDT"}
    assert man["costs"]["display"] == "0.1% commission + 0.05% slippage per fill"
    assert man["periods"]["test"] == {"start_day": "2024-01-01", "end_day": "2026-10-31", "n_days": 1035}
    assert man["test_period"] == {"status": "sealed"} and man["fixture"] is True


def test_build_id_inputs_only(synth, monkeypatch) -> None:
    import platform
    import socket
    import time

    def boom(*a, **k):
        raise AssertionError("build_id must not read the clock, the host or the environment")

    for mod, name in ((time, "time"), (time, "time_ns"), (socket, "gethostname"), (platform, "node"), (os, "getcwd")):
        monkeypatch.setattr(mod, name, boom)
    monkeypatch.setattr(os, "environ", {})
    a = export.build_id(synth)
    assert re.fullmatch(r"[0-9a-f]{64}", a) and export.build_id(synth) == a
    assert export.build_id(dataclasses.replace(synth, ephemeris_sha256="e" * 64)) != a
    assert export.build_id(dataclasses.replace(synth, market_files=(("raw/BTCUSDT/x.zip", "f" * 64),))) != a
    assert export.build_id(dataclasses.replace(synth, config=dataclasses.replace(synth.config, cloud_step_days=8))) != a


def test_manifest_last_and_hashes(synth_files) -> None:
    import hashlib

    assert list(synth_files)[-1] == "manifest.json"
    man = json.loads(synth_files["manifest.json"])
    paths = [f["path"] for f in man["files"]]
    assert "manifest.json" not in paths and paths == sorted(p for p in synth_files if p != "manifest.json")
    for f in man["files"]:
        b = synth_files[f["path"]]
        assert f["bytes"] == len(b) and f["sha256"] == hashlib.sha256(b).hexdigest()
        assert f["schema"] == json.loads(b)["schema"] and f["schema_version"] == 1


def test_envelope_and_schema_shapes(synth_files) -> None:
    ids = set()
    names = set()
    for path, b in synth_files.items():
        doc = json.loads(b)
        assert doc["schema"] == export.schema_for(path) and doc["schema_version"] == 1
        assert b == export.canonical_json(doc)
        ids.add(doc["build_id"])
        names.add(doc["schema"])
        probs: list = []
        export._check_shapes(path, doc, probs)
        assert probs == [], path
    assert len(ids) == 1
    assert names == {"astral-autopsy/" + n for n in ("manifest", "sky-index", "sky-year", "events", "market",
                                                      "astrologer-rules", "run", "chance", "verdicts",
                                                      "live-index", "live-detection")}
    assert len(synth_files) == 1 + 1 + 1 + 1 + 1 + 1 + 12 + 12 + 1 + 2  # + live/index.json, live/detection.json


@settings(max_examples=4, deadline=None)
@given(st.randoms(use_true_random=False))
def test_prop_byte_identical_in_process(synth, synth_files, rnd) -> None:
    """Shuffled insertion order of every input mapping gives the same bytes."""
    def shuffled(m):
        items = list(m.items())
        rnd.shuffle(items)
        return dict(items)

    inp = dataclasses.replace(synth, positions=shuffled(synth.positions), event_lons=shuffled(synth.event_lons),
                              ohlcv=shuffled(synth.ohlcv), funding=shuffled(synth.funding),
                              sources=shuffled(synth.sources),
                              sky_years={y: shuffled(v) for y, v in synth.sky_years.items()})
    assert export.build_files(inp) == synth_files


def test_byte_identical_across_processes(synth_files) -> None:
    import hashlib
    import subprocess
    import sys

    code = (
        "import sys, json, hashlib; sys.path.insert(0, 'tests'); import test_export as t; "
        "from astral_autopsy import export; f = export.build_files(t.make_synth()); "
        "print(json.dumps({p: hashlib.sha256(b).hexdigest() for p, b in f.items()}))"
    )
    want = {p: hashlib.sha256(b).hexdigest() for p, b in synth_files.items()}
    for seed in ("1", "4242"):
        env = {**os.environ, "PYTHONHASHSEED": seed}
        out = subprocess.run([sys.executable, "-c", code], cwd=REPO, env=env, capture_output=True, text=True,
                             timeout=120)
        assert out.returncode == 0, out.stderr[-2000:]
        assert json.loads(out.stdout.strip().splitlines()[-1]) == want


# =============================================================================== task 12


def test_no_unseal_in_source() -> None:
    import inspect

    from astral_autopsy import cli

    assert "unseal_test" not in (REPO / "src" / "astral_autopsy" / "export.py").read_text(encoding="utf-8")
    assert "unseal_test" not in inspect.getsource(cli._cmd_build)
    assert "unseal_test" not in inspect.getsource(cli._add_build)


class _StopAfterMarket(Exception):
    pass


def test_loads_dev_range_only(tmp_path, monkeypatch) -> None:
    """collect_inputs asks the market module for [DEV_START, DEV_END) only, without lifting the seal."""
    from astral_autopsy import sky_ephemeris
    from report_synth import day_index, make_funding, random_walk_ohlcv

    calls = []

    def fake_ohlcv(sym, t0, t1, **kw):
        calls.append(("ohlcv", sym, t0, t1, tuple(sorted(kw))))
        n = (t1 - t0).days
        return random_walk_ohlcv(np.random.default_rng(1), n)

    def fake_funding(sym, t0, t1, **kw):
        calls.append(("funding", sym, t0, t1, tuple(sorted(kw))))
        return "events"

    def fake_daily(events, t0, t1):
        return make_funding(day_index((t1 - t0).days), [0.0] * (t1 - t0).days)

    def stop(*a, **k):
        raise _StopAfterMarket()

    monkeypatch.setattr(market, "load_ohlcv", fake_ohlcv)
    monkeypatch.setattr(market, "load_funding", fake_funding)
    monkeypatch.setattr(market, "daily_funding", fake_daily)
    monkeypatch.setattr(export, "market_file_hashes", lambda cfg, root: (("raw/x", "0" * 64),))
    monkeypatch.setattr(sky_ephemeris, "load_ephemeris", stop)
    monkeypatch.setattr(export, "_ephemeris_file", lambda: tmp_path / "de421.bsp")
    (tmp_path / "de421.bsp").write_bytes(b"x")
    for cfg in (export.DEFAULT_BUILD_CONFIG,
                dataclasses.replace(export.DEFAULT_BUILD_CONFIG, fixture=True, period_end_exclusive="2020-04-01",
                                    reference_report=None, machine_results=None)):
        calls.clear()
        with pytest.raises(_StopAfterMarket):
            export.collect_inputs(cfg, data_root=tmp_path, repo_root=REPO)
        assert {c[1] for c in calls} == {"BTCUSDT", "ETHUSDT"} and len(calls) == 4
        for _, _, t0, t1, kw in calls:
            assert t0 == cfg.start and t1 == cfg.end and t1 <= market.DEV_END
            assert kw == ("data_root",)
    bad = dataclasses.replace(export.DEFAULT_BUILD_CONFIG, period_end_exclusive="2024-01-02")
    with pytest.raises(export.ExportError) as ei:
        export.collect_inputs(bad, data_root=tmp_path, repo_root=REPO)
    assert ei.value.code == 4


def test_seal_scan_clean(synth, synth_files) -> None:
    assert export.seal_scan(synth_files, synth.config) == []


def _mutate(files, path, fn):
    doc = json.loads(files[path])
    fn(doc)
    out = dict(files)
    out[path] = export.canonical_json(doc)
    return out


def test_seal_scan_detects_each_violation(synth, synth_files) -> None:
    run = "runs/astrologer/synth-moon-long-short/BTCUSDT-futures.json"
    chance = "chance/astrologer/synth-moon-long-short/BTCUSDT-futures.json"

    def first_trade(d):
        return d["dev"]["trades"][0]

    cases = {
        "test block": (run, lambda d: d.__setitem__("test", {"status": "evaluated"})),
        "manifest test_period": ("manifest.json", lambda d: d.__setitem__("test_period", {"status": "evaluated"})),
        "alive": ("verdicts.json", lambda d: d["certificates"][0].__setitem__("alive", False)),
        "period": ("market/dev.json", lambda d: d.__setitem__("period", "test")),
        "start_day": ("market/dev.json", lambda d: d.__setitem__("start_day", "2024-01-01")),
        "n_days": ("events/dev.json", lambda d: d.__setitem__("n_days", SYNTH_T + 1)),
        "equity length": (run, lambda d: d["dev"]["equity"]["2"].append(1.0)),
        "rle length": (run, lambda d: d["dev"]["held"].append([SYNTH_T, 1, 0])),
        "close length": ("market/dev.json", lambda d: d["assets"]["BTCUSDT"]["close"].append(1.0)),
        "cloud row": (chance, lambda d: d["dev"]["cloud"]["curves_milli"][3].append(1000)),
        "day_index": (chance, lambda d: d["dev"]["cloud"].__setitem__("day_index", d["dev"]["cloud"]["day_index"][:-1])),
        "trade day": (run, lambda d: first_trade(d).__setitem__("exit_day", "2024-01-02")),
        "date in summary text": (run, lambda d: d["dev"]["summary"]["1"].__setitem__("text", "Seen on 2024-03-01.")),
        "date in label_text": ("events/dev.json", lambda d: d["events"][0].__setitem__("label_text", "Full Moon of 2025-01-13")),
        "date in certificate texts": ("verdicts.json", lambda d: d["certificates"][0]["texts"].__setitem__("cause", "2026-05-05")),
        "date in rules": ("astrologer/rules.json", lambda d: d["rules"][0].__setitem__("claim", "valid until 2024-12-31")),
        "nested test": (chance, lambda d: d["dev"].__setitem__("test", {"sharpe": 1.0})),
    }
    for name, (path, fn) in cases.items():
        probs = export.seal_scan(_mutate(synth_files, path, fn), synth.config)
        assert probs and all(p.kind == "seal" and p.path == path for p in probs), name
    # allowlisted: an event instant after the period (a referenced crossing) and the manifest's test labels
    ok = _mutate(synth_files, "events/dev.json", lambda d: d["events"][-1].__setitem__("ts_utc", "2024-01-02T03:04:05Z"))
    assert export.seal_scan(ok, synth.config) == []


def test_trade_reasons_resolve(synth_files) -> None:
    assert export.reference_problems(synth_files) == []
    used = {t["reason_event_id"] for _, d in _synth_runs(synth_files) for t in d["dev"]["trades"]}
    victim = sorted(x for x in used if x)[0]
    bad = _mutate(synth_files, "events/dev.json",
                  lambda d: d.__setitem__("events", [e for e in d["events"] if e["id"] != victim]))
    probs = export.reference_problems(bad)
    assert probs and all(p.kind == "references" for p in probs)
    dup = _mutate(synth_files, "events/dev.json", lambda d: d["events"].append(d["events"][0]))
    assert any("unique" in p.detail for p in export.reference_problems(dup))


def test_budgets_enforced(synth, synth_files) -> None:
    assert [p.path for p in export.budget_problems(synth_files)] in ([], ["manifest.json"])
    big = dict(synth_files)
    big["verdicts.json"] = synth_files["verdicts.json"] + b" " * (81 * 1024)
    probs = export.budget_problems(big)
    assert any(p.kind == "budget" and p.path == "verdicts.json" for p in probs)
    noisy = dict(synth_files)
    noisy["sky/2020.json"] = bytes(np.random.default_rng(0).integers(0, 256, 20 * 1024, dtype=np.uint8))
    assert any(p.path == "sky/2020.json" for p in export.budget_problems(noisy))  # gzip Budget (12 KB)
    assert export.budget_for("runs/astrologer/x/BTCUSDT-spot.json") == (120 * 1024, 35 * 1024)
    assert any(p.kind == "budget" and p.path == "extra/file.json" for p in export.budget_problems({"extra/file.json": b"{}"}))
    rows = export.measure(synth_files)
    assert [r[0] for r in rows] == sorted(synth_files)
    assert all(r[2] == len(__import__("gzip").compress(synth_files[r[0]], 6, mtime=0)) for r in rows)


def test_reference_gate(synth) -> None:
    import copy

    ref = json.loads(json.dumps(synth.dev_report.to_dict()))
    inp = dataclasses.replace(synth, reference=ref, rules_bytes_sha256=ref["meta"]["rules_sha256"])
    assert export.reference_gate(inp) == []
    i = next(j for j, x in enumerate(ref["verdicts"]) if not x["untestable"] and x["k"] < x["n_null"])
    key = ref["verdicts"][i]["test_key"]

    def perturbed(fn):
        r = copy.deepcopy(ref)
        fn(r)
        return export.reference_gate(dataclasses.replace(inp, reference=r))

    cases = {
        "k": lambda r: r["verdicts"][i].__setitem__("k", r["verdicts"][i]["k"] + 1),
        "sharpe": lambda r: r["verdicts"][i]["dev"].__setitem__("sharpe", r["verdicts"][i]["dev"]["sharpe"] + 0.01),
        "offset": lambda r: r["verdicts"][i]["null"]["offsets"].__setitem__(5, r["verdicts"][i]["null"]["offsets"][5] + 1),
        "status": lambda r: r["verdicts"][i].__setitem__("status", "dev_pass"),
    }
    for name, fn in cases.items():
        probs = perturbed(fn)
        assert probs and all(p.kind == "reference" and key in p.detail for p in probs), name
    probs = perturbed(lambda r: r["meta"].__setitem__("rules_sha256", "f" * 64))
    assert [p.detail for p in probs] == ["differs: meta.rules_sha256", "differs: rules_sha256 of the rules file bytes"]
    tiny = perturbed(lambda r: r["verdicts"][i]["dev"].__setitem__("sharpe", r["verdicts"][i]["dev"]["sharpe"] + 1e-13))
    assert tiny == []  # compared after the rounding of Req 5, as the design pins


# =============================================================================== task 13


def _nonfixture_manifest(paths) -> bytes:
    return export.canonical_json({"schema": "astral-autopsy/manifest", "schema_version": 1, "build_id": "0" * 64,
                                  "fixture": False, "files": [{"path": p} for p in sorted(paths)]})


def test_publish_refuses_forbidden_out_dirs(synth_files) -> None:
    for rel in ("data/sample/x", ".kiro/x", "results/x", "rules/x", "src/x", "tests/x", "docs/x"):
        target = REPO / rel
        assert not target.exists()
        with pytest.raises(export.ExportError) as ei:
            export.publish(synth_files, target)
        assert ei.value.code == 2 and not target.exists()
        with pytest.raises(export.ExportError):
            export.preflight_out(target)


def test_publish_refuses_foreign_files(tmp_path, synth_files) -> None:
    out = tmp_path / "data"
    out.mkdir()
    (out / ".gitkeep").write_text("")
    export.publish(synth_files, out)  # .gitkeep alone is fine
    assert (out / ".gitkeep").exists() and (out / "manifest.json").read_bytes() == synth_files["manifest.json"]
    other = tmp_path / "other"
    (other / "sub").mkdir(parents=True)
    (other / "sub" / "hand-made.json").write_text("{}")
    with pytest.raises(export.ExportError) as ei:
        export.publish(synth_files, other)
    assert ei.value.code == 2 and "sub/hand-made.json" in str(ei.value)
    assert sorted(p.name for p in other.rglob("*") if p.is_file()) == ["hand-made.json"]


def test_publish_refuses_fixture_manifest(tmp_path, synth_files) -> None:
    out = tmp_path / "data"
    export.publish(synth_files, out)  # empty out: allowed
    with pytest.raises(export.ExportError) as ei:  # the manifest there says fixture: true
        export.publish(synth_files, out)
    assert ei.value.code == 2 and "fixture" in str(ei.value)
    (out / "manifest.json").write_bytes(export.canonical_json({"schema": "something/else", "fixture": False}))
    with pytest.raises(export.ExportError):
        export.publish(synth_files, out)


def test_publish_manifest_last(tmp_path, synth_files, monkeypatch) -> None:
    order = []
    real = os.replace

    def rec(src, dst):
        order.append(Path(dst).relative_to(tmp_path / "data").as_posix())
        return real(src, dst)

    monkeypatch.setattr(export.os, "replace", rec)
    export.publish(synth_files, tmp_path / "data")
    assert order[-1] == "manifest.json" and order[:-1] == sorted(p for p in synth_files if p != "manifest.json")
    assert not [p for p in (tmp_path / "data").rglob("*.tmp")]


def test_publish_removes_only_listed_stale_files(tmp_path, synth_files) -> None:
    out = tmp_path / "data"
    stale = "runs/astrologer/old-rule/BTCUSDT-spot.json"
    keep_dir = out / "runs" / "astrologer" / "old-rule"
    keep_dir.mkdir(parents=True)
    (keep_dir / "BTCUSDT-spot.json").write_text("{}")
    (out / "sky").mkdir()
    (out / "sky" / "2020.json").write_text("{}")
    (out / ".gitkeep").write_text("")
    (out / "manifest.json").write_bytes(_nonfixture_manifest([stale, "sky/2020.json"]))
    export.publish(synth_files, out)
    assert not (out / stale).exists() and not keep_dir.exists()  # stale file and its empty directory removed
    assert (out / "runs" / "astrologer").is_dir() and (out / ".gitkeep").exists()
    assert (out / "sky" / "2020.json").read_bytes() == synth_files["sky/2020.json"]
    present = sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file() and p.name != ".gitkeep")
    assert present == sorted(synth_files)


def test_check_detects_changed_byte_and_extra_file(tmp_path, synth_files) -> None:
    out = tmp_path / "data"
    export.publish(synth_files, out)
    assert export.check(synth_files, out) == []
    f = out / "verdicts.json"
    b = bytearray(f.read_bytes())
    b[10] ^= 1
    f.write_bytes(bytes(b))
    (out / "extra.json").write_text("{}")
    probs = export.check(synth_files, out)
    assert {(p.path, p.detail) for p in probs} == {
        ("verdicts.json", "bytes differ"), ("extra.json", "file in the out directory is not produced by this export")}
    (out / "sky" / "index.json").unlink()
    assert any(p.path == "sky/index.json" for p in export.check(synth_files, out))


def test_cli_build_has_no_tuning_options() -> None:
    from astral_autopsy import cli

    parser = cli.build_parser()
    sub = next(a for a in parser._actions if a.__class__.__name__ == "_SubParsersAction")
    build = sub.choices["build"]
    opts = sorted(o for a in build._actions for o in a.option_strings)
    assert opts == ["--check", "--data-root", "--out", "-h", "--help"] or opts == sorted(
        ["--check", "--data-root", "--out", "-h", "--help"])
    with pytest.raises(SystemExit):
        parser.parse_args(["build", "--out", "x", "--seed", "1"])
    with pytest.raises(SystemExit):
        parser.parse_args(["build"])  # --out is required


def test_cli_build_family_pending_exits_5(tmp_path, monkeypatch) -> None:
    from astral_autopsy import cli

    monkeypatch.setattr(report, "DEFAULT_FAMILY_PENDING_OWNER", True)
    out = tmp_path / "out"
    assert cli.main(["build", "--out", str(out)]) == 5
    assert not out.exists()


def test_cli_missing_cache_exits_3_no_files(tmp_path) -> None:
    from astral_autopsy import cli

    out = tmp_path / "out"
    assert cli.main(["build", "--out", str(out), "--data-root", str(tmp_path / "no-such-cache")]) == 3
    assert not out.exists()
    assert cli.main(["build", "--out", str(REPO / "docs" / "data")]) == 2
    assert not (REPO / "docs" / "data").exists()


# ------------------------------------------------------------------ fixture export on data/sample (slow)

SAMPLE_ROOT = REPO / "data" / "sample"
FIXTURE_CFG = dataclasses.replace(export.DEFAULT_BUILD_CONFIG, fixture=True, period_end_exclusive="2020-04-01",
                                  sky_years=(2020,), reference_report=None, machine_results=None)


def _fixture_stats(dev_inputs: report.DevInputs) -> report.DevReport:
    """A test-only stand-in for build_dev_report on the 91-day sample: n_null = 50 and a synthetic family
    of the sample's 10 futures keys (not the pre-registered DEFAULT_FAMILY)."""
    rule_ids = tuple(dict.fromkeys(r for r, _ in dev_inputs.positions))
    assets = tuple(dev_inputs.ohlcv)
    return _synth_dev_report(dev_inputs.ohlcv, dev_inputs.funding, dev_inputs.positions, rule_ids, assets, n_null=50)


@pytest.fixture(scope="session")
def fixture_build(ephemeris):
    inputs = export.collect_inputs(FIXTURE_CFG, data_root=SAMPLE_ROOT, repo_root=REPO, stats=_fixture_stats)
    files = export.build_files(inputs)
    return {"inputs": inputs, "files": files, "problems": export.validate(files, inputs)}


def test_fixture_export_end_to_end(fixture_build) -> None:
    inputs, files = fixture_build["inputs"], fixture_build["files"]
    assert fixture_build["problems"] == []
    man = json.loads(files["manifest.json"])
    assert man["fixture"] is True and man["periods"]["dev"]["n_days"] == 91
    assert len(files) == 1 + 1 + 1 + 1 + 1 + 1 + 20 + 20 + 1 + 2 + 2  # + sky/chart.json, its licence, live/ (2)
    assert export.reference_problems(files) == []
    assert export.cloud_gate(files, inputs) == []
    assert export.seal_scan(files, inputs.config) == []
    n_trades = 0
    for path, b in files.items():
        if path.startswith("runs/"):
            for t in json.loads(b)["dev"]["trades"]:
                assert t["seance_text"] and export.numbers_in(t["seance_text"]) == []
                n_trades += 1
    assert n_trades > 10
    methods = {json.loads(b)["dev"]["method"] for p, b in files.items() if p.startswith("chance/")}
    assert "circular_shift_exhaustive" in methods and "degenerate_constant" in methods
    assert export.build_files(inputs) == files  # deterministic in process
    assert all(e["id"] for e in json.loads(files["events/dev.json"])["events"])


def test_fixture_budgets_unscaled(fixture_build) -> None:
    assert export.budget_problems(fixture_build["files"]) == []


# =============================================================================== task 14: committed web/data/

WEB_DATA = REPO / "web" / "data"
REFERENCE = REPO / "results" / "dev-report-2026-12-02.json"
MACHINE_DEV = REPO / "results" / "machine-dev-2026-12-02.json"


def _chance_path(oracle: str, rule: str, asset: str, mode: str) -> str:
    return export.machine_chance_path(asset, mode) if oracle == "machine" else f"chance/astrologer/{rule}/{asset}-{mode}.json"


def _run_path(oracle: str, rule: str, asset: str, mode: str) -> str:
    return export.machine_run_path(asset, mode) if oracle == "machine" else f"runs/astrologer/{rule}/{asset}-{mode}.json"


@pytest.fixture(scope="module")
def committed() -> dict[str, bytes]:
    assert (WEB_DATA / "manifest.json").is_file(), "web/data/ has not been exported"
    return {p.relative_to(WEB_DATA).as_posix(): p.read_bytes()
            for p in sorted(WEB_DATA.rglob("*")) if p.is_file() and p.name != ".gitkeep"}


@pytest.fixture(scope="module")
def ref_view() -> dict:
    return export.reference_view(json.loads(REFERENCE.read_bytes()))


def test_committed_matches_reference_report(committed, ref_view) -> None:
    rv = ref_view
    ref = json.loads(REFERENCE.read_bytes())
    ver = json.loads(committed["verdicts.json"])
    assert ver["family"]["keys"] == rv["family.keys"] and ver["family"]["m"] == rv["family.m"]
    assert ver["family"]["pending"] == rv["family.pending"]
    assert ver["family"]["family_complete"] == rv["family.family_complete"]
    assert ver["family"]["pending_owner"] == rv["family.pending_owner"]
    assert len(ver["certificates"]) == len(ref["verdicts"]) == 24
    for c in ver["certificates"]:
        p = f"verdict.{c['test_key']}."
        for k in ("status", "holm_pass", "untestable", "in_family"):
            assert c[k] == rv[p + k], (c["test_key"], k)
        assert c["lines"]["dev_sharpe"] == rv[p + "dev.sharpe_display"]
        assert c["lines"]["p"] == (None if c["untestable"] else rv[p + "p_display"])
        assert c["lines"]["chance_median"] == (None if c["untestable"] else rv[p + "null.median_display"])
        assert c["lines"]["p_holm"] == rv[p + "p_holm_display"]
        if c["in_family"]:
            assert c["lines"]["p_holm"] == rv[f"holm.{c['test_key']}.p_holm"]
        assert c["lines"]["m"] == str(rv["family.m"])
        det = rv[p + "detection"]
        assert [c["lines"]["detection_kind"], c["lines"]["detection"]] == (det or [None, None])
        n = c["notes"]
        assert (n["k"], n["n_null"], n["beats"], n["n_admissible"], n["n_active"], n["method"]) == (
            rv[p + "k"], rv[p + "n_null"], rv[p + "beats"], rv[p + "null.n_admissible"], rv[p + "dev.n_active"],
            rv[p + "null.method"])
        if _committed_opened(committed):  # R30: the test block follows from the final file, alive from its numbers
            assert c["test"]["status"] == export.OPENED and c["alive"] is c["test"]["alive"]
        else:
            assert c["alive"] is None and c["test"] == {"status": "sealed"}
    for x in ref["verdicts"]:
        key, p = x["test_key"], f"verdict.{x['test_key']}."
        rule, asset, mode = x["rule_id"], x["asset"], x["mode"]
        ch = json.loads(committed[_chance_path(x["oracle"], rule, asset, mode)])
        d = ch["dev"]
        assert ch["test_key"] == key
        assert ch["test"] == {"status": "sealed"} or (_committed_opened(committed) and ch["test"]["status"] == export.OPENED)
        assert (d["method"], d["n_null"], d["n_admissible"]) == (rv[p + "null.method"], rv[p + "n_null"],
                                                                  rv[p + "null.n_admissible"])
        assert d["sharpes"] == rv[p + "null.sharpes_q3"]
        assert d["real_sharpe_display"] == rv[p + "dev.sharpe_display"]
        if x["untestable"]:
            assert d["cloud"] is None and d["p_display"] is None
        else:
            assert d["p_display"] == rv[p + "p_display"] and d["median_display"] == rv[p + "null.median_display"]
            nc = d["cloud"]["n_curves"]
            assert nc == min(100, x["n_null"]) and d["cloud"]["offsets"] == rv[p + "null.offsets"][:nc]
            assert d["histogram"]["real_x"] == rv[p + "dev.sharpe_q3"]
        run = json.loads(committed[_run_path(x["oracle"], rule, asset, mode)])["dev"]
        s = run["summary"]["1"]
        assert s["sharpe_display"] == rv[p + "dev.sharpe_display"]
        assert s["total_return_display"] == rv[p + "dev.total_return_display"]
        assert s["max_drawdown_display"] == rv[p + "dev.max_drawdown_display"]
        assert s["trade_count"] == rv[p + "dev.trade_count"]
        assert (run["liquidation"]["1"] is not None) == rv[p + "dev.liquidated"]
        assert run["untestable"] == rv[p + "untestable"]
    m = json.loads(committed["market/dev.json"])
    for key, s in m["buy_and_hold"].items():
        assert s["sharpe_display"] == rv[f"buy_and_hold.{key}.sharpe_display"]
        assert s["total_return_display"] == rv[f"buy_and_hold.{key}.total_return_display"]
    assert json.loads(committed["astrologer/rules.json"])["rules_sha256"] == rv["meta.rules_sha256"]


def _committed_opened(committed) -> bool:
    """The committed data is opened once the owner's final evaluation is in (R30): its manifest says so."""
    return json.loads(committed["manifest.json"])["test_period"].get("status") == export.OPENED


def _base(committed):
    """The committed files without the menu (the menu has its own checks: export.menu_problems)."""
    return {p: b for p, b in committed.items() if not p.startswith("menu/")}


def test_committed_menu_checks(committed) -> None:
    if json.loads(committed["manifest.json"])["availability"]["menu"] != "built":
        assert not any(p.startswith("menu/") for p in committed)
        return
    assert export.menu_problems(committed) == []
    assert sum(p.startswith("menu/combos/") for p in committed) == 480


def test_committed_seal_scan(committed) -> None:
    opened = _committed_opened(committed)
    assert export.seal_scan(_base(committed), export.DEFAULT_BUILD_CONFIG, opened=opened) == []
    for path, b in _base(committed).items():
        if export.schema_for(path) in export.TEXT_SCHEMAS:
            continue
        doc = json.loads(b)
        if "test" in doc:
            assert doc["test"] == {"status": "sealed"} or (opened and doc["test"]["status"] == export.OPENED), path
    man = json.loads(committed["manifest.json"])
    assert man["fixture"] is False
    if opened:
        assert man["test_period"]["path"] == json.loads((export.REPO_ROOT / export.FINAL_RECORD_PATH).read_bytes())["path"]
    else:
        assert man["test_period"] == {"status": "sealed"}


def test_committed_budgets(committed) -> None:
    base = {p: b for p, b in _base(committed).items() if p != "manifest.json"}
    assert export.budget_problems(base, opened=_committed_opened(committed)) == []  # manifest: menu_problems
    assert sum(len(b) for b in base.values()) <= 20 * 1024 * 1024  # data total without the menu, unchanged
    assert sum(len(b) for b in committed.values()) <= 32 * 1024 * 1024  # with the menu (web check-budgets, opened)


def test_committed_manifest_hashes(committed) -> None:
    import hashlib

    probs: list = []
    export._check_manifest(committed, {p: json.loads(b) for p, b in committed.items()
                                       if export.schema_for(p) not in export.TEXT_SCHEMAS}, probs)
    assert probs == []
    man = json.loads(committed["manifest.json"])
    n_menu = sum(p.startswith("menu/") for p in committed)
    assert n_menu in (0, 481)  # the menu index and its 480 Combo files, when built
    assert len(man["files"]) == 66 + n_menu == len(committed) - 1  # 53 + sky chart, licence + 9 Machine + 2 live
    for f in man["files"]:
        assert hashlib.sha256(committed[f["path"]]).hexdigest() == f["sha256"] and len(committed[f["path"]]) == f["bytes"]
    assert man["inputs"]["rules_sha256"] == hashlib.sha256(RULE_FILE.read_bytes()).hexdigest()
    assert man["inputs"]["reference_report_sha256"] == hashlib.sha256(REFERENCE.read_bytes()).hexdigest()
    assert man["inputs"]["machine_results_sha256"] == hashlib.sha256(MACHINE_DEV.read_bytes()).hexdigest()
    assert man["inputs"]["sources_sha256"] == hashlib.sha256(SOURCES_DOC.read_bytes()).hexdigest()
    for p, b in committed.items():
        if export.schema_for(p) in export.TEXT_SCHEMAS:
            continue
        assert b == export.canonical_json(json.loads(b))


def test_committed_texts_numbers_and_phrases(committed) -> None:
    _, rs = _real_rules()
    assert export.text_problems(committed, rs) == []
    assert export.reference_problems(committed) == []


def test_short_text_templates() -> None:
    kw = dict(beats="813", n="1000", p="0.1878", p_holm="1.0000")
    assert export.short_text(in_family=True, untestable=False, exhaustive=False, **kw) == (
        "It beat 813 of 1000 fake astrologers. Chance a fake does as well: p = 0.1878; with the higher bar for "
        "many tests (Holm): 1.0000, which must be under 0.05 to pass.")
    assert export.short_text(in_family=False, untestable=False, exhaustive=False, **{**kw, "p_holm": ""}) == (
        "It beat 813 of 1000 fake astrologers. Chance a fake does as well: p = 0.1878, with no higher bar; no verdict.")
    assert "all 1000 admissible" in export.short_text(in_family=True, untestable=False, exhaustive=True, **kw)
    assert export.numbers_in(export.short_text(in_family=False, untestable=True, exhaustive=False, **kw)) == []
    assert export.fmt_p_value(142, 1000) == "0.1429" and export.fmt_p(142, 1000).startswith("0.1429 ")


def test_summary_text_templates() -> None:
    t = export.summary_text(n="10", m="12", min_p="0.1429", min_p_holm="1.0000")
    assert t == ("None of the 10 Astrologer tests written down before testing clears the bar. The lowest p (the "
                 "chance a fake astrologer does as well) is 0.1429; with the higher bar for 12 tests (Holm), every "
                 "p is 1.0000. To pass, the corrected p must be under 0.05.")
    assert "the lowest is 0.0500." in export.summary_text(n="10", m="12", min_p="0.0040", min_p_holm="0.0500")
    assert export.summary_text(n="10", m="12", min_p=None, min_p_holm=None).endswith("clears the bar.")


def test_committed_short_and_summary_follow_certificates(committed) -> None:
    from fractions import Fraction

    ver = json.loads(committed["verdicts.json"])
    for c in ver["certificates"]:
        s = c["texts"]["short"]
        assert s and export.forbidden_in(s) == []
        if c["untestable"]:
            assert export.numbers_in(s) == []
        else:
            assert c["lines"]["p"].startswith(s.split("p = ", 1)[1][:6] + " ")
            assert f"beat {c['notes']['beats']} of" in s
            assert ("(Holm)" in s) == c["in_family"]
            if c["in_family"]:
                assert s.endswith(f"{c['lines']['p_holm']}, which must be under 0.05 to pass.")
    fam = [c for c in ver["certificates"] if c["in_family"] and c["oracle"] == "astrologer" and not c["untestable"]]
    best = min(fam, key=lambda c: Fraction(c["notes"]["k"] + 1, c["notes"]["n_null"] + 1))
    sd = ver["oracle_summary_display"]["astrologer"]
    if not any(c["holm_pass"] for c in fam):
        assert best["lines"]["p"].startswith(sd["min_p_raw_display"] + " ")
        assert sd["min_p_raw_display"] in ver["oracle_summary_text"]["astrologer"]
        assert sd["min_p_holm_display"] in ver["oracle_summary_text"]["astrologer"]


# =============================================================================== Req 19: Holm walk and Holm bar


def _family(kn: dict[str, tuple[int, int]], pending: tuple[str, ...] = (), alpha: float = 0.05) -> report.FamilySummary:
    pk = {**kn, **{k: (0, 0) for k in pending}}
    return report.FamilySummary(keys=tuple(pk), m=len(pk), alpha=alpha, family_complete=not pending,
                                pending=pending, pending_owner=False, holm=report.holm(pk, alpha))


def _akey(rule: str) -> str:
    return f"astrologer|{rule}|BTCUSDT|futures|1|dev|direction"


def test_holm_steps_hand_case() -> None:
    # m = 6, thresholds 0.05/6 .. 0.05/1. Hand-computed: p = (k + 1) / 1001.
    # rank 1 a 1/1001 < 0.0083 pass; rank 2 b 5/1001 = 0.004995 < 0.01 pass; rank 3 c 13/1001 = 0.012987 >= 0.0125
    # stop; rank 4 d 15/1001 = 0.014985 is below its own 0.016667 but fails (step-down); rank 5 e; rank 6 pending.
    kn = {_akey("r-d"): (14, 1000), _akey("r-c"): (12, 1000), _akey("r-a"): (0, 1000), _akey("r-e"): (19, 1000),
          _akey("r-b"): (4, 1000)}
    pend = ("machine|machine|BTCUSDT|futures|1|dev|direction",)
    steps = export.holm_steps(_family(kn, pend), kn)
    assert [s["test_key"].split("|")[1] for s in steps] == ["r-a", "r-b", "r-c", "r-d", "r-e", "machine"]
    assert [s["rank"] for s in steps] == [1, 2, 3, 4, 5, 6]
    assert [s["divisor"] for s in steps] == [6, 5, 4, 3, 2, 1]
    assert [s["threshold_display"] for s in steps] == ["0.0083", "0.0100", "0.0125", "0.0167", "0.0250", "0.0500"]
    assert [s["threshold"] for s in steps] == [0.008333, 0.01, 0.0125, 0.016667, 0.025, 0.05]
    assert [s["p_display"] for s in steps] == ["0.0010", "0.0050", "0.0130", "0.0150", "0.0200", "1.0000"]
    assert [s["p"] for s in steps] == [0.001, 0.005, 0.013, 0.015, 0.02, 1.0]
    assert [s["passes"] for s in steps] == [True, True, False, False, False, False]
    assert [s["stops_here"] for s in steps] == [False, False, True, False, False, False]
    assert [s["pending"] for s in steps] == [False] * 5 + [True]
    assert steps[3]["p"] < steps[3]["threshold"] and not steps[3]["passes"]  # the walk already stopped
    assert steps[-1]["rule_name"] == "The Machine" and steps[0]["rule_name"] == "R a"
    # every member passes: no stop
    kn2 = {_akey("r-a"): (0, 1000), _akey("r-b"): (1, 1000)}
    s2 = export.holm_steps(_family(kn2), kn2)
    assert all(s["passes"] for s in s2) and not any(s["stops_here"] for s in s2)
    # the first member already fails
    kn3 = {_akey("r-a"): (500, 1000), _akey("r-b"): (600, 1000)}
    s3 = export.holm_steps(_family(kn3), kn3)
    assert [s["stops_here"] for s in s3] == [True, False] and not any(s["passes"] for s in s3)


@settings(max_examples=150, deadline=None)
@given(st.lists(st.integers(0, 1000), min_size=1, max_size=12), st.integers(0, 3))
def test_prop_holm_steps_follow_report(ks: list[int], n_pending: int) -> None:
    kn = {_akey(f"r-{i:02d}"): (k, 1000) for i, k in enumerate(ks)}
    pend = tuple(f"machine|machine|M{i}|futures|1|dev|direction" for i in range(n_pending))
    fam = _family(kn, pend)
    steps = export.holm_steps(fam, kn)
    assert sorted(s["test_key"] for s in steps) == sorted(fam.keys)
    assert [s["rank"] for s in steps] == list(range(1, fam.m + 1))
    for s in steps:
        assert s["passes"] == fam.holm[s["test_key"]].passes
        assert s["divisor"] == fam.m - s["rank"] + 1
    ps = [Fraction(*((kn[s["test_key"]][0] + 1, 1001) if not s["pending"] else (1, 1))) for s in steps]
    assert ps == sorted(ps)
    stops = [i for i, s in enumerate(steps) if s["stops_here"]]
    assert len(stops) == (0 if all(s["passes"] for s in steps) else 1)
    if stops:
        i = stops[0]
        assert all(s["passes"] for s in steps[:i]) and not any(s["passes"] for s in steps[i:])
        assert ps[i] * steps[i]["divisor"] >= Fraction(1, 20)
        assert all(ps[j] * steps[j]["divisor"] < Fraction(1, 20) for j in range(i))
    if n_pending:
        # astrologer keys sort before machine keys, so pending members (p = 1) come last even on a tie at p = 1
        assert all(s["pending"] for s in steps[-n_pending:])


def test_holm_bar_sharpe_hand_cases() -> None:
    # n = 1000, m = 12: m (k + 1) / 1001 < 0.05 <=> k <= 3, so the bar is the 3rd largest null value.
    null = np.arange(1000, dtype=np.float64) / 1000.0
    assert export.holm_bar_sharpe(null, 12, 0.05) == 0.997
    p, k, n = report.p_value(0.997, null)
    assert (k, n) == (3, 1000) and 12 * Fraction(k + 1, n + 1) < Fraction(1, 20)
    p, k, n = report.p_value(0.996, null)
    assert k == 4 and 12 * Fraction(k + 1, n + 1) >= Fraction(1, 20)
    # ties at the top: four equal maxima give k = 4 for each, so no null value clears the bar
    tied = np.concatenate([np.full(4, 2.0), np.zeros(996)])
    assert export.holm_bar_sharpe(tied, 12, 0.05) is None
    # m = 1: (k + 1) / 1001 < 0.05 <=> k <= 49, the value 0.951
    assert export.holm_bar_sharpe(null, 1, 0.05) == 0.951
    assert export.holm_bar_sharpe(np.array([]), 12, 0.05) is None
    # n too small for any pass: (k + 1) / (n + 1) >= 1 / 21 > 0.05 / 12
    assert export.holm_bar_sharpe(np.linspace(-1, 1, 20), 12, 0.05) is None


@settings(max_examples=150, deadline=None)
@given(st.lists(st.integers(-300, 300), min_size=0, max_size=400), st.integers(1, 12))
def test_prop_holm_bar_matches_p_formula(vals: list[int], m: int) -> None:
    null = np.asarray(vals, dtype=np.float64) / 100.0
    a = Fraction(1, 20)
    bar = export.holm_bar_sharpe(null, m, 0.05)

    def clears(s: float) -> bool:
        _, k, n = report.p_value(s, null)
        return m * Fraction(k + 1, n + 1) < a

    passing = [float(v) for v in np.unique(null) if clears(float(v))]
    if bar is None:
        assert passing == []
    else:
        assert bar in null.tolist() and clears(bar) and bar == min(passing)
        assert not any(clears(float(v)) for v in null if v < bar)


def test_committed_holm_steps_and_bars(committed) -> None:
    ver = json.loads(committed["verdicts.json"])
    fam = ver["family"]
    steps = fam["holm_steps"]
    certs = {c["test_key"]: c for c in ver["certificates"]}
    assert sorted(s["test_key"] for s in steps) == sorted(fam["keys"]) and len(steps) == fam["m"]
    assert [s["rank"] for s in steps] == list(range(1, fam["m"] + 1))
    assert all(s["pending"] for s in steps[len(steps) - len(fam["pending"]):])
    assert sum(s["pending"] for s in steps) == len(fam["pending"])
    for s in steps:
        assert s["divisor"] == fam["m"] - s["rank"] + 1
        assert s["threshold_display"] == export.fmt_threshold(0.05, s["divisor"])
        if s["pending"]:
            assert s["p_display"] == "1.0000" and s["p"] == 1.0 and not s["passes"]
        else:
            c = certs[s["test_key"]]
            assert c["lines"]["p"].startswith(s["p_display"] + " ") and s["passes"] == c["holm_pass"]
    assert sum(s["stops_here"] for s in steps) == (0 if all(s["passes"] for s in steps) else 1)
    for c in ver["certificates"]:
        if not c["in_family"] or c["untestable"]:
            assert c["holm_bar_sharpe"] is None and c["holm_bar_sharpe_display"] is None
            continue
        ch = json.loads(committed[_chance_path(c["oracle"], c["rule_id"], c["asset"], c["mode"])])["dev"]
        n, m = ch["n_null"], fam["m"]
        kmax = max(k for k in range(n + 1) if m * Fraction(k + 1, n + 1) < Fraction(1, 20))
        bar = c["holm_bar_sharpe"]
        assert c["holm_bar_sharpe_display"] == export.fmt_sharpe(bar)
        # the exported (3-decimal) null: at most kmax - 1 values lie strictly above the bar, and one sits at it
        assert sum(1 for x in ch["sharpes"] if x > bar) <= kmax - 1
        assert any(x == bar for x in ch["sharpes"])


# =============================================================================== R26: sky/chart.json

CATALOGUE = REPO / export.CATALOGUE_DIR


def _star(hip: int, ra: float, dec: float, mag: float, bv) -> dict:
    return {"type": "Feature", "id": hip, "properties": {"mag": mag, "bv": bv},
            "geometry": {"type": "Point", "coordinates": [ra, dec]}}


def _synth_chart(n_days: int) -> export.SkyChartInputs:
    stars = {"type": "FeatureCollection", "features": [
        _star(49669, 152.09296, 11.96721, 1.4, "-0.087"),   # Regulus
        _star(65474, -158.70175, -11.16132, 0.98, "-0.235"),  # Spica (RA in -180..180, as in d3-celestial)
        _star(11767, 37.95456, 89.26411, 1.97, "0.636"),     # Polaris
        _star(1, 10.0, 10.0, 4.6, "0.5"),                    # fainter than the limit
        _star(2, 95.98, -52.70, -0.62, "0.164"),             # Canopus: below the map edge (lat about -75.8)
        _star(3, 20.0, 5.0, 1.4, ""),                        # no B-V; same magnitude as Regulus, sorts by HIP
    ]}
    lines = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "id": "Leo", "geometry": {"type": "MultiLineString", "coordinates": [
            [[152.09, 11.97], [154.99, 19.84]], [[95.98, -52.70], [100.0, -60.0]]]}},
        {"type": "Feature", "id": "Car", "geometry": {"type": "MultiLineString", "coordinates": [
            [[95.98, -52.70], [100.0, -60.0]]]}},
    ]}
    names = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "id": "Leo", "properties": {"name": "Leo", "rank": "1"},
         "geometry": {"type": "Point", "coordinates": [159, 15]}},
        {"type": "Feature", "id": "Car", "properties": {"name": "Carina", "rank": "1"},
         "geometry": {"type": "Point", "coordinates": [144, -66]}},
    ]}
    lats = {b: np.linspace(-5.2, 5.2, n_days) if b == "moon" else np.full(n_days, 0.04) for b in export.CHART_BODIES}
    return export.SkyChartInputs(stars=stars, lines=lines, names=names, licence=b"Copyright (c) 2015, Olaf Frohn\n",
                                 catalogue_sha256="e" * 64, body_lats=lats)


def test_sky_chart_payload_synthetic(synth) -> None:
    cfg = synth.config
    p = export._sky_chart_payload(cfg, _synth_chart(cfg.n_days))
    assert p["frame"] == "geocentric apparent ecliptic of date" and p["star_epoch"] == "2022-01-01T00:00:00Z"
    assert "proper motion" in p["notes"].lower() and "ignored" in p["notes"].lower()
    stars = p["stars"]
    # mag <= 4.5 and lat >= -40 only; brightest first; ties by Hipparcos number (Regulus 49669 after HIP 3)
    assert [s[2] for s in stars] == [10, 14, 14, 20]
    spica, hip3, regulus, polaris = stars
    assert hip3[3] is None and regulus[3] == -9 and spica[3] == -24 and polaris[3] == 64
    assert abs(regulus[1] - 5) <= 1 and abs(regulus[0] - 1501) <= 1      # beta +0.46, lambda 150.14
    assert abs(spica[1] + 20) <= 1 and abs(spica[0] - 2042) <= 1         # beta -2.05, lambda 204.15
    assert abs(polaris[1] - 661) <= 1
    # Leo keeps only its northern line; Carina has no vertex on the map, so it is dropped
    assert [ln["id"] for ln in p["lines"]] == ["Leo"] and len(p["lines"][0]["segments"]) == 1
    assert p["lines"][0]["name"] == "Leo"
    assert [lb["id"] for lb in p["labels"]] == ["Leo"] and p["labels"][0]["rank"] == 1
    b = p["bodies"]
    assert b["start_day"] == cfg.period_start and b["n_days"] == cfg.n_days and set(b["lat10"]) == set(export.CHART_BODIES)
    assert b["lat10"]["moon"][0] == -52 and b["lat10"]["moon"][-1] == 52 and b["lat10"]["mars"][0] == 0
    with pytest.raises(ValueError, match="daily latitudes"):
        export._sky_chart_payload(cfg, dataclasses.replace(_synth_chart(cfg.n_days + 1)))


def test_sky_chart_rounding_helpers() -> None:
    assert export.lat10_array(np.array([0.04, 0.05, -0.05, -0.06, 89.99])).tolist() == [0, 1, 0, -1, 900]
    assert export._tenths(1.45) == 15 and export._tenths(-1.46) == -15 and export._tenths(4.5) == 45
    assert export._hundredths("0.911") == 91 and export._hundredths("-0.235") == -24
    assert export._hundredths("") is None and export._hundredths(None) is None and export._hundredths("nan") is None


def test_sky_chart_build_validate_and_seal(synth) -> None:
    inputs = dataclasses.replace(synth, sky_chart=_synth_chart(synth.config.n_days))
    files = export.build_files(inputs)
    assert export.build_files(inputs) == files
    assert export.CHART_PATH in files and files[export.LICENCE_PATH] == inputs.sky_chart.licence
    man = json.loads(files["manifest.json"])
    ent = {f["path"]: f for f in man["files"]}
    assert ent[export.LICENCE_PATH]["schema"] == export.SCHEMA_LICENCE
    assert ent[export.CHART_PATH]["schema"] == export.SCHEMA_SKY_CHART
    assert man["inputs"]["catalogue_sha256"] == "e" * 64
    # the build_id of the other files does not depend on the chart (owner rule: existing files unchanged)
    base = export.build_files(synth)
    for path in base:
        if path != "manifest.json":
            assert files[path] == base[path], path
    assert export.validate(files, inputs) == []
    # a latitude series reaching past the period is caught by the seal scan
    doc = json.loads(files[export.CHART_PATH])
    doc["bodies"]["lat10"]["moon"].append(0)
    bad = {**files, export.CHART_PATH: export.canonical_json(doc)}
    assert any(p.kind == "seal" and "lat10" in p.detail for p in export.seal_scan(bad, inputs.config))
    doc = json.loads(files[export.CHART_PATH])
    doc["stars"] = list(reversed(doc["stars"]))
    probs: list = []
    export._check_shapes(export.CHART_PATH, doc, probs)
    assert any("sorted by magnitude" in p.detail for p in probs)


def test_read_catalogue_hashes() -> None:
    import hashlib

    cat = export.read_catalogue(CATALOGUE)
    assert cat["licence"] == (CATALOGUE / "LICENSE").read_bytes()
    assert b"Olaf Frohn" in cat["licence"]
    want = export.sha256_hex(export.canonical_json(
        [[n, hashlib.sha256((CATALOGUE / n).read_bytes()).hexdigest()] for n in export.CATALOGUE_FILES]))
    assert cat["catalogue_sha256"] == want


def _nearest(stars: list, lon10: int, lat10: int) -> list:
    return min(stars, key=lambda s: (min(abs(s[0] - lon10), 3600 - abs(s[0] - lon10)) ** 2 + (s[1] - lat10) ** 2))


def test_committed_sky_chart(committed) -> None:
    doc = json.loads(committed[export.CHART_PATH])
    assert doc["schema"] == export.SCHEMA_SKY_CHART and doc["frame"] == export.CHART_FRAME
    assert doc["star_epoch"] == "2022-01-01T00:00:00Z"
    stars = doc["stars"]
    assert 500 < len(stars) < 1200
    assert [s[2] for s in stars] == sorted(s[2] for s in stars) and stars[0][2] < 0  # Sirius first
    assert all(s[2] <= 45 and -400 <= s[1] <= 900 and 0 <= s[0] < 3600 for s in stars)
    # frame sanity (references in tests/test_sky.py): Regulus +0.46, Spica -2.05, Polaris +66.10 ecliptic latitude
    for lon10, lat10, mag10 in ((1501, 5, 14), (2042, -20, 10), (886, 661, 20)):
        s = _nearest(stars, lon10, lat10)
        assert abs(s[1] - lat10) <= 2 and abs(s[2] - mag10) <= 1, s
    ids = {ln["id"] for ln in doc["lines"]}
    assert {"Ori", "Sco", "UMa", "Leo", "Gem", "Tau"} <= ids
    assert len(doc["labels"]) > 60 and all(lb["lat10"] >= -400 for lb in doc["labels"])
    b = doc["bodies"]
    assert b["start_day"] == "2020-01-01" and b["n_days"] == 1461  # 2023-12-31 is the last day; nothing from 2024
    assert set(b["lat10"]) == set(export.CHART_BODIES) and all(len(v) == 1461 for v in b["lat10"].values())
    assert max(abs(x) for x in b["lat10"]["moon"]) <= 54
    assert max(abs(x) for x in b["lat10"]["pluto"]) <= 180
    assert max(abs(x) for x in b["lat10"]["jupiter"]) <= 20 and max(abs(x) for x in b["lat10"]["venus"]) <= 90
    assert committed[export.LICENCE_PATH] == (CATALOGUE / "LICENSE").read_bytes()
    man = json.loads(committed["manifest.json"])
    ent = {f["path"]: f for f in man["files"]}
    assert ent[export.CHART_PATH]["bytes"] == len(committed[export.CHART_PATH])
    assert ent[export.LICENCE_PATH]["schema"] == export.SCHEMA_LICENCE
    assert man["inputs"]["catalogue_sha256"] == export.read_catalogue(CATALOGUE)["catalogue_sha256"]


# =============================================================================== R27: the Machine (synthetic)

SYNTH_MACHINE_N = 20  # Null draws per synthetic Machine Test (the real export uses the committed 1000)


def _synth_features(days) -> "pd.DataFrame":
    """A float32 sky-feature matrix with the Machine's 20 columns: synthetic, not the ephemeris."""
    import pandas as pd

    from astral_autopsy import machine

    rng = np.random.default_rng(31)
    T = len(days)
    t = np.arange(T, dtype=np.float64)
    elong = np.radians((t * 12.19 + 40.0) % 360.0)
    cols = {
        "moon_elong_sin": np.sin(elong), "moon_elong_cos": np.cos(elong),
        "moon_sign": np.floor((t * 13.2 % 360.0) / 30.0), "sun_sign": np.floor(((t + 280.0) % 365.0) / 30.42),
        **{f"retro_{b}": (rng.random(T) < 0.2).astype(float) for b in machine.RETRO_BODIES},
    }
    for name in machine.FEATURE_NAMES:
        if name.startswith("asp_"):
            cols[name] = (rng.random(T) < 0.1).astype(float)
    cols["days_since_lunar_eclipse"] = (t + 20.0) % 177.0
    cols["days_to_lunar_eclipse"] = 177.0 - cols["days_since_lunar_eclipse"]
    return pd.DataFrame({n: cols[n].astype(np.float32) for n in machine.FEATURE_NAMES}, index=days)


def _synth_cells(rng, kind_strong: int = 3) -> list[dict]:
    from astral_autopsy import book as B

    out = []
    for i, cell in enumerate(B.CELLS):
        body, place = cell.split(":")
        n = int(rng.integers(0, 80))
        if n < B.SILENT_MIN_DAYS:
            mean = None if n == 0 else float(rng.normal(0, 0.004))
            out.append({"cell": cell, "body": "moon" if body == "moon_phase" else body, "place": place, "n": n,
                        "mean": mean, "sd": None, "t_stat": None, "label": "silent", "strong": False})
            continue
        mean = float(rng.normal(0, 0.004)) + (0.012 if i < kind_strong else 0.0)
        t = mean / 0.03 * math.sqrt(n)
        out.append({"cell": cell, "body": "moon" if body == "moon_phase" else body, "place": place, "n": n,
                    "mean": mean, "sd": 0.03, "t_stat": t, "label": "benefic" if mean > 0 else "malefic",
                    "strong": abs(t) >= 2})
    return out


def _synth_book_payload(rng, wf) -> tuple[dict, dict]:
    from astral_autopsy import book as B

    books = []
    for slot in range(3):
        cells = _synth_cells(rng, kind_strong=3 if slot == 1 else 0)
        books.append({"slot": slot, "cells": cells, "n_strong": sum(c["strong"] for c in cells), "sentences": []})
    bk = {
        "trio": {"asset": "x", "books": books, "reveal": {"real_slot": 1, "seed_key": "k", "chance_offsets": [41, 377],
                                                           "chance_seed_key": "c"}},
        "strong_cells": {"real_count": books[1]["n_strong"], "n_chance": 50, "chance_median": 2.5, "k": 12,
                         "share": "13/51", "share_float": 13 / 51},
        "timeline": B.doctrine_timeline(wf.trees),
    }
    learn = _synth_cells(rng, kind_strong=10)
    pro = {
        "sharpe": 0.137, "null": {"method": "circular_shift_exhaustive", "n_admissible": 671, "median": -0.051,
                                  "min_shift_days": 30},
        "k": 300, "n_null": 671, "held": False, "n_long_days": 600, "n_short_days": 50, "n_flat_days": 80,
        "learn_book": {"cells": learn},
        "sign_keep": {"n_labelled": 70, "n_kept": 38, "n_flipped": 29, "n_silent_late": 3},
        "drivers": {"groups": {"sun": {"share": 0.157}, "moon": {"share": 0.386}, "fast": {"share": 0.349},
                               "slow": {"share": 0.108}}, "largest_group": "moon"},
    }
    return bk, pro


def make_synth_machine(T: int = SYNTH_T):
    """The synthetic build plus a Machine run through the real machine module on a short plan (min_rows 60)."""
    from astral_autopsy import machine

    base = make_synth(T)
    cfg = base.config
    days = base.ohlcv["BTCUSDT"].index
    X = _synth_features(days)
    plan = machine.refit_plan(days, first_month="2020-04", min_rows=60)
    payload: dict = {"machine": {}, "book": {}, "prophecy": {}}
    positions, ins_pos, clouds, mverdicts, ext = {}, {}, {}, [], {}
    rng = np.random.default_rng(41)
    for a in cfg.assets:
        y = machine.labels(base.ohlcv[a])
        wf = machine.walk_forward(X, y, plan=plan, min_rows=60)
        sig = machine.to_signal(wf, days)
        verdicts = {}
        for mode in cfg.modes:
            ecfg = engine.EngineConfig(mode=mode, leverage=1)
            v = report.evaluate_rule(
                oracle="machine", rule_id="machine", asset=a, positions=sig, ohlcv=base.ohlcv[a],
                funding=base.funding[a], cfg=ecfg, period="dev", n_null=SYNTH_MACHINE_N,
                null_fn=report.label_shuffle_null(X, y, real_codes=np.asarray(wf.codes), plan=plan, min_rows=60),
                buy_and_hold=report.buy_and_hold(base.ohlcv[a], base.funding[a], ecfg))
            verdicts[mode] = v.to_dict()
            n = min(cfg.cloud_n_curves, v.n_null)
            codes, _ = machine.null_codes(X, y, np.asarray(v.null.offsets[:n]), plan=plan, min_rows=60)
            clouds[f"{a}|{mode}"] = codes
            if mode == "futures":
                ext[v.test_key] = (int(v.k), int(v.n_null))
            mverdicts.append(v.to_dict())
        ins = machine.in_sample(X, y, min_rows=60)
        res = engine.run(base.ohlcv[a], ins.signal.to_positions_frame(), base.funding[a],
                         engine.EngineConfig(mode="futures", leverage=1))
        ins_d = ins.to_dict()
        ins_d["metrics"] = report.run_metrics(res, np.asarray(ins.codes))
        payload["machine"][a] = {"walk_forward": wf.to_dict(), "verdicts": verdicts, "in_sample": ins_d}
        payload["book"][a], payload["prophecy"][a] = _synth_book_payload(rng, wf)
        positions[a] = sig.to_positions_frame()
        ins_pos[a] = ins.signal.to_positions_frame()
    payload = json.loads(json.dumps(payload))  # the export reads the committed JSON form
    fam = tuple(base.dev_report.family.keys) + tuple(ext)
    final, summary = report.apply_family(base.dev_report.verdicts, fam, external=ext)
    mfinal = tuple(report._with_family(json.loads(json.dumps(d)), summary) for d in mverdicts)
    dev = dataclasses.replace(base.dev_report, family=summary, verdicts=final, machine_verdicts=mfinal)
    mi = export.MachineInputs(payload=payload, sha256="9" * 64, path="synthetic", positions=positions,
                              in_sample_positions=ins_pos, cloud_codes=clouds, sklearn_version=machine.SKLEARN_VERSION)
    return dataclasses.replace(base, dev_report=dev, machine=mi)


@pytest.fixture(scope="session")
def synth_m():
    return make_synth_machine()


@pytest.fixture(scope="session")
def synth_m_files(synth_m):
    return export.build_files(synth_m)


def test_machine_build_validates(synth_m, synth_m_files) -> None:
    probs = export.validate(synth_m_files, synth_m)
    assert [p for p in probs if not (p.kind == "budget" and p.path == "manifest.json")] == []
    assert export.build_files(synth_m) == synth_m_files  # deterministic in process
    want = {export.machine_run_path(a, m) for a in ("BTCUSDT", "ETHUSDT") for m in ("spot", "futures")}
    want |= {export.machine_chance_path(a, m) for a in ("BTCUSDT", "ETHUSDT") for m in ("spot", "futures")}
    assert want | {export.MACHINE_ACT3_PATH} <= set(synth_m_files)
    man = json.loads(synth_m_files["manifest.json"])
    assert man["availability"]["machine"] == "built" and man["availability"]["chance_machine"] == "built"
    assert man["availability"]["machine_act3"] == "built" and man["availability"]["menu"] == "not_built"
    assert man["inputs"]["machine_results_sha256"] == "9" * 64
    assert export.build_id(synth_m) != export.build_id(dataclasses.replace(synth_m, machine=None))


def test_machine_runs_match_verdicts(synth_m, synth_m_files) -> None:
    for a in ("BTCUSDT", "ETHUSDT"):
        for mode in ("spot", "futures"):
            doc = json.loads(synth_m_files[export.machine_run_path(a, mode)])
            assert doc["oracle"] == "machine" and doc["rule_name"] == "The Machine" and doc["test"] == {"status": "sealed"}
            d = doc["dev"]
            assert d["sample"] == "walk_forward" and d["leverages"] == (["1"] if mode == "spot" else ["1", "2", "3"])
            v = synth_m.verdict("machine", a, mode)
            s = d["summary"]["1"]
            assert s["sharpe_display"] == export.fmt_sharpe(v.dev["sharpe"]) and s["trade_count"] == v.dev["trade_count"]
            for t in d["trades"]:
                assert t["reason_event_id"] is None and t["exit_reason_event_id"] is None
                assert t["reason_rule"]["model_id"].startswith("wf-2020-") and isinstance(t["reason_rule"]["leaf"], int)
                assert "Machine" in t["seance_text"] and export.numbers_in(t["seance_text"]) == []
            if mode == "spot":
                assert all(c >= 0 for c in _decode_rle(d["held"]))
    assert export.run_gate(synth_m_files, synth_m) == [] and export.machine_gate(synth_m_files, synth_m) == []


def test_machine_cloud_is_the_label_null(synth_m, synth_m_files) -> None:
    from astral_autopsy import machine

    for a in ("BTCUSDT", "ETHUSDT"):
        for mode in ("spot", "futures"):
            path = export.machine_chance_path(a, mode)
            d = json.loads(synth_m_files[path])["dev"]
            v = synth_m.verdict("machine", a, mode)
            assert d["method"] == "label_shuffle" and d["n_null"] == SYNTH_MACHINE_N
            assert d["sharpes"] == [export.q(x, 3) for x in v.null.sharpes]
            c = d["cloud"]
            assert c["offsets"] == [int(x) for x in v.null.offsets[: c["n_curves"]]] and c["offsets_kind"] == "rotation_numerator"
            assert all(machine.ROTATION_U_MIN <= u <= machine.ROTATION_U_MAX for u in c["offsets"])
            R, E = export.machine_null_returns(synth_m, a, mode)
            assert report.sharpe(R).tolist() == v.null.sharpes[: c["n_curves"]].tolist()  # exact
            assert c["curves_milli"][0] == [export.milli(E[0, i] / 10000.0) for i in c["day_index"]]
            assert d["rank_text"].startswith("Its score for steady gains (Sharpe ratio) of")
            assert "fake machines" in d["rank_text"] and d["real_sharpe_display"] in d["rank_text"]
            assert d["method_text"].startswith(f"Chance for the Machine is the same Machine retrained {SYNTH_MACHINE_N} times")
    assert export.cloud_gate(synth_m_files, synth_m) == []
    # a cloud drawn from other numerators is caught
    path = export.machine_chance_path("BTCUSDT", "futures")
    bad = _mutate(synth_m_files, path, lambda doc: doc["dev"]["cloud"].__setitem__(
        "offsets", doc["dev"]["cloud"]["offsets"][::-1]))
    assert [p.kind for p in export.cloud_gate(bad, synth_m)] == ["cloud_gate"]
    # regenerated codes that do not reproduce the null are caught too
    mi = synth_m.machine
    codes = {**mi.cloud_codes, "BTCUSDT|futures": -mi.cloud_codes["BTCUSDT|futures"]}
    other = dataclasses.replace(synth_m, machine=dataclasses.replace(mi, cloud_codes=codes))
    assert [p.path for p in export.cloud_gate(synth_m_files, other)] == [path]


def test_machine_gate_detects_changed_codes(synth_m, synth_m_files) -> None:
    mi = synth_m.machine
    pl = json.loads(json.dumps(mi.payload))
    codes = pl["machine"]["ETHUSDT"]["walk_forward"]["codes"]
    codes[-1] = -1 if codes[-1] == 1 else 1
    other = dataclasses.replace(synth_m, machine=dataclasses.replace(mi, payload=pl))
    probs = export.machine_gate(synth_m_files, other)
    assert probs and all(p.kind == "machine_gate" for p in probs)
    pl2 = json.loads(json.dumps(mi.payload))
    pl2["machine"]["BTCUSDT"]["in_sample"]["metrics"]["sharpe"] += 1e-9
    assert export.machine_gate(synth_m_files, dataclasses.replace(synth_m, machine=dataclasses.replace(mi, payload=pl2)))


def test_machine_certificates_and_family(synth_m, synth_m_files) -> None:
    doc = _verdicts(synth_m_files)
    fam = doc["family"]
    assert fam["family_complete"] is True and fam["pending"] == [] and fam["n_machine"] == 2 and fam["m"] == 8
    assert fam["text"] == "8 pre-registered tests share one Holm correction at 0.05: 6 Astrologer tests and 2 Machine tests."
    keys = [c["test_key"] for c in doc["certificates"]]
    assert keys[:8] == list(fam["keys"])
    mach = [c for c in doc["certificates"] if c["oracle"] == "machine"]
    assert [c["mode"] for c in mach] == ["futures", "futures", "spot", "spot"]
    assert keys[-2:] == ["machine|machine|BTCUSDT|spot|1|dev|direction", "machine|machine|ETHUSDT|spot|1|dev|direction"]
    by_key = {v.test_key: v for v in synth_m.all_verdicts()}
    for c in mach:
        v = by_key[c["test_key"]]
        assert c["rule_name"] == "The Machine" and c["texts"]["heading"].endswith(f"{c['mode']}, 1x")
        assert (c["status"], c["in_family"], c["holm_pass"]) == (v.status, v.in_family, v.holm_pass)
        assert c["lines"]["p"] == export.fmt_p(v.k, v.n_null) and "fake machine" in c["texts"]["rank"]
        assert "astrologer" not in (c["texts"]["short"] + c["texts"]["rank"]).lower()
        if c["in_family"]:
            assert "fake machine" in c["texts"]["verdict"] and "cannot be alive" in c["texts"]["verdict"]
            assert c["texts"]["short"].endswith("which must be under 0.05 to pass.")
    steps = fam["holm_steps"]
    assert {s["test_key"] for s in steps} == set(fam["keys"]) and not any(s["pending"] for s in steps)
    assert all(s["rule_name"] == "The Machine" for s in steps if s["oracle"] == "machine")
    t = doc["oracle_summary_text"]["machine"]
    assert t.startswith("Neither Machine test written down before testing clears the bar.") or "clear the higher" in t
    assert doc["oracle_summary_counts"]["machine"]["n_tests"] == 2
    assert export.text_problems(synth_m_files, synth_m.rule_set) == []


def test_machine_summary_text_templates() -> None:
    t = export.machine_summary_text(n="2", m="12", n_pass=0, min_p="0.7123", min_p_holm="1.0000")
    assert t == ("Neither Machine test written down before testing clears the bar. The smallest p (the chance a fake "
                 "machine does as well) is 0.7123; with the higher bar for 12 tests (Holm), every p is 1.0000. To "
                 "pass, the corrected p must be under 0.05.")
    assert export.machine_summary_text(n="3", m="12", n_pass=0, min_p=None, min_p_holm=None).startswith("None of the 3")
    assert export.machine_summary_text(n="2", m="12", n_pass=1, min_p=None, min_p_holm=None).startswith("1 of the 2")
    assert export.family_text(m="12", n_astrologer="10", n_pending="0", n_machine="2") == (
        "12 pre-registered tests share one Holm correction at 0.05: 10 Astrologer tests and 2 Machine tests.")


def test_moon_text_reads_naturally() -> None:
    t, n = export.moon_text([(242.5, 251.4), (288.6, 297.5)])
    assert t == "the Moon wanes, 242.5° to 251.4° or 288.6° to 297.5° from the Sun (waning gibbous or waning crescent)"
    assert n == ["242.5°", "251.4°", "288.6°", "297.5°"]
    t, n = export.moon_text([(251.4, 288.6)])
    assert t == "the Moon wanes, 251.4° to 288.6° from the Sun (waning gibbous to waning crescent)"
    t, n = export.moon_text([(219.1, 242.5)])
    assert t.endswith("(waning gibbous)") and "waning gibbous to waning gibbous" not in t
    # a wrap-around arc longer than half the cycle reads through its complement
    t, n = export.moon_text([(320.9, 579.1)])
    assert t == ("the Moon is anywhere except 219.1° to 320.9° from the Sun (it waxes, or it wanes outside that "
                 "stretch)") and n == ["219.1°", "320.9°"]
    assert export.moon_text([(0.2, 179.8)]) == ("the Moon waxes", [])
    t, _ = export.moon_text([(150.0, 200.0)])
    assert t == "the Moon is 150.0° to 200.0° from the Sun (waxing gibbous to waning gibbous)"


def test_machine_act3_payload(synth_m, synth_m_files) -> None:
    doc = json.loads(synth_m_files[export.MACHINE_ACT3_PATH])
    assert doc["schema"] == "astral-autopsy/machine-act3" and doc["test"] == {"status": "sealed"}
    assert doc["search_text"].startswith("Any search through enough combinations of sky and price finds an astrology.")
    for a in ("BTCUSDT", "ETHUSDT"):
        blk = doc["assets"][a]
        ins = blk["in_sample"]
        assert ins["sample"] == "in_sample" and ins["label"] == "in_sample" and len(ins["equity"]) == SYNTH_T
        assert "not a test" in ins["caption_text"] and ins["sharpe_display"] in ins["note_text"]
        pl = synth_m.machine.payload["machine"][a]["in_sample"]
        assert ins["sharpe_display"] == export.fmt_sharpe(pl["metrics"]["sharpe"])
        assert ("in-sample curve rises" in ins["note_text"]) == (pl["metrics"]["total_return"] > 0)
        rules_ = blk["horoscope"]["rules"]
        assert len(rules_) == len(pl["model"]["rules"]) and sum(r["n_fired"] for r in rules_) == SYNTH_T
        for r in rules_:
            assert r["rule_text"].startswith(("When ", "Whatever the sky shows")), r["rule_text"]
            assert any(w in r["rule_text"] for w in ("bets on a rise", "bets on a fall", "stays out"))
            for qd in ("waxing crescent", "waxing gibbous", "waning gibbous", "waning crescent"):
                assert f"{qd} to {qd}" not in r["rule_text"]
        books = blk["book"]["books"]
        assert [b["book_number"] for b in books] == [1, 2, 3] and all(len(b["cells"]) == 92 for b in books)
        assert all(set(b) == {"book_number", "n_strong", "t_threshold_display", "cells", "doctrine", "doctrine_empty_text"}
                   for b in books)  # nothing in a Book says which one is real
        assert doc["book_reveal"][a]["real_book_number"] == 2 and "41 and 377 days" in doc["book_reveal"][a]["reveal_text"]
        for b in books:
            for s in b["doctrine"]:
                assert s["mean_display"] in s["sentence_text"] and s["t_display"] in s["sentence_text"]
        p = blk["prophecy"]
        assert p["p_display"] == export.fmt_p(300, 671) and p["held"] is False and "did not hold" in p["held_text"]
        assert p["null_text"] == ("Chance here has 671 fake prophecies, not 1000: a series of 730 days admits only "
                                  "671 circular shifts of 30 to 700 days, and each is used once, so the smallest "
                                  "possible p is 1/672.")
        assert "about as often as a coin flip" in p["keep_text"]
        assert p["drivers_text"].endswith("The Moon's cells drive it most. Neither the slow planets nor the Sun drive it.")
        wf = blk["walk_forward"]
        assert wf["n_models"] == 4 and wf["first_month_display"] == "2020-04" and wf["last_month_display"] == "2020-07"
        assert wf["timeline"]["n_events"] == len(wf["timeline"]["events"])
    probs = export.text_problems(synth_m_files, synth_m.rule_set)
    assert probs == []
    # a planted number in an act-3 text is caught
    bad = _mutate(synth_m_files, export.MACHINE_ACT3_PATH,
                  lambda d: d["assets"]["BTCUSDT"]["prophecy"].__setitem__("held_text", "It held at 0.0123."))
    assert [p.kind for p in export.text_problems(bad, synth_m.rule_set)] == ["text_numbers"]
    # the seal scan covers the in-sample curve's length
    bad = _mutate(synth_m_files, export.MACHINE_ACT3_PATH,
                  lambda d: d["assets"]["ETHUSDT"]["in_sample"]["equity"].append(1.0))
    assert any(p.kind == "seal" for p in export.seal_scan(bad, synth_m.config))


def test_machine_files_absent_without_machine(synth_files) -> None:
    assert not any(p.startswith(("runs/machine/", "chance/machine/", "machine/")) for p in synth_files)


# =============================================================================== R27: the committed Machine files


def test_committed_machine_matches_results(committed) -> None:
    md = json.loads(MACHINE_DEV.read_bytes())
    ref = {x["test_key"]: x for x in json.loads(REFERENCE.read_bytes())["verdicts"]}
    man = json.loads(committed["manifest.json"])
    assert man["availability"]["machine"] == "built" and man["availability"]["chance_machine"] == "built"
    ver = json.loads(committed["verdicts.json"])
    assert ver["family"]["family_complete"] is True and ver["family"]["pending"] == []
    assert ver["family"]["n_machine"] == 2 and not any(s["pending"] for s in ver["family"]["holm_steps"])
    assert ver["oracle_summary_text"]["machine"].startswith("Neither Machine test written down before testing clears")
    for a in ("BTCUSDT", "ETHUSDT"):
        for mode in ("spot", "futures"):
            key = f"machine|machine|{a}|{mode}|1|dev|direction"
            x = ref[key]
            run = json.loads(committed[export.machine_run_path(a, mode)])["dev"]
            assert run["summary"]["1"]["sharpe_display"] == export.fmt_sharpe(x["dev"]["sharpe"])
            assert run["summary"]["1"]["trade_count"] == x["dev"]["trade_count"]
            ch = json.loads(committed[export.machine_chance_path(a, mode)])["dev"]
            assert ch["n_null"] == 1000 and ch["p_display"] == export.fmt_p(x["k"], x["n_null"])
            assert ch["cloud"]["offsets"] == x["null"]["offsets"][:100]
            assert ch["n_liquidated"] == x["null"]["n_liquidated"]
            assert ch["sharpes"] == [export.q(s, 3) for s in md["machine"][a]["verdicts"][mode]["null"]["sharpes"]]
    act3 = json.loads(committed[export.MACHINE_ACT3_PATH])
    for a in ("BTCUSDT", "ETHUSDT"):
        blk, pr = act3["assets"][a], md["prophecy"][a]
        assert blk["prophecy"]["p_display"] == export.fmt_p(pr["k"], pr["n_null"])
        assert blk["prophecy"]["n_null"] == 671 and "671" in blk["prophecy"]["null_text"]
        assert blk["prophecy"]["held"] is pr["held"] is False
        sc = md["book"][a]["strong_cells"]
        assert blk["book"]["strong_cells"]["real_count"] == sc["real_count"]
        assert act3["book_reveal"][a]["real_book_number"] == md["book"][a]["trio"]["reveal"]["real_slot"] + 1
        ins = blk["in_sample"]
        assert ins["sharpe_display"] == export.fmt_sharpe(md["machine"][a]["in_sample"]["metrics"]["sharpe"])
        assert ins["sample"] == "in_sample" and len(ins["equity"]) == 1461
    assert "does not rise" in act3["assets"]["BTCUSDT"]["in_sample"]["note_text"]
    assert "in-sample curve rises" in act3["assets"]["ETHUSDT"]["in_sample"]["note_text"]
    assert "Machine has not been built" not in committed["verdicts.json"].decode("utf-8")


# =============================================================================== R28: the act-5 line-up


def test_chance_band_uses_numpy_linear_quantiles() -> None:
    # hand-computed: 0..100 in steps of 1, linear interpolation -> 5, 50, 95 exactly
    b = export.chance_band(np.arange(101, dtype=float) / 100.0)
    assert b["values"] == {"q05": 0.05, "q50": 0.5, "q95": 0.95}
    assert b["display"] == {"q05": export.fmt_sharpe(0.05), "q50": export.fmt_sharpe(0.5), "q95": export.fmt_sharpe(0.95)}
    # 4 values: position 0.05 * 3 = 0.15 -> 1 + 0.15 * (2 - 1) = 1.15; median 2.5; 0.95 * 3 = 2.85 -> 3.85
    b = export.chance_band([4.0, 1.0, 3.0, 2.0])
    assert b["values"] == {"q05": 1.15, "q50": 2.5, "q95": 3.85}
    assert export.chance_band([]) is None


@given(st.lists(finite, min_size=1, max_size=60))
@settings(max_examples=60, deadline=None)
def test_prop_chance_band_ordered(xs) -> None:
    v = export.chance_band(xs)["values"]
    assert v["q05"] <= v["q50"] <= v["q95"]


def test_lineup_axis_holds_every_point_and_zero() -> None:
    certs = [{"chance_band": {"q05": -0.61, "q50": 0.1, "q95": 0.72}, "dev_sharpe_value": 1.04},
             {"chance_band": None, "dev_sharpe_value": None}]
    ax = export.lineup_axis(certs)
    assert (ax["min"], ax["max"]) == (-1.0, 1.5)
    assert ax["ticks"] == [-1.0, -0.5, 0.0, 0.5, 1.0, 1.5] and len(ax["ticks_display"]) == 6
    assert ax["label_text"] == "score for steady gains (Sharpe ratio)" and "linear" in ax["quantile_method"]
    ax = export.lineup_axis([{"chance_band": {"q05": 0.2, "q50": 0.3, "q95": 0.4}, "dev_sharpe_value": 0.35}])
    assert ax["min"] == 0.0 and ax["max"] == 0.5
    assert export.lineup_axis([{"chance_band": None, "dev_sharpe_value": None}]) is None


def test_committed_lineup_bands_match_reference(committed) -> None:
    ver = json.loads(committed["verdicts.json"])
    md = json.loads(MACHINE_DEV.read_bytes())
    ref = {x["test_key"]: x for x in json.loads(REFERENCE.read_bytes())["verdicts"]}
    fam = [c for c in ver["certificates"] if c["in_family"]]
    assert len(fam) == 12 and [c["test_key"] for c in fam] == ver["family"]["keys"]
    ax = ver["lineup_axis"]
    for c in ver["certificates"]:
        if not c["in_family"] or c["untestable"]:
            assert c["chance_band"] is None and c["chance_band_display"] is None and c["dev_sharpe_value"] is None
            continue
        if c["oracle"] == "machine":
            x = md["machine"][c["asset"]]["verdicts"][c["mode"]]
            null, sharpe = x["null"]["sharpes"], ref[c["test_key"]]["dev"]["sharpe"]
        else:
            null, sharpe = ref[c["test_key"]]["null"]["sharpes"], ref[c["test_key"]]["dev"]["sharpe"]
        want = np.quantile(np.asarray(null, dtype=float), [0.05, 0.5, 0.95], method="linear")
        b = c["chance_band"]
        assert [b["q05"], b["q50"], b["q95"]] == [export.q(float(w), 3) for w in want]
        assert c["chance_band_display"] == {k: export.fmt_sharpe(float(w)) for k, w in zip(("q05", "q50", "q95"), want)}
        # the band's median is the certificate's own "middle fake" line; the dot is its own Sharpe line
        assert c["chance_band_display"]["q50"] == c["lines"]["chance_median"]
        assert c["dev_sharpe_value"] == export.q(sharpe, 3) and export.fmt_sharpe(sharpe) == c["lines"]["dev_sharpe"]
        assert ax["min"] <= b["q05"] <= b["q95"] <= ax["max"] and ax["min"] <= c["dev_sharpe_value"] <= ax["max"]


# =============================================================================== R29: act 6 before go-live


def _all_strings(node):
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for k, v in node.items():
            yield k
            yield from _all_strings(v)
    elif isinstance(node, list):
        for v in node:
            yield from _all_strings(v)


def test_live_files_before_go_live(synth_files) -> None:
    from astral_autopsy import vigil

    idx = json.loads(synth_files["live/index.json"])
    det_bytes = synth_files["live/detection.json"]
    det = json.loads(det_bytes)
    assert idx["status"] == "not_started" and det["status"] == "not_started"
    assert idx["text"] == "The Vigil has not begun. It begins after the sealed years are opened."
    assert idx["files"] == [{"path": "detection.json", "sha256": export.sha256_hex(det_bytes), "size": len(det_bytes)}]
    man = json.loads(synth_files["manifest.json"])
    assert {"live/index.json", "live/detection.json"} <= {f["path"] for f in man["files"]}
    # result-neutral: no winner word (vigil Req 15.2), no test-period date
    for doc in (idx, det):
        for s in _all_strings(doc):
            assert vigil.forbidden_words_in(s) == [], s
            assert not any(d >= "2024-01-01" for d in re.findall(r"\d{4}-\d{2}-\d{2}", s)), s
    assert "few weeks" in det["few_weeks_text"] and det["axis"]["scale"] == "log10"


def test_committed_live_detection_matches_reference(committed) -> None:
    """Pre-live days needed from the development report's sigma and the rules' own dev positions (vigil E7)."""
    import math
    from fractions import Fraction

    from astral_autopsy import vigil

    det = json.loads(committed["live/detection.json"])
    ref = {x["test_key"]: x for x in json.loads(REFERENCE.read_bytes())["verdicts"]}
    claims = {"lunar-new-long-full-short": "0.05", "mercury-retrograde-short": "0.0333"}
    # the formula itself against design.md E7 (exact values pinned in run 3)
    assert vigil.days_needed(0.0363, "0.0333") == 591619 and vigil.days_needed(0.0363, "0.05") == 262417
    sig = {}
    for r in det["rules"]:
        rle = json.loads(committed[f"runs/astrologer/{r['rule_id']}/BTCUSDT-futures.json"])["dev"]["rule_positions"]
        share = Fraction(sum(n for _, n, c in rle if c != 0), sum(n for _, n, _ in rle))
        assert r["active_share"] == export.q(float(share), 4)
        if r["rule_id"] not in claims:
            assert r["claim"] is None and r["assets"] is None and r["text"] == vigil.NO_CLAIM_TEXT
            continue
        assert r["claim"]["annual"] == float(claims[r["rule_id"]])
        for a, blk in r["assets"].items():
            sigma = ref[f"astrologer|{r['rule_id']}|{a}|futures|1|dev|direction"]["detection"]["sigma_asset"]
            sig[a] = sigma
            assert det["sigma"][a]["value"] == export.q(sigma, 6)
            n_star = vigil.days_needed(sigma, claims[r["rule_id"]])
            x = (2.8 * sigma * 252 / float(claims[r["rule_id"]])) ** 2  # hand check in floats
            assert n_star - 1 <= x <= n_star + 1e-6
            assert blk["n_star"] == n_star and blk["n_star_display"] == f"{n_star:,}"
            ya = Fraction(n_star, 365)
            assert blk["years_active_display"] == f"{math.floor(ya + Fraction(1, 2)):,}"
            assert blk["years_calendar_display"] == f"{math.floor(ya / share + Fraction(1, 2)):,}"
    assert det["axis"]["max"] >= max(b["n_star"] for r in det["rules"] if r["assets"] for b in r["assets"].values())
    for a, f in det["few_weeks"].items():
        assert f["n"] == 28 and f["mde"] == export.q(2.8 * sig[a] / math.sqrt(28), 6)


# =============================================================================== the final file (design R30)
# Synthetic only: the final file below is made up here from a seeded Generator; no test-period market value exists.

FINAL_DATE = "2026-12-10"
FINAL_T = 40  # a short synthetic "test period"


def _synth_final_doc(inputs, *, sharpe_offset: float = 5.0, alive_override=None) -> dict:
    rng = np.random.default_rng(4242)
    stake = inputs.stake
    tests = []
    for v in inputs.dev_report.verdicts:
        r = rng.normal(0.0, 0.02, FINAL_T - 1)
        E = np.r_[stake, stake * np.cumprod(1.0 + r)]
        sh = rng.normal(0.0, 0.5, 20)
        med = float(np.median(sh))
        S = med + sharpe_offset

        def metrics(eq):
            peak = np.maximum.accumulate(eq)
            return {"sharpe": S, "total_return": float(eq[-1] / eq[0] - 1.0),
                    "max_drawdown": float(np.max(1.0 - eq / peak)), "trade_count": 3, "n_days": FINAL_T - 1}

        di = sorted(set(range(0, FINAL_T, 7)) | {FINAL_T - 1})
        curves = [[float(x) for x in (stake * np.cumprod(np.r_[1.0, 1.0 + rng.normal(0, 0.02, FINAL_T - 1)]))[di]]
                  for _ in range(5)]
        test = {"metrics": metrics(E), "sharpe": S, "null_median": med, "untestable": False, "warnings": [],
                "untestable_reason": None, "buy_and_hold": {},
                "null": {"method": "circular_shift_exhaustive", "n_null": 20, "sharpes": [float(x) for x in sh],
                         "median": med},
                "equity": [float(x) for x in E], "liquidation": None,
                "cloud": {"n_curves": 5, "step_days": 7, "day_index": di, "curves": curves}}
        if v.mode == "futures":
            E3 = E.copy()
            E3[20:] = 0.0
            test["leverage_views"] = {
                "2": {"equity": [float(x) for x in E], "metrics": metrics(E), "liquidation": None},
                "3": {"equity": [float(x) for x in E3], "metrics": {**metrics(np.maximum(E3, 1e-9)), "total_return": -1.0},
                      "liquidation": {"day": "2024-01-21", "price": 123.4, "gapped": False, "position": "LONG"}},
            }
        dev_key = v.test_key
        if v.in_family:
            dev_pass = v.status == "dev_pass"
            alive = report.alive(dev_pass, S, med) if alive_override is None else alive_override
            extra = {"status": v.status, "dev_pass": dev_pass, "alive": alive}
        else:
            extra = {"status": "descriptive", "dev_pass": None, "alive": None}
        tests.append({"test_key": dev_key.replace("|dev|", "|test|"), "dev_test_key": dev_key, "oracle": v.oracle,
                      "rule_id": v.rule_id, "asset": v.asset, "mode": v.mode, "leverage": 1,
                      "in_family": bool(v.in_family), "test": test, **extra})
    return {"meta": {"schema": export.FINAL_SCHEMA}, "tests": tests}


def _write_final_tree(root: Path, doc: dict) -> dict:
    refs = {}
    for k, rel in (("rules", "rules/astrologer.yaml"), ("dev_report", "results/dev-report-x.json"),
                   ("machine_dev", "results/machine-dev-x.json")):
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(f"synthetic {k}\n".encode())
        refs[k] = {"path": rel, "sha256": export.sha256_hex(p.read_bytes())}
    doc = {**doc, "meta": {**doc["meta"], **refs}}
    data = (json.dumps(doc, sort_keys=True) + "\n").encode()
    rel = f"results/final-{FINAL_DATE}.json"
    (root / rel).write_bytes(data)
    rec = {"schema": export.FINAL_RECORD_SCHEMA, "path": rel, "sha256": export.sha256_hex(data), "date": FINAL_DATE,
           **refs}
    (root / export.FINAL_RECORD_PATH).write_bytes((json.dumps(rec, sort_keys=True) + "\n").encode())
    return rec


def _opened(synth, tmp_path, **kw):
    _write_final_tree(tmp_path, _synth_final_doc(synth, **kw))
    fin = export.load_final(tmp_path)
    return dataclasses.replace(synth, final=fin)


def test_no_record_means_sealed_and_unchanged(synth, tmp_path) -> None:
    assert export.load_final(tmp_path) is None
    files = export.build_files(synth)
    assert files == export.build_files(dataclasses.replace(synth, final=None))
    for p, b in files.items():
        if p.endswith(".json"):
            doc = json.loads(b)
            if "test" in doc:
                assert doc["test"] == {"status": "sealed"}
    man = json.loads(files["manifest.json"])
    assert man["test_period"] == {"status": "sealed"}
    for c in json.loads(files["verdicts.json"])["certificates"]:
        assert c["test"] == {"status": "sealed"} and c["alive"] is None


def test_final_file_fills_the_test_blocks(synth, tmp_path) -> None:
    inputs = _opened(synth, tmp_path)
    files = export.build_files(inputs)
    assert export.validate(files, inputs) == []
    man = json.loads(files["manifest.json"])
    assert man["test_period"]["status"] == "evaluated" and man["test_period"]["sha256"] == inputs.final.sha256
    sealed_ids = {json.loads(b)["build_id"] for p, b in export.build_files(synth).items() if p.endswith(".json")}
    assert json.loads(files["manifest.json"])["build_id"] not in sealed_ids  # the final file is an input
    n_runs = n_chance = 0
    for p, b in files.items():
        if p.startswith("runs/"):
            t = json.loads(b)["test"]
            n_runs += 1
            assert t["status"] == "evaluated" and t["period"] == "test" and t["n_days"] == FINAL_T
            mode = json.loads(b)["mode"]
            assert t["leverages"] == (["1", "2", "3"] if mode == "futures" else ["1"])
            for L in t["leverages"]:
                assert len(t["equity"][L]) == FINAL_T and t["equity"][L][0] == 1.0
                assert t["summary"][L]["descriptive"] is (L != "1")
            if mode == "futures":
                assert t["liquidation"]["3"]["day"] == "2024-01-21"
                assert "liquidated on 2024-01-21" in t["summary"]["3"]["text"]
                assert "never enter a verdict" in t["leverage_text"]
        if p.startswith("chance/"):
            t = json.loads(b)["test"]
            n_chance += 1
            assert t["status"] == "evaluated" and t["above_median"] is True and len(t["sharpes"]) == 20
            assert "p_display" not in t and "beats" not in t  # no test-period p-value or rank count
            assert t["cloud"]["n_curves"] == 5 and t["cloud"]["day_index"][-1] == FINAL_T - 1
    assert n_runs == n_chance == len(synth.dev_report.verdicts)
    for c in json.loads(files["verdicts.json"])["certificates"]:
        t = c["test"]
        assert t["status"] == "evaluated" and c["alive"] is t["alive"]
        if not c["in_family"]:
            assert t["alive"] is None and t["verdict_text"].startswith("Not in the pre-registered family")
        elif c["status"] == "dev_fail":
            # the words follow the numbers: a failed development stage is chance, whatever the test values
            assert t["alive"] is False and t["verdict_text"].startswith("Cause of death: chance.")
            assert t["cause_text"] == "chance" and "cannot revive it" in t["verdict_text"]
        else:
            assert t["alive"] is True and t["verdict_text"].startswith("Alive, so far.")
        assert t["sharpe_display"] in t["verdict_text"]
        assert not export.forbidden_in(t["verdict_text"] + t["short_text"])
        assert isinstance(t["sharpe_value"], float)
    v = json.loads(files["verdicts.json"])
    fin = v["family"]["final"]
    fam_certs = [c for c in v["certificates"] if c["in_family"]]
    assert fin["n_tests"] == len(fam_certs)
    assert fin["n_alive"] == sum(1 for c in fam_certs if c["alive"] is True)
    assert fin["n_above_median"] == sum(1 for c in fam_certs if c["test"]["above_median"] is True)
    assert not export.forbidden_in(fin["verdict_text"] + fin["above_text"] + fin["intro_text"])
    ax = v["lineup_axis"]
    for c in fam_certs:  # the shared axis covers the test-period scores too
        assert ax["min"] <= c["test"]["sharpe_value"] <= ax["max"]


def _cert_for_summary(key: str, *, dev_status: str, alive: bool, above: bool | None) -> dict:
    return {"test_key": key, "in_family": True, "rule_name": f"Rule {key}", "asset": "BTCUSDT", "mode": "futures",
            "test": {"status": "evaluated", "dev_status": dev_status, "alive": alive, "above_median": above,
                     "sharpe_display": "0.50", "chance_median_display": "0.10"}}


def test_final_family_summary_words_follow_the_certificates() -> None:
    dead = [_cert_for_summary(str(i), dev_status="dev_fail", alive=False, above=i < 3) for i in range(12)]
    s = export.final_family_summary(dead)
    assert s["verdict_text"] == ("All 12 are dead. Cause: chance. None passed the first stage, so the test years "
                                 "could not save them.")
    assert s["n_alive"] == 0 and s["n_dev_pass"] == 0 and s["n_above_median"] == 3
    assert [r["test_key"] for r in s["above_median"]] == ["0", "1", "2"]
    assert "3 of 12" in s["above_text"] and "no p-value, no Holm correction and no detection limit" in s["above_text"]
    assert "changes no verdict" in s["above_text"]
    for word in ("beats", "wins", "outperforms"):
        assert word not in s["above_text"]
    one = dead[:11] + [_cert_for_summary("x", dev_status="dev_pass", alive=True, above=True)]
    s = export.final_family_summary(one)
    assert s["verdict_text"].startswith("1 of 12 alive, so far")
    passed = dead[:11] + [_cert_for_summary("y", dev_status="dev_pass", alive=False, above=False)]
    assert "1 passed the first stage, but none" in export.final_family_summary(passed)["verdict_text"]
    for c in (dead, one, passed):
        s = export.final_family_summary(c)
        assert not export.forbidden_in(s["verdict_text"] + s["above_text"])


def test_final_alive_text_from_numbers() -> None:
    kw = dict(oracle="astrologer", rule="Some rule", asset="BTCUSDT", mode="futures", S="9.99", med=f"{MINUS}1.00")
    t = export.final_certificate_texts(status="dev_fail", alive=False, **kw)
    assert t["verdict_text"].startswith("Cause of death: chance.") and t["cause_text"] == "chance"
    t = export.final_certificate_texts(status="dev_pass", alive=False, **{**kw, "S": "0.10", "med": "0.20"})
    assert t["verdict_text"].startswith("Cause of death: chance.") and "not above" in t["verdict_text"]
    t = export.final_certificate_texts(status="dev_pass", alive=True, **kw)
    assert t["verdict_text"].startswith("Alive, so far.") and t["cause_text"] == "alive, so far"
    for st_, al in (("dev_fail", False), ("dev_pass", True), ("dev_pass", False), ("descriptive", None)):
        t = export.final_certificate_texts(status=st_, alive=al, **kw)
        assert not any(export.forbidden_in(x) for x in t.values())


def test_final_alive_that_disagrees_with_the_numbers_is_refused(synth, tmp_path) -> None:
    fam = [v for v in synth.dev_report.verdicts if v.in_family]
    if all(v.status == "dev_pass" for v in fam):
        pytest.skip("every synthetic member passed: alive=True agrees with the numbers")
    inputs = _opened(synth, tmp_path, alive_override=True)  # a dev_fail member can never be alive
    with pytest.raises(export.ExportError) as exc:
        export.build_files(inputs)
    assert exc.value.code == 6


@pytest.mark.parametrize("what", ["final_bytes", "record_sha", "rules_sha", "schema"])
def test_final_record_that_does_not_check_out_is_refused(synth, tmp_path, what) -> None:
    rec = _write_final_tree(tmp_path, _synth_final_doc(synth))
    if what == "final_bytes":
        p = tmp_path / rec["path"]
        p.write_bytes(p.read_bytes().replace(b'"tests"', b'"tests" ', 1))
    elif what == "record_sha":
        rec["sha256"] = "0" * 64
        (tmp_path / export.FINAL_RECORD_PATH).write_text(json.dumps(rec))
    elif what == "rules_sha":
        (tmp_path / "rules/astrologer.yaml").write_text("changed\n")
    else:
        rec["schema"] = "something-else"
        (tmp_path / export.FINAL_RECORD_PATH).write_text(json.dumps(rec))
    with pytest.raises(export.ExportError) as exc:
        export.load_final(tmp_path)
    assert exc.value.code == 4


def test_build_with_a_bad_final_record_exits_and_writes_nothing(synth, tmp_path, monkeypatch) -> None:
    from astral_autopsy import cli

    rec = _write_final_tree(tmp_path, _synth_final_doc(synth))
    rec["sha256"] = "f" * 64
    (tmp_path / export.FINAL_RECORD_PATH).write_text(json.dumps(rec))

    def no_market(*a, **k):
        raise AssertionError("market data was loaded before the final record was checked")

    monkeypatch.setattr(export, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(market, "load_ohlcv", no_market)
    out = tmp_path / "out"
    assert cli.main(["build", "--out", str(out)]) == 4
    assert not out.exists()