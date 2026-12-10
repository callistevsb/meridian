from datetime import date

import pandas as pd

from backend.data.bars import connect
from backend.data.intraday import (
    fetch_5m_bars,
    load_5m,
    normalize_5m,
    replace_5m,
    year_chunks,
)


def _raw(symbol: str, utc_times: list[str]) -> pd.DataFrame:
    rows = [
        {"symbol": symbol, "timestamp": pd.Timestamp(t, tz="UTC"), "open": 100 + i,
         "high": 101 + i, "low": 99 + i, "close": 100.5 + i, "volume": 10.0,
         "trade_count": 1.0, "vwap": 100.0}
        for i, t in enumerate(utc_times)
    ]  # fmt: skip
    return pd.DataFrame(rows).set_index(["symbol", "timestamp"])


class FakeClient:
    def __init__(self, raw):
        self.raw, self.requests = raw, []

    def get_stock_bars(self, request):
        self.requests.append(request)
        return type("BarSet", (), {"df": self.raw})()


SESSIONS = pd.DataFrame(
    {
        "date": [date(2024, 1, 2), date(2024, 7, 1), date(2024, 7, 3)],
        "open": pd.to_datetime(["2024-01-02 09:30", "2024-07-01 09:30", "2024-07-03 09:30"]),
        "close": pd.to_datetime(["2024-01-02 16:00", "2024-07-01 16:00", "2024-07-03 13:00"]),
    }
)


def test_early_close_day_ends_with_the_1255_bar():
    raw = _raw("SPY", ["2024-07-03 16:55", "2024-07-03 17:00", "2024-07-03 19:00"])
    df = normalize_5m(raw, SESSIONS)  # 12:55 kept; 13:00 and 15:00 after-hours dropped
    assert [str(t) for t in df["ts"]] == ["2024-07-03 12:55:00"]


def test_bars_on_non_trading_days_are_dropped():
    assert normalize_5m(_raw("SPY", ["2024-07-04 14:30"]), SESSIONS).empty


def test_normalize_keeps_regular_session_in_eastern_time_across_dst():
    raw = _raw(
        "SPY",
        [
            "2024-01-02 14:25",  # 09:25 ET (winter): pre-market, dropped
            "2024-01-02 14:30",  # 09:30 ET: first bar
            "2024-01-02 20:55",  # 15:55 ET: last bar
            "2024-01-02 21:00",  # 16:00 ET: after hours, dropped
            "2024-07-01 13:30",  # 09:30 ET (summer, UTC-4)
        ],
    )
    df = normalize_5m(raw, SESSIONS)
    assert [str(t) for t in df["ts"]] == [
        "2024-01-02 09:30:00", "2024-01-02 15:55:00", "2024-07-01 09:30:00",
    ]  # fmt: skip


def test_fetch_requests_adjusted_sip_5_minute_bars_by_year():
    from alpaca.data.enums import Adjustment, DataFeed

    client = FakeClient(_raw("SPY", ["2024-01-02 14:30"]))
    df = fetch_5m_bars(client, ["SPY"], SESSIONS, date(2022, 6, 1), date(2024, 2, 1))
    assert len(client.requests) == 3  # 2022, 2023, 2024
    r = client.requests[0]
    assert r.adjustment == Adjustment.ALL and r.feed == DataFeed.SIP
    assert r.timeframe.amount_value == 5
    assert len(df) == 1  # identical bars from each chunk de-duplicated


def test_year_chunks():
    assert year_chunks(date(2023, 11, 1), date(2024, 1, 5)) == [
        (date(2023, 11, 1), date(2023, 12, 31)), (date(2024, 1, 1), date(2024, 1, 5)),
    ]  # fmt: skip


def test_replace_and_load_round_trip(tmp_path):
    con = connect(tmp_path / "t.duckdb")
    raw = _raw("SPY", ["2024-01-02 14:30", "2024-01-02 14:35", "2024-07-01 13:30"])
    bars = normalize_5m(raw, SESSIONS)
    replace_5m(con, bars)
    replace_5m(con, bars)
    df = load_5m(con, "SPY", date(2024, 1, 2), date(2024, 1, 2))
    assert len(df) == 2 and str(df.index[0]) == "2024-01-02 09:30:00"
    assert list(df.columns) == ["open", "high", "low", "close", "volume"]
