import { QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { api } from "../api/client";
import type { HomeData, IdeaRow, ReportCardData, Strategy, SymbolSummary } from "../api/types";
import ReportCard, { cardText } from "../components/strategies/ReportCard";
import SummaryStrip from "../components/stock/SummaryStrip";
import { makeQueryClient } from "../lib/query";
import Home from "../pages/Home";
import Ideas from "../pages/Ideas";
import StrategyDetail from "../pages/StrategyDetail";
import { setPhone } from "./phone";

beforeEach(() => {
  localStorage.clear();
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  act(() => setPhone(false));
});

const test_: NonNullable<ReportCardData["test"]> = {
  kind: "weekly", from: "2022-12-01", to: "2026-11-27", start_inr: 100000, end_inr: 240000, market_end_inr: 180000,
  max_drawdown: -18.2, trades: 80, win_rate: 55, profit_factor: 1.4, universe: "liquid500", market: "same_stocks",
};
const live12: ReportCardData["live"] = { since: "2026-11-09", closed: 12, up: 10, avg_excess_pct: 3.1, enough: false };
const full: ReportCardData = { verdict: null, test: test_, live: live12 };
const untested: ReportCardData = { verdict: null, test: null, live: { since: null, closed: 0, up: 0, avg_excess_pct: null, enough: false } };
const text = (el: HTMLElement) => (el.textContent ?? "").replaceAll("ⓘ", "");

test("the backtest line is honest about tuning and the lakh figures come from the card", () => {
  render(<ReportCard card={full} />);
  expect(text(screen.getByTestId("card-test"))).toBe(
    "Backtest 2022–2026 (not kept apart from tuning): ₹1 lakh → ₹2.4 lakh; the market → ₹1.8 lakh. Worst fall 18%. 80 trades.",
  );
  expect(screen.queryByTestId("card-todays-stocks")).toBeNull();
});

test("a backtest on today's 500 stocks says so, in the full and the compact card", () => {
  const cur = { ...full, test: { ...test_, universe: "current" } };
  render(<ReportCard card={cur} />);
  expect(screen.getByTestId("card-todays-stocks").textContent).toBe(
    "Uses today's 500 stocks, so past failures are missing and results look better than they were.",
  );
  expect(cardText(cur)).toContain("Uses today's 500 stocks");
  cleanup();
  render(<ReportCard card={cur} compact />);
  expect(text(screen.getByTestId("report-card-compact"))).toContain("(today's stocks only)");
});

test("after the buy rule changed the live line says new settings", () => {
  const { rerender } = render(<ReportCard card={{ ...full, live: { ...live12, since: "2026-12-01", new_rules: true } }} />);
  expect(text(screen.getByTestId("card-live"))).toBe(
    "New settings since 1 Dec: 12 ideas closed, 10 went up, +3.1 points vs Nifty. Too early to judge: needs 30.",
  );
  rerender(<ReportCard card={{ ...full, live: { since: null, closed: 0, up: 0, avg_excess_pct: null, enough: false, new_rules: true } }} />);
  expect(text(screen.getByTestId("card-live"))).toBe("New settings: no idea logged yet.");
});

test("a tiny average beat reads 0.0 without a plus or a colour", () => {
  render(<ReportCard card={{ ...full, live: { ...live12, avg_excess_pct: 0.04 } }} />);
  expect(text(screen.getByTestId("card-live"))).toContain(", 0.0 points vs Nifty");
  expect(screen.getByText("0.0").className).not.toContain("pos");
});

test("the live line says too early below 30 closed ideas, and stops once there are 30", () => {
  const { rerender } = render(<ReportCard card={full} />);
  expect(text(screen.getByTestId("card-live"))).toBe(
    "Live since 9 Nov: 12 ideas closed, 10 went up, +3.1 points vs Nifty. Too early to judge: needs 30.",
  );
  rerender(<ReportCard card={{ ...full, live: { ...live12, closed: 30, up: 21, enough: true } }} />);
  expect(text(screen.getByTestId("card-live"))).toBe("Live since 9 Nov: 30 ideas closed, 21 went up, +3.1 points vs Nifty.");
});

test("no closed idea yet, no live idea at all and no backtest are all said plainly and muted", () => {
  const { rerender } = render(<ReportCard card={{ ...full, live: { ...live12, closed: 0, up: 0, avg_excess_pct: null } }} />);
  expect(text(screen.getByTestId("card-live"))).toBe("Live since 9 Nov: no idea has closed yet.");
  rerender(<ReportCard card={untested} />);
  expect(text(screen.getByTestId("card-test"))).toBe("Not tested yet");
  expect(text(screen.getByTestId("card-live"))).toBe("Not live yet: no idea has been logged.");
  expect(screen.getByTestId("card-test").className).toContain("text-muted-foreground");
  expect(screen.getByTestId("card-live").className).toContain("text-muted-foreground");
  expect(cardText(untested)).toBe("Not tested yet. Not live yet: no idea has been logged.");
});

test("a negative result is not dressed up, and no card means nothing is drawn", () => {
  const bad = { ...full, live: { ...live12, avg_excess_pct: -2.4 } };
  const { container, rerender } = render(<ReportCard card={bad} />);
  expect(text(screen.getByTestId("card-live"))).toContain("-2.4 points vs Nifty");
  rerender(<ReportCard card={undefined} />);
  expect(container.textContent).toBe("");
});

test("the compact form is one short line with the full card behind its tip", () => {
  render(<ReportCard card={full} compact />);
  expect(text(screen.getByTestId("report-card-compact"))).toBe("backtest ₹1 lakh → ₹2.4 lakh (market ₹1.8 lakh) · live: 10 of 12 went up, too early");
  cleanup();
  render(<ReportCard card={untested} compact />);
  expect(text(screen.getByTestId("report-card-compact"))).toBe("not tested yet · not live yet");
});

// ---- where it shows ---------------------------------------------------------------------------------

const queryPage = (ui: React.ReactNode, url = "/") =>
  render(
    <QueryClientProvider client={makeQueryClient()}>
      <MemoryRouter initialEntries={[url]}>
        <Routes>
          <Route path="/strategies/:id" element={ui} />
          <Route path="*" element={ui} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );

const plan = { entry: 100, stop: 95, target: 112, rr: 2.4 };

test("Home: the next step's idea and the plan cards carry the card", async () => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date("2026-11-09T19:00:00+05:30"));
  const h = {
    next_step: {
      kind: "place_order", title: "Tonight's idea: buy AAA", body: "x", action: { label: "Order slip", to: "/trades/slip/AAA" },
      symbol: "AAA", card: full,
      order: { qty: 100, limit: 100, stop: 95, target: 112, money_needed: 10000, money_at_risk: 500, capped: false, strategy_id: 7 },
    },
    plan_total: 2, at: "x", as_of: "2026-11-06", regime: null, plan: ["AAA", "BBB"],
    plan_cards: [
      { symbol: "AAA", name: "Aaa", starred: false, on_watchlist: false, agree_count: 1, last_close: 100, change_pct: 1, sector: null,
        regime_fit: true, plan, strategy: "S", strategy_id: 7, card: full, changed: [] },
      { symbol: "BBB", name: "Bbb", starred: false, on_watchlist: false, agree_count: 1, last_close: 100, change_pct: 1, sector: null,
        regime_fit: true, plan, strategy: "S", strategy_id: 8, card: untested, changed: [] },
    ],
    leaders: [], laggards: [], sectors: [], changed_overnight: [], watchlist_stages: { watching: 0, ready: 0, bought: 0, sold: 0 },
    unseen_alerts: 0, data: { last_trading_date: "2026-11-06", stale: false, updating: false, checks_open: 0 }, since: null,
  } as unknown as HomeData;
  vi.spyOn(api, "get").mockImplementation((p: string) => Promise.resolve(p === "/home" ? h : p === "/health" ? { ok: true } : p === "/alerts?unseen=1" ? [] : {}) as never);
  queryPage(<Home />);
  const step = within(await screen.findByTestId("next-step"));
  expect(text(step.getByTestId("card-test"))).toContain("Backtest 2022–2026 (not kept apart from tuning): ₹1 lakh → ₹2.4 lakh");
  expect(text(step.getByTestId("card-live"))).toContain("Too early to judge: needs 30.");
  const a = within(screen.getByTestId("plan-card-AAA")).getByTestId("report-card-compact");
  expect(text(a)).toContain("backtest ₹1 lakh → ₹2.4 lakh");
  expect(text(within(screen.getByTestId("plan-card-BBB")).getByTestId("report-card-compact"))).toBe("not tested yet · not live yet");
});

const idea: IdeaRow = {
  symbol: "TRENT", name: "Trent Ltd", state: "flagged", agree_count: 1, strategies: [{ id: 2, name: "Quality uptrend", style: "quality", card: full }],
  plan, best_strategy_id: 2, card: full, sector: null, regime_fit: true, leaders_rank: 4, live: { n: 12, win_rate: 60 },
  last_close: 101, change_pct: 1.2, trigger: null, dist_pct: null,
};

test("Ideas rows show the card on a laptop and on a phone", async () => {
  vi.spyOn(api, "get").mockImplementation((p: string) =>
    Promise.resolve(p.startsWith("/ideas") ? { as_of: "2026-11-06", rows: [idea, { ...idea, symbol: "ITC", card: untested }] } : p === "/strategies" ? [] : { total: 0, counts: {}, rows: [] }) as never,
  );
  queryPage(<Ideas />, "/ideas");
  await waitFor(() => expect(screen.getAllByTestId("report-card-compact").length).toBe(2));
  expect(text(screen.getAllByTestId("report-card-compact")[0])).toContain("backtest ₹1 lakh → ₹2.4 lakh");
  cleanup();
  act(() => setPhone(true));
  queryPage(<Ideas />, "/ideas");
  await waitFor(() => expect(screen.getAllByTestId("phone-card").length).toBe(2));
  expect(within(screen.getAllByTestId("phone-card")[1]).getByTestId("report-card-compact").textContent).toContain("not tested yet");
});

test("the stock page strip shows each flagging strategy's card; an older summary shows none", async () => {
  const sym: SymbolSummary = {
    symbol: "TRENT", as_of: "2026-12-04", unseen_alerts: 0, watch: null, position: null,
    data: { last_close: 5000, change_pct: 1, agree_count: 2, sector: null, broker: null, next_results: null, leaders_rank: 5, regime_fit: true,
      strategies: [
        { id: 7, name: "Breakout 20", style: "breakout", plan, live: { n: 4, win_rate: 50 }, card: full },
        { id: 9, name: "Quality dip", style: "dip", plan, live: { n: 0, win_rate: null } }, // built before N055
      ] },
  };
  vi.spyOn(api, "get").mockImplementation((p: string) => Promise.resolve(p.endsWith("/summary") ? sym : { total: 0, rows: [] }) as never);
  queryPage(<SummaryStrip symbol="TRENT" />);
  await screen.findByText("2 strategies say buy");
  const rows = screen.getAllByTestId("strip-strategy");
  expect(within(rows[0]).getByTestId("report-card")).toBeTruthy();
  expect(within(rows[1]).queryByTestId("report-card")).toBeNull();
});

test("strategy detail shows the card above the track record", async () => {
  const s = {
    id: 3, key: "k", name: "Dips", description: null, style: "dip", origin: "user", enabled: true, pinned: false, is_preset: false,
    entry_rule: { all: [] }, exits: [], describe: "RSI below 30", last_run_as_of: null, count: 0, last_signal: null, record: null, card: untested,
  } as unknown as Strategy;
  vi.spyOn(api, "get").mockImplementation((p: string) =>
    Promise.resolve(p === "/strategies" ? [s] : p.startsWith("/backtests") ? [] : { rows: [], next_cursor: null }) as never,
  );
  queryPage(<StrategyDetail />, "/strategies/3");
  expect(text(await screen.findByTestId("card-test"))).toBe("Not tested yet");
  expect(screen.getByRole("heading", { name: /Report card/ })).toBeTruthy();
  fireEvent.click(screen.getAllByRole("button", { name: "Explain" })[0]); // a tip opens without error
});
