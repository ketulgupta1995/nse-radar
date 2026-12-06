import { useState } from "react";
import { Link } from "react-router-dom";
import type { Strategy, StrategyStyle } from "../api/types";
import Explain from "../components/Explain";
import { StrategySwitches } from "../components/strategies/StrategySwitches";
import { StrategyShell } from "../components/strategies/StrategyShell";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { Chip } from "@/components/ui/chip";
import { EmptyState } from "@/components/ui/empty-state";
import { Select } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { TrackRecord } from "@/components/ui/track-record";
import { useApi } from "@/lib/query";
import { STYLE_HELP, STYLE_LABEL, STYLE_ORDER, type SortKey, sortStrategies } from "@/lib/strategies";
import { cn } from "@/lib/utils";

const WF_HELP =
  "Walk-forward check: using only the months before the latest full month, would this strategy have been in the top half of all strategies? Passing means its recent form was not a one-off.";
const SORT_HELP = "Live win rate = share of finished signals that made money. Backtest edge = how far the last 4-year test beat the Nifty 500 (else the 12-month one).";

export function StrategyCard({ s }: { s: Strategy }) {
  const wf = s.record?.wf;
  return (
    <Card className={cn("flex flex-col gap-3", !s.enabled && "opacity-70")} aria-label={s.name}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0">
          <h2 className="m-0 text-base font-semibold">
            <Link to={`/strategies/${s.id}`}>{s.name}</Link>
          </h2>
          <div className="mt-1 flex flex-wrap items-center gap-1.5">
            <Badge variant="info" title={STYLE_HELP[s.style]}>
              {STYLE_LABEL[s.style]}
            </Badge>
            {wf?.passes ? (
              <Badge variant="success">
                Passes walk-forward
                <Explain text={WF_HELP} />
              </Badge>
            ) : null}
            {s.pinned ? <Badge>Pinned</Badge> : null}
          </div>
        </div>
        <StrategySwitches s={s} />
      </div>
      <TrackRecord live={s.record?.live} bt12={s.record?.bt12} bt4y={s.record?.bt4y} />
      <p className="m-0 flex flex-wrap gap-x-4 text-xs text-muted-foreground">
        <span>{s.last_signal ? `Last signal ${s.last_signal}` : "No signal yet"}</span>
        {s.count > 0 ? (
          <Link to={`/ideas?strategy=${s.id}`}>
            {s.count} {s.count === 1 ? "stock" : "stocks"} flagged now
          </Link>
        ) : null}
      </p>
    </Card>
  );
}

function AllStrategies() {
  const { data, error, isLoading } = useApi<Strategy[]>("/strategies");
  const [style, setStyle] = useState<StrategyStyle | null>(null);
  const [sort, setSort] = useState<SortKey>("live");
  if (error) return <p className="text-danger" role="alert">{error.message}</p>;
  if (isLoading || !data) return <Skeleton className="h-48 w-full" />;
  const counts = new Map<StrategyStyle, number>();
  for (const s of data) counts.set(s.style, (counts.get(s.style) ?? 0) + 1);
  const shown = sortStrategies(data.filter((s) => style === null || s.style === style), sort);
  return (
    <>
      <div className="flex flex-wrap items-center gap-2">
        <Chip active={style === null} count={data.length} onClick={() => setStyle(null)}>
          All
        </Chip>
        {STYLE_ORDER.filter((k) => counts.has(k)).map((k) => (
          <Chip key={k} active={style === k} count={counts.get(k)} onClick={() => setStyle(style === k ? null : k)}>
            {STYLE_LABEL[k]}
          </Chip>
        ))}
        <label className="ml-auto flex items-center gap-1.5 text-sm text-muted-foreground">
          Sort by
          <Select value={sort} onChange={(e) => setSort(e.target.value as SortKey)} aria-label="Sort by">
            <option value="live">Live win rate</option>
            <option value="backtest">Backtest edge</option>
            <option value="name">Name</option>
          </Select>
          <Explain text={SORT_HELP} />
        </label>
      </div>
      {shown.length === 0 ? (
        <EmptyState title="No strategies here.">
          Pick another style, or make one with <Link to="/strategies/new">New strategy</Link>.
        </EmptyState>
      ) : (
        <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
          {shown.map((s) => (
            <StrategyCard key={s.id} s={s} />
          ))}
        </div>
      )}
      <p className="m-0 text-xs text-muted-foreground">Educational, rules-based output from public data. Not investment advice.</p>
    </>
  );
}

export default function Strategies() {
  return (
    <StrategyShell tab="all">
      <AllStrategies />
    </StrategyShell>
  );
}
