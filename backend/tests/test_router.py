"""Order router and kill switch against a fake broker."""

import pytest

from backend.engine import ledger
from backend.engine.risk import RiskConfig
from backend.engine.router import BOT_SOURCE, OrderRouter
from backend.engine.store import Store
from backend.tests.fake_broker import FakeBroker

CFG = RiskConfig(allowlist=frozenset({"SPY", "QQQ", "TSLA", "BTC/USD"}))


@pytest.fixture
def setup(tmp_path):
    broker = FakeBroker(prices={"SPY": 500.0, "QQQ": 400.0, "TSLA": 300.0})
    store = Store(tmp_path / "t.sqlite")
    return broker, store, OrderRouter(broker, store, CFG)


def test_accepted_order_is_stored_and_sent(setup):
    broker, store, router = setup
    r = router.submit("SPY", "buy", 10, 500.0, "manual")
    assert r["ok"] and r["status"] == "accepted"
    assert len(broker.submitted) == 1
    row = store.order(r["client_order_id"])
    assert row["client_order_id"].startswith("manual-") and row["experimental"] == 0


def test_rejected_order_is_stored_with_reason_and_never_sent(setup):
    broker, store, router = setup
    r = router.submit("SPY", "buy", 100, 500.0, "manual")  # 50% of equity
    assert not r["ok"] and r["status"] == "rejected" and "25" in r["reason"]
    assert broker.submitted == []
    assert store.order(r["client_order_id"])["status"] == "rejected"
    assert store.events()[0]["kind"] == "risk_reject"


def test_dry_run_is_recorded_not_sent(setup):
    broker, store, router = setup
    r = router.submit("SPY", "buy", 4, 500.0, BOT_SOURCE, time_in_force="cls",
                      client_order_id="mrc-20261210-SPY-buy", dry_run=True)  # fmt: skip
    assert r["status"] == "dry_run" and broker.submitted == []
    assert store.order("mrc-20261210-SPY-buy")["experimental"] == 1


def test_same_bot_order_id_never_sent_twice(setup):
    broker, _, router = setup
    coid = "mrc-20261210-SPY-buy"
    assert router.submit("SPY", "buy", 4, 500.0, BOT_SOURCE, client_order_id=coid)["ok"]
    again = router.submit("SPY", "buy", 4, 500.0, BOT_SOURCE, client_order_id=coid)
    assert again["status"] == "duplicate" and len(broker.submitted) == 1


def test_broker_failure_recorded(setup):
    broker, store, router = setup
    broker.fail_next = True
    r = router.submit("SPY", "buy", 1, 500.0, "manual")
    assert r["status"] == "failed" and "buying power" in r["reason"]
    assert store.order(r["client_order_id"])["status"] == "failed"


def test_sync_records_fills_and_bot_ledger(setup):
    broker, store, router = setup
    r = router.submit("SPY", "buy", 4, 500.0, BOT_SOURCE, time_in_force="cls",
                      client_order_id="mrc-1")  # fmt: skip
    broker.fill(store.order(r["client_order_id"])["alpaca_id"], 501.0)
    assert router.sync() == 1
    fills = router.bot_fills()
    assert ledger.positions(fills) == {"SPY": 4}
    sl = ledger.sleeve(20_000.0, fills, {"SPY": 510.0})
    assert sl.cash == pytest.approx(20_000 - 4 * 501) and sl.pnl == pytest.approx(4 * 9)
    # The ticket now refuses SPY: the bot holds it.
    assert router.submit("SPY", "buy", 1, 500.0, "manual")["status"] == "rejected"


def test_kill_cancels_sells_everything_by_owner_and_blocks_buys(setup):
    broker, store, router = setup
    # Bot owns 4 SPY; the user owns 2 TSLA; one manual order is still open.
    r = router.submit("SPY", "buy", 4, 500.0, BOT_SOURCE, client_order_id="mrc-1")
    broker.fill(store.order(r["client_order_id"])["alpaca_id"], 500.0)
    broker.positions["TSLA"] = 2
    router.sync()
    open_ = router.submit("QQQ", "buy", 1, 400.0, "manual")
    out = router.kill()
    assert out["canceled"] == 1
    assert store.order(open_["client_order_id"])["status"] == "canceled"
    sells = {(o.symbol, o.client_order_id.split("-")[0], float(o.qty)) for o in broker.submitted
             if o.side.value == "sell"}  # fmt: skip
    assert sells == {("SPY", "mrc", 4.0), ("TSLA", "manual", 2.0)}
    assert store.get_flag("killed") is True
    assert store.get_flag("enabled:mean_reversion_close") is False
    assert router.submit("QQQ", "buy", 1, 400.0, "manual")["status"] == "rejected"
    router.rearm()
    assert router.submit("QQQ", "buy", 1, 400.0, "manual")["ok"]


def test_label_trades_entry_exit_long_short():
    fills = [
        {"time": "1", "symbol": "X", "side": "buy", "qty": 10, "price": 1, "source": "manual"},
        {"time": "2", "symbol": "X", "side": "sell", "qty": 4, "price": 1, "source": "manual"},
        {"time": "3", "symbol": "X", "side": "sell", "qty": 10, "price": 1, "source": "manual"},
        {"time": "4", "symbol": "X", "side": "buy", "qty": 6, "price": 1, "source": "manual"},
        {"time": "5", "symbol": "X", "side": "buy", "qty": 5, "price": 1, "source": BOT_SOURCE},
    ]
    got = [(t["action"], t["direction"], t["qty"], t["experimental"])
           for t in ledger.label_trades(fills)]  # fmt: skip
    assert got == [
        ("entry", "long", 10, False),
        ("exit", "long", 4, False),
        ("exit", "long", 6, False),  # the sell crosses zero: exit the rest of the long...
        ("entry", "short", 4, False),  # ...and open a short with the remainder
        ("exit", "short", 4, False),
        ("entry", "long", 2, False),
        ("entry", "long", 5, True),  # bot trades tracked separately
    ]
