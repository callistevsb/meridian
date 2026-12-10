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


def test_intraday_run_uses_5m_bars_and_daily_benchmarks(tmp_path, monkeypatch):
    from backend.data.intraday import replace_5m, replace_sessions

    rng = np.random.default_rng(4)
    days = pd.bdate_range("2016-01-04", periods=30)
    settings = Settings(_env_file=None, data_dir=tmp_path / "data")
    con = connect(settings.duckdb_path)
    m5, daily = [], []
    for s in ["SPY", "QQQ"]:
        for d in days:
            ts = pd.date_range(f"{d.date()} 09:30", periods=78, freq="5min")
            c = 100 * np.cumprod(1 + rng.normal(0, 0.001, 78))
            m5.append(pd.DataFrame({"symbol": s, "ts": ts, "open": c, "high": c * 1.001,
                                    "low": c * 0.999, "close": c, "volume": 1.0}))  # fmt: skip
            daily.append({"symbol": s, "date": d.date(), "open": c[0], "high": c.max(),
                          "low": c.min(), "close": c[-1], "volume": 78.0})  # fmt: skip
    replace_5m(con, pd.concat(m5))
    replace_symbols(con, pd.DataFrame(daily))
    replace_sessions(con, pd.DataFrame({"date": days.date, "open": days + pd.Timedelta("9h30min"),
                                        "close": days + pd.Timedelta("16h")}))  # fmt: skip
    con.close()
    monkeypatch.setattr(run_mod, "get_settings", lambda: settings)
    monkeypatch.setattr(run_mod, "PROJECT_ROOT", tmp_path)
    argv = ["run", "--strategy", "opening_range_breakout", "--end", "2016-02-12"]
    monkeypatch.setattr(sys, "argv", argv)
    assert run_mod.main() == 0

    out = tmp_path / "research/results/opening_range_breakout_SPY-QQQ_2016-01-01_2016-02-12"
    equity = pd.read_csv(out / "equity.csv", index_col=0, parse_dates=True)
    assert str(equity.index[0]) == "2016-01-04 09:30:00"
    assert (equity.groupby(equity.index.date)["positions"].last() == 0).all()  # flat each night
    metrics = pd.read_csv(out / "metrics.csv", index_col=0)
    assert metrics.loc["trades", "SPY_after_costs"] == 1  # daily buy and hold, not intraday


def test_close_entry_run_decides_at_345_and_fills_at_close(tmp_path, monkeypatch):
    from backend.data.intraday import replace_5m, replace_sessions

    rng = np.random.default_rng(6)
    days = pd.bdate_range("2016-01-04", periods=260)
    settings = Settings(_env_file=None, data_dir=tmp_path / "data")
    con = connect(settings.duckdb_path)
    m5, daily = [], []
    for s in ["SPY", "QQQ", "IWM"]:
        close = 100 * np.cumprod(1 + rng.normal(0.0003, 0.015, len(days)))
        for d, c in zip(days, close, strict=True):
            ts = pd.date_range(f"{d.date()} 15:30", periods=6, freq="5min")  # 15:30..15:55
            px = c * (1 + rng.normal(0, 0.002, 6))
            m5.append(pd.DataFrame({"symbol": s, "ts": ts, "open": px, "high": px,
                                    "low": px, "close": px, "volume": 1.0}))  # fmt: skip
            daily.append({"symbol": s, "date": d.date(), "open": c, "high": c, "low": c,
                          "close": c, "volume": 1.0})  # fmt: skip
    replace_5m(con, pd.concat(m5))
    replace_symbols(con, pd.DataFrame(daily))
    replace_sessions(con, pd.DataFrame({"date": days.date, "open": days + pd.Timedelta("9h30min"),
                                        "close": days + pd.Timedelta("16h")}))  # fmt: skip
    con.close()
    monkeypatch.setattr(run_mod, "get_settings", lambda: settings)
    monkeypatch.setattr(run_mod, "PROJECT_ROOT", tmp_path)
    end = str(days[-1].date())
    argv = ["run", "--strategy", "mean_reversion_close", "--symbols", "SPY", "QQQ", "IWM",
            "--end", end]  # fmt: skip
    monkeypatch.setattr(sys, "argv", argv)
    assert run_mod.main() == 0

    out = tmp_path / f"research/results/mean_reversion_close_SPY-QQQ-IWM_2016-01-01_{end}"
    equity = pd.read_csv(out / "equity.csv", index_col=0, parse_dates=True)
    assert equity.index[0] == days[199] + pd.Timedelta("15:45:00")  # day 200's decision bar
    fills = pd.read_csv(out / "fills.csv", parse_dates=["date"])
    assert len(fills) > 0
    assert (fills["date"].dt.strftime("%H:%M") == "16:00").all()  # every fill at the close
    metrics = pd.read_csv(out / "metrics.csv", index_col=0)
    assert {"in_market_sharpe", "days_in_market_pct"} <= set(metrics.index)


def test_trend_following_run_starts_at_first_month_end_with_monthly_benchmarks(
    tmp_path, monkeypatch
):
    from backend.data.intraday import replace_sessions
    from backend.strategies.trend_following import ASSETS

    rng = np.random.default_rng(8)
    dates = pd.bdate_range("2016-01-04", "2017-12-29")
    frames = []
    for s in ASSETS:
        close = 100 * np.cumprod(1 + rng.normal(0.0004, 0.01, len(dates)))
        frames.append(pd.DataFrame({"symbol": s, "date": dates.date, "open": close,
                                    "high": close, "low": close, "close": close,
                                    "volume": 1.0}))  # fmt: skip
    settings = Settings(_env_file=None, data_dir=tmp_path / "data")
    con = connect(settings.duckdb_path)
    replace_symbols(con, pd.concat(frames))
    replace_sessions(con, pd.DataFrame({"date": dates.date, "open": dates + pd.Timedelta("9h30min"),
                                        "close": dates + pd.Timedelta("16h")}))  # fmt: skip
    con.close()
    monkeypatch.setattr(run_mod, "get_settings", lambda: settings)
    monkeypatch.setattr(run_mod, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(sys, "argv", ["run", "--strategy", "trend_following", "--end",
                                      "2017-12-29"])  # fmt: skip
    assert run_mod.main() == 0

    out = tmp_path / "research/results/trend_following_assets8_2016-01-01_2017-12-29"
    equity = pd.read_csv(out / "equity.csv", index_col=0, parse_dates=True)
    bar253 = dates[252]
    first_end = max(d for d in dates if d.month == bar253.month and d.year == bar253.year)
    assert equity.index[0] == first_end  # first possible decision: a month end
    metrics = pd.read_csv(out / "metrics.csv", index_col=0)
    assert {"equal_weight_monthly_after_costs", "sixty_forty_after_costs"} <= set(metrics.columns)
    fills = pd.read_csv(out / "fills.csv", parse_dates=["date"])
    month_starts = {(d.year, d.month) for d in fills["date"]}
    assert len(fills["date"].dt.date.unique()) == len(month_starts)  # trades once a month
