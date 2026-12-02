"""Tests for astral_autopsy.book: the Book of the Machine and the prophecy test (pre-registration B, C).

Entertainment and educational project. Not financial advice. Paper trading only.

Synthetic data only, except the ephemeris checks of the cell signs against 2020 sky facts. No test
reads data/cache/, no test computes a real Book, prophecy or Machine number, and no test touches the
Test period: frames dated 2024 exist here only as made-up inputs that every function must refuse.
"""

from __future__ import annotations

import ast
import json
import math
from datetime import datetime, timedelta, timezone
from fractions import Fraction
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

import machine_synth as ms
import report_synth as rs
from astral_autopsy import book as B
from astral_autopsy import cli, engine, machine, report
from astral_autopsy.engine import EngineConfig

REPO = Path(__file__).resolve().parents[1]
BOOK_SRC = REPO / "src" / "astral_autopsy" / "book.py"
CLI_SRC = REPO / "src" / "astral_autopsy" / "cli.py"
UTC = timezone.utc


def rel_close(a: float, b: float, tol: float = 1e-9) -> bool:
    return abs(a - b) <= tol * max(abs(a), abs(b), 1e-300)


def days(T: int, start: str = "2020-01-01") -> pd.DatetimeIndex:
    return ms.day_index(T, start)


def cells_frame(idx: pd.DatetimeIndex, **cols) -> pd.DataFrame:
    T = len(idx)
    data = {c: np.asarray(cols.get(c, [0] * T), dtype=np.int8) for c in B.CELL_COLUMNS}
    return pd.DataFrame(data, index=idx, columns=list(B.CELL_COLUMNS))


def synthetic_longitudes(rng: np.random.Generator, idx: pd.DatetimeIndex) -> pd.DataFrame:
    """Longitudes moving at roughly the bodies' mean speeds (deg/day), with a wobble for the inner planets."""
    t = np.arange(len(idx), dtype=np.float64)
    speed = {"sun": 0.9856, "moon": 13.176, "mercury": 0.9856, "venus": 0.9856, "mars": 0.524,
             "jupiter": 0.0831, "saturn": 0.0335}
    out = {}
    for b in B.BOOK_BODIES:
        lon = rng.uniform(0, 360) + speed[b] * t
        if b in ("mercury", "venus"):
            lon += (28.0 if b == "mercury" else 46.0) * np.sin(2 * np.pi * t / (116.0 if b == "mercury" else 584.0))
        out[f"lon_{b}"] = np.mod(lon, 360.0)
    return pd.DataFrame(out, index=idx, columns=list(machine.DECISION_LONGITUDE_COLUMNS))


def opens_from_returns(idx: pd.DatetimeIndex, r: list[float]) -> pd.Series:
    """O_0 = O_1 = 100, O_{t+2} = O_{t+1} (1 + r_t)."""
    o = [100.0, 100.0]
    for x in r:
        o.append(o[-1] * (1.0 + x))
    assert len(o) == len(idx)
    return pd.Series(o, index=idx, name="open")


# ============================================================================ constants and keys


def test_constants_pinned() -> None:
    assert len(B.CELLS) == B.N_CELLS == 92 and len(set(B.CELLS)) == 92
    assert B.CELLS[0] == "sun:aries" and B.CELLS[83] == "saturn:pisces" and B.CELLS[84] == "moon_phase:new"
    assert B.CELLS[-1] == "moon_phase:waning_crescent"
    assert B.BOOK_BODIES == ("sun", "moon", "mercury", "venus", "mars", "jupiter", "saturn")
    assert B.SILENT_MIN_DAYS == 20 and B.STRONG_ABS_T == 2.0
    assert B.N_STRONG_NULL == 1000 and B.N_CHANCE_BOOKS == 2 and B.MIN_SHIFT_DAYS == 30
    assert B.MAX_DOCTRINE_SENTENCES == 7
    assert B.DESCRIPTIVE_LABEL == "in-sample, descriptive, not tested"
    assert B.PROPHECY_ALPHA == Fraction(1, 20)
    assert str(B.PROPHECY_LEARN_END.date()) == "2021-12-31" and str(B.PROPHECY_APPLY_START.date()) == "2022-01-01"
    assert str(B.BOOK_END.date()) == "2023-12-31" and str(B.SEAL_START.date()) == "2024-01-01"
    assert dict(B.DRIVER_GROUPS) == {"sun": ("sun",), "moon": ("moon",), "fast": ("mercury", "venus", "mars"),
                                     "slow": ("jupiter", "saturn")}


def test_seed_keys_exact() -> None:
    assert B.chance_key("BTCUSDT") == "book|chance|BTCUSDT|dev|display"
    assert B.order_key("ETHUSDT") == "book|order|ETHUSDT|dev|display"
    assert B.strong_key("BTCUSDT") == "book|strong|BTCUSDT|dev|descriptive"
    assert B.prophecy_key("ETHUSDT") == "book|prophecy|ETHUSDT|futures|1|dev2223|direction"


def test_guard_book_and_prophecy_keys_stay_out_of_the_family() -> None:
    """C6: fails if any Book or prophecy key enters DEFAULT_FAMILY or m changes from 12."""
    fam = report.DEFAULT_FAMILY
    assert len(fam) == 12 and len(set(fam)) == 12
    assert not any(k.startswith("book|") or "prophecy" in k or "dev2223" in k for k in fam)
    for a in ("BTCUSDT", "ETHUSDT"):
        for k in B.book_keys(a):
            assert k not in fam
    _, summary = report.apply_family([], fam)
    assert summary.m == 12


# ============================================================================ cells (B1)


def test_moon_phase_index_sky_index_formula() -> None:
    e = [0.0, 22.4, 22.5, 67.4, 67.5, 180.0, 202.4, 202.5, 337.4, 337.5, 359.6]
    exp = [0, 0, 1, 1, 2, 4, 4, 5, 7, 0, 0]
    assert B.moon_phase_index(np.array(e)).tolist() == exp
    assert B.MOON_PHASE_NAMES[4] == "full" and B.MOON_PHASE_NAMES[0] == "new"


def test_sky_cells_signs_and_phase() -> None:
    idx = days(4)
    lons = pd.DataFrame({c: [10.0, 29.999999, 30.0, 359.99] for c in machine.DECISION_LONGITUDE_COLUMNS},
                        index=idx)
    lons["lon_sun"] = [350.0, 0.0, 100.0, 10.0]
    lons["lon_moon"] = [10.0, 180.0, 99.6, 5.0]
    c = B.sky_cells(lons)
    assert tuple(c.columns) == B.CELL_COLUMNS
    assert c["mars"].tolist() == [0, 0, 1, 11]
    assert c["sun"].tolist() == [11, 0, 3, 0]
    # elongations 20.0, 180.0, 359.6 (rounds to 0), 355.0 -> new, full, new, new
    assert c["moon_phase"].tolist() == [0, 4, 0, 0]
    m = B.cell_masks(c)
    assert m.shape == (92, 4) and (m.sum(axis=0) == 8).all()
    assert m[B.CELLS.index("mars:pisces"), 3] and m[B.CELLS.index("moon_phase:full"), 1]


def test_cell_signs_against_2020_sky(ephemeris) -> None:
    """Signs at the Decision instant against published 2020 dates (almanac dates quoted from memory,
    each instant at least four Days from a sign change), and Sun/Moon signs against the Machine's features."""
    idx = days(366)
    lons = machine.decision_longitudes(ephemeris, idx)
    c = B.sky_cells(lons)
    blk = machine._year_block(ephemeris, 2020)
    assert (c["moon"].to_numpy() == blk[:, 2]).all() and (c["sun"].to_numpy() == blk[:, 3]).all()
    s = {n: i for i, n in enumerate(B.sky.SIGNS)}
    at = lambda d, b: int(c.loc[pd.Timestamp(d, tz="UTC"), b])  # noqa: E731  (tau = 00:00 UTC of d + 1)
    assert at("2020-03-01", "mars") == s["capricorn"] and at("2020-04-15", "mars") == s["aquarius"]
    assert at("2020-02-20", "venus") == s["aries"] and at("2020-05-15", "venus") == s["gemini"]
    assert at("2020-02-20", "mercury") == s["pisces"] and at("2020-03-10", "mercury") == s["aquarius"]
    assert at("2020-02-01", "jupiter") == s["capricorn"] and at("2020-02-01", "saturn") == s["capricorn"]
    assert at("2020-05-01", "saturn") == s["aquarius"] and at("2020-04-01", "sun") == s["aries"]
    # full moon 2020-01-10 19:21 UTC, new moon 2020-01-24 21:42 UTC; tau is the next midnight
    assert B.MOON_PHASE_NAMES[at("2020-01-10", "moon_phase")] == "full"
    assert B.MOON_PHASE_NAMES[at("2020-01-24", "moon_phase")] == "new"
    for d in ("2020-01-10", "2020-06-05", "2020-11-30"):
        tau = datetime.fromisoformat(d).replace(tzinfo=UTC) + timedelta(days=1)
        e = B.sky.moon_phase_angle(ephemeris, tau)
        assert at(d, "moon_phase") == int(B.moon_phase_index(e))


# ============================================================================ the hand-computed Book (B2-B5)

R_HAND = [0.03] * 11 + [-0.01] * 11 + [-0.02] * 6  # r_t for t = 0..27 of a 30-Day window


def hand_cells(idx: pd.DatetimeIndex) -> pd.DataFrame:
    i = np.arange(30)
    return cells_frame(
        idx, sun=[0] * 30, moon=((i // 3) % 12).tolist(), mercury=np.where(i <= 21, 1, 2).tolist(),
        venus=[11] * 30, mars=[2] * 30, jupiter=np.where(i <= 18, 0, 1).tolist(), saturn=[10] * 30,
        moon_phase=np.where(i <= 7, 4, 5).tolist(),
    )


@pytest.fixture(scope="module")
def hand():
    idx = days(30)
    cells = hand_cells(idx)
    opens = opens_from_returns(idx, R_HAND)
    bk = B.learn_book(cells, opens, asset="BTCUSDT", start=idx[0], end=idx[-1])
    return idx, cells, opens, bk


def _hand_stats(values: list[Fraction]) -> tuple[int, Fraction, float, float]:
    n = len(values)
    mean = sum(values, Fraction(0)) / n
    var = sum(((x - mean) ** 2 for x in values), Fraction(0)) / (n - 1)
    t2 = mean * mean * n / var
    return n, mean, math.sqrt(float(var)), math.copysign(math.sqrt(float(t2)), float(mean))


def test_hand_book_statistics(hand) -> None:
    idx, cells, opens, bk = hand
    cell = {c.cell: c for c in bk.cells}
    assert bk.n_returns == 28
    r = [Fraction(str(x)) for x in R_HAND]
    # constant cells: every known Day
    n, mean, sd, t = _hand_stats(r)
    assert (n, mean) == (28, Fraction(1, 280))
    for name in ("sun:aries", "venus:pisces", "mars:gemini", "saturn:aquarius"):
        c = cell[name]
        assert c.n == 28 and rel_close(c.mean, float(mean)) and rel_close(c.sd, sd) and rel_close(c.t_stat, t)
        assert c.label == "benefic" and not c.strong
    assert round(t, 4) == 0.8598
    # Mercury in Taurus, t = 0..21: mean 0.01, t^2 = 21/4 exactly -> strong
    c = cell["mercury:taurus"]
    assert c.n == 22 and rel_close(c.mean, 0.01) and rel_close(c.t_stat, math.sqrt(21 / 4))
    assert c.label == "benefic" and c.strong
    # waning gibbous, t = 8..27: n = 20 exactly (not silent), mean -0.007, t^2 = 0.01862 / 0.00522
    n, mean, sd, t = _hand_stats(r[8:28])
    c = cell["moon_phase:waning_gibbous"]
    assert (c.n, mean) == (20, Fraction(-7, 1000)) and rel_close(c.mean, -0.007) and rel_close(c.t_stat, t)
    assert rel_close(t * t, 0.01862 / 0.00522) and c.label == "malefic" and not c.strong
    # silent cells: n < 20 (19 is the boundary), and every unvisited cell
    assert cell["jupiter:aries"].n == 19 and cell["jupiter:aries"].label == "silent"
    assert cell["jupiter:taurus"].n == 9 and cell["mercury:gemini"].n == 6 and cell["moon_phase:full"].n == 8
    assert all(cell[f"moon:{s}"].label == "silent" and cell[f"moon:{s}"].n <= 3 for s in B.sky.SIGNS)
    assert cell["mars:aries"].n == 0 and cell["mars:aries"].mean is None and cell["mars:aries"].label == "silent"
    loud = {c.cell for c in bk.cells if c.label != "silent"}
    assert loud == {"sun:aries", "venus:pisces", "mars:gemini", "saturn:aquarius", "mercury:taurus",
                    "moon_phase:waning_gibbous"}
    assert bk.n_strong == 1 and sum(c.n for c in bk.cells) == 8 * 28


def test_hand_doctrine(hand) -> None:
    _, _, _, bk = hand
    assert B.doctrine_sentences(bk) == (
        "When Mercury walks through Taurus, Bitcoin rises (mean +1.00% a day over 22 days, t = 2.29).",
    )
    d = B.doctrine(bk, ["When Mars is retrograde, the Machine goes SHORT (...)"])
    assert d["label"] == "in-sample, descriptive, not tested" and d["tree_rules"][0].startswith("When Mars")


def test_hand_votes_and_positions(hand) -> None:
    idx, cells, _, bk = hand
    assert B.prophecy_codes(bk, cells).tolist() == [1] * 30
    v = B.vote_matrix(bk, cells).sum(axis=0)
    assert v.tolist() == [5] * 8 + [4] * 14 + [3] * 8
    apply = cells_frame(days(3, "2020-03-01"), sun=[1, 1, 0], moon=[0, 0, 0], mercury=[1, 0, 1], venus=[0, 0, 0],
                        mars=[0, 0, 0], jupiter=[2, 2, 2], saturn=[0, 0, 0], moon_phase=[5, 5, 0])
    assert B.vote_matrix(bk, apply).sum(axis=0).tolist() == [0, -1, 2]
    assert B.prophecy_codes(bk, apply).tolist() == [0, -1, 1]  # FLAT, SHORT, LONG
    d = B.driver_breakdown(bk, apply)
    g = d["groups"]
    assert d["total_vote_sum"] == 1
    assert {k: v["vote_sum"] for k, v in g.items()} == {"sun": 1, "moon": -2, "fast": 2, "slow": 0}
    assert {k: v["n_votes"] for k, v in g.items()} == {"sun": 1, "moon": 2, "fast": 2, "slow": 0}
    assert {k: v["share"] for k, v in g.items()} == {"sun": 1.0, "moon": -2.0, "fast": 2.0, "slow": 0.0}
    assert d["largest_group"] is None  # Moon and fast planets tie at |2|
    assert "the Moon \u2212200.0%" in d["text"]


def test_mean_exactly_zero_is_silent() -> None:
    idx = days(22)
    cells = cells_frame(idx)
    r = np.array([0.5, -0.5] * 10 + [np.nan, np.nan])
    bk = B.book_from_returns(cells, r, asset="BTCUSDT")
    c = bk.cells[B.CELLS.index("sun:aries")]
    assert c.n == 20 and c.mean == 0.0 and c.label == "silent" and not c.strong and c.vote == 0


def test_zero_sd_on_a_loud_cell_raises() -> None:
    cells = cells_frame(days(22))
    with pytest.raises(ValueError, match="zero s.d."):
        B.book_from_returns(cells, np.array([0.01] * 20 + [np.nan] * 2), asset="BTCUSDT")


def test_sign_keep(hand) -> None:
    idx, cells, _, bk = hand
    r = B.decision_returns(opens_from_returns(idx, R_HAND)).to_numpy()
    same = B.book_from_returns(cells, r, asset="BTCUSDT")
    neg = B.book_from_returns(cells, -r, asset="BTCUSDT")
    short = r.copy()
    short[10:] = np.nan
    silent = B.book_from_returns(cells, short, asset="BTCUSDT")
    assert B.sign_keep(bk, same) == {"n_labelled": 6, "n_kept": 6, "n_flipped": 0, "n_silent_late": 0}
    assert B.sign_keep(bk, neg) == {"n_labelled": 6, "n_kept": 0, "n_flipped": 6, "n_silent_late": 0}
    assert B.sign_keep(bk, silent) == {"n_labelled": 6, "n_kept": 0, "n_flipped": 0, "n_silent_late": 6}


def test_doctrine_order_and_limit() -> None:
    idx = days(200)
    i = np.arange(200)
    # Mars changes sign every 20 Days: 10 sign cells of 20 Days; returns chosen per cell
    cells = cells_frame(idx, mars=((i // 20) % 12).tolist(), sun=[3] * 200)
    rng = np.random.default_rng(5)
    level = np.array([0.05, -0.06, 0.07, -0.08, 0.09, -0.1, 0.11, -0.12, 0.13, 0.0])
    r = level[i // 20] + rng.normal(0, 0.01, 200)
    r[-2:] = np.nan
    bk = B.book_from_returns(cells, r, asset="ETHUSDT")
    s = B.doctrine_sentences(bk)
    strong = bk.strong_cells()
    assert len(strong) > 7 and len(s) == 7
    ts = [abs(c.t_stat) for c in strong]
    assert ts == sorted(ts, reverse=True)
    assert s[0] == B.cell_sentence(strong[0], "ETHUSDT") and "Ether" in s[0]
    sun = B.CellStat("sun:aries", "sun", "aries", 30, 0.01, 0.02, 2.7, "benefic", True)
    assert B.cell_sentence(sun, "ETHUSDT") == (
        "When the Sun walks through Aries, Ether rises (mean +1.00% a day over 30 days, t = 2.70); the Sun's sign "
        "is the calendar, so this is the season from late March to late April."
    )
    full = B.CellStat("moon_phase:full", "moon", "full", 25, -0.004, 0.01, -2.0, "malefic", True)
    assert B.cell_sentence(full, "BTCUSDT") == (
        "Under a full Moon, Bitcoin bleeds (mean \u22120.40% a day over 25 days, t = \u22122.00)."
    )
    alt = np.where(np.isnan(r), np.nan, np.where(i % 2 == 0, 0.01, -0.01))  # every cell mean exactly 0
    quiet = B.book_from_returns(cells, alt, asset="ETHUSDT")
    assert quiet.n_strong == 0
    assert B.doctrine_sentences(quiet) == (
        "No cell of the sky reaches |t| \u2265 2 for Ether: this Book declares no doctrine.",
    )


# ============================================================================ Chance Books, reveal, strong cells (B6, B7)


@pytest.fixture(scope="module")
def dev():
    idx = days(1461)
    rng = np.random.default_rng(11)
    cells = B.sky_cells(synthetic_longitudes(rng, idx))
    ohlcv = rs.dev_ohlcv(12)
    funding = rs.dev_funding(13)
    return idx, cells, ohlcv, funding


def test_shift_offsets_as_the_report() -> None:
    K, key = 1459, B.chance_key("BTCUSDT")
    rng = np.random.default_rng(report.test_seed_sequence(key))
    exp = rng.choice(np.arange(30, K - 30 + 1), size=2, replace=False)
    got = B.shift_offsets(K, key, 2)
    assert got.tolist() == exp.tolist() and all(30 <= k <= K - 30 for k in got.tolist())
    assert B.shift_offsets(70, key, 1000).tolist() == list(range(30, 41))  # exhaustive when few
    with pytest.raises(ValueError):
        B.shift_offsets(59, key, 2)


def test_reveal_reproducible_from_the_seed(dev) -> None:
    _, cells, ohlcv, _ = dev
    for a in ("BTCUSDT", "ETHUSDT"):
        rng = np.random.default_rng(report.test_seed_sequence(f"book|order|{a}|dev|display"))
        slot = int(rng.choice(3))
        assert B.real_slot(a) == slot and slot in (0, 1, 2)
        trio = B.book_trio(cells, ohlcv["open"], asset=a)
        assert trio.real_slot == slot
        assert [b.kind for b in trio.books].index("real") == slot
        assert trio.to_dict()["reveal"]["real_slot"] == slot
        assert trio.to_dict() == B.book_trio(cells, ohlcv["open"], asset=a).to_dict()


def test_chance_books_use_only_shifted_returns(dev) -> None:
    idx, cells, ohlcv, _ = dev
    trio = B.book_trio(cells, ohlcv["open"], asset="BTCUSDT")
    real = trio.books[trio.real_slot]
    assert real == B.learn_book(cells, ohlcv["open"], asset="BTCUSDT")
    r = B.decision_returns(ohlcv["open"]).to_numpy()
    K = len(r) - 2
    offs = B.shift_offsets(K, B.chance_key("BTCUSDT"), 2)
    chance = [b for b in trio.books if b.kind == "chance"]
    assert [b.offset for b in chance] == offs.tolist()
    for b, k in zip(chance, offs.tolist()):
        r2 = r.copy()
        r2[:K] = np.roll(r[:K], k)
        exp = B.book_from_returns(cells, r2, asset="BTCUSDT", kind="chance", offset=k)
        assert b.cells == exp.cells
        assert [c.n for c in b.cells] == [c.n for c in real.cells]  # only the returns moved


def test_strong_cell_comparison(dev) -> None:
    idx, cells, ohlcv, _ = dev
    s = B.strong_cell_comparison(cells, ohlcv["open"], asset="ETHUSDT", n=25)
    real = B.learn_book(cells, ohlcv["open"], asset="ETHUSDT")
    r = B.decision_returns(ohlcv["open"]).to_numpy()
    K = len(r) - 2
    assert s.offsets.tolist() == B.shift_offsets(K, B.strong_key("ETHUSDT"), 25).tolist()
    for k, cnt in zip(s.offsets.tolist(), s.chance_counts.tolist()):
        r2 = r.copy()
        r2[:K] = np.roll(r[:K], k)
        assert B.book_from_returns(cells, r2, asset="ETHUSDT").n_strong == cnt
    k = sum(1 for c in s.chance_counts.tolist() if c >= real.n_strong)
    assert s.real_count == real.n_strong and s.k == k and s.share == Fraction(k + 1, 26)
    assert s.median == float(np.median(s.chance_counts))
    json.dumps(s.to_dict(), allow_nan=False)


# ============================================================================ doctrine timeline (B8)


def _tree(model_id: str, flag: str, up_when_on: bool) -> machine.FittedTree:
    """Example F of the machine design on feature ``flag``: 240 rows off (160 up), 160 on (40 up)."""
    X = np.zeros((400, len(machine.FEATURE_NAMES)), dtype=np.float32)
    X[240:, machine.FEATURE_NAMES.index(flag)] = 1.0
    y = np.r_[np.ones(160), np.zeros(80), np.ones(40), np.zeros(120)].astype(np.int8)
    if up_when_on:
        y = 1 - y
    w = (pd.Timestamp("2020-01-01", tz="UTC"), pd.Timestamp("2021-02-03", tz="UTC"))
    return machine.fit_tree(X, y, model_id=model_id, window=w)


def test_doctrine_timeline_hand() -> None:
    t1 = _tree("wf-2021-01", "retro_mars", False)  # direct LONG 240 days, retrograde SHORT 160 days: +80
    t2 = _tree("wf-2021-02", "retro_mars", True)  # direct SHORT 240, retrograde LONG 160: -80
    t3 = _tree("wf-2021-03", "asp_jupiter_venus_soft", False)
    assert B.body_direction(t1, "mars") == "benefic" and B.body_direction(t2, "mars") == "malefic"
    assert B.body_direction(t3, "mars") == "absent" and B.body_direction(t3, "venus") == "benefic"
    tl = B.doctrine_timeline([t1, t2, t3])
    assert tl["months"] == ["2021-01", "2021-02", "2021-03"]
    assert tl["bodies"] == ["venus", "mars", "jupiter"]
    assert tl["states"]["mars"] == ["benefic", "malefic", "absent"]
    assert [(e["month"], e["body"], e["kind"]) for e in tl["events"]] == [
        ("2021-02", "mars", "direction_change"),
        ("2021-03", "venus", "appears"), ("2021-03", "mars", "disappears"), ("2021-03", "jupiter", "appears"),
    ]
    assert tl["events"][0]["text"] == "Mars went from benefic to malefic in 2021-02."
    assert B.FEATURE_BODIES["days_to_lunar_eclipse"] == () and set(B.FEATURE_BODIES) == set(machine.FEATURE_NAMES)


# ============================================================================ the prophecy (C1-C5)


@pytest.fixture(scope="module")
def early():
    idx = days(31 + 28 + 731)  # 2020-01-01 .. 2022-02-28
    rng = np.random.default_rng(21)
    cells = B.sky_cells(synthetic_longitudes(rng, idx))
    opens = ms.synthetic_ohlcv(np.random.default_rng(22), len(idx))["open"]
    assert idx[-1] == pd.Timestamp("2022-02-28", tz="UTC")
    return cells, opens


@settings(max_examples=25, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(j=st.integers(0, 58), factor=st.floats(0.5, 2.0), tail=st.booleans())
def test_prop_prophecy_learning_never_uses_a_2022_return(early, j, factor, tail) -> None:
    cells, opens = early
    ref = B.learn_book(cells, opens, asset="BTCUSDT", start=B.PROPHECY_LEARN_START, end=B.PROPHECY_LEARN_END)
    o = opens.copy()
    first = o.index.get_loc(pd.Timestamp("2022-01-01", tz="UTC")) + j
    if tail:
        o.iloc[first:] *= factor
    else:
        o.iloc[first] *= factor
    got = B.learn_book(cells, o, asset="BTCUSDT", start=B.PROPHECY_LEARN_START, end=B.PROPHECY_LEARN_END)
    assert got == ref


def test_prophecy_learning_boundary_is_tight(early) -> None:
    """The open of 2021-12-31 is used (r of 2021-12-29), so the window is not shorter than pinned."""
    cells, opens = early
    ref = B.learn_book(cells, opens, asset="BTCUSDT", start=B.PROPHECY_LEARN_START, end=B.PROPHECY_LEARN_END)
    o = opens.copy()
    o.loc[pd.Timestamp("2021-12-31", tz="UTC")] *= 1.5
    assert B.learn_book(cells, o, asset="BTCUSDT", start=B.PROPHECY_LEARN_START, end=B.PROPHECY_LEARN_END) != ref
    assert ref.n_returns == 731 - 2


def test_prophecy_test_synthetic(dev) -> None:
    idx, cells, ohlcv, funding = dev
    p = B.prophecy_test(cells, ohlcv, funding, asset="BTCUSDT", n_null=40)
    learn = B.learn_book(cells, ohlcv["open"], asset="BTCUSDT", start="2020-01-01T00:00Z", end="2021-12-31T00:00Z",
                         kind="prophecy_learn")
    assert p.learn_book == learn
    a0, a1 = pd.Timestamp("2022-01-01", tz="UTC"), pd.Timestamp("2023-12-31", tz="UTC")
    assert len(p.codes) == 730 and p.days[0] == a0 and p.days[-1] == a1
    assert p.codes.tolist() == B.prophecy_codes(learn, cells.loc[a0:a1]).tolist()
    cfg = EngineConfig(mode="futures", leverage=1)
    o, f = ohlcv.loc[a0:a1], funding.loc[a0:a1]
    frame = rs.positions_from_codes(o.index, p.codes, rule_id="book-prophecy")
    real = report.sharpe(engine.run(o, frame, f, cfg).returns.to_numpy())
    assert p.sharpe == real
    null = report.circular_shift_null(p.codes, engine.prepare_market(o, f, cfg),
                                      cfg, "book|prophecy|BTCUSDT|futures|1|dev2223|direction", n_null=40)
    assert p.null.sharpes.tolist() == null.sharpes.tolist() and p.null.offsets.tolist() == null.offsets.tolist()
    assert p.null.max_shift_correlation == 0.5 and p.null.min_shift_days == 30
    k = int(np.count_nonzero(null.sharpes >= real))
    assert (p.k, p.n_null) == (k, 40) and p.p == (k + 1) / 41
    assert p.held == (Fraction(k + 1, 41) < Fraction(1, 20))
    assert p.late_book == B.learn_book(cells, ohlcv["open"], asset="BTCUSDT", start=a0, end=a1, kind="late")
    assert dict(p.sign_keep) == B.sign_keep(learn, p.late_book)
    assert sum(g["vote_sum"] for g in p.drivers["groups"].values()) == int(
        B.vote_matrix(learn, cells.loc[a0:a1]).sum())
    d = p.to_dict()
    json.dumps(d, allow_nan=False)
    assert d["key"] not in report.DEFAULT_FAMILY and d["next_step"].startswith("C3" if p.held else "C4")
    assert B.prophecy_test(cells, ohlcv, funding, asset="BTCUSDT", n_null=40).to_dict() == d


def test_prophecy_constant_positions_are_untestable() -> None:
    idx = days(1461)
    cells = cells_frame(idx)  # every Day the same cells: the Book votes the same way every Day
    p = B.prophecy_test(cells, rs.dev_ohlcv(3), rs.dev_funding(4), asset="ETHUSDT", n_null=10)
    assert len(set(p.codes.tolist())) == 1 and p.untestable and not p.held and p.null.method == "degenerate_constant"


def test_prophecy_only_futures_1x(dev) -> None:
    _, cells, ohlcv, funding = dev
    for cfg in (EngineConfig(mode="spot"), EngineConfig(mode="futures", leverage=2)):
        with pytest.raises(ValueError, match="futures, 1x"):
            B.prophecy_test(cells, ohlcv, funding, asset="BTCUSDT", n_null=5, cfg=cfg)


# ============================================================================ the Seal


def test_no_date_after_2023_is_ever_read() -> None:
    idx = days(40, "2023-12-01")  # made-up frames that reach 2024-01-09
    cells = cells_frame(idx)
    ohlcv = ms.synthetic_ohlcv(np.random.default_rng(1), 40, start="2023-12-01")
    funding = rs.make_funding(idx, np.zeros(40))
    lons = synthetic_longitudes(np.random.default_rng(2), idx)
    with pytest.raises(ValueError, match="sealed"):
        B.sky_cells(lons)
    with pytest.raises(ValueError, match="sealed"):
        B.decision_returns(ohlcv["open"])
    with pytest.raises(ValueError, match="sealed"):
        B.learn_book(cells, ohlcv["open"], asset="BTCUSDT", start=idx[0], end=idx[20])
    with pytest.raises(ValueError, match="sealed"):
        B.book_from_returns(cells, np.zeros(40), asset="BTCUSDT")
    with pytest.raises(ValueError, match="sealed"):
        B.prophecy_test(cells, ohlcv, funding, asset="BTCUSDT", n_null=5)
    with pytest.raises(ValueError, match="sealed"):
        B.learn_book(cells.iloc[:31], ohlcv["open"].iloc[:31], asset="BTCUSDT", start=idx[0],
                     end=pd.Timestamp("2024-01-01", tz="UTC"))


def test_book_module_is_pure() -> None:
    src = BOOK_SRC.read_text(encoding="utf-8")
    tree = ast.parse(src)
    mods = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            mods.add(node.module.split(".")[0] if node.level == 0 else "")
    assert mods <= {"__future__", "math", "collections", "dataclasses", "fractions", "types", "typing", "numpy",
                    "pandas", "astral_autopsy"}
    for bad in ("open(", "print(", "datetime.now", "time.time", "np.random.seed", "import random", "os.environ",
                "unseal_test", "api_key", "/order", "sklearn"):
        assert bad not in src, bad


# ============================================================================ the machine-dev CLI step


def test_machine_dev_payload_synthetic() -> None:
    idx = report.dev_days()
    X = ms.synthetic_features(np.random.default_rng(31), 1461)
    lons = synthetic_longitudes(np.random.default_rng(32), idx)
    ohlcv = {"BTCUSDT": rs.dev_ohlcv(33), "ETHUSDT": rs.dev_ohlcv(34)}
    funding = {"BTCUSDT": rs.dev_funding(35), "ETHUSDT": rs.dev_funding(36)}
    kw = dict(ohlcv=ohlcv, funding=funding, X=X, longitudes=lons, n_null=2, n_strong=10, n_prophecy=10)
    out = cli.machine_dev_payload(**kw)
    text = json.dumps(out, sort_keys=True, allow_nan=False)
    assert set(out) == {"machine", "book", "prophecy", "meta"}
    for a in ("BTCUSDT", "ETHUSDT"):
        v = out["machine"][a]["verdicts"]
        assert v["futures"]["test_key"] == f"machine|machine|{a}|futures|1|dev|direction"
        assert v["futures"]["family_member"] and not v["spot"]["family_member"]
        assert not v["futures"]["holm_applied"] and v["futures"]["null"]["method"] == "label_shuffle"
        assert v["futures"]["n_null"] == 2
        assert len(out["machine"][a]["walk_forward"]["models"]) == 36
        assert out["machine"][a]["in_sample"]["label"] == "in_sample"
        bk = out["book"][a]
        assert bk["trio"]["reveal"]["real_slot"] == B.real_slot(a)
        assert bk["doctrine"]["label"] == B.DESCRIPTIVE_LABEL and bk["doctrine_tree_model_id"] == "final-dev"
        assert bk["strong_cells"]["n_chance"] == 10 and len(bk["timeline"]["months"]) == 36
        pr = out["prophecy"][a]
        assert pr["key"] == B.prophecy_key(a) and pr["key"] not in report.DEFAULT_FAMILY and pr["n_null"] == 10
    assert out["meta"]["family"]["m"] == 12 and "2024" not in out["meta"]["period"]["start_utc"]
    assert json.dumps(cli.machine_dev_payload(**kw), sort_keys=True, allow_nan=False) == text  # deterministic


def test_machine_dev_payload_refuses_non_dev_frames() -> None:
    idx = report.dev_days()
    X = ms.synthetic_features(np.random.default_rng(1), 1460)
    lons = synthetic_longitudes(np.random.default_rng(2), idx)
    with pytest.raises(ValueError, match="Development"):
        cli.machine_dev_payload(ohlcv={}, funding={}, X=X, longitudes=lons)


def test_machine_dev_cli_parser_and_failures(tmp_path: Path) -> None:
    p = cli.build_parser()
    args = p.parse_args(["machine-dev", "--date", "2026-12-03"])
    assert args.func is cli._cmd_machine_dev and args.out_dir == "results"
    out = tmp_path / "res"
    assert cli.main(["machine-dev", "--date", "03-12-2026", "--out-dir", str(out)]) == 2
    empty = tmp_path / "no-data"
    empty.mkdir()
    assert cli.main(["machine-dev", "--date", "2026-12-03", "--out-dir", str(out), "--data-root", str(empty)]) == 3
    assert not out.exists() or not any(out.iterdir())


def test_machine_dev_cli_loads_only_the_development_period() -> None:
    src = CLI_SRC.read_text(encoding="utf-8")
    tree = ast.parse(src)
    fn = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "_cmd_machine_dev")
    body = ast.unparse(fn)
    assert "market.DEV_START, market.DEV_END" in body
    assert "unseal" not in src and "TEST_START" not in body and "TEST_END" not in body
    calls = [ast.unparse(n.func) for n in ast.walk(fn) if isinstance(n, ast.Call)]
    assert "market.load_ohlcv" in calls and "market.load_funding" in calls
    assert not any("now" in c or "today" in c for c in calls)  # the date comes from --date, not the clock
