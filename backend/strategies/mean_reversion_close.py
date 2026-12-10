"""Mean Reversion, close entry: rules approved 2026-12-10 in research/mean-reversion-close.md.

Designed after seeing the next-open results (research/mean-reversion.md). Same
rules, different timing: decisions at 3:45 pm ET (15 minutes before the
session's close) on the latest price, orders filled in that day's closing
auction.

The runner feeds two bars per ETF per day (see `close_entry_bars`):
- a decision bar at the signal time, all prices = the 3:45 price;
- a close bar at the session close, all prices = the official close.
The engine fills orders decided on the decision bar at the close bar's "open",
which is the official close. Run it with size_at_decision=True so share counts
are fixed at the 3:45 price, as a market-on-close order requires.

Indicators: SMA(200) and RSI(2) are stored on official closes only; on the
decision bar they are `peek`ed with the 3:45 price as today's value, which is
never stored.

Holding days: bought at the close of day 0; the count goes up at each close
held after that. The 3:45 check on day k sees day number k, so the time stop
sells at day 10's close at the latest.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta

import pandas as pd

from backend.strategies.base import Bar, Decision, PortfolioView
from backend.strategies.indicators import RSI, SMA
from backend.strategies.mean_reversion import UNIVERSE  # noqa: F401  (same universe)

SIGNAL_LEAD = timedelta(minutes=15)  # decide 15 minutes before the close
DEFAULT_CLOSE = time(16, 0)


def session_close_for(ts: pd.Timestamp, closes: Mapping[date, datetime]) -> pd.Timestamp:
    d = ts.date()
    return pd.Timestamp(closes.get(d, datetime.combine(d, DEFAULT_CLOSE)))


def close_entry_bars(
    daily: pd.DataFrame, bars_5m: pd.DataFrame, closes: Mapping[date, datetime]
) -> pd.DataFrame:
    """Two rows per trading day: the 3:45 decision bar and the official-close bar.

    `daily`: daily bars (index = date). `bars_5m`: 5-minute bars, index = ET bar start.
    The signal price is the close of the last 5-minute bar that ENDS by the signal
    time (normally the 15:40 bar). Days without such a bar get only the close bar.
    """
    rows = []
    if not bars_5m.empty:
        b = bars_5m[["close"]].copy()
        b["day"] = b.index.normalize()
        b["end"] = b.index + timedelta(minutes=5)
        b["signal_ts"] = [session_close_for(d, closes) - SIGNAL_LEAD for d in b["day"]]
        b = b[b["end"] <= b["signal_ts"]]
        last = b.groupby("day").tail(1)
        signal = pd.Series(last["close"].to_numpy(), index=pd.DatetimeIndex(last["day"]))
        signal_ts = pd.Series(last["signal_ts"].to_numpy(), index=pd.DatetimeIndex(last["day"]))
    else:
        signal = signal_ts = pd.Series(dtype=float)
    for d, c in daily["close"].items():
        day = pd.Timestamp(d).normalize()
        if day in signal.index:
            p = float(signal[day])
            rows.append((pd.Timestamp(signal_ts[day]), p, p, p, p, 0.0))
        rows.append((session_close_for(day, closes), c, c, c, c, 0.0))
    df = pd.DataFrame(rows, columns=["ts", "open", "high", "low", "close", "volume"])
    return df.set_index("ts")


@dataclass
class MeanReversionClose:
    rsi_period: int = 2
    sma_period: int = 200
    entry_rsi: float = 10.0
    exit_rsi: float = 70.0
    max_hold_days: int = 10
    weight: float = 0.20
    max_positions: int = 5
    name: str = "mean_reversion_close"
    min_history: int = 200  # daily closes incl. today's 3:45 price before the first signal
    session_close: Mapping[date, datetime] = field(default_factory=dict, repr=False)
    _ind: dict[str, tuple[SMA, RSI]] = field(default_factory=dict, repr=False)
    _held_days: dict[str, int] = field(default_factory=dict, repr=False)

    def _indicators(self, s: str) -> tuple[SMA, RSI]:
        return self._ind.setdefault(s, (SMA(self.sma_period), RSI(self.rsi_period)))

    def on_bar(
        self, ts: pd.Timestamp, bars: Mapping[str, Bar], portfolio: PortfolioView
    ) -> dict[str, Decision]:
        if ts == session_close_for(ts, self.session_close):
            return self._on_close(bars, portfolio)
        return self._on_decision(bars, portfolio)

    def _on_close(self, bars: Mapping[str, Bar], portfolio: PortfolioView) -> dict:
        """Store the official close; count holding days. No orders."""
        for s, bar in bars.items():
            sma, rsi = self._indicators(s)
            sma.update(bar.close)
            rsi.update(bar.close)
            if portfolio.shares.get(s, 0) > 0:
                # A position bought at this close starts at day 0.
                self._held_days[s] = self._held_days[s] + 1 if s in self._held_days else 0
            else:
                self._held_days.pop(s, None)
        return {}

    def _on_decision(self, bars: Mapping[str, Bar], portfolio: PortfolioView) -> dict:
        info: dict[str, dict] = {}
        exits, keeps, candidates = set(), set(), []
        for s, bar in bars.items():
            sma, rsi = self._indicators(s)
            sma_v, rsi_v = sma.peek(bar.close), rsi.peek(bar.close)
            held = portfolio.shares.get(s, 0) > 0
            day = self._held_days.get(s, 0) + 1 if held else 0
            info[s] = {"sma200": sma_v, "rsi2": rsi_v, "held_days": day}
            if held:
                rsi_exit = rsi_v is not None and rsi_v > self.exit_rsi
                (exits if rsi_exit or day >= self.max_hold_days else keeps).add(s)
            elif (
                sma_v is not None
                and rsi_v is not None
                and bar.close > sma_v
                and rsi_v < self.entry_rsi
            ):
                candidates.append((rsi_v, s))

        others_held = sum(1 for s, q in portfolio.shares.items() if q > 0 and s not in bars)
        free = self.max_positions - len(keeps) - others_held
        entries = {s for _, s in sorted(candidates)[: max(0, free)]}
        signalled = {s for _, s in candidates}

        out = {}
        for s in bars:
            target = self.weight if (s in keeps or s in entries) else 0.0
            flags = {
                "entry": float(s in entries),
                "exit": float(s in exits),
                "skipped_no_slot": float(s in signalled and s not in entries),
            }
            out[s] = Decision(target, {**info[s], **flags})
        return out
