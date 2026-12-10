# Trend Rider

Status: **Phase 1.** Rules fixed; development-period (2016–2021) results below.
Validation (2022–2023) not run yet.

## Idea

Prices that have been rising tend to keep rising for a while, and falls tend to
continue too (time-series momentum). Being long only while a short-term average
sits above a longer one should keep most of the uptrends and sit out part of the
big declines.

## Why it might work (who is on the other side)

- Investors under-react to news at first and catch up slowly, so moves continue.
- Forced and late sellers (margin calls, de-risking mandates) push declines further.
- Time-series momentum is documented across asset classes over decades
  (Moskowitz, Ooi and Pedersen, 2012). The cost is many small losses in sideways
  markets ("whipsaws"), which is why most investors don't do it.

## Rules (Phase 1 version)

| | |
|---|---|
| Universe | SPY only |
| Data | Alpaca daily bars, split- and dividend-adjusted |
| Indicators | EMA(20), EMA(50) of the close; `alpha = 2/(n+1)`, `EMA[0] = close[0]` |
| Warm-up | No position before 50 bars of history |
| Entry | Close with EMA20 > EMA50 → buy at the **next open** |
| Exit | Close with EMA20 ≤ EMA50 → sell at the **next open** |
| Sizing | 100% of equity, whole shares, $100,000 start |
| Stop | None in Phase 1 (2×ATR trailing stop added in Phase 2) |
| Costs | $0 commission, 5 bps slippage per side |
| Benchmark | Buy and hold SPY, same engine and costs |

Implementation detail: the rule is state-based ("long while EMA20 > EMA50"). After
the first bar this is identical to "buy on a cross up, sell on a cross down". The
only difference is at the end of the warm-up: if EMA20 is already above EMA50 there,
it buys straight away instead of waiting for a fresh cross.

## What would prove it wrong

Decided 2026-12-09. Trend Rider is rejected if, on the 2022–2023 validation period:

- its Sharpe ratio is below half of its 2016–2021 Sharpe (below **0.60**, given the
  1.21 measured below), **or**
- its max drawdown is not smaller than buy and hold SPY's over the same period.

A trend filter that doesn't reduce drawdown isn't worth having.

## Data splits

- Development: 2016–2021
- Validation: 2022–2023
- Holdout: 2024–now, touched once at the end

## Phase 1 results (2016–2021, SPY)

Run on 2026-12-09: `uv run python -m backend.backtest.run`, 1,511 daily bars
(2016-01-04 to 2021-12-31), 5 bps slippage per side, $0 commission.

| Metric | Trend Rider | Buy & hold SPY |
|---|---|---|
| Final equity | $222,047 | $260,416 |
| CAGR | 14.2% | 17.3% |
| Volatility | 11.6% | 17.6% |
| Sharpe (rf = 0) | **1.21** | 1.00 |
| Max drawdown | **−14.6%** | −33.8% |
| Longest time under water | 299 bars | 139 bars |
| Trades | 8 (1 still open) | 1 |
| Win rate (closed) | 6 of 7 (86%) | n/a |
| Avg win / avg loss | $18,291 / −$500 | n/a |
| Exposure | 83% | 100% |

![Equity curve](img/trend-rider-v0-spy-2016-2021.png)

**Reading it.** Trend Rider made less money than holding SPY (14.2% vs 17.3% a year)
but with about two thirds of the volatility and less than half the worst drawdown,
so it comes out ahead on a risk-adjusted basis (Sharpe 1.21 vs 1.00). This is the
target CLAUDE.md sets. Almost all of the advantage comes from one episode: it
exited on 2020-03-02, before most of the Covid crash, and missed the −34% fall.
Re-entering on 2020-05-11 also missed part of the rebound, which is why its time
under water (299 bars) is longer than buy and hold's: a smaller hole that took
longer to climb out of. Most of the profit is in two long trades (Nov 2016–Mar
2018 and May 2020–Oct 2021).

**Caution.** 8 trades and one crash are a very small sample. The Sharpe gap could
easily come from luck in timing the 2020 exit. The 2022–2023 validation run is
what decides; that period includes the 2022 bear market, a different kind of
decline (slow and grinding, not a crash).

### Hand check (Phase 1 gate)

Five trades rebuilt in a spreadsheet from `bars_with_signals.csv`: EMAs from the
recursion above, signal at the close, fill at the next open ± 5 bps.

The backtester's trades, for reference (fills include slippage):

| # | Entry | Entry fill | Exit | Exit fill | Shares | P&L |
|---|---|---|---|---|---|---|
| 1 | 2016-03-16 | 171.2556 | 2016-10-18 | 183.6781 | 583 | +$7,242 |
| 2 | 2016-11-16 | 186.7133 | 2018-03-26 | 231.3843 | 574 | +$25,641 |
| 3 | 2018-05-14 | 241.5207 | 2018-10-16 | 245.2573 | 550 | +$2,055 |
| 4 | 2019-02-04 | 241.1405 | 2019-06-03 | 246.6366 | 559 | +$3,072 |
| 5 | 2019-06-12 | 258.8193 | 2019-08-16 | 257.8810 | 533 | −$500 |
| 6 | 2019-09-09 | 269.5447 | 2020-03-02 | 271.0044 | 510 | +$744 |
| 7 | 2020-05-11 | 265.6628 | 2021-10-05 | 402.1788 | 520 | +$70,988 |
| 8 | 2021-10-19 | 420.0599 | open | 445.77 (last close) | 498 | +$12,804 |

Trade 1 entry checked: the 50-bar warm-up ends on 2016-03-15 with EMA20 167.84 >
EMA50 166.17; fill at the next open 171.17 × 1.0005 = 171.2556;
floor(100,000 / 171.2556) = 583 shares.

**Phase 1 gate: passed (2026-12-10).** Trades 1–5 were rebuilt independently in a
spreadsheet ([checks/trend-rider-v0-trade-check.xlsx](checks/trend-rider-v0-trade-check.xlsx)).
Opens were read from `bars_with_signals.csv`. Fills (open × 1.0005 to buy,
× 0.9995 to sell), share counts (cash ÷ buy fill, rounded down, compounding cash)
and P&L were recalculated by formula. EMA20/EMA50 were recomputed from the closes
with the recursion above, and each signal day is the first close with EMA20 > EMA50.

| # | Signal day | Entry date | Entry fill | Shares | Exit date | Exit fill | P&L | Matches? |
|---|---|---|---|---|---|---|---|---|
| 1 | 2016-03-15 | 2016-03-16 | 171.2556 | 583 | 2016-10-18 | 183.6781 | +$7,242.34 | Yes |
| 2 | 2016-11-15 | 2016-11-16 | 186.7133 | 574 | 2018-03-26 | 231.3843 | +$25,641.12 | Yes |
| 3 | 2018-05-11 | 2018-05-14 | 241.5207 | 550 | 2018-10-16 | 245.2573 | +$2,055.14 | Yes |
| 4 | 2019-02-01 | 2019-02-04 | 241.1405 | 559 | 2019-06-03 | 246.6366 | +$3,072.33 | Yes |
| 5 | 2019-06-11 | 2019-06-12 | 258.8193 | 533 | 2019-08-16 | 257.8810 | −$500.14 | Yes |

## Known biases and limits

- One symbol, one parameter set: no claim about generality yet.
- Sharpe uses a 0% risk-free rate; cash earns nothing in the backtest.
- Adjusted prices: historical levels differ from what was actually quoted.
- Flat during the 50-bar warm-up while the benchmark is already invested.
