"""Mean Reversion (RSI 2): rules approved 2026-12-10 in research/mean-reversion.md.

At each close, per ETF:
- Entry: close > SMA(200) and RSI(2) < 10, not already held, and a free slot
  -> target 20% of equity (bought at the next open).
- Exit: RSI(2) > 70, or held for 10 trading days -> target 0 (sold at the next open).
- At most 5 positions. Slots freed by exits decided at this close can be reused
  by entries decided at this close (sells fill before buys at the next open).
  When more ETFs qualify than slots are free, the lowest RSI(2) wins; ties go to
  the alphabetically first symbol, so runs are reproducible.

Holding days are counted from what the portfolio actually holds: the entry day
(filled at the open) is day 1, and the check after day 10's close sells at the
day-11 open at the latest. If a buy could not be filled (no cash), the ETF simply
counts as not held.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field

import pandas as pd

from backend.strategies.base import Bar, Decision, PortfolioView
from backend.strategies.indicators import RSI, SMA

UNIVERSE = [
    "SPY", "QQQ", "IWM", "DIA",
    "XLK", "XLF", "XLE", "XLV", "XLY", "XLP", "XLI", "XLB", "XLU", "XLRE",
]  # fmt: skip


@dataclass
class MeanReversion:
    rsi_period: int = 2
    sma_period: int = 200
    entry_rsi: float = 10.0
    exit_rsi: float = 70.0
    max_hold_days: int = 10
    weight: float = 0.20
    max_positions: int = 5
    name: str = "mean_reversion"
    min_history: int = 200  # bars before the first possible signal (SMA200)
    _ind: dict[str, tuple[SMA, RSI]] = field(default_factory=dict, repr=False)
    _held_days: dict[str, int] = field(default_factory=dict, repr=False)

    def on_bar(
        self, ts: pd.Timestamp, bars: Mapping[str, Bar], portfolio: PortfolioView
    ) -> dict[str, Decision]:
        info: dict[str, dict] = {}
        exits, keeps, candidates = set(), set(), []

        for s, bar in bars.items():
            sma, rsi = self._ind.setdefault(s, (SMA(self.sma_period), RSI(self.rsi_period)))
            sma_v, rsi_v = sma.update(bar.close), rsi.update(bar.close)
            held = portfolio.shares.get(s, 0) > 0
            days = self._held_days.get(s, 0) + 1 if held else 0
            self._held_days[s] = days
            info[s] = {"sma200": sma_v, "rsi2": rsi_v, "held_days": days}

            if held:
                rsi_exit = rsi_v is not None and rsi_v > self.exit_rsi
                time_exit = days >= self.max_hold_days
                (exits if rsi_exit or time_exit else keeps).add(s)
            elif (
                sma_v is not None
                and rsi_v is not None
                and bar.close > sma_v
                and rsi_v < self.entry_rsi
            ):
                candidates.append((rsi_v, s))

        # Held positions with no bar today still occupy a slot.
        others_held = sum(1 for s, q in portfolio.shares.items() if q > 0 and s not in bars)
        free = self.max_positions - len(keeps) - others_held
        entries = {s for _, s in sorted(candidates)[: max(0, free)]}

        out = {}
        for s in bars:
            target = self.weight if (s in keeps or s in entries) else 0.0
            flags = {
                "entry": float(s in entries),
                "exit": float(s in exits),
                "skipped_no_slot": float(any(s == c for _, c in candidates) and s not in entries),
            }
            out[s] = Decision(target, {**info[s], **flags})
        return out
