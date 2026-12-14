import type { ColumnDef } from "@tanstack/react-table";
import { useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { ApiError } from "../api/client";
import type {
  HomeSnapshotBoards,
  MacroTile,
  MarketBoardRow,
  MarketsMacro,
  Regime,
  ResearchReport,
  SectorDetail,
  SectorList,
  SectorRange,
  SectorMember,
} from "../api/types";
import Explain from "../components/Explain";
import Num from "../components/Num";
import RegimeStrip from "@/components/markets/RegimeStrip";
import { StockLink, usePeek } from "@/components/stock/peek";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { Chip } from "@/components/ui/chip";
import { DataTable } from "@/components/ui/data-table";
import { EmptyState } from "@/components/ui/empty-state";
import { Skeleton } from "@/components/ui/skeleton";
import { Sparkline } from "@/components/ui/sparkline";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Tile } from "@/components/ui/tile";
import { Treemap, type TreemapItem } from "@/components/ui/treemap";
import { useApi } from "@/lib/query";
import { useIsPhone } from "@/lib/useIsPhone";

type Window = Extract<SectorRange, "d1" | "w1" | "m1">;
const WINDOWS: { key: Window; label: string; words: string; scale: number; member: keyof SectorMember }[] = [
  { key: "d1", label: "1d", words: "today", scale: 3, member: "ret1" },
  { key: "w1", label: "1w", words: "over the last week", scale: 5, member: "ret5" },
  { key: "m1", label: "1m", words: "over the last month", scale: 8, member: "ret21" },
];

const HELP = {
  map: "Each box is a sector. A bigger box means more money changes hands in that sector each day. Green means the sector's middle stock is beating the market's middle stock over the chosen period, red means it is lagging. Click a box to see its stocks.",
  stocks: "Each box is a stock in this sector. A bigger box means more money traded in it each day. Green means it beat the market's middle stock over the chosen period, red means it lagged.",
  rs: "How many percentage points the stock gained or lost compared with the Nifty 500 index over the period. Positive means it beat the index.",
  today: "How much the stock rose or fell at the last close.",
  target: "The price the broker expects the stock to reach.",
  upside: "How far the target is from the price, in percent, as Trendlyne published it. It has no plus or minus sign: on a Sell call the target is usually below the price, so this is the expected fall.",
  macro: "The one-month change compares the latest reading with the reading about 30 days earlier. The small line shows the last 30 readings.",
};
const MACRO_HELP: Record<string, string> = {
  "NIFTY 50": "The index of India's 50 biggest listed companies, the usual yardstick for the market.",
  "INDIA VIX": "The market's 'fear gauge': how much movement traders expect over the next month. Above 20 means nervous; below 15 means calm. A rise is shown in amber, not green: higher means more worry.",
  BRENT: "The world price of Brent crude oil in dollars a barrel. India imports most of its oil, so a high price raises costs.",
  USDINR: "How many rupees one US dollar costs. A rising number means a weaker rupee.",
};

const DISCLAIMER = "Educational, rules-based output from public data. Not investment advice.";

const H = (label: string, help: string) => () => (
  <>
    {label}
    <Explain text={help} />
  </>
);

// ---- macro ---------------------------------------------------------------------------------------

function MacroStrip() {
  const { data, error, isLoading } = useApi<MarketsMacro>("/markets/macro");
  if (error) return <p className="text-danger">{error.message}</p>;
  if (isLoading || !data) return <Skeleton className="h-24 w-full" />;
  return (
    <div>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4" aria-label="Macro">
        {data.tiles.map((t) => (
          <MacroTileView key={t.key} tile={t} />
        ))}
      </div>
      <p className="mt-1 text-xs text-muted-foreground">
        One-month change and the last 30 readings.
        <Explain text={HELP.macro} />
        {data.as_of ? ` Latest reading ${data.as_of}.` : ""}
      </p>
    </div>
  );
}

function MacroTileView({ tile }: { tile: MacroTile }) {
  const none = tile.last === null;
  return (
    <Tile
      label={tile.label}
      value={tile.last}
      kind="plain"
      digits={2}
      delta={none ? undefined : tile.change_1m_pct}
      deltaTone={tile.key === "INDIA VIX" ? "fear" : "price"}
      explain={MACRO_HELP[tile.key]}
      sub={none ? "no data" : <Sparkline values={tile.spark} width={120} height={24} />}
    />
  );
}

// ---- sectors -------------------------------------------------------------------------------------

function WindowToggle({ value, onChange }: { value: Window; onChange: (w: Window) => void }) {
  return (
    <div role="group" aria-label="Period" className="inline-flex gap-1">
      {WINDOWS.map((w) => (
        <Chip key={w.key} active={value === w.key} onClick={() => onChange(w.key)}>
          {w.label}
        </Chip>
      ))}
    </div>
  );
}

/** Area weights: value traded, or the stock count when no sector has a traded figure yet. */
function sizes<T extends { traded?: number | null }>(rows: T[], count: (r: T) => number): number[] {
  const any = rows.some((r) => (r.traded ?? 0) > 0);
  return rows.map((r) => (any ? (r.traded ?? 0) : count(r)));
}

function SectorMap({ range }: { range: Window }) {
  const [, setParams] = useSearchParams();
  const { data, error, isLoading } = useApi<SectorList>(`/sectors?range=${range}`);
  const items = useMemo<TreemapItem[]>(() => {
    if (!data) return [];
    const w = sizes(data.sectors, (s) => s.n);
    return data.sectors.map((s, i) => ({ id: s.name, label: s.name, size: w[i], value: s.vs_market[range] }));
  }, [data, range]);
  const scale = WINDOWS.find((w) => w.key === range)?.scale ?? 5;
  const pick = (name: string) =>
    setParams((p) => {
      const next = new URLSearchParams(p);
      next.set("sector", name);
      return next;
    });
  if (error) return <p className="text-danger">{error.message}</p>;
  if (isLoading || !data) return <Skeleton className="h-64 w-full" />;
  if (data.sectors.length === 0)
    return <EmptyState title="No sector data yet">The sector map is filled each evening after the prices arrive.</EmptyState>;
  return (
    <>
      <Treemap items={items} scale={scale} onSelect={pick} />
      {data.themes.length > 0 && (
        <div className="mt-3 flex flex-wrap gap-2">
          {data.themes.map((t) => (
            <Badge key={t.name} variant="info" title={t.sector ?? undefined}>
              {t.name} · {t.beat} of {t.n} beat the market today
            </Badge>
          ))}
        </div>
      )}
    </>
  );
}

function SectorStocks({ name, range }: { name: string; range: Window }) {
  const { data, error, isLoading } = useApi<SectorDetail>(`/sectors/${encodeURIComponent(name)}`);
  const w = WINDOWS.find((x) => x.key === range) ?? WINDOWS[0];
  const { open } = usePeek();
  const items = useMemo<TreemapItem[]>(() => {
    if (!data) return [];
    const market = data.market?.ret[range] ?? 0;
    const sz = sizes(data.members, () => 1);
    return data.members.map((m, i) => {
      const v = m[w.member] as number | null;
      return { id: m.symbol, label: m.symbol, size: sz[i], value: v === null ? null : v - market };
    });
  }, [data, range, w.member]);
  if (error instanceof ApiError && error.status === 404)
    return <EmptyState title="Not on the map">This sector has too few stocks with prices for the heat map.</EmptyState>;
  if (error) return <p className="text-danger">{error.message}</p>;
  if (isLoading || !data) return <Skeleton className="h-64 w-full" />;
  if (data.members.length === 0) return <EmptyState title="No stocks">This sector has no stocks with prices yet.</EmptyState>;
  return <Treemap items={items} scale={w.scale} onSelect={open} />;
}

function SectorsSection() {
  const [params, setParams] = useSearchParams();
  const sector = params.get("sector");
  const asked = params.get("window");
  const range: Window = WINDOWS.some((w) => w.key === asked) ? (asked as Window) : "d1";
  const setRange = (w: Window) =>
    setParams(
      (p) => {
        const next = new URLSearchParams(p);
        if (w === "d1") next.delete("window");
        else next.set("window", w);
        return next;
      },
      { replace: true },
    );
  const words = WINDOWS.find((w) => w.key === range)?.words ?? "";
  const back = () =>
    setParams((p) => {
      const next = new URLSearchParams(p);
      next.delete("sector");
      return next;
    });
  return (
    <Card>
      <div className="mb-3 flex flex-wrap items-center gap-3">
        <h2 className="m-0 font-display text-xl">
          {sector ?? "Sector heat map"}
          <Explain text={sector ? HELP.stocks : HELP.map} />
        </h2>
        <WindowToggle value={range} onChange={setRange} />
        {sector && (
          <button type="button" onClick={back} className="cursor-pointer border-0 bg-transparent p-0 text-accent">
            ← All sectors
          </button>
        )}
      </div>
      <p className="mb-3 mt-0 text-sm text-muted-foreground">
        {sector
          ? `Each box is a stock, sized by money traded and coloured by how far it is ahead of (green) or behind (red) the market's middle stock ${words}.`
          : `Each box is a sector, sized by money traded and coloured by how far its middle stock is ahead of (green) or behind (red) the market's middle stock ${words}. Click one to open its stocks.`}
      </p>
      {sector ? <SectorStocks name={sector} range={range} /> : <SectorMap range={range} />}
    </Card>
  );
}

// ---- leaders -------------------------------------------------------------------------------------

function rsColumn(id: "rs_5" | "rs_21" | "rs_63", label: string): ColumnDef<MarketBoardRow> {
  return {
    id,
    accessorFn: (r) => r[id],
    header: H(label, HELP.rs),
    meta: { right: true, label },
    sortUndefined: "last",
    cell: ({ row }) => <Num value={row.original[id]} kind="pct" colored right />,
  };
}

const boardColumns: ColumnDef<MarketBoardRow>[] = [
  {
    id: "symbol",
    accessorKey: "symbol",
    header: "Stock",
    meta: { phone: "title" },
    cell: ({ row }) => (
      <StockLink symbol={row.original.symbol} className="font-mono">
        {row.original.symbol}
      </StockLink>
    ),
  },
  { id: "sector", accessorFn: (r) => r.sector ?? "", header: "Sector", meta: { phone: "subtitle", label: "Sector" } },
  {
    id: "change_pct",
    accessorFn: (r) => r.change_pct,
    header: H("Today", HELP.today),
    meta: { right: true, label: "Today" },
    cell: ({ row }) => <Num value={row.original.change_pct} kind="pct" colored right />,
  },
  rsColumn("rs_5", "1w vs Nifty"),
  rsColumn("rs_21", "1m vs Nifty"),
  rsColumn("rs_63", "3m vs Nifty"),
];

function SectorChips({ options, value, onChange }: { options: string[]; value: string | null; onChange: (s: string | null) => void }) {
  if (options.length === 0) return null;
  return (
    <div className="mb-3 flex flex-wrap gap-2" role="group" aria-label="Sector filter">
      <Chip active={value === null} onClick={() => onChange(null)}>
        All sectors
      </Chip>
      {options.map((s) => (
        <Chip key={s} active={value === s} onClick={() => onChange(value === s ? null : s)}>
          {s}
        </Chip>
      ))}
    </div>
  );
}

function LeadersSection() {
  const { data, error, isLoading } = useApi<HomeSnapshotBoards>("/home");
  const [sector, setSector] = useState<string | null>(null);
  const options = useMemo(
    () => [...new Set([...(data?.leaders ?? []), ...(data?.laggards ?? [])].map((r) => r.sector).filter((s): s is string => !!s))].sort(),
    [data],
  );
  const pick = (rows: MarketBoardRow[] | undefined) => (rows ?? []).filter((r) => !sector || r.sector === sector);
  if (error) return <p className="text-danger">{error.message}</p>;
  return (
    <div>
      <p className="mt-0 text-sm text-muted-foreground">
        The 15 strongest and 15 weakest stocks of the NSE universe by one-month move against the Nifty 500. Refreshed each evening.
      </p>
      <SectorChips options={options} value={sector} onChange={setSector} />
      <div className="grid gap-4 lg:grid-cols-2">
        {(["leaders", "laggards"] as const).map((k) => (
          <Card key={k}>
            <h2 className="mt-0 font-display text-xl">{k === "leaders" ? "Leaders" : "Laggards"}</h2>
            <DataTable
              columns={boardColumns}
              data={pick(data?.[k])}
              loading={isLoading}
              getRowId={(r) => r.symbol}
              emptyTitle={sector ? "None in this sector" : "No data yet"}
              emptyHint={sector ? undefined : "The boards are filled each evening."}
            />
          </Card>
        ))}
      </div>
    </div>
  );
}

// ---- brokers -------------------------------------------------------------------------------------

const reportColumns: ColumnDef<ResearchReport>[] = [
  {
    id: "stock",
    accessorKey: "stock",
    header: "Stock",
    meta: { phone: "title" },
    cell: ({ row: { original: r } }) =>
      r.tracked && r.symbol ? <StockLink symbol={r.symbol}>{r.stock}</StockLink> : <span>{r.stock}</span>,
  },
  {
    id: "author",
    accessorKey: "author",
    header: "Broker",
    meta: { phone: "subtitle" },
    cell: ({ row: { original: r } }) =>
      r.url ? (
        <a href={r.url} target="_blank" rel="noreferrer">
          {r.author}
        </a>
      ) : (
        <span>{r.author}</span>
      ),
  },
  {
    id: "type",
    accessorKey: "type",
    header: "Call",
    cell: ({ row: { original: r } }) => <Badge variant={r.type === "Buy" ? "info" : "warning"}>{r.type}</Badge>,
  },
  {
    id: "target",
    accessorFn: (r) => r.target ?? undefined,
    header: H("Target", HELP.target),
    meta: { right: true, label: "Target" },
    sortUndefined: "last",
    cell: ({ row }) => <Num value={row.original.target} kind="inr" digits={2} />,
  },
  {
    id: "upside_pct",
    accessorFn: (r) => r.upside_pct ?? undefined,
    header: H("Upside", HELP.upside),
    meta: { right: true, label: "Upside" },
    sortUndefined: "last",
    // No "+": the source publishes a size, which for a Sell call points downwards.
    cell: ({ row: { original: r } }) => <span className="num">{r.upside_pct === null ? "—" : `${r.upside_pct.toFixed(2)}%`}</span>,
  },
  {
    id: "date",
    accessorKey: "date",
    header: "Date",
    cell: ({ row }) => <span className="num whitespace-nowrap">{row.original.date}</span>,
  },
];

function BrokersSection() {
  const [sector, setSector] = useState<string | null>(null);
  const all = useApi<ResearchReport[]>("/research/reports?limit=200"); // also gives the sector chips
  // a picked sector asks the server for that sector's latest 200, not just those in the overall latest 200
  const picked = useApi<ResearchReport[]>(
    sector ? `/research/reports?limit=200&sector=${encodeURIComponent(sector)}` : null,
  );
  const { data, error, isLoading } = sector ? picked : all;
  const options = useMemo(
    () => [...new Set((all.data ?? []).map((r) => r.sector).filter((s): s is string => !!s))].sort(),
    [all.data],
  );
  const shown = data ?? [];
  if (error) return <p className="text-danger">{error.message}</p>;
  return (
    <Card>
      <h2 className="mt-0 font-display text-xl">Broker reports</h2>
      <p className="mt-0 text-sm text-muted-foreground">
        The latest Buy and Sell calls from brokers, collected once a day from{" "}
        <a href="https://trendlyne.com/research-reports/all/" target="_blank" rel="noreferrer">
          Trendlyne
        </a>
        . These are other people&apos;s opinions, not signals from this app.
      </p>
      <SectorChips options={options} value={sector} onChange={setSector} />
      <DataTable
        columns={reportColumns}
        data={shown}
        loading={isLoading}
        getRowId={(r) => `${r.source}:${r.report_id}`}
        emptyTitle={sector ? "No reports in this sector." : "No reports yet."}
        emptyHint={sector ? undefined : "They arrive with the daily research-report job."}
      />
    </Card>
  );
}

// ---- page ----------------------------------------------------------------------------------------

/** Today's market reading (moved here from Home, N056). */
function RegimeSection() {
  const { data, isPending } = useApi<{ regime: Regime | null }>("/home");
  return <RegimeStrip regime={data?.regime} loading={isPending} />;
}

export default function Markets() {
  const phone = useIsPhone();
  const [tab, setTab] = useState("sectors");
  return (
    <div className="space-y-4">
      <h1 className="mb-0 font-display">Markets</h1>
      {phone ? (
        <Tabs value={tab} onValueChange={setTab}>
          <TabsList className="overflow-x-auto">
            <TabsTrigger value="sectors">Sectors</TabsTrigger>
            <TabsTrigger value="leaders">Leaders</TabsTrigger>
            <TabsTrigger value="brokers">Brokers</TabsTrigger>
            <TabsTrigger value="macro">Macro</TabsTrigger>
          </TabsList>
          <TabsContent value="sectors">
            <SectorsSection />
          </TabsContent>
          <TabsContent value="leaders">
            <LeadersSection />
          </TabsContent>
          <TabsContent value="brokers">
            <BrokersSection />
          </TabsContent>
          <TabsContent value="macro">
            <RegimeSection />
            <MacroStrip />
          </TabsContent>
        </Tabs>
      ) : (
        <>
          <RegimeSection />
          <MacroStrip />
          <SectorsSection />
          <LeadersSection />
          <BrokersSection />
        </>
      )}
      <p className="disclaimer">
        {DISCLAIMER}
      </p>
    </div>
  );
}
