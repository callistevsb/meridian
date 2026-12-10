"""Download 5-minute bars: python -m backend.scripts.download_intraday [SYMBOLS]

Defaults to SPY and QQQ from 2016. Re-downloads full adjusted history each run.
"""

import argparse
from datetime import UTC, datetime, timedelta

from backend.config import get_settings
from backend.data.alpaca_client import MissingKeysError, data_client, trading_client
from backend.data.bars import connect
from backend.data.intraday import (
    DEFAULT_START,
    INTRADAY_SYMBOLS,
    fetch_5m_bars,
    fetch_calendar,
    replace_5m,
    replace_sessions,
)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("symbols", nargs="*", default=INTRADAY_SYMBOLS)
    args = parser.parse_args()
    try:
        client, trading = data_client(), trading_client()
    except MissingKeysError as e:
        print(e)
        return 1
    settings = get_settings()
    end = (datetime.now(UTC) - timedelta(days=1)).date()
    sessions = fetch_calendar(trading, DEFAULT_START, end)  # read-only calendar request
    bars = fetch_5m_bars(client, args.symbols, sessions, DEFAULT_START, end)
    con = connect(settings.duckdb_path)
    replace_sessions(con, sessions)
    written = replace_5m(con, bars)
    print(f"Wrote {written:,} 5-minute bars to {settings.duckdb_path}")
    print(
        con.execute(
            "SELECT symbol, count(*) AS bars, count(DISTINCT ts::DATE) AS sessions, "
            "min(ts) AS first, max(ts) AS last FROM bars_5m GROUP BY symbol ORDER BY symbol"
        )
        .df()
        .to_string(index=False)
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
