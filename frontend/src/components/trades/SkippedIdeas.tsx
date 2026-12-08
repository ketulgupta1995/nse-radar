import type { ColumnDef } from "@tanstack/react-table";
import type { Skipped, SkippedIdea, SkippedOutcome, SkippedSummary } from "@/api/types";
import Explain from "@/components/Explain";
import Num from "@/components/Num";
import { DISCLAIMER } from "@/components/stock/SummaryStrip";
import { StockLink } from "@/components/stock/peek";
import { Card } from "@/components/ui/card";
import { DataTable } from "@/components/ui/data-table";
import { useApi } from "@/lib/query";

export const OUTCOME_LABEL: Record<SkippedOutcome, string> = {
  pending: "Starred today",
  waiting: "Waiting for your buy price",
  not_reached: "Never reached your buy price",
  open: "Bought on paper, still open",
  target: "Hit the target",
  stop: "Hit the stop",
  timed_out: "Ran out of time",
  bought: "You bought it",
  no_plan: "No plan to check",
  no_data: "No prices",
};

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

/** "You skipped 6 ideas: 4 hit the target, 1 hit the stop, 1 never reached your buy price." */
export function skippedSentence(s: SkippedSummary): string {
  if (s.skipped === 0) return s.bought > 0 ? `You bought ${plural(s.bought, "stock", "stocks")} you starred, and skipped none.` : "";
  const parts = [
    s.target && `${s.target} hit the target`,
    s.stop && `${s.stop} hit the stop`,
    s.timed_out && `${s.timed_out} ran out of time`,
    s.open && `${s.open} would still be open`,
    s.not_reached && `${s.not_reached} never reached your buy price`,
    s.waiting && `${s.waiting} still waiting for your buy price`,
  ].filter(Boolean);
  const head = `You skipped ${plural(s.skipped, "idea", "ideas")}`;
  return `${head}${parts.length ? `: ${parts.join(", ")}` : ""}.`;
}

const columns: ColumnDef<SkippedIdea>[] = [
  { id: "stock", header: "Stock", meta: { phone: "title" }, accessorFn: (r) => r.symbol, cell: ({ row }) => <StockLink symbol={row.original.symbol} /> },
  { id: "starred", header: "Starred", meta: { phone: "subtitle" }, accessorFn: (r) => r.starred_at, cell: ({ row }) => row.original.starred_at.slice(0, 10) },
  { id: "strategy", header: "Strategy", accessorFn: (r) => r.strategy_name ?? "", cell: ({ row }) => row.original.strategy_name ?? "—" },
  {
    id: "plan", header: "Buy / stop / target", meta: { label: "Plan" }, enableSorting: false,
    cell: ({ row }) => (
      <span className="font-mono text-xs">
        <Num value={row.original.plan_entry} digits={2} /> / <Num value={row.original.plan_stop} digits={2} /> / <Num value={row.original.plan_target} digits={2} />
      </span>
    ),
  },
  { id: "result", header: "What happened", accessorFn: (r) => r.outcome, cell: ({ row }) => OUTCOME_LABEL[row.original.outcome] },
  {
    id: "ret", header: "Result", meta: { right: true }, sortUndefined: "last", accessorFn: (r) => r.return_pct ?? undefined,
    cell: ({ row }) => <Num value={row.original.return_pct} kind="pct" colored />,
  },
];

/** SPEC §20.1: the "Ideas you skipped" card under the My trades board; hidden while nothing was starred. */
export default function SkippedIdeas() {
  const { data } = useApi<Skipped>("/trades/skipped");
  if (!data || data.rows.length === 0) return null;
  const s = data.summary;
  return (
    <Card className="mt-4 flex flex-col gap-3 p-3" data-testid="skipped-ideas">
      <h2 className="m-0 text-base">
        Ideas you skipped
        <Explain text="Every stock you star is checked against the plan it had when you starred it: did the price reach your buy level within 10 trading days, then the target or the stop first? Stocks you bought are left out. Results are before costs." />
      </h2>
      <p className="m-0" data-testid="skipped-sentence">{skippedSentence(s)}</p>
      {s.finished > 0 && (
        <p className="m-0 text-sm text-muted-foreground">
          Average result of the {plural(s.finished, "finished idea", "finished ideas")}: <Num value={s.avg_return_pct} kind="pct" colored />
          <Explain text="Average gain or loss of the skipped ideas that reached the target, the stop or ran out of time (60 trading days), measured from your buy price, before brokerage and taxes." />
        </p>
      )}
      <DataTable columns={columns} data={data.rows} getRowId={(r) => String(r.id)} />
      <p className="m-0 text-xs text-muted-foreground">{DISCLAIMER}</p>
    </Card>
  );
}
