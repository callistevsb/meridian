"""Dashboard API. READ-ONLY: every route is a GET or the price WebSocket.

Run: uv run uvicorn backend.api.app:app --port 8000

There is no route that places, changes or cancels orders. Orders come in
Phase 3, through the risk manager; a test fails if a non-GET route appears.
"""

import asyncio
import contextlib
import logging
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect

from backend.api import account
from backend.api.market import TIMEFRAMES, MarketData
from backend.api.stream import PriceHub
from backend.api.watchlist import INDEX_PROXIES, WATCHLIST, stream_symbols

log = logging.getLogger(__name__)


@dataclass
class Services:
    trading: Any  # alpaca TradingClient (paper) or a fake in tests
    market: MarketData
    hub: PriceHub | None


def alpaca_services() -> Services:
    from alpaca.data.historical import CryptoHistoricalDataClient, StockHistoricalDataClient
    from alpaca.data.live import CryptoDataStream, StockDataStream

    from backend.config import get_settings
    from backend.data.alpaca_client import _keys, trading_client

    key, secret = _keys(get_settings())
    stocks, crypto = stream_symbols()
    hub = PriceHub(
        stocks,
        crypto,
        make_stock_stream=lambda: StockDataStream(key, secret),  # IEX feed (free plan)
        make_crypto_stream=lambda: CryptoDataStream(key, secret),
    )
    market = MarketData(
        StockHistoricalDataClient(key, secret), CryptoHistoricalDataClient(key, secret)
    )
    return Services(trading=trading_client(), market=market, hub=hub)


def create_app(services_factory=alpaca_services) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.services = services_factory()
        hub = app.state.services.hub
        if hub:
            await hub.start()
        yield
        if hub:
            await hub.stop()

    app = FastAPI(title="Meridian API (paper, read-only)", lifespan=lifespan)

    def svc() -> Services:
        return app.state.services

    def upstream(fn, *args):
        try:
            return fn(*args)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        except Exception as e:  # Alpaca/network errors: report, don't crash the page
            log.warning("upstream error: %s", e)
            raise HTTPException(502, f"Alpaca request failed: {type(e).__name__}") from e

    @app.get("/api/health")
    def health():
        hub = svc().hub
        return {
            "ok": True,
            "paper": True,
            "read_only": True,
            "stream": hub.status() if hub else None,
        }

    @app.get("/api/account")
    def get_account():
        return upstream(account.account_summary, svc().trading)

    @app.get("/api/positions")
    def get_positions():
        return upstream(account.positions, svc().trading)

    @app.get("/api/orders")
    def get_orders():
        return upstream(account.orders, svc().trading)

    @app.get("/api/clock")
    def get_clock():
        return upstream(account.clock, svc().trading)

    @app.get("/api/watchlist")
    def get_watchlist():
        rows = upstream(svc().market.snapshots, WATCHLIST)
        closes = upstream(svc().market.daily_closes, WATCHLIST)
        for r in rows:
            r["sparkline"] = closes.get(r["symbol"], [])
        return rows

    @app.get("/api/indices")
    def get_indices():
        rows = upstream(svc().market.snapshots, [s for _, s in INDEX_PROXIES])
        label = {s: name for name, s in INDEX_PROXIES}
        return [{**r, "label": label[r["symbol"]]} for r in rows]

    @app.get("/api/bars")
    def get_bars(symbol: str, timeframe: str = "1D"):
        if symbol not in WATCHLIST:
            raise HTTPException(404, f"{symbol} is not on the watchlist")
        if timeframe not in TIMEFRAMES:
            raise HTTPException(400, f"timeframe must be one of {list(TIMEFRAMES)}")
        return upstream(svc().market.bars, symbol, timeframe)

    @app.websocket("/ws/prices")
    async def ws_prices(ws: WebSocket):
        await ws.accept()
        hub = svc().hub
        if hub is None:
            await ws.close(code=1011)
            return
        q = hub.subscribe()
        try:
            await ws.send_json(hub.snapshot_message())
            await ws.send_json(hub.status())
            while True:
                msg = await q.get()
                await ws.send_json(msg)
        except (WebSocketDisconnect, RuntimeError, asyncio.CancelledError):
            pass
        finally:
            hub.unsubscribe(q)
            with contextlib.suppress(Exception):
                await ws.close()

    return app


app = create_app()
