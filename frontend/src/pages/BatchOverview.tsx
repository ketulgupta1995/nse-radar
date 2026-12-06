import type { ColumnDef } from "@tanstack/react-table";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ApiError, api } from "../api/client";
import type { BatchDetail, BatchRow } from "../api/types";
import { METRIC_EXPLAIN } from "../components/backtests/MetricCards";
import WalkForwardPanel from "../components/backtests/WalkForwardPanel";
import Explain from "../components/Explain";
import Num from "../components/Num";
import { StatusChip } from "@/components/ui/badge";
import { DataTable } from "@/components/ui/data-table";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";

const POLL_MS = 10_000;
const DISCLAIMER = "Educational, rules-based output from public data. Not investment advice.";

type Num_ = "cagr" | "excess" | "ew_cagr" | "max_drawdown" | "volatility" | "trades" | "win_rate" | "avg_hold_days" | "profit_factor";
/** +1: the biggest value is the best; -1: the smallest is. */
const BEST: Partial<Record<Num_, 1 | -1>> = {
  cagr: 1, excess: 1, ew_cagr: 1, max_drawdown: 1, volatility: -1, win_rate: 1, profit_factor: 1,
};

function bestValues(rows: BatchRow[]): Partial<Record<Num_, number>> {
  const out: Partial<Record<Num_, number>> = {};
  for (const [k, dir] of Object.entries(BEST) as [Num_, 1 | -1][]) {
    const vals = rows.filter((r) => r.status === "done" && r[k] != null).map((r) => r[k] as number);
    if (vals.length > 1) out[k] = dir === 1 ? Math.max(...vals) : Math.min(...vals);
  }
  return out;
}

function Hdr({ title, help }: { title: string; help: string }) {
  return <>{title}<Explain text={help} /></>;
}

export function inProgress(d: BatchDetail): boolean {
  return (d.status_counts.queued ?? 0) + (d.status_counts.running ?? 0) > 0;
}

export default function BatchOverview() {
  const { runId } = useParams();
  const [data, setData] = useState<BatchDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const load = useCallback(async () => {
    try {
      const d = await api.get<BatchDetail>(`/backtests/batch/${runId}`);
      setData(d);
      if (inProgress(d)) timer.current = setTimeout(load, POLL_MS);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    }
  }, [runId]);
  useEffect(() => {
    void load();
    return () => {
      if (timer.current) clearTimeout(timer.current);
    };
  }, [load]);

  const best = useMemo(() => bestValues(data?.rows ?? []), [data]);
  const columns = useMemo<ColumnDef<BatchRow>[]>(() => {
    const metric = (
      key: Num_, title: string, help: string,
      render: (v: number | null) => React.ReactNode,
    ): ColumnDef<BatchRow> => ({
      id: key, meta: { right: true, label: title }, sortUndefined: "last",
      header: () => <Hdr title={title} help={help} />,
      accessorFn: (r) => r[key] ?? undefined,
      cell: ({ row }) => {
        const v = row.original[key];
        const isBest = v != null && row.original.status === "done" && best[key] === v;
        return (
          <span data-best={isBest ? "true" : undefined} className={cn(isBest && "rounded bg-muted px-1 font-semibold")}>
            {render(v)}
          </span>
        );
      },
    });
    return [
      { id: "name", header: "Strategy", meta: { phone: "title" }, accessorFn: (r) => r.name, cell: ({ row }) => <Link to={`/strategies/backtests/${row.original.id}`}>{row.original.name}</Link> },
      { id: "status", header: "Status", meta: { phone: "subtitle" }, accessorFn: (r) => r.status, cell: ({ row }) => <StatusChip status={row.original.status} /> },
      metric("cagr", "Yearly return", METRIC_EXPLAIN.cagr, (v) => <Num value={v} kind="pct" colored />),
      metric("excess", "Beat the index by", METRIC_EXPLAIN.excess, (v) => <Num value={v} kind="pct" colored />),
      metric("ew_cagr", "Average stock", "Yearly return of holding every stock in the tested universe equally, over the same days. A strategy should beat this to be worth the effort.", (v) => <Num value={v} kind="pct" />),
      metric("max_drawdown", "Worst fall", METRIC_EXPLAIN.drawdown, (v) => <Num value={v} kind="pct" colored />),
      metric("volatility", "Ups and downs", "How much the account value swings from day to day, scaled to a year (volatility). Lower means a smoother ride.", (v) => <Num value={v} kind="pct" />),
      metric("trades", "Number of trades", METRIC_EXPLAIN.trades, (v) => <Num value={v} />),
      metric("win_rate", "Winning trades", METRIC_EXPLAIN.winRate, (v) => <Num value={v} kind="pct" digits={0} />),
      metric("avg_hold_days", "Average days held", METRIC_EXPLAIN.days, (v) => <Num value={v} digits={1} />),
      metric("profit_factor", "Profit factor", METRIC_EXPLAIN.profitFactor, (v) => <Num value={v} digits={2} />),
      {
        id: "final", header: "Final test", meta: { label: "Final test" }, enableSorting: false,
        cell: ({ row }) => (row.original.final_id != null ? <Link to={`/strategies/backtests/${row.original.final_id}`}>See result</Link> : null),
      },
    ];
  }, [best]);

  if (error) return <p className="neg" role="alert">{error}</p>;
  if (!data) return <Skeleton className="h-48" />;
  const total = data.rows.length;
  const done = data.status_counts.done ?? 0;
  return (
    <div className="backtests">
      <p><Link to="/strategies/backtests/batches">← All batches</Link></p>
      <h2>{data.name}</h2>
      <p className="text-muted-foreground">
        Started {data.created_at.slice(0, 16).replace("T", " ")} · <span role="status">{done}/{total} finished</span>
        {(data.status_counts.failed ?? 0) > 0 && ` · ${data.status_counts.failed} failed`}
        {inProgress(data) && " · updating every 10 seconds"}
      </p>
      <p className="text-muted-foreground">
        Every number is for the training years only. The test years stay hidden until you run a final test on one strategy.
      </p>
      <DataTable
        columns={columns}
        data={data.rows}
        getRowId={(r) => String(r.id)}
        emptyTitle="No backtests in this batch."
        emptyHint="They may have been deleted."
      />
      <WalkForwardPanel runId={data.run_id} />
      <p className="disclaimer">{DISCLAIMER}</p>
    </div>
  );
}
