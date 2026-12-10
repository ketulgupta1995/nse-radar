import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render as rtlRender, screen } from "@testing-library/react";
import type { ReactElement } from "react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";

import type { Decision, IndicatorDef, PastIdea, PriceSeries, RelativeLine, Strategy } from "../api/types";
import PriceChart, { pickZones, rangeFrom, useChartView } from "../components/chart/PriceChart";
import { DEFAULT_LAYERS, countOn } from "../components/chart/LayersMenu";
import { TradeBoxesPrimitive } from "../components/chart/tradeBoxes";
import { TradeLinesPrimitive } from "../components/chart/tradeLines";
import { chartColors } from "../lib/chartTheme";
// A stand-in for lightweight-charts: records calls so the toolbar and legend can be checked without a canvas.
const h = vi.hoisted(() => ({
  primitives: [] as object[],
  priceLines: [] as number[],
  setVisibleLogicalRange: vi.fn(),
  series: [] as object[],
  markers: [] as { time: string }[][],
  crosshair: null as null | ((p: unknown) => void),
  chartOpts: [] as { rightPriceScale?: { mode?: number } }[],
  panes: [] as number[],
  lineData: [] as unknown[],
  titles: [] as string[],
  range: null as null | { from: number; to: number },
  rangeCbs: [] as (() => void)[],
}));
vi.mock("lightweight-charts", () => ({
  CandlestickSeries: "candles",
  HistogramSeries: "hist",
  LineSeries: "line",
  LineStyle: { Solid: 0, Dotted: 1, Dashed: 2 },
  PriceScaleMode: { Normal: 0, Logarithmic: 1 },
  createSeriesMarkers: (_s: unknown, m: { time: string }[]) => {
    h.markers.push(m);
  },
  createChart: (_el: unknown, o: { rightPriceScale?: { mode?: number } }) => {
    h.chartOpts.push(o);
    return {
    addSeries: (_type: unknown, _o: unknown, pane?: number) => {
      if (pane !== undefined) h.panes.push(pane);
      const s = {
        setData: (d: unknown) => h.lineData.push(d),
        applyOptions: (o: { title?: string }) => {
          if (o.title) h.titles.push(o.title);
        },
        priceScale: () => ({ applyOptions: () => undefined }),
        attachPrimitive: (p: object) => h.primitives.push(p),
        detachPrimitive: () => undefined,
        createPriceLine: (o: { price: number }) => h.priceLines.push(o.price),
      };
      h.series.push(s);
      return s;
    },
    panes: () => [{ setStretchFactor: () => undefined }, { setStretchFactor: () => undefined }],
    timeScale: () => ({
      subscribeVisibleLogicalRangeChange: (fn: () => void) => {
        h.rangeCbs.push(fn);
      },
      setVisibleLogicalRange: h.setVisibleLogicalRange,
      getVisibleLogicalRange: () => h.range,
    }),
    subscribeCrosshairMove: (fn: (p: unknown) => void) => {
      h.crosshair = fn;
    },
    applyOptions: () => undefined,
    remove: () => undefined,
    };
  },
}));

/** The boxes primitive for strategy trades (the other one is the trade lines). */
const boxes = () => h.primitives.filter((p): p is TradeBoxesPrimitive => p instanceof TradeBoxesPrimitive);
const lines = () => h.primitives.filter((p): p is TradeLinesPrimitive => p instanceof TradeLinesPrimitive);
/** Opens the Layers popover on the laptop. */
const openLayers = () => fireEvent.click(screen.getByRole("button", { name: /^Layers:/ }));

/** Chart queries are seeded in `seeded` (no network); the cache never goes stale inside a test. */
let seeded: QueryClient;
const wrap = (ui: ReactElement) => <QueryClientProvider client={seeded}>{ui}</QueryClientProvider>;
const render = (ui: ReactElement) => rtlRender(wrap(ui));
const seed = (path: string, value: RelativeLine) => seeded.setQueryData([path], value);
const REL = "/prices/X/relative?vs=";
const START = "&interval=d&start=2025-01-02";

beforeEach(() => {
  seeded = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  h.panes.length = 0;
  h.lineData.length = 0;
  h.titles.length = 0;
  h.range = null;
  h.rangeCbs.length = 0;
  localStorage.clear();
  h.priceLines.length = 0;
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

test("smart-money layer adds zone lines and markers", () => {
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
  localStorage.setItem("nr.smc", "1");
  render(<PriceChart data={data} active={[]} catalogue={[]} smc={smc as never} />);
  // simple (default): both zones sit below the close of 6, so only the nearest support is drawn; no HH or BOS labels
  expect(h.series.length - plain).toBe(2);
  expect(h.markers.length).toBe(0);
  expect(screen.getByTestId("smc-trend").textContent).toContain("rising");
  expect(screen.getByLabelText("Chart key").textContent).toContain("Support");
  h.series.length = 0;
  h.markers.length = 0;
  openLayers();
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
  localStorage.setItem("nr.smc", "1");
  localStorage.setItem("nr.layers.strategy", "1");
  render(<PriceChart data={data} active={[]} catalogue={[]} smc={smc as never} trades={trades} />);
  expect(h.series.length - plain).toBe(0); // no dashed lines any more: the boxes are one primitive
  expect(boxes()).toHaveLength(1);
  expect(boxes()[0].trades.map((t) => t.entry_date)).toEqual(["2026-10-01"]);
  // simple mode: the BOS is hidden, the exit reads "Sell"
  let m = h.markers[h.markers.length - 1];
  expect(m.map((x) => (x as { text?: string }).text)).toEqual(["Buy", "Sell"]);
  openLayers();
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
  localStorage.setItem("nr.layers.strategy", "1");
  render(<PriceChart data={more} active={[]} catalogue={[]} trades={trades} />);
  expect(boxes().map((p) => p.trades.map((t) => t.entry_date))).toEqual([["2026-11-06"]]);
  h.primitives.length = 0;
  openLayers();
  fireEvent.click(screen.getByRole("button", { name: "Detailed" }));
  expect(boxes().map((p) => p.trades.map((t) => t.entry_date))).toEqual([["2025-01-02", "2026-11-06"]]);
  expect(screen.getByLabelText("Chart key").textContent).toContain("green box");
});

test("an open trade gets a buy arrow but no sell, and a fresh signal marks the last candle", () => {
  const trades = [
    { entry_date: "2026-10-01", entry: 3, exit_date: "2026-11-06", exit: 5, reason: "still open", stop: 2, target: 6, pnl_pct: 4.2, days: 1, open: true },
  ];
  localStorage.setItem("nr.layers.strategy", "1");
  render(<PriceChart data={data} active={[]} catalogue={[]} trades={trades} />);
  let m = h.markers[h.markers.length - 1];
  expect(m.map((x) => (x as { text?: string }).text)).toEqual(["Buy"]);
  expect(boxes()[0].trades.map((t) => t.entry_date)).toEqual(["2026-10-01"]);
  let keyText = screen.getByLabelText("Chart key").textContent ?? "";
  expect(keyText).toContain("still in a trade");
  expect(keyText).not.toContain("Sell");
  cleanup();
  render(<PriceChart data={data} active={[]} catalogue={[]} trades={[]} signal={{ date: "2026-11-06", close: 5 }} />);
  m = h.markers[h.markers.length - 1];
  expect(m.map((x) => [x.time, (x as { text?: string }).text])).toEqual([["2026-11-06", "Buy signal"]]);
  keyText = screen.getByLabelText("Chart key").textContent ?? "";
  expect(keyText).toContain("next day's open");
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

/** A buy-zone idea on the chart's bars: entry 5, stop 4, target 7, flagged 1 Oct; one closed past idea 2 Jan to 1 Oct. */
function idea(): Decision {
  return {
    symbol: "X", as_of: "2026-11-06", close: 6, atr14: 1, mode: "idea",
    verdict: { key: "buy_zone", title: "Buy zone", reason: "" },
    strategy: { id: 2, name: "Beta", live: { closed: 0, up_pct: null, avg_excess_pct: null, since: null } },
    plan: { signal_id: 9, flagged: "2026-10-01", entry: 5, stop: 4, target: 7, atr: 1, risk_inr: 1, risk_pct: 1, rr: 2, max_hold_days: 20 },
    also: [], position: null,
    past: {
      summary: { n: 1, closed: 1, beat: 1, avg_excess_pct: 1 },
      rows: [{
        signal_id: 7, strategy_id: 2, strategy_name: "Beta", as_of: "2025-01-02", entry_date: "2025-01-02", exit_date: "2026-10-01",
        status: "closed", exit_reason: "target", days_held: 3, excess_pct: 2,
      }],
    },
  } as unknown as Decision;
}

const strategies = [
  { id: 1, key: "alpha", name: "Alpha", enabled: true },
  { id: 2, key: "beta", name: "Beta", enabled: true },
  { id: 3, key: "gamma", name: "Gamma", enabled: false },
] as unknown as Strategy[];

const pressedNow = (name: string) => screen.getByRole("button", { name }).getAttribute("aria-pressed") === "true";

test("Layers defaults: plan lines, past ideas and corporate actions on, the rest off", () => {
  render(<PriceChart data={data} active={[]} catalogue={[]} />);
  expect(screen.getByRole("button", { name: "Layers: 3 on" })).toBeTruthy();
  openLayers();
  for (const [name, on] of [
    ["Plan lines", true], ["Past ideas", true], ["Strategy trades", false], ["vs Nifty 500", false],
    ["vs sector", false], ["Smart money", false], ["Corporate actions", true],
  ] as const)
    expect(pressedNow(name)).toBe(on);
  expect(pressedNow("Simple")).toBe(true);
  expect(DEFAULT_LAYERS.plan && DEFAULT_LAYERS.past && DEFAULT_LAYERS.corp).toBe(true);
  expect(countOn(DEFAULT_LAYERS, 2)).toBe(4);
});

test("the Layers button counts what is on, and choices are remembered", () => {
  render(<PriceChart data={data} active={[]} catalogue={[]} />);
  openLayers();
  fireEvent.click(screen.getByRole("button", { name: "Smart money" }));
  expect(localStorage.getItem("nr.smc")).toBe("1");
  expect(screen.getByRole("button", { name: "Layers: 4 on" })).toBeTruthy();
  cleanup();
  render(<PriceChart data={data} active={[]} catalogue={[]} />);
  expect(screen.getByRole("button", { name: "Layers: 4 on" })).toBeTruthy();
  openLayers();
  expect(pressedNow("Smart money")).toBe(true);
});

test("Strategy trades picks the leading strategy, else the first one on; switched-off ones wait behind a toggle", () => {
  render(<PriceChart data={data} active={[]} catalogue={[]} strategies={strategies} decision={idea()} />);
  openLayers();
  const picker = () => screen.getByRole("combobox", { name: "Strategy for trades" }) as HTMLSelectElement;
  expect(picker().value).toBe("beta");
  expect(screen.queryByRole("option", { name: "Gamma" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Show switched-off" }));
  expect(screen.getByRole("option", { name: "Gamma" })).toBeTruthy();
  fireEvent.change(picker(), { target: { value: "alpha" } });
  expect(picker().value).toBe("alpha");
  expect(localStorage.getItem("nr.strategy")).toBeNull(); // the pick is not remembered
  cleanup();
  render(<PriceChart data={data} active={[]} catalogue={[]} strategies={strategies} />);
  openLayers();
  expect((screen.getByRole("combobox", { name: "Strategy for trades" }) as HTMLSelectElement).value).toBe("alpha");
});

test("plan lines are price lines, with tags for entry, stop, target and now", () => {
  render(<PriceChart data={data} active={[]} catalogue={[]} decision={idea()} />);
  expect(h.priceLines).toEqual([5, 4, 7]);
  expect(lines().at(-1)?.state.tags.map((t) => t.text)).toEqual(["Entry 5.00", "Stop 4.00", "Target 7.00", "Now 6.00"]);
  expect(lines().at(-1)?.state.lines.map((l) => l.label)).toEqual(["Today's idea · flagged 1 Oct"]);
});

test("selecting a past idea fades today's idea line and draws its in and out lines", () => {
  const d = idea();
  const none: string[] = [];
  const cat: IndicatorDef[] = [];
  const { rerender } = render(<PriceChart data={data} active={none} catalogue={cat} decision={d} />);
  const todays = () => lines().at(-1)?.state.lines.find((l) => l.label.startsWith("Today's idea"));
  expect(todays()?.alpha).toBe(1);
  const built = h.chartOpts.length;
  const prims = h.primitives.length;
  h.setVisibleLogicalRange.mockClear();
  rerender(wrap(<PriceChart data={data} active={none} catalogue={cat} decision={d} selectedIdea={d.past.rows[0] as PastIdea} />));
  expect(todays()?.alpha).toBe(0.4);
  // updated in place: no new chart or primitive, and the selection is scrolled into view
  expect(h.chartOpts.length).toBe(built);
  expect(h.primitives.length).toBe(prims);
  expect(h.setVisibleLogicalRange).toHaveBeenCalledTimes(1);
  const labels = lines().at(-1)?.state.lines.map((l) => l.label) ?? [];
  expect(labels).toEqual(expect.arrayContaining(["Past idea · in 2 Jan", "Past idea · out 1 Oct"]));
  expect(lines().at(-1)?.state.spans).toHaveLength(1);
});

test("past ideas are grey arrows with no result colours: buy under the entry, sell over the exit", () => {
  render(<PriceChart data={data} active={[]} catalogue={[]} decision={idea()} />);
  const m = h.markers[h.markers.length - 1];
  const past = m.filter((x) => (x as { color?: string }).color === "#98a1b3" || (x as { color?: string }).color === "#626b7c");
  expect(past.map((x) => [x.time, (x as { shape?: string }).shape])).toEqual([["2025-01-02", "arrowUp"], ["2026-10-01", "arrowDown"]]);
  expect(lines().at(-1)?.state.joins).toHaveLength(1);
});

test("weekly candles snap a mid-week trade date to its week's bar; daily candles drop it", () => {
  localStorage.setItem("nr.layers.strategy", "1");
  const trades = [{ entry_date: "2026-10-04", entry: 3, exit_date: "2026-11-08", exit: 5, reason: "target", stop: 2, target: 5, pnl_pct: 4, days: 1 }];
  render(<PriceChart data={data} active={[]} catalogue={[]} trades={trades} interval="w" />);
  const m = h.markers[h.markers.length - 1];
  expect(m.map((x) => [x.time, (x as { text?: string }).text])).toEqual([["2026-10-01", "Buy"], ["2026-11-06", "Sell"]]);
  expect(boxes()[0].trades.map((t) => [t.entry_date, t.exit_date])).toEqual([["2026-10-01", "2026-11-06"]]);
  cleanup();
  h.markers.length = 0;
  render(<PriceChart data={data} active={[]} catalogue={[]} trades={trades} />);
  expect(h.markers.length).toBe(0);
});

test("vs Nifty 500 draws a pane under the volume, rebased to 100, with the change at the right", () => {
  localStorage.setItem("nr.layers.nifty", "1");
  h.range = { from: 0, to: 2 };
  seed(REL + "nifty500" + START, {
    vs: "nifty500", label: "vs Nifty 500",
    points: [{ t: "2025-01-02", v: 100 }, { t: "2026-10-01", v: 110 }, { t: "2026-11-06", v: 118 }],
  }); // fmt: skip
  render(<PriceChart data={data} active={[]} catalogue={[]} />);
  expect(h.panes).toContain(1);
  expect(h.lineData).toContainEqual([
    { time: "2025-01-02", value: 100 }, { time: "2026-10-01", value: 110 }, { time: "2026-11-06", value: 118 },
  ]);
  expect(h.titles).toContain("vs Nifty 500 +18%");
});

test("vs sector without enough stocks shows the reason and disables its row once off", () => {
  localStorage.setItem("nr.layers.sector", "1");
  seed(REL + "sector" + START, {
    vs: "sector", label: "vs sector", points: [], reason: "Not enough stocks in this sector",
  }); // fmt: skip
  render(<PriceChart data={data} active={[]} catalogue={[]} />);
  openLayers();
  expect(screen.getByText("Not enough stocks in this sector")).toBeTruthy();
  const row = () => screen.getByRole("button", { name: "vs sector" }) as HTMLButtonElement;
  expect(row().disabled).toBe(false); // on: can still be switched off
  fireEvent.click(row());
  expect(row().disabled).toBe(true);
  expect(pressedNow("vs sector")).toBe(false);
});
