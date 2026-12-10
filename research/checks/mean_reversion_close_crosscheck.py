"""Independent re-implementation of close-entry Mean Reversion, to cross-check the engine.

Written from the rules in research/mean-reversion-close.md only. It shares nothing
with backend/backtest or backend/strategies: the 3:45 prices come from its own SQL
query on the 5-minute table, and it has its own RSI, SMA, day loop and portfolio
accounting. It must reproduce the engine's trade list and final equity exactly.

    uv run python research/checks/mean_reversion_close_crosscheck.py
"""

import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from backend.config import get_settings  # noqa: E402
from backend.data.bars import connect, load_bars  # noqa: E402

ETFS = "SPY QQQ IWM DIA XLK XLF XLE XLV XLY XLP XLI XLB XLU XLRE".split()
START, END, SLIP = "2016-01-01", "2021-12-31", 5 / 10_000
RESULTS = ROOT / "research/results/mean_reversion_close_etf14_2016-01-01_2021-12-31"

# Last 5-minute bar that ends by 15 minutes before that session's close.
SIGNAL_SQL = """
SELECT b.symbol, s.date, arg_max(b.close, b.ts) AS price
FROM bars_5m b JOIN sessions s ON CAST(b.ts AS DATE) = s.date
WHERE b.ts + INTERVAL 5 MINUTE <= s.close - INTERVAL 15 MINUTE
  AND s.date BETWEEN ? AND ?
GROUP BY b.symbol, s.date
"""


def wilder_averages(close: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Average gain/loss of RSI(2) after each close (NaN until 2 changes are seen)."""
    ag, al = np.full(len(close), np.nan), np.full(len(close), np.nan)
    ch = np.diff(close)
    g, lo = np.maximum(ch, 0), np.maximum(-ch, 0)
    ag[2], al[2] = g[:2].mean(), lo[:2].mean()
    for k in range(3, len(close)):
        ag[k], al[k] = (ag[k - 1] + g[k - 1]) / 2, (al[k - 1] + lo[k - 1]) / 2
    return ag, al


def rsi_from(ag: float, al: float) -> float:
    if al == 0:
        return 50.0 if ag == 0 else 100.0
    return 100 - 100 / (1 + ag / al)


def main() -> int:
    con = connect(get_settings().duckdb_path)
    data = {s: load_bars(con, s, START, END) for s in ETFS}
    dates = data["SPY"].index
    assert all(df.index.equals(dates) for df in data.values()), "calendars differ"
    c = pd.DataFrame({s: df["close"] for s, df in data.items()})
    sig = con.execute(SIGNAL_SQL, [START, END]).df()
    sig["date"] = pd.to_datetime(sig["date"])
    p345 = sig.pivot(index="date", columns="symbol", values="price").reindex(dates)[ETFS]
    avgs = {s: wilder_averages(c[s].to_numpy()) for s in ETFS}

    start = 199  # day 200: 199 stored closes + the 3:45 price = first SMA(200)
    cash = 100_000.0
    shares, held = dict.fromkeys(ETFS, 0), dict.fromkeys(ETFS, -1)  # held: closes since entry
    open_trades, trades = {}, []
    missing_345 = 0
    for t in range(start, len(dates)):
        # --- 3:45: provisional indicators and decisions.
        price = {s: p345[s].iloc[t] for s in ETFS}
        avail = [s for s in ETFS if not np.isnan(price[s])]
        missing_345 += len(ETFS) - len(avail)
        last = {s: price[s] if s in avail else c[s].iloc[t - 1] for s in ETFS}
        equity = cash + sum(q * last[s] for s, q in shares.items() if q)
        rsi, sma = {}, {}
        for s in avail:
            ag, al = avgs[s][0][t - 1], avgs[s][1][t - 1]
            ch = price[s] - c[s].iloc[t - 1]
            rsi[s] = rsi_from((ag + max(ch, 0)) / 2, (al + max(-ch, 0)) / 2)
            sma[s] = (c[s].iloc[t - 199 : t].sum() + price[s]) / 200
        exits = [s for s in avail if shares[s] and (rsi[s] > 70 or held[s] + 1 >= 10)]
        n_held = sum(1 for s in ETFS if shares[s])
        cands = sorted(
            (rsi[s], s) for s in avail if not shares[s] and price[s] > sma[s] and rsi[s] < 10
        )
        buys = sorted(s for _, s in cands[: max(0, 5 - (n_held - len(exits)))])
        want = {s: math.floor(0.2 * equity / (price[s] * (1 + SLIP))) for s in buys}

        # --- Closing auction: sells, then buys (alphabetical), at the official close.
        for s in exits:
            px = c[s].iloc[t] * (1 - SLIP)
            cash += shares[s] * px
            entry = open_trades.pop(s)
            trades.append((s, entry[0], dates[t], shares[s]))
            shares[s], held[s] = 0, -1
        for s in buys:
            px = c[s].iloc[t] * (1 + SLIP)
            qty = min(want[s], math.floor(cash / px))
            if qty > 0:
                cash -= qty * px
                shares[s] = qty
                open_trades[s] = (dates[t],)
        # --- After the close: count holding days (a position bought today is day 0).
        for s in ETFS:
            held[s] = held[s] + 1 if shares[s] else -1

    final = cash + sum(q * c[s].iloc[-1] for s, q in shares.items())
    closed = pd.DataFrame(trades, columns=["symbol", "entry_date", "exit_date", "qty"])

    eng = pd.read_csv(RESULTS / "trades.csv", parse_dates=["entry_date", "exit_date"])
    eng_closed = eng[eng["status"] == "closed"].copy()
    for col in ("entry_date", "exit_date"):
        eng_closed[col] = eng_closed[col].dt.normalize()
    key = ["symbol", "entry_date", "exit_date", "qty"]
    a = closed[key].sort_values(key).reset_index(drop=True)
    b = eng_closed[key].sort_values(key).reset_index(drop=True)
    eng_final = pd.read_csv(RESULTS / "equity.csv")["equity"].iloc[-1]
    print(f"symbol-days without a 3:45 price: {missing_345}")
    print(f"closed trades: independent {len(a)}, engine {len(b)}; open at end: "
          f"{len(open_trades)} vs {int((eng['status'] == 'open').sum())}")  # fmt: skip
    print(f"final equity:  independent ${final:,.2f}, engine ${eng_final:,.2f}")
    same = a.equals(b) and abs(final - eng_final) < 0.01
    if not same and len(a) and len(b):
        diff = a.merge(b, how="outer", indicator=True).query("_merge != 'both'")
        print(diff.head(10).to_string())
    print("MATCH" if same else "MISMATCH")
    return 0 if same else 1


if __name__ == "__main__":
    raise SystemExit(main())
