"""Trading endpoints' helpers: strategy card, trades for chart markers, next run time.

Every order these endpoints cause goes through backend.engine.router, so through
the risk manager. The strategy is a forward test: EXPERIMENTAL, NOT VALIDATED.
"""

from datetime import UTC, datetime, timedelta

from backend.engine import ledger
from backend.engine.router import BOT_SOURCE, STRATEGY, OrderRouter
from backend.engine.store import Store

DRY_RUNS_REQUIRED = 3
HEARTBEAT_MAX_AGE = timedelta(seconds=90)


def _v(x):
    return getattr(x, "value", x)


def filled_orders(tc, days: int = 365) -> list[dict]:
    """Every filled order in the paper account (any origin), oldest first."""
    from alpaca.trading.enums import QueryOrderStatus
    from alpaca.trading.requests import GetOrdersRequest

    after = datetime.now(UTC) - timedelta(days=days)
    out, seen = [], set()
    for _ in range(20):  # 20 pages x 500 orders is far more than this account will have
        page = tc.get_orders(GetOrdersRequest(status=QueryOrderStatus.CLOSED, limit=500,
                                              after=after, direction="asc"))  # fmt: skip
        new = [o for o in page if str(o.id) not in seen]
        for o in new:
            seen.add(str(o.id))
            if o.filled_qty and float(o.filled_qty) > 0 and o.filled_at is not None:
                out.append({
                    "id": str(o.id),
                    "time": o.filled_at.isoformat(),
                    "symbol": o.symbol,
                    "side": str(_v(o.side)),
                    "qty": float(o.filled_qty),
                    "price": float(o.filled_avg_price),
                    "source": ledger.source_of(o.client_order_id),
                })  # fmt: skip
        if len(page) < 500 or not new:
            break
        after = max(o.submitted_at for o in page)
    return sorted(out, key=lambda f: f["time"])


def trades(tc, symbol: str | None = None, limit: int = 200) -> list[dict]:
    labelled = ledger.label_trades(filled_orders(tc))
    if symbol:
        labelled = [t for t in labelled if t["symbol"] == symbol]
    return labelled[-limit:]


def next_run(tc, now: datetime | None = None) -> str | None:
    """Next bot run (UTC ISO): 15 min before the next close whose order cutoff hasn't passed."""
    from backend.data.intraday import fetch_calendar
    from backend.engine.bot import ET, MOC_CUTOFF
    from backend.strategies.mean_reversion_close import SIGNAL_LEAD

    now = now or datetime.now(UTC)
    today = now.astimezone(ET).date()
    try:
        cal = fetch_calendar(tc, today, today + timedelta(days=10))
    except Exception:
        return None
    for c in cal["close"]:
        close = c.replace(tzinfo=ET) if c.tzinfo is None else c
        if now < close - MOC_CUTOFF:
            return (close - SIGNAL_LEAD).astimezone(UTC).isoformat()
    return None


def strategy_card(router: OrderRouter, store: Store, next_run_iso: str | None) -> dict:
    hb = store.get_flag("bot") or {}
    beat = hb.get("heartbeat")
    running = bool(beat) and datetime.now(UTC) - datetime.fromisoformat(beat) < HEARTBEAT_MAX_AGE
    sleeve_flag = store.get_flag(f"sleeve:{STRATEGY}")
    acct = router.trading.get_account()
    start = float(sleeve_flag["start_equity"]) if sleeve_flag else 0.2 * float(acct.equity)
    prices = {}
    for p in router.trading.get_all_positions():
        prices[router._symbol(p.symbol)] = float(p.current_price or 0)
    fills = router.bot_fills()
    sl = ledger.sleeve(start, fills, prices)
    last = store.get_flag("last_run")
    latest = store.decisions(STRATEGY, 14)
    run_at = latest[0]["run_at"] if latest else None
    return {
        "name": STRATEGY,
        "title": "Mean Reversion (close entry)",
        "experimental": True,
        "badge": "EXPERIMENTAL · NOT VALIDATED",
        "note": "Forward test on paper. Failed its development gate; results never count "
        "as a pass (research/mean-reversion-close.md).",
        "enabled": bool(store.get_flag(f"enabled:{STRATEGY}", False)),
        "mode": store.get_flag(f"mode:{STRATEGY}", "dry_run"),
        "dry_runs_done": len(store.get_flag(f"dry_runs:{STRATEGY}", [])),
        "dry_runs_required": DRY_RUNS_REQUIRED,
        "killed": bool(store.get_flag("killed", False)),
        "bot_running": running,
        "next_run": hb.get("next_run") if running and hb.get("next_run") else next_run_iso,
        "last_run": last,
        "sleeve": {
            "start_equity": start,
            "start_date": sleeve_flag["start_date"] if sleeve_flag else None,
            "fixed": bool(sleeve_flag),
            "equity": sl.equity,
            "cash": sl.cash,
            "pnl": sl.pnl,
            "pnl_pct": sl.pnl / start * 100 if start else None,
            "positions": [
                {"symbol": s, "qty": q, "price": prices.get(s), "value": q * prices.get(s, 0)}
                for s, q in sl.positions.items()
            ],
        },
        "last_decisions": [
            {
                "symbol": d["symbol"],
                "action": d["action"],
                "price": d["price"],
                "rsi2": d["info"].get("rsi2"),
                "sma200": d["info"].get("sma200"),
                "dry_run": bool(d["dry_run"]),
            }
            for d in latest
            if d["run_at"] == run_at
        ],  # fmt: skip
        "source": BOT_SOURCE,
    }
