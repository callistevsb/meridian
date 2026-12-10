# Running the paper bot

The bot trades **close-entry Mean Reversion** on the Alpaca **paper** account as a
**forward test: experimental, not validated.** The strategy failed its development
gate (`research/mean-reversion-close.md`); these live results never count as a pass.

## When it runs

Once per US trading day, **15 minutes before the close**:

| Day | New York | Madrid |
|---|---|---|
| Normal day | 15:45 | **21:45** |
| Early close (e.g. 24 Dec, day after Thanksgiving) | 12:45 | **18:45** |
| The 2–3 weeks a year when only one side is on summer time (March, Oct/Nov) | 15:45 | **20:45** |

The dashboard's top bar shows the exact next run in Madrid time.

The daily summary is written 10 minutes after the close (about 22:10 Madrid) to
`data/summaries/<date>.md`, and it also appears in the dashboard's events.

## Every trading day

1. **Before the run (by about 21:30 Madrid)**, open Terminal and start the bot:

   ```bash
   cd ~/Desktop/meridian
   ```

   ```bash
   uv run python -m backend.engine.bot run
   ```

   It prints its status and the next run time, then says
   `Running. Leave this window open; press Ctrl+C to stop.`

2. **Keep the Mac awake.** While `run` is going, the bot runs `caffeinate`, so the
   Mac won't go to sleep on its own. Two things caffeinate can't prevent:
   - **closing the lid** puts a MacBook to sleep anyway, so leave it open;
   - preventing *system* sleep only works **on power**, so keep it plugged in.

3. **After the summary (about 22:10 Madrid)**, stop it, or leave it running
   overnight; it simply waits for the next day.
   - **To stop:** click in the Terminal window and press **Ctrl+C**. It prints
     `Stopped. The Mac may sleep again.` and caffeinate ends with it.

You can also leave it running for days. It writes a heartbeat every 30 seconds,
and the dashboard shows "Bot · not running" within 90 seconds if it stops.

## If you miss a day

Nothing happens: the run is logged as missed and never made up later. Orders for
the closing auction must reach Alpaca by 3:50 pm ET (21:50 Madrid), so starting
the bot after that misses the day. Positions the bot holds stay open. Its
holding-day count still advances with each official close, so a time-stop exit
happens at the next run it makes.

## Other commands

```bash
uv run python -m backend.engine.bot status
```
Shows whether the bot process is running, strategy on/off, dry-run progress, the
kill switch, and the next run in Madrid time.

```bash
uv run python -m backend.engine.bot enable
```
```bash
uv run python -m backend.engine.bot disable
```
Switch the strategy on or off. This is the same as the toggle on the strategy card.
If the strategy is off, the bot process keeps running but skips the run.

```bash
uv run python -m backend.engine.bot try
```
One immediate dry run on the latest prices. Nothing is sent, and it doesn't
count toward the dry runs. It is stored as a *trial*: left out of the daily
summary (which only notes how many test runs there were), the after-close check,
the dashboard's last run and the Signals panel. Use it to check that keys, data
and decisions work.

```bash
uv run python -m backend.engine.bot go-live
```
Switches from dry run to sending paper orders. It is **refused until 3 dry-run
sessions are done**. It fixes the sleeve at 20% of today's account equity.

## Dry run first (3 sessions)

Until `go-live`, each run computes decisions and orders and records them, but
**sends nothing**. Only a run made while the strategy is **enabled** and the bot is
**running** at 3:45 pm ET counts. After the close, the summary recomputes the
day's decisions from Alpaca's official 5-minute bars (the data the backtest used)
and reports `all match` or the symbols that differ. Read the 3 summaries before
going live.

## Emergency: the kill switch

The red **Kill switch** button on the dashboard:
- cancels every open order;
- sells every position in the paper account, the bot's and yours, at market
  (outside market hours stock sales fill at the next open);
- switches the strategy off and blocks new buys.

It does **not** stop the bot process; the bot just skips its runs while killed.
To recover: **Killed · re-arm** (type `REARM`), then switch the strategy back on.

## The dashboard

Start the two servers yourself, in two Terminal windows, one command each.
Servers that Claude starts from a chat session belong to that session, and the
app stops them when the session ends. On 10 Dec that is why the API went down
while the page stayed open. Neither server is needed for the bot to trade.

```bash
uv run uvicorn backend.api.app:app --host 127.0.0.1 --port 8000
```

```bash
npm --prefix frontend run dev
```

Then open http://localhost:5173. If the API stops, a red **Backend offline**
banner appears within about 10 seconds. It says when the API went down and how
old the numbers are, and the page dims. It clears and reloads by itself once the
API is back. The dashboard is optional for the bot: the bot
runs on its own, and the dashboard only shows and controls it.

## Safety, in one place

- Paper endpoint only; there is no code path to a live account (test-enforced).
- Every order, from the bot or the ticket, passes the risk manager:
  - position ≤ 25% of equity;
  - gross exposure ≤ 100% (no margin);
  - long only;
  - symbols on an allowlist;
  - no new buys after a 3% daily loss or while killed.
- The bot only trades its own positions. The ticket refuses symbols the bot holds.
- Bot orders are tagged `mrc-…` and stored with `experimental = 1` in
  `data/trading.sqlite`.
