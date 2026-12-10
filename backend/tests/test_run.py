"""End-to-end smoke test of the run script on synthetic bars in a temp DuckDB."""

import sys

import numpy as np
import pandas as pd

from backend.backtest import run as run_mod
from backend.config import Settings
from backend.data.bars import connect, replace_symbols


def test_run_writes_all_outputs(tmp_path, monkeypatch):
    rng = np.random.default_rng(1)
    dates = pd.bdate_range("2016-01-04", "2021-12-31")
    close = 200 * np.cumprod(1 + rng.normal(0.0004, 0.01, len(dates)))
    bars = pd.DataFrame(
        {
            "symbol": "SPY",
            "date": dates.date,
            "open": close * 0.999,
            "high": close * 1.01,
            "low": close * 0.99,
            "close": close,
            "volume": 1e6,
        }
    )
    settings = Settings(_env_file=None, data_dir=tmp_path / "data")
    replace_symbols(connect(settings.duckdb_path), bars)

    monkeypatch.setattr(run_mod, "get_settings", lambda: settings)
    monkeypatch.setattr(run_mod, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(sys, "argv", ["run"])
    assert run_mod.main() == 0

    out = tmp_path / "research/results/trend_rider_SPY_2016-01-01_2021-12-31"
    for name in [
        "bars_with_signals_SPY.csv", "trades.csv", "fills.csv", "metrics.csv",
        "yearly.csv", "cost_sweep.csv", "equity.png",
    ]:  # fmt: skip
        assert (out / name).exists(), name
    signals = pd.read_csv(out / "bars_with_signals_SPY.csv")
    assert {"ema20", "ema50", "target", "shares"} <= set(signals.columns)
    metrics = pd.read_csv(out / "metrics.csv", index_col=0)
    assert {"strategy_before_costs", "strategy_after_costs", "SPY_after_costs"} <= set(
        metrics.columns
    )
