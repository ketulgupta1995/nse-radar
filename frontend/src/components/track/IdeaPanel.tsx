import type { Idea, IdeaSeen } from "../../api/types";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";

export const BEST_WORST =
  "The highest and lowest the price went while the idea was running, in units of risk. A stopped-out idea with a big best point means the target may be too far away; a winner with a deep worst point means the stop was nearly hit.";

export const STATUS_LABEL: Record<string, string> = { open: "Open", pending: "Pending", closed: "Closed", no_data: "No data" };

export function ideaStatus(i: Idea): string {
  return i.outcome?.status ?? "pending";
}

export function StatusPill({ status }: { status: string }) {
  const variant = status === "open" ? "info" : status === "pending" ? "warning" : "neutral";
  return <Badge variant={variant}>{STATUS_LABEL[status] ?? status}</Badge>;
}

export function seenLabel(s: IdeaSeen): string {
  if (s.source === "replay") return `${s.strategy_name ?? "Strategy"} (replayed)`;
  return s.source === "screen" || s.source === "strategy" ? (s.strategy_name ?? "Strategy") : `Shortlist #${s.rank ?? "?"}`;
}

export function R({ value, className }: { value: number | null | undefined; className?: string }) {
  if (value === null || value === undefined) return <span className={cn("num", className)}>—</span>;
  const s = `${value > 0 ? "+" : ""}${value.toFixed(1)}R`;
  return <span className={cn("num", value > 0 ? "pos" : value < 0 ? "neg" : "", className)}>{s}</span>;
}
