"""Tests for analysis_2026/timeframe.py on synthetic prices (no downloaded data needed)."""
import numpy as np
import pandas as pd
import pytest

pytest.importorskip("numba")

from agentic.backtest import weights_returns  # noqa: E402
from agentic.indicator import moneyline_confirmed  # noqa: E402
from analysis_2026 import timeframe as tf  # noqa: E402


def hourly(days=400, seed=0, vol=0.012):
    rng = np.random.default_rng(seed)
    idx = pd.date_range("2021-01-01", periods=24 * days, freq="h")
    c = 100 * np.exp(np.cumsum(rng.normal(0, vol, len(idx))))
    o = np.r_[100.0, c[:-1]] * np.exp(rng.normal(0, vol / 6, len(idx)))
    h = np.maximum(o, c) * np.exp(np.abs(rng.normal(0, vol / 3, len(idx))))
    lo = np.minimum(o, c) * np.exp(-np.abs(rng.normal(0, vol / 3, len(idx))))
    return pd.DataFrame({"open": o, "high": h, "low": lo, "close": c, "volume": rng.lognormal(3, 0.6, len(idx))}, index=idx)


def session_bars(days=120, seed=1):
    rng = np.random.default_rng(seed)
    out = []
    for d in pd.bdate_range("2022-01-03", periods=days):
        t0 = pd.Timestamp(f"{d.date()} 09:30", tz="America/New_York").tz_convert("UTC").tz_localize(None)
        out += [t0 + pd.Timedelta(hours=k) for k in range(7)]
    idx = pd.DatetimeIndex(out)
    c = 100 * np.exp(np.cumsum(rng.normal(0, 0.006, len(idx))))
    o = np.r_[100.0, c[:-1]] * np.exp(rng.normal(0, 0.002, len(idx)))
    return pd.DataFrame({"open": o, "high": np.maximum(o, c) * 1.001, "low": np.minimum(o, c) * 0.999, "close": c, "volume": 1.0}, index=idx)


@pytest.mark.parametrize("n", [1, 3, 5, 24])
@pytest.mark.parametrize("steps", [1, 4, 24])
def test_indicator_equals_reference(n, steps):
    s = tf.Series(hourly(200, n), 24)
    h, l, c, _, _ = s.bars(steps)
    ref = moneyline_confirmed(pd.DataFrame({"high": h, "low": l, "close": c}), n, n).green.to_numpy()
    assert (tf.ml_state(h, l, c, n, 10, 2.0).astype(bool) == ref).all()


def test_bars_match_pandas_resample():
    d = hourly(60)
    s = tf.Series(d, 24)
    for hours, phase in ((4, 0), (12, 0), (24, 0), (24, 7)):
        h, l, c, end, _ = s.bars(hours, phase)
        r = d.resample(f"{hours}h", offset=f"{phase}h").agg({"high": "max", "low": "min", "close": "last"}).dropna()
        assert np.allclose(h, r.high) and np.allclose(l, r.low) and np.allclose(c, r.close)
        assert (d.index[end] < r.index + pd.Timedelta(hours=hours)).all()


def test_weekly_bars_start_on_monday():
    d = hourly(60)
    s = tf.Series(d, 24)
    _, _, _, end, _ = s.bars(*tf.steps_of("1w", 24))
    assert set((d.index[end[:-1]] + pd.Timedelta(hours=1)).dayofweek) == {0}


@pytest.mark.parametrize("n", [1, 2, 5])
def test_daily_signal_equals_reference_engine(n):
    d = hourly(500, 11)
    s, dd = tf.Series(d, 24), tf.to_daily(d)
    p = tf.asset_days(s, [f"1d/N{n}"])
    r, k = weights_returns(dd, moneyline_confirmed(dd, n, n).green.astype(float), 0.0015)
    mine = p["G"][:, 0] * (1 - 0.0015) ** p["n"][:, 0] - 1
    assert np.abs(mine - r.to_numpy())[1:].max() < 1e-9
    assert p["n"][:, 0].sum() == k


@pytest.mark.parametrize("m", [1, 4, 12])
def test_trigger_equals_slow_reference(m):
    d = hourly(150, 5)
    s = tf.Series(d, 24)
    h, l, c, _, of = s.bars(24)
    assert (tf.trig_state(h, l, c, of, s.c, m, 10, 2.0).astype(bool) == tf.slow_trigger(tf.to_daily(d), d, m)).all()


RULES = ["1h/N1", "1h/N24", "4h/N6", "12h/N2", "1d/N1", "1d@7/N1", "1w/N1", "trig/M4", "m4h/N6", "and(1d/N1,4h/N1)", "or(1d/N1,1h/N24)",
         "4h/Cd1v1.5", "1h/Cv3"]


@pytest.mark.parametrize("rule", RULES)
def test_no_look_ahead(rule):
    d = hourly(150, 9)
    full = tf.position(tf.Series(d, 24), rule)
    for cut in (1000, 1777, 2501, 3333):
        assert (tf.position(tf.Series(d.iloc[:cut], 24), rule) == full[:cut]).all()


def test_position_waits_for_the_next_open():
    d = hourly(100, 2)
    s = tf.Series(d, 24)
    g, end = tf.state(s, "4h/N1")
    held = tf.position(s, "4h/N1")
    k = np.flatnonzero(g[1:] != g[:-1])[3] + 1
    assert held[end[k]] == g[k - 1] and held[end[k] + 1] == g[k]


def test_checks_only_remove_flips():
    s = tf.Series(hourly(300, 4), 24)
    base, _ = tf.state(s, "4h/N1")
    zero, _ = tf.state(s, "4h/Cd0")
    strict, _ = tf.state(s, "4h/Cd2v3")
    flips = lambda g: int((g[1:] != g[:-1]).sum())  # noqa: E731
    assert (base == zero).all()
    assert flips(strict) < flips(base)


def test_cost_is_exact_per_switch():
    p = tf.asset_days(tf.Series(hourly(200, 6), 24), ["4h/N1"])
    bk = tf.Book({"X": p}, {2021: ["X"]}, ["4h/N1"], {}, tf.C_SAMPLE)
    a, b = bk.asset_returns("X", 0.0)[:, 0], bk.asset_returns("X", 0.01)[:, 0]
    assert np.allclose((1 + b) / (1 + a), 0.99 ** p["n"][:, 0])


def test_stock_bars_stay_inside_a_session():
    d = session_bars()
    s = tf.StockSeries(d)
    assert len(s.dates) == 120
    for steps, per_day in ((1, 7), (2, 4), (4, 2), (7, 1)):
        _, _, c, end, _ = s.bars(steps)
        assert len(end) == 120 * per_day
        assert np.allclose(c, d.close.to_numpy()[end])
    day_ref, k = weights_returns(tf.to_daily(d.set_axis(d.index.tz_localize("UTC").tz_convert("America/New_York").tz_localize(None))),
                                 moneyline_confirmed(tf.to_daily(d.set_axis(d.index.tz_localize("UTC").tz_convert("America/New_York").tz_localize(None))), 1, 1)
                                 .green.astype(float), 0.0003)
    p = tf.asset_days(s, ["1d/N1"])
    mine = p["G"][:, 0] * (1 - 0.0003) ** p["n"][:, 0] - 1
    assert np.abs(mine - day_ref.to_numpy())[1:].max() < 1e-9 and p["n"][:, 0].sum() == k


def test_new_york_gate_only_trades_in_session():
    d = hourly(60, 8)
    s = tf.Series(d, 24)
    op = np.asarray(tf.session_open(s.time))
    held = tf.gate_hours(tf.position(s, "1h/N1"), op)
    ch = np.flatnonzero(held[1:] != held[:-1]) + 1
    assert len(ch) and op[ch].all()
    ny = s.time[ch].tz_localize("UTC").tz_convert("America/New_York")
    assert ((ny.hour >= 10) & (ny.hour < 16) & (ny.dayofweek < 5)).all()


def test_bootstrap_finds_a_real_gain_and_ignores_none():
    rng = np.random.default_rng(3)
    idx = pd.date_range("2019-01-01", periods=2000)
    x = rng.normal(0, 0.02, 2000)
    R = pd.DataFrame({"a": x + 0.003, "b": x, "c": x + rng.normal(0, 1e-4, 2000)}, index=idx)
    assert tf.test_gain(R, "a", "b", 365, 60, 1, n=500)["p"] < 0.01
    assert 0.02 < tf.test_gain(R, "c", "b", 365, 60, 1, n=500)["p"] < 0.98


def test_judge_needs_every_condition():
    base = {"p": 0.001, "half1": 0.1, "half2": 0.1, "gain_held": 0.1, "maxDD_cand": -50.0, "maxDD_bench": -50.0}
    rows = [{"test": "ok", **base}, {"test": "dd", **{**base, "maxDD_cand": -56.0}}, {"test": "half", **{**base, "half2": -0.1}},
            {"test": "lead", **{**base, "p": 0.08}}]
    v = tf.judge(rows).set_index("test").verdict
    assert v["ok"] == "PASS" and v["dd"] == "FAIL" and v["half"] == "FAIL" and v["lead"].startswith("LEAD")
