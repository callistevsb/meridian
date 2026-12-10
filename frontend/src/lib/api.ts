// Types and fetch helpers for the read-only backend API.

export type Account = {
  equity: number;
  last_equity: number;
  day_pl: number;
  day_pl_pct: number | null;
  cash: number;
  buying_power: number;
  long_market_value: number | null;
  short_market_value: number | null;
  status: string;
  paper: boolean;
};

export type Position = {
  symbol: string;
  side: string;
  qty: number;
  avg_entry_price: number;
  current_price: number | null;
  market_value: number | null;
  cost_basis: number;
  unrealized_pl: number | null;
  unrealized_plpc: number | null;
};

export type Order = {
  id: string;
  symbol: string;
  side: string;
  type: string;
  qty: number | null;
  filled_qty: number | null;
  filled_avg_price: number | null;
  limit_price: number | null;
  status: string;
  submitted_at: string | null;
};

export type Clock = { is_open: boolean; timestamp: string; next_open: string; next_close: string };

export type Quote = {
  symbol: string;
  name: string;
  asset: "stock" | "crypto";
  price: number;
  prev_close: number | null;
  change_pct: number | null;
  ts: number;
};

export type WatchRow = Quote & { sparkline: number[] };
export type IndexRow = Quote & { label: string };

export type BarsPayload = {
  symbol: string;
  timeframe: string;
  feed: "sip" | "iex" | "crypto";
  bars: { time: number; open: number; high: number; low: number; close: number; volume: number }[];
  ema20: { time: number; value: number }[];
  ema50: { time: number; value: number }[];
  rsi14: number | null;
};

export async function getJSON<T>(path: string): Promise<T> {
  const r = await fetch(path);
  if (!r.ok) {
    let detail = `${r.status}`;
    try {
      detail = (await r.json()).detail ?? detail;
    } catch {
      /* not JSON */
    }
    throw new Error(detail);
  }
  return r.json() as Promise<T>;
}

// ---------------- Phase 3: trading (paper) ----------------

export type Trade = {
  id: string;
  time: string; // fill time, ISO UTC
  symbol: string;
  side: "buy" | "sell";
  qty: number;
  price: number;
  source: string; // "manual" or "bot:mean_reversion_close"
  action: "entry" | "exit";
  direction: "long" | "short";
  experimental: boolean;
  label: string;
};

export type StrategyCard = {
  name: string;
  title: string;
  experimental: boolean;
  badge: string;
  note: string;
  enabled: boolean;
  mode: "dry_run" | "live";
  dry_runs_done: number;
  dry_runs_required: number;
  killed: boolean;
  bot_running: boolean;
  next_run: string | null;
  last_run: { at: string; session: string; dry_run: boolean } | null;
  sleeve: {
    start_equity: number;
    start_date: string | null;
    fixed: boolean;
    equity: number;
    cash: number;
    pnl: number;
    pnl_pct: number | null;
    positions: { symbol: string; qty: number; price: number | null; value: number }[];
  };
  last_decisions: { symbol: string; action: string; price: number; rsi2: number | null; sma200: number | null; dry_run: boolean }[];
};

export type RiskInfo = {
  max_position_pct: number;
  max_gross_pct: number;
  daily_loss_pct: number;
  long_only: boolean;
  allowlist: string[];
  killed: boolean;
  daily_loss_hit: boolean;
  bot_symbols: string[];
};

export type OrderResult = { ok: boolean; client_order_id: string; status: string; reason: string };

// Writes carry X-Meridian: 1; the backend refuses POSTs without it (cross-site guard).
export async function postJSON<T>(path: string, body: unknown): Promise<T> {
  const r = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Meridian": "1" },
    body: JSON.stringify(body),
  });
  if (!r.ok) {
    let detail = `${r.status}`;
    try {
      const j = await r.json();
      detail = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail ?? j);
    } catch {
      /* not JSON */
    }
    throw new Error(detail);
  }
  return r.json() as Promise<T>;
}
