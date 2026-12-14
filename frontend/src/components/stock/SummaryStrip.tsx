import { useState } from "react";
import { Link } from "react-router-dom";
import { Sparkles } from "lucide-react";
import { api } from "@/api/client";
import type { SymbolSummary } from "@/api/types";
import Explain from "@/components/Explain";
import Num from "@/components/Num";
import ResultsBadge from "@/components/ResultsBadge";
import ReportCard from "@/components/strategies/ReportCard";
import { Badge } from "@/components/ui/badge";
import BuyDialog from "@/components/trades/BuyDialog";
import { Button } from "@/components/ui/button";
import { PlanBar } from "@/components/ui/plan-bar";
import { Skeleton } from "@/components/ui/skeleton";
import { EARLY_DAYS_N } from "@/components/ui/track-record";
import { toast } from "@/components/ui/toaster";
import { invalidate, useApi } from "@/lib/query";
import { cn } from "@/lib/utils";

export const DISCLAIMER = "Educational, rules-based output from public data. Not investment advice.";

const STAGE_WORDS: Record<string, string> = { watching: "Watching", ready: "Ready to buy", bought: "Bought", sold: "Sold recently" };

function Line({ label, explain, children }: { label: string; explain: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-0.5 rounded-card border border-tile-border bg-tile p-3" data-testid="strip-section">
      <span className="text-xs text-muted-foreground">
        {label}
        <Explain text={explain} />
      </span>
      <div className="text-sm">{children}</div>
    </div>
  );
}

interface Props {
  symbol: string;
  /** Shows an "Ask Claude" button when given (the full page opens its panel; the side panel goes to the page). */
  onAsk?: () => void;
  className?: string;
}

/** The decision strip (Q8): what the strategies say, the plan, sector, brokers, results date and your own history. */
export default function SummaryStrip({ symbol, onAsk, className }: Props) {
  const sym = symbol.toUpperCase();
  const { data: summary, isLoading, error } = useApi<SymbolSummary>(`/symbols/${encodeURIComponent(sym)}/summary`);
  const [buying, setBuying] = useState(false);
  const { data: past } = useApi<{ total: number }>(`/signals?symbol=${encodeURIComponent(sym)}&limit=1`);

  if (isLoading) return <Skeleton className="h-28" aria-label="Loading summary" />;
  if (error || !summary) return <p className="text-sm text-muted-foreground">Could not load the summary for {sym}.</p>;

  const d = summary.data;
  const pastCount = past?.total ?? 0;
  const strategies = d?.strategies ?? [];
  const history: string[] = [];
  if (summary.watch) history.push(STAGE_WORDS[summary.watch.stage] ?? summary.watch.stage);
  if (pastCount > 0) history.push(`${pastCount} past ${pastCount === 1 ? "idea" : "ideas"}`);

  const add = async () => {
    try {
      const strategy = strategies[0]; // copy the plan of the first strategy that flags it
      await api.post("/watchlist", strategy ? { symbol: sym, strategy_id: strategy.id } : { symbol: sym });
      await invalidate("/symbols/");
      await invalidate("/watchlist");
      toast.success(`${sym} added to My trades`);
    } catch (e) {
      toast.error(e instanceof Error ? e.message : String(e));
    }
  };

  return (
    <section aria-label="Summary" className={cn("flex flex-col gap-3", className)}>
      {!d ? (
        <p className="text-sm text-muted-foreground">No summary has been built for this stock yet. It is refreshed every evening.</p>
      ) : (
        <>
          <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
            {d.last_close != null && (
              <span className="font-display text-3xl font-semibold" data-testid="strip-price">
                <Num value={d.last_close} kind="inr" digits={2} delta={d.change_pct} />
              </span>
            )}
            {d.change_pct != null && <Num value={d.change_pct} kind="pct" colored />}
            <span className="text-xs text-muted-foreground">
              price and change on the last trading day
              <Explain text="The latest closing price and how much it moved from the day before." />
            </span>
            {d.regime_fit && (
              <span className="inline-flex items-center">
                <Badge variant="success">Suits this market</Badge>
                <Explain text="At least one strategy that says buy is a kind that tends to work in the market's current mood (trending up, choppy or falling)." />
              </span>
            )}
          </div>

          <Line
            label={`${d.agree_count} ${d.agree_count === 1 ? "strategy says" : "strategies say"} buy`}
            explain="How many of your enabled strategies have flagged this stock today. More strategies agreeing is a stronger hint, not a promise."
          >
            {strategies.length === 0 ? (
              <span className="text-muted-foreground">None of your strategies flags this stock today.</span>
            ) : (
              <ul className="m-0 flex list-none flex-col gap-3 p-0">
                {strategies.map((s) => {
                  const early = s.live.n < EARLY_DAYS_N;
                  return (
                    <li key={s.id} className="flex flex-col gap-1" data-testid="strip-strategy">
                      <div className="flex flex-wrap items-baseline gap-x-3">
                        <Link to={`/strategies/${s.id}`} className="font-medium">{s.name}</Link>
                        <span className={cn("text-xs", early && "text-muted-foreground")}>
                          {s.live.n === 0 ? (
                            "no live trades yet · early days"
                          ) : (
                            <>
                              live: {s.live.n} {s.live.n === 1 ? "trade" : "trades"}, won <Num value={s.live.win_rate} kind="pct" digits={0} />
                              {early ? " · early days" : ""}
                            </>
                          )}
                          <Explain text="How this strategy's real signals have ended since tracking began. Under 20 trades is too few to trust." />
                        </span>
                      </div>
                      <ReportCard card={s.card} className="text-xs" />
                      {s.plan ? (
                        <PlanBar
                          stop={s.plan.stop}
                          entry={s.plan.entry}
                          target={s.plan.target}
                          current={d.last_close}
                          explain="Stop: where the plan says to sell to cap the loss. Entry: the buy price. Target: where it says to take profit. The tall line is today's price."
                        />
                      ) : (
                        <span className="text-xs text-muted-foreground">No plan yet: too little price history to set a stop.</span>
                      )}
                      {s.plan?.rr != null && (
                        <span className="text-xs text-muted-foreground">
                          Risk to reward <Num value={s.plan.rr} digits={1} /> to 1
                          <Explain text="For every rupee you risk down to the stop, the plan aims to make this many rupees at the target." />
                        </span>
                      )}
                    </li>
                  );
                })}
              </ul>
            )}
          </Line>

          <div className="grid gap-3 sm:grid-cols-2">
            {d.sector && (
              <Line label="Sector" explain="The industry group this stock belongs to, and how that group has done over the last month against the Nifty 500. Rank 1 is the strongest group.">
                <Link to={`/markets?sector=${encodeURIComponent(d.sector.name)}`}>{d.sector.name}</Link>
                {d.sector.rs_1m != null && (
                  <>
                    {" "}
                    <Num value={d.sector.rs_1m} kind="pct" colored /> vs Nifty (1 month)
                  </>
                )}
                {d.sector.rank != null && d.sector.of != null && (
                  <span className="text-muted-foreground"> · rank {d.sector.rank} of {d.sector.of}</span>
                )}
              </Line>
            )}
            {d.broker && (
              <Line label="Brokers" explain="Analyst reports with a price target in the last 6 months. The upside is how far the average target is from today's price.">
                {d.broker.n} {d.broker.n === 1 ? "report" : "reports"}, average target <Num value={d.broker.avg_target} kind="inr" />
                {d.broker.upside_pct != null && (
                  <>
                    {" "}
                    (<Num value={d.broker.upside_pct} kind="pct" colored /> upside)
                  </>
                )}
              </Line>
            )}
            {d.next_results && (
              <Line label="Results date" explain="The company reports its quarterly results on this date. The price often jumps or falls sharply the next day, so many people avoid buying just before.">
                <ResultsBadge next={d.next_results} />
              </Line>
            )}
            {(history.length > 0 || summary.position) && (
              <Line label="Your history" explain="Where this stock stands in My trades, any open position, and how many times a strategy has flagged it before.">
                {history.join(" · ")}
                {summary.position && (
                  <span className="block">
                    Holding {summary.position.qty} bought at <Num value={summary.position.entry_price} kind="inr" digits={2} />
                  </span>
                )}
              </Line>
            )}
          </div>
        </>
      )}

      <div className="flex flex-wrap items-center gap-2">
        {!summary.position && <Button onClick={() => setBuying(true)}>I bought</Button>}
        {!summary.watch && !summary.position && <Button variant="outline" onClick={() => void add()}>Add to My trades</Button>}
        {onAsk && (
          <Button variant="outline" onClick={onAsk}>
            <Sparkles size={14} aria-hidden="true" /> Ask Claude
          </Button>
        )}
      </div>
      <p className="m-0 text-xs text-muted-foreground">{DISCLAIMER}</p>
      {buying && (
        <BuyDialog
          symbol={sym}
          price={d?.last_close ?? null}
          stop={summary.watch?.plan?.stop ?? strategies[0]?.plan?.stop ?? null}
          onClose={() => setBuying(false)}
          onSaved={async (p) => {
            setBuying(false);
            await Promise.all([invalidate("/symbols/"), invalidate("/positions"), invalidate("/watchlist")]);
            toast.success(p.paper ? `Logged a paper buy of ${sym} in My trades` : `Logged your ${sym} buy in My trades`);
          }}
        />
      )}
    </section>
  );
}
