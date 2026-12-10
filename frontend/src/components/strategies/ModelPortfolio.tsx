import type { ColumnDef } from "@tanstack/react-table";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../../api/client";
import type { ModelOpen, ModelSummary, ModelTrade, ModelTrades } from "../../api/types";
import Explain from "../Explain";
import Num from "../Num";
import ModelChart from "./ModelChart";
import PaperRecord from "./PaperRecord";
import { StockLink } from "@/components/stock/peek";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { DataTable } from "@/components/ui/data-table";
import { EmptyState } from "@/components/ui/empty-state";
import { PlanBar } from "@/components/ui/plan-bar";
import { Skeleton } from "@/components/ui/skeleton";
import { Tile } from "@/components/ui/tile";
import { toast } from "@/components/ui/toaster";
import { invalidate, useApi } from "@/lib/query";

const HELP = {
  how: "A paper portfolio, no real money. It starts with ₹10,00,000 and follows the strategies that are switched on: at most 10 stocks of equal size, picked by how many strategies agree and then by live win rate, each sold by its own strategy's sell plan, with brokerage, taxes and slippage taken off.",
  ret: "How much the portfolio has gained or lost since it started, after all costs.",
  vs: "The portfolio's return minus the Nifty 500's return over the same days. Above zero means it beat the market.",
  dd: "The biggest fall from a high point to a later low. It shows the worst stretch you would have sat through.",
  win: "Share of finished trades that made money after costs.",
  trades: "Trades that have been sold. Stocks still held are listed under Open positions.",
  open: "Stocks the portfolio holds now. The bar shows the stop (left), the buy price and the target (right); the tall line is today's price.",
  replayed: "Replayed: the portfolio's first run re-ran the last 12 months on past prices, so these trades are a simulation, not something that happened live.",
};

const tag = (replayed: boolean) =>
  replayed ? (
    <span className="text-muted-foreground">
      {" "}(replayed)
      <Explain text={HELP.replayed} />
    </span>
  ) : null;

const strategyLink = (t: ModelTrade) =>
  t.strategy_name ? <Link to={`/strategies/${t.strategy_id}`}>{t.strategy_name}</Link> : null;

function openColumns(): ColumnDef<ModelOpen>[] {
  return [
    { id: "stock", header: "Stock", meta: { phone: "title" }, accessorFn: (t) => t.symbol, cell: ({ row }) => <StockLink symbol={row.original.symbol} /> },
    { id: "strategy", header: "Strategy", meta: { phone: "subtitle" }, accessorFn: (t) => t.strategy_name ?? "", cell: ({ row }) => strategyLink(row.original) },
    { id: "bought", header: "Bought", accessorFn: (t) => t.entry_date, cell: ({ row }) => <>{row.original.entry_date}{tag(row.original.replayed)}</> },
    { id: "qty", header: "Shares", meta: { right: true }, accessorFn: (t) => t.qty, cell: ({ row }) => <Num value={row.original.qty} /> },
    {
      id: "plan",
      header: () => <>Plan<Explain text={HELP.open} /></>,
      meta: { label: "Plan" },
      enableSorting: false,
      cell: ({ row }) => {
        const t = row.original;
        return <PlanBar stop={t.stop} entry={t.entry_price} target={t.target} current={t.current_price} className="w-44" />;
      },
    },
    {
      id: "ret", header: "Result so far", meta: { right: true }, sortUndefined: "last", accessorFn: (t) => t.return_pct ?? undefined,
      cell: ({ row }) => <Num value={row.original.return_pct} kind="pct" colored />,
    },
  ];
}

function closedColumns(): ColumnDef<ModelTrade>[] {
  return [
    { id: "stock", header: "Stock", meta: { phone: "title" }, accessorFn: (t) => t.symbol, cell: ({ row }) => <StockLink symbol={row.original.symbol} /> },
    { id: "strategy", header: "Strategy", meta: { phone: "subtitle" }, accessorFn: (t) => t.strategy_name ?? "", cell: ({ row }) => strategyLink(row.original) },
    { id: "bought", header: "Bought", accessorFn: (t) => t.entry_date, cell: ({ row }) => <>{row.original.entry_date}{tag(row.original.replayed)}</> },
    { id: "sold", header: "Sold", accessorFn: (t) => t.exit_date ?? "", cell: ({ row }) => row.original.exit_date ?? "" },
    { id: "why", header: "Why sold", accessorFn: (t) => t.exit_reason ?? "", cell: ({ row }) => row.original.exit_reason ?? "" },
    { id: "pnl", header: "Profit", meta: { right: true }, sortUndefined: "last", accessorFn: (t) => t.pnl_inr ?? undefined, cell: ({ row }) => <Num value={row.original.pnl_inr} kind="inr" colored /> },
    { id: "ret", header: "Result", meta: { right: true }, sortUndefined: "last", accessorFn: (t) => t.return_pct ?? undefined, cell: ({ row }) => <Num value={row.original.return_pct} kind="pct" colored /> },
  ];
}

/** Throw the paper history away and replay the last 12 months over the strategies switched on now. */
function StartOver() {
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const go = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.post<{ run_id: number }>("/model/reset");
      setAsking(false);
      toast.success("Started over. The new paper record takes a few minutes to build; reload this page then.");
      await Promise.all([invalidate("/model"), invalidate("/paper")]);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };
  if (!asking) {
    return (
      <p className="m-0">
        <Button variant="outline" size="sm" onClick={() => setAsking(true)}>Start over with my current strategies</Button>
        <Explain text="Use this after switching strategies on or off. The portfolio forgets every trade so far and re-runs the last 12 months using only the strategies that are switched on now." />
      </p>
    );
  }
  return (
    <Card role="group" aria-label="Confirm start over" className="max-w-xl">
      <p className="mt-0">
        This deletes every paper trade and the value chart, then rebuilds the last 12 months using only the strategies
        switched on now. Your own trades on My trades are not touched. It can't be undone.
      </p>
      {error && <p className="text-danger" role="alert">{error}</p>}
      <Button onClick={go} disabled={busy}>{busy ? "Starting over…" : "Yes, start over"}</Button>{" "}
      <Button variant="outline" onClick={() => setAsking(false)} disabled={busy}>Cancel</Button>
    </Card>
  );
}

/** One page of closed trades; "Show older trades" mounts the next page. */
function ClosedPages({ cursor, first }: { cursor: string | null; first: boolean }) {
  const { data, error, isLoading } = useApi<ModelTrades>(`/model/trades${cursor ? `?cursor=${encodeURIComponent(cursor)}` : ""}`);
  const [more, setMore] = useState(false);
  const columns = useMemo(closedColumns, []);
  if (error) return <p className="text-danger" role="alert">{error.message}</p>;
  return (
    <>
      <DataTable
        columns={columns}
        data={data?.rows ?? []}
        loading={isLoading}
        getRowId={(t) => String(t.id)}
        emptyTitle={first ? "No finished trades yet." : "No more trades."}
        emptyHint="A trade appears here once its strategy's sell plan has closed it."
      />
      {data?.next_cursor ? (
        more ? (
          <ClosedPages cursor={data.next_cursor} first={false} />
        ) : (
          <p><Button variant="outline" size="sm" onClick={() => setMore(true)}>Show older trades</Button></p>
        )
      ) : null}
    </>
  );
}

export default function ModelPortfolio() {
  const { data, error, isLoading } = useApi<ModelSummary>("/model/summary");
  const columns = useMemo(openColumns, []);
  if (error) return <p className="text-danger" role="alert">{error.message}</p>;
  if (isLoading || !data) return <Skeleton className="h-64 w-full" />;
  if (data.equity.length === 0) {
    return (
      <div className="flex flex-col gap-4">
        <EmptyState title="The model portfolio has not started yet.">
          It starts the first time the nightly “Model portfolio” job runs, by replaying the last 12 months.
        </EmptyState>
        <StartOver />
        <PaperRecord />
      </div>
    );
  }
  const s = data.stats;
  return (
    <div className="flex flex-col gap-4">
      <p className="m-0 text-sm text-muted-foreground">
        Paper money: ₹10,00,000 in at most 10 equal-sized stocks, following the strategies that are switched on.
        <Explain text={HELP.how} />
        {data.started ? ` Trades before ${data.started} are replayed from past prices.` : ""}
        {data.as_of ? ` Up to ${data.as_of}.` : ""}
      </p>
      <StartOver />
      <div className="grid grid-cols-2 gap-3 md:grid-cols-5" aria-label="Model portfolio numbers">
        <Tile label="Return" value={s.return_pct} kind="pct" explain={HELP.ret} sub={<>Worth <Num value={s.value} kind="inr" /></>} />
        <Tile label="Against the Nifty 500" value={s.vs_nifty_pct} kind="pct" explain={HELP.vs} sub={s.nifty_return_pct !== null ? <>Nifty <Num value={s.nifty_return_pct} kind="pct" /></> : undefined} />
        <Tile label="Worst fall" value={s.max_drawdown_pct} kind="pct" explain={HELP.dd} />
        <Tile label="Winning trades" value={s.win_rate} kind="pct" digits={0} explain={HELP.win} />
        <Tile label="Finished trades" value={s.trades} explain={HELP.trades} sub={`${s.open_n} still open`} />
      </div>
      <PaperRecord />
      <Card>
        <h2 className="mb-2 mt-0 text-base font-semibold">
          Portfolio value against the Nifty 500
          <Explain text="Both lines start at ₹10,00,000 on the first day, so you can see which grew more." />
        </h2>
        <ModelChart points={data.equity} />
      </Card>
      <section className="flex flex-col gap-2">
        <h2 className="m-0 text-base font-semibold">
          Open positions
          <Explain text={HELP.open} />
        </h2>
        <DataTable
          columns={columns}
          data={data.open}
          getRowId={(t) => String(t.id)}
          emptyTitle="Nothing held right now."
          emptyHint="The portfolio buys when switched-on strategies flag a new stock and a slot is free."
        />
      </section>
      <section className="flex flex-col gap-2">
        <h2 className="m-0 text-base font-semibold">Finished trades</h2>
        <ClosedPages cursor={null} first />
      </section>
      <p className="m-0 text-xs text-muted-foreground">Educational, rules-based output from public data. Not investment advice.</p>
    </div>
  );
}
