import Explain from "@/components/Explain";
import Num from "@/components/Num";
import type { TrackBacktest, TrackLive } from "@/api/types";
import { cn } from "@/lib/utils";

/** Below this many trades a result is too small to trust (SPEC §19.2). */
export const EARLY_DAYS_N = 20;

interface Props {
  live: TrackLive | null | undefined;
  bt12: TrackBacktest | null | undefined;
  bt4y: TrackBacktest | null | undefined;
  className?: string;
}

function Row({ label, n, nLabel, explain, children }: { label: string; n: number; nLabel: string; explain: string; children: React.ReactNode }) {
  const early = n < EARLY_DAYS_N;
  return (
    <div className={cn("flex flex-wrap items-baseline gap-x-3 gap-y-0.5", early && "text-muted-foreground")} data-early={early}>
      <span className="w-28 text-sm font-medium">
        {label}
        <Explain text={explain} />
      </span>
      <span className="text-sm">{children}</span>
      <span className="text-xs">
        {nLabel}
        {early ? " · early days" : ""}
      </span>
    </div>
  );
}

function Backtest({ b }: { b: TrackBacktest }) {
  return (
    <>
      Yearly return <Num value={b.cagr} kind="pct" /> · vs market <Num value={b.excess} kind="pct" /> · won <Num value={b.win_rate} kind="pct" digits={0} />
    </>
  );
}

/** How a strategy has done: real signals first, then the weekly backtests. Small samples are greyed. */
export function TrackRecord({ live, bt12, bt4y, className }: Props) {
  return (
    <div className={cn("flex flex-col gap-1.5", className)}>
      {live ? (
        <Row
          label="Live signals"
          n={live.n}
          nLabel={`${live.n} trades${live.replayed_n > 0 ? ` (${live.replayed_n} replayed from past data)` : ""}`}
          explain="Signals this strategy gave since tracking began, and how they ended. Replayed ones are past days re-run with today's rules, not live calls. R is the result in multiples of the amount risked (1 R = the planned loss)."
        >
          Won <Num value={live.win_rate} kind="pct" digits={0} /> · average result <Num value={live.avg_r} digits={2} /> R
        </Row>
      ) : (
        <div className="text-sm text-muted-foreground">No live signals yet · early days</div>
      )}
      {bt12 ? (
        <Row label="Last 12 months" n={bt12.trades} nLabel={`${bt12.trades} trades`} explain="The weekly test of this strategy on the last 12 months of prices.">
          <Backtest b={bt12} />
        </Row>
      ) : null}
      {bt4y ? (
        <Row label="Last 4 years" n={bt4y.trades} nLabel={`${bt4y.trades} trades`} explain="The weekly test of this strategy on the last 4 years of prices.">
          <Backtest b={bt4y} />
        </Row>
      ) : null}
    </div>
  );
}
