import type { ColumnDef } from "@tanstack/react-table";
import { ArrowRight } from "lucide-react";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { ApiError, api } from "../api/client";
import type { SignalGroup, SignalsSummary } from "../api/types";
import Explain from "../components/Explain";
import Num from "../components/Num";
import { R } from "../components/track/IdeaPanel";
import { Badge } from "@/components/ui/badge";
import { Card, CardHeader, CardTitle } from "@/components/ui/card";
import { DataTable } from "@/components/ui/data-table";
import { EmptyState } from "@/components/ui/empty-state";
import { Skeleton } from "@/components/ui/skeleton";
import { useIsPhone } from "@/lib/useIsPhone";
import { cn } from "@/lib/utils";

export { R };

const EMPTY = "Nothing logged yet. New ideas are recorded each evening after the screens run.";
const TOO_EARLY = "Fewer than 30 finished ideas: the numbers can swing a lot by luck.";
const GROUPED = "A stock picked again while its first idea is still running is the same trade, so it counts once.";

const COLUMNS: [string, string][] = [
  ["Closed", "Ideas that have finished: they hit the stop, the target or the time limit."],
  ["Still open", "Ideas that have been entered and are still being followed."],
  ["Win rate", "Share of finished ideas that made money."],
  ["Avg return", "Average % gain or loss per finished idea, after the entry gap."],
  ["Avg R", "Average result in units of risk. +1R means you gained as much as you risked at the stop."],
  ["Beat Nifty by", "Average % by which the idea beat the Nifty index over the same days."],
  ["Avg days", "Average number of days an idea was held."],
];

function TooEarly() {
  return (
    <>
      <Badge variant="warning" className="ml-1.5">too early</Badge>
      <Explain text={TOO_EARLY} />
    </>
  );
}

/** Phone: one block per group, its metrics as a 2-column grid of small cards. */
function GroupCards({ groups }: { groups: SignalGroup[] }) {
  return (
    <div className="flex flex-col gap-4">
      {groups.map((g) => {
        const metrics: [string, string, ReactNode][] = [
          ["Closed", COLUMNS[0][1], <span className="num">{g.n_closed}</span>],
          ["Still open", COLUMNS[1][1], <span className="num">{g.n_open}</span>],
          ["Win rate", COLUMNS[2][1], <Num value={g.hit_rate_pct} kind="pct" digits={0} />],
          ["Avg return", COLUMNS[3][1], <Num value={g.avg_return_pct} kind="pct" colored />],
          ["Avg R", COLUMNS[4][1], <R value={g.avg_r} />],
          ["Beat Nifty by", COLUMNS[5][1], <Num value={g.avg_excess_pct} kind="pct" colored />],
          ["Avg days", COLUMNS[6][1], <Num value={g.avg_days} digits={1} />],
        ];
        return (
          <section key={g.key} data-testid="group-block" className={cn(!g.enough && "opacity-80")}>
            <h4 className="m-0 mb-2 text-sm font-semibold">
              {g.label}
              {!g.enough && <TooEarly />}
            </h4>
            <div className="grid grid-cols-2 gap-2">
              {metrics.map(([label, help, value]) => (
                <Card key={label} className="flex flex-col gap-0.5 p-2.5">
                  <div className="text-xs text-muted-foreground">
                    {label}
                    <Explain text={help} />
                  </div>
                  <div className="text-base font-semibold">{value}</div>
                </Card>
              ))}
            </div>
          </section>
        );
      })}
    </div>
  );
}

export default function TrackRecord() {
  const phone = useIsPhone();
  const [summary, setSummary] = useState<SignalsSummary | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.get<SignalsSummary>("/signals/summary").then(setSummary).catch((e) => setError(e instanceof ApiError ? e.message : String(e)));
  }, []);

  const groupCols = useMemo<ColumnDef<SignalGroup>[]>(
    () => [
      {
        id: "group",
        header: "Group",
        enableSorting: false,
        cell: ({ row }) => (
          <>
            {row.original.label}
            {!row.original.enough && <TooEarly />}
          </>
        ),
      },
      { id: "closed", header: () => <>Closed<Explain text={COLUMNS[0][1]} /></>, enableSorting: false, meta: { right: true }, cell: ({ row }) => <span className="num">{row.original.n_closed}</span> },
      { id: "open", header: () => <>Still open<Explain text={COLUMNS[1][1]} /></>, enableSorting: false, meta: { right: true }, cell: ({ row }) => <span className="num">{row.original.n_open}</span> },
      { id: "win", header: () => <>Win rate<Explain text={COLUMNS[2][1]} /></>, enableSorting: false, meta: { right: true }, cell: ({ row }) => <Num value={row.original.hit_rate_pct} kind="pct" digits={0} /> },
      { id: "ret", header: () => <>Avg return<Explain text={COLUMNS[3][1]} /></>, enableSorting: false, meta: { right: true }, cell: ({ row }) => <Num value={row.original.avg_return_pct} kind="pct" colored /> },
      { id: "r", header: () => <>Avg R<Explain text={COLUMNS[4][1]} /></>, enableSorting: false, meta: { right: true }, cell: ({ row }) => <R value={row.original.avg_r} /> },
      { id: "beat", header: () => <>Beat Nifty by<Explain text={COLUMNS[5][1]} /></>, enableSorting: false, meta: { right: true }, cell: ({ row }) => <Num value={row.original.avg_excess_pct} kind="pct" colored /> },
      { id: "days", header: () => <>Avg days<Explain text={COLUMNS[6][1]} /></>, enableSorting: false, meta: { right: true }, cell: ({ row }) => <Num value={row.original.avg_days} digits={1} /> },
    ],
    [],
  );

  if (error) return <p className="neg">{error}</p>;
  if (!summary)
    return (
      <div>
        <h1>Track record</h1>
        <Skeleton className="h-40" />
      </div>
    );

  const cov = summary.coverage;
  const empty = summary.n_signals === 0;

  return (
    <div>
      <h1>Track record</h1>
      <p className="muted">
        Every new idea is recorded the day it appears, then followed with your stop, target and time stop. This is the honest test: none of it was known when the idea was logged.
      </p>

      {empty ? (
        <EmptyState title={EMPTY} />
      ) : (
        <>
          {cov.first_day && (
            <p>
              Logging since {cov.first_day}: {cov.days_logged} of {cov.trading_days} trading days
              <Explain text="Days the app was switched off can't be logged afterwards, so some trading days are missing." />
            </p>
          )}

          <Card className="mb-4">
            <CardHeader><CardTitle>How the ideas did</CardTitle></CardHeader>
            {phone ? (
              <GroupCards groups={summary.groups} />
            ) : (
              <DataTable
                columns={groupCols}
                data={summary.groups}
                getRowId={(g) => g.key}
                rowClassName={(g) => (g.enough ? undefined : "opacity-55")}
              />
            )}
            <p className="mb-0 mt-2 text-xs text-muted-foreground">
              {summary.n_signals} loggings grouped into {summary.n_ideas} ideas
              <Explain text={GROUPED} />
            </p>
          </Card>

          <Link to="/ideas?view=history" className="inline-flex items-center gap-1 text-sm">
            See every logged idea <ArrowRight size={14} aria-hidden />
          </Link>
        </>
      )}
    </div>
  );
}
