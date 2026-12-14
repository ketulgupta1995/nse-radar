import { Link } from "react-router-dom";
import { RefreshCw, Star } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { ApiError, api } from "../api/client";
import type { Alert, HomeData, PlanBuilt, PlanCard } from "../api/types";
import Explain from "../components/Explain";
import FirstRunPanel from "../components/FirstRunPanel";
import { notifyStatusChanged } from "../components/StatusIndicator";
import { LadderStrip } from "@/components/home/LadderStrip";
import { MarketSentence, NextStepCard } from "@/components/home/NextStepCard";
import ReportCard from "@/components/strategies/ReportCard";
import { StockLink, usePeek } from "@/components/stock/peek";
import IdeaBuyActions from "@/components/trades/PaperBuy";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { PlanBar } from "@/components/ui/plan-bar";
import { Skeleton } from "@/components/ui/skeleton";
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

// ---- plan / check -----------------------------------------------------------------------------------

async function toggleStar(card: PlanCard): Promise<void> {
  if (!card.on_watchlist) {
    await api.post("/watchlist", { symbol: card.symbol, plan: card.plan ? { entry: card.plan.entry, stop: card.plan.stop, target: card.plan.target } : undefined });
  }
  await api.patch(`/watchlist/${encodeURIComponent(card.symbol)}`, { starred: !card.starred });
  await Promise.all([invalidate("/home"), invalidate("/watchlist")]);
}

export function PlanCardView({ card, showChanges, stage = 1 }: { card: PlanCard; showChanges: boolean; stage?: number }) {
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
        <ReportCard card={card.card} compact className="mb-2" />
        {card.plan && <IdeaBuyActions symbol={card.symbol} plan={card.plan} strategyId={card.strategy_id} held={card.held ?? null} stage={stage} />}
        {showChanges && card.changed.length > 0 && (
          <p className="mb-0 mt-2 text-sm text-warning" data-testid="changed-line">
            Changed: {card.changed.join(", ")}
          </p>
        )}
      </div>
    </li>
  );
}

export function PlanSection({ cards, total, loading, now, stage = 1 }: { cards: PlanCard[]; total?: number; loading: boolean; now?: Date; stage?: number }) {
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
          {cards.map((c) => <PlanCardView key={c.symbol} card={c} showChanges={!planTime} stage={stage} />)}
        </ul>
      )}
      {total !== undefined && total > cards.length && (
        <p className="mb-0 mt-3"><Link to="/ideas">See all {total} in Ideas</Link></p>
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
      <NextStepCard step={data?.next_step} since={data?.since ?? null} loading={loading} stage={data?.ladder?.stage} />
      <LadderStrip ladder={data?.ladder} loading={loading} />
      <div className={phone ? "flex flex-col gap-4" : "grid grid-cols-[minmax(0,2fr)_minmax(0,1fr)] items-start gap-4"}>
        <PlanSection cards={data?.plan_cards ?? []} total={data?.plan_total} loading={loading} stage={data?.ladder?.stage} />
        <AlertCards alerts={alerts.data ?? []} loading={alerts.isPending} />
      </div>
      {!loading && <MarketSentence regime={data?.regime} />}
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
      <div className="mb-4 flex flex-wrap items-center gap-x-6 gap-y-2">
        <FreshnessLine data={data} updating={updating} />
        <Button variant="outline" onClick={() => void refresh()} disabled={refreshStart !== null}>Refresh now</Button>
      </div>
      {sections}
      <footer className="page-footer">{healthText}</footer>
    </div>
  );
}
