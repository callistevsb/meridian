"""Daily bar download and storage in DuckDB.

Design notes
- Prices are split- AND dividend-adjusted (adjustment="all"), so buy-and-hold
  returns include dividends, like a total-return series.
- Adjusted history changes every time a new dividend or split happens, so a
  refresh re-downloads each symbol's full history and replaces it. Appending only
  new days would mix old and new adjustment bases. Daily data is small
  (~2,500 rows per symbol for 10 years), so this costs nothing.
- Dates are stored as the US/Eastern trading date, not a UTC timestamp.
"""

from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import duckdb
import pandas as pd
from alpaca.data.enums import Adjustment, DataFeed
from alpaca.data.requests import StockBarsRequest
from alpaca.data.timeframe import TimeFrame

WATCHLIST = ["NVDA", "AAPL", "MSFT", "TSLA", "AMZN", "META", "ASML", "SPY"]
DEFAULT_START = date(2016, 1, 1)
COLUMNS = ["symbol", "date", "open", "high", "low", "close", "volume"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS bars (
    symbol  VARCHAR NOT NULL,
    date    DATE    NOT NULL,
    open    DOUBLE  NOT NULL,
    high    DOUBLE  NOT NULL,
    low     DOUBLE  NOT NULL,
    close   DOUBLE  NOT NULL,
    volume  DOUBLE  NOT NULL,
    PRIMARY KEY (symbol, date)
)
"""


def fetch_daily_bars(
    client, symbols: list[str], start: date, end: date | None = None
) -> pd.DataFrame:
    """Download adjusted daily bars and return a flat DataFrame with COLUMNS."""
    # The free plan serves full-market (SIP) history except the last 15 minutes,
    # so stop the request a day back.
    end_dt = (
        datetime.combine(end, datetime.min.time(), UTC)
        if end
        else datetime.now(UTC) - timedelta(days=1)
    )
    request = StockBarsRequest(
        symbol_or_symbols=symbols,
        timeframe=TimeFrame.Day,
        start=datetime.combine(start, datetime.min.time(), UTC),
        end=end_dt,
        adjustment=Adjustment.ALL,
        feed=DataFeed.SIP,
    )
    raw = client.get_stock_bars(request).df
    return normalize(raw)


def normalize(raw: pd.DataFrame) -> pd.DataFrame:
    """Turn alpaca-py's (symbol, timestamp)-indexed frame into flat rows."""
    if raw.empty:
        return pd.DataFrame(columns=COLUMNS)
    df = raw.reset_index()
    ts = pd.to_datetime(df["timestamp"], utc=True)
    df["date"] = ts.dt.tz_convert("America/New_York").dt.date
    df = df[COLUMNS].sort_values(["symbol", "date"]).reset_index(drop=True)
    if df.duplicated(["symbol", "date"]).any():
        raise ValueError("Duplicate (symbol, date) rows in downloaded bars")
    return df


def connect(db_path: Path) -> duckdb.DuckDBPyConnection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(db_path))
    con.execute(SCHEMA)
    return con


def replace_symbols(con: duckdb.DuckDBPyConnection, bars: pd.DataFrame) -> int:
    """Replace stored history for every symbol present in `bars`. Returns rows written."""
    if bars.empty:
        return 0
    symbols = sorted(bars["symbol"].unique())
    con.execute("BEGIN")
    try:
        con.execute("DELETE FROM bars WHERE symbol IN (SELECT unnest(?))", [symbols])
        con.register("incoming", bars)
        con.execute(f"INSERT INTO bars SELECT {', '.join(COLUMNS)} FROM incoming")
        con.unregister("incoming")
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    return len(bars)


def load_bars(
    con: duckdb.DuckDBPyConnection,
    symbol: str,
    start: date | None = None,
    end: date | None = None,
) -> pd.DataFrame:
    """Load one symbol's bars as a DataFrame indexed by date (oldest first)."""
    query = "SELECT date, open, high, low, close, volume FROM bars WHERE symbol = ?"
    params: list = [symbol]
    if start:
        query += " AND date >= ?"
        params.append(start)
    if end:
        query += " AND date <= ?"
        params.append(end)
    df = con.execute(query + " ORDER BY date", params).df()
    df["date"] = pd.to_datetime(df["date"])
    return df.set_index("date")
