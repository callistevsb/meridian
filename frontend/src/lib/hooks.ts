import { useEffect, useRef, useState } from "react";
import { getJSON } from "./api";
import { type Health, initialHealth, nextHealth } from "./health";

// Poll a GET endpoint. Keeps the last good data if a later request fails.
export function usePoll<T>(path: string | null, intervalMs: number) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (!path) return;
    let alive = true;
    const load = () =>
      getJSON<T>(path)
        .then((d) => alive && (setData(d), setError(null)))
        .catch((e: Error) => alive && setError(e.message));
    load();
    const id = setInterval(load, intervalMs);
    return () => {
      alive = false;
      clearInterval(id);
    };
  }, [path, intervalMs]);
  return { data, error };
}

export type LivePrice = { price: number; ts: number; size: number; kind: "trade" | "mid" };
export type FeedStatus = { messages: number; seconds_since_last: number | null };
export type StreamStatus = { clients: number; feeds: { stocks: FeedStatus; crypto: FeedStatus } };

// Live prices from the backend's WebSocket, reconnecting with backoff.
export function useLivePrices() {
  const [prices, setPrices] = useState<Record<string, LivePrice>>({});
  const [status, setStatus] = useState<StreamStatus | null>(null);
  const [connected, setConnected] = useState(false);
  const retry = useRef(0);

  useEffect(() => {
    let ws: WebSocket | null = null;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let closed = false;

    const connect = () => {
      const proto = location.protocol === "https:" ? "wss" : "ws";
      ws = new WebSocket(`${proto}://${location.host}/ws/prices`);
      ws.onopen = () => {
        retry.current = 0;
        setConnected(true);
      };
      ws.onmessage = (ev) => {
        const msg = JSON.parse(ev.data);
        if (msg.type === "prices") setPrices((p) => ({ ...p, ...msg.data }));
        else if (msg.type === "status") setStatus({ clients: msg.clients, feeds: msg.feeds });
      };
      ws.onclose = () => {
        setConnected(false);
        if (closed) return;
        const delay = Math.min(10_000, 500 * 2 ** retry.current++);
        timer = setTimeout(connect, delay);
      };
    };
    connect();
    return () => {
      closed = true;
      clearTimeout(timer);
      ws?.close();
    };
  }, []);

  return { prices, status, connected };
}

// Ticks once a second (for the clock).
export function useNow(ms = 1000) {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const id = setInterval(() => setNow(new Date()), ms);
    return () => clearInterval(id);
  }, [ms]);
  return now;
}

// Remembers the previous value to flash green/red when a price moves.
export function useFlash(value: number | undefined) {
  const prev = useRef(value);
  const [flash, setFlash] = useState<"" | "up" | "down">("");
  useEffect(() => {
    if (value === undefined || prev.current === undefined) {
      prev.current = value;
      return;
    }
    if (value !== prev.current) {
      setFlash(value > prev.current ? "up" : "down");
      prev.current = value;
      const id = setTimeout(() => setFlash(""), 700);
      return () => clearTimeout(id);
    }
  }, [value]);
  return flash;
}

// Polls /api/health; `onBack` runs when the backend answers again after an outage.
export function useBackendHealth(intervalMs = 5_000, onBack?: () => void) {
  const [health, setHealth] = useState<Health>(initialHealth);
  const back = useRef(onBack);
  back.current = onBack;
  const state = useRef<Health>(initialHealth);
  useEffect(() => {
    let alive = true;
    const check = async () => {
      let ok = false;
      try {
        const r = await fetch("/api/health", { signal: AbortSignal.timeout(3_000), cache: "no-store" });
        ok = r.ok;
      } catch {
        ok = false; // refused, proxy error or timeout
      }
      if (!alive) return;
      const prev = state.current;
      state.current = nextHealth(prev, ok, Date.now());
      setHealth(state.current);
      if (prev.online === false && state.current.online) back.current?.();
    };
    check();
    const id = setInterval(check, intervalMs);
    return () => {
      alive = false;
      clearInterval(id);
    };
  }, [intervalMs]);
  return health;
}
