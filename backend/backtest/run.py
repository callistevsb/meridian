"""Run a backtest against stored daily bars and write files you can check by hand.

    python -m backend.backtest.run                                  # Trend Rider, SPY, 2016-2021
    python -m backend.backtest.run --symbols SPY QQQ --start 2022-01-01 --end 2023-12-31
    python -m backend.backtest.run --strategy mean_reversion        # 14 ETFs, 2016-2021
    python -m backend.backtest.run --strategy opening_range_breakout   # SPY+QQQ, 5-min bars
    python -m backend.backtest.run --strategy mean_reversion_close  # 3:45 signal, MOC fill

Defaults to the development period (CLAUDE.md: develop on 2016-2021).

Indicators warm up on up to a year of bars before --start (as they would have
history live); trading and all results start at --start. Where no earlier data
exists (2016 is where Alpaca's history begins) the run is a cold start.
--cold-start forces a cold start, for comparison. A strategy that declares
`min_history` (Mean Reversion: 200 bars for its SMA) is measured from the first
bar where it could trade when there isn't enough earlier data, and so are its
benchmarks. Multi-symbol runs add an equal-weight buy-and-hold benchmark of the
same symbols, bought once and never rebalanced. Intraday strategies (5-minute
bars from table bars_5m) are flattened at each session's last bar and need no
warm-up; their benchmarks are still buy and hold on DAILY bars, so they include
overnight returns, as a real investor's would. Close-entry strategies get two
bars per day built from daily and 5-minute data (decision at 3:45 pm on the
latest price, fill at the official close) and are sized at the decision price.
Every run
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
from backend.backtest.metrics import (  # noqa: E402
    compute_metrics,
    daily_equity,  # noqa: E402
    yearly_table,
)
from backend.backtest.report import breakeven_bps, cost_sweep, gross_and_net  # noqa: E402
from backend.config import PROJECT_ROOT, get_settings  # noqa: E402
from backend.data.bars import connect, load_bars  # noqa: E402
from backend.data.intraday import load_5m, load_sessions  # noqa: E402
from backend.strategies.base import Strategy  # noqa: E402
from backend.strategies.mean_reversion import UNIVERSE, MeanReversion  # noqa: E402
from backend.strategies.mean_reversion_close import (  # noqa: E402
    MeanReversionClose,
    close_entry_bars,
)
from backend.strategies.opening_range_breakout import OpeningRangeBreakout  # noqa: E402
from backend.strategies.trend_following import ASSETS, TrendFollowing, month_ends  # noqa: E402
from backend.strategies.trend_rider import BuyAndHold, TrendRider  # noqa: E402

DEV_START, DEV_END = date(2016, 1, 1), date(2021, 12, 31)
BENCHMARK = "SPY"
BREAKEVEN_CAP = 200.0  # bps per side; search limit for the break-even slippage
STRATEGY_COLOR, BENCHMARK_COLOR, EQUAL_COLOR = "#257de0", "#f47230", "#00b894"  # slots 1-3

# name -> function(number of symbols) -> fresh strategy instance
STRATEGIES: dict[str, Callable[[int], Strategy]] = {
    "trend_rider": lambda n: TrendRider(weight=1 / n),
    "buy_and_hold": lambda n: BuyAndHold(weight=1 / n),
    "mean_reversion": lambda n: MeanReversion(),
    "opening_range_breakout": lambda n: OpeningRangeBreakout(weight=1 / n),
    "mean_reversion_close": lambda n: MeanReversionClose(),
    "trend_following": lambda n: TrendFollowing(weight=1 / n),
}
DEFAULT_SYMBOLS = {
    "mean_reversion": UNIVERSE,
    "mean_reversion_close": UNIVERSE,
    "opening_range_breakout": ["SPY", "QQQ"],
    "trend_following": ASSETS,
}
INTRADAY = {"opening_range_breakout"}  # run on 5-minute bars, flat by each close
CLOSE_ENTRY = {"mean_reversion_close"}  # decide at 3:45 pm, fill at the official close
UNIVERSE_TAGS = {tuple(UNIVERSE): "etf14", tuple(ASSETS): "assets8"}


def spread_labels(values: list[float], min_gap: float) -> list[float]:
    """Nudge label heights apart so no two are closer than min_gap (keeps order)."""
    order = sorted(range(len(values)), key=lambda i: values[i])
    placed = list(values)
    for a, b in zip(order, order[1:], strict=False):
        if placed[b] - placed[a] < min_gap:
            placed[b] = placed[a] + min_gap
    return placed


def plot_equity(
    gross: Result,
    net: Result,
    bench: Result,
    label: str,
    path: Path,
    equal: Result | None = None,
    equal_label: str | None = None,
) -> None:
    fig, ax = plt.subplots(figsize=(10, 5), dpi=150)
    series = [
        (net, STRATEGY_COLOR, "-", f"{label}, after costs"),
        (gross, STRATEGY_COLOR, "--", f"{label}, before costs"),
        (bench, BENCHMARK_COLOR, "-", f"Buy and hold {BENCHMARK}, after costs"),
    ]
    if equal is not None:
        n = len(equal.symbols)
        name = equal_label or f"Equal-weight buy and hold ({n})"
        series.append((equal, EQUAL_COLOR, "-", f"{name}, after costs"))
    ends = []
    for res, color, style, name in series:
        eq = daily_equity(res)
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
    p.add_argument("--symbols", nargs="+", help="default: SPY, or the strategy's universe")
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
    args.symbols = args.symbols or DEFAULT_SYMBOLS.get(args.strategy, ["SPY"])

    con = connect(get_settings().duckdb_path)
    intraday = args.strategy in INTRADAY
    close_entry = args.strategy in CLOSE_ENTRY
    load_from = args.start if args.cold_start else args.start - timedelta(days=args.warmup_days)
    if intraday:  # the opening range resets daily: no warm-up needed
        bars = {s: load_5m(con, s, args.start, args.end) for s in args.symbols}
        daily = {s: load_bars(con, s, args.start, args.end) for s in args.symbols}
    elif close_entry:
        closes = load_sessions(con)
        history = {s: load_bars(con, s, load_from, args.end) for s in args.symbols}
        m5 = {s: load_5m(con, s, load_from, args.end) for s in args.symbols}
        no_5m = [s for s, df in m5.items() if df.empty]
        if no_5m:
            print(
                f"No 5-minute bars for {no_5m}. Run: "
                f"python -m backend.scripts.download_intraday {' '.join(no_5m)}"
            )
            return 1
        bars = {s: close_entry_bars(history[s], m5[s], closes) for s in args.symbols}
        daily = {s: df[df.index >= pd.Timestamp(args.start)] for s, df in history.items()}
    else:
        bars = {s: load_bars(con, s, load_from, args.end) for s in args.symbols}
        daily = bars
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
    days_source = history if close_entry else bars  # count trading days, not bars
    warmup_bars = max(int((df.index < trade_from).sum()) for df in days_source.values())

    n = len(args.symbols)
    if intraday:
        closes = load_sessions(con)
    if args.strategy == "trend_following":
        ends = month_ends(load_sessions(con).keys())

        def make() -> Strategy:
            s = STRATEGIES[args.strategy](n)
            s.month_ends = ends
            return s
    elif intraday or close_entry:

        def make() -> Strategy:
            s = STRATEGIES[args.strategy](n)
            s.session_close = closes
            return s
    else:
        make = lambda: STRATEGIES[args.strategy](n)  # noqa: E731
    need = getattr(make(), "min_history", 0)
    first_tradable = None
    if not args.cold_start and warmup_bars < need - 1:
        # Not enough history before --start: measure from the first bar where the
        # strategy could trade (its `need`-th bar), for strategy and benchmarks alike.
        timeline = sorted(set().union(*(df.index for df in days_source.values())))
        first_tradable = timeline[need - 1]
        if getattr(make(), "monthly", False):  # first decision: the next month end
            ends_sorted = sorted(make().month_ends)
            first_end = next(d for d in ends_sorted if d >= pd.Timestamp(first_tradable).date())
            first_tradable = pd.Timestamp(first_end)
        if close_entry:  # the first bar of that day: its 3:45 decision bar
            day = pd.Timestamp(first_tradable).normalize()
            all_ts = sorted(set().union(*(df.index for df in bars.values())))
            first_tradable = next(ts for ts in all_ts if ts >= day)
        trade_from = max(trade_from, first_tradable)
    make_bench = lambda: BuyAndHold()  # noqa: E731
    costs = CostModel(args.slippage_bps, args.commission)
    kw = {"initial_cash": args.cash, "trade_from": trade_from}
    bench_kw = {"initial_cash": args.cash, "trade_from": trade_from.normalize()}
    if intraday:
        kw["flatten_at_session_end"] = True
    if close_entry:
        kw["size_at_decision"] = True

    gross, net = gross_and_net(bars, make, costs, **kw)
    bench_gross, bench_net = gross_and_net(bench_bars, make_bench, costs, **bench_kw)
    columns = {
        "strategy_before_costs": compute_metrics(gross),
        "strategy_after_costs": compute_metrics(net),
        f"{BENCHMARK}_before_costs": compute_metrics(bench_gross),
        f"{BENCHMARK}_after_costs": compute_metrics(bench_net),
    }
    equal_net = None
    if n > 1:
        make_equal = lambda: BuyAndHold(weight=1 / n)  # noqa: E731
        equal_gross, equal_net = gross_and_net(daily, make_equal, costs, **bench_kw)
        columns["equal_weight_before_costs"] = compute_metrics(equal_gross)
        columns["equal_weight_after_costs"] = compute_metrics(equal_net)
    if args.strategy == "trend_following":
        # Same ETFs without the filter (the gate's benchmark), and 60/40 SPY/IEF;
        # both rebalanced at the same month ends, under the same costs.
        def monthly(**kw2):
            def mk():
                s = TrendFollowing(use_filter=False, **kw2)
                s.month_ends = make().month_ends
                return s

            return mk

        ew_g, ew_n = gross_and_net(bars, monthly(weight=1 / n), costs, **kw)
        columns["equal_weight_monthly_before_costs"] = compute_metrics(ew_g)
        columns["equal_weight_monthly_after_costs"] = compute_metrics(ew_n)
        sixty = {s: bars[s] for s in ("SPY", "IEF")}
        sf_g, sf_n = gross_and_net(sixty, monthly(weights={"SPY": 0.6, "IEF": 0.4}), costs, **kw)
        columns["sixty_forty_before_costs"] = compute_metrics(sf_g)
        columns["sixty_forty_after_costs"] = compute_metrics(sf_n)
        equal_net = ew_n
    metrics = pd.DataFrame(columns)
    yearly = yearly_table(net)
    yearly[f"{BENCHMARK}_return_pct"] = yearly_table(bench_net)["return_pct"]
    if equal_net is not None:
        yearly["equal_weight_return_pct"] = yearly_table(equal_net)["return_pct"]
    sweep = cost_sweep(bars, make, commission=args.commission, **kw)
    breakeven = breakeven_bps(bars, make, commission=args.commission, high=BREAKEVEN_CAP, **kw)

    tag = UNIVERSE_TAGS.get(tuple(args.symbols), "-".join(args.symbols))
    suffix = "_cold" if args.cold_start else ""
    name = f"{args.strategy}_{tag}_{args.start}_{args.end}{suffix}"
    out = PROJECT_ROOT / "research" / "results" / name
    out.mkdir(parents=True, exist_ok=True)
    metrics.to_csv(out / "metrics.csv", float_format="%.4f")
    yearly.to_csv(out / "yearly.csv", float_format="%.4f")
    sweep.to_csv(out / "cost_sweep.csv", float_format="%.4f")
    net.trades.to_csv(out / "trades.csv", index=False, float_format="%.4f")
    net.fills.to_csv(out / "fills.csv", index=False, float_format="%.4f")
    net.equity.to_csv(out / "equity.csv", float_format="%.4f")
    for s, df in net.signals.items():
        df.to_csv(out / f"bars_with_signals_{s}.csv", float_format="%.4f")
    label = args.strategy.replace("_", " ").title()
    eq_label = (
        f"Same {n} ETFs, equal weight, rebalanced monthly"
        if args.strategy == "trend_following"
        else None
    )
    plot_equity(gross, net, bench_net, label, out / "equity.png", equal=equal_net,
                equal_label=eq_label)  # fmt: skip

    first, last = net.equity.index[0].date(), net.equity.index[-1].date()
    print(f"{args.strategy} on {tag}, {first} to {last}")
    if first_tradable is not None:
        print(
            f"Measured from {trade_from.date()}, bar {need} (first possible trade); "
            "earlier bars only warm up indicators, for strategy and benchmarks"
        )
    elif warmup_bars:
        print(f"Indicators warmed up on {warmup_bars} bars before {trade_from.date()}")
    else:
        print("Cold start: indicators begin at the first bar (no earlier data)")
    print(
        f"After costs = {args.slippage_bps} bps slippage per side + ${args.commission} per order\n"
    )
    print(metrics.round(2).to_string())
    print("\nYear by year (after costs):\n" + yearly.round(2).to_string())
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
