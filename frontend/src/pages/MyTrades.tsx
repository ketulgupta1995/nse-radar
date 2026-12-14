import { Star } from "lucide-react";
import { useState, type ReactElement } from "react";
import { Link } from "react-router-dom";
import { ApiError, api } from "@/api/client";
import type { JournalStats, Position, WatchItem } from "@/api/types";
import ExitChecklist from "@/components/checklist/ExitChecklist";
import Explain from "@/components/Explain";
import Num from "@/components/Num";
import ResultsBadge from "@/components/ResultsBadge";
import TradeCard, { PaperBadge } from "@/components/positions/TradeCard";
import { StockLink } from "@/components/stock/peek";
import BuyDialog from "@/components/trades/BuyDialog";
import NotesDialog from "@/components/trades/NotesDialog";
import SkippedIdeas from "@/components/trades/SkippedIdeas";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Chip } from "@/components/ui/chip";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { PlanBar } from "@/components/ui/plan-bar";
import { Skeleton } from "@/components/ui/skeleton";
import { toast } from "@/components/ui/toaster";
import { invalidate, useApi } from "@/lib/query";
import { useIsPhone } from "@/lib/useIsPhone";

type Stage = "watching" | "ready" | "bought" | "sold";

const STAGES: { id: Stage; label: string; help: string }[] = [
  { id: "watching", label: "Watching", help: "Stocks you follow that have not reached their buy price yet." },
  { id: "ready", label: "Ready to buy", help: "The price is within 1% of your planned buy price (or past it the right way) and still above the stop." },
  { id: "bought", label: "Bought", help: "Stocks you hold right now." },
  { id: "sold", label: "Sold", help: "Trades you closed in the last 30 days. Older ones are in the journal numbers below." },
];

const SOLD_DAYS = 30;

const refresh = async () => {
  await Promise.all([invalidate("/watchlist"), invalidate("/trades/skipped"), invalidate("/positions"), invalidate("/journal"), invalidate("/paper"), invalidate("/symbols/")]);
};

const fail = (e: unknown) => toast.error(e instanceof ApiError ? e.message : String(e));

function WatchCard({ item, onBought }: { item: WatchItem; onBought: (i: WatchItem) => void }) {
  const { plan, last_close: last } = item;
  const toEntry = plan && last ? (plan.entry / last - 1) * 100 : null;

  const toggleStar = async () => {
    try {
      await api.patch(`/watchlist/${item.symbol}`, { starred: !item.starred });
      await Promise.all([invalidate("/watchlist"), invalidate("/trades/skipped")]);
    } catch (e) {
      fail(e);
    }
  };
  const remove = async () => {
    try {
      await api.del(`/watchlist/${item.symbol}`);
      await refresh();
      toast.success(`${item.symbol} removed from My trades`);
    } catch (e) {
      fail(e);
    }
  };

  return (
    <Card className="flex flex-col gap-2 p-3" data-testid="trade-card">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <StockLink symbol={item.symbol} className="font-mono font-semibold">{item.symbol}</StockLink>
          {item.name && <div className="truncate text-xs text-muted-foreground">{item.name}</div>}
        </div>
        <button
          type="button"
          aria-label={`${item.starred ? "Unstar" : "Star"} ${item.symbol}`}
          aria-pressed={item.starred}
          title="Star the stocks you want to act on tomorrow"
          onClick={() => void toggleStar()}
          className="min-h-11 min-w-11 cursor-pointer border-0 bg-transparent p-0 text-muted-foreground"
        >
          <Star size={18} className={item.starred ? "fill-warning text-warning" : ""} aria-hidden="true" />
        </button>
      </div>
      <div className="flex flex-wrap items-baseline gap-x-3 text-sm">
        <Num value={last} kind="inr" digits={2} />
        {item.stage === "ready" && <Badge variant="success">Ready to buy</Badge>}
      </div>
      {plan ? (
        <>
          <PlanBar
            stop={plan.stop}
            entry={plan.entry}
            target={plan.target}
            current={last}
            explain="Stop: where the plan says to sell to cap the loss. Entry: the buy price. Target: where it says to take profit. The tall line is today's price."
          />
          {toEntry != null && (
            <span className="text-xs text-muted-foreground">
              {Math.abs(toEntry) < 0.05 ? "At the buy price" : (
                <>
                  <Num value={Math.abs(toEntry)} kind="pct" digits={1} /> {toEntry > 0 ? "below" : "above"} the buy price
                </>
              )}
              <Explain text="How far today's price is from the planned buy price. For a breakout the price has to rise to it; for a dip buy it has to fall to it." />
            </span>
          )}
          {item.strategy_name && <span className="text-xs text-muted-foreground">Plan from {item.strategy_name}</span>}
        </>
      ) : (
        <span className="text-xs text-muted-foreground">
          No plan yet. Open the stock to see what the strategies say.
        </span>
      )}
      {item.note && <p className="m-0 text-xs text-muted-foreground">{item.note}</p>}
      <div className="flex flex-wrap gap-2">
        <Button size="sm" className="min-h-10" onClick={() => onBought(item)}>I bought</Button>
        <Button size="sm" variant="ghost" className="min-h-10" onClick={() => void remove()}>Remove</Button>
      </div>
    </Card>
  );
}

function EditLevels({ p, onDone }: { p: Position; onDone: () => void }) {
  const [stop, setStop] = useState(String(p.stop ?? ""));
  const [target, setTarget] = useState(String(p.target ?? ""));
  const save = async () => {
    try {
      const body: Record<string, number> = {};
      if (stop) body.stop = Number(stop);
      if (target) body.target = Number(target);
      await api.put(`/positions/${p.id}`, body);
      await refresh();
      toast.success(`Updated stop and target for ${p.symbol}.`);
      onDone();
    } catch (e) {
      fail(e);
    }
  };
  return (
    <div className="flex flex-wrap items-center gap-1">
      <Input className="w-24" aria-label="Stop" type="number" inputMode="decimal" step="any" value={stop} onChange={(e) => setStop(e.target.value)} />
      <Input className="w-24" aria-label="Target" type="number" inputMode="decimal" step="any" value={target} onChange={(e) => setTarget(e.target.value)} />
      <Button size="sm" onClick={() => void save()}>Save</Button>
      <Button size="sm" variant="ghost" onClick={onDone}>Cancel</Button>
    </div>
  );
}

function BoughtCard({ p, onNotes, onSell }: { p: Position; onNotes: (p: Position) => void; onSell: (p: Position) => void }) {
  const [editing, setEditing] = useState(false);
  return (
    <Card className="flex flex-col gap-2 p-3" data-testid="trade-card">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <span className="inline-flex flex-wrap items-center gap-2">
          <StockLink symbol={p.symbol} className="font-mono font-semibold">{p.symbol}</StockLink>
          {p.paper && <PaperBadge />}
          <ResultsBadge next={p.next_results} />
        </span>
        <span className="text-xs text-muted-foreground">{p.qty} × <Num value={p.bought_price ?? p.entry_price} kind="inr" digits={2} /></span>
      </div>
      {p.price_note && <p className="m-0 text-xs text-muted-foreground" data-testid="split-note">{p.price_note}</p>}
      {p.price_check && (
        <p className="m-0 text-xs text-warning" data-testid="price-check">
          The price jumped on {p.price_check} with no split or bonus loaded yet. Check your number of shares at your broker before acting on the stop or target.
        </p>
      )}
      <div className="flex flex-wrap items-baseline gap-x-3 text-sm">
        <span className="text-xs text-muted-foreground">Profit / loss</span>
        <Num value={p.pnl_inr} kind="inr" colored /> <Num value={p.pnl_pct} kind="pct" colored />
        {p.r_multiple != null && (
          <span className="text-xs">
            <Num value={p.r_multiple} kind="plain" digits={1} colored />R
            <Explain text="Profit measured in units of the risk you took. +2R = twice what you risked." />
          </span>
        )}
      </div>
      {editing ? (
        <EditLevels p={p} onDone={() => setEditing(false)} />
      ) : (
        <PlanBar stop={p.stop} entry={p.entry_price} target={p.target} current={p.last_close} />
      )}
      <span className="text-xs text-muted-foreground">Held {p.days_held} days</span>
      <div className="flex flex-wrap gap-2">
        <Button size="sm" variant="outline" className="min-h-10" onClick={() => onNotes(p)}>Add notes</Button>
        <Button size="sm" variant="outline" className="min-h-10" onClick={() => setEditing(true)}>Edit stop/target</Button>
        <Button size="sm" className="min-h-10" onClick={() => onSell(p)}>I sold</Button>
      </div>
    </Card>
  );
}

function Strip() {
  const { data: s } = useApi<JournalStats>("/journal/stats");
  if (!s || s.closed === 0) return null;
  const reasons = Object.entries(s.by_exit_reason);
  return (
    <details className="mt-4 rounded-card border border-border bg-card p-3" data-testid="journal-strip">
      <summary className="cursor-pointer text-sm font-medium">
        My results so far ({s.closed} closed trades)
        <Explain text="Real trades only. Paper trades have their own record, next to the model portfolio." />
      </summary>
      <dl className="m-0 mt-3 grid grid-cols-2 gap-x-4 gap-y-2 text-sm md:grid-cols-4">
        <div>
          <dt className="text-xs text-muted-foreground">
            Win rate
            <Explain text="Share of closed trades that made money. A low win rate can still pay if wins are bigger than losses." />
          </dt>
          <dd className="m-0 text-lg font-semibold">{s.win_rate ?? "—"}%</dd>
        </div>
        <div>
          <dt className="text-xs text-muted-foreground">
            Average R
            <Explain text="Average profit in units of the risk you took per trade. Above 0 means you make more than you risk." />
          </dt>
          <dd className="m-0 text-lg font-semibold">{s.avg_r ?? "—"}</dd>
        </div>
        <div>
          <dt className="text-xs text-muted-foreground">
            Average win / loss
            <Explain text="Typical % gain on winning trades compared with the typical % loss on losing ones." />
          </dt>
          <dd className="m-0 text-lg font-semibold">
            <Num value={s.avg_win_pct} kind="pct" colored /> / <Num value={s.avg_loss_pct} kind="pct" colored />
          </dd>
        </div>
      </dl>
      {reasons.length > 0 && (
        <div className="mt-3 text-sm">
          <div className="text-xs text-muted-foreground">
            By why I sold
            <Explain text="Closed trades grouped by the reason you gave when selling, with each group's win rate and average R." />
          </div>
          <ul className="m-0 list-none p-0">
            {reasons.map(([name, g]) => (
              <li key={name}>
                {name}: {g.n} {g.n === 1 ? "trade" : "trades"}, won {g.win_rate}%, average R {g.avg_r ?? "—"}
              </li>
            ))}
          </ul>
        </div>
      )}
    </details>
  );
}

export default function MyTrades() {
  const phone = useIsPhone();
  const [stage, setStage] = useState<Stage>("ready");
  const [buying, setBuying] = useState<WatchItem | null>(null);
  const [noting, setNoting] = useState<Position | null>(null);
  const [selling, setSelling] = useState<Position | null>(null);
  const watch = useApi<WatchItem[]>("/watchlist");
  const open = useApi<Position[]>("/positions?status=open");
  const closed = useApi<Position[]>("/positions?status=closed");

  const error = [watch, open, closed].find((q) => q.error && !q.data)?.error;
  if (error) return <p className="text-danger">{error instanceof ApiError ? error.message : String(error)}</p>;
  if (!watch.data || !open.data || !closed.data) {
    return (
      <div>
        <h1>My trades</h1>
        <Skeleton className="h-48" />
      </div>
    );
  }

  const since = new Date(Date.now() - SOLD_DAYS * 86_400_000).toISOString().slice(0, 10);
  const byStar = (a: WatchItem, b: WatchItem) => Number(b.starred) - Number(a.starred);
  const columns: Record<Stage, ReactElement[]> = {
    watching: watch.data.filter((w) => w.stage === "watching").sort(byStar).map((w) => <WatchCard key={w.symbol} item={w} onBought={setBuying} />),
    ready: watch.data.filter((w) => w.stage === "ready").sort(byStar).map((w) => <WatchCard key={w.symbol} item={w} onBought={setBuying} />),
    bought: open.data.map((p) => <BoughtCard key={p.id} p={p} onNotes={setNoting} onSell={setSelling} />),
    sold: closed.data.filter((p) => (p.exit_date ?? "") >= since).map((p) => <TradeCard key={p.id} position={p} />),
  };
  const total = STAGES.reduce((n, s) => n + columns[s.id].length, 0);

  const shown = phone ? STAGES.filter((s) => s.id === stage) : STAGES;
  return (
    <div>
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h1>My trades</h1>
        <span className="flex gap-3 text-sm">
          <Link to="/strategies/model">Paper record</Link>
          <Link to="/review">Weekly review</Link>
        </span>
      </div>
      {total === 0 && (
        <EmptyState title="Nothing here yet.">Open a stock and press “Add to My trades”, or pick one on the Ideas page.</EmptyState>
      )}
      {phone && (
        <div className="mb-3 flex flex-wrap gap-2" role="group" aria-label="Stage">
          {STAGES.map((s) => (
            <Chip key={s.id} active={stage === s.id} count={columns[s.id].length} onClick={() => setStage(s.id)}>
              {s.label}
            </Chip>
          ))}
        </div>
      )}
      {total > 0 && (
        <div className={phone ? "flex flex-col gap-3" : "grid grid-cols-4 items-start gap-3"}>
          {shown.map((s) => (
            <section key={s.id} aria-label={s.label} className="flex min-w-0 flex-col gap-3">
              {!phone && (
                <h2 className="m-0 text-base">
                  {s.label} <span className="text-muted-foreground">{columns[s.id].length}</span>
                  <Explain text={s.help} />
                </h2>
              )}
              {columns[s.id].length === 0 ? <p className="m-0 text-sm text-muted-foreground">None right now.</p> : columns[s.id]}
            </section>
          ))}
        </div>
      )}
      <SkippedIdeas />
      <Strip />
      {buying && (
        <BuyDialog
          symbol={buying.symbol}
          price={buying.last_close ?? buying.plan?.entry ?? null}
          stop={buying.plan?.stop ?? null}
          onClose={() => setBuying(null)}
          onSaved={(p) => {
            setBuying(null);
            void refresh();
            toast.success(p.paper ? `Logged a paper buy of ${p.symbol}` : `Logged your ${p.symbol} buy`);
          }}
        />
      )}
      {noting && (
        <NotesDialog
          position={noting}
          onClose={() => setNoting(null)}
          onSaved={() => {
            setNoting(null);
            toast.success("Notes saved");
          }}
        />
      )}
      {selling && (
        <ExitChecklist
          position={selling}
          onClose={() => setSelling(null)}
          onClosed={() => {
            toast.success(`Closed ${selling.symbol}.`);
            setSelling(null);
            void refresh();
          }}
        />
      )}
    </div>
  );
}
