import { QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { type MockInstance, afterEach, beforeEach, expect, test, vi } from "vitest";
import { api } from "../api/client";
import type { IdeaRow, IdeasList } from "../api/types";
import { makeQueryClient } from "../lib/query";
import Ideas from "../pages/Ideas";
import { setPhone } from "./phone";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  act(() => setPhone(false));
});

const plan = { entry: 100, stop: 95, target: 110, rr: 2 };
const base: IdeaRow = {
  symbol: "TRENT", name: "Trent Ltd", state: "flagged", agree_count: 2,
  strategies: [
    { id: 1, name: "Breakout 20", style: "breakout" },
    { id: 2, name: "Quality uptrend", style: "quality" },
  ],
  plan, best_strategy_id: 2, sector: { name: "Retail", rs_1m: 3, rank: 1, of: 9 }, regime_fit: true,
  leaders_rank: 4, live: { n: 30, win_rate: 60 }, last_close: 101, change_pct: 1.2, trigger: null, dist_pct: null,
};
const rows: IdeaRow[] = [
  base,
  { ...base, symbol: "ITC", name: "ITC Ltd", agree_count: 1, strategies: [base.strategies[1]], regime_fit: false,
    live: { n: 4, win_rate: 50 } },
  { ...base, symbol: "FORM", name: "Forming Co", state: "forming", agree_count: 0, strategies: [], regime_fit: false,
    live: { n: 0, win_rate: null }, trigger: 100, dist_pct: 2 },
];

function Where() {
  const l = useLocation();
  return <div data-testid="where">{l.pathname + l.search}</div>;
}

let spy: MockInstance<typeof api.get>;
beforeEach(() => {
  spy = vi.spyOn(api, "get").mockImplementation((path: string) => {
    if (path.startsWith("/ideas")) {
      const q = new URLSearchParams(path.split("?")[1] ?? "");
      let out = rows;
      const style = q.get("style");
      if (style) out = out.filter((r) => r.state === "forming" ? style === "breakout" : r.strategies.some((s) => s.style === style));
      if (q.get("min_agree") === "2") out = out.filter((r) => r.agree_count >= 2);
      return Promise.resolve({ as_of: "2026-11-06", rows: out } satisfies IdeasList);
    }
    if (path === "/strategies") return Promise.resolve([]);
    if (path.startsWith("/signals/ideas")) return Promise.resolve({ total: 0, counts: { open: 0, pending: 0, closed: 0, no_data: 0 }, rows: [] });
    return Promise.reject(new Error(`unexpected ${path}`));
  });
});

const view = (url = "/ideas") =>
  render(
    <QueryClientProvider client={makeQueryClient()}>
      <MemoryRouter initialEntries={[url]}><Ideas /><Where /></MemoryRouter>
    </QueryClientProvider>,
  );
const ideaCalls = () => spy.mock.calls.map((c) => String(c[0])).filter((p) => p.startsWith("/ideas"));
const symbols = () => screen.getAllByRole("link").map((l) => l.textContent).filter((t) => ["TRENT", "ITC", "FORM"].includes(t ?? ""));

test("lists one row per stock, with forming setups marked", async () => {
  view();
  await waitFor(() => expect(symbols()).toEqual(["TRENT", "ITC", "FORM"]));
  expect(screen.getByText("Forming")).toBeTruthy();
  expect(screen.getByText("Breakout 20")).toBeTruthy();
  expect(screen.getAllByText(/Won/)[0].textContent).toMatch(/60%.*of 30/);
  expect(screen.getAllByText(/early days/).length).toBeGreaterThan(0);
});

test("style chip filters through the API", async () => {
  view();
  await waitFor(() => expect(symbols().length).toBe(3));
  fireEvent.click(screen.getByRole("button", { name: "Quality" }));
  await waitFor(() => expect(ideaCalls()).toContain("/ideas?style=quality"));
  await waitFor(() => expect(symbols()).toEqual(["TRENT", "ITC"]));
  expect(screen.getByRole("button", { name: "Quality" }).getAttribute("aria-pressed")).toBe("true");
});

test("2+ strategies agree and suits-the-market filters", async () => {
  view();
  await waitFor(() => expect(symbols().length).toBe(3));
  fireEvent.click(screen.getByRole("button", { name: "2+ strategies agree" }));
  await waitFor(() => expect(ideaCalls()).toContain("/ideas?min_agree=2"));
  await waitFor(() => expect(symbols()).toEqual(["TRENT"]));
  fireEvent.click(screen.getByRole("button", { name: "2+ strategies agree" }));
  await waitFor(() => expect(symbols().length).toBe(3));
  fireEvent.click(screen.getByRole("button", { name: "Suits the market now" }));
  await waitFor(() => expect(symbols()).toEqual(["TRENT"])); // regime_fit is filtered on the page
});

test("clicking a row opens the side panel through ?peek", async () => {
  view();
  await waitFor(() => expect(symbols().length).toBe(3));
  fireEvent.click(screen.getByText("ITC Ltd"));
  expect(screen.getByTestId("where").textContent).toBe("/ideas?peek=ITC");
});

test("a phone shows cards", async () => {
  act(() => setPhone(true));
  view();
  await waitFor(() => expect(screen.getAllByTestId("phone-card").length).toBe(3));
  expect(within(screen.getAllByTestId("phone-card")[0]).getByText("TRENT")).toBeTruthy();
});

test("the History tab shows logged and replayed ideas", async () => {
  view();
  await waitFor(() => expect(symbols().length).toBe(3));
  fireEvent.click(screen.getByRole("tab", { name: "History" }));
  await waitFor(() => expect(spy.mock.calls.some((c) => String(c[0]).startsWith("/signals/ideas"))).toBe(true));
  expect(screen.getByText(/Rows marked "replayed"/)).toBeTruthy();
});

test("a link with ?style= lands filtered, and ?view=history opens History", async () => {
  view("/ideas?style=trend");
  await waitFor(() => expect(ideaCalls()).toContain("/ideas?style=trend"));
  expect(screen.getByRole("button", { name: "Trend" }).getAttribute("aria-pressed")).toBe("true");
  cleanup();
  view("/ideas?min_agree=2&strategy=7");
  await waitFor(() => expect(ideaCalls()).toContain("/ideas?min_agree=2&strategy=7"));
  expect(screen.getByRole("button", { name: "2+ strategies agree" }).getAttribute("aria-pressed")).toBe("true");
  fireEvent.click(screen.getByRole("button", { name: /One strategy/ }));
  expect(screen.getByTestId("where").textContent).toBe("/ideas?min_agree=2");
  cleanup();
  view("/ideas?view=history");
  expect(screen.getByRole("tab", { name: "History" }).getAttribute("aria-selected")).toBe("true");
  fireEvent.click(screen.getByRole("tab", { name: "Today" }));
  expect(screen.getByTestId("where").textContent).toBe("/ideas");
});
