import type { Ladder } from "@/api/types";
import Explain from "@/components/Explain";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";
import { useIsPhone } from "@/lib/useIsPhone";

const LADDER_EXPLAIN =
  "The trust ladder walks you from practice to real money, on evidence. Stage 1: paper-buy ideas (a paper trade is a practice trade with no real money) for 6 weeks, close 15, and end up no more than 2 points behind the model portfolio (the app's own rule-following record) over the same dates. Doing better than the model never holds you back. Once earned, stage 2 stays. Stage 2: real trades where the most you can lose if the stop is hit is ₹500, for 3 months and 15 closed trades (counted from the day you reached stage 2), no more than 2 points behind your paper trades. Stage 3: normal sizing from your Settings, as long as your last 20 real trades stay no more than 3 points behind the model; if they fall further behind you are back at stage 2 until they recover. It is advice, never a lock: only the real Buy button waits for stage 2.";
const NEEDS_EXPLAIN =
  "What is left before the next stage. Paper trades close by themselves at the open after they hit their stop (the price where you sell to limit a loss), their target (where you take profit) or their time limit. Within 2 points means your average result (after costs) is at most 2 percentage points below the model's over the same dates; being ahead of it always counts as within.";
const STAGES = ["Practice", "Small real trades", "Normal"];

/** Three steps with the current one marked: plain text for a screen reader, colour for the eye. */
function Steps({ stage }: { stage: number }) {
  return (
    <ol className="m-0 flex list-none gap-1 p-0" aria-label={`Stage ${stage} of 3`}>
      {STAGES.map((name, i) => (
        <li
          key={name}
          aria-current={i + 1 === stage ? "step" : undefined}
          className={cn("h-1.5 flex-1 rounded-full", i + 1 <= stage ? "bg-accent" : "bg-muted", i + 1 === stage && "ring-1 ring-accent")}
          title={`${i + 1}. ${name}`}
        />
      ))}
    </ol>
  );
}

/** What the ladder says and what is left, shared by Home's strip and the weekly review. */
export function LadderBody({ ladder, collapseNeeds = false }: { ladder: Ladder; collapseNeeds?: boolean }) {
  const needs = ladder.next.needs;
  const list = (
    <ul className="m-0 mt-1 list-disc break-words pl-5 text-sm" data-testid="ladder-needs">
      {needs.map((n) => <li key={n}>{n}</li>)}
    </ul>
  );
  return (
    <div className="flex min-w-0 flex-col gap-2">
      <Steps stage={ladder.stage} />
      <p className="m-0 break-words" data-testid="ladder-summary">
        {ladder.summary}
        <Explain text={LADDER_EXPLAIN} />
      </p>
      {needs.length > 0 &&
        (collapseNeeds ? (
          <details className="text-sm" data-testid="ladder-details">
            <summary className="min-h-11 cursor-pointer py-2">
              What is left ({needs.length})
              <Explain text={NEEDS_EXPLAIN} />
            </summary>
            {list}
          </details>
        ) : (
          <div className="text-sm">
            <span className="text-muted-foreground">
              What is left
              <Explain text={NEEDS_EXPLAIN} />
            </span>
            {list}
          </div>
        ))}
    </div>
  );
}

/** Home: where you are on the trust ladder, under the next step card (SPEC §22.8). */
export function LadderStrip({ ladder, loading = false }: { ladder: Ladder | undefined; loading?: boolean }) {
  const phone = useIsPhone();
  if (loading) return <Skeleton className="mb-4 h-20" data-testid="ladder-loading" />;
  if (!ladder) return null;
  return (
    <Card className="mb-4 p-3" data-testid="ladder-strip" data-stage={ladder.stage}>
      <LadderBody ladder={ladder} collapseNeeds={phone} />
    </Card>
  );
}
