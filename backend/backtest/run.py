"""Run a backtest against stored bars and write files you can check by hand.

    python -m backend.backtest.run                      # Trend Rider on SPY, 2016-2021
    python -m backend.backtest.run --start 2016-01-01 --end 2021-12-31 --symbol SPY

Defaults to the development period (CLAUDE.md: develop on 2016-2021). Output goes
to research/results/<strategy>_<symbol>_<start>_<end>/:
    bars_with_signals.csv   every bar: OHLC, EMAs, target, shares, cash, equity
    trades.csv              round trips with fill prices (slippage included)
    benchmark_bars.csv      the same for buy-and-hold
    metrics.csv             strategy vs buy-and-hold side by side
    equity.png              equity curves
"""

import argparse
from datetime import date
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from backend.backtest.engine import CostModel, Result, run_backtest  # noqa: E402
from backend.backtest.metrics import compute_metrics  # noqa: E402
from backend.config import PROJECT_ROOT, get_settings  # noqa: E402
from backend.data.bars import connect, load_bars  # noqa: E402
from backend.strategies.trend_rider import BuyAndHold, TrendRider  # noqa: E402

DEV_START, DEV_END = date(2016, 1, 1), date(2021, 12, 31)
STRATEGY_COLOR, BENCHMARK_COLOR = "#257de0", "#f47230"  # categorical slots 1 and 2


def plot_equity(strategy: Result, benchmark: Result, symbol: str, path: Path) -> None:
    fig, ax = plt.subplots(figsize=(10, 5), dpi=150)
    for res, color, label in [
        (strategy, STRATEGY_COLOR, "Trend Rider (EMA 20/50)"),
        (benchmark, BENCHMARK_COLOR, f"Buy and hold {symbol}"),
    ]:
        eq = res.bars["equity"]
        ax.plot(eq.index, eq.values, color=color, linewidth=2, label=label)
        ax.annotate(
            f"${eq.iloc[-1]:,.0f}",
            (eq.index[-1], eq.iloc[-1]),
            xytext=(6, 0),
            textcoords="offset points",
            va="center",
            fontsize=9,
            color="#333333",
        )
    ax.set_title(f"Equity, {symbol}: Trend Rider vs buy and hold", loc="left", fontsize=12)
    ax.yaxis.set_major_formatter(matplotlib.ticker.StrMethodFormatter("${x:,.0f}"))
    ax.grid(axis="y", color="#e5e5e5", linewidth=0.8)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.legend(frameon=False, loc="upper left")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--symbol", default="SPY")
    p.add_argument("--start", type=date.fromisoformat, default=DEV_START)
    p.add_argument("--end", type=date.fromisoformat, default=DEV_END)
    p.add_argument("--cash", type=float, default=100_000)
    p.add_argument("--slippage-bps", type=float, default=5.0)
    p.add_argument("--commission", type=float, default=0.0)
    args = p.parse_args()

    con = connect(get_settings().duckdb_path)
    bars = load_bars(con, args.symbol, args.start, args.end)
    if bars.empty:
        print(f"No bars for {args.symbol}. Run: python -m backend.scripts.download_bars")
        return 1

    costs = CostModel(args.slippage_bps, args.commission)
    strat = run_backtest(bars, TrendRider(), args.cash, costs)
    bench = run_backtest(bars, BuyAndHold(), args.cash, costs)

    out = (
        PROJECT_ROOT / "research" / "results" / f"trend_rider_{args.symbol}_{args.start}_{args.end}"
    )
    out.mkdir(parents=True, exist_ok=True)
    strat.bars.to_csv(out / "bars_with_signals.csv", float_format="%.4f")
    strat.trades.to_csv(out / "trades.csv", index=False, float_format="%.4f")
    bench.bars.to_csv(out / "benchmark_bars.csv", float_format="%.4f")
    metrics = pd.DataFrame(
        {
            "trend_rider": compute_metrics(strat),
            f"buy_and_hold_{args.symbol}": compute_metrics(bench),
        }
    )
    metrics.to_csv(out / "metrics.csv", float_format="%.4f")
    plot_equity(strat, bench, args.symbol, out / "equity.png")

    print(f"{args.symbol} {bars.index[0].date()} to {bars.index[-1].date()}, {len(bars)} bars")
    print(f"Costs: {args.slippage_bps} bps slippage per side, ${args.commission} per order\n")
    print(metrics.round(2).to_string())
    print(f"\nWrote {out.relative_to(PROJECT_ROOT)}/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
