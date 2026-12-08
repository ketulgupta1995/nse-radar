import { QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { api } from "../api/client";
import type { ReviewStrategy, WeeklyReview } from "../api/types";
import { makeQueryClient, queryClient } from "../lib/query";
import Review from "../pages/Review";

beforeEach(() => vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} }));
afterEach(() => {
  cleanup();
  queryClient.clear();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const strat = (id: number, name: string, verdict: ReviewStrategy["verdict"], over: Partial<ReviewStrategy> = {}): ReviewStrategy => ({
  id, name, style: "breakout", pinned: false, enabled: true, live: { n: 30, win_rate: 55, avg_r: 0.4 }, bt12_win_rate: 60,
  week: { signals: 2, closed: 1, wins: 1, avg_return_pct: 4 }, verdict, why: `${name} why`, ...over,
});

const review: WeeklyReview = {
  at: "2026-12-13T10:00:05", from: "2026-12-07", to: "2026-12-13",
  strategies: [strat(2, "Bad", "turn_off", { live: { n: 25, win_rate: 30, avg_r: -0.2 } }), strat(3, "New", "early"), strat(1, "Good", "keep")],
  alerts: { days: 28, sent: 3, closed: 2, target: 1, stop: 1, other: 0, open: 1, avg_return_pct: 1.5, this_week: 2 },
  skipped: { skipped: 2, finished: 1, avg_return_pct: 8, waiting: 1, not_reached: 0, open: 0, target: 1, stop: 0, timed_out: 0, bought: 0, no_plan: 0 },
  skipped_week: { finished: 1, target: 1, stop: 0 },
  trades: { bought: 0, sold: 1, wins: 1 },
  paper_trades: { bought: 2, sold: 0, wins: 0 },
};

const wrap = (client = makeQueryClient()) =>
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <Review />
      </MemoryRouter>
    </QueryClientProvider>,
  );

test("shows verdicts, what alerts led to, skipped ideas and own trades", async () => {
  vi.spyOn(api, "get").mockResolvedValue(review as never);
  wrap();
  const card = await screen.findByTestId("review-strategies");
  expect(within(card).getByText("1 strategy is worth turning off.")).toBeTruthy();
  expect(within(card).getAllByText("Turn off").length).toBeGreaterThan(0);
  expect(within(card).getByText("Too early")).toBeTruthy();
  expect(screen.getByTestId("review-alerts").textContent).toContain(
    "3 new-idea alerts in the last 4 weeks (2 this week): 1 hit the target, 1 hit the stop, 1 still open.",
  );
  expect(screen.getByTestId("review-skipped").textContent).toContain("You skipped 2 ideas: 1 hit the target, 1 still waiting");
  expect(screen.getByTestId("review-trades").textContent).toContain("sold 1 (1 at a profit)");
  expect(screen.getByTestId("review-paper").textContent).toContain("Paper: you bought 2 stocks and sold 0");
});

test("turning a strategy off is a PATCH, then the review reloads", async () => {
  const get = vi.spyOn(api, "get").mockResolvedValue(review as never);
  const patch = vi.spyOn(api, "patch").mockResolvedValue({} as never);
  wrap(queryClient); // invalidate() refreshes the app-wide client
  const card = await screen.findByTestId("review-strategies");
  const buttons = within(card).getAllByRole("button", { name: "Turn off" });
  fireEvent.click(buttons[0]);
  await waitFor(() => expect(patch).toHaveBeenCalledWith("/strategies/2", { enabled: false }));
  await waitFor(() => expect(get.mock.calls.filter(([p]) => p === "/review").length).toBeGreaterThan(1));
});

test("before the first Sunday", async () => {
  vi.spyOn(api, "get").mockResolvedValue(null as never);
  wrap();
  expect(await screen.findByText("No review yet.")).toBeTruthy();
});
