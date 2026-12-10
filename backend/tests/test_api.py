"""Dashboard API with fake Alpaca clients: read-only guard, endpoints, live hub."""

import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace as NS

import numpy as np
import pandas as pd
import pytest
from fastapi.routing import APIRoute, APIWebSocketRoute
from fastapi.testclient import TestClient

from backend.api.app import Services, create_app
from backend.api.market import MAX_BARS, MarketData, build_chart_payload
from backend.api.stream import PriceHub
from backend.api.watchlist import WATCHLIST
from backend.strategies.indicators import EMA, RSI

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)


class FakeTrading:
    def get_account(self):
        return NS(
            equity="101000", last_equity="100000", cash="50000", buying_power="100000",
            long_market_value="51000", short_market_value="0", status=NS(value="ACTIVE"),
        )  # fmt: skip

    def get_all_positions(self):
        return [NS(symbol="TSLA", side=NS(value="long"), qty="2", avg_entry_price="400",
                   current_price="410", market_value="820", cost_basis="800",
                   unrealized_pl="20", unrealized_plpc="0.025")]  # fmt: skip

    def get_orders(self, req):
        return [NS(id="o1", symbol="TSLA", side=NS(value="buy"), order_type=NS(value="market"),
                   qty="2", filled_qty="2", filled_avg_price="400", limit_price=None,
                   status=NS(value="filled"), submitted_at=NOW)]  # fmt: skip

    def get_clock(self):
        return NS(is_open=False, timestamp=NOW, next_open=NOW, next_close=NOW)


def snap(price, prev):
    # Last trade at 15:00 ET on Dec 9, inside the session the latest daily bar covers.
    return NS(
        latest_trade=NS(price=price, timestamp=datetime(2026, 12, 9, 20, 0, tzinfo=UTC)),
        daily_bar=NS(close=prev, timestamp=datetime(2026, 12, 9, 5, 0, tzinfo=UTC)),
        previous_daily_bar=NS(close=prev * 0.9, timestamp=datetime(2026, 12, 8, 5, 0, tzinfo=UTC)),
    )


def bars_df(symbols, n=80):
    rows = []
    for s in symbols:
        for i, t in enumerate(pd.date_range("2026-08-01", periods=n, freq="D", tz="UTC")):
            c = 100 + i
            rows.append({"symbol": s, "timestamp": t, "open": c, "high": c + 1, "low": c - 1,
                         "close": c, "volume": 10.0})  # fmt: skip
    return pd.DataFrame(rows).set_index(["symbol", "timestamp"])


class FakeStocks:
    def get_stock_snapshot(self, req):
        return {s: snap(110.0, 100.0) for s in req.symbol_or_symbols}

    def get_stock_bars(self, req):
        syms = req.symbol_or_symbols
        return NS(df=bars_df(syms if isinstance(syms, list) else [syms]))


class FakeCrypto:
    def get_crypto_snapshot(self, req):
        return {s: snap(50_000.0, 52_000.0) for s in req.symbol_or_symbols}

    def get_crypto_bars(self, req):
        syms = req.symbol_or_symbols
        return NS(df=bars_df(syms if isinstance(syms, list) else [syms]))


@pytest.fixture
def client():
    market = MarketData(FakeStocks(), FakeCrypto(), now=lambda: NOW)
    services = Services(trading=FakeTrading(), market=market, hub=PriceHub([], [], None, None))
    with TestClient(create_app(lambda: services)) as c:
        c.hub = services.hub
        yield c


WRITE_ROUTES = {
    ("POST", "/api/orders"),
    ("POST", "/api/kill"),
    ("POST", "/api/kill/rearm"),
    ("POST", "/api/strategies/{name}"),
}


def test_only_the_listed_write_routes_exist():
    """Every write goes through the order router; nothing else may change state."""
    app = create_app(lambda: None)
    writes = set()
    for route in app.routes:
        if isinstance(route, APIRoute):
            for m in route.methods - {"GET", "HEAD"}:
                writes.add((m, route.path))
        elif isinstance(route, APIWebSocketRoute):
            assert route.path == "/ws/prices"
    assert writes == WRITE_ROUTES


def test_account_and_day_pl(client):
    a = client.get("/api/account").json()
    assert a["equity"] == 101000
    assert a["day_pl"] == 1000
    assert a["day_pl_pct"] == pytest.approx(1.0)
    assert a["paper"] is True


def test_positions_orders_clock(client):
    p = client.get("/api/positions").json()[0]
    assert p["symbol"] == "TSLA" and p["unrealized_plpc"] == pytest.approx(2.5)
    assert client.get("/api/orders").json()[0]["status"] == "filled"
    assert client.get("/api/clock").json()["is_open"] is False


def test_watchlist_has_stocks_and_crypto_with_change_and_sparkline(client):
    rows = {r["symbol"]: r for r in client.get("/api/watchlist").json()}
    assert set(rows) == set(WATCHLIST)
    assert rows["NVDA"]["change_pct"] == pytest.approx(110 / 90 * 100 - 100)  # in-session trade
    assert rows["BTC/USD"]["asset"] == "crypto"
    assert rows["BTC/USD"]["change_pct"] == pytest.approx(50 / (52 * 0.9) * 100 - 100)
    assert len(rows["NVDA"]["sparkline"]) == 30


def test_indices_use_etf_proxies(client):
    labels = [r["label"] for r in client.get("/api/indices").json()]
    assert labels == ["S&P 500", "Nasdaq 100", "Russell 2000"]


def test_bars_with_emas(client):
    d = client.get("/api/bars", params={"symbol": "BTC/USD", "timeframe": "5m"}).json()
    assert d["feed"] == "crypto"
    assert len(d["bars"]) == len(d["ema20"]) == 80
    d = client.get("/api/bars", params={"symbol": "NVDA", "timeframe": "1D"}).json()
    assert d["feed"] == "sip"
    d = client.get("/api/bars", params={"symbol": "NVDA", "timeframe": "15m"}).json()
    assert d["feed"] == "iex"


def test_bars_rejects_unknown_symbol_and_timeframe(client):
    assert client.get("/api/bars", params={"symbol": "GME"}).status_code == 404
    r = client.get("/api/bars", params={"symbol": "SPY", "timeframe": "3m"})
    assert r.status_code == 400


def _snap_at(trade_utc):
    return NS(
        latest_trade=NS(price=110.0, timestamp=trade_utc),
        daily_bar=NS(close=105.0, timestamp=datetime(2026, 12, 9, 5, 0, tzinfo=UTC)),
        previous_daily_bar=NS(close=100.0, timestamp=datetime(2026, 12, 8, 5, 0, tzinfo=UTC)),
    )


def test_reference_close_rule():
    from backend.api.market import reference_close

    # During the Dec 9 session (15:00 ET): vs Dec 8 close
    assert reference_close(_snap_at(datetime(2026, 12, 9, 20, 0, tzinfo=UTC)), False) == 100.0
    # After hours (16:44 ET) and the next pre-market: vs Dec 9 close
    assert reference_close(_snap_at(datetime(2026, 12, 9, 21, 44, tzinfo=UTC)), False) == 105.0
    assert reference_close(_snap_at(datetime(2026, 12, 10, 12, 0, tzinfo=UTC)), False) == 105.0
    # Crypto: always the previous UTC day's close
    assert reference_close(_snap_at(datetime(2026, 12, 10, 12, 0, tzinfo=UTC)), True) == 100.0


def test_upstream_failure_is_502_not_crash(client):
    client.app.state.services.trading = NS(get_account=lambda: 1 / 0)
    assert client.get("/api/account").status_code == 502


def test_chart_payload_emas_warm_up_then_slice():
    closes = 100 * np.cumprod(1 + np.random.default_rng(0).normal(0, 0.01, 700))
    df = pd.DataFrame({
        "symbol": "X",
        "timestamp": pd.date_range("2024-01-01", periods=700, freq="h", tz="UTC"),
        "open": closes, "high": closes, "low": closes, "close": closes, "volume": 1.0,
    }).set_index(["symbol", "timestamp"])  # fmt: skip
    d = build_chart_payload(df, "X", "1H", "iex")
    assert len(d["bars"]) == MAX_BARS
    e = EMA(20)
    expected = [e.update(c) for c in closes][-MAX_BARS:]
    assert np.allclose([p["value"] for p in d["ema20"]], expected)
    r = RSI(14)
    for c in closes:
        r.update(c)
    assert d["rsi14"] == pytest.approx(r.value)


# ---------- live price hub ----------


def test_hub_flush_sends_only_changed_symbols():
    hub = PriceHub([], [], None, None)
    q = hub.subscribe()
    hub.record_trade("stocks", "SPY", 700.0, 1.0)
    hub.record_trade("stocks", "SPY", 701.0, 2.0)
    hub.record_trade("stocks", "NVDA", 130.0, 2.0)
    msg = hub.flush()
    assert msg["data"]["SPY"]["price"] == 701.0
    assert set(msg["data"]) == {"SPY", "NVDA"}
    assert q.get_nowait() == msg
    assert hub.flush() is None  # nothing new


def test_hub_ignores_out_of_order_and_bad_quotes():
    hub = PriceHub([], [], None, None)
    hub.record_trade("crypto", "BTC/USD", 50_000, 10.0)
    hub.record_trade("crypto", "BTC/USD", 49_000, 5.0)  # older
    assert hub.latest["BTC/USD"]["price"] == 50_000
    hub.record_quote("crypto", "BTC/USD", 50_100, 50_000, 11.0)  # crossed
    hub.record_quote("crypto", "BTC/USD", 0, 50_000, 11.0)  # one-sided
    assert hub.latest["BTC/USD"]["kind"] == "trade"
    hub.record_quote("crypto", "BTC/USD", 50_010, 50_020, 12.0)
    assert hub.latest["BTC/USD"] == {"price": 50_015, "ts": 12.0, "size": 0.0, "kind": "mid"}


def test_hub_drops_oldest_for_stalled_client():
    hub = PriceHub([], [], None, None)
    q = hub.subscribe()
    for i in range(150):
        hub.broadcast({"n": i})
    assert q.qsize() == 100
    assert q.get_nowait() == {"n": 50}


def test_websocket_sends_snapshot_then_updates(client):
    client.hub.record_trade("crypto", "ETH/USD", 1500.0, 1.0)
    with client.websocket_connect("/ws/prices") as ws:
        first = ws.receive_json()
        assert first["type"] == "prices" and first["data"]["ETH/USD"]["price"] == 1500.0
        assert ws.receive_json()["type"] == "status"
        client.hub.record_trade("crypto", "ETH/USD", 1501.0, 2.0)
        client.hub.flush()
        assert ws.receive_json()["data"]["ETH/USD"]["price"] == 1501.0


def test_hub_runs_fake_streams_and_stops():
    class FakeStream:
        def __init__(self):
            self.trade_handler = self.quote_handler = None
            self.stopped = asyncio.Event()

        def subscribe_trades(self, h, *symbols):
            self.trade_handler = h

        def subscribe_quotes(self, h, *symbols):
            self.quote_handler = h

        async def _run_forever(self):
            await self.trade_handler(NS(symbol="BTC/USD", price=50_000, size=1, timestamp=NOW))
            await self.stopped.wait()

        async def stop_ws(self):
            self.stopped.set()

    async def scenario():
        hub = PriceHub(["SPY"], ["BTC/USD"], FakeStream, FakeStream, interval=0.01)
        await hub.start()
        await asyncio.sleep(0.05)
        assert hub.latest["BTC/USD"]["price"] == 50_000
        assert hub._streams[1].quote_handler is not None  # crypto also takes quotes
        assert hub._streams[0].quote_handler is None  # stocks: trades only
        await hub.stop()

    asyncio.run(scenario())


def test_health_is_the_dashboards_liveness_check(client):
    # The offline banner polls this; it must answer from local state only.
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json()["ok"] is True
