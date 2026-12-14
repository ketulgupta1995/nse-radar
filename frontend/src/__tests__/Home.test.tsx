import { QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { setPhone } from "./phone";

import { api } from "../api/client";
import type { Alert, DashboardSince, HomeData, NextStep, PlanCard } from "../api/types";
import { SinceLink, marketSentence, sinceCount } from "../components/home/NextStepCard";
import StatusIndicator from "../components/StatusIndicator";
import { formatDay } from "../lib/dates";
import { makeQueryClient } from "../lib/query";
import Home, { groupBySymbol, isPlanTime, planReadyText } from "../pages/Home";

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
const hold: NextStep = {
  kind: "hold", title: "Nothing to do today", body: "Your 2 trades are inside their plans.",
  action: { label: "Open My trades", to: "/trades" }, symbol: null,
};
const orderStep: NextStep = {
  kind: "place_order", title: "Tonight's idea: buy AAA", body: "100 shares at ₹100 · stop ₹95 · ₹10,000 needed, at most ₹500 at risk.",
  action: { label: "Order slip", to: "/trades/slip/AAA?entry=100&stop=95&target=112" }, symbol: "AAA",
  order: { qty: 100, limit: 100, stop: 95, target: 112, money_needed: 10000, money_at_risk: 500, capped: false, strategy_id: 7 },
};
const home = (over: Partial<HomeData> = {}): HomeData => ({
  next_step: hold, plan_total: 2,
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

// ---- N056: one next step, top 3, one market sentence ----

test("since link is hidden when nothing changed, counts when something did, and opens the list", () => {
  expect(sinceCount(since())).toBe(0);
  const { container } = render(<MemoryRouter><SinceLink since={since()} /></MemoryRouter>);
  expect(container.firstChild).toBeNull();
  cleanup();
  const s = since({ positions: [{ symbol: "AAA", change_pct_since_visit: -3 }], alerts: [alert(1, "AAA", "Stop near")] });
  render(<MemoryRouter><SinceLink since={s} /></MemoryRouter>);
  const link = screen.getByRole("button", { name: "2 things changed since your last visit" });
  expect(screen.queryByText("Stop near")).toBeNull();
  fireEvent.click(link);
  expect(screen.getByText("Stop near")).toBeTruthy();
  expect(screen.getByText("-3.0%")).toBeTruthy();
});

test("next step card comes first, with the since link inside it and no Since strip or regime tiles on Home", async () => {
  mockApi(home({ since: since({ positions: [{ symbol: "AAA", change_pct_since_visit: -3 }] }) }));
  page();
  const card = within(await screen.findByTestId("next-step"));
  expect(card.getByText("Nothing to do today")).toBeTruthy();
  expect(card.getByText("Your 2 trades are inside their plans.")).toBeTruthy();
  expect(card.getByRole("link", { name: "Open My trades" }).getAttribute("href")).toBe("/trades");
  expect(card.getByText("1 thing changed since your last visit")).toBeTruthy();
  expect(screen.queryByText("Since you were away")).toBeNull();
  expect(screen.queryByTestId("regime-strip")).toBeNull();
  expect(screen.queryByTestId("leaders-section")).toBeNull();
  const before = (a: Element, b: Element) => !!(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);
  expect(before(screen.getByTestId("next-step"), await screen.findByTestId("plan-section"))).toBe(true);
});

test("place_order shows the slip numbers, Paper buy posts a paper trade and Order slip links to the slip", async () => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date("2026-11-09T19:00:00+05:30"));
  const post = mockApi(home({ next_step: orderStep }));
  post.mockResolvedValue({ qty: 100 } as never);
  page();
  const card = within(await screen.findByTestId("next-step"));
  expect(card.getByText("Tonight's idea: buy AAA")).toBeTruthy();
  const line = (card.getByTestId("order-line").textContent ?? "").replaceAll("ⓘ", "");
  expect(line).toBe("100 shares at ₹100 · stop ₹95 · ₹10,000 needed, at most ₹500 at risk.");
  expect(card.getByTestId("order-when").textContent).toContain("Place as AMO tonight");
  expect(card.getByRole("link", { name: "Order slip" }).getAttribute("href")).toBe("/trades/slip/AAA?entry=100&stop=95&target=112");
  fireEvent.click(card.getByRole("button", { name: "Paper buy" }));
  await waitFor(() =>
    expect(post).toHaveBeenCalledWith("/positions/quick", { symbol: "AAA", entry_price: 100, stop: 95, target: 112, strategy_id: 7, paper: true }),
  );
});

test("an idea from an older build says which day's prices it is from", async () => {
  const note = "No new ideas have come in yet (a market holiday, NSE is late or the build failed), so this one is from Fri 6 Nov's prices. Check the price before you place it.";
  mockApi(home({ next_step: { ...orderStep, title: "Latest idea: buy AAA", note } }));
  page();
  expect((await screen.findByTestId("order-note")).textContent).toBe(note);
  cleanup();
  mockApi(home({ next_step: orderStep }));
  page();
  await screen.findByTestId("order-line");
  expect(screen.queryByTestId("order-note")).toBeNull();
});

test("place_order wording follows the market clock: limit order now in market hours", async () => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date("2026-11-10T11:00:00+05:30"));
  mockApi(home({ next_step: orderStep }));
  page();
  expect((await screen.findByTestId("order-when")).textContent).toContain("Place as a limit order now");
});

test("exit and wait steps show their sentence and no buy buttons", async () => {
  const exit: NextStep = {
    kind: "exit", title: "TCS closed below its stop ₹3,410",
    body: "TCS closed below its stop ₹3,410. Sell at tomorrow's open (AMO tonight).",
    action: { label: "Open My trades", to: "/trades" }, symbol: "TCS",
  };
  mockApi(home({ next_step: exit }));
  page();
  const card = within(await screen.findByTestId("next-step"));
  expect(card.getByText(/Sell at tomorrow's open \(AMO tonight\)/)).toBeTruthy();
  expect(card.queryByRole("button", { name: "Paper buy" })).toBeNull();
  cleanup();
  mockApi(home({
    next_step: { kind: "wait", title: "Tonight's ideas are not ready yet", body: "They are built about 20 minutes after NSE publishes the day's prices.", action: null, symbol: null },
  }));
  page();
  expect(await screen.findByText("Tonight's ideas are not ready yet")).toBeTruthy();
  expect(within(screen.getByTestId("next-step")).queryByRole("link")).toBeNull();
});

test("a held stock's plan card says 'You hold this' and offers no second buy", async () => {
  mockApi(home({ plan_cards: [card({ symbol: "AAA", held: "real" }), card({ symbol: "BBB", held: "paper" }), card({ symbol: "CCC" })] }));
  page();
  const aaa = within(await screen.findByTestId("plan-card-AAA"));
  expect(aaa.getByText("You hold this")).toBeTruthy();
  expect(aaa.queryByRole("button", { name: "Paper buy" })).toBeNull();
  expect(aaa.getByRole("link", { name: "See it in My trades" }).getAttribute("href")).toBe("/trades");
  const bbb = within(screen.getByTestId("plan-card-BBB"));
  expect(bbb.getByText("You hold this (paper)")).toBeTruthy();
  expect(bbb.queryByRole("link", { name: "Order slip" })).toBeNull();
  expect(within(screen.getByTestId("plan-card-CCC")).getByRole("button", { name: "Paper buy" })).toBeTruthy();
});

test("the plan shows only what the server sends and says 'See all N in Ideas' when there are more", async () => {
  mockApi(home({ plan_total: 7, plan_cards: [card({ symbol: "AAA" }), card({ symbol: "BBB" }), card({ symbol: "CCC" })] }));
  page();
  const link = await screen.findByRole("link", { name: "See all 7 in Ideas" });
  expect(link.getAttribute("href")).toBe("/ideas");
  expect(screen.getAllByTestId(/^plan-card-/).length).toBe(3);
  cleanup();
  mockApi(home({ plan_total: 2 }));
  page();
  await screen.findByTestId("plan-card-AAA");
  expect(screen.queryByText(/See all/)).toBeNull();
});

test("one market sentence from the regime, with the four numbers in its Explain", async () => {
  expect(marketSentence(null)).toMatch(/not ready yet/);
  mockApi(home());
  page();
  const line = await screen.findByTestId("market-sentence");
  expect(line.textContent).toContain("Market is trending up: breakout, trend ideas suit it best. Fear is high");
  expect(within(line).getByRole("link", { name: "Markets" }).getAttribute("href")).toBe("/markets");
  fireEvent.click(within(line).getByRole("button", { name: "Explain" }));
  const tip = (await screen.findAllByText(/Nifty vs its 200-day average: \+7.1%/))[0].textContent ?? "";
  expect(tip).toContain("Trendiness: 0.36");
  expect(tip).toContain("India VIX: 15.1");
  expect(tip).toContain("Stocks above their 200-day average: +48%");
});

test("phone: next step, plan, alerts, then the market sentence stack in order; Refresh is an icon button", async () => {
  setPhone(true);
  mockApi(home({ next_step: orderStep, since: since({ positions: [{ symbol: "AAA", change_pct_since_visit: -3 }] }) }), [alert(1, "AAA", "x")]);
  page();
  await screen.findByTestId("plan-card-AAA");
  await screen.findByTestId("alert-card");
  expect(screen.getByTestId("home-phone")).toBeTruthy();
  const before = (a: Element, b: Element) => !!(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);
  const order = [
    screen.getByTestId("next-step"), screen.getByTestId("plan-section"),
    screen.getByTestId("alerts-section"), screen.getByTestId("market-sentence"),
  ];
  for (let i = 1; i < order.length; i++) expect(before(order[i - 1], order[i])).toBe(true);
  // tap targets: both buy buttons are at least 44 px high on a phone
  expect(within(screen.getByTestId("next-step")).getByRole("button", { name: "Paper buy" }).className).toContain("min-h-11");
  expect(within(screen.getByTestId("next-step")).getByRole("link", { name: "Order slip" }).className).toContain("min-h-11");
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
