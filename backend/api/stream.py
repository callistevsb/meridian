"""Live prices: one Alpaca connection per feed, relayed to every open page.

Why a hub: Alpaca's free plan allows one live connection per feed, so the
backend holds those connections (stocks on IEX, crypto) and fans prices out to
any number of browser tabs over our own WebSocket.

Crypto trades on Alpaca's feed are sparse (seconds or minutes apart), so the
hub also takes crypto bid/ask quotes and uses their midpoint as the price
between trades. Each price carries `kind`: "trade" or "mid".

Updates arrive many times a second; pages don't need that. The hub keeps the
latest trade per symbol and sends only the symbols that changed, at most every
`interval` seconds, so the page gets a steady, cheap stream.
"""

import asyncio
import contextlib
import logging
import time
from collections.abc import Callable
from typing import Any

log = logging.getLogger(__name__)


class PriceHub:
    def __init__(
        self,
        stock_symbols: list[str],
        crypto_symbols: list[str],
        make_stock_stream: Callable[[], Any] | None,
        make_crypto_stream: Callable[[], Any] | None,
        interval: float = 0.5,
    ):
        self.stock_symbols = stock_symbols
        self.crypto_symbols = crypto_symbols
        self.make_stock_stream = make_stock_stream
        self.make_crypto_stream = make_crypto_stream
        self.interval = interval
        self.latest: dict[str, dict] = {}
        self.dirty: set[str] = set()
        self.clients: set[asyncio.Queue] = set()
        self.feeds: dict[str, dict] = {}
        self._streams: list[Any] = []
        self._tasks: list[asyncio.Task] = []

    # ---------- incoming trades ----------

    def record_trade(self, feed: str, symbol: str, price: float, ts: float, size: float = 0.0):
        self._record(feed, symbol, {"price": price, "ts": ts, "size": size, "kind": "trade"})

    def record_quote(self, feed: str, symbol: str, bid: float, ask: float, ts: float):
        if bid <= 0 or ask <= 0 or ask < bid:
            return  # one-sided or crossed quote: no sensible midpoint
        mid = (bid + ask) / 2
        self._record(feed, symbol, {"price": mid, "ts": ts, "size": 0.0, "kind": "mid"})

    def _record(self, feed: str, symbol: str, entry: dict):
        prev = self.latest.get(symbol)
        if prev and entry["ts"] < prev["ts"]:
            return  # out-of-order update: keep the newer price
        self.latest[symbol] = entry
        self.dirty.add(symbol)
        f = self.feeds.setdefault(feed, {"messages": 0, "last_message": None})
        f["messages"] += 1
        f["last_message"] = time.time()

    def _handler(self, feed: str):
        async def on_trade(trade):
            self.record_trade(
                feed, trade.symbol, float(trade.price), trade.timestamp.timestamp(),
                float(getattr(trade, "size", 0) or 0),
            )  # fmt: skip

        return on_trade

    def _quote_handler(self, feed: str):
        async def on_quote(q):
            self.record_quote(
                feed, q.symbol, float(q.bid_price), float(q.ask_price), q.timestamp.timestamp()
            )

        return on_quote

    # ---------- outgoing ----------

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=100)
        self.clients.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self.clients.discard(q)

    def snapshot_message(self) -> dict:
        return {"type": "prices", "data": dict(self.latest)}

    def status(self) -> dict:
        now = time.time()
        feeds = {}
        for name in ("stocks", "crypto"):
            f = self.feeds.get(name)
            last = f["last_message"] if f else None
            feeds[name] = {
                "messages": f["messages"] if f else 0,
                "seconds_since_last": round(now - last, 1) if last else None,
            }
        return {"type": "status", "clients": len(self.clients), "feeds": feeds}

    def flush(self) -> dict | None:
        """Build one message with every symbol that changed since the last flush."""
        if not self.dirty:
            return None
        msg = {"type": "prices", "data": {s: self.latest[s] for s in self.dirty}}
        self.dirty.clear()
        self.broadcast(msg)
        return msg

    def broadcast(self, msg: dict) -> None:
        for q in list(self.clients):
            if q.full():  # a stalled tab: drop its oldest message rather than block everyone
                with contextlib.suppress(asyncio.QueueEmpty):
                    q.get_nowait()
            q.put_nowait(msg)

    async def _broadcast_loop(self):
        tick = 0
        while True:
            await asyncio.sleep(self.interval)
            self.flush()
            tick += 1
            if tick % max(1, int(5 / self.interval)) == 0:
                self.broadcast(self.status())

    # ---------- lifecycle ----------

    async def _run_stream(self, name: str, make: Callable[[], Any], symbols: list[str]):
        stream = make()
        stream.subscribe_trades(self._handler(name), *symbols)
        if name == "crypto":
            stream.subscribe_quotes(self._quote_handler(name), *symbols)
        self._streams.append(stream)
        self.feeds.setdefault(name, {"messages": 0, "last_message": None})
        # alpaca-py documents awaiting _run_forever() to run inside an existing
        # event loop (its public run() starts a new loop, which FastAPI already has).
        await stream._run_forever()

    async def start(self):
        if self.make_stock_stream and self.stock_symbols:
            self._tasks.append(
                asyncio.create_task(
                    self._run_stream("stocks", self.make_stock_stream, self.stock_symbols)
                )
            )
        if self.make_crypto_stream and self.crypto_symbols:
            self._tasks.append(
                asyncio.create_task(
                    self._run_stream("crypto", self.make_crypto_stream, self.crypto_symbols)
                )
            )
        self._tasks.append(asyncio.create_task(self._broadcast_loop()))

    async def stop(self):
        for s in self._streams:
            with contextlib.suppress(Exception):
                await s.stop_ws()
        for t in self._tasks:
            t.cancel()
        for t in self._tasks:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await t
        self._tasks.clear()
        self._streams.clear()
