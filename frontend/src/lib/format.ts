export const money = (x: number | null | undefined, digits = 2) =>
  x == null || Number.isNaN(x)
    ? "—"
    : x.toLocaleString("en-US", { style: "currency", currency: "USD", minimumFractionDigits: digits, maximumFractionDigits: digits });

export const signedMoney = (x: number | null | undefined) =>
  x == null ? "—" : `${x >= 0 ? "+" : "−"}${money(Math.abs(x))}`;

export const price = (x: number | null | undefined) => {
  if (x == null || Number.isNaN(x)) return "—";
  const digits = Math.abs(x) >= 1 ? 2 : 4;
  return x.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });
};

export const pct = (x: number | null | undefined, digits = 2) =>
  x == null || Number.isNaN(x) ? "—" : `${x >= 0 ? "+" : "−"}${Math.abs(x).toFixed(digits)}%`;

export const tone = (x: number | null | undefined) =>
  x == null || x === 0 ? "text-slate-300" : x > 0 ? "text-up" : "text-down";

export const nyTime = (d: Date) =>
  d.toLocaleTimeString("en-US", { timeZone: "America/New_York", hour12: false });
