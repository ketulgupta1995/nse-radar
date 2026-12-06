import type { ColumnDef } from "@tanstack/react-table";
import { StockLink } from "@/components/stock/peek";
import { Search } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { ApiError, api } from "../api/client";
import type { Idea, IdeasPage, SignalGroup, SignalsSummary } from "../api/types";
import Explain from "../components/Explain";
import Num from "../components/Num";
import { BEST_WORST, R, StatusPill, ideaStatus, seenLabel } from "../components/track/IdeaPanel";
import { Badge } from "@/components/ui/badge";
import { PlanBar } from "@/components/ui/plan-bar";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { DataTable } from "@/components/ui/data-table";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { shortDay, todayIso } from "@/lib/dates";
import { cn } from "@/lib/utils";

const EMPTY = "Nothing logged yet. New ideas are recorded each evening after the screens run.";
const R_HELP = "Result in units of risk. +1R means you gained as much as you risked at the stop.";
const PER_PAGE = 50;

const TABS = [
  ["open", "Open"],
  ["pending", "Pending entry"],
  ["closed", "Closed"],
  ["all", "All"],
] as const;
const RANGES = [
  ["7", "7 days"],
  ["30", "30 days"],
  ["90", "90 days"],
  ["0", "All time"],
] as const;

function daysBefore(iso: string, n: number): string {
  const d = new Date(`${iso}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() - n);
  return d.toISOString().slice(0, 10);
}

function FromChips({ idea }: { idea: Idea }) {
  const labels = [...new Set(idea.seen.map(seenLabel))];
  const extra = labels.length - 2;
  return (
    <span className="inline-flex items-center gap-1">
      {labels.slice(0, 2).map((l) => (
        <Badge key={l} className="font-normal text-foreground">{l}</Badge>
      ))}
      {extra > 0 && <Badge className="bg-transparent font-normal" title={labels.slice(2).join(", ")}>+{extra}</Badge>}
    </span>
  );
}

function reasonText(r: unknown): string {
  return typeof r === "string" ? r : JSON.stringify(r);
}

function Why({ idea }: { idea: Idea }) {
  if (idea.reasons.length === 0) return <span className="text-muted-foreground">—</span>;
  const text = idea.reasons.map(reasonText);
  return (
    <ul className="m-0 flex max-w-sm list-none md:min-w-56 flex-col gap-0.5 p-0 py-1.5 text-xs leading-snug" title={text.join("\n")}>
      {text.map((t, i) => <li key={i}>{t}</li>)}
    </ul>
  );
}

const price = (v: number | null | undefined) => <Num value={v} kind="inr" digits={2} />;

/** Stop ── bar ── Target, with entry and today's price underneath. */
function Plan({ idea }: { idea: Idea }) {
  const entered = ideaStatus(idea) !== "pending";
  const cur = entered ? idea.current_price : null;
  return (
    <div className="flex flex-col gap-1 py-1.5 text-xs">
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1 md:flex-nowrap md:whitespace-nowrap">
        <span className="neg" title="Stop">{price(idea.planned_stop)}</span>
        {entered ? (
          <PlanBar compact className="w-20 shrink-0" stop={idea.planned_stop} target={idea.planned_target} entry={idea.planned_entry} current={cur} />
        ) : (
          <span className="h-px w-20 shrink-0 border-t border-dashed border-border" aria-hidden />
        )}
        <span className="pos" title="Target">{price(idea.planned_target)}</span>
      </div>
      <div className="text-muted-foreground md:whitespace-nowrap">
        Entry <span className="text-foreground">{price(idea.planned_entry)}</span>
        {" · "}
        {entered ? <>Now <span className="font-medium text-foreground">{price(cur)}</span></> : "not entered yet"}
      </div>
    </div>
  );
}

function isTyping(t: EventTarget | null): boolean {
  return t instanceof HTMLElement && (t.isContentEditable || ["INPUT", "SELECT", "TEXTAREA"].includes(t.tagName));
}

function LoggedIdeas({ screens }: { screens: SignalGroup[] }) {
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") ?? "open";
  const q = params.get("q") ?? "";
  const source = params.get("source") ?? "";
  const screenId = params.get("screen") ?? "";
  const range = params.get("range") ?? "90";
  const page = Number(params.get("page") ?? "0") || 0;

  const [qInput, setQInput] = useState(q);
  const [data, setData] = useState<IdeasPage | null>(null);
  const [error, setError] = useState<string | null>(null);

  const update = (patch: Record<string, string>, keepPage = false) => {
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        for (const [k, v] of Object.entries(patch)) {
          if (v === "") next.delete(k);
          else next.set(k, v);
        }
        if (!keepPage) next.delete("page");
        return next;
      },
      { replace: true },
    );
  };

  // debounce the search box into the URL
  useEffect(() => {
    if (qInput === q) return;
    const t = setTimeout(() => update({ q: qInput.trim() }), 250);
    return () => clearTimeout(t);
  }, [qInput]);

  useEffect(() => {
    const p = new URLSearchParams();
    if (tab !== "all") p.set("status", tab);
    if (source) p.set("source", source);
    if (screenId) p.set("strategy_id", screenId);
    if (q) p.set("q", q);
    if (range !== "0") p.set("since", daysBefore(todayIso(), Number(range)));
    p.set("limit", String(PER_PAGE));
    p.set("offset", String(page * PER_PAGE));
    let live = true;
    api
      .get<IdeasPage>(`/signals/ideas?${p.toString()}`)
      .then((d) => {
        if (!live) return;
        setData(d);
      })
      .catch((e) => live && setError(e instanceof ApiError ? e.message : String(e)));
    return () => {
      live = false;
    };
  }, [tab, source, screenId, q, range, page]);

  const rows = useMemo(() => data?.rows ?? [], [data]);

  // keyboard: / searches, Esc leaves the search box
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (isTyping(e.target)) {
        if (e.key === "Escape" && e.target instanceof HTMLElement) e.target.blur();
        return;
      }
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.key === "/") {
        e.preventDefault();
        document.getElementById("idea-search")?.focus();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);

  const closedTab = tab === "closed";
  const columns = useMemo<ColumnDef<Idea>[]>(
    () => [
      {
        id: "symbol",
        header: "Stock",
        meta: { phone: "title" },
        accessorFn: (i) => i.symbol,
        cell: ({ row }) => (
          <div className="py-1.5">
            <StockLink symbol={row.original.symbol} className="font-mono font-medium">{row.original.symbol}</StockLink>
            <div className="max-w-44 truncate text-xs text-muted-foreground">{row.original.name ?? ""}</div>
          </div>
        ),
      },
      {
        id: "logged",
        header: "Logged",
        accessorFn: (i) => i.first_as_of,
        cell: ({ row }) => {
          const days = new Set(row.original.seen.map((s) => s.as_of)).size;
          return (
            <div>
              <div className="num">{shortDay(row.original.first_as_of)}</div>
              {days > 1 && <div className="text-xs text-muted-foreground">+{days - 1} more day{days > 2 ? "s" : ""}</div>}
            </div>
          );
        },
      },
      { id: "from", header: "From", enableSorting: false, cell: ({ row }) => <FromChips idea={row.original} /> },
      {
        id: "status",
        header: "Status",
        accessorFn: (i) => (closedTab ? (i.outcome?.exit_date ?? "") : ideaStatus(i)),
        cell: ({ row }) => {
          const o = row.original.outcome;
          return (
            <div className="flex flex-col items-start gap-0.5">
              <StatusPill status={ideaStatus(row.original)} />
              {o?.status === "closed" && (
                <span className="whitespace-nowrap text-xs text-muted-foreground">
                  {o.exit_reason ?? "Ended"} <span className="num">{shortDay(o.exit_date)}</span>
                </span>
              )}
            </div>
          );
        },
      },
      {
        id: "plan",
        header: () => <>Plan<Explain text="Stop (red) on the left, target (green) on the right. On the bar the thin tick is the entry price and the marker is today's price. Entry and today's price are listed underneath." /></>,
        enableSorting: false,
        meta: { label: "Plan" },
        cell: ({ row }) => <Plan idea={row.original} />,
      },
      {
        id: "return",
        header: () => <>Return<Explain text={`${closedTab ? "% gain or loss when the idea ended, after costs." : "% gain or loss so far, valued at the last close, after costs."} Below it: ${R_HELP}`} /></>,
        meta: { right: true, label: "Return" },
        sortUndefined: "last",
        accessorFn: (i) => i.outcome?.return_pct ?? undefined,
        cell: ({ row }) => (
          <div>
            <Num value={row.original.outcome?.return_pct} kind="pct" colored />
            {row.original.outcome?.r_multiple != null && <div className="text-xs"><R value={row.original.outcome.r_multiple} /></div>}
          </div>
        ),
      },
      {
        id: "best",
        header: () => <>Best<Explain text={BEST_WORST} /></>,
        meta: { right: true, label: "Best point" },
        sortUndefined: "last",
        accessorFn: (i) => i.outcome?.mfe_r ?? undefined,
        cell: ({ row }) => <R value={row.original.outcome?.mfe_r} />,
      },
      {
        id: "worst",
        header: "Worst",
        meta: { right: true, label: "Worst point" },
        sortUndefined: "last",
        accessorFn: (i) => i.outcome?.mae_r ?? undefined,
        cell: ({ row }) => <R value={row.original.outcome?.mae_r} />,
      },
      { id: "why", header: "Why it was picked", enableSorting: false, cell: ({ row }) => <Why idea={row.original} /> },
    ],
    [closedTab],
  );

  if (error) return <p className="neg">{error}</p>;

  const counts = data?.counts;
  const tabCount = (k: string) =>
    !counts ? null : k === "all" ? counts.open + counts.pending + counts.closed + counts.no_data : counts[k as keyof typeof counts];
  const total = data?.total ?? 0;
  const pages = Math.max(1, Math.ceil(total / PER_PAGE));

  return (
    <Card>

      <div role="tablist" aria-label="Idea status" className="flex flex-wrap gap-1 border-b border-border">
        {TABS.map(([k, label]) => (
          <button
            key={k}
            role="tab"
            type="button"
            aria-selected={tab === k}
            onClick={() => update({ tab: k === "open" ? "" : k })}
            className={cn(
              "-mb-px flex cursor-pointer items-center gap-2 border-0 border-b-2 border-transparent bg-transparent px-3 py-2 text-sm text-muted-foreground hover:text-foreground",
              tab === k && "border-accent text-foreground",
            )}
          >
            {label}
            <span className={cn("num rounded-full bg-muted px-1.5 text-xs", tab === k && "bg-accent/15 text-accent")}>{tabCount(k) ?? "…"}</span>
          </button>
        ))}
      </div>

      <div className="flex flex-wrap items-center gap-3 py-3">
        <label className="relative w-full md:w-auto">
          <Search size={14} className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-muted-foreground" aria-hidden />
          <Input
            id="idea-search"
            type="search"
            value={qInput}
            onChange={(e) => setQInput(e.target.value)}
            placeholder="Find a stock, e.g. TCS"
            aria-label="Find a stock"
            className="w-full pl-8 md:w-64"
          />
        </label>
        <label className="flex items-center gap-2 text-muted-foreground">
          Source
          <Select value={source} onChange={(e) => update(e.target.value === "shortlist" ? { source: e.target.value, screen: "" } : { source: e.target.value })}>
            <option value="">All</option>
            <option value="strategy">Strategies</option>
            <option value="shortlist">Shortlist</option>
          </Select>
        </label>
        <label className="flex items-center gap-2 text-muted-foreground">
          Screen
          <Select value={screenId} onChange={(e) => update({ screen: e.target.value })}>
            <option value="">All</option>
            {screens.map((g) => <option key={g.key} value={g.key.replace("strategy:", "")}>{g.label}</option>)}
          </Select>
        </label>
        <div role="group" aria-label="Logged within" className="inline-flex overflow-hidden rounded-control border border-border">
          {RANGES.map(([v, label]) => (
            <button
              key={v}
              type="button"
              aria-pressed={range === v}
              onClick={() => update({ range: v === "90" ? "" : v })}
              className={cn(
                "cursor-pointer border-0 border-r border-border bg-transparent px-2.5 py-1 text-sm text-muted-foreground last:border-r-0 hover:bg-muted",
                range === v && "bg-accent/15 font-medium text-accent",
              )}
            >
              {label}
            </button>
          ))}
        </div>
        <span className="flex-1" />
        <span className="text-xs text-muted-foreground">{data ? `${total} idea${total === 1 ? "" : "s"} in this view` : ""}</span>
      </div>

      <DataTable
        columns={columns}
        data={rows}
        loading={!data}
        getRowId={(i) => String(i.id)}
        emptyTitle="No ideas match these filters. Try a longer date range or clear the search."
      />
      <div className="flex flex-wrap items-center justify-between gap-2 pt-3 text-xs text-muted-foreground">
        <span>{total ? `Showing ${page * PER_PAGE + 1}–${Math.min(total, (page + 1) * PER_PAGE)} of ${total}` : ""}</span>
        <span>
          <kbd className="num rounded border border-border px-1">/</kbd> search
        </span>
        <span className="flex items-center gap-2">
          <Button variant="outline" size="sm" disabled={page === 0} onClick={() => update({ page: String(page - 1) }, true)}>Previous</Button>
          Page {page + 1} of {pages}
          <Button variant="outline" size="sm" disabled={page >= pages - 1} onClick={() => update({ page: String(page + 1) }, true)}>Next</Button>
        </span>
      </div>
    </Card>
  );
}

export default function Ideas() {
  const [summary, setSummary] = useState<SignalsSummary | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.get<SignalsSummary>("/signals/summary").then(setSummary).catch((e) => setError(e instanceof ApiError ? e.message : String(e)));
  }, []);

  return (
    <div>
      <h1>Logged ideas</h1>
      <p className="muted">
        Every idea the screens and shortlist picked, with its plan and how it is doing. See <Link to="/track-record">Track record</Link> for the overall numbers.
      </p>
      {error ? (
        <p className="neg">{error}</p>
      ) : !summary ? (
        <Skeleton className="h-40" />
      ) : summary.n_signals === 0 ? (
        <EmptyState title={EMPTY} />
      ) : (
        <LoggedIdeas screens={summary.groups.filter((g) => g.kind === "strategy")} />
      )}
    </div>
  );
}
