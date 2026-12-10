"""Independent re-implementation of Mean Reversion, to cross-check the engine.

Written from the rules in research/mean-reversion.md only. It shares nothing with
backend/backtest or backend/strategies except the data loader: its own RSI, SMA,
signal loop and portfolio accounting. It must reproduce the engine's trade list
and final equity exactly.

    uv run python research/checks/mean_reversion_crosscheck.py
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
RESULTS = ROOT / "research/results/mean_reversion_etf14_2016-01-01_2021-12-31"


def wilder_rsi2(close: np.ndarray) -> np.ndarray:
    """RSI(2), Wilder: seed with the mean of the first 2 changes, then avg = (avg + x) / 2."""
    out = np.full(len(close), np.nan)
    ch = np.diff(close)
    g, lo = np.maximum(ch, 0), np.maximum(-ch, 0)

    def rsi(ag: float, al: float) -> float:
        return 100.0 if al == 0 else 100 - 100 / (1 + ag / al)

    ag, al = g[:2].mean(), lo[:2].mean()
    out[2] = rsi(ag, al)
    for k in range(2, len(ch)):
        ag, al = (ag + g[k]) / 2, (al + lo[k]) / 2
        out[k + 1] = rsi(ag, al)
    return out


def main() -> int:
    con = connect(get_settings().duckdb_path)
    data = {s: load_bars(con, s, START, END) for s in ETFS}
    dates = data["SPY"].index
    assert all(df.index.equals(dates) for df in data.values()), "calendars differ"
    o = pd.DataFrame({s: df["open"] for s, df in data.items()})
    c = pd.DataFrame({s: df["close"] for s, df in data.items()})
    sma = c.rolling(200).mean()
    rsi = pd.DataFrame({s: wilder_rsi2(c[s].to_numpy()) for s in ETFS}, index=dates)

    start = 199  # bar 200: first possible decision
    cash, shares, held = 100_000.0, dict.fromkeys(ETFS, 0), dict.fromkeys(ETFS, 0)
    orders: dict[str, str] = {}  # decided at the close, filled next open
    open_trades, trades = {}, []
    for t in range(start, len(dates)):
        # Next-open fills: sells first, then buys in alphabetical order.
        if orders:
            eq_open = cash + sum(q * o[s].iloc[t] for s, q in shares.items() if q)
            for s in sorted(k for k, v in orders.items() if v == "sell"):
                px = o[s].iloc[t] * (1 - SLIP)
                cash += shares[s] * px
                e = open_trades.pop(s)
                trades.append((s, e[0], e[1], dates[t], px, shares[s]))
                shares[s] = 0
            for s in sorted(k for k, v in orders.items() if v == "buy"):
                px = o[s].iloc[t] * (1 + SLIP)
                qty = math.floor(min(0.2 * eq_open / px, cash / px))
                if qty > 0:
                    cash -= qty * px
                    shares[s] = qty
                    open_trades[s] = (dates[t], px)
            orders = {}
        # Decisions at the close.
        for s in ETFS:
            held[s] = held[s] + 1 if shares[s] else 0
        exits = [s for s in ETFS if shares[s] and (rsi[s].iloc[t] > 70 or held[s] >= 10)]
        keep = sum(1 for s in ETFS if shares[s]) - len(exits)
        cands = sorted(
            (rsi[s].iloc[t], s)
            for s in ETFS
            if not shares[s] and c[s].iloc[t] > sma[s].iloc[t] and rsi[s].iloc[t] < 10
        )
        if t < len(dates) - 1:
            orders = {s: "sell" for s in exits} | {s: "buy" for _, s in cands[: 5 - keep]}

    final = cash + sum(q * c[s].iloc[-1] for s, q in shares.items())
    closed = pd.DataFrame(trades, columns=["symbol", "entry_date", "entry_price", "exit_date",
                                           "exit_price", "qty"])  # fmt: skip

    eng = pd.read_csv(RESULTS / "trades.csv", parse_dates=["entry_date", "exit_date"])
    eng_closed = eng[eng["status"] == "closed"]
    key = ["symbol", "entry_date", "exit_date", "qty"]
    a = closed[key].sort_values(key).reset_index(drop=True)
    b = eng_closed[key].sort_values(key).reset_index(drop=True)
    eng_final = pd.read_csv(RESULTS / "equity.csv")["equity"].iloc[-1]
    print(f"closed trades: independent {len(a)}, engine {len(b)}; open at end: "
          f"{len(open_trades)} vs {int((eng['status'] == 'open').sum())}")  # fmt: skip
    print(f"final equity:  independent ${final:,.2f}, engine ${eng_final:,.2f}")
    same = a.equals(b) and abs(final - eng_final) < 0.01
    print("MATCH" if same else "MISMATCH")
    return 0 if same else 1


if __name__ == "__main__":
    raise SystemExit(main())
