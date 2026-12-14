import type { ColumnDef } from "@tanstack/react-table";
import { useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ApiError, api } from "../api/client";
import type { BacktestListItem, ExitDefInfo, Signal, Strategy, StrategySignals } from "../api/types";
import Explain from "../components/Explain";
import Num from "../components/Num";
import ReportCard from "../components/strategies/ReportCard";
import { StrategySwitches } from "../components/strategies/StrategySwitches";
import { StockLink } from "@/components/stock/peek";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { DataTable } from "@/components/ui/data-table";
import { EmptyState } from "@/components/ui/empty-state";
import { Skeleton } from "@/components/ui/skeleton";
import { toast } from "@/components/ui/toaster";
import { TrackRecord } from "@/components/ui/track-record";
import { invalidate, useApi } from "@/lib/query";
import { STYLE_HELP, STYLE_LABEL, exitWords } from "@/lib/strategies";
import { fourYearConfig } from "./NewStrategy";

const msg = (e: unknown) => (e instanceof ApiError || e instanceof Error ? e.message : String(e));

const SIGNAL_HELP =
  "Each row is a day this strategy's buy rule turned true for a stock. Replayed rows are past days re-run with today's rules, not live calls. Result is the return after costs once the strategy's sell plan closed the trade, or so far while it is open.";

function signalColumns(): ColumnDef<Signal>[] {
  return [
    {
      id: "stock", header: "Stock", meta: { phone: "title" }, accessorFn: (r) => r.symbol,
      cell: ({ row }) => <StockLink symbol={row.original.symbol} />,
    },
    {
      id: "seen", header: "Seen on", meta: { phone: "subtitle" }, accessorFn: (r) => r.as_of,
      cell: ({ row }) => (
        <>
          {row.original.as_of}
          {row.original.source === "replay" ? <span className="text-muted-foreground"> (replayed)</span> : null}
        </>
      ),
    },
    {
      id: "state", header: "State", accessorFn: (r) => r.outcome?.status ?? "pending",
      cell: ({ row }) => {
        const o = row.original.outcome;
        if (!o) return <Badge>waiting</Badge>;
        return <Badge variant={o.status === "closed" ? "info" : "neutral"}>{o.status === "closed" ? "closed" : o.status}</Badge>;
      },
    },
    {
      id: "result", header: "Result", meta: { right: true }, sortUndefined: "last",
      accessorFn: (r) => r.outcome?.return_pct ?? undefined,
      cell: ({ row }) => <Num value={row.original.outcome?.return_pct} kind="pct" colored />,
    },
    {
      id: "why", header: "Ended by", accessorFn: (r) => r.outcome?.exit_reason ?? "",
      cell: ({ row }) => row.original.outcome?.exit_reason ?? "",
    },
  ];
}

/** One page of signals; "Show more" mounts the next page's component, so no effect or manual cache is needed. */
function SignalPages({ id, cursor, first }: { id: number; cursor: string | null; first: boolean }) {
  const path = `/strategies/${id}/signals?limit=50${cursor ? `&cursor=${encodeURIComponent(cursor)}` : ""}`;
  const { data, error, isLoading } = useApi<StrategySignals>(path);
  const [more, setMore] = useState(false);
  const columns = useMemo(signalColumns, []);
  if (error) return <p className="text-danger" role="alert">{error.message}</p>;
  return (
    <>
      <DataTable
        columns={columns}
        data={data?.rows ?? []}
        loading={isLoading}
        getRowId={(r) => String(r.id)}
        emptyTitle={first ? "No signals yet." : "No more signals."}
        emptyHint="Signals appear after the nightly run finds a stock that matches the buy rule."
      />
      {data?.next_cursor ? (
        more ? (
          <SignalPages id={id} cursor={data.next_cursor} first={false} />
        ) : (
          <p><Button variant="outline" size="sm" onClick={() => setMore(true)}>Show older signals</Button></p>
        )
      ) : null}
    </>
  );
}

function WeeklyBacktests({ id }: { id: number }) {
  const { data, isLoading } = useApi<BacktestListItem[]>(`/backtests?strategy_id=${id}`);
  if (isLoading) return <Skeleton className="h-16 w-full" />;
  if (!data?.length) return <p className="m-0 text-sm text-muted-foreground">No weekly backtests yet. They run every Saturday.</p>;
  return (
    <ul className="m-0 flex list-none flex-col gap-1 p-0">
      {data.map((b) => (
        <li key={b.id} className="flex flex-wrap items-baseline gap-x-3 text-sm">
          <Link to={`/strategies/backtests/${b.id}`}>{b.name}</Link>
          <span className="text-muted-foreground">{b.created_at.slice(0, 10)}</span>
          <span>
            Yearly return <Num value={b.metrics?.is?.cagr} kind="pct" colored /> · vs market{" "}
            <Num value={b.metrics?.is?.excess} kind="pct" colored />
          </span>
        </li>
      ))}
    </ul>
  );
}

export default function StrategyDetail() {
  const { id } = useParams();
  const navigate = useNavigate();
  const sid = Number(id);
  const { data, error, isLoading } = useApi<Strategy[]>("/strategies");
  const defs = useApi<ExitDefInfo[]>("/backtests/exits").data ?? [];
  const [busy, setBusy] = useState(false);

  if (error) return <p className="text-danger" role="alert">{error.message}</p>;
  if (isLoading || !data) return <Skeleton className="h-48 w-full" />;
  const s = data.find((x) => x.id === sid);
  if (!s) {
    return (
      <div className="flex flex-col gap-3">
        <p><Link to="/strategies">← All strategies</Link></p>
        <EmptyState title="No such strategy.">It may have been deleted.</EmptyState>
      </div>
    );
  }
  const backtestAgain = async () => {
    setBusy(true);
    try {
      const made = await api.post<{ id: number }>(`/strategies/${s.id}/backtest`, {
        name: `${s.name} (4-year check)`,
        config: fourYearConfig(s.exits),
      });
      await invalidate("/backtests");
      toast.success("Backtest started.");
      navigate(`/strategies/backtests/${made.id}`);
    } catch (e) {
      toast.error(msg(e));
      setBusy(false);
    }
  };
  const wf = s.record?.wf;
  return (
    <div className="flex flex-col gap-4">
      <p className="m-0"><Link to="/strategies">← All strategies</Link></p>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="m-0 font-display text-3xl">{s.name}</h1>
          <div className="mt-1 flex flex-wrap items-center gap-1.5">
            <Badge variant="info" title={STYLE_HELP[s.style]}>{STYLE_LABEL[s.style]}</Badge>
            {wf?.passes ? <Badge variant="success">Passes walk-forward</Badge> : null}
            <span className="text-xs text-muted-foreground">
              {s.last_signal ? `Last signal ${s.last_signal}` : "No signal yet"}
              {s.count > 0 ? <> · <Link to={`/ideas?strategy=${s.id}`}>{s.count} flagged now</Link></> : null}
            </span>
          </div>
        </div>
        <StrategySwitches s={s} />
      </div>
      {s.description ? <p className="m-0">{s.description}</p> : null}
      <Card className="flex flex-col gap-3">
        <div>
          <h2 className="m-0 text-base font-semibold">
            When it buys
            <Explain text="The buy rule in plain words. A stock is flagged on the day every part of this is true." />
          </h2>
          <p className="m-0">{s.describe}</p>
        </div>
        <div>
          <h2 className="m-0 text-base font-semibold">
            How it sells
            <Explain text="The sell plan. The first of these to trigger closes the trade; stops are checked before targets." />
          </h2>
          <ul className="m-0 pl-5">
            {exitWords(s.exits, defs).map((w) => <li key={w}>{w}</li>)}
          </ul>
        </div>
      </Card>
      <Card className="flex flex-col gap-2">
        <h2 className="m-0 text-base font-semibold">
          Report card
          <Explain text="Two lines to judge this strategy by: what it did in a backtest (past prices) and what its real ideas have done since it went live. The live line is the one to trust more, once it has 30 closed ideas." />
        </h2>
        <ReportCard card={s.card} />
        <h2 className="m-0 mt-2 text-base font-semibold">Track record</h2>
        <TrackRecord live={s.record?.live} bt12={s.record?.bt12} bt4y={s.record?.bt4y} />
        {wf ? (
          <p className="m-0 text-sm text-muted-foreground">
            Walk-forward: {wf.passes ? "passing" : "not passing"}
            {wf.months > 0 ? ` (${wf.months} months of history)` : " (not enough history yet)"}
            <Explain text="Using only the months before the latest full month, would this strategy have ranked in the top half of all strategies? Passing means its recent form was not a one-off." />
          </p>
        ) : null}
      </Card>
      <section className="flex flex-col gap-2">
        <h2 className="m-0 text-base font-semibold">
          Its weekly backtests
          <Explain text="Every Saturday the app replays this strategy over the last 12 months and the last 4 years of prices." />
        </h2>
        <WeeklyBacktests id={s.id} />
        <p className="m-0">
          <Button variant="outline" disabled={busy} onClick={() => void backtestAgain()}>Backtest again</Button>
        </p>
      </section>
      <section className="flex flex-col gap-2">
        <h2 className="m-0 text-base font-semibold">
          Its signals
          <Explain text={SIGNAL_HELP} />
        </h2>
        <SignalPages id={s.id} cursor={null} first />
      </section>
    </div>
  );
}
