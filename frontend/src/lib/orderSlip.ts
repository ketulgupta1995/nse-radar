import { formatNum } from "@/components/Num";

/** Minutes since midnight on the Indian market clock, whatever the browser's time zone is. */
export function istMinutes(now: Date = new Date()): number {
  const parts = new Intl.DateTimeFormat("en-GB", {
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
    timeZone: "Asia/Kolkata",
  }).formatToParts(now);
  const get = (t: string) => Number(parts.find((p) => p.type === t)?.value ?? 0);
  return get("hour") * 60 + get("minute");
}

/** Market hours are 09:00 to 15:30 India time (before 09:00 and after 15:30 an order waits as an AMO). */
export function isMarketHours(now: Date = new Date()): boolean {
  const m = istMinutes(now);
  return m >= 9 * 60 && m <= 15 * 60 + 30;
}

export function slipAdvice(now: Date = new Date()): { amo: boolean; headline: string; hint: string } {
  if (isMarketHours(now)) {
    return {
      amo: false,
      headline: "Place as a limit order now",
      hint: "The market is open. A limit order buys only at your price or better, so it can wait until the price comes to you.",
    };
  }
  return {
    amo: true,
    headline: "Place as AMO tonight",
    hint: "An AMO (after-market order) is placed now and goes to the exchange when the market opens tomorrow. A limit order buys only at your price or better.",
  };
}

const price = (v: number) => formatNum(v, "inr", Number.isInteger(v) ? 0 : 2);

export interface SlipLevels {
  symbol: string;
  qty: number;
  limit: number;
  stop: number;
  target: number;
}

/** Plain text for the clipboard, e.g. "AMO · Limit buy RELIANCE · 3 shares at ₹2,850 · stop-loss ₹2,760 · target ₹3,030". */
export function copyText(s: SlipLevels, now: Date = new Date()): string {
  const amo = !isMarketHours(now);
  const shares = `${s.qty} ${s.qty === 1 ? "share" : "shares"}`;
  const parts = [
    `Limit buy ${s.symbol}`,
    `${shares} at ${price(s.limit)}`,
    `stop-loss ${price(s.stop)}`,
    `target ${price(s.target)}`,
  ];
  return (amo ? ["AMO", ...parts] : parts).join(" · ");
}
