"""Mean Reversion rules on hand-built price series."""

import numpy as np
import pandas as pd
import pytest

from backend.backtest.engine import CostModel, run_backtest
from backend.strategies.base import Bar, PortfolioView
from backend.strategies.mean_reversion import MeanReversion
from backend.tests.helpers import make_bars, random_walk

UPTREND = list(np.linspace(100, 140, 220))  # SMA(200) ends near 122, well below price


def bars_from_closes(closes) -> pd.DataFrame:
    closes = np.asarray(closes, dtype=float)
    opens = np.r_[closes[0], closes[:-1]]  # open = previous close
    return make_bars(opens, closes)


def run(closes, cash=100_000):
    return run_backtest({"X": bars_from_closes(closes)}, MeanReversion(), cash, CostModel(0))


def feed(strategy, closes_by_symbol, final_shares=None):
    """Call on_bar bar by bar with no holdings, then the last bar with `final_shares`."""
    n = len(next(iter(closes_by_symbol.values())))
    idx = pd.bdate_range("2020-01-01", periods=n)
    out = None
    for i in range(n):
        shares = final_shares if (final_shares and i == n - 1) else {}
        bars = {s: Bar(c[i], c[i], c[i], c[i], 1.0) for s, c in closes_by_symbol.items()}
        out = strategy.on_bar(idx[i], bars, PortfolioView(100_000, 100_000, shares))
    return out


def test_entry_after_two_down_days_above_sma_fills_next_open():
    closes = UPTREND + [139.5, 136, 135.9]  # RSI(2): 26.8, then 2.4 at the 136 close
    res = run(closes)
    sig = res.signals["X"]
    signal_bar = len(UPTREND) + 1  # the close of 136
    assert sig["entry"].iloc[signal_bar - 1] == 0.0
    assert sig["rsi2"].iloc[signal_bar] < 10
    assert sig["close"].iloc[signal_bar] > sig["sma200"].iloc[signal_bar]
    assert sig["entry"].iloc[signal_bar] == 1.0
    buy = res.fills.iloc[0]
    assert buy["date"] == sig.index[signal_bar + 1]
    assert buy["qty"] == int(0.2 * 100_000 // 136)  # 20% of equity at the 136 open


def test_exit_when_rsi_above_70_sells_next_open():
    closes = UPTREND + [139.5, 136, 135.9, 141, 141.5]
    res = run(closes)
    sig = res.signals["X"]
    exit_bar = len(UPTREND) + 3  # close of 141: RSI(2) 83.8 on day 2
    assert sig["rsi2"].iloc[exit_bar] > 70
    assert sig["held_days"].iloc[exit_bar] == 2
    assert sig["exit"].iloc[exit_bar] == 1.0
    sell = res.fills[res.fills["side"] == "sell"].iloc[0]
    assert sell["date"] == sig.index[exit_bar + 1]


def test_time_stop_sells_at_day_11_open():
    drift = list(131.9 - 0.1 * np.arange(14))  # keeps sliding: RSI(2) never recovers
    closes = UPTREND + [139.5, 136] + drift
    res = run(closes)
    sig = res.signals["X"]
    entry_fill = len(UPTREND) + 2  # day 1
    assert res.fills.iloc[0]["date"] == sig.index[entry_fill]
    assert sig["held_days"].iloc[entry_fill + 9] == 10
    assert sig["exit"].iloc[entry_fill + 9] == 1.0
    sell = res.fills[res.fills["side"] == "sell"].iloc[0]
    assert sell["date"] == sig.index[entry_fill + 10]  # day-11 open


def test_no_entry_below_sma200():
    down = list(np.linspace(140, 100, 220)) + [96, 92, 92.5]
    res = run(down)
    assert res.fills.empty
    assert res.signals["X"]["rsi2"].iloc[-2] < 10  # oversold, but the trend filter says no


def test_no_signal_before_200_bars():
    closes = list(np.linspace(100, 120, 150)) + [116, 112, 112.5]
    assert run(closes).fills.empty


def test_lowest_rsi_wins_when_more_signals_than_slots():
    drops = {f"S{k}": 1.0 + k for k in range(7)}  # bigger drop -> lower RSI(2)
    series = {s: UPTREND + [140 - d, 140 - 2 * d] for s, d in drops.items()}
    out = feed(MeanReversion(), series)
    entered = {s for s, d in out.items() if d.info["entry"] == 1.0}
    assert entered == {"S2", "S3", "S4", "S5", "S6"}  # the 5 lowest RSI(2)
    assert out["S0"].info["skipped_no_slot"] == 1.0
    assert all(out[s].target == 0.2 for s in entered)


def test_no_entry_when_all_slots_are_held():
    series = {"NEW": UPTREND + [136, 132]}
    held = {f"H{k}": 10 for k in range(5)}  # five positions in ETFs without a bar today
    out = feed(MeanReversion(), series, final_shares=held)
    assert out["NEW"].target == 0.0
    assert out["NEW"].info["skipped_no_slot"] == 1.0


def test_slot_freed_by_exit_is_reused_same_close():
    flat = UPTREND + [140, 140]
    series = {f"H{k}": flat for k in range(4)}
    series["EXIT"] = UPTREND + [136, 145]  # big up day: RSI(2) > 70
    series["NEW"] = UPTREND + [136, 132]  # oversold above SMA
    held = {f"H{k}": 10 for k in range(4)} | {"EXIT": 10}
    out = feed(MeanReversion(), series, final_shares=held)
    assert out["EXIT"].info["exit"] == 1.0 and out["EXIT"].target == 0.0
    assert out["NEW"].info["entry"] == 1.0 and out["NEW"].target == 0.2


def test_signal_while_holding_does_not_add():
    out = feed(MeanReversion(), {"X": UPTREND + [136, 132]}, final_shares={"X": 10})
    assert out["X"].target == 0.2  # keep holding
    assert out["X"].info["entry"] == 0.0


def test_never_more_than_five_positions_and_no_borrowing():
    universe = {f"E{k}": random_walk(900, seed=k, drift=0.0006, vol=0.013) for k in range(14)}
    res = run_backtest(universe, MeanReversion(), 100_000, CostModel(5))
    assert res.equity["positions"].max() <= 5
    assert (res.equity["cash"] >= -1e-6).all()
    assert len(res.trades) > 20  # the random walks do produce trades


def test_no_look_ahead_across_portfolio():
    universe = {f"E{k}": random_walk(700, seed=k, drift=0.0006, vol=0.013) for k in range(6)}
    base = run_backtest(universe, MeanReversion(), 100_000, CostModel(5))
    k = 500
    altered = {}
    for s, df in universe.items():
        df = df.copy()
        df.iloc[k:, :4] *= 0.7
        altered[s] = df
    alt = run_backtest(altered, MeanReversion(), 100_000, CostModel(5))
    for s in universe:
        cols = ["sma200", "rsi2", "target", "shares", "held_days"]
        pd.testing.assert_frame_equal(base.signals[s][cols].iloc[:k], alt.signals[s][cols].iloc[:k])
    pd.testing.assert_series_equal(base.equity["equity"].iloc[:k], alt.equity["equity"].iloc[:k])


@pytest.mark.parametrize("held", [0, 3])
def test_held_days_reset_after_exit(held):
    s = MeanReversion()
    closes = UPTREND[:5]
    for i, c in enumerate(closes):
        shares = {"X": 10} if i < held else {}
        s.on_bar(pd.Timestamp("2020-01-01") + pd.Timedelta(days=i), {"X": Bar(c, c, c, c, 1)},
                 PortfolioView(1, 1, shares))  # fmt: skip
    assert s._held_days["X"] == 0
