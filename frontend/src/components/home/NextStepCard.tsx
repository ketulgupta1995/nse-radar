import { useState } from "react";
import { Link } from "react-router-dom";
import type { DashboardSince, NextStep, Regime } from "../../api/types";
import Explain from "../Explain";
import Num, { formatNum } from "../Num";
import ReportCard from "@/components/strategies/ReportCard";
import { StockLink } from "@/components/stock/peek";
import IdeaBuyActions from "@/components/trades/PaperBuy";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { slipAdvice } from "@/lib/orderSlip";

// ---- "since your last visit", folded into the next step card ---------------------------------------

export function sinceCount(s: DashboardSince | null): number {
  if (!s) return 0;
  return (
    s.alerts.length +
    s.new_in_screens.reduce((n, x) => n + x.symbols.length, 0) +
    s.positions.length +
    s.announcements.length
  );
}

/** "2 things changed since your last visit": a link that opens the list under the card's buttons. */
export function SinceLink({ since }: { since: DashboardSince | null }) {
  const [open, setOpen] = useState(false);
  const n = sinceCount(since);
  if (!since || n === 0) return null;
  const moves = since.positions.filter((p) => p.change_pct_since_visit !== 0);
  return (
    <div className="mt-3 border-t border-border pt-2 text-sm" data-testid="since-link">
      <button
        type="button"
        aria-expanded={open}
        className="min-h-11 cursor-pointer border-0 bg-transparent p-0 text-left text-accent underline md:min-h-0"
        style={{ font: "inherit" }}
        onClick={() => setOpen((o) => !o)}
      >
        {n} {n === 1 ? "thing" : "things"} changed since your last visit
      </button>
      <span className="text-muted-foreground"> ({since.last_visit_at.slice(0, 16).replace("T", " ")})</span>
      <Explain text="New alerts, new stocks flagged by your strategies, how your open trades moved and announcements, since the last time you left this page." />
      {open && (
        <ul className="mb-0 mt-2 break-words">
          {since.alerts.map((a) => <li key={`a${a.id}`}>{a.message}</li>)}
          {since.new_in_screens.map((s) => (
            <li key={s.screen}>
              New in {s.screen}: {s.symbols.map((sym) => <StockLink key={sym} symbol={sym}>{sym} </StockLink>)}
            </li>
          ))}
          {moves.map((p, i) => (
            <li key={`${p.symbol}-${i}`}>
              <StockLink symbol={p.symbol}>{p.symbol}</StockLink>
              {p.paper && <span className="text-muted-foreground"> (paper)</span>}{" "}
              <Num value={p.change_pct_since_visit} kind="pct" colored />
            </li>
          ))}
          {since.announcements.map((a) => (
            <li key={`n${a.id}`}>
              <StockLink symbol={a.symbol}>{a.symbol}</StockLink>: {a.headline}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

// ---- the card --------------------------------------------------------------------------------------

const LABEL: Record<NextStep["kind"], string> = {
  exit: "Do this first",
  place_order: "Your next step",
  hold: "Your next step",
  wait: "Your next step",
};

const inr = (v: number) => formatNum(v, "inr", Number.isInteger(v) ? 0 : 2);

function OrderLine({ order }: { order: NonNullable<NextStep["order"]> }) {
  const d = (v: number) => (Number.isInteger(v) ? 0 : 2);
  return (
    <p className="m-0 mt-1 break-words text-base" data-testid="order-line">
      <Num value={order.qty} /> {order.qty === 1 ? "share" : "shares"} at <Num value={order.limit} kind="inr" digits={d(order.limit)} />
      <Explain text="The most you will pay for each share. A limit order buys only at this price or lower." />
      {" · stop "}
      <Num value={order.stop} kind="inr" digits={d(order.stop)} />
      <Explain text="Sell if the price falls to this level, so a bad trade stays small." />
      {" · "}
      <Num value={order.money_needed} kind="inr" digits={d(order.money_needed)} /> needed
      <Explain text={`What the shares cost in total. One trade never costs more than 20% of your capital${order.capped ? ", so the number of shares was reduced to fit" : ""}.`} />
      {", at most "}
      <Num value={order.money_at_risk} kind="inr" digits={d(order.money_at_risk)} /> at risk
      <Explain text={`What you lose if the price falls to the stop (${inr(order.stop)}) and you sell there. A price can gap past a stop, so the real loss can be a little more.`} />
      .
    </p>
  );
}

export function NextStepCard({ step, since, loading, stage = 1 }: { step: NextStep | undefined; since: DashboardSince | null; loading: boolean; stage?: number }) {
  if (loading || !step) return <Skeleton className="mb-4 h-32" data-testid="next-step-loading" />;
  const advice = step.kind === "place_order" ? slipAdvice() : null;
  return (
    <Card className="mb-4 border-accent" data-testid="next-step" data-kind={step.kind}>
      <p className="m-0 text-xs uppercase tracking-wide text-muted-foreground">
        {LABEL[step.kind]}
        <Explain text="The one thing worth doing today, picked in this order: sell something that hit its stop or reached its target; place the order for tonight's best idea; otherwise nothing, or wait for tonight's ideas." />
      </p>
      <h2 className="m-0 mt-1 font-display text-2xl">{step.title}</h2>
      {step.order ? <OrderLine order={step.order} /> : <p className="m-0 mt-1 break-words">{step.body}</p>}
      {step.practice && (
        <p className="m-0 mt-1 break-words text-sm text-muted-foreground" data-testid="practice-note">
          Practice first: paper-buy it, no real money. Real buying opens at stage 2 of your trust ladder (below).
        </p>
      )}
      {step.paper_closed && (
        <p className="m-0 mt-1 break-words text-sm text-muted-foreground" data-testid="paper-closed">{step.paper_closed}</p>
      )}
      {step.kind === "place_order" && <ReportCard card={step.card} className="mt-2" />}
      {step.order && step.note && (
        <p className="m-0 mt-1 break-words text-sm text-warning" data-testid="order-note">{step.note}</p>
      )}
      {advice && (
        <p className="m-0 mt-1 text-sm text-muted-foreground" data-testid="order-when">
          {advice.headline}.<Explain text={advice.hint} />
        </p>
      )}
      {step.kind === "place_order" && step.order && step.symbol ? (
        <IdeaBuyActions
          symbol={step.symbol}
          plan={{ entry: step.order.limit, stop: step.order.stop, target: step.order.target }}
          strategyId={step.order.strategy_id}
          stage={stage}
        />
      ) : (
        step.action && (
          <div className="mt-2">
            <Button asChild className="min-h-11 md:min-h-8">
              <Link to={step.action.to}>{step.action.label}</Link>
            </Button>
          </div>
        )
      )}
      <SinceLink since={since} />
    </Card>
  );
}

// ---- one market sentence ---------------------------------------------------------------------------

/** "Market is choppy: pullback, dip and quality ideas suit it best." from the regime. */
export function marketSentence(regime: Regime | null | undefined): string {
  if (!regime || !regime.label) return "The market read is not ready yet: it is worked out each evening.";
  const fear = regime.high_fear ? " Fear is high, so expect big swings." : "";
  const suits = regime.suits.length ? ` ${regime.suits.join(", ")} ideas suit it best.` : "";
  return `Market is ${regime.label}:${suits}${fear}`;
}

export function MarketSentence({ regime }: { regime: Regime | null | undefined }) {
  const n = (v: number | null, kind: "pct" | "plain", digits: number) => formatNum(v, kind, digits);
  const text = regime
    ? `Nifty vs its 200-day average: ${n(regime.nifty_vs_200dma_pct, "pct", 1)} (above the average usually means a long-term uptrend). ` +
      `Trendiness: ${n(regime.trendiness, "plain", 2)} (0 to 1; 0.3 or more counts as trending, near 0 is choppy). ` +
      `India VIX: ${n(regime.vix, "plain", 1)} (the fear gauge; under 20 is calm). ` +
      `Stocks above their 200-day average: ${n(regime.breadth_pct, "pct", 0)} of the Nifty 500 (a high share means a broad rise).`
    : "Worked out each evening from the Nifty 50, its trendiness, India VIX and how many stocks are above their 200-day average.";
  return (
    <p className="mb-0 mt-4 text-sm text-muted-foreground" data-testid="market-sentence">
      {marketSentence(regime)}
      <Explain text={text} />{" "}
      <Link to="/markets">Markets</Link>
    </p>
  );
}
