"""Opening Range Breakout rules on hand-built 5-minute days."""

from datetime import date, datetime

import numpy as np
import pandas as pd

from backend.backtest.engine import CostModel, run_backtest
from backend.strategies.opening_range_breakout import OpeningRangeBreakout


def day(d: str, closes, n_bars: int = 78) -> pd.DataFrame:
    """One session of 5-min bars from 09:30; bar i opens at the previous close.
    The first 6 bars (the range) span 99-101 unless `closes` says otherwise."""
    closes = list(closes) + [closes[-1]] * (n_bars - len(closes))
    idx = pd.date_range(f"{d} 09:30", periods=n_bars, freq="5min", name="date")
    c = np.asarray(closes, float)
    o = np.r_[100.0, c[:-1]]
    hi, lo = np.maximum(o, c) + 0.05, np.minimum(o, c) - 0.05
    hi[:6], lo[:6] = np.maximum(hi[:6], 101), np.minimum(lo[:6], 99)  # range 99-101
    return pd.DataFrame({"open": o, "high": hi, "low": lo, "close": c, "volume": 1.0}, index=idx)


RANGE = [100] * 6  # 09:30-09:55


def run(df, strategy=None, cash=100_000):
    return run_backtest({"X": df}, strategy or OpeningRangeBreakout(), cash, CostModel(0),
                        flatten_at_session_end=True)  # fmt: skip


def test_range_is_first_30_minutes():
    df = day("2024-03-04", RANGE + [100])
    df.iloc[6, df.columns.get_loc("high")] = 105  # 10:00 bar spikes but closes inside
    sig = run(df).signals["X"]
    assert sig["range_high"].iloc[5] == 101 and sig["range_low"].iloc[5] == 99
    assert sig["range_high"].iloc[-1] == 101  # bars from 10:00 on don't extend it


def test_long_breakout_on_bar_close_fills_next_open_and_flattens_at_close():
    df = day("2024-03-04", RANGE + [100.5, 101.5, 102])  # 10:05 bar closes above 101
    res = run(df)
    buy = res.fills.iloc[0]
    assert buy["side"] == "buy" and buy["date"] == df.index[8]  # 10:10 bar open
    assert buy["ref_price"] == 101.5  # = previous close
    assert buy["qty"] == int(0.5 * 100_000 // 101.5)
    last = res.fills.iloc[-1]
    assert last["reason"] == "session_end" and last["date"] == df.index[-1]


def test_short_breakout_and_stop_above_range_high():
    df = day("2024-03-04", RANGE + [98.5, 100, 101.5, 101.5])  # short, then close > 101
    res = run(df)
    f = res.fills
    assert list(f["side"]) == ["sell", "buy"]
    assert f.iloc[0]["date"] == df.index[7] and f.iloc[0]["ref_price"] == 98.5
    assert f.iloc[1]["date"] == df.index[9] and f.iloc[1]["reason"] == "signal"  # stop
    assert res.trades.iloc[0]["direction"] == "short"


def test_bar_inside_range_never_triggers():
    assert run(day("2024-03-04", RANGE + [100.9, 99.1, 100])).fills.empty


def test_one_trade_per_day_no_reentry_after_stop():
    df = day("2024-03-04", RANGE + [101.5, 98.5, 98.5, 101.5, 102, 98])
    res = run(df)
    assert len(res.trades) == 1 and res.trades.iloc[0]["direction"] == "long"


def test_no_reversal_from_long_stop_to_short():
    df = day("2024-03-04", RANGE + [101.5, 98.0, 97.0, 96.0])
    res = run(df)
    assert (res.signals["X"]["shares"] >= 0).all()


def test_no_entry_after_1500_bar_close():
    closes = RANGE + [100] * (66 - 6) + [102]  # bar 66 starts 15:00, closes 15:05
    assert run(day("2024-03-04", closes)).fills.empty
    closes = RANGE + [100] * (65 - 6) + [102]  # bar 65 starts 14:55, closes 15:00: allowed
    assert not run(day("2024-03-04", closes)).fills.empty


def test_early_close_day_entry_deadline_and_flatten_at_1255():
    closes = RANGE + [100] * (30 - 6) + [102]  # bar 30 starts 12:00, closes 12:05: too late
    df = day("2024-07-03", closes, n_bars=42)
    s = OpeningRangeBreakout(session_close={date(2024, 7, 3): datetime(2024, 7, 3, 13, 0)})
    assert run(df, s).fills.empty
    closes = RANGE + [100] * (29 - 6) + [102]  # bar 29 closes 12:00: allowed
    df = day("2024-07-03", closes, n_bars=42)
    s = OpeningRangeBreakout(session_close={date(2024, 7, 3): datetime(2024, 7, 3, 13, 0)})
    res = run(df, s)
    assert res.fills.iloc[-1]["date"] == df.index[-1]  # flattened on the 12:55 bar
    assert str(df.index[-1].time()) == "12:55:00"


def test_state_resets_each_day_and_nothing_held_overnight():
    d1 = day("2024-03-04", RANGE + [101.5])
    d2 = day("2024-03-05", RANGE + [98.5])
    res = run(pd.concat([d1, d2]))
    assert list(res.trades["direction"]) == ["long", "short"]
    eod = res.signals["X"].groupby(res.signals["X"].index.date)["shares"].last()
    assert (eod == 0).all()


def test_two_symbols_each_get_half():
    a = day("2024-03-04", RANGE + [101.5])
    b = day("2024-03-04", RANGE + [98.5])
    res = run_backtest({"A": a, "B": b}, OpeningRangeBreakout(), 100_000, CostModel(0),
                       flatten_at_session_end=True)  # fmt: skip
    first = res.fills.groupby("symbol").first()
    assert first.loc["A", "side"] == "buy" and first.loc["B", "side"] == "sell"
    assert res.equity["invested"].max() <= 100_000 * 1.01


def test_no_look_ahead():
    rng = np.random.default_rng(3)
    days = [day(str(d.date()), 100 + np.cumsum(rng.normal(0, 0.3, 78)))
            for d in pd.bdate_range("2024-03-04", periods=5)]  # fmt: skip
    df = pd.concat(days)
    k = 200
    alt = df.copy()
    alt.iloc[k:, :4] *= 1.1
    a, b = run(df), run(alt)
    cols = ["range_high", "range_low", "state", "target", "shares"]
    pd.testing.assert_frame_equal(a.signals["X"][cols].iloc[:k], b.signals["X"][cols].iloc[:k])
