"""Close-entry Mean Reversion: hand-built series, small SMA so the numbers stay checkable."""

from datetime import date, datetime

import pandas as pd
import pytest

from backend.backtest.engine import CostModel, run_backtest
from backend.strategies.mean_reversion_close import MeanReversionClose, close_entry_bars


def two_bar_days(signal_prices, closes, start="2024-01-02"):
    """Decision bar at 15:45 (price = signal price; None = no bar) + close bar at 16:00."""
    days = pd.bdate_range(start, periods=len(closes))
    rows = []
    for d, p, c in zip(days, signal_prices, closes, strict=True):
        if p is not None:
            rows.append((d + pd.Timedelta("15:45:00"), p, p, p, p, 0.0))
        rows.append((d + pd.Timedelta("16:00:00"), c, c, c, c, 0.0))
    return pd.DataFrame(rows, columns=["ts", "open", "high", "low", "close", "volume"]).set_index(
        "ts"
    )


def run(bars, **kw):
    # Loose thresholds so a short hand-built series can trigger them; the RSI/SMA
    # threshold logic itself is shared with the next-open version and tested there.
    params = {"sma_period": 3, "entry_rsi": 65.0, "exit_rsi": 90.0, **kw}
    strat = MeanReversionClose(**params)
    return run_backtest({"X": bars}, strat, 100_000, CostModel(0), size_at_decision=True), strat


# Zigzag history 100, 140, 130, 150. Day 4 at 3:45 the price is 141:
#   SMA3 peek = (130 + 150 + 141) / 3 = 140.33 < 141 -> trend filter passes
#   RSI(2): changes +40, -10 -> avg gain 20, loss 5; +20 -> 20, 2.5;
#   peek -9 -> gain 10, loss 5.75 -> RSI = 100 - 100 / (1 + 10 / 5.75) = 63.5 < 65
HIST = [100, 140, 130, 150]
DAYS = pd.bdate_range("2024-01-02", periods=20)


def at_close(i):
    return DAYS[i] + pd.Timedelta("16:00:00")


def test_buys_at_the_signal_days_close_sized_at_345_price():
    res, _ = run(two_bar_days(HIST + [141, 140], HIST + [140, 140]))
    buy = res.fills.iloc[0]
    assert buy["side"] == "buy" and buy["date"] == at_close(4)
    assert buy["ref_price"] == 140  # filled at the official close
    assert buy["qty"] == int(0.2 * 100_000 // 141)  # sized at the 3:45 price: 141


def test_signal_on_close_but_not_at_345_does_nothing():
    # 3:45 price 152 (RSI high, no signal); the 140 close would have signalled.
    res, _ = run(two_bar_days(HIST + [152, 200], HIST + [140, 200]))
    assert res.fills.empty


def test_345_price_never_enters_history():
    _, strat = run(two_bar_days(HIST + [999, 140], HIST + [124, 140]))
    sma, rsi = strat._ind["X"]
    assert list(sma.window) == [150, 124, 140]
    assert rsi.prev == 140


def test_exit_on_rsi_sells_same_days_close():
    # After the day-4 close (140): gain 10, loss 6.25. Day 5 at 3:45 = 200:
    # gain (10 + 60) / 2 = 35, loss 3.125 -> RSI 91.8 > 90 -> sell at day 5's close (199).
    res, _ = run(two_bar_days(HIST + [141, 200, 199], HIST + [140, 199, 199]))
    sell = res.fills.iloc[1]
    assert sell["side"] == "sell" and sell["date"] == at_close(5)
    assert sell["ref_price"] == 199
    assert res.trades.iloc[0]["pnl"] == pytest.approx(141 * (199 - 140))


def test_time_stop_sells_at_day_10_close():
    # Flat at 140 after entry: gains and losses both halve each day, RSI stays ~63,
    # never above 90, and 140 is not above SMA3 (140), so no re-entry either.
    flat = [140] * 12
    res, strat = run(two_bar_days(HIST + [141] + flat, HIST + [140] + flat))
    sells = res.fills[res.fills["side"] == "sell"]
    assert len(sells) == 1
    assert sells.iloc[0]["date"] == at_close(4 + 10)  # bought day 4, 10 full days held
    assert res.signals["X"].loc[at_close(4 + 10) - pd.Timedelta("00:15:00"), "held_days"] == 10


def test_missing_345_bar_no_decision_but_close_still_stored():
    # Day 4 would signal at 141 (see HIST), but there is no 3:45 bar that day.
    res, strat = run(two_bar_days(HIST + [None, 160], HIST + [140, 160]))
    assert res.fills.empty
    assert list(strat._ind["X"][0].window) == [150, 140, 160]


def test_close_entry_bars_signal_time_and_early_close():
    daily = pd.DataFrame(
        {"open": [1.0, 1.0], "high": 1.0, "low": 1.0, "close": [50.0, 60.0], "volume": 1.0},
        index=pd.DatetimeIndex(["2024-07-02", "2024-07-03"]),
    )
    idx = pd.DatetimeIndex(
        ["2024-07-02 15:35", "2024-07-02 15:40", "2024-07-02 15:45", "2024-07-02 15:55",
         "2024-07-03 12:35", "2024-07-03 12:40", "2024-07-03 12:45"]
    )  # fmt: skip
    m5 = pd.DataFrame({"close": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0]}, index=idx)
    closes = {date(2024, 7, 3): datetime(2024, 7, 3, 13, 0)}  # early close
    out = close_entry_bars(daily, m5, closes)
    assert list(out.index) == [
        pd.Timestamp("2024-07-02 15:45"), pd.Timestamp("2024-07-02 16:00"),
        pd.Timestamp("2024-07-03 12:45"), pd.Timestamp("2024-07-03 13:00"),
    ]  # fmt: skip
    assert list(out["close"]) == [2.0, 50.0, 6.0, 60.0]  # 15:40 bar ends 15:45; 12:40 bar


def test_close_entry_bars_falls_back_to_earlier_bar_or_skips():
    daily = pd.DataFrame(
        {"open": 1.0, "high": 1.0, "low": 1.0, "close": [50.0, 60.0], "volume": 1.0},
        index=pd.DatetimeIndex(["2024-01-02", "2024-01-03"]),
    )
    idx = pd.DatetimeIndex(["2024-01-02 14:00", "2024-01-03 15:50"])  # late bar only on day 2
    m5 = pd.DataFrame({"close": [9.0, 8.0]}, index=idx)
    out = close_entry_bars(daily, m5, {})
    assert list(out.index) == [
        pd.Timestamp("2024-01-02 15:45"), pd.Timestamp("2024-01-02 16:00"),
        pd.Timestamp("2024-01-03 16:00"),
    ]  # fmt: skip
    assert out["close"].iloc[0] == 9.0
