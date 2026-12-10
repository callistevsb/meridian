import {
  CandlestickSeries,
  ColorType,
  CrosshairMode,
  HistogramSeries,
  LineSeries,
  TickMarkType,
  createChart,
  createSeriesMarkers,
  type ISeriesMarkersPluginApi,
  type SeriesMarker,
  type Time,
  type IChartApi,
  type ISeriesApi,
  type UTCTimestamp,
} from "lightweight-charts";
import { useEffect, useRef, useState } from "react";
import type { BarsPayload, Trade, WatchRow } from "../lib/api";
import { getJSON } from "../lib/api";
import { applyTick, PERIOD_SECONDS, updateEma, type Candle, type Point } from "../lib/candles";
import { madrid, newYork, pct, price as fmtPrice, tone } from "../lib/format";
import type { LivePrice } from "../lib/hooks";
import { shownQuote } from "../lib/quotes";
import { BOT_COLOR, MANUAL_COLOR, describe, isBot, markersFor } from "../lib/trades";
import { ExperimentalBadge } from "./Trading";
import { LivePrice as Live, Panel } from "./ui";

const TIMEFRAMES = ["1m", "5m", "15m", "1H", "4H", "1D"] as const;
const UP = "#5ee0a0";
const DOWN = "#f0657a";

const FEED_NOTE: Record<BarsPayload["feed"], string> = {
  sip: "Daily bars: all US exchanges, split/dividend adjusted",
  iex: "Intraday bars: IEX exchange only (free plan), so volume is a small share of the market",
  crypto: "Crypto bars: Alpaca crypto feed",
};

type Series = {
  candles: ISeriesApi<"Candlestick">;
  volume: ISeriesApi<"Histogram">;
  ema20: ISeriesApi<"Line">;
  ema50: ISeriesApi<"Line">;
};

const ts = (t: number) => t as UTCTimestamp;

// Intraday: labels in the computer's local time zone (the library defaults to UTC).
// Daily: a bar's timestamp is midnight of its date in UTC (crypto) or 00:00 New York
// = 04:00/05:00 UTC (stocks), so reading the date in UTC gives the right day everywhere.
function timeFormatting(daily: boolean) {
  const tz = daily ? "UTC" : undefined;
  return {
    localization: {
      timeFormatter: (t: number) =>
        new Date(t * 1000).toLocaleString([], daily ? { dateStyle: "medium", timeZone: tz } : { dateStyle: "medium", timeStyle: "short" }),
    },
    timeScale: {
      timeVisible: !daily,
      tickMarkFormatter: (time: number, type: TickMarkType) => {
        const d = new Date(time * 1000);
        if (type === TickMarkType.Year) return d.toLocaleDateString([], { year: "numeric", timeZone: tz });
        if (type === TickMarkType.Month) return d.toLocaleDateString([], { month: "short", timeZone: tz });
        if (type === TickMarkType.DayOfMonth) return d.toLocaleDateString([], { day: "numeric", timeZone: tz });
        return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false });
      },
    },
  };
}
const volBar = (c: Candle) => ({ time: ts(c.time), value: c.volume, color: c.close >= c.open ? "rgba(94,224,160,0.35)" : "rgba(240,101,122,0.35)" });

export function ChartPanel({ symbol, row, live, trades }: { symbol: string; row: WatchRow | undefined; live: LivePrice | undefined; trades: Trade[] | null }) {
  const [timeframe, setTimeframe] = useState<(typeof TIMEFRAMES)[number]>("1D");
  const [showEma, setShowEma] = useState(true);
  const [showVol, setShowVol] = useState(true);
  const [payload, setPayload] = useState<BarsPayload | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [candles, setCandles] = useState<Candle[]>([]);
  const [ema20, setEma20] = useState<Point[]>([]);
  const [ema50, setEma50] = useState<Point[]>([]);
  const [showTrades, setShowTrades] = useState(true);
  const [hover, setHover] = useState<{ x: number; y: number; trades: Trade[] } | null>(null);
  const markerApi = useRef<ISeriesMarkersPluginApi<Time> | null>(null);
  const byBar = useRef<Map<number, Trade[]>>(new Map());

  const box = useRef<HTMLDivElement>(null);
  const chart = useRef<IChartApi | null>(null);
  const series = useRef<Series | null>(null);

  // Create the chart once.
  useEffect(() => {
    if (!box.current) return;
    const c = createChart(box.current, {
      autoSize: true,
      layout: { background: { type: ColorType.Solid, color: "transparent" }, textColor: "#8b93a3", fontSize: 11, attributionLogo: false },
      grid: { vertLines: { color: "rgba(255,255,255,0.04)" }, horzLines: { color: "rgba(255,255,255,0.04)" } },
      crosshair: { mode: CrosshairMode.Normal },
      rightPriceScale: { borderColor: "rgba(255,255,255,0.08)" },
      timeScale: {
        borderColor: "rgba(255,255,255,0.08)",
        timeVisible: true,
        secondsVisible: false,
        rightOffset: 4,
      },
    });
    const candlesSeries = c.addSeries(CandlestickSeries, { upColor: UP, downColor: DOWN, borderVisible: false, wickUpColor: UP, wickDownColor: DOWN });
    const volume = c.addSeries(HistogramSeries, { priceScaleId: "vol", priceFormat: { type: "volume" }, lastValueVisible: false, priceLineVisible: false });
    c.priceScale("vol").applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } });
    const line = { lineWidth: 2 as const, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false };
    const e20 = c.addSeries(LineSeries, { ...line, color: "#5b9cf6" });
    const e50 = c.addSeries(LineSeries, { ...line, color: "#f2b84b" });
    chart.current = c;
    series.current = { candles: candlesSeries, volume, ema20: e20, ema50: e50 };
    markerApi.current = createSeriesMarkers(candlesSeries, []);
    // Hover: show every trade on the bar under the crosshair.
    c.subscribeCrosshairMove((param) => {
      const list = param.time != null ? byBar.current.get(param.time as number) : undefined;
      if (!list || !param.point) return setHover(null);
      setHover({ x: param.point.x, y: param.point.y, trades: list });
    });
    return () => {
      markerApi.current = null;
      c.remove();
      chart.current = null;
      series.current = null;
    };
  }, []);

  // Load history when the symbol or timeframe changes.
  useEffect(() => {
    if (!symbol) return;
    let alive = true;
    setError(null);
    getJSON<BarsPayload>(`/api/bars?symbol=${encodeURIComponent(symbol)}&timeframe=${timeframe}`)
      .then((p) => {
        if (!alive || !series.current) return;
        setPayload(p);
        setCandles(p.bars);
        setEma20(p.ema20);
        setEma50(p.ema50);
        const s = series.current;
        s.candles.setData(p.bars.map((b) => ({ ...b, time: ts(b.time) })));
        s.volume.setData(p.bars.map(volBar));
        s.ema20.setData(p.ema20.map((e) => ({ ...e, time: ts(e.time) })));
        s.ema50.setData(p.ema50.map((e) => ({ ...e, time: ts(e.time) })));
        chart.current?.applyOptions(timeFormatting(timeframe === "1D"));
        chart.current?.timeScale().fitContent();
      })
      .catch((e: Error) => alive && setError(e.message));
    return () => {
      alive = false;
    };
  }, [symbol, timeframe]);

  // Fold each live price into the last candle (or open a new one).
  useEffect(() => {
    if (!live || !series.current || !candles.length || payload?.symbol !== symbol || payload?.timeframe !== timeframe) return;
    const tick = applyTick(candles, live.price, live.ts, PERIOD_SECONDS[timeframe]);
    if (tick.kind === "ignored") return;
    const last = tick.candles[tick.candles.length - 1];
    const n20 = updateEma(ema20, tick.candles, tick.kind, 20);
    const n50 = updateEma(ema50, tick.candles, tick.kind, 50);
    const s = series.current;
    s.candles.update({ ...last, time: ts(last.time) });
    s.volume.update(volBar(last));
    s.ema20.update({ ...n20[n20.length - 1], time: ts(last.time) });
    s.ema50.update({ ...n50[n50.length - 1], time: ts(last.time) });
    setCandles(tick.candles);
    setEma20(n20);
    setEma50(n50);
    // Runs only when a new live price arrives; it reads the latest candle/EMA state.
  }, [live?.ts, live?.price]);

  useEffect(() => {
    series.current?.ema20.applyOptions({ visible: showEma });
    series.current?.ema50.applyOptions({ visible: showEma });
  }, [showEma]);
  useEffect(() => {
    series.current?.volume.applyOptions({ visible: showVol });
  }, [showVol]);

  // Trade markers: recomputed when trades, bars or the toggle change.
  const barKey = payload ? `${payload.symbol}|${payload.timeframe}|${payload.bars.length}` : "";
  useEffect(() => {
    if (!markerApi.current) return;
    const mine = (trades ?? []).filter((t) => t.symbol === symbol);
    const { markers, byBar: map } = markersFor(showTrades && payload?.symbol === symbol ? mine : [], payload?.bars.map((b) => b.time) ?? []);
    byBar.current = map;
    markerApi.current.setMarkers(markers.map((m) => ({ ...m, time: ts(m.time) })) as SeriesMarker<Time>[]);
  }, [trades, barKey, showTrades, symbol]);

  const last = candles[candles.length - 1];
  const q = row ? shownQuote(row, live) : last ? { price: last.close, change: null, live: false, kind: "snapshot" as const } : null;
  const e20 = ema20[ema20.length - 1]?.value;
  const e50 = ema50[ema50.length - 1]?.value;
  const trendUp = e20 != null && e50 != null ? e20 > e50 : null;

  return (
    <Panel className="min-h-[560px]">
      <div className="flex flex-wrap items-end justify-between gap-3 px-4 pt-4">
        <div>
          <div className="text-[12px] text-slate-400">{row?.name ?? (symbol ? "Bot universe ETF" : "…")}</div>
          <div className="flex items-baseline gap-3">
            <span className="text-[28px] font-bold tracking-tight">{symbol}</span>
            <Live value={q?.price} className={`text-[28px] font-semibold ${tone(q?.change)}`} />
            <span className={`num rounded-md px-2 py-0.5 text-[13px] ${q && (q.change ?? 0) >= 0 ? "bg-up/15 text-up" : "bg-down/15 text-down"}`}>{pct(q?.change)}</span>
            {q?.kind === "mid" && <span className="text-[11px] text-slate-500" title="Crypto trades are sparse on Alpaca's feed; between trades the price is the bid/ask midpoint">mid price</span>}
          </div>
        </div>
        <div className="num flex gap-4 text-[12px] text-slate-400">
          <span>O <span className="text-slate-200">{fmtPrice(last?.open)}</span></span>
          <span>H <span className="text-slate-200">{fmtPrice(last?.high)}</span></span>
          <span>L <span className="text-slate-200">{fmtPrice(last?.low)}</span></span>
          <span>Prev close <span className="text-slate-200">{fmtPrice(row?.prev_close)}</span></span>
        </div>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2 px-4 pt-3">
        <div className="flex gap-1 rounded-lg border border-line bg-white/[0.02] p-1">
          {TIMEFRAMES.map((tf) => (
            <button key={tf} onClick={() => setTimeframe(tf)} className={`num rounded-md px-2.5 py-1 text-[12px] ${tf === timeframe ? "bg-white/10 text-white" : "text-slate-400 hover:text-slate-200"}`}>
              {tf}
            </button>
          ))}
        </div>
        <div className="flex gap-2 text-[12px]">
          <Toggle on={showEma} onClick={() => setShowEma((v) => !v)} dot="#5b9cf6">EMA 20/50</Toggle>
          <Toggle on={showTrades} onClick={() => setShowTrades((v) => !v)} title="Trade markers: violet MR = the bot (experimental), sky You = your manual trades. Hover a marker's bar for details." dot={BOT_COLOR}>Trades</Toggle>
          <Toggle on={showVol} onClick={() => setShowVol((v) => !v)} dot="#cbd5e1">Volume</Toggle>
        </div>
      </div>

      <div className="relative mx-2 mt-2 h-[380px]">
        <div ref={box} className="absolute inset-0" />
        {hover && (
          <div className="pointer-events-none absolute z-10 w-72 rounded-lg border border-line bg-[#0f1420]/95 p-2.5 text-[11px] shadow-xl" style={{ left: Math.min(hover.x + 14, (box.current?.clientWidth ?? 600) - 300), top: Math.max(4, hover.y - 20) }}>
            {hover.trades.map((t) => (
              <div key={`${t.id}-${t.action}`} className="border-b border-line py-1 last:border-0">
                <div className="flex items-center gap-1.5 font-semibold text-slate-100">
                  <span className="h-2 w-2 rounded-full" style={{ background: isBot(t) ? BOT_COLOR : MANUAL_COLOR }} />
                  {isBot(t) ? "Mean Reversion bot" : "Manual"}
                  {isBot(t) && <ExperimentalBadge small />}
                </div>
                <div className="num text-slate-200">{describe(t)}</div>
                <div className="num text-slate-400">{madrid(t.time)} Madrid · {newYork(t.time)} ET</div>
              </div>
            ))}
          </div>
        )}
        {error && <div className="absolute inset-0 grid place-items-center text-[13px] text-down">Couldn't load bars: {error}</div>}
      </div>
      {payload && <div className="px-4 text-[10px] text-slate-500">{FEED_NOTE[payload.feed]}</div>}

      <div className="grid grid-cols-2 gap-2 p-3 md:grid-cols-4">
        <Tile label="EMA 20" color="#5b9cf6" value={fmtPrice(e20)} />
        <Tile label="EMA 50" color="#f2b84b" value={fmtPrice(e50)} />
        <Tile label="RSI 14" color="#a78bfa" value={payload?.rsi14 != null ? payload.rsi14.toFixed(1) : "—"} hint="As of the last loaded bar" />
        <Tile
          label="Trend (EMA 20 vs 50)"
          color={trendUp ? UP : DOWN}
          value={trendUp == null ? "—" : trendUp ? "Uptrend" : "Downtrend"}
          valueClass={trendUp == null ? "" : trendUp ? "text-up" : "text-down"}
        />
      </div>
      {!payload && !error && <div className="pb-3 text-center text-[11px] text-slate-500">Loading bars…</div>}
    </Panel>
  );
}

function Toggle({ on, onClick, disabled, title, dot, children }: { on: boolean; onClick?: () => void; disabled?: boolean; title?: string; dot: string; children: string }) {
  return (
    <button
      onClick={onClick}
      disabled={disabled}
      title={title}
      className={`flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 ${disabled ? "cursor-not-allowed border-line text-slate-600" : on ? "border-white/15 bg-white/[0.06] text-slate-100" : "border-line text-slate-400 hover:text-slate-200"}`}
    >
      <span className="h-2 w-2 rounded-full" style={{ background: disabled ? "#475569" : dot, opacity: on || disabled ? 1 : 0.4 }} />
      {children}
    </button>
  );
}

function Tile({ label, color, value, valueClass = "", hint }: { label: string; color: string; value: string; valueClass?: string; hint?: string }) {
  return (
    <div className="rounded-lg border border-line bg-white/[0.02] px-3 py-2" title={hint}>
      <div className="flex items-center gap-1.5 text-[11px] text-slate-400">
        <span className="h-0.5 w-3 rounded" style={{ background: color }} />
        {label}
      </div>
      <div className={`num mt-0.5 text-[15px] font-semibold ${valueClass}`}>{value}</div>
    </div>
  );
}
