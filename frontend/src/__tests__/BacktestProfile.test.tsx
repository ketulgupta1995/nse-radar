import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, expect, test, vi } from "vitest";

import { api } from "../api/client";
import type { Backtest, MetricSet } from "../api/types";
import EquityChart from "../components/backtests/EquityChart";
import Backtests from "../pages/Backtests";

const h = vi.hoisted(() => ({ titles: [] as string[] }));
vi.mock("lightweight-charts", () => ({
  LineSeries: "line",
  createSeriesMarkers: () => undefined,
  createChart: () => ({
    addSeries: (_k: unknown, o: { title: string }) => {
      h.titles.push(o.title);
      return { setData: () => undefined };
    },
    timeScale: () => ({ fitContent: () => undefined }),
    applyOptions: () => undefined,
    remove: () => undefined,
  }),
}));

class RO { observe() {} unobserve() {} disconnect() {} }
vi.stubGlobal("ResizeObserver", RO);

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  h.titles.length = 0;
});

const ms = { cagr: 12, bench_cagr: 10, ew_cagr: 8, excess: 2, max_drawdown: -20, volatility: 15, trades: 40, win_rate: 55,
  avg_win: 8, avg_loss: -4, profit_factor: 1.8, avg_days: 20, exposure: 60, best: null, worst: null } as MetricSet;

test("equity chart draws the Average stock line only when points carry ew", () => {
  render(<EquityChart points={[{ t: "2020-01-01", v: 1, bench: 1, ew: 1 }]} oosStart={null} />);
  expect(h.titles).toEqual(["Strategy", "Nifty 500", "Average stock"]);
  cleanup();
  h.titles.length = 0;
  render(<EquityChart points={[{ t: "2020-01-01", v: 1, bench: 1 }]} oosStart={null} />);
  expect(h.titles).toEqual(["Strategy", "Nifty 500"]);
});

const base = {
  id: 5, name: "L", status: "done", kind: "legacy", run_id: 2, created_at: "2026-11-09T10:00:00", finished_at: "x",
  config: {}, warnings: [], metrics: { all: ms, is: ms, oos: ms, oos_start: "2020-01-02" },
  equity: [{ t: "2020-01-01", v: 1 }], trades: [],
} as unknown as Backtest;

function show(bt: Backtest) {
  vi.spyOn(api, "get").mockResolvedValue(bt);
  render(
    <MemoryRouter initialEntries={["/strategies/backtests/5"]}>
      <Routes><Route path="/strategies/backtests/:id" element={<Backtests />} /></Routes>
    </MemoryRouter>,
  );
}

test("Where it worked tab shows bucket tables and the disclaimer", async () => {
  const profile = { trend: { above: { n: 30, win_rate: 60, avg_pct: 2.5, total_pnl: 1000 } }, price: {} };
  show({ ...base, profile } as Backtest);
  const tab = await screen.findByRole("tab", { name: "Where it worked" });
  fireEvent.mouseDown(tab, { button: 0 });
  expect(await screen.findByText("Stock trend when bought")).toBeTruthy();
  expect(screen.getByText("Above average")).toBeTruthy();
  expect(screen.queryByText("Share price (₹)")).toBeNull();
  expect(screen.getByText(/Not investment advice/)).toBeTruthy();
});

test("the tab is hidden when the result has no profile (old results)", async () => {
  show(base);
  expect(await screen.findByText("Account value against the Nifty 500 and the average stock")).toBeTruthy();
  expect(screen.queryByRole("tab")).toBeNull();
  expect(screen.queryByText("Where it worked")).toBeNull();
});
