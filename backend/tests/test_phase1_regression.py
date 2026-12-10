"""Engine v1 on the real SPY data must give the exact Phase 1 result.

Needs the local DuckDB (market data isn't committed, so this is skipped in CI;
test_engine_vs_v0 covers CI with synthetic data).
"""

from datetime import date

import pandas as pd
import pytest

from backend.backtest.engine import CostModel, run_backtest
from backend.config import get_settings
from backend.strategies.trend_rider import TrendRider

DB = get_settings().duckdb_path

# Phase 1 result, trades 1-5 hand-checked in research/checks/trend-rider-v0-trade-check.xlsx
PHASE1_TRADES = [
    ("2016-03-16", 171.2556, 583, "2016-10-18", 183.6781, 7242.3350),
    ("2016-11-16", 186.7133, 574, "2018-03-26", 231.3843, 25641.1196),
    ("2018-05-14", 241.5207, 550, "2018-10-16", 245.2573, 2055.1355),
    ("2019-02-04", 241.1405, 559, "2019-06-03", 246.6366, 3072.3255),
    ("2019-06-12", 258.8193, 533, "2019-08-16", 257.8810, -500.1406),
    ("2019-09-09", 269.5447, 510, "2020-03-02", 271.0044, 744.4597),
    ("2020-05-11", 265.6628, 520, "2021-10-05", 402.1788, 70988.3434),
    ("2021-10-19", 420.0599, 498, "2021-12-31", 445.7700, 12803.6173),
]


@pytest.mark.skipif(not DB.exists(), reason="local market data not downloaded")
def test_reproduces_phase1_spy_backtest():
    from backend.data.bars import connect, load_bars

    con = connect(DB)
    bars = load_bars(con, "SPY", date(2016, 1, 1), date(2021, 12, 31))
    res = run_backtest({"SPY": bars}, TrendRider(), 100_000, CostModel(5.0, 0.0))

    assert res.equity["equity"].iloc[-1] == pytest.approx(222047.20, abs=0.01)
    assert len(res.trades) == len(PHASE1_TRADES)
    for row, (ed, ep, q, xd, xp, pnl) in zip(res.trades.itertuples(), PHASE1_TRADES, strict=True):
        assert row.entry_date == pd.Timestamp(ed)
        assert row.entry_price == pytest.approx(ep, abs=1e-4)
        assert row.qty == q
        assert row.exit_date == pd.Timestamp(xd)
        assert row.exit_price == pytest.approx(xp, abs=1e-4)
        assert row.pnl == pytest.approx(pnl, abs=0.01)
