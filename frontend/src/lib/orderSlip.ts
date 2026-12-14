import { formatNum } from "@/components/Num";

/** Weekday (0 = Sunday) and minutes since midnight on the Indian market clock, whatever the browser's time zone is. */
function istClock(now: Date): { day: number; minutes: number } {
  const parts = new Intl.DateTimeFormat("en-GB", {
    weekday: "short",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
    timeZone: "Asia/Kolkata",
  }).formatToParts(now);
  const get = (t: string) => parts.find((p) => p.type === t)?.value ?? "";
  const day = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"].indexOf(get("weekday"));
  return { day, minutes: Number(get("hour")) * 60 + Number(get("minute")) };
}

export function istMinutes(now: Date = new Date()): number {
  return istClock(now).minutes;
}

/** Market hours are 09:00 to 15:30 India time on weekdays; outside them (and at weekends) an order waits as an AMO.
 * Exchange holidays are not known here, so the hint mentions them. */
export function isMarketHours(now: Date = new Date()): boolean {
  const { day, minutes } = istClock(now);
  return day >= 1 && day <= 5 && minutes >= 9 * 60 && minutes < 15 * 60 + 30;
}

export function slipAdvice(now: Date = new Date()): { amo: boolean; headline: string; hint: string } {
  if (isMarketHours(now)) {
    return {
      amo: false,
      headline: "Place as a limit order now",
      hint: "The market is open. A limit order buys only at your price or better, so it can wait until the price comes to you. On a market holiday the market is shut: place it as an AMO instead.",
    };
  }
  const { day, minutes } = istClock(now);
  const tonight = day >= 1 && day <= 5 && minutes >= 15 * 60 + 30;
  return {
    amo: true,
    headline: tonight ? "Place as AMO tonight" : "Place as AMO now",
    hint: "An AMO (after-market order) is placed while the market is shut and goes to the exchange when it next opens. A limit order buys only at your price or better.",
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
