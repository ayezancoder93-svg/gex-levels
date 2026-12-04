"""Download the last close, make the levels, write GEX_Levels.pine and the two data lines to paste into TradingView.

    py build.py                                  OCC open interest + the VIX-fitted vol surface (nothing to pay, no key)
    py build.py --spx-csv a.csv --ndx-csv b.csv  real IV from Cboe quote tables you saved by hand (most accurate)
Run it after about 7:00 New York time: OCC has then posted the open interest of the last close."""
from __future__ import annotations

import argparse
import json
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import requests

import gex as G

HERE = Path(__file__).parent
UA = {"User-Agent": "gex-levels/0.1 (personal research)"}
Q = {"SPX": 0.012, "NDX": 0.007}             # dividend yield, assumed (small effect)
TENORS = {"VIX1D": 1 / 365, "VIX9D": 9 / 365, "VIX": 30 / 365, "VIX3M": 93 / 365, "VIX6M": 184 / 365, "VIX1Y": 1.0}
LADDER = 60                                  # strikes in the ladder, nearest the close with the most gamma


def get(url: str) -> str:
    r = requests.get(url, headers=UA, timeout=90)
    r.raise_for_status()
    return r.text


def fred(series: str) -> dict:
    since = (date.today() - timedelta(days=20)).isoformat()
    rows = [x.split(",") for x in get(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series}&cosd={since}").split()[1:]]
    return {date.fromisoformat(d): float(v) for d, v in rows if v not in ("", ".")}


def cboe_index(name: str) -> dict:
    out = {}
    for line in get(f"https://cdn.cboe.com/api/global/us_indices/daily_prices/{name}_History.csv").strip().splitlines()[-15:]:
        p = line.split(",")
        try:
            out[datetime.strptime(p[0], "%m/%d/%Y").date()] = float(p[-1])
        except ValueError:
            pass
    return out


def market() -> dict:
    spx, ndx, tb = fred("SP500"), fred("NASDAQ100"), fred("DTB3")
    vol = {n: cboe_index(n) for n in [*TENORS, "VXN"]}
    d = max(set(spx) & set(ndx) & set.intersection(*(set(v) for v in vol.values())))
    return {"date": d, "SPX": spx[d], "NDX": ndx[d], "r": tb[max(x for x in tb if x <= d)] / 100, "vol": {n: v[d] for n, v in vol.items()}}


def surface(p: str, m: dict, slope=None, bump=1.0) -> G.Surface:
    v = m["vol"]
    scale = 1.0 if p == "SPX" else v["VXN"] / v["VIX"]
    return G.Surface(m[p], m["r"], Q[p], v["VIX"] * scale, {TENORS[n]: v[n] * scale for n in TENORS}, slope, bump)


def line_for(p: str, m: dict, close_at, lv: dict, chain, iv_kind: str, oi_day) -> str:
    """The one line TradingView reads. Strikes and index levels in points, GEX in billions of USD per 1% move."""
    k, net, call, put = lv["strikes"]
    best = np.argsort(-(np.abs(net)))[:LADDER]
    bn = lambda x: f"{x / 1e9:.3f}"
    strikes = ";".join(f"{k[i]:g}:{bn(net[i])}" for i in sorted(best, key=lambda i: k[i]))
    top = ";".join(f"{a:g}:{bn(b)}:{bn(c)}:{bn(d)}" for a, b, c, d in lv["top"])
    xs, ys = G.curve(m[p], chain, m["r"], Q[p], 0.08, 41)
    cur = ";".join(f"{x:.1f}:{bn(y)}" for x, y in zip(xs, ys))
    day = m["vol"]["VIX1D"] * (1 if p == "SPX" else m["vol"]["VXN"] / m["vol"]["VIX"]) / 100 * m[p] / np.sqrt(252)
    f = "na" if lv["flip"] is None else f"{lv['flip']:.2f}"
    w = lambda x: "na" if x is None else f"{x:g}"
    return "|".join([p, m["date"].isoformat(), str(int(close_at.timestamp() * 1000)), f"{m[p]:.2f}", f, w(lv["call_wall"]), w(lv["put_wall"]),
                     bn(lv["total"]), f"{day:.1f}", w(lv["next_call_wall"]), w(lv["next_put_wall"]), lv["next_exp"], oi_day.isoformat(), iv_kind, top, strikes, cur])


def sensitivity(p, m, rows, close_at, base) -> dict:
    """How far the answers move when the assumed vols are wrong."""
    out = {"flip": [], "call_wall": [], "put_wall": [], "same_top10": []}
    names = {x[0] for x in base["top"]}
    for slope, bump in ((-0.16, .85), (-0.16, 1.15), (-0.10, 1), (-0.22, 1), (-0.22, 1.15), (-0.10, .85)):
        s = surface(p, m, slope, bump)
        c = G.build_chain(rows, p, close_at, lambda k, t, cp, root, d: s.iv(k, t))
        lv = G.levels(m[p], c, m["r"], Q[p])
        for key in ("flip", "call_wall", "put_wall"):
            out[key].append(lv[key])
        out["same_top10"].append(len(names & {x[0] for x in lv["top"]}))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--spx-csv"); ap.add_argument("--ndx-csv")
    a = ap.parse_args()
    m = market()
    close_at = datetime(m["date"].year, m["date"].month, m["date"].day, 16, 0, tzinfo=G.NY)
    lines, report = {}, {"date": m["date"].isoformat(), "market": {k: v for k, v in m.items() if k != "date"}}
    for p, path in (("SPX", a.spx_csv), ("NDX", a.ndx_csv)):
        raw = get(f"https://marketdata.theocc.com/series-search?symbolType=U&symbol={p}")
        rows = G.parse_occ(raw, p)
        if not rows:
            raise SystemExit(f"OCC returned no {p} series")
        oi_day = G.oi_date(rows)
        s = surface(p, m)
        csv_iv = G.parse_cboe_csv(Path(path).read_text(encoding="utf-8-sig"), p)["iv"] if path else {}
        hits = [0, 0]

        def iv_of(k, t, cp, root, d):
            v = csv_iv.get((root, d, k, cp)) or csv_iv.get((root, d, k, -cp))
            hits[0 if v else 1] += 1
            return v or s.iv(k, t)
        c = G.build_chain(rows, p, close_at, iv_of)
        lv = G.levels(m[p], c, m["r"], Q[p])
        kind = "CBOE IV" if csv_iv and hits[0] > 0.8 * sum(hits) else "VIX-fitted vol"
        lines[p] = line_for(p, m, close_at, lv, c, kind, oi_day)
        report[p] = {"rows": len(c.k), "open_interest": int(c.oi.sum()), "oi_counted_at_close_of": oi_day.isoformat(),
                     "oi_is_for_this_close": oi_day == m["date"], "total_gex_bn_per_1pct": round(lv["total"] / 1e9, 2), "flip": lv["flip"],
                     "call_wall": lv["call_wall"], "put_wall": lv["put_wall"], "top10": [(x[0], round(x[1] / 1e9, 3)) for x in lv["top"]],
                     "smile_ratio": round(s.ratio, 3), "sensitivity": None if path else sensitivity(p, m, rows, close_at, lv)}
        if oi_day != m["date"]:
            print(f"NOTE {p}: OCC still shows the open interest of {oi_day}; run again after 7:00 New York time for {m['date']}.")
    (HERE / "data").mkdir(exist_ok=True)
    (HERE / "data" / f"levels_{m['date']}.json").write_text(json.dumps({"report": report, "lines": lines}, indent=1), encoding="utf-8")
    (HERE / "data" / "paste_into_tradingview.txt").write_text(lines["SPX"] + "\n\n" + lines["NDX"] + "\n", encoding="utf-8")
    tpl = (HERE / "template.pine").read_text(encoding="utf-8")
    (HERE / "GEX_Levels.pine").write_text(tpl.replace("@SPX@", lines["SPX"]).replace("@NDX@", lines["NDX"]), encoding="utf-8")
    print(json.dumps(report, indent=1, default=str))
    print("line lengths", {k: len(v) for k, v in lines.items()})


if __name__ == "__main__":
    main()
