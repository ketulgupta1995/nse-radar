import type { ColumnDef } from "@tanstack/react-table";
import { StockLink } from "@/components/stock/peek";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { ApiError, api } from "../api/client";
import type { Strategy, SwingRadar as Radar, SwingRadarRow } from "../api/types";
import Explain from "../components/Explain";
import Num from "../components/Num";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { DataTable } from "@/components/ui/data-table";
import { Select } from "@/components/ui/select";

type Filter = "all" | "triggered" | "forming";

const HELP = {
  symbol: "The stock. Click it to open its page.",
  state: "Triggered: a swing strategy's buy signal fired at today's close. Forming: a tight base near its highs, waiting for a breakout.",
  strategies: "The ready-made swing strategies whose buy signal fired at today's close.",
  close: "The latest closing price.",
  trigger: "Forming setups only: the price to break above, the highest price of the last 10 days. Above it, the setup becomes a buy signal.",
  stop: "Where the idea is wrong: sell if the price falls to this level.",
  target: "A profit target. Triggered: the strategy's own ATR-based target. Forming: three times the risk above the trigger.",
  risk: "How far the stop is below the entry, as a % of the price. Smaller means less to lose if wrong.",
  dist: "Forming setups only: how far the price must rise to reach the trigger.",
  rs: "How much the stock beat the Nifty 500 over the last 3 months, in percentage points. Higher means stronger than the market.",
};

const H = (label: string, help: string) => () => (
  <>
    {label}
    <Explain text={help} />
  </>
);

function State({ state }: { state: SwingRadarRow["state"] }) {
  return <Badge variant={state === "triggered" ? "success" : "info"}>{state === "triggered" ? "Triggered" : "Forming"}</Badge>;
}

export default function SwingRadar() {
  const [radar, setRadar] = useState<Radar | null>(null);
  const [names, setNames] = useState<Record<string, string>>({});
  const [filter, setFilter] = useState<Filter>("all");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.get<Radar>("/swing/radar").then(setRadar).catch((e) => setError(e instanceof ApiError ? e.message : String(e)));
    api
      .get<Strategy[]>("/strategies")
      .then((ps) => setNames(Object.fromEntries(ps.filter((p) => p.origin === "swing").map((p) => [p.key, p.name]))))
      .catch(() => setNames({}));
  }, []);

  const rows = useMemo(() => (radar?.rows ?? []).filter((r) => filter === "all" || r.state === filter), [radar, filter]);

  const columns = useMemo<ColumnDef<SwingRadarRow>[]>(() => {
    const money = (id: keyof SwingRadarRow, label: string, help: string): ColumnDef<SwingRadarRow> => ({
      id,
      accessorFn: (r) => r[id] as number | null,
      header: H(label, help),
      meta: { right: true },
      cell: ({ row }) => <Num value={row.original[id] as number | null} kind="inr" right />,
    });
    return [
      {
        id: "symbol",
        accessorKey: "symbol",
        header: H("Stock", HELP.symbol),
        meta: { phone: "title" },
        cell: ({ row }) => (
          <StockLink symbol={row.original.symbol} className="font-mono" onClick={(e) => e.stopPropagation()}>
            {row.original.symbol}
          </StockLink>
        ),
      },
      {
        id: "state",
        accessorKey: "state",
        header: H("State", HELP.state),
        meta: { phone: "subtitle" },
        cell: ({ row }) => <State state={row.original.state} />,
      },
      {
        id: "strategies",
        header: H("Strategies", HELP.strategies),
        enableSorting: false,
        cell: ({ row }) => (row.original.strategies.map((k) => names[k] ?? k).join(", ") || "—") as ReactNode,
      },
      money("close", "Close", HELP.close),
      money("trigger", "Trigger", HELP.trigger),
      money("stop", "Stop", HELP.stop),
      money("target", "Target", HELP.target),
      {
        id: "risk_pct",
        accessorKey: "risk_pct",
        header: H("Risk %", HELP.risk),
        meta: { right: true },
        cell: ({ row }) => <Num value={row.original.risk_pct} kind="pct" right />,
      },
      {
        id: "dist_pct",
        accessorKey: "dist_pct",
        header: H("Distance %", HELP.dist),
        meta: { right: true },
        cell: ({ row }) => <Num value={row.original.dist_pct} kind="pct" right />,
      },
      {
        id: "rs63",
        accessorKey: "rs63",
        header: H("RS (3 mo)", HELP.rs),
        meta: { right: true },
        cell: ({ row }) => <Num value={row.original.rs63} digits={1} right />,
      },
    ];
  }, [names]);

  if (error) return <p className="neg">{error}</p>;

  return (
    <div>
      <h1>Swing radar</h1>
      <p className="muted">
        Stocks where a swing strategy's buy signal fired at the latest close, and tight setups near their highs that are waiting for a breakout. Refreshed each evening.
      </p>
      <Card className="mb-4">
        <div className="mb-3 flex flex-wrap items-center gap-3">
          <label className="flex items-center gap-2 text-sm">
            Show
            <Select aria-label="Show" value={filter} onChange={(e) => setFilter(e.target.value as Filter)}>
              <option value="all">All</option>
              <option value="triggered">Triggered</option>
              <option value="forming">Forming</option>
            </Select>
          </label>
          {radar?.as_of && <span className="text-sm text-muted-foreground">As of {radar.as_of}</span>}
        </div>
        <DataTable
          columns={columns}
          data={rows}
          loading={!radar}
          getRowId={(r) => r.symbol}
          emptyTitle="Nothing on the radar"
          emptyHint="The radar is filled each evening after the prices arrive."
        />
      </Card>
      <p className="disclaimer">Educational, rules-based output from public data. Not investment advice.</p>
    </div>
  );
}
