import type { ColumnDef } from "@tanstack/react-table";
import { useState } from "react";
import { Link } from "react-router-dom";
import { ApiError, api } from "@/api/client";
import type { ReviewStrategy, WeeklyReview } from "@/api/types";
import Explain from "@/components/Explain";
import Num from "@/components/Num";
import { LadderBody } from "@/components/home/LadderStrip";
import { DISCLAIMER } from "@/components/stock/SummaryStrip";
import { skippedSentence } from "@/components/trades/SkippedIdeas";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { DataTable } from "@/components/ui/data-table";
import { EmptyState } from "@/components/ui/empty-state";
import { Skeleton } from "@/components/ui/skeleton";
import { toast } from "@/components/ui/toaster";
import { invalidate, useApi } from "@/lib/query";

const VERDICT: Record<ReviewStrategy["verdict"], { label: string; variant: "warning" | "neutral" | "success" }> = {
  turn_off: { label: "Turn off", variant: "warning" },
  early: { label: "Too early", variant: "neutral" },
  keep: { label: "Keep", variant: "success" },
};

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

function TurnOff({ s }: { s: ReviewStrategy }) {
  const [busy, setBusy] = useState(false);
  if (!s.enabled) return <span className="text-xs text-muted-foreground">Off now</span>;
  const off = async () => {
    setBusy(true);
    try {
      await api.patch(`/strategies/${s.id}`, { enabled: false });
      await Promise.all([invalidate("/review"), invalidate("/strategies")]);
      toast.success(`${s.name} is now off.`);
    } catch (e) {
      toast.error(e instanceof ApiError || e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Button size="sm" variant={s.verdict === "turn_off" ? "default" : "ghost"} disabled={busy} onClick={() => void off()}>
      Turn off
    </Button>
  );
}

const columns: ColumnDef<ReviewStrategy>[] = [
  {
    id: "verdict", header: "Advice", meta: { phone: "subtitle" }, accessorFn: (s) => s.verdict,
    cell: ({ row }) => <Badge variant={VERDICT[row.original.verdict].variant}>{VERDICT[row.original.verdict].label}</Badge>,
  },
  {
    id: "name", header: "Strategy", meta: { phone: "title" }, accessorFn: (s) => s.name,
    cell: ({ row }) => (
      <span>
        <Link to={`/strategies/${row.original.id}`}>{row.original.name}</Link>
        <span className="block text-xs text-muted-foreground">{row.original.why}</span>
      </span>
    ),
  },
  { id: "n", header: "Closed ideas", meta: { right: true }, accessorFn: (s) => s.live.n, cell: ({ row }) => <Num value={row.original.live.n} /> },
  {
    id: "wr", header: "Won (live)", meta: { right: true }, sortUndefined: "last", accessorFn: (s) => s.live.win_rate ?? undefined,
    cell: ({ row }) => <Num value={row.original.live.win_rate} kind="pct" digits={0} />,
  },
  {
    id: "bt", header: "Won (backtest)", meta: { right: true }, sortUndefined: "last", accessorFn: (s) => s.bt12_win_rate ?? undefined,
    cell: ({ row }) => <Num value={row.original.bt12_win_rate} kind="pct" digits={0} />,
  },
  {
    id: "r", header: "Average R", meta: { right: true }, sortUndefined: "last", accessorFn: (s) => s.live.avg_r ?? undefined,
    cell: ({ row }) => <Num value={row.original.live.avg_r} digits={2} />,
  },
  { id: "week", header: "New this week", meta: { right: true }, accessorFn: (s) => s.week.signals, cell: ({ row }) => <Num value={row.original.week.signals} /> },
  { id: "act", header: "", enableSorting: false, cell: ({ row }) => <TurnOff s={row.original} /> },
];

function alertsSentence(a: WeeklyReview["alerts"]): string {
  if (a.sent === 0) return "No new-idea alerts in the last 4 weeks.";
  const parts = [
    a.target && `${a.target} hit the target`,
    a.stop && `${a.stop} hit the stop`,
    a.other && `${a.other} ended another way (time or sell rule)`,
    a.open && `${a.open} still open`,
  ].filter(Boolean);
  return `${plural(a.sent, "new-idea alert", "new-idea alerts")} in the last 4 weeks (${a.this_week} this week): ${parts.join(", ")}.`;
}

function tradesSentence(t: WeeklyReview["trades"]): string {
  if (t.bought === 0 && t.sold === 0) return "You did not buy or sell anything this week.";
  return `This week you bought ${plural(t.bought, "stock", "stocks")} and sold ${t.sold}${t.sold ? ` (${t.wins} at a profit)` : ""}.`;
}

/** SPEC §20.2: the Sunday review. Not in the menu: the weekly alert and My trades link here. */
export default function Review() {
  const { data, isPending, error } = useApi<WeeklyReview | null>("/review");
  if (error) return <p className="text-danger">{error instanceof ApiError ? error.message : String(error)}</p>;
  if (isPending) return <Skeleton className="h-48" />;
  if (!data) {
    return (
      <div>
        <h1>Weekly review</h1>
        <EmptyState title="No review yet.">The first one arrives on Sunday morning, as an alert.</EmptyState>
      </div>
    );
  }
  const off = data.strategies.filter((s) => s.verdict === "turn_off" && s.enabled).length;
  return (
    <div className="flex flex-col gap-4">
      <div>
        <h1 className="mb-1">Weekly review</h1>
        <p className="m-0 text-sm text-muted-foreground">
          {data.from} to {data.to} · made {data.at.slice(0, 16).replace("T", " ")}
        </p>
      </div>
      <Card className="flex flex-col gap-3 p-3" data-testid="review-strategies">
        <h2 className="m-0 text-base">
          Your strategies
          <Explain text="Each switched-on strategy, judged on its live ideas (logged since it ran for real, not backtests). Turn off: it won under 40% of at least 20 closed ideas, lost money on average, or won 15+ points less than its 12-month backtest. Too early: fewer than 20 closed ideas. Nothing is switched off unless you press the button." />
        </h2>
        <p className="m-0">{off ? `${plural(off, "strategy is", "strategies are")} worth turning off.` : "No strategy needs turning off this week."}</p>
        <DataTable columns={columns} data={data.strategies} getRowId={(s) => String(s.id)} />
      </Card>
      {data.ladder && (
        <Card className="flex flex-col gap-2 p-3" data-testid="review-ladder">
          <h2 className="m-0 text-base">
            Your trust ladder
            <Explain text="Where you stand on the path from paper trades to normal-size real trades. It moves up on evidence (enough closed trades, over enough time, close to the model's record) and stage 3 drops back to stage 2 while your last 20 real trades are more than 3 points behind the model. Advice only: you can still trade as you choose." />
          </h2>
          <LadderBody ladder={data.ladder} />
        </Card>
      )}
      <Card className="flex flex-col gap-2 p-3" data-testid="review-alerts">
        <h2 className="m-0 text-base">
          What the alerts led to
          <Explain text="Every new-idea alert from the last 4 weeks, followed with the buy, stop and target of the strategy with the best live record that flagged it. Results are after costs, on paper." />
        </h2>
        <p className="m-0">{alertsSentence(data.alerts)}</p>
        {data.alerts.closed > 0 && (
          <p className="m-0 text-sm text-muted-foreground">
            Average result of the finished ones: <Num value={data.alerts.avg_return_pct} kind="pct" colored />
          </p>
        )}
      </Card>
      <Card className="flex flex-col gap-2 p-3" data-testid="review-skipped">
        <h2 className="m-0 text-base">
          Ideas you skipped
          <Explain text="Stocks you starred but did not buy, checked against the plan they had when you starred them. Before costs." />
        </h2>
        <p className="m-0">{skippedSentence(data.skipped) || "You have not starred any stocks yet."}</p>
        {data.skipped_week.finished > 0 && (
          <p className="m-0 text-sm text-muted-foreground">
            Finished this week: {data.skipped_week.target} at the target, {data.skipped_week.stop} at the stop.
          </p>
        )}
        <p className="m-0 text-sm"><Link to="/trades">See them on My trades</Link></p>
      </Card>
      <Card className="flex flex-col gap-2 p-3" data-testid="review-trades">
        <h2 className="m-0 text-base">Your trades</h2>
        <p className="m-0">{tradesSentence(data.trades)}</p>
        {data.paper_trades && (data.paper_trades.bought > 0 || data.paper_trades.sold > 0) && (
          <p className="m-0 text-sm text-muted-foreground" data-testid="review-paper">
            Paper: {tradesSentence(data.paper_trades).replace(/^This week you/, "you")} <Link to="/strategies/model">See your paper record</Link>
          </p>
        )}
      </Card>
      <p className="m-0 text-xs text-muted-foreground">{DISCLAIMER}</p>
    </div>
  );
}
