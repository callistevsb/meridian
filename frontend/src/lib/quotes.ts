import type { Quote } from "./api";
import type { LivePrice } from "./hooks";

export type Shown = { price: number; change: number | null; live: boolean; kind: "trade" | "mid" | "snapshot" };

// The REST snapshot gives a starting price; a newer live price replaces it.
export function shownQuote(q: Quote, live: LivePrice | undefined): Shown {
  const useLive = live !== undefined && live.ts >= q.ts;
  const p = useLive ? live.price : q.price;
  return {
    price: p,
    change: q.prev_close ? (p / q.prev_close - 1) * 100 : null,
    live: useLive,
    kind: useLive ? live.kind : "snapshot",
  };
}
