# Trend Rider

Status: **Rejected on validation (2026-12-10).** Failed both pre-set criteria on
2022–2023. Kept, frozen, as the slow baseline for comparing other strategies; it
will not trade on paper. Development (2016–2021) and validation results below.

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

- its Sharpe ratio is below half of its 2016–2021 Sharpe (below **0.605**, given the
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

## Validation (2022–2023, SPY), run once on 2026-12-10

`uv run python -m backend.backtest.run --start 2022-01-01 --end 2023-12-31`: 501
daily bars (2022-01-03 to 2023-12-29), same rules and costs as above.

**Method, fixed and committed before the run** (commit `3fb3cd5`): the EMAs warm up
on the 252 trading days before 2022-01-03, as they would live; trading and all
results start on 2022-01-03 with $100,000. A cold start would keep the strategy
flat for its first 50 bars, through most of the Q1 2022 fall, which flatters it
for reasons unrelated to the rule.

### Verdict: fails both criteria

| Criterion | Required | Result (after costs) | Pass? |
|---|---|---|---|
| Sharpe ≥ half of the 2016–2021 Sharpe (1.21) | ≥ 0.605 | **−0.68** | No |
| Max drawdown smaller than SPY buy and hold's | < 24.75% | **26.0%** | No |

| Metric | Trend Rider, before costs | Trend Rider, after costs | Buy & hold SPY, after costs |
|---|---|---|---|
| Final equity | $85,341 | $84,733 | $102,272 |
| CAGR | −7.7% | −8.0% | +1.1% |
| Volatility | 11.3% | 11.3% | 19.5% |
| Sharpe | −0.65 | −0.68 | 0.16 |
| Sortino | −0.85 | −0.89 | 0.22 |
| Max drawdown (days under water) | −25.6% (500) | −26.0% (500) | −24.75% (488) |
| Trades | 8 | 8 (1 open) | 1 |
| Win rate (closed) | 1 of 7 | 1 of 7 | n/a |
| Exposure | 56% | 56% | 100% |
| Costs paid | $0 | $613 | $50 |

| Year | Trend Rider | Buy & hold SPY |
|---|---|---|
| 2022 | −24.4% (5 trades, all losers) | −18.9% |
| 2023 | +12.1% | +26.1% |

Cost sweep: it loses money at every slippage level, including zero (total return
−14.7% at 0 bps, −17.1% at 20 bps per side). Costs are not the problem.

![Validation equity curve](img/trend-rider-v0-spy-2022-2023-validation.png)

| # | Entry | Exit | Return |
|---|---|---|---|
| 1 | 2022-01-04 | 2022-01-24 | −9.9% |
| 2 | 2022-03-31 | 2022-04-25 | −7.6% |
| 3 | 2022-08-03 | 2022-09-09 | −1.9% |
| 4 | 2022-09-12 | 2022-09-14 | −3.6% |
| 5 | 2022-11-16 | 2022-12-29 | −4.0% |
| 6 | 2023-01-13 | 2023-03-14 | −0.9% |
| 7 | 2023-03-31 | 2023-09-26 | +6.7% |
| 8 | 2023-11-15 | open | +6.0% (marked at last close) |

### Why it failed

- **The kind of decline changed.** The development period's big fall was the 2020
  crash: fast and V-shaped, where one early exit saved most of the drop. 2022 was
  a slow bear market broken by sharp rallies. Each rally lifted EMA20 above EMA50
  just long enough to buy near the top of the bounce, and the next leg down
  forced a sale lower: five 2022 trades, five losses.
- **It started long into the January 2022 sell-off.** The 2021 uptrend left EMA20
  above EMA50, so trade 1 bought on 2022-01-04, close to the market top, and lost
  9.9% in three weeks. That is what the strategy would really have done live.
- **It also missed most of the 2023 recovery** (+12% vs +26%): the trend signal
  turned on late and was knocked out again in March and September.
- This matches the caution in the development write-up: 8 trades, with nearly all
  of the edge from a single exit in 2020, was too small a sample to trust.

### Cold start, for comparison only

With indicators starting cold on 2022-01-03 the result would have been −2.1%,
Sharpe −0.05, max drawdown −15.1%. It would still fail the Sharpe test, but it
would have *passed* the drawdown test, purely because the strategy sat out the
first 50 bars. That is why the warm-up method was fixed before the run.

### What this means for the project

- Under the promotion rules, Trend Rider v0 does not go to paper trading.
- 2022–2023 has now been seen for Trend Rider. Any variant built after this (the
  2×ATR trailing stop, other EMA lengths) would be designed with that knowledge,
  so 2022–2023 can no longer validate it honestly. A Trend Rider variant could
  only be judged on the 2024–now holdout, which is used once, at the end.
- It stays in the repo, frozen, as the slow baseline that faster strategies are
  compared against.

## Known biases and limits

- One symbol, one parameter set: no claim about generality yet.
- Sharpe uses a 0% risk-free rate; cash earns nothing in the backtest.
- Adjusted prices: historical levels differ from what was actually quoted.
- Flat during the 50-bar warm-up while the benchmark is already invested.
