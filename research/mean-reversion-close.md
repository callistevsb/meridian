# Mean Reversion, close entry (RSI 2)

Status: **Proposed, waiting for approval. Nothing has been run.**

> **Designed after seeing results.** This is a variant of
> [Mean Reversion (next-open entry)](mean-reversion.md), which was rejected at the
> development gate on 2016–2021. Its diagnostics showed that about 30% of the
> bounce happened overnight, before a next-open order could buy. This note was
> written **after** those results, and its one change (trade near the close
> instead of the next open) was chosen **because** of them. A pass on 2016–2021
> is therefore weak evidence: the development data has already shaped the design.
> The real test is the 2022–2023 validation, which no Mean Reversion version has
> seen yet.

## Idea

The same strategy as the next-open version: buy liquid US equity ETFs after a
sharp two-day drop while their long-term trend is up, and sell once they bounce.
The only change is **when** orders are placed. Signals are computed from the
price at 3:45 pm, and orders go into the **closing auction** of the same day, so
the position is held overnight from the signal day's close.

## Why it might work (who is on the other side)

The explanation is unchanged from the next-open note. The buyer supplies
liquidity to people who have to sell now (fund redemptions, stop-losses, margin
calls, risk models cutting exposure), and is paid by the drift back once the
forced selling ends.

What changes is who collects the overnight part of that payment. With a next-open
entry, traders who buy at the close (market makers, closing-auction participants,
anyone running this rule at the close) take the overnight gap first. Trading in
the closing auction puts us among them. This is also the timing used in the
published RSI(2) results (Connors and Alvarez, 2008), which enter at the close.

## Rules

Everything is identical to the approved next-open rules except the rows marked
**changed**.

| | |
|---|---|
| Universe | 14 ETFs: SPY, QQQ, IWM, DIA, XLK, XLF, XLE, XLV, XLY, XLP, XLI, XLB, XLU, XLRE |
| Data | Daily bars (official closes) for history; 5-minute bars for the 3:45 pm price. Both split- and dividend-adjusted |
| **Signal time (changed)** | 3:45 pm ET, or 15 minutes before the close on early-close days (12:45 pm) |
| **Signal price (changed)** | Last trade at or before 3:45 pm: the close of the 5-minute bar starting 3:40 pm. If that bar is missing, the latest earlier bar of the same day. No bar since the open → no signal for that ETF today |
| **Indicators (changed)** | SMA(200) and RSI(2) as before, computed on the last 199 (SMA) or previous (RSI) **official daily closes** plus today's **3:45 price** in place of today's close. Tomorrow, today's official close replaces the 3:45 price in the history |
| Trend filter | 3:45 price > SMA(200) |
| Oversold signal | RSI(2) < 10, Wilder's RSI (same definition and code as before) |
| **Entry (changed)** | At 3:45 on day *t*: trend filter true **and** RSI(2) < 10 **and** not already holding that ETF **and** a free slot → buy **in day t's closing auction** |
| **Exit (changed)** | At 3:45 on any day held: RSI(2) > 70 **or** the time stop is reached → sell **in that day's closing auction** |
| **Time stop counting (changed)** | Bought at the close of day 0. The 3:45 check on day 10 sells at day 10's close at the latest: 10 full trading days held, the same length as the next-open version (open of day 1 to open of day 11) |
| Price stop | None |
| Sizing | 20% of equity per position, whole shares, at most 5 positions, one per ETF. **Changed detail:** share count = 20% of equity ÷ the 3:45 price, because a market-on-close order needs a quantity before the closing price is known. Equity is also valued at 3:45 prices |
| Ranking | Lowest RSI(2) first when more ETFs signal than slots are free; the rest are skipped (no queue) |
| Cash | Never borrow. If the closing price is above the 3:45 price and cash runs short, the buy is reduced to what cash allows at the fill price |
| Signal while holding | Ignored (no adding to a position) |
| Re-entry | Allowed from the day after an exit |
| Costs | Before costs: 0. After costs: 5 bps slippage per side, $0 commission. Sweep at 0/2/5/10/20 bps and break-even slippage |
| Benchmarks | Buy-and-hold SPY; equal-weight buy-and-hold of the 14 ETFs; **and the next-open version** over the same dates, to measure what the timing change alone is worth |

**Free slot:** as before. A slot freed by an exit decided at 3:45 can be reused by
an entry decided at 3:45. In the closing auction the sells and buys execute
together, and the backtest settles sells before buys at the same timestamp.

## How the bot would place orders in live (paper) trading

This is the procedure the backtest is built to imitate, step by step:

1. **3:45:00 pm ET:** the scheduler wakes up. It checks Alpaca's market calendar
   first, so on an early-close day (close at 1:00 pm) it runs at 12:45 instead.
2. **3:45:00–3:45:30:** it fetches the latest trade for the 14 ETFs from Alpaca's
   market data (one snapshot request) and its current positions and equity from
   the paper account.
3. It computes SMA(200) and RSI(2) per ETF from the stored daily closes plus that
   latest price, applies the rules, and works out share counts at the latest
   price.
4. **By about 3:46:** each order goes through the risk manager, then to Alpaca as a
   **market-on-close order** (`time_in_force="cls"`, order type market). Such
   orders execute only in the exchange's closing auction, at the official closing
   price.
5. **Deadline:** Alpaca rejects close orders submitted after **3:50 pm ET**.
   Starting at 3:45 leaves about 4 minutes of margin for a slow API or a retry.
   If an order is rejected or the job is late, the bot logs it and does nothing
   that day; it never sends a plain market order as a fallback. The backtest
   assumes every order is accepted.
6. **After 4:00 pm:** the bot reads the fills and stores the official closes.
   Tomorrow's indicators use those closes, not the 3:45 prices.

**Why a closing-auction order and not a market order at 3:45:** the auction is
where most of an ETF's end-of-day volume trades, and its price is the official
close that daily data reports, so the backtest's fill price is a real, published
number. A market order at 3:45 would fill at whatever the quote was at that
moment and would need intraday quote data to model honestly.

**The delay, as modelled in the backtest:** the decision uses the 3:45 price and
the fill is at the 4:00 close. Whatever the price does in those 15 minutes is in
the result, good or bad. A signal can fire on a 3:45 price that would not have
fired on the close (and the other way round), and the order still executes. This
is what the live bot would experience. The 5 bps slippage per side is charged on
top of the closing price.

## How the backtest implements it

No changes to the engine's timing rule (decide at a bar's close, fill at the next
bar's open). For each ETF and trading day, the runner builds two bars:

- a **3:45 bar**, with all four prices equal to the 3:45 price; the strategy
  makes its decisions on this bar;
- a **close bar** at 4:00 pm (or the early close), with all four prices equal to
  the official daily close. Orders decided on the 3:45 bar fill at its "open",
  which is the official close. The strategy uses this bar only to add the close
  to its history.

Equity is recorded at both bars; daily results use the close bar. The indicators
get a `peek(x)` method that returns the value with *x* as today's input without
storing it, so the 3:45 price never enters the history. Tests check this
explicitly.

## Data splits and warm-up

The same as the next-open version, so the two are directly comparable:

- **Development:** 2016–2021, results measured from bar 200 (2016-10-17) for the
  strategy and all benchmarks.
- **Validation:** 2022–2023, run **once**, indicators warmed up on 2021.
- **Holdout:** 2024–now, untouched.
- **One shot:** this is the only Mean Reversion variant to be tested on
  2016–2021. Whatever the result, no further changes to these rules are tested
  on the development data.

## What would prove it wrong (proposed, to be approved before any run)

**Development gate (2016–2021).** If either fails, the variant is written up as a
failure and the 2022–2023 data stays unseen:

1. After-cost Sharpe above buy-and-hold SPY's over the same period (1.03 from
   2016-10-17).
2. Break-even slippage of at least **10 bps per side**.

**Validation (2022–2023).** Rejected if any of these hold:

3. After-cost Sharpe below half of the development Sharpe.
4. Max drawdown not smaller than buy-and-hold SPY's over the same period.
5. Fewer than 30 closed trades: **inconclusive**, which does not count as a pass.
6. **New, because the design was chosen after seeing the data:** break-even
   slippage below 10 bps per side **in 2022–2023 too**. In development the edge
   per trade was about the size of the cost, so the validation has to show the
   cost margin wasn't a feature of the period the fix was designed on.

Criteria 1–5 are exactly the next-open ones, so the two versions are judged the
same way. Criterion 6 is the price of having designed this after looking.

## Expected result (written before any run)

- From the next-open diagnostics: signal close to exit was +20.2 bps per trade
  before costs, against +13.9 bps captured. Exiting at the close instead of the
  next open changes the exit side too, so the true figure isn't known in advance,
  but a gross edge near **20 bps per round trip** would put break-even slippage
  near **10 bps per side**: right at the gate.
- **Criterion 1 will probably fail.** The next-open version held on average 29%
  of equity. A strategy that is mostly in cash needs a very high return on the
  money it does invest to match a fully invested SPY's Sharpe of 1.03 in a strong
  bull market. Recovering a few bps per trade is unlikely to close that gap.
- Writing this down now is the point: if the result is much better than this, it
  needs a hard look for a bug or look-ahead before anyone believes it.

## Risks and known biases

- **Designed after looking** (see the top of this note). The development result
  will look better than an honest first test would, by construction.
- **3:45 vs close.** On volatile days the price can move a lot in the last
  15 minutes, so some trades will be taken on a signal the close would not have
  given. This is included, not hidden.
- **Auction price vs Alpaca's daily close.** The backtest fills at the daily bar's
  close from the consolidated feed, which is normally the closing auction price
  but can differ slightly. To check before trusting the result: compare daily
  closes with the last 5-minute bar of each day.
- **Thin early data.** Some sector ETFs (XLRE launched in late 2015) traded thinly
  in 2016; a missing 3:40 bar falls back to an earlier price, as the live bot
  would see.
- **Execution risk not modelled:** a rejected or late order costs a day in live
  trading but never in the backtest.
- Unchanged from the next-open note: crash risk with no price stop, all 14 ETFs
  are one bet on US stocks, low survivorship bias but a hindsight universe, a
  widely published rule, and a 0% risk-free rate in Sharpe.

## Plan once approved

1. Download 5-minute bars for the 12 ETFs not yet stored (SPY and QQQ are), with
   the same calendar cut as before. Only 2015-12 to 2021 is needed now.
2. Add `peek()` to `SMA` and `RSI`, with tests that it never changes the stored
   state. Add an engine option to size orders from the **decision bar's** prices
   (equity and price at 3:45) instead of the fill price. Today the engine sizes at
   the fill price, which is harmless for a next-open order but would let the
   backtest know the closing price before choosing a quantity. Off by default, so
   every earlier result is unchanged; tests for both modes.
3. Implement `MeanReversionClose` reusing the next-open logic, plus the runner's
   two-bars-per-day timeline. Tests on hand-built series: a 3:45 signal fills at
   that day's close, a signal on the close but not at 3:45 does nothing, the time
   stop sells at day 10's close, the 3:45 price never enters tomorrow's history.
4. Extend the independent cross-check script to this timing and require a match.
5. Development backtest 2016–2021 with all benchmarks, the cost sweep and year by
   year. Apply the gate.
6. Only if it passes: the 2022–2023 validation, once.
