"""
Hourly data for the time-frame study (analysis_2026/TIMEFRAME_PREREG.md). Downloads and reshapes prices only; it
computes no signal and no return.

    python3 -I analysis_2026/timeframe_data.py crypto            # Binance archive -> data/crypto_1h/*.parquet
    python3 -I analysis_2026/timeframe_data.py crypto15          # 15-minute bars of BTC, ETH, SOL -> data/crypto_15m/
    python3 -I analysis_2026/timeframe_data.py tv <folder> ...   # saved TradingView 1h responses -> data/tv_1h/*.parquet

Run with -I: the inputs are third-party files (untrusted data), and -I keeps the working directory off the import path.
All three output folders are gitignored: the raw prices are not ours to publish.

Crypto: Binance's public archive (data.binance.vision, read through its S3 bucket), spot klines, monthly zips, for the 58
coins that were in a yearly top 20 of 2019-2026 (analysis_2026/results_altcoins/coin_years_retail.csv: tier 1-10 plus the
first ten of tier 11-30, the lists every crypto basket in this repo uses). Dead and delisted coins included. Bars are
labelled by their open time, UTC. Binance writes microseconds instead of milliseconds from 2025 on; both are handled.

Stocks and ETFs: TradingView 1h bars, regular session (09:30, 10:30, ... 15:30 New York; the last bar is a half hour),
split-adjusted, not dividend-adjusted. They come through the user's TradingView connector, in pages of at most 8,000 bars.
"""
from __future__ import annotations

import csv
import io
import json
import re
import ssl
import sys
import time
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
S3 = "https://s3-ap-northeast-1.amazonaws.com/data.binance.vision"
COLS = ["open_time", "open", "high", "low", "close", "volume", "close_time", "quote_volume", "trades", "tb", "tq", "ig"]


def fetch(url, tries=6):
    for k in range(tries):
        try:
            with urllib.request.urlopen(url, timeout=60, context=ssl.create_default_context()) as r:
                return r.read()
        except Exception:
            if k == tries - 1:
                raise
            time.sleep(1.5 * 2 ** k)


def members_top20():
    """{year: [20 coins in volume-rank order]} from the committed altcoin study."""
    tiers = {}
    with open(ROOT / "analysis_2026" / "results_altcoins" / "coin_years_retail.csv", newline="") as f:
        for row in csv.DictReader(f):
            tiers.setdefault(int(row["year"]), {}).setdefault(row["tier"], []).append(row["coin"])
    return {y: t.get("1-10", []) + t.get("11-30", [])[:10] for y, t in sorted(tiers.items())}


def list_keys(pair, interval):
    keys, token = [], ""
    while True:
        url = f"{S3}?list-type=2&prefix=data/spot/monthly/klines/{pair}/{interval}/&max-keys=1000" + token
        x = fetch(url).decode()
        keys += re.findall(r"<Key>([^<]+\.zip)</Key>", x)
        m = re.search(r"<NextContinuationToken>([^<]+)</NextContinuationToken>", x)
        if not m:
            return sorted(keys)
        token = "&continuation-token=" + urllib.request.quote(m.group(1), safe="")


def parse_zip(blob):
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        names = [n for n in z.namelist() if n.endswith(".csv")]
        if len(names) != 1:
            raise ValueError(f"unexpected zip members {names}")
        raw = z.read(names[0]).decode()
    if raw[:9] == "open_time":
        raw = raw.split("\n", 1)[1]
    d = pd.read_csv(io.StringIO(raw), header=None, names=COLS, usecols=["open_time", "open", "high", "low", "close", "volume",
                                                                       "quote_volume"])
    t = d.open_time.astype("int64")
    t = np.where(t > 10 ** 14, t // 1000, t)                       # microseconds from 2025 on
    d.index = pd.to_datetime(t, unit="ms")
    d.index.name = "time"
    return d.drop(columns="open_time").astype(float)


def one_pair(pair, interval, out, last="2026-11"):
    f = out / f"{pair}.parquet"
    if f.exists():
        return pair, "cached", len(pd.read_parquet(f))
    keys = [k for k in list_keys(pair, interval) if re.search(r"-(\d{4}-\d{2})\.zip$", k).group(1) <= last]
    if not keys:
        return pair, "no files", 0
    with ThreadPoolExecutor(6) as ex:
        parts = list(ex.map(lambda k: parse_zip(fetch(f"{S3}/{k}")), keys))
    d = pd.concat(parts).sort_index()
    d = d[~d.index.duplicated(keep="last")]
    d = d[(d[["open", "high", "low", "close"]] > 0).all(axis=1)]
    d.to_parquet(f)
    return pair, "ok", len(d)


def crypto(interval="1h", folder="crypto_1h", coins=None):
    out = ROOT / "data" / folder
    out.mkdir(parents=True, exist_ok=True)
    if coins is None:
        coins = sorted({c for v in members_top20().values() for c in v})
    with ThreadPoolExecutor(3) as ex:
        for r in ex.map(lambda c: one_pair(f"{c}USDT", interval, out), coins):
            print(*r, flush=True)


def tv(paths):
    """Merge saved TradingView responses ({"symbol", "t": [...], "o": ...} or rows) into one file per symbol."""
    out = ROOT / "data" / "tv_1h"
    out.mkdir(parents=True, exist_ok=True)
    acc = {}
    files = [f for p in paths for f in (sorted(Path(p).glob("*")) if Path(p).is_dir() else [Path(p)]) if f.is_file()]
    for f in files:
        txt = f.read_text(errors="replace")
        a, b = txt.find("{"), txt.rfind("}")
        if a < 0:
            continue
        try:
            x = json.loads(txt[a:b + 1])
        except ValueError:
            continue
        if isinstance(x, dict) and isinstance(x.get("content"), list):
            x = json.loads(x["content"][0]["text"])
        if not isinstance(x, dict) or x.get("interval") != "1h" or not x.get("symbol"):
            continue
        bars = x.get("bars") if isinstance(x.get("bars"), dict) else x.get("columns") if isinstance(x.get("columns"), dict) else x
        if isinstance(x.get("bars"), list):
            d = pd.DataFrame(x["bars"])
        elif all(k in bars for k in ("t", "o", "h", "l", "c")):
            d = pd.DataFrame({k: bars[k] for k in ("t", "o", "h", "l", "c", "v") if k in bars})
        else:
            continue
        d = d.rename(columns={"o": "open", "h": "high", "l": "low", "c": "close", "v": "volume"})
        d.index = pd.to_datetime(d.t.astype("int64"), unit="s")
        d.index.name = "time"
        acc.setdefault(x["symbol"], []).append(d.drop(columns="t").astype(float))
    for s, parts in sorted(acc.items()):
        d = pd.concat(parts).sort_index()
        d = d[~d.index.duplicated(keep="last")]
        d.to_parquet(out / f"{s.split(':')[-1].replace('.', '-')}.parquet")
        print(s, len(d), d.index[0], d.index[-1], flush=True)


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else ""
    if what == "crypto":
        crypto()
    elif what == "crypto15":
        crypto("15m", "crypto_15m", ["BTC", "ETH", "SOL"])
    elif what == "tv":
        tv(sys.argv[2:])
    else:
        sys.exit(__doc__)
