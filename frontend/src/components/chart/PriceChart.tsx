import {
  CandlestickSeries,
  HistogramSeries,
  LineSeries,
  PriceScaleMode,
  createChart,
  createSeriesMarkers,
} from "lightweight-charts";
import type { IChartApi, SeriesMarker, Time } from "lightweight-charts";
import { useEffect, useRef, useState } from "react";
import type { BuySignal, IndicatorDef, PriceSeries, SmcRead, SmcZone, StrategyTrade } from "../../api/types";
import { Button } from "@/components/ui/button";
import { chartColors, useThemeVersion, withAlpha } from "@/lib/chartTheme";
import { useIsPhone } from "@/lib/useIsPhone";
import { chipLabel } from "./IndicatorPicker";
import { TradeBoxesPrimitive } from "./tradeBoxes";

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
}

/** Candle interval: daily, weekly or monthly bars (SPEC §23.4). */
export type Interval = "d" | "w" | "m";
export const INTERVALS: [Interval, string][] = [["d", "D"], ["w", "W"], ["m", "M"]];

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

function markerFor(subject: string): { text: string } {
  return { text: /bonus/i.test(subject) ? "B" : "S" };
}

export type Detail = "simple" | "detailed";
const DETAIL_KEY = "nr.chartDetail";

function loadDetail(): Detail {
  try {
    return localStorage.getItem(DETAIL_KEY) === "detailed" ? "detailed" : "simple";
  } catch {
    return "simple";
  }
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

export default function PriceChart({
  data, active, catalogue, smc, trades, signal, mini,
  range = "6M", onRangeChange = () => undefined, interval = "d", onIntervalChange = () => undefined,
  log = false, onLogChange = () => undefined,
}: Props) {
  const mainRef = useRef<HTMLDivElement>(null);
  const subRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const rangeRef = useRef(range);
  rangeRef.current = range;
  const [legend, setLegend] = useState<Legend | null>(null);
  const [detail, setDetail] = useState<Detail>(loadDetail);
  const [keyItems, setKeyItems] = useState<KeyItem[]>([]);
  const theme = useThemeVersion();
  const phone = useIsPhone();

  const applyRange = (chart: IChartApi, key: string) => {
    const days = TIMEFRAMES.find(([k]) => k === key)?.[1] ?? null;
    const from = rangeFrom(data.bars, days);
    const first = from === null ? 0 : Math.max(0, data.bars.findIndex((b) => b.t === from));
    const last = data.bars.length - 1;
    chart.timeScale().setVisibleLogicalRange({ from: first, to: last + rightPad(last - first + 1) });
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
      rightPriceScale: { borderColor: c.grid, minimumWidth: 80, mode: log ? PriceScaleMode.Logarithmic : PriceScaleMode.Normal },
      timeScale: { borderColor: c.grid },
    };
    const pos = c.up;
    const neg = c.down;

    // phone: height is max(220px, 60% of the width); lightweight-charts' own touch pan/zoom stays on
    const mainH = () => (mini ? 220 : phone ? Math.max(220, Math.round(main.clientWidth * 0.6)) : 520);
    const subH = phone ? 100 : 140;
    const chart: IChartApi = createChart(main, { ...opts, height: mainH(), width: main.clientWidth });
    const candles = chart.addSeries(CandlestickSeries, {
      upColor: c.candleUp, downColor: c.candleDown, borderVisible: false, wickUpColor: pos, wickDownColor: neg,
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

    const seen = new Set<string>();
    const markers: SeriesMarker<Time>[] = data.actions
      .filter((a) => (seen.has(a.ex_date) ? false : (seen.add(a.ex_date), true)))
      .filter((a) => data.bars.some((b) => b.t >= a.ex_date))
      .map((a) => ({
        time: (data.bars.find((b) => b.t >= a.ex_date) ?? data.bars[0]).t as Time,
        position: "aboveBar" as const,
        shape: "arrowDown" as const,
        color: c.accent,
        text: markerFor(a.subject).text,
      }));
    const key: KeyItem[] = [];
    const simple = detail === "simple";
    const barDates = new Set(data.bars.map((b) => b.t));
    const at = (t: string) => barDates.has(t);
    const lastBar = data.bars[data.bars.length - 1];
    if (trades?.length) {
      // entry arrow up, exit arrow down (green for a profit, red for a loss)
      const shown = trades.filter((tr) => at(tr.entry_date) && at(tr.exit_date));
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
    if (signal && at(signal.date)) {
      markers.push({ time: signal.date as Time, position: "belowBar", shape: "arrowUp", color: c.accent, text: "Buy signal" });
      key.push({
        mark: "▲ Buy signal", color: c.accent,
        text: `the strategy's buy rule fired at the close of ${signal.date}; it would buy at the next day's open`,
      });
    }
    if (smc) {
      if (!simple) {
        for (const s of smc.swings)
          if (s.label && at(s.t))
            markers.push({
              time: s.t as Time, position: s.kind === "high" ? "aboveBar" : "belowBar", shape: "circle", size: 0.5,
              color: c.muted, text: s.label,
            });
        for (const w of smc.sweeps)
          if (at(w.t))
            markers.push({
              time: w.t as Time, position: w.side === "high" ? "aboveBar" : "belowBar", shape: "circle", size: 0.5,
              color: c.accent, text: "sweep",
            });
      }
      // simple mode keeps only the trend changes (CHoCH), in words
      const events = smc.events.filter((e) => at(e.t) && (!simple || e.kind === "CHoCH"));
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
      if (!simple && smc.swings.some((s) => s.label && at(s.t)))
        key.push({ mark: "HH HL LH LL", color: c.muted, text: "each swing is a Higher or Lower High or Low than the one before" });
      if (!simple && smc.sweeps.some((w) => at(w.t)))
        key.push({ mark: "● sweep", color: c.accent, text: "price poked past a recent high or low, then snapped back" });

      // zones: a top and a bottom line from where the zone began to the last bar
      const open = [...smc.order_blocks, ...smc.fvgs].filter((z) => {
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
    chartRef.current = chart;
    applyRange(chart, rangeRef.current);

    const ro = new ResizeObserver(() => {
      chart.applyOptions({ width: main.clientWidth, height: mainH() }); // also fires on rotation
      subChart.applyOptions({ width: sub.clientWidth });
    });
    ro.observe(main);
    ro.observe(sub);
    return () => {
      ro.disconnect();
      chartRef.current = null;
      chart.remove();
      subChart.remove();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data, active, catalogue, theme, phone, smc, trades, signal, detail, mini, log]);

  const pickRange = (key: string) => {
    onRangeChange(key);
    if (chartRef.current) applyRange(chartRef.current, key);
  };

  const pickDetail = (d: Detail) => {
    setDetail(d);
    try {
      localStorage.setItem(DETAIL_KEY, d);
    } catch {
      /* private mode: the choice just isn't remembered */
    }
  };

  const layered = Boolean(smc) || Boolean(trades?.length) || Boolean(signal);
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
        {layered && (
          <div className="flex gap-1" role="group" aria-label="Chart detail">
            {(["simple", "detailed"] as const).map((d) => (
              <Button key={d} variant={d === detail ? "default" : "outline"} size="sm" aria-pressed={d === detail} onClick={() => pickDetail(d)}>
                {d === "simple" ? "Simple" : "Detailed"}
              </Button>
            ))}
          </div>
        )}
        {smc && (
          <span className="text-sm" data-testid="smc-trend">
            Smart-money trend: <span className={smc.trend === "up" ? "pos font-semibold" : smc.trend === "down" ? "neg font-semibold" : "font-semibold"}>{TREND_WORDS[smc.trend]}</span>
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
      {!mini && actions.length > 0 && (
        <p className="muted">
          Markers: {actions.map((a) => `${markerFor(a.subject).text} = ${a.subject} (${a.ex_date})`).join(" · ")}
        </p>
      )}
    </div>
  );
}
