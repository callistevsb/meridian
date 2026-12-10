import type { Account, Clock, IndexRow } from "../lib/api";
import { money, nyTime, pct, signedMoney, tone } from "../lib/format";
import type { LivePrice, StreamStatus } from "../lib/hooks";
import { useNow } from "../lib/hooks";
import { shownQuote } from "../lib/quotes";
import { LivePrice as Live } from "./ui";

type Props = {
  account: Account | null;
  accountError: string | null;
  indices: IndexRow[] | null;
  clock: Clock | null;
  prices: Record<string, LivePrice>;
  status: StreamStatus | null;
  connected: boolean;
};

function feedLabel(name: string, secs: number | null | undefined) {
  if (secs == null) return `${name}: waiting`;
  if (secs < 60) return `${name}: live`;
  return `${name}: quiet ${Math.round(secs / 60)} min`;
}

export function TopBar({ account, accountError, indices, clock, prices, status, connected }: Props) {
  const now = useNow();
  const crypto = status?.feeds.crypto.seconds_since_last;
  const stocks = status?.feeds.stocks.seconds_since_last;
  const live = connected && crypto != null && crypto < 60;
  const marketText = !clock
    ? "Market: …"
    : clock.is_open
      ? "US market open"
      : `US market closed · opens ${new Date(clock.next_open).toLocaleString("en-US", { timeZone: "America/New_York", weekday: "short", hour: "2-digit", minute: "2-digit", hour12: false })} ET`;

  return (
    <header className="flex flex-wrap items-center gap-x-5 gap-y-3 px-5 pt-4 pb-3">
      <div className="flex items-center gap-2.5">
        <div className="grid h-9 w-9 place-items-center rounded-lg border border-line bg-white/[0.04]">
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="var(--color-up)" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
            <path d="M3 17l5-6 4 3 6-8 3 4" />
          </svg>
        </div>
        <div className="leading-tight">
          <div className="text-[15px] font-semibold">Meridian</div>
          <div className="text-[11px] text-slate-400">Systematic desk</div>
        </div>
      </div>

      <div className="flex min-w-[220px] flex-1 items-center gap-2 rounded-lg border border-line bg-white/[0.03] px-3 py-2 text-[13px] text-slate-500" title="Search arrives in a later phase">
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden>
          <circle cx="11" cy="11" r="7" />
          <path d="M21 21l-4.3-4.3" />
        </svg>
        Search symbol, strategy or command
        <span className="ml-auto text-[10px] uppercase tracking-wide text-slate-600">soon</span>
      </div>

      <div className="flex gap-2">
        {(indices ?? []).map((ix) => {
          const q = shownQuote(ix, prices[ix.symbol]);
          return (
            <div key={ix.symbol} className="flex items-baseline gap-2 rounded-lg border border-line bg-white/[0.03] px-3 py-1.5 text-[12px]" title={`${ix.label}, shown via the ${ix.symbol} ETF (no index data on the free plan)`}>
              <span className="text-slate-400">{ix.label}</span>
              <Live value={q.price} className="text-slate-100" />
              <span className={`num ${tone(q.change)}`}>{pct(q.change)}</span>
            </div>
          );
        })}
      </div>

      <div className="ml-auto flex items-center gap-5">
        <div className="text-right text-[11px] leading-tight text-slate-400">
          <div className="flex items-center justify-end gap-1.5" title={`${feedLabel("Stocks", stocks)} · ${feedLabel("Crypto", crypto)}`}>
            <span className={`h-2 w-2 rounded-full ${live ? "bg-up" : connected ? "bg-amber-400" : "bg-down"}`} />
            <span className="text-slate-200">Paper</span>
            <span>· {connected ? (live ? "live" : "connecting feeds") : "disconnected"}</span>
            <span className="num ml-1 text-slate-200">{nyTime(now)} ET</span>
          </div>
          <div>{marketText}</div>
        </div>
        <div className="text-right leading-tight">
          <div className="text-[11px] text-slate-400">Equity</div>
          <div className="num text-[19px] font-semibold">{account ? money(account.equity) : accountError ? "error" : "…"}</div>
        </div>
        <div className="text-right leading-tight">
          <div className="text-[11px] text-slate-400">Day P&amp;L</div>
          <div className={`num text-[19px] font-semibold ${tone(account?.day_pl)}`}>
            {account ? signedMoney(account.day_pl) : "…"}
          </div>
        </div>
        <button
          disabled
          title="The kill switch flattens positions and stops strategies. It is wired up in Phase 3 with the risk manager; Dashboard v0 cannot send orders."
          className="cursor-not-allowed rounded-lg border border-down/40 px-3 py-2 text-[12px] font-semibold text-down/60"
        >
          Kill switch · Phase 3
        </button>
      </div>
    </header>
  );
}
