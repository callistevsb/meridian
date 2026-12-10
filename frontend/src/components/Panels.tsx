import { useState } from "react";
import type { Account, Order, Position, WatchRow } from "../lib/api";
import { money, pct, price as fmtPrice, signedMoney, tone } from "../lib/format";
import type { LivePrice } from "../lib/hooks";
import { shownQuote } from "../lib/quotes";
import { Meter, Panel, Placeholder } from "./ui";

// Live price for a position: the stream if it has one, else Alpaca's last value.
function lastPrice(p: Position, prices: Record<string, LivePrice>) {
  return prices[p.symbol]?.price ?? p.current_price ?? p.avg_entry_price;
}

function livePnl(p: Position, prices: Record<string, LivePrice>) {
  const last = lastPrice(p, prices);
  const dir = p.side === "short" ? -1 : 1;
  const pnl = (last - p.avg_entry_price) * p.qty * dir;
  return { last, pnl, pnlPct: (pnl / p.cost_basis) * 100 * Math.sign(p.cost_basis || 1) };
}

// ---------------- Risk ----------------

export function RiskPanel({ account, positions, prices }: { account: Account | null; positions: Position[] | null; prices: Record<string, LivePrice> }) {
  const equity = account?.equity ?? 0;
  const values = (positions ?? []).map((p) => Math.abs(lastPrice(p, prices) * p.qty));
  const gross = equity ? (values.reduce((a, b) => a + b, 0) / equity) * 100 : 0;
  const largest = equity && values.length ? (Math.max(...values) / equity) * 100 : 0;
  return (
    <Panel title="Risk" right="from live positions">
      <div className="flex flex-col gap-3 px-4 pb-4 text-[12px]">
        <Row label="Gross exposure" value={`${gross.toFixed(1)}%`} hint="Sum of |position value| / equity">
          <Meter value={gross} color="#5b9cf6" />
        </Row>
        <Row label="Largest position" value={`${largest.toFixed(1)}%`} hint="Largest |position value| / equity">
          <Meter value={largest} color="#a78bfa" />
        </Row>
        <Row label="Daily loss limit used" value="not set" hint="Risk limits are set with the risk manager in Phase 3">
          <div className="flex items-center justify-between">
            <Meter value={0} color="#f2b84b" />
          </div>
          <div className="mt-1">
            <Placeholder phase="3" />
          </div>
        </Row>
      </div>
    </Panel>
  );
}

function Row({ label, value, hint, children }: { label: string; value: string; hint: string; children: React.ReactNode }) {
  return (
    <div title={hint}>
      <div className="mb-1.5 flex justify-between">
        <span className="text-slate-300">{label}</span>
        <span className="num text-slate-100">{value}</span>
      </div>
      {children}
    </div>
  );
}

// ---------------- Strategies (placeholder) ----------------

const STRATEGIES = [
  { name: "Trend Rider", desc: "EMA 20/50 crossover · slow baseline", status: "Backtested (2016–2021); validation next" },
  { name: "Mean Reversion", desc: "RSI(2) under 10 above the 200-day average, 14 ETFs", status: "Research note next" },
  { name: "Opening Range Breakout", desc: "Intraday on 5-min bars, SPY and QQQ", status: "Planned" },
];

export function StrategyCards() {
  return (
    <div>
      <div className="flex items-center justify-between px-1 pb-2">
        <h2 className="text-[13px] font-semibold">Strategies</h2>
        <Placeholder phase="3" />
      </div>
      <div className="grid gap-3 md:grid-cols-3">
        {STRATEGIES.map((s) => (
          <div key={s.name} className="panel p-4 opacity-80">
            <div className="flex items-start justify-between gap-2">
              <div>
                <div className="text-[13px] font-semibold">{s.name}</div>
                <div className="mt-0.5 text-[11px] text-slate-400">{s.desc}</div>
              </div>
              <span className="mt-0.5 h-5 w-9 shrink-0 cursor-not-allowed rounded-full bg-white/10 p-0.5" title="Strategies run on paper from Phase 3">
                <span className="block h-4 w-4 rounded-full bg-slate-500" />
              </span>
            </div>
            <div className="mt-5 grid grid-cols-2 gap-y-2 text-[11px] text-slate-500">
              <span>Live P&amp;L <span className="num block text-slate-400">—</span></span>
              <span>Sharpe <span className="num block text-slate-400">—</span></span>
              <span>Win rate <span className="num block text-slate-400">—</span></span>
              <span>Max DD <span className="num block text-slate-400">—</span></span>
            </div>
            <div className="mt-3 flex items-center gap-1.5 text-[11px] text-slate-400">
              <span className="h-1.5 w-1.5 rounded-full bg-slate-500" />
              Not running · {s.status}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

// ---------------- Positions and orders ----------------

export function PositionsOrders({ positions, orders, prices, error }: { positions: Position[] | null; orders: Order[] | null; prices: Record<string, LivePrice>; error: string | null }) {
  const [tab, setTab] = useState<"positions" | "orders">("positions");
  const rows = positions ?? [];
  const unrealized = rows.reduce((a, p) => a + livePnl(p, prices).pnl, 0);
  return (
    <Panel>
      <div className="flex items-center justify-between px-4 pt-3.5 pb-2">
        <div className="flex gap-1 rounded-lg border border-line bg-white/[0.02] p-1 text-[12px]">
          <TabBtn on={tab === "positions"} onClick={() => setTab("positions")}>Positions · {rows.length}</TabBtn>
          <TabBtn on={tab === "orders"} onClick={() => setTab("orders")}>Orders · {orders?.length ?? 0}</TabBtn>
        </div>
        {tab === "positions" && (
          <div className="text-[12px] text-slate-400">
            Unrealized <span className={`num ${tone(unrealized)}`}>{signedMoney(unrealized)}</span>
          </div>
        )}
      </div>
      {error && <div className="px-4 pb-2 text-[12px] text-down">Couldn't refresh: {error}</div>}
      <div className="overflow-x-auto px-2 pb-3">
        {tab === "positions" ? (
          <table className="w-full text-[12px]">
            <thead className="text-[11px] text-slate-400">
              <tr className="[&>th]:px-2 [&>th]:py-2 [&>th]:font-medium">
                <th className="text-left">Symbol</th><th className="text-left">Side</th><th className="text-right">Qty</th><th className="text-right">Avg</th><th className="text-right">Last</th><th className="text-right">P&amp;L</th><th className="text-right">Strategy</th>
              </tr>
            </thead>
            <tbody>
              {rows.length === 0 && (
                <tr><td colSpan={7} className="py-6 text-center text-slate-500">No open positions</td></tr>
              )}
              {rows.map((p) => {
                const { last, pnl, pnlPct } = livePnl(p, prices);
                return (
                  <tr key={p.symbol} className="border-t border-line [&>td]:px-2 [&>td]:py-2.5">
                    <td className="font-semibold">{p.symbol}</td>
                    <td><SidePill side={p.side} /></td>
                    <td className="num text-right">{p.qty}</td>
                    <td className="num text-right">{fmtPrice(p.avg_entry_price)}</td>
                    <td className="num text-right">{fmtPrice(last)}</td>
                    <td className={`num text-right ${tone(pnl)}`}>{signedMoney(pnl)} <span className="text-[11px]">{pct(pnlPct)}</span></td>
                    <td className="text-right text-slate-500" title="Positions get a strategy tag once strategies trade (Phase 3)">Manual</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        ) : (
          <table className="w-full text-[12px]">
            <thead className="text-[11px] text-slate-400">
              <tr className="[&>th]:px-2 [&>th]:py-2 [&>th]:font-medium">
                <th className="text-left">Submitted</th><th className="text-left">Symbol</th><th className="text-left">Side</th><th className="text-left">Type</th><th className="text-right">Qty</th><th className="text-right">Fill price</th><th className="text-right">Status</th>
              </tr>
            </thead>
            <tbody>
              {(orders ?? []).length === 0 && (
                <tr><td colSpan={7} className="py-6 text-center text-slate-500">No orders</td></tr>
              )}
              {(orders ?? []).map((o) => (
                <tr key={o.id} className="border-t border-line [&>td]:px-2 [&>td]:py-2.5">
                  <td className="num text-slate-400">{o.submitted_at ? new Date(o.submitted_at).toLocaleString([], { dateStyle: "short", timeStyle: "short" }) : "—"}</td>
                  <td className="font-semibold">{o.symbol}</td>
                  <td><SidePill side={o.side === "buy" ? "long" : "short"} label={o.side} /></td>
                  <td className="text-slate-300">{o.type}{o.limit_price ? ` @ ${fmtPrice(o.limit_price)}` : ""}</td>
                  <td className="num text-right">{o.filled_qty ? `${o.filled_qty}/${o.qty}` : o.qty}</td>
                  <td className="num text-right">{fmtPrice(o.filled_avg_price)}</td>
                  <td className="text-right text-slate-300">{o.status.replace(/_/g, " ")}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </Panel>
  );
}

function TabBtn({ on, onClick, children }: { on: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <button onClick={onClick} className={`rounded-md px-3 py-1 font-medium ${on ? "bg-white/10 text-white" : "text-slate-400 hover:text-slate-200"}`}>
      {children}
    </button>
  );
}

function SidePill({ side, label }: { side: string; label?: string }) {
  const long = side === "long";
  return <span className={`rounded px-1.5 py-0.5 text-[11px] capitalize ${long ? "bg-up/15 text-up" : "bg-down/15 text-down"}`}>{label ?? side}</span>;
}

// ---------------- Order ticket (disabled) ----------------

export function OrderTicket({ row, live, account }: { row: WatchRow | undefined; live: LivePrice | undefined; account: Account | null }) {
  const [side, setSide] = useState<"buy" | "sell">("buy");
  const [qty, setQty] = useState(10);
  const q = row ? shownQuote(row, live) : null;
  return (
    <Panel title="Order ticket" right={row?.symbol}>
      <div className="flex flex-col gap-3 px-4 pb-4">
        <div className="grid grid-cols-2 gap-1 rounded-lg border border-line bg-white/[0.02] p-1 text-[13px] font-semibold">
          <button onClick={() => setSide("buy")} className={`rounded-md py-2 ${side === "buy" ? "bg-up text-slate-900" : "text-slate-400"}`}>Buy</button>
          <button onClick={() => setSide("sell")} className={`rounded-md py-2 ${side === "sell" ? "bg-down text-slate-900" : "text-slate-400"}`}>Sell</button>
        </div>
        <div className="grid grid-cols-2 gap-2 text-[11px] text-slate-400">
          <label className="flex flex-col gap-1">
            Type
            <select disabled className="rounded-lg border border-line bg-white/[0.03] px-3 py-2 text-[14px] text-slate-300">
              <option>Market</option>
            </select>
          </label>
          <label className="flex flex-col gap-1">
            Quantity
            <input type="number" min={0} value={qty} onChange={(e) => setQty(Math.max(0, Number(e.target.value)))} className="num rounded-lg border border-line bg-white/[0.03] px-3 py-2 text-[14px] text-slate-100" />
          </label>
        </div>
        <dl className="num grid grid-cols-2 gap-y-1.5 rounded-lg border border-line bg-white/[0.02] p-3 text-[12px]">
          <dt className="font-sans text-slate-400">Est. price</dt><dd className="text-right">{fmtPrice(q?.price)}</dd>
          <dt className="font-sans text-slate-400">Est. value</dt><dd className="text-right">{q ? money(q.price * qty) : "—"}</dd>
          <dt className="font-sans text-slate-400">Buying power</dt><dd className="text-right">{money(account?.buying_power)}</dd>
          <dt className="font-sans text-slate-400">Risk at stop</dt><dd className="text-right text-slate-500">set in Phase 3</dd>
        </dl>
        <button disabled title="Every order must pass the risk manager, which arrives in Phase 3. Dashboard v0 is read-only." className="cursor-not-allowed rounded-lg border border-dashed border-slate-500/50 py-3 text-[13px] font-semibold text-slate-400">
          Orders open in Phase 3 (risk manager)
        </button>
      </div>
    </Panel>
  );
}

// ---------------- Signals and news (placeholders) ----------------

export function SignalsPanel() {
  return (
    <Panel title="Signals" right={<Placeholder phase="3" />}>
      <div className="px-4 pb-5 text-[12px] leading-relaxed text-slate-400">
        Signals from active strategies appear here once the strategy engine runs on paper. No strategy is running yet.
      </div>
    </Panel>
  );
}

export function NewsPanel() {
  return (
    <Panel title="News flow" right={<Placeholder phase="5" />}>
      <div className="px-4 pb-5 text-[12px] leading-relaxed text-slate-400">
        Headlines with an LLM sentiment score from −1 to +1 arrive with the news ingest in Phase 5.
      </div>
    </Panel>
  );
}
