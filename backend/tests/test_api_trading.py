"""Trading endpoints: ticket orders via the risk manager, kill switch, strategy card, trades."""

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from backend.api.app import Services, create_app
from backend.api.market import MarketData
from backend.api.stream import PriceHub
from backend.engine.risk import RiskConfig
from backend.engine.router import OrderRouter
from backend.engine.store import Store
from backend.tests.fake_broker import FakeBroker
from backend.tests.test_api import NOW, FakeCrypto, FakeStocks

H = {"X-Meridian": "1"}


@pytest.fixture
def env(tmp_path):
    broker = FakeBroker(prices={"SPY": 110.0, "TSLA": 110.0})
    store = Store(tmp_path / "t.sqlite")
    router = OrderRouter(broker, store, RiskConfig(allowlist=frozenset({"SPY", "TSLA", "XLE"})))
    market = MarketData(FakeStocks(), FakeCrypto(), now=lambda: NOW)  # every price = 110
    services = Services(trading=broker, market=market, hub=PriceHub([], [], None, None),
                        store=store, router=router)  # fmt: skip
    with TestClient(create_app(lambda: services)) as c:
        yield c, broker, store


def test_post_requires_custom_header(env):
    c, broker, _ = env
    r = c.post("/api/orders", json={"symbol": "SPY", "side": "buy", "qty": 1})
    assert r.status_code == 403 and broker.submitted == []


def test_ticket_order_goes_through_risk_and_is_sent(env):
    c, broker, store = env
    r = c.post("/api/orders", json={"symbol": "SPY", "side": "buy", "qty": 10}, headers=H)
    body = r.json()
    assert r.status_code == 200 and body["ok"] and len(broker.submitted) == 1
    assert store.order(body["client_order_id"])["est_price"] == 110.0


def test_ticket_order_rejected_by_risk_with_reason(env):
    c, broker, _ = env
    r = c.post("/api/orders", json={"symbol": "SPY", "side": "buy", "qty": 1000}, headers=H)
    body = r.json()
    assert not body["ok"] and body["status"] == "rejected" and "25" in body["reason"]
    assert broker.submitted == []
    r = c.post("/api/orders", json={"symbol": "SPY", "side": "sell", "qty": 1}, headers=H)
    assert "short" in r.json()["reason"]


def test_bad_order_payloads_are_400s(env):
    c, *_ = env
    assert c.post("/api/orders", json={"symbol": "SPY", "side": "hold", "qty": 1},
                  headers=H).status_code == 422  # fmt: skip
    assert c.post("/api/orders", json={"symbol": "SPY", "side": "buy", "qty": 1,
                                       "type": "limit"}, headers=H).status_code == 400  # fmt: skip


def test_kill_needs_typed_confirmation_then_flattens(env):
    c, broker, store = env
    broker.positions["TSLA"] = 3
    assert c.post("/api/kill", json={"confirm": "yes"}, headers=H).status_code == 400
    r = c.post("/api/kill", json={"confirm": "FLATTEN"}, headers=H)
    assert r.json()["killed"] and store.get_flag("killed")
    assert [(o.symbol, o.side.value) for o in broker.submitted] == [("TSLA", "sell")]
    card = c.get("/api/strategies").json()[0]
    assert card["killed"] and not card["enabled"]
    assert c.post("/api/strategies/mean_reversion_close", json={"enabled": True},
                  headers=H).status_code == 409  # fmt: skip
    assert c.post("/api/kill/rearm", json={"confirm": "REARM"}, headers=H).json() == {
        "killed": False, "strategy_enabled": False}  # fmt: skip


def test_strategy_card_is_labelled_experimental(env):
    c, *_ = env
    card = c.get("/api/strategies").json()[0]
    assert card["experimental"] and card["badge"] == "EXPERIMENTAL · NOT VALIDATED"
    assert card["mode"] == "dry_run" and card["dry_runs_required"] == 3
    assert card["sleeve"]["start_equity"] == pytest.approx(20_000)
    r = c.post("/api/strategies/mean_reversion_close", json={"enabled": True}, headers=H)
    assert r.json()["enabled"] and c.get("/api/strategies").json()[0]["enabled"]


def test_trades_are_labelled_by_source_and_direction(env):
    c, broker, _ = env
    t = datetime(2026, 12, 9, 20, 0, tzinfo=UTC)
    o1 = c.post("/api/orders", json={"symbol": "TSLA", "side": "buy", "qty": 2}, headers=H)
    broker.fill(next(iter(broker.orders)), 100.0, at=t)
    from backend.engine.router import BOT_SOURCE

    r = c.app.state.services.router.submit("XLE", "buy", 5, 110.0, BOT_SOURCE,
                                           client_order_id="mrc-20261210-XLE-buy")  # fmt: skip
    broker.fill(list(broker.orders)[-1], 90.0, at=t.replace(hour=21))
    assert o1.json()["ok"] and r["ok"]
    trades = c.get("/api/trades").json()
    got = [(x["symbol"], x["action"], x["direction"], x["source"], x["experimental"])
           for x in trades]  # fmt: skip
    assert got == [("TSLA", "entry", "long", "manual", False),
                   ("XLE", "entry", "long", "bot:mean_reversion_close", True)]  # fmt: skip
    assert [x["symbol"] for x in c.get("/api/trades?symbol=XLE").json()] == ["XLE"]
