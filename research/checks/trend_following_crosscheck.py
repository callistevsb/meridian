"""Independent re-implementation of cross-asset trend following, to cross-check the engine.

Written from the rules in research/trend-following-cross-asset.md only. It shares
nothing with backend/backtest or backend/strategies except the data loader: month
ends come from its own SQL on the sessions table, and it has its own 12-month
return, monthly rebalance and portfolio accounting. It must reproduce the
engine's round trips and final equity exactly.

    uv run python research/checks/trend_following_crosscheck.py
"""

import math
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from backend.config import get_settings  # noqa: E402
from backend.data.bars import connect, load_bars  # noqa: E402

ETFS = "SPY EFA EEM IEF TLT GLD DBC VNQ".split()
START, END, SLIP, W = "2016-01-01", "2021-12-31", 5 / 10_000, 1 / 8
RESULTS = ROOT / "research/results/trend_following_assets8_2016-01-01_2021-12-31"


def main() -> int:
    con = connect(get_settings().duckdb_path)
    data = {s: load_bars(con, s, START, END) for s in ETFS}
    dates = data["SPY"].index
    assert all(df.index.equals(dates) for df in data.values()), "calendars differ"
    o = pd.DataFrame({s: df["open"] for s, df in data.items()})
    c = pd.DataFrame({s: df["close"] for s, df in data.items()})
    ends = {
        pd.Timestamp(d)
        for (d,) in con.execute(
            "SELECT max(date) FROM sessions GROUP BY year(date), month(date)"
        ).fetchall()
    }
    first = next(t for t in range(252, len(dates)) if dates[t] in ends)
    print(f"first decision: {dates[first].date()} (bar {first + 1})")

    cash, shares = 100_000.0, dict.fromkeys(ETFS, 0)
    targets: dict[str, float] = {}
    open_since, trades = {}, []
    for t in range(first, len(dates)):
        if targets:  # fill last month end's decisions at this open
            eq = cash + sum(q * o[s].iloc[t] for s, q in shares.items() if q)
            for s in ETFS:  # sells first, alphabetical
                px = o[s].iloc[t]
                keep = math.floor(targets[s] * eq / px)
                if shares[s] > keep:
                    q = shares[s] - keep
                    cash += q * px * (1 - SLIP)
                    shares[s] = keep
                    if keep == 0:
                        trades.append((s, open_since.pop(s), dates[t]))
            for s in ETFS:  # then buys
                px = o[s].iloc[t]
                if targets[s] == 0 or shares[s] * px > targets[s] * eq:
                    continue
                q = math.floor(min((targets[s] * eq - shares[s] * px) / (px * (1 + SLIP)),
                                   cash / (px * (1 + SLIP))))  # fmt: skip
                if q > 0:
                    if shares[s] == 0:
                        open_since[s] = dates[t]
                    cash -= q * px * (1 + SLIP)
                    shares[s] += q
            targets = {}
        if dates[t] in ends and t < len(dates) - 1:
            targets = {s: W if c[s].iloc[t] / c[s].iloc[t - 252] - 1 > 0 else 0.0 for s in ETFS}

    final = cash + sum(q * c[s].iloc[-1] for s, q in shares.items())
    mine = pd.DataFrame(trades, columns=["symbol", "entry_date", "exit_date"])
    eng = pd.read_csv(RESULTS / "trades.csv", parse_dates=["entry_date", "exit_date"])
    eng_closed = eng[eng["status"] == "closed"]
    key = ["symbol", "entry_date", "exit_date"]
    a = mine[key].sort_values(key).reset_index(drop=True)
    b = eng_closed[key].sort_values(key).reset_index(drop=True)
    eng_final = pd.read_csv(RESULTS / "equity.csv")["equity"].iloc[-1]
    print(f"closed trades: independent {len(a)}, engine {len(b)}; open at end: "
          f"{len(open_since)} vs {int((eng['status'] == 'open').sum())}")  # fmt: skip
    print(f"final equity:  independent ${final:,.2f}, engine ${eng_final:,.2f}")
    same = a.equals(b) and abs(final - eng_final) < 0.01
    print("MATCH" if same else "MISMATCH")
    return 0 if same else 1


if __name__ == "__main__":
    raise SystemExit(main())
