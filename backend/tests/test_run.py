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


def test_mean_reversion_run_measures_from_bar_200_with_equal_weight(tmp_path, monkeypatch):
    from backend.strategies.mean_reversion import UNIVERSE

    rng = np.random.default_rng(2)
    dates = pd.bdate_range("2016-01-04", "2018-12-31")
    frames = []
    for s in UNIVERSE:
        close = 100 * np.cumprod(1 + rng.normal(0.0005, 0.012, len(dates)))
        frames.append(
            pd.DataFrame(
                {
                    "symbol": s,
                    "date": dates.date,
                    "open": close,
                    "high": close * 1.01,
                    "low": close * 0.99,
                    "close": close,
                    "volume": 1e6,
                }
            )  # fmt: skip
        )
    settings = Settings(_env_file=None, data_dir=tmp_path / "data")
    replace_symbols(connect(settings.duckdb_path), pd.concat(frames))
    monkeypatch.setattr(run_mod, "get_settings", lambda: settings)
    monkeypatch.setattr(run_mod, "PROJECT_ROOT", tmp_path)
    argv = ["run", "--strategy", "mean_reversion", "--end", "2018-12-31"]
    monkeypatch.setattr(sys, "argv", argv)
    assert run_mod.main() == 0

    out = tmp_path / "research/results/mean_reversion_etf14_2016-01-01_2018-12-31"
    equity = pd.read_csv(out / "equity.csv", index_col=0, parse_dates=True)
    assert equity.index[0] == dates[199]  # bar 200: first possible trade
    metrics = pd.read_csv(out / "metrics.csv", index_col=0)
    assert {"equal_weight_after_costs", "SPY_after_costs"} <= set(metrics.columns)
    yearly = pd.read_csv(out / "yearly.csv", index_col=0)
    assert {"SPY_return_pct", "equal_weight_return_pct"} <= set(yearly.columns)
