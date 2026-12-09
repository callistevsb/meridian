# Trend Rider

Status: **Phase 1 draft.** Rules fixed, results pending real data.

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

_To decide (strategy call). Proposal:_ on the 2022–2023 validation period, a Sharpe
ratio below half of the 2016–2021 Sharpe, or no improvement in max drawdown over
buy and hold. A trend filter that doesn't reduce drawdown isn't worth having.

## Data splits

- Development: 2016–2021
- Validation: 2022–2023
- Holdout: 2024–now, touched once at the end

## Phase 1 results (2016–2021, SPY)

_Pending: needs the Alpaca keys and the bar download._

| Metric | Trend Rider | Buy & hold SPY |
|---|---|---|
| CAGR | | |
| Volatility | | |
| Sharpe | | |
| Max drawdown (length) | | |
| Trades | | |
| Win rate | | |
| Exposure | | |

### Hand check (Phase 1 gate)

Five trades rebuilt in a spreadsheet from `bars_with_signals.csv`: EMAs from the
recursion above, signal at the close, fill at the next open ± 5 bps.

| # | Entry date | Entry fill | Exit date | Exit fill | P&L | Matches? |
|---|---|---|---|---|---|---|
| 1 | | | | | | |
| 2 | | | | | | |
| 3 | | | | | | |
| 4 | | | | | | |
| 5 | | | | | | |

## Known biases and limits

- One symbol, one parameter set: no claim about generality yet.
- Sharpe uses a 0% risk-free rate; cash earns nothing in the backtest.
- Adjusted prices: historical levels differ from what was actually quoted.
- Flat during the 50-bar warm-up while the benchmark is already invested.
