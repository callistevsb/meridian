"""Engine mechanics on one symbol, checked against hand arithmetic (ported from Phase 1)."""

import numpy as np
import pandas as pd
import pytest

from backend.backtest.engine import CostModel, run_backtest
from backend.backtest.metrics import compute_metrics, max_drawdown
from backend.strategies.trend_rider import BuyAndHold, TrendRider
from backend.tests.helpers import Scripted, make_bars, random_walk


def run1(opens, targets, cash=100_000, costs=None, closes=None):
    return run_backtest(
        {"X": make_bars(opens, closes)}, Scripted({"X": targets}), cash, costs or CostModel(0)
    )


def test_round_trip_matches_hand_calculation():
    # bar:      0    1    2    3    4
    opens = [100, 100, 110, 120, 125]
    res = run1(opens, [1, 1, 0, 0, 0], costs=CostModel(slippage_bps=5))

    buy, sell = res.fills.iloc[0], res.fills.iloc[1]
    assert buy["date"] == res.equity.index[1]
    assert buy["price"] == pytest.approx(100.05)  # 100 * 1.0005
    assert buy["qty"] == 999  # floor(100000 / 100.05)
    assert sell["date"] == res.equity.index[3]
    assert sell["price"] == pytest.approx(119.94)  # 120 * 0.9995

    cash_after = 100_000 - 999 * 100.05 + 999 * 119.94
    assert res.equity["equity"].iloc[-1] == pytest.approx(cash_after)
    trade = res.trades.iloc[0]
    assert trade["pnl"] == pytest.approx(999 * (119.94 - 100.05))
    assert trade["bars_held"] == 2
    assert trade["status"] == "closed"
    # Slippage paid: 999 * 0.05 on the buy + 999 * 0.06 on the sell
    assert res.total_costs == pytest.approx(999 * 0.05 + 999 * 0.06)


def test_commission_is_charged_per_order():
    res = run1([100] * 4, [1, 0, 0, 0], cash=10_000, costs=CostModel(0, commission_per_order=1.0))
    assert res.fills.iloc[0]["qty"] == 99  # (10000 - 1) / 100
    assert res.equity["equity"].iloc[-1] == pytest.approx(10_000 - 2)
    assert res.trades.iloc[0]["pnl"] == pytest.approx(-2)


def test_signal_on_last_bar_is_ignored_and_open_trade_marked():
    res = run1([100, 100, 105], [1, 1, 0], cash=1_000)
    assert list(res.fills["side"]) == ["buy"]
    assert res.trades.iloc[0]["status"] == "open"
    assert res.trades.iloc[0]["exit_price"] == 105


def test_cash_never_negative():
    bars = random_walk(300)
    targets = list((np.arange(300) // 7) % 2 * 1.0)
    res = run_backtest({"X": bars}, Scripted({"X": targets}), 50_000)
    assert (res.equity["cash"] >= -1e-9).all()


def test_trend_rider_flat_during_warmup_then_follows_ema():
    s = TrendRider()
    up = make_bars(np.linspace(100, 200, 80))
    decisions = [s.on_bar(ts, {"X": _bar(r)}, None)["X"].target for ts, r in up.iterrows()]
    assert decisions[48] == 0.0  # 49 bars seen
    assert decisions[49] == 1.0  # 50 bars seen

    s2 = TrendRider()
    down = make_bars(np.r_[np.linspace(100, 200, 60), np.linspace(200, 100, 60)])
    last = [s2.on_bar(ts, {"X": _bar(r)}, None)["X"] for ts, r in down.iterrows()][-1]
    assert last.target == 0.0


def _bar(row):
    from backend.strategies.base import Bar

    return Bar(row.open, row.high, row.low, row.close, row.volume)


def test_no_look_ahead():
    """Changing future bars must not change any decision or position before them."""
    bars = random_walk(400, seed=42)
    base = run_backtest({"X": bars}, TrendRider())
    k = 250
    altered = bars.copy()
    altered.iloc[k:, :4] *= 0.5  # crash everything from bar k on
    alt = run_backtest({"X": altered}, TrendRider())

    cols = ["target", "ema20", "ema50", "shares"]
    a, b = base.signals["X"][cols], alt.signals["X"][cols]
    pd.testing.assert_frame_equal(a.iloc[:k], b.iloc[:k])
    # Bar k's shares come from a decision at bar k-1, so they must match too.
    assert a["shares"].iloc[k] == b["shares"].iloc[k]


def test_buy_and_hold_buys_at_second_bar_and_holds():
    res = run_backtest({"X": make_bars([100, 100, 110, 120])}, BuyAndHold(), 1_000, CostModel(0))
    assert len(res.fills) == 1
    assert res.fills.iloc[0]["date"] == res.equity.index[1]
    assert res.signals["X"]["shares"].iloc[-1] == 10


def test_max_drawdown_and_length():
    mdd, length = max_drawdown(pd.Series([100, 120, 90, 100, 130, 125]))
    assert mdd == pytest.approx(90 / 120 - 1)
    assert length == 2


def test_metrics_on_known_growth():
    bars = make_bars([100] * 2 + [110] * 252, freq="D", start="2023-01-02")
    res = run_backtest({"X": bars}, Scripted({"X": [1] * len(bars)}), 1_000, CostModel(0))
    m = compute_metrics(res)
    assert m["trades"] == 1
    assert m["total_return_pct"] == pytest.approx(10.0)
    assert m["max_drawdown_pct"] == 0.0
