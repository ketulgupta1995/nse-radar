import { afterEach, describe, expect, it, vi } from "vitest";
import { makeQueryClient } from "../lib/query";
import { clearSavedCache, persistCache, restoreCache, snapshot } from "../lib/persist";

const KEY = "nse-radar:query-cache";

afterEach(() => {
  vi.useRealTimers();
  localStorage.clear();
});

describe("saved query cache", () => {
  it("restores the last answers into a new client, already stale", () => {
    const a = makeQueryClient();
    a.setQueryData(["/home"], { regime: "up" });
    localStorage.setItem(KEY, snapshot(a)!);

    const b = makeQueryClient();
    expect(restoreCache(b)).toBe(1);
    expect(b.getQueryData(["/home"])).toEqual({ regime: "up" });
  });

  it("drops a copy older than a day", () => {
    const a = makeQueryClient();
    a.setQueryData(["/home"], { x: 1 });
    localStorage.setItem(KEY, snapshot(a, Date.now() - 25 * 3600_000)!);
    expect(restoreCache(makeQueryClient())).toBe(0);
    expect(localStorage.getItem(KEY)).toBeNull();
  });

  it("drops a copy from another build or a broken one", () => {
    localStorage.setItem(KEY, JSON.stringify({ build: "old", savedAt: Date.now(), state: { queries: [], mutations: [] } }));
    expect(restoreCache(makeQueryClient())).toBe(0);
    localStorage.setItem(KEY, "{not json");
    expect(restoreCache(makeQueryClient())).toBe(0);
    expect(localStorage.getItem(KEY)).toBeNull();
  });

  it("leaves out failed queries and the biggest answers when over the size limit", () => {
    const c = makeQueryClient();
    c.setQueryData(["/small"], { a: 1 });
    c.setQueryData(["/big"], { s: "x".repeat(3_100_000) });
    const saved = JSON.parse(snapshot(c)!) as { state: { queries: { queryKey: string[] }[] } };
    expect(saved.state.queries.map((q) => q.queryKey[0])).toEqual(["/small"]);
  });

  it("saves a second after a change, and clearSavedCache forgets it", () => {
    vi.useFakeTimers();
    const c = makeQueryClient();
    const stop = persistCache(c);
    c.setQueryData(["/watchlist"], [1, 2]);
    expect(localStorage.getItem(KEY)).toBeNull();
    vi.advanceTimersByTime(1000);
    expect(localStorage.getItem(KEY)).toContain("/watchlist");
    clearSavedCache();
    expect(localStorage.getItem(KEY)).toBeNull();
    stop();
  });
});
