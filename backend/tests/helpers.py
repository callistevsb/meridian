"""Shared test helpers."""

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from backend.strategies.base import Decision


def make_bars(opens, closes=None, start="2024-01-01", freq="B") -> pd.DataFrame:
    opens = np.asarray(opens, dtype=float)
    closes = opens if closes is None else np.asarray(closes, dtype=float)
    idx = pd.date_range(start, periods=len(opens), freq=freq, name="date")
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


def random_walk(n, seed=0, drift=0.0005, vol=0.015, start="2016-01-04", freq="B"):
    rng = np.random.default_rng(seed)
    close = 100 * np.cumprod(1 + rng.normal(drift, vol, n))
    gap = rng.normal(0, vol / 3, n)
    opens = np.r_[close[0], close[:-1]] * (1 + gap)
    return make_bars(opens, close, start=start, freq=freq)


@dataclass
class Scripted:
    """Returns a fixed list of targets per symbol, one per bar of that symbol."""

    targets: dict[str, list[float]]
    name: str = "scripted"
    _count: dict[str, int] = field(default_factory=dict)

    def on_bar(self, ts, bars, portfolio):
        out = {}
        for s in bars:
            i = self._count.get(s, 0)
            self._count[s] = i + 1
            out[s] = Decision(self.targets[s][i])
        return out
