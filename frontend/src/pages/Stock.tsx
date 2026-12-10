import { keepPreviousData } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useParams, useSearchParams } from "react-router-dom";
import type { FundField, Fundamentals, IndicatorDef, Position, PriceSeries, SmcRead, SourceInfo, Strategy, StrategyTrades, SymbolInfo } from "../api/types";
import IndicatorPicker, { loadSelection, saveSelection } from "../components/chart/IndicatorPicker";
import PriceChart, { TIMEFRAMES, useChartView } from "../components/chart/PriceChart";
import AskClaude from "../components/ai/AskClaude";
import Markdown from "../components/ai/Markdown";
import EntryChecklist from "../components/checklist/EntryChecklist";
import ExitChecklist from "../components/checklist/ExitChecklist";
import Explain from "../components/Explain";
import Num from "../components/Num";
import Announcements from "../components/stock/Announcements";
import NewsList from "../components/stock/NewsList";
import FundamentalsPanel from "../components/stock/FundamentalsPanel";
import ClassificationChips from "../components/stock/ClassificationChips";
import ResearchNote from "../components/stock/ResearchNote";
import QuarterlyTable from "../components/stock/QuarterlyTable";
import ShareholdingMini from "../components/stock/ShareholdingMini";
import { DISCLAIMER } from "../components/stock/SummaryStrip";
import DecisionCard from "../components/stock/DecisionCard";
import WatchlistToggle from "../components/WatchlistToggle";
import ResultsBadge from "../components/ResultsBadge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";
import { Select } from "@/components/ui/select";
import { SidePanel } from "@/components/ui/side-panel";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { invalidate, useApi } from "@/lib/query";
import { useIsPhone } from "@/lib/useIsPhone";
import { MoreHorizontal, Sparkles } from "lucide-react";

/** "Max" asks from the first stored bar (2010). */
const MAX_START = "2010-01-01";
const INTERVAL_DAYS = 365; // the default fetch: one year of daily bars, shared by 1M to 1Y

const SMC_KEY = "nr.smc";

function loadSmcOn(): boolean {
  try {
    return localStorage.getItem(SMC_KEY) === "1";
  } catch {
    return false;
  }
}

const SMC_HELP =
  "BOS (break of structure): price closes beyond the last swing high or low in the direction of the trend. " +
  "CHoCH (change of character): the first such break against the trend, an early hint it may be turning. " +
  "Order block: the last opposite-coloured candle before a strong move, where big buyers or sellers may have acted. " +
  "Fair-value gap: a hole left between candles when price jumped, which price often returns to fill. " +
  "Sweep: price pokes past a recent high or low, then closes back inside, as if stops were grabbed. " +
  "HH, HL, LH, LL label each swing as a higher or lower high or low than the one before.";

const STRATEGY_KEY = "nr.strategy";

function loadStrategy(): string {
  try {
    return localStorage.getItem(STRATEGY_KEY) ?? "";
  } catch {
    return "";
  }
}

const STRATEGY_HELP =
  "Pick a strategy to see every trade it would have taken on this stock in the past: a Buy arrow when it would have bought, " +
  "a Sell arrow when it would have sold, and for each trade a green box up to its profit target and a red box down to its stop-loss, with the result at the right edge. " +
  "Simple view shows the boxes for the latest trade only; switch to Detailed to see them on every trade.";

function startFor(days: number): string {
  const d = new Date();
  d.setDate(d.getDate() - days);
  return d.toISOString().slice(0, 10);
}

interface PastAsk {
  id: number;
  kind: string;
  status: string;
  response: string | null;
  created_at: string;
}

const ASK_LABELS: Record<string, string> = { stock_brief: "Brief", thesis_draft: "Draft thesis", checklist_challenge: "Challenge" };

function StrategySummary({ data }: { data: StrategyTrades }) {
  const { summary: s, signal } = data;
  const open = data.trades.find((t) => t.open);
  return (
    <section aria-label="Strategy results" className="mt-2 text-sm">
      {signal && (
        <p className="m-0 mb-1" data-testid="strategy-signal">
          <span className="font-semibold">Buy signal:</span> the strategy's buy rule fired at the close of {signal.date} (
          <Num value={signal.close} kind="inr" digits={2} />
          ). It would buy at the next day's open.
        </p>
      )}
      {open && (
        <p className="m-0 mb-1" data-testid="strategy-open">
          <span className="font-semibold">Still in a trade:</span> bought on {open.entry_date} at <Num value={open.entry} kind="inr" digits={2} />,{" "}
          <Num value={open.pnl_pct} kind="pct" colored /> so far after {open.days} days.
          {open.stop !== null && <> Stop <Num value={open.stop} kind="inr" digits={2} />.</>}
          {open.target !== null && <> Target <Num value={open.target} kind="inr" digits={2} />.</>}
        </p>
      )}
      {s.trades === 0 ? (
        <p className="muted">This strategy would not have taken any trade on this stock.</p>
      ) : (
        <div className="m-0 flex flex-wrap gap-x-6 gap-y-1">
          <div>
            <span className="text-muted-foreground">Trades</span>
            <Explain text="How many times this strategy would have bought and later sold this stock." />{" "}
            <span className="font-semibold"><Num value={s.trades} /></span>
          </div>
          <div>
            <span className="text-muted-foreground">Win rate</span>
            <Explain text="The share of those trades that ended in a profit after costs." />{" "}
            <span className="font-semibold">{s.win_rate !== null && <Num value={s.win_rate} kind="pct" digits={0} />}</span>
          </div>
          <div>
            <span className="text-muted-foreground">Average return per trade</span>
            <Explain text="The typical gain or loss of one trade, after brokerage, taxes and slippage." />{" "}
            <span className="font-semibold">{s.avg_pct !== null && <Num value={s.avg_pct} kind="pct" colored />}</span>
          </div>
          <div>
            <span className="text-muted-foreground">Total of all trades</span>
            <Explain text="All the trade returns added up. Trades are one at a time, so this is not the same as compounding." />{" "}
            <span className="font-semibold">{s.total_pct !== null && <Num value={s.total_pct} kind="pct" colored />}</span>
          </div>
        </div>
      )}
      <p className="disclaimer">{DISCLAIMER}</p>
    </section>
  );
}

export default function Stock() {
  const { symbol = "" } = useParams();
  const sym = encodeURIComponent(symbol);
  const [active, setActive] = useState<string[]>(loadSelection);
  const [dialog, setDialog] = useState<"entry" | "exit" | null>(null);
  const [tab, setTab] = useState<"announcements" | "news">("announcements");
  const [params] = useSearchParams();
  const wantsAsk = params.get("ask") === "1"; // the side panel's "Ask Claude" lands here with the Ask panel open
  const [askOpen, setAskOpen] = useState(wantsAsk);
  useEffect(() => {
    if (wantsAsk) setAskOpen(true);
  }, [wantsAsk]);
  const view = useChartView();
  const { range, interval } = view;
  const [smcOn, setSmcOn] = useState(loadSmcOn);
  const [strategy, setStrategy] = useState(loadStrategy);
  const phone = useIsPhone();
  const [menu, setMenu] = useState(false);
  const [selectedIdeaId, setSelectedIdeaId] = useState<number | null>(null);
  // The laptop header wraps on narrow widths, so the decision card's sticky offset follows its measured height.
  const [headerEl, setHeaderEl] = useState<HTMLElement | null>(null);
  const [headerH, setHeaderH] = useState(96);
  useEffect(() => {
    if (!headerEl) return;
    const measure = () => setHeaderH(headerEl.offsetHeight || 96);
    measure();
    if (typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(measure);
    ro.observe(headerEl);
    return () => ro.disconnect();
  }, [headerEl]);

  const infoQ = useApi<SymbolInfo>(`/symbols/${sym}`);
  const info = infoQ.data ?? null;
  const past = useApi<PastAsk[]>(`/ai/requests?symbol=${sym}`).data?.filter((x) => x.status === "done" && x.response) ?? [];
  const catalogue = useApi<IndicatorDef[]>("/indicators").data ?? [];
  const sources = useApi<SourceInfo[]>("/sources").data;
  const labels: Record<string, string> = Object.fromEntries((sources ?? []).map((x) => [x.name, x.label]));
  const fundFields = useApi<FundField[]>("/fundamentals/fields").data ?? [];
  const fund = useApi<Fundamentals>(`/fundamentals/${sym}`).data ?? null;
  const positions = useApi<Position[]>("/positions?status=open", { enabled: Boolean(info?.open_position_id) }).data;
  const position = info?.open_position_id ? (positions?.find((p) => p.id === info.open_position_id) ?? null) : null;
  // Staged: 1M to 1Y share the one-year daily query; 5Y (weekly) and Max (monthly) are fetched only when picked.
  // Each answer is cached under its own path, and bars never go stale, so going back does not refetch.
  const days = TIMEFRAMES.find(([k]) => k === range)?.[1] ?? INTERVAL_DAYS;
  const start = range === "Max" ? MAX_START : startFor(Math.max(INTERVAL_DAYS, days));
  const q = new URLSearchParams({ start, indicators: active.join(","), interval });
  const seriesQ = useApi<PriceSeries>(`/prices/${sym}?${q}`, {
    placeholderData: keepPreviousData,
    staleTime: Infinity,
  });
  const series = seriesQ.data ?? null;
  const chartError = seriesQ.error?.message ?? null;
  const smc = useApi<SmcRead>(smcOn ? `/prices/${sym}/smc` : null).data ?? null;
  const presets = useApi<Strategy[]>("/strategies").data ?? [];
  const strat = useApi<StrategyTrades>(strategy ? `/prices/${sym}/strategy-trades?preset=${encodeURIComponent(strategy)}` : null).data ?? null;

  const pickStrategy = (key: string) => {
    setStrategy(key);
    try {
      localStorage.setItem(STRATEGY_KEY, key);
    } catch {
      /* private mode: the choice just isn't remembered */
    }
  };

  const toggleSmc = (on: boolean) => {
    setSmcOn(on);
    try {
      localStorage.setItem(SMC_KEY, on ? "1" : "0");
    } catch {
      /* private mode: the choice just isn't remembered */
    }
  };

  const changeActive = (v: string[]) => {
    setActive(v);
    saveSelection(v);
  };

  const reload = () => void invalidate(`/symbols/${sym}`);

  if (infoQ.error) return <p className="neg">{infoQ.error.message}</p>;
  if (!info)
    return (
      <div className="flex flex-col gap-3" aria-label="Loading">
        <Skeleton className="h-12" />
        <Skeleton className="h-96" />
      </div>
    );
  // keyed on the server's answer so it follows "Add to My trades" in the strip; a toggle refreshes the strip in turn
  const watchToggle = (
    <WatchlistToggle
      key={`${info.symbol}:${Boolean(info.in_watchlist)}`}
      symbol={info.symbol}
      initial={Boolean(info.in_watchlist)}
      onChange={() => {
        void invalidate("/symbols/");
        void invalidate("/watchlist");
      }}
    />
  );
  const chartCard = (
    <Card>
      <IndicatorPicker catalogue={catalogue} value={active} onChange={changeActive} />
      <div className="mt-2 flex items-center">
        <Button variant={smcOn ? "default" : "outline"} size="sm" aria-pressed={smcOn} onClick={() => toggleSmc(!smcOn)}>
          Smart money
        </Button>
        <Explain text={SMC_HELP} />
        <label className="ml-4 flex items-center gap-1 text-sm">
          Strategy
          <Select value={strategy} onChange={(e) => pickStrategy(e.target.value)}>
            <option value="">None</option>
            {presets.map((p) => (
              <option key={p.key} value={p.key}>{p.name}</option>
            ))}
          </Select>
        </label>
        <Explain text={STRATEGY_HELP} />
      </div>
      {chartError && <p className="neg">{chartError}</p>}
      {!series && !chartError && <Skeleton className="mt-2 h-80" />}
      {series && series.bars.length > 0 && (
        <PriceChart
          data={series} active={active} catalogue={catalogue} smc={smcOn ? smc : null} trades={strat?.trades} signal={strat?.signal}
          range={range} onRangeChange={view.pickRange} interval={interval} onIntervalChange={view.pickInterval} log={view.log} onLogChange={view.setLog}
        />
      )}
      {strategy && strat && <StrategySummary data={strat} />}
      {series && series.bars.length === 0 && <EmptyState title="No prices for this stock yet." className="mt-2" />}
    </Card>
  );
  const newsPanel = (
    <section aria-label="Announcements and news">
      <div className="mb-2 flex gap-1" role="group" aria-label="News type">
        {(["announcements", "news"] as const).map((t) => (
          <Button key={t} variant={tab === t ? "default" : "outline"} size="sm" aria-pressed={tab === t} onClick={() => setTab(t)}>
            {t === "announcements" ? "Announcements" : "News"}
          </Button>
        ))}
      </div>
      {tab === "announcements" ? <Announcements symbol={info.symbol} /> : <NewsList symbol={info.symbol} />}
    </section>
  );
  const askPanel = (
    <section aria-label="Ask Claude">
      <AskClaude kind="stock_brief" symbol={info.symbol} label="Brief" onDone={() => void invalidate("/ai/requests")} />
      <AskClaude kind="thesis_draft" symbol={info.symbol} label="Draft thesis" onDone={() => void invalidate("/ai/requests")} />
      {past.length > 0 && (
        <>
          <h3>Past responses</h3>
          {past.map((p) => (
            <details key={p.id}>
              <summary>{ASK_LABELS[p.kind] ?? p.kind} · {p.created_at.slice(0, 16).replace("T", " ")}</summary>
              <Markdown text={p.response ?? ""} />
            </details>
          ))}
        </>
      )}
    </section>
  );
  const asOf = info.last_date
    ? new Date(`${info.last_date}T00:00:00`).toLocaleDateString("en-GB", { day: "numeric", month: "short" })
    : null;
  const askButton = (
    <Button variant="outline" size="sm" onClick={() => setAskOpen(true)}>
      <Sparkles size={14} aria-hidden="true" /> Ask Claude
    </Button>
  );
  const checklistButton = position ? (
    <Button variant="outline" size="sm" onClick={() => setDialog("exit")}>Close…</Button>
  ) : (
    <Button size="sm" onClick={() => setDialog("entry")}>Start checklist</Button>
  );
  const decision = (
    <DecisionCard
      key={info.symbol}
      sym={info.symbol}
      inWatchlist={Boolean(info.in_watchlist)}
      selectedIdeaId={selectedIdeaId}
      onSelectIdea={setSelectedIdeaId}
      onClosePosition={() => setDialog("exit")}
    />
  );
  const phoneHeader = (
    <header className="sticky top-0 z-20 -mx-4 -mt-4 mb-3 flex flex-col gap-1 border-b border-border bg-background px-4 py-2">
      <div className="flex items-center gap-2">
        <h1 className="m-0 min-w-0 flex-1 truncate text-lg">
          <span className="font-mono">{info.symbol}</span> <span className="muted text-sm font-normal">{info.name}</span>
        </h1>
        {watchToggle}
        <Button variant="outline" size="icon" className="h-10 w-10" aria-label="More" aria-expanded={menu} title="More" onClick={() => setMenu((m) => !m)}>
          <MoreHorizontal size={18} aria-hidden="true" />
        </Button>
      </div>
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
        {info.last_close != null && (
          <span className="font-semibold">
            <Num value={info.last_close} kind="inr" digits={2} delta={info.change_pct} />
          </span>
        )}
        {info.change_pct != null && <Num value={info.change_pct} kind="pct" colored />}
        {asOf && <span className="muted text-xs">{asOf} close</span>}
      </div>
      {menu && (
        <div className="flex flex-wrap items-center gap-3 py-1 text-sm">
          {askButton}
          {checklistButton}
          <a href={`https://www.screener.in/company/${encodeURIComponent(info.symbol.toUpperCase())}/consolidated/`} target="_blank" rel="noopener noreferrer">Screener.in ↗</a>
          <a href={`https://www.tradingview.com/chart/?symbol=${encodeURIComponent(`NSE:${info.symbol.toUpperCase()}`)}`} target="_blank" rel="noopener noreferrer">TradingView ↗</a>
          {info.bars_source && <Badge>data: {labels[info.bars_source] ?? info.bars_source}</Badge>}
          {info.trade_for_trade && <Badge variant="warning">Trade-for-trade</Badge>}
          <ResultsBadge next={info.next_results} />
          <ClassificationChips value={info.classification} />
          {position && <span>Open position: {position.qty} @ <Num value={position.entry_price} kind="inr" digits={2} /></span>}
        </div>
      )}
    </header>
  );
  const detailTabs = (
    <Card className="min-w-0 p-3">
      <Tabs defaultValue="fundamentals">
        <TabsList className="overflow-x-auto">
          <TabsTrigger value="fundamentals">Fundamentals</TabsTrigger>
          <TabsTrigger value="quarterly">Quarterly</TabsTrigger>
          <TabsTrigger value="shareholding">Shareholding</TabsTrigger>
          <TabsTrigger value="note">Research note</TabsTrigger>
          <TabsTrigger value="news">News</TabsTrigger>
        </TabsList>
        <TabsContent value="fundamentals">
          <FundamentalsPanel fundamentals={fund} fields={fundFields} labels={labels} />
        </TabsContent>
        <TabsContent value="quarterly">
          <QuarterlyTable fundamentals={fund} labels={labels} />
        </TabsContent>
        <TabsContent value="shareholding">
          <ShareholdingMini fundamentals={fund} labels={labels} />
        </TabsContent>
        <TabsContent value="note">
          <ResearchNote symbol={info.symbol} />
        </TabsContent>
        <TabsContent value="news">{newsPanel}</TabsContent>
      </Tabs>
    </Card>
  );
  return (
    <div>
      {phone && phoneHeader}
      {!phone && (
        <header ref={setHeaderEl} className="sticky top-0 z-20 -mx-6 -mt-6 mb-4 flex flex-col gap-1 border-b border-border bg-background px-6 py-2">
          <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1">
            <h1 className="m-0 text-xl">
              <span className="font-mono">{info.symbol}</span> <span className="muted text-base font-normal">{info.name}</span>
            </h1>
            {info.last_close != null && (
              <span className="text-lg font-semibold">
                <Num value={info.last_close} kind="inr" digits={2} delta={info.change_pct} />
              </span>
            )}
            {info.change_pct != null && <Num value={info.change_pct} kind="pct" colored />}
            <span className="muted">{asOf ? `Prices as of the ${asOf} close` : "no prices yet"}</span>
            <div className="ml-auto flex items-center gap-2">
              {askButton}
              {watchToggle}
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
            {info.bars_source && <Badge>data: {labels[info.bars_source] ?? info.bars_source}</Badge>}
            {info.trade_for_trade && (
              <span className="inline-flex items-center gap-1">
                <Badge variant="warning">Trade-for-trade</Badge>
                <Explain
                  text={`NSE moved this stock to the ${info.series} series: every trade must be delivered (no buying and selling the same day), and it is often under extra surveillance with tighter price limits.`}
                />
              </span>
            )}
            <ResultsBadge next={info.next_results} />
            <ClassificationChips value={info.classification} />
            <a href={`https://www.screener.in/company/${encodeURIComponent(info.symbol.toUpperCase())}/consolidated/`} target="_blank" rel="noopener noreferrer">
              Screener.in ↗
            </a>
            <a
              href={`https://www.tradingview.com/chart/?symbol=${encodeURIComponent(`NSE:${info.symbol.toUpperCase()}`)}`}
              target="_blank"
              rel="noopener noreferrer"
            >
              TradingView ↗
            </a>
            <div className="ml-auto flex items-center gap-2">
              {position && <span>Open position: {position.qty} @ <Num value={position.entry_price} kind="inr" digits={2} /></span>}
              {checklistButton}
            </div>
          </div>
        </header>
      )}
      {dialog === "entry" && (
        <EntryChecklist
          symbol={info.symbol}
          onClose={() => setDialog(null)}
          onSaved={() => {
            setDialog(null);
            reload();
          }}
        />
      )}
      {dialog === "exit" && position && (
        <ExitChecklist
          position={position}
          onClose={() => setDialog(null)}
          onClosed={() => {
            setDialog(null);
            reload();
          }}
        />
      )}
      {phone ? (
        <div className="flex min-w-0 flex-col gap-4">
          {decision}
          {chartCard}
          {detailTabs}
        </div>
      ) : (
        <>
          <div className="flex min-w-0 items-start gap-4">
            <div className="min-w-0 flex-1">{chartCard}</div>
            <aside aria-label="Decision card" className="sticky w-[392px] shrink-0 self-start" style={{ top: headerH + 16, maxHeight: `calc(100vh - ${headerH + 32}px)`, overflowY: "auto" }}>
              {decision}
            </aside>
          </div>
          <div className="mt-4">{detailTabs}</div>
        </>
      )}
      <SidePanel open={askOpen} onOpenChange={setAskOpen} title="Ask Claude">
        {askPanel}
      </SidePanel>
    </div>
  );
}
