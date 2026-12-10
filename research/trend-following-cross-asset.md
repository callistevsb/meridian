# Trend following across asset classes

Status: **Rules and criteria approved 2026-12-10, before any data download or run.** Equal weight, idle money in cash at 0%, gate against the equal-weight benchmark.

This is a new idea, not a variant of an earlier one. It shares the word "trend"
with Trend Rider v0 (rejected), but the hypothesis is different: Trend Rider
timed **one** market (SPY) with a fast crossover. This strategy holds **several
asset classes** and steps aside from each one separately when its own trend turns
down. The published evidence says most of the benefit comes from that
diversification, not from timing any single market well.

## Idea

Each month, look at a handful of ETFs covering stocks, bonds, gold, commodities
and real estate. Hold the ones whose price is higher than a year ago; leave the
others' share in cash. Asset classes rarely all trend down at once, so the
portfolio should spend most of the time invested in *something* that is going up.
In long bear markets (2000–02, 2008, and 2022 for bonds) it should step aside
from the falling assets.

## Why it might work (who is on the other side)

- **Slow-moving capital.** Many investors react to news gradually: pension funds
  rebalance quarterly, committees meet monthly, and analysts revise forecasts a
  little at a time. Prices therefore keep drifting in the direction of new
  information for months. Momentum traders buy from the late adjusters.
- **Hedgers paying for insurance.** In commodities and bonds, producers and
  institutions hedge price risk whatever the price trend. A trend follower takes
  the other side and is paid a premium for carrying that risk.
- **Behaviour at the extremes.** Herding and the disposition effect (selling
  winners too early, holding losers too long) make trends last longer than
  fundamentals alone would.
- **Evidence:** time-series momentum across 58 futures markets (Moskowitz, Ooi
  and Pedersen, *Journal of Financial Economics* 2012); over a century of trend
  following (Hurst, Ooi and Pedersen, 2017); the 10-month moving-average version
  on asset-class ETFs (Faber, *A Quantitative Approach to Tactical Asset
  Allocation*, 2007).
- **What it costs:** it lags at turning points. It sells after the fall has
  started and buys back after the rebound has begun, and it loses in choppy
  sideways markets. The payoff is avoiding long, deep declines, not beating a
  bull market.

## Rules (approved 2026-12-10)

| | |
|---|---|
| Universe | 8 ETFs: **SPY** (US stocks), **EFA** (developed ex-US stocks), **EEM** (emerging stocks), **IEF** (7–10y Treasuries), **TLT** (20y+ Treasuries), **GLD** (gold), **DBC** (broad commodities), **VNQ** (US real estate). All exist since well before 2016 and are tradable at Alpaca |
| Data | Alpaca daily bars, split- and dividend-adjusted (total return), 2016 onward |
| Signal | **12-month return**: close today ÷ close 252 trading days ago − 1. In trend if > 0 |
| Decision time | The **last trading day of each month**, at the close |
| Orders | Fill at the **next open** (first trading day of the next month), same engine as before |
| Position | Long or flat, never short (matches the risk manager's long-only rule) |
| Sizing | **Equal weight**: each ETF in trend gets 1/8 of equity; an ETF out of trend leaves its 1/8 in cash. At each monthly decision, every holding is reset to 1/8 (rebalanced) |
| Cash | Earns 0% in the backtest (see risks) |
| Costs | Before costs 0; after costs 5 bps per side; sweep 0/2/5/10/20 bps and break-even |
| Benchmarks | Buy-and-hold SPY (required by CLAUDE.md); **equal-weight buy-and-hold of the same 8 ETFs, rebalanced monthly** (the same portfolio without the trend filter: it isolates what the filter adds); 60/40 SPY/IEF rebalanced monthly (the classic diversified portfolio) |

**Two parameters, both the literature's standard values, not tuned:** a 12-month
lookback and monthly rebalancing. Nothing is fitted to our data.

**Two choices for you, with my recommendation:**

1. **Equal weight (recommended)** or **inverse volatility** (each ETF sized so it
   contributes similar risk, e.g. 1 / 63-day volatility). Inverse volatility is
   closer to how professional trend funds size positions, but it adds a
   parameter and makes trades harder to check by hand. Equal weight first; inverse
   volatility could be a later, separately validated variant.
2. **Idle money in cash at 0% (recommended)** or **in SHY** (short-term
   Treasuries). SHY is more realistic when rates are high (2022–23) but makes
   "out of the market" a bond position. Cash keeps it consistent with every
   earlier test; the bias is noted below.

## Data splits and warm-up

- **Development: 2016–2021.** The 12-month signal needs 252 bars, and the data
  starts in January 2016, so the first decision is at the end of December 2016,
  with the first trades on the first trading day of January 2017. Results for the
  strategy and all benchmarks are measured from that first possible decision
  (the rule used for Mean Reversion). That gives **5 years**, about 60 monthly
  decisions.
- **Validation: 2022–2023**, run **once**, with signals warmed up on 2021. This
  data hasn't been used for any multi-asset strategy. 2022 is the textbook test:
  stocks **and** bonds fell together. We already know that from the news, not from our
  data. The rules come from the published literature and are fixed before any
  backtest, so that knowledge can't shape them.
- **Holdout: 2024–now**, untouched.
- **Low statistical power.** About 60 decisions and a few dozen round trips in
  development can't prove a strategy works. The gate is written to catch a clear
  failure, not to certify success. That is one more reason the validation year
  matters.

## What would prove it wrong (approved 2026-12-10, locked)

The point of trend following is **a smaller drawdown for a similar risk-adjusted
return**, so the gate tests exactly that, against the same ETFs held without the
filter.

**Development gate (2016–2021).** If any fails, the strategy is written up as a
failure and the validation data is not spent:

1. After-cost Sharpe **at least equal** to the equal-weight buy-and-hold of the
   same 8 ETFs over the same period.
2. Max drawdown **no more than two-thirds** of the equal-weight buy-and-hold's
   (e.g. −14% or better if the benchmark's is −21%).
3. Break-even slippage of at least **10 bps per side** (should be easy at this
   low turnover; if it isn't, something is wrong).

**Validation (2022–2023).** Rejected if any of these hold:

4. After-cost Sharpe below half of the development Sharpe (CLAUDE.md rule).
5. Max drawdown not smaller than **both** buy-and-hold SPY's and the equal-weight
   benchmark's over the same period.
6. Fewer than 20 closed trades: **inconclusive**, which doesn't count as a pass.

**Why the gate isn't "Sharpe above SPY's" this time:** in 2016–2021 SPY had a
Sharpe of about 1.0, one of the best runs in its history. Any diversified
portfolio holding bonds, gold and commodities would fail that test, with or
without a trend filter, so the test would measure "did US stocks have a great
five years", not "does the filter add value". SPY is still reported next to every
result, as CLAUDE.md requires. If you'd rather keep SPY's Sharpe as criterion 1,
say so before the run.

## Expected result (written before any data look)

- 2016–2021 was mostly a rising market for stocks, with one very fast crash
  (Feb–Mar 2020). A monthly 12-month signal is too slow for a crash that takes
  five weeks: SPY's 12-month return was still positive at the end of February
  2020. So I expect **little drawdown protection in 2020** and a small lag in the
  rebounds.
- I expect a Sharpe close to the equal-weight benchmark's, and a drawdown
  somewhat smaller but **probably not two-thirds of it**. **Criterion 2 is the
  likeliest failure** in development; criteria 1 and 3 should pass.
- If it reaches validation, 2022 should favour it (it would have left bonds and
  stocks during the year). That's why the validation result matters more than
  usual here.

## Risks and known biases

- **Fast crashes.** A monthly 12-month rule can't react to a crash measured in
  weeks. This is a known limit, not something to fix after seeing 2020.
- **Few independent bets.** Eight ETFs, but stocks (SPY, EFA, EEM, VNQ) move
  together. Effectively about four asset classes.
- **Cash at 0%.** In 2023 cash earned about 5%. A strategy that holds cash is
  penalised against benchmarks that don't. This works against the strategy in
  validation.
- **Universe chosen in 2026.** The 8 ETFs are the standard asset-class proxies,
  not picked for performance, but they're still chosen with hindsight about which
  funds survived and stayed liquid.
- **Month-end crowding.** Many funds rebalance at the turn of the month. Filling
  at the first open of the month may cost more than 5 bps on some days; the cost
  sweep covers this.
- **DBC's structure.** Commodity ETFs hold futures and lose or gain from rolling
  them. That cost is already in DBC's price, so the backtest includes it.

## Plan once approved

1. Download daily bars for the 7 ETFs not stored yet (SPY is).
2. Implement `backend/strategies/trend_following.py`. Tests on hand-built series
   (signal on the month's last day, fill at the next open, rebalance to 1/8,
   flat when the 12-month return ≤ 0, no look-ahead), plus the monthly-rebalanced
   benchmarks.
3. Independent cross-check script, as for the earlier strategies.
4. Development backtest with all benchmarks, the cost sweep and year by year.
   Apply the gate.
5. Only if it passes: the 2022–2023 validation, once.
