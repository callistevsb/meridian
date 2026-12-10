import { useState } from "react";
import { ChartPanel } from "./components/ChartPanel";
import { OfflineBanner } from "./components/OfflineBanner";
import { NewsPanel, PositionsOrders, RiskPanel } from "./components/Panels";
import { TickerTape } from "./components/TickerTape";
import { TopBar } from "./components/TopBar";
import { OrderTicket, SignalsPanel, StrategyPanel } from "./components/Trading";
import { Watchlist } from "./components/Watchlist";
import type { Account, Clock, IndexRow, Order, Position, RiskInfo, StrategyCard, Trade, WatchRow } from "./lib/api";
import { useBackendHealth, useLivePrices, usePoll } from "./lib/hooks";

// Every number on this screen comes from the backend (paper account + Alpaca
// market data). Orders go through the backend's risk manager.
export default function App() {
  const [selected, setSelected] = useState("NVDA");
  const [tick, setTick] = useState(0); // bump to refresh right after an action
  const refresh = () => setTick((t) => t + 1);
  const health = useBackendHealth(5_000, refresh); // reload everything when it's back
  const offline = health.online === false;
  const { prices, status, connected } = useLivePrices();
  const account = usePoll<Account>("/api/account", 5_000);
  const positions = usePoll<Position[]>(`/api/positions?r=${tick}`, 5_000);
  const orders = usePoll<Order[]>(`/api/orders?r=${tick}`, 10_000);
  const clock = usePoll<Clock>("/api/clock", 60_000);
  const watch = usePoll<WatchRow[]>("/api/watchlist", 60_000);
  const indices = usePoll<IndexRow[]>("/api/indices", 60_000);
  const strategies = usePoll<StrategyCard[]>(`/api/strategies?r=${tick}`, 15_000);
  const trades = usePoll<Trade[]>(`/api/trades?r=${tick}`, 30_000);
  const risk = usePoll<RiskInfo>(`/api/risk?r=${tick}`, 15_000);

  const row = watch.data?.find((r) => r.symbol === selected);
  const card = strategies.data?.[0] ?? null;

  return (
    <>
    <OfflineBanner health={health} />
    <div
      className={`mx-auto flex min-h-full max-w-[1500px] flex-col transition ${offline ? "opacity-60 saturate-50" : ""}`}
      aria-busy={offline}
    >
      <TopBar
        account={account.data}
        accountError={account.error}
        indices={indices.data}
        clock={clock.data}
        prices={prices}
        status={status}
        connected={connected}
        card={card}
        killed={risk.data?.killed ?? card?.killed ?? false}
        onKill={refresh}
      />
      <TickerTape rows={watch.data} prices={prices} />

      <main className="grid flex-1 gap-4 p-4 lg:grid-cols-[270px_minmax(0,1fr)_320px]">
        <div className="flex flex-col gap-4">
          <Watchlist rows={watch.data} error={watch.error} prices={prices} selected={selected} onSelect={setSelected} />
          <RiskPanel account={account.data} positions={positions.data} prices={prices} risk={risk.data} />
        </div>

        <div className="flex min-w-0 flex-col gap-4">
          <ChartPanel symbol={selected} row={row} live={prices[selected]} trades={trades.data} />
          <StrategyPanel card={card} trades={trades.data} onToggled={refresh} onSelectSymbol={setSelected} />
          <PositionsOrders positions={positions.data} orders={orders.data} prices={prices} error={positions.error} botSymbols={risk.data?.bot_symbols ?? []} />
        </div>

        <div className="flex flex-col gap-4">
          <OrderTicket symbol={selected} row={row} live={prices[selected]} account={account.data} risk={risk.data} onPlaced={refresh} />
          <SignalsPanel card={card} />
          <NewsPanel />
        </div>
      </main>
      <footer className="px-5 pb-4 text-[10px] text-slate-600">
        Paper trading only · every order passes the risk manager · Mean Reversion bot = forward test, experimental, not validated · stock prices: IEX exchange (free plan) · crypto: Alpaca crypto feed
      </footer>
    </div>
    </>
  );
}
