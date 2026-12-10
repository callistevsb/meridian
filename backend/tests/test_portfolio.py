"""Engine v1 features that Phase 1 didn't have: several symbols, intraday sessions, speed."""

import time

import numpy as np
import pandas as pd
import pytest

from backend.backtest.engine import CostModel, run_backtest
from backend.strategies.trend_rider import TrendRider
from backend.tests.helpers import Scripted, make_bars, random_walk


def test_two_symbols_share_cash_at_half_weight():
    a = make_bars([100, 100, 100, 100])
    b = make_bars([50, 50, 50, 50])
    strat = Scripted({"A": [0.5, 0.5, 0.5, 0.5], "B": [0.5, 0.5, 0.5, 0.5]})
    res = run_backtest({"A": a, "B": b}, strat, 10_000, CostModel(0))
    shares = {s: res.signals[s]["shares"].iloc[-1] for s in "AB"}
    assert shares == {"A": 50, "B": 100}  # 5,000 each
    assert res.equity["cash"].iloc[-1] == pytest.approx(0)


def test_buys_capped_by_cash_never_borrow():
    a = make_bars([100] * 3)
    b = make_bars([100] * 3)
    strat = Scripted({"A": [0.8, 0.8, 0.8], "B": [0.8, 0.8, 0.8]})  # asks for 160%
    res = run_backtest({"A": a, "B": b}, strat, 10_000, CostModel(0))
    assert res.signals["A"]["shares"].iloc[-1] == 80
    assert res.signals["B"]["shares"].iloc[-1] == 20  # only what cash allows
    assert (res.equity["cash"] >= -1e-9).all()


def test_sells_before_buys_frees_cash_same_bar():
    a = make_bars([100] * 4)
    b = make_bars([100] * 4)
    # Bar 0: all in A. Bar 1 close: switch to all in B -> both orders fill at bar 2 open.
    strat = Scripted({"A": [1, 0, 0, 0], "B": [0, 1, 1, 1]})
    res = run_backtest({"A": a, "B": b}, strat, 10_000, CostModel(0))
    day2 = res.fills[res.fills["date"] == res.equity.index[2]]
    assert list(day2["side"]) == ["sell", "buy"]
    assert res.signals["B"]["shares"].iloc[-1] == 100


def test_symbols_with_different_calendars():
    a = make_bars([100] * 6)
    b = make_bars([50] * 3, start=a.index[3])  # starts later
    strat = Scripted({"A": [0.5] * 6, "B": [0.5] * 3})
    res = run_backtest({"A": a, "B": b}, strat, 10_000, CostModel(0))
    assert len(res.equity) == 6
    assert res.fills[res.fills["symbol"] == "B"]["date"].iloc[0] == b.index[1]


def intraday_bars(days=3, per_day=78, seed=0):
    rng = np.random.default_rng(seed)
    idx = []
    for d in pd.bdate_range("2024-01-02", periods=days):
        idx += list(
            pd.date_range(d + pd.Timedelta(hours=9, minutes=30), periods=per_day, freq="5min")
        )
    close = 100 * np.cumprod(1 + rng.normal(0, 0.001, len(idx)))
    df = make_bars(close, close)
    df.index = pd.DatetimeIndex(idx, name="date")
    return df


def test_flatten_at_session_end_sells_at_last_close_and_holds_nothing_overnight():
    bars = intraday_bars(days=3, per_day=6)
    res = run_backtest({"X": bars}, Scripted({"X": [1.0] * len(bars)}), 10_000, CostModel(5), True)
    sig = res.signals["X"]
    last_of_day = sig.groupby(sig.index.normalize()).tail(1)
    assert (last_of_day["shares"] == 0).all()
    exits = res.fills[res.fills["reason"] == "session_end"]
    assert len(exits) == 3
    first_exit = exits.iloc[0]
    assert first_exit["ref_price"] == bars["close"].iloc[5]
    assert first_exit["price"] == pytest.approx(bars["close"].iloc[5] * 0.9995)
    # Each day re-enters at the 2nd bar's open (decision at the 1st bar's close).
    entries = res.fills[res.fills["side"] == "buy"]
    assert list(entries["date"]) == [bars.index[1], bars.index[7], bars.index[13]]


def test_flatten_drops_order_that_would_fill_next_morning():
    bars = intraday_bars(days=2, per_day=4)
    targets = [0, 0, 0, 1, 0, 0, 0, 0]  # entry decided on the day's last bar only
    res = run_backtest({"X": bars}, Scripted({"X": targets}), 10_000, CostModel(0), True)
    assert res.fills.empty


def test_run_time_is_linear_in_bars():
    """10 years of 5-minute bars (~200k) must run in seconds, not minutes."""
    small = random_walk(20_000, seed=1, vol=0.001, freq="5min")
    big = random_walk(200_000, seed=1, vol=0.001, freq="5min")
    t0 = time.perf_counter()
    run_backtest({"X": small}, TrendRider())
    t_small = time.perf_counter() - t0
    t0 = time.perf_counter()
    run_backtest({"X": big}, TrendRider())
    t_big = time.perf_counter() - t0
    assert t_big < 60
    assert t_big < t_small * 25  # 10x the bars: ~10x the time, far from the 100x of O(n^2)
