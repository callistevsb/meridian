"""Download daily bars for the watchlist: python -m backend.scripts.download_bars

Re-downloads full adjusted history each run (see backend/data/bars.py for why).
"""

import argparse

from backend.config import get_settings
from backend.data.alpaca_client import MissingKeysError, data_client
from backend.data.bars import DEFAULT_START, WATCHLIST, connect, fetch_daily_bars, replace_symbols


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("symbols", nargs="*", default=WATCHLIST)
    args = parser.parse_args()

    try:
        client = data_client()
    except MissingKeysError as e:
        print(e)
        return 1

    settings = get_settings()
    bars = fetch_daily_bars(client, args.symbols, DEFAULT_START)
    con = connect(settings.duckdb_path)
    written = replace_symbols(con, bars)

    print(f"Wrote {written:,} bars to {settings.duckdb_path}")
    summary = con.execute(
        "SELECT symbol, count(*) AS bars, min(date) AS first, max(date) AS last "
        "FROM bars GROUP BY symbol ORDER BY symbol"
    ).df()
    print(summary.to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
