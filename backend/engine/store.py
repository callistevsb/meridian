"""Trade store (SQLite, data/trading.sqlite): orders, fills, decisions, events, flags.

Everything the live system does is written here first, so the trade log, the
daily summary, the dashboard and (later) the Journal all read one source.

Tables
- orders:    one row per order the router handled: submitted, rejected by the
             risk manager, or recorded only (dry run). Fills update the row.
- decisions: one row per symbol per bot run: price and indicator values used.
- events:    kill switch, rejections, missed runs, errors, summaries.
- flags:     small key/value state: killed, strategy enabled/mode, heartbeat,
             next run time, sleeve start.

Bot orders carry `experimental = 1`: the strategy is a forward test, not a
validated strategy (CLAUDE.md, forward-test exception).
"""

import json
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS orders (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    client_order_id  TEXT UNIQUE NOT NULL,
    alpaca_id        TEXT,
    source           TEXT NOT NULL,      -- 'bot:<strategy>' or 'manual'
    experimental     INTEGER NOT NULL DEFAULT 0,
    symbol           TEXT NOT NULL,
    side             TEXT NOT NULL,      -- buy / sell
    qty              REAL NOT NULL,
    order_type       TEXT NOT NULL,      -- market / limit
    time_in_force    TEXT NOT NULL,      -- day / cls / gtc
    limit_price      REAL,
    est_price        REAL,
    status           TEXT NOT NULL,      -- rejected / dry_run / submitted / filled / ...
    reason           TEXT,               -- why: rejection reason or decision summary
    created_at       TEXT NOT NULL,
    filled_qty       REAL NOT NULL DEFAULT 0,
    filled_avg_price REAL,
    filled_at        TEXT
);
CREATE TABLE IF NOT EXISTS decisions (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    run_at     TEXT NOT NULL,
    strategy   TEXT NOT NULL,
    symbol     TEXT NOT NULL,
    price      REAL,
    action     TEXT NOT NULL,            -- buy / sell / hold / none / skipped_no_slot
    info       TEXT NOT NULL,            -- JSON: sma200, rsi2, held_days, ...
    dry_run    INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    ts      TEXT NOT NULL,
    kind    TEXT NOT NULL,
    message TEXT NOT NULL,
    data    TEXT
);
CREATE TABLE IF NOT EXISTS flags (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

FINAL_STATUSES = {"filled", "canceled", "expired", "rejected", "dry_run", "replaced", "failed"}


def now_iso() -> str:
    return datetime.now(UTC).isoformat()


class Store:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        if str(path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._con = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        self._con.row_factory = sqlite3.Row
        self._con.execute("PRAGMA journal_mode=WAL")
        self._con.executescript(SCHEMA)

    @contextmanager
    def tx(self):
        self._con.execute("BEGIN IMMEDIATE")
        try:
            yield self._con
            self._con.execute("COMMIT")
        except Exception:
            self._con.execute("ROLLBACK")
            raise

    # ---- flags
    def get_flag(self, key: str, default: Any = None) -> Any:
        row = self._con.execute("SELECT value FROM flags WHERE key = ?", [key]).fetchone()
        return json.loads(row["value"]) if row else default

    def set_flag(self, key: str, value: Any) -> None:
        self._con.execute(
            "INSERT INTO flags(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            [key, json.dumps(value)],
        )

    # ---- events
    def event(self, kind: str, message: str, data: dict | None = None) -> None:
        self._con.execute(
            "INSERT INTO events(ts, kind, message, data) VALUES(?, ?, ?, ?)",
            [now_iso(), kind, message, json.dumps(data) if data else None],
        )

    def events(self, limit: int = 50) -> list[dict]:
        rows = self._con.execute("SELECT * FROM events ORDER BY id DESC LIMIT ?", [limit])
        return [dict(r) for r in rows]

    # ---- orders
    def add_order(self, **fields) -> int:
        fields.setdefault("created_at", now_iso())
        cols = ", ".join(fields)
        marks = ", ".join("?" for _ in fields)
        cur = self._con.execute(
            f"INSERT INTO orders({cols}) VALUES({marks})", list(fields.values())
        )
        return int(cur.lastrowid)

    def update_order(self, client_order_id: str, **fields) -> None:
        sets = ", ".join(f"{k} = ?" for k in fields)
        self._con.execute(
            f"UPDATE orders SET {sets} WHERE client_order_id = ?",
            [*fields.values(), client_order_id],
        )

    def order(self, client_order_id: str) -> dict | None:
        row = self._con.execute(
            "SELECT * FROM orders WHERE client_order_id = ?", [client_order_id]
        ).fetchone()
        return dict(row) if row else None

    def orders(self, source: str | None = None, open_only: bool = False) -> list[dict]:
        q, args = "SELECT * FROM orders WHERE 1 = 1", []
        if source:
            q += " AND source = ?"
            args.append(source)
        if open_only:
            q += f" AND status NOT IN ({', '.join('?' for _ in FINAL_STATUSES)})"
            args += sorted(FINAL_STATUSES)
        return [dict(r) for r in self._con.execute(q + " ORDER BY id", args)]

    def filled(self, source: str | None = None) -> list[dict]:
        """Orders with fills, oldest fill first."""
        q = "SELECT * FROM orders WHERE filled_qty > 0"
        args: list = []
        if source:
            q += " AND source = ?"
            args.append(source)
        return [dict(r) for r in self._con.execute(q + " ORDER BY filled_at, id", args)]

    # ---- decisions
    def add_decision(
        self, run_at: str, strategy: str, symbol: str, price, action: str, info: dict, dry_run
    ) -> None:
        self._con.execute(
            "INSERT INTO decisions(run_at, strategy, symbol, price, action, info, dry_run) "
            "VALUES(?, ?, ?, ?, ?, ?, ?)",
            [run_at, strategy, symbol, price, action, json.dumps(info), int(dry_run)],
        )

    def decisions(
        self, strategy: str, limit: int = 200, include_trials: bool = False
    ) -> list[dict]:
        """Latest decisions first. Trials (manual `try` runs) are left out unless asked."""
        trials = "" if include_trials else "AND coalesce(json_extract(info, '$.trial'), 0) = 0 "
        rows = self._con.execute(
            f"SELECT * FROM decisions WHERE strategy = ? {trials}ORDER BY id DESC LIMIT ?",
            [strategy, limit],
        )
        return [{**dict(r), "info": json.loads(r["info"])} for r in rows]


def default_store() -> Store:
    from backend.config import get_settings

    return Store(get_settings().data_dir / "trading.sqlite")
