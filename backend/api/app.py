"""Dashboard API for the paper account.

Run: uv run uvicorn backend.api.app:app --port 8000   (listens on 127.0.0.1 only)

Reads are GETs. Writes are exactly these POSTs, each through the order router,
so every order passes the risk manager (a test enforces the list):
    POST /api/orders                      manual order from the ticket
    POST /api/kill, /api/kill/rearm       kill switch
    POST /api/strategies/{name}           enable / disable the bot's strategy
Every POST must carry the header `X-Meridian: 1`. Browsers can't add a custom
header to a cross-site request without a CORS preflight, which this API never
approves, so another website open in the browser can't place orders here.
"""

import asyncio
import contextlib
import logging
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field

from backend.api import account, trading
from backend.api.market import TIMEFRAMES, MarketData
from backend.api.stream import PriceHub
from backend.api.watchlist import INDEX_PROXIES, WATCHLIST, stream_symbols
from backend.engine.router import STRATEGY, OrderRouter
from backend.engine.store import Store
from backend.strategies.mean_reversion import UNIVERSE

CHART_SYMBOLS = list(dict.fromkeys(WATCHLIST + UNIVERSE))  # watchlist + the bot's ETFs


class OrderIn(BaseModel):
    symbol: str
    side: str = Field(pattern="^(buy|sell)$")
    qty: float = Field(gt=0)
    type: str = Field(default="market", pattern="^(market|limit)$")
    limit_price: float | None = Field(default=None, gt=0)


class ConfirmIn(BaseModel):
    confirm: str


class EnableIn(BaseModel):
    enabled: bool


def require_header(x_meridian: str | None = Header(default=None)) -> None:
    if x_meridian != "1":
        raise HTTPException(403, "missing X-Meridian header")


log = logging.getLogger(__name__)


@dataclass
class Services:
    trading: Any  # alpaca TradingClient (paper) or a fake in tests
    market: MarketData
    hub: PriceHub | None
    store: Store | None = None
    router: OrderRouter | None = None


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
    from backend.engine.risk import default_config
    from backend.engine.store import default_store

    tc = trading_client()
    store = default_store()
    return Services(
        trading=tc, market=market, hub=hub, store=store,
        router=OrderRouter(tc, store, default_config()),
    )  # fmt: skip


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

    app = FastAPI(title="Meridian API (paper)", lifespan=lifespan)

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
            "read_only": False,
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
        if symbol not in CHART_SYMBOLS:
            raise HTTPException(404, f"{symbol} is not on the watchlist or the bot's universe")
        if timeframe not in TIMEFRAMES:
            raise HTTPException(400, f"timeframe must be one of {list(TIMEFRAMES)}")
        return upstream(svc().market.bars, symbol, timeframe)

    # ------------------------------------------------------------ trading
    def router() -> OrderRouter:
        r = svc().router
        if r is None:
            raise HTTPException(503, "order router not configured")
        return r

    @app.get("/api/strategies")
    def get_strategies():
        r = router()
        nxt = trading.next_run(r.trading)
        return [upstream(trading.strategy_card, r, r.store, nxt)]

    @app.get("/api/trades")
    def get_trades(symbol: str | None = None, limit: int = 200):
        return upstream(trading.trades, svc().trading, symbol, limit)

    @app.get("/api/risk")
    def get_risk():
        from backend.engine.risk import daily_loss_hit

        r = router()
        state = upstream(r.account_state)
        return {
            "max_position_pct": r.cfg.max_position_pct,
            "max_gross_pct": r.cfg.max_gross_pct,
            "daily_loss_pct": r.cfg.daily_loss_pct,
            "long_only": True,
            "allowlist": sorted(r.cfg.allowlist),
            "killed": state.killed,
            "daily_loss_hit": daily_loss_hit(state, r.cfg),
            "bot_symbols": sorted(state.bot_positions),
        }

    @app.get("/api/events")
    def get_events(limit: int = 30):
        return router().store.events(limit)

    @app.post("/api/orders", dependencies=[Depends(require_header)])
    def post_order(o: OrderIn):
        r = router()
        if o.type == "limit" and not o.limit_price:
            raise HTTPException(400, "limit orders need a limit_price")
        rows = upstream(svc().market.snapshots, [o.symbol])
        price = rows[0]["price"] if rows else 0.0
        return upstream(
            r.submit, o.symbol, o.side, o.qty, price, "manual", o.type, None, o.limit_price
        )

    @app.post("/api/kill", dependencies=[Depends(require_header)])
    def post_kill(body: ConfirmIn):
        if body.confirm != "FLATTEN":
            raise HTTPException(400, 'type "FLATTEN" to confirm')
        return upstream(router().kill)

    @app.post("/api/kill/rearm", dependencies=[Depends(require_header)])
    def post_rearm(body: ConfirmIn):
        if body.confirm != "REARM":
            raise HTTPException(400, 'type "REARM" to confirm')
        router().rearm()
        return {"killed": False, "strategy_enabled": False}

    @app.post("/api/strategies/{name}", dependencies=[Depends(require_header)])
    def post_strategy(name: str, body: EnableIn):
        r = router()
        if name != STRATEGY:
            raise HTTPException(404, f"unknown strategy {name}")
        if body.enabled and r.store.get_flag("killed", False):
            raise HTTPException(409, "kill switch engaged: re-arm it first")
        r.store.set_flag(f"enabled:{STRATEGY}", body.enabled)
        r.store.event("strategy", f"{STRATEGY} {'enabled' if body.enabled else 'disabled'} "
                      "(dashboard)")  # fmt: skip
        return {"name": name, "enabled": body.enabled}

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
