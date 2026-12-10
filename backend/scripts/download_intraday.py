"""Download 5-minute bars: python -m backend.scripts.download_intraday [SYMBOLS]

Defaults to SPY and QQQ from 2016. Re-downloads full adjusted history each run.
"""

import argparse

from backend.config import get_settings
from backend.data.alpaca_client import MissingKeysError, data_client
from backend.data.bars import connect
from backend.data.intraday import DEFAULT_START, INTRADAY_SYMBOLS, fetch_5m_bars, replace_5m


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("symbols", nargs="*", default=INTRADAY_SYMBOLS)
    args = parser.parse_args()
    try:
        client = data_client()
    except MissingKeysError as e:
        print(e)
        return 1
    settings = get_settings()
    bars = fetch_5m_bars(client, args.symbols, DEFAULT_START)
    con = connect(settings.duckdb_path)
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
