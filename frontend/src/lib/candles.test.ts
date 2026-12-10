import { describe, expect, it } from "vitest";
import { applyTick, emaNext, updateEma, type Candle } from "./candles";

const base: Candle[] = [
  { time: 1000, open: 10, high: 11, low: 9, close: 10.5, volume: 5 },
  { time: 1300, open: 10.5, high: 10.8, low: 10.2, close: 10.6, volume: 3 },
];

describe("applyTick", () => {
  it("updates high/low/close inside the current period", () => {
    const r = applyTick(base, 11.2, 1450, 300);
    expect(r.kind).toBe("update");
    expect(r.candles.at(-1)).toEqual({ time: 1300, open: 10.5, high: 11.2, low: 10.2, close: 11.2, volume: 3 });
    expect(r.candles).toHaveLength(2);
  });

  it("opens a new candle aligned to the history's grid", () => {
    const r = applyTick(base, 10.1, 1300 + 300 * 2 + 17, 300); // skipped one empty period
    expect(r.kind).toBe("new");
    expect(r.candles.at(-1)).toEqual({ time: 1900, open: 10.1, high: 10.1, low: 10.1, close: 10.1, volume: 0 });
  });

  it("ignores prices older than the last candle", () => {
    expect(applyTick(base, 99, 900, 300).kind).toBe("ignored");
    expect(applyTick([], 99, 900, 300).kind).toBe("ignored");
  });
});

describe("ema", () => {
  it("matches the backend recursion", () => {
    expect(emaNext(10, 12, 3)).toBeCloseTo(0.5 * 12 + 0.5 * 10);
  });

  it("recomputes the forming bar from the previous final value", () => {
    const ema = [
      { time: 1000, value: 10 },
      { time: 1300, value: 10.2 },
    ];
    const tick = applyTick(base, 11, 1400, 300);
    const out = updateEma(ema, tick.candles, tick.kind, 3);
    expect(out.at(-1)!.value).toBeCloseTo(0.5 * 11 + 0.5 * 10);
    // A second tick in the same bar must not compound on the first.
    const tick2 = applyTick(tick.candles, 12, 1500, 300);
    expect(updateEma(out, tick2.candles, tick2.kind, 3).at(-1)!.value).toBeCloseTo(0.5 * 12 + 0.5 * 10);
  });

  it("appends a value for a new bar", () => {
    const ema = [
      { time: 1000, value: 10 },
      { time: 1300, value: 10.2 },
    ];
    const tick = applyTick(base, 11, 1600, 300);
    const out = updateEma(ema, tick.candles, tick.kind, 3);
    expect(out).toHaveLength(3);
    expect(out.at(-1)).toEqual({ time: 1600, value: 0.5 * 11 + 0.5 * 10.2 });
  });
});
