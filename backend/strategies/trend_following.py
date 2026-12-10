"""Trend following across asset classes: rules approved 2026-12-10 in
research/trend-following-cross-asset.md.

On the last trading day of each month, at the close, per ETF:
- 12-month return = close today / close 252 trading days ago - 1
- in trend (> 0) -> target 1/8 of equity; otherwise 0 (its share stays in cash)
- every holding is reset to its target (rebalance), filled at the next open.
Long or flat, never short. Nothing happens on other days.

The same class with `use_filter=False` is the equal-weight benchmark (always 1/8,
rebalanced monthly), and with `weights={"SPY": 0.6, "IEF": 0.4}` the 60/40 one.

Month ends come from the exchange calendar (known in advance), passed in as
`month_ends`, so deciding "today is the last trading day" uses no future data.
"""

from collections import deque
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date

import pandas as pd

from backend.strategies.base import Bar, Decision, PortfolioView

ASSETS = ["SPY", "EFA", "EEM", "IEF", "TLT", "GLD", "DBC", "VNQ"]


def month_ends(days) -> set[date]:
    """Last trading day of each month from a list of trading days."""
    s = pd.Series(pd.to_datetime(sorted(days)))
    return set(s.groupby([s.dt.year, s.dt.month]).max().dt.date)


@dataclass
class TrendFollowing:
    lookback: int = 252
    weight: float = 1 / 8
    use_filter: bool = True
    weights: dict[str, float] | None = None  # fixed weights (benchmarks); else `weight` each
    name: str = "trend_following"
    min_history: int = 253  # closes needed for the first 12-month return
    monthly: bool = True  # tells the runner to start at the first possible month end
    month_ends: set[date] = field(default_factory=set, repr=False)
    _closes: dict[str, deque] = field(default_factory=dict, repr=False)

    def on_bar(
        self, ts: pd.Timestamp, bars: Mapping[str, Bar], portfolio: PortfolioView
    ) -> dict[str, Decision]:
        for s, bar in bars.items():
            self._closes.setdefault(s, deque(maxlen=self.lookback + 1)).append(bar.close)
        if ts.date() not in self.month_ends:
            return {}
        out = {}
        for s in bars:
            w = self.weights.get(s, 0.0) if self.weights is not None else self.weight
            h = self._closes[s]
            ret = h[-1] / h[0] - 1 if len(h) == self.lookback + 1 else None
            if self.use_filter:
                target = w if ret is not None and ret > 0 else 0.0
            else:
                target = w
            out[s] = Decision(target, {"ret12m": ret, "in_trend": float(target > 0)}, True)
        return out
