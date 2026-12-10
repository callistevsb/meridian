"""Short positions in the engine, checked against hand-computed numbers."""

import pandas as pd
import pytest

from backend.backtest.engine import CostModel, run_backtest
from backend.tests.helpers import Scripted, make_bars


def test_short_entry_and_cover_hand_computed():
    # Decide short at bar 0's close, fill at bar 1 open (100); cover decided at
    # bar 2's close, fill at bar 3 open (90). 10 bps slippage per side.
    bars = make_bars([100, 100, 95, 90, 90])
    res = run_backtest({"X": bars}, Scripted({"X": [-0.5, -0.5, 0, 0, 0]}), 10_000, CostModel(10))
    sell_px = 100 * (1 - 0.001)
    qty = int(0.5 * 10_000 // sell_px)  # 50
    f = res.fills
    assert list(f["side"]) == ["sell", "buy"] and list(f["qty"]) == [qty, qty]
    cover_px = 90 * 1.001
    expected = 10_000 + qty * sell_px - qty * cover_px
    assert res.equity["equity"].iloc[-1] == pytest.approx(expected)
    t = res.trades.iloc[0]
    assert t["direction"] == "short"
    assert t["entry_price"] == pytest.approx(sell_px) and t["exit_price"] == pytest.approx(cover_px)
    assert t["pnl"] == pytest.approx(qty * (sell_px - cover_px))
    assert t["return_pct"] == pytest.approx((sell_px - cover_px) / sell_px * 100)


def test_short_loses_when_price_rises_and_equity_marks_to_market():
    bars = make_bars([100, 100, 110, 120])
    res = run_backtest({"X": bars}, Scripted({"X": [-0.5] * 4}), 10_000, CostModel(0))
    # 50 shares short from 100; at the last close (120) equity = 10,000 - 50 * 20.
    assert res.equity["equity"].iloc[-1] == pytest.approx(9_000)
    assert res.equity["invested"].iloc[-1] == pytest.approx(50 * 120)  # gross exposure
    assert res.equity["cash"].iloc[-1] == pytest.approx(15_000)
    t = res.trades.iloc[0]
    assert t["status"] == "open" and t["pnl"] == pytest.approx(-1_000)


def test_flip_long_to_short_makes_two_trades():
    bars = make_bars([100, 100, 100, 100, 100])
    res = run_backtest(
        {"X": bars}, Scripted({"X": [0.5, 0.5, -0.5, -0.5, -0.5]}), 10_000, CostModel(0)
    )
    assert list(res.fills["side"]) == ["buy", "sell", "sell"]
    assert list(res.trades["direction"]) == ["long", "short"]
    assert res.signals["X"]["shares"].iloc[-1] == -50


def test_session_end_covers_shorts():
    idx = pd.date_range("2024-01-02 09:30", periods=3, freq="5min").append(
        pd.date_range("2024-01-03 09:30", periods=3, freq="5min")
    )
    bars = make_bars([100, 100, 98, 100, 100, 100])
    bars.index = idx.rename("date")
    res = run_backtest({"X": bars}, Scripted({"X": [-0.5, -0.5, -0.5, 0, 0, 0]}), 10_000,
                       CostModel(0), flatten_at_session_end=True)  # fmt: skip
    cover = res.fills.iloc[-1]
    assert cover["side"] == "buy" and cover["reason"] == "session_end"
    assert cover["date"] == idx[2] and cover["ref_price"] == 98  # day-1 last close
    assert (res.signals["X"]["shares"].iloc[3:] == 0).all()


def test_long_only_results_unchanged_by_short_support():
    # A long-only run never creates negative shares or a short trade.
    bars = make_bars([100, 101, 102, 101, 103])
    res = run_backtest({"X": bars}, Scripted({"X": [1, 1, 0, 1, 1]}), 10_000, CostModel(5))
    assert (res.signals["X"]["shares"] >= 0).all()
    assert set(res.trades["direction"]) == {"long"}
