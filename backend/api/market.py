"""Market data for the dashboard: snapshots, sparklines and chart bars.

Sources and why
- Stock daily bars: full-market (SIP) feed, split/dividend adjusted, ending 16
  minutes ago (the free plan serves SIP data with a 15-minute delay). Live
  trades then update the last candle on the page.
- Stock intraday bars and live prices: IEX feed, real time on the free plan but
  only IEX's share of volume, so intraday volume bars look small.
- Crypto: Alpaca's crypto feed, real time for every timeframe.

Responses are cached briefly so a page refresh doesn't use up the API rate limit.
EMA 20/50 come from the same incremental indicator code the strategies use.
"""

import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from datetime import time as dtime
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd
from alpaca.data.enums import Adjustment, DataFeed
from alpaca.data.requests import (
    CryptoBarsRequest,
    CryptoSnapshotRequest,
    StockBarsRequest,
    StockSnapshotRequest,
)
from alpaca.data.timeframe import TimeFrame, TimeFrameUnit

from backend.api.watchlist import NAMES, is_crypto
from backend.strategies.indicators import EMA, RSI

# timeframe -> (amount, unit, how far back to fetch)
TIMEFRAMES: dict[str, tuple[int, TimeFrameUnit, timedelta]] = {
    "1m": (1, TimeFrameUnit.Minute, timedelta(days=3)),
    "5m": (5, TimeFrameUnit.Minute, timedelta(days=10)),
    "15m": (15, TimeFrameUnit.Minute, timedelta(days=21)),
    "1H": (1, TimeFrameUnit.Hour, timedelta(days=60)),
    "4H": (4, TimeFrameUnit.Hour, timedelta(days=240)),
    "1D": (1, TimeFrameUnit.Day, timedelta(days=3 * 365)),
}
MAX_BARS = 500
SIP_DELAY = timedelta(minutes=16)


class TTLCache:
    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self.clock = clock
        self.store: dict[Any, tuple[float, Any]] = {}

    def get_or_set(self, key, ttl: float, fn: Callable[[], Any]) -> Any:
        hit = self.store.get(key)
        if hit and self.clock() - hit[0] < ttl:
            return hit[1]
        value = fn()
        self.store[key] = (self.clock(), value)
        return value


NY = ZoneInfo("America/New_York")


def reference_close(snap, crypto: bool) -> float | None:
    """The close that the change % is measured against.

    Stocks: the most recent regular-session close BEFORE the last trade. After
    16:00 ET (after-hours) or before the next open (pre-market) that's the
    latest daily bar's close; during the session it's the previous day's close.
    Crypto trades 24/7: change since the previous UTC day's close.
    """
    daily, prev = snap.daily_bar, snap.previous_daily_bar
    if not crypto and daily is not None and snap.latest_trade is not None:
        session_day = pd.Timestamp(daily.timestamp).tz_convert(NY).date()
        session_close = pd.Timestamp(datetime.combine(session_day, dtime(16, 0)), tz=NY)
        if pd.Timestamp(snap.latest_trade.timestamp) >= session_close:
            return float(daily.close)
    return float(prev.close) if prev is not None else None


def _split(symbols: list[str]) -> tuple[list[str], list[str]]:
    return [s for s in symbols if not is_crypto(s)], [s for s in symbols if is_crypto(s)]


def _ts(t) -> int:
    return int(pd.Timestamp(t).timestamp())


class MarketData:
    def __init__(self, stock_client, crypto_client, now: Callable[[], datetime] | None = None):
        self.stocks = stock_client
        self.crypto = crypto_client
        self.now = now or (lambda: datetime.now(UTC))
        self.cache = TTLCache()

    # ---------- snapshots ----------

    def snapshots(self, symbols: list[str]) -> list[dict]:
        """Last price and change vs the previous session's close, per symbol."""
        return self.cache.get_or_set(("snap", tuple(symbols)), 10, lambda: self._snapshots(symbols))

    def _snapshots(self, symbols: list[str]) -> list[dict]:
        stocks, crypto = _split(symbols)
        snaps = {}
        if stocks:
            snaps |= self.stocks.get_stock_snapshot(
                StockSnapshotRequest(symbol_or_symbols=stocks, feed=DataFeed.IEX)
            )
        if crypto:
            snaps |= self.crypto.get_crypto_snapshot(
                CryptoSnapshotRequest(symbol_or_symbols=crypto)
            )
        rows = []
        for s in symbols:
            snap = snaps.get(s)
            if snap is None or snap.latest_trade is None:
                continue
            price = float(snap.latest_trade.price)
            prev = reference_close(snap, is_crypto(s))
            rows.append(
                {
                    "symbol": s,
                    "name": NAMES.get(s, s),
                    "asset": "crypto" if is_crypto(s) else "stock",
                    "price": price,
                    "prev_close": float(prev) if prev else None,
                    "change_pct": (price / float(prev) - 1) * 100 if prev else None,
                    "ts": _ts(snap.latest_trade.timestamp),
                }
            )
        return rows

    # ---------- sparklines ----------

    def daily_closes(self, symbols: list[str], n: int = 30) -> dict[str, list[float]]:
        return self.cache.get_or_set(
            ("closes", tuple(symbols), n), 600, lambda: self._daily_closes(symbols, n)
        )

    def _daily_closes(self, symbols: list[str], n: int) -> dict[str, list[float]]:
        stocks, crypto = _split(symbols)
        start = self.now() - timedelta(days=n * 2 + 10)
        frames = []
        if stocks:
            frames.append(
                self.stocks.get_stock_bars(
                    StockBarsRequest(
                        symbol_or_symbols=stocks,
                        timeframe=TimeFrame.Day,
                        start=start,
                        end=self.now() - SIP_DELAY,
                        adjustment=Adjustment.ALL,
                        feed=DataFeed.SIP,
                    )
                ).df
            )
        if crypto:
            frames.append(
                self.crypto.get_crypto_bars(
                    CryptoBarsRequest(
                        symbol_or_symbols=crypto, timeframe=TimeFrame.Day, start=start
                    )
                ).df
            )
        out: dict[str, list[float]] = {}
        for df in frames:
            if df.empty:
                continue
            for sym, g in df.reset_index().groupby("symbol"):
                out[sym] = [float(c) for c in g.sort_values("timestamp")["close"].tail(n)]
        return out

    # ---------- chart bars ----------

    def bars(self, symbol: str, timeframe: str) -> dict:
        if timeframe not in TIMEFRAMES:
            raise ValueError(f"Unknown timeframe {timeframe!r}; use one of {list(TIMEFRAMES)}")
        ttl = 300 if timeframe == "1D" else 20
        return self.cache.get_or_set(
            ("bars", symbol, timeframe), ttl, lambda: self._bars(symbol, timeframe)
        )

    def _bars(self, symbol: str, timeframe: str) -> dict:
        amount, unit, lookback = TIMEFRAMES[timeframe]
        tf = TimeFrame(amount, unit)
        start = self.now() - lookback
        if is_crypto(symbol):
            req = CryptoBarsRequest(symbol_or_symbols=symbol, timeframe=tf, start=start)
            df = self.crypto.get_crypto_bars(req).df
            feed = "crypto"
        elif timeframe == "1D":
            req = StockBarsRequest(
                symbol_or_symbols=symbol,
                timeframe=tf,
                start=start,
                end=self.now() - SIP_DELAY,
                adjustment=Adjustment.ALL,
                feed=DataFeed.SIP,
            )
            df = self.stocks.get_stock_bars(req).df
            feed = "sip"
        else:
            req = StockBarsRequest(
                symbol_or_symbols=symbol, timeframe=tf, start=start, feed=DataFeed.IEX
            )
            df = self.stocks.get_stock_bars(req).df
            feed = "iex"
        return build_chart_payload(df, symbol, timeframe, feed)


def build_chart_payload(df: pd.DataFrame, symbol: str, timeframe: str, feed: str) -> dict:
    """Candles + EMA 20/50 (+ the latest RSI 14).

    EMAs are computed over everything fetched (warm-up), then the last MAX_BARS
    are returned. The page continues the EMAs on live
    updates with the same recursion, starting from the previous bar's values."""
    candles, e20, e50 = [], [], []
    rsi = RSI(14)
    if not df.empty:
        df = df.reset_index().sort_values("timestamp")
        fast, slow = EMA(20), EMA(50)
        for r in df.itertuples():
            t = _ts(r.timestamp)
            candles.append(
                {
                    "time": t,
                    "open": float(r.open),
                    "high": float(r.high),
                    "low": float(r.low),
                    "close": float(r.close),
                    "volume": float(r.volume),
                }  # fmt: skip
            )
            e20.append({"time": t, "value": fast.update(float(r.close))})
            e50.append({"time": t, "value": slow.update(float(r.close))})
            rsi.update(float(r.close))
    return {
        "symbol": symbol,
        "timeframe": timeframe,
        "feed": feed,
        "bars": candles[-MAX_BARS:],
        "ema20": e20[-MAX_BARS:],
        "ema50": e50[-MAX_BARS:],
        "rsi14": rsi.value,  # as of the last bar in the payload
    }
