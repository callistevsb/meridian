"""Strategy interface shared by the backtester and (from Phase 3) the live engine.

A strategy sees only `history`: every bar up to and including the current one.
It returns a Decision: the fraction of equity it wants invested (0 = flat,
1 = fully long), plus the indicator values it used, which the backtester writes
to CSV so every decision can be checked by hand.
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
