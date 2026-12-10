import type { IChartApi, ISeriesApi, ISeriesPrimitive, SeriesType, Time } from "lightweight-charts";

/** Height of one row of vertical-line tags in the band above the candles. */
export const TAG_ROW = 18;
const TAG_GAP = 4;

/** Rough tag width in px (font-size 11), used for layout without measuring text. */
export function estimateTagWidth(label: string): number {
  return Math.round(label.length * 6.2) + 10;
}

/**
 * Row for each tag, greedy left to right: a tag that would overlap the tag before it in a row moves to the next row.
 * Returns the row of each input tag, in input order.
 */
export function layoutTags(tags: { x: number; width: number }[]): number[] {
  const order = tags.map((_, i) => i).sort((a, b) => tags[a].x - tags[b].x || a - b);
  const ends: number[] = []; // right edge of the last tag in each row
  const rows = new Array<number>(tags.length).fill(0);
  for (const i of order) {
    const t = tags[i];
    let r = ends.findIndex((e) => t.x >= e + TAG_GAP);
    if (r === -1) {
      r = ends.length;
      ends.push(0);
    }
    ends[r] = t.x + t.width;
    rows[i] = r;
  }
  return rows;
}

/**
 * Pushes prices apart so each neighbour is at least `minGap` px from the next, keeping their order.
 * Each pair that is too close is moved equally in opposite directions, so the total movement stays small.
 * Returns the tags sorted top to bottom, with the true y kept for a connector.
 */
export function pushApart(prices: { y: number; id: string }[], minGap = 20): { id: string; y: number; trueY: number }[] {
  const items = prices
    .map((p) => ({ id: p.id, trueY: p.y, y: p.y }))
    .sort((a, b) => a.trueY - b.trueY || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
  for (let pass = 0; pass < 500; pass++) {
    let moved = false;
    for (let i = 1; i < items.length; i++) {
      const gap = items[i].y - items[i - 1].y;
      if (gap < minGap - 1e-6) {
        const d = (minGap - gap) / 2;
        items[i - 1].y -= d;
        items[i].y += d;
        moved = true;
      }
    }
    if (!moved) break;
  }
  return items.map(({ id, y, trueY }) => ({ id, y, trueY }));
}

/**
 * The bar date a date belongs to on weekly or monthly candles: the largest bar date on or before it.
 * Daily candles only show dates that are bars. Returns null when no bar fits.
 */
export function snapToBar(date: string, times: string[], interval: string): string | null {
  if (interval === "d") return times.includes(date) ? date : null;
  let best: string | null = null;
  for (const t of times) {
    if (t <= date) best = t;
    else break;
  }
  return best;
}

export interface TLLine {
  /** Optional name, so a line can be found again (e.g. "today" to fade it). */
  id?: string;
  /** A bar date (already snapped). */
  t: string;
  label: string;
  color: string;
  /** 0 to 1; a faded line is still there but quieter. */
  alpha?: number;
}
export interface TLSpan {
  from: string;
  to: string;
  color: string;
}
export interface TLBand {
  from: string;
  p1: number;
  p2: number;
  color: string;
}
export interface TLJoin {
  fromT: string;
  fromP: number;
  toT: string;
  toP: number;
  color: string;
}
export interface TLTag {
  price: number;
  text: string;
  color: string;
}
export interface TradeLinesState {
  lines: TLLine[];
  spans: TLSpan[];
  bands: TLBand[];
  joins: TLJoin[];
  tags: TLTag[];
}

/** Just the part of fancy-canvas' render target the primitive uses. */
interface BitmapScope {
  context: CanvasRenderingContext2D;
  horizontalPixelRatio: number;
  verticalPixelRatio: number;
  bitmapSize: { width: number; height: number };
}
interface Target {
  useBitmapCoordinateSpace(fn: (scope: BitmapScope) => void): void;
}

interface Geo {
  lines: { x: number; label: string; color: string; alpha: number; row: number }[];
  spans: { x1: number; x2: number; color: string }[];
  bands: { x: number; y1: number; y2: number; color: string }[];
  joins: { x1: number; y1: number; x2: number; y2: number; color: string }[];
  tags: { y: number; trueY: number; text: string; color: string }[];
  bandH: number;
}

const emptyGeo = (): Geo => ({ lines: [], spans: [], bands: [], joins: [], tags: [], bandH: 0 });

/**
 * The trade lines of a chart, drawn on the candle series: vertical dashed lines with tags in a band above the candles,
 * shaded spans (held days), tinted bands (plan), dotted joins (past ideas), and price tags on the right axis pushed
 * apart with a thin connector to their true price.
 */
export class TradeLinesPrimitive implements ISeriesPrimitive<Time> {
  private chart: IChartApi | null = null;
  private series: ISeriesApi<SeriesType, Time> | null = null;
  private requestUpdate: (() => void) | null = null;
  private geo: Geo = emptyGeo();
  /** The candle scale's top margin last set for the tag band (default 0.2), so it is only changed when needed. */
  private topMargin = 0.2;

  constructor(public state: TradeLinesState) {}

  attached(p: { chart: IChartApi; series: ISeriesApi<SeriesType, Time>; requestUpdate: () => void }): void {
    this.chart = p.chart;
    this.series = p.series;
    this.requestUpdate = p.requestUpdate;
    this.updateAllViews();
  }

  detached(): void {
    this.chart = null;
    this.series = null;
    this.requestUpdate = null;
  }

  setState(state: TradeLinesState): void {
    this.state = state;
    this.updateAllViews();
    this.requestUpdate?.();
  }

  updateAllViews(): void {
    const { chart, series } = this;
    if (!chart || !series) {
      this.geo = emptyGeo();
      return;
    }
    const scale = chart.timeScale();
    const x = (t: string) => scale.timeToCoordinate(t as Time);
    const y = (p: number) => series.priceToCoordinate(p);
    const s = this.state;

    const placed: { x: number; label: string; color: string; alpha: number }[] = [];
    for (const l of s.lines) {
      const px = x(l.t);
      if (px !== null) placed.push({ x: px, label: l.label, color: l.color, alpha: l.alpha ?? 1 });
    }
    const rows = layoutTags(placed.map((p) => ({ x: p.x, width: estimateTagWidth(p.label) })));
    const lines = placed.map((p, i) => ({ ...p, row: rows[i] }));

    const spans: Geo["spans"] = [];
    for (const sp of s.spans) {
      const a = x(sp.from);
      const b = x(sp.to);
      if (a !== null && b !== null) spans.push({ x1: Math.min(a, b), x2: Math.max(a, b), color: sp.color });
    }
    const bands: Geo["bands"] = [];
    for (const b of s.bands) {
      const px = x(b.from);
      const y1 = y(b.p1);
      const y2 = y(b.p2);
      if (px !== null && y1 !== null && y2 !== null) bands.push({ x: px, y1, y2, color: b.color });
    }
    const joins: Geo["joins"] = [];
    for (const j of s.joins) {
      const x1 = x(j.fromT);
      const x2 = x(j.toT);
      const y1 = y(j.fromP);
      const y2 = y(j.toP);
      if (x1 !== null && x2 !== null && y1 !== null && y2 !== null) joins.push({ x1, y1, x2, y2, color: j.color });
    }
    const priced: { id: string; y: number; text: string; color: string }[] = [];
    s.tags.forEach((t, i) => {
      const py = y(t.price);
      if (py !== null) priced.push({ id: String(i), y: py, text: t.text, color: t.color });
    });
    const pushed = pushApart(priced.map((p) => ({ id: p.id, y: p.y })));
    const tags = pushed.map((p) => {
      const src = priced[Number(p.id)];
      return { y: p.y, trueY: p.trueY, text: src.text, color: src.color };
    });

    const bandH = rows.length ? (Math.max(...rows) + 1) * TAG_ROW + TAG_GAP : 0;
    this.geo = { lines, spans, bands, joins, tags, bandH };
    this.fitBand(bandH);
  }

  /** The band grows with its rows: the candles' top margin makes room for every row (at least the default 20%, at most half the pane). */
  private fitBand(bandH: number): void {
    const { chart, series } = this;
    const paneH = chart?.paneSize?.().height ?? 0;
    if (!series || paneH <= 0) return;
    const top = Math.min(0.5, Math.max(0.2, (bandH + 8) / paneH));
    if (Math.abs(top - this.topMargin) < 0.01) return;
    this.topMargin = top;
    // outside the render pass: changing the scale from inside updateAllViews would re-enter it
    queueMicrotask(() => this.series?.priceScale().applyOptions({ scaleMargins: { top, bottom: 0.1 } }));
  }

  paneViews() {
    return [
      { zOrder: () => "bottom" as const, renderer: () => ({ draw: (target: Target) => this.drawBack(target) }) },
      { zOrder: () => "top" as const, renderer: () => ({ draw: (target: Target) => this.drawFront(target) }) },
    ];
  }

  priceAxisViews() {
    return this.geo.tags.map((t) => ({
      coordinate: () => t.y,
      text: () => t.text,
      textColor: () => "#ffffff",
      backColor: () => t.color,
    }));
  }

  /** Shaded spans and plan bands, under the candles. */
  private drawBack(target: Target): void {
    target.useBitmapCoordinateSpace(({ context: ctx, horizontalPixelRatio: hr, verticalPixelRatio: vr, bitmapSize }) => {
      ctx.save();
      ctx.setTransform(hr, 0, 0, vr, 0, 0);
      const w = bitmapSize.width / hr;
      const h = bitmapSize.height / vr;
      for (const sp of this.geo.spans) {
        ctx.fillStyle = sp.color;
        ctx.fillRect(sp.x1, 0, Math.max(1, sp.x2 - sp.x1), h);
      }
      for (const b of this.geo.bands) {
        ctx.fillStyle = b.color;
        ctx.fillRect(b.x, Math.min(b.y1, b.y2), Math.max(1, w - b.x), Math.max(1, Math.abs(b.y2 - b.y1)));
      }
      ctx.restore();
    });
  }

  /** Joins, vertical lines with their tags, and the connectors of moved price tags. */
  private drawFront(target: Target): void {
    target.useBitmapCoordinateSpace(({ context: ctx, horizontalPixelRatio: hr, verticalPixelRatio: vr, bitmapSize }) => {
      ctx.save();
      ctx.setTransform(hr, 0, 0, vr, 0, 0);
      const w = bitmapSize.width / hr;
      const h = bitmapSize.height / vr;
      ctx.lineWidth = 1;
      ctx.setLineDash([1, 3]);
      for (const j of this.geo.joins) {
        ctx.strokeStyle = j.color;
        ctx.beginPath();
        ctx.moveTo(j.x1, j.y1);
        ctx.lineTo(j.x2, j.y2);
        ctx.stroke();
      }
      ctx.setLineDash([4, 3]);
      ctx.font = "11px Inter Variable, system-ui, sans-serif";
      ctx.textAlign = "left";
      ctx.textBaseline = "top";
      for (const l of this.geo.lines) {
        const top = TAG_GAP + l.row * TAG_ROW;
        ctx.globalAlpha = l.alpha;
        ctx.strokeStyle = l.color;
        ctx.beginPath();
        ctx.moveTo(l.x, top);
        ctx.lineTo(l.x, h);
        ctx.stroke();
        ctx.fillStyle = l.color;
        ctx.fillRect(l.x, top, estimateTagWidth(l.label), TAG_ROW - 2);
        ctx.fillStyle = "#ffffff";
        ctx.fillText(l.label, l.x + 5, top + 2);
        ctx.globalAlpha = 1;
      }
      ctx.setLineDash([]);
      for (const t of this.geo.tags) {
        if (Math.abs(t.y - t.trueY) <= 1) continue;
        ctx.strokeStyle = t.color;
        ctx.beginPath();
        ctx.moveTo(w - 40, t.trueY);
        ctx.lineTo(w - 2, t.y);
        ctx.stroke();
      }
      ctx.restore();
    });
  }
}
