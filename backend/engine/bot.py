"""The paper-trading bot: runs close-entry Mean Reversion as a FORWARD TEST.

EXPERIMENTAL, NOT VALIDATED. The strategy failed its development gate
(research/mean-reversion-close.md). It runs on paper with a 20% sleeve so the
live machinery can be built and observed; its results never count as a pass.

Start and stop (see docs/bot.md):
    uv run python -m backend.engine.bot run       # Ctrl+C to stop
    uv run python -m backend.engine.bot status
    uv run python -m backend.engine.bot enable | disable | go-live | try

Each trading day, while `run` is going:
  1. 15 minutes before the close (3:45 pm ET, 12:45 on early-close days, read
     from Alpaca's calendar): refresh daily closes, fetch the latest prices,
     rebuild the strategy's state, decide, send market-on-close orders
     (time_in_force "cls") through the risk manager and router. Alpaca refuses
     close orders after 3:50 pm ET; a run that can't start by then is logged as
     missed, never made up.
  2. 10 minutes after the close: record fills, check the decisions against the
     official 5-minute data, write the daily summary.
The same `MeanReversionClose` class as the backtest makes every decision.
While `run` is going, macOS is kept awake with `caffeinate`.
"""

import argparse
import logging
import math
import os
import shutil
import signal
import subprocess
import sys
import time as systime
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pandas as pd

from backend.engine import ledger
from backend.engine.router import BOT_SOURCE, STRATEGY, OrderRouter
from backend.engine.store import Store, now_iso
from backend.strategies.base import Bar, PortfolioView
from backend.strategies.mean_reversion import UNIVERSE
from backend.strategies.mean_reversion_close import SIGNAL_LEAD, MeanReversionClose

log = logging.getLogger("meridian.bot")

ET = ZoneInfo("America/New_York")
MADRID = ZoneInfo("Europe/Madrid")
MOC_CUTOFF = timedelta(minutes=10)  # Alpaca refuses close orders 10 min before the close
SUMMARY_DELAY = timedelta(minutes=10)
SLEEVE_PCT = 0.20  # of account equity, fixed on the go-live day
SIZING_SLIPPAGE = 5 / 10_000  # same cash buffer as the backtest's cost model
HISTORY_DAYS = 420  # calendar days of daily closes (> 200 trading days)
STALE_PRICE = timedelta(minutes=30)
DRY_RUNS_REQUIRED = 3


def is_trial(client_order_id: str | None) -> bool:
    """Orders from a manual `try` run (never sent, never counted)."""
    return "-try" in (client_order_id or "")


LABEL = "Mean Reversion (close entry) · EXPERIMENTAL, NOT VALIDATED · forward test"


# --------------------------------------------------------------------- data
class AlpacaData:
    """Daily closes (SIP, adjusted) and latest trades (IEX, the free real-time feed)."""

    def __init__(self, stock_client, trading_client):
        self.stocks = stock_client
        self.trading = trading_client
        self._cal: dict = {}

    def sessions(self, start: date, end: date) -> list[tuple[date, datetime]]:
        key = (start, end)
        hit = self._cal.get(key)
        if hit and systime.monotonic() - hit[0] < 600:  # the calendar rarely changes
            return hit[1]
        out = self._sessions(start, end)
        self._cal[key] = (systime.monotonic(), out)
        return out

    def _sessions(self, start: date, end: date) -> list[tuple[date, datetime]]:
        from backend.data.intraday import fetch_calendar

        cal = fetch_calendar(self.trading, start, end)
        return [
            (pd.Timestamp(d).date(), pd.Timestamp(c).to_pydatetime().replace(tzinfo=ET))
            for d, c in zip(cal["date"], cal["close"], strict=True)
        ]

    def daily_closes(self, symbols: list[str], start: date, end: date) -> pd.DataFrame:
        """Official closes for sessions before `end`, one column per symbol."""
        from backend.data.bars import fetch_daily_bars

        bars = fetch_daily_bars(self.stocks, symbols, start, end)
        return bars.pivot(index="date", columns="symbol", values="close").sort_index()

    def latest_prices(self, symbols: list[str]) -> dict[str, tuple[float, datetime]]:
        from alpaca.data.enums import DataFeed
        from alpaca.data.requests import StockLatestTradeRequest

        res = self.stocks.get_stock_latest_trade(
            StockLatestTradeRequest(symbol_or_symbols=symbols, feed=DataFeed.IEX)
        )
        return {s: (float(t.price), t.timestamp) for s, t in res.items()}

    def prices_at(self, symbols: list[str], signal_at: datetime) -> dict[str, float]:
        """Close of the last 5-minute bar ending by `signal_at` (SIP): the backtest's price."""
        from alpaca.data.enums import Adjustment, DataFeed
        from alpaca.data.requests import StockBarsRequest
        from alpaca.data.timeframe import TimeFrame, TimeFrameUnit

        req = StockBarsRequest(
            symbol_or_symbols=symbols,
            timeframe=TimeFrame(5, TimeFrameUnit.Minute),
            start=signal_at - timedelta(minutes=60),
            end=signal_at,
            adjustment=Adjustment.ALL,
            feed=DataFeed.SIP,
        )
        df = self.stocks.get_stock_bars(req).df
        out = {}
        if df.empty:
            return out
        for s, g in df.reset_index().groupby("symbol"):
            g = g[pd.to_datetime(g["timestamp"], utc=True) + timedelta(minutes=5) <= signal_at]
            if len(g):
                out[s] = float(g["close"].iloc[-1])
        return out


# ----------------------------------------------------------------- decision
@dataclass
class Plan:
    decisions: dict[str, dict]  # symbol -> {"action", "price", "info"}
    orders: list[dict]  # {"symbol", "side", "qty", "price"}
    sleeve_equity: float
    sleeve_cash: float


def holdings_by_day(fills: list[dict], days: list[date]) -> dict[date, dict[str, float]]:
    """Bot positions at each day's close, from fill times (ET date)."""
    out, j, pos = {}, 0, {}
    fills = sorted(fills, key=lambda f: f["filled_at"])
    for d in days:
        while j < len(fills) and pd.Timestamp(fills[j]["filled_at"]).tz_convert(ET).date() <= d:
            f = fills[j]
            q = f["filled_qty"] if f["side"] == "buy" else -f["filled_qty"]
            pos[f["symbol"]] = pos.get(f["symbol"], 0.0) + q
            j += 1
        out[d] = {s: q for s, q in pos.items() if abs(q) > 1e-9}
    return out


def plan_orders(
    closes: pd.DataFrame,
    prices: dict[str, float],
    fills: list[dict],
    sleeve_start: float,
    today: date,
) -> Plan:
    """Replay official closes through MeanReversionClose, then decide on today's prices.

    Same class, same rules and same sizing as the backtest (engine with
    size_at_decision): buy floor(20% x sleeve equity / (price x 1.0005)), capped
    by the sleeve's cash after today's sells; sells close the bot's whole position.
    """
    strat = MeanReversionClose()  # no session map: close bars at 16:00, decisions at 15:45
    days = [d for d in closes.index if d < today]
    held = holdings_by_day(fills, days)
    for d in days:
        row = closes.loc[d].dropna()
        bars = {s: Bar(c, c, c, c, 0.0) for s, c in row.items()}
        view = PortfolioView(cash=0.0, equity=0.0, shares=held[d])
        strat.on_bar(pd.Timestamp(datetime.combine(d, time(16, 0))), bars, view)

    now_held = ledger.positions(fills)
    last_close = closes.iloc[-1].dropna().to_dict() if len(closes) else {}
    sl = ledger.sleeve(sleeve_start, fills, {**last_close, **prices})  # no price: last close
    view = PortfolioView(cash=sl.cash, equity=sl.equity, shares=now_held)
    bars = {s: Bar(p, p, p, p, 0.0) for s, p in prices.items()}
    out = strat.on_bar(pd.Timestamp(datetime.combine(today, time(15, 45))), bars, view)

    decisions, orders = {}, []
    cash = sl.cash
    for s, d in sorted(out.items()):
        held_qty = now_held.get(s, 0.0)
        if d.target == 0 and held_qty > 0:
            orders.append({"symbol": s, "side": "sell", "qty": held_qty, "price": prices[s]})
            cash += held_qty * prices[s]
            action = "sell"
        elif d.target > 0 and held_qty <= 0:
            action = "buy"
        elif d.target > 0:
            action = "hold"
        else:
            action = "skipped_no_slot" if d.info.get("skipped_no_slot") else "none"
        decisions[s] = {"action": action, "price": prices[s], "info": d.info}
    for s in sorted(s for s, d in decisions.items() if d["action"] == "buy"):
        px = prices[s] * (1 + SIZING_SLIPPAGE)
        qty = min(math.floor(out[s].target * sl.equity / px), math.floor(cash / px))
        if qty > 0:
            orders.append({"symbol": s, "side": "buy", "qty": qty, "price": prices[s]})
            cash -= qty * px
        else:
            decisions[s]["action"] = "buy_no_cash"
    return Plan(decisions, orders, sl.equity, sl.cash)


# ---------------------------------------------------------------------- bot
class Bot:
    def __init__(self, router: OrderRouter, store: Store, data, clock=lambda: datetime.now(UTC)):
        self.router, self.store, self.data, self.clock = router, store, data, clock

    # ---- settings kept in the store
    @property
    def enabled(self) -> bool:
        return bool(self.store.get_flag(f"enabled:{STRATEGY}", False))

    @property
    def mode(self) -> str:
        return self.store.get_flag(f"mode:{STRATEGY}", "dry_run")

    @property
    def dry_runs(self) -> list[str]:
        return self.store.get_flag(f"dry_runs:{STRATEGY}", [])

    def sleeve_start(self) -> float:
        s = self.store.get_flag(f"sleeve:{STRATEGY}")
        if s:
            return float(s["start_equity"])
        return SLEEVE_PCT * float(self.router.trading.get_account().equity)

    # ---- schedule
    def schedule(self, now: datetime) -> tuple[date, datetime, datetime]:
        """(session date, signal time, close time) of the next run, UTC-aware.

        Today's run if the order cutoff hasn't passed yet, else the next session's.
        """
        today_et = now.astimezone(ET).date()
        for d, close in self.data.sessions(today_et, today_et + timedelta(days=10)):
            if now < close - MOC_CUTOFF:
                return d, (close - SIGNAL_LEAD).astimezone(UTC), close.astimezone(UTC)
        raise RuntimeError("no trading session in the next 10 days")

    # ---- one run at 3:45
    def run_once(self, session: date, signal_at: datetime, close_at: datetime,
                 force_dry_run: bool = False) -> dict:  # fmt: skip
        now = self.clock()
        if self.store.get_flag("killed", False):
            self.store.event("run_skipped", "kill switch engaged: no run")
            return {"skipped": "killed"}
        if not self.enabled and not force_dry_run:
            self.store.event("run_skipped", "strategy disabled: no run")
            return {"skipped": "disabled"}
        if now >= close_at - MOC_CUTOFF:
            self.store.event("run_missed", f"{session}: too late for close orders (cutoff "
                             f"{(close_at - MOC_CUTOFF).astimezone(ET):%H:%M} ET)")  # fmt: skip
            return {"skipped": "missed"}
        dry = force_dry_run or self.mode != "live"

        closes = self.data.daily_closes(UNIVERSE, session - timedelta(days=HISTORY_DAYS), session)
        prev = [d for d, _ in self.data.sessions(session - timedelta(days=10), session)]
        prev = [d for d in prev if d < session]
        if closes.empty or (prev and closes.index[-1] < prev[-1]):
            last = closes.index[-1] if len(closes) else None
            msg = f"daily closes end {last}, expected {prev[-1] if prev else '?'}"
            self.store.event("run_error", f"{session}: stale history ({msg}); no orders")
            return {"skipped": "stale_history"}
        latest = self.data.latest_prices(UNIVERSE)
        prices = {s: p for s, (p, ts) in latest.items() if force_dry_run or now - ts <= STALE_PRICE}
        stale = sorted(set(UNIVERSE) - set(prices))

        fills = self.router.bot_fills()
        plan = plan_orders(closes, prices, fills, self.sleeve_start(), session)
        run_at = now_iso()
        # A manual `try` is tagged as a trial: kept for the record, but never read as
        # the day's run (count, last run, Signals panel, after-close check, summary).
        trial = {"trial": True} if force_dry_run else {}
        for s, d in plan.decisions.items():
            self.store.add_decision(run_at, STRATEGY, s, d["price"], d["action"],
                                    {**d["info"], "session": str(session), **trial},
                                    dry)  # fmt: skip
        state = self.router.account_state()
        results = []
        for o in sorted(plan.orders, key=lambda o: o["side"] != "sell"):  # sells first
            coid = f"mrc-{session:%Y%m%d}-{o['symbol']}-{o['side']}"
            if force_dry_run:  # a manual try never blocks the day's real run
                coid += f"-try{now:%H%M%S}"
            elif dry:
                coid += "-dry"
            rsi = plan.decisions[o["symbol"]]["info"].get("rsi2")
            rsi_txt = f"{rsi:.1f}" if rsi is not None else "n/a"
            reason = f"{LABEL}; RSI(2) {rsi_txt} at {o['price']:.2f}"
            r = self.router.submit(o["symbol"], o["side"], o["qty"], o["price"], BOT_SOURCE,
                                   time_in_force="cls", client_order_id=coid, reason=reason,
                                   dry_run=dry, state=state)  # fmt: skip
            results.append({**o, **r})
        if dry and not force_dry_run and str(session) not in self.dry_runs:
            self.store.set_flag(f"dry_runs:{STRATEGY}", [*self.dry_runs, str(session)])
        summary = {
            "session": str(session), "dry_run": dry, "orders": results,
            "sleeve_equity": plan.sleeve_equity, "stale_prices": stale,
        }  # fmt: skip
        kind = "run_try" if force_dry_run else ("run_dry" if dry else "run_live")
        self.store.event(kind, f"{session}: {len(results)} order(s) "
                         f"{'recorded (dry run)' if dry else 'sent'}; stale prices: "
                         f"{', '.join(stale) or 'none'}", summary)  # fmt: skip
        flag = "last_try" if force_dry_run else "last_run"
        self.store.set_flag(flag, {"at": run_at, "session": str(session), "dry_run": dry})
        return summary

    # ---- after the close
    def after_close(self, session: date, signal_at: datetime) -> str:
        self.router.sync()
        today = [d for d in self.store.decisions(STRATEGY, 100) if d["info"].get("session")
                 == str(session)]  # fmt: skip
        if today:  # the day's real run only (the latest, if it was ever run twice)
            today = [d for d in today if d["run_at"] == today[0]["run_at"]]
        check = ""
        if today:
            try:
                official = self.data.prices_at(UNIVERSE, signal_at)
                fills = self.router.bot_fills()
                closes = self.data.daily_closes(
                    UNIVERSE, session - timedelta(days=HISTORY_DAYS), session
                )
                pre = [f for f in fills
                       if pd.Timestamp(f["filled_at"]).tz_convert(ET).date() < session]  # fmt: skip
                again = plan_orders(closes, official, pre, self.sleeve_start(), session)
                live = {d["symbol"]: d["action"] for d in today}
                diff = sorted(s for s, d in again.decisions.items() if live.get(s) != d["action"])
                check = (
                    f"Decisions recomputed on official 15:40 bars: "
                    f"{'all match' if not diff else 'differ for ' + ', '.join(diff)}"
                )
            except Exception as e:  # the check is a report, never a reason to crash
                check = f"Decision check failed: {type(e).__name__}: {e}"
        text = self.summary(session, check)
        self.store.event("daily_summary", f"{session} summary written", {"text": text})
        return text

    def summary(self, session: date, check: str = "") -> str:
        from backend.config import get_settings

        acct = self.router.trading.get_account()
        fills = self.router.bot_fills()
        latest = {}
        for p in self.router.trading.get_all_positions():
            latest[p.symbol] = float(p.current_price or 0)
        sl = ledger.sleeve(self.sleeve_start(), fills, latest)
        day = [o for o in self.store.orders() if o["created_at"][:10] >= str(session)]
        rows = [o for o in day if not is_trial(o["client_order_id"])]
        trials = [o for o in day if is_trial(o["client_order_id"])]
        lines = [
            f"# Daily summary {session}", "", f"**{LABEL}**", "",
            f"- Mode: {self.mode}{' (dry run: no orders sent)' if self.mode != 'live' else ''}",
            f"- Account equity ${float(acct.equity):,.2f}, day P&L "
            f"${float(acct.equity) - float(acct.last_equity):+,.2f}",
            f"- Sleeve equity ${sl.equity:,.2f} (start ${sl.start_equity:,.2f}, "
            f"P&L ${sl.pnl:+,.2f}); positions: "
            f"{', '.join(f'{s} {q:g}' for s, q in sl.positions.items()) or 'none'}",
            f"- {check}" if check else "", "", "| Order | Source | Status | Filled | Reason |",
            "|---|---|---|---|---|",
        ]  # fmt: skip
        for o in rows:
            filled = (f"{o['filled_qty']:g} @ {o['filled_avg_price']:.2f}"
                      if o["filled_qty"] else "")  # fmt: skip
            lines.append(f"| {o['side']} {o['qty']:g} {o['symbol']} | {o['source']} | "
                         f"{o['status']} | {filled} | {o['reason'] or ''} |")  # fmt: skip
        if trials:
            runs = len({o["client_order_id"].rsplit("-try", 1)[1] for o in trials})
            note = (f"_Not counted: {runs} test run(s) with `try` ({len(trials)} order(s), "
                    "nothing sent) are left out of this summary._")  # fmt: skip
            lines += ["", note]
        text = "\n".join(lines) + "\n"
        out = get_settings().data_dir / "summaries" / f"{session}.md"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text)
        return text

    # ---- the loop
    def loop(self, stop: list[bool]) -> None:
        done_run, done_summary = set(), set()
        while not stop[0]:
            now = self.clock()
            try:
                session, signal_at, close_at = self.schedule(now)
            except Exception as e:
                self.store.event("bot_error", f"calendar unavailable: {e}")
                self._sleep(60, stop)
                continue
            self.store.set_flag("bot", {"heartbeat": now_iso(), "pid": os.getpid(),
                                        "next_run": signal_at.isoformat(),
                                        "session": str(session)})  # fmt: skip
            last = self.store.get_flag("last_run") or {}
            prev_close = self._previous_close(now)
            if (
                prev_close
                and prev_close[0] not in done_summary
                and last.get("session") == str(prev_close[0])
                and now >= prev_close[1] + SUMMARY_DELAY
            ):
                self._safe(self.after_close, prev_close[0], prev_close[1] - SIGNAL_LEAD)
                done_summary.add(prev_close[0])
            if now >= signal_at and session not in done_run:
                self._safe(self.run_once, session, signal_at, close_at)
                done_run.add(session)
            self._sleep(30, stop)

    def _previous_close(self, now: datetime) -> tuple[date, datetime] | None:
        today = now.astimezone(ET).date()
        past = [(d, c) for d, c in self.data.sessions(today - timedelta(days=5), today)
                if c <= now]  # fmt: skip
        return past[-1] if past else None

    def _safe(self, fn, *args):
        try:
            return fn(*args)
        except Exception as e:  # log every failure; the loop keeps going
            log.exception("bot step failed")
            self.store.event("bot_error", f"{fn.__name__} failed: {type(e).__name__}: {e}")

    @staticmethod
    def _sleep(seconds: float, stop: list[bool]) -> None:
        end = systime.monotonic() + seconds
        while not stop[0] and systime.monotonic() < end:
            systime.sleep(0.5)


# ---------------------------------------------------------------------- cli
def build(store: Store | None = None) -> Bot:
    from alpaca.data.historical import StockHistoricalDataClient

    from backend.config import get_settings
    from backend.data.alpaca_client import _keys, trading_client
    from backend.engine.risk import default_config
    from backend.engine.store import default_store

    store = store or default_store()
    trading = trading_client()
    key, secret = _keys(get_settings())
    data = AlpacaData(StockHistoricalDataClient(key, secret), trading)
    return Bot(OrderRouter(trading, store, default_config()), store, data)


def keep_awake() -> subprocess.Popen | None:
    """caffeinate -i -s -w <pid>: no idle or system sleep while this process lives."""
    if not shutil.which("caffeinate"):
        print("caffeinate not found: keep the computer awake yourself")
        return None
    return subprocess.Popen(["caffeinate", "-i", "-s", "-w", str(os.getpid())])


def madrid(ts: datetime) -> str:
    return f"{ts.astimezone(MADRID):%a %d %b %H:%M} Madrid ({ts.astimezone(ET):%H:%M} ET)"


def cmd_status(bot: Bot) -> None:
    session, signal_at, _ = bot.schedule(datetime.now(UTC))
    hb = bot.store.get_flag("bot") or {}
    alive = hb and datetime.now(UTC) - datetime.fromisoformat(hb["heartbeat"]) < timedelta(
        seconds=90
    )
    print(LABEL)
    print(f"  bot process : {'RUNNING (pid ' + str(hb['pid']) + ')' if alive else 'not running'}")
    print(f"  strategy    : {'enabled' if bot.enabled else 'disabled'}, mode {bot.mode}, "
          f"dry runs done {len(bot.dry_runs)}/{DRY_RUNS_REQUIRED}")  # fmt: skip
    print(f"  kill switch : {'ENGAGED' if bot.store.get_flag('killed', False) else 'armed (off)'}")
    print(f"  next run    : {madrid(signal_at)}, session {session}")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m backend.engine.bot", description=LABEL)
    p.add_argument("command", choices=["run", "status", "enable", "disable", "go-live", "try"])
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    bot = build()

    if args.command == "status":
        cmd_status(bot)
    elif args.command in ("enable", "disable"):
        on = args.command == "enable"
        if on and bot.store.get_flag("killed", False):
            print("Kill switch is engaged: re-arm it on the dashboard first.")
            return 1
        bot.store.set_flag(f"enabled:{STRATEGY}", on)
        bot.store.event("strategy", f"{STRATEGY} {'enabled' if on else 'disabled'} (CLI)")
        cmd_status(bot)
    elif args.command == "go-live":
        if len(bot.dry_runs) < DRY_RUNS_REQUIRED:
            print(f"Refused: {len(bot.dry_runs)}/{DRY_RUNS_REQUIRED} dry-run sessions done.")
            return 1
        equity = float(bot.router.trading.get_account().equity)
        sleeve = {"start_date": str(date.today()), "start_equity": round(SLEEVE_PCT * equity, 2)}
        bot.store.set_flag(f"sleeve:{STRATEGY}", sleeve)
        bot.store.set_flag(f"mode:{STRATEGY}", "live")
        bot.store.event("strategy", f"{STRATEGY} went live on paper (forward test), sleeve "
                        f"${sleeve['start_equity']:,.2f}", sleeve)  # fmt: skip
        cmd_status(bot)
    elif args.command == "try":
        # One immediate dry run on the latest prices; never sends, never counts.
        now = datetime.now(UTC)
        session = now.astimezone(ET).date()
        sessions = dict(bot.data.sessions(session, session))
        close = sessions.get(session, datetime.combine(session, time(16), ET))
        print(bot.run_once(session, now, max(close, now + timedelta(hours=1)),
                           force_dry_run=True))  # fmt: skip
    else:  # run
        caff = keep_awake()
        stop = [False]

        def handle(*_):
            stop[0] = True

        signal.signal(signal.SIGINT, handle)
        signal.signal(signal.SIGTERM, handle)
        bot.store.event("bot_started", f"bot started (pid {os.getpid()})")
        bot.store.set_flag("bot", {"heartbeat": now_iso(), "pid": os.getpid(), "next_run": None})
        cmd_status(bot)
        print("Running. Leave this window open; press Ctrl+C to stop.")
        try:
            bot.loop(stop)
        finally:
            bot.store.set_flag("bot", {"heartbeat": None, "pid": None, "next_run": None})
            bot.store.event("bot_stopped", "bot stopped")
            if caff:
                caff.terminate()
            print("Stopped. The Mac may sleep again.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
