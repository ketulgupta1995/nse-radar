import { QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import { api } from "../api/client";
import type { SymbolSummary } from "../api/types";
import StockPeek, { StockLink, usePeek } from "../components/stock/peek";
import SummaryStrip from "../components/stock/SummaryStrip";
import { makeQueryClient } from "../lib/query";
import { setPhone } from "./phone";

vi.mock("../components/chart/PriceChart", () => ({
  default: ({ mini }: { mini?: boolean }) => <div>chart{mini ? " mini" : ""}</div>,
}));

const FULL: SymbolSummary = {
  symbol: "TRENT",
  as_of: "2026-12-04",
  data: {
    last_close: 5000,
    change_pct: 1.2,
    strategies: [
      { id: 7, name: "Breakout 20", style: "breakout", plan: { entry: 5000, stop: 4800, target: 5400, rr: 2 }, live: { n: 4, win_rate: 50 } },
      { id: 9, name: "Quality dip", style: "dip", plan: { entry: 5000, stop: 4700, target: 5600, rr: 2 }, live: { n: 0, win_rate: null } },
    ],
    agree_count: 2,
    sector: { name: "Retail", rs_1m: 3.4, rank: 2, of: 12 },
    broker: { n: 3, avg_target: 5600, upside_pct: 12, latest_date: "2026-11-30" },
    next_results: { date: "2026-12-10", days: 4 },
    leaders_rank: 5,
    regime_fit: true,
  },
  unseen_alerts: 0,
  watch: { stage: "watching", plan: null, starred: false },
  position: { id: 1, qty: 10, entry_date: "2026-11-01", entry_price: 4900, stop: null, target: null },
};

let summary: SymbolSummary = FULL;

beforeEach(() => {
  summary = FULL;
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
  vi.spyOn(api, "get").mockImplementation(async (p: string) => {
    if (p.endsWith("/summary")) return summary as never;
    if (p.startsWith("/signals")) return { total: 3, rows: [] } as never;
    if (p.startsWith("/prices/")) return { bars: [{ t: "2026-12-04", o: 1, h: 2, l: 1, c: 2, v: 1 }], indicators: {}, actions: [] } as never;
    return null as never;
  });
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

function Where() {
  const l = useLocation();
  return <span data-testid="where">{l.pathname + l.search}</span>;
}

function Row({ sym }: { sym: string }) {
  return <StockLink symbol={sym} />;
}

function mount(ui: React.ReactNode, at = "/") {
  return render(
    <QueryClientProvider client={makeQueryClient()}>
      <MemoryRouter initialEntries={[at]}>
        <Routes>
          <Route path="*" element={<>{ui}<Where /></>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

test("the strip shows every section and links to the details", async () => {
  mount(<SummaryStrip symbol="TRENT" onAsk={() => undefined} />);
  expect(await screen.findByText("2 strategies say buy")).toBeTruthy();
  expect(screen.getByTestId("strip-price").textContent).toContain("5,000.00");
  const rows = screen.getAllByTestId("strip-strategy");
  expect(rows).toHaveLength(2);
  expect(within(rows[0]).getByText("Breakout 20").getAttribute("href")).toBe("/strategies/7");
  expect(rows[0].textContent).toContain("live: 4 trades");
  expect(rows[0].textContent).toContain("early days");
  expect(within(rows[0]).getByRole("img").getAttribute("aria-label")).toContain("Stop 4800");
  expect(rows[0].textContent).toContain("Risk to reward");
  expect(rows[1].textContent).toContain("no live trades yet");
  expect(screen.getByText("Retail").getAttribute("href")).toBe("/markets?sector=Retail");
  expect(screen.getByText(/rank 2 of 12/)).toBeTruthy();
  expect(screen.getByText(/3 reports, average target/)).toBeTruthy();
  expect(screen.getByText(/Results 10 Dec/)).toBeTruthy();
  expect(screen.getByText("Suits this market")).toBeTruthy();
  await waitFor(() => expect(screen.getByText(/3 past ideas/)).toBeTruthy());
  expect(screen.getByText(/Watching/)).toBeTruthy();
  expect(screen.getByText(/Holding 10 bought at/)).toBeTruthy();
  expect(screen.getByRole("button", { name: /Ask Claude/ })).toBeTruthy();
  expect(screen.queryByText("Add to My trades")).toBeNull(); // already on the list
  expect(screen.queryByText(/I bought/)).toBeNull();
  expect(screen.getByText(/Not investment advice/)).toBeTruthy();
  expect(screen.getAllByLabelText("Explain").length).toBeGreaterThan(6);
});

test("empty sections are hidden and Add to My trades posts to the watchlist", async () => {
  summary = {
    ...FULL,
    data: { ...FULL.data!, strategies: [], agree_count: 0, sector: null, broker: null, next_results: null, regime_fit: false },
    watch: null,
    position: null,
  };
  (api.get as unknown as ReturnType<typeof vi.fn>).mockImplementation(async (p: string) =>
    p.endsWith("/summary") ? summary : p.startsWith("/signals") ? { total: 0, rows: [] } : null,
  );
  const post = vi.spyOn(api, "post").mockResolvedValue({} as never);
  mount(<SummaryStrip symbol="TRENT" />);
  expect(await screen.findByText("0 strategies say buy")).toBeTruthy();
  expect(screen.getByText(/None of your strategies/)).toBeTruthy();
  for (const t of ["Sector", "Brokers", "Results date", "Your history"]) expect(screen.queryByText(t)).toBeNull();
  expect(screen.queryByText("Suits this market")).toBeNull();
  expect(screen.queryByRole("button", { name: /Ask Claude/ })).toBeNull();
  fireEvent.click(screen.getByText("Add to My trades"));
  await waitFor(() => expect(post).toHaveBeenCalledWith("/watchlist", { symbol: "TRENT" }));
});

test("I bought opens the quick-buy dialog", async () => {
  summary = { ...FULL, watch: null, position: null };
  (api.get as unknown as ReturnType<typeof vi.fn>).mockImplementation(async (p: string) =>
    p.endsWith("/summary") ? summary : p.startsWith("/signals") ? { total: 0, rows: [] } : { last_close: 100, qty: 50 },
  );
  const post = vi.spyOn(api, "post").mockResolvedValue({ symbol: "TRENT" } as never);
  mount(<SummaryStrip symbol="TRENT" />);
  fireEvent.click(await screen.findByText("I bought"));
  fireEvent.click(await screen.findByText("Save"));
  await waitFor(() => expect(post).toHaveBeenCalled());
  expect((post.mock.calls[0] as unknown[])[0]).toBe("/positions/quick");
});

test("a stock with no built summary says so", async () => {
  summary = { ...FULL, data: null, watch: null, position: null };
  mount(<SummaryStrip symbol="TRENT" />);
  expect(await screen.findByText(/No summary has been built/)).toBeTruthy();
});

test("a strategy with no plan (too little history) says so instead of crashing", async () => {
  const d = FULL.data!;
  summary = { ...FULL, watch: null, data: { ...d, strategies: [{ ...d.strategies[0], plan: null }] } };
  mount(<SummaryStrip symbol="TRENT" />);
  expect(await screen.findByText(/No plan yet: too little price history/)).toBeTruthy();
  expect(screen.getByText("Breakout 20")).toBeTruthy();
});

test("?peek=TRENT opens the panel; closing removes the param", async () => {
  mount(<StockPeek />, "/ideas?peek=TRENT&x=1");
  const panel = await screen.findByRole("dialog");
  expect(await within(panel).findByText("chart mini")).toBeTruthy();
  expect(await within(panel).findByText("2 strategies say buy")).toBeTruthy();
  expect(within(panel).getByRole("link", { name: "Open full page" }).getAttribute("href")).toBe("/stock/TRENT");
  fireEvent.click(within(panel).getByRole("button", { name: "Close" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(screen.getByTestId("where").textContent).toBe("/ideas?x=1");
});

test("the panel's Ask Claude goes to the full page with its Ask panel open", async () => {
  mount(<StockPeek />, "/ideas?peek=TRENT");
  const panel = await screen.findByRole("dialog");
  fireEvent.click(await within(panel).findByRole("button", { name: /Ask Claude/ }));
  await waitFor(() => expect(screen.getByTestId("where").textContent).toBe("/stock/TRENT?ask=1"));
});

test("a plain click on a stock link opens the panel; a modified click navigates", async () => {
  mount(<><Row sym="TRENT" /><StockPeek /></>, "/ideas");
  const link = screen.getByRole("link", { name: "TRENT" });
  expect(link.getAttribute("href")).toBe("/stock/TRENT");
  // Ctrl/Cmd/Shift keeps the browser's own link behaviour (new tab) and never opens the panel
  for (const mod of [{ ctrlKey: true }, { metaKey: true }, { shiftKey: true }]) expect(fireEvent.click(link, mod)).toBe(true);
  expect(screen.getByTestId("where").textContent).toBe("/ideas");
  expect(screen.queryByRole("dialog")).toBeNull();
  cleanup();
  mount(<><Row sym="TRENT" /><StockPeek /></>, "/ideas");
  fireEvent.click(screen.getByRole("link", { name: "TRENT" }));
  expect(screen.getByTestId("where").textContent).toBe("/ideas?peek=TRENT");
  expect(await screen.findByRole("dialog")).toBeTruthy();
});

test("usePeek().open sets the param", () => {
  function Btn() {
    const { open } = usePeek();
    return <button onClick={() => open("tcs")}>go</button>;
  }
  mount(<Btn />, "/markets");
  fireEvent.click(screen.getByText("go"));
  expect(screen.getByTestId("where").textContent).toBe("/markets?peek=TCS");
});

test("on a phone the panel is a bottom sheet", async () => {
  act(() => setPhone(true));
  mount(<StockPeek />, "/?peek=TRENT");
  expect((await screen.findByRole("dialog")).getAttribute("data-variant")).toBe("sheet");
  expect(await screen.findByText("2 strategies say buy")).toBeTruthy();
  act(() => setPhone(false));
});
