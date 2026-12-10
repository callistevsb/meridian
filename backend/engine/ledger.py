"""Ledgers built from fills: the bot's own positions and cash (its sleeve), and
trades labelled entry/exit and long/short for chart markers and the trade list.

The bot's sleeve is a fixed slice of the account (20% of equity on the day it
went live). Its cash and positions come only from the bot's own fills, so the
forward test has its own equity curve, separate from manual trading.
"""

from collections import defaultdict
from dataclasses import dataclass

BOT_PREFIX = {"mrc-": "bot:mean_reversion_close"}  # client_order_id prefix -> source
STRATEGY_LABEL = {"bot:mean_reversion_close": "Mean Reversion (close) · experimental"}


def source_of(client_order_id: str | None) -> str:
    for prefix, source in BOT_PREFIX.items():
        if client_order_id and client_order_id.startswith(prefix):
            return source
    return "manual"


def positions(fills: list[dict]) -> dict[str, float]:
    """Net quantity per symbol from fills with keys symbol, side, filled_qty."""
    pos: dict[str, float] = defaultdict(float)
    for f in fills:
        pos[f["symbol"]] += f["filled_qty"] if f["side"] == "buy" else -f["filled_qty"]
    return {s: q for s, q in pos.items() if abs(q) > 1e-9}


@dataclass
class Sleeve:
    start_equity: float
    cash: float
    positions: dict[str, float]
    market_value: float

    @property
    def equity(self) -> float:
        return self.cash + self.market_value

    @property
    def pnl(self) -> float:
        return self.equity - self.start_equity


def sleeve(start_equity: float, fills: list[dict], prices: dict[str, float]) -> Sleeve:
    cash = start_equity
    for f in fills:
        value = f["filled_qty"] * f["filled_avg_price"]
        cash += -value if f["side"] == "buy" else value
    pos = positions(fills)
    mv = sum(q * prices.get(s, 0.0) for s, q in pos.items())
    return Sleeve(start_equity, cash, pos, mv)


def label_trades(fills: list[dict]) -> list[dict]:
    """Each fill tagged action (entry/exit) and direction (long/short), per source.

    fills: dicts with time, symbol, side, qty, price, source (oldest first).
    A buy from flat opens a long, a sell from a long closes (part of) it, a sell
    from flat opens a short, a buy from a short covers it. A fill that crosses
    zero is split into an exit and an entry.
    """
    pos: dict[tuple[str, str], float] = defaultdict(float)
    out = []
    for f in sorted(fills, key=lambda x: x["time"]):
        key = (f["symbol"], f["source"])
        p, q = pos[key], f["qty"]
        signed = q if f["side"] == "buy" else -q
        parts = []
        if p == 0 or (p > 0) == (signed > 0):
            parts.append(("entry", "long" if signed > 0 else "short", q))
        else:
            closing = min(q, abs(p))
            parts.append(("exit", "long" if p > 0 else "short", closing))
            if q - closing > 1e-9:
                parts.append(("entry", "long" if signed > 0 else "short", q - closing))
        pos[key] = p + signed
        for action, direction, qty in parts:
            out.append({**f, "qty": qty, "action": action, "direction": direction,
                        "experimental": f["source"].startswith("bot:"),
                        "label": STRATEGY_LABEL.get(f["source"], "Manual")})  # fmt: skip
    return out
