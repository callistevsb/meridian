"""Trend following: hand-built series and the engine's monthly rebalance."""

import numpy as np
import pandas as pd
import pytest

from backend.backtest.engine import CostModel, run_backtest
from backend.strategies.base import Bar, PortfolioView
from backend.strategies.trend_following import TrendFollowing, month_ends
from backend.tests.helpers import Scripted, make_bars

VIEW = PortfolioView(0.0, 0.0, {})


def feed(strat, closes, days):
    out = []
    for d, c in zip(days, closes, strict=True):
        out.append(strat.on_bar(pd.Timestamp(d), {"X": Bar(c, c, c, c, 0)}, VIEW))
    return out


def test_month_ends_from_trading_days():
    days = pd.bdate_range("2024-01-01", "2024-03-31")
    assert sorted(month_ends(days)) == [
        pd.Timestamp(x).date() for x in ["2024-01-31", "2024-02-29", "2024-03-29"]
    ]


def test_decides_only_on_month_ends_with_a_12_month_return():
    days = pd.bdate_range("2024-01-01", periods=300)
    ends = month_ends(days)
    strat = TrendFollowing(lookback=252, month_ends=ends)
    closes = np.linspace(100, 130, 300)  # rising: 12-month return > 0
    out = feed(strat, closes, days)
    for d, o in zip(days, out, strict=True):
        if d.date() not in ends:
            assert o == {}
    first = next(i for i, o in enumerate(out) if o and o["X"].target > 0)
    assert first >= 252  # needs 253 closes
    assert out[first]["X"].info["ret12m"] == pytest.approx(closes[first] / closes[first - 252] - 1)
    assert out[first]["X"].target == pytest.approx(1 / 8) and out[first]["X"].rebalance


def test_flat_when_12_month_return_not_positive():
    days = pd.bdate_range("2024-01-01", periods=300)
    strat = TrendFollowing(lookback=252, month_ends=month_ends(days))
    closes = np.linspace(130, 100, 300)  # falling
    decided = [o for o in feed(strat, closes, days) if o]
    assert decided and all(o["X"].target == 0 for o in decided)


def test_uses_exactly_252_days_back_no_look_ahead():
    days = pd.bdate_range("2024-01-01", periods=254)
    end = days[252].date()
    strat = TrendFollowing(lookback=252, month_ends={end})
    closes = [100.0] + [50.0] * 251 + [100.5, 1.0]  # day 252: +0.5% vs day 0; day 253 crashes
    out = feed(strat, closes, days)
    assert out[252]["X"].target == pytest.approx(1 / 8)  # decided before the crash existed


def test_benchmark_modes():
    days = pd.bdate_range("2024-01-01", periods=300)
    ends = month_ends(days)
    ew = TrendFollowing(use_filter=False, month_ends=ends)
    out = [o for o in feed(ew, np.linspace(130, 100, 300), days) if o]
    assert all(o["X"].target == pytest.approx(1 / 8) for o in out)
    sixty = TrendFollowing(use_filter=False, weights={"SPY": 0.6, "IEF": 0.4}, month_ends=ends)
    d = days[-1] if days[-1].date() in ends else max(pd.Timestamp(x) for x in ends)
    res = sixty.on_bar(d, {"SPY": Bar(1, 1, 1, 1, 0), "IEF": Bar(1, 1, 1, 1, 0)}, VIEW)
    assert res["SPY"].target == 0.6 and res["IEF"].target == 0.4


# ---- engine: rebalance an unchanged target


class Rebal(Scripted):
    def on_bar(self, ts, bars, portfolio):
        from backend.strategies.base import Decision

        out = super().on_bar(ts, bars, portfolio)
        return {s: Decision(d.target, d.info, True) for s, d in out.items()}


def test_engine_rebalances_unchanged_target_down_and_up():
    # Two symbols at 50% each. A doubles, so at the next rebalance A is sold down
    # and B bought up, both back to 50% of equity at the opens.
    a = make_bars([100, 100, 200, 200, 200])
    b = make_bars([100, 100, 100, 100, 100])
    strat = Rebal({"A": [0.5] * 5, "B": [0.5] * 5})
    res = run_backtest({"A": a, "B": b}, strat, 10_000, CostModel(0))
    f = res.fills
    day1 = f[f["date"] == a.index[1]]
    assert set(zip(day1["symbol"], day1["qty"], strict=True)) == {("A", 50), ("B", 50)}
    # Bar 2 open: A=200 -> equity 15,000; A target 7,500 -> keep 37, sell 13; B buy 25.
    day2 = f[f["date"] == a.index[2]]
    got = set(zip(day2["symbol"], day2["side"], day2["qty"], strict=True))
    assert got == {("A", "sell", 13), ("B", "buy", 25)}


def test_engine_without_rebalance_flag_does_not_trade_unchanged_target():
    a = make_bars([100, 100, 200, 200, 200])
    res = run_backtest({"A": a}, Scripted({"A": [0.5] * 5}), 10_000, CostModel(0))
    assert len(res.fills) == 1
