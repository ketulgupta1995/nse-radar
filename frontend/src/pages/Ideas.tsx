import type { ColumnDef } from "@tanstack/react-table";
import { useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import type { IdeaRow, IdeasList, StrategyStyle } from "@/api/types";
import Explain from "@/components/Explain";
import Num from "@/components/Num";
import IdeasHistory from "@/components/ideas/IdeasHistory";
import ReportCard from "@/components/strategies/ReportCard";
import { StockLink, usePeek } from "@/components/stock/peek";
import IdeaBuyActions, { useLadderStage } from "@/components/trades/PaperBuy";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { Chip } from "@/components/ui/chip";
import { DataTable } from "@/components/ui/data-table";
import { PlanBar } from "@/components/ui/plan-bar";
import { EARLY_DAYS_N } from "@/components/ui/track-record";
import { useApi } from "@/lib/query";

const STYLES: StrategyStyle[] = ["quality", "trend", "breakout", "pullback", "dip", "pattern", "custom"];
const STYLE_LABEL: Record<StrategyStyle, string> = {
  quality: "Quality",
  trend: "Trend",
  breakout: "Breakout",
  pullback: "Pullback",
  dip: "Dip",
  pattern: "Pattern",
  custom: "Custom",
};
const STYLE_HELP: Record<StrategyStyle, string> = {
  quality: "Strong, profitable companies bought when they look healthy.",
  trend: "Stocks already rising steadily, held while the trend lasts.",
  breakout: "Stocks pushing above a recent high.",
  pullback: "Rising stocks that dipped a little, bought on the dip.",
  dip: "Sharp short-term falls, bought for a quick bounce.",
  pattern: "Chart patterns such as tight bases.",
  custom: "Strategies you wrote yourself.",
};

const HELP = {
  agree: "How many switched-on strategies flagged this stock today. More agreeing strategies means a stronger case, not a guarantee.",
  strategies: "The strategies whose buy rule matched this stock at the latest close.",
  plan: "Stop (red, left) is where the idea is wrong, target (green, right) is the profit goal. The tall line is today's price. The plan comes from the flagging strategy with the best record.",
  sector: "The stock's sector and where it ranks on 1-month strength against the other sectors (1 is strongest).",
  record: "How the flagging strategies' real signals have ended so far, all together. Under 20 trades is too few to trust.",
  card: "What the best-record flagging strategy did in its latest backtest and what its live ideas have done since it went live. Tap the ⓘ for the full card.",
  fit: "Whether the market's mood today (trending, choppy or falling) suits at least one of these strategies' styles.",
};

const H = (label: string, help: string) => () => (
  <>
    {label}
    <Explain text={help} />
  </>
);

function Strategies({ row }: { row: IdeaRow }) {
  if (row.state === "forming") {
    return (
      <Badge variant="info" title="A tight base near its highs, waiting for a breakout. No strategy has flagged it yet.">
        Forming
      </Badge>
    );
  }
  return (
    <span className="flex flex-wrap gap-1">
      {row.strategies.map((s) => (
        <Badge key={s.id} title={`${STYLE_LABEL[s.style]} strategy`}>
          {s.name}
        </Badge>
      ))}
    </span>
  );
}

function Plan({ row }: { row: IdeaRow }) {
  const stage = useLadderStage();
  const p = row.plan;
  if (!p) return <span className="text-muted-foreground">—</span>;
  return (
    <span className="flex flex-col gap-1 py-1 text-xs">
      <PlanBar compact className="w-28" stop={p.stop} entry={p.entry} target={p.target} current={row.last_close} />
      <span className="text-muted-foreground">
        <Num value={p.stop} kind="inr" digits={2} /> · <span className="text-foreground"><Num value={p.entry} kind="inr" digits={2} /></span> ·{" "}
        <Num value={p.target} kind="inr" digits={2} />
        {row.state === "forming" && row.dist_pct != null ? (
          <>
            {" "}
            (buy above the trigger, <Num value={row.dist_pct} kind="pct" /> away)
          </>
        ) : null}
      </span>
      {row.state === "flagged" && <IdeaBuyActions symbol={row.symbol} plan={p} strategyId={row.best_strategy_id} held={row.held ?? null} stage={stage} />}
    </span>
  );
}

function Record({ row }: { row: IdeaRow }) {
  const { n, win_rate } = row.live;
  if (!n) return <span className="text-muted-foreground">No trades yet · early days</span>;
  const early = n < EARLY_DAYS_N;
  return (
    <span className={early ? "text-muted-foreground" : undefined}>
      Won <Num value={win_rate} kind="pct" digits={0} /> of {n}
      {early ? " · early days" : ""}
    </span>
  );
}

const sortAgree = (a: IdeaRow, b: IdeaRow) => a.agree_count - b.agree_count;

const isStyle = (v: string | null): v is StrategyStyle => STYLES.includes(v as StrategyStyle);

/** Sets or clears URL params, keeping the rest (the History filters and `?peek=` live there too). */
function useParam() {
  const [params, setParams] = useSearchParams();
  const set = (key: string, value: string) =>
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        if (value) next.set(key, value);
        else next.delete(key);
        return next;
      },
      { replace: true },
    );
  return [params, set] as const;
}

function Flagged() {
  // the style lives in the URL so links such as Home's "suits the market" chips (/ideas?style=trend) land filtered
  const [params, setParam] = useParam();
  const raw = params.get("style");
  const style: StrategyStyle | "" = isStyle(raw) ? raw : "";
  const setStyle = (s: StrategyStyle | "") => setParam("style", s);
  const agree2 = Number(params.get("min_agree") ?? "1") >= 2;
  const setAgree2 = (on: boolean) => setParam("min_agree", on ? "2" : "");
  const strategy = /^\d+$/.test(params.get("strategy") ?? "") ? params.get("strategy") : null;
  const [fitOnly, setFitOnly] = useState(false);
  const { open } = usePeek();

  const q = new URLSearchParams();
  if (style) q.set("style", style);
  if (agree2) q.set("min_agree", "2");
  if (strategy) q.set("strategy", strategy);
  const qs = q.toString();
  const { data, isLoading, error } = useApi<IdeasList>(`/ideas${qs ? `?${qs}` : ""}`);
  const rows = useMemo(() => (data?.rows ?? []).filter((r) => !fitOnly || r.regime_fit), [data, fitOnly]);

  const columns = useMemo<ColumnDef<IdeaRow>[]>(
    () => [
      {
        id: "symbol",
        header: "Stock",
        accessorFn: (r) => r.symbol,
        meta: { phone: "title" },
        cell: ({ row }) => (
          <div className="py-1">
            <StockLink symbol={row.original.symbol} className="font-mono font-medium" onClick={(e) => e.stopPropagation()}>
              {row.original.symbol}
            </StockLink>
            <div className="max-w-44 truncate text-xs text-muted-foreground">{row.original.name}</div>
          </div>
        ),
      },
      {
        id: "agree",
        header: H("Agree", HELP.agree),
        accessorFn: (r) => r.agree_count,
        sortingFn: (a, b) => sortAgree(a.original, b.original),
        meta: { right: true, phone: "subtitle", label: "Agree" },
        cell: ({ row }) =>
          row.original.state === "forming" ? (
            <span className="text-muted-foreground">—</span>
          ) : (
            <span className="font-display text-lg font-semibold">
              {row.original.agree_count}
              <span className="ml-1 text-xs font-normal text-muted-foreground">
                {row.original.agree_count === 1 ? "strategy" : "strategies"}
              </span>
            </span>
          ),
      },
      {
        id: "strategies",
        header: H("Strategies", HELP.strategies),
        enableSorting: false,
        cell: ({ row }) => <Strategies row={row.original} />,
      },
      { id: "plan", header: H("Plan", HELP.plan), enableSorting: false, cell: ({ row }) => <Plan row={row.original} /> },
      {
        id: "sector",
        header: H("Sector", HELP.sector),
        accessorFn: (r) => r.sector?.name ?? "",
        cell: ({ row }) => {
          const s = row.original.sector;
          if (!s) return <span className="text-muted-foreground">—</span>;
          return (
            <span className="text-sm">
              {s.name}
              {s.rank != null && s.of != null ? <span className="text-xs text-muted-foreground"> · #{s.rank} of {s.of}</span> : null}
            </span>
          );
        },
      },
      {
        id: "record",
        header: H("Record", HELP.record),
        accessorFn: (r) => r.live.win_rate ?? -1,
        meta: { label: "Record" },
        cell: ({ row }) => <Record row={row.original} />,
      },
      {
        id: "card",
        header: H("Report card", HELP.card),
        enableSorting: false,
        meta: { label: "Report card" },
        cell: ({ row }) => <ReportCard card={row.original.card} compact className="min-w-40 py-1" />,
      },
      {
        id: "fit",
        header: H("Suits market", HELP.fit),
        accessorFn: (r) => Number(r.regime_fit),
        meta: { label: "Suits market" },
        cell: ({ row }) => (row.original.regime_fit ? <Badge variant="success">Yes</Badge> : <span className="text-muted-foreground">No</span>),
      },
    ],
    [],
  );

  return (
    <Card>
      <div className="mb-3 flex flex-wrap items-center gap-2" role="group" aria-label="Filter ideas">
        <Chip active={style === ""} onClick={() => setStyle("")}>
          All styles
        </Chip>
        {STYLES.map((s) => (
          <Chip key={s} active={style === s} title={STYLE_HELP[s]} onClick={() => setStyle(style === s ? "" : s)}>
            {STYLE_LABEL[s]}
          </Chip>
        ))}
        <span className="mx-1 hidden h-5 w-px bg-border md:inline-block" aria-hidden />
        <Chip active={agree2} onClick={() => setAgree2(!agree2)}>
          2+ strategies agree
        </Chip>
        <Chip active={fitOnly} title={HELP.fit} onClick={() => setFitOnly(!fitOnly)}>
          Suits the market now
        </Chip>
        {strategy && (
          <Chip active title="Only stocks this strategy flagged. Click to show every strategy." onClick={() => setParam("strategy", "")}>
            One strategy ×
          </Chip>
        )}
        {data?.as_of && <span className="ml-auto text-xs text-muted-foreground">As of {data.as_of}</span>}
      </div>
      {error ? (
        <p className="neg" role="alert">{error.message}</p>
      ) : (
        <DataTable
          columns={columns}
          data={rows}
          loading={isLoading}
          getRowId={(r) => r.symbol}
          onRowClick={(r) => open(r.symbol)}
          emptyTitle="No stock matches these filters today"
          emptyHint="Ideas are refreshed each evening after the prices arrive. Try clearing a filter."
        />
      )}
    </Card>
  );
}

type Tab = "today" | "history";

export default function Ideas() {
  // `?view=history` opens the History tab, so other pages can link straight to it
  const [params, setParam] = useParam();
  const tab: Tab = params.get("view") === "history" ? "history" : "today";
  const setTab = (t: Tab) => setParam("view", t === "history" ? t : "");
  return (
    <div>
      <h1 className="font-display">Ideas</h1>
      <p className="muted">
        Every stock your switched-on strategies flagged at the latest close, one row per stock. Click a row for the full
        picture. Add your own rule on the <Link to="/strategies/new">New strategy</Link> page.
      </p>
      <div role="tablist" aria-label="Ideas view" className="mb-3 flex gap-1 border-b border-border">
        {(
          [
            ["today", "Today"],
            ["history", "History"],
          ] as const
        ).map(([k, label]) => (
          <button
            key={k}
            role="tab"
            type="button"
            aria-selected={tab === k}
            onClick={() => setTab(k)}
            className={`-mb-px cursor-pointer border-0 border-b-2 bg-transparent px-3 py-2 text-sm hover:text-foreground ${
              tab === k ? "border-accent text-foreground" : "border-transparent text-muted-foreground"
            }`}
          >
            {label}
          </button>
        ))}
      </div>
      {tab === "today" ? <Flagged /> : <IdeasHistory />}
      <p className="disclaimer">Educational, rules-based output from public data. Not investment advice.</p>
    </div>
  );
}
