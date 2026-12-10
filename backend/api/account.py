"""Paper account data for the dashboard. READ-ONLY: nothing here sends orders.

Orders arrive in Phase 3, and only through the risk manager.
"""

from alpaca.trading.enums import QueryOrderStatus
from alpaca.trading.requests import GetOrdersRequest


def _f(x) -> float | None:
    return float(x) if x is not None else None


def account_summary(tc) -> dict:
    a = tc.get_account()
    equity, last = float(a.equity), float(a.last_equity)
    return {
        "equity": equity,
        "last_equity": last,
        "day_pl": equity - last,
        "day_pl_pct": (equity / last - 1) * 100 if last else None,
        "cash": float(a.cash),
        "buying_power": float(a.buying_power),
        "long_market_value": _f(a.long_market_value),
        "short_market_value": _f(a.short_market_value),
        "status": str(getattr(a.status, "value", a.status)),
        "paper": True,
    }


def positions(tc) -> list[dict]:
    out = []
    for p in tc.get_all_positions():
        out.append(
            {
                "symbol": p.symbol,
                "side": str(getattr(p.side, "value", p.side)),
                "qty": float(p.qty),
                "avg_entry_price": float(p.avg_entry_price),
                "current_price": _f(p.current_price),
                "market_value": _f(p.market_value),
                "cost_basis": float(p.cost_basis),
                "unrealized_pl": _f(p.unrealized_pl),
                "unrealized_plpc": (
                    float(p.unrealized_plpc) * 100 if p.unrealized_plpc is not None else None
                ),
            }
        )
    return out


def orders(tc, limit: int = 20) -> list[dict]:
    req = GetOrdersRequest(status=QueryOrderStatus.ALL, limit=limit)
    out = []
    for o in tc.get_orders(req):
        out.append(
            {
                "id": str(o.id),
                "symbol": o.symbol,
                "side": str(getattr(o.side, "value", o.side)),
                "type": str(getattr(o.order_type, "value", o.order_type)),
                "qty": _f(o.qty),
                "filled_qty": _f(o.filled_qty),
                "filled_avg_price": _f(o.filled_avg_price),
                "limit_price": _f(o.limit_price),
                "status": str(getattr(o.status, "value", o.status)),
                "submitted_at": o.submitted_at.isoformat() if o.submitted_at else None,
            }
        )
    return out


def clock(tc) -> dict:
    c = tc.get_clock()
    return {
        "is_open": bool(c.is_open),
        "timestamp": c.timestamp.isoformat(),
        "next_open": c.next_open.isoformat(),
        "next_close": c.next_close.isoformat(),
    }
