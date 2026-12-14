import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "@/api/client";
import type { Decision, DecisionVerdictKey, PastIdea, StrategyLive } from "@/api/types";
import Explain from "@/components/Explain";
import Num from "@/components/Num";
import WatchlistToggle from "@/components/WatchlistToggle";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { PlanBar } from "@/components/ui/plan-bar";
import { Skeleton } from "@/components/ui/skeleton";
import { toast } from "@/components/ui/toaster";
import { invalidate, useApi } from "@/lib/query";
import { useIsPhone } from "@/lib/useIsPhone";
import { cn } from "@/lib/utils";
import { DISCLAIMER } from "./SummaryStrip";

interface Props {
  /** The stock's symbol (plain, not encoded). */
  sym: string;
  /** Whether the stock is on My trades' watchlist (the Watch button shows this). */
  inWatchlist: boolean;
  /** The selected past idea (lifted to the page; the chart reads it in N064). */
  selectedIdeaId: number | null;
  onSelectIdea: (id: number | null) => void;
  /** Holding mode's "Close position" button opens the exit checklist on the page. */
  onClosePosition: () => void;
  /** The strategy picked under "Also flagged by" (null = the default), lifted so the chart plans from the same decision. */
  strategyId?: number | null;
  onStrategyChange?: (id: number | null) => void;
}

/** The decision query's path; the page and the card use the same one, so they share one request (TanStack Query key). */
export function decisionPath(sym: string, strategyId: number | null = null): string {
  return `/symbols/${encodeURIComponent(sym)}/decision${strategyId != null ? `?strategy=${strategyId}` : ""}`;
}

/** Verdict title colours (SPEC §23.3). */
const VERDICT_TONE: Record<DecisionVerdictKey, string> = {
  buy_zone: "text-pos",
  wait: "text-warning",
  extended: "text-orange",
  broken: "text-neg",
  too_old: "text-muted-foreground",
  none: "text-muted-foreground",
  hold: "text-pos",
  exit_signal: "text-warning",
  stop_hit: "text-neg",
  target_hit: "text-pos",
  price_check: "text-warning",
};

const DAY_FMT: Intl.DateTimeFormatOptions = { day: "numeric", month: "short" };

/** "9 Nov" from a stored YYYY-MM-DD. */
function dayLabel(iso: string | null | undefined): string {
  if (!iso) return "";
  return new Date(`${iso}T00:00:00`).toLocaleDateString("en-GB", DAY_FMT);
}

/** "+2.1 pts" or "-0.4 pts"; null when there is no figure yet. */
function pts(v: number | null | undefined): string {
  if (v == null) return "—";
  return `${v > 0 ? "+" : ""}${v.toFixed(1)} pts`;
}

function toneOf(v: number | null | undefined): string {
  if (v == null || v === 0) return "";
  return v > 0 ? "text-pos" : "text-neg";
}

const EXIT_LABEL: Record<string, string> = {
  stop: "Stopped out",
  "trailing stop": "Stopped out",
  target: "Hit target",
  "time stop": "Time",
  "exit rule": "Exit rule",
};

/** How a past idea ended, in plain words (the second line of a row). */
function endedText(r: PastIdea): string {
  if (r.status === "open") return `Still open · ${r.days_held ?? 0} days`;
  if (r.status === "pending") return "Not entered yet";
  if (r.status === "no_data") return "No price data";
  const days = r.days_held != null ? ` · ${r.days_held} days` : "";
  // Values from backtest/exits.py: "stop", "trailing stop", "target", "time stop", "exit rule".
  const label = EXIT_LABEL[r.exit_reason ?? ""] ?? "Exit rule";
  return `${label}${days}`;
}

function liveLine(live: StrategyLive | null | undefined): string {
  if (!live || live.avg_excess_pct == null) return "no live record yet";
  return `${pts(live.avg_excess_pct)} live`;
}

function Tile({ label, explain, children }: { label: string; explain: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-0.5 rounded-card border border-tile-border bg-tile p-2 text-sm">
      <span className="text-xs text-muted-foreground">
        {label}
        <Explain text={explain} />
      </span>
      <span>{children}</span>
    </div>
  );
}

function PastRow({ r, selected, onPick }: { r: PastIdea; selected: boolean; onPick: (id: number) => void }) {
  return (
    <li>
      <button
        type="button"
        aria-pressed={selected}
        onClick={() => onPick(r.signal_id)}
        className={cn(
          "flex w-full flex-col gap-0.5 rounded-card border border-border p-2 text-left text-sm hover:bg-muted",
          selected && "border-accent bg-muted",
        )}
      >
        <span className="flex flex-wrap items-baseline justify-between gap-2">
          <span>
            {dayLabel(r.as_of)} · {r.strategy_name ?? `Strategy ${r.strategy_id}`}
          </span>
          {r.status === "closed" ? (
            <span className={cn("num", toneOf(r.excess_pct))}>{pts(r.excess_pct)} vs Nifty</span>
          ) : (
            <span className="text-muted-foreground">open</span>
          )}
        </span>
        <span className="text-xs text-muted-foreground">{endedText(r)}</span>
      </button>
    </li>
  );
}

export default function DecisionCard({ sym, inWatchlist, selectedIdeaId, onSelectIdea, onClosePosition, strategyId: idProp, onStrategyChange }: Props) {
  const [ownId, setOwnId] = useState<number | null>(null);
  const strategyId = idProp !== undefined ? idProp : ownId;
  const setStrategyId = onStrategyChange ?? setOwnId;
  const [showAll, setShowAll] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const phone = useIsPhone();
  const { data: d, isLoading, error } = useApi<Decision>(decisionPath(sym, strategyId));

  if (isLoading) return <Skeleton className="h-72" aria-label="Loading decision" />;
  if (error || !d) return <p className="text-sm text-muted-foreground">Could not load the decision for {sym}.</p>;

  const holding = d.mode === "holding";
  const buyZone = d.mode === "idea" && d.verdict.key === "buy_zone";
  const plan = d.plan;
  const pos = d.position;
  const pastRows = d.past.rows;
  const shown = showAll ? pastRows : pastRows.slice(0, 3);
  const live = d.strategy?.live;
  const first = pastRows.length > 0 ? pastRows[pastRows.length - 1] : null;

  const add = async () => {
    try {
      await api.post("/watchlist", d.strategy ? { symbol: sym, strategy_id: d.strategy.id } : { symbol: sym });
      await invalidate("/symbols/");
      await invalidate("/watchlist");
      toast.success(`${sym} added to My trades`);
    } catch (e) {
      toast.error(e instanceof Error ? e.message : String(e));
    }
  };

  const mainButton = holding ? (
    <Button variant="outline" className="text-neg" onClick={onClosePosition}>
      Close position
    </Button>
  ) : buyZone ? (
    <Button onClick={() => void add()}>Add to My trades</Button>
  ) : (
    <WatchlistToggle key={`${sym}:${inWatchlist}`} symbol={sym} initial={inWatchlist} onChange={() => {
        void invalidate("/symbols/");
        void invalidate("/watchlist");
      }}
    />
  );

  const planLine = plan ? (
    <p className="m-0 text-sm" data-testid="plan-line">
      Entry {plan.entry != null ? <Num value={plan.entry} kind="inr" digits={2} /> : "—"} · Stop{" "}
      {plan.stop != null ? <Num value={plan.stop} kind="inr" digits={2} /> : "—"} · Target{" "}
      {plan.target != null ? <Num value={plan.target} kind="inr" digits={2} /> : "—"} · R:R {plan.rr != null ? <Num value={plan.rr} digits={1} /> : "—"}
    </p>
  ) : null;

  const planBlock = plan ? (
    <section aria-label="Plan" className="flex flex-col gap-2">
      <div className="grid grid-cols-4 gap-2 text-sm">
        <Tile label="Entry" explain="The price the plan says to buy at.">
          <Num value={plan.entry} kind="inr" digits={2} />
        </Tile>
        <Tile label="Stop" explain="Where the plan says to sell to cap the loss.">
          <Num value={plan.stop} kind="inr" digits={2} />
        </Tile>
        <Tile label="Target" explain="Where the plan says to take profit.">
          <Num value={plan.target} kind="inr" digits={2} />
        </Tile>
        <Tile label="R:R" explain="For every rupee you risk down to the stop, the plan aims to make this many rupees at the target.">
          <Num value={plan.rr} digits={1} />
        </Tile>
      </div>
      <div className="flex flex-wrap gap-2 text-xs">
        <span className="rounded-full border border-border px-2 py-0.5">
          Risk <Num value={plan.risk_inr} kind="inr" digits={2} /> a share · <Num value={plan.risk_pct} kind="pct" digits={1} />
        </span>
        <span className="rounded-full border border-border px-2 py-0.5">Reward : risk <Num value={plan.rr} digits={1} /></span>
      </div>
      <PlanBar stop={plan.stop} entry={plan.entry} target={plan.target} current={d.close} compact />
      <p className="m-0 text-xs text-muted-foreground">
        The tall line is today's price. Stop on the left, target on the right.
      </p>
    </section>
  ) : (
    <p className="m-0 text-sm text-muted-foreground">No plan is shown without a strategy.</p>
  );

  const holdingBlock = pos ? (
    <section aria-label="Holding" className="flex flex-col gap-2">
      <p className="m-0 text-sm">
        P&amp;L <Num value={pos.pnl_inr} kind="inr" digits={0} colored /> (<Num value={pos.pnl_pct} kind="pct" colored />)
        <Explain text="What you have made or lost so far on this position, before it is closed." />
      </p>
      <p className="m-0 text-sm text-muted-foreground">
        {pos.qty} shares bought at <Num value={pos.bought_price ?? pos.entry_price} kind="inr" digits={2} /> on {dayLabel(pos.entry_date)}
      </p>
      {pos.bought_price != null && pos.entry_price != null && pos.bought_price !== pos.entry_price && (
        <p className="m-0 text-xs text-muted-foreground" data-testid="split-note">
          A split, bonus or demerger since then changed the price: that is{" "}
          <Num value={pos.entry_price} kind="inr" digits={2} /> in today&apos;s prices, which the stop, target and chart use. Your broker may show more shares at a lower price; the profit is the same.
        </p>
      )}
      <div className="grid grid-cols-3 gap-2 text-sm">
        <Tile label="To stop" explain="How far the price is above the stop, in ATR (a typical day's move) and in rupees.">
          {pos.to_stop_atr != null ? `${pos.to_stop_atr.toFixed(1)} ATR` : "—"}
          {pos.stop != null && d.close != null && <> · <Num value={d.close - pos.stop} kind="inr" digits={2} /></>}
        </Tile>
        <Tile label="To target" explain="How far the price is below the target, in ATR and in rupees.">
          {pos.to_target_atr != null ? `${pos.to_target_atr.toFixed(1)} ATR` : "—"}
          {pos.target != null && d.close != null && <> · <Num value={pos.target - d.close} kind="inr" digits={2} /></>}
        </Tile>
        <Tile label="Held" explain="Trading days held so far, and the most the plan allows.">
          {pos.days_held} of {pos.max_hold_days} days
        </Tile>
      </div>
    </section>
  ) : null;

  const trustBlock = (
    <section aria-label="Can I trust it" className="flex flex-col gap-2">
      <h4 className="m-0 text-sm font-semibold">Can I trust it?</h4>
      {live && live.closed >= 1 ? (
        <div className="grid grid-cols-2 gap-2 text-sm">
          <Tile label="Went up" explain="The share of this strategy's real, tracked ideas whose price was higher at the end.">
            {live.up_pct != null ? `${Math.round(live.up_pct)}% of this strategy's live ideas went up` : "—"}
          </Tile>
          <Tile label="Against Nifty" explain="How much better or worse than the Nifty 500 index these ideas did, on average, after costs.">
            {pts(live.avg_excess_pct)} vs Nifty 500{live.since ? `, live since ${dayLabel(live.since)}` : ""}
          </Tile>
        </div>
      ) : (
        <p className="m-0 text-sm text-muted-foreground">No closed live ideas yet.</p>
      )}
    </section>
  );

  const s = d.past.summary;
  const pastBlock = (
    <section aria-label="Past ideas on this stock" className="flex flex-col gap-2">
      <h4 className="m-0 flex items-center gap-1 text-sm font-semibold">
        Past ideas on this stock
        <Explain text="Live ideas from your switched-on strategies on this stock, newest first. Pick one to show it on the chart." />
      </h4>
      {s.n === 0 ? (
        <p className="m-0 text-sm text-muted-foreground">No live ideas on this stock yet from your switched-on strategies.</p>
      ) : (
        <>
          <p className="m-0 text-sm">
            {s.n} live {s.n === 1 ? "idea" : "ideas"}
            {first ? ` since ${dayLabel(first.as_of)}` : ""}:{" "}
            {s.closed > 0 ? (
              <>
                {s.beat} of {s.closed} closed beat Nifty, average {pts(s.avg_excess_pct)}
              </>
            ) : (
              "none closed yet"
            )}
          </p>
          <ul className="m-0 flex list-none flex-col gap-2 p-0">
            {shown.map((r) => (
              <PastRow
                key={r.signal_id}
                r={r}
                selected={selectedIdeaId === r.signal_id}
                onPick={(id) => onSelectIdea(selectedIdeaId === id ? null : id)}
              />
            ))}
          </ul>
          {pastRows.length > 3 && (
            <Button variant="outline" size="sm" className="self-start" aria-expanded={showAll} onClick={() => setShowAll((v) => !v)}>
              {showAll ? "Show fewer" : `Show all ${pastRows.length}`}
            </Button>
          )}
        </>
      )}
    </section>
  );

  const alsoBlock =
    d.also.length > 0 ? (
      <section aria-label="Also flagged by" className="flex flex-col gap-2">
        <h4 className="m-0 text-sm font-semibold">Also flagged by</h4>
        {d.also.map((a) => (
          <Button key={a.id} variant="outline" size="sm" className="justify-start" onClick={() => setStrategyId(a.id)}>
            {a.name ?? `Strategy ${a.id}`} · {liveLine(a.live)} · use this plan
          </Button>
        ))}
      </section>
    ) : null;

  const strategyNote = d.strategy ? (
    <p className="m-0 text-xs text-muted-foreground">
      Plan from <Link to={`/strategies/${d.strategy.id}`}>{d.strategy.name ?? "this strategy"}</Link>
    </p>
  ) : null;

  const details = (
    <>
      {trustBlock}
      {pastBlock}
      {alsoBlock}
      {strategyNote}
      <p className="m-0 text-xs text-muted-foreground">{DISCLAIMER}</p>
    </>
  );

  const body = (
    <>
      <div className="flex flex-col gap-1">
        <h3 className={cn("m-0 flex items-center gap-2 font-display text-xl font-semibold", VERDICT_TONE[d.verdict.key])}>
          <span className="inline-block h-2.5 w-2.5 rounded-full bg-current" aria-hidden="true" />
          <span>{d.verdict.title}</span>
        </h3>
        <p className="m-0 text-sm text-muted-foreground">{d.verdict.reason}</p>
      </div>
      {holding ? holdingBlock : planBlock}
      <div>{mainButton}</div>
      {details}
    </>
  );

  const shortPlan = holding && pos ? (
    <p className="m-0 text-sm" data-testid="plan-line">
      P&amp;L <Num value={pos.pnl_pct} kind="pct" colored /> · held {pos.days_held} of {pos.max_hold_days} days
    </p>
  ) : planLine;

  return (
    <Card className="flex flex-col gap-3" aria-label="Decision">
      {phone ? (
        <>
          <div className="flex items-baseline justify-between gap-2">
            <h3 className={cn("m-0 font-display text-xl font-semibold", VERDICT_TONE[d.verdict.key])}>{d.verdict.title}</h3>
            {d.strategy && <span className="text-xs text-muted-foreground">{d.strategy.name}</span>}
          </div>
          {shortPlan}
          <div>{mainButton}</div>
          <Button variant="ghost" size="sm" className="self-start" aria-expanded={expanded} onClick={() => setExpanded((v) => !v)}>
            {holding ? "Strategy record and past ideas" : "Why, and past ideas"} {expanded ? "▴" : "▾"}
          </Button>
          {expanded && (
            <>
              <p className="m-0 text-sm text-muted-foreground">{d.verdict.reason}</p>
              {holding ? holdingBlock : plan && planBlock}
              {details}
            </>
          )}
        </>
      ) : (
        body
      )}
    </Card>
  );
}
