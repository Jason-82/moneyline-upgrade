"""
The MoneyLine on shorter bars, with more confirmation. Pre-registration (binding, committed before any run):
analysis_2026/TIMEFRAME_PREREG.md. Data: analysis_2026/timeframe_data.py.

    python3 -m analysis_2026.timeframe checks          # the pre-registered gates; exits non-zero if one fails
    python3 -m analysis_2026.timeframe crypto          # C: primaries U1-U3, H1-H3, addenda A and B1, the crypto secondaries
    python3 -m analysis_2026.timeframe stocks          # M and E: primaries U4, U5, addenda B2 and C, the stock secondaries
    python3 -m analysis_2026.timeframe report          # Holm across each family, summary.txt
    python3 -m analysis_2026.timeframe chart           # timeframes.png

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

Start hours: a day of crypto has 24 possible closing hours and 00:00 UTC is one of the luckiest, so every rule is also run
with its bars cut at every hour and compared by its average (at_cut, basket_sums, start_hours_*.csv).
"""
from __future__ import annotations

import os
import re
import sys
import time
from pathlib import Path
from statistics import NormalDist

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")                    # the study starts its own worker processes

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from numba import njit  # noqa: E402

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
# addendum D: a stand-in for the new Money Line (matched to its flip dates only) and the settings that match about as well
STANDIN = "N5p50f5.0"
WIDE = [STANDIN, "N5p30f5.5", "N5p50f4.5", "N5p50f5.5", "N5p100f5.5"]
WIDE_RULES = [f"{b}/{w}" for w in WIDE for b in ("1h", "2h", "4h", "6h", "8h", "12h", "1d")]
# after the audit: the 4h stand-in on daily bars and the daily stand-in on 4h bars, same length, width and wait in days
SAME_SPEED = {"1d/N1p8f2.04": f"4h/{STANDIN}", "4h/N30p300f12.25": f"1d/{STANDIN}"}
WIDE_RULES += list(SAME_SPEED)
S_WIDE = [f"{b}/{w}" for w in WIDE for b in ("1h", "2h", "half", "1d")]
BASE = INTRADAY + DAILY + LONG + TRIG + MATCHED + PH_DAY + PH_DAY5 + PH_12 + PH_4 + LOGIC + CHECKED + WIDE_RULES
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
S_AGREE, S_CONTROL = "and(1d/N5,half/N2)", "and(1d/N5,1d/N1)"                  # addendum C and its daily-only control
S_LOGIC = [S_AGREE, S_CONTROL, "and(1d/N5,1h/N7)", "and(1d/N1,half/N2)", "and(1d/N1,1h/N7)"]
MARKS = range(7)                                                               # the hourly marks at which a stock "day" can end


def at_mark(rule, k):
    """A stock rule with its daily bars ending k hours into the next session instead of at the close; short bars stay."""
    return re.sub(r"\b(1d|trig)/", rf"\1@{k}/", rule) if k else rule


S_MARKED = S_DAILY + S_TRIG + S_LOGIC + [r for r in S_WIDE if r.startswith("1d")]                # rules with a daily leg
S_BASE = S_INTRADAY + S_DAILY + S_TRIG + S_CHECKED + S_LOGIC + S_WIDE + [at_mark(r, k) for r in S_MARKED for k in MARKS if k]
S_COMBOS = {"split(1d)": {"1d/N1": 0.5, "1d/N5": 0.5}, "half(1d5,1h/N35)": {"1d/N5": 0.5, "1h/N35": 0.5}}
S_BENCH = "1d/N5"
S_COST = 0.0003
S_SAMPLE = {"ppy": 252, "block": 250, "full": ("2016-01-01", "2026-11-30"), "is": ("2016-01-01", "2020-12-31"),
            "oos": ("2021-01-01", "2026-11-30")}
ETF13 = ["SPY", "QQQ", "IWM", "EFA", "EEM", "TLT", "IEF", "TIP", "LQD", "HYG", "GLD", "SLV", "VNQ"]
N_BOOT = 5000
BLOCKS = {365: (180, 60, 20), 252: (250, 60, 20)}                              # mean block: registered, then shorter ones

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


def shift(x, k=1):
    """The same position, k base bars later."""
    return np.r_[np.zeros(k, np.uint8), x[:len(x) - k]] if k else x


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

    def __init__(self, df, steps_per_day, fill="open"):
        self.spd = steps_per_day
        self.o, self.h, self.l, self.c = (df[k].to_numpy(float) for k in ("open", "high", "low", "close"))
        self.v = df["volume"].to_numpy(float) if "volume" in df else np.ones(len(df))
        if fill == "average":                       # orders fill at the bar's volume-weighted price, not at its first trade
            q = df["quote_volume"].to_numpy(float)
            self.o = np.where(self.v > 0, np.clip(q / np.where(self.v > 0, self.v, 1.0), self.l, self.h), self.o)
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
        from analysis_2026.costs import nyse_early_closes
        ny = df.index.tz_localize("UTC").tz_convert("America/New_York")
        slot = ((ny.hour * 60 + ny.minute - 570) // 60).to_numpy()
        days = ny.tz_localize(None).normalize()
        # on days that close at 13:00 the feed has a few later prints (addendum C): drop them
        ok = (slot >= 0) & (slot <= 6) & ~(days.isin(nyse_early_closes(days.unique())) & (slot > 3))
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
            b = (self.day * 7 + self.slot - phase) // 7 if steps == 7 else self.day * 10 + self.slot // steps
            st = np.flatnonzero(np.r_[True, b[1:] != b[:-1]])
            end = np.r_[st[1:] - 1, len(b) - 1]
            of = np.repeat(np.arange(len(st)), np.diff(np.r_[st, len(b)]))
            self._bars[k] = (np.maximum.reduceat(self.h, st), np.minimum.reduceat(self.l, st), self.c[end], end, of)
        return self._bars[k]


def steps_of(name, spd):
    """Bar name -> (base steps, phase in base steps). '1d@5' is a daily bar cut at 05:00 UTC."""
    bar, _, ph = name.partition("@")
    unit = spd // 24 if spd >= 24 else 0
    if spd == 7:                                                    # stocks: '1d@2' ends at the session's second hourly mark
        return {"1h": 1, "2h": 2, "half": 4, "1d": 7}[bar], int(ph or 0)
    if bar.endswith("m"):
        return int(bar[:-1]) * spd // 1440, 0
    if bar == "1w":
        return 7 * spd, 4 * spd                                   # Monday: 1970-01-05
    k = int(bar[:-1]) * (spd if bar.endswith("d") else unit)
    return k, int(ph or 0) * unit


def state(s, rule):
    """Bar colours of a plain rule 'bar/Nn', one with its own ATR length and factor ('4h/N5p50f5') or a matched one
    'mbar/Nn' -> (colours, last base index of each bar)."""
    if "/C" in rule:                                                # "4h/Cd1v1.5": distance and volume checks, N=1
        bar, chk = rule.split("/C")
        h, l, c, end, of = s.bars(*steps_of(bar, s.spd))
        d = re.search(r"d([\d.]+)", chk)
        v = re.search(r"v([\d.]+)", chk)
        vr = vol_ratio(np.bincount(of, weights=s.v, minlength=len(end)))
        return ml_state_checked(h, l, c, vr, 1, float(d.group(1)) if d else 0.0, float(v.group(1)) if v else 0.0, 10, 2.0), end
    bar, n = rule.split("/N")
    period, factor = 10, 2.0
    if "p" in n:                                                    # addendum D: a wider line
        n, period, factor = re.fullmatch(r"(\d+)p(\d+)f([\d.]+)", n).groups()
        period, factor = int(period), float(factor)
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
    elif rule.startswith("trig"):
        ph, m = re.fullmatch(r"trig(?:@(\d+))?/M(\d+)", rule).groups()
        h, l, c, _, of = s.bars(s.spd, int(ph or 0) * max(s.spd // 24, 1))
        out = shift(trig_state(h, l, c, of, s.c, int(m), 10, 2.0))
    else:
        g, end = state(s, rule)
        out = hold_bars(g, end, len(s.c))
    if cache is not None:
        cache[rule] = out
    return out


def at_cut(rule, p):
    """The same rule with its bars starting p hours later; every leg moves. '4h/N6' at p = 5 is '4h@1/N6'."""
    if rule.startswith(("and(", "or(", "all(")):
        op, inner = rule.split("(", 1)
        return f"{op}({','.join(at_cut(x, p) for x in inner[:-1].split(','))})"
    bar, n = rule.split("/", 1)
    size = bar.lstrip("m")
    q = p % (24 if bar == "trig" else int(size[:-1]) * {"h": 1, "d": 24}[size[-1]])
    return f"{bar}@{q}/{n}" if q else rule


def orders_per_day(W, legs, day, D, last_exit=False):
    """Orders a day of a blend: the base bars at which its combined weight changes. Legs that switch together are one."""
    w = sum(x * W[r] for r, x in legs.items())
    k = np.bincount(day[1:][np.abs(np.diff(w)) > 1e-9], minlength=D)
    k[-1] += last_exit and w[-1] > 1e-9
    return k


def asset_days(s, rules, delay=0, posmap=None, combos=None, last_exit=False, cache=None):
    """{'dates', 'G' (days x rules, growth before costs), 'n' (switches), 'e' (share of the day held), 'BH', 'k' (orders a
    day of each blend)}. last_exit: the data end because the coin stopped trading, so an open position is sold there."""
    D = len(s.dates)
    G, N, E = np.ones((D, len(rules))), np.zeros((D, len(rules)), np.int16), np.zeros((D, len(rules)), np.float32)
    per = np.bincount(s.day, minlength=D)
    cache, W = {} if cache is None else cache, {}
    for j, r in enumerate(rules):
        w = position(s, r, cache)
        if posmap is not None:
            w = posmap(w)
        w = shift(w, delay)
        g, n, e = day_growth(s.o, s.c, s.tb, w, s.day, D)
        n[-1] += last_exit and w[-1]
        G[:, j], N[:, j], E[:, j] = g, n, e / per
        if combos:
            W[r] = w
    return {"dates": s.dates, "G": G, "n": N, "e": E, "BH": s.bh(),
            "k": {c: orders_per_day(W, legs, s.day, D, last_exit) for c, legs in (combos or {}).items()}}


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
    """Baskets over yearly member lists. cols: the rules, then the combinations, then BH. A member counts from its first bar
    of the year to its last, however few (min_days=21 is only for reproducing the split-delay study, which skipped FTM 2025)."""

    def __init__(self, panel, members, rules, combos, sample, end=END, min_days=1):
        self.panel, self.rules, self.combos, self.sample, self.end = panel, list(rules), combos, sample, end
        self.min_days = min_days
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
                if i1 - i0 >= self.min_days:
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
        """Per member-year inside [a, b], every column: orders, full-position switches (what costs are charged on), exposure (%).
        The first two differ only for blends: a 24-part blend places 24 small orders to switch once."""
        a, b = pd.Timestamp(a), pd.Timestamp(b)
        n, e, days = np.zeros(len(self.rules)), np.zeros(len(self.rules)), 0
        k = {c: 0 for c in self.combos}
        for y, mem in self.members.items():
            lo, hi = max(a, pd.Timestamp(f"{y}-01-01")), min(b, pd.Timestamp(f"{y}-12-31"), self.end)
            for m in mem:
                ix = self.panel[m]["dates"]
                i0, i1 = ix.searchsorted(lo), ix.searchsorted(hi, side="right")
                if i1 - i0 >= self.min_days:
                    n += self.panel[m]["n"][i0:i1].sum(0)
                    e += self.panel[m]["e"][i0:i1].sum(0)
                    days += i1 - i0
                    for c in k:
                        k[c] += self.panel[m]["k"][c][i0:i1].sum() if c in self.panel[m]["k"] else np.nan
        yrs = days / self.sample["ppy"]
        n, e = pd.Series(n / yrs, index=self.rules), pd.Series(e / days * 100, index=self.rules)
        o = n.copy()
        for c, legs in self.combos.items():
            n[c], e[c] = sum(w * n[r] for r, w in legs.items()), sum(w * e[r] for r, w in legs.items())
            o[c] = k[c] / yrs
        return o, n, e

    def table(self, cost, window="full", how="daily", cols=None, drop=()):
        a, b = self.sample[window]
        R = self.baskets(cost, cols, drop)[0 if how == "daily" else 1].loc[a:b]
        rf = rf_daily(R.index)
        o, n, e = self.activity(a, b)
        rows = []
        for v in R.columns:
            s = summarise(R[v], self.sample["ppy"], rf, hold=(v == "BH"))
            rows.append({"rule": v, "cost_%": cost * 100, "window": window, "construction": how, "Sharpe": s["Sharpe_xs"],
                         "CAGR_%": s["CAGR_%"], "CAGR_tax_%": s["CAGR_tax_%"], "maxDD_%": s["maxDD_%"],
                         "orders_per_yr": o.get(v, np.nan), "switches_per_yr": n.get(v, np.nan), "exposure_%": e.get(v, np.nan)})
        return pd.DataFrame(rows)


@njit(cache=True)
def _draws(T, block, n, seed):
    """Stationary bootstrap: how often each of T days is used in each of n resamples."""
    np.random.seed(seed)
    W = np.zeros((n, T), np.uint16)
    for b in range(n):
        i = np.random.randint(0, T)
        for t in range(T):
            if t > 0:
                i = np.random.randint(0, T) if np.random.random() < 1.0 / block else (i + 1) % T
            W[b, i] += 1
    return W


def _boot(E, block, n, seed):
    """Per-day Sharpe of each column of E (T x K) in n resamples of the days. Returns n x K."""
    W, E2, out = _draws(len(E), block, n, seed), E * E, np.empty((n, E.shape[1]))
    for a in range(0, n, 500):
        w = W[a:a + 500].astype(float) / len(E)
        m = w @ E
        out[a:a + 500] = m / np.sqrt(np.maximum(w @ E2 - m * m, 1e-300))
    return out


def sharpe_xs(e, ppy):
    return e.mean(0) / e.std(0) * np.sqrt(ppy)


def test_gain(R, cand, bench, ppy, block, seed, n=N_BOOT):
    """Paired one-sided test of the annualised Sharpe gain (above T-bills) of `cand` over `bench`. sd: of the gain over the
    resamples."""
    E = R[[cand, bench]].to_numpy() - rf_daily(R.index).to_numpy()[:, None]
    obs = np.subtract(*sharpe_xs(E, ppy))
    d = np.subtract(*(_boot(E, block, n, seed) * np.sqrt(ppy)).T)
    h = len(E) // 2
    return {"candidate": cand, "benchmark": bench, "start": str(R.index[0].date()), "end": str(R.index[-1].date()),
            "Sharpe_cand": float(sharpe_xs(E[:, 0], ppy)), "Sharpe_bench": float(sharpe_xs(E[:, 1], ppy)),
            "gain": float(obs), "p": float(np.mean(d - obs >= obs)), "ci_lo": float(np.quantile(d, 0.025)),
            "ci_hi": float(np.quantile(d, 0.975)), "half1": float(np.subtract(*sharpe_xs(E[:h], ppy))),
            "half2": float(np.subtract(*sharpe_xs(E[h:], ppy))), "sd": float(d.std())}


def reality_check(R, cands, bench, ppy, block, seed, n=N_BOOT):
    """Is the best Sharpe gain of the whole set more than luck? p_rc: White's reality check (raw gains, so the noisiest rules
    dominate). p_spa: the same with every gain divided by its own standard deviation."""
    E = R[list(cands) + [bench]].to_numpy() - rf_daily(R.index).to_numpy()[:, None]
    s = sharpe_xs(E, ppy)
    gain = s[:-1] - s[-1]
    B = _boot(E, block, n, seed) * np.sqrt(ppy)
    d = (B[:, :-1] - B[:, [-1]]) - gain
    star, sd = d.max(1), d.std(0)
    return {"best": list(cands)[int(gain.argmax())], "best_gain": float(gain.max()), "share_positive": float((gain > 0).mean()),
            "p_rc": float(np.mean(star >= gain.max())), "q95": float(np.quantile(star, 0.95)),
            "best_t": list(cands)[int((gain / sd).argmax())], "p_spa": float(np.mean((d / sd).max(1) >= (gain / sd).max()))}


def maxdd(r):
    eq = (1 + r).cumprod()
    return float((eq / eq.cummax() - 1).min() * 100)


def primary(name, book, cand, bench, window, cost, seed):
    """One primary test with every pass condition of the pre-registration, and the same test with shorter blocks."""
    a, b = book.sample[window]
    ppy = book.sample["ppy"]
    D, H = (x.loc[a:b] for x in book.baskets(cost, [cand, bench]))
    r = {"test": name, "window": window, **test_gain(D, cand, bench, ppy, book.sample["block"], seed)}
    for bl in BLOCKS[ppy][1:]:
        t = test_gain(D, cand, bench, ppy, bl, seed)
        r[f"p_{bl}"], r[f"ci_lo_{bl}"], r[f"ci_hi_{bl}"] = t["p"], t["ci_lo"], t["ci_hi"]
    r["sd_20"] = t["sd"]
    Eh = H.to_numpy() - rf_daily(H.index).to_numpy()[:, None]
    r["gain_held"] = float(np.subtract(*sharpe_xs(Eh, ppy)))
    r["maxDD_cand"], r["maxDD_bench"] = maxdd(D[cand]), maxdd(D[bench])
    return r


STRICT = ("U4", "U5", "B2", "C1", "C2", "D1", "D2", "D3")     # addenda C and D: must also hold with mean blocks of 60 and 20


def holm_of(names, p, family):
    """Holm's step-down with the registered family size, also while some of its tests have not been run."""
    q = holm({**dict(zip(names, p)), **{f"missing{i}": 1.0 for i in range(family - len(names))}})
    return [q[k] for k in names]


def judge(rows, family=None):
    """Verdicts of one registered family. A `control` column, where given, must be beaten too (addendum C)."""
    t = pd.DataFrame(rows).reset_index(drop=True)
    m = family or len(t)
    cols = ["p"] + [c for c in ("p_60", "p_20") if c in t]
    for c in cols:
        t[c.replace("p", "p_holm", 1)] = holm_of(t.test, t[c], m)
    if "sd_20" in t:                                # the true gain that the family's first Holm step finds in 80% of cases
        t["found80_first_holm"] = (NormalDist().inv_cdf(1 - 0.05 / m) + NormalDist().inv_cdf(0.8)) * t.sd_20
    ok = (t.half1 > 0) & (t.half2 > 0) & (t.gain_held > 0) & (t.maxDD_cand >= t.maxDD_bench - 5)
    t["conditions_2_4"] = ok
    if "Sharpe_control" in t:
        ok &= t.Sharpe_control.isna() | (t.Sharpe_cand > t.Sharpe_control)
    strict = t.test.isin(STRICT)
    pas = (t.p_holm < 0.05) & (~strict | (t[[c.replace("p", "p_holm", 1) for c in cols]].max(axis=1) < 0.05))
    lead = (t.p < 0.10) & (~strict | (t[cols].max(axis=1) < 0.10))
    t["verdict"] = np.where(ok & pas, "PASS", np.where(ok & lead, "LEAD (not a result)", "FAIL"))
    return t


# ------------------------------------------------------------------ many rules at once: averages over start hours

CAL = pd.date_range("2019-01-01", END)
HOURS = range(24)


class Sums:
    """The baskets of Book for many columns at once, as sums over coins: each worker adds its own coins, then the parts are
    merged. Used where a rule is run at all 24 start hours (about a thousand columns)."""

    def __init__(self, members, cols):
        self.members, self.cols = members, list(cols)
        shape = (len(CAL), len(self.cols))
        self.S, self.H, self.N, self.C = np.zeros(shape), np.zeros(shape), np.zeros(len(CAL)), np.zeros(len(CAL))
        self.rf = rf_daily(CAL).to_numpy()

    def add(self, coin, dates, X):
        for y, mem in self.members.items():
            a, b = CAL.searchsorted(pd.Timestamp(f"{y}-01-01")), CAL.searchsorted(pd.Timestamp(f"{y}-12-31"), side="right")
            i0, i1 = dates.searchsorted(CAL[a]), dates.searchsorted(CAL[b - 1], side="right")
            if coin not in mem or i1 <= i0:
                continue
            at = CAL[a:b].get_indexer(dates[i0:i1])
            self.S[a + at] += X[i0:i1]
            self.N[a + at] += 1
            full = np.repeat(self.rf[a:b, None], X.shape[1], axis=1)
            full[at] = X[i0:i1]
            self.H[a:b] += np.cumprod(1.0 + full, axis=0)
            self.C[a:b] += 1

    def merge(self, other):
        for k in ("S", "H", "N", "C"):
            getattr(self, k).__iadd__(getattr(other, k))
        return self

    def returns(self):
        """(daily-rebalanced, held) basket returns, days of CAL x columns; days before the first member are dropped."""
        i = int(np.argmax(self.N > 0))
        assert (self.N[i:] > 0).all(), "a day without any member"
        V = self.H[i:] / self.C[i:, None]
        prev = np.vstack([np.ones(V.shape[1]), V[:-1]])
        prev[CAL[i:].dayofyear == 1] = 1.0
        return (pd.DataFrame(self.S[i:] / self.N[i:, None], index=CAL[i:], columns=self.cols),
                pd.DataFrame(V / prev - 1.0, index=CAL[i:], columns=self.cols))


def hour_columns(rules, blends):
    """{rule: its 24 column names, one per start hour}; the columns of a blend are (name, hour)."""
    out = {r: [at_cut(r, p) for p in HOURS] for r in rules}
    out.update({b: [(b, p) for p in HOURS] for b in blends})
    return out


def many_returns(day, single, blends, cost):
    """Returns at one cost of the single rules of asset_days `day`, then of every blend at every start hour."""
    R = day["G"] * ((1.0 - cost) ** np.arange(day["n"].max() + 1))[day["n"]] - 1.0
    ix = {r: j for j, r in enumerate(single)}
    X = [sum(w * R[:, ix[at_cut(r, p)]] for r, w in COMBOS[b].items()) for b in blends for p in HOURS]
    return np.column_stack([R] + X) if X else R


def by_start_hour(R, cols, bench, sample):
    """One row per rule and window: the 00:00 UTC cut, and the average, lowest and highest over the 24 start hours."""
    rows = []
    for w in ("full", "is", "oos"):
        Q = R.loc[sample[w][0]:sample[w][1]]
        X = Q.to_numpy()
        ix = {c: j for j, c in enumerate(Q.columns)}
        sh = sharpe_xs(X - rf_daily(Q.index).to_numpy()[:, None], 365)
        eq = np.cumprod(1 + X, axis=0)
        dd = (eq / np.maximum.accumulate(eq, axis=0) - 1).min(0) * 100
        cagr = (eq[-1] ** (365 / len(Q)) - 1) * 100
        b = [ix[c] for c in cols[bench]]
        for r, cc in cols.items():
            j = [ix[c] for c in cc]
            x = sh[j]
            rows.append({"window": w, "rule": r, "start_hours": len(set(j)), "Sharpe_00": x[0], "rank_00": int((x > x[0] + 1e-12).sum()) + 1,
                         "Sharpe_mean": x.mean(), "Sharpe_min": x.min(), "Sharpe_max": x.max(), "gain_00": x[0] - sh[b[0]],
                         "gain_mean": x.mean() - sh[b].mean(), "hours_ahead": int((x > sh[b]).sum()), "CAGR_mean": cagr[j].mean(),
                         "CAGR_bench": cagr[b].mean(), "maxDD_mean": dd[j].mean(), "maxDD_bench": dd[b].mean(),
                         "growth_mean": eq[-1, j].mean(), "growth_min": eq[-1, j].min(), "growth_max": eq[-1, j].max()})
    return pd.DataFrame(rows)


def tests_by_start_hour(R, cols, bench, sets, blocks, seed, n=N_BOOT, ppy=365):
    """Gain of each rule's average Sharpe over the 24 start hours above the daily rule's, with the days resampled together.
    p_better / p_worse are one-sided; the _adj versions allow for the rule being picked from its set (largest |t|)."""
    E = R.to_numpy() - rf_daily(R.index).to_numpy()[:, None]
    ix = {c: j for j, c in enumerate(R.columns)}
    mean_of = lambda S, r: S[..., [ix[c] for c in cols[r]]].mean(-1)  # noqa: E731
    h, rows = len(E) // 2, []
    s, s1, s2 = (sharpe_xs(e, ppy) for e in (E, E[:h], E[h:]))
    for bl in blocks:
        B = _boot(E, bl, n, seed) * np.sqrt(ppy)
        base = mean_of(B, bench)
        for name, rules in sets.items():
            g = np.array([mean_of(s, r) - mean_of(s, bench) for r in rules])
            D = np.column_stack([mean_of(B, r) - base for r in rules])
            sd = D.std(0)
            Z = (D - g) / sd
            for k, r in enumerate(rules):
                rows.append({"set": name, "rule": r, "block": bl, "gain": g[k], "ci_lo": np.quantile(D[:, k], 0.025), "ci_hi": np.quantile(D[:, k], 0.975),
                             "p_better": np.mean(D[:, k] - g[k] >= g[k]), "p_better_adj": np.mean(Z.max(1) >= g[k] / sd[k]),
                             "p_worse": np.mean(D[:, k] - g[k] <= g[k]), "p_worse_adj": np.mean(Z.min(1) <= g[k] / sd[k]), "sd": sd[k],
                             "half1": mean_of(s1, r) - mean_of(s1, bench), "half2": mean_of(s2, r) - mean_of(s2, bench)})
    return pd.DataFrame(rows)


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
    ok = (j < len(s.c)) & (s.time[np.minimum(j, len(s.c) - 1)] < END + pd.Timedelta(days=1))        # closed inside the study
    up, dn, i, j = up[ok], dn[ok], i[ok], j[ok]
    d = pd.DataFrame({"time": s.time[i], "gross": s.o[j] / s.o[i] - 1, "days": (s.time[j] - s.time[i]) / pd.Timedelta(days=1),
                      "bars": dn - up})
    keep = np.zeros(len(d), bool)
    for a, b in windows:
        keep |= ((d.time >= a) & (d.time < b + pd.Timedelta(days=1))).to_numpy()
    return d[keep]


def member_trades(a, s, members, rules, end=END):
    """{rule: the trades of one asset in its member years}"""
    win = [(pd.Timestamp(f"{y}-01-01"), min(pd.Timestamp(f"{y}-12-31"), end)) for y, v in members.items() if a in v]
    return {r: trades_of(s, r, win) for r in rules} if win else {}


def false_breakouts(trades, rules, cost):
    """trades: one member_trades dictionary per asset."""
    rows = []
    for r in rules:
        t = pd.concat([x[r] for x in trades if r in x], ignore_index=True)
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
        for bar in ("4h", "1d"):
            h, l, c, _, _ = s.bars(*steps_of(bar, 24))
            ref = moneyline_confirmed(pd.DataFrame({"high": h, "low": l, "close": c}), 5, 5, 50, 5.0).green.to_numpy()
            assert (state(s, f"{bar}/{STANDIN}")[0].astype(bool) == ref).all(), f"wide line differs: {name} {bar}"
    say("PASS 1  fast indicator equals moneyline_confirmed (BTC, SOL, LUNA; 1h, 4h, 12h, 1d; the wide line on 4h and 1d)")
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
    book = Book(panel, mem, DAILY, {LIVE: COMBOS[LIVE]}, C_SAMPLE, end=pd.Timestamp("2026-09-30"), min_days=21)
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
    """True for base bars that start inside a New York session: 10:00-15:59, or to 12:59 on days that close at 13:00 (the
    09:30 half hour is skipped)."""
    from analysis_2026.costs import nyse_early_closes, nyse_trading_days
    ny = times.tz_localize("UTC").tz_convert("America/New_York")
    days = nyse_trading_days(times[0] - pd.Timedelta(days=5), times[-1] + pd.Timedelta(days=5))
    day = ny.tz_localize(None).normalize()
    return (ny.hour >= 10) & (ny.hour < np.where(day.isin(nyse_early_closes(days)), 13, 16)) & day.isin(days)


@njit(cache=True)
def gate_hours(want, is_open):
    held = np.zeros(len(want), np.uint8)
    for t in range(1, len(want)):
        held[t] = want[t] if is_open[t] else held[t - 1]
    return held


ROBUST_RULES = list(dict.fromkeys(INTRADAY + DAILY + PH_DAY + ["trig/M4"]))
ROBUST_COMBOS = {k: COMBOS[k] for k in ("stagger24", "blend3", LIVE)}
LATE = {"fills 1h later": 1, "fills 2h later": 2, "fills 3h later": 3, "fills at the hour's average price": 0}
ETF_RULES = ["1d/N1", "1d/N5", "12h/N1", "12h/N2", "4h/N1", "4h/N6", "1h/N1", "1h/N24", "trig/M1", "trig/M4", "and(1d/N1,4h/N6)",
             "and(1d/N1,12h/N1)"] + PH_DAY + PH_DAY5 + PH_12
ETF_COMBOS = {LIVE: COMBOS[LIVE], "stagger24": COMBOS["stagger24"]}
ADDENDUM = {"A1": "12h/N1", "A2": "1d@13/N1", "A3": "trig/M1", "A4": "and(1d/N1,4h/N6)"}
NY_COST = 0.0002
NOT3 = "top-20 without BTC, ETH, SOL"

# every rule at every start hour. "24/7": any hour, 0.15% (also 0 and 0.95%); "New York": session hours only, 0.02%
CUT_RULES = INTRADAY + DAILY + TRIG + MATCHED + LOGIC + CHECKED
CUT_BLENDS = [b for b in COMBOS if not b.startswith("stagger")]
NY_RULES = ["1d/N1", "1d/N5", "12h/N1", "12h/N2", "4h/N1", "4h/N6", "1h/N1", "1h/N24", "trig/M1", "trig/M4"] + LOGIC
SIZES = (1, 2, 3, 4, 6, 8, 12, 16, 20, 24, 30, 36, 48, 72, 96, 120, 168)                 # hours a bar, N=1
CURVE = {h: list(dict.fromkeys(f"{h}h@{round(k * h / 24)}/N1" if h > 24 else f"{h}h@{k}/N1" for k in range(min(h, 24)))) for h in SIZES}
LATE_HOURS = (0, 1, 2, 3, 6, 12, 24, 48, 72)
CUT_COSTS = (COST, 0.0, COST_HI)
G = {}                                        # data shared with the forked section workers


def _unique(cols):
    return list(dict.fromkeys(c for v in cols.values() for c in v if isinstance(c, str)))


def _coins_job(coins):
    """Everything that is computed coin by coin, for some of the coins."""
    mem = members_top20()
    rest = {y: [m for m in v if m not in ("BTC", "ETH", "SOL")] for y, v in mem.items()}
    few = lambda *who: {y: list(who) for y in range(2021 if "SOL" in who else 2019, 2027)}  # noqa: E731
    single, ny = _unique(hour_columns(CUT_RULES, [])), _unique(hour_columns(NY_RULES, []))
    curve = [r for v in CURVE.values() for r in v]
    late = [at_cut(r, p) for r in ("1d/N1", "1d/N5") for p in HOURS]
    wide = _unique(hour_columns(WIDE_RULES + [BENCH], []))
    cols = single + [(b, p) for b in CUT_BLENDS for p in HOURS]
    ny_cols = ny + [(LIVE, p) for p in HOURS]
    sums = {("24/7", "top-20", c): Sums(mem, cols) for c in CUT_COSTS}
    sums |= {("New York", k, NY_COST): Sums(v, ny_cols) for k, v in
             ((NOT3, rest), ("top-20", mem), ("BTC", few("BTC")), ("ETH", few("ETH")), ("BTC+ETH", few("BTC", "ETH")), ("SOL", few("SOL")))}
    sums |= {("curve", "top-20", c): Sums(mem, curve) for c in (COST, 0.0)}
    sums |= {("wide", "top-20", c): Sums(mem, wide) for c in CUT_COSTS}
    sums |= {("late", k, COST): Sums(mem, late + [(LIVE, p) for p in HOURS]) for k in LATE_HOURS}
    out = {"panel": {}, "epan": {}, "late": {k: {} for k in LATE}, "trades": [], "sums": sums, "start": {}}
    for a, d in load_crypto(coins=coins).items():
        s, cache = Series(d, 24), {}
        end = {"last_exit": bool(s.time[-1] < END)}                     # the coin's prices stop before the study does
        out["panel"][a] = asset_days(s, BASE, combos=COMBOS, cache=cache, **end)
        out["trades"].append(member_trades(a, s, mem, INTRADAY + DAILY + LONG))
        for tag, k in LATE.items():
            x = s if k else Series(d, 24, fill="average")
            out["late"][tag][a] = asset_days(x, ROBUST_RULES, delay=k, cache=cache, **end)
        op = np.asarray(session_open(s.time))
        gate = lambda w, op=op: gate_hours(w, op)  # noqa: E731
        out["epan"][a] = asset_days(s, ETF_RULES, posmap=gate, combos=ETF_COMBOS, cache=cache, **end)
        day = asset_days(s, single, cache=cache, **end)
        nyd = asset_days(s, ny, posmap=gate, cache=cache, **end)
        crv = asset_days(s, curve, cache=cache, **end)
        wid = asset_days(s, wide, cache=cache, **end)
        for (kind, who, cost), z in sums.items():
            if not any(a in v for v in z.members.values()):
                continue
            if kind == "late":
                x = many_returns(asset_days(s, late, delay=who, cache=cache, **end), late, [LIVE], cost)
            elif kind == "curve":
                x = many_returns(crv, curve, [], cost)
            elif kind == "wide":
                x = many_returns(wid, wide, [], cost)
            elif kind == "New York":
                x = many_returns(nyd, ny, [LIVE], cost)
            else:
                x = many_returns(day, single, CUT_BLENDS, cost)
            z.add(a, s.dates, x)
    return out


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
    """Every rule at both costs, and the crypto primaries."""
    book, best = G["book"], G["best"]
    T = pd.concat([book.table(c, w, h) for c in (COST, COST_HI) for w in ("full", "is", "oos") for h in ("daily", "held")])
    T.insert(0, "sample", "C")
    T[~T.rule.str.contains("@")].to_csv(OUT / "crypto_rules.csv", index=False)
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
            for bl in (180, 20):
                rc.append({"sample": "C", "window": w, "cost_%": c * 100, "set": "41 intraday", "bench": BENCH, "block": bl,
                           **reality_check(R, INTRADAY, BENCH, 365, bl, sd)})
                rc.append({"sample": "C", "window": w, "cost_%": c * 100, "set": "trigger, matched, logic, blends", "bench": BENCH, "block": bl,
                           **reality_check(R, TRIG + MATCHED + LOGIC + list(COMBOS), BENCH, 365, bl, sd + 10)})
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
    fb = pd.concat([false_breakouts(G["trades"], INTRADAY + DAILY + LONG, c).assign(**{"cost_%": c * 100}) for c in (COST, COST_HI)])
    fb.to_csv(OUT / "false_breakouts_crypto.csv", index=False)


def sec_break_even():
    b = Book(G["panel"], G["mem"], BASE, COMBOS, C_SAMPLE)
    break_even(b, INTRADAY + TRIG + MATCHED + LOGIC + list(COMBOS), BENCH).to_csv(OUT / "break_even_crypto.csv", index=False)


def sec_coins():
    """The 21 surviving coins one by one, from 2019 or from their 121st day of trading."""
    from analysis_2026.flip_delay import LARGE20
    book, panel = G["book"], G["panel"]
    keep = INTRADAY + DAILY + LONG + TRIG + MATCHED + LOGIC + list(COMBOS) + ["BH"]
    rows = []
    for a in LARGE20 + ["ZEC"]:
        p = panel[a]
        st = max(pd.Timestamp("2019-01-01"), p["dates"][min(120, len(p["dates"]) - 1)])
        i0 = p["dates"].searchsorted(st)
        rf = rf_daily(p["dates"][i0:])
        for c in (COST, COST_HI):
            M = book.asset_returns(a, c, keep)[i0:]
            for j, v in enumerate(keep):
                s = summarise(pd.Series(M[:, j], index=p["dates"][i0:]), 365, rf, hold=(v == "BH"))
                rows.append({"asset": a, "start": str(p["dates"][i0].date()), "end": str(p["dates"][-1].date()), "cost_%": c * 100, "rule": v,
                             "Sharpe": s["Sharpe_xs"], "CAGR_%": s["CAGR_%"], "CAGR_tax_%": s["CAGR_tax_%"], "maxDD_%": s["maxDD_%"]})
    pd.DataFrame(rows).to_csv(OUT / "per_coin.csv", index=False)


def sec_short():
    """15- and 30-minute bars for BTC, ETH and SOL."""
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
    mem, epan = G["mem"], G["epan"]
    rows = []
    for grp, who in (("BTC", ["BTC"]), ("ETH", ["ETH"]), ("BTC+ETH", ["BTC", "ETH"]), ("SOL", ["SOL"])):
        eb = Book(epan, {y: who for y in range(2021 if "SOL" in who else 2019, 2027)}, ETF_RULES, ETF_COMBOS, C_SAMPLE)
        rows += [eb.table(NY_COST, w).assign(asset=grp) for w in ("full", "oos")]
    rest = {y: [m for m in v if m not in ("BTC", "ETH", "SOL")] for y, v in mem.items()}
    for grp, lists in ((NOT3, rest), ("top-20", mem)):
        eb = Book(epan, lists, ETF_RULES, ETF_COMBOS, C_SAMPLE)
        rows += [eb.table(NY_COST, w, h).assign(asset=grp) for w in ("full", "is", "oos") for h in ("daily", "held")]
        if grp != "top-20":
            t = judge([primary(k, eb, cand, BENCH, "full", NY_COST, 300 + i) for i, (k, cand) in enumerate(ADDENDUM.items())], 4)
            t.to_csv(OUT / "addendum_a.csv", index=False)
    pd.concat(rows).to_csv(OUT / "etf_route.csv", index=False)


def sec_robust():
    """Secondary 14: the crypto primaries under other fills, blocks, costs and without LUNA."""
    book, best = G["book"], G["best"]
    late = {k: Book(p, G["mem"], ROBUST_RULES, ROBUST_COMBOS, C_SAMPLE) for k, p in G["late"].items()}
    rob = []
    for name, cand, w in (("U1", best, "oos"), ("U2", "4h/N6", "full"), ("U3", "1h/N24", "full"), ("H1", "trig/M4", "full"),
                          ("H2", "stagger24", "full"), ("H3", "blend3", "full")):
        a, b = C_SAMPLE[w]
        R = book.baskets(COST)[0].loc[a:b]
        runs = [("as registered", R, 180), ("block 60", R, 60), ("block 20", R, 20), ("block 360", R, 360)]
        runs += [(k, z.baskets(COST)[0].loc[a:b], 180) for k, z in late.items()]
        runs += [("without LUNA", book.baskets(COST, drop=("LUNA",))[0].loc[a:b], 180), ("held basket", book.baskets(COST)[1].loc[a:b], 180),
                 ("cost 0.95%", book.baskets(COST_HI)[0].loc[a:b], 180), ("cost 0", book.baskets(0.0)[0].loc[a:b], 180)]
        for tag, RR, block in runs:
            for sd in (201, 202) if tag == "as registered" else (201,):
                rob.append({"test": name, "variation": tag, "seed": sd, **test_gain(RR, cand, BENCH, 365, block, sd)})
    pd.DataFrame(rob).to_csv(OUT / "robustness_crypto.csv", index=False)


def sec_hours_table():
    """start_hours.csv: every rule at the 00:00 UTC cut and averaged over the 24 start hours."""
    cols, ny = hour_columns(CUT_RULES, CUT_BLENDS), hour_columns(NY_RULES, [LIVE])
    rows = []
    for (kind, who, cost), (D, H) in G["cuts"].items():
        if kind in ("24/7", "New York"):
            for how, R in (("daily", D), ("held", H)):
                t = by_start_hour(R, cols if kind == "24/7" else ny, BENCH, C_SAMPLE)
                rows.append(t.assign(hours=kind, coins=who, **{"cost_%": cost * 100, "construction": how}))
    T = pd.concat(rows)
    T = T[["hours", "coins", "cost_%", "construction"] + [c for c in T.columns if c not in ("hours", "coins", "cost_%", "construction")]]
    T.to_csv(OUT / "start_hours.csv", index=False)
    # the parts of the workers add up to the baskets of Book
    k = [r for r in BASE if r in set(cols) - set(CUT_BLENDS)]
    for (x, y) in zip(G["cuts"][("24/7", "top-20", COST)], G["book"].baskets(COST)):
        assert np.abs(x[k].to_numpy() - y[k].to_numpy()).max() < 1e-12, "Sums and Book disagree"


def _hours_tests(kind, who, cost, window, seed):
    R = G["cuts"][(kind, who, cost)][0]
    a, b = C_SAMPLE[window]
    if kind == "24/7":
        cols = hour_columns(CUT_RULES, CUT_BLENDS)
        sets = {"41 intraday": INTRADAY, "daily, more closes": DAILY[1:], "hourly trigger": TRIG, "same line, sampled more often": MATCHED,
                "agreement": LOGIC, "distance and volume": CHECKED, "blends": CUT_BLENDS}
    else:
        cols = hour_columns(NY_RULES, [LIVE])
        sets = {"agreement": LOGIC, "others": [r for r in NY_RULES if r not in LOGIC and r != BENCH] + [LIVE]}
    t = tests_by_start_hour(R.loc[a:b], cols, BENCH, sets, (180, 60, 20), seed)
    t.insert(0, "window", window)
    t.insert(0, "cost_%", cost * 100)
    t.insert(0, "coins", who)
    t.insert(0, "hours", kind)
    t.to_csv(OUT / f"_hours_{kind[:2]}_{who[:7]}_{cost}_{window}.csv".replace(" ", "").replace("/", ""), index=False)


def sec_hours_full():
    _hours_tests("24/7", "top-20", COST, "full", 501)


def sec_hours_oos():
    _hours_tests("24/7", "top-20", COST, "oos", 502)


def sec_hours_hi():
    _hours_tests("24/7", "top-20", COST_HI, "full", 503)


def sec_hours_ny():
    for i, (who, w) in enumerate(((NOT3, "full"), ("BTC+ETH", "full"), ("BTC+ETH", "oos"), ("BTC", "full"), ("ETH", "full"), ("SOL", "full"))):
        _hours_tests("New York", who, NY_COST, w, 510 + i)


def sec_curves():
    """Bar sizes from one hour to one week (N=1), and orders placed some hours after the daily close; both averaged over
    start hours."""
    rows = []
    for cost in (COST, 0.0):
        R = G["cuts"][("curve", "top-20", cost)][0]
        for w in ("full", "is", "oos"):
            Q = R.loc[C_SAMPLE[w][0]:C_SAMPLE[w][1]]
            sh = pd.Series(sharpe_xs(Q.to_numpy() - rf_daily(Q.index).to_numpy()[:, None], 365), index=Q.columns)
            cagr = ((1 + Q).prod() ** (365 / len(Q)) - 1) * 100
            rows += [{"cost_%": cost * 100, "window": w, "bar_hours": h, "start_hours": len(v), "Sharpe_mean": sh[v].mean(), "Sharpe_min": sh[v].min(),
                      "Sharpe_max": sh[v].max(), "CAGR_mean": cagr[v].mean()} for h, v in CURVE.items()]
    pd.DataFrame(rows).to_csv(OUT / "bar_size_curve.csv", index=False)
    cols, rows = hour_columns(["1d/N1", "1d/N5"], [LIVE]), []
    for k in LATE_HOURS:
        t = by_start_hour(G["cuts"][("late", k, COST)][0], cols, BENCH, C_SAMPLE)
        rows.append(t.assign(hours_late=k)[["hours_late", "window", "rule", "Sharpe_00", "Sharpe_mean", "Sharpe_min", "Sharpe_max", "CAGR_mean", "maxDD_mean"]])
    pd.concat(rows).to_csv(OUT / "late_orders_crypto.csv", index=False)


def sec_wide():
    """Addendum D: a wide line with five closes, the stand-in for the new Money Line. Every figure is an average over the 24
    start hours."""
    cols = hour_columns(WIDE_RULES + [BENCH], [])
    rows = []
    for cost in CUT_COSTS:
        for how, R in zip(("daily", "held"), G["cuts"][("wide", "top-20", cost)]):
            rows.append(by_start_hour(R, cols, BENCH, C_SAMPLE).assign(construction=how, **{"cost_%": cost * 100}))
    T = pd.concat(rows)
    T.to_csv(OUT / "wide_line_crypto.csv", index=False)
    q = T[(T["cost_%"] == COST * 100) & (T.window == "full")].set_index(["construction", "rule"])
    R = G["cuts"][("wide", "top-20", COST)][0].loc[C_SAMPLE["full"][0]:C_SAMPLE["full"][1]]
    out = []
    for i, (name, cand, bench) in enumerate((("D1", f"4h/{STANDIN}", f"1d/{STANDIN}"), ("D2", f"4h/{STANDIN}", BENCH), ("D3", f"1d/{STANDIN}", BENCH))):
        t = tests_by_start_hour(R, cols, bench, {name: [cand]}, (180, 60, 20), 601 + i).set_index("block")
        r = {"test": name, "window": "full", "candidate": cand, "benchmark": bench, "Sharpe_cand": q.loc[("daily", cand), "Sharpe_mean"],
             "Sharpe_bench": q.loc[("daily", bench), "Sharpe_mean"], "gain": t.gain[180], "p": t.p_better[180], "ci_lo": t.ci_lo[180], "ci_hi": t.ci_hi[180],
             "half1": t.half1[180], "half2": t.half2[180]}
        for bl in (60, 20):
            r[f"p_{bl}"], r[f"ci_lo_{bl}"], r[f"ci_hi_{bl}"] = t.p_better[bl], t.ci_lo[bl], t.ci_hi[bl]
        r["sd_20"] = t.sd[20]
        r["gain_held"] = q.loc[("held", cand), "Sharpe_mean"] - q.loc[("held", bench), "Sharpe_mean"]
        r["maxDD_cand"], r["maxDD_bench"] = q.loc[("daily", cand), "maxDD_mean"], q.loc[("daily", bench), "maxDD_mean"]
        out.append(r)
    judge(out, 3).to_csv(OUT / "addendum_d.csv", index=False)
    # the four settings that match the scanner about as well: 4h against daily bars, as promised in the addendum
    near = pd.concat([tests_by_start_hour(R, cols, f"1d/{w}", {"4h against daily": [f"4h/{w}"]}, (180, 60, 20), 611 + i).assign(benchmark=f"1d/{w}")
                      for i, w in enumerate(WIDE)])
    near.drop(columns=["p_better_adj", "p_worse_adj"]).to_csv(OUT / "wide_line_neighbours.csv", index=False)


def _section(name):
    t0 = time.time()
    globals()[name]()
    return f"  {name} {time.time() - t0:.0f}s"


SECTIONS = ["sec_break_even", "sec_hours_full", "sec_hours_oos", "sec_hours_hi", "sec_hours_ny", "sec_robust", "sec_tests", "sec_rules", "sec_hours_table",
            "sec_etf", "sec_coins", "sec_short", "sec_curves", "sec_breakouts", "sec_checked", "sec_wide"]


def crypto(say=print, workers=4):
    from multiprocessing import get_context
    OUT.mkdir(exist_ok=True)
    t0 = time.time()
    # coins are dealt out by file size so that every worker gets about the same number of bars
    files = sorted((ROOT / "data" / "crypto_1h").glob("*USDT.parquet"), key=lambda f: -f.stat().st_size)
    deal = [[f.stem[:-4] for f in files[i::workers]] for i in range(workers)]
    G.update(mem=members_top20(), panel={}, epan={}, trades=[], late={k: {} for k in LATE})
    sums = {}
    with get_context("fork").Pool(workers) as pool:
        for part in pool.imap_unordered(_coins_job, deal):
            G["panel"].update(part["panel"])
            G["epan"].update(part["epan"])
            G["trades"] += part["trades"]
            for k in LATE:
                G["late"][k].update(part["late"][k])
            for k, v in part["sums"].items():
                sums[k] = sums[k].merge(v) if k in sums else v
    G["cuts"] = {k: v.returns() for k, v in sums.items()}
    G["book"] = Book(G["panel"], G["mem"], BASE, COMBOS, C_SAMPLE)
    G["best"] = _is_best()
    say(f"crypto: {len(G['panel'])} coins, {len(BASE)} rules, {len(G['cuts'][('24/7', 'top-20', COST)][0].columns)} rule and start-hour pairs, "
        f"IS-best intraday rule {G['best']}, {time.time() - t0:.0f}s")
    with get_context("fork").Pool(workers) as pool:
        for m in pool.imap_unordered(_section, SECTIONS):
            say(m)
    parts = sorted(OUT.glob("_hours_*.csv"))
    pd.concat([pd.read_csv(f) for f in parts]).to_csv(OUT / "start_hours_tests.csv", index=False)
    for f in parts:
        f.unlink()
    say(f"crypto done in {time.time() - t0:.0f}s")


# ------------------------------------------------------------------ stock run

def _stock_sample(tag):
    """Everything for one sample: M, the 20 largest US companies of each year, or E, the 13 ETFs."""
    t0 = time.time()
    ser, panel = G["sser"], G["spanel"]
    members = G["smem"] if tag == "M" else {y: ETF13 for y in range(2016, 2027)}
    bk = Book(panel, members, S_BASE, S_COMBOS, S_SAMPLE)
    T = pd.concat([bk.table(c, w, h) for c in (0.0, S_COST, 0.001) for w in ("full", "is", "oos") for h in ("daily", "held")]).assign(sample=tag)
    q = T[(T["cost_%"] == S_COST * 100) & (T.construction == "daily")].set_index(["window", "rule"])
    order = {r: (-{"1h": 1, "2h": 2, "half": 4}[r.split("/")[0]], int(r.split("/N")[1])) for r in S_INTRADAY}
    best = sorted(S_INTRADAY, key=lambda r: (-q.loc[("is", r), "Sharpe"], *order[r]))[0]
    pre, k = ("", 0) if tag == "M" else ("E-", 40)
    prim, rob = [], []
    todo = [(pre + "U4", best, "oos", 4), (pre + "U5", "1h/N35", "full", 5), ("C1" if tag == "M" else "C2", S_AGREE, "full", 410)]
    late = Book({a: asset_days(s, S_BASE, delay=1) for a, s in ser.items() if any(a in v for v in members.values())}, members, S_BASE, {}, S_SAMPLE)
    for nm, cand, w, sd in todo:
        r = primary(nm, bk, cand, S_BENCH, w, S_COST, sd + k)
        r["tax_gain_0.03"] = q.loc[(w, cand), "CAGR_tax_%"] - q.loc[(w, S_BENCH), "CAGR_tax_%"]
        a, b = S_SAMPLE[w]
        R = bk.baskets(S_COST)[0].loc[a:b]
        if nm in ("C1", "C2"):
            c = test_gain(R, S_CONTROL, S_BENCH, 252, 250, sd + k + 1)
            r.update(control=S_CONTROL, Sharpe_control=c["Sharpe_cand"], gain_control=c["gain"], p_control=c["p"],
                     gain_over_control=r["Sharpe_cand"] - c["Sharpe_cand"], p_over_control=test_gain(R, cand, S_CONTROL, 252, 250, sd + k + 2)["p"])
        prim.append(r)
        for v, RR, bl in (("as registered", R, 250), ("block 60", R, 60), ("block 20", R, 20), ("block 500", R, 500),
                          ("fills one bar later", late.baskets(S_COST)[0].loc[a:b], 250), ("held basket", bk.baskets(S_COST)[1].loc[a:b], 250),
                          ("cost 0", bk.baskets(0.0)[0].loc[a:b], 250), ("cost 0.10%", bk.baskets(0.001)[0].loc[a:b], 250)):
            rob.append({"test": nm, "variation": v, **test_gain(RR, cand, S_BENCH, 252, bl, 210 + k)})
    rc = []
    for w, sd in (("full", 51), ("is", 52), ("oos", 53)):
        a, b = S_SAMPLE[w]
        for bl in (250, 20):
            for name, rules in (("21 intraday", S_INTRADAY), ("trigger, agreement, distance and volume", S_TRIG + S_LOGIC + S_CHECKED)):
                rc.append({"sample": tag, "window": w, "cost_%": S_COST * 100, "set": name, "bench": S_BENCH, "block": bl,
                           **reality_check(bk.baskets(S_COST)[0].loc[a:b], rules, S_BENCH, 252, bl, sd)})
    if tag == "M":
        sh = is_sharpe(bk, S_COST, S_CHECKED)
        r = primary("B2", bk, max(S_CHECKED, key=lambda x: sh[x]), S_BENCH, "oos", S_COST, 403)
        a, b = S_SAMPLE["full"]
        rc2 = reality_check(bk.baskets(S_COST)[0].loc[a:b], S_CHECKED, S_BENCH, 252, 250, 404)
        pd.DataFrame([{**r, **{f"rc_{x}": v for x, v in rc2.items()}}]).to_csv(OUT / "addendum_b2.csv", index=False)
    # every daily leg averaged over the seven hourly marks at which a "day" can end (the 16:00 close is one of them)
    cols = {r: [at_mark(r, k) for k in MARKS] if r in S_MARKED else [r] for r in S_INTRADAY + S_DAILY + S_TRIG + S_CHECKED + S_LOGIC + S_WIDE}
    sets = {"21 intraday": S_INTRADAY, "daily, other closes": [r for r in S_DAILY if r != S_BENCH], "wide line": S_WIDE, "agreement": S_LOGIC,
            "distance and volume": S_CHECKED, "hourly trigger": S_TRIG}
    hrs = []
    for w, sd in (("full", 701), ("is", 702), ("oos", 703)):
        a, b = S_SAMPLE[w]
        R = bk.baskets(S_COST)[0].loc[a:b]
        t = tests_by_start_hour(R, cols, S_BENCH, sets, (250, 60, 20), sd, ppy=252)
        sh = pd.Series(sharpe_xs(R.to_numpy() - rf_daily(R.index).to_numpy()[:, None], 252), index=R.columns)
        for k, f in (("mean", np.mean), ("min", np.min), ("max", np.max)):
            t.insert(2, f"Sharpe_{k}", [f(sh[cols[r]].to_numpy()) for r in t.rule])
            t[f"bench_{k}"] = f(sh[cols[S_BENCH]].to_numpy())
        hrs.append(t.assign(sample=tag, window=w))
    fb = false_breakouts([member_trades(a, s, members, S_INTRADAY + S_DAILY) for a, s in ser.items()], S_INTRADAY + S_DAILY, S_COST).assign(sample=tag)
    be = break_even(Book(panel, members, S_BASE, S_COMBOS, S_SAMPLE), S_INTRADAY + S_TRIG + S_LOGIC + list(S_COMBOS), S_BENCH).assign(sample=tag)
    one, keep = [], S_INTRADAY + S_DAILY + S_TRIG + S_LOGIC + ["BH"]
    for a in sorted({m for v in bk.members.values() for m in v}):
        yrs = [y for y, v in bk.members.items() if a in v and (panel[a]["dates"].year == y).any()]
        x = Book(panel, {y: [a] for y in yrs}, S_BASE, {}, S_SAMPLE).table(S_COST, "full", cols=keep)
        one.append(x.assign(asset=a, years=f"{len(yrs)}")[["asset", "years", "rule", "Sharpe", "CAGR_%", "maxDD_%", "orders_per_yr"]])
    return tag, T, prim, rob, rc, fb, be, pd.concat(one).assign(sample=tag), pd.concat(hrs), f"{tag}: IS-best intraday rule {best}, {time.time() - t0:.0f}s"


def stocks(say=print):
    from multiprocessing import get_context
    OUT.mkdir(exist_ok=True)
    t0 = time.time()
    G["smem"] = members_megacap()
    names = sorted({m for v in G["smem"].values() for m in v})
    raw = load_stocks(names + ETF13)
    gaps = [f"{m} {y}" for y, v in G["smem"].items() for m in v if m not in raw or not ((raw[m].index.year == y).sum() > 1000)]
    say(f"stocks: {len(raw)} files; missing files {[m for m in names + ETF13 if m not in raw]}; member years with too few bars {gaps}")
    G["sser"] = {a: StockSeries(d) for a, d in raw.items()}
    G["spanel"] = {a: asset_days(s, S_BASE, combos=S_COMBOS) for a, s in G["sser"].items()}
    with get_context("fork").Pool(2) as pool:
        parts = sorted(pool.map(_stock_sample, ("M", "E")), key=lambda x: x[0] != "M")
    for x in parts:
        say(x[-1])
    T = pd.concat([x[1] for x in parts])
    T[~T.rule.str.contains("@")].to_csv(OUT / "stock_rules.csv", index=False)
    prim = pd.DataFrame([r for x in parts for r in x[2]])
    prim[~prim.test.isin(["C1", "C2"])].dropna(axis=1, how="all").to_csv(OUT / "primary_stocks.csv", index=False)
    judge(prim[prim.test.isin(["C1", "C2"])].to_dict("records"), 2).to_csv(OUT / "addendum_c.csv", index=False)
    pd.DataFrame([r for x in parts for r in x[3]]).to_csv(OUT / "robustness_stocks.csv", index=False)
    pd.DataFrame([r for x in parts for r in x[4]]).to_csv(OUT / "reality_check_stocks.csv", index=False)
    pd.concat([x[5] for x in parts]).to_csv(OUT / "false_breakouts_stocks.csv", index=False)
    pd.concat([x[6] for x in parts]).to_csv(OUT / "break_even_stocks.csv", index=False)
    pd.concat([x[7] for x in parts]).to_csv(OUT / "per_stock.csv", index=False)
    pd.concat([x[8] for x in parts]).to_csv(OUT / "closing_hours_stocks.csv", index=False)
    say(f"stocks done in {time.time() - t0:.0f}s")


# ------------------------------------------------------------------ report

FAMILY = ["U1", "U2", "U3", "U4", "U5", "H1", "H2", "H3"]


def _read(name):
    return pd.read_csv(OUT / name) if (OUT / name).exists() else pd.DataFrame()


def report(say=print):
    """Holm inside each registered family (eight primaries; A four; B two; C two), with the family's full size even while some
    of its tests have not been run."""
    P = pd.concat([_read("primary_crypto.csv"), _read("primary_stocks.csv")], ignore_index=True)
    main_, etf = P[P.test.isin(FAMILY)], P[P.test.str.startswith("E-")]
    J = judge(main_.to_dict("records"), len(FAMILY)).sort_values("test", key=lambda s: s.map(FAMILY.index))
    J.to_csv(OUT / "primary_tests.csv", index=False)
    B = pd.concat([_read("addendum_b1.csv"), _read("addendum_b2.csv")], ignore_index=True)
    B = judge(B.to_dict("records"), 2) if len(B) else B
    B.to_csv(OUT / "addendum_b.csv", index=False)
    cols = ["test", "candidate", "benchmark", "window", "Sharpe_cand", "Sharpe_bench", "Sharpe_control", "gain", "ci_lo_20", "ci_hi_20", "p", "p_60", "p_20", "p_holm",
            "half1", "half2", "gain_held", "maxDD_cand", "maxDD_bench", "found80_first_holm", "verdict"]
    show = lambda t: t[[c for c in cols if c in t]].to_string(index=False, float_format=lambda x: f"{x:.3f}")  # noqa: E731
    H, K = _read("start_hours.csv"), _read("closing_hours_stocks.csv")
    crypto_day = H[(H.hours == "24/7") & ((H["cost_%"] - 0.15).abs() < 1e-9) & (H.construction == "daily") & (H.window == "full") & (H.rule == BENCH)].iloc[0]
    K = K[(K.window == "full") & (K.block == 20)].groupby("sample").bench_mean.first() if len(K) else {}
    R = _read("stock_rules.csv")
    R = R[(R.rule == S_BENCH) & (R.window == "full") & (R.construction == "daily") & ((R["cost_%"] - 0.03).abs() < 1e-9)].set_index("sample").Sharpe if len(R) else {}
    lines = ["Time-frame study: every registered test.",
             "Windows. Crypto: full = 2019-01 to 2026-11, oos = 2023-01 to 2026-11. Stocks and ETFs: full = 2016-01 to 2026-11, oos = 2021-01 to 2026-11.",
             "Costs per side. Crypto 0.15%, crypto in New York hours 0.02%, stocks and ETFs 0.03%. Stock and ETF prices are without dividends.",
             "p: mean block as registered (180 days, 250 sessions), then 60 and 20. ci_lo_20, ci_hi_20: 95% interval with 20-day blocks; p with 180-day blocks can be small next to it.",
             "found80_first_holm: the true gain that the family's first Holm step would find in 80% of cases.",
             f"Lucky and unlucky benchmarks. Crypto daily bars that close at 00:00 UTC score {crypto_day.Sharpe_00:.3f}; the average over the 24 possible hours is {crypto_day.Sharpe_mean:.3f}."]
    if len(K):
        lines += [f"  Daily bars with five closes that end at 16:00 score {R['M']:.3f} on stocks (average over seven marks {K['M']:.3f}) and {R['E']:.3f} on ETFs ({K['E']:.3f}).",
                  "  Like-for-like comparisons are in start_hours.csv, start_hours_tests.csv and closing_hours_stocks.csv.",
                  "Stocks cover 170 of 220 company-years. The 50 missing ones belong to weaker companies, so the levels are too high (daily bars with five closes: 0.66 on all 220)."]
    missing = [t for t in FAMILY if t not in set(J.test)]
    for title, t in ((f"Primary tests ({len(J)} of 8 run{', missing ' + ', '.join(missing) if missing else ''}; Holm across 8)", J),
                     ("Addendum A: New York hours, coins without BTC, ETH, SOL (Holm across 4)", _read("addendum_a.csv")),
                     (f"Addendum B: distance and volume checks ({len(B)} of 2 run; Holm across 2)", B),
                     ("Addendum C: a short bar must agree with the daily line, on stocks (Holm across 2)", _read("addendum_c.csv")),
                     ("Addendum D: a stand-in for the new Money Line, averages over the 24 start hours (Holm across 3)", _read("addendum_d.csv")),
                     ("Not in any family: U4 and U5 on the 13 ETFs", etf)):
        if len(t):
            lines += ["", title, show(t)]
    (OUT / "summary.txt").write_text("\n".join(lines) + "\n")
    say("\n".join(lines))


# ------------------------------------------------------------------ chart

def chart(say=print):
    """timeframes.png: Sharpe by bar size, on crypto (averaged over start hours) and on the largest US stocks."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    ink, ink2, grid, blue, orange = "#191919", "#666666", "#e6e6e6", "#257de0", "#f47230"
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9.5, "text.color": ink, "axes.labelcolor": ink2, "xtick.color": ink2,
                         "ytick.color": ink2})
    near = lambda t, c: (t["cost_%"] - c).abs() < 1e-6  # noqa: E731
    C = _read("bar_size_curve.csv")
    C = C[near(C, 0.15) & (C.window == "full")].set_index("bar_hours").Sharpe_mean
    H = _read("start_hours.csv")
    H = H[(H.hours == "24/7") & near(H, 0.15) & (H.window == "full") & (H.construction == "daily")].set_index("rule").Sharpe_mean
    R = _read("crypto_rules.csv")
    hold = R[near(R, 0.15) & (R.window == "full") & (R.construction == "daily") & (R.rule == "BH")].Sharpe.iloc[0]
    best = lambda q, b: max(((q[r], int(r.split("/N")[1])) for r in q.index if re.fullmatch(rf"{b}/N\d+", r)))  # noqa: E731
    panels = [{"title": "Crypto: each year's 20 most-traded coins, after 0.15% per order", "x": list(C.index), "first": list(C), "bh": hold,
               "bx": [1, 2, 4, 6, 8, 12, 24], "best": [best(H, b) for b in ("1h", "2h", "4h", "6h", "8h", "12h", "1d")], "day": 24,
               "ticks": {1: "1 hour", 2: "2 h", 4: "4 h", 8: "8 h", 24: "1 day", 48: "2 days", 96: "4 days", 168: "1 week"}}]
    S = _read("stock_rules.csv")
    if len(S):
        q = S[(S["sample"] == "M") & near(S, 0.03) & (S.window == "full") & (S.construction == "daily")].set_index("rule").Sharpe
        K = _read("closing_hours_stocks.csv")                        # daily bars: average over the seven marks at which a day can end
        K = K[(K["sample"] == "M") & (K.window == "full") & (K.block == 20)].set_index("rule")
        for r in S_DAILY:
            q[r] = K.bench_mean.iloc[0] if r == S_BENCH else K.Sharpe_mean[r]
        bars = ["1h", "2h", "half", "1d"]
        panels.append({"title": "Stocks: the largest US companies, after 0.03% per order", "x": [1, 2, 3.25, 6.5], "first": [q[f"{b}/N1"] for b in bars],
                       "bh": q["BH"], "bx": [1, 2, 3.25, 6.5], "best": [best(q, b) for b in bars], "day": 6.5,
                       "ticks": {1: "1 hour", 2: "2 h", 3.25: "half a session", 6.5: "1 day"}})
    fig, axes = plt.subplots(1, len(panels), figsize=(6.4 * len(panels) + (1.6 if len(panels) == 1 else 0), 4.7), dpi=200, squeeze=False,
                             sharey=True, gridspec_kw={"width_ratios": [1.45, 1][:len(panels)]})
    lo = min(0, *(v for d in panels for v in d["first"]))
    hi = max(v for d in panels for v in d["first"] + [x for x, _ in d["best"]])
    for ax, d in zip(axes[0], panels):
        ax.axvspan(d["day"] / 1.09, d["day"] * 1.09, color="#f2f2f2", lw=0, zorder=0)
        ax.axhline(0, color="#9a9a9a", lw=0.8, zorder=1)
        ax.axhline(d["bh"], color=ink2, lw=1.2, ls=(0, (5, 3.5)), zorder=1)
        ax.text(min(d["x"]) / 1.1, d["bh"] - 0.02 * (hi - lo), f"buy & hold {d['bh']:.2f}", ha="left", va="top", color=ink2, fontsize=8.5, zorder=2)
        ax.plot(d["x"], d["first"], color=orange, lw=2, marker="o", ms=6.5, mec="white", mew=1.4, zorder=3)
        ax.plot(d["bx"], [v for v, _ in d["best"]], color=blue, lw=2, marker="o", ms=6.5, mec="white", mew=1.4, zorder=4)
        for x, (v, n) in zip(d["bx"], d["best"]):
            if x != d["day"]:
                one = x == d["bx"][0]
                ax.annotate(f"{n} closes" if one else f"{n}", (x, v), textcoords="offset points", xytext=(-4 if one else 0, 8), ha="left" if one else "center", fontsize=8.5,
                            color=ink2, zorder=5, bbox={"facecolor": "white", "edgecolor": "none", "pad": 0.4, "alpha": 0.85})
        v, n = d["best"][-1]
        one = d["first"][d["x"].index(d["day"])]
        ax.annotate(f"daily bars: {one:.2f} at 1 close, {v:.2f} at {n}" if n > 1 else f"daily bars: {v:.2f} at 1 close", (d["day"], v), textcoords="offset points",
                    xytext=(0, 12), ha="center" if len(panels) == 1 or d["day"] == 24 else "right", fontsize=9, fontweight="bold")
        steep = d["first"][1] - d["first"][0] > 0.3
        ax.annotate(f"{d['first'][0]:.2f}", (d["x"][0], d["first"][0]), textcoords="offset points", xytext=(10, -3) if steep else (0, -16),
                    ha="left" if steep else "center", fontsize=8.5, color=ink2)
        ax.set_xscale("log")
        ax.minorticks_off()
        ax.set_xticks(list(d["ticks"]), list(d["ticks"].values()))
        ax.set_xlim(min(d["x"]) / 1.15, max(d["x"]) * 1.15)
        ax.set_ylim(lo - 0.08 * (hi - lo), hi + 0.17 * (hi - lo))
        ax.grid(axis="y", color=grid, lw=0.7)
        ax.set_axisbelow(True)
        ax.set_title(d["title"], loc="left", fontsize=10, fontweight="bold", pad=8)
        ax.set_xlabel("Size of one bar")
        ax.tick_params(length=0)
        for k in ("top", "right", "left"):
            ax.spines[k].set_visible(False)
        ax.spines["bottom"].set_color("#bdbdbd")
    axes[0][0].set_ylabel("Return per unit of risk (Sharpe ratio)")
    from matplotlib.lines import Line2D
    keys = [Line2D([], [], color=c, lw=2, marker="o", ms=6.5, mec="white", mew=1.4) for c in (orange, blue)]
    fig.legend(keys, ["flips on the first close beyond the line", "with the best number of confirming closes, shown at each point (picked with hindsight)"], loc="lower center",
               ncol=2, frameon=False, fontsize=9, bbox_to_anchor=(0.5, 0.062))
    fig.text(0.5, 0.012, "Equal-weight baskets. Crypto 2019 to 2026, averaged over all hours at which a bar can end. Stocks 2016 to 2026, daily bars averaged over seven closing hours;\n"
             "at the real 16:00 close the five-close rule has 0.79, below buy & hold. The stock sample lacks 50 weaker company-years; with them it is 0.66 against 0.72.",
             ha="center", fontsize=7.6, color=ink2, linespacing=1.4)
    fig.tight_layout(rect=(0, 0.115, 1, 1), w_pad=1.5)
    fig.savefig(OUT / "timeframes.png")
    plt.close(fig)
    say(f"wrote {OUT / 'timeframes.png'}")

    # second chart: the same rules by how often they trade
    W = _read("wide_line_crypto.csv")
    W = W[near(W, 0.15) & (W.window == "full") & (W.construction == "daily") & W.rule.str.contains("N5p")].set_index("rule").Sharpe_mean
    o = R[near(R, 0.15) & (R.window == "full") & (R.construction == "daily")].set_index("rule").orders_per_yr
    old = H[[r for r in H.index if re.fullmatch(r"\d+[hd]/N\d+", r)]]
    fig, ax = plt.subplots(figsize=(8.2, 4.9), dpi=200)
    ax.axhline(0, color="#9a9a9a", lw=0.8, zorder=1)
    for q, c in ((old, blue), (W, orange)):
        ax.scatter(o[q.index], q, s=42, color=c, edgecolor="white", linewidth=1.0, zorder=3)
    mark = {"1d/N1": ("old line, daily bars", (-6, 13), "right"), "4h/N1": ("old line, 4h, 1 close", (9, -3), "left"), "1h/N1": ("old line, 1h, 1 close", (-9, -3), "right"),
            f"4h/{STANDIN}": ("wide line, 4h, 5 closes", (6, 13), "left"), f"1d/{STANDIN}": ("wide line, daily, 5 closes", (-4, -17), "left"),
            f"1h/{STANDIN}": ("wide line, 1h, 5 closes", (9, 4), "left"), "1h/N120": ("old line, 1h, 120 closes", (2, -17), "center")}
    for r, (txt, xy, ha) in mark.items():
        y = old[r] if r in old else W[r]
        ax.scatter([o[r]], [y], s=90, facecolor="none", edgecolor=ink, linewidth=1.1, zorder=4)
        ax.annotate(f"{txt}: {y:.2f}", (o[r], y), textcoords="offset points", xytext=xy, ha=ha, fontsize=8.5, zorder=5)
    ax.set_xscale("log")
    ax.minorticks_off()
    ax.set_xticks([2, 5, 10, 20, 50, 100, 200, 400], ["2", "5", "10", "20", "50", "100", "200", "400"])
    ax.set_ylim(-0.85, 1.25)
    ax.grid(axis="y", color=grid, lw=0.7)
    ax.set_axisbelow(True)
    ax.set_title("Crypto: rules that trade about 8 to 20 times a year did best", loc="left", fontsize=11, fontweight="bold", pad=8)
    ax.set_xlabel("Orders per coin and year (buys and sells), 2019 to 2026")
    ax.set_ylabel("Return per unit of risk (Sharpe ratio), after 0.15% per order")
    ax.tick_params(length=0)
    for k in ("top", "right", "left"):
        ax.spines[k].set_visible(False)
    ax.spines["bottom"].set_color("#bdbdbd")
    keys = [Line2D([], [], color=c, lw=0, marker="o", ms=7, mec="white") for c in (blue, orange)]
    ax.legend(keys, ["old line, 1h to daily bars, 1 to 120 closes", "wider lines, 5 closes: the stand-in for the new line (circled) and similar settings"], loc="lower left", frameon=False, fontsize=8.5)
    fig.tight_layout()
    fig.savefig(OUT / "orders_vs_result.png")
    say(f"wrote {OUT / 'orders_vs_result.png'}")


if __name__ == "__main__":
    pd.set_option("display.width", 250)
    pd.set_option("display.max_columns", 50)
    what = sys.argv[1] if len(sys.argv) > 1 else ""
    if what not in ("checks", "crypto", "stocks", "report", "chart"):
        sys.exit(__doc__)
    {"checks": checks, "crypto": crypto, "stocks": stocks, "report": report, "chart": chart}[what]()
