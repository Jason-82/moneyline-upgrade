"""
The MoneyLine on shorter bars, with more confirmation. Pre-registration (binding, committed before any run):
analysis_2026/TIMEFRAME_PREREG.md. Data: analysis_2026/timeframe_data.py.

    python3 -m analysis_2026.timeframe checks          # the pre-registered gates; exits non-zero if one fails
    python3 -m analysis_2026.timeframe crypto          # C: primaries U1-U3, H1-H3 and the crypto secondaries
    python3 -m analysis_2026.timeframe stocks          # M and E: primaries U4, U5 and the stock secondaries
    python3 -m analysis_2026.timeframe report          # Holm across all eight, summary.txt

Every rule becomes a 0/1 position on a base grid (1h bars; 15-minute bars for one secondary). A bar's colour is known at
its close and is filled at the next base bar's open. Each asset's result is stored per calendar day as the growth before
costs and the number of switches, so any cost per side is exact: growth x (1 - cost) ** switches. Rules that hold
fractions (split, staggered, blends) are equal-weight sub-accounts of 0/1 rules, rebalanced daily at no cost, which is
how agentic.backtest treats a fractional weight. Baskets follow split_delay.run_chunk: 'daily' is the mean of the year's
members each day, 'held' puts equal money in each member on 1 January and lets it drift (gaps sit in T-bills).

Rule names: "4h/N6" = 4-hour bars, six closes; "1d@5/N1" = daily bars cut at 05:00 UTC; "4h/Cd1v1.5" =
a close counts only 1 x ATR beyond the line and on 1.5 x the usual volume; "trig/M4" = the daily line,
flipped by 4 hourly closes in a row; "m4h/N1" = 4-hour bars with ATR length x 6 and factor x sqrt(6) (the line about as
far away as the daily one); "and(a,b)" / "or(a,b)" = both / either green.
"""
from __future__ import annotations

import re
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from numba import njit

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from analysis_2026.larsson import holm, rf_daily, summarise  # noqa: E402
from analysis_2026.timeframe_data import members_top20  # noqa: E402
from screener.strictness import TBILL  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "analysis_2026" / "results_timeframe"
END = pd.Timestamp("2026-11-30")

GRID = {1: (1, 2, 3, 6, 12, 24, 48, 72, 120), 2: (1, 2, 3, 6, 12, 24, 36, 60), 4: (1, 2, 3, 6, 12, 18, 30),
        6: (1, 2, 4, 8, 12, 20), 8: (1, 2, 3, 6, 9, 15), 12: (1, 2, 4, 6, 10)}
DAILY_N = (1, 2, 3, 5)
INTRADAY = [f"{h}h/N{n}" for h in GRID for n in GRID[h]]                       # 41 variants
DAILY = [f"1d/N{n}" for n in DAILY_N]
LONG = ["2d/N1", "3d/N1", "1w/N1"]
TRIG = [f"trig/M{m}" for m in (1, 2, 4, 8, 12, 24)]
MATCHED = ["m1h/N1", "m1h/N6", "m1h/N24", "m4h/N1", "m4h/N2", "m4h/N6", "m12h/N1", "m12h/N2"]
PH_DAY = [f"1d@{p}/N1" for p in range(24)]
PH_DAY5 = [f"1d@{p}/N5" for p in range(24)]
PH_12 = [f"12h@{p}/N{n}" for n in (1, 2) for p in range(12)]
PH_4 = [f"4h@{p}/N{n}" for n in (1, 6) for p in range(4)]
GATES = ["4h/N1", "4h/N6", "1h/N1", "1h/N24", "12h/N1"]
LOGIC = [f"{op}(1d/N1,{x})" for op in ("and", "or") for x in GATES] + ["all(1h/N1,4h/N1,1d/N1)"]
CHECKS = ["d0.5", "d1", "d2", "v1.5", "v3", "d1v1.5"]                          # addendum B
CHECKED = [f"{b}/C{k}" for b in ("1h", "4h", "12h") for k in CHECKS]
BASE = INTRADAY + DAILY + LONG + TRIG + MATCHED + PH_DAY + PH_DAY5 + PH_12 + PH_4 + LOGIC + CHECKED
COMBOS = {"split(1d)": {"1d/N1": 0.5, "1d/N5": 0.5},
          "stagger24": {v: 1 / 24 for v in PH_DAY},
          "stagger4": {f"1d@{p}/N1": 0.25 for p in (0, 6, 12, 18)},
          "blend3": {"4h/N6": 1 / 3, "12h/N2": 1 / 3, "1d/N1": 1 / 3},
          "half(1d,4h/N1)": {"1d/N1": 0.5, "4h/N1": 0.5}, "half(1d,4h/N6)": {"1d/N1": 0.5, "4h/N6": 0.5},
          "half(1d,1h/N24)": {"1d/N1": 0.5, "1h/N24": 0.5}, "half(1d,12h/N1)": {"1d/N1": 0.5, "12h/N1": 0.5},
          "half(1d,trig/M4)": {"1d/N1": 0.5, "trig/M4": 0.5}}
BENCH, LIVE = "1d/N1", "split(1d)"
COST, COST_HI = 0.0015, 0.0095
C_SAMPLE = {"ppy": 365, "block": 180, "full": ("2019-01-01", "2026-11-30"), "is": ("2019-01-01", "2022-12-31"),
            "oos": ("2023-01-01", "2026-11-30")}

S_GRID = {1: (1, 2, 3, 7, 14, 21, 35, 70), 2: (1, 2, 4, 8, 12, 20, 40), 4: (1, 2, 4, 6, 10, 20)}
S_NAME = {1: "1h", 2: "2h", 4: "half"}
S_INTRADAY = [f"{S_NAME[k]}/N{n}" for k in S_GRID for n in S_GRID[k]]          # 21 variants
S_DAILY = [f"1d/N{n}" for n in (1, 2, 3, 5, 8)]
S_TRIG = [f"trig/M{m}" for m in (1, 2, 4, 7)]
S_CHECKED = [f"{b}/C{k}" for b in ("1h", "half") for k in CHECKS]
S_BASE = S_INTRADAY + S_DAILY + S_TRIG + S_CHECKED
S_COMBOS = {"split(1d)": {"1d/N1": 0.5, "1d/N5": 0.5}, "half(1d5,1h/N35)": {"1d/N5": 0.5, "1h/N35": 0.5}}
S_BENCH = "1d/N5"
S_COST = 0.0003
S_SAMPLE = {"ppy": 252, "block": 250, "full": ("2016-01-01", "2026-11-30"), "is": ("2016-01-01", "2020-12-31"),
            "oos": ("2021-01-01", "2026-11-30")}
ETF13 = ["SPY", "QQQ", "IWM", "EFA", "EEM", "TLT", "IEF", "TIP", "LQD", "HYG", "GLD", "SLV", "VNQ"]
N_BOOT = 5000


# ------------------------------------------------------------------ indicator (numba)

@njit(cache=True)
def ml_bands(h, l, c, period, factor):
    """Wilder ATR bands on hl2: (lo_raw, hi_raw), NaN before the ATR is seeded (as moneyline_ref.atr)."""
    m = len(c)
    lo, hi = np.full(m, np.nan), np.full(m, np.nan)
    if m < period:
        return lo, hi
    a, acc, alpha = 0.0, 0.0, 1.0 / period
    for i in range(m):
        tr = h[i] - l[i]
        if i > 0:
            tr = max(tr, abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1]))
        if i < period:
            acc += tr
            if i < period - 1:
                continue
            a = acc / period
        else:
            a = alpha * tr + (1.0 - alpha) * a
        s = (h[i] + l[i]) / 2.0
        lo[i], hi[i] = s - factor * a, s + factor * a
    return lo, hi


@njit(cache=True)
def ml_state(h, l, c, n, period, factor):
    """Colour (1 green, 0 red or warm-up) of the reset-on-flip ATR stop that needs n closes in a row beyond the line."""
    lo, hi = ml_bands(h, l, c, period, factor)
    m = len(c)
    g = np.zeros(m, np.uint8)
    started, green, stop, count = False, True, 0.0, 0
    for i in range(m):
        if np.isnan(lo[i]):
            continue
        if not started:
            green = c[i] >= (h[i] + l[i]) / 2.0
            stop = lo[i] if green else hi[i]
            started = True
        else:
            stop = max(stop, lo[i]) if green else min(stop, hi[i])
            beyond = (c[i] < stop) if green else (c[i] > stop)
            if beyond:
                count += 1
                if count >= n:
                    green = not green
                    stop = lo[i] if green else hi[i]
                    count = 0
            else:
                count = 0
        g[i] = 1 if green else 0
    return g


@njit(cache=True)
def vol_ratio(v, k=20):
    """Volume of each bar over the median of the k bars before it (NaN until k bars exist)."""
    out = np.full(len(v), np.nan)
    for i in range(k, len(v)):
        m = np.median(v[i - k:i])
        out[i] = v[i] / m if m > 0 else np.nan
    return out


@njit(cache=True)
def ml_state_checked(h, l, c, vr, n, dist, vmult, period, factor):
    """ml_state where a close beyond the line counts only if it is `dist` x ATR beyond it and on `vmult` x the usual
    volume (addendum B). A close beyond the line that fails a check neither flips nor resets the count."""
    lo, hi = ml_bands(h, l, c, period, factor)
    m = len(c)
    g = np.zeros(m, np.uint8)
    started, green, stop, count = False, True, 0.0, 0
    for i in range(m):
        if np.isnan(lo[i]):
            continue
        a = (hi[i] - lo[i]) / (2.0 * factor)
        if not started:
            green = c[i] >= (h[i] + l[i]) / 2.0
            stop = lo[i] if green else hi[i]
            started = True
        else:
            stop = max(stop, lo[i]) if green else min(stop, hi[i])
            gap = (stop - c[i]) if green else (c[i] - stop)
            if gap > 0:
                if gap >= dist * a and (vmult <= 0 or vr[i] >= vmult):
                    count += 1
                    if count >= n:
                        green = not green
                        stop = lo[i] if green else hi[i]
                        count = 0
            else:
                count = 0
        g[i] = 1 if green else 0
    return g


@njit(cache=True)
def trig_state(h, l, c, bar_of, cb, m, period, factor):
    """Colour per BASE bar: the line comes from slow bars (h, l, c); it flips after m base closes (cb) in a row beyond
    the last closed slow bar's line. bar_of[t] is the slow bar that contains base bar t. After a flip the line restarts at
    the last closed slow bar's fresh band; at each slow close it only trails."""
    lo, hi = ml_bands(h, l, c, period, factor)
    T = len(cb)
    g = np.zeros(T, np.uint8)
    started, green, stop, count = False, True, 0.0, 0
    for t in range(T):
        b = bar_of[t]
        last = t == T - 1 or bar_of[t + 1] != b
        if started:
            beyond = (cb[t] < stop) if green else (cb[t] > stop)
            if beyond:
                count += 1
                if count >= m:
                    green = not green
                    stop = lo[b - 1] if green else hi[b - 1]
                    count = 0
            else:
                count = 0
        if last and not np.isnan(lo[b]):                        # the slow bar closes with this base bar
            if not started:
                green = c[b] >= (h[b] + l[b]) / 2.0
                stop = lo[b] if green else hi[b]
                started, count = True, 0
            else:
                stop = max(stop, lo[b]) if green else min(stop, hi[b])
        g[t] = 1 if (started and green) else 0
    return g


@njit(cache=True)
def hold_bars(state, end, T):
    """Position on the base grid: the colour of the last bar that closed before base bar t."""
    held = np.zeros(T, np.uint8)
    for b in range(len(end)):
        stop = end[b + 1] if b + 1 < len(end) else T - 1
        if state[b]:
            for t in range(end[b] + 1, stop + 1):
                held[t] = 1
    return held


@njit(cache=True)
def shift1(x):
    out = np.zeros(len(x), np.uint8)
    out[1:] = x[:-1]
    return out


@njit(cache=True)
def day_growth(o, c, tb, held, day, D):
    """Per calendar day: growth before costs, switches, base bars held. Conventions of agentic.backtest._path."""
    G, n, e = np.ones(D), np.zeros(D, np.int64), np.zeros(D, np.int64)
    prev = 0
    for t in range(1, len(c)):
        w, d = held[t], day[t]
        if w == prev:
            g = c[t] / c[t - 1] if w else 1.0 + tb[t]
        elif w:
            g = c[t] / o[t]
        else:
            g = o[t] / c[t - 1] * (1.0 + tb[t])
        if w != prev:
            n[d] += 1
        G[d] *= g
        e[d] += w
        prev = w
    return G, n, e


# ------------------------------------------------------------------ base series

class Series:
    """One asset on its base grid. t: integer base-bar number; day: calendar-day index; dates: the days."""

    def __init__(self, df, steps_per_day):
        self.spd = steps_per_day
        self.o, self.h, self.l, self.c = (df[k].to_numpy(float) for k in ("open", "high", "low", "close"))
        self.v = df["volume"].to_numpy(float) if "volume" in df else np.ones(len(df))
        sec = df.index.values.astype("datetime64[s]").astype(np.int64)
        self.t = sec // (86400 // steps_per_day)
        self.time = df.index
        d = sec // 86400
        u, self.day = np.unique(d, return_inverse=True)
        self.dates = pd.DatetimeIndex(u.astype("datetime64[D]"))
        rate = np.array([TBILL.get(y, 2.0) / 100 / 365 for y in df.index.year])
        gap = np.r_[1, np.diff(self.t)] / steps_per_day
        self.tb = (1 + rate) ** gap - 1
        self._bars = {}

    def bars(self, steps, phase=0):
        """High, low, close and last base index of bars of `steps` base bars that start at a multiple plus `phase`."""
        k = (steps, phase)
        if k not in self._bars:
            b = (self.t - phase) // steps
            st = np.flatnonzero(np.r_[True, b[1:] != b[:-1]])
            end = np.r_[st[1:] - 1, len(b) - 1]
            of = np.repeat(np.arange(len(st)), np.diff(np.r_[st, len(b)]))
            self._bars[k] = (np.maximum.reduceat(self.h, st), np.minimum.reduceat(self.l, st), self.c[end], end, of)
        return self._bars[k]

    def bh(self):
        last = np.flatnonzero(np.r_[self.day[1:] != self.day[:-1], True])
        c = self.c[last]
        return np.r_[1.0, c[1:] / c[:-1]]


class StockSeries(Series):
    """Regular-session 1h bars. Bars are grouped inside a session; interest is paid per calendar day at the open."""

    def __init__(self, df):
        ny = df.index.tz_localize("UTC").tz_convert("America/New_York")
        slot = ((ny.hour * 60 + ny.minute - 570) // 60).to_numpy()
        ok = (slot >= 0) & (slot <= 6)
        df, ny, slot = df[ok], ny[ok], slot[ok]
        self.spd = 7
        self.o, self.h, self.l, self.c = (df[k].to_numpy(float) for k in ("open", "high", "low", "close"))
        self.v = df["volume"].to_numpy(float) if "volume" in df else np.ones(len(df))
        self.time = df.index
        d = ny.tz_localize(None).normalize().values.astype("datetime64[D]").astype(np.int64)
        u, self.day = np.unique(d, return_inverse=True)
        self.dates = pd.DatetimeIndex(u.astype("datetime64[D]"))
        self.slot = slot
        rate = np.array([TBILL.get(y, 2.0) / 100 / 365 for y in self.dates.year])
        days = np.r_[1, np.diff(u)]
        first = np.r_[True, self.day[1:] != self.day[:-1]]
        self.tb = np.where(first, (1 + rate[self.day]) ** days[self.day] - 1, 0.0)
        self._bars = {}

    def bars(self, steps, phase=0):
        k = (steps, phase)
        if k not in self._bars:
            b = self.day * 10 + (0 if steps == 7 else self.slot // steps)
            st = np.flatnonzero(np.r_[True, b[1:] != b[:-1]])
            end = np.r_[st[1:] - 1, len(b) - 1]
            of = np.repeat(np.arange(len(st)), np.diff(np.r_[st, len(b)]))
            self._bars[k] = (np.maximum.reduceat(self.h, st), np.minimum.reduceat(self.l, st), self.c[end], end, of)
        return self._bars[k]


def steps_of(name, spd):
    """Bar name -> (base steps, phase in base steps). '1d@5' is a daily bar cut at 05:00 UTC."""
    bar, _, ph = name.partition("@")
    unit = spd // 24 if spd >= 24 else 0
    if spd == 7:
        return {"1h": 1, "2h": 2, "half": 4, "1d": 7}[bar], 0
    if bar.endswith("m"):
        return int(bar[:-1]) * spd // 1440, 0
    if bar == "1w":
        return 7 * spd, 4 * spd                                   # Monday: 1970-01-05
    k = int(bar[:-1]) * (spd if bar.endswith("d") else unit)
    return k, int(ph or 0) * unit


def state(s, rule):
    """Bar colours of a plain rule 'bar/Nn' or a matched one 'mbar/Nn' -> (colours, last base index of each bar)."""
    if "/C" in rule:                                                # "4h/Cd1v1.5": distance and volume checks, N=1
        bar, chk = rule.split("/C")
        h, l, c, end, of = s.bars(*steps_of(bar, s.spd))
        d = re.search(r"d([\d.]+)", chk)
        v = re.search(r"v([\d.]+)", chk)
        vr = vol_ratio(np.bincount(of, weights=s.v, minlength=len(end)))
        return ml_state_checked(h, l, c, vr, 1, float(d.group(1)) if d else 0.0, float(v.group(1)) if v else 0.0, 10, 2.0), end
    bar, n = rule.split("/N")
    period, factor = 10, 2.0
    if bar.startswith("m") and bar[1:2].isdigit():
        bar = bar[1:]
        k = s.spd / steps_of(bar, s.spd)[0]
        period, factor = int(round(10 * k)), 2.0 * np.sqrt(k)
    h, l, c, end, _ = s.bars(*steps_of(bar, s.spd))
    return ml_state(h, l, c, int(n), period, factor), end


def position(s, rule, cache=None):
    """0/1 position on the base grid for any single rule."""
    if cache is not None and rule in cache:
        return cache[rule]
    if rule.startswith(("and(", "or(", "all(")):
        op, inner = rule.split("(", 1)
        parts = [position(s, x, cache) for x in inner[:-1].split(",")]
        out = parts[0].copy()
        for p in parts[1:]:
            out = np.maximum(out, p) if op == "or" else np.minimum(out, p)
    elif rule.startswith("trig/M"):
        h, l, c, _, of = s.bars(s.spd, 0)
        out = shift1(trig_state(h, l, c, of, s.c, int(rule[6:]), 10, 2.0))
    else:
        g, end = state(s, rule)
        out = hold_bars(g, end, len(s.c))
    if cache is not None:
        cache[rule] = out
    return out


def asset_days(s, rules, delay=0, posmap=None):
    """{'dates', 'G' (days x rules, growth before costs), 'n' (switches), 'e' (share of the day held), 'BH'}"""
    D = len(s.dates)
    G, N, E = np.ones((D, len(rules))), np.zeros((D, len(rules)), np.int16), np.zeros((D, len(rules)), np.float32)
    per = np.bincount(s.day, minlength=D)
    cache = {}
    for j, r in enumerate(rules):
        w = position(s, r, cache)
        if posmap is not None:
            w = posmap(w)
        for _ in range(delay):
            w = shift1(w)
        g, n, e = day_growth(s.o, s.c, s.tb, w, s.day, D)
        G[:, j], N[:, j], E[:, j] = g, n, e / per
    return {"dates": s.dates, "G": G, "n": N, "e": E, "BH": s.bh()}


# ------------------------------------------------------------------ loading

def split_segments(d, max_gap_h=168):
    """Terra 2.0 shares LUNAUSDT with old LUNA: a gap of more than 7 days starts a new coin. Keep the first."""
    gap = d.index.to_series().diff() > pd.Timedelta(hours=max_gap_h)
    return d[gap.cumsum().to_numpy() == 0]


def load_crypto(folder="crypto_1h", coins=None):
    out = {}
    for f in sorted((ROOT / "data" / folder).glob("*USDT.parquet")):
        s = f.stem[:-4]
        if coins is None or s in coins:
            out[s] = split_segments(pd.read_parquet(f)).loc[:END + pd.Timedelta(hours=23, minutes=59)]
    return out


def load_stocks(names):
    return {s: pd.read_parquet(p) for s in names if (p := ROOT / "data" / "tv_1h" / f"{s}.parquet").exists()}


def members_megacap():
    d = pd.read_csv(ROOT / "analysis_2026" / "results_megacap_dip" / "topcap_lists.csv")
    d = d[(d["rank"] <= 20) & (d.year_end >= 2015)]
    return {int(y) + 1: g.sort_values("rank").symbol.tolist() for y, g in d.groupby("year_end")}


# ------------------------------------------------------------------ baskets and statistics

class Book:
    """Baskets over yearly member lists. cols: the rules, then the combinations, then BH."""

    def __init__(self, panel, members, rules, combos, sample, end=END):
        self.panel, self.rules, self.combos, self.sample, self.end = panel, list(rules), combos, sample, end
        self.cols = self.rules + list(combos) + ["BH"]
        self.members = {y: [m for m in dict.fromkeys(v) if m in panel] for y, v in members.items()}
        self._c = {}

    def asset_returns(self, a, cost, cols=None):
        """Days x cols daily returns of one asset at a cost per side."""
        p = self.panel[a]
        R = p["G"] * (1.0 - cost) ** p["n"] - 1.0
        ix = {r: j for j, r in enumerate(self.rules)}
        C = [sum(w * R[:, ix[r]] for r, w in legs.items()) for legs in self.combos.values()]
        M = np.column_stack([R] + C + [p["BH"] - 1.0])
        return M if cols is None else M[:, [self.cols.index(c) for c in cols]]

    def baskets(self, cost, cols=None, drop=()):
        """(daily-rebalanced, held) frames of basket returns."""
        cols = list(self.cols if cols is None else cols)
        key = (cost, tuple(cols), tuple(drop))
        if key in self._c:
            return self._c[key]
        R = {}
        D, H = [], []
        for y, mem in sorted(self.members.items()):
            a, b = pd.Timestamp(f"{y}-01-01"), min(pd.Timestamp(f"{y}-12-31"), self.end)
            use = []
            for m in mem:
                if m in drop:
                    continue
                ix = self.panel[m]["dates"]
                i0, i1 = ix.searchsorted(a), ix.searchsorted(b, side="right")
                if i1 - i0 > 20:
                    use.append((m, i0, i1))
            if not use:
                continue
            yi = pd.DatetimeIndex(np.unique(np.concatenate([self.panel[m]["dates"][i0:i1].values for m, i0, i1 in use])))
            rf = rf_daily(yi).to_numpy()
            S, N, HS = np.zeros((len(yi), len(cols))), np.zeros((len(yi), 1)), np.zeros((len(yi), len(cols)))
            for m, i0, i1 in use:
                if m not in R:
                    R[m] = self.asset_returns(m, cost, cols)
                X = R[m][i0:i1]
                pos = yi.get_indexer(self.panel[m]["dates"][i0:i1])
                S[pos] += X
                N[pos] += 1
                full = np.repeat(rf[:, None], len(cols), axis=1)
                full[pos] = X
                HS += np.cumprod(1.0 + full, axis=0)
            D.append(pd.DataFrame(S / N, index=yi, columns=cols))
            V = pd.DataFrame(HS / len(use), index=yi, columns=cols)
            H.append(V / V.shift(1).fillna(1.0) - 1)
        out = (pd.concat(D), pd.concat(H))
        self._c[key] = out
        return out

    def activity(self, a, b):
        """Orders per member-year and exposure (%) of every column over the member-years inside [a, b]."""
        a, b = pd.Timestamp(a), pd.Timestamp(b)
        n, e, days = np.zeros(len(self.rules)), np.zeros(len(self.rules)), 0
        for y, mem in self.members.items():
            lo, hi = max(a, pd.Timestamp(f"{y}-01-01")), min(b, pd.Timestamp(f"{y}-12-31"), self.end)
            for m in mem:
                ix = self.panel[m]["dates"]
                i0, i1 = ix.searchsorted(lo), ix.searchsorted(hi, side="right")
                if i1 - i0 > 20:
                    n += self.panel[m]["n"][i0:i1].sum(0)
                    e += self.panel[m]["e"][i0:i1].sum(0)
                    days += i1 - i0
        yrs = days / self.sample["ppy"]
        n, e = pd.Series(n / yrs, index=self.rules), pd.Series(e / days * 100, index=self.rules)
        for k, legs in self.combos.items():
            n[k], e[k] = sum(w * n[r] for r, w in legs.items()), sum(w * e[r] for r, w in legs.items())
        return n, e

    def table(self, cost, window="full", how="daily", cols=None, drop=()):
        a, b = self.sample[window]
        R = self.baskets(cost, cols, drop)[0 if how == "daily" else 1].loc[a:b]
        rf = rf_daily(R.index)
        n, e = self.activity(a, b)
        rows = []
        for v in R.columns:
            s = summarise(R[v], self.sample["ppy"], rf, hold=(v == "BH"))
            rows.append({"rule": v, "cost_%": cost * 100, "window": window, "construction": how, "Sharpe": s["Sharpe_xs"],
                         "CAGR_%": s["CAGR_%"], "CAGR_tax_%": s["CAGR_tax_%"], "maxDD_%": s["maxDD_%"],
                         "orders_per_yr": n.get(v, np.nan), "exposure_%": e.get(v, np.nan)})
        return pd.DataFrame(rows)


@njit(cache=True)
def _boot(E, block, n, seed):
    """Stationary bootstrap of the per-day Sharpe of each column of E (T x K). Returns n x K."""
    np.random.seed(seed)
    T, K = E.shape
    out = np.empty((n, K))
    for b in range(n):
        s1, s2 = np.zeros(K), np.zeros(K)
        i = np.random.randint(0, T)
        for t in range(T):
            if t > 0:
                i = np.random.randint(0, T) if np.random.random() < 1.0 / block else (i + 1) % T
            for k in range(K):
                x = E[i, k]
                s1[k] += x
                s2[k] += x * x
        for k in range(K):
            m = s1[k] / T
            out[b, k] = m / np.sqrt(max(s2[k] / T - m * m, 1e-300))
    return out


def sharpe_xs(e, ppy):
    return e.mean(0) / e.std(0) * np.sqrt(ppy)


def test_gain(R, cand, bench, ppy, block, seed, n=N_BOOT):
    """Paired one-sided test of the annualised Sharpe gain (above T-bills) of `cand` over `bench`."""
    E = R[[cand, bench]].to_numpy() - rf_daily(R.index).to_numpy()[:, None]
    obs = np.subtract(*sharpe_xs(E, ppy))
    d = np.subtract(*(_boot(E, block, n, seed) * np.sqrt(ppy)).T)
    h = len(E) // 2
    return {"candidate": cand, "benchmark": bench, "start": str(R.index[0].date()), "end": str(R.index[-1].date()),
            "Sharpe_cand": float(sharpe_xs(E[:, 0], ppy)), "Sharpe_bench": float(sharpe_xs(E[:, 1], ppy)),
            "gain": float(obs), "p": float(np.mean(d - obs >= obs)), "ci_lo": float(np.quantile(d, 0.025)),
            "ci_hi": float(np.quantile(d, 0.975)), "half1": float(np.subtract(*sharpe_xs(E[:h], ppy))),
            "half2": float(np.subtract(*sharpe_xs(E[h:], ppy))), "mde80": float(2.487 * d.std())}


def reality_check(R, cands, bench, ppy, block, seed, n=N_BOOT):
    """White's reality check: is the best Sharpe gain of the whole set more than luck?"""
    E = R[list(cands) + [bench]].to_numpy() - rf_daily(R.index).to_numpy()[:, None]
    s = sharpe_xs(E, ppy)
    gain = s[:-1] - s[-1]
    B = _boot(E, block, n, seed) * np.sqrt(ppy)
    star = ((B[:, :-1] - B[:, [-1]]) - gain).max(1)
    return {"best": list(cands)[int(gain.argmax())], "best_gain": float(gain.max()), "share_positive": float((gain > 0).mean()),
            "p_rc": float(np.mean(star >= gain.max())), "q95": float(np.quantile(star, 0.95))}


def maxdd(r):
    eq = (1 + r).cumprod()
    return float((eq / eq.cummax() - 1).min() * 100)


def primary(name, book, cand, bench, window, cost, seed):
    """One primary test with every pass condition of the pre-registration."""
    a, b = book.sample[window]
    D, H = (x.loc[a:b] for x in book.baskets(cost, [cand, bench]))
    r = {"test": name, "window": window, **test_gain(D, cand, bench, book.sample["ppy"], book.sample["block"], seed)}
    Eh = H.to_numpy() - rf_daily(H.index).to_numpy()[:, None]
    r["gain_held"] = float(np.subtract(*sharpe_xs(Eh, book.sample["ppy"])))
    r["maxDD_cand"], r["maxDD_bench"] = maxdd(D[cand]), maxdd(D[bench])
    return r


def judge(rows):
    t = pd.DataFrame(rows)
    t["p_holm"] = t.test.map(holm(dict(zip(t.test, t.p))))
    ok = (t.half1 > 0) & (t.half2 > 0) & (t.gain_held > 0) & (t.maxDD_cand >= t.maxDD_bench - 5)
    t["conditions_2_4"] = ok
    t["verdict"] = np.where(ok & (t.p_holm < 0.05), "PASS", np.where(ok & (t.p < 0.10), "LEAD (not a result)", "FAIL"))
    return t


# ------------------------------------------------------------------ flips and trades

def trades_of(s, rule, windows):
    """Up-flips decided inside the member windows: entry at the next base open, exit at the open after the next red.
    One row per closed trade: entry time, gross return, hours held, bars held."""
    g, end = state(s, rule)
    ch = np.flatnonzero(g[1:] != g[:-1]) + 1
    if len(ch) and g[ch[0]] == 0:
        ch = ch[1:]
    up, dn = ch[0::2], ch[1::2]
    up = up[:len(dn)]
    i, j = end[up] + 1, end[dn] + 1
    ok = j < len(s.c)
    up, dn, i, j = up[ok], dn[ok], i[ok], j[ok]
    d = pd.DataFrame({"time": s.time[i], "gross": s.o[j] / s.o[i] - 1, "days": (s.time[j] - s.time[i]) / pd.Timedelta(days=1),
                      "bars": dn - up})
    keep = np.zeros(len(d), bool)
    for a, b in windows:
        keep |= ((d.time >= a) & (d.time < b + pd.Timedelta(days=1))).to_numpy()
    return d[keep]


def false_breakouts(series, members, rules, cost, end=END):
    rows = []
    for r in rules:
        T = []
        for a in sorted({m for v in members.values() for m in v if m in series}):
            win = [(pd.Timestamp(f"{y}-01-01"), min(pd.Timestamp(f"{y}-12-31"), end)) for y, v in members.items() if a in v]
            T.append(trades_of(series[a], r, win))
        t = pd.concat(T, ignore_index=True)
        net = (1 + t.gross) * (1 - cost) ** 2 - 1
        rows.append({"rule": r, "trades": len(t), "reversed_4bars_%": (t.bars <= 4).mean() * 100,
                     "reversed_4days_%": (t.days <= 4).mean() * 100, "losing_%": (net <= 0).mean() * 100,
                     "median_days": t.days.median(), "mean_gross_%": t.gross.mean() * 100, "median_gross_%": t.gross.median() * 100,
                     "geo_gross_%": (np.exp(np.log1p(t.gross).mean()) - 1) * 100, "geo_net_%": (np.exp(np.log1p(net).mean()) - 1) * 100,
                     "gross_over_cost": np.log1p(t.gross).mean() / (-2 * np.log(1 - cost))})
    return pd.DataFrame(rows)


def break_even(book, cols, bench, window="full"):
    """Cost per side (%) at which a rule's CAGR equals the benchmark's, both paying it (searched up to 2%)."""
    a, b = book.sample[window]
    costs = np.array([0, 5, 10, 15, 20, 30, 40, 50, 60, 80, 95, 120, 150, 200]) / 1e4
    f = []
    for c in costs:
        R = book.baskets(float(c), cols + [bench])[0].loc[a:b]
        f.append(np.log1p(R).sum() * book.sample["ppy"] / len(R))
        book._c.clear()
    F = pd.DataFrame(f, index=costs * 100)
    d = F[cols].sub(F[bench], axis=0)
    rows = []
    for v in cols:
        x = d[v]
        sg = np.sign(x.to_numpy())
        k = np.flatnonzero(sg[1:] != sg[:-1])
        if len(k):
            i = k[0]
            be = x.index[i] + (x.index[i + 1] - x.index[i]) * x.iloc[i] / (x.iloc[i] - x.iloc[i + 1])
            note = "ahead below it" if x.iloc[0] > 0 else "ahead above it"
        else:
            be, note = np.nan, "always ahead" if x.iloc[0] > 0 else "never ahead"
        rows.append({"rule": v, "break_even_%": be, "note": note, "CAGR_gap_at_0": (np.exp(F[v].iloc[0]) - np.exp(F[bench].iloc[0])) * 100})
    return pd.DataFrame(rows)


# ------------------------------------------------------------------ pre-registered checks

def slow_trigger(df_day, df_hour, m):
    """Plain-Python reference of the hourly-trigger rule, written from the pre-registration text."""
    from analysis_2026.moneyline_ref import atr
    h, l, c = (df_day[k].to_numpy(float) for k in ("high", "low", "close"))
    a = atr(h, l, c, 10, "rma")
    mid = (h + l) / 2
    pos = {d: i for i, d in enumerate(df_day.index)}
    green, line, count, out = None, None, 0, []
    hours = list(zip(df_hour.index, df_hour.close.to_numpy(float)))
    for k, (t, x) in enumerate(hours):
        d = pos[t.normalize()]
        if green is not None:
            if (x < line) if green else (x > line):
                count += 1
            else:
                count = 0
            if count == m:
                green, count = not green, 0
                line = mid[d - 1] - 2 * a[d - 1] if green else mid[d - 1] + 2 * a[d - 1]
        if k + 1 == len(hours) or hours[k + 1][0].normalize() != t.normalize():
            if not np.isnan(a[d]):
                if green is None:
                    green, count = c[d] >= mid[d], 0
                    line = mid[d] - 2 * a[d] if green else mid[d] + 2 * a[d]
                else:
                    line = max(line, mid[d] - 2 * a[d]) if green else min(line, mid[d] + 2 * a[d])
        out.append(bool(green))
    return np.array(out)


def to_daily(d):
    g = d.groupby(d.index.normalize())
    return pd.DataFrame({"open": g.open.first(), "high": g.high.max(), "low": g.low.min(), "close": g.close.last()})


def checks(say=print):
    from agentic.backtest import weights_returns
    from agentic.indicator import moneyline_confirmed
    rng = np.random.default_rng(7)
    # 1. indicator
    raw = load_crypto(coins=["BTC", "SOL", "LUNA"])
    for name, d in raw.items():
        s = Series(d, 24)
        for hours, n in ((24, 1), (24, 5), (4, 6), (12, 2), (1, 24)):
            h, l, c, end, _ = s.bars(hours)
            x = slice(0, 6000)
            ref = moneyline_confirmed(pd.DataFrame({"high": h[x], "low": l[x], "close": c[x]}), n, n).green.to_numpy()
            assert (ml_state(h[x], l[x], c[x], n, 10, 2.0).astype(bool) == ref).all(), f"indicator differs: {name} {hours}h N{n}"
    say("PASS 1  fast indicator equals moneyline_confirmed (BTC, SOL, LUNA; 1h, 4h, 12h, 1d)")
    # 2. engine on gapless data
    idx = pd.date_range("2021-01-01", periods=24 * 500, freq="h")
    c = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, len(idx))))
    o = c * np.exp(rng.normal(0, 0.002, len(idx)))
    syn = pd.DataFrame({"open": o, "close": c}, index=idx)
    syn["high"], syn["low"] = syn[["open", "close"]].max(axis=1) * 1.002, syn[["open", "close"]].min(axis=1) * 0.998
    s, dd = Series(syn, 24), to_daily(syn)
    for n in (1, 5):
        p = asset_days(s, [f"1d/N{n}"])
        w = moneyline_confirmed(dd, n, n).green.astype(float)
        r, k = weights_returns(dd, w, 0.0015)
        mine = p["G"][:, 0] * (1 - 0.0015) ** p["n"][:, 0] - 1
        # day 1 is skipped: weights_returns sets it to 0, here it earns 23 hours of T-bill interest (0.0001%)
        assert np.abs(mine - r.to_numpy())[1:].max() < 1e-9 and p["n"][:, 0].sum() == k, "engine differs from weights_returns"
    say("PASS 2  hourly engine with a daily signal equals agentic.backtest.weights_returns")
    # 3. trigger rule against a slow reference
    d = raw["SOL"].iloc[:24 * 400]
    s, dd = Series(d, 24), to_daily(d)
    for m in (1, 4, 24):
        h, l, cc, _, of = s.bars(24)
        assert (trig_state(h, l, cc, of, s.c, m, 10, 2.0).astype(bool) == slow_trigger(dd, d, m)).all(), f"trigger M={m}"
    say("PASS 3  hourly-trigger rule equals a slow reference (SOL, 400 days, M = 1, 4, 24)")
    # 4. reproduce the committed daily crypto baskets
    data = load_crypto()
    mem = members_top20()
    panel = {a: asset_days(Series(d, 24), DAILY) for a, d in data.items()}
    book = Book(panel, mem, DAILY, {LIVE: COMBOS[LIVE]}, C_SAMPLE, end=pd.Timestamp("2026-09-30"))
    ref = pd.read_csv(ROOT / "analysis_2026" / "results_split_delay" / "metrics.csv")
    names = {"1d/N1": "immediate", "1d/N5": "confirm5", LIVE: "split(5,5)", "BH": "BH"}
    worst = 0.0
    for cost, bk in ((COST, "P3"), (COST_HI, "P3_095")):
        for how in ("daily", "held"):
            t = book.table(cost, "full", how).set_index("rule")
            q = ref[(ref.book == bk) & (ref.construction == how) & (ref.window == "full")].set_index("variant")
            for v, r in names.items():
                ds, dc = t.loc[v, "Sharpe"] - q.loc[r, "Sharpe"], t.loc[v, "CAGR_%"] - q.loc[r, "CAGR_%"]
                worst = max(worst, abs(ds))
                say(f"        {bk:7}{how:6}{r:11} Sharpe {t.loc[v, 'Sharpe']:.3f} vs {q.loc[r, 'Sharpe']:.3f}   CAGR {t.loc[v, 'CAGR_%']:.2f} vs {q.loc[r, 'CAGR_%']:.2f}")
                assert abs(ds) < 0.03, f"daily basket not reproduced: {bk} {how} {r} dSharpe {ds:+.3f} dCAGR {dc:+.2f}"
    say(f"PASS 4  daily baskets of the split-delay study reproduced (largest Sharpe difference {worst:.4f})")
    # 5. no look-ahead: cutting the data leaves every earlier position unchanged
    d = data["ETH"]
    s = Series(d, 24)
    rules = ["1h/N1", "1h/N24", "4h/N6", "12h/N2", "1d/N1", "1d@7/N1", "1w/N1", "trig/M4", "m4h/N6", "and(1d/N1,4h/N1)", "or(1d/N1,1h/N24)"]
    full = {r: position(s, r) for r in rules}
    for cut in rng.integers(5000, len(d) - 10, 12):
        sc = Series(d.iloc[:cut], 24)
        for r in rules:
            assert (position(sc, r) == full[r][:cut]).all(), f"look-ahead in {r} at {cut}"
    say("PASS 5  no look-ahead: 12 random cuts change no earlier position in any rule family")


# ------------------------------------------------------------------ crypto run

def session_open(times):
    """True for base bars that start inside a New York session (10:00-15:59; the 09:30 half hour is skipped)."""
    from analysis_2026.costs import nyse_trading_days
    ny = times.tz_localize("UTC").tz_convert("America/New_York")
    days = nyse_trading_days(times[0] - pd.Timedelta(days=5), times[-1] + pd.Timedelta(days=5))
    return (ny.hour >= 10) & (ny.hour < 16) & ny.tz_localize(None).normalize().isin(days)


@njit(cache=True)
def gate_hours(want, is_open):
    held = np.zeros(len(want), np.uint8)
    for t in range(1, len(want)):
        held[t] = want[t] if is_open[t] else held[t - 1]
    return held


ROBUST_RULES = list(dict.fromkeys(INTRADAY + DAILY + PH_DAY + ["trig/M4"]))
ETF_RULES = ["1d/N1", "1d/N5", "12h/N1", "12h/N2", "4h/N1", "4h/N6", "1h/N1", "1h/N24", "trig/M1", "trig/M4", "and(1d/N1,4h/N6)",
             "and(1d/N1,12h/N1)"] + PH_DAY + PH_DAY5 + PH_12
ETF_COMBOS = {LIVE: COMBOS[LIVE], "stagger24": COMBOS["stagger24"]}
ADDENDUM = {"A1": "12h/N1", "A2": "1d@13/N1", "A3": "trig/M1", "A4": "and(1d/N1,4h/N6)"}
G = {}                                        # data shared with the forked section workers


def _is_best():
    """U1's selection: the best of the 41 intraday rules by in-sample Sharpe; ties to the longer bar, then the smaller N."""
    sh = is_sharpe(G["book"], COST, INTRADAY)
    return sorted(INTRADAY, key=lambda r: (-sh[r], -int(r.split("h")[0]), int(r.split("/N")[1])))[0]


def is_sharpe(book, cost, rules):
    a, b = book.sample["is"]
    R = book.baskets(cost, rules)[0].loc[a:b]
    return dict(zip(rules, sharpe_xs(R.to_numpy() - rf_daily(R.index).to_numpy()[:, None], book.sample["ppy"])))


def sec_checked():
    """Addendum B1: distance and volume checks on short crypto bars."""
    book = G["book"]
    sh = is_sharpe(book, COST, CHECKED)
    best = max(CHECKED, key=lambda r: sh[r])
    r = primary("B1", book, best, BENCH, "oos", COST, 401)
    a, b = C_SAMPLE["full"]
    rc = reality_check(book.baskets(COST)[0].loc[a:b], CHECKED, BENCH, 365, 180, 402)
    pd.DataFrame([{**r, **{f"rc_{k}": v for k, v in rc.items()}}]).to_csv(OUT / "addendum_b1.csv", index=False)


def sec_rules():
    """Every rule at both costs, the crypto primaries, the reality checks and the timing-luck table."""
    book, best = G["book"], G["best"]
    T = pd.concat([book.table(c, w, h) for c in (COST, COST_HI) for w in ("full", "is", "oos") for h in ("daily", "held")])
    T.insert(0, "sample", "C")
    T.to_csv(OUT / "crypto_rules.csv", index=False)
    prim = [primary("U1", book, best, BENCH, "oos", COST, 1), primary("U2", book, "4h/N6", BENCH, "full", COST, 2),
            primary("U3", book, "1h/N24", BENCH, "full", COST, 3), primary("H1", book, "trig/M4", BENCH, "full", COST, 6),
            primary("H2", book, "stagger24", BENCH, "full", COST, 7), primary("H3", book, "blend3", BENCH, "full", COST, 8)]
    for r in prim:
        x = T[(T.window == r["window"]) & (T.construction == "daily")].set_index(["cost_%", "rule"])
        r["tax_gain_0.15"] = x.loc[(COST * 100, r["candidate"]), "CAGR_tax_%"] - x.loc[(COST * 100, BENCH), "CAGR_tax_%"]
        r["tax_gain_0.95"] = x.loc[(COST_HI * 100, r["candidate"]), "CAGR_tax_%"] - x.loc[(COST_HI * 100, BENCH), "CAGR_tax_%"]
    pd.DataFrame(prim).to_csv(OUT / "primary_crypto.csv", index=False)
    ph = T[T.rule.str.contains("@")].copy()
    ph["bar"], ph["phase"] = ph.rule.str.split("@").str[0], ph.rule.str.extract(r"@(\d+)/")[0].astype(int)
    ph["N"] = ph.rule.str.split("/N").str[1].astype(int)
    ph.to_csv(OUT / "timing_luck_crypto.csv", index=False)


def sec_tests():
    """Reality checks over the sets, and pairwise tests against the live split mode and the daily benchmark."""
    book, best = G["book"], G["best"]
    rc = []
    for w, sd in (("full", 21), ("is", 22), ("oos", 23)):
        a, b = C_SAMPLE[w]
        for c in (COST, COST_HI):
            R = book.baskets(c)[0].loc[a:b]
            rc.append({"sample": "C", "window": w, "cost_%": c * 100, "set": "41 intraday", "bench": BENCH,
                       **reality_check(R, INTRADAY, BENCH, 365, 180, sd)})
            rc.append({"sample": "C", "window": w, "cost_%": c * 100, "set": "trigger, matched, logic, blends", "bench": BENCH,
                       **reality_check(R, TRIG + MATCHED + LOGIC + list(COMBOS), BENCH, 365, 180, sd + 10)})
    pd.DataFrame(rc).to_csv(OUT / "reality_check_crypto.csv", index=False)
    sec, k = [], 100
    for cand in [best, "4h/N6", "1h/N24", "trig/M4", "stagger24", "blend3", "half(1d,4h/N6)", "half(1d,12h/N1)", "half(1d,trig/M4)"]:
        for c in (COST, COST_HI):
            R = book.baskets(c)[0].loc["2019-01-01":]
            for bench in (LIVE, BENCH):
                k += 1
                sec.append({"cost_%": c * 100, **test_gain(R, cand, bench, 365, 180, k)})
    pd.DataFrame(sec).to_csv(OUT / "secondary_tests_crypto.csv", index=False)


def sec_breakouts():
    fb = pd.concat([false_breakouts(G["ser"], G["mem"], INTRADAY + DAILY + LONG, c).assign(**{"cost_%": c * 100}) for c in (COST, COST_HI)])
    fb.to_csv(OUT / "false_breakouts_crypto.csv", index=False)


def sec_break_even():
    b = Book(G["panel"], G["mem"], BASE, COMBOS, C_SAMPLE)
    break_even(b, INTRADAY + TRIG + MATCHED + LOGIC + list(COMBOS), BENCH).to_csv(OUT / "break_even_crypto.csv", index=False)


def sec_coins():
    """The 21 surviving coins one by one, and 15- and 30-minute bars for BTC, ETH and SOL."""
    from analysis_2026.flip_delay import LARGE20
    book, panel = G["book"], G["panel"]
    keep = INTRADAY + DAILY + LONG + TRIG + MATCHED + LOGIC + list(COMBOS) + ["BH"]
    rows = []
    for a in LARGE20 + ["ZEC"]:
        p = panel[a]
        st = max(pd.Timestamp("2018-01-01"), p["dates"][min(120, len(p["dates"]) - 1)])
        i0 = p["dates"].searchsorted(st)
        rf = rf_daily(p["dates"][i0:])
        for c in (COST, COST_HI):
            M = book.asset_returns(a, c, keep)[i0:]
            for j, v in enumerate(keep):
                s = summarise(pd.Series(M[:, j], index=p["dates"][i0:]), 365, rf, hold=(v == "BH"))
                rows.append({"asset": a, "cost_%": c * 100, "rule": v, "Sharpe": s["Sharpe_xs"], "CAGR_%": s["CAGR_%"],
                             "CAGR_tax_%": s["CAGR_tax_%"], "maxDD_%": s["maxDD_%"]})
    pd.DataFrame(rows).to_csv(OUT / "per_coin.csv", index=False)


def sec_short():
    d15 = load_crypto("crypto_15m")
    if not d15:
        return
    rr = ["15m/N1", "15m/N4", "15m/N16", "15m/N48", "15m/N96", "30m/N1", "30m/N2", "30m/N8", "30m/N24", "30m/N48", "1h/N1", "1h/N24",
          "4h/N1", "4h/N6", "1d/N1"]
    rows = []
    for a, d in d15.items():
        p = asset_days(Series(d, 96), rr)
        bk = Book({a: p}, {y: [a] for y in range(2019 if a != "SOL" else 2021, 2027)}, rr, {}, C_SAMPLE)
        for c in (0.0, COST, COST_HI):
            rows.append(bk.table(c, "full").assign(asset=a))
    pd.concat(rows).to_csv(OUT / "short_bars_15m.csv", index=False)


def sec_etf():
    """Execution in New York hours at 0.02% per side: BTC, ETH, SOL (secondary 11) and addendum A on the other coins."""
    ser, mem = G["ser"], G["mem"]
    epan = {}
    for a, s in ser.items():
        op = np.asarray(session_open(s.time))
        epan[a] = asset_days(s, ETF_RULES, posmap=lambda w, op=op: gate_hours(w, op))
    rows = []
    for grp, who in (("BTC", ["BTC"]), ("ETH", ["ETH"]), ("BTC+ETH", ["BTC", "ETH"]), ("SOL", ["SOL"])):
        eb = Book(epan, {y: who for y in range(2021 if "SOL" in who else 2019, 2027)}, ETF_RULES, ETF_COMBOS, C_SAMPLE)
        rows += [eb.table(0.0002, w).assign(asset=grp) for w in ("full", "oos")]
    rest = {y: [m for m in v if m not in ("BTC", "ETH", "SOL")] for y, v in mem.items()}
    for grp, lists in (("top-20 without BTC, ETH, SOL", rest), ("top-20", mem)):
        eb = Book(epan, lists, ETF_RULES, ETF_COMBOS, C_SAMPLE)
        rows += [eb.table(0.0002, w, h).assign(asset=grp) for w in ("full", "is", "oos") for h in ("daily", "held")]
        if grp != "top-20":
            t = judge([primary(k, eb, cand, BENCH, "full", 0.0002, 300 + i) for i, (k, cand) in enumerate(ADDENDUM.items())])
            t.to_csv(OUT / "addendum_a.csv", index=False)
    pd.concat(rows).to_csv(OUT / "etf_route.csv", index=False)


def sec_robust():
    """Secondary 14: the crypto primaries under other fills, blocks, benchmarks, costs and without LUNA."""
    book, best, ser = G["book"], G["best"], G["ser"]
    late = {a: asset_days(s, ROBUST_RULES, delay=1) for a, s in ser.items()}
    lb = Book(late, G["mem"], ROBUST_RULES, {k: COMBOS[k] for k in ("stagger24", "blend3", LIVE)}, C_SAMPLE)
    rob = []
    for name, cand, w in (("U1", best, "oos"), ("U2", "4h/N6", "full"), ("U3", "1h/N24", "full"), ("H1", "trig/M4", "full"),
                          ("H2", "stagger24", "full"), ("H3", "blend3", "full")):
        a, b = C_SAMPLE[w]
        R = book.baskets(COST)[0].loc[a:b]
        for tag, RR, bench, block in (("as registered", R, BENCH, 180), ("block 60", R, BENCH, 60), ("block 360", R, BENCH, 360),
                                      ("fills 1h later", lb.baskets(COST)[0].loc[a:b], BENCH, 180),
                                      ("without LUNA", book.baskets(COST, drop=("LUNA",))[0].loc[a:b], BENCH, 180),
                                      ("vs average daily cut", R, "stagger24", 180),
                                      ("held basket", book.baskets(COST)[1].loc[a:b], BENCH, 180),
                                      ("cost 0.95%", book.baskets(COST_HI)[0].loc[a:b], BENCH, 180),
                                      ("cost 0", book.baskets(0.0)[0].loc[a:b], BENCH, 180)):
            if cand == bench:
                continue
            for sd in (201, 202) if tag == "as registered" else (201,):
                rob.append({"test": name, "variation": tag, "seed": sd, **test_gain(RR, cand, bench, 365, block, sd)})
    pd.DataFrame(rob).to_csv(OUT / "robustness_crypto.csv", index=False)


def _section(name):
    t0 = time.time()
    globals()[name]()
    return f"  {name} {time.time() - t0:.0f}s"


def crypto(say=print, workers=4):
    from multiprocessing import get_context
    OUT.mkdir(exist_ok=True)
    t0 = time.time()
    G["mem"] = members_top20()
    G["ser"] = {a: Series(d, 24) for a, d in load_crypto().items()}
    G["panel"] = {a: asset_days(s, BASE) for a, s in G["ser"].items()}
    G["book"] = Book(G["panel"], G["mem"], BASE, COMBOS, C_SAMPLE)
    G["best"] = _is_best()
    say(f"crypto: {len(G['ser'])} coins, {len(BASE)} rules, IS-best intraday rule {G['best']}, {time.time() - t0:.0f}s")
    jobs = ["sec_break_even", "sec_robust", "sec_tests", "sec_rules", "sec_breakouts", "sec_etf", "sec_coins", "sec_short", "sec_checked"]
    with get_context("fork").Pool(workers) as pool:
        for m in pool.imap_unordered(_section, jobs):
            say(m)
    say(f"crypto done in {time.time() - t0:.0f}s")


# ------------------------------------------------------------------ stock run

def stocks(say=print):
    OUT.mkdir(exist_ok=True)
    t0 = time.time()
    mem = members_megacap()
    names = sorted({m for v in mem.values() for m in v})
    raw = load_stocks(names + ETF13)
    missing = [m for m in names + ETF13 if m not in raw]
    say(f"stocks: {len(raw)} files, missing {missing}")
    ser = {a: StockSeries(d) for a, d in raw.items()}
    panel = {a: asset_days(s, S_BASE) for a, s in ser.items()}
    prim, rc, tabs, fbs, bes = [], [], [], [], []
    order = {r: (-{"1h": 1, "2h": 2, "half": 4}[r.split("/")[0]], int(r.split("/N")[1])) for r in S_INTRADAY}
    for tag, members in (("M", mem), ("E", {y: ETF13 for y in range(2016, 2027)})):
        bk = Book(panel, members, S_BASE, S_COMBOS, S_SAMPLE)
        T = pd.concat([bk.table(c, w, h) for c in (0.0, S_COST, 0.001) for w in ("full", "is", "oos") for h in ("daily", "held")])
        tabs.append(T.assign(sample=tag))
        q = T[(T["cost_%"] == S_COST * 100) & (T.construction == "daily")].set_index(["window", "rule"])
        best = sorted(S_INTRADAY, key=lambda r: (-q.loc[("is", r), "Sharpe"], *order[r]))[0]
        for nm, cand, w, sd in (("U4", best, "oos", 4), ("U5", "1h/N35", "full", 5)):
            r = primary(nm if tag == "M" else f"E-{nm}", bk, cand, S_BENCH, w, S_COST, sd + (0 if tag == "M" else 40))
            r["tax_gain_0.03"] = q.loc[(w, cand), "CAGR_tax_%"] - q.loc[(w, S_BENCH), "CAGR_tax_%"]
            prim.append(r)
        for w, sd in (("full", 51), ("is", 52), ("oos", 53)):
            a, b = S_SAMPLE[w]
            rc.append({"sample": tag, "window": w, "cost_%": S_COST * 100, "set": "21 intraday", "bench": S_BENCH,
                       **reality_check(bk.baskets(S_COST)[0].loc[a:b], S_INTRADAY, S_BENCH, 252, 250, sd)})
        if tag == "M":
            sh = is_sharpe(bk, S_COST, S_CHECKED)
            r = primary("B2", bk, max(S_CHECKED, key=lambda k: sh[k]), S_BENCH, "oos", S_COST, 403)
            a, b = S_SAMPLE["full"]
            rc2 = reality_check(bk.baskets(S_COST)[0].loc[a:b], S_CHECKED, S_BENCH, 252, 250, 404)
            pd.DataFrame([{**r, **{f"rc_{k}": v for k, v in rc2.items()}}]).to_csv(OUT / "addendum_b2.csv", index=False)
        fbs.append(false_breakouts(ser, members, S_INTRADAY + S_DAILY, S_COST).assign(sample=tag))
        bes.append(break_even(Book(panel, members, S_BASE, S_COMBOS, S_SAMPLE), S_INTRADAY + S_TRIG + list(S_COMBOS), S_BENCH).assign(sample=tag))
        say(f"{tag}: IS-best intraday rule {best}")
    pd.concat(tabs).to_csv(OUT / "stock_rules.csv", index=False)
    pd.DataFrame(prim).to_csv(OUT / "primary_stocks.csv", index=False)
    pd.DataFrame(rc).to_csv(OUT / "reality_check_stocks.csv", index=False)
    pd.concat(fbs).to_csv(OUT / "false_breakouts_stocks.csv", index=False)
    pd.concat(bes).to_csv(OUT / "break_even_stocks.csv", index=False)
    say(f"stocks done in {time.time() - t0:.0f}s")


# ------------------------------------------------------------------ report

def report(say=print):
    rows = [pd.read_csv(p) for p in (OUT / "primary_crypto.csv", OUT / "primary_stocks.csv") if p.exists()]
    P = pd.concat(rows, ignore_index=True)
    main_, etf = P[~P.test.str.startswith("E-")], P[P.test.str.startswith("E-")]
    J = judge(main_.to_dict("records"))
    J = J.sort_values("test", key=lambda s: s.map({k: i for i, k in enumerate(["U1", "U2", "U3", "U4", "U5", "H1", "H2", "H3"])}))
    J.to_csv(OUT / "primary_tests.csv", index=False)
    lines = ["Time-frame study: eight primary tests (Holm across all of them)", ""]
    lines.append(J[["test", "candidate", "benchmark", "window", "Sharpe_cand", "Sharpe_bench", "gain", "ci_lo", "ci_hi", "p", "p_holm", "half1", "half2",
                    "gain_held", "maxDD_cand", "maxDD_bench", "mde80", "verdict"]].to_string(index=False, float_format=lambda x: f"{x:.3f}"))
    if len(etf):
        lines += ["", "Secondary, 13 ETFs:", etf[["test", "candidate", "window", "Sharpe_cand", "Sharpe_bench", "gain", "ci_lo", "ci_hi", "p"]].to_string(
            index=False, float_format=lambda x: f"{x:.3f}")]
    (OUT / "summary.txt").write_text("\n".join(lines) + "\n")
    say("\n".join(lines))


if __name__ == "__main__":
    pd.set_option("display.width", 250)
    pd.set_option("display.max_columns", 50)
    what = sys.argv[1] if len(sys.argv) > 1 else ""
    if what not in ("checks", "crypto", "stocks", "report"):
        sys.exit(__doc__)
    {"checks": checks, "crypto": crypto, "stocks": stocks, "report": report}[what]()
