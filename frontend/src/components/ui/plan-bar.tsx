import Explain from "@/components/Explain";
import Num from "@/components/Num";
import { cn } from "@/lib/utils";

interface Props {
  stop: number | null | undefined;
  entry: number | null | undefined;
  target: number | null | undefined;
  /** Today's price: the marker. */
  current: number | null | undefined;
  /** Plain-language help, shown in an Explain tooltip. */
  explain?: string;
  /** Bar only, no figures underneath (for tight table cells). */
  compact?: boolean;
  className?: string;
}

/** Positions (0-100) of each level on a bar that spans every level and today's price. */
export function planPositions(stop: number, entry: number, target: number, current: number) {
  const lo = Math.min(stop, entry, target, current);
  const hi = Math.max(stop, entry, target, current);
  const at = (v: number) => (hi === lo ? 50 : ((v - lo) / (hi - lo)) * 100);
  return { stop: at(stop), entry: at(entry), target: at(target), current: at(current) };
}

/** Stop, entry and target as one bar (loss zone left of entry, gain zone right) with a marker for today's price. */
export function PlanBar({ stop, entry, target, current, explain, compact, className }: Props) {
  if (stop == null || entry == null || target == null || current == null) {
    return <span className="whitespace-nowrap text-muted-foreground">Not entered yet</span>;
  }
  const p = planPositions(stop, entry, target, current);
  return (
    <span className={cn("inline-flex flex-col gap-1 align-middle", className)}>
      <span
        className="relative block h-2 w-full min-w-16 rounded-full bg-muted"
        role="img"
        aria-label={`Stop ${stop}, entry ${entry}, target ${target}; price now ${current}`}
        title="Stop on the left, target on the right; the white line is today's price"
      >
        <span className="absolute top-0 h-2 rounded-l-full bg-neg/60" style={{ left: `${p.stop}%`, width: `${p.entry - p.stop}%` }} />
        <span className="absolute top-0 h-2 rounded-r-full bg-pos/60" style={{ left: `${p.entry}%`, width: `${p.target - p.entry}%` }} />
        <span className="absolute -top-0.5 h-3 w-px bg-muted-foreground" style={{ left: `${p.entry}%` }} />
        <span
          data-testid="plan-marker"
          className="absolute -top-1 h-4 w-0.5 rounded-sm bg-foreground"
          style={{ left: `calc(${p.current}% - 1px)` }}
        />
      </span>
      {compact ? null : (
        <span className="flex justify-between gap-2 text-xs text-muted-foreground">
          <span>Stop <Num value={stop} kind="inr" digits={2} /></span>
          <span>Entry <Num value={entry} kind="inr" digits={2} /></span>
          <span>Target <Num value={target} kind="inr" digits={2} /></span>
          {explain ? <Explain text={explain} /> : null}
        </span>
      )}
    </span>
  );
}
