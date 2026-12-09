from datetime import date

import pandas as pd
import pytest

from backend.data.bars import connect, fetch_daily_bars, load_bars, normalize, replace_symbols


def _raw(symbol: str, days: list[str], base: float = 100.0) -> pd.DataFrame:
    """Mimic alpaca-py's BarSet.df: (symbol, timestamp) index, UTC timestamps at 05:00."""
    rows = []
    for i, d in enumerate(days):
        p = base + i
        rows.append(
            {
                "symbol": symbol,
                "timestamp": pd.Timestamp(f"{d} 05:00", tz="UTC"),
                "open": p,
                "high": p + 1,
                "low": p - 1,
                "close": p + 0.5,
                "volume": 1000.0,
                "trade_count": 10.0,
                "vwap": p,
            }
        )
    return pd.DataFrame(rows).set_index(["symbol", "timestamp"])


class FakeClient:
    def __init__(self, raw):
        self.raw = raw
        self.request = None

    def get_stock_bars(self, request):
        self.request = request
        return type("BarSet", (), {"df": self.raw})()


def test_normalize_uses_eastern_trading_date():
    df = normalize(_raw("SPY", ["2024-01-02", "2024-01-03"]))
    assert list(df.columns) == ["symbol", "date", "open", "high", "low", "close", "volume"]
    # 05:00 UTC is midnight ET, so the trading date must not shift.
    assert list(df["date"]) == [date(2024, 1, 2), date(2024, 1, 3)]


def test_fetch_requests_adjusted_daily_bars():
    from alpaca.data.enums import Adjustment

    client = FakeClient(_raw("SPY", ["2024-01-02"]))
    fetch_daily_bars(client, ["SPY"], date(2016, 1, 1), date(2024, 2, 1))
    assert client.request.adjustment == Adjustment.ALL


def test_replace_is_idempotent_and_replaces_history(tmp_path):
    con = connect(tmp_path / "t.duckdb")
    first = normalize(_raw("SPY", ["2024-01-02", "2024-01-03"], base=100))
    replace_symbols(con, first)
    replace_symbols(con, first)
    assert con.execute("SELECT count(*) FROM bars").fetchone()[0] == 2

    # A refresh with re-adjusted prices replaces the old values entirely.
    refreshed = normalize(_raw("SPY", ["2024-01-02", "2024-01-03", "2024-01-04"], base=50))
    replace_symbols(con, refreshed)
    out = load_bars(con, "SPY")
    assert len(out) == 3
    assert out["open"].iloc[0] == 50


def test_replace_leaves_other_symbols_alone(tmp_path):
    con = connect(tmp_path / "t.duckdb")
    replace_symbols(con, normalize(_raw("SPY", ["2024-01-02"])))
    replace_symbols(con, normalize(_raw("AAPL", ["2024-01-02"])))
    assert len(load_bars(con, "SPY")) == 1
    assert len(load_bars(con, "AAPL")) == 1


def test_load_bars_filters_dates(tmp_path):
    con = connect(tmp_path / "t.duckdb")
    replace_symbols(con, normalize(_raw("SPY", ["2024-01-02", "2024-01-03", "2024-01-04"])))
    out = load_bars(con, "SPY", start=date(2024, 1, 3), end=date(2024, 1, 3))
    assert list(out.index) == [pd.Timestamp("2024-01-03")]


def test_duplicate_rows_rejected():
    raw = pd.concat([_raw("SPY", ["2024-01-02"]), _raw("SPY", ["2024-01-02"])])
    with pytest.raises(ValueError):
        normalize(raw)
