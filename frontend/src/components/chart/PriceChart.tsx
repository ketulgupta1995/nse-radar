import {
  CandlestickSeries,
  HistogramSeries,
  LineSeries,
  LineStyle,
  PriceScaleMode,
  createChart,
  createSeriesMarkers,
} from "lightweight-charts";
import type { AutoscaleInfo, IChartApi, SeriesMarker, Time } from "lightweight-charts";
import { useEffect, useRef, useState } from "react";
import type { BuySignal, Decision, IndicatorDef, PastIdea, PriceBar, PriceSeries, RelativeLine, SmcRead, SmcZone, Strategy, StrategyTrade } from "../../api/types";
import { Button } from "@/components/ui/button";
import { chartColors, useThemeVersion, withAlpha } from "@/lib/chartTheme";
import { useApi } from "@/lib/query";
import { useIsPhone } from "@/lib/useIsPhone";
import { chipLabel } from "./IndicatorPicker";
import LayersMenu, { autoStrategy, useLayers, type Detail, type Layers } from "./LayersMenu";
import { TradeBoxesPrimitive } from "./tradeBoxes";
import { TradeLinesPrimitive, snapToBar, type TradeLinesState } from "./tradeLines";

const PALETTE = ["#e6a23c", "#7b61ff", "#16a085", "#d6336c", "#2a9df4", "#8d6e63"];

interface Props {
  data: PriceSeries;
  active: string[];
  catalogue: IndicatorDef[];
  smc?: SmcRead | null;
  trades?: StrategyTrade[];
  /** The strategy's buy signal at the last close, drawn on the last candle. */
  signal?: BuySignal | null;
  /** The side panel's small chart: 6 months, short, no toolbar or key. */
  mini?: boolean;
  /** Toolbar state, owned by the page (which fetches the matching bars). Defaults: 6M, daily, linear. */
  range?: string;
  onRangeChange?: (key: string) => void;
  interval?: Interval;
  onIntervalChange?: (i: Interval) => void;
  log?: boolean;
  onLogChange?: (on: boolean) => void;
  /** Layers state, owned by the page. Without it the chart keeps its own (remembered) choices. */
  layers?: Layers;
  onLayersChange?: <K extends keyof Layers>(k: K, v: Layers[K]) => void;
  /** The stock's decision (plan, holding, past ideas) and the past idea picked on the card. */
  decision?: Decision | null;
  selectedIdea?: PastIdea | null;
  /** Strategies for the Strategy trades picker; `strategyKey` is the one in use ("" for none). */
  strategies?: Strategy[];
  strategyKey?: string;
  onStrategyPick?: (key: string) => void;
  onActiveChange?: (v: string[]) => void;
}

/** Candle interval: daily, weekly or monthly bars (SPEC §23.4). */
export type Interval = "d" | "w" | "m";
export const INTERVALS: [Interval, string][] = [["d", "D"], ["w", "W"], ["m", "M"]];
export type { Detail };

/** Empty space right of the last candle (4% of the bars shown, at least 4), so a label on it ("Buy signal") is not cut off. */
const rightPad = (shown: number) => Math.max(4, Math.round(shown * 0.04));

export const TIMEFRAMES: [string, number | null][] = [
  ["1M", 30], ["3M", 91], ["6M", 182], ["1Y", 365], ["5Y", 1826], ["Max", null],
];

const RANGE_KEY = "nr.chartRange";

function loadRange(): string {
  try {
    const v = localStorage.getItem(RANGE_KEY);
    if (v && TIMEFRAMES.some(([k]) => k === v)) return v;
  } catch {
    /* private mode */
  }
  return "6M";
}

/**
 * The chart's view state for the page: timeframe (remembered), candles (automatic from the timeframe unless the owner
 * picks D/W/M, which is kept for that timeframe until the page is left), and the log toggle (off).
 */
export function useChartView() {
  const [range, setRange] = useState(loadRange);
  const [picks, setPicks] = useState<Record<string, Interval>>({});
  const [log, setLog] = useState(false);
  const pickRange = (key: string) => {
    setRange(key);
    try {
      localStorage.setItem(RANGE_KEY, key);
    } catch {
      /* private mode: the choice just isn't remembered */
    }
  };
  const pickInterval = (i: Interval) => setPicks((p) => ({ ...p, [range]: i }));
  return { range, interval: picks[range] ?? autoInterval(range), log, pickRange, pickInterval, setLog };
}

/** Candles picked by the timeframe when the owner has not chosen one: D up to 1Y, W for 5Y, M for Max. */
export function autoInterval(key: string): Interval {
  return key === "5Y" ? "w" : key === "Max" ? "m" : "d";
}

/** First bar date to show for a timeframe, or null for "all the data". */
export function rangeFrom(bars: { t: string }[], days: number | null): string | null {
  if (days === null || bars.length === 0) return null;
  const last = new Date(`${bars[bars.length - 1].t}T00:00:00Z`);
  last.setUTCDate(last.getUTCDate() - days);
  const cutoff = last.toISOString().slice(0, 10);
  return bars.find((b) => b.t >= cutoff)?.t ?? bars[0].t;
}

interface LegendValue {
  label: string;
  color: string;
  value: number;
}
interface Legend {
  t: string;
  o: number;
  h: number;
  l: number;
  c: number;
  inds: LegendValue[];
}

const fmt = (n: number) => n.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
/** "8 Dec" for a bar date. */
const fmtDay = (t: string) => new Date(`${t}T00:00:00`).toLocaleDateString("en-GB", { day: "numeric", month: "short" });

function markerFor(subject: string): { text: string } {
  return { text: /bonus/i.test(subject) ? "B" : "S" };
}

/** One line of the plain-language key under the chart. */
interface KeyItem {
  mark: string;
  color: string;
  text: string;
}

const TREND_WORDS: Record<SmcRead["trend"], string> = { up: "rising", down: "falling", range: "sideways" };

/**
 * Which zones to draw. Simple: only the nearest one below the price (support) and the nearest one above it (resistance).
 * Detailed: every open zone, coloured by its own direction.
 */
export function pickZones(zones: SmcZone[], close: number, detail: Detail): { zone: SmcZone; role: "support" | "resistance" }[] {
  const role = (z: SmcZone) => ((z.top + z.bottom) / 2 <= close ? "support" : "resistance") as "support" | "resistance";
  if (detail === "detailed") return zones.map((zone) => ({ zone, role: role(zone) }));
  const mid = (z: SmcZone) => (z.top + z.bottom) / 2;
  const below = zones.filter((z) => role(z) === "support").sort((a, b) => mid(b) - mid(a))[0];
  const above = zones.filter((z) => role(z) === "resistance").sort((a, b) => mid(a) - mid(b))[0];
  return [
    ...(below ? [{ zone: below, role: "support" as const }] : []),
    ...(above ? [{ zone: above, role: "resistance" as const }] : []),
  ];
}

/** The plan to draw: the idea's entry, stop and target, or the position's buy, stop and target when holding. */
export function planView(d: Decision | null | undefined): { entry: number | null; stop: number | null; target: number | null; from: string; holding: boolean } | null {
  if (!d) return null;
  if (d.mode === "holding" && d.position)
    return { entry: d.position.entry_price, stop: d.position.stop, target: d.position.target, from: d.position.entry_date, holding: true };
  if (d.mode === "idea" && d.plan)
    return { entry: d.plan.entry, stop: d.plan.stop, target: d.plan.target, from: d.plan.flagged, holding: false };
  return null;
}

const noop = () => undefined;

/** Comparison lines sit in pane 1, under the volume (SPEC §23.6). */
const COMPARE_PANE = 1;
interface Compare {
  label: string;
  color: string;
  points: { t: string; v: number }[];
}

/**
 * Draws the comparison lines in their own pane. Each is rebased to 100 at the first bar on screen, and
 * its right-hand label shows the change since then. Redraws when the visible range moves.
 */
function drawComparisons(chart: IChartApi, lines: Compare[], bars: PriceBar[]): void {
  const series = lines.map((l) => ({
    ...l,
    s: chart.addSeries(LineSeries, { color: l.color, lineWidth: 2, priceLineVisible: false, lastValueVisible: true, title: l.label }, COMPARE_PANE),
  })); // fmt: skip
  chart.panes()[COMPARE_PANE].setStretchFactor(0.35);
  const redraw = () => {
    const range = chart.timeScale().getVisibleLogicalRange();
    if (!range || bars.length === 0) return;
    const first = bars[Math.min(bars.length - 1, Math.max(0, Math.ceil(range.from)))].t;
    for (const { s, label, points } of series) {
      const base = points.find((p) => p.t >= first) ?? points[0];
      if (!base || points.length === 0) continue;
      s.setData(points.map((p) => ({ time: p.t as Time, value: Math.round((p.v / base.v) * 1e6) / 1e4 })));
      const change = (points[points.length - 1].v / base.v - 1) * 100;
      s.applyOptions({ title: `${label} ${change >= 0 ? "+" : ""}${change.toFixed(0)}%` });
    }
  };
  chart.timeScale().subscribeVisibleLogicalRangeChange(redraw);
  redraw();
}

export default function PriceChart({
  data, active, catalogue, smc, trades, signal, mini,
  range = "6M", onRangeChange = noop, interval = "d", onIntervalChange = noop,
  log = false, onLogChange = noop,
  layers: layersProp, onLayersChange, decision = null, selectedIdea = null,
  strategies = [], strategyKey: keyProp, onStrategyPick, onActiveChange = noop,
}: Props) {
  const mainRef = useRef<HTMLDivElement>(null);
  const subRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const rangeRef = useRef(range);
  rangeRef.current = range;
  // the trade lines primitive and its state without the picked past idea; a pick only updates the primitive
  const linesRef = useRef<{ prim: TradeLinesPrimitive; base: TradeLinesState } | null>(null);
  const selectedRef = useRef(selectedIdea);
  selectedRef.current = selectedIdea;
  const [legend, setLegend] = useState<Legend | null>(null);
  const [keyItems, setKeyItems] = useState<KeyItem[]>([]);
  const theme = useThemeVersion();
  const phone = useIsPhone();
  const own = useLayers(data.symbol);
  const L = layersProp ?? own.layers;
  const setL = onLayersChange ?? own.set;
  const strategyPick = keyProp ?? own.strategyPick ?? autoStrategy(strategies, decision);
  const pickStrategy = onStrategyPick ?? own.pickStrategy;
  // the overlays only draw while their layer is on
  const smcOn = L.smc ? smc : null;
  const tradesOn = L.strategy ? trades : undefined;
  // comparison lines (SPEC §23.6, N065): fetched only while their row is on, from the first bar shown
  const barStart = data.bars[0]?.t ?? null;
  // a reason stays known after the row is switched off, so the row stays disabled
  const relPath = (vs: "nifty500" | "sector") =>
    barStart ? `/prices/${data.symbol}/relative?vs=${vs}&interval=${interval}&start=${barStart}` : null;
  const relNifty = useApi<RelativeLine>(relPath("nifty500"), { enabled: L.nifty });
  const relSector = useApi<RelativeLine>(relPath("sector"), { enabled: L.sector });
  const sectorReason = relSector.data?.reason ?? null;

  const applyRange = (chart: IChartApi, key: string) => {
    const days = TIMEFRAMES.find(([k]) => k === key)?.[1] ?? null;
    const from = rangeFrom(data.bars, days);
    const first = from === null ? 0 : Math.max(0, data.bars.findIndex((b) => b.t === from));
    const last = data.bars.length - 1;
    chart.timeScale().setVisibleLogicalRange({ from: first, to: last + rightPad(last - first + 1) });
  };

  /** Draws the picked past idea (in/out lines, shaded held days, today's line at 40%) and scrolls it into view, in place. */
  const showSelection = (idea: PastIdea | null) => {
    const chart = chartRef.current;
    const tl = linesRef.current;
    if (!chart || !tl) return;
    const c = chartColors();
    const barTimes = data.bars.map((b) => b.t);
    const snap = (t: string) => snapToBar(t, barTimes, interval);
    const lastT = barTimes[barTimes.length - 1];
    const inT = idea?.entry_date ? snap(idea.entry_date) : null;
    const outT = inT && idea?.exit_date && idea.status === "closed" ? snap(idea.exit_date) : null;
    const lines = tl.base.lines.map((l) => (l.id === "today" ? { ...l, alpha: inT ? 0.4 : 1 } : l));
    const spans = [...tl.base.spans];
    if (inT) {
      lines.push({ t: inT, label: `Past idea · in ${fmtDay(inT)}`, color: c.accent });
      spans.push({ from: inT, to: outT ?? lastT, color: withAlpha(c.accent, 0.12) });
      if (outT) lines.push({ t: outT, label: `Past idea · out ${fmtDay(outT)}`, color: c.accent });
    }
    tl.prim.setState({ ...tl.base, lines, spans });
    if (!inT) return;
    // scrolled into view when it is not already
    const i1 = barTimes.indexOf(inT);
    const i2 = barTimes.indexOf(outT ?? lastT);
    const shown = chart.timeScale().getVisibleLogicalRange?.();
    if (i1 >= 0 && i2 >= 0 && (!shown || i1 < shown.from || i2 > shown.to))
      chart.timeScale().setVisibleLogicalRange({ from: Math.max(0, i1 - 5), to: i2 + 5 });
  };

  useEffect(() => {
    const main = mainRef.current;
    const sub = subRef.current;
    if (!main || !sub) return;
    const c = chartColors();
    const opts = {
      layout: { background: { color: c.background }, textColor: c.text, fontFamily: "Inter Variable, system-ui, sans-serif" },
      grid: { vertLines: { color: c.grid }, horzLines: { color: c.grid } },
      crosshair: { vertLine: { color: c.crosshair }, horzLine: { color: c.crosshair } },
      // same axis width on both panes so their plot areas (and dates) line up
      rightPriceScale: { borderColor: c.grid, minimumWidth: 100, mode: log ? PriceScaleMode.Logarithmic : PriceScaleMode.Normal },
      timeScale: { borderColor: c.grid },
    };
    const pos = c.up;
    const neg = c.down;
    const detail = L.detail;
    const simple = detail === "simple";

    // phone: height is max(220px, 60% of the width); lightweight-charts' own touch pan/zoom stays on
    const mainH = () => (mini ? 220 : phone ? Math.max(220, Math.round(main.clientWidth * 0.6)) : 520);
    const subH = phone ? 100 : 140;
    const chart: IChartApi = createChart(main, { ...opts, height: mainH(), width: main.clientWidth });

    // the plan (when on) joins the visible price range, so its lines are never cut off
    const plan = L.plan ? planView(decision) : null;
    const planPrices = [plan?.entry, plan?.stop, plan?.target].filter((p): p is number => typeof p === "number");
    const candles = chart.addSeries(CandlestickSeries, {
      upColor: c.candleUp, downColor: c.candleDown, borderVisible: false, wickUpColor: pos, wickDownColor: neg,
      lastValueVisible: false, // the "Now" tag from the trade lines primitive replaces it
      autoscaleInfoProvider: (base: () => AutoscaleInfo | null) => {
        const info = base();
        if (!info?.priceRange || planPrices.length === 0) return info;
        return {
          ...info,
          priceRange: {
            minValue: Math.min(info.priceRange.minValue, ...planPrices),
            maxValue: Math.max(info.priceRange.maxValue, ...planPrices),
          },
        };
      },
    });
    candles.setData(data.bars.map((b) => ({ time: b.t as Time, open: b.o, high: b.h, low: b.l, close: b.c })));
    const vol = chart.addSeries(HistogramSeries, { priceScaleId: "vol", priceFormat: { type: "volume" } });
    vol.priceScale().applyOptions({ scaleMargins: { top: 0.8, bottom: 0 } });
    vol.setData(
      data.bars.map((b) => ({ time: b.t as Time, value: b.v, color: b.c >= b.o ? `${pos}66` : `${neg}66` })),
    );

    const hasSub = active.some((spec) => {
      const def = catalogue.find((c) => c.name === spec.split(":")[0]);
      return def?.pane === "separate" && (data.indicators[spec]?.length ?? 0) > 0;
    });
    sub.style.display = hasSub ? "block" : "none"; // before createChart, so it gets the real width
    const subChart: IChartApi = createChart(sub, { ...opts, height: subH, width: sub.clientWidth });
    // blank points on every bar date keep both panes' bar positions identical
    subChart
      .addSeries(LineSeries, { lastValueVisible: false, priceLineVisible: false })
      .setData(data.bars.map((b) => ({ time: b.t as Time })));
    const lines: { series: ReturnType<typeof chart.addSeries>; label: string; color: string }[] = [];
    active.forEach((spec, i) => {
      const def = catalogue.find((c) => c.name === spec.split(":")[0]);
      const points = data.indicators[spec];
      if (!def || !points || points.length === 0 || def.pane === "none") return;
      const color = PALETTE[i % PALETTE.length];
      const line = (def.pane === "price" ? chart : subChart).addSeries(LineSeries, {
        color, lineWidth: 2, priceLineVisible: false, title: chipLabel(spec, catalogue),
      });
      line.setData(points.map((p) => ({ time: p.t as Time, value: p.v })));
      lines.push({ series: line, label: chipLabel(spec, catalogue), color });
    });

    // legend: OHLC and indicator values for the hovered bar (the last bar when not hovering)
    const lastLegend = (): Legend | null => {
      const b = data.bars[data.bars.length - 1];
      if (!b) return null;
      const inds = active.flatMap((spec, i) => {
        const pts = data.indicators[spec];
        const v = pts?.[pts.length - 1]?.v;
        return v === undefined ? [] : [{ label: chipLabel(spec, catalogue), color: PALETTE[i % PALETTE.length], value: v }];
      });
      return { t: b.t, o: b.o, h: b.h, l: b.l, c: b.c, inds };
    };
    setLegend(lastLegend());
    chart.subscribeCrosshairMove((param) => {
      const bar = param.seriesData.get(candles) as { open: number; high: number; low: number; close: number } | undefined;
      if (!param.time || !bar) {
        setLegend(lastLegend());
        return;
      }
      const inds = lines.flatMap((ln) => {
        const d = param.seriesData.get(ln.series) as { value?: number } | undefined;
        return d?.value === undefined ? [] : [{ label: ln.label, color: ln.color, value: d.value }];
      });
      setLegend({ t: String(param.time), o: bar.open, h: bar.high, l: bar.low, c: bar.close, inds });
    });

    // Weekly and monthly candles: a date that is not a bar date belongs to the bar of its period (the last bar on or before it).
    const barTimes = data.bars.map((b) => b.t);
    const snap = (t: string) => snapToBar(t, barTimes, interval);
    const barAt = new Map(data.bars.map((b) => [b.t, b]));
    const lastBar = data.bars[data.bars.length - 1];
    const markers: SeriesMarker<Time>[] = [];
    const key: KeyItem[] = [];

    if (L.corp) {
      const seen = new Set<string>();
      for (const a of data.actions) {
        if (seen.has(a.ex_date)) continue;
        seen.add(a.ex_date);
        const t = data.bars.find((b) => b.t >= a.ex_date)?.t;
        if (t !== undefined)
          markers.push({ time: t as Time, position: "aboveBar", shape: "arrowDown", color: c.accent, text: markerFor(a.subject).text });
      }
    }

    // Trade lines: plan, today's idea, past ideas, the picked past idea.
    const tl: TradeLinesState = { lines: [], spans: [], bands: [], joins: [], tags: [] };
    if (plan) {
      const entryT = plan.from ? snap(plan.from) : null;
      if (plan.entry !== null) candles.createPriceLine({ price: plan.entry, color: c.accent, lineWidth: 2, lineStyle: LineStyle.Solid, axisLabelVisible: false, title: "" });
      if (plan.stop !== null) candles.createPriceLine({ price: plan.stop, color: neg, lineWidth: 1, lineStyle: LineStyle.Dashed, axisLabelVisible: false, title: "" });
      if (plan.target !== null) candles.createPriceLine({ price: plan.target, color: pos, lineWidth: 1, lineStyle: LineStyle.Dashed, axisLabelVisible: false, title: "" });
      if (plan.entry !== null) tl.tags.push({ price: plan.entry, text: `${plan.holding ? "Your buy" : "Entry"} ${fmt(plan.entry)}`, color: c.accent });
      if (plan.stop !== null) tl.tags.push({ price: plan.stop, text: `${plan.holding ? "Your stop" : "Stop"} ${fmt(plan.stop)}`, color: neg });
      if (plan.target !== null) tl.tags.push({ price: plan.target, text: `Target ${fmt(plan.target)}`, color: pos });
      if (plan.entry !== null && plan.stop !== null && entryT)
        tl.bands.push({ from: entryT, p1: plan.entry, p2: plan.stop, color: withAlpha(neg, 0.1) });
      if (plan.entry !== null && plan.target !== null && entryT)
        tl.bands.push({ from: entryT, p1: plan.entry, p2: plan.target, color: withAlpha(pos, 0.07) });
      if (entryT) {
        const text = plan.holding ? `Bought ${fmtDay(entryT)}` : `Today's idea · flagged ${fmtDay(entryT)}`;
        tl.lines.push({ id: "today", t: entryT, label: text, color: c.info });
        markers.push({ time: entryT as Time, position: "belowBar", shape: "arrowUp", color: c.info, text: "" });
        key.push({ mark: "▲ Idea", color: c.info, text: plan.holding ? "the day you bought" : "the day the idea was flagged" });
      }
    }
    tl.tags.push({ price: lastBar.c, text: `Now ${fmt(lastBar.c)}`, color: c.muted });

    if (L.past && decision) {
      let any = false;
      for (const row of decision.past.rows) {
        const e = row.entry_date ? snap(row.entry_date) : null;
        if (!e) continue;
        any = true;
        markers.push({ time: e as Time, position: "belowBar", shape: "arrowUp", color: c.muted, text: "" });
        const x = row.status === "closed" && row.exit_date ? snap(row.exit_date) : null;
        if (x) {
          markers.push({ time: x as Time, position: "aboveBar", shape: "arrowDown", color: c.muted, text: "" });
          const eb = barAt.get(e);
          const xb = barAt.get(x);
          if (eb && xb) tl.joins.push({ fromT: e, fromP: eb.l, toT: x, toP: xb.h, color: withAlpha(c.muted, 0.8) });
        }
      }
      if (any) key.push({ mark: "▲▼ Past", color: c.muted, text: "earlier ideas: a grey ▲ where bought, a grey ▼ where sold; no result colours on the chart" });
    }

    // trades and signals on weekly or monthly candles snap to their period's bar
    if (tradesOn?.length) {
      // entry arrow up, exit arrow down (green for a profit, red for a loss)
      const shown = tradesOn.flatMap((tr) => {
        const entry = snap(tr.entry_date);
        const exit = snap(tr.exit_date);
        return entry && exit ? [{ ...tr, entry_date: entry, exit_date: exit }] : [];
      });
      for (const tr of shown) {
        markers.push({
          time: tr.entry_date as Time, position: "belowBar", shape: "arrowUp", color: c.accent, text: "Buy",
        });
        if (tr.open) continue; // still in the trade: no sell yet, the box runs to today
        markers.push({
          time: tr.exit_date as Time, position: "aboveBar", shape: "arrowDown", color: tr.pnl_pct >= 0 ? c.up : c.down,
          text: "Sell",
        });
      }
      // a green box (entry to target) and a red box (entry to stop) per trade; simple mode draws the latest trade only
      const boxed = simple ? shown.slice(-1) : shown;
      if (boxed.length)
        candles.attachPrimitive(
          new TradeBoxesPrimitive(
            boxed, { up: c.up, down: c.down, upFill: withAlpha(c.up, 0.18), downFill: withAlpha(c.down, 0.18), text: c.text }, lastBar.t,
          ),
        );
      const withLines = boxed.some((tr) => tr.stop !== null || tr.target !== null);
      if (shown.length) {
        key.push({ mark: "▲ Buy", color: c.accent, text: "the strategy would have bought here" });
        if (shown.some((tr) => !tr.open))
          key.push({ mark: "▼ Sell", color: c.up, text: "it would have sold here; the % is the result (green = profit, red = loss)" });
      }
      const open = shown.find((tr) => tr.open);
      if (open)
        key.push({
          mark: "● Open", color: c.accent,
          text: `the strategy is still in a trade bought on ${open.entry_date} at ${fmt(open.entry)}; no sell yet, the % is the result so far`,
        });
      if (withLines)
        key.push({
          mark: "▮ Boxes", color: c.up,
          text: `${simple ? "on the latest trade" : "on each trade"}: the green box runs from the buy price up to the profit target, the red box down to the stop-loss (sell to cap the loss); the % at the right edge is the result`,
        });
    }
    if (signal) {
      const s = snap(signal.date);
      if (s) {
        markers.push({ time: s as Time, position: "belowBar", shape: "arrowUp", color: c.accent, text: "Buy signal" });
        key.push({
          mark: "▲ Buy signal", color: c.accent,
          text: `the strategy's buy rule fired at the close of ${signal.date}; it would buy at the next day's open`,
        });
      }
    }
    if (smcOn) {
      const smcT = (t: string) => snap(t);
      if (!simple) {
        for (const s of smcOn.swings) {
          const t = s.label ? smcT(s.t) : null;
          if (t)
            markers.push({
              time: t as Time, position: s.kind === "high" ? "aboveBar" : "belowBar", shape: "circle", size: 0.5,
              color: c.muted, text: s.label ?? "",
            });
        }
        for (const w of smcOn.sweeps) {
          const t = smcT(w.t);
          if (t)
            markers.push({
              time: t as Time, position: w.side === "high" ? "aboveBar" : "belowBar", shape: "circle", size: 0.5,
              color: c.accent, text: "sweep",
            });
        }
      }
      // simple mode keeps only the trend changes (CHoCH), in words
      const events = smcOn.events.flatMap((e) => {
        const t = smcT(e.t);
        return t && (!simple || e.kind === "CHoCH") ? [{ ...e, t }] : [];
      });
      for (const e of events)
        markers.push({
          time: e.t as Time, position: e.dir === "up" ? "belowBar" : "aboveBar",
          shape: e.dir === "up" ? "arrowUp" : "arrowDown", color: e.dir === "up" ? c.success : c.danger,
          text: simple ? (e.dir === "up" ? "Trend turning up" : "Trend turning down") : e.kind,
        });
      if (events.length)
        key.push(
          simple
            ? { mark: "▲▼ Trend turning", color: c.success, text: "price broke out against the old trend, an early sign the trend may be changing" }
            : { mark: "BOS / CHoCH", color: c.success, text: "trend continues (BOS) or may be turning (CHoCH); green = up, red = down" },
        );
      if (!simple && smcOn.swings.some((s) => s.label && smcT(s.t)))
        key.push({ mark: "HH HL LH LL", color: c.muted, text: "each swing is a Higher or Lower High or Low than the one before" });
      if (!simple && smcOn.sweeps.some((w) => smcT(w.t)))
        key.push({ mark: "● sweep", color: c.accent, text: "price poked past a recent high or low, then snapped back" });

      // zones: a top and a bottom line from where the zone began to the last bar
      const open = [...smcOn.order_blocks, ...smcOn.fvgs].filter((z) => {
        const first = data.bars.find((b) => b.t >= z.t_start);
        return first !== undefined;
      });
      const roles = new Set<string>();
      for (const { zone: z, role } of pickZones(open, lastBar.c, detail)) {
        const base = simple ? (role === "support" ? c.success : c.danger) : z.dir === "bull" ? c.success : c.danger;
        const color = withAlpha(base, simple ? 0.8 : 0.55);
        const span = data.bars.filter((b) => b.t >= z.t_start).map((b) => b.t);
        roles.add(role);
        [z.top, z.bottom].forEach((v, i) => {
          const line = chart.addSeries(LineSeries, {
            color, lineWidth: simple ? 2 : 1, priceLineVisible: false, crosshairMarkerVisible: false,
            // simple mode names the zone on the price axis
            lastValueVisible: simple && i === 0,
            title: simple && i === 0 ? (role === "support" ? "Support" : "Resistance") : "",
          });
          line.setData(span.map((t) => ({ time: t as Time, value: v })));
        });
      }
      if (simple) {
        if (roles.has("support"))
          key.push({ mark: "═ Support", color: c.success, text: "nearest price band below today where buyers stepped in before; price often bounces here" });
        if (roles.has("resistance"))
          key.push({ mark: "═ Resistance", color: c.danger, text: "nearest price band above today where sellers stepped in before; price often stalls here" });
      } else if (roles.size)
        key.push({ mark: "═ Zones", color: c.success, text: "open order blocks and fair-value gaps: green = buyers' zone, red = sellers' zone" });
    }
    const prim = new TradeLinesPrimitive(tl);
    candles.attachPrimitive(prim);
    linesRef.current = { prim, base: tl };
    setKeyItems(key);
    // lightweight-charts takes one markers set per series, in time order
    markers.sort((a, b) => String(a.time).localeCompare(String(b.time)));
    if (markers.length) createSeriesMarkers(candles, markers);

    // keep the two time axes in step, whichever pane is scrolled or zoomed
    let syncing = false;
    const follow = (from: IChartApi, to: IChartApi) =>
      from.timeScale().subscribeVisibleLogicalRangeChange((r) => {
        if (!r || syncing || !hasSub) return;
        syncing = true;
        to.timeScale().setVisibleLogicalRange(r);
        syncing = false;
      });
    follow(chart, subChart);
    follow(subChart, chart);
    const compare: Compare[] = [
      { on: L.nifty, line: relNifty.data, label: "vs Nifty 500", color: PALETTE[4] },
      { on: L.sector, line: relSector.data, label: relSector.data?.label ?? "vs sector", color: PALETTE[0] },
    ]
      .filter((x) => x.on && x.line && x.line.points.length > 0 && !x.line.reason)
      .map((x) => ({ label: x.label, color: x.color, points: x.line?.points ?? [] }));
    if (compare.length) drawComparisons(chart, compare, data.bars);
    chartRef.current = chart;
    applyRange(chart, rangeRef.current);
    showSelection(selectedRef.current);

    const ro = new ResizeObserver(() => {
      chart.applyOptions({ width: main.clientWidth, height: mainH() }); // also fires on rotation
      subChart.applyOptions({ width: sub.clientWidth });
    });
    ro.observe(main);
    ro.observe(sub);
    return () => {
      ro.disconnect();
      candles.detachPrimitive(prim);
      linesRef.current = null;
      chartRef.current = null;
      chart.remove();
      subChart.remove();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data, active, catalogue, theme, phone, smcOn, tradesOn, signal, L, decision, interval, mini, log, relNifty.data, relSector.data]);

  // picking a past idea on the card updates the drawing in place; the chart is not rebuilt
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => showSelection(selectedIdea), [selectedIdea]);

  const pickRange = (key: string) => {
    onRangeChange(key);
    if (chartRef.current) applyRange(chartRef.current, key);
  };

  const candleControls = (
    <>
      <div className="flex gap-1" role="group" aria-label="Candles">
        {INTERVALS.map(([k, label]) => (
          <Button key={k} variant={k === interval ? "default" : "outline"} size="sm" aria-pressed={k === interval} onClick={() => onIntervalChange(k)}>
            {label}
          </Button>
        ))}
      </div>
      <Button
        variant={log ? "default" : "outline"} size="sm" aria-pressed={log}
        title="Log scale: equal percentage moves look the same height"
        onClick={() => onLogChange(!log)}
      >
        Log
      </Button>
    </>
  );

  const smcTrend = smcOn ? smcOn.trend : null;
  const actions = data.actions.filter((a, i, all) => all.findIndex((x) => x.ex_date === a.ex_date) === i);
  return (
    <div className="price-chart">
      <div className="mb-2 flex flex-wrap items-center gap-x-4 gap-y-2" hidden={mini}>
        <div className="flex flex-wrap gap-1" role="group" aria-label="Timeframe">
          {TIMEFRAMES.map(([k]) => (
            <Button key={k} variant={k === range ? "default" : "outline"} size="sm" aria-pressed={k === range} onClick={() => pickRange(k)}>
              {k}
            </Button>
          ))}
        </div>
        {!phone && <div className="flex flex-wrap items-center gap-1">{candleControls}</div>}
        <LayersMenu
          layers={L}
          onChange={setL}
          catalogue={catalogue}
          active={active}
          onActiveChange={onActiveChange}
          strategies={strategies}
          strategyKey={strategyPick}
          sectorReason={sectorReason}
          onStrategyPick={pickStrategy}
          candles={phone ? candleControls : null}
        />
        {smcTrend && (
          <span className="text-sm" data-testid="smc-trend">
            Smart-money trend: <span className={smcTrend === "up" ? "pos font-semibold" : smcTrend === "down" ? "neg font-semibold" : "font-semibold"}>{TREND_WORDS[smcTrend]}</span>
          </span>
        )}
        {legend && (
          <div className="font-mono text-xs" aria-label="Chart legend" data-testid="legend">
            <span className="text-muted-foreground">{legend.t}</span>{" "}
            O {fmt(legend.o)} H {fmt(legend.h)} L {fmt(legend.l)} C {fmt(legend.c)}
            {legend.inds.map((i) => (
              <span key={i.label} style={{ color: i.color }}> {i.label} {fmt(i.value)}</span>
            ))}
          </div>
        )}
      </div>
      <div ref={mainRef} data-testid="chart-main" style={mini ? { height: 220 } : phone ? { height: "max(220px, 60vw)" } : undefined} />
      <div ref={subRef} style={{ display: "none" }} />
      {!mini && keyItems.length > 0 && (
        <ul className="mt-2 grid gap-1 text-sm" aria-label="Chart key">
          {keyItems.map((k) => (
            <li key={k.mark} className="flex gap-2">
              <span className="shrink-0 font-mono font-semibold" style={{ color: k.color }}>{k.mark}</span>
              <span className="text-muted-foreground">{k.text}</span>
            </li>
          ))}
        </ul>
      )}
      {!mini && L.corp && actions.length > 0 && (
        <p className="muted">
          Markers: {actions.map((a) => `${markerFor(a.subject).text} = ${a.subject} (${a.ex_date})`).join(" · ")}
        </p>
      )}
    </div>
  );
}
