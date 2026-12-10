import type { ReactNode } from "react";
import { useFlash } from "../lib/hooks";
import { price as fmtPrice } from "../lib/format";

export function Panel({
  title,
  right,
  children,
  className = "",
}: {
  title?: ReactNode;
  right?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={`panel flex flex-col ${className}`}>
      {title && (
        <header className="flex items-center justify-between px-4 pt-3.5 pb-2">
          <h2 className="text-[13px] font-semibold tracking-wide text-slate-100">{title}</h2>
          {right && <div className="text-[11px] text-slate-400">{right}</div>}
        </header>
      )}
      {children}
    </section>
  );
}

// Marks parts of the screen that are not wired to real data yet.
export function Placeholder({ phase }: { phase: string }) {
  return (
    <span
      title="Not built yet: shown for layout only, no real data"
      className="rounded-md border border-dashed border-slate-500/50 px-1.5 py-0.5 text-[10px] font-medium tracking-wide text-slate-400 uppercase"
    >
      Placeholder · {phase}
    </span>
  );
}

export function LivePrice({ value, className = "" }: { value: number | undefined; className?: string }) {
  const flash = useFlash(value);
  return (
    <span className={`num rounded px-0.5 ${flash ? `flash-${flash}` : ""} ${className}`}>{fmtPrice(value)}</span>
  );
}

export function Sparkline({ values, up, width = 72, height = 22 }: { values: number[]; up: boolean; width?: number; height?: number }) {
  if (values.length < 2) return <svg width={width} height={height} aria-hidden />;
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min || 1;
  const pts = values
    .map((v, i) => `${((i / (values.length - 1)) * width).toFixed(1)},${(height - 2 - ((v - min) / span) * (height - 4)).toFixed(1)}`)
    .join(" ");
  return (
    <svg width={width} height={height} aria-hidden>
      <polyline points={pts} fill="none" stroke={up ? "var(--color-up)" : "var(--color-down)"} strokeWidth="1.5" strokeLinejoin="round" />
    </svg>
  );
}

export function Meter({ value, color }: { value: number; color: string }) {
  return (
    <div className="h-1.5 w-full overflow-hidden rounded-full bg-white/[0.06]">
      <div className="h-full rounded-full" style={{ width: `${Math.max(0, Math.min(100, value))}%`, background: color }} />
    </div>
  );
}
