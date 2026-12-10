// Live candle updates: fold a new price into the candle series.
//
// The backend sends finished history; live prices then either update the last
// candle (same period) or open a new one. New candles are placed at
// last.time + k * period, so they line up with however Alpaca aligned the
// history (UTC for crypto, New York midnight for daily stock bars).

export type Candle = {
  time: number; // unix seconds, start of the period
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
};

export const PERIOD_SECONDS: Record<string, number> = {
  "1m": 60,
  "5m": 300,
  "15m": 900,
  "1H": 3600,
  "4H": 14400,
  "1D": 86400,
};

export type TickResult = { candles: Candle[]; kind: "update" | "new" | "ignored" };

export function applyTick(candles: Candle[], price: number, ts: number, period: number): TickResult {
  const last = candles[candles.length - 1];
  if (!last || ts < last.time) return { candles, kind: "ignored" };
  if (ts < last.time + period) {
    const updated = {
      ...last,
      high: Math.max(last.high, price),
      low: Math.min(last.low, price),
      close: price,
    };
    return { candles: [...candles.slice(0, -1), updated], kind: "update" };
  }
  const k = Math.floor((ts - last.time) / period);
  const fresh = { time: last.time + k * period, open: price, high: price, low: price, close: price, volume: 0 };
  return { candles: [...candles, fresh], kind: "new" };
}

// Same recursion as backend/strategies/indicators.py: alpha = 2 / (n + 1).
export function emaNext(prev: number, close: number, n: number): number {
  const alpha = 2 / (n + 1);
  return alpha * close + (1 - alpha) * prev;
}

export type Point = { time: number; value: number };

// Keep an EMA series in step with the candles after a tick.
export function updateEma(ema: Point[], candles: Candle[], kind: TickResult["kind"], n: number): Point[] {
  if (kind === "ignored" || ema.length === 0) return ema;
  const last = candles[candles.length - 1];
  if (kind === "update") {
    // The last candle is still forming: recompute its EMA from the previous bar's final value.
    const prev = ema.length > 1 ? ema[ema.length - 2].value : last.close;
    return [...ema.slice(0, -1), { time: last.time, value: emaNext(prev, last.close, n) }];
  }
  // A new candle: the previous EMA value is final.
  return [...ema, { time: last.time, value: emaNext(ema[ema.length - 1].value, last.close, n) }];
}
