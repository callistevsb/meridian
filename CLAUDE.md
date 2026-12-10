# Meridian — Project Spec for Claude Code

Dec 9, 2026

## Summary

Meridian is a personal trading terminal and strategy lab. It pulls live market data and news, runs systematic strategies, and trades them on an Alpaca **paper** account (simulated money). The prototype on the Design canvas is the visual target (screenshot: `docs/prototype.png`).

The project has three goals, in this order:

1. **Recognition.** A public GitHub repo and write-ups that show research rigor, not just a P&L number.
2. **Learning and fun.** Build real intuition for markets by testing ideas properly.
3. **Maybe money, later.** Only after months of honest paper results. No real capital in this project's scope.

This file is read by Claude Code every session. Update the Decisions log (last section) whenever a choice is made.

## Roles and working rules

I make the decisions; Claude Code writes the code and explains it. The goal is that I can defend every design choice in an interview.

**Claude Code should:**

- Propose a short plan before any change that touches more than one module, and wait for my OK.
- After building something, explain in 3–5 plain sentences what it does and why it was built that way.
- Ask me before choosing anything strategy-related: entry and exit rules, position sizing, which symbols, risk limits.
- Write tests for strategy logic and the backtester, and run them before saying something is done.
- Commit in small steps with clear messages, on a branch per feature, and every fix on its own branch too (never commit straight to `main`).

**Hard safety rules (never break these):**

- **Paper trading only.** The app connects to Alpaca's paper endpoint. No code path to a live account.
- **Keys stay in `.env`**, which is in `.gitignore`. Never print, log or commit keys. Ship a `.env.example` with empty values.
- **Every order passes the risk manager** (max position size, max daily loss, max gross exposure). A kill switch in the UI flattens all positions and stops all strategies.
- **No strategy goes live on paper** until it passes the promotion rules in *Strategy research rules*, **except as a forward test**: labelled "experimental, not validated" everywhere it appears (UI, logs, trade store, summaries, write-ups), at most 20% of equity, and its results never count as a pass or toward the 4-week paper step of the promotion path.

## Tech stack and architecture

A Python backend does the data, strategies and trading; a React frontend only displays and sends commands. The same strategy code runs in the backtester and in live paper trading, so a backtest tests exactly what will trade.

```
Terminal UI (React + Vite)
        |  REST + WebSocket
Backend (Python + FastAPI)
  Data layer --> Strategy engine --> Risk manager --> Order router
  (bars, quotes,    ^  runs strategies   (limits,        (sends paper orders,
   news; DuckDB)    |  emits signals      kill switch)     tracks fills)
                Backtester (replays history through the same strategy code)
External services
  Alpaca market data --> Data layer
  Claude API (scores headlines -1 to +1) --> Data layer
  Order router --> Alpaca paper trading
```

Every order flows left to right through the risk manager before it reaches Alpaca; news goes to Claude for scoring before strategies see it.

| Layer | Choice | Why |
| --- | --- | --- |
| Backend | Python 3.12, FastAPI, alpaca-py | Standard in quant work; Alpaca's official SDK |
| Data | pandas, numpy; DuckDB + Parquet for bars, SQLite for trades | Fast local analysis, no server to run |
| Backtester | Custom event-driven engine | Same code path as live; easy to explain in interviews |
| Frontend | React + TypeScript + Vite, Lightweight Charts, Tailwind | Matches the prototype; fast candle rendering |
| AI | Claude API for headline sentiment | Feeds the News Pulse strategy |
| Tooling | pytest, ruff, GitHub Actions | Tests and lint run on every push |

## Features

The terminal has eight modules, all on one dark, glassy screen as in the prototype. Each one reads real data from the backend; nothing is hard-coded.

| Module | What it does | Data source |
| --- | --- | --- |
| Top bar | Equity, day P&L, index chips, clock, connection status, kill switch | Alpaca account + market data |
| Ticker tape | Scrolling prices for the watchlist | Live quotes stream |
| Watchlist | Symbols with price, % change, sparkline; click to load chart; add/remove symbols | Live quotes + daily bars |
| Chart | Candles, volume, EMA overlays, strategy BUY/SELL markers, timeframes 1m–1D | Historical bars + live bar updates |
| Strategies | One card per strategy: on/off, live paper P&L, Sharpe, win rate, max drawdown, equity curve | Strategy engine + trade log |
| Positions and orders | Open positions with live P&L; order history and status | Alpaca positions and orders |
| Order ticket | Manual paper orders: side, type, quantity, est. value, risk at stop | Alpaca orders via risk manager |
| Signals and news | Signals from active strategies; headlines with an LLM sentiment score from −1 to +1 | Strategy engine + Alpaca news API |

Later, separate pages: a **Backtest lab** (pick a strategy, symbols and dates, see the equity curve, metrics and trade list) and a **Journal** (every trade with the reason it was taken).

## Strategy research rules

A strategy is a written hypothesis with fixed rules, tested honestly, and kept only if it survives data it has never seen. Aim for "ahead of naive buy-and-hold on a risk-adjusted basis", not for beating the market outright.

**Every strategy starts as a one-page note** in `research/<name>.md`: the idea, why it might work (who is on the other side of the trade), exact entry, exit, sizing and stop rules, and what result would prove it wrong.

**Backtesting discipline:**

- **No look-ahead.** Signals use only data available at that bar's close; orders fill at the next bar's open.
- **Real costs.** Include commissions (zero at Alpaca, but model it), a spread/slippage estimate per trade, and short borrow where relevant.
- **Split the data.** Develop on 2015–2021, validate on 2022–2023, and touch 2024–now only once, at the end.
- **Walk-forward tests** instead of one big optimization. Few parameters; prefer round, sensible values over tuned ones.
- **Survivorship bias:** test on a fixed universe chosen by rules at each date, or at least note the bias.
- **Benchmark** every result against buy-and-hold of SPY over the same period.

**Report these metrics for every backtest:** CAGR, annualized volatility, Sharpe and Sortino, max drawdown and its length, win rate, average win vs average loss, number of trades, turnover, exposure time, and the equity curve vs SPY.

**Promotion path:** backtest → out-of-sample check → at least 4 weeks on paper with small size → full paper allocation. A strategy moves forward only if out-of-sample Sharpe is at least half the in-sample Sharpe and max drawdown stays within the limit I set. Failed strategies are kept and written up; a well-documented failure is still a portfolio piece.

**Starting strategies** (placeholders for me to decide on):

1. **Trend Rider:** EMA 20/50 crossover on daily bars with a 2×ATR trailing stop.
2. **Mean Reversion:** buy liquid large caps when RSI(2) drops under 10 above their 200-day average; exit when RSI(2) rises over 70.
3. **News Pulse:** an LLM scores headlines; test whether strong scores predict 1–5 day returns before trading anything on it.

## Build phases

The build runs in five phases over about 16 weeks part-time; a phase starts only when the previous gate is passed. The research and the bot come before the UI, so the terminal shows real results when it is built.

1. **Phase 1 · Foundations (weeks 1–3):** repo skeleton, .env, Alpaca paper connection, daily bar download into DuckDB; first backtest of EMA crossover vs buy-and-hold on SPY, checked by hand.
    - Gate: one backtest reproduced by hand in a spreadsheet.
2. **Phase 2 · Strategy lab (weeks 4–6):** event-driven backtester with costs, metrics report and walk-forward splits; research notes and results for Trend Rider and Mean Reversion.
    - Gate: at least one strategy passes the out-of-sample rule.
3. **Phase 3 · Paper bot (weeks 7–9):** strategy engine, risk manager, order router and kill switch running on a schedule; trade log in SQLite and a daily summary of fills and P&L.
    - Gate: two weeks running with no unhandled errors.
    - Started 2026-12-10 in forward-test mode, before the Phase 2 gate was passed (see Decisions log).
4. **Phase 4 · Terminal UI (weeks 10–13):** prototype rebuilt in React on the real backend (chart, watchlist, strategies, positions, ticket); live updates over WebSocket.
    - Gate: every number on screen comes from the backend.
5. **Phase 5 · AI and polish (weeks 14–16):** news ingest + Claude sentiment, News Pulse tested as a signal before it trades; Backtest lab page, README with screenshots, first public write-up.

Weeks are estimates for a few hours a week alongside classes; the gates matter more than the dates.

**Phase 1 checklist:**

- [x] Create the project folder and save this doc as `CLAUDE.md`
- [x] Make Alpaca paper API keys and put them in `.env`
- [x] Download 10 years of daily bars for the watchlist into DuckDB
- [x] Backtest EMA 20/50 vs buy-and-hold on SPY and check 5 trades by hand
- [x] Write `research/trend-rider.md` with the first results

**Phase 1 gate passed on 2026-12-10:** trades 1–5 of the SPY 2016–2021 backtest reproduced by hand in a spreadsheet.

## Repo layout, first prompt and decisions log

The repo is a monorepo with the Python backend and the web frontend side by side.

```
meridian/
  CLAUDE.md            this spec
  .env.example         ALPACA_KEY_ID=, ALPACA_SECRET_KEY=, ANTHROPIC_API_KEY=
  backend/
    api/               FastAPI routes + WebSocket
    data/              Alpaca clients, bar cache, news ingest
    engine/            strategy runner, risk manager, order router
    strategies/        one file per strategy
    backtest/          event-driven backtester + metrics
    tests/
  frontend/            React + Vite terminal UI
  research/            one note per strategy + results write-ups
  notebooks/           exploratory analysis
  docs/                prototype screenshot and other references
```

**First prompt to paste into Claude Code:**

> Read CLAUDE.md. We're starting Phase 1. Propose a plan for the repo skeleton, the Alpaca paper connection and a simple backtester, then wait for my OK before writing code. Explain each part as you build it.

**Portfolio angle:** keep the repo public from week 1 (keys never in it), write a README with a screenshot and a short demo GIF, and publish one research note per strategy, including the ones that failed. On a CV: "Built a systematic trading terminal and backtesting engine in Python/React; researched and paper-traded 3 strategies with walk-forward validation."

**Decisions log** (add a line each time a choice is made):

| Date | Decision | Why |
| --- | --- | --- |
| 2026-12-09 | Paper trading only via Alpaca | Zero financial risk while learning |
| 2026-12-09 | Visual target = Meridian Design prototype | Agreed look: dark, glassy, data-dense |
| 2026-12-09 | Development period is 2016–2021 (validate 2022–2023, hold out 2024–now) | Alpaca daily history starts around 2016; one data source beats mixing vendors |
| 2026-12-09 | Python 3.12 managed with uv, lockfile committed | Reproducible environment for anyone cloning the public repo |
| 2026-12-09 | Phase 1 Trend Rider = pure EMA 20/50 crossover, long or flat, no ATR stop | Easier to verify 5 trades by hand; the 2×ATR stop is added in Phase 2 |
| 2026-12-09 | Phase 1 sizing: $100k start, 100% of equity when long, whole shares | Simple and matches the paper account size |
| 2026-12-09 | Costs: $0 commission (configurable), 5 bps slippage per side | Conservative vs SPY's real ~1 bp spread |
| 2026-12-09 | Download watchlist NVDA, AAPL, MSFT, TSLA, AMZN, META, ASML, SPY; Phase 1 backtest on SPY only | Prototype watchlist; the 7 stocks are hindsight winners (survivorship bias) |
| 2026-12-09 | Date range for bars: 2016-01-01 to today | Limit of Alpaca's history |
| 2026-12-09 | Trend Rider rule is state-based: long while EMA20 > EMA50 (buys at end of warm-up if already above) | Same as crossover after the first bar; simpler and stateless |
| 2026-12-09 | Trend Rider fails if 2022–2023 Sharpe < half of 2016–2021 Sharpe, or its max drawdown is not smaller than SPY buy-and-hold's | A trend filter that doesn't reduce drawdown isn't worth having |
| 2026-12-10 | Phase 1 gate passed | Trades 1–5 matched by hand in a spreadsheet |
| 2026-12-10 | Every fix goes on its own branch, like features | Keeps `main` history reviewable |
| 2026-12-10 | Phase 2 prioritises faster strategies: Mean Reversion first, then an intraday strategy on 5-min bars; Trend Rider v0 frozen as the slow baseline | Learn faster-trading strategies; v0 keeps a fixed reference |
| 2026-12-10 | Report every backtest before costs and after costs, plus a cost sweep (0/2/5/10/20 bps per side) with the break-even cost | Faster strategies live or die on costs |
| 2026-12-10 | Engine v1: portfolio (multi-symbol, shared cash), incremental `on_bar` strategies, any timeframe | Mean Reversion needs several positions; 5-min data needs linear-time runs |
| 2026-12-10 | Trend Rider v0 validated as-is on 2022–2023; 2×ATR stop tested later as a separate variant | Falsification criteria were set against v0 |
| 2026-12-10 | Stability shown as year-by-year results for 2016–2021; walk-forward optimization only if parameters get tuned | Parameters are fixed round values, nothing is fitted |
| 2026-12-10 | Mean Reversion universe: SPY, QQQ, IWM, DIA, XLK, XLF, XLE, XLV, XLY, XLP, XLI, XLB, XLU, XLRE | Broad ETFs avoid most survivorship bias; XLC omitted (starts 2018) |
| 2026-12-10 | Mean Reversion rules: buy next open when close > SMA200 and RSI(2) < 10 (Wilder); sell next open when RSI(2) > 70 or after 10 trading days; no price stop | Spec rules plus a time cap on holding |
| 2026-12-10 | Mean Reversion sizing: up to 5 positions × 20% of equity, one per symbol, lowest RSI(2) first | Diversified, simple, reproducible |
| 2026-12-10 | Costs: before = 0, after = 5 bps per side, for daily and intraday | One consistent assumption, stress-tested by the sweep |
| 2026-12-10 | Intraday: SPY and QQQ, regular session only, flat by the close; first idea = opening range breakout on 5-min bars | Simple, explainable, published research to compare against |
| 2026-12-10 | Dashboard v0 built after engine v1 and before Mean Reversion: prototype look, live Alpaca prices in watchlist and ticker tape, candlestick chart with EMA 20/50, paper equity and positions; strategy cards, signals and news stay placeholders | See real data on screen early; brings part of Phase 4 forward |
| 2026-12-10 | Dashboard watchlist adds BTC/USD and ETH/USD on Alpaca's live crypto stream | See prices moving outside US market hours |
| 2026-12-10 | Crypto display price = latest of last trade or bid/ask midpoint | Alpaca's crypto trades are seconds-to-minutes apart; midpoint keeps the price live |
| 2026-12-10 | Stock change % is measured against the latest regular close before the last trade | After-hours and pre-market moves vs the last close, as brokers show them |
| 2026-12-10 | Dashboard v0 API is read-only (GET + one price WebSocket), enforced by a test | No order path exists until the risk manager (Phase 3) |
| 2026-12-10 | Validation runs warm indicators up on the year before the period; trading and results start at the period start | Live, indicators have history; a cold start sits out the first bars and biases results |
| 2026-12-10 | Trend Rider v0 rejected: 2022–2023 Sharpe −0.68 (needed ≥ 0.605), max drawdown 26.0% vs SPY 24.75% | Failed both pre-set criteria; kept frozen as the slow baseline, never promoted to paper |
| 2026-12-10 | Trend Rider variants can only be validated on the 2024–now holdout | 2022–2023 has been seen for Trend Rider |
| 2026-12-10 | Mean Reversion rules and falsification criteria approved as written in research/mean-reversion.md | Fixed before any backtest or data look |
| 2026-12-10 | Mean Reversion development results measured from the 200th bar (first possible trade), for strategy and benchmarks | Same principle as warm-up: don't credit the benchmark with months the strategy couldn't trade |
| 2026-12-10 | Mean Reversion (next-open entry) rejected at the development gate: Sharpe 0.08 vs SPY 1.03, break-even 6.1 bps (needed ≥ 10) | Failed both gate tests; 2022–2023 not spent on it; kept as a documented failure |
| 2026-12-10 | 5-minute bars: SIP, adjusted, regular session cut at each day's real close from Alpaca's calendar | Early-close days otherwise include after-hours trades |
| 2026-12-10 | Opening range breakout rules approved as proposed in research/opening-range-breakout.md: 30-min range, long and short, bar-close stop, one trade per symbol per day, 50% per symbol, flat by the close | Fixed before any backtest |
| 2026-12-10 | ORB falsification: dev gate (Sharpe > SPY, break-even ≥ 10 bps); validation (Sharpe ≥ half dev, drawdown < SPY, ≥ 100 trades) | Same structure as Mean Reversion |
| 2026-12-10 | Engine supports short positions (intraday only for now) | Needed for long-and-short ORB |
| 2026-12-10 | Opening range breakout (SPY, QQQ) rejected at the development gate: Sharpe −3.15 after costs, loses money even at zero cost (−39%) | Failed both gate tests; 2022–2023 not spent; no variants proposed, to avoid fitting to seen data |
| 2026-12-10 | Next strategy: Mean Reversion with close entry, labelled in its note as designed after seeing the next-open results; the backtest models the live order timing (3:45 pm signal, market-on-close order) | Diagnostics showed ~30% of the bounce happened overnight; the 2022–2023 data is still unseen for Mean Reversion |
| 2026-12-10 | Mean Reversion close-entry: rules approved, share counts sized at the 3:45 pm price; extra validation criterion kept (break-even ≥ 10 bps in 2022–2023 too) | A market-on-close order needs a quantity before the close is known; extra hurdle because the design came after seeing the data |
| 2026-12-10 | Mean Reversion close-entry criterion 1 = in-market Sharpe (days holding a position) above SPY's full-period Sharpe | With 0% risk-free rate, position size doesn't change Sharpe but days out of the market cut it by ~√(time in market); the old test penalised an on/off strategy for idle days |
| 2026-12-10 | Mean Reversion close-entry rejected at the development gate: in-market Sharpe 0.04 (needed > 1.03), break-even 3.5 bps (needed ≥ 10) | Failed both gate tests; timing gained +3.3 bps per shared trade (within noise); no more Mean Reversion variants on 2016–2021; 2022–2023 still unseen |
| 2026-12-10 | Phase 3 started in forward-test mode before the Phase 2 gate is passed | Build and debug the live machinery on paper while research continues; the Phase 2 gate stays open |
| 2026-12-10 | Forward-test exception to the promotion rule: labelled "experimental, not validated" everywhere, ≤ 20% of equity, never counts as a pass or toward the 4-week paper step | Paper money; keeps live results separate from validated evidence |
| 2026-12-10 | First forward test: close-entry Mean Reversion, sleeve fixed at 20% of account equity on the start day, own ledger; positions 20% of the sleeve (≈ 4% of the account), at most 5 | Small, measurable on its own equity curve |
| 2026-12-10 | Risk limits for every order (bot and manual): one position ≤ 25% of equity, gross exposure ≤ 100% (no margin), long only, symbols on an allowlist (watchlist + 14 ETFs) | Simple hard limits that are easy to verify |
| 2026-12-10 | Daily loss limit: account equity 3% below the previous close blocks new opening orders for the rest of the day; closing orders allowed, nothing auto-sold | Stops adding risk on a bad day without forcing sales at the worst moment |
| 2026-12-10 | Kill switch cancels all open orders, closes all positions (manual included), disables the strategy until re-armed by hand | One button that always leaves the account flat and quiet |
| 2026-12-10 | Manual ticket refuses symbols the strategy currently holds | Alpaca nets positions per symbol; keeps the bot's ledger correct |
| 2026-12-10 | Bot runs on my Mac as a separate process, kept awake with caffeinate; a missed run is logged, not made up; 3 dry-run sessions before sending orders | Cheapest start; dry run checks live decisions before any order |
| 2026-12-10 | Dashboard shows the bot's next run in Madrid time, and every trade as chart markers (bot and manual styled differently) plus a trade list under the strategy card | I check the bot from Madrid; see what was traded where |
| 2026-12-10 | Next research idea: trend following across asset classes (stocks, bonds, gold, commodities, real estate ETFs); note written, rules await approval | New hypothesis with published support; diversification is its main source of edge |
| 2026-12-10 | Trend following rules approved: 8 ETFs (SPY, EFA, EEM, IEF, TLT, GLD, DBC, VNQ), 12-month return > 0 at month-end close, fill next open, 1/8 equal weight each, long or flat, cash at 0% | Literature-standard values, nothing tuned |
| 2026-12-10 | Trend following gate vs equal-weight buy-and-hold of the same ETFs (monthly rebalanced): Sharpe ≥ benchmark, max drawdown ≤ 2/3 of benchmark, break-even ≥ 10 bps; validation: Sharpe ≥ half dev, drawdown < SPY and benchmark, ≥ 20 trades | SPY's 2016–2021 Sharpe would test the decade, not the filter; SPY still reported |
| 2026-12-10 | Trend following (8 ETFs) rejected at the development gate: Sharpe 0.55 vs equal-weight 0.99, max drawdown 15.1% vs ≤ 13.8% needed; break-even > 200 bps | Failed criteria 1 and 2 (2020 whipsaw, 35% average cash); 2022–2023 not spent; no variants on seen data |
| 2026-12-10 | Engine: a Decision can ask to rebalance an unchanged target (long only) | Monthly reset to 1/8 for trend following and its benchmarks |
| 2026-12-10 | Manual `try` runs are stored as trials: excluded from the dry-run count, daily summary, after-close check, last run and Signals panel; the 10 Dec test run was tagged, not deleted | The 10 Dec summary listed the test run's orders next to the real dry run's |
| 2026-12-10 | Dashboard servers are started by me in Terminal, not from a Claude session | The app stops servers a Claude session started when that session ends |
| 2026-12-10 | Dashboard shows a "Backend offline" banner after 2 missed /api/health checks (5 s apart): time it went down, how old the numbers are, page dimmed; reloads when back | Stale numbers looked live when the API stopped |
