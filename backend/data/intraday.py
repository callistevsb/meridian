"""5-minute bar download and storage in DuckDB (table `bars_5m`).

Design notes
- Full-market (SIP) feed, split- and dividend-adjusted, like the daily bars. The
  free plan serves SIP history except the last 15 minutes; we stop a day back.
- Regular session only, using Alpaca's market calendar: a bar is kept if it
  starts at or after the day's open and ends by the day's close. Early-close days
  (13:00, e.g. Christmas Eve) end with the 12:55 bar; SIP data contains
  after-hours trades on those days, which a fixed 16:00 cut would keep. The
  calendar is stored in table `sessions`.
- Timestamps are stored as naive US/Eastern times of the bar's START, so
  "09:30" is the first bar of the day in every season (no DST confusion).
- Downloads one calendar year per request and replaces each symbol's full
  history on refresh, for the same adjustment reason as daily bars.
"""

from datetime import UTC, date, datetime, time, timedelta

import duckdb
import pandas as pd
from alpaca.data.enums import Adjustment, DataFeed
from alpaca.data.requests import StockBarsRequest
from alpaca.data.timeframe import TimeFrame, TimeFrameUnit

INTRADAY_SYMBOLS = ["SPY", "QQQ"]
DEFAULT_START = date(2016, 1, 1)
BAR = timedelta(minutes=5)
COLUMNS = ["symbol", "ts", "open", "high", "low", "close", "volume"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS bars_5m (
    symbol  VARCHAR   NOT NULL,
    ts      TIMESTAMP NOT NULL,  -- bar start, US/Eastern, naive
    open    DOUBLE    NOT NULL,
    high    DOUBLE    NOT NULL,
    low     DOUBLE    NOT NULL,
    close   DOUBLE    NOT NULL,
    volume  DOUBLE    NOT NULL,
    PRIMARY KEY (symbol, ts)
);
CREATE TABLE IF NOT EXISTS sessions (
    date   DATE      PRIMARY KEY,
    open   TIMESTAMP NOT NULL,  -- US/Eastern, naive
    close  TIMESTAMP NOT NULL
);
"""


def year_chunks(start: date, end: date) -> list[tuple[date, date]]:
    out, s = [], start
    while s <= end:
        e = min(date(s.year, 12, 31), end)
        out.append((s, e))
        s = e + timedelta(days=1)
    return out


def fetch_calendar(trading_client, start: date, end: date) -> pd.DataFrame:
    """Market calendar: one row per trading day with its open and close (ET, naive)."""
    from alpaca.trading.requests import GetCalendarRequest

    cal = trading_client.get_calendar(GetCalendarRequest(start=start, end=end))
    return pd.DataFrame(
        {
            "date": [c.date for c in cal],
            "open": [c.open for c in cal],
            "close": [c.close for c in cal],
        }
    )


def fetch_5m_bars(
    client, symbols: list[str], sessions: pd.DataFrame, start: date, end: date | None = None
) -> pd.DataFrame:
    end = end or (datetime.now(UTC) - timedelta(days=1)).date()
    frames = []
    for s, e in year_chunks(start, end):
        request = StockBarsRequest(
            symbol_or_symbols=symbols,
            timeframe=TimeFrame(5, TimeFrameUnit.Minute),
            start=datetime.combine(s, time.min, UTC),
            end=datetime.combine(e + timedelta(days=1), time.min, UTC),
            adjustment=Adjustment.ALL,
            feed=DataFeed.SIP,
        )
        frames.append(normalize_5m(client.get_stock_bars(request).df, sessions))
    df = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=COLUMNS)
    return df.drop_duplicates(["symbol", "ts"]).sort_values(["symbol", "ts"]).reset_index(drop=True)


def normalize_5m(raw: pd.DataFrame, sessions: pd.DataFrame) -> pd.DataFrame:
    """alpaca-py's (symbol, timestamp UTC) frame -> flat rows, ET naive, regular session.

    `sessions`: columns date, open, close (ET naive). Bars on non-trading days are dropped.
    """
    if raw.empty:
        return pd.DataFrame(columns=COLUMNS)
    df = raw.reset_index()
    et = pd.to_datetime(df["timestamp"], utc=True).dt.tz_convert("America/New_York")
    df["ts"] = et.dt.tz_localize(None)
    df["date"] = df["ts"].dt.date
    cal = sessions.assign(date=pd.to_datetime(sessions["date"]).dt.date)
    df = df.merge(cal.rename(columns={"open": "s_open", "close": "s_close"}), on="date")
    df = df[
        (df["ts"] >= pd.to_datetime(df["s_open"]))
        & (df["ts"] + BAR <= pd.to_datetime(df["s_close"]))
    ]
    return df[COLUMNS].sort_values(["symbol", "ts"]).reset_index(drop=True)


def replace_sessions(con: duckdb.DuckDBPyConnection, sessions: pd.DataFrame) -> None:
    connect_5m(con)
    con.execute("DELETE FROM sessions")
    con.register("incoming", sessions)
    con.execute("INSERT INTO sessions SELECT date, open, close FROM incoming")
    con.unregister("incoming")


def connect_5m(con: duckdb.DuckDBPyConnection) -> duckdb.DuckDBPyConnection:
    con.execute(SCHEMA)
    return con


def replace_5m(con: duckdb.DuckDBPyConnection, bars: pd.DataFrame) -> int:
    if bars.empty:
        return 0
    connect_5m(con)
    symbols = sorted(bars["symbol"].unique())
    con.execute("BEGIN")
    try:
        con.execute("DELETE FROM bars_5m WHERE symbol IN (SELECT unnest(?))", [symbols])
        con.register("incoming", bars)
        con.execute(f"INSERT INTO bars_5m SELECT {', '.join(COLUMNS)} FROM incoming")
        con.unregister("incoming")
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    return len(bars)


def load_5m(
    con: duckdb.DuckDBPyConnection,
    symbol: str,
    start: date | None = None,
    end: date | None = None,
) -> pd.DataFrame:
    """One symbol's 5-minute bars, indexed by ET bar-start time (oldest first)."""
    query = "SELECT ts, open, high, low, close, volume FROM bars_5m WHERE symbol = ?"
    params: list = [symbol]
    if start:
        query += " AND ts >= ?"
        params.append(datetime.combine(start, time.min))
    if end:
        query += " AND ts < ?"
        params.append(datetime.combine(end + timedelta(days=1), time.min))
    df = con.execute(query + " ORDER BY ts", params).df()
    df["ts"] = pd.to_datetime(df["ts"])
    return df.set_index("ts")


def load_sessions(con: duckdb.DuckDBPyConnection) -> dict[date, datetime]:
    """Market calendar: trading date -> session close (ET, naive)."""
    connect_5m(con)
    df = con.execute("SELECT date, close FROM sessions").df()
    return {
        pd.Timestamp(d).date(): pd.Timestamp(c).to_pydatetime()
        for d, c in zip(df["date"], df["close"], strict=True)
    }
