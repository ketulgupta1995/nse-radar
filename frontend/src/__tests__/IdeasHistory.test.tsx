import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, test, vi } from "vitest";

import { api } from "../api/client";
import type { Idea, IdeasPage } from "../api/types";
import IdeasHistory from "../components/ideas/IdeasHistory";
import { makeQueryClient } from "../lib/query";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
});

const outcome = {
  status: "open", entry_date: "2026-01-06", entry_fill: 100, gap_pct: 0, exit_date: null, exit_fill: null,
  exit_reason: null, days_held: 3, return_pct: 2.5, r_multiple: 0.6, mfe_r: 1.2, mae_r: -0.3, excess_pct: null,
};

const idea: Idea = {
  id: 1, symbol: "TCS", name: "Tata Consultancy", first_as_of: "2026-01-05", last_as_of: "2026-01-07", score: 74,
  reasons: ["Strong trend"], planned_entry: 100, planned_stop: 95, planned_target: 110, current_price: 102.5,
  seen: [
    { signal_id: 1, as_of: "2026-01-05", source: "strategy", strategy_id: 1, strategy_name: "Momentum", rank: null, score: 70 },
    { signal_id: 2, as_of: "2026-01-06", source: "strategy", strategy_id: 2, strategy_name: "Value", rank: null, score: 74 },
    { signal_id: 3, as_of: "2026-01-07", source: "shortlist", strategy_id: 0, strategy_name: null, rank: 2, score: 74 },
  ],
  outcome,
};

const closedIdea: Idea = {
  ...idea, id: 9, symbol: "INFY", name: "Infosys", seen: [idea.seen[0]],
  outcome: { ...outcome, status: "closed", exit_date: "2026-01-20", exit_reason: "Hit target", return_pct: 8 },
};

function mock(rows: Idea[]) {
  return vi.spyOn(api, "get").mockImplementation((path: string) => {
    if (path === "/strategies") return Promise.resolve([{ id: 1, name: "Momentum", enabled: true }, { id: 7, name: "Swing dip", enabled: false }]);
    const page: IdeasPage = { total: rows.length, counts: { open: 4, pending: 2, closed: 7, no_data: 0 }, rows };
    if (path.includes("status=closed")) return Promise.resolve({ ...page, rows: [closedIdea] });
    return Promise.resolve(page);
  });
}

const view = () =>
  render(
    <QueryClientProvider client={makeQueryClient()}>
      <MemoryRouter><IdeasHistory /></MemoryRouter>
    </QueryClientProvider>,
  );
const ideaCalls = (spy: ReturnType<typeof mock>) =>
  spy.mock.calls.map((c) => String(c[0])).filter((p) => p.startsWith("/signals/ideas"));

test("default load asks for open ideas in the last 90 days and shows tab counts", async () => {
  const spy = mock([idea]);
  view();
  await waitFor(() => expect(screen.getAllByText("TCS").length).toBeGreaterThan(0));
  const first = ideaCalls(spy)[0];
  expect(first).toMatch(/^\/signals\/ideas\?status=open&since=\d{4}-\d{2}-\d{2}&limit=50&offset=0$/);
  const tabs = screen.getAllByRole("tab");
  expect(tabs.map((t) => t.textContent)).toEqual(["Open4", "Pending entry2", "Closed7", "All13"]);
  expect(screen.getByText("+2 more days")).toBeTruthy();
  expect(screen.getAllByText("Momentum").some((e) => e.tagName !== "OPTION")).toBe(true);
});

test("closed tab shows how ideas ended and refetches", async () => {
  const spy = mock([idea]);
  view();
  await waitFor(() => expect(screen.getAllByText("TCS").length).toBeGreaterThan(0));
  fireEvent.click(screen.getByRole("tab", { name: /Closed/ }));
  await waitFor(() => expect(screen.getAllByText(/Hit target/).length).toBeGreaterThan(0));
  expect(ideaCalls(spy).some((p) => p.includes("status=closed"))).toBe(true);
  expect(screen.getAllByText(/Hit target/).length).toBeGreaterThan(0);
});

test("search box refetches with q after the debounce", async () => {
  const spy = mock([idea]);
  view();
  await waitFor(() => expect(screen.getAllByText("TCS").length).toBeGreaterThan(0));
  vi.useFakeTimers();
  fireEvent.change(screen.getByLabelText("Find a stock"), { target: { value: "tcs" } });
  await act(async () => {
    vi.advanceTimersByTime(300);
  });
  vi.useRealTimers();
  await waitFor(() => expect(ideaCalls(spy).some((p) => p.includes("q=tcs"))).toBe(true));
});

test("rows show the plan, best/worst points and reasons without a side card", async () => {
  mock([idea]);
  view();
  await waitFor(() => expect(screen.getByText("Strong trend")).toBeTruthy());
  expect(screen.getByText("₹100.00")).toBeTruthy();
  expect(screen.getByText("₹102.50")).toBeTruthy();
  expect(screen.getByText("₹95.00")).toBeTruthy();
  expect(screen.getByText("₹110.00")).toBeTruthy();
  expect(screen.getByText("+1.2R")).toBeTruthy();
  expect(screen.getByText("-0.3R")).toBeTruthy();
  expect(screen.queryByText(/Select an idea/)).toBeNull();
});

test("replayed signals are labelled and can be asked for", async () => {
  const replayed: Idea = {
    ...idea, id: 5, symbol: "WIPRO", name: "Wipro",
    seen: [{ signal_id: 9, as_of: "2026-11-12", source: "replay", strategy_id: 7, strategy_name: "Swing dip", rank: null, score: null }],
  };
  const spy = mock([replayed]);
  view();
  await waitFor(() => expect(screen.getAllByText("WIPRO").length).toBeGreaterThan(0));
  expect(screen.getAllByText("Swing dip (replayed)").length).toBeGreaterThan(0);
  fireEvent.change(screen.getByLabelText(/^Source/), { target: { value: "replay" } });
  await waitFor(() => expect(ideaCalls(spy).some((p) => p.includes("source=replay"))).toBe(true));
});

test("only switched on: asks for only_on and narrows the strategy list", async () => {
  localStorage.clear();
  const spy = mock([idea]);
  view();
  await waitFor(() => expect(screen.getAllByText("TCS").length).toBeGreaterThan(0));
  expect(screen.getByRole("option", { name: "Swing dip" })).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Only switched on" }));
  await waitFor(() => expect(ideaCalls(spy).some((p) => p.includes("only_on=true"))).toBe(true));
  expect(screen.queryByRole("option", { name: "Swing dip" })).toBeNull();
  localStorage.clear();
});
