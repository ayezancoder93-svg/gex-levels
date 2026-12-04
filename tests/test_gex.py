import math
import sys
from datetime import date, datetime
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gex as G


def chain(rows):
    t, k, cp, oi, iv = (np.array(x, float) for x in zip(*rows))
    return G.Chain(t, k, cp, oi, iv, np.array(["2026-12-04"] * len(rows)))


def test_gamma_is_the_second_derivative_of_the_price():
    s, k, t, v, r, q, h = 7400.0, 7350.0, 20 / 365, 0.16, 0.042, 0.012, 1.0
    fd = (G.price(s + h, k, t, v, 1, r, q) - 2 * G.price(s, k, t, v, 1, r, q) + G.price(s - h, k, t, v, 1, r, q)) / h ** 2
    assert float(G.gamma(s, k, t, v, r, q)) == pytest.approx(fd, rel=1e-4)
    fdp = (G.price(s + h, k, t, v, -1, r, q) - 2 * G.price(s, k, t, v, -1, r, q) + G.price(s - h, k, t, v, -1, r, q)) / h ** 2
    assert fdp == pytest.approx(fd, rel=1e-4)


def test_textbook_gamma():          # Hull: S=49 K=50 r=5% vol=20% T=0.3846 -> 0.066
    assert float(G.gamma(49, 50, 0.3846, 0.20, 0.05)) == pytest.approx(0.0655, abs=0.0005)


def test_put_call_parity():
    s, k, t, v, r, q = 100, 95, 0.5, 0.3, 0.04, 0.01
    assert G.price(s, k, t, v, 1, r, q) - G.price(s, k, t, v, -1, r, q) == pytest.approx(s * math.exp(-q * t) - k * math.exp(-r * t))


def test_dollar_gex_by_hand_and_signs():
    c = chain([(0.1, 7400, 1, 1000, 0.15), (0.1, 7400, -1, 400, 0.15)])
    g = float(G.gamma(7400, 7400, 0.1, 0.15))
    one = g * 100 * 7400 ** 2 * 0.01
    b = G.by_strike(7400, c)
    assert b["call"][0] == pytest.approx(1000 * one) and b["put"][0] == pytest.approx(-400 * one) and b["net"][0] == pytest.approx(600 * one)


def test_flip_walls_and_top_levels():
    c = chain([(0.05, 7000, -1, 5000, 0.2), (0.05, 7600, 1, 5000, 0.2), (0.05, 7500, 1, 100, 0.2), (0.05, 7100, -1, 50, 0.2)])
    lv = G.levels(7300, c)
    assert lv["call_wall"] == 7600 and lv["put_wall"] == 7000
    assert 7000 < lv["flip"] < 7600 and abs(G.dollar_gex(lv["flip"], c).sum()) < 1e-3 * abs(G.dollar_gex(7600, c).sum())
    assert [x[0] for x in lv["top"]][:2] == sorted([7000.0, 7600.0], key=lambda k: -abs(dict((a, b) for a, b, *_ in lv["top"])[k]))
    assert len(lv["top"]) == 4


def test_the_call_wall_is_never_below_the_close_nor_the_put_wall_above():
    c = chain([(0.05, 7000, 1, 90000, 0.2), (0.05, 7500, 1, 10, 0.2), (0.05, 7800, -1, 90000, 0.2), (0.05, 7100, -1, 10, 0.2)])
    lv = G.levels(7300, c)
    assert lv["call_wall"] == 7500 and lv["put_wall"] == 7100
    assert G.wall(7300, np.array([7000.0]), np.array([5.0]), 1) is None


def test_no_flip_is_none():
    assert G.flip(7300, chain([(0.05, 7300, 1, 10, 0.2)])) is None


def test_occ_parse_drops_flex_and_reads_decimals():
    txt = "SPXW  \t\t2026\t12\t04\t7400\t000\tC P \t10\t20\t0\n4SPX  \t\t2026\t12\t04\t7400\t000\tC P \t99\t99\t0\nSPX   \t\t2026\t12\t18\t5822\t500\t  P \t0\t16\t0\n"
    r = G.parse_occ(txt, "SPX")
    assert r == [("SPXW", date(2026, 12, 4), 7400.0, 10, 20), ("SPX", date(2026, 12, 18), 5822.5, 0, 16)]


def test_expired_options_are_left_out_and_am_pm_times_differ():
    close = datetime(2026, 12, 2, 16, 0, tzinfo=G.NY)
    rows = [("SPXW", date(2026, 12, 2), 7400, 5, 5), ("SPXW", date(2026, 12, 18), 7400, 5, 5), ("SPX", date(2026, 12, 18), 7400, 5, 5)]
    c = G.build_chain(rows, "SPX", close, lambda *a: 0.2)
    assert len(c.k) == 4 and len(set(c.t)) == 2          # the 2 Dec expiry is gone; the AM one has 6.5 hours less
    assert (max(c.t) - min(c.t)) * 365 * 24 == pytest.approx(6.5)
    assert G.oi_date(rows) == date(2026, 12, 1) and G.prev_weekday(date(2026, 12, 7)) == date(2026, 12, 4)


def test_surface_gives_back_the_vix():
    s = G.Surface(7401.26, 0.042, 0.012, 18.38, {1 / 365: 13.39, 9 / 365: 17.76, 30 / 365: 18.38, 93 / 365: 20.25})
    assert s.vix(s.ratio * 0.1838) == pytest.approx(0.1838, rel=1e-4)
    assert s.iv(6800, 30 / 365) > s.iv(7400, 30 / 365) > 0.05
    assert s.atm(30 / 365) == pytest.approx(s.ratio * 0.1838, rel=1e-6)


def test_cboe_csv():
    txt = ("SPX\n\nExpiration Date,Calls,Last Sale,IV,Open Interest,Strike,Puts,Last Sale,IV,Open Interest\n"
           "Fri Dec 04 2026,SPXW261204C07400000,1,0.151,120,7400.00,SPXW261204P07400000,1,0.152,80\n")
    d = G.parse_cboe_csv(txt, "SPX")
    assert d["iv"][("SPXW", date(2026, 12, 4), 7400.0, 1)] == 0.151 and d["oi"][("SPXW", date(2026, 12, 4), 7400.0, -1)] == 80


def test_the_pine_file_carries_lines_it_can_read():
    """Same split rules as the Pine script: 17 fields, 10 top levels, net = call + put, strikes rising."""
    import json
    from pathlib import Path
    home = Path(__file__).parent.parent
    files = sorted((home / "data").glob("levels_*.json"))
    if not files:
        return
    pine = (home / "GEX_Levels.pine").read_text(encoding="utf-8")
    for p, line in json.loads(files[-1].read_text(encoding="utf-8"))["lines"].items():
        f = line.split("|")
        assert len(f) == 17 and f[0] == p and len(line) < 4000 and '"' not in line and line in pine
        top = [[float(x) for x in s.split(":")] for s in f[14].split(";")]
        assert len(top) == 10 and all(abs(a[1] - a[2] - a[3]) < 0.003 for a in top)
        assert [abs(a[1]) for a in top] == sorted((abs(a[1]) for a in top), reverse=True)
        ks = [float(s.split(":")[0]) for s in f[15].split(";")]
        assert ks == sorted(ks) and {a[0] for a in top} <= set(ks)
