import type { IChartApi, ISeriesApi, ISeriesPrimitive, SeriesType, Time } from "lightweight-charts";
import type { StrategyTrade } from "../../api/types";

export interface BoxColors {
  up: string;
  down: string;
  /** Translucent fills. */
  upFill: string;
  downFill: string;
  text: string;
}

/** Just the part of fancy-canvas' render target the boxes use. */
interface BitmapScope {
  context: CanvasRenderingContext2D;
  horizontalPixelRatio: number;
  verticalPixelRatio: number;
}
interface Target {
  useBitmapCoordinateSpace(fn: (scope: BitmapScope) => void): void;
}

/** One trade as screen rectangles: green entry to target, red entry to stop, from entry date to exit date. */
export interface TradeBox {
  x1: number;
  x2: number;
  entryY: number;
  targetY: number | null;
  stopY: number | null;
  label: string;
  win: boolean;
}

/** The label at the exit: the result of the trade, in percent ("so far" while the trade is still open). */
export function resultLabel(t: StrategyTrade): string {
  const pct = `${t.pnl_pct >= 0 ? "+" : ""}${t.pnl_pct.toFixed(1)}%`;
  return t.open ? `${pct} so far` : pct;
}

/**
 * A lightweight-charts v5 series primitive that draws, per trade, a green box (entry to profit target) and a red box
 * (entry to stop-loss) between the entry and exit dates, with the result written at the exit.
 * `lastTime` stands in for the exit of a trade that is still open.
 */
export class TradeBoxesPrimitive implements ISeriesPrimitive<Time> {
  private chart: IChartApi | null = null;
  private series: ISeriesApi<SeriesType, Time> | null = null;
  private boxes: TradeBox[] = [];
  private requestUpdate: (() => void) | null = null;

  constructor(
    public trades: StrategyTrade[],
    private colors: BoxColors,
    private lastTime: string,
  ) {}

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

  setTrades(trades: StrategyTrade[]): void {
    this.trades = trades;
    this.requestUpdate?.();
  }

  updateAllViews(): void {
    const { chart, series } = this;
    if (!chart || !series) {
      this.boxes = [];
      return;
    }
    const scale = chart.timeScale();
    const boxes: TradeBox[] = [];
    for (const t of this.trades) {
      const x1 = scale.timeToCoordinate(t.entry_date as Time);
      const x2 = scale.timeToCoordinate((t.exit_date || this.lastTime) as Time);
      const entryY = series.priceToCoordinate(t.entry);
      if (x1 === null || x2 === null || entryY === null) continue;
      boxes.push({
        x1,
        x2,
        entryY,
        targetY: t.target === null ? null : series.priceToCoordinate(t.target),
        stopY: t.stop === null ? null : series.priceToCoordinate(t.stop),
        label: resultLabel(t),
        win: t.pnl_pct >= 0,
      });
    }
    this.boxes = boxes;
  }

  paneViews() {
    return [
      {
        zOrder: () => "bottom" as const,
        renderer: () => ({
          draw: (target: Target) => this.draw(target),
        }),
      },
    ];
  }

  private draw(target: Target): void {
    const c = this.colors;
    target.useBitmapCoordinateSpace(({ context: ctx, horizontalPixelRatio: hr, verticalPixelRatio: vr }) => {
      for (const b of this.boxes) {
        const left = Math.round(Math.min(b.x1, b.x2) * hr);
        const width = Math.max(2, Math.round(Math.abs(b.x2 - b.x1) * hr));
        const fill = (y: number | null, color: string) => {
          if (y === null) return;
          const top = Math.round(Math.min(y, b.entryY) * vr);
          const height = Math.max(1, Math.round(Math.abs(y - b.entryY) * vr));
          ctx.fillStyle = color;
          ctx.fillRect(left, top, width, height);
        };
        fill(b.targetY, c.upFill);
        fill(b.stopY, c.downFill);
        ctx.font = `${Math.round(11 * vr)}px Inter Variable, system-ui, sans-serif`;
        ctx.fillStyle = b.win ? c.up : c.down;
        ctx.textAlign = "right";
        ctx.fillText(b.label, left + width, Math.round((b.win ? (b.targetY ?? b.entryY) : (b.stopY ?? b.entryY)) * vr) - 3 * vr);
      }
    });
  }
}
