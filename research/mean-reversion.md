# Mean Reversion (RSI 2)

Status: **Rejected at the development gate (2026-12-10).** Rules and criteria were
approved before any backtest or data look. On 2016–2021 it failed both gate
tests, so the 2022–2023 validation data was not spent on it. Results below.

## Idea

Buy liquid US equity ETFs after a sharp short-term drop, but only while their
long-term trend is up, and sell after a few days once the drop has bounced back.
A 2-day RSI under 10 marks a drop that is extreme relative to the last two days;
the 200-day average keeps us out of falling markets, where short-term drops tend
to keep going.

## Why it might work (who is on the other side)

- **Liquidity providers get paid.** Sharp short-term drops are often driven by
  sellers who need to sell now: margin calls, stop-loss cascades, fund outflows,
  de-risking at the end of a period. Buying from them supplies liquidity, and
  prices tend to recover once the selling pressure passes. Short-term reversal
  in stock returns is well documented (Jegadeesh 1990; Lehmann 1990).
- **ETFs instead of single stocks.** A single stock can fall for a real reason
  (bad earnings, fraud) and never come back. A broad or sector ETF falling 3–5%
  in two days is more often noise and forced selling than new information.
- **Trend filter.** Above the 200-day average, dips have historically been bought;
  below it, oversold readings tend to get more oversold. The filter is meant to
  avoid catching falling knives in bear markets.
- The RSI(2) version was popularised by Connors and Alvarez (*Short Term Trading
  Strategies That Work*, 2008). Their published results mostly enter at the
  **close** of the signal day; this test enters at the **next open** (see risks).

## Rules

| | |
|---|---|
| Universe | 14 ETFs: SPY, QQQ, IWM, DIA, XLK, XLF, XLE, XLV, XLY, XLP, XLI, XLB, XLU, XLRE |
| Data | Alpaca daily bars, split- and dividend-adjusted |
| Trend filter | Close > SMA(200) of closes (simple average of the last 200 closes, today included) |
| Oversold signal | RSI(2) < 10, Wilder's RSI (definition below) |
| **Entry** | At the close of day *t*: trend filter true **and** RSI(2) < 10 **and** not already holding that ETF **and** a free slot → buy at the **open of day t+1** |
| **Exit** | At the close of any day held: RSI(2) > 70 **or** the position has been held for 10 trading days → sell at the **next open** |
| Time stop counting | The entry day (filled at the open) is day 1. The exit check after the close of day 10 triggers a sale at the open of day 11 at the latest |
| Price stop | None |
| Sizing | 20% of equity per position, whole shares, at the fill price; at most 5 positions, one per ETF |
| Ranking | If more ETFs signal than there are free slots, take the lowest RSI(2) first; the rest are skipped (no queue) |
| Cash | Never borrow: if cash is short, the buy is reduced to what cash allows |
| Signal while holding | Ignored (no adding to a position) |
| Re-entry | Allowed from the day after an exit, if the entry rule fires again |
| Costs | Before costs: 0. After costs: 5 bps slippage per side, $0 commission. Sweep at 0/2/5/10/20 bps and break-even slippage |
| Benchmarks | Buy and hold SPY (required by CLAUDE.md); also equal-weight buy and hold of the 14 ETFs, bought once on the first day (no rebalancing), to separate "the rule" from "the universe" |

**Wilder's RSI(2), for rebuilding in a spreadsheet:**
change = close[t] − close[t−1]; gain = max(change, 0); loss = max(−change, 0).
First averages: mean of the first 2 gains and losses. Then
avg = (avg_prev × 1 + today) / 2. RSI = 100 − 100 / (1 + avg_gain / avg_loss);
100 if avg_loss = 0. This is `backend/strategies/indicators.py`, tested against
the definition.

**Free slot, precisely:** at the close of day *t*, a slot is free if fewer than 5
positions will still be held after the next open, i.e. held positions minus those
whose exit is decided at the same close. A slot freed by an exit is reused by an
entry decided at the same close; at the next open, sells execute before buys.

**Signal timing:** everything uses only data up to day *t*'s close; orders fill at
day *t+1*'s open (same engine as Trend Rider, already hand-checked).

## Data splits and warm-up

- Development: 2016–2021. The SMA(200) needs 200 bars, and Alpaca's history starts
  in January 2016, so the first possible signal is around mid-October 2016. That
  leaves about 5¼ years of development data. Results for the strategy **and** both
  benchmarks are measured from the 200th bar, the first day the strategy could
  trade; the bars before it only warm up the indicators.
- Validation: 2022–2023, run **once**, with indicators warmed up on 2021 (the method
  used for Trend Rider).
- Holdout: 2024–now, untouched until the end of the project.

## What would prove it wrong (approved 2026-12-10)

**Development gate (2016–2021).** If either fails, the strategy is written up as a
failure and the validation data is not spent on it:

1. After-cost Sharpe above buy-and-hold SPY's over the same period.
2. Break-even slippage of at least **10 bps per side**, twice the assumed cost.
   With this many trades, a strategy that dies at 6 bps is a bet on the cost
   estimate, not on the idea.

**Validation (2022–2023).** Rejected if any of these hold:

3. After-cost Sharpe below half of the development Sharpe (the CLAUDE.md
   promotion rule).
4. Max drawdown not smaller than buy-and-hold SPY's over the same period.
5. Fewer than 30 closed trades: the result is **inconclusive**, which does not
   count as a pass.

## Expected behaviour (before any test)

- Many short trades (a few days each), low exposure (often fully in cash).
- Win rate high, average loss larger than average win: the typical shape of
  mean reversion. A few bad trades can erase many small wins.
- Costs matter far more than for Trend Rider: every round trip costs 10 bps at
  our assumption, and the average trade may only make a few tenths of a percent.

## Risks and known biases

- **Next-open entry.** Part of the bounce after an oversold close often happens
  overnight. Entering at the next open gives that part away, so results may be
  weaker than published close-to-close versions. We test the rule we could trade
  without seeing the close in advance. A variant that sends market-on-close orders
  using a price from shortly before the close could be tested later as a separate
  strategy.
- **Crash risk.** At the start of a crash, prices can still be above the 200-day
  average while RSI(2) is already oversold, so the rule keeps buying into the
  first days of the fall. With no price stop, the 10-day time stop is the only
  exit besides the bounce.
- **Concentration.** All 14 ETFs are US equities and move together. Five
  positions at 20% are close to one bet on US stocks, not five independent ones.
- **Survivorship:** low for broad ETFs, which don't disappear the way failed
  companies do, but the universe was still chosen in 2026 with hindsight about
  which ETFs are liquid today.
- **Popularity.** RSI(2) has been widely published since 2008; any edge may have
  shrunk since.
- **Risk-free rate.** Sharpe uses 0% and cash earns nothing in the backtest; a
  strategy that is mostly in cash is slightly penalised against the benchmark when
  rates are high (2023).

## Plan once approved

1. Download daily bars for the 13 ETFs not yet stored (SPY already is).
2. Implement `backend/strategies/mean_reversion.py` with tests: entry and exit on
   hand-built price series, ranking when slots are full, the time stop on day 10,
   no adding while holding, no look-ahead.
3. Hand-check RSI(2) and at least 3 trades in a spreadsheet, as for Trend Rider.
4. Development backtest 2016–2021: before and after costs, cost sweep, year by
   year, both benchmarks. Apply the development gate.
5. Only if it passes: the 2022–2023 validation, once.

## Development results (2016–2021), run 2026-12-10

`uv run python -m backend.backtest.run --strategy mean_reversion`. Measured from
2016-10-17 (bar 200, the first possible signal) to 2021-12-31, for the strategy
and both benchmarks. Before costs = 0; after costs = 5 bps slippage per side.

**Independent check:** `research/checks/mean_reversion_crosscheck.py` re-implements
the rules from this note with its own RSI, SMA and portfolio loop (nothing shared
with the engine except the data loader). It reproduces all 395 trades (symbol,
dates, share counts) and the final equity to the cent.

### Verdict: fails the development gate

| Gate test | Required | Result | Pass? |
|---|---|---|---|
| After-cost Sharpe above buy and hold SPY's | > 1.03 | **0.08** | No |
| Break-even slippage | ≥ 10 bps per side | **6.1 bps** | No |

It fails even before costs: Sharpe 0.25.

| Metric | Before costs | After costs | Buy & hold SPY | Equal-weight 14 ETFs |
|---|---|---|---|---|
| Final equity | $110,165 | $101,777 | $242,216 | $226,365 |
| CAGR | 1.9% | 0.3% | 18.5% | 17.0% |
| Volatility | 8.9% | 8.9% | 18.0% | 18.4% |
| Sharpe | 0.25 | 0.08 | 1.03 | 0.95 |
| Sortino | 0.34 | 0.11 | 1.42 | 1.31 |
| Max drawdown (days under water) | −17.5% (916) | −20.0% (1,003) | −33.8% (139) | −35.2% (139) |
| Trades | 395 | 395 | 1 | 14 |
| Win rate | 66.6% | 64.8% | | |
| Avg win / avg loss | $260 / −$441 | $236 / −$421 | | |
| Avg holding | 4.9 days | 4.9 days | | |
| Exposure (any position) / avg invested | 54% / 29% | 54% / 29% | 100% | 100% |
| Costs paid | $0 | $7,765 | $50 | $50 |

| Year | Mean Reversion | SPY | Equal weight |
|---|---|---|---|
| 2016 (from Oct 17) | +1.5% | +4.9% | +5.2% |
| 2017 | +4.8% | +21.7% | +19.9% |
| 2018 | −11.1% | −5.0% | −5.7% |
| 2019 | +0.1% | +31.1% | +28.9% |
| 2020 | −1.6% | +18.4% | +15.9% |
| 2021 | +9.3% | +28.6% | +27.4% |

Cost sweep (total return): +10.2% at 0 bps, +6.7% at 2, +1.8% at 5, −5.9% at 10,
−19.6% at 20 bps per side.

![Development equity curve](img/mean-reversion-etf14-2016-2021.png)

### Why it failed (diagnostics on the development data, not new tests)

- **The edge per trade is about the size of the cost.** The average trade made
  +13.9 bps before costs (entry open to exit open). Our cost assumption takes
  10 bps per round trip, leaving almost nothing; that's why break-even sits at
  6 bps per side.
- **The next-open entry gives part of the bounce away.** From the signal close to
  the next open, prices rose +6.1 bps on average (57% of signals gapped up).
  Measured from the signal close, the move to the exit was +20.2 bps; we captured
  +13.9. About 30% of the bounce happened overnight, before we could buy. This was
  the main risk named in the note before the test.
- **The losers are the dips that don't bounce.** 363 trades exited on RSI(2) > 70:
  70% winners, +51 bps on average. The 32 that hit the 10-day time stop were all
  losers, −403 bps on average, and wiped out most of the gains. The worst trades
  are the starts of real sell-offs: XLE in Feb 2018 (−11%), XLE in Jan 2020, XLI
  going into the Feb 2020 crash.
- **Signals arrive together.** 269 qualifying signals were skipped because all 5
  slots were full: on sell-off days many ETFs become oversold at once, so the
  "5 positions" are mostly one bet on US stocks bouncing.
- **Mostly in cash in a strong bull market.** On average 1.5 positions were held,
  29% of equity invested. Its low volatility (8.9%) and smaller drawdown come
  from sitting out, not from skill. Even on a risk-adjusted basis (Sharpe), it is
  far behind simply holding the ETFs.

### What this means for the project

- Under the approved rules, Mean Reversion (next-open entry) is rejected and will
  not trade on paper. The 2022–2023 data stays unseen for this strategy family.
- The diagnostics point at the entry timing: buying near the close of the signal
  day would have captured more of the move (+20 bps per trade before costs in this
  period). That is still thin against costs, and it would be a **new** strategy
  with its own note, designed after seeing these results. It would need a way to
  trade before the close with a price known in advance (market-on-close orders
  using a signal from shortly before the close), and its own falsification
  criteria, set before testing.
- Kept in the repo, with its tests and cross-check, as a documented failure.

## Interview explanation: who is on the other side of the trade

Mean reversion is a bet that you're being paid to provide liquidity. When an
ETF falls sharply over two days, much of the selling usually comes from people
who *have* to sell, not from people who know something: funds meeting
redemptions, traders hitting stop-losses or margin calls, risk models cutting
exposure after volatility jumps. They want out now and accept a worse price to
get it. The buyer is effectively selling them immediacy, like a market maker
who buys at the bid. Once the forced selling stops, the price tends to drift back,
and that drift is the buyer's payment. The 200-day filter exists because in a
real downtrend the sellers are often right, so the bounce doesn't come.

Why it didn't pay here, in one line: **the payment for that liquidity was about
as large as the cost of trading, and buying at the next morning's open handed
roughly a third of it to whoever bought at the close.** The professionals on the
other side of a slow daily strategy (market makers, closing-auction traders)
collect the overnight part first. The idea isn't wrong, but a retail version
trading at the next open, after costs, didn't earn it in 2016–2021.

