"""Independent re-implementation of the Opening Range Breakout, to cross-check
the engine (including its new short-selling code).

Written from the rules in research/opening-range-breakout.md only. Shares
nothing with backend/backtest or backend/strategies except the data loaders: its
own range, signal, stop, sizing and long/short cash accounting. It must
reproduce the engine's trade list and final equity.

    uv run python research/checks/orb_crosscheck.py [slippage_bps]
"""

import math
import sys
from datetime import time, timedelta
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from backend.config import get_settings  # noqa: E402
from backend.data.bars import connect  # noqa: E402
from backend.data.intraday import load_5m, load_sessions  # noqa: E402

SYMS = ["QQQ", "SPY"]  # alphabetical: the engine's fill order within a timestamp
START, END = pd.Timestamp("2016-01-01"), pd.Timestamp("2021-12-31")
RESULTS = ROOT / "research/results/opening_range_breakout_SPY-QQQ_2016-01-01_2021-12-31"


def main() -> int:
    slip = (float(sys.argv[1]) if len(sys.argv) > 1 else 5.0) / 10_000
    con = connect(get_settings().duckdb_path)
    closes = load_sessions(con)
    data = {s: load_5m(con, s, START.date(), END.date()) for s in SYMS}
    # One table: rows = timestamps, columns = (field, symbol).
    panel = pd.concat({s: df for s, df in data.items()}, axis=1, sort=True).swaplevel(axis=1)
    ts_list = panel.index
    day_of = ts_list.normalize()
    last_of_day = pd.Series(day_of).shift(-1).ne(pd.Series(day_of)).to_numpy()

    cash, pos = 100_000.0, dict.fromkeys(SYMS, 0)
    state, rng = {}, {}
    order: dict[str, str] = {}  # decided at a close: "long", "short" or "exit"
    trades, open_t = [], {}

    for i, ts in enumerate(ts_list):
        row = panel.iloc[i]
        o = {s: row[("open", s)] for s in SYMS}
        c = {s: row[("close", s)] for s in SYMS}
        # 1) fills at this bar's open: exits first, then entries (alphabetical)
        if order:
            eq = cash + sum(q * o[s] for s, q in pos.items() if q)
            for s in [k for k, v in order.items() if v == "exit"]:
                q = pos[s]
                px = o[s] * (1 - slip) if q > 0 else o[s] * (1 + slip)
                cash += q * px
                trades.append((s, *open_t.pop(s), ts, px))
                pos[s] = 0
            for s in sorted(k for k, v in order.items() if v != "exit"):
                if order[s] == "long":
                    px = o[s] * (1 + slip)
                    q = math.floor(min(0.5 * eq / px, cash / px))
                else:
                    px = o[s] * (1 - slip)
                    q = -math.floor(0.5 * eq / px)
                if q:
                    cash -= q * px
                    pos[s] = q
                    open_t[s] = (ts, order[s], abs(q), px)
            order = {}
        # 2) decisions at this bar's close
        t, d = ts.time(), ts.date()
        deadline = closes[d] - timedelta(hours=1)
        for s in SYMS:
            if rng.get(s, (None,))[0] != d:
                rng[s], state[s] = (d, -math.inf, math.inf), "waiting"
            _, hi, lo = rng[s]
            if time(9, 30) <= t < time(10, 0):
                rng[s] = (d, max(hi, row[("high", s)]), min(lo, row[("low", s)]))
                continue
            if state[s] == "waiting" and ts.to_pydatetime() + timedelta(minutes=5) <= deadline:
                if c[s] > hi:
                    state[s] = "long"
                    order[s] = "long"
                elif c[s] < lo:
                    state[s] = "short"
                    order[s] = "short"
            elif (state[s] == "long" and c[s] < lo) or (state[s] == "short" and c[s] > hi):
                state[s] = "done"
                if pos[s] or s in order:
                    order[s] = "exit"
        # 3) last bar of the day: close everything at this close, drop orders
        if last_of_day[i]:
            order = {}
            for s in SYMS:
                if pos[s]:
                    q = pos[s]
                    px = c[s] * (1 - slip) if q > 0 else c[s] * (1 + slip)
                    cash += q * px
                    trades.append((s, *open_t.pop(s), ts, px))
                    pos[s] = 0

    cols = ["symbol", "entry_date", "direction", "qty", "entry_price", "exit_date", "exit_price"]
    mine = pd.DataFrame(trades, columns=cols)
    eng = pd.read_csv(RESULTS / "trades.csv", parse_dates=["entry_date", "exit_date"])
    key = ["symbol", "entry_date", "exit_date", "direction", "qty"]
    a = mine[key].sort_values(key).reset_index(drop=True)
    b = eng[key].sort_values(key).reset_index(drop=True)
    eng_final = pd.read_csv(RESULTS / "equity.csv")["equity"].iloc[-1]
    print(f"trades: independent {len(a)}, engine {len(b)}")
    print(f"final equity: independent ${cash:,.2f}, engine ${eng_final:,.2f}")
    same = a.equals(b) and abs(cash - eng_final) < 0.01
    print("MATCH" if same else "MISMATCH")
    if not same and len(a) == len(b):
        diff = (a != b).any(axis=1)
        print(pd.concat([a[diff].head(), b[diff].head()], axis=1))
    return 0 if same else 1


if __name__ == "__main__":
    raise SystemExit(main())
