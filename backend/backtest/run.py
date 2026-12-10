"""Run a backtest against stored daily bars and write files you can check by hand.

    python -m backend.backtest.run                                  # Trend Rider, SPY, 2016-2021
    python -m backend.backtest.run --symbols SPY QQQ --start 2022-01-01 --end 2023-12-31

Defaults to the development period (CLAUDE.md: develop on 2016-2021).

Indicators warm up on up to a year of bars before --start (as they would have
history live); trading and all results start at --start. Where no earlier data
exists (2016 is where Alpaca's history begins) the run is a cold start.
--cold-start forces a cold start, for comparison. Every run
reports the strategy before costs (zero slippage and commission) and after
costs, against buy-and-hold SPY under the same costs. Output goes to
research/results/<strategy>_<symbols>_<start>_<end>/:

    metrics.csv                 strategy and SPY benchmark, before and after costs
    yearly.csv                  year-by-year results, after costs
    cost_sweep.csv              results at 0/2/5/10/20 bps slippage per side
    trades.csv, fills.csv       after costs; fills show the slippage paid
    bars_with_signals_<SYM>.csv every bar: OHLC, indicators, target, shares
    equity.csv, equity.png      equity curves
"""

import argparse
from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from backend.backtest.engine import CostModel, Result  # noqa: E402
from backend.backtest.metrics import compute_metrics, yearly_table  # noqa: E402
from backend.backtest.report import breakeven_bps, cost_sweep, gross_and_net  # noqa: E402
from backend.config import PROJECT_ROOT, get_settings  # noqa: E402
from backend.data.bars import connect, load_bars  # noqa: E402
from backend.strategies.base import Strategy  # noqa: E402
from backend.strategies.trend_rider import BuyAndHold, TrendRider  # noqa: E402

DEV_START, DEV_END = date(2016, 1, 1), date(2021, 12, 31)
BENCHMARK = "SPY"
BREAKEVEN_CAP = 200.0  # bps per side; search limit for the break-even slippage
STRATEGY_COLOR, BENCHMARK_COLOR = "#257de0", "#f47230"  # categorical slots 1 and 2

# name -> function(number of symbols) -> fresh strategy instance
STRATEGIES: dict[str, Callable[[int], Strategy]] = {
    "trend_rider": lambda n: TrendRider(weight=1 / n),
    "buy_and_hold": lambda n: BuyAndHold(weight=1 / n),
}


def spread_labels(values: list[float], min_gap: float) -> list[float]:
    """Nudge label heights apart so no two are closer than min_gap (keeps order)."""
    order = sorted(range(len(values)), key=lambda i: values[i])
    placed = list(values)
    for a, b in zip(order, order[1:], strict=False):
        if placed[b] - placed[a] < min_gap:
            placed[b] = placed[a] + min_gap
    return placed


def plot_equity(gross: Result, net: Result, bench: Result, label: str, path: Path) -> None:
    fig, ax = plt.subplots(figsize=(10, 5), dpi=150)
    series = [
        (net, STRATEGY_COLOR, "-", f"{label}, after costs"),
        (gross, STRATEGY_COLOR, "--", f"{label}, before costs"),
        (bench, BENCHMARK_COLOR, "-", f"Buy and hold {BENCHMARK}, after costs"),
    ]
    ends = []
    for res, color, style, name in series:
        eq = res.equity["equity"]
        ax.plot(eq.index, eq.values, color=color, linestyle=style, linewidth=2, label=name)
        ends.append((eq.index[-1], float(eq.iloc[-1])))
    lo, hi = ax.get_ylim()
    x0, x1 = ax.get_xlim()
    heights = spread_labels([v for _, v in ends], min_gap=(hi - lo) * 0.045)
    for (x, v), y in zip(ends, heights, strict=True):
        ax.text(
            mdates.date2num(x) + (x1 - x0) * 0.01,
            y,
            f"${v:,.0f}",
            va="center",
            fontsize=9,
            color="#333333",
            clip_on=False,
        )
    ax.set_title(f"Equity: {label} vs buy and hold {BENCHMARK}", loc="left", fontsize=12)
    ax.yaxis.set_major_formatter(matplotlib.ticker.StrMethodFormatter("${x:,.0f}"))
    ax.grid(axis="y", color="#e5e5e5", linewidth=0.8)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.legend(frameon=False, loc="best")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--strategy", default="trend_rider", choices=sorted(STRATEGIES))
    p.add_argument("--symbols", nargs="+", default=["SPY"])
    p.add_argument("--start", type=date.fromisoformat, default=DEV_START)
    p.add_argument("--end", type=date.fromisoformat, default=DEV_END)
    p.add_argument("--cash", type=float, default=100_000)
    p.add_argument("--slippage-bps", type=float, default=5.0)
    p.add_argument("--commission", type=float, default=0.0)
    p.add_argument("--warmup-days", type=int, default=365, help="calendar days of warm-up data")
    p.add_argument(
        "--cold-start", action="store_true", help="no warm-up (indicators start at --start)"
    )
    args = p.parse_args()

    con = connect(get_settings().duckdb_path)
    load_from = args.start if args.cold_start else args.start - timedelta(days=args.warmup_days)
    bars = {s: load_bars(con, s, load_from, args.end) for s in args.symbols}
    bench_bars = {BENCHMARK: load_bars(con, BENCHMARK, args.start, args.end)}
    missing = [s for s, df in {**bars, **bench_bars}.items() if df.empty]
    if missing:
        print(
            f"No bars for {missing}. Run: "
            f"python -m backend.scripts.download_bars {' '.join(missing)}"
        )
        return 1

    in_period = [df.index[df.index >= pd.Timestamp(args.start)] for df in bars.values()]
    trade_from = min(ix[0] for ix in in_period if len(ix))
    warmup_bars = max(int((df.index < trade_from).sum()) for df in bars.values())

    n = len(args.symbols)
    make = lambda: STRATEGIES[args.strategy](n)  # noqa: E731
    make_bench = lambda: BuyAndHold()  # noqa: E731
    costs = CostModel(args.slippage_bps, args.commission)
    kw = {"initial_cash": args.cash, "trade_from": trade_from}

    gross, net = gross_and_net(bars, make, costs, **kw)
    bench_gross, bench_net = gross_and_net(bench_bars, make_bench, costs, **kw)
    metrics = pd.DataFrame(
        {
            "strategy_before_costs": compute_metrics(gross),
            "strategy_after_costs": compute_metrics(net),
            f"{BENCHMARK}_before_costs": compute_metrics(bench_gross),
            f"{BENCHMARK}_after_costs": compute_metrics(bench_net),
        }
    )
    sweep = cost_sweep(bars, make, commission=args.commission, **kw)
    breakeven = breakeven_bps(bars, make, commission=args.commission, high=BREAKEVEN_CAP, **kw)

    tag = "-".join(args.symbols)
    suffix = "_cold" if args.cold_start else ""
    name = f"{args.strategy}_{tag}_{args.start}_{args.end}{suffix}"
    out = PROJECT_ROOT / "research" / "results" / name
    out.mkdir(parents=True, exist_ok=True)
    metrics.to_csv(out / "metrics.csv", float_format="%.4f")
    yearly_table(net).to_csv(out / "yearly.csv", float_format="%.4f")
    sweep.to_csv(out / "cost_sweep.csv", float_format="%.4f")
    net.trades.to_csv(out / "trades.csv", index=False, float_format="%.4f")
    net.fills.to_csv(out / "fills.csv", index=False, float_format="%.4f")
    net.equity.to_csv(out / "equity.csv", float_format="%.4f")
    for s, df in net.signals.items():
        df.to_csv(out / f"bars_with_signals_{s}.csv", float_format="%.4f")
    plot_equity(gross, net, bench_net, args.strategy.replace("_", " ").title(), out / "equity.png")

    first, last = net.equity.index[0].date(), net.equity.index[-1].date()
    print(f"{args.strategy} on {tag}, {first} to {last}")
    if warmup_bars:
        print(f"Indicators warmed up on {warmup_bars} bars before {trade_from.date()}")
    else:
        print("Cold start: indicators begin at the first bar (no earlier data)")
    print(
        f"After costs = {args.slippage_bps} bps slippage per side + ${args.commission} per order\n"
    )
    print(metrics.round(2).to_string())
    print("\nYear by year (after costs):\n" + yearly_table(net).round(2).to_string())
    print("\nCost sweep:\n" + sweep.round(2).to_string())
    if breakeven is None:
        be = "loses money even at zero cost"
    elif breakeven >= BREAKEVEN_CAP:
        be = f"above {BREAKEVEN_CAP:.0f} bps per side (still profitable at the search limit)"
    else:
        be = f"{breakeven} bps per side"
    print(f"\nBreak-even slippage: {be}")
    print(f"\nWrote {out.relative_to(PROJECT_ROOT)}/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
