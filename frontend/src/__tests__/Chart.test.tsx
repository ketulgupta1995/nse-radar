import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import type { PriceSeries } from "../api/types";
import PriceChart, { pickZones, rangeFrom, useChartView } from "../components/chart/PriceChart";
import { TradeBoxesPrimitive } from "../components/chart/tradeBoxes";
import { chartColors } from "../lib/chartTheme";
// A stand-in for lightweight-charts: records calls so the toolbar and legend can be checked without a canvas.
const h = vi.hoisted(() => ({
  primitives: [] as { trades: { entry_date: string }[] }[],
  setVisibleLogicalRange: vi.fn(),
  series: [] as object[],
  markers: [] as { time: string }[][],
  crosshair: null as null | ((p: unknown) => void),
  chartOpts: [] as { rightPriceScale?: { mode?: number } }[],
}));
vi.mock("lightweight-charts", () => ({
  CandlestickSeries: "candles",
  HistogramSeries: "hist",
  LineSeries: "line",
  PriceScaleMode: { Normal: 0, Logarithmic: 1 },
  createSeriesMarkers: (_s: unknown, m: { time: string }[]) => {
    h.markers.push(m);
  },
  createChart: (_el: unknown, o: { rightPriceScale?: { mode?: number } }) => {
    h.chartOpts.push(o);
    return {
    addSeries: () => {
      const s = {
        setData: () => undefined,
        priceScale: () => ({ applyOptions: () => undefined }),
        attachPrimitive: (p: { trades: { entry_date: string }[] }) => h.primitives.push(p),
      };
      h.series.push(s);
      return s;
    },
    timeScale: () => ({
      subscribeVisibleLogicalRangeChange: () => undefined,
      setVisibleLogicalRange: h.setVisibleLogicalRange,
    }),
    subscribeCrosshairMove: (fn: (p: unknown) => void) => {
      h.crosshair = fn;
    },
    applyOptions: () => undefined,
    remove: () => undefined,
    };
  },
}));

beforeEach(() => {
  localStorage.removeItem("nr.chartDetail");
  localStorage.removeItem("nr.chartRange");
  h.chartOpts.length = 0;
  h.series.length = 0;
  h.primitives.length = 0;
  h.markers.length = 0;
  h.setVisibleLogicalRange.mockClear();
  vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  document.documentElement.classList.remove("dark");
});

const bars = [
  { t: "2025-01-02", o: 1, h: 2, l: 1, c: 2, v: 10 },
  { t: "2026-10-01", o: 3, h: 4, l: 3, c: 4, v: 10 },
  { t: "2026-11-06", o: 5, h: 6, l: 5, c: 6, v: 10 },
];
const data = { symbol: "X", source: "nse", bars, indicators: {}, actions: [] } as unknown as PriceSeries;

test("chart colours differ between dark and light", () => {
  const light = chartColors();
  document.documentElement.classList.add("dark");
  const dark = chartColors();
  expect(dark.background).not.toBe(light.background);
  expect(dark.text).not.toBe(light.text);
});

test("rangeFrom picks the first bar inside the window, or null for All", () => {
  expect(rangeFrom(bars, 30)).toBe("2026-11-06"); // cutoff 2026-10-07: the 10-01 bar is too old
  expect(rangeFrom(bars, 91)).toBe("2026-10-01"); // cutoff 2026-08-07
  expect(rangeFrom(bars, null)).toBeNull();
  expect(rangeFrom([], 30)).toBeNull();
});

test("timeframe buttons set the visible range without new data", () => {
  render(<PriceChart data={data} active={[]} catalogue={[]} />);
  // default 1Y: one year before 2026-11-06 is 2025-11-06, so the first bar from then on is 2026-10-01 (bar 1);
  // the range ends 4 empty bars past the last candle (bar 2) so a label there is not cut off
  expect(h.setVisibleLogicalRange).toHaveBeenLastCalledWith({ from: 1, to: 6 });
  fireEvent.click(screen.getByRole("button", { name: "1M" }));
  expect(h.setVisibleLogicalRange).toHaveBeenLastCalledWith({ from: 2, to: 6 });
  fireEvent.click(screen.getByRole("button", { name: "Max" }));
  expect(h.setVisibleLogicalRange).toHaveBeenLastCalledWith({ from: 0, to: 6 });
});

/** The page's view state wired to the chart, as Stock.tsx does it. */
function Harness() {
  const v = useChartView();
  return (
    <PriceChart
      data={data} active={[]} catalogue={[]}
      range={v.range} onRangeChange={v.pickRange} interval={v.interval} onIntervalChange={v.pickInterval}
      log={v.log} onLogChange={v.setLog}
    />
  );
}
const pressed = (name: string) => screen.getByRole("button", { name }).getAttribute("aria-pressed") === "true";

test("default is the 6M view with daily candles and a linear scale", () => {
  render(<Harness />);
  expect(pressed("6M")).toBe(true);
  expect(pressed("D")).toBe(true);
  expect(pressed("Log")).toBe(false);
  expect(h.chartOpts.at(-1)?.rightPriceScale?.mode).toBe(0); // PriceScaleMode.Normal
});

test("5Y switches the candles to weekly and Max to monthly", () => {
  render(<Harness />);
  fireEvent.click(screen.getByRole("button", { name: "5Y" }));
  expect(pressed("W")).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Max" }));
  expect(pressed("M")).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "1Y" }));
  expect(pressed("D")).toBe(true);
});

test("a manual D/W/M pick is kept per timeframe", () => {
  render(<Harness />);
  fireEvent.click(screen.getByRole("button", { name: "W" })); // override at 6M
  fireEvent.click(screen.getByRole("button", { name: "1M" }));
  expect(pressed("D")).toBe(true); // 1M has no override: automatic
  fireEvent.click(screen.getByRole("button", { name: "Max" }));
  expect(pressed("M")).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "6M" }));
  expect(pressed("W")).toBe(true); // the 6M override is remembered
});

test("Log toggles the right price scale to logarithmic", () => {
  render(<Harness />);
  fireEvent.click(screen.getByRole("button", { name: "Log" }));
  expect(pressed("Log")).toBe(true);
  expect(h.chartOpts.at(-1)?.rightPriceScale?.mode).toBe(1); // PriceScaleMode.Logarithmic
  fireEvent.click(screen.getByRole("button", { name: "Log" }));
  expect(h.chartOpts.at(-1)?.rightPriceScale?.mode).toBe(0);
});

test("legend shows the last bar, then the hovered bar", () => {
  render(<PriceChart data={data} active={[]} catalogue={[]} />);
  expect(screen.getByTestId("legend").textContent).toContain("C 6.00");
  act(() => h.crosshair?.({ time: "2026-10-01", seriesData: new Map([[h.series[0], { open: 3, high: 4, low: 3, close: 4 }]]) }));
  expect(screen.getByTestId("legend").textContent).toContain("2026-10-01");
  expect(screen.getByTestId("legend").textContent).toContain("C 4.00");
  act(() => h.crosshair?.({ time: undefined, seriesData: new Map() }));
  expect(screen.getByTestId("legend").textContent).toContain("C 6.00");
});

test("smart-money layers add zone lines and markers", () => {
  const smc = {
    swings: [{ t: "2026-10-01", price: 4, kind: "high", label: "HH" }],
    events: [{ t: "2026-11-06", kind: "BOS", dir: "up", level: 4 }],
    order_blocks: [{ t_start: "2026-10-01", top: 4, bottom: 3, dir: "bull" }],
    fvgs: [{ t_start: "2026-10-01", top: 5, bottom: 4, dir: "bear" }],
    sweeps: [],
    trend: "up",
  } as const;
  render(<PriceChart data={data} active={[]} catalogue={[]} />);
  const plain = h.series.length;
  cleanup();
  h.series.length = 0;
  render(<PriceChart data={data} active={[]} catalogue={[]} smc={smc as never} />);
  // simple (default): both zones sit below the close of 6, so only the nearest support is drawn; no HH or BOS labels
  expect(h.series.length - plain).toBe(2);
  expect(h.markers.length).toBe(0);
  expect(screen.getByTestId("smc-trend").textContent).toContain("rising");
  expect(screen.getByLabelText("Chart key").textContent).toContain("Support");
  h.series.length = 0;
  h.markers.length = 0;
  fireEvent.click(screen.getByRole("button", { name: "Detailed" }));
  expect(h.series.length - plain).toBe(4); // two zones, a top and a bottom line each
  expect(h.markers[h.markers.length - 1].map((x) => (x as { text?: string }).text)).toEqual(["HH", "BOS"]);
  expect(localStorage.getItem("nr.chartDetail")).toBe("detailed");
});

test("pickZones keeps the nearest support and resistance in simple mode", () => {
  const z = (bottom: number, top: number) => ({ t_start: "2026-10-01", bottom, top, dir: "bull" as const });
  const zones = [z(1, 2), z(4, 5), z(7, 8), z(10, 11)];
  expect(pickZones(zones, 6, "simple").map((p) => [p.zone.bottom, p.role])).toEqual([[4, "support"], [7, "resistance"]]);
  expect(pickZones(zones, 6, "detailed")).toHaveLength(4);
  expect(pickZones([], 6, "simple")).toEqual([]);
});

test("strategy trades add entry and exit markers, merged in time order with the smart-money ones", () => {
  const trades = [
    { entry_date: "2026-10-01", entry: 3, exit_date: "2026-11-06", exit: 5, reason: "target", stop: 2, target: 5, pnl_pct: 4.2, days: 1 },
  ];
  const smc = {
    swings: [], events: [{ t: "2026-10-01", kind: "BOS", dir: "up", level: 4 }], order_blocks: [], fvgs: [], sweeps: [], trend: "up",
  };
  render(<PriceChart data={data} active={[]} catalogue={[]} />);
  const plain = h.series.length;
  cleanup();
  h.series.length = 0;
  render(<PriceChart data={data} active={[]} catalogue={[]} smc={smc as never} trades={trades} />);
  expect(h.series.length - plain).toBe(0); // no dashed lines any more: the boxes are one primitive
  expect(h.primitives).toHaveLength(1);
  expect(h.primitives[0].trades.map((t) => t.entry_date)).toEqual(["2026-10-01"]);
  // simple mode: the BOS is hidden, the exit reads "Sell"
  let m = h.markers[h.markers.length - 1];
  expect(m.map((x) => (x as { text?: string }).text)).toEqual(["Buy", "Sell"]);
  fireEvent.click(screen.getByRole("button", { name: "Detailed" }));
  m = h.markers[h.markers.length - 1];
  expect(m.map((x) => x.time)).toEqual(["2026-10-01", "2026-10-01", "2026-11-06"]);
  expect(m.map((x) => (x as { text?: string }).text)).toContain("Sell");
});

test("simple mode boxes the latest trade only, detailed boxes every trade", () => {
  const more = { ...data, bars: [...bars, { t: "2026-11-07", o: 6, h: 7, l: 6, c: 7, v: 10 }] } as PriceSeries;
  const trades = [
    { entry_date: "2025-01-02", entry: 1, exit_date: "2026-10-01", exit: 4, reason: "target", stop: 1, target: 4, pnl_pct: 3, days: 1 },
    { entry_date: "2026-11-06", entry: 5, exit_date: "2026-11-07", exit: 7, reason: "target", stop: 4, target: 7, pnl_pct: 2, days: 1 },
  ];
  render(<PriceChart data={more} active={[]} catalogue={[]} trades={trades} />);
  expect(h.primitives.map((p) => p.trades.map((t) => t.entry_date))).toEqual([["2026-11-06"]]);
  h.primitives.length = 0;
  fireEvent.click(screen.getByRole("button", { name: "Detailed" }));
  expect(h.primitives.map((p) => p.trades.map((t) => t.entry_date))).toEqual([["2025-01-02", "2026-11-06"]]);
  expect(screen.getByLabelText("Chart key").textContent).toContain("green box");
});

test("an open trade gets a buy arrow but no sell, and a fresh signal marks the last candle", () => {
  const trades = [
    { entry_date: "2026-10-01", entry: 3, exit_date: "2026-11-06", exit: 5, reason: "still open", stop: 2, target: 6, pnl_pct: 4.2, days: 1, open: true },
  ];
  render(<PriceChart data={data} active={[]} catalogue={[]} trades={trades} />);
  let m = h.markers[h.markers.length - 1];
  expect(m.map((x) => (x as { text?: string }).text)).toEqual(["Buy"]);
  expect(h.primitives[0].trades.map((t) => t.entry_date)).toEqual(["2026-10-01"]);
  let keyText = screen.getByLabelText("Chart key").textContent ?? "";
  expect(keyText).toContain("still in a trade");
  expect(keyText).not.toContain("Sell");
  cleanup();
  render(<PriceChart data={data} active={[]} catalogue={[]} trades={[]} signal={{ date: "2026-11-06", close: 5 }} />);
  m = h.markers[h.markers.length - 1];
  expect(m.map((x) => [x.time, (x as { text?: string }).text])).toEqual([["2026-11-06", "Buy signal"]]);
  keyText = screen.getByLabelText("Chart key").textContent ?? "";
  expect(keyText).toContain("next day's open");
  expect(screen.getByRole("button", { name: "Detailed" })).toBeTruthy();
});

test("the mini chart has no toolbar or key and starts at 6 months", () => {
  render(<PriceChart data={data} active={[]} catalogue={[]} mini />);
  expect(screen.getByRole("group", { name: "Timeframe", hidden: true }).closest("[hidden]")).toBeTruthy();
  expect(screen.queryByLabelText("Chart key")).toBeNull();
});

test("the boxes primitive draws a green and a red box and the result at the exit", () => {
  const fills: string[] = [];
  const texts: string[] = [];
  const ctx = { fillRect: () => fills.push(ctx.fillStyle), fillText: (t: string) => texts.push(t), fillStyle: "", font: "", textAlign: "" };
  const prim = new TradeBoxesPrimitive(
    [{ entry_date: "a", entry: 5, exit_date: "b", exit: 7, reason: "target", stop: 4, target: 7, pnl_pct: 40, days: 1 }],
    { up: "#0f0", down: "#f00", upFill: "#0f08", downFill: "#f008", text: "#fff" },
    "b",
  );
  const chart = { timeScale: () => ({ timeToCoordinate: (t: string) => (t === "a" ? 10 : 90) }) };
  const series = { priceToCoordinate: (p: number) => 100 - p * 10 };
  prim.attached({ chart, series, requestUpdate: () => undefined } as never);
  const renderer = prim.paneViews()[0].renderer() as { draw: (t: unknown) => void };
  renderer.draw({ useBitmapCoordinateSpace: (fn: (s: unknown) => void) => fn({ context: ctx, horizontalPixelRatio: 1, verticalPixelRatio: 1 }) });
  expect(fills).toEqual(["#0f08", "#f008"]);
  expect(texts).toEqual(["+40.0%"]);
});
