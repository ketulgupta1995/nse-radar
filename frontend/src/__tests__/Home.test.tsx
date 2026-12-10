import { QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { setPhone } from "./phone";

import { api } from "../api/client";
import type { Alert, DashboardSince, HomeData, PlanCard } from "../api/types";
import StatusIndicator from "../components/StatusIndicator";
import { formatDay } from "../lib/dates";
import { makeQueryClient } from "../lib/query";
import Home, { SinceStrip, groupBySymbol, isPlanTime, planReadyText, sinceCount } from "../pages/Home";

beforeEach(() => {
  localStorage.clear();
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const since = (over: Partial<DashboardSince> = {}): DashboardSince => ({
  last_visit_at: "2026-11-06T18:00:00+05:30", alerts: [], new_in_screens: [], positions: [], announcements: [], ...over,
});
const card = (over: Partial<PlanCard> = {}): PlanCard => ({
  symbol: "AAA", name: "Aaa Ltd", starred: false, on_watchlist: false, agree_count: 3, last_close: 100,
  change_pct: 1, sector: "Metals", regime_fit: true, plan: { entry: 100, stop: 95, target: 112, rr: 2.4 },
  strategy: "Breakout", changed: [], ...over,
});
const home = (over: Partial<HomeData> = {}): HomeData => ({
  at: "x", as_of: "2026-11-06",
  regime: { nifty_vs_200dma_pct: 7.1, trendiness: 0.36, vix: 15.1, breadth_pct: 48, label: "trending up",
    suits: ["breakout", "trend"], high_fear: true },
  plan: ["AAA"], plan_cards: [card(), card({ symbol: "BBB", name: "Bbb Ltd", changed: ["new announcement"] })],
  leaders: [
    { symbol: "LEAD", name: "Lead", sector: "Metals", rs_5: 1, rs_21: 9, rs_63: 20, change_pct: 1 },
    { symbol: "OILX", name: "Oil", sector: "Energy", rs_5: 1, rs_21: 5, rs_63: 10, change_pct: 1 },
  ],
  laggards: [{ symbol: "LAGG", name: "Lag", sector: "Metals", rs_5: -1, rs_21: -9, rs_63: -20, change_pct: -1 }],
  sectors: [], changed_overnight: [],
  watchlist_stages: { watching: 0, ready: 0, bought: 0, sold: 0 }, unseen_alerts: 3,
  data: { last_trading_date: "2026-11-06", stale: false, updating: false, checks_open: 0 }, since: null, ...over,
});
const alert = (id: number, symbol: string | null, message: string): Alert => ({
  id, kind: "discover", symbol, message, link: null, severity: "info", dedupe_key: `d${id}`, created_at: "x", seen_at: null,
});

function mockApi(h: HomeData, alerts: Alert[] = []) {
  vi.spyOn(api, "get").mockImplementation((p: string) =>
    Promise.resolve(p === "/home" ? h : p === "/alerts?unseen=1" ? alerts : p === "/health" ? { ok: true } : {}) as never,
  );
  vi.spyOn(api, "patch").mockResolvedValue({} as never);
  return vi.spyOn(api, "post").mockResolvedValue({} as never);
}
function PeekParam() {
  return <span data-testid="peek-param">{useLocation().search}</span>;
}
const page = () =>
  render(
    <QueryClientProvider client={makeQueryClient()}>
      <MemoryRouter><Home /><PeekParam /></MemoryRouter>
    </QueryClientProvider>,
  );

test("formatDay", () => {
  expect(formatDay("2026-11-06")).toMatch(/Fri.*6.*Nov/);
  expect(formatDay(null)).toBe("—");
});

test("plan time runs from 18:00 to 09:00 India time", () => {
  expect(isPlanTime(new Date("2026-11-06T19:00:00+05:30"))).toBe(true);
  expect(isPlanTime(new Date("2026-11-07T08:59:00+05:30"))).toBe(true);
  expect(isPlanTime(new Date("2026-11-06T10:00:00+05:30"))).toBe(false);
  expect(isPlanTime(new Date("2026-11-06T17:59:00+05:30"))).toBe(false);
});

test("heading is 'Plan for tomorrow' at 19:00 and 'Today's check' at 10:00 IST", async () => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date("2026-11-06T19:00:00+05:30"));
  mockApi(home());
  page();
  expect(await screen.findByText("Plan for tomorrow")).toBeTruthy();
  expect(screen.queryByTestId("changed-line")).toBeNull(); // changes are a morning thing
  cleanup();
  vi.setSystemTime(new Date("2026-11-07T10:00:00+05:30"));
  page();
  expect(await screen.findByText("Today's check")).toBeTruthy();
  expect((await screen.findByTestId("changed-line")).textContent).toContain("new announcement");
});

test("regime tiles, words, high fear flag and suits chips link to /ideas", async () => {
  mockApi(home());
  page();
  expect(await screen.findByText("Market: Trending up")).toBeTruthy();
  expect(screen.getByText("High fear")).toBeTruthy();
  const strip = within(screen.getByTestId("regime-strip"));
  expect(strip.getByText("Nifty vs its 200-day average")).toBeTruthy();
  expect(strip.getByText("Trendiness")).toBeTruthy();
  expect(strip.getByText(/India VIX/)).toBeTruthy();
  expect(strip.getByText("0.36")).toBeTruthy();
  expect(strip.getByText("breakout").closest("a")?.getAttribute("href")).toBe("/ideas?style=breakout");
  expect(strip.getByText("trend").closest("a")?.getAttribute("href")).toBe("/ideas?style=trend");
});

test("plan cards show agree count, sector, fit; clicking opens the side panel", async () => {
  mockApi(home());
  page();
  const c = await screen.findByTestId("plan-card-AAA");
  expect(within(c).getByText("3 strategies agree")).toBeTruthy();
  expect(within(c).getByText("Metals")).toBeTruthy();
  expect(within(c).getByText("Suits this market")).toBeTruthy();
  fireEvent.click(c);
  expect(await screen.findByText("?peek=AAA")).toBeTruthy();
});

test("star toggle adds to the watchlist when needed, then stars", async () => {
  const post = mockApi(home({ plan_cards: [card(), card({ symbol: "BBB", on_watchlist: true, starred: true })] }));
  const patch = vi.spyOn(api, "patch").mockResolvedValue({} as never);
  page();
  fireEvent.click(await screen.findByRole("button", { name: "Star AAA to act on tomorrow" }));
  await waitFor(() => expect(patch).toHaveBeenCalledWith("/watchlist/AAA", { starred: true }));
  expect(post).toHaveBeenCalledWith("/watchlist", { symbol: "AAA", plan: { entry: 100, stop: 95, target: 112 } });
  fireEvent.click(screen.getByRole("button", { name: "Un-star BBB" }));
  await waitFor(() => expect(patch).toHaveBeenCalledWith("/watchlist/BBB", { starred: false }));
});

test("alerts are grouped by symbol, with Mark seen per card and Mark all", async () => {
  const list = [alert(1, "AAA", "Stop near"), alert(2, "AAA", "New idea"), alert(3, "BBB", "Results soon")];
  expect(groupBySymbol(list).map((g) => [g.symbol, g.alerts.length])).toEqual([["AAA", 2], ["BBB", 1]]);
  const post = mockApi(home(), list);
  page();
  const cards = await screen.findAllByTestId("alert-card");
  expect(cards.length).toBe(2);
  fireEvent.click(within(cards[0]).getByText("Mark seen"));
  await waitFor(() => expect(post).toHaveBeenCalledWith("/alerts/seen", { ids: [1, 2] }));
  fireEvent.click(screen.getByText("Mark all seen"));
  await waitFor(() => expect(post).toHaveBeenCalledWith("/alerts/seen", undefined));
});

test("leaders board filters by sector chip and links to Markets", async () => {
  mockApi(home());
  page();
  const board = within(await screen.findByTestId("leaders-section"));
  expect(await board.findByText("LEAD")).toBeTruthy();
  expect(board.getByText("OILX")).toBeTruthy();
  fireEvent.click(board.getByRole("button", { name: "Energy" }));
  expect(board.queryByText("LEAD")).toBeNull();
  expect(board.getByText("OILX")).toBeTruthy();
  expect(board.getByText("More").getAttribute("href")).toBe("/markets");
});

test("visit is recorded on leaving, not on load; Refresh now posts", async () => {
  const post = mockApi(home());
  const { unmount } = page();
  await screen.findByText("Plan for tomorrow", {}, { timeout: 2000 }).catch(() => screen.findByText("Today's check"));
  expect(post).not.toHaveBeenCalledWith("/home/visit");
  fireEvent.click(screen.getByText("Refresh now"));
  await waitFor(() => expect(post).toHaveBeenCalledWith("/jobs/refresh"));
  expect(await screen.findAllByText("Updating…")).toBeTruthy();
  unmount();
  expect(post).toHaveBeenCalledWith("/home/visit");
});

test("stale data is flagged", async () => {
  mockApi(home({ data: { last_trading_date: "2026-10-01", stale: true, updating: false, checks_open: 2 } }));
  page();
  expect(await screen.findByText(/out of date/)).toBeTruthy();
  expect(screen.getByText(/2 price checks/)).toBeTruthy();
});

test("since strip is hidden when empty, counts when not, and dismissal is remembered", () => {
  expect(sinceCount(since())).toBe(0);
  const { container } = render(<MemoryRouter><SinceStrip since={since()} /></MemoryRouter>);
  expect(container.firstChild).toBeNull();
  cleanup();
  const s = since({ positions: [{ symbol: "AAA", change_pct_since_visit: -3 }] });
  const r = render(<MemoryRouter><SinceStrip since={s} /></MemoryRouter>);
  expect(screen.getByText("1 position move")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Dismiss" }));
  expect(screen.queryByText("Since you were away")).toBeNull();
  r.unmount();
  render(<MemoryRouter><SinceStrip since={s} /></MemoryRouter>);
  expect(screen.queryByText("Since you were away")).toBeNull();
});

test("status indicator shows progress while updating, else the data date", async () => {
  vi.spyOn(api, "get").mockResolvedValueOnce({
    updating: true, last_trading_date: "2026-11-06",
    background: { running: { job: "bhav_prices", done: 3, total: 5 }, queued: 0 }, interactive: { running: null, queued: 0 },
  });
  render(<MemoryRouter><StatusIndicator /></MemoryRouter>);
  expect(await screen.findByText(/Updating: bhav prices 3\/5…/)).toBeTruthy();
  cleanup();
  vi.spyOn(api, "get").mockResolvedValue({ updating: false, last_trading_date: "2026-11-06" });
  render(<MemoryRouter><StatusIndicator /></MemoryRouter>);
  expect(await screen.findByText(/Data as of Fri/)).toBeTruthy();
});

test("phone: regime, plan, alerts, leaders stack in order; Refresh is an icon button", async () => {
  setPhone(true);
  mockApi(home({ since: since({ positions: [{ symbol: "AAA", change_pct_since_visit: -3 }] }) }), [alert(1, "AAA", "x")]);
  page();
  await screen.findByTestId("plan-card-AAA");
  await screen.findByTestId("alert-card");
  expect(screen.getByTestId("home-phone")).toBeTruthy();
  const before = (a: Element, b: Element) => !!(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);
  const order = [
    screen.getByTestId("regime-strip"), screen.getByTestId("plan-section"),
    screen.getByTestId("alerts-section"), screen.getByTestId("leaders-section"),
  ];
  for (let i = 1; i < order.length; i++) expect(before(order[i - 1], order[i])).toBe(true);
  expect(screen.getByRole("button", { name: "Refresh now" }).textContent).toBe("");
  await act(async () => setPhone(false));
});

// ---- evening build line (SPEC §22.9) ----

const BUILT = { day: "2026-11-09", at: "2026-11-09T18:52:00+05:30", minutes: 19.5 };

test("plan line: ready today, not ready yet in the evening, else when it was last built", () => {
  // 2026-11-09 is a Monday; times are UTC (IST = UTC + 5:30)
  expect(planReadyText(BUILT, new Date("2026-11-09T14:00:00Z"))).toBe("Today's ideas are ready (built at 18:52)");
  expect(planReadyText(BUILT, new Date("2026-11-10T13:00:00Z"))).toMatch(/^Today's ideas are not ready yet/); // Tue 18:30
  expect(planReadyText(BUILT, new Date("2026-11-10T11:30:00Z"))).toBe(`Ideas last built ${formatDay("2026-11-09")} at 18:52`); // Tue 17:00
  expect(planReadyText(BUILT, new Date("2026-11-14T14:00:00Z"))).toBe(`Ideas last built ${formatDay("2026-11-09")} at 18:52`); // Saturday
  expect(planReadyText(null, new Date("2026-11-10T11:30:00Z"))).toBe("Ideas not built yet");
});
