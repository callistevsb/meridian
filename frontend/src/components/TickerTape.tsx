import type { WatchRow } from "../lib/api";
import { pct, tone } from "../lib/format";
import type { LivePrice } from "../lib/hooks";
import { shownQuote } from "../lib/quotes";
import { LivePrice as Live } from "./ui";

export function TickerTape({ rows, prices }: { rows: WatchRow[] | null; prices: Record<string, LivePrice> }) {
  if (!rows?.length) return <div className="h-9 border-y border-line" />;
  const items = rows.map((r) => {
    const q = shownQuote(r, prices[r.symbol]);
    return (
      <span key={r.symbol} className="flex items-baseline gap-2 px-5 text-[12px]">
        <span className="font-semibold text-slate-100">{r.symbol}</span>
        <Live value={q.price} className="text-slate-300" />
        <span className={`num ${tone(q.change)}`}>{pct(q.change)}</span>
      </span>
    );
  });
  return (
    <div className="relative overflow-hidden border-y border-line bg-white/[0.015] py-2" aria-label="Ticker tape">
      <div className="tape flex w-max whitespace-nowrap">
        <div className="flex">{items}</div>
        <div className="flex" aria-hidden>
          {items}
        </div>
      </div>
    </div>
  );
}
