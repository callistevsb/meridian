"""Before/after-costs reporting and cost sensitivity.

Strategies keep running state, so every run needs a fresh instance: these
helpers take a `make_strategy` function rather than a strategy object.

- gross_and_net: the same strategy run with zero costs and with the chosen costs.
- cost_sweep: metrics at several slippage levels (bps per side).
- breakeven_bps: the slippage per side at which total return falls to zero,
  found by bisection. It answers "how wrong can the cost estimate be before the
  strategy stops making money?"
"""

from collections.abc import Callable

import pandas as pd

from backend.backtest.engine import ZERO_COSTS, CostModel, Result, run_backtest
from backend.backtest.metrics import compute_metrics
from backend.strategies.base import Strategy

SWEEP_BPS = (0.0, 2.0, 5.0, 10.0, 20.0)


def gross_and_net(
    bars, make_strategy: Callable[[], Strategy], costs: CostModel, **kwargs
) -> tuple[Result, Result]:
    gross = run_backtest(bars, make_strategy(), costs=ZERO_COSTS, **kwargs)
    net = run_backtest(bars, make_strategy(), costs=costs, **kwargs)
    return gross, net


def cost_sweep(
    bars,
    make_strategy: Callable[[], Strategy],
    bps_levels=SWEEP_BPS,
    commission: float = 0.0,
    **kwargs,
) -> pd.DataFrame:
    rows = []
    for bps in bps_levels:
        res = run_backtest(bars, make_strategy(), costs=CostModel(bps, commission), **kwargs)
        m = compute_metrics(res)
        rows.append(
            {
                "slippage_bps_per_side": bps,
                "total_return_pct": m["total_return_pct"],
                "cagr_pct": m["cagr_pct"],
                "sharpe": m["sharpe"],
                "max_drawdown_pct": m["max_drawdown_pct"],
                "total_costs": m["total_costs"],
            }
        )
    return pd.DataFrame(rows).set_index("slippage_bps_per_side")


def breakeven_bps(
    bars,
    make_strategy: Callable[[], Strategy],
    commission: float = 0.0,
    high: float = 200.0,
    tol: float = 0.1,
    **kwargs,
) -> float | None:
    """Slippage per side (bps) where total return reaches 0.
    None if the strategy loses money even with zero slippage;
    `high` if it is still profitable at `high` bps."""

    def total_return(bps: float) -> float:
        res = run_backtest(bars, make_strategy(), costs=CostModel(bps, commission), **kwargs)
        return float(res.equity["equity"].iloc[-1] / res.initial_cash - 1)

    if total_return(0.0) <= 0:
        return None
    if total_return(high) > 0:
        return high
    lo, hi = 0.0, high
    while hi - lo > tol:
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if total_return(mid) > 0 else (lo, mid)
    return round((lo + hi) / 2, 1)
