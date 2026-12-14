import type { ReactNode } from "react";
import type { ReportCardData } from "@/api/types";
import Explain from "@/components/Explain";
import Num, { formatNum } from "@/components/Num";
import { cn } from "@/lib/utils";

/** Closed live ideas needed before the live line stops saying "too early" (matches the backend's 30). */
export const ENOUGH_CLOSED = 30;

const DAY = /^(\d{4})-(\d{2})-(\d{2})$/;
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** "9 Nov" from "2026-11-09". */
export function shortDay(day: string): string {
  const m = DAY.exec(day);
  return m ? `${Number(m[3])} ${MONTHS[Number(m[2]) - 1]}` : day;
}

/** "2022–2026", or just "2026" when both ends are in one year. */
export function yearSpan(from: string, to: string): string {
  const a = from.slice(0, 4);
  const b = to.slice(0, 4);
  return a === b ? a : `${a}–${b}`;
}

type Test = NonNullable<ReportCardData["test"]>;

const WORST_FALL =
  "The biggest drop from a high point to the next low in the test. A worst fall of 18% means ₹1 lakh would have shrunk to about ₹82,000 at its lowest before recovering. It tells you how much pain to expect.";
const VS_NIFTY =
  "How many percentage points the idea's return beat (plus) or trailed (minus) the Nifty 500 index over the same days, on average across the closed ideas. +3 points means 3 percent more than just holding the index.";
const WENT_UP = "Closed ideas that were sold above the price they were bought at, after costs.";
const TUNING =
  "These years were also used while the strategy's settings were chosen, so the result looks better than it would on days it had never seen. Treat it as a hint, not proof.";

const growth = (t: Test) =>
  t.market_end_inr == null
    ? `₹1 lakh → ${formatNum(t.end_inr, "lakh")}`
    : `₹1 lakh → ${formatNum(t.end_inr, "lakh")}; the market → ${formatNum(t.market_end_inr, "lakh")}`;

const testLabel = (t: Test) =>
  t.kind === "final"
    ? `Tested ${yearSpan(t.from, t.to)} on stocks it was not tuned on`
    : `Backtest ${yearSpan(t.from, t.to)} (not kept apart from tuning)`;

const fall = (t: Test) => (t.max_drawdown == null ? "" : ` Worst fall ${Math.abs(Math.round(t.max_drawdown))}%.`);

type Live = ReportCardData["live"];

function liveCounts(l: Live): string {
  const ideas = `${l.closed} ${l.closed === 1 ? "idea" : "ideas"} closed`;
  return `${ideas}, ${l.up} went up`;
}

const excessText = (l: Live) =>
  l.avg_excess_pct == null ? "" : `, ${l.avg_excess_pct > 0 ? "+" : ""}${formatNum(l.avg_excess_pct, "plain", 1)} points vs Nifty`;

const early = `Too early to judge: needs ${ENOUGH_CLOSED}.`;

/** The whole card as two plain sentences, for tooltips and tests. */
export function cardText(card: ReportCardData): string {
  const { test: t, live: l } = card;
  const first = t ? `${testLabel(t)}: ${growth(t)}.${fall(t)}` : "Not tested yet.";
  let second: string;
  if (!l.since) second = "Not live yet: no idea has been logged.";
  else if (l.closed === 0) second = `Live since ${shortDay(l.since)}: no idea has closed yet.`;
  else second = `Live since ${shortDay(l.since)}: ${liveCounts(l)}${excessText(l)}.${l.enough ? "" : ` ${early}`}`;
  return `${first} ${second}`;
}

function TestLine({ t }: { t: Test | null }) {
  if (!t) {
    return (
      <p className="m-0 text-muted-foreground" data-testid="card-test">
        Not tested yet
        <Explain text="No backtest of this strategy has finished yet. Backtests run every Saturday." />
      </p>
    );
  }
  return (
    <p className="m-0 break-words" data-testid="card-test">
      {testLabel(t)}
      {t.kind === "weekly" && <Explain text={TUNING} />}: <Num value={t.start_inr} kind="lakh" /> → <Num value={t.end_inr} kind="lakh" />
      {t.market_end_inr != null && (
        <>
          ; the market → <Num value={t.market_end_inr} kind="lakh" />
        </>
      )}
      .
      {t.max_drawdown != null && (
        <>
          {" "}
          Worst fall <Num value={Math.abs(Math.round(t.max_drawdown))} digits={0} />%.
          <Explain text={WORST_FALL} />
        </>
      )}
    </p>
  );
}

function LiveLine({ l }: { l: Live }) {
  if (!l.since) {
    return (
      <p className="m-0 text-muted-foreground" data-testid="card-live">
        Not live yet: no idea has been logged.
      </p>
    );
  }
  if (l.closed === 0) {
    return (
      <p className="m-0 text-muted-foreground" data-testid="card-live">
        Live since {shortDay(l.since)}: no idea has closed yet.
      </p>
    );
  }
  const x = l.avg_excess_pct;
  return (
    <p className={cn("m-0 break-words", !l.enough && "text-muted-foreground")} data-testid="card-live">
      Live since {shortDay(l.since)}: <Num value={l.closed} /> {l.closed === 1 ? "idea" : "ideas"} closed,{" "}
      <Num value={l.up} /> went up
      <Explain text={WENT_UP} />
      {x != null && (
        <>
          , {x > 0 ? "+" : ""}
          <Num value={x} digits={1} colored /> points vs Nifty
          <Explain text={VS_NIFTY} />
        </>
      )}
      .{l.enough ? "" : <> {early}</>}
    </p>
  );
}

function shortLive(l: Live): string {
  if (!l.since) return "not live yet";
  if (l.closed === 0) return `live since ${shortDay(l.since)}, none closed`;
  return `live: ${l.up} of ${l.closed} went up${l.enough ? "" : ", too early"}`;
}

/**
 * SPEC §22.4 report card: one line for the backtest, one for the live ideas. `compact` is one short line
 * with the full card behind its ⓘ (Home plan cards, Ideas rows). Nothing shows for a summary built before
 * the card existed (`card` undefined); the next evening build fills it in.
 */
export default function ReportCard({
  card,
  compact,
  className,
}: {
  card: ReportCardData | null | undefined;
  compact?: boolean;
  className?: string;
}) {
  if (!card) return null;
  if (compact) {
    const t = card.test;
    const test: ReactNode = t ? (
      <>
        {t.kind === "final" ? "tested" : "backtest"} <Num value={t.start_inr} kind="lakh" /> → <Num value={t.end_inr} kind="lakh" />
      </>
    ) : (
      "not tested yet"
    );
    const muted = !t || !card.live.enough;
    return (
      <p className={cn("m-0 break-words text-xs", muted && "text-muted-foreground", className)} data-testid="report-card-compact" onClick={(e) => e.stopPropagation()}>
        {test} · {shortLive(card.live)}
        <Explain text={cardText(card)} />
      </p>
    );
  }
  return (
    <div className={cn("flex flex-col gap-1 text-sm", className)} data-testid="report-card" aria-label="Report card" onClick={(e) => e.stopPropagation()}>
      <TestLine t={card.test} />
      <LiveLine l={card.live} />
    </div>
  );
}
