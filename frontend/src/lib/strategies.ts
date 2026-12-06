import type { ExitDefInfo, ExitSpec, Strategy, StrategyStyle } from "../api/types";

export const STYLE_LABEL: Record<StrategyStyle, string> = {
  quality: "Quality",
  trend: "Trend",
  breakout: "Breakout",
  pullback: "Pullback",
  dip: "Dip",
  pattern: "Pattern",
  custom: "Custom",
};
export const STYLE_ORDER: StrategyStyle[] = ["quality", "trend", "breakout", "pullback", "dip", "pattern", "custom"];

export const STYLE_HELP: Record<StrategyStyle, string> = {
  quality: "Strong companies in an uptrend, held for a long stretch.",
  trend: "Stocks already rising, ridden while the trend lasts.",
  breakout: "Stocks pushing to new highs, bought as they break out.",
  pullback: "Rising stocks that dipped a little, bought on the dip.",
  dip: "Sharp short-term falls, bought for a quick bounce.",
  pattern: "Chart patterns such as tight bases.",
  custom: "Anything that doesn't fit the other styles.",
};

export type SortKey = "live" | "backtest" | "name";

/** Live win rate, or null when no signal has finished yet. */
export const liveRate = (s: Strategy): number | null => s.record?.live?.win_rate ?? null;
/** How far the 4-year test beat the index (else the 12-month one), percent points. */
export const backtestExcess = (s: Strategy): number | null =>
  s.record?.bt4y?.excess ?? s.record?.bt12?.excess ?? null;

/** Sorted copy: the chosen number high to low with empty values last, then by name. */
export function sortStrategies(list: Strategy[], key: SortKey): Strategy[] {
  const value = key === "live" ? liveRate : key === "backtest" ? backtestExcess : null;
  return [...list].sort((a, b) => {
    if (value) {
      const x = value(a);
      const y = value(b);
      if (x === null && y !== null) return 1;
      if (y === null && x !== null) return -1;
      if (x !== null && y !== null && x !== y) return y - x;
    }
    return a.name.localeCompare(b.name);
  });
}

/** "Stop-loss (ATR): 2 ATRs below entry" for each exit, using the labels the API gives. */
export function exitWords(exits: ExitSpec[], defs: ExitDefInfo[]): string[] {
  return exits.map((e) => {
    const def = defs.find((d) => d.type === e.type);
    if (!def) return e.type;
    const parts = def.params.map((p) => {
      const v = e.params?.[p.name];
      if (v === undefined) return null;
      return typeof v === "number" ? `${v} ${p.label}` : p.label;
    });
    const given = parts.filter((p): p is string => p !== null);
    return given.length ? `${def.label}: ${given.join(", ")}` : def.label;
  });
}
