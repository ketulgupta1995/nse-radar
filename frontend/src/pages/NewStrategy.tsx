import type { ColumnDef } from "@tanstack/react-table";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ApiError, api } from "@/api/client";
import type {
  Backtest,
  ExitDefInfo,
  ExitSpec,
  MetricSet,
  Strategy,
  StrategyPreview,
  StrategyPreviewStart,
  StrategyStyle,
} from "@/api/types";
import ExitEditor from "@/components/backtests/ExitEditor";
import { METRIC_EXPLAIN } from "@/components/backtests/MetricCards";
import Explain from "@/components/Explain";
import Num from "@/components/Num";
import DescribeScreen, { type Accepted } from "@/components/screens/DescribeScreen";
import RuleBuilder from "@/components/rules/RuleBuilder";
import type { RuleMeta } from "@/components/rules/OperandPicker";
import { StockLink } from "@/components/stock/peek";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Chip } from "@/components/ui/chip";
import { DataTable } from "@/components/ui/data-table";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { toast } from "@/components/ui/toaster";
import { EXIT_SETS } from "@/lib/backtests";
import { invalidate, useApi } from "@/lib/query";
import { emptyRule, type Rule } from "@/lib/rules";
import { runOkItems, runWaitText, waitForRun } from "@/lib/runs";
import { loadRuntime } from "@/lib/useRuntime";

const STYLES: { value: StrategyStyle; label: string; help: string }[] = [
  { value: "quality", label: "Quality", help: "Strong, profitable companies bought when they look healthy." },
  { value: "trend", label: "Trend", help: "Stocks already rising steadily, held while the trend lasts." },
  { value: "breakout", label: "Breakout", help: "Stocks pushing above a recent high." },
  { value: "pullback", label: "Pullback", help: "Rising stocks that dipped a little, bought on the dip." },
  { value: "dip", label: "Dip", help: "Sharp short-term falls, bought for a quick bounce." },
  { value: "pattern", label: "Pattern", help: "Chart patterns such as tight bases." },
  { value: "custom", label: "Custom", help: "Anything that doesn't fit the other styles." },
];

const PREVIEW_ROWS = 50;
const BACKTEST_DAYS = 4 * 365 + 1; // the same window as the weekly 4-year check
type PreviewRow = StrategyPreview["rows"][number];

const msg = (e: unknown) => (e instanceof ApiError || e instanceof Error ? e.message : String(e));
const isoDay = (d: Date) => d.toISOString().slice(0, 10);
const sameExits = (a: ExitSpec[], b: ExitSpec[]) => JSON.stringify(a) === JSON.stringify(b);

/** Config for the instant check: the last 4 years, the same window as the weekly backtests (SPEC §19.1). */
export function fourYearConfig(exits: ExitSpec[], today: Date = new Date()) {
  const start = new Date(today.getTime() - BACKTEST_DAYS * 864e5);
  const tomorrow = new Date(today.getTime() + 864e5);
  return { exits, start: isoDay(start), end: null, oos_start: isoDay(tomorrow) };
}

function Result({ id, m }: { id: number; m: MetricSet }) {
  return (
    <Card className="flex flex-col gap-2" aria-label="Backtest result">
      <h2 className="font-display text-xl">Last 4 years</h2>
      <p className="muted">
        What this rule would have done over the last 4 years, with the sell plan above. Past results don't promise
        future ones.
      </p>
      <dl className="m-0 grid grid-cols-2 gap-3 md:grid-cols-5">
        {[
          ["Yearly return", METRIC_EXPLAIN.cagr, <Num key="c" value={m.cagr} kind="pct" colored />],
          ["Beat the index by", METRIC_EXPLAIN.excess, <Num key="e" value={m.excess} kind="pct" colored />],
          ["Worst fall", METRIC_EXPLAIN.drawdown, <Num key="d" value={m.max_drawdown} kind="pct" colored />],
          ["Winning trades", METRIC_EXPLAIN.winRate, <Num key="w" value={m.win_rate} kind="pct" digits={0} />],
          ["Number of trades", METRIC_EXPLAIN.trades, <Num key="t" value={m.trades} />],
        ].map(([label, help, value]) => (
          <div key={String(label)} className="rounded-card border border-border p-2">
            <dt className="text-xs text-muted-foreground">
              {label}
              <Explain text={String(help)} />
            </dt>
            <dd className="m-0 font-display text-xl">{value}</dd>
          </div>
        ))}
      </dl>
      <Link to={`/strategies/backtests/${id}`}>Open the full backtest</Link>
    </Card>
  );
}

interface Props {
  /** Dropdown contents for the rule builder (tests); otherwise it fetches them. */
  meta?: RuleMeta;
}

export default function NewStrategy({ meta }: Props) {
  const navigate = useNavigate();
  const defs = useApi<ExitDefInfo[]>("/backtests/exits").data ?? [];
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [style, setStyle] = useState<StrategyStyle>("custom");
  const [rule, setRule] = useState<Rule>(emptyRule());
  const [exits, setExits] = useState<ExitSpec[]>(() => structuredClone(EXIT_SETS[0].exits));
  const [busy, setBusy] = useState<"preview" | "save" | null>(null);
  const [waiting, setWaiting] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [preview, setPreview] = useState<StrategyPreview | null>(null);
  const [result, setResult] = useState<{ id: number; m: MetricSet } | null>(null);
  const alive = useRef(true);
  const builderRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    alive.current = true;
    return () => void (alive.current = false);
  }, []);

  const activeSet = EXIT_SETS.findIndex((s) => sameExits(s.exits, exits));
  const noExits = exits.length === 0;

  const loadAccepted = (a: Accepted, focus: boolean) => {
    if (!name.trim()) setName(a.name);
    if (a.description) setDescription(a.description);
    setRule(a.rule);
    setPreview(null);
    if (focus) setTimeout(() => builderRef.current?.focus(), 0);
  };

  /** Runs a job and waits for it; returns the run, or null when the page was left. */
  const waitFor = async (runId: number) => {
    const rt = await loadRuntime();
    const run = await waitForRun(runId, (r) => setWaiting(runWaitText(r, rt)), () => !alive.current);
    if (run && run.status !== "done") throw new Error(run.message ?? `The run was ${run.status}.`);
    return run;
  };

  const tryNow = async () => {
    setBusy("preview");
    setError(null);
    setPreview(null);
    try {
      const { run_id } = await api.post<StrategyPreviewStart>("/strategies/preview", { entry_rule: rule });
      const run = await waitFor(run_id);
      if (!run) return;
      const items = await runOkItems(run_id);
      setPreview({
        count: run.ok,
        rows: items.map((i) => ({ symbol: i.key, values: JSON.parse(i.detail ?? "{}") as PreviewRow["values"] })),
      });
    } catch (e) {
      setError(msg(e));
    } finally {
      if (alive.current) {
        setBusy(null);
        setWaiting(null);
      }
    }
  };

  const save = async () => {
    if (!name.trim()) return setError("Give the strategy a name first.");
    if (noExits) return setError("Pick a sell plan first: a strategy needs at least one exit.");
    setBusy("save");
    setError(null);
    setResult(null);
    try {
      const saved = await api.post<Strategy>("/strategies", {
        name: name.trim(),
        description: description.trim() || null,
        style,
        entry_rule: rule,
        exits,
      });
      void invalidate("/strategies");
      toast.success(`Saved "${saved.name}".`);
      const made = await api.post<{ id: number; run_id: number }>(`/strategies/${saved.id}/backtest`, {
        name: `${saved.name} (4-year check)`,
        config: fourYearConfig(exits),
      });
      if (!(await waitFor(made.run_id))) return;
      const bt = await api.get<Backtest>(`/backtests/${made.id}`);
      if (bt.metrics?.is && alive.current) setResult({ id: made.id, m: bt.metrics.is });
    } catch (e) {
      setError(msg(e));
    } finally {
      if (alive.current) {
        setBusy(null);
        setWaiting(null);
      }
    }
  };

  const columns = preview?.rows[0] ? Object.keys(preview.rows[0].values) : [];
  const previewCols = useMemo<ColumnDef<PreviewRow>[]>(
    () => [
      {
        id: "symbol",
        header: "Stock",
        accessorFn: (r) => r.symbol,
        meta: { phone: "title" },
        cell: ({ row }) => <StockLink symbol={row.original.symbol} className="font-mono">{row.original.symbol}</StockLink>,
      },
      ...columns.map<ColumnDef<PreviewRow>>((c) => ({
        id: `v:${c}`,
        header: c,
        meta: { right: true },
        sortUndefined: "last",
        accessorFn: (r) => r.values[c] ?? undefined,
        cell: ({ row }) => <Num value={row.original.values[c]} digits={2} />,
      })),
    ],
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [columns.join("|")],
  );

  const field = "flex flex-col gap-1 md:flex-row md:items-center md:gap-2";
  const working = busy !== null;
  return (
    <div className="flex flex-col gap-4">
      <div>
        <h1 className="font-display">New strategy</h1>
        <p className="muted">
          A strategy is a buy rule, a sell plan and a style. Try the rule on today's prices first, then save it: it is
          checked against the last 4 years straight away.
        </p>
      </div>
      <Card className="flex flex-col gap-3">
        <label className={field}>
          Name <Input className="h-10 w-full md:flex-1" value={name} onChange={(e) => setName(e.target.value)} />
        </label>
        <label className={field}>
          What it looks for{" "}
          <Input className="h-10 w-full md:flex-1" value={description} onChange={(e) => setDescription(e.target.value)} />
        </label>
        <label className={field}>
          <span>
            Style
            <Explain text="The kind of market this strategy suits. Today's market mood (shown on Home) favours some styles over others, and Ideas can be filtered by style." />
          </span>
          <Select aria-label="Style" className="h-10 w-full md:w-48" value={style} onChange={(e) => setStyle(e.target.value as StrategyStyle)}>
            {STYLES.map((s) => (
              <option key={s.value} value={s.value} title={s.help}>{s.label}</option>
            ))}
          </Select>
        </label>
      </Card>
      <Card className="flex flex-col gap-3">
        <h2 className="font-display text-xl">Buy rule</h2>
        <DescribeScreen onAccept={loadAccepted} />
        <div ref={builderRef} tabIndex={-1}>
          <RuleBuilder value={rule} meta={meta} onChange={(r) => { setRule(r); setPreview(null); }} />
        </div>
      </Card>
      <Card className="flex flex-col gap-3">
        <h2 className="font-display text-xl">
          Sell plan
          <Explain text="When to get out. A stop sells if the price falls too far, a target sells at a profit goal, a time stop sells after a set number of days. Pick a ready-made set, then fine-tune it." />
        </h2>
        <div className="flex flex-wrap gap-2" role="group" aria-label="Sell plan sets">
          {EXIT_SETS.map((s, i) => (
            <Chip key={s.label} active={activeSet === i} onClick={() => setExits(structuredClone(s.exits))}>
              {s.label}
            </Chip>
          ))}
          <Chip active={activeSet === -1 && !noExits} disabled>Custom</Chip>
        </div>
        <ExitEditor defs={defs} value={exits} onChange={setExits} />
        {noExits && <p className="neg" role="alert">A strategy needs at least one exit before it can be saved.</p>}
      </Card>
      <div className="flex flex-col gap-2 md:flex-row">
        <Button variant="outline" className="h-10" disabled={working} onClick={tryNow}>
          {busy === "preview" ? "Checking…" : "Try it now"}
        </Button>
        <Button className="h-10" disabled={working || noExits} onClick={save}>
          {busy === "save" ? "Saving…" : "Save and check the last 4 years"}
        </Button>
        <Button variant="ghost" className="h-10" onClick={() => navigate(-1)}>Cancel</Button>
      </div>
      {working && waiting && <p className="text-muted-foreground" role="status">Working on it. {waiting}</p>}
      {error && <p className="neg" role="alert">{error}</p>}
      {preview && (
        <Card>
          <p>
            <strong>{preview.count}</strong> {preview.count === 1 ? "stock matches" : "stocks match"} right now
            {preview.count > PREVIEW_ROWS ? ` (showing the first ${PREVIEW_ROWS})` : ""}. Nothing was saved.
          </p>
          {preview.rows.length > 0 && (
            <DataTable columns={previewCols} data={preview.rows.slice(0, PREVIEW_ROWS)} getRowId={(r) => r.symbol} />
          )}
        </Card>
      )}
      {result && <Result id={result.id} m={result.m} />}
      <p className="disclaimer">Educational, rules-based output from public data. Not investment advice.</p>
    </div>
  );
}
