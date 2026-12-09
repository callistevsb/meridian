"""Backtest metrics (Phase 1 subset; the full CLAUDE.md list arrives in Phase 2).

Conventions: 252 trading days a year, risk-free rate 0 for Sharpe, CAGR uses
calendar time between the first and last bar.
"""

import math

import numpy as np
import pandas as pd

from backend.backtest.engine import Result

TRADING_DAYS = 252


def max_drawdown(equity: pd.Series) -> tuple[float, int]:
    """Largest peak-to-trough fall (as a negative fraction) and the longest
    time in bars spent below a previous peak."""
    peak = equity.cummax()
    dd = equity / peak - 1
    longest = current = 0
    for underwater in (dd < 0).to_numpy():
        current = current + 1 if underwater else 0
        longest = max(longest, current)
    return float(dd.min()), longest


def compute_metrics(result: Result) -> dict[str, float]:
    equity = result.bars["equity"]
    rets = equity.pct_change().dropna()
    years = (equity.index[-1] - equity.index[0]).days / 365.25
    final = float(equity.iloc[-1])
    cagr = (final / result.initial_cash) ** (1 / years) - 1 if years > 0 else math.nan
    vol = float(rets.std() * np.sqrt(TRADING_DAYS))
    sharpe = float(rets.mean() / rets.std() * np.sqrt(TRADING_DAYS)) if rets.std() > 0 else 0.0
    mdd, mdd_len = max_drawdown(equity)

    trades = result.trades
    closed = trades[trades["status"] == "closed"] if not trades.empty else trades
    wins = closed[closed["pnl"] > 0] if not closed.empty else closed
    losses = closed[closed["pnl"] <= 0] if not closed.empty else closed

    return {
        "final_equity": final,
        "total_return_pct": (final / result.initial_cash - 1) * 100,
        "cagr_pct": cagr * 100,
        "volatility_pct": vol * 100,
        "sharpe": sharpe,
        "max_drawdown_pct": mdd * 100,
        "max_drawdown_bars": mdd_len,
        "trades": len(trades),
        "win_rate_pct": len(wins) / len(closed) * 100 if len(closed) else math.nan,
        "avg_win": float(wins["pnl"].mean()) if len(wins) else math.nan,
        "avg_loss": float(losses["pnl"].mean()) if len(losses) else math.nan,
        "exposure_pct": float((result.bars["shares"] > 0).mean() * 100),
    }
