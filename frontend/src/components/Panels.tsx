import { useState } from "react";
import type { Account, Order, Position, RiskInfo } from "../lib/api";
import { pct, price as fmtPrice, signedMoney, tone } from "../lib/format";
import type { LivePrice } from "../lib/hooks";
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

export function RiskPanel({ account, positions, prices, risk }: { account: Account | null; positions: Position[] | null; prices: Record<string, LivePrice>; risk: RiskInfo | null }) {
  const equity = account?.equity ?? 0;
  const drop = account && account.last_equity ? Math.max(0, (1 - account.equity / account.last_equity) * 100) : 0;
  const lossUsed = risk ? Math.min(100, (drop / risk.daily_loss_pct) * 100) : 0;
  const values = (positions ?? []).map((p) => Math.abs(lastPrice(p, prices) * p.qty));
  const gross = equity ? (values.reduce((a, b) => a + b, 0) / equity) * 100 : 0;
  const largest = equity && values.length ? (Math.max(...values) / equity) * 100 : 0;
  return (
    <Panel title="Risk" right="risk manager">
      <div className="flex flex-col gap-3 px-4 pb-4 text-[12px]">
        <Row label="Gross exposure" value={`${gross.toFixed(1)}%`} hint="Sum of |position value| / equity">
          <Meter value={gross} color="#5b9cf6" />
        </Row>
        <Row label="Largest position" value={`${largest.toFixed(1)}%`} hint="Largest |position value| / equity">
          <Meter value={largest} color="#a78bfa" />
        </Row>
        <Row label="Daily loss limit used" value={risk ? `${lossUsed.toFixed(0)}% of −${risk.daily_loss_pct}%` : "…"} hint="Equity drop since the previous close, as a share of the daily loss limit. At 100% new buys are blocked for the day.">
          <Meter value={lossUsed} color={risk?.daily_loss_hit ? "#f0657a" : "#f2b84b"} />
        </Row>
        <div className="text-[11px] text-slate-400" title="Checked on the server for every order, from the bot or the ticket">
          Limits: position ≤ {risk?.max_position_pct ?? "…"}% · gross ≤ {risk?.max_gross_pct ?? "…"}% · long only
          {risk?.killed && <span className="ml-1 font-semibold text-down">· KILLED</span>}
        </div>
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

// ---------------- Positions and orders ----------------

export function PositionsOrders({ positions, orders, prices, error, botSymbols }: { positions: Position[] | null; orders: Order[] | null; prices: Record<string, LivePrice>; error: string | null; botSymbols: string[] }) {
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
                    <td className="text-right">{botSymbols.includes(p.symbol) ? <span className="text-violet-300" title="Held by the Mean Reversion bot: forward test, experimental, not validated">MR · experimental</span> : <span className="text-slate-500">Manual</span>}</td>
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

// ---------------- News (placeholder) ----------------

export function NewsPanel() {
  return (
    <Panel title="News flow" right={<Placeholder phase="5" />}>
      <div className="px-4 pb-5 text-[12px] leading-relaxed text-slate-400">
        Headlines with an LLM sentiment score from −1 to +1 arrive with the news ingest in Phase 5.
      </div>
    </Panel>
  );
}
