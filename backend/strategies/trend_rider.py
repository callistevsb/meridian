"""Trend Rider v0 (frozen baseline): EMA 20/50, long or flat, no stop.

Rule, per symbol: after a 50-bar warm-up, hold `weight` of equity while
EMA(20) > EMA(50) at the close, otherwise flat. With one symbol and weight 1.0
this is exactly the Phase 1 strategy that passed the hand check; a regression
test holds it to the same trades.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field

import pandas as pd

from backend.strategies.base import Bar, Decision, PortfolioView
from backend.strategies.indicators import EMA


@dataclass
class TrendRider:
    fast: int = 20
    slow: int = 50
    weight: float = 1.0
    name: str = "trend_rider"
    _state: dict[str, tuple[EMA, EMA]] = field(default_factory=dict, repr=False)

    def on_bar(
        self, ts: pd.Timestamp, bars: Mapping[str, Bar], portfolio: PortfolioView
    ) -> dict[str, Decision]:
        out = {}
        for symbol, bar in bars.items():
            fast, slow = self._state.setdefault(symbol, (EMA(self.fast), EMA(self.slow)))
            f, s = fast.update(bar.close), slow.update(bar.close)
            warmed_up = slow.count >= self.slow
            target = self.weight if warmed_up and f > s else 0.0
            out[symbol] = Decision(target, {f"ema{self.fast}": f, f"ema{self.slow}": s})
        return out


@dataclass
class BuyAndHold:
    """Benchmark: hold `weight` of equity in every symbol from the first possible fill."""

    weight: float = 1.0
    name: str = "buy_and_hold"

    def on_bar(
        self, ts: pd.Timestamp, bars: Mapping[str, Bar], portfolio: PortfolioView
    ) -> dict[str, Decision]:
        return {symbol: Decision(self.weight) for symbol in bars}
