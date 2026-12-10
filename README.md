# Meridian

A personal trading terminal and strategy lab. Python backend for data, strategies and a
backtester; React terminal UI later. Trades **only** on an Alpaca paper (simulated) account.

Status: Phase 2 — strategy lab (Phase 1 gate passed: backtest reproduced by hand,
see [research/trend-rider.md](research/trend-rider.md)). See [CLAUDE.md](CLAUDE.md) for the full spec and decisions log.

## Setup

```bash
uv sync
cp .env.example .env   # then add your Alpaca *paper* keys
uv run pytest
```

Run a backtest (before and after costs, cost sweep, year by year):

```bash
uv run python -m backend.scripts.download_bars
uv run python -m backend.backtest.run --symbols SPY --start 2016-01-01 --end 2021-12-31
```

Keys live in `.env`, which is git-ignored. No code path connects to a live account.
