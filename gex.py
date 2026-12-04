"""GEX levels for ES (from SPX) and NQ (from NDX), from the last finished trading day.

Formula, per strike (open-interest-weighted dollar gamma, USD per 1% index move):
    GEX = sign x gamma x open interest x 100 x spot^2 x 0.01        sign: calls +1, puts -1
"""
from __future__ import annotations

import csv
import io
import math
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np

NY = ZoneInfo("America/New_York")
YEAR_S = 365 * 86400.0
MULT = 100
PRODUCTS = {"SPX": {"AM": {"SPX"}, "PM": {"SPXW"}, "future": "ES"}, "NDX": {"AM": {"NDX"}, "PM": {"NDXP"}, "future": "NQ"}}
SPAN = 0.15                     # the spot range searched for the gamma flip: +/- 15%


@dataclass
class Chain:
    """One row per option type and strike: expiry time in years, strike, cp (+1 call / -1 put), open interest, IV."""
    t: np.ndarray
    k: np.ndarray
    cp: np.ndarray
    oi: np.ndarray
    iv: np.ndarray
    exp: np.ndarray


# ── formulas ────────────────────────────────────────────────────────────────
def gamma(s, k, t, iv, r=0.0, q=0.0):
    """Black-Scholes-Merton gamma per index point. The same for a call and a put."""
    s, k, t, iv = (np.asarray(x, float) for x in (s, k, t, iv))
    sd = iv * np.sqrt(t)
    d1 = (np.log(s / k) + (r - q + 0.5 * iv * iv) * t) / sd
    return np.exp(-q * t) * np.exp(-0.5 * d1 * d1) / (math.sqrt(2 * math.pi) * s * sd)


def price(s, k, t, iv, cp, r=0.0, q=0.0):
    sd = iv * math.sqrt(t)
    d1 = (math.log(s / k) + (r - q + 0.5 * iv * iv) * t) / sd
    n = lambda x: 0.5 * (1 + math.erf(x / math.sqrt(2)))
    return cp * (s * math.exp(-q * t) * n(cp * d1) - k * math.exp(-r * t) * n(cp * (d1 - sd)))


def dollar_gex(s, c: Chain, r=0.0, q=0.0):
    """Signed dollar gamma per 1% move of every row, at index level `s`."""
    return c.cp * gamma(s, c.k, c.t, c.iv, r, q) * c.oi * MULT * s * s * 0.01


def by_strike(s, c: Chain, r=0.0, q=0.0) -> dict:
    g = dollar_gex(s, c, r, q)
    ks, ix = np.unique(c.k, return_inverse=True)
    call, put = np.zeros(len(ks)), np.zeros(len(ks))
    np.add.at(call, ix[c.cp > 0], g[c.cp > 0])
    np.add.at(put, ix[c.cp < 0], g[c.cp < 0])
    return {"k": ks, "call": call, "put": put, "net": call + put}


def curve(s, c: Chain, r=0.0, q=0.0, span=SPAN, n=301):
    xs = s * np.linspace(1 - span, 1 + span, n)
    return xs, np.array([dollar_gex(x, c, r, q).sum() for x in xs])


def flip(s, c: Chain, r=0.0, q=0.0):
    """The index level nearest to `s` where total GEX is zero (refined by halving). None when there is none."""
    xs, ys = curve(s, c, r, q)
    cross = [(xs[i], xs[i + 1]) for i in range(len(xs) - 1) if ys[i] == 0 or ys[i] * ys[i + 1] < 0]
    if not cross:
        return None
    a, b = min(cross, key=lambda z: abs((z[0] + z[1]) / 2 - s))
    fa = dollar_gex(a, c, r, q).sum()
    for _ in range(60):
        m = (a + b) / 2
        fm = dollar_gex(m, c, r, q).sum()
        a, b, fa = (m, b, fm) if fa * fm > 0 else (a, m, fa)
    return (a + b) / 2


def wall(s, k, g, side: int):
    """Call wall (side +1): the strike at or above the close with the most positive net GEX. Put wall (side -1): the strike
    at or below the close with the most negative net GEX. None when there is none."""
    ok = ((k >= s) if side > 0 else (k <= s)) & (g * side > 0)
    if not ok.any():
        return None
    return float(k[ok][np.argmax(np.abs(g[ok]))])


def levels(s, c: Chain, r=0.0, q=0.0, top=10, span=SPAN) -> dict:
    b = by_strike(s, c, r, q)
    near = np.abs(b["k"] / s - 1) <= span
    k, call, put, net = (b[x][near] for x in ("k", "call", "put", "net"))
    order = np.argsort(-np.abs(net), kind="stable")[:top]
    first = c.t == c.t.min()
    b0 = by_strike(s, Chain(*(getattr(c, f)[first] for f in ("t", "k", "cp", "oi", "iv", "exp"))), r, q)
    return {"total": float(b["net"].sum()), "flip": flip(s, c, r, q), "call_wall": wall(s, k, net, 1), "put_wall": wall(s, k, net, -1),
            "top": [(float(k[i]), float(net[i]), float(call[i]), float(put[i])) for i in order], "strikes": (k, net, call, put),
            "next_call_wall": wall(s, b0["k"], b0["net"], 1), "next_put_wall": wall(s, b0["k"], b0["net"], -1), "next_exp": str(c.exp[first][0])}


# ── open interest ───────────────────────────────────────────────────────────
def expiry_time(root: str, product: str, d: date) -> datetime:
    h = (9, 30) if root in PRODUCTS[product]["AM"] else (16, 0)
    return datetime(d.year, d.month, d.day, *h, tzinfo=NY)


def parse_occ(text: str, product: str) -> list:
    """OCC series search -> [(root, expiry, strike, call OI, put OI)]. Custom FLEX series (1SPX, 4SPX ...) are left out."""
    keep = PRODUCTS[product]["AM"] | PRODUCTS[product]["PM"]
    out = []
    for line in text.splitlines():
        p = [x.strip() for x in line.split("\t")]
        if len(p) >= 10 and p[0] in keep and p[2].isdigit():
            out.append((p[0], date(int(p[2]), int(p[3]), int(p[4])), int(p[5]) + int(p[6]) / 1000.0, int(p[8] or 0), int(p[9] or 0)))
    return out


def prev_weekday(d: date) -> date:
    d -= timedelta(days=1)
    while d.weekday() > 4:
        d -= timedelta(days=1)
    return d


def oi_date(rows: list) -> date:
    """OCC drops a series the morning after it expires, and SPX / NDX have an expiry every trading day: the first expiry
    in the file is the day this open interest is FOR, so it was counted at the close before it."""
    return prev_weekday(min(r[1] for r in rows))


def build_chain(rows: list, product: str, close_at: datetime, iv_of) -> Chain:
    t, k, cp, oi, iv, ex = [], [], [], [], [], []
    for root, d, strike, co, po in rows:
        yrs = (expiry_time(root, product, d) - close_at).total_seconds() / YEAR_S
        if yrs <= 0 or not (co or po):
            continue
        for sign, n in ((1, co), (-1, po)):
            if n:
                v = iv_of(strike, yrs, sign, root, d)
                if v and v > 0:
                    t.append(yrs); k.append(strike); cp.append(sign); oi.append(n); iv.append(v); ex.append(d.isoformat())
    return Chain(*(np.array(x, float) for x in (t, k, cp, oi, iv)), np.array(ex))


# ── implied volatility ──────────────────────────────────────────────────────
class Surface:
    """Vol by strike and time when no option quotes are available. The 30-day smile has an ASSUMED shape (SLOPE, CURV:
    typical index-option skew) and a level fitted so that Cboe's own VIX formula gives back the published VIX. Other dates
    follow VIX1D / 9D / 3M / 6M / 1Y. NDX: the level is VXN, the dates and the shape are SPX's (an assumption).
    build.py measures how far the levels move when the shape or the level is wrong."""
    Z_LO, Z_HI = -6.0, 4.0
    SLOPE, CURV = -0.16, 0.02

    def __init__(self, s, r, q, vix: float, term: dict, slope=None, bump=1.0):
        self.s, self.r, self.q, self.term, self.bump = s, r, q, sorted(term.items()), bump
        self.slope = self.SLOPE if slope is None else slope
        a = vix / 100
        for _ in range(12):
            a *= vix / 100 / self.vix(a)
        self.ratio = a / (vix / 100)

    def _smile(self, atm, t, k):
        f = self.s * math.exp((self.r - self.q) * t)
        z = np.clip(np.log(np.asarray(k, float) / f) / (atm * math.sqrt(t)), self.Z_LO, self.Z_HI)
        return atm * np.maximum(0.45, 1 + self.slope * z + self.CURV * z * z)

    def vix(self, atm, t=30 / 365):
        """The VIX this 30-day smile gives (Cboe's variance formula)."""
        f = self.s * math.exp((self.r - self.q) * t)
        ks = f * np.exp(np.linspace(-6, 4, 801) * atm * math.sqrt(t))
        o = np.array([price(self.s, k, t, v, 1 if k > f else -1, self.r, self.q) for k, v in zip(ks, self._smile(atm, t, ks))])
        return math.sqrt(2 * math.exp(self.r * t) * np.sum(o / ks ** 2 * np.gradient(ks)) / t)

    def atm(self, t):
        ts = np.array([x for x, _ in self.term])
        w = np.array([(v / 100) ** 2 * x for x, v in self.term])           # total variance, straight line between dates
        if t <= ts[0]:
            return self.term[0][1] / 100 * self.ratio
        if t >= ts[-1]:
            return self.term[-1][1] / 100 * self.ratio
        return math.sqrt(np.interp(t, ts, w) / t) * self.ratio

    def iv(self, k, t):
        return float(self._smile(self.atm(t), t, k)) * self.bump


def parse_cboe_csv(text: str, product: str) -> dict:
    """A quote table saved by hand from cboe.com -> {(root, expiry, strike, +1/-1): IV, ...} and {..: OI}. The columns
    are found by name (Expiration Date, Calls / Puts symbols, IV, Open Interest, Strike)."""
    rows = list(csv.reader(io.StringIO(text)))
    h = next(i for i, r in enumerate(rows) if any("Expiration" in x for x in r) and any(x.strip() == "Strike" for x in r))
    head = [x.strip() for x in rows[h]]
    ks = head.index("Strike")
    ivs = [i for i, x in enumerate(head) if x == "IV"]
    ois = [i for i, x in enumerate(head) if x == "Open Interest"]
    iv, oi = {}, {}
    pat = re.compile(r"^([A-Z]+)(\d{2})(\d{2})(\d{2})([CP])(\d{8})$")
    for r in rows[h + 1:]:
        if len(r) <= max(ivs + ois + [ks]):
            continue
        for x in r:
            m = pat.match(x.strip().replace(" ", ""))
            if not m or m.group(1) not in PRODUCTS[product]["AM"] | PRODUCTS[product]["PM"]:
                continue
            side = 0 if m.group(5) == "C" else 1
            key = (m.group(1), date(2000 + int(m.group(2)), int(m.group(3)), int(m.group(4))), int(m.group(6)) / 1000, 1 if side == 0 else -1)
            iv[key], oi[key] = float(r[ivs[side]] or 0), int(float(r[ois[side]] or 0))
    return {"iv": iv, "oi": oi}
