"""Backtest metrics: the full list from CLAUDE.md, plus a year-by-year table.

Conventions
- Returns are measured on DAILY equity (the last value of each trading day), so
  daily and intraday strategies are scored the same way. 252 trading days a year.
- Sharpe and Sortino use a 0% risk-free rate. Sortino's downside deviation is
  sqrt(mean(min(r, 0)^2)) over all days.
- CAGR uses calendar time between the first and last bar.
- Turnover = value traded per year / average equity (1.0 = the whole portfolio
  bought or sold once a year; a full in-and-out round trip counts as 2).
- Exposure = share of bars with any position; avg invested = mean of
  invested value / equity.
"""

import math

import numpy as np
import pandas as pd

from backend.backtest.engine import Result

TRADING_DAYS = 252


def daily_equity(result: Result) -> pd.Series:
    eq = result.equity["equity"]
    return eq.groupby(eq.index.normalize()).last()


def max_drawdown(equity: pd.Series) -> tuple[float, int]:
    """Largest peak-to-trough fall (negative fraction) and the longest stretch,
    in periods, spent below a previous peak."""
    dd = equity / equity.cummax() - 1
    longest = current = 0
    for underwater in (dd < 0).to_numpy():
        current = current + 1 if underwater else 0
        longest = max(longest, current)
    return float(dd.min()), longest


def compute_metrics(result: Result) -> dict[str, float]:
    eq = daily_equity(result)
    rets = eq.pct_change().dropna()
    years = (eq.index[-1] - eq.index[0]).days / 365.25
    final = float(result.equity["equity"].iloc[-1])
    std = rets.std()
    downside = math.sqrt(float((np.minimum(rets, 0) ** 2).mean())) if len(rets) else 0.0
    mdd, mdd_len = max_drawdown(eq)
    # In-market days: a position was held at the previous day's close.
    held_prev = result.equity["invested"].groupby(result.equity.index.normalize()).last() > 0
    in_mkt = rets[held_prev.shift(1).reindex(rets.index).fillna(False).astype(bool)]
    in_std = in_mkt.std() if len(in_mkt) > 1 else 0.0

    trades = result.trades
    closed = trades[trades["status"] == "closed"]
    wins, losses = closed[closed["pnl"] > 0], closed[closed["pnl"] <= 0]
    avg_win = float(wins["pnl"].mean()) if len(wins) else math.nan
    avg_loss = float(losses["pnl"].mean()) if len(losses) else math.nan
    traded = float((result.fills["qty"] * result.fills["price"]).sum())
    invested_frac = result.equity["invested"] / result.equity["equity"]
    growth = final / result.initial_cash
    cagr = (growth ** (1 / years) - 1) * 100 if years > 0 else math.nan
    has_both = len(wins) and len(losses) and avg_loss
    win_loss = abs(avg_win / avg_loss) if has_both else math.nan
    avg_equity = float(result.equity["equity"].mean())
    turnover = traded / avg_equity / years if years > 0 else math.nan

    return {
        "final_equity": final,
        "total_return_pct": (final / result.initial_cash - 1) * 100,
        "cagr_pct": cagr,
        "volatility_pct": float(std * np.sqrt(TRADING_DAYS)) * 100,
        "sharpe": float(rets.mean() / std * np.sqrt(TRADING_DAYS)) if std > 0 else 0.0,
        "in_market_sharpe": (
            float(in_mkt.mean() / in_std * np.sqrt(TRADING_DAYS)) if in_std > 0 else 0.0
        ),
        "days_in_market_pct": len(in_mkt) / len(rets) * 100 if len(rets) else math.nan,
        "sortino": float(rets.mean() / downside * np.sqrt(TRADING_DAYS)) if downside > 0 else 0.0,
        "max_drawdown_pct": mdd * 100,
        "max_drawdown_days": mdd_len,
        "trades": len(trades),
        "win_rate_pct": len(wins) / len(closed) * 100 if len(closed) else math.nan,
        "avg_win": avg_win,
        "avg_loss": avg_loss,
        "win_loss_ratio": win_loss,
        "avg_bars_held": float(closed["bars_held"].mean()) if len(closed) else math.nan,
        "turnover_per_year": turnover,
        "exposure_pct": float((result.equity["invested"] > 0).mean() * 100),
        "avg_invested_pct": float(invested_frac.mean() * 100),
        "total_costs": result.total_costs,
    }


def yearly_table(result: Result) -> pd.DataFrame:
    """Per calendar year: return, worst drawdown, trades opened, exposure, costs."""
    eq = daily_equity(result)
    prev_close = eq.shift(1).fillna(result.initial_cash)
    rows = []
    for year, e in eq.groupby(eq.index.year):
        start = float(prev_close.loc[e.index[0]])
        path = pd.concat([pd.Series([start]), e.reset_index(drop=True)])
        ex = result.equity[result.equity.index.year == year]
        fills = result.fills[pd.DatetimeIndex(result.fills["date"]).year == year]
        rows.append(
            {
                "year": year,
                "return_pct": (float(e.iloc[-1]) / start - 1) * 100,
                "max_drawdown_pct": max_drawdown(path)[0] * 100,
                "trades_opened": int(
                    (pd.DatetimeIndex(result.trades["entry_date"]).year == year).sum()
                ),
                "exposure_pct": float((ex["invested"] > 0).mean() * 100),
                "costs": float(fills["slippage"].sum() + fills["commission"].sum()),
            }
        )
    return pd.DataFrame(rows).set_index("year")
