import { describe as d, expect, it } from "vitest";
import type { Trade } from "./api";
import { barIndexFor, markersFor, tag } from "./trades";

const t = (over: Partial<Trade>): Trade => ({
  id: "1", time: "2026-12-10T21:00:00Z", symbol: "XLE", side: "buy", qty: 5, price: 90,
  source: "manual", action: "entry", direction: "long", experimental: false, label: "Manual", ...over,
});

d("trade markers", () => {
  it("maps a fill to the bar that contains it", () => {
    const bars = [100, 200, 300];
    expect(barIndexFor(bars, 50)).toBe(-1);
    expect(barIndexFor(bars, 100)).toBe(0);
    expect(barIndexFor(bars, 299)).toBe(1);
    expect(barIndexFor(bars, 999)).toBe(2);
  });

  it("a daily stock bar (00:00 New York) holds that day's 16:00 close fill", () => {
    const day = Date.parse("2026-12-10T05:00:00Z") / 1000; // 00:00 ET
    const next = Date.parse("2026-12-11T05:00:00Z") / 1000;
    const { markers } = markersFor([t({ time: "2026-12-10T21:00:00Z" })], [day, next]);
    expect(markers[0].time).toBe(day);
  });

  it("styles bot and manual trades differently and never by color alone", () => {
    const bot = t({ source: "bot:mean_reversion_close", experimental: true });
    const sell = t({ side: "sell", action: "exit" });
    const { markers } = markersFor([bot, sell], [0]);
    expect(markers[0].text).toBe("MR in");
    expect(markers[1].text).toBe("You out");
    expect(markers[0].color).not.toBe(markers[1].color);
    expect(markers[0].position).toBe("belowBar");
    expect(markers[1].position).toBe("aboveBar");
    expect(tag(t({ side: "sell", action: "entry", direction: "short" }))).toBe("You in");
  });
});
