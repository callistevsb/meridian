"""Portfolio backtester, engine v1: many symbols, one cash balance, any timeframe.

Timing (unchanged from the hand-verified Phase 1 engine):
  1. At each timestamp's close the strategy receives that timestamp's bars only
     and returns a target fraction of equity per symbol.
  2. If a symbol's target changed, an order fills at that symbol's NEXT open.
  3. A signal on a symbol's last bar has no next open, so it is ignored.

At each fill timestamp, sells execute before buys so freed cash can be reused.
Buys are sized as target x equity (valued at the opens) in whole shares, and
are capped by available cash: the portfolio never borrows cash.

Short positions: a negative target sells short |target| x equity, sized at the
sell fill price, in whole shares. Short-sale proceeds go to cash and the
position is valued at minus shares x price, so equity = cash + net position
value. Covering (a buy back to a smaller short or to flat) buys exactly the
shares needed and is never capped by cash. A target that flips sign closes the
old side first, then opens the new one. No borrow fee is modelled: shorts are
only used intraday (flat by the close) for now. "invested" is the GROSS value of
positions (longs plus absolute shorts), so exposure counts shorts.

Costs: slippage in basis points makes buys fill above the reference price and
sells below it; a flat commission per order is added. Each fill records what
it paid in costs, so results can be reported before and after costs.

Intraday option `flatten_at_session_end`: on each symbol's last bar of a
trading day, any position is sold at that bar's close (minus slippage) and any
order waiting for the next open is dropped, so nothing is held overnight.

Warm-up option `trade_from`: bars before this timestamp are fed to the strategy
(so indicators start with real history, as they would live) but no orders are
placed and nothing is recorded. Trading and measurement start at `trade_from`,
with the full initial cash. Without it, a strategy needing 50 bars would sit
flat for the first 50 bars of every test period.

Sizing option `size_at_decision`: by default a fill is sized from the equity
and price at the fill (the next open), which is what a next-open order can do.
With this option, the share count is fixed when the order is decided, from the
equity and the symbol's price at that bar's close: buy shares = floor((target x
equity - current value - commission) / price incl. slippage), sell down to
floor(target x equity / price). This is how a market-on-close order works (the
quantity is sent before the closing price is known). Buys are still capped by
the cash available at the fill price. Long positions only.

Rebalancing: a Decision with rebalance=True is traded back to its target at
the next open even if the target is unchanged (e.g. reset every holding to 1/8
each month). It is sold down if its value at the open is above target x equity,
bought up otherwise (capped by cash). Long positions only.

Run time is linear in the number of bars: strategies update incrementally.
"""

import math
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from backend.strategies.base import Bar, PortfolioView, Strategy


@dataclass(frozen=True)
class CostModel:
    slippage_bps: float = 5.0
    commission_per_order: float = 0.0

    def buy_price(self, price: float) -> float:
        return price * (1 + self.slippage_bps / 10_000)

    def sell_price(self, price: float) -> float:
        return price * (1 - self.slippage_bps / 10_000)


ZERO_COSTS = CostModel(slippage_bps=0.0, commission_per_order=0.0)

FILL_COLUMNS = [
    "date", "symbol", "side", "qty", "price", "ref_price", "slippage", "commission", "reason",
]  # fmt: skip
TRADE_COLUMNS = [
    "symbol", "entry_date", "entry_price", "qty", "exit_date", "exit_price",
    "pnl", "return_pct", "bars_held", "costs", "status", "direction",
]  # fmt: skip


@dataclass
class Result:
    strategy: str
    symbols: list[str]
    equity: pd.DataFrame  # per timestamp: cash, equity, invested, positions
    signals: dict[str, pd.DataFrame]  # per symbol, per bar: OHLC, indicators, target, shares
    fills: pd.DataFrame
    trades: pd.DataFrame  # round trips, flat to flat, per symbol
    initial_cash: float
    costs: CostModel = field(default_factory=CostModel)

    @property
    def total_costs(self) -> float:
        return float(self.fills["slippage"].sum() + self.fills["commission"].sum())


def run_backtest(
    bars: dict[str, pd.DataFrame] | pd.DataFrame,
    strategy: Strategy,
    initial_cash: float = 100_000.0,
    costs: CostModel | None = None,
    flatten_at_session_end: bool = False,
    symbol: str = "SYM",
    trade_from: pd.Timestamp | None = None,
    size_at_decision: bool = False,
) -> Result:
    """`bars`: {symbol: DataFrame indexed by timestamp with open/high/low/close/volume}.
    A single DataFrame is accepted for one symbol (named by `symbol`)."""
    costs = costs or CostModel()
    if isinstance(bars, pd.DataFrame):
        bars = {symbol: bars}
    bars = {s: df for s, df in bars.items() if not df.empty}
    if not bars:
        raise ValueError("No bars to backtest")

    symbols = sorted(bars)
    timeline = pd.DatetimeIndex(sorted(set().union(*(df.index for df in bars.values()))))
    n = len(timeline)

    # Per symbol: OHLCV as a numpy array, and its row number at each timeline step (-1 = no bar).
    arr = {s: bars[s][["open", "high", "low", "close", "volume"]].to_numpy(float) for s in symbols}
    pos = {
        s: pd.Series(np.arange(len(bars[s])), index=bars[s].index)
        .reindex(timeline)
        .fillna(-1)
        .astype(int)
        .to_numpy()
        for s in symbols
    }
    last_row = {s: len(bars[s]) - 1 for s in symbols}
    if flatten_at_session_end:
        session_end = {
            s: np.r_[bars[s].index.normalize()[1:] != bars[s].index.normalize()[:-1], True]
            for s in symbols
        }

    cash = initial_cash
    shares = dict.fromkeys(symbols, 0)
    current_target = dict.fromkeys(symbols, 0.0)
    pending: dict[str, float] = {}
    decided_at: dict[str, tuple[float, float]] = {}  # symbol -> (equity, price) at decision
    rebalance: set[str] = set()  # pending orders that reset an unchanged target
    last_price = dict.fromkeys(symbols, math.nan)
    fills: list[dict] = []
    equity_rows: list[tuple] = []
    signal_rows: dict[str, list[dict]] = {s: [] for s in symbols}

    def fill(ts, sym, side, qty, ref, reason):
        nonlocal cash
        px = costs.buy_price(ref) if side == "buy" else costs.sell_price(ref)
        signed = qty if side == "buy" else -qty
        shares[sym] += signed
        cash -= signed * px + costs.commission_per_order
        fills.append(
            {
                "date": ts,
                "symbol": sym,
                "side": side,
                "qty": qty,
                "price": px,
                "ref_price": ref,
                "slippage": abs(px - ref) * qty,
                "commission": costs.commission_per_order,
                "reason": reason,
            }  # fmt: skip
        )

    trade_from = pd.Timestamp(trade_from) if trade_from is not None else None
    if trade_from is not None and timeline[-1] < trade_from:
        raise ValueError(f"No bars on or after trade_from={trade_from.date()}")

    for i in range(n):
        ts = timeline[i]
        today = {s: pos[s][i] for s in symbols if pos[s][i] >= 0}

        # --- 0. Warm-up: the strategy sees the bar, the portfolio does nothing.
        if trade_from is not None and ts < trade_from:
            for s, r in today.items():
                last_price[s] = arr[s][r, 3]
            view = PortfolioView(cash=cash, equity=cash, shares=dict(shares))
            strategy.on_bar(ts, {s: Bar(*arr[s][r]) for s, r in today.items()}, view)
            continue

        # --- 1. Fill orders decided at the previous close, at this bar's open.
        to_fill = [s for s in pending if s in today]
        if to_fill:
            opens = {s: arr[s][today[s], 0] for s in today}
            equity_open = cash + sum(
                q * opens.get(s, last_price[s]) for s, q in shares.items() if q
            )
            # Rebalance of an unchanged target: sell if the holding is above target, else buy.
            same = {s for s in to_fill if s in rebalance and pending[s] == current_target[s]}
            above = {s for s in same if shares[s] * opens[s] > pending[s] * equity_open}
            sells = [s for s in to_fill if pending[s] < current_target[s] or s in above]
            buys = [s for s in to_fill if pending[s] > current_target[s] or s in same - above]

            for s in sells:
                if pending[s] >= 0:  # reduce or close a long (unchanged long-only path)
                    eq_ref, px_ref = decided_at.get(s, (equity_open, opens[s]))
                    keep = math.floor(pending[s] * eq_ref / px_ref)
                    qty = max(0, shares[s] - keep)
                    if qty:
                        fill(ts, s, "sell", qty, opens[s], "signal")
                    continue
                if shares[s] > 0:  # flip: close the long first
                    fill(ts, s, "sell", shares[s], opens[s], "signal")
                qty = shares[s] - _short_shares(pending[s], equity_open, costs.sell_price(opens[s]))
                if qty > 0:
                    fill(ts, s, "sell", qty, opens[s], "signal")
            for s in buys:
                if shares[s] < 0:  # cover a short, fully or down to the new short size
                    want = (
                        _short_shares(pending[s], equity_open, costs.sell_price(opens[s]))
                        if pending[s] < 0
                        else 0
                    )
                    qty = want - shares[s]
                    if qty > 0:
                        fill(ts, s, "buy", qty, opens[s], "signal")
                    if pending[s] <= 0:
                        continue
                eq_ref, px_ref = decided_at.get(s, (equity_open, opens[s]))
                budget = pending[s] * eq_ref - shares[s] * px_ref - costs.commission_per_order
                affordable = (cash - costs.commission_per_order) / costs.buy_price(opens[s])
                qty = max(0, math.floor(min(budget / costs.buy_price(px_ref), affordable)))
                if qty:
                    fill(ts, s, "buy", qty, opens[s], "signal")
            for s in to_fill:
                current_target[s] = pending.pop(s)
                decided_at.pop(s, None)
                rebalance.discard(s)

        # --- 2. Decide at this bar's close, with only this timestamp's bars.
        for s, r in today.items():
            last_price[s] = arr[s][r, 3]
        invested = sum(q * last_price[s] for s, q in shares.items() if q)
        view = PortfolioView(cash=cash, equity=cash + invested, shares=dict(shares))
        bars_now = {s: Bar(*arr[s][r]) for s, r in today.items()}
        decisions = strategy.on_bar(ts, bars_now, view)

        for s, d in decisions.items():
            if s not in today:
                continue
            rebal = d.rebalance and d.target > 0
            if (d.target != current_target[s] or rebal) and today[s] < last_row[s]:
                if rebal and d.target < 0:
                    raise ValueError("rebalancing supports long positions only")
                pending[s] = d.target
                if rebal:
                    rebalance.add(s)
                else:
                    rebalance.discard(s)
                if size_at_decision:
                    if d.target < 0:
                        raise ValueError("size_at_decision supports long positions only")
                    decided_at[s] = (view.equity, last_price[s])

        # --- 3. Intraday: flatten anything still held at the session's last bar.
        if flatten_at_session_end:
            for s, r in today.items():
                if session_end[s][r]:
                    pending.pop(s, None)
                    decided_at.pop(s, None)
                    rebalance.discard(s)
                    if shares[s] > 0:
                        fill(ts, s, "sell", shares[s], arr[s][r, 3], "session_end")
                    elif shares[s] < 0:
                        fill(ts, s, "buy", -shares[s], arr[s][r, 3], "session_end")
                    current_target[s] = 0.0

        # --- 4. Record. Equity uses the net position value; "invested" is gross.
        net = sum(q * last_price[s] for s, q in shares.items() if q)
        gross = sum(abs(q) * last_price[s] for s, q in shares.items() if q)
        equity_rows.append((ts, cash, cash + net, gross, sum(1 for q in shares.values() if q)))
        for s, r in today.items():
            o, h, lo, c, _ = arr[s][r]
            d = decisions.get(s)
            signal_rows[s].append(
                {
                    "date": ts,
                    "open": o,
                    "high": h,
                    "low": lo,
                    "close": c,
                    **(d.info if d else {}),
                    "target": d.target if d else current_target[s],
                    "shares": shares[s],
                }  # fmt: skip
            )

    equity = pd.DataFrame(
        equity_rows, columns=["date", "cash", "equity", "invested", "positions"]
    ).set_index("date")
    signals = {
        s: pd.DataFrame(rows).set_index("date")
        if rows
        else pd.DataFrame(index=pd.DatetimeIndex([], name="date"))
        for s, rows in signal_rows.items()
    }
    fills_df = pd.DataFrame(fills, columns=FILL_COLUMNS)
    trades = _round_trips(fills_df, signals)
    return Result(strategy.name, symbols, equity, signals, fills_df, trades, initial_cash, costs)


def _short_shares(target: float, equity: float, sell_px: float) -> int:
    """Negative share count for a short target: whole shares, sized at the sell fill price."""
    return -math.floor(-target * equity / sell_px)


def _round_trips(fills: pd.DataFrame, signals: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """One trade per symbol per stretch from flat back to flat.

    Entry/exit prices are the average fill prices (slippage included, commission
    not); pnl subtracts the commissions actually paid.
    """
    trades = []
    for sym, f in fills.groupby("symbol", sort=True):
        held, t = 0, None
        for row in f.itertuples():
            if t is None:
                t = {"symbol": sym, "entry_date": row.date, "buy_qty": 0, "buy_value": 0.0,
                     "sell_qty": 0, "sell_value": 0.0, "commission": 0.0, "costs": 0.0,
                     "direction": "long" if row.side == "buy" else "short"}  # fmt: skip
            if row.side == "buy":
                t["buy_qty"] += row.qty
                t["buy_value"] += row.qty * row.price
                held += row.qty
            else:
                t["sell_qty"] += row.qty
                t["sell_value"] += row.qty * row.price
                held -= row.qty
            t["commission"] += row.commission
            t["costs"] += row.slippage + row.commission
            if held == 0:
                trades.append(_close(t, row.date, signals[sym], "closed"))
                t = None
        if t is not None:  # still open: mark the rest to the last close
            last = signals[sym]["close"].iloc[-1]
            side = "sell" if held > 0 else "buy"
            t[f"{side}_value"] += abs(held) * last
            t[f"{side}_qty"] += abs(held)
            trades.append(_close(t, signals[sym].index[-1], signals[sym], "open"))
    return pd.DataFrame(trades, columns=TRADE_COLUMNS)


def _close(t: dict, exit_date, sig: pd.DataFrame, status: str) -> dict:
    pnl = t["sell_value"] - t["buy_value"] - t["commission"]
    entry, exit_ = ("buy", "sell") if t["direction"] == "long" else ("sell", "buy")
    return {
        "symbol": t["symbol"],
        "entry_date": t["entry_date"],
        "entry_price": t[f"{entry}_value"] / t[f"{entry}_qty"],
        "qty": t[f"{entry}_qty"],
        "exit_date": exit_date,
        "exit_price": t[f"{exit_}_value"] / t[f"{exit_}_qty"],
        "pnl": pnl,
        "return_pct": pnl / t[f"{entry}_value"] * 100,
        "direction": t["direction"],
        "bars_held": sig.index.get_loc(exit_date) - sig.index.get_loc(t["entry_date"]),
        "costs": t["costs"],
        "status": status,
    }
