"""Risk manager: one test per rule, with hand-set numbers."""

from backend.engine.risk import AccountState, OrderRequest, RiskConfig, check

CFG = RiskConfig(allowlist=frozenset({"SPY", "QQQ", "XLE", "TSLA"}))


def state(**kw):
    base = {"equity": 100_000.0, "last_equity": 100_000.0, "prices": {"SPY": 500.0, "QQQ": 400.0}}
    return AccountState(**{**base, **kw})


def buy(symbol="SPY", qty=10, price=500.0, source="manual"):
    return OrderRequest(symbol, "buy", qty, price, source)


def sell(symbol="SPY", qty=10, price=500.0, source="manual"):
    return OrderRequest(symbol, "sell", qty, price, source)


def test_small_buy_passes():
    assert check(buy(), state(), CFG).ok


def test_symbol_must_be_on_allowlist():
    v = check(buy("GME"), state(), CFG)
    assert not v.ok and "allowlist" in v.reason


def test_quantity_must_be_positive():
    assert not check(buy(qty=0), state(), CFG).ok
    assert not check(buy(qty=-5), state(), CFG).ok


def test_position_limit_25pct():
    assert check(buy(qty=50), state(), CFG).ok  # 25,000 = exactly 25%
    v = check(buy(qty=51), state(), CFG)  # 25,500
    assert not v.ok and "25" in v.reason


def test_position_limit_counts_existing_shares_and_open_buys():
    st = state(positions={"SPY": 30}, open_orders=[("SPY", "buy", 15, "manual")])
    assert check(buy(qty=5), st, CFG).ok  # (30+15+5)*500 = 25,000
    assert not check(buy(qty=6), st, CFG).ok


def test_gross_limit_100pct():
    st = state(positions={"QQQ": 200}, prices={"SPY": 500.0, "QQQ": 400.0, "XLE": 100.0})
    # QQQ 80,000 held; XLE buy 200 * 100 = 20,000 -> exactly 100%
    assert check(buy("XLE", 200, 100.0), st, CFG).ok
    v = check(buy("XLE", 201, 100.0), st, CFG)
    assert not v.ok and "gross" in v.reason


def test_no_short_selling():
    st = state(positions={"SPY": 10})
    assert check(sell(qty=10), st, CFG).ok
    v = check(sell(qty=11), st, CFG)
    assert not v.ok and "short" in v.reason
    assert not check(sell("QQQ", 1), st, CFG).ok  # nothing held


def test_pending_sells_count_against_holdings():
    st = state(positions={"SPY": 10}, open_orders=[("SPY", "sell", 6, "manual")])
    assert check(sell(qty=4), st, CFG).ok
    assert not check(sell(qty=5), st, CFG).ok


def test_daily_loss_limit_blocks_buys_not_sells():
    st = state(equity=97_000.0, last_equity=100_000.0, positions={"SPY": 10})
    v = check(buy(qty=1), st, CFG)
    assert not v.ok and "daily loss" in v.reason
    assert check(sell(qty=10), st, CFG).ok
    assert check(buy(qty=1), state(equity=97_001.0), CFG).ok  # just under 3% down


def test_kill_switch_blocks_buys_allows_closing():
    st = state(killed=True, positions={"SPY": 10})
    v = check(buy(qty=1), st, CFG)
    assert not v.ok and "kill switch" in v.reason
    assert check(sell(qty=10), st, CFG).ok


def test_manual_refused_on_bot_symbols():
    st = state(positions={"SPY": 20}, bot_positions={"SPY": 20})
    v = check(buy(qty=1), st, CFG)
    assert not v.ok and "bot" in v.reason
    assert not check(sell(qty=1), st, CFG).ok
    st2 = state(open_orders=[("QQQ", "buy", 5, "bot:mean_reversion_close")])
    assert not check(buy("QQQ", 1, 400.0), st2, CFG).ok


def test_bot_refused_on_manual_symbols_and_sells_only_its_own():
    bot = "bot:mean_reversion_close"
    st = state(positions={"TSLA": 3, "SPY": 20}, bot_positions={"SPY": 20},
               prices={"TSLA": 300.0, "SPY": 500.0})  # fmt: skip
    v = check(buy("TSLA", 1, 300.0, bot), st, CFG)
    assert not v.ok and "manual position" in v.reason
    assert check(sell("SPY", 20, 500.0, bot), st, CFG).ok
    assert not check(sell("SPY", 21, 500.0, bot), st, CFG).ok
