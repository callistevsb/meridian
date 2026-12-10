"""Risk manager: every order, from the bot or the order ticket, is checked here.

Pure functions on plain data, so every rule is unit-tested without Alpaca.
Limits (CLAUDE.md decisions log, 2026-12-10):
- symbol must be on the allowlist (dashboard watchlist + the 14 Mean Reversion ETFs)
- long only: a sell can never exceed the shares held (no short selling)
- one position at most 25% of account equity, after the order
- gross exposure at most 100% of equity, after the order (no margin)
- daily loss limit: equity 3% or more below the previous close blocks new
  opening orders (buys) for the rest of the day; closing orders still pass
- kill switch engaged: only closing orders pass, until re-armed by hand
- ownership: the ticket can't trade a symbol the bot holds or has an order in,
  and the bot can't trade a symbol with a manual position (Alpaca nets
  positions per symbol, which would corrupt the bot's ledger)
Open orders count as if filled, so two orders can't squeeze past a limit together.
"""

from dataclasses import dataclass, field

MAX_POSITION_PCT = 25.0
MAX_GROSS_PCT = 100.0
DAILY_LOSS_PCT = 3.0


@dataclass(frozen=True)
class OrderRequest:
    symbol: str
    side: str  # "buy" or "sell"
    qty: float
    est_price: float  # latest price (market) or limit price
    source: str  # "manual" or "bot:<strategy>"


@dataclass
class AccountState:
    equity: float
    last_equity: float  # equity at the previous close
    positions: dict[str, float] = field(default_factory=dict)  # symbol -> qty (account)
    prices: dict[str, float] = field(default_factory=dict)  # symbol -> latest price
    open_orders: list[tuple[str, str, float, str]] = field(default_factory=list)
    # (symbol, side, qty, source) of orders not yet filled
    bot_positions: dict[str, float] = field(default_factory=dict)  # from the bot's ledger
    killed: bool = False


@dataclass(frozen=True)
class RiskConfig:
    allowlist: frozenset[str]
    max_position_pct: float = MAX_POSITION_PCT
    max_gross_pct: float = MAX_GROSS_PCT
    daily_loss_pct: float = DAILY_LOSS_PCT


@dataclass(frozen=True)
class Verdict:
    ok: bool
    reason: str


def default_config() -> RiskConfig:
    from backend.api.watchlist import WATCHLIST
    from backend.strategies.mean_reversion import UNIVERSE

    return RiskConfig(allowlist=frozenset(WATCHLIST) | frozenset(UNIVERSE))


def daily_loss_hit(state: AccountState, cfg: RiskConfig) -> bool:
    return state.last_equity > 0 and state.equity <= state.last_equity * (
        1 - cfg.daily_loss_pct / 100
    )


def _pending(state: AccountState, symbol: str, side: str) -> float:
    return sum(q for s, sd, q, _ in state.open_orders if s == symbol and sd == side)


def check(order: OrderRequest, state: AccountState, cfg: RiskConfig) -> Verdict:
    s, side, qty = order.symbol, order.side, order.qty
    if side not in ("buy", "sell"):
        return Verdict(False, f"unknown side {side!r}")
    if not qty or qty <= 0:
        return Verdict(False, "quantity must be positive")
    if s not in cfg.allowlist:
        return Verdict(False, f"{s} is not on the allowlist")
    if order.est_price <= 0:
        return Verdict(False, "no price to value the order")

    is_bot = order.source.startswith("bot:")
    bot_qty = state.bot_positions.get(s, 0.0)
    manual_qty = state.positions.get(s, 0.0) - bot_qty
    bot_orders = any(sym == s and src.startswith("bot:") for sym, _, _, src in state.open_orders)
    if not is_bot and (abs(bot_qty) > 1e-9 or bot_orders):
        return Verdict(False, f"{s} is held or traded by the bot; manual orders refused")
    if is_bot and abs(manual_qty) > 1e-9:
        return Verdict(False, f"{s} has a manual position; the bot won't trade it")

    if side == "sell":
        held = bot_qty if is_bot else state.positions.get(s, 0.0) - bot_qty
        available = held - _pending(state, s, "sell")
        if qty > available + 1e-9:
            return Verdict(False, f"sell {qty:g} exceeds {available:g} held: no short selling")
        return Verdict(True, "closing order")

    # ---- buys open or add to risk
    if state.killed:
        return Verdict(False, "kill switch engaged: only closing orders until re-armed")
    if daily_loss_hit(state, cfg):
        return Verdict(
            False,
            f"daily loss limit: equity {state.equity:,.0f} is {cfg.daily_loss_pct:g}% or more "
            f"below the previous close {state.last_equity:,.0f}; no new buys today",
        )
    eq = state.equity
    value = qty * order.est_price

    def px(sym: str) -> float:
        return state.prices.get(sym, order.est_price if sym == s else 0.0)

    pos_after = (state.positions.get(s, 0.0) + _pending(state, s, "buy")) * px(s) + value
    if pos_after > eq * cfg.max_position_pct / 100 + 1e-6:
        return Verdict(
            False,
            f"{s} would be {pos_after / eq * 100:.1f}% of equity (limit {cfg.max_position_pct:g}%)",
        )
    gross = sum(abs(q) * px(sym) for sym, q in state.positions.items())
    gross += sum(q * px(sym) for sym, sd, q, _ in state.open_orders if sd == "buy")
    if gross + value > eq * cfg.max_gross_pct / 100 + 1e-6:
        return Verdict(
            False,
            f"gross exposure would be {(gross + value) / eq * 100:.1f}% of equity "
            f"(limit {cfg.max_gross_pct:g}%, no margin)",
        )
    return Verdict(True, "within limits")
