# Opening Range Breakout (ORB), 5-minute bars

Status: **Draft rules, awaiting approval.** No backtest has been run. The 5-minute
data has been downloaded and checked for coverage only (sessions, missing bars,
early closes); no returns, ranges or breakouts have been computed.

## Idea

The first 30 minutes of the US session set an opening range: its high and low.
If price later breaks out of that range, bet that the move continues in the same
direction for the rest of the day: buy a break above the high, sell short a break
below the low. Close everything by the end of the day, so nothing is held
overnight.

## Why it might work (who is on the other side)

- **Big orders take all day.** Pension funds, mutual funds and other
  institutions trade sizes far larger than the market can absorb at once, so they
  split them up and execute through the day (VWAP and similar algorithms). When a
  large buyer starts in the morning, the buying pressure keeps coming in the
  afternoon. A clean break of the opening range can be the visible sign of that
  pressure.
- **News gets absorbed slowly.** Overnight news, macro data at 08:30 and the
  opening auction create an imbalance. Not everyone reacts at 09:30; late movers
  push price further in the same direction.
- **Who is on the other side:** traders who fade the move (mean-reversion players,
  market makers keeping inventory flat) and participants who don't care about the
  intraday path: long-term investors filling at "whatever the price is today".
  The ORB trader is betting that the imbalance outlasts the people absorbing it.
- **Published evidence.** Gao, Han, Li and Zhou (*Market Intraday Momentum*,
  Journal of Financial Economics, 2018) find that SPY's first half-hour return
  predicts its last half-hour return. Opening range breakout is an old trader rule
  (Toby Crabel, 1990), and Zarattini, Barbon and Aziz (2023–2024 working papers)
  report profitable 5-minute ORB results on QQQ and on "stocks in play". Their
  rules and cost assumptions differ from ours.

## Rules (proposed: the starred choices need your decision)

| | |
|---|---|
| Symbols | SPY and QQQ, each traded on its own (decided 2026-12-10) |
| Data | Alpaca SIP 5-minute bars, split- and dividend-adjusted, regular session only, cut at each day's real close from Alpaca's calendar |
| ★ Opening range | High and low of the first **30 minutes**: the six bars 09:30–09:55 |
| ★ Direction | **Long and short.** Long when a 5-minute bar *closes* above the range high; short when one closes below the range low |
| Entry | At the **open of the next 5-minute bar** after the breakout bar's close |
| Entry window | Breakout bars closing from 10:00 to 15:00. No new entries in the last hour (half days: until 12:00) |
| Trades per day | At most **one per symbol per day**: the first breakout. No re-entry after a stop, no reversal |
| ★ Stop | Exit if a 5-minute bar **closes** back beyond the opposite side of the range (longs: close below the range low; shorts: close above the range high), at the next bar's open |
| Day-end exit | Anything still open is closed at the session's last bar close (15:55 bar, or 12:55 on early-close days) |
| Take profit | None |
| ★ Sizing | **50% of equity per symbol** (both at once = 100%, no leverage), whole shares, at the fill price |
| Costs | Before costs: 0. After costs: 5 bps slippage per side, $0 commission (decided 2026-12-10). Sweep 0/2/5/10/20 bps and break-even. No borrow fee: shorts never stay open overnight |
| Benchmarks | Buy and hold SPY (required by CLAUDE.md), and a 50/50 SPY/QQQ buy and hold, bought once |

**Timing, precisely:** decisions use only bars that have closed; fills happen at
the next bar's open. The range is known at 10:00, after the 09:55 bar closes. A
breakout on the 10:00 bar's close (10:05) fills at the 10:05 bar's open.

**Why a bar-close stop instead of a resting stop order:** it is what the bot can
do with the data it has (it acts when a bar closes), and it needs no assumption
about where inside a bar a stop would have filled. It is worse than a real stop
order in a fast move, so it is the conservative choice. A resting-stop variant
would need intrabar fill rules and would be a separate test.

## Data splits

- Development: 2016-01-04 to 2021-12-31 (~1,510 sessions per symbol). No warm-up
  is needed: the range resets every day, so results start on the first session.
- Validation: 2022–2023, run once.
- Holdout: 2024–now, untouched until the end.

## What would prove it wrong (proposal: your call)

Same structure as Mean Reversion, so strategies are judged alike.

**Development gate (2016–2021).** If either fails, it is written up as a failure
and the validation data is not spent:

1. After-cost Sharpe above buy and hold SPY's over the same period.
2. Break-even slippage of at least **10 bps per side**, twice the assumed cost.

**Validation (2022–2023).** Rejected if any hold:

3. After-cost Sharpe below half of the development Sharpe.
4. Max drawdown not smaller than buy and hold SPY's over the same period.
5. Fewer than 100 closed trades: inconclusive, which does not count as a pass.

## Expected behaviour (before any test)

- Up to two trades a day, so roughly 400–500 per year across both symbols, each
  lasting minutes to hours. Costs will matter even more than for Mean Reversion.
- Many small losses on choppy days (break out, fall back, stopped), with fewer,
  larger wins on trend days. Win rate below 50% would not be a surprise.
- Never holds overnight, so it misses overnight returns. A large part of the
  stock market's long-run return has historically come overnight, so in a bull
  market it may trail buy and hold even if the intraday idea works.
- If long and short are both traded, results should depend less on the market
  going up.

## Risks and known biases

- **SPY and QQQ move together** (correlation is very high), so "two symbols" is
  close to one bet with double size on days both break the same way.
- **Costs are the main risk.** 5 bps per side is conservative for SPY and QQQ's
  spreads, but a bar-close stop in a fast move can slip more than that.
- **Popularity.** ORB is one of the most widely known day-trading rules; any edge
  may have been traded away.
- **Regime dependence.** Breakouts need trending days; 2017 had very low
  volatility, 2020 very high. The year-by-year table will show this.
- **Data:** a handful of 5-minute bars are missing (9 for SPY, 17 for QQQ out of
  ~214,000 each since 2016). A missing bar just delays a decision by one bar.
- **Paper vs real fills:** in Phase 3, Alpaca paper fills will be compared with
  backtest fills to check the cost assumption.

## Engine work needed once approved

- **Short positions** if long and short is approved: negative targets, short
  sale proceeds and buy-to-cover in the cash accounting, short P&L in the trade
  list, and tests. The engine is long-only today.
- Strategy `backend/strategies/opening_range_breakout.py` with tests on
  hand-built days: range, entry on bar close, next-open fill, one trade per day,
  stop, day-end flatten, early-close days, entry window.
- Runner support for 5-minute bars from `bars_5m`.
- Hand-check: 3–5 trades in a spreadsheet, plus an independent re-implementation
  like the Mean Reversion cross-check.

## Choices for you

1. **Direction:** long and short (recommended: the hypothesis is symmetric, and
   long-only in 2016–2021 mostly measures the bull market), or long only (no
   engine change needed).
2. **Opening range length:** 30 minutes (recommended: a round value matching the
   intraday-momentum paper), or 5 or 15 minutes.
3. **Stop:** bar-close beyond the opposite side of the range (recommended), or no
   stop (hold to the close, as in the intraday-momentum paper).
4. **Sizing:** 50% of equity per symbol, no leverage (recommended).
5. **Falsification criteria** as above.
