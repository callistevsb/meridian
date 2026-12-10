"""A small stateful fake of alpaca-py's TradingClient for router/bot/API tests."""

import itertools
from datetime import UTC, datetime
from types import SimpleNamespace as NS


class FakeBroker:
    def __init__(self, equity=100_000.0, last_equity=100_000.0, positions=None, prices=None):
        self.equity, self.last_equity = equity, last_equity
        self.positions = dict(positions or {})  # alpaca symbol -> qty
        self.prices = dict(prices or {})
        self.orders: dict[str, NS] = {}
        self.submitted: list = []
        self._ids = itertools.count(1)
        self.fail_next = False

    # account
    def get_account(self):
        return NS(equity=str(self.equity), last_equity=str(self.last_equity), cash="0",
                  buying_power="0", long_market_value="0", short_market_value="0",
                  status=NS(value="ACTIVE"))  # fmt: skip

    def get_all_positions(self):
        return [NS(symbol=s, side=NS(value="long"), qty=str(q),
                   current_price=str(self.prices.get(s, 100.0)), avg_entry_price="100",
                   market_value=str(q * self.prices.get(s, 100.0)), cost_basis="0",
                   unrealized_pl="0", unrealized_plpc="0")
                for s, q in self.positions.items() if q]  # fmt: skip

    def get_orders(self, req=None):
        status = getattr(getattr(req, "status", None), "value", None)
        out = list(self.orders.values())
        if status == "open":
            out = [o for o in out if o.status.value in ("new", "accepted", "partially_filled")]
        elif status == "closed":
            out = [o for o in out if o.status.value in ("filled", "canceled", "expired")]
        return out

    def get_clock(self):
        now = datetime(2026, 12, 10, 17, 0, tzinfo=UTC)
        return NS(is_open=True, timestamp=now, next_open=now, next_close=now)

    # orders
    def submit_order(self, req):
        if self.fail_next:
            self.fail_next = False
            raise RuntimeError("insufficient buying power")
        oid = f"a{next(self._ids)}"
        o = NS(id=oid, client_order_id=req.client_order_id, symbol=req.symbol,
               side=NS(value=req.side.value), qty=str(req.qty), filled_qty="0",
               filled_avg_price=None, filled_at=None, status=NS(value="accepted"),
               order_type=NS(value=getattr(req, "type", NS(value="market")).value),
               time_in_force=req.time_in_force.value, limit_price=getattr(req, "limit_price", None),
               submitted_at=datetime.now(UTC))  # fmt: skip
        self.orders[oid] = o
        self.submitted.append(req)
        return o

    def get_order_by_id(self, oid):
        return self.orders[oid]

    def cancel_orders(self):
        open_ = [o for o in self.orders.values() if o.status.value in ("new", "accepted")]
        for o in open_:
            o.status = NS(value="canceled")
        return open_

    # test helper: fill an order and move the position
    def fill(self, oid, price, at=None):
        o = self.orders[oid]
        o.status, o.filled_qty, o.filled_avg_price = NS(value="filled"), o.qty, str(price)
        o.filled_at = at or datetime.now(UTC)
        sym = o.symbol.replace("/", "")
        q = float(o.qty) * (1 if o.side.value == "buy" else -1)
        self.positions[sym] = self.positions.get(sym, 0) + q
        self.prices[sym] = price
