import { QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { RouterProvider, createMemoryRouter } from "react-router-dom";
import { type MockInstance, afterEach, beforeEach, expect, test, vi } from "vitest";

import { api } from "../api/client";
import type { BacktestListItem, ModelSummary, ModelTrades, PaperSummary, Strategy, StrategyRecord, StrategySignals } from "../api/types";
import { makeQueryClient } from "@/lib/query";
import { sortStrategies } from "@/lib/strategies";
import { routes } from "../routes";
import { setPhone } from "./phone";

const chart = vi.hoisted(() => ({ series: [] as { title: string; n: number }[] }));
vi.mock("lightweight-charts", () => ({
  LineSeries: "line",
  createChart: () => ({
    addSeries: (_t: unknown, o: { title: string }) => {
      const s = { title: o.title, n: 0, setData: (d: unknown[]) => void (s.n = d.length) };
      chart.series.push(s);
      return s;
    },
    timeScale: () => ({ fitContent: () => undefined }),
    applyOptions: () => undefined,
    remove: () => undefined,
  }),
}));
vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });

beforeEach(() => {
  chart.series.length = 0;
  act(() => setPhone(false));
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

const rule = { all: [{ left: { ind: "close" }, op: ">", right: { value: 1 } }] } as Strategy["entry_rule"];
const EXITS = [{ type: "stop_atr", params: { k: 2 } }, { type: "time_stop", params: { days: 40 } }];
const record = (n: number, win: number | null, excess: number | null, passes = false): StrategyRecord => ({
  live: { n, wins: 0, win_rate: win, avg_r: 0.4, replayed_n: 3 },
  bt12: excess === null ? null : { cagr: 20, excess, win_rate: 55, trades: 40 },
  bt4y: excess === null ? null : { cagr: 18, excess, win_rate: 52, trades: 90 },
  wf: { passes, months: 6, as_of: "2026-11" },
});
function strat(id: number, name: string, style: Strategy["style"], over: Partial<Strategy> = {}): Strategy {
  return {
    id, key: name, name, description: `${name} words`, style, origin: "swing", enabled: true, pinned: false,
    is_preset: true, entry_rule: rule, exits: EXITS as unknown as Strategy["exits"], describe: `Close is above ${id}`,
    last_run_as_of: "2026-11-06", count: 0, last_signal: "2026-11-05", record: record(30, 60, 5, true), ...over,
  };
}
const LIST: Strategy[] = [
  strat(1, "Breakout 20", "breakout", { count: 3 }),
  strat(2, "Quality uptrend", "quality", { record: record(4, 40, 9) }),
  strat(3, "Dip buyer", "dip", { enabled: false, last_signal: null, record: record(0, null, null) }),
];
const DEFS = [
  { type: "stop_atr", label: "Stop-loss (ATR)", explain: "e", when: "intraday", params: [{ name: "k", kind: "float", default: 2, min: 0, max: 9, label: "ATRs below entry" }] },
  { type: "time_stop", label: "Time stop", explain: "e", when: "close", params: [{ name: "days", kind: "int", default: 40, min: 1, max: 99, label: "trading days" }] },
];
const sig = (id: number, source: string, ret: number | null) =>
  ({ id, source, strategy_id: 1, strategy_name: "Breakout 20", symbol: `S${id}`, name: null, as_of: `2026-11-0${id}`, rank: null, score: null,
    reasons: [], planned_entry: 100, planned_stop: 95, planned_target: 110, current_price: 101,
    outcome: ret === null ? null : { status: "closed", entry_date: null, entry_fill: 100, gap_pct: 0, exit_date: null, exit_fill: null, exit_reason: "target", days_held: 4, return_pct: ret, r_multiple: 1, mfe_r: 1, mae_r: 0, excess_pct: null } }) as unknown as StrategySignals["rows"][number];
const weekly: BacktestListItem[] = [
  { id: 50, name: "Weekly 4y: Breakout 20", status: "done", created_at: "2026-11-01T08:00:00", finished_at: null, kind: "explore", parent_id: null,
    metrics: { is: { cagr: 18, excess: 5 } } },
];
const eq = (day: string, equity: number, nifty: number) => ({ day, equity, nifty });
const SUMMARY: ModelSummary = {
  capital: 1_000_000, started: "2026-11-16", as_of: "2026-11-20",
  equity: [eq("2026-11-18", 1_000_000, 1_000_000), eq("2026-11-19", 1_020_000, 1_005_000), eq("2026-11-20", 1_050_000, 1_010_000)],
  open: [{ id: 5, strategy_id: 1, strategy_name: "Breakout 20", symbol: "OPEN1", name: "Open One", entry_date: "2026-11-19", entry_price: 100,
    qty: 50, replayed: false, current_price: 104, stop: 96, target: 112, return_pct: 4 }],
  stats: { value: 1_050_000, return_pct: 5, nifty_return_pct: 1, vs_nifty_pct: 4, max_drawdown_pct: -2.5, win_rate: 62, trades: 8, open_n: 1 },
};
const closedRow = (id: number, replayed: boolean) => ({
  id, strategy_id: 1, strategy_name: "Breakout 20", symbol: `CL${id}`, name: null, entry_date: "2026-05-01", entry_price: 100, qty: 10,
  replayed, exit_date: "2026-05-09", exit_price: 110, exit_reason: "target", pnl_inr: 950, return_pct: 9.5,
});

let get: MockInstance<typeof api.get>;
let patch: MockInstance<typeof api.patch>;
let post: MockInstance<typeof api.post>;
beforeEach(() => {
  get = vi.spyOn(api, "get").mockImplementation((path: string) => {
    if (path === "/strategies") return Promise.resolve(LIST);
    if (path === "/backtests/exits") return Promise.resolve(DEFS);
    if (path.startsWith("/backtests?strategy_id=")) return Promise.resolve(weekly);
    if (path.startsWith("/strategies/1/signals")) {
      const second = path.includes("cursor=");
      return Promise.resolve({ rows: second ? [sig(3, "strategy", -2)] : [sig(1, "replay", 4), sig(2, "strategy", null)], next_cursor: second ? null : "c1" } satisfies StrategySignals);
    }
    if (path === "/model/summary") return Promise.resolve(SUMMARY);
    if (path.startsWith("/model/trades")) {
      const second = path.includes("cursor=");
      return Promise.resolve({ rows: second ? [closedRow(9, false)] : [closedRow(8, true)], next_cursor: second ? null : "x|8" } satisfies ModelTrades);
    }
    if (path === "/backtests") return Promise.resolve([]);
    if (path === "/backtests/batches") return Promise.resolve([]);
    if (path === "/cloud/status") return Promise.resolve({ runtime: "local" });
    return Promise.reject(new Error(`unexpected ${path}`));
  });
  patch = vi.spyOn(api, "patch").mockResolvedValue({});
  post = vi.spyOn(api, "post").mockResolvedValue({ id: 77 });
});

function mount(url: string) {
  const router = createMemoryRouter(routes.map((r) => ({ path: r.path, element: r.element })), { initialEntries: [url] });
  render(<QueryClientProvider client={makeQueryClient()}><RouterProvider router={router} /></QueryClientProvider>);
  return router;
}
const card = (name: string) => screen.getByRole("heading", { name }).closest("[aria-label]") as HTMLElement;

test("lists every strategy with its record, greying small samples, off ones and last signal", async () => {
  mount("/strategies");
  const c1 = await screen.findByLabelText("Breakout 20");
  expect(within(c1).getByText(/Won/)).toBeTruthy();
  expect(within(c1).getByText("Passes walk-forward")).toBeTruthy();
  expect(within(c1).getByText("Last signal 2026-11-05")).toBeTruthy();
  expect(within(c1).getByRole("link", { name: "3 stocks flagged now" }).getAttribute("href")).toBe("/ideas?strategy=1");
  expect(within(c1).queryByText(/early days/)).toBeNull();
  expect(within(screen.getByLabelText("Quality uptrend")).getAllByText(/early days/).length).toBeGreaterThan(0);
  const off = screen.getByLabelText("Dip buyer");
  expect(within(off).getByText("No signal yet")).toBeTruthy();
  expect(within(off).getByRole("switch", { name: "Enabled: Dip buyer" }).getAttribute("aria-checked")).toBe("false");
  expect(screen.getByRole("link", { name: "New strategy" }).getAttribute("href")).toBe("/strategies/new");
});

test("filter by style and sort by live win rate or backtest edge", async () => {
  mount("/strategies");
  await screen.findByLabelText("Breakout 20");
  const order = () => screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent);
  expect(order()).toEqual(["Breakout 20", "Quality uptrend", "Dip buyer"]); // live win rate 60, 40, none
  fireEvent.change(screen.getByLabelText("Sort by"), { target: { value: "backtest" } });
  expect(order()).toEqual(["Quality uptrend", "Breakout 20", "Dip buyer"]); // excess 9, 5, none
  fireEvent.click(screen.getByRole("button", { name: /^Dip/ }));
  expect(order()).toEqual(["Dip buyer"]);
  expect(sortStrategies(LIST, "name").map((s) => s.name)).toEqual(["Breakout 20", "Dip buyer", "Quality uptrend"]);
});

test("only switched on: hides off strategies and is remembered", async () => {
  localStorage.clear();
  mount("/strategies");
  await screen.findByLabelText("Breakout 20");
  const order = () => screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent);
  const chip = screen.getByRole("button", { name: /Only switched on/ });
  expect(chip.getAttribute("aria-pressed")).toBe("false");
  fireEvent.click(chip);
  expect(order()).toEqual(["Breakout 20", "Quality uptrend"]); // Dip buyer is off
  expect(localStorage.getItem("only-switched-on")).toBe("1");
  fireEvent.click(screen.getByRole("button", { name: /Only switched on/ }));
  expect(order()).toEqual(["Breakout 20", "Quality uptrend", "Dip buyer"]);
  localStorage.clear();
});

test("the on/off switch and the pin button PATCH the strategy", async () => {
  mount("/strategies");
  await screen.findByLabelText("Breakout 20");
  fireEvent.click(within(card("Breakout 20")).getByRole("switch", { name: "Enabled: Breakout 20" }));
  await waitFor(() => expect(patch).toHaveBeenCalledWith("/strategies/1", { enabled: false }));
  fireEvent.click(within(card("Dip buyer")).getByRole("button", { name: "Pinned: Dip buyer" }));
  await waitFor(() => expect(patch).toHaveBeenCalledWith("/strategies/3", { pinned: true }));
});

test("tabs are routes: Backtests, Batches, Model portfolio, and back", async () => {
  const router = mount("/strategies");
  await screen.findByLabelText("Breakout 20");
  const nav = () => within(screen.getByRole("navigation", { name: "Strategies sections" })); // each tab remounts it
  expect(nav().getByRole("link", { name: "All strategies" }).getAttribute("aria-current")).toBe("page");
  fireEvent.click(nav().getByRole("link", { name: "Backtests" }));
  await screen.findByText("No backtests yet.");
  expect(router.state.location.pathname).toBe("/strategies/backtests");
  fireEvent.click(nav().getByRole("link", { name: "Batches" }));
  await screen.findByText("No batches yet.");
  expect(router.state.location.pathname).toBe("/strategies/backtests/batches");
  fireEvent.click(nav().getByRole("link", { name: "Model portfolio" }));
  await screen.findByText("OPEN1");
  expect(router.state.location.pathname).toBe("/strategies/model");
  expect(nav().getByRole("link", { name: "Model portfolio" }).getAttribute("aria-current")).toBe("page");
});

test("the old /backtests and /track-record routes are gone", () => {
  const paths = routes.map((r) => r.path);
  expect(paths.filter((p) => p.startsWith("/backtests") || p === "/track-record")).toEqual([]);
  expect(paths).toContain("/strategies/backtests/batch/:runId");
});

test("detail shows rule, sell plan, track record, weekly backtests, signals and Backtest again", async () => {
  const router = mount("/strategies/1");
  await screen.findByRole("heading", { name: "Breakout 20" });
  expect(screen.getByText("Close is above 1")).toBeTruthy();
  await screen.findByText("Stop-loss (ATR): 2 ATRs below entry");
  expect(screen.getByText("Time stop: 40 trading days")).toBeTruthy();
  expect(screen.getByText(/Walk-forward: passing/)).toBeTruthy();
  expect(await screen.findByRole("link", { name: "Weekly 4y: Breakout 20" })).toBeTruthy();
  expect(get).toHaveBeenCalledWith("/backtests?strategy_id=1");
  await screen.findByText("S1");
  expect(screen.getByText(/\(replayed\)/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Show older signals" }));
  await screen.findByText("S3");
  expect(get).toHaveBeenCalledWith("/strategies/1/signals?limit=50&cursor=c1");
  fireEvent.click(screen.getByRole("button", { name: "Backtest again" }));
  await waitFor(() => expect(post).toHaveBeenCalled());
  const [path, body] = post.mock.calls[0] as [string, { name: string; config: { exits: unknown; end: null } }];
  expect(path).toBe("/strategies/1/backtest");
  expect(body.name).toBe("Breakout 20 (4-year check)");
  expect(body.config.exits).toEqual(EXITS);
  await waitFor(() => expect(router.state.location.pathname).toBe("/strategies/backtests/77"));
});

test("an unknown strategy id says so", async () => {
  mount("/strategies/99");
  expect(await screen.findByText("No such strategy.")).toBeTruthy();
});

test("model portfolio: numbers, chart lines, open positions with a plan bar, replayed trades and paging", async () => {
  mount("/strategies/model");
  await screen.findByLabelText("Model portfolio numbers");
  const tiles = screen.getByLabelText("Model portfolio numbers");
  expect(within(tiles).getByText("+5.0%")).toBeTruthy(); // return
  expect(within(tiles).getByText("+4.0%")).toBeTruthy(); // against the Nifty
  expect(within(tiles).getByText("-2.5%")).toBeTruthy(); // worst fall
  expect(within(tiles).getByText("+62%")).toBeTruthy();
  expect(chart.series.map((s) => [s.title, s.n])).toEqual([["Model portfolio", 3], ["Nifty 500", 3]]);
  expect(screen.getByText(/Trades before 2026-11-16 are replayed/)).toBeTruthy();
  expect(screen.getByText("OPEN1")).toBeTruthy();
  expect(screen.getByTestId("plan-marker")).toBeTruthy();
  await screen.findByText("CL8");
  expect(screen.getByText(/\(replayed\)/)).toBeTruthy(); // CL8 was replayed, the open one was not
  fireEvent.click(screen.getByRole("button", { name: "Show older trades" }));
  await screen.findByText("CL9");
  expect(get).toHaveBeenCalledWith("/model/trades?cursor=x%7C8");
  expect(screen.getAllByText(/\(replayed\)/)).toHaveLength(1);
});

test("your paper record sits next to the model portfolio", async () => {
  const base = get.getMockImplementation()!;
  get.mockImplementation((path: string) =>
    path === "/paper/summary"
      ? Promise.resolve({
          since: "2026-12-01",
          you: { closed: 3, win_rate: 66.7, avg_return_pct: 2.5, open: 1, pnl_inr: 1500, open_pnl_inr: -200 },
          model: { closed: 5, win_rate: 40, avg_return_pct: 0.8 },
        } satisfies PaperSummary)
      : base(path));
  mount("/strategies/model");
  const card = await screen.findByTestId("paper-record");
  expect(within(card).getByText(/Since your first paper trade on 2026-12-01/)).toBeTruthy();
  expect(within(card).getByText("You (paper)")).toBeTruthy();
  expect(within(card).getByText("67%")).toBeTruthy();
  expect(within(card).getByText("40%")).toBeTruthy();
  expect(within(card).getByText(/1 still open/)).toBeTruthy();
});

test("paper record before any paper trade", async () => {
  const base = get.getMockImplementation()!;
  get.mockImplementation((path: string) =>
    path === "/paper/summary"
      ? Promise.resolve({ since: null, you: { closed: 0, win_rate: null, avg_return_pct: null, open: 0, pnl_inr: 0, open_pnl_inr: null }, model: null } satisfies PaperSummary)
      : base(path));
  mount("/strategies/model");
  expect(await screen.findByText(/No paper trades yet/)).toBeTruthy();
});

test("start over: asks first, then resets the model portfolio", async () => {
  const post = vi.spyOn(api, "post").mockResolvedValue({ run_id: 9 });
  mount("/strategies/model");
  fireEvent.click(await screen.findByRole("button", { name: "Start over with my current strategies" }));
  const box = screen.getByRole("group", { name: "Confirm start over" });
  expect(within(box).getByText(/can't be undone/)).toBeTruthy();
  expect(post).not.toHaveBeenCalled();
  fireEvent.click(within(box).getByRole("button", { name: "Cancel" }));
  expect(screen.queryByRole("group", { name: "Confirm start over" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Start over with my current strategies" }));
  fireEvent.click(screen.getByRole("button", { name: "Yes, start over" }));
  await waitFor(() => expect(post).toHaveBeenCalledWith("/model/reset"));
  await waitFor(() => expect(screen.queryByRole("group", { name: "Confirm start over" })).toBeNull());
});

test("start over: shows why it was refused", async () => {
  vi.spyOn(api, "post").mockRejectedValue(new Error("The portfolio is being updated right now. Try again in a few minutes."));
  mount("/strategies/model");
  fireEvent.click(await screen.findByRole("button", { name: "Start over with my current strategies" }));
  fireEvent.click(screen.getByRole("button", { name: "Yes, start over" }));
  expect((await screen.findByRole("alert")).textContent).toMatch(/being updated right now/);
});

test("model portfolio before its first run", async () => {
  get.mockImplementation((path: string) =>
    path === "/model/summary" ? Promise.resolve({ ...SUMMARY, equity: [], open: [], as_of: null }) : Promise.reject(new Error(path)));
  mount("/strategies/model");
  expect(await screen.findByText("The model portfolio has not started yet.")).toBeTruthy();
});

test("phone: cards, tabs and the model portfolio still render", async () => {
  act(() => setPhone(true));
  mount("/strategies");
  expect(await screen.findByLabelText("Breakout 20")).toBeTruthy();
  fireEvent.click(screen.getByRole("link", { name: "Model portfolio" }));
  expect(await screen.findByText("OPEN1")).toBeTruthy();
  expect(screen.getAllByTestId("phone-card").length).toBeGreaterThan(0);
});
