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
    v = rng.lognormal(3, 0.6, len(idx))
    return pd.DataFrame({"open": o, "high": h, "low": lo, "close": c, "volume": v, "quote_volume": v * (h + lo + 2 * c) / 4}, index=idx)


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
         "4h/Cd1v1.5", "1h/Cv3", "4h/N5p50f5.0", "trig@5/M4", "36h@7/N1", "and(1d@9/N1,4h@1/N6)", "12h@3/Cd1"]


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


def test_at_cut_moves_every_leg():
    assert tf.at_cut("4h/N6", 0) == "4h/N6" and tf.at_cut("4h/N6", 5) == "4h@1/N6" and tf.at_cut("1h/N1", 7) == "1h/N1"
    assert tf.at_cut("and(1d/N1,4h/N6)", 9) == "and(1d@9/N1,4h@1/N6)"
    assert tf.at_cut("trig/M4", 23) == "trig@23/M4" and tf.at_cut("m12h/N2", 13) == "m12h@1/N2" and tf.at_cut("2d/N1", 5) == "2d@5/N1"
    assert len({tf.at_cut(r, p) for r in tf.INTRADAY for p in range(24)}) == 197


def test_a_later_cut_is_the_same_rule_on_shifted_days():
    d = hourly(200, 21)
    k = 9                                                        # drop 9 hours and relabel: a day cut at 09:00 becomes a day
    moved = d.iloc[k:].set_axis(d.index[k:] - pd.Timedelta(hours=k))
    for rule in ("1d/N1", "trig/M4", "and(1d/N1,4h/N6)"):
        a = tf.position(tf.Series(d, 24), tf.at_cut(rule, k))[k:]
        b = tf.position(tf.Series(moved, 24), rule)
        assert (a[24 * 60:] == b[24 * 60:]).mean() > 0.999         # the warm-up differs by the first, partial day


def test_sums_over_coins_equal_the_book():
    rules = ["1d/N1", "4h/N6", "1d@5/N1"]
    data = {a: hourly(420 if a != "Z" else 380, i) for i, a in enumerate("XYZ")}
    for d in data.values():
        d.index = d.index - pd.Timestamp("2021-01-01") + pd.Timestamp("2019-01-01")
    mem = {2019: ["X", "Y"], 2020: ["Y", "Z"]}
    end = pd.Timestamp("2020-01-30")
    panel = {a: tf.asset_days(tf.Series(d, 24), rules) for a, d in data.items()}
    D, H = tf.Book(panel, mem, rules, {}, tf.C_SAMPLE, end=end).baskets(0.0015, rules)
    parts = [tf.Sums(mem, rules) for _ in range(2)]
    for i, a in enumerate("XYZ"):
        parts[i % 2].add(a, panel[a]["dates"], tf.many_returns(panel[a], rules, [], 0.0015))
    z = parts[0].merge(parts[1])
    z.S, z.H, z.N, z.C = (x[:len(D)] for x in (z.S, z.H, z.N, z.C))
    old, tf.CAL = tf.CAL, tf.CAL[:len(D)]
    try:
        d2, h2 = z.returns()
    finally:
        tf.CAL = old
    assert np.allclose(D, d2, atol=1e-14) and np.allclose(H, h2, atol=1e-14)


def test_orders_of_a_blend_merge_legs_that_switch_together():
    day = np.repeat([0, 1], 4)
    W = {"a": np.array([0, 1, 1, 1, 0, 0, 1, 1], np.uint8), "b": np.array([0, 1, 1, 0, 1, 1, 1, 1], np.uint8)}
    k = tf.orders_per_day(W, {"a": 0.5, "b": 0.5}, day, 2)
    assert k.tolist() == [2, 1]                                    # both in at 1; b out at 3; a and b swap at 4 (no order); a in at 6
    assert tf.orders_per_day(W, {"a": 0.5, "b": 0.5}, day, 2, last_exit=True).tolist() == [2, 2]


def test_last_exit_charges_an_open_position_only():
    s = tf.Series(hourly(200, 13), 24)
    rules = ["1h/N1", "4h/N1", "1d/N1", "1d/N5"]
    a, b = tf.asset_days(s, rules), tf.asset_days(s, rules, last_exit=True)
    held = np.array([tf.position(s, r)[-1] for r in rules])
    assert (b["n"][-1] - a["n"][-1] == held).all() and (b["n"][:-1] == a["n"][:-1]).all()


def test_average_fill_changes_only_the_fill():
    d = hourly(150, 14)
    a, b = tf.Series(d, 24), tf.Series(d, 24, fill="average")
    assert (tf.position(a, "4h/N1") == tf.position(b, "4h/N1")).all()
    assert (b.o >= d.low.to_numpy() - 1e-9).all() and (b.o <= d.high.to_numpy() + 1e-9).all() and not np.allclose(a.o, b.o)


def test_bootstrap_draws_every_day_equally_often():
    W = tf._draws(500, 20, 400, 1)
    assert (W.sum(1) == 500).all() and abs(W.mean() - 1) < 1e-12 and W.mean(0).std() < 0.15


def test_power_uses_the_size_of_the_family():
    row = {"p": 0.5, "p_60": 0.5, "p_20": 0.5, "half1": 0.1, "half2": 0.1, "gain_held": 0.1, "maxDD_cand": -50.0, "maxDD_bench": -50.0, "sd_20": 0.1}
    f = [tf.judge([{"test": "A1", **row}], m).found80_first_holm[0] for m in (8, 4, 2)]
    assert np.allclose(f, [0.3339, 0.3083, 0.2802], atol=1e-4)


def test_holm_counts_tests_that_were_not_run():
    assert tf.holm_of(["a", "b"], [0.01, 0.2], 8) == [pytest.approx(0.08), 1.0]
    assert tf.holm_of(["a", "b"], [0.01, 0.2], 2) == [pytest.approx(0.02), pytest.approx(0.2)]


def test_stock_tests_need_every_block_length_and_the_control():
    good = {"p": 0.001, "p_60": 0.002, "p_20": 0.003, "half1": 0.1, "half2": 0.1, "gain_held": 0.1, "maxDD_cand": -50.0, "maxDD_bench": -50.0,
            "Sharpe_cand": 1.0, "Sharpe_control": 0.9}
    v = lambda **k: tf.judge([{"test": "C1", **good, **k}], 2).verdict[0]  # noqa: E731
    assert v() == "PASS" and v(p_20=0.04).startswith("LEAD") and v(p_60=0.2) == "FAIL" and v(Sharpe_control=1.1) == "FAIL"
    assert tf.judge([{"test": "U1", **good, "p_20": 0.9, "Sharpe_control": np.nan}], 8).verdict[0] == "PASS"       # only the later tests are strict


def test_new_york_calendar():
    from analysis_2026.costs import nyse_early_closes, nyse_trading_days
    d = nyse_trading_days(pd.Timestamp("2015-01-01"), pd.Timestamp("2026-12-31"))
    for x, is_open in (("2021-12-31", True), ("2018-12-05", False), ("2025-01-09", False), ("2022-01-03", True), ("2023-01-02", False), ("2022-06-20", False),
                       ("2021-06-18", True), ("2020-07-03", False), ("2024-03-29", False)):
        assert (pd.Timestamp(x) in d) == is_open, x
    e = set(nyse_early_closes(d).strftime("%Y-%m-%d"))
    assert {"2021-11-26", "2024-07-03", "2024-12-24", "2025-11-28"} <= e and not {"2020-07-03", "2021-12-24", "2022-07-01", "2026-07-02"} & e
    t = pd.DatetimeIndex(["2024-07-03 16:00", "2024-07-03 17:00", "2024-07-02 17:00"])                             # 12:00, 13:00, 13:00 New York
    assert tf.session_open(t).tolist() == [True, False, True]


def test_late_prints_on_half_days_are_dropped():
    d = session_bars(250)
    s = tf.StockSeries(d)
    per = pd.Series(s.slot).groupby(s.day).size()
    short = [str(x.date()) for x, n in zip(s.dates, per) if n == 4]
    assert short == ["2022-11-25"] and set(per) == {4, 7}


def test_at_mark_moves_daily_legs_only():
    assert tf.at_mark("and(1d/N5,half/N2)", 3) == "and(1d@3/N5,half/N2)" and tf.at_mark("trig/M4", 2) == "trig@2/M4"
    assert tf.at_mark("1h/N7", 5) == "1h/N7" and tf.at_mark("1d/N5p50f5.0", 1) == "1d@1/N5p50f5.0" and tf.at_mark("1d/N1", 0) == "1d/N1"
    s = tf.StockSeries(session_bars())
    for r in ("trig@2/M4", "and(1d@3/N5,1h/N7)", "1d@6/N1"):
        w = tf.position(s, r)
        assert w.any() and not w.all()


def test_stock_days_that_end_at_another_hour():
    s = tf.StockSeries(session_bars())
    _, _, c, end, _ = s.bars(*tf.steps_of("1d@3", 7))
    assert set(s.slot[end[:-1]]) == {2}                             # the bar runs from the 4th hour to the 3rd hour of the next session
    _, _, c0, end0, _ = s.bars(*tf.steps_of("1d", 7))
    assert set(s.slot[end0]) == {6}


def test_wide_line_equals_the_reference():
    s = tf.Series(hourly(300, 17), 24)
    for bar in ("4h", "1d", "4h@3"):
        h, l, c, _, _ = s.bars(*tf.steps_of(bar, 24))
        ref = moneyline_confirmed(pd.DataFrame({"high": h, "low": l, "close": c}), 5, 5, 50, 5.0).green.to_numpy()
        assert (tf.state(s, f"{bar}/{tf.STANDIN}")[0].astype(bool) == ref).all()
    assert tf.at_cut(f"4h/{tf.STANDIN}", 7) == f"4h@3/{tf.STANDIN}"
