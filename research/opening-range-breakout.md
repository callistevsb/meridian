# Opening Range Breakout (ORB), 5-minute bars

Status: **Rejected at the development gate (2026-12-10).** Rules and criteria were
approved before any backtest (long and short, 30-minute range, bar-close stop,
50% per symbol). On 2016–2021 it lost money even before costs, so the 2022–2023
validation data was not spent on it. Results below.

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

## Rules (approved 2026-12-10)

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

## What would prove it wrong (approved 2026-12-10)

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

## Development results (2016–2021), run 2026-12-10

`uv run python -m backend.backtest.run --strategy opening_range_breakout`. 1,511
sessions per symbol, 2016-01-04 to 2021-12-31. Before costs = 0; after costs =
5 bps slippage per side. Benchmarks are buy and hold on daily bars (overnight
returns included).

**Independent check:** `research/checks/orb_crosscheck.py` re-implements the rules
from this note, with its own long/short cash accounting (nothing shared with the
engine except the data loaders). It reproduces all 2,944 trades (symbol, times,
direction, share counts) and the final equity to the cent. This also checks the
engine's new short-selling code on real data.

### Verdict: fails the development gate

| Gate test | Required | Result | Pass? |
|---|---|---|---|
| After-cost Sharpe above buy and hold SPY's | > 1.00 | **−3.15** | No |
| Break-even slippage | ≥ 10 bps per side | **none: loses money at zero cost** | No |

| Metric | Before costs | After costs | Buy & hold SPY | 50/50 SPY + QQQ |
|---|---|---|---|---|
| Final equity | $60,713 | $14,133 | $260,416 | $319,759 |
| CAGR | −8.0% | −27.9% | +17.3% | +21.4% |
| Volatility | 10.2% | 10.2% | 17.6% | 19.3% |
| Sharpe | −0.75 | −3.15 | 1.00 | 1.10 |
| Max drawdown | −44.9% | −86.1% | −33.8% | −30.5% |
| Trades | 2,944 | 2,944 | 1 | 2 |
| Win rate | 45.1% | 38.1% | | |
| Avg holding | 52 bars (~4.3 hours) | | | |
| Exposure (share of 5-min bars in a position) | 77% | 77% | 100% | 100% |
| Costs paid | $0 | $71,107 | $50 | $50 |

| Year | ORB, after costs | SPY | 50/50 |
|---|---|---|---|
| 2016 | −21.7% | +12.7% | +10.8% |
| 2017 | −24.2% | +21.7% | +27.1% |
| 2018 | −23.2% | −5.0% | −2.5% |
| 2019 | −22.8% | +31.1% | +35.2% |
| 2020 | −46.7% | +18.4% | +34.7% |
| 2021 | −24.6% | +28.6% | +27.9% |

Cost sweep (total return): −39.3% at 0 bps, −66.2% at 2, −85.9% at 5, −96.5% at 10,
−99.4% at 20 bps per side.

![Development equity curve](img/orb-spy-qqq-2016-2021.png)

### Why it failed (diagnostics on the development data, not new tests)

- **No edge before costs.** The average trade lost 3.2 bps (median −7.2 bps)
  from entry open to exit, before any cost. Longs averaged −1.8 bps, shorts
  −4.9 bps. Close to zero, but negative, and multiplied by a lot of trades.
- **A "breakout" happens almost every day.** One of the two directions broke on
  97% of sessions (1,481 of 1,511 for SPY). For large index ETFs, leaving the first
  30 minutes' range is normal behaviour, not a rare signal of a big order.
- **Stops are where the money goes.** 930 trades were stopped out (price went back
  through the other side of the range): all losers, −61 bps on average. The 2,014
  held to the close won 66% of the time, +24 bps on average, which wasn't enough
  to pay for the stops. A bar-close stop on the far side of a 30-minute range is
  a wide stop, so each stop-out is expensive.
- **Costs then multiply the problem.** Each round trip costs 10 bps at our
  assumption, about three times the size of the gross loss per trade. With about
  490 trades a year at 50% of equity, costs alone took about a quarter of equity
  a year (490 × 10 bps × 50% ≈ 25%).
- **2020 was the worst year.** During the March 2020 crash, intraday swings were
  violent: breakouts reversed straight through the other side of the range. The
  before-costs curve was roughly flat for four years, then lost about a third in
  a few weeks.

### What this means for the project

- Under the approved rules, ORB on SPY and QQQ is rejected and will not trade on
  paper. 2022–2023 stays unseen for this strategy family.
- The diagnostics don't suggest a small fix. Every variant that comes to mind
  (different range length, tighter stops, long only, volume filters) would be
  chosen after seeing these results, on the same data. That is the path to an
  overfit backtest, so no variant is proposed here.
- The published ORB results that look good mostly trade **"stocks in play"**:
  single stocks with news and unusual volume that day, where a big order really
  is moving the price. SPY and QQQ are the opposite: the most liquid instruments
  in the world, with arbitrageurs and market makers absorbing imbalances quickly.
  That is a different hypothesis and would need its own note, data and universe.
- Kept in the repo, with its tests and cross-check, as a documented failure.

## Interview explanation: who is on the other side of the trade

ORB bets that a large, slow order is behind the morning's move. Institutions
can't buy or sell a big position at once, so they spread it over the day, and
the first 30 minutes can reveal which way that pressure points. The ORB trader
rides along. The other side is everyone absorbing that flow: market makers,
arbitrageurs keeping SPY in line with its 500 stocks and with futures, and
traders who fade moves they think went too far.

Why it lost here, in one line: **in SPY and QQQ the people absorbing the flow
won.** These are among the deepest markets in the world; an order imbalance gets
absorbed within minutes, so a break of the morning range was usually just noise
(it happened 97% of days) and reversed often enough to trigger an expensive stop.
Before costs that roughly broke even, losing slightly; at 10 bps a round trip and
almost 500 trades a year, costs turned "no edge" into −86%. The idea may hold where
liquidity is thinner and news is specific to one stock, but not in index ETFs.

