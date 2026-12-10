import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import { setPhone } from "./phone";

import { api } from "../api/client";
import { makeQueryClient, queryClient } from "../lib/query";
import Stock from "../pages/Stock";

// The real module keeps its helpers (useChartView, TIMEFRAMES); only the drawing is stubbed.
vi.mock("../components/chart/PriceChart", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../components/chart/PriceChart")>()),
  default: ({ smc, range, interval, log, onRangeChange, onIntervalChange, onLogChange }: {
    smc?: { trend: string } | null; range: string; interval: string; log: boolean;
    onRangeChange: (k: string) => void; onIntervalChange: (i: "d" | "w" | "m") => void; onLogChange: (b: boolean) => void;
  }) => (
    <>
      <div>chart{smc ? ` smc:${smc.trend}` : ""}</div>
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
  localStorage.removeItem("nr.chartRange");
});

let tft: Record<string, unknown> = {};

beforeEach(() => {
  tft = {};
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
  vi.spyOn(api, "get").mockImplementation(async (p: string) => {
    if (p === "/symbols/TCS/summary") return { symbol: "TCS", as_of: null, data: null, unseen_alerts: 0, watch: null, position: null } as never;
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

test("Smart money toggle is off by default, then fetches once and passes smc to the chart", async () => {
  page();
  await screen.findByText("TCS");
  const get = api.get as unknown as ReturnType<typeof vi.fn>;
  const smcCalls = () => get.mock.calls.filter((c) => String(c[0]).endsWith("/smc")).length;
  expect(smcCalls()).toBe(0);
  const btn = screen.getByRole("button", { name: "Smart money" });
  expect(btn.getAttribute("aria-pressed")).toBe("false");
  fireEvent.click(btn);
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
  fireEvent.change(await screen.findByRole("combobox", { name: /Strategy/ }), { target: { value: "breakout20" } });
  const results = await screen.findByLabelText("Strategy results");
  expect(calls().map((c) => c[0])).toEqual(["/prices/TCS/strategy-trades?preset=breakout20"]);
  expect(results.textContent).toContain("Win rate");
  expect(results.textContent).toContain("57%");
  expect(results.textContent).toContain("Not investment advice");
  expect(localStorage.getItem("nr.strategy")).toBe("breakout20");
  fireEvent.change(screen.getByRole("combobox", { name: /Strategy/ }), { target: { value: "" } });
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
  fireEvent.change(await screen.findByRole("combobox", { name: /Strategy/ }), { target: { value: "breakout20" } });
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

test("the summary strip sits above the chart", async () => {
  page();
  expect(await screen.findByLabelText("Summary")).toBeTruthy();
  expect(screen.getByText("Add to My trades")).toBeTruthy();
});

test("the watch star and the strip's Add to My trades stay in step", async () => {
  let watching = false;
  const base = (api.get as unknown as { getMockImplementation: () => (p: string) => Promise<unknown> }).getMockImplementation();
  vi.spyOn(api, "get").mockImplementation(async (p: string) => {
    if (p === "/symbols/TCS/summary")
      return { symbol: "TCS", as_of: null, data: null, unseen_alerts: 0, watch: watching ? { stage: "watching", plan: null, starred: false } : null, position: null } as never;
    const r = (await base(p)) as Record<string, unknown> | null;
    return (p === "/symbols/TCS" ? { ...r, in_watchlist: watching } : r) as never;
  });
  vi.spyOn(api, "post").mockImplementation(async () => {
    watching = true;
    return {} as never;
  });
  // the app's shared client, which invalidate() refreshes
  render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={["/stock/TCS"]}>
        <Routes><Route path="/stock/:symbol" element={<Stock />} /></Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  fireEvent.click(await screen.findByText("Add to My trades"));
  expect(await screen.findByRole("button", { name: /Watching/ })).toBeTruthy(); // the star follows the strip
  queryClient.clear();
});

describe("on a phone", () => {
  beforeEach(() => act(() => setPhone(true)));
  afterEach(() => act(() => setPhone(false)));

  test("tabs render and switch, actions are icon buttons, the strip is there", async () => {
    page();
    await screen.findByText("TCS");
    for (const n of ["Fundamentals", "Quarterly", "News"]) expect(screen.getByRole("tab", { name: n })).toBeTruthy();
    expect(screen.getByRole("tab", { name: "Fundamentals", selected: true })).toBeTruthy();
    fireEvent.mouseDown(screen.getByRole("tab", { name: "Quarterly" }), { button: 0, ctrlKey: false });
    expect(await screen.findByRole("tab", { name: "Quarterly", selected: true })).toBeTruthy();
    expect(screen.getByLabelText("Quarterly results", { selector: "section" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Start checklist" })).toBeTruthy();
    expect(await screen.findByLabelText("Summary")).toBeTruthy();
    // the only Ask Claude entry is the strip's button, which opens the bottom sheet
    fireEvent.click(await screen.findByRole("button", { name: /Ask Claude/ }));
    expect((await screen.findByRole("dialog")).getAttribute("data-variant")).toBe("sheet");
  });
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
