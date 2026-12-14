import { Link } from "react-router-dom";
import type { Regime } from "../../api/types";
import Explain from "../Explain";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { Skeleton } from "@/components/ui/skeleton";
import { Tile } from "@/components/ui/tile";

const REGIME_WORDS: Record<string, string> = { "trending up": "Trending up", choppy: "Choppy", falling: "Falling" };

export default function RegimeStrip({ regime, loading }: { regime: Regime | null | undefined; loading: boolean }) {
  if (loading) {
    return (
      <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-4">
        {[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-[88px]" />)}
      </div>
    );
  }
  if (!regime) {
    return (
      <Card className="mb-4">
        <EmptyState title="The market read is not ready yet">It is worked out each evening, after prices arrive.</EmptyState>
      </Card>
    );
  }
  const word = regime.label ? REGIME_WORDS[regime.label] : "Not enough data yet";
  return (
    <section className="mb-4" aria-label="Market regime" data-testid="regime-strip">
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <h2 className="m-0 font-display text-2xl">Market: {word}</h2>
        {regime.high_fear && <Badge variant="warning">High fear</Badge>}
        <Explain text="A plain reading of the whole market today. Different kinds of ideas work in different markets, so it helps to know which one we are in." />
      </div>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Tile
          label="Nifty vs its 200-day average"
          value={regime.nifty_vs_200dma_pct}
          kind="pct"
          explain="How far the Nifty 50 index is above (+) or below (-) its average of the last 200 days. Above the average usually means a long-term uptrend."
        />
        <Tile
          label="Trendiness"
          value={regime.trendiness}
          digits={2}
          explain="From 0 to 1. Near 1 the market has been moving steadily one way. Near 0 it has gone up and down without getting anywhere (choppy). 0.3 or more counts as trending."
        />
        <Tile
          label="India VIX (fear gauge)"
          value={regime.vix}
          digits={1}
          explain="The market's fear gauge. Under 20 is calm. 20 or more means traders expect big swings."
        />
        <Tile
          label="Stocks above their 200-day average"
          value={regime.breadth_pct}
          kind="pct"
          explain="The share of Nifty 500 stocks trading above their own 200-day average. A high share means the rise is broad, not just a few big names."
        />
      </div>
      {regime.suits.length > 0 && (
        <p className="mb-0 mt-2 flex flex-wrap items-center gap-2 text-sm">
          <span className="text-muted-foreground">Suits:</span>
          {regime.suits.map((s) => (
            <Link key={s} to={`/ideas?style=${encodeURIComponent(s)}`} className="rounded-full border border-border bg-chip px-3 py-1 text-foreground no-underline hover:border-accent">
              {s}
            </Link>
          ))}
          <span className="text-muted-foreground">strategies</span>
          <Explain text="The kinds of strategy that tend to do best in this market. Tap one to see today's ideas of that kind." />
        </p>
      )}
    </section>
  );
}
