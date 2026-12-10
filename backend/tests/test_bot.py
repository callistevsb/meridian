"""The live bot: same decisions as the backtest, schedule, dry run, safety skips."""

from datetime import UTC, date, datetime, time, timedelta

import numpy as np
import pandas as pd
import pytest

from backend.backtest.engine import CostModel, run_backtest
from backend.engine.bot import ET, Bot, plan_orders
from backend.engine.risk import RiskConfig
from backend.engine.router import OrderRouter
from backend.engine.store import Store
from backend.strategies.mean_reversion import UNIVERSE
from backend.strategies.mean_reversion_close import MeanReversionClose
from backend.tests.fake_broker import FakeBroker


def synthetic(symbols, n=330, seed=11):
    rng = np.random.default_rng(seed)
    days = pd.bdate_range("2025-01-02", periods=n)
    closes = pd.DataFrame(
        {s: 100 * np.cumprod(1 + rng.normal(0.0004, 0.02, n)) for s in symbols}, index=days.date
    )
    p345 = closes * (1 + rng.normal(0, 0.003, closes.shape))
    return closes, p345


def test_live_planning_reproduces_the_backtest_trades():
    symbols = ["SPY", "QQQ", "XLE"]
    closes, p345 = synthetic(symbols)
    start = 20_000.0
    # Backtest: two bars per day, decision at 15:45 on p345, fill at the close.
    bars = {}
    for s in symbols:
        rows = []
        for d in closes.index:
            p, c = p345.at[d, s], closes.at[d, s]
            rows.append((pd.Timestamp(datetime.combine(d, time(15, 45))), p, p, p, p, 0.0))
            rows.append((pd.Timestamp(datetime.combine(d, time(16, 0))), c, c, c, c, 0.0))
        bars[s] = pd.DataFrame(rows, columns=["ts", "open", "high", "low", "close",
                                              "volume"]).set_index("ts")  # fmt: skip
    res = run_backtest(bars, MeanReversionClose(), start, CostModel(5), size_at_decision=True)
    engine_fills = [(r.date.date(), r.symbol, r.side, int(r.qty)) for r in res.fills.itertuples()]
    assert len(engine_fills) >= 6  # the series must actually trade

    # Live: each day, plan from the closes before it and that day's 3:45 prices,
    # then fill at the close with the same 5 bps slippage.
    fills, live_fills = [], []
    for i, d in enumerate(closes.index):
        if i < 199:
            continue
        plan = plan_orders(closes.iloc[:i], p345.loc[d].to_dict(), fills, start, d)
        for o in sorted(plan.orders, key=lambda o: o["side"] != "sell"):
            c = closes.at[d, o["symbol"]]
            px = c * (1.0005 if o["side"] == "buy" else 0.9995)
            at = datetime.combine(d, time(16, 0), ET).astimezone(UTC).isoformat()
            fills.append({"symbol": o["symbol"], "side": o["side"], "filled_qty": o["qty"],
                          "filled_avg_price": px, "filled_at": at})  # fmt: skip
            live_fills.append((d, o["symbol"], o["side"], int(o["qty"])))
    key = lambda f: (f[0], f[2] != "sell", f[1])  # noqa: E731
    assert sorted(live_fills, key=key) == sorted(engine_fills, key=key)


# ---------------------------------------------------------------- bot runs
class FakeData:
    def __init__(self, closes, prices, sessions, price_time):
        self.closes, self.prices, self._sessions, self.t = closes, prices, sessions, price_time

    def sessions(self, start, end):
        return [(d, c) for d, c in self._sessions if start <= d <= end]

    def daily_closes(self, symbols, start, end):
        return self.closes[(self.closes.index >= start) & (self.closes.index < end)]

    def latest_prices(self, symbols):
        return {s: (p, self.t) for s, p in self.prices.items()}

    def prices_at(self, symbols, at):
        return dict(self.prices)


def make_bot(tmp_path, now, prices_override=None, price_age=timedelta(minutes=1)):
    closes, p345 = synthetic(UNIVERSE, n=260, seed=3)
    today = closes.index[-1]
    hist = closes.iloc[:-1]
    prices = prices_override or p345.loc[today].to_dict()
    sessions = [(d, datetime.combine(d, time(16, 0), ET)) for d in closes.index]
    sessions.append((today + timedelta(days=1), datetime.combine(today + timedelta(days=1),
                                                                  time(13, 0), ET)))  # fmt: skip
    data = FakeData(hist, prices, sessions, now - price_age)
    broker = FakeBroker(prices=prices)
    store = Store(tmp_path / "t.sqlite")
    router = OrderRouter(broker, store, RiskConfig(allowlist=frozenset(UNIVERSE)))
    return Bot(router, store, data, clock=lambda: now), broker, store, today


def at_et(d, hh, mm):
    return datetime.combine(d, time(hh, mm), ET).astimezone(UTC)


def force_signal(bot, today):
    """Make XLE signal: eight 3% down days ending above its SMA200, then -3% at 3:45."""
    hist = bot.data.closes
    sma = hist["XLE"].iloc[-200:].mean()
    top = 1.45 * sma
    for k in range(8):
        hist.iloc[-8 + k, hist.columns.get_loc("XLE")] = top * 0.97**k
    prices = {s: float(hist[s].iloc[-1]) for s in UNIVERSE}
    prices["XLE"] = top * 0.97**8
    bot.data.prices = prices
    bot.router.trading.prices.update(prices)
    return prices


def test_schedule_today_then_next_session_and_early_close(tmp_path):
    closes, _ = synthetic(UNIVERSE, n=260, seed=3)
    today = closes.index[-1]
    bot, *_ = make_bot(tmp_path, at_et(today, 10, 0))
    d, sig, close = bot.schedule(at_et(today, 10, 0))
    assert d == today and sig == at_et(today, 15, 45) and close == at_et(today, 16, 0)
    d2, sig2, _ = bot.schedule(at_et(today, 15, 51))  # after the 15:50 cutoff
    assert d2 == today + timedelta(days=1) and sig2 == at_et(d2, 12, 45)  # early close day


def test_disabled_or_killed_bot_does_nothing(tmp_path):
    closes, _ = synthetic(UNIVERSE, n=260, seed=3)
    now = at_et(closes.index[-1], 15, 45)
    bot, broker, store, today = make_bot(tmp_path, now)
    assert bot.run_once(today, now, at_et(today, 16, 0))["skipped"] == "disabled"
    store.set_flag("enabled:mean_reversion_close", True)
    store.set_flag("killed", True)
    assert bot.run_once(today, now, at_et(today, 16, 0))["skipped"] == "killed"
    assert broker.submitted == []


def test_missed_run_after_cutoff_is_logged_not_made_up(tmp_path):
    closes, _ = synthetic(UNIVERSE, n=260, seed=3)
    now = at_et(closes.index[-1], 15, 50)
    bot, broker, store, today = make_bot(tmp_path, now)
    store.set_flag("enabled:mean_reversion_close", True)
    assert bot.run_once(today, now, at_et(today, 16, 0))["skipped"] == "missed"
    assert store.events()[0]["kind"] == "run_missed" and broker.submitted == []


def test_dry_run_records_decisions_and_orders_but_sends_nothing(tmp_path):
    closes, _ = synthetic(UNIVERSE, n=260, seed=3)
    now = at_et(closes.index[-1], 15, 45)
    bot, broker, store, today = make_bot(tmp_path, now)
    store.set_flag("enabled:mean_reversion_close", True)
    force_signal(bot, today)
    out = bot.run_once(today, now, at_et(today, 16, 0))
    assert out["dry_run"] and broker.submitted == []
    assert any(o["symbol"] == "XLE" and o["status"] == "dry_run" for o in out["orders"])
    assert len(store.decisions("mean_reversion_close")) == len(UNIVERSE)
    assert bot.dry_runs == [str(today)]


def test_live_mode_sends_market_on_close_orders_tagged_experimental(tmp_path):
    closes, _ = synthetic(UNIVERSE, n=260, seed=3)
    now = at_et(closes.index[-1], 15, 45)
    bot, broker, store, today = make_bot(tmp_path, now)
    store.set_flag("enabled:mean_reversion_close", True)
    store.set_flag("mode:mean_reversion_close", "live")
    store.set_flag("sleeve:mean_reversion_close", {"start_date": "x", "start_equity": 20_000})
    prices = force_signal(bot, today)
    bot.run_once(today, now, at_et(today, 16, 0))
    req = next(r for r in broker.submitted if r.symbol == "XLE")
    assert req.time_in_force.value == "cls" and req.side.value == "buy"
    assert req.client_order_id == f"mrc-{today:%Y%m%d}-XLE-buy"
    assert req.qty == int(0.2 * 20_000 // (prices["XLE"] * 1.0005))
    row = store.order(req.client_order_id)
    assert row["experimental"] == 1 and "EXPERIMENTAL" in row["reason"]


def test_stale_prices_are_not_traded(tmp_path):
    closes, _ = synthetic(UNIVERSE, n=260, seed=3)
    now = at_et(closes.index[-1], 15, 45)
    bot, broker, store, today = make_bot(tmp_path, now, price_age=timedelta(hours=2))
    store.set_flag("enabled:mean_reversion_close", True)
    store.set_flag("mode:mean_reversion_close", "live")
    force_signal(bot, today)
    bot.data.t = now - timedelta(hours=2)
    out = bot.run_once(today, now, at_et(today, 16, 0))
    assert out["orders"] == [] and len(out["stale_prices"]) == len(UNIVERSE)


def test_stale_history_blocks_the_run(tmp_path):
    closes, _ = synthetic(UNIVERSE, n=260, seed=3)
    now = at_et(closes.index[-1], 15, 45)
    bot, broker, store, today = make_bot(tmp_path, now)
    store.set_flag("enabled:mean_reversion_close", True)
    bot.data.closes = bot.data.closes.iloc[:-1]  # yesterday's close missing
    assert bot.run_once(today, now, at_et(today, 16, 0))["skipped"] == "stale_history"


@pytest.mark.parametrize("hour", [16])
def test_after_close_writes_summary(tmp_path, monkeypatch, hour):
    from backend.config import Settings

    closes, _ = synthetic(UNIVERSE, n=260, seed=3)
    now = at_et(closes.index[-1], 15, 45)
    bot, broker, store, today = make_bot(tmp_path, now)
    monkeypatch.setattr("backend.config.get_settings",
                        lambda: Settings(_env_file=None, data_dir=tmp_path))  # fmt: skip
    store.set_flag("enabled:mean_reversion_close", True)
    force_signal(bot, today)
    bot.run_once(today, now, at_et(today, 16, 0))
    text = bot.after_close(today, now)
    assert "EXPERIMENTAL, NOT VALIDATED" in text and "all match" in text
    assert (tmp_path / "summaries" / f"{today}.md").exists()


def test_date_helpers():
    assert date(2026, 12, 10).isoformat() == "2026-12-10"


def test_try_runs_never_mix_into_the_real_run(tmp_path, monkeypatch):
    """A manual `try` (here: would buy XLE) followed by the real dry run (XLE no
    longer signals): the count, last run, decisions, check and summary must all
    describe the real run only. The try stays in the store, tagged as a trial."""
    from backend.api.trading import strategy_card
    from backend.config import Settings

    closes, _ = synthetic(UNIVERSE, n=260, seed=3)
    now = at_et(closes.index[-1], 15, 45)
    bot, broker, store, today = make_bot(tmp_path, now)
    monkeypatch.setattr("backend.config.get_settings",
                        lambda: Settings(_env_file=None, data_dir=tmp_path))  # fmt: skip
    store.set_flag("enabled:mean_reversion_close", True)
    quiet = dict(bot.data.prices)
    force_signal(bot, today)
    tried = bot.run_once(today, now, at_et(today, 16, 0), force_dry_run=True)
    assert any(o["symbol"] == "XLE" for o in tried["orders"])
    assert bot.dry_runs == [] and store.get_flag("last_run") is None

    bot.data.prices = quiet
    broker.prices.update(quiet)
    real = bot.run_once(today, now, at_et(today, 16, 0))
    assert not any(o["symbol"] == "XLE" for o in real["orders"])
    assert bot.dry_runs == [str(today)]

    # a later try doesn't replace the real run on the dashboard either
    force_signal(bot, today)
    bot.clock = lambda: now + timedelta(minutes=1)  # a later try gets its own id
    bot.run_once(today, now, at_et(today, 16, 0), force_dry_run=True)
    bot.clock = lambda: now
    bot.data.prices = quiet
    assert store.get_flag("last_run")["at"] == store.decisions("mean_reversion_close")[0]["run_at"]
    card = strategy_card(bot.router, store, None)
    assert {d["symbol"]: d["action"] for d in card["last_decisions"]}.get("XLE") == "none"
    assert len(store.decisions("mean_reversion_close", 500, include_trials=True)) == 3 * len(
        UNIVERSE
    )

    text = bot.after_close(today, now)
    assert "all match" in text
    table = [line for line in text.splitlines() if line.startswith("| buy") or "XLE" in line]
    assert not any("XLE" in line for line in table)
    assert "2 test run(s) with `try`" in text
