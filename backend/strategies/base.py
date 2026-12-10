"""Strategy interface shared by the backtester and (from Phase 3) the live engine.

The engine calls on_bar() once per timestamp, after that timestamp's bars have
closed, with only those bars. A strategy keeps its own running state (indicators,
bar counts), so it can never see the future: the future hasn't been passed in yet.
This is also exactly how the live engine will drive it, one bar at a time.

on_bar() returns a Decision for each symbol it has a view on: the fraction of
equity it wants in that symbol (0 = flat, 0.2 = 20%, 1 = all in), plus the
indicator values it used. The engine writes those values to CSV so every
decision can be checked by hand.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import NamedTuple, Protocol

import pandas as pd


class Bar(NamedTuple):
    open: float
    high: float
    low: float
    close: float
    volume: float


@dataclass(frozen=True)
class Decision:
    target: float
    info: dict[str, float | None] = field(default_factory=dict)
    # True: trade back to `target` even if it hasn't changed (periodic rebalancing).
    rebalance: bool = False


@dataclass(frozen=True)
class PortfolioView:
    """Read-only snapshot of the portfolio at the moment of the decision."""

    cash: float
    equity: float
    shares: Mapping[str, int]


class Strategy(Protocol):
    name: str

    def on_bar(
        self, ts: pd.Timestamp, bars: Mapping[str, Bar], portfolio: PortfolioView
    ) -> dict[str, Decision]: ...
