from dataclasses import dataclass

import numpy as np
import pandas as pd
import pytest

from backend.backtest.engine import CostModel, run_backtest
from backend.backtest.metrics import compute_metrics, max_drawdown
from backend.strategies.base import Decision
from backend.strategies.trend_rider import BuyAndHold, TrendRider, ema


def make_bars(opens, closes=None, start="2024-01-01") -> pd.DataFrame:
    opens = np.asarray(opens, dtype=float)
    closes = opens if closes is None else np.asarray(closes, dtype=float)
    idx = pd.bdate_range(start, periods=len(opens), name="date")
    return pd.DataFrame(
        {
            "open": opens,
            "high": np.maximum(opens, closes) + 1,
            "low": np.minimum(opens, closes) - 1,
            "close": closes,
            "volume": 1000.0,
        },
        index=idx,
    )


@dataclass
class Scripted:
    """Returns a fixed list of targets, one per bar, to test the engine alone."""

    targets: list
    name: str = "scripted"

    def decide(self, history):
        return Decision(self.targets[len(history) - 1])


# ---------- Engine mechanics, checked against hand arithmetic ----------


def test_round_trip_matches_hand_calculation():
    # bar:      0    1    2    3    4
    opens = [100, 100, 110, 120, 125]
    targets = [1, 1, 0, 0, 0]  # long decided at bar 0 close, exit decided at bar 2 close
    res = run_backtest(make_bars(opens), Scripted(targets), 100_000, CostModel(slippage_bps=5))

    # Buy at bar 1 open: 100 * 1.0005 = 100.05; floor(100000 / 100.05) = 999 shares
    buy = res.fills.iloc[0]
    assert buy["date"] == res.bars.index[1]
    assert buy["price"] == pytest.approx(100.05)
    assert buy["qty"] == 999
    # Sell at bar 3 open: 120 * 0.9995 = 119.94
    sell = res.fills.iloc[1]
    assert sell["date"] == res.bars.index[3]
    assert sell["price"] == pytest.approx(119.94)

    cash_after = 100_000 - 999 * 100.05 + 999 * 119.94
    assert res.bars["equity"].iloc[-1] == pytest.approx(cash_after)

    trade = res.trades.iloc[0]
    assert trade["pnl"] == pytest.approx(999 * (119.94 - 100.05))
    assert trade["bars_held"] == 2
    assert trade["status"] == "closed"


def test_commission_is_charged_per_order():
    opens = [100, 100, 100, 100]
    res = run_backtest(
        make_bars(opens),
        Scripted([1, 0, 0, 0]),
        10_000,
        CostModel(slippage_bps=0, commission_per_order=1.0),
    )
    # Budget 10000 - 1 commission -> 99 shares; buy + sell at 100 cost only $2.
    assert res.fills.iloc[0]["qty"] == 99
    assert res.bars["equity"].iloc[-1] == pytest.approx(10_000 - 2)


def test_signal_on_last_bar_is_ignored_and_open_trade_marked():
    res = run_backtest(make_bars([100, 100, 105]), Scripted([1, 1, 0]), 1_000, CostModel(0))
    assert list(res.fills["side"]) == ["buy"]
    assert res.trades.iloc[0]["status"] == "open"
    assert res.trades.iloc[0]["exit_price"] == 105


def test_cash_never_negative():
    rng = np.random.default_rng(0)
    opens = 100 * np.cumprod(1 + rng.normal(0, 0.02, 300))
    targets = list((np.arange(300) // 7) % 2)
    res = run_backtest(make_bars(opens), Scripted(targets), 50_000)
    assert (res.bars["cash"] >= -1e-9).all()


# ---------- Trend Rider ----------


def test_ema_matches_spreadsheet_recursion():
    closes = pd.Series([10.0, 11, 12, 11, 13, 14, 13, 15])
    alpha = 2 / (3 + 1)
    expected = [closes[0]]
    for c in closes[1:]:
        expected.append(alpha * c + (1 - alpha) * expected[-1])
    assert np.allclose(ema(closes, 3), expected)


def test_trend_rider_flat_during_warmup_then_follows_ema():
    # Long uptrend: EMA20 > EMA50 throughout, but nothing before 50 bars of history.
    bars = make_bars(np.linspace(100, 200, 80))
    s = TrendRider()
    assert s.decide(bars.iloc[:49]).target == 0.0
    assert s.decide(bars.iloc[:50]).target == 1.0
    # A sharp downtrend flips EMA20 below EMA50 -> flat.
    down = make_bars(np.r_[np.linspace(100, 200, 60), np.linspace(200, 100, 60)])
    assert s.decide(down).target == 0.0


def test_no_look_ahead():
    """Changing future bars must not change any decision or position before them."""
    rng = np.random.default_rng(42)
    prices = 100 * np.cumprod(1 + rng.normal(0.0005, 0.015, 400))
    base = run_backtest(make_bars(prices), TrendRider())

    k = 250
    altered = prices.copy()
    altered[k:] = altered[k:] * 0.5  # crash everything from bar k on
    alt = run_backtest(make_bars(altered), TrendRider())

    cols = ["target", "ema20", "ema50", "shares"]
    pd.testing.assert_frame_equal(base.bars[cols].iloc[:k], alt.bars[cols].iloc[:k])
    # Bar k's own shares come from a decision at bar k-1, so they must match too.
    assert base.bars["shares"].iloc[k] == alt.bars["shares"].iloc[k]


def test_buy_and_hold_buys_at_second_bar_and_holds():
    res = run_backtest(make_bars([100, 100, 110, 120]), BuyAndHold(), 1_000, CostModel(0))
    assert len(res.fills) == 1
    assert res.fills.iloc[0]["date"] == res.bars.index[1]
    assert res.bars["shares"].iloc[-1] == 10


# ---------- Metrics ----------


def test_max_drawdown_and_length():
    eq = pd.Series([100, 120, 90, 100, 130, 125])
    mdd, length = max_drawdown(eq)
    assert mdd == pytest.approx(90 / 120 - 1)
    assert length == 2  # bars 2 and 3 below the 120 peak


def test_metrics_on_known_growth():
    # One year of +10% then flat: CAGR close to 10%.
    opens = [100] * 2 + [110] * 252
    bars = make_bars(opens)
    bars.index = pd.date_range("2023-01-02", periods=len(bars), freq="D")[: len(bars)]
    res = run_backtest(bars, Scripted([1] * len(bars)), 1_000, CostModel(0))
    m = compute_metrics(res)
    assert m["trades"] == 1
    assert m["total_return_pct"] == pytest.approx(10.0)
    assert m["max_drawdown_pct"] == 0.0
