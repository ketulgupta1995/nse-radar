import { QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { api } from "../api/client";
import type { Skipped, SkippedIdea, SkippedSummary } from "../api/types";
import SkippedIdeas, { skippedSentence } from "../components/trades/SkippedIdeas";
import { makeQueryClient } from "../lib/query";

beforeEach(() => vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} }));
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const zero: SkippedSummary = {
  skipped: 0, finished: 0, avg_return_pct: null, waiting: 0, not_reached: 0, open: 0, target: 0, stop: 0,
  timed_out: 0, bought: 0, no_plan: 0,
};
const idea = (id: number, symbol: string, over: Partial<SkippedIdea> = {}): SkippedIdea => ({
  id, symbol, strategy_name: "Breakout", starred_at: "2026-11-02T19:00:00", ref_date: "2026-11-02", unstarred_at: null,
  plan_entry: 101, plan_stop: 95, plan_target: 110, outcome: "target", entry_date: "2026-11-04", entry_fill: 101,
  exit_date: "2026-11-05", exit_price: 110, return_pct: 8.91, last_bar: "2026-11-06", ...over,
});

test("the sentence counts what happened, in plain words", () => {
  expect(skippedSentence({ ...zero, skipped: 6, target: 4, stop: 1, not_reached: 1 })).toBe(
    "You skipped 6 ideas: 4 hit the target, 1 hit the stop, 1 never reached your buy price.",
  );
  expect(skippedSentence({ ...zero, skipped: 1, waiting: 1 })).toBe("You skipped 1 idea: 1 still waiting for your buy price.");
  expect(skippedSentence({ ...zero, bought: 2 })).toBe("You bought 2 stocks you starred, and skipped none.");
  expect(skippedSentence(zero)).toBe("");
});

function show(body: Skipped) {
  vi.spyOn(api, "get").mockImplementation(async () => body as never);
  return render(
    <QueryClientProvider client={makeQueryClient()}>
      <MemoryRouter>
        <SkippedIdeas />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

test("the card lists each starred idea with its result", async () => {
  show({
    summary: { ...zero, skipped: 2, target: 1, stop: 1, finished: 2, avg_return_pct: 1.5 },
    rows: [idea(2, "BBB", { outcome: "stop", return_pct: -5.94 }), idea(1, "AAA")],
  });
  const card = await screen.findByTestId("skipped-ideas");
  expect(within(card).getByTestId("skipped-sentence").textContent).toBe("You skipped 2 ideas: 1 hit the target, 1 hit the stop.");
  expect(within(card).getByText("Hit the stop")).toBeTruthy();
  expect(within(card).getByText("Hit the target")).toBeTruthy();
  expect(within(card).getByText(/finished ideas/)).toBeTruthy();
  expect(within(card).getByText(/Not investment advice/)).toBeTruthy();
});

test("nothing starred yet: no card", async () => {
  const spy = vi.spyOn(api, "get").mockImplementation(async () => ({ summary: zero, rows: [] }) as never);
  render(
    <QueryClientProvider client={makeQueryClient()}>
      <MemoryRouter>
        <SkippedIdeas />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  await vi.waitFor(() => expect(spy).toHaveBeenCalledWith("/trades/skipped"));
  expect(screen.queryByTestId("skipped-ideas")).toBeNull();
});
