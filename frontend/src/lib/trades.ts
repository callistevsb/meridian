import type { Trade } from "./api";

// Chart markers for trades. Identity is never color alone: every marker carries
// a text tag ("MR" = the Mean Reversion bot, "You" = manual), its position says
// buy (below the bar) or sell (above), and its arrow says the direction.
export const BOT_COLOR = "#a78bfa"; // violet: the experimental bot
export const MANUAL_COLOR = "#38bdf8"; // sky: your own trades

export const isBot = (t: Trade) => t.source.startsWith("bot:");

export function tag(t: Trade) {
  return `${isBot(t) ? "MR" : "You"} ${t.action === "entry" ? "in" : "out"}`;
}

export function describe(t: Trade) {
  const what = `${t.action === "entry" ? "Entry" : "Exit"} ${t.direction}`;
  return `${what} · ${t.side} ${t.qty} @ ${t.price.toFixed(2)}`;
}

// Index of the bar a fill belongs to: the last bar starting at or before the fill.
export function barIndexFor(barTimes: number[], fillSeconds: number): number {
  let lo = 0;
  let hi = barTimes.length - 1;
  if (hi < 0 || fillSeconds < barTimes[0]) return -1;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (barTimes[mid] <= fillSeconds) lo = mid;
    else hi = mid - 1;
  }
  return lo;
}

export type MarkerSpec = {
  time: number;
  position: "aboveBar" | "belowBar";
  shape: "arrowUp" | "arrowDown";
  color: string;
  text: string;
  id: string;
};

export function markersFor(trades: Trade[], barTimes: number[]): { markers: MarkerSpec[]; byBar: Map<number, Trade[]> } {
  const markers: MarkerSpec[] = [];
  const byBar = new Map<number, Trade[]>();
  for (const t of trades) {
    const i = barIndexFor(barTimes, Date.parse(t.time) / 1000);
    if (i < 0) continue;
    const time = barTimes[i];
    const buy = t.side === "buy";
    markers.push({
      time,
      position: buy ? "belowBar" : "aboveBar",
      shape: buy ? "arrowUp" : "arrowDown",
      color: isBot(t) ? BOT_COLOR : MANUAL_COLOR,
      text: tag(t),
      id: `${t.id}-${t.action}`,
    });
    byBar.set(time, [...(byBar.get(time) ?? []), t]);
  }
  markers.sort((a, b) => a.time - b.time);
  return { markers, byBar };
}
