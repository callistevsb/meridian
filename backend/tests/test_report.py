"""Before/after costs, cost sweep, break-even, and the year-by-year table."""

import pytest

from backend.backtest.engine import CostModel, run_backtest
from backend.backtest.metrics import compute_metrics, yearly_table
from backend.backtest.report import breakeven_bps, cost_sweep, gross_and_net
from backend.tests.helpers import Scripted, make_bars, random_walk


def flip_flop(n):
    """In and out every 2 bars: many trades, so costs matter."""
    return lambda: Scripted({"X": [float((i // 2) % 2) for i in range(n)]})


def test_gross_has_no_costs_and_beats_net():
    bars = {"X": random_walk(300, seed=5)}
    gross, net = gross_and_net(bars, flip_flop(300), CostModel(5))
    assert gross.total_costs == 0
    assert net.total_costs > 0
    assert gross.equity["equity"].iloc[-1] > net.equity["equity"].iloc[-1]


def test_cost_sweep_is_monotonic():
    bars = {"X": random_walk(300, seed=5)}
    sweep = cost_sweep(bars, flip_flop(300))
    assert list(sweep.index) == [0, 2, 5, 10, 20]
    assert sweep["total_return_pct"].is_monotonic_decreasing
    assert sweep["total_costs"].iloc[0] == 0


def test_breakeven_on_a_known_case():
    # Buy at 100, sell at 101 once: +1% gross. Slippage s per side:
    # 100(1+s) -> 101(1-s) breaks even at s = 1/201 = 49.75 bps.
    bars = {"X": make_bars([100, 100, 101, 101, 101])}
    make = lambda: Scripted({"X": [1, 1, 0, 0, 0]})  # noqa: E731
    assert breakeven_bps(bars, make, tol=0.01) == pytest.approx(49.75, abs=0.1)


def test_breakeven_none_when_losing_before_costs():
    bars = {"X": make_bars([100, 100, 99, 99, 99])}
    assert breakeven_bps(bars, lambda: Scripted({"X": [1, 1, 0, 0, 0]})) is None


def test_yearly_returns_compound_to_total():
    bars = {"X": random_walk(800, seed=2)}
    res = run_backtest(bars, Scripted({"X": [1.0] * 800}), 100_000)
    yt = yearly_table(res)
    compounded = (1 + yt["return_pct"] / 100).prod() - 1
    assert compounded * 100 == pytest.approx(compute_metrics(res)["total_return_pct"])
    assert yt["trades_opened"].sum() == len(res.trades)


def test_metrics_full_list_present():
    res = run_backtest({"X": random_walk(300, seed=1)}, flip_flop(300)())
    m = compute_metrics(res)
    for key in [
        "cagr_pct", "volatility_pct", "sharpe", "sortino", "max_drawdown_pct",
        "max_drawdown_days", "win_rate_pct", "avg_win", "avg_loss", "trades",
        "turnover_per_year", "exposure_pct", "total_costs",
    ]:  # fmt: skip
        assert key in m
    assert m["exposure_pct"] == pytest.approx(50, abs=3)
