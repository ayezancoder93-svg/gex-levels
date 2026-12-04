"""Draw the latest levels as a picture (index points), to check them without TradingView:  py preview.py"""
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = Path(__file__).parent
POS, NEG, FLIP = "#26a69a", "#ef5350", "#ffb300"
src = sorted((HERE / "data").glob("levels_*.json"))[-1]
fig, axes = plt.subplots(1, 2, figsize=(15, 9), facecolor="#131722")
for ax, (p, line) in zip(axes, json.loads(src.read_text(encoding="utf-8"))["lines"].items()):
    f = line.split("|")
    spot = float(f[3])
    top = [tuple(float(x) for x in s.split(":")[:2]) for s in f[14].split(";")]
    strikes = [tuple(float(x) for x in s.split(":")) for s in f[15].split(";")]
    curve = [tuple(float(x) for x in s.split(":")) for s in f[16].split(";")]
    lo, hi = spot * 0.93, spot * 1.09
    strikes = [s for s in strikes if lo <= s[0] <= hi]
    gap = min(b[0] - a[0] for a, b in zip(strikes, strikes[1:]))
    big = max(abs(g) for _, g in strikes)
    ax.set_facecolor("#131722")
    ax.barh([k for k, _ in strikes], [g for _, g in strikes], height=max(gap * .7, (hi - lo) / 220), color=[POS if g >= 0 else NEG for _, g in strikes])
    m = max(abs(y) for _, y in curve)
    ax.plot([y / m * big for x, y in curve if lo <= x <= hi], [x for x, _ in curve if lo <= x <= hi], color=FLIP, lw=1.5, alpha=.8, label="Gamma curve (own scale)")
    n = 0
    for i, (k, g) in enumerate(top):
        if lo <= k <= hi:
            ax.axhline(k, color=POS if g >= 0 else NEG, lw=.6, alpha=.5)
            ax.text(big * 1.75, k, f"#{i + 1}  {k:g}  {g:+.2f}bn", color="#d1d4dc", fontsize=9, va="center", ha="right")
    for v, name, c in ((f[4], "Gamma flip", FLIP), (f[5], "Call wall", POS), (f[6], "Put wall", NEG), (f[3], "Close", "#ffffff")):
        if v != "na" and lo <= float(v) <= hi:
            ax.axhline(float(v), color=c, lw=2, ls="--" if name in ("Gamma flip", "Close") else "-")
            ax.text(-big * 1.7, float(v), f" {name} {float(v):,.2f}", color="#131722", fontsize=10, va="bottom" if name != "Close" else "top", bbox=dict(fc=c, ec="none", pad=1.5))
    ax.set_xlim(-big * 1.75, big * 1.8); ax.set_ylim(lo, hi)
    ax.set_title(f"{p}, close of {f[1]} (open interest of {f[12]})\ntotal {float(f[7]):+.2f}bn USD per 1% move, {f[13]}", color="#d1d4dc", fontsize=12)
    ax.tick_params(colors="#787b86"); ax.set_xlabel("GEX by strike, $bn per 1% move", color="#787b86")
    ax.legend(facecolor="#131722", labelcolor="#d1d4dc", loc="lower right", fontsize=8)
    for s in ax.spines.values(): s.set_color("#363a45")
fig.tight_layout()
fig.savefig(HERE / "data" / "preview.png", dpi=85)
