"""REFERENCE ONLY: Phase 1 strategies (recompute indicators on full history).

Trend Rider, Phase 1 version: EMA 20/50 crossover, long or flat, no stop.

Rule: after a 50-bar warm-up, be fully long while EMA(20) > EMA(50) at the close,
otherwise flat. The ATR trailing stop is added in Phase 2.

EMA definition (so it can be rebuilt in a spreadsheet):
    alpha = 2 / (n + 1)
    EMA[0] = close[0]
    EMA[t] = alpha * close[t] + (1 - alpha) * EMA[t-1]
"""

from dataclasses import dataclass, field
from typing import Protocol

import pandas as pd


@dataclass(frozen=True)
class Decision:
    target: float
    info: dict[str, float] = field(default_factory=dict)


class Strategy(Protocol):
    name: str

    def decide(self, history: pd.DataFrame) -> Decision: ...


def ema(series: pd.Series, n: int) -> pd.Series:
    return series.ewm(span=n, adjust=False).mean()


@dataclass
class TrendRider:
    fast: int = 20
    slow: int = 50
    name: str = "trend_rider"

    def decide(self, history: pd.DataFrame) -> Decision:
        close = history["close"]
        fast = float(ema(close, self.fast).iloc[-1])
        slow = float(ema(close, self.slow).iloc[-1])
        warmed_up = len(close) >= self.slow
        target = 1.0 if warmed_up and fast > slow else 0.0
        return Decision(target, {f"ema{self.fast}": fast, f"ema{self.slow}": slow})


@dataclass
class BuyAndHold:
    """Benchmark: fully long from the first possible fill."""

    name: str = "buy_and_hold"

    def decide(self, history: pd.DataFrame) -> Decision:
        return Decision(1.0)
