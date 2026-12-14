import { QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { setPhone } from "./phone";

import { api } from "../api/client";
import type { HomeData, Ladder, NextStep, PlanCard, WeeklyReview } from "../api/types";
import { LadderStrip } from "../components/home/LadderStrip";
import IdeaBuyActions from "../components/trades/PaperBuy";
import { makeQueryClient } from "../lib/query";
import Home from "../pages/Home";
import Review from "../pages/Review";

beforeEach(() => vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} }));
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const paper = { since: "2026-11-01", weeks: 3, weeks_needed: 6, closed: 6, closed_needed: 15, open: 1, avg_return_pct: 2, model_avg_return_pct: null, gap_points: null, gap_allowed: 2, ok: false };
const real = { since: null, months: 0, months_needed: 3, closed: 0, closed_needed: 15, open: 0, avg_return_pct: null, paper_avg_return_pct: null, gap_points: null, gap_allowed: 2, ok: false };
const ladder = (stage: 1 | 2 | 3, over: Partial<Ladder> = {}): Ladder => ({
  stage, name: "x", summary: "", progress: { paper, real, holding: null }, drop: null, next: { needs: [] }, risk_cap_inr: null, ...over,
});
const STAGE1 = ladder(1, {
  summary: "Stage 1 of 3 · Practice: 6 of 15 paper trades closed, 3 of 6 weeks. Next: real trades with at most ₹500 at risk.",
  next: { needs: ["Keep practising: 3 of 6 weeks since your first paper trade.", "Get 9 more paper trades closed (6 of 15)."] },
});
const STAGE2 = ladder(2, {
  summary: "Stage 2 of 3 · Small real trades: 4 of 15 real trades closed, 1 of 3 months. Each risks at most ₹500. Next: normal sizing.",
  next: { needs: ["Get 11 more real trades closed (4 of 15)."] }, risk_cap_inr: 500,
});
const DROPPED = ladder(2, {
  summary: "Back at stage 2 of 3 · Small real trades: ...",
  drop: { reason: "Your last 20 real trades average -1.0% against the model's +4.0%.", from_stage: 3, to_stage: 2 },
  next: { needs: ["Your last 20 real trades average -1.0% against the model's +4.0%. Get back within 3 points to return to stage 3."] },
});
const STAGE3 = ladder(3, { summary: "Stage 3 of 3 · Normal: risk per trade follows your Settings. It stays this way while your last 20 real trades stay within 3 points of the model." });

const plan = { entry: 100, stop: 95, target: 112, rr: 2.4 };
const card = (symbol: string): PlanCard => ({
  symbol, name: `${symbol} Ltd`, starred: false, on_watchlist: false, agree_count: 3, last_close: 100, change_pct: 1,
  sector: "Metals", regime_fit: true, plan, strategy: "Breakout", strategy_id: 7, changed: [],
});
const hold: NextStep = { kind: "hold", title: "Nothing to do today", body: "Your 2 trades are inside their plans.", action: null, symbol: null };
const order: NextStep = {
  kind: "place_order", title: "Tonight's idea: buy AAA", body: "x", action: null, symbol: "AAA",
  order: { qty: 100, limit: 100, stop: 95, target: 112, money_needed: 10000, money_at_risk: 500, capped: false, strategy_id: 7 },
};
const home = (l: Ladder | undefined, step: NextStep = hold): HomeData => ({
  next_step: step, ladder: l, plan_total: 1, at: "x", as_of: "2026-11-06", regime: null, plan: ["AAA"], plan_cards: [card("AAA")],
  leaders: [], laggards: [], sectors: [], changed_overnight: [],
  watchlist_stages: { watching: 0, ready: 0, bought: 0, sold: 0 }, unseen_alerts: 0,
  data: { last_trading_date: "2026-11-06", stale: false, updating: false, checks_open: 0 }, since: null,
});

function mockHome(h: HomeData) {
  vi.spyOn(api, "get").mockImplementation((p: string) =>
    Promise.resolve(p === "/home" ? h : p === "/alerts?unseen=1" ? [] : p === "/health" ? { ok: true } : {}) as never,
  );
}
const renderHome = () =>
  render(
    <QueryClientProvider client={makeQueryClient()}>
      <MemoryRouter><Home /></MemoryRouter>
    </QueryClientProvider>,
  );
const renderStrip = (l: Ladder | undefined) =>
  render(
    <QueryClientProvider client={makeQueryClient()}>
      <MemoryRouter><LadderStrip ladder={l} /></MemoryRouter>
    </QueryClientProvider>,
  );

// ---- the strip ------------------------------------------------------------------------------------------

test("the strip says each stage in plain words, with the list of what is left and an Explain", () => {
  renderStrip(STAGE1);
  expect(screen.getByTestId("ladder-summary").textContent).toContain("Stage 1 of 3 · Practice: 6 of 15 paper trades closed, 3 of 6 weeks. Next: real trades with at most ₹500 at risk.");
  expect(within(screen.getByTestId("ladder-needs")).getAllByRole("listitem").map((li) => li.textContent)).toEqual([
    "Keep practising: 3 of 6 weeks since your first paper trade.",
    "Get 9 more paper trades closed (6 of 15).",
  ]);
  expect(screen.getAllByRole("button", { name: "Explain" }).length).toBeGreaterThanOrEqual(2);
  expect(screen.getByRole("list", { name: "Stage 1 of 3" })).toBeTruthy();
  cleanup();
  renderStrip(STAGE2);
  expect(screen.getByTestId("ladder-summary").textContent).toContain("Stage 2 of 3 · Small real trades: 4 of 15 real trades closed, 1 of 3 months.");
  cleanup();
  renderStrip(DROPPED);
  expect(screen.getByTestId("ladder-needs").textContent).toContain("Get back within 3 points to return to stage 3.");
  cleanup();
  renderStrip(STAGE3);
  expect(screen.getByTestId("ladder-summary").textContent).toContain("Stage 3 of 3 · Normal");
  expect(screen.queryByTestId("ladder-needs")).toBeNull(); // nothing left to climb
});

test("no strip until the server sends a ladder", () => {
  renderStrip(undefined);
  expect(screen.queryByTestId("ladder-strip")).toBeNull();
});

// ---- Home -----------------------------------------------------------------------------------------------

test("Home: the strip sits right under the next step card, before the plan", async () => {
  mockHome(home(STAGE1));
  renderHome();
  const strip = await screen.findByTestId("ladder-strip");
  const before = (a: Element, b: Element) => !!(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);
  expect(before(screen.getByTestId("next-step"), strip)).toBe(true);
  expect(before(strip, screen.getByTestId("plan-section"))).toBe(true);
  expect(strip.getAttribute("data-stage")).toBe("1");
});

test("Buy by stage: no way into a real order at stage 1, Buy from stage 2 on plan cards and the next step", async () => {
  for (const [l, buy] of [[STAGE1, false], [STAGE2, true], [STAGE3, true]] as const) {
    mockHome(home(l, order));
    renderHome();
    const next = within(await screen.findByTestId("next-step"));
    const cardAAA = within(screen.getByTestId("plan-card-AAA"));
    for (const w of [next, cardAAA]) {
      expect(w.queryByRole("link", { name: "Buy" }) !== null).toBe(buy);
      expect(w.getByRole("button", { name: "Paper buy" })).toBeTruthy(); // practice is always there
      expect(w.queryByRole("link", { name: "Order slip" })).toBeNull(); // the slip is a real order
      expect(w.queryAllByRole("link").some((a) => a.getAttribute("href")?.startsWith("/trades/slip/"))).toBe(buy);
    }
    if (buy) {
      expect(next.getByRole("link", { name: "Buy" }).getAttribute("href")).toBe("/trades/slip/AAA?entry=100&stop=95&target=112");
    }
    cleanup();
    vi.restoreAllMocks();
  }
});

test("held stocks keep 'You hold this' and no Buy even at stage 2", () => {
  render(
    <QueryClientProvider client={makeQueryClient()}>
      <MemoryRouter><IdeaBuyActions symbol="AAA" plan={plan} held="real" stage={2} /></MemoryRouter>
    </QueryClientProvider>,
  );
  expect(screen.getByText("You hold this")).toBeTruthy();
  expect(screen.queryByRole("link", { name: "Buy" })).toBeNull();
});

test("Home says what the app closed for you at the open", async () => {
  mockHome(home(STAGE1, { ...hold, paper_closed: "Closed for you at the open: AAA (practice trade) hit its stop, sold at ₹92." }));
  renderHome();
  expect((await screen.findByTestId("paper-closed")).textContent).toContain("hit its stop, sold at ₹92");
});

test("phone: the strip stacks between the next step and the plan, and what is left folds away", async () => {
  setPhone(true);
  mockHome(home(STAGE1));
  renderHome();
  const strip = await screen.findByTestId("ladder-strip");
  const before = (a: Element, b: Element) => !!(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);
  expect(before(screen.getByTestId("next-step"), strip) && before(strip, screen.getByTestId("plan-section"))).toBe(true);
  expect(screen.getByTestId("home-phone").contains(strip)).toBe(true);
  expect(strip.querySelector("details")).not.toBeNull(); // the list opens on a tap
  expect(screen.getByTestId("ladder-summary").className).toContain("break-words"); // long sentence wraps, no sideways scroll
  expect(strip.querySelector("summary")?.className).toContain("min-h-11"); // 44 px tap target
  await act(async () => setPhone(false));
});

// ---- weekly review --------------------------------------------------------------------------------------

test("the weekly review has a ladder section", async () => {
  const review = {
    at: "2026-12-13T10:00:05", from: "2026-12-07", to: "2026-12-13", strategies: [],
    alerts: { days: 28, sent: 0, closed: 0, target: 0, stop: 0, other: 0, open: 0, avg_return_pct: null, this_week: 0 },
    skipped: { skipped: 0, finished: 0, avg_return_pct: null, waiting: 0, not_reached: 0, open: 0, target: 0, stop: 0, timed_out: 0, bought: 0, no_plan: 0 },
    skipped_week: { finished: 0, target: 0, stop: 0 }, trades: { bought: 0, sold: 0, wins: 0 }, ladder: STAGE2,
  } as WeeklyReview;
  vi.spyOn(api, "get").mockResolvedValue(review as never);
  render(
    <QueryClientProvider client={makeQueryClient()}>
      <MemoryRouter><Review /></MemoryRouter>
    </QueryClientProvider>,
  );
  const sec = within(await screen.findByTestId("review-ladder"));
  expect(sec.getByTestId("ladder-summary").textContent).toContain("Stage 2 of 3");
  expect(sec.getByText("Get 11 more real trades closed (4 of 15).")).toBeTruthy();
});

test("stage 1's next step says it is practice", async () => {
  mockHome(home(STAGE1, { ...order, title: "Tonight's idea: paper-buy AAA", practice: true }));
  renderHome();
  const next = within(await screen.findByTestId("next-step"));
  expect(next.getByTestId("practice-note").textContent).toContain("Real buying opens at stage 2");
});
