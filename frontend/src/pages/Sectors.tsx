import type { ColumnDef } from "@tanstack/react-table";
import { StockLink } from "@/components/stock/peek";
import { LineSeries, createChart } from "lightweight-charts";
import type { Time } from "lightweight-charts";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ApiError, api } from "../api/client";
import type { SectorDetail, SectorList, SectorMember, SectorRange, SectorRow } from "../api/types";
import Explain from "../components/Explain";
import Num from "../components/Num";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { DataTable } from "@/components/ui/data-table";
import { EmptyState } from "@/components/ui/empty-state";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";

const RANGES: { key: SectorRange; label: string; words: string }[] = [
  { key: "d1", label: "Today", words: "today" },
  { key: "w1", label: "1W", words: "over the last week" },
  { key: "m1", label: "1M", words: "over the last month" },
  { key: "m3", label: "3M", words: "over the last 3 months" },
];

const HELP = {
  vs: "How much the sector's middle stock moved compared with the middle stock of the whole market, in percentage points. Green: the sector is beating the market. Red: it is lagging.",
  rank: "Where the sector stands among all sectors for the chosen period. 1 is the strongest.",
  breadth: "The share of the sector's stocks trading above their own 50-day average. High means the strength is broad, not just a few stocks.",
  themes: "Narrow groups of similar companies (NSE's 'basic industries') with 5 or more stocks, where the middle stock beat the market today. Beat shows how many of its stocks did.",
  history: "The sector's rank among all sectors by its last month's move, at the end of each of the last 10 weeks. Up the chart is better; 1 is the strongest.",
  ret: "How much the stock rose or fell over the period.",
  rs: "How much the stock beat the market's middle stock over 3 months, in percentage points.",
  above50: "Whether the stock's latest close is above its average close of the last 50 days, a quick read on its trend.",
  pe: "Price divided by yearly earnings, from NSE. A lower number means cheaper per rupee of profit; compare within a sector.",
};

const H = (label: string, help: string) => () => (
  <>
    {label}
    <Explain text={help} />
  </>
);

const DISCLAIMER = "Educational, rules-based output from public data. Not investment advice.";

function css(name: string, fallback: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback;
}

function RankChart({ history }: { history: { date: string; rank: number }[] }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el || history.length === 0) return;
    const grid = css("--border", "#dde1e8");
    const chart = createChart(el, {
      layout: { background: { color: "transparent" }, textColor: css("--text", "#1d2330") },
      grid: { vertLines: { color: grid }, horzLines: { color: grid } },
      rightPriceScale: { borderColor: grid, invertScale: true },
      timeScale: { borderColor: grid },
      height: 180,
      width: el.clientWidth,
    });
    const line = chart.addSeries(LineSeries, { color: css("--accent", "#2a5bd7"), lineWidth: 2, priceLineVisible: false, title: "Rank" });
    line.setData(history.map((p) => ({ time: p.date as Time, value: p.rank })));
    chart.timeScale().fitContent();
    return () => chart.remove();
  }, [history]);
  return <div ref={ref} aria-label="Rank history chart" className="w-full" />;
}

function RangeToggle({ value, onChange }: { value: SectorRange; onChange: (r: SectorRange) => void }) {
  return (
    <div role="group" aria-label="Period" className="inline-flex overflow-hidden rounded-md border border-border">
      {RANGES.map((r) => (
        <button
          key={r.key}
          type="button"
          aria-pressed={value === r.key}
          onClick={() => onChange(r.key)}
          className={cn("px-3 py-1.5 text-sm", value === r.key ? "bg-accent text-white" : "bg-card text-foreground")}
        >
          {r.label}
        </button>
      ))}
    </div>
  );
}

function SectorBars({ sectors, range }: { sectors: SectorRow[]; range: SectorRange }) {
  const max = Math.max(0.01, ...sectors.map((s) => Math.abs(s.vs_market[range] ?? 0)));
  return (
    <ol className="m-0 list-none p-0" aria-label="Sectors">
      {sectors.map((s) => {
        const v = s.vs_market[range];
        const pct = v === null ? 0 : (Math.abs(v) / max) * 100;
        return (
          <li key={s.name} className="grid grid-cols-[2rem_minmax(0,1fr)] items-center gap-x-2 gap-y-1 border-b border-border py-2 sm:grid-cols-[2rem_14rem_minmax(0,1fr)_5rem_6rem]">
            <span className="text-sm text-muted-foreground" title="Rank">
              {s.rank[range] ?? "—"}
            </span>
            <Link to={`/sectors/${encodeURIComponent(s.name)}`} className="truncate font-medium">
              {s.name} <span className="text-xs text-muted-foreground">({s.n})</span>
            </Link>
            <div className="col-span-2 flex h-4 items-center sm:col-span-1">
              <div className="relative h-3 w-full rounded bg-muted">
                <div className="absolute left-1/2 top-0 h-3 w-px bg-border" />
                {v !== null && (
                  <div
                    data-testid="bar"
                    className={cn("absolute top-0 h-3 rounded", v >= 0 ? "bg-pos" : "bg-neg")}
                    style={v >= 0 ? { left: "50%", width: `${pct / 2}%` } : { right: "50%", width: `${pct / 2}%` }}
                  />
                )}
              </div>
            </div>
            <span className="text-right text-sm">
              <Num value={v} kind="pct" colored right />
              <span className="sr-only"> vs market</span>
            </span>
            <span className="col-span-2 text-sm text-muted-foreground sm:col-span-1 sm:text-right">
              {s.breadth === null ? "—" : `${s.breadth.toFixed(0)}% above 50-day`}
            </span>
          </li>
        );
      })}
    </ol>
  );
}

function Overview() {
  const [range, setRange] = useState<SectorRange>("d1");
  const [data, setData] = useState<SectorList | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    api
      .get<SectorList>(`/sectors?range=${range}`)
      .then((d) => live && setData(d))
      .catch((e) => live && setError(e instanceof ApiError ? e.message : String(e)));
    return () => {
      live = false;
    };
  }, [range]);

  if (error) return <p className="neg">{error}</p>;
  const words = RANGES.find((r) => r.key === range)?.words ?? "";
  const market = data?.market?.ret[range] ?? null;

  return (
    <div>
      <h1>Sectors</h1>
      <p className="muted">
        Which parts of the market are beating the rest. Each bar shows how far a sector's middle stock is ahead of (green) or behind (red) the market's middle stock {words}. Refreshed each evening.
      </p>
      <Card className="mb-4">
        <div className="mb-3 flex flex-wrap items-center gap-3">
          <RangeToggle value={range} onChange={setRange} />
          {data?.as_of && <span className="text-sm text-muted-foreground">As of {data.as_of}</span>}
          {market !== null && (
            <span className="text-sm text-muted-foreground">
              Market (middle stock): <Num value={market} kind="pct" colored />
            </span>
          )}
        </div>
        <div className="mb-1 hidden grid-cols-[2rem_14rem_minmax(0,1fr)_5rem_6rem] gap-x-2 text-xs text-muted-foreground sm:grid">
          <span>
            Rank
            <Explain text={HELP.rank} />
          </span>
          <span>Sector (stocks)</span>
          <span />
          <span className="text-right">
            vs market
            <Explain text={HELP.vs} />
          </span>
          <span className="text-right">
            Breadth
            <Explain text={HELP.breadth} />
          </span>
        </div>
        {!data ? (
          <Skeleton className="h-40 w-full" />
        ) : data.sectors.length === 0 ? (
          <EmptyState title="No sector data yet">The sector map is filled each evening after the prices arrive.</EmptyState>
        ) : (
          <SectorBars sectors={data.sectors} range={range} />
        )}
      </Card>
      {data && data.themes.length > 0 && (
        <Card className="mb-4">
          <h2 className="mt-0 text-base">
            Themes today
            <Explain text={HELP.themes} />
          </h2>
          <div className="flex flex-wrap gap-2">
            {data.themes.map((t) => (
              <Badge key={t.name} variant="info" title={t.sector ?? undefined}>
                {t.name} · {t.beat} of {t.n} beat the market · <Num value={t.pct} kind="pct" />
              </Badge>
            ))}
          </div>
        </Card>
      )}
      <p className="disclaimer">{DISCLAIMER}</p>
    </div>
  );
}

function Detail({ name }: { name: string }) {
  const [data, setData] = useState<SectorDetail | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .get<SectorDetail>(`/sectors/${encodeURIComponent(name)}`)
      .then(setData)
      .catch((e) => setError(e instanceof ApiError ? e.message : String(e)));
  }, [name]);

  const columns = useMemo<ColumnDef<SectorMember>[]>(() => {
    const pct = (id: keyof SectorMember, label: string): ColumnDef<SectorMember> => ({
      id,
      accessorFn: (r) => r[id] as number | null,
      header: H(label, HELP.ret),
      meta: { right: true, label },
      cell: ({ row }) => <Num value={row.original[id] as number | null} kind="pct" colored right />,
    });
    return [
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
      { id: "name", accessorKey: "name", header: "Name", meta: { phone: "subtitle" } },
      pct("ret1", "Today"),
      pct("ret5", "1W"),
      pct("ret21", "1M"),
      pct("ret63", "3M"),
      {
        id: "rs63",
        accessorKey: "rs63",
        header: H("vs market (3M)", HELP.rs),
        meta: { right: true, label: "vs market (3M)" },
        cell: ({ row }) => <Num value={row.original.rs63} kind="pct" digits={1} colored right />,
      },
      {
        id: "above50",
        accessorFn: (r) => (r.above50 ? 1 : 0),
        header: H("Above 50-day", HELP.above50),
        meta: { label: "Above 50-day" },
        cell: ({ row }) => (row.original.above50 ? "Yes" : "No"),
      },
      {
        id: "pe",
        accessorKey: "pe",
        header: H("P/E", HELP.pe),
        meta: { right: true, label: "P/E" },
        cell: ({ row }) => <Num value={row.original.pe} digits={1} right />,
      },
    ];
  }, []);

  if (error) return <p className="neg">{error}</p>;
  const s = data?.sector;
  return (
    <div>
      <p>
        <Link to="/sectors">← All sectors</Link>
      </p>
      <h1>{name}</h1>
      <p className="muted">
        {s ? `${s.n} stocks. Today it ranks ${s.rank.d1 ?? "—"} of the sectors; over 3 months ${s.rank.m3 ?? "—"}.` : "Loading…"}
        {data?.as_of && <> As of {data.as_of}.</>}
      </p>
      <Card className="mb-4">
        <h2 className="mt-0 text-base">
          Rank over the last 10 weeks
          <Explain text={HELP.history} />
        </h2>
        {s ? <RankChart history={s.rank_history} /> : <Skeleton className="h-40 w-full" />}
      </Card>
      <Card className="mb-4">
        <DataTable
          columns={columns}
          data={data?.members ?? []}
          loading={!data}
          getRowId={(r) => r.symbol}
          emptyTitle="No stocks"
          emptyHint="This sector has no stocks with prices yet."
        />
      </Card>
      <p className="disclaimer">{DISCLAIMER}</p>
    </div>
  );
}

export default function Sectors() {
  const { name } = useParams();
  return name ? <Detail name={name} /> : <Overview />;
}
