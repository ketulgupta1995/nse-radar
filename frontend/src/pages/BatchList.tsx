import type { ColumnDef } from "@tanstack/react-table";
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { ApiError, api } from "../api/client";
import type { BatchSummary } from "../api/types";
import Explain from "../components/Explain";
import Num from "../components/Num";
import { DataTable } from "@/components/ui/data-table";

const progress = (b: BatchSummary) => `${b.done}/${b.total}`;

export default function BatchList() {
  const [items, setItems] = useState<BatchSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    api.get<BatchSummary[]>("/backtests/batches").then(setItems).catch((e) => setError(e instanceof ApiError ? e.message : String(e)));
  }, []);
  const columns = useMemo<ColumnDef<BatchSummary>[]>(
    () => [
      { id: "name", header: "Batch", meta: { phone: "title" }, accessorFn: (b) => b.name, cell: ({ row }) => <Link to={`/strategies/backtests/batch/${row.original.run_id}`}>{row.original.name}</Link> },
      { id: "created_at", header: "Started", meta: { phone: "subtitle" }, accessorFn: (b) => b.created_at, cell: ({ row }) => row.original.created_at.slice(0, 16).replace("T", " ") },
      {
        id: "progress", meta: { right: true, label: "Finished" }, accessorFn: (b) => b.done / b.total,
        header: () => <>Finished<Explain text="How many of the backtests in the batch have finished, out of all of them. Failed ones are not counted as finished." /></>,
        cell: ({ row }) => <>{progress(row.original)}{row.original.failed > 0 && <span className="text-muted-foreground"> ({row.original.failed} failed)</span>}</>,
      },
      {
        id: "best", meta: { label: "Best strategy" }, accessorFn: (b) => b.best?.name ?? "",
        header: () => <>Best strategy<Explain text="The finished strategy with the highest yearly return over the training years. The best of many always looks better than it really is." /></>,
        cell: ({ row }) => (row.original.best ? <Link to={`/strategies/backtests/${row.original.best.id}`}>{row.original.best.name}</Link> : null),
      },
      {
        id: "cagr", meta: { right: true, label: "Its yearly return" }, sortUndefined: "last", accessorFn: (b) => b.best?.cagr ?? undefined,
        header: () => <>Its yearly return<Explain text="How much the best strategy grew per year on average over the training years (CAGR)." /></>,
        cell: ({ row }) => <Num value={row.original.best?.cagr} kind="pct" colored />,
      },
    ],
    [],
  );
  return (
    <div className="backtests">
      <p><Link to="/strategies/backtests">← All backtests</Link></p>
      <h2>Batches</h2>
      {error && <p className="neg" role="alert">{error}</p>}
      <DataTable
        columns={columns}
        data={items ?? []}
        loading={items === null && !error}
        getRowId={(b) => String(b.run_id)}
        emptyTitle="No batches yet."
        emptyHint="Start one with “Run all” on the New backtest page: it tests many strategies together."
      />
      <p className="disclaimer">Educational, rules-based output from public data. Not investment advice.</p>
    </div>
  );
}
