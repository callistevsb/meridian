import { useState } from "react";
import { ChartPanel } from "./components/ChartPanel";
import { NewsPanel, OrderTicket, PositionsOrders, RiskPanel, SignalsPanel, StrategyCards } from "./components/Panels";
import { TickerTape } from "./components/TickerTape";
import { TopBar } from "./components/TopBar";
import { Watchlist } from "./components/Watchlist";
import type { Account, Clock, IndexRow, Order, Position, WatchRow } from "./lib/api";
import { useLivePrices, usePoll } from "./lib/hooks";

// Every number on this screen comes from the backend (paper account + Alpaca
// market data). Panels without real data yet are marked "Placeholder".
export default function App() {
  const [selected, setSelected] = useState("NVDA");
  const { prices, status, connected } = useLivePrices();
  const account = usePoll<Account>("/api/account", 5_000);
  const positions = usePoll<Position[]>("/api/positions", 5_000);
  const orders = usePoll<Order[]>("/api/orders", 10_000);
  const clock = usePoll<Clock>("/api/clock", 60_000);
  const watch = usePoll<WatchRow[]>("/api/watchlist", 60_000);
  const indices = usePoll<IndexRow[]>("/api/indices", 60_000);

  const row = watch.data?.find((r) => r.symbol === selected);

  return (
    <div className="mx-auto flex min-h-full max-w-[1500px] flex-col">
      <TopBar
        account={account.data}
        accountError={account.error}
        indices={indices.data}
        clock={clock.data}
        prices={prices}
        status={status}
        connected={connected}
      />
      <TickerTape rows={watch.data} prices={prices} />

      <main className="grid flex-1 gap-4 p-4 lg:grid-cols-[270px_minmax(0,1fr)_320px]">
        <div className="flex flex-col gap-4">
          <Watchlist rows={watch.data} error={watch.error} prices={prices} selected={selected} onSelect={setSelected} />
          <RiskPanel account={account.data} positions={positions.data} prices={prices} />
        </div>

        <div className="flex min-w-0 flex-col gap-4">
          <ChartPanel row={row} live={prices[selected]} />
          <StrategyCards />
          <PositionsOrders positions={positions.data} orders={orders.data} prices={prices} error={positions.error} />
        </div>

        <div className="flex flex-col gap-4">
          <OrderTicket row={row} live={prices[selected]} account={account.data} />
          <SignalsPanel />
          <NewsPanel />
        </div>
      </main>
      <footer className="px-5 pb-4 text-[10px] text-slate-600">
        Paper trading only · read-only dashboard (v0) · stock prices: IEX exchange (free plan) · crypto: Alpaca crypto feed
      </footer>
    </div>
  );
}
