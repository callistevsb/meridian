# Meridian

A personal trading terminal and strategy lab. Python backend for data, strategies and a
backtester; React terminal UI later. Trades **only** on an Alpaca paper (simulated) account.

Status: Phase 1 — foundations. See [CLAUDE.md](CLAUDE.md) for the full spec and decisions log.

## Setup

```bash
uv sync
cp .env.example .env   # then add your Alpaca *paper* keys
uv run pytest
```

Keys live in `.env`, which is git-ignored. No code path connects to a live account.
