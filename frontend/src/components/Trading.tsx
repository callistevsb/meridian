import { useState } from "react";
import type { Account, OrderResult, RiskInfo, StrategyCard, Trade, WatchRow } from "../lib/api";
import { postJSON } from "../lib/api";
import { madrid, money, newYork, pct, price as fmtPrice, signedMoney, tone } from "../lib/format";
import type { LivePrice } from "../lib/hooks";
import { shownQuote } from "../lib/quotes";
import { BOT_COLOR, MANUAL_COLOR, isBot } from "../lib/trades";
import { Panel } from "./ui";

// Amber badge shown wherever the forward-test strategy appears.
export function ExperimentalBadge({ small = false }: { small?: boolean }) {
  return (
    <span
      title="Forward test on paper. The strategy failed its development gate; live results never count as a pass."
      className={`whitespace-nowrap rounded-md border border-amber-400/50 bg-amber-400/10 font-semibold tracking-wide text-amber-300 uppercase ${small ? "px-1 py-px text-[9px]" : "px-1.5 py-0.5 text-[10px]"}`}
    >
      Experimental · not validated
    </span>
  );
}

// ---------------- Top bar: bot status + kill switch ----------------

export function BotChip({ card }: { card: StrategyCard | null }) {
  if (!card) return null;
  const dot = card.killed ? "bg-down" : card.bot_running ? (card.enabled ? "bg-up" : "bg-amber-400") : "bg-slate-500";
  const state = card.killed ? "killed" : !card.bot_running ? "bot not running" : !card.enabled ? "strategy off" : card.mode === "live" ? "live (paper)" : `dry run ${card.dry_runs_done}/${card.dry_runs_required}`;
  return (
    <div
      className="rounded-lg border border-line bg-white/[0.03] px-3 py-1.5 text-[11px] leading-tight"
      title={`Bot: ${state}. Runs 15 minutes before each US close; start it with: uv run python -m backend.engine.bot run`}
    >
      <div className="flex items-center gap-1.5 text-slate-300">
        <span className={`h-2 w-2 rounded-full ${dot}`} />
        Bot · {state}
      </div>
      <div className="text-slate-400">
        Next run <span className="num text-slate-100">{madrid(card.next_run)}</span> Madrid
        <span className="text-slate-500"> ({newYork(card.next_run)} ET)</span>
      </div>
    </div>
  );
}

export function KillSwitch({ killed, onDone }: { killed: boolean; onDone: () => void }) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const word = killed ? "REARM" : "FLATTEN";

  const go = async () => {
    setBusy(true);
    setMsg(null);
    try {
      if (killed) {
        await postJSON("/api/kill/rearm", { confirm: word });
        setMsg("Re-armed. The strategy stays off until you enable it.");
      } else {
        const r = await postJSON<{ canceled: number; closing_orders: OrderResult[] }>("/api/kill", { confirm: word });
        const bad = r.closing_orders.filter((o) => !o.ok);
        setMsg(`Canceled ${r.canceled} order(s), sent ${r.closing_orders.length - bad.length} closing order(s)${bad.length ? `; ${bad.length} failed: ${bad.map((b) => b.reason).join("; ")}` : ""}. Outside market hours stock sales fill at the next open.`);
      }
      setText("");
      onDone();
    } catch (e) {
      setMsg(`Failed: ${(e as Error).message}`);
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <button
        onClick={() => {
          setOpen(true);
          setMsg(null);
        }}
        className={killed ? "rounded-lg border border-amber-400/60 bg-amber-400/10 px-3 py-2 text-[12px] font-semibold text-amber-300" : "rounded-lg border border-down/60 bg-down/10 px-3 py-2 text-[12px] font-semibold text-down hover:bg-down/20"}
        title={killed ? "Kill switch engaged: new buys are blocked. Click to re-arm." : "Cancel all orders, close all positions (yours and the bot's), stop the strategy"}
      >
        {killed ? "Killed · re-arm" : "Kill switch"}
      </button>
      {open && (
        <div className="fixed inset-0 z-50 grid place-items-center bg-black/60 p-4" onClick={() => !busy && setOpen(false)}>
          <div className="panel w-full max-w-md p-5" onClick={(e) => e.stopPropagation()}>
            <h3 className="text-[15px] font-semibold">{killed ? "Re-arm the kill switch" : "Kill switch"}</h3>
            <p className="mt-2 text-[12px] leading-relaxed text-slate-300">
              {killed
                ? "New buys become possible again. The bot's strategy stays disabled until you switch it back on."
                : "This cancels every open order and sells every position in the paper account, yours and the bot's, with market orders. The bot's strategy is switched off and new buys are blocked until you re-arm."}
            </p>
            <label className="mt-4 block text-[11px] text-slate-400">
              Type <span className="num font-semibold text-slate-100">{word}</span> to confirm
              <input autoFocus value={text} onChange={(e) => setText(e.target.value)} className="num mt-1 w-full rounded-lg border border-line bg-white/[0.03] px-3 py-2 text-[14px]" />
            </label>
            {msg && <p className="mt-3 text-[12px] text-slate-200">{msg}</p>}
            <div className="mt-4 flex justify-end gap-2 text-[12px]">
              <button onClick={() => setOpen(false)} disabled={busy} className="rounded-lg border border-line px-3 py-2 text-slate-300">Close</button>
              <button onClick={go} disabled={busy || text !== word} className={`rounded-lg px-3 py-2 font-semibold ${text === word ? (killed ? "bg-amber-400 text-slate-900" : "bg-down text-slate-900") : "cursor-not-allowed bg-white/10 text-slate-500"}`}>
                {busy ? "Working…" : killed ? "Re-arm" : "Flatten everything"}
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}

// ---------------- Strategies + trade list ----------------

const REJECTED = [
  { name: "Trend Rider v0", desc: "EMA 20/50 on SPY", verdict: "Rejected at validation (2022–23)" },
  { name: "Mean Reversion (next open)", desc: "RSI(2), 14 ETFs", verdict: "Rejected at dev gate" },
  { name: "Opening Range Breakout", desc: "5-min, SPY + QQQ", verdict: "Rejected at dev gate" },
];

export function StrategyPanel({ card, trades, onToggled, onSelectSymbol }: { card: StrategyCard | null; trades: Trade[] | null; onToggled: () => void; onSelectSymbol: (s: string) => void }) {
  const [err, setErr] = useState<string | null>(null);
  const toggle = async () => {
    if (!card) return;
    setErr(null);
    try {
      await postJSON(`/api/strategies/${card.name}`, { enabled: !card.enabled });
      onToggled();
    } catch (e) {
      setErr((e as Error).message);
    }
  };
  const decisions = card?.last_decisions ?? [];
  const acted = decisions.filter((d) => d.action !== "none");

  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-center justify-between px-1">
        <h2 className="text-[13px] font-semibold">Strategies</h2>
        <span className="text-[11px] text-slate-500">Paper account · forward test</span>
      </div>
      <div className="grid gap-3 md:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
        <div className="panel p-4" style={{ borderColor: "rgba(251,191,36,0.35)" }}>
          {!card ? (
            <div className="text-[12px] text-slate-500">Loading strategy…</div>
          ) : (
            <>
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="h-2.5 w-2.5 rounded-full" style={{ background: BOT_COLOR }} />
                    <span className="text-[13px] font-semibold">{card.title}</span>
                    <ExperimentalBadge />
                  </div>
                  <div className="mt-1 text-[11px] leading-snug text-slate-400">{card.note}</div>
                </div>
                <button
                  onClick={toggle}
                  disabled={card.killed}
                  title={card.killed ? "Kill switch engaged: re-arm first" : card.enabled ? "Switch the strategy off" : "Switch the strategy on"}
                  className={`mt-0.5 h-5 w-9 shrink-0 rounded-full p-0.5 ${card.enabled ? "bg-up/70" : "bg-white/10"} ${card.killed ? "cursor-not-allowed opacity-50" : ""}`}
                >
                  <span className={`block h-4 w-4 rounded-full bg-white transition-transform ${card.enabled ? "translate-x-4" : ""}`} />
                </button>
              </div>
              {err && <div className="mt-2 text-[11px] text-down">{err}</div>}
              <div className="mt-4 grid grid-cols-2 gap-y-3 text-[11px] text-slate-400 md:grid-cols-4">
                <Stat label={card.sleeve.fixed ? "Sleeve equity" : "Sleeve (20% of equity)"} value={money(card.sleeve.equity, 0)} />
                <Stat label="Forward-test P&L" value={card.sleeve.fixed ? `${signedMoney(card.sleeve.pnl)} (${pct(card.sleeve.pnl_pct)})` : "starts at go-live"} cls={card.sleeve.fixed ? tone(card.sleeve.pnl) : "text-slate-500"} />
                <Stat label="Mode" value={card.mode === "live" ? "Live (paper)" : `Dry run ${card.dry_runs_done}/${card.dry_runs_required}`} />
                <Stat label="Next run (Madrid)" value={madrid(card.next_run)} />
              </div>
              <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-[11px] text-slate-400">
                <span className="flex items-center gap-1.5">
                  <span className={`h-1.5 w-1.5 rounded-full ${card.bot_running ? "bg-up" : "bg-slate-500"}`} />
                  {card.bot_running ? "Bot process running" : "Bot process not running"}
                </span>
                <span>Positions: {card.sleeve.positions.length ? card.sleeve.positions.map((p) => `${p.symbol} ${p.qty}`).join(", ") : "none"}</span>
                {card.last_run && (
                  <span>
                    Last run {madrid(card.last_run.at)}
                    {card.last_run.dry_run ? " (dry run)" : ""}
                    {acted.length ? `: ${acted.map((d) => `${d.action.replace(/_/g, " ")} ${d.symbol}`).join(", ")}` : ": no signals"}
                  </span>
                )}
              </div>
            </>
          )}
        </div>
        <div className="flex flex-col gap-2">
          {REJECTED.map((s) => (
            <div key={s.name} className="panel flex items-center justify-between gap-2 px-3 py-2 opacity-80" title="Researched and rejected; kept as a documented failure (research/)">
              <div className="min-w-0">
                <div className="truncate text-[12px] font-medium">{s.name}</div>
                <div className="text-[10px] text-slate-500">{s.desc}</div>
              </div>
              <span className="whitespace-nowrap rounded border border-slate-500/40 px-1.5 py-0.5 text-[10px] text-slate-400">{s.verdict}</span>
            </div>
          ))}
        </div>
      </div>
      <TradeList trades={trades} onSelectSymbol={onSelectSymbol} />
    </div>
  );
}

function Stat({ label, value, cls = "text-slate-100" }: { label: string; value: string; cls?: string }) {
  return (
    <span>
      {label}
      <span className={`num block text-[13px] ${cls}`}>{value}</span>
    </span>
  );
}

export function TradeList({ trades, onSelectSymbol }: { trades: Trade[] | null; onSelectSymbol: (s: string) => void }) {
  const rows = [...(trades ?? [])].reverse();
  return (
    <Panel
      title="Trades"
      right={
        <span className="flex items-center gap-3">
          <Legend color={BOT_COLOR} label="MR · bot (experimental)" />
          <Legend color={MANUAL_COLOR} label="You · manual" />
        </span>
      }
    >
      <div className="max-h-64 overflow-auto px-2 pb-3">
        <table className="w-full text-[12px]">
          <thead className="sticky top-0 bg-[#0f1420] text-[11px] text-slate-400">
            <tr className="[&>th]:px-2 [&>th]:py-2 [&>th]:font-medium">
              <th className="text-left">Time (Madrid)</th><th className="text-left">Symbol</th><th className="text-left">By</th><th className="text-left">Trade</th><th className="text-right">Qty</th><th className="text-right">Price</th>
            </tr>
          </thead>
          <tbody>
            {rows.length === 0 && (
              <tr><td colSpan={6} className="py-6 text-center text-slate-500">{trades ? "No filled trades yet" : "Loading…"}</td></tr>
            )}
            {rows.map((t) => (
              <tr key={`${t.id}-${t.action}`} onClick={() => onSelectSymbol(t.symbol)} className="cursor-pointer border-t border-line hover:bg-white/[0.03] [&>td]:px-2 [&>td]:py-2" title="Show on the chart">
                <td className="num text-slate-300">{madrid(t.time)} <span className="text-slate-500">· {newYork(t.time)} ET</span></td>
                <td className="font-semibold">{t.symbol}</td>
                <td>
                  <span className="flex items-center gap-1.5">
                    <span className="h-2 w-2 rounded-full" style={{ background: isBot(t) ? BOT_COLOR : MANUAL_COLOR }} />
                    {isBot(t) ? <>MR <ExperimentalBadge small /></> : "You"}
                  </span>
                </td>
                <td>
                  <span className={`rounded px-1.5 py-0.5 text-[11px] ${t.direction === "long" ? "bg-up/15 text-up" : "bg-down/15 text-down"}`}>
                    {t.action === "entry" ? "Entry" : "Exit"} {t.direction}
                  </span>
                  <span className="ml-1.5 text-slate-400">{t.side}</span>
                </td>
                <td className="num text-right">{t.qty}</td>
                <td className="num text-right">{fmtPrice(t.price)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Panel>
  );
}

function Legend({ color, label }: { color: string; label: string }) {
  return (
    <span className="flex items-center gap-1">
      <span className="h-2 w-2 rounded-full" style={{ background: color }} />
      {label}
    </span>
  );
}

// ---------------- Order ticket (live, through the risk manager) ----------------

export function OrderTicket({ symbol, row, live, account, risk, onPlaced }: { symbol: string; row: WatchRow | undefined; live: LivePrice | undefined; account: Account | null; risk: RiskInfo | null; onPlaced: () => void }) {
  const [side, setSide] = useState<"buy" | "sell">("buy");
  const [type, setType] = useState<"market" | "limit">("market");
  const [qty, setQty] = useState(1);
  const [limit, setLimit] = useState<number | "">("");
  const [review, setReview] = useState(false);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<{ ok: boolean; text: string } | null>(null);
  const q = row ? shownQuote(row, live) : null;
  const px = type === "limit" && limit ? Number(limit) : q?.price;
  const value = px ? px * qty : null;
  const share = value && account ? (value / account.equity) * 100 : null;
  const botOwned = risk?.bot_symbols.includes(symbol);
  const crypto = symbol.includes("/");

  const submit = async () => {
    setBusy(true);
    setResult(null);
    try {
      const r = await postJSON<OrderResult>("/api/orders", { symbol, side, qty, type, limit_price: type === "limit" ? Number(limit) : null });
      setResult({ ok: r.ok, text: r.ok ? `Sent: ${side} ${qty} ${symbol} (${r.status})` : `${r.status === "rejected" ? "Rejected by the risk manager" : "Not sent"}: ${r.reason}` });
      onPlaced();
    } catch (e) {
      setResult({ ok: false, text: (e as Error).message });
    } finally {
      setBusy(false);
      setReview(false);
    }
  };

  return (
    <Panel title="Order ticket" right={<span className="num">{symbol} · paper</span>}>
      <div className="flex flex-col gap-3 px-4 pb-4">
        <div className="grid grid-cols-2 gap-1 rounded-lg border border-line bg-white/[0.02] p-1 text-[13px] font-semibold">
          <button onClick={() => { setSide("buy"); setReview(false); }} className={`rounded-md py-2 ${side === "buy" ? "bg-up text-slate-900" : "text-slate-400"}`}>Buy</button>
          <button onClick={() => { setSide("sell"); setReview(false); }} className={`rounded-md py-2 ${side === "sell" ? "bg-down text-slate-900" : "text-slate-400"}`}>Sell</button>
        </div>
        <div className="grid grid-cols-2 gap-2 text-[11px] text-slate-400">
          <label className="flex flex-col gap-1">
            Type
            <select value={type} onChange={(e) => { setType(e.target.value as "market" | "limit"); setReview(false); }} className="rounded-lg border border-line bg-white/[0.03] px-3 py-2 text-[14px] text-slate-200">
              <option value="market">Market</option>
              <option value="limit">Limit</option>
            </select>
          </label>
          <label className="flex flex-col gap-1">
            Quantity
            <input type="number" min={0} step={crypto ? 0.0001 : 1} value={qty} onChange={(e) => { setQty(Math.max(0, Number(e.target.value))); setReview(false); }} className="num rounded-lg border border-line bg-white/[0.03] px-3 py-2 text-[14px] text-slate-100" />
          </label>
          {type === "limit" && (
            <label className="col-span-2 flex flex-col gap-1">
              Limit price
              <input type="number" min={0} step={0.01} value={limit} onChange={(e) => { setLimit(e.target.value === "" ? "" : Number(e.target.value)); setReview(false); }} className="num rounded-lg border border-line bg-white/[0.03] px-3 py-2 text-[14px] text-slate-100" />
            </label>
          )}
        </div>
        <dl className="num grid grid-cols-2 gap-y-1.5 rounded-lg border border-line bg-white/[0.02] p-3 text-[12px]">
          <dt className="font-sans text-slate-400">Est. price</dt><dd className="text-right">{fmtPrice(px)}</dd>
          <dt className="font-sans text-slate-400">Est. value</dt><dd className="text-right">{value ? money(value) : "—"}</dd>
          <dt className="font-sans text-slate-400">Share of equity</dt>
          <dd className={`text-right ${share != null && risk && share > risk.max_position_pct ? "text-down" : ""}`}>{share != null ? `${share.toFixed(1)}%` : "—"}</dd>
          <dt className="font-sans text-slate-400">Risk limits</dt>
          <dd className="text-right text-slate-300" title="Checked on the server for every order: max position, max gross exposure, daily loss limit, long only">
            {risk ? `${risk.max_position_pct}% / ${risk.max_gross_pct}% / −${risk.daily_loss_pct}%` : "—"}
          </dd>
        </dl>
        {botOwned && <div className="text-[11px] text-amber-300">The bot holds {symbol}: manual orders in it are refused.</div>}
        {risk?.killed && <div className="text-[11px] text-amber-300">Kill switch engaged: only sells (closing) are allowed.</div>}
        {!review ? (
          <button onClick={() => setReview(true)} disabled={!qty || (type === "limit" && !limit)} className="rounded-lg border border-white/15 bg-white/[0.06] py-3 text-[13px] font-semibold text-slate-100 hover:bg-white/10 disabled:cursor-not-allowed disabled:text-slate-500">
            Review order
          </button>
        ) : (
          <div className="flex gap-2">
            <button onClick={() => setReview(false)} className="flex-1 rounded-lg border border-line py-3 text-[13px] text-slate-300">Back</button>
            <button onClick={submit} disabled={busy} className={`flex-[2] rounded-lg py-3 text-[13px] font-semibold text-slate-900 ${side === "buy" ? "bg-up" : "bg-down"}`}>
              {busy ? "Sending…" : `Confirm ${side} ${qty} ${symbol}`}
            </button>
          </div>
        )}
        {result && <div className={`text-[12px] ${result.ok ? "text-up" : "text-down"}`}>{result.text}</div>}
        <div className="text-[10px] leading-snug text-slate-500">Paper account. Every order is checked by the risk manager before it reaches Alpaca.</div>
      </div>
    </Panel>
  );
}

// ---------------- Signals: the bot's latest decisions ----------------

export function SignalsPanel({ card }: { card: StrategyCard | null }) {
  const rows = (card?.last_decisions ?? []).filter((d) => d.action !== "none");
  return (
    <Panel title="Signals" right={<ExperimentalBadge small />}>
      <div className="px-4 pb-4 text-[12px]">
        {!card?.last_run ? (
          <p className="leading-relaxed text-slate-400">The bot hasn't run yet. Signals from Mean Reversion (close entry) appear here after each 3:45 pm ET run.</p>
        ) : (
          <>
            <p className="mb-2 text-[11px] text-slate-400">
              Run {madrid(card.last_run.at)} Madrid{card.last_run.dry_run ? " · dry run, nothing sent" : ""}
            </p>
            {rows.length === 0 && <p className="text-slate-500">No signals in that run.</p>}
            {rows.map((d) => (
              <div key={d.symbol} className="flex items-center justify-between border-t border-line py-1.5">
                <span className="font-semibold">{d.symbol}</span>
                <span className="text-slate-300">{d.action.replace(/_/g, " ")}</span>
                <span className="num text-slate-400">RSI(2) {d.rsi2 != null ? d.rsi2.toFixed(1) : "—"}</span>
              </div>
            ))}
          </>
        )}
      </div>
    </Panel>
  );
}
