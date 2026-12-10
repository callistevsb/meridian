"""Order router: the only code that sends orders to Alpaca (paper account).

Every order goes: request -> risk manager -> trade store -> Alpaca. A rejected
order is stored with the reason and never sent. Dry-run orders are stored and
never sent. Client order ids carry the owner (`mrc-` = the Mean Reversion bot,
`manual-` = the order ticket); a bot id is fixed per day, symbol and side, so a
retry can never send the same order twice (Alpaca refuses a duplicate id).

Kill switch: cancel every open order, then sell every position with a market
order (crypto: GTC). Each sale is tagged with its owner, so the bot's ledger
stays right. Outside market hours Alpaca queues stock sales for the next open.
The strategy is disabled and new buys are refused until re-armed by hand.
"""

import logging
import uuid
from datetime import UTC, datetime

from backend.engine import ledger
from backend.engine.risk import AccountState, OrderRequest, RiskConfig, check
from backend.engine.store import Store

log = logging.getLogger(__name__)

STRATEGY = "mean_reversion_close"
BOT_SOURCE = f"bot:{STRATEGY}"


def _v(x):
    return getattr(x, "value", x)


def _f(x) -> float:
    return float(x) if x not in (None, "") else 0.0


def is_crypto(symbol: str) -> bool:
    return "/" in symbol


class OrderRouter:
    def __init__(self, trading, store: Store, cfg: RiskConfig):
        self.trading = trading
        self.store = store
        self.cfg = cfg

    # ---------------------------------------------------------------- state
    def _symbol(self, alpaca_symbol: str) -> str:
        """Alpaca reports crypto positions as BTCUSD; we use BTC/USD."""
        if alpaca_symbol.endswith("USD") and f"{alpaca_symbol[:-3]}/USD" in self.cfg.allowlist:
            return f"{alpaca_symbol[:-3]}/USD"
        return alpaca_symbol

    def bot_fills(self) -> list[dict]:
        return self.store.filled(BOT_SOURCE)

    def account_state(self) -> AccountState:
        from alpaca.trading.enums import QueryOrderStatus
        from alpaca.trading.requests import GetOrdersRequest

        a = self.trading.get_account()
        pos, prices = {}, {}
        for p in self.trading.get_all_positions():
            s = self._symbol(p.symbol)
            qty = _f(p.qty) * (-1 if str(_v(p.side)) == "short" else 1)
            pos[s] = qty
            if p.current_price is not None:
                prices[s] = _f(p.current_price)
        open_orders = []
        for o in self.trading.get_orders(GetOrdersRequest(status=QueryOrderStatus.OPEN)):
            remaining = _f(o.qty) - _f(o.filled_qty)
            src = ledger.source_of(o.client_order_id)
            open_orders.append((self._symbol(o.symbol), str(_v(o.side)), remaining, src))
        return AccountState(
            equity=_f(a.equity),
            last_equity=_f(a.last_equity),
            positions=pos,
            prices=prices,
            open_orders=open_orders,
            bot_positions=ledger.positions(self.bot_fills()),
            killed=bool(self.store.get_flag("killed", False)),
        )

    # --------------------------------------------------------------- orders
    def submit(
        self,
        symbol: str,
        side: str,
        qty: float,
        est_price: float,
        source: str,
        order_type: str = "market",
        time_in_force: str | None = None,
        limit_price: float | None = None,
        client_order_id: str | None = None,
        reason: str = "",
        dry_run: bool = False,
        state: AccountState | None = None,
    ) -> dict:
        """Check, record and (unless dry run or rejected) send one order."""
        tif = time_in_force or ("gtc" if is_crypto(symbol) else "day")
        prefix = "mrc" if source == BOT_SOURCE else "manual"
        coid = client_order_id or f"{prefix}-{uuid.uuid4().hex[:12]}"
        if self.store.order(coid):
            return {"ok": False, "client_order_id": coid, "status": "duplicate",
                    "reason": "an order with this id was already handled"}  # fmt: skip
        price = limit_price if order_type == "limit" and limit_price else est_price
        state = state or self.account_state()
        verdict = check(OrderRequest(symbol, side, qty, price or 0.0, source), state, self.cfg)
        row = dict(
            client_order_id=coid, source=source, experimental=int(source.startswith("bot:")),
            symbol=symbol, side=side, qty=qty, order_type=order_type, time_in_force=tif,
            limit_price=limit_price, est_price=est_price,
        )  # fmt: skip
        if not verdict.ok:
            self.store.add_order(**row, status="rejected", reason=verdict.reason)
            self.store.event("risk_reject", f"{source} {side} {qty:g} {symbol}: {verdict.reason}")
            return {"ok": False, "client_order_id": coid, "status": "rejected",
                    "reason": verdict.reason}  # fmt: skip
        if dry_run:
            self.store.add_order(**row, status="dry_run", reason=reason or "dry run")
            return {"ok": True, "client_order_id": coid, "status": "dry_run", "reason": reason}
        self.store.add_order(**row, status="pending_send", reason=reason or verdict.reason)
        try:
            o = self.trading.submit_order(self._request(row, coid))
        except Exception as e:  # Alpaca refused or network failed: record, don't retry
            msg = f"{type(e).__name__}: {e}"[:300]
            self.store.update_order(coid, status="failed", reason=msg)
            self.store.event("order_failed", f"{source} {side} {qty:g} {symbol}: {msg}")
            return {"ok": False, "client_order_id": coid, "status": "failed", "reason": msg}
        self.store.update_order(coid, alpaca_id=str(o.id), status=str(_v(o.status)))
        self._apply(coid, o)
        return {"ok": True, "client_order_id": coid, "status": str(_v(o.status)),
                "reason": verdict.reason}  # fmt: skip

    def _request(self, row: dict, coid: str):
        from alpaca.trading.enums import OrderSide, TimeInForce
        from alpaca.trading.requests import LimitOrderRequest, MarketOrderRequest

        common = dict(
            symbol=row["symbol"], qty=row["qty"], client_order_id=coid,
            side=OrderSide.BUY if row["side"] == "buy" else OrderSide.SELL,
            time_in_force=TimeInForce(row["time_in_force"]),
        )  # fmt: skip
        if row["order_type"] == "limit":
            return LimitOrderRequest(**common, limit_price=row["limit_price"])
        return MarketOrderRequest(**common)

    def _apply(self, coid: str, o) -> None:
        filled = _f(getattr(o, "filled_qty", 0))
        fields = {"status": str(_v(o.status)), "filled_qty": filled}
        if filled:
            fields["filled_avg_price"] = _f(o.filled_avg_price)
            at = getattr(o, "filled_at", None)
            fields["filled_at"] = at.isoformat() if at else datetime.now(UTC).isoformat()
        self.store.update_order(coid, **fields)

    def sync(self) -> int:
        """Refresh every unfinished order from Alpaca. Returns how many changed."""
        changed = 0
        for row in self.store.orders(open_only=True):
            if not row["alpaca_id"]:
                continue
            try:
                o = self.trading.get_order_by_id(row["alpaca_id"])
            except Exception as e:
                log.warning("sync %s failed: %s", row["client_order_id"], e)
                continue
            before = (row["status"], row["filled_qty"])
            self._apply(row["client_order_id"], o)
            after = self.store.order(row["client_order_id"])
            changed += (after["status"], after["filled_qty"]) != before
        return changed

    # ---------------------------------------------------------- kill switch
    def kill(self, by: str = "dashboard") -> dict:
        self.store.set_flag("killed", True)
        self.store.set_flag(f"enabled:{STRATEGY}", False)
        canceled = 0
        try:
            res = self.trading.cancel_orders()
            canceled = len(res or [])
        except Exception as e:
            self.store.event("kill_error", f"cancel_orders failed: {e}")
        self.sync()
        state = self.account_state()
        stamp = datetime.now(UTC).strftime("%Y%m%d%H%M%S")
        results = []
        for s, qty in state.positions.items():
            if qty <= 0:
                continue  # long only: shorts can't exist; never buy in a kill
            bot_qty = state.bot_positions.get(s, 0.0)
            parts = [(BOT_SOURCE, bot_qty), ("manual", qty - bot_qty)]
            for source, q in parts:
                if q <= 1e-9:
                    continue
                tag = "mrc" if source == BOT_SOURCE else "manual"
                safe = s.replace("/", "")
                results.append(
                    self.submit(
                        s, "sell", q, state.prices.get(s, 0.0) or 1.0, source,
                        client_order_id=f"{tag}-kill-{stamp}-{safe}",
                        reason="kill switch", state=state,
                    )
                )  # fmt: skip
        self.store.event("kill", f"kill switch by {by}: {canceled} orders canceled, "
                         f"{len(results)} closing orders sent",
                         {"results": results})  # fmt: skip
        return {"killed": True, "canceled": canceled, "closing_orders": results}

    def rearm(self, by: str = "dashboard") -> None:
        self.store.set_flag("killed", False)
        self.store.event("rearm", f"kill switch re-armed by {by}; strategy stays disabled")
