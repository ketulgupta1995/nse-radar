import { act, cleanup, fireEvent, render as rtlRender, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { RouterProvider, createMemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { api } from "../api/client";
import type { BatchDetail, BatchRow, BatchSummary } from "../api/types";
import { routes } from "../routes";
import { setPhone } from "./phone";
import { makeQueryClient } from "../lib/query";

/** Pages read through the shared query cache, so every render gets a fresh one. */
const render = (ui: React.ReactElement) => rtlRender(<QueryClientProvider client={makeQueryClient()}>{ui}</QueryClientProvider>);

vi.mock("../components/backtests/EquityChart", () => ({
  default: () => <div data-testid="chart" />,
  oosMarkerTime: () => null,
}));

beforeEach(() => {
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
  act(() => setPhone(false));
});

const row = (id: number, over: Partial<BatchRow> = {}): BatchRow => ({
  id, name: `Strat ${id}`, status: "done", cagr: 10, excess: 1, ew_cagr: 5, max_drawdown: -20, volatility: 15,
  trades: 40, win_rate: 50, profit_factor: 1.5, avg_hold_days: 8, final_id: null, ...over,
});
const detail = (rows: BatchRow[], counts: BatchDetail["status_counts"] = { done: rows.length }): BatchDetail => ({
  run_id: 7, name: "Swing", created_at: "2026-11-09T10:00:00", status_counts: counts, rows,
});
const summaries: BatchSummary[] = [
  { run_id: 7, name: "Swing", created_at: "2026-11-09T10:00:00", total: 5, done: 4, failed: 1, running: 0,
    best: { id: 3, name: "Strat 3", cagr: 14.5, excess: 2 } },
  { run_id: 2, name: "Batch of 2 backtests", created_at: "2026-11-01T10:00:00", total: 2, done: 0, failed: 0, running: 1, best: null },
];
const wf = { run_id: 7, look: 6, top: 3, configs: 3, months: [{ month: "2025-07", picked: ["Strat 1"], ret_pct: 2 }],
  cagr_pct: 12, win_months_pct: 100, vs_best_single: null, vs_average: 4 };

function mount(path: string) {
  const router = createMemoryRouter(routes.filter((r) => r.path.startsWith("/strategies")).map((r) => ({ path: r.path, element: r.element })),
    { initialEntries: [path] });
  render(<RouterProvider router={router} />);
  return router;
}

function gets(map: Record<string, unknown>) {
  return vi.spyOn(api, "get").mockImplementation((p: string) =>
    p in map ? Promise.resolve(map[p]) : Promise.reject(new Error(`unexpected ${p}`)));
}

test("batch list renders and links; the Batches tab leads to it", async () => {
  gets({ "/backtests/batches": summaries, "/backtests": [], "/cloud/status": { runtime: "local" } });
  const router = mount("/strategies/backtests");
  fireEvent.click(await screen.findByRole("link", { name: "Batches" }));
  const link = await screen.findByRole("link", { name: "Swing" });
  expect(link.getAttribute("href")).toBe("/strategies/backtests/batch/7");
  expect(screen.getByText("4/5")).toBeTruthy();
  expect(screen.getByText("Batch of 2 backtests")).toBeTruthy();
  expect(screen.getByRole("link", { name: "Strat 3" }).getAttribute("href")).toBe("/strategies/backtests/3");
  expect(router.state.location.pathname).toBe("/strategies/backtests/batches");
});

test("batch paths are not taken by /backtests/:id", async () => {
  gets({ "/backtests/batch/7": detail([row(1)]), "/backtests/batch/7/walk-forward?look=6&top=3": wf });
  mount("/strategies/backtests/batch/7");
  expect(await screen.findByRole("heading", { name: "Swing" })).toBeTruthy();
  expect(screen.getByRole("link", { name: "Strat 1" })).toBeTruthy();
});

test("detail sorts by a column, links rows, highlights the best value, and has the walk-forward panel", async () => {
  const rows = [row(1, { cagr: 5 }), row(2, { cagr: 20, final_id: 9 }), row(3, { cagr: 12 })];
  gets({ "/backtests/batch/7": detail(rows), "/backtests/batch/7/walk-forward?look=6&top=3": wf });
  mount("/strategies/backtests/batch/7");
  await screen.findByText("Strat 2");
  expect(screen.getByRole("link", { name: "Strat 2" }).getAttribute("href")).toBe("/strategies/backtests/2");
  expect(screen.getByRole("link", { name: "See result" }).getAttribute("href")).toBe("/strategies/backtests/9");
  expect(await screen.findByTestId("walk-forward")).toBeTruthy();
  expect(screen.getAllByText(/Not investment advice/).length).toBeGreaterThan(0);
  const names = () => within(screen.getAllByRole("table")[0]).getAllByRole("row").slice(1).map((r) => within(r).getAllByRole("link")[0].textContent);
  expect(names()).toEqual(["Strat 1", "Strat 2", "Strat 3"]);
  const best = document.querySelectorAll("[data-best=true]");
  expect(Array.from(best).some((b) => b.textContent?.includes("20"))).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: /Yearly return/ }));
  expect(names()).toEqual(["Strat 1", "Strat 3", "Strat 2"]);
  fireEvent.click(screen.getByRole("button", { name: /Yearly return/ }));
  expect(names()).toEqual(["Strat 2", "Strat 3", "Strat 1"]);
});

test("detail polls every 10 seconds while a row is still running", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const get = gets({
    "/backtests/batch/7": detail([row(1), row(2, { status: "running", cagr: null })], { done: 1, running: 1 }),
    "/backtests/batch/7/walk-forward?look=6&top=3": wf,
  });
  mount("/strategies/backtests/batch/7");
  await screen.findByText("1/2 finished");
  const n = () => get.mock.calls.filter((c) => c[0] === "/backtests/batch/7").length;
  expect(n()).toBe(1);
  await act(async () => { await vi.advanceTimersByTimeAsync(10_000); });
  expect(n()).toBe(2);
});

test("a result page has no walk-forward panel but links to its batch", async () => {
  const bt = {
    id: 3, name: "Strat 3", status: "done", kind: "explore", parent_id: null, run_id: 7, explore_runs: 1, attempt: null,
    created_at: "2026-11-09T10:00:00", finished_at: "x", warnings: [], equity: null, trades: null, metrics: null,
    config: { oos_start: "2020-01-01", end: null },
  };
  const g = gets({ "/backtests/3": bt, "/backtests/batch/7": detail([row(3)]), "/backtests/batch/7/walk-forward?look=6&top=3": wf });
  mount("/strategies/backtests/3");
  const link = await screen.findByRole("link", { name: "Swing" });
  expect(link.getAttribute("href")).toBe("/strategies/backtests/batch/7");
  expect(screen.getByText(/Part of batch/)).toBeTruthy();
  expect(screen.queryByTestId("walk-forward")).toBeNull();
  expect(g.mock.calls.some((c) => String(c[0]).includes("walk-forward"))).toBe(false);
});

test("Run all 23 goes to the batch page", async () => {
  const presets = Array.from({ length: 23 }, (_, i) => ({
    key: `k${i}`, name: `Preset ${i}`, description: "d", entry_rule: { all: [] }, exits: [], origin: "swing",
  }));
  gets({
    "/strategies": presets, "/settings": { holdout_start: "2022-01-01", capital_inr: 500000 },
    "/backtests/exits": [], "/indicators": [], "/fundamentals/fields": [], "/rules/ops": [], "/cloud/status": { runtime: "local" },
    "/backtests/batch/42": detail([row(1)]), "/backtests/batch/42/walk-forward?look=6&top=3": wf,
  });
  vi.spyOn(api, "post").mockResolvedValue({ ids: [1], run_id: 42 });
  const router = mount("/strategies/backtests/new");
  fireEvent.click(await screen.findByText("Run all 23"));
  await waitFor(() => expect(router.state.location.pathname).toBe("/strategies/backtests/batch/42"));
});

test("phone shows a card per row", async () => {
  act(() => setPhone(true));
  gets({ "/backtests/batch/7": detail([row(1), row(2)]), "/backtests/batch/7/walk-forward?look=6&top=3": wf });
  mount("/strategies/backtests/batch/7");
  await screen.findByText("Strat 2");
  expect(screen.getAllByTestId("phone-card")).toHaveLength(2);
});
