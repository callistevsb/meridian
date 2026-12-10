"""Opening Range Breakout on 5-minute bars: rules approved 2026-12-10 in
research/opening-range-breakout.md.

Per symbol, per trading day (timestamps are bar STARTS in US/Eastern time):
- Opening range = high and low of the bars starting 09:30 to 09:55 (first 30 min).
- Entry: the first bar after the range (start >= 10:00) that CLOSES above the
  range high -> long; below the range low -> short. Target +/- `weight`, filled
  by the engine at the next bar's open. Only bars that close by one hour before
  the session close may trigger an entry (15:00 normally, 12:00 on early-close
  days, from the market calendar).
- Stop: a long exits when a bar closes below the range low, a short when a bar
  closes above the range high (filled at the next open).
- At most one trade per symbol per day: after an entry the day is used up, even
  if the stop hits. The engine flattens anything left at the session's last bar.

State is per symbol and resets when the date changes, so nothing carries over.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

import pandas as pd

from backend.strategies.base import Bar, Decision, PortfolioView

RANGE_START, RANGE_END = time(9, 30), time(10, 0)  # bars starting in [09:30, 10:00)
BAR = timedelta(minutes=5)
DEFAULT_CLOSE = time(16, 0)


@dataclass
class _Day:
    date: date
    high: float = float("-inf")
    low: float = float("inf")
    state: str = "waiting"  # waiting -> long/short -> done


@dataclass
class OpeningRangeBreakout:
    weight: float = 0.5
    last_entry_before_close: timedelta = timedelta(hours=1)
    session_close: Mapping[date, datetime] = field(default_factory=dict)  # from `sessions`
    name: str = "opening_range_breakout"
    _days: dict[str, _Day] = field(default_factory=dict, repr=False)

    def _entry_deadline(self, d: date) -> datetime:
        close = self.session_close.get(d) or datetime.combine(d, DEFAULT_CLOSE)
        return close - self.last_entry_before_close

    def on_bar(
        self, ts: pd.Timestamp, bars: Mapping[str, Bar], portfolio: PortfolioView
    ) -> dict[str, Decision]:
        out = {}
        start = ts.to_pydatetime()
        d, t = start.date(), start.time()
        for s, bar in bars.items():
            day = self._days.get(s)
            if day is None or day.date != d:
                day = self._days[s] = _Day(d)

            if RANGE_START <= t < RANGE_END:
                day.high, day.low = max(day.high, bar.high), min(day.low, bar.low)
            elif t >= RANGE_END and day.high > float("-inf"):
                if day.state == "waiting" and start + BAR <= self._entry_deadline(d):
                    if bar.close > day.high:
                        day.state = "long"
                    elif bar.close < day.low:
                        day.state = "short"
                elif day.state == "long" and bar.close < day.low:
                    day.state = "done"
                elif day.state == "short" and bar.close > day.high:
                    day.state = "done"

            target = {"long": self.weight, "short": -self.weight}.get(day.state, 0.0)
            info = {
                "range_high": day.high if day.high > float("-inf") else float("nan"),
                "range_low": day.low if day.low < float("inf") else float("nan"),
                "state": {"waiting": 0, "long": 1, "short": -1, "done": 2}[day.state],
            }
            out[s] = Decision(target, info)
        return out
