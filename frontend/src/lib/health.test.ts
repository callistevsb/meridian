import { describe, expect, it } from "vitest";
import { initialHealth, nextHealth, OFFLINE_AFTER } from "./health";

const run = (oks: boolean[]) =>
  oks.reduce((h, ok, i) => nextHealth(h, ok, (i + 1) * 1000), initialHealth);

describe("backend health", () => {
  it("is unknown until the first answer", () => {
    expect(initialHealth.online).toBeNull();
    expect(run([true]).online).toBe(true);
  });

  it("one miss is not an outage", () => {
    const h = run([true, false]);
    expect(h.online).toBe(true);
    expect(h.misses).toBe(1);
  });

  it(`goes offline after ${OFFLINE_AFTER} misses, from the first miss, keeping the last answer`, () => {
    const h = run([true, true, false, false, false]);
    expect(h.online).toBe(false);
    expect(h.lastOk).toBe(2000);
    expect(h.downSince).toBe(3000);
  });

  it("never reached since page load", () => {
    const h = run([false, false]);
    expect(h.online).toBe(false);
    expect(h.lastOk).toBeNull();
  });

  it("recovers on the next answer", () => {
    const h = run([true, false, false, true]);
    expect(h).toEqual({ online: true, misses: 0, lastOk: 4000, downSince: null });
  });
});
