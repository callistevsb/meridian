"""REFERENCE ONLY: the Phase 1 engine, hand-verified in the Phase 1 gate.

Kept unchanged so engine v1 can be tested against it. Do not use in new code.

A simple bar-by-bar backtester for one symbol (Phase 1).

Timing, which is what prevents look-ahead:
  1. At bar t's close the strategy sees bars[0..t] and returns a target.
  2. If the target changed, an order fills at bar t+1's OPEN.
  3. A signal on the last bar has no next open, so it is ignored.

Costs: slippage in basis points makes buys fill above the open and sells below
it; a flat commission per order is charged too (zero by default, as at Alpaca).

Sizing: target fraction of equity in whole shares, computed at the fill price.
Orders are only sent when the target changes, so a fully-long position is not
rebalanced every day as its value drifts.
"""

import math
from dataclasses import dataclass, field

import pandas as pd

from backend.tests.reference_v0_strategy import Strategy


@dataclass(frozen=True)
class CostModel:
    slippage_bps: float = 5.0
    commission_per_order: float = 0.0

    def buy_price(self, price: float) -> float:
        return price * (1 + self.slippage_bps / 10_000)

    def sell_price(self, price: float) -> float:
        return price * (1 - self.slippage_bps / 10_000)


@dataclass
class Result:
    strategy: str
    bars: pd.DataFrame  # one row per bar: prices, indicators, target, position, equity
    fills: pd.DataFrame  # every order fill
    trades: pd.DataFrame  # round trips (entry to exit)
    initial_cash: float
    costs: CostModel = field(default_factory=CostModel)


def run_backtest(
    bars: pd.DataFrame,
    strategy: Strategy,
    initial_cash: float = 100_000.0,
    costs: CostModel | None = None,
) -> Result:
    costs = costs or CostModel()
    if bars.empty:
        raise ValueError("No bars to backtest")

    cash = initial_cash
    shares = 0
    current_target = 0.0
    pending_target: float | None = None
    rows, fills = [], []

    for t in range(len(bars)):
        bar = bars.iloc[t]
        date = bars.index[t]

        # --- 1. Fill any order decided at the previous close, at this bar's open.
        if pending_target is not None:
            open_px = float(bar["open"])
            if pending_target > current_target:  # buy
                px = costs.buy_price(open_px)
                equity = cash + shares * open_px
                budget = pending_target * equity - shares * open_px - costs.commission_per_order
                qty = max(0, math.floor(budget / px))
                side = "buy"
            else:  # sell down to target
                px = costs.sell_price(open_px)
                equity = cash + shares * open_px
                keep = math.floor(pending_target * equity / open_px)
                qty = max(0, shares - keep)
                side = "sell"
            if qty > 0:
                signed = qty if side == "buy" else -qty
                shares += signed
                cash -= signed * px + costs.commission_per_order
                fills.append({"date": date, "side": side, "qty": qty, "price": px, "open": open_px})
            current_target = pending_target
            pending_target = None

        # --- 2. Decide at this bar's close, using only bars up to and including t.
        decision = strategy.decide(bars.iloc[: t + 1])
        if decision.target != current_target and t < len(bars) - 1:
            pending_target = decision.target

        close_px = float(bar["close"])
        rows.append(
            {
                "date": date,
                "open": float(bar["open"]),
                "high": float(bar["high"]),
                "low": float(bar["low"]),
                "close": close_px,
                **decision.info,
                "target": decision.target,
                "shares": shares,
                "cash": cash,
                "equity": cash + shares * close_px,
            }
        )

    bars_out = pd.DataFrame(rows).set_index("date")
    fills_df = pd.DataFrame(fills, columns=["date", "side", "qty", "price", "open"])
    trades_df = _round_trips(fills_df, bars_out, costs)
    return Result(strategy.name, bars_out, fills_df, trades_df, initial_cash, costs)


def _round_trips(fills: pd.DataFrame, bars: pd.DataFrame, costs: CostModel) -> pd.DataFrame:
    """Pair each buy with the next sell. Phase 1 strategies are all-in/all-out."""
    cols = [
        "entry_date",
        "entry_price",
        "qty",
        "exit_date",
        "exit_price",
        "pnl",
        "return_pct",
        "bars_held",
        "status",
    ]
    trades, open_buy = [], None
    for f in fills.itertuples():
        if f.side == "buy":
            open_buy = f
        elif open_buy is not None:
            trades.append(_trade(open_buy, f.date, f.price, f.qty, bars, costs, "closed"))
            open_buy = None
    if open_buy is not None:  # still open at the end: mark to the last close
        last = bars.index[-1]
        trades.append(
            _trade(open_buy, last, bars["close"].iloc[-1], open_buy.qty, bars, costs, "open")
        )
    return pd.DataFrame(trades, columns=cols)


def _trade(buy, exit_date, exit_price, qty, bars, costs, status) -> dict:
    pnl = (exit_price - buy.price) * qty - 2 * costs.commission_per_order
    return {
        "entry_date": buy.date,
        "entry_price": buy.price,
        "qty": qty,
        "exit_date": exit_date,
        "exit_price": exit_price,
        "pnl": pnl,
        "return_pct": (exit_price / buy.price - 1) * 100,
        "bars_held": bars.index.get_loc(exit_date) - bars.index.get_loc(buy.date),
        "status": status,
    }
