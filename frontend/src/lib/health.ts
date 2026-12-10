// Backend reachability, from polling /api/health. Pure logic, tested in health.test.ts.
//
// Offline only after OFFLINE_AFTER misses in a row, so one slow request doesn't
// flash the banner. `lastOk` is the last time the backend answered: every number
// on screen is at least that old while offline.

export const OFFLINE_AFTER = 2;

export type Health = {
  online: boolean | null; // null until the first answer or OFFLINE_AFTER misses
  misses: number;
  lastOk: number | null; // ms
  downSince: number | null; // ms, first miss of the current outage
};

export const initialHealth: Health = { online: null, misses: 0, lastOk: null, downSince: null };

export function nextHealth(h: Health, ok: boolean, now: number): Health {
  if (ok) return { online: true, misses: 0, lastOk: now, downSince: null };
  const misses = h.misses + 1;
  return {
    online: misses >= OFFLINE_AFTER ? false : h.online,
    misses,
    lastOk: h.lastOk,
    downSince: h.downSince ?? now,
  };
}
