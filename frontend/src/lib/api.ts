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
