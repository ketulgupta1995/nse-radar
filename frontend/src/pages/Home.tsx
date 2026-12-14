import { Link } from "react-router-dom";
import { RefreshCw, Star, X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { ApiError, api } from "../api/client";
import type { Alert, DashboardSince, HomeData, LeaderRow, PlanBuilt, PlanCard, Regime } from "../api/types";
import Explain from "../components/Explain";
import FirstRunPanel from "../components/FirstRunPanel";
import Num from "../components/Num";
import { notifyStatusChanged } from "../components/StatusIndicator";
import { StockLink, usePeek } from "@/components/stock/peek";
import IdeaBuyActions from "@/components/trades/PaperBuy";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader, CardTitle } from "@/components/ui/card";
import { Chip } from "@/components/ui/chip";
import { EmptyState } from "@/components/ui/empty-state";
import { PlanBar } from "@/components/ui/plan-bar";
import { Skeleton } from "@/components/ui/skeleton";
import { Tile } from "@/components/ui/tile";
import { toast } from "@/components/ui/toaster";
import { formatDay } from "../lib/dates";
import { invalidate, useApi } from "@/lib/query";
import { useIsPhone } from "../lib/useIsPhone";

const POLL_MS = 5_000;
const msg = (e: unknown) => (e instanceof ApiError ? e.message : String(e));

// ---- time of day ---------------------------------------------------------------------------------

/** Hour (0-23) on the Indian market clock, whatever the browser's time zone is. */
export function istHour(now: Date = new Date()): number {
  const h = new Intl.DateTimeFormat("en-GB", { hour: "2-digit", hourCycle: "h23", timeZone: "Asia/Kolkata" }).format(now);
  return Number(h);
}

/** From 18:00 until 09:00 India time the list is the evening plan; otherwise it is the day's check. */
export function isPlanTime(now: Date = new Date()): boolean {
  const h = istHour(now);
  return h >= 18 || h < 9;
}

// ---- "since you were away" (kept from the old Dashboard) -------------------------------------------

export function sinceCount(s: DashboardSince | null): number {
  if (!s) return 0;
  return (
    s.alerts.length +
    s.new_in_screens.reduce((n, x) => n + x.symbols.length, 0) +
    s.positions.length +
    s.announcements.length
  );
}

const DISMISS_KEY = "since-dismissed";
function readDismissed(): string | null {
  try {
    return localStorage.getItem(DISMISS_KEY);
  } catch {
    return null;
  }
}

/** Dismissing is remembered for this visit only: a new "last visit" time shows the banner again. */
export function SinceStrip({ since }: { since: DashboardSince | null }) {
  const [dismissed, setDismissed] = useState(readDismissed);
  if (!since || sinceCount(since) === 0 || dismissed === since.last_visit_at) return null;
  const moves = since.positions.filter((p) => p.change_pct_since_visit !== 0);
  const dismiss = () => {
    try {
      localStorage.setItem(DISMISS_KEY, since.last_visit_at);
    } catch {
      /* ignore */
    }
    setDismissed(since.last_visit_at);
  };
  return (
    <section className="mb-4 flex items-start justify-between gap-3 rounded-card border border-accent bg-card px-4 py-2.5" aria-label="Since you were away">
      <div className="min-w-0 break-words">
        <strong>Since you were away</strong> <span className="muted">(since {since.last_visit_at.slice(0, 16).replace("T", " ")})</span>
        <div>
          {since.alerts.length > 0 && (
            <details>
              <summary>{since.alerts.length} new alert{since.alerts.length === 1 ? "" : "s"}</summary>
              <ul>{since.alerts.map((a) => <li key={a.id}>{a.message}</li>)}</ul>
            </details>
          )}
          {since.new_in_screens.length > 0 && (
            <details>
              <summary>{since.new_in_screens.reduce((n, x) => n + x.symbols.length, 0)} new in strategies</summary>
              <ul>
                {since.new_in_screens.map((s) => (
                  <li key={s.screen}>
                    {s.screen}: {s.symbols.map((sym) => <StockLink key={sym} symbol={sym}>{sym} </StockLink>)}
                  </li>
                ))}
              </ul>
            </details>
          )}
          {moves.length > 0 && (
            <details>
              <summary>{moves.length} position move{moves.length === 1 ? "" : "s"}</summary>
              <ul>
                {moves.map((p, i) => (
                  <li key={`${p.symbol}-${i}`}>
                    <StockLink symbol={p.symbol}>{p.symbol}</StockLink>
                    {p.paper && <span className="text-muted-foreground"> (paper)</span>}{" "}
                    <Num value={p.change_pct_since_visit} kind="pct" colored />
                  </li>
                ))}
              </ul>
            </details>
          )}
          {since.announcements.length > 0 && (
            <details>
              <summary>{since.announcements.length} announcement{since.announcements.length === 1 ? "" : "s"}</summary>
              <ul>
                {since.announcements.map((a) => (
                  <li key={a.id}>
                    <StockLink symbol={a.symbol}>{a.symbol}</StockLink>: {a.headline}
                  </li>
                ))}
              </ul>
            </details>
          )}
        </div>
      </div>
      <Button variant="ghost" size="icon" aria-label="Dismiss" onClick={dismiss}>
        <X size={16} />
      </Button>
    </section>
  );
}

// ---- regime strip ----------------------------------------------------------------------------------

const REGIME_WORDS: Record<string, string> = { "trending up": "Trending up", choppy: "Choppy", falling: "Falling" };

export function RegimeStrip({ regime, loading }: { regime: Regime | null | undefined; loading: boolean }) {
  if (loading) {
    return (
      <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-4">
        {[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-[88px]" />)}
      </div>
    );
  }
  if (!regime) {
    return (
      <Card className="mb-4">
        <EmptyState title="The market read is not ready yet">It is worked out each evening, after prices arrive.</EmptyState>
      </Card>
    );
  }
  const word = regime.label ? REGIME_WORDS[regime.label] : "Not enough data yet";
  return (
    <section className="mb-4" aria-label="Market regime" data-testid="regime-strip">
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <h2 className="m-0 font-display text-2xl">Market: {word}</h2>
        {regime.high_fear && <Badge variant="warning">High fear</Badge>}
        <Explain text="A plain reading of the whole market today. Different kinds of ideas work in different markets, so it helps to know which one we are in." />
      </div>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Tile
          label="Nifty vs its 200-day average"
          value={regime.nifty_vs_200dma_pct}
          kind="pct"
          explain="How far the Nifty 50 index is above (+) or below (-) its average of the last 200 days. Above the average usually means a long-term uptrend."
        />
        <Tile
          label="Trendiness"
          value={regime.trendiness}
          digits={2}
          explain="From 0 to 1. Near 1 the market has been moving steadily one way. Near 0 it has gone up and down without getting anywhere (choppy). 0.3 or more counts as trending."
        />
        <Tile
          label="India VIX (fear gauge)"
          value={regime.vix}
          digits={1}
          explain="The market's fear gauge. Under 20 is calm. 20 or more means traders expect big swings."
        />
        <Tile
          label="Stocks above their 200-day average"
          value={regime.breadth_pct}
          kind="pct"
          explain="The share of Nifty 500 stocks trading above their own 200-day average. A high share means the rise is broad, not just a few big names."
        />
      </div>
      {regime.suits.length > 0 && (
        <p className="mb-0 mt-2 flex flex-wrap items-center gap-2 text-sm">
          <span className="text-muted-foreground">Suits:</span>
          {regime.suits.map((s) => (
            <Link key={s} to={`/ideas?style=${encodeURIComponent(s)}`} className="rounded-full border border-border bg-chip px-3 py-1 text-foreground no-underline hover:border-accent">
              {s}
            </Link>
          ))}
          <span className="text-muted-foreground">strategies</span>
          <Explain text="The kinds of strategy that tend to do best in this market. Tap one to see today's ideas of that kind." />
        </p>
      )}
    </section>
  );
}

// ---- plan / check -----------------------------------------------------------------------------------

async function toggleStar(card: PlanCard): Promise<void> {
  if (!card.on_watchlist) {
    await api.post("/watchlist", { symbol: card.symbol, plan: card.plan ? { entry: card.plan.entry, stop: card.plan.stop, target: card.plan.target } : undefined });
  }
  await api.patch(`/watchlist/${encodeURIComponent(card.symbol)}`, { starred: !card.starred });
  await Promise.all([invalidate("/home"), invalidate("/watchlist")]);
}

export function PlanCardView({ card, showChanges }: { card: PlanCard; showChanges: boolean }) {
  const { open } = usePeek();
  const star = async () => {
    try {
      await toggleStar(card);
      toast.success(card.starred ? `${card.symbol} un-starred` : `${card.symbol} starred for tomorrow`);
    } catch (e) {
      toast.error(msg(e));
    }
  };
  return (
    <li>
      <div
        className="cursor-pointer rounded-card border border-border bg-tile p-3 hover:border-accent"
        data-testid={`plan-card-${card.symbol}`}
        onClick={() => open(card.symbol)}
      >
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0">
            <StockLink symbol={card.symbol} onClick={(e) => e.stopPropagation()}>
              <strong className="font-mono">{card.symbol}</strong>
            </StockLink>{" "}
            <span className="text-sm text-muted-foreground">{card.name}</span>
          </div>
          <button
            type="button"
            className="inline-flex h-10 w-10 shrink-0 cursor-pointer items-center justify-center border-0 bg-transparent p-0 text-warning"
            aria-label={card.starred ? `Un-star ${card.symbol}` : `Star ${card.symbol} to act on tomorrow`}
            aria-pressed={card.starred}
            onClick={(e) => {
              e.stopPropagation();
              void star();
            }}
          >
            <Star size={20} fill={card.starred ? "currentColor" : "none"} />
          </button>
        </div>
        <div className="mb-2 flex flex-wrap items-center gap-2 text-sm">
          <span>
            {card.agree_count} {card.agree_count === 1 ? "strategy agrees" : "strategies agree"}
            <Explain text="How many of your switched-on strategies flag this stock today. More agreeing strategies means a stronger case." />
          </span>
          {card.sector && <Badge>{card.sector}</Badge>}
          {card.regime_fit ? (
            <Badge variant="success">Suits this market</Badge>
          ) : (
            <Badge>Not the usual fit now</Badge>
          )}
        </div>
        <PlanBar
          stop={card.plan?.stop}
          entry={card.plan?.entry}
          target={card.plan?.target}
          current={card.last_close}
          explain="The strategy's plan: sell if the price falls to the stop, aim for the target. The tall line is the latest price."
        />
        {card.plan && <IdeaBuyActions symbol={card.symbol} plan={card.plan} strategyId={card.strategy_id} />}
        {showChanges && card.changed.length > 0 && (
          <p className="mb-0 mt-2 text-sm text-warning" data-testid="changed-line">
            Changed: {card.changed.join(", ")}
          </p>
        )}
      </div>
    </li>
  );
}

export function PlanSection({ cards, loading, now }: { cards: PlanCard[]; loading: boolean; now?: Date }) {
  const planTime = isPlanTime(now);
  return (
    <Card className="min-w-0" data-testid="plan-section">
      <CardHeader>
        <CardTitle className="font-display text-2xl">{planTime ? "Plan for tomorrow" : "Today's check"}</CardTitle>
        <Explain
          text={
            planTime
              ? "Stocks to look at before the next market open: ones you starred, then today's best ideas. Star a stock to mark it as one to act on tomorrow."
              : "The same list as last evening. Anything that changed overnight, such as news, a results date or a big move, is flagged on the card."
          }
        />
      </CardHeader>
      <p className="disclaimer">Ideas to research, not advice.</p>
      {loading ? (
        <Skeleton className="h-32" />
      ) : cards.length === 0 ? (
        <EmptyState title="Nothing on the list yet">Star a stock, or wait for tonight's ideas to be worked out.</EmptyState>
      ) : (
        <ul className="m-0 grid list-none grid-cols-1 gap-3 p-0 md:grid-cols-2">
          {cards.map((c) => <PlanCardView key={c.symbol} card={c} showChanges={!planTime} />)}
        </ul>
      )}
    </Card>
  );
}

// ---- alert cards ------------------------------------------------------------------------------------

export function groupBySymbol(alerts: Alert[]): { symbol: string | null; alerts: Alert[] }[] {
  const groups = new Map<string | null, Alert[]>();
  for (const a of alerts) groups.set(a.symbol, [...(groups.get(a.symbol) ?? []), a]);
  return [...groups].map(([symbol, list]) => ({ symbol, alerts: list }));
}

async function markSeen(ids?: number[]): Promise<void> {
  try {
    await api.post("/alerts/seen", ids ? { ids } : undefined);
    await Promise.all([invalidate("/alerts"), invalidate("/home")]);
  } catch (e) {
    toast.error(msg(e));
  }
}

export function AlertCards({ alerts, loading }: { alerts: Alert[]; loading: boolean }) {
  const groups = useMemo(() => groupBySymbol(alerts), [alerts]);
  return (
    <Card className="min-w-0" data-testid="alerts-section">
      <CardHeader>
        <CardTitle className="font-display text-2xl">New alerts</CardTitle>
        {alerts.length > 0 && (
          <Button variant="outline" size="sm" onClick={() => void markSeen()}>Mark all seen</Button>
        )}
      </CardHeader>
      {loading ? (
        <Skeleton className="h-20" />
      ) : groups.length === 0 ? (
        <EmptyState title="Nothing needs your attention." />
      ) : (
        <ul className="m-0 flex list-none flex-col gap-3 p-0">
          {groups.map((g) => (
            <li key={g.symbol ?? "general"} className="rounded-card border border-border bg-tile p-3" data-testid="alert-card">
              <div className="mb-1 flex items-center justify-between gap-2">
                {g.symbol ? (
                  <StockLink symbol={g.symbol}><strong className="font-mono">{g.symbol}</strong></StockLink>
                ) : (
                  <strong>General</strong>
                )}
                <Button variant="ghost" size="sm" onClick={() => void markSeen(g.alerts.map((a) => a.id))}>Mark seen</Button>
              </div>
              <ul className="m-0 list-none break-words p-0 text-sm">
                {g.alerts.map((a) => (
                  <li key={a.id} className={a.severity === "critical" ? "text-danger" : undefined}>
                    {a.link && !g.symbol ? <Link to={a.link}>{a.message}</Link> : a.message}
                  </li>
                ))}
              </ul>
            </li>
          ))}
        </ul>
      )}
      <p className="mb-0 mt-3"><Link to="/alerts">All alerts</Link></p>
    </Card>
  );
}

// ---- leaders board ----------------------------------------------------------------------------------

const BOARD_ROWS = 10;

function BoardTable({ rows, title }: { rows: LeaderRow[]; title: string }) {
  return (
    <div className="min-w-0 overflow-x-auto">
      <h4 className="mb-1 mt-0 text-sm font-semibold">{title}</h4>
      {rows.length === 0 ? (
        <p className="text-sm text-muted-foreground">No stocks in this group.</p>
      ) : (
        <table className="w-full text-sm">
          <thead>
            <tr>
              <th className="text-left">Stock</th>
              <th className="text-right">1 week<Explain text="How much more (+) or less (-) the stock rose than the Nifty 500 market index over the last 5 trading days, in percentage points." /></th>
              <th className="text-right">1 month<Explain text="The same comparison over the last month (21 trading days). The board is ranked by this column." /></th>
              <th className="text-right">3 months<Explain text="The same comparison over the last 3 months (63 trading days)." /></th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.symbol}>
                <td>
                  <StockLink symbol={r.symbol}><strong className="font-mono">{r.symbol}</strong></StockLink>
                  {r.sector && <span className="block text-xs text-muted-foreground">{r.sector}</span>}
                </td>
                <td className="text-right"><Num value={r.rs_5} kind="pct" colored /></td>
                <td className="text-right"><Num value={r.rs_21} kind="pct" colored /></td>
                <td className="text-right"><Num value={r.rs_63} kind="pct" colored /></td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}

export function LeadersBoard({ leaders, laggards, loading }: { leaders: LeaderRow[]; laggards: LeaderRow[]; loading: boolean }) {
  const [sector, setSector] = useState<string | null>(null);
  const sectors = useMemo(
    () => [...new Set([...leaders, ...laggards].map((r) => r.sector).filter((s): s is string => !!s))].sort(),
    [leaders, laggards],
  );
  const pick = (rows: LeaderRow[]) => rows.filter((r) => !sector || r.sector === sector).slice(0, BOARD_ROWS);
  return (
    <Card className="min-w-0" data-testid="leaders-section">
      <CardHeader>
        <CardTitle className="font-display text-2xl">Leaders and laggards</CardTitle>
        <Explain text="Stocks that have risen the most (leaders) and the least (laggards) compared with the market over the last month. Numbers are percentage points above or below the Nifty 500." />
      </CardHeader>
      {loading ? (
        <Skeleton className="h-40" />
      ) : (
        <>
          {sectors.length > 0 && (
            <div className="mb-3 flex flex-wrap gap-2" role="group" aria-label="Filter by sector">
              <Chip active={sector === null} onClick={() => setSector(null)}>All</Chip>
              {sectors.map((s) => (
                <Chip key={s} active={sector === s} onClick={() => setSector(sector === s ? null : s)}>{s}</Chip>
              ))}
            </div>
          )}
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <BoardTable title="Leaders" rows={pick(leaders)} />
            <BoardTable title="Laggards" rows={pick(laggards)} />
          </div>
        </>
      )}
      <p className="mb-0 mt-3"><Link to="/markets">More</Link></p>
    </Card>
  );
}

// ---- freshness --------------------------------------------------------------------------------------

/** The India date (YYYY-MM-DD), whatever the browser's time zone is. */
function istDate(now: Date): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata" }).format(now);
}

/** One plain line: are today's ideas ready, and when were they built (SPEC §22.9)? */
export function planReadyText(built: PlanBuilt | null | undefined, now: Date = new Date()): string {
  const today = istDate(now);
  const weekday = !["Sat", "Sun"].includes(
    new Intl.DateTimeFormat("en-GB", { weekday: "short", timeZone: "Asia/Kolkata" }).format(now),
  );
  const evening = istHour(now) >= 18 || (istHour(now) === 17 && istMinute(now) >= 30); // from 17:30
  if (built && built.day === today) return `Today's ideas are ready (built at ${built.at.slice(11, 16)})`;
  if (weekday && evening) {
    return "Today's ideas are not ready yet: they are built about 20 minutes after NSE publishes the day's prices.";
  }
  return built ? `Ideas last built ${formatDay(built.day)} at ${built.at.slice(11, 16)}` : "Ideas not built yet";
}

function istMinute(now: Date): number {
  return Number(new Intl.DateTimeFormat("en-GB", { minute: "2-digit", timeZone: "Asia/Kolkata" }).format(now));
}

function FreshnessLine({ data, updating }: { data: HomeData | undefined; updating: boolean }) {
  return (
    <>
      <span className={data?.data.stale ? "stale" : undefined}>
        Prices up to {formatDay(data?.data.last_trading_date)}
        {data?.data.stale ? " (out of date)" : ""}
      </span>
      <span data-testid="plan-ready">{planReadyText(data?.data.plan_built)}</span>
      {updating && <span role="status">Updating…</span>}
      {!!data?.data.checks_open && (
        <Link to="/settings?tab=jobs">{data.data.checks_open} price check{data.data.checks_open === 1 ? "" : "s"} need a look</Link>
      )}
    </>
  );
}

// ---- page -------------------------------------------------------------------------------------------

export default function Home() {
  const phone = useIsPhone();
  const home = useApi<HomeData>("/home", { refetchInterval: (q) => (q.state.data?.data.updating ? POLL_MS : false) });
  const alerts = useApi<Alert[]>("/alerts?unseen=1");
  const health = useApi<{ ok: boolean }>("/health");
  const [refreshStart, setRefreshStart] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const data = home.data;
  const updating = refreshStart !== null || !!data?.data.updating;

  // Stop "Updating…" once a reload that began after the click says the work is done.
  useEffect(() => {
    if (refreshStart !== null && data && !data.data.updating && home.dataUpdatedAt > refreshStart) setRefreshStart(null);
  }, [refreshStart, data, home.dataUpdatedAt]);
  useEffect(() => {
    if (refreshStart === null) return;
    const t = setInterval(() => void invalidate("/home"), POLL_MS);
    return () => clearInterval(t);
  }, [refreshStart]);

  // Leaving the page (or the tab) marks "last visit". Not on load, so a reload keeps the summary.
  useEffect(() => {
    const visit = () => void api.post("/home/visit").catch(() => undefined);
    const onHide = () => {
      if (document.visibilityState === "hidden") visit();
    };
    document.addEventListener("visibilitychange", onHide);
    return () => {
      document.removeEventListener("visibilitychange", onHide);
      visit();
    };
  }, []);

  const refresh = async () => {
    setError(null);
    try {
      await api.post("/jobs/refresh");
      setRefreshStart(Date.now());
      notifyStatusChanged();
      await invalidate("/home");
    } catch (e) {
      setError(msg(e));
    }
  };

  const healthText = health.isError ? "backend error" : health.data ? (health.data.ok ? "backend ok" : "backend not ok") : "checking backend…";
  const loading = home.isPending;
  const sections = (
    <>
      <RegimeStrip regime={data?.regime} loading={loading} />
      <div className={phone ? "flex flex-col gap-4" : "grid grid-cols-[minmax(0,2fr)_minmax(0,1fr)] items-start gap-4"}>
        <PlanSection cards={data?.plan_cards ?? []} loading={loading} />
        <AlertCards alerts={alerts.data ?? []} loading={alerts.isPending} />
      </div>
      <div className="mt-4">
        <LeadersBoard leaders={data?.leaders ?? []} laggards={data?.laggards ?? []} loading={loading} />
      </div>
    </>
  );

  const firstRun = (
    <FirstRunPanel
      reloadKey={home.dataUpdatedAt}
      onStarted={() => {
        setRefreshStart(Date.now());
        notifyStatusChanged();
      }}
    />
  );
  const errors = (error || home.isError) && <p className="neg" role="alert">{error ?? (home.error as Error).message}</p>;

  if (phone) {
    return (
      <div className="flex min-w-0 flex-col" data-testid="home-phone">
        <div className="mb-3 flex items-center justify-between gap-2">
          <h1 className="m-0 font-display">Home</h1>
          <Button variant="outline" size="icon" className="h-10 w-10" aria-label="Refresh now" title="Refresh now" onClick={() => void refresh()} disabled={refreshStart !== null}>
            <RefreshCw size={18} className={updating ? "animate-spin" : undefined} />
          </Button>
        </div>
        {errors}
        {firstRun}
        <SinceStrip since={data?.since ?? null} />
        {sections}
        <Card className="mt-4">
          <CardHeader><CardTitle>Data freshness</CardTitle></CardHeader>
          <div className="flex flex-col gap-1">
            <FreshnessLine data={data} updating={updating} />
            <span className="text-xs text-muted-foreground">{healthText}</span>
          </div>
        </Card>
      </div>
    );
  }

  return (
    <div className="home">
      <h1 className="font-display">Home</h1>
      {errors}
      {firstRun}
      <SinceStrip since={data?.since ?? null} />
      <div className="mb-4 flex flex-wrap items-center gap-x-6 gap-y-2">
        <FreshnessLine data={data} updating={updating} />
        <Button variant="outline" onClick={() => void refresh()} disabled={refreshStart !== null}>Refresh now</Button>
      </div>
      {sections}
      <footer className="page-footer">{healthText}</footer>
    </div>
  );
}
