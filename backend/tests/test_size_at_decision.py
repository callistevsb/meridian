"""Engine option size_at_decision: quantities fixed at the decision bar's price."""

import pytest

from backend.backtest.engine import CostModel, run_backtest
from backend.tests.helpers import Scripted, make_bars

# Bar 0 closes at 100 (decision), bar 1 opens at 110 (fill).
BARS = make_bars([100, 110, 110, 110], closes=[100, 110, 110, 110])


def test_default_sizes_at_fill_price():
    res = run_backtest({"X": BARS}, Scripted({"X": [0.5] * 4}), 100_000, CostModel(0))
    assert res.fills["qty"].iloc[0] == 454  # floor(50,000 / 110)


def test_decision_sizing_uses_decision_price():
    res = run_backtest(
        {"X": BARS}, Scripted({"X": [0.5] * 4}), 100_000, CostModel(0), size_at_decision=True
    )
    f = res.fills.iloc[0]
    assert f["qty"] == 500 and f["price"] == 110  # floor(50,000 / 100), filled at 110


def test_decision_sizing_includes_slippage_in_the_divisor():
    res = run_backtest(
        {"X": BARS}, Scripted({"X": [0.5] * 4}), 100_000, CostModel(10), size_at_decision=True
    )
    assert res.fills["qty"].iloc[0] == int(50_000 // (100 * 1.001))  # 499


def test_decision_sizing_still_capped_by_cash_at_fill():
    res = run_backtest(
        {"X": BARS}, Scripted({"X": [1.0] * 4}), 100_000, CostModel(0), size_at_decision=True
    )
    assert res.fills["qty"].iloc[0] == 909  # wanted 1,000; cash buys floor(100,000 / 110)


def test_decision_sizing_partial_sell():
    # Buy 50% at decision 100 -> 500 shares at 110 open; then cut to 20% decided at
    # bar 1's close (110): equity = 45,000 + 500*110 = 100,000 -> keep floor(20,000/110).
    res = run_backtest(
        {"X": BARS},
        Scripted({"X": [0.5, 0.2, 0.2, 0.2]}),
        100_000,
        CostModel(0),
        size_at_decision=True,
    )
    sell = res.fills.iloc[1]
    assert sell["side"] == "sell" and sell["qty"] == 500 - 181


def test_decision_sizing_rejects_shorts():
    with pytest.raises(ValueError, match="long positions only"):
        run_backtest({"X": BARS}, Scripted({"X": [-0.5] * 4}), size_at_decision=True)
