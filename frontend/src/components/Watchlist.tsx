import type { WatchRow } from "../lib/api";
import { pct, tone } from "../lib/format";
import type { LivePrice } from "../lib/hooks";
import { shownQuote } from "../lib/quotes";
import { LivePrice as Live, Panel, Sparkline } from "./ui";

type Props = {
  rows: WatchRow[] | null;
  error: string | null;
  prices: Record<string, LivePrice>;
  selected: string;
  onSelect: (s: string) => void;
};

export function Watchlist({ rows, error, prices, selected, onSelect }: Props) {
  return (
    <Panel title="Watchlist" right={`${rows?.length ?? 0} symbols`}>
      <div className="flex flex-col gap-0.5 px-2 pb-2">
        {!rows && <div className="px-2 py-6 text-center text-[12px] text-slate-500">{error ? `Couldn't load: ${error}` : "Loading…"}</div>}
        {rows?.map((r) => {
          const q = shownQuote(r, prices[r.symbol]);
          const spark = q.live ? [...r.sparkline, q.price] : r.sparkline;
          const active = r.symbol === selected;
          return (
            <button
              key={r.symbol}
              onClick={() => onSelect(r.symbol)}
              className={`flex items-center gap-2 rounded-lg px-2.5 py-2 text-left transition-colors ${active ? "border border-sky-400/30 bg-sky-400/[0.08]" : "border border-transparent hover:bg-white/[0.04]"}`}
            >
              <div className="min-w-0 flex-1 leading-tight">
                <div className="flex items-center gap-1.5 text-[13px] font-semibold">
                  {r.symbol}
                  {r.asset === "crypto" && <span className="rounded bg-violet-400/15 px-1 text-[9px] font-medium text-violet-300">24/7</span>}
                </div>
                <div className="truncate text-[11px] text-slate-400">{r.name}</div>
              </div>
              <Sparkline values={spark} up={(q.change ?? 0) >= 0} />
              <div className="w-[76px] text-right leading-tight">
                <Live value={q.price} className={`text-[13px] ${tone(q.change)}`} />
                <div className={`num text-[11px] ${tone(q.change)}`}>{pct(q.change)}</div>
              </div>
            </button>
          );
        })}
      </div>
    </Panel>
  );
}
