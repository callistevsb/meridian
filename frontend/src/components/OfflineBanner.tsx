import type { Health } from "../lib/health";
import { madrid } from "../lib/format";

const START_API = "uv run uvicorn backend.api.app:app --host 127.0.0.1 --port 8000";

const time = (ms: number | null) => (ms == null ? null : madrid(new Date(ms).toISOString()));

// Shown when /api/health has stopped answering: everything on screen is frozen.
export function OfflineBanner({ health }: { health: Health }) {
  if (health.online !== false) return null;
  const last = time(health.lastOk);
  return (
    <div
      role="alert"
      className="sticky top-0 z-50 border-b border-red-500/40 bg-red-950/90 px-4 py-2.5 text-[13px] text-red-50 backdrop-blur"
    >
      <div className="mx-auto flex max-w-[1500px] flex-wrap items-center gap-x-4 gap-y-1">
        <span className="flex items-center gap-2 font-semibold">
          <span className="h-2 w-2 animate-pulse rounded-full bg-red-400" aria-hidden />
          Backend offline{health.downSince ? ` since ${time(health.downSince)} Madrid` : ""}
        </span>
        <span className="text-red-100/90">
          {last
            ? `Numbers below are frozen at ${last} Madrid. `
            : "Nothing has loaded from the backend yet. "}
          Orders and the kill switch need the backend. The bot runs on its own and is not affected.
        </span>
        <span className="text-red-100/80">
          Start it in Terminal: <code className="num rounded bg-black/40 px-1.5 py-0.5 text-red-50">{START_API}</code>
        </span>
      </div>
    </div>
  );
}
