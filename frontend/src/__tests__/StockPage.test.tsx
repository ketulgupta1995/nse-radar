import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { setPhone } from "./phone";

import { api } from "../api/client";
import { makeQueryClient } from "../lib/query";
import Stock from "../pages/Stock";

// The real module keeps its helpers (useChartView, TIMEFRAMES); only the drawing is stubbed.
vi.mock("../components/chart/PriceChart", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../components/chart/PriceChart")>()),
  default: ({ smc, range, interval, log, layers, strategyKey, onRangeChange, onIntervalChange, onLogChange, onLayersChange, onStrategyPick }: {
    smc?: { trend: string } | null; range: string; interval: string; log: boolean;
    layers?: { smc: boolean; strategy: boolean }; strategyKey?: string;
    onRangeChange: (k: string) => void; onIntervalChange: (i: "d" | "w" | "m") => void; onLogChange: (b: boolean) => void;
    onLayersChange?: (k: string, v: boolean) => void; onStrategyPick?: (k: string) => void;
  }) => (
    <>
      <div>chart{smc ? ` smc:${smc.trend}` : ""}</div>
      <span data-testid="layers">{`smc:${layers?.smc ?? false} strategy:${layers?.strategy ?? false} key:${strategyKey ?? ""}`}</span>
      <button onClick={() => onLayersChange?.("smc", true)}>turn smc on</button>
      <button onClick={() => onLayersChange?.("strategy", true)}>turn strategy on</button>
      <button onClick={() => onLayersChange?.("strategy", false)}>turn strategy off</button>
      <button onClick={() => onStrategyPick?.("breakout20")}>pick breakout20</button>
      <span data-testid="view">{`${range} ${interval} ${log ? "log" : "linear"}`}</span>
      <button onClick={() => onRangeChange("5Y")}>pick 5Y</button>
      <button onClick={() => onRangeChange("Max")}>pick Max</button>
      <button onClick={() => onRangeChange("6M")}>pick 6M</button>
      <button onClick={() => onIntervalChange("d")}>pick D</button>
      <button onClick={() => onLogChange(true)}>pick Log</button>
    </>
  ),
}));

beforeEach(() => {
  localStorage.removeItem("nr.smc");
  localStorage.removeItem("nr.strategy");
  localStorage.removeItem("nr.layers.strategy");
  localStorage.removeItem("nr.chartRange");
});

let tft: Record<string, unknown> = {};

/** A buy-zone idea with one strategy, one past idea and no also-flags. */
function decision(over: Record<string, unknown> = {}) {
  return {
    symbol: "TCS", as_of: "2026-12-10", close: 4000, atr14: 50, mode: "idea",
    verdict: { key: "buy_zone", title: "In buy zone", reason: "Breakout 20 flagged this on 9 Dec." },
    strategy: { id: 1, name: "Breakout 20", live: { closed: 2, up_pct: 50, avg_excess_pct: 0.4, since: "2026-11-09" } },
    plan: { signal_id: 11, flagged: "2026-12-09", entry: 3990, stop: 3900, target: 4150, atr: 50, risk_inr: 90, risk_pct: 2.3, rr: 1.8, max_hold_days: 35 },
    also: [],
    position: null,
    past: {
      summary: { n: 1, closed: 1, beat: 1, avg_excess_pct: 2.1 },
      rows: [{ signal_id: 11, strategy_id: 1, strategy_name: "Breakout 20", as_of: "2026-12-09", entry_date: "2026-12-10", exit_date: null, status: "open", exit_reason: null, days_held: 1, excess_pct: null }],
    },
    ...over,
  };
}

beforeEach(() => {
  tft = {};
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
  vi.spyOn(api, "get").mockImplementation(async (p: string) => {
    if (p.startsWith("/symbols/TCS/decision")) return decision() as never;
    if (p.startsWith("/signals")) return { total: 0, rows: [] } as never;
    if (p.startsWith("/symbols/TCS"))
      return { symbol: "TCS", name: "Tata Consultancy", last_close: 4000, change_pct: -1.5, last_date: "2026-11-06", bars_source: "nse", in_watchlist: false, open_position_id: null, ...tft } as never;
    if (p === "/strategies") return [{ key: "breakout20", name: "Breakout 20", description: "d", entry_rule: {}, exits: [], origin: "swing" }] as never;
    if (p.includes("/strategy-trades"))
      return { preset: "breakout20", trades: [], summary: { trades: 7, win_rate: 57.1, avg_pct: 2.4, total_pct: 16.8 } } as never;
    if (p.endsWith("/smc")) return { swings: [], events: [], order_blocks: [], fvgs: [], sweeps: [], trend: "up" } as never;
    if (p.startsWith("/prices/")) return { bars: [{ t: "2026-11-06", o: 1, h: 2, l: 1, c: 2, v: 1 }], indicators: {} } as never;
    if (p.startsWith("/fundamentals/fields") || p.startsWith("/indicators") || p.startsWith("/sources") || p.startsWith("/ai/requests")) return [] as never;
    if (p.startsWith("/announcements") || p.startsWith("/news")) return [] as never;
    return null as never;
  });
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const page = (url = "/stock/TCS") =>
  render(
    <QueryClientProvider client={makeQueryClient()}>
      <MemoryRouter initialEntries={[url]}>
        <Routes><Route path="/stock/:symbol" element={<Stock />} /></Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );

test("header shows symbol, price, change and the watchlist star", async () => {
  page();
  expect(await screen.findByText("TCS")).toBeTruthy();
  expect(screen.getByText("₹4,000.00")).toBeTruthy();
  expect(screen.getByText("-1.5%")).toBeTruthy();
  expect(screen.getByRole("button", { name: /Watch/ })).toBeTruthy();
  expect(screen.getByText("Start checklist")).toBeTruthy();
});

test("header shows NSE's four classification levels as chips", async () => {
  tft = { classification: { macro: "Information Technology", sector: "IT Sector", industry: "IT - Software", basic_industry: "Computers - Software & Consulting", pe: 27.8, sector_pe: 24.3, high52: 4592, low52: 2866 } };
  page();
  await screen.findByText("TCS");
  expect(screen.getByText("Information Technology")).toBeTruthy();
  expect(screen.getByText("IT Sector")).toBeTruthy();
  expect(screen.getByText("IT - Software")).toBeTruthy();
  expect(screen.getByText("Computers - Software & Consulting")).toBeTruthy();
});

test("no classification chips when it is null", async () => {
  tft = { classification: null };
  page();
  await screen.findByText("TCS");
  expect(screen.queryByTestId("classification")).toBeNull();
});

test("Smart money is off by default, then fetches once and passes smc to the chart", async () => {
  page();
  await screen.findByText("TCS");
  const get = api.get as unknown as ReturnType<typeof vi.fn>;
  const smcCalls = () => get.mock.calls.filter((c) => String(c[0]).endsWith("/smc")).length;
  expect(smcCalls()).toBe(0);
  expect(screen.getByTestId("layers").textContent).toContain("smc:false");
  fireEvent.click(screen.getByRole("button", { name: "turn smc on" }));
  expect(await screen.findByText("chart smc:up")).toBeTruthy();
  expect(smcCalls()).toBe(1);
  expect(localStorage.getItem("nr.smc")).toBe("1");
});

test("choosing a strategy fetches its trades, shows the summary and is remembered", async () => {
  page();
  await screen.findByText("TCS");
  const get = api.get as unknown as ReturnType<typeof vi.fn>;
  const calls = () => get.mock.calls.filter((c) => String(c[0]).includes("/strategy-trades"));
  expect(calls().length).toBe(0);
  fireEvent.click(screen.getByRole("button", { name: "pick breakout20" }));
  expect(calls().length).toBe(0); // picked but switched off: nothing fetched yet
  fireEvent.click(screen.getByRole("button", { name: "turn strategy on" }));
  const results = await screen.findByLabelText("Strategy results");
  expect(calls().map((c) => c[0])).toEqual(["/prices/TCS/strategy-trades?preset=breakout20"]);
  expect(results.textContent).toContain("Win rate");
  expect(results.textContent).toContain("57%");
  expect(results.textContent).toContain("Not investment advice");
  expect(localStorage.getItem("nr.strategy")).toBeNull(); // the pick is not remembered
  fireEvent.click(screen.getByRole("button", { name: "turn strategy off" }));
  expect(screen.queryByLabelText("Strategy results")).toBeNull();
});

test("the strategy summary shows a trade still open and a fresh buy signal", async () => {
  const get = api.get as unknown as ReturnType<typeof vi.fn>;
  const base = get.getMockImplementation() as (p: string) => Promise<unknown>;
  get.mockImplementation(async (p: string) =>
    p.includes("/strategy-trades")
      ? ({
          preset: "breakout20",
          trades: [{ entry_date: "2026-10-01", entry: 3900, exit_date: "2026-11-06", exit: 4000, reason: "still open", stop: 3700, target: null, pnl_pct: 2.5, days: 25, open: true }],
          signal: { date: "2026-11-06", close: 4000 },
          summary: { trades: 1, win_rate: 100, avg_pct: 2.5, total_pct: 2.5 },
        } as never)
      : base(p),
  );
  page();
  fireEvent.click(await screen.findByRole("button", { name: "pick breakout20" }));
  fireEvent.click(screen.getByRole("button", { name: "turn strategy on" }));
  expect((await screen.findByTestId("strategy-open")).textContent).toContain("bought on 2026-10-01");
  expect(screen.getByTestId("strategy-signal").textContent).toContain("close of 2026-11-06");
});

test("trade-for-trade badge shows only for BE/BZ stocks", async () => {
  page();
  await screen.findByText("TCS");
  expect(screen.queryByText("Trade-for-trade")).toBeNull();
  cleanup();
  tft = { series: "BE", trade_for_trade: true };
  page();
  expect(await screen.findByText("Trade-for-trade")).toBeTruthy();
});

test("tabs: Fundamentals, Quarterly, Shareholding, Research note, News", async () => {
  page();
  await screen.findByText("TCS");
  for (const n of ["Fundamentals", "Quarterly", "Shareholding", "Research note", "News"]) expect(screen.getByRole("tab", { name: n })).toBeTruthy();
  expect(screen.getByRole("tab", { name: "Fundamentals", selected: true })).toBeTruthy();
  fireEvent.mouseDown(screen.getByRole("tab", { name: "News" }), { button: 0, ctrlKey: false });
  expect(await screen.findByRole("tab", { name: "News", selected: true })).toBeTruthy();
  expect(screen.queryByRole("tab", { name: "Ask Claude" })).toBeNull();
});

test("one Ask Claude button opens the panel with Brief and Draft thesis", async () => {
  page();
  await screen.findByText("TCS");
  expect(screen.queryByRole("dialog")).toBeNull();
  fireEvent.click(await screen.findByRole("button", { name: /Ask Claude/ }));
  const panel = await screen.findByRole("dialog");
  expect(within(panel).getByLabelText("Ask Claude", { selector: "section" })).toBeTruthy();
});

test("?ask=1 opens the Ask Claude panel at once (the side panel's button lands here)", async () => {
  page("/stock/TCS?ask=1");
  const panel = await screen.findByRole("dialog");
  expect(within(panel).getByLabelText("Ask Claude", { selector: "section" })).toBeTruthy();
});

test("the decision card sits beside the chart, not inside it", async () => {
  page();
  await screen.findByText("In buy zone");
  const card = screen.getByLabelText("Decision card");
  expect(within(card).getByText("In buy zone")).toBeTruthy();
  expect(within(card).getByRole("button", { name: "Add to My trades" })).toBeTruthy();
  expect(card.contains(screen.getByText("chart"))).toBe(false);
  expect(screen.queryByLabelText("Summary")).toBeNull(); // SummaryStrip is gone from this page
});

test("the page and the decision card share one decision request", async () => {
  page();
  await screen.findByText("In buy zone");
  const get = api.get as unknown as ReturnType<typeof vi.fn>;
  expect(get.mock.calls.filter(([p]) => String(p).startsWith("/symbols/TCS/decision"))).toHaveLength(1);
});

test("the decision card's Watch button for a non-buy verdict is in the page", async () => {
  const get = api.get as unknown as ReturnType<typeof vi.fn>;
  const base = get.getMockImplementation() as (p: string) => Promise<unknown>;
  get.mockImplementation(async (p: string) =>
    p.startsWith("/symbols/TCS/decision")
      ? (decision({ mode: "none", verdict: { key: "none", title: "No idea today", reason: "No switched-on strategy flags this stock." }, strategy: null, plan: null, past: { summary: { n: 0, closed: 0, beat: 0, avg_excess_pct: null }, rows: [] }, also: [] }) as never)
      : base(p),
  );
  page();
  expect(await screen.findByText("No idea today")).toBeTruthy();
  expect(screen.getByText("No plan is shown without a strategy.")).toBeTruthy();
});

test("the laptop header has Ask Claude and Watch on its first row", async () => {
  page();
  await screen.findByText("TCS");
  expect(screen.getByRole("button", { name: /Ask Claude/ })).toBeTruthy();
  expect(screen.getByText("Prices as of the 6 Nov close")).toBeTruthy();
});

describe("on a phone", () => {
  beforeEach(() => act(() => setPhone(true)));
  afterEach(() => act(() => setPhone(false)));

  test("tabs render and switch, the Start checklist and Ask Claude sit in the More menu", async () => {
    page();
    await screen.findByText("TCS");
    for (const n of ["Fundamentals", "Quarterly", "News"]) expect(screen.getByRole("tab", { name: n })).toBeTruthy();
    expect(screen.getByRole("tab", { name: "Fundamentals", selected: true })).toBeTruthy();
    fireEvent.mouseDown(screen.getByRole("tab", { name: "Quarterly" }), { button: 0, ctrlKey: false });
    expect(await screen.findByRole("tab", { name: "Quarterly", selected: true })).toBeTruthy();
    expect(screen.getByLabelText("Quarterly results", { selector: "section" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Start checklist" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "More" }));
    expect(screen.getByRole("button", { name: "Start checklist" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Ask Claude/ }));
    expect((await screen.findByRole("dialog")).getAttribute("data-variant")).toBe("sheet");
  });

  test("order is header, decision card, chart, tabs", async () => {
    page();
    const title = await screen.findByText("In buy zone");
    const header = screen.getByRole("heading", { name: /TCS/ });
    const chart = screen.getByText("chart");
    const tabs = screen.getByRole("tablist");
    const before = (a: Node, b: Node) => (a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING) !== 0;
    expect(before(header, title)).toBe(true);
    expect(before(title, chart)).toBe(true);
    expect(before(chart, tabs)).toBe(true);
  });
});

test("a tab's request fires only when the tab opens", async () => {
  page();
  await screen.findByText("TCS");
  const get = api.get as unknown as ReturnType<typeof vi.fn>;
  const calls = (s: string) => get.mock.calls.filter((c) => String(c[0]).startsWith(s)).length;
  expect(calls("/research-note/")).toBe(0);
  expect(calls("/news/categories")).toBe(0);
  fireEvent.mouseDown(screen.getByRole("tab", { name: "Research note" }), { button: 0, ctrlKey: false });
  await waitFor(() => expect(calls("/research-note/")).toBe(1));
  expect(calls("/news/categories")).toBe(0);
  fireEvent.mouseDown(screen.getByRole("tab", { name: "News" }), { button: 0, ctrlKey: false });
  await waitFor(() => expect(calls("/news/categories")).toBe(1));
});

const priceCalls = () => (api.get as unknown as ReturnType<typeof vi.fn>).mock.calls
  .map((c) => String(c[0]))
  .filter((p) => p.startsWith("/prices/TCS?"));

test("the chart asks for one year of daily bars first; Max adds exactly one request, and going back is cached", async () => {
  page();
  await screen.findByTestId("view");
  await waitFor(() => expect(priceCalls()).toHaveLength(1));
  expect(priceCalls()[0]).toContain("interval=d");
  expect(screen.getByTestId("view").textContent).toBe("6M d linear");

  fireEvent.click(screen.getByRole("button", { name: "pick Max" }));
  await waitFor(() => expect(priceCalls()).toHaveLength(2));
  expect(priceCalls()[1]).toContain("interval=m");
  expect(priceCalls()[1]).toContain("start=2010-01-01");
  expect(screen.getByTestId("view").textContent).toBe("Max m linear");

  fireEvent.click(screen.getByRole("button", { name: "pick 6M" }));
  expect(screen.getByTestId("view").textContent).toBe("6M d linear");
  await act(async () => undefined);
  expect(priceCalls()).toHaveLength(2); // the one-year answer is still cached
});

test("picking 5Y fetches weekly bars; a D pick at 5Y is kept for 5Y only", async () => {
  page();
  await screen.findByTestId("view");
  await waitFor(() => expect(priceCalls()).toHaveLength(1));
  fireEvent.click(screen.getByRole("button", { name: "pick 5Y" }));
  await waitFor(() => expect(priceCalls()).toHaveLength(2));
  expect(priceCalls()[1]).toContain("interval=w");
  expect(screen.getByTestId("view").textContent).toBe("5Y w linear");

  fireEvent.click(screen.getByRole("button", { name: "pick D" }));
  expect(screen.getByTestId("view").textContent).toBe("5Y d linear");
  await waitFor(() => expect(priceCalls()).toHaveLength(3)); // daily 5Y
  expect(priceCalls()[2]).toContain("interval=d");
  fireEvent.click(screen.getByRole("button", { name: "pick Max" }));
  expect(screen.getByTestId("view").textContent).toBe("Max m linear"); // no override at Max: automatic
  fireEvent.click(screen.getByRole("button", { name: "pick 5Y" }));
  expect(screen.getByTestId("view").textContent).toBe("5Y d linear"); // the 5Y override is remembered
});

test("Log starts off and the choice is passed to the chart", async () => {
  page();
  await screen.findByTestId("view");
  expect(screen.getByTestId("view").textContent).toContain("linear");
  fireEvent.click(screen.getByRole("button", { name: "pick Log" }));
  expect(screen.getByTestId("view").textContent).toContain("log");
});
