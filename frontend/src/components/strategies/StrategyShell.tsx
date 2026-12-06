import type { JSX, ReactNode } from "react";
import { Link } from "react-router-dom";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

export type StrategyTab = "all" | "backtests" | "batches" | "model";
const TABS: { key: StrategyTab; label: string; to: string }[] = [
  { key: "all", label: "All strategies", to: "/strategies" },
  { key: "backtests", label: "Backtests", to: "/strategies/backtests" },
  { key: "batches", label: "Batches", to: "/strategies/backtests/batches" },
  { key: "model", label: "Model portfolio", to: "/strategies/model" },
];

/** The Strategies page frame: heading, "New strategy" and the four sub-tabs (each is its own route). */
export function StrategyShell({ tab, children }: { tab: StrategyTab; children: ReactNode }) {
  return (
    <div className="strategies-page flex flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="m-0 font-display text-3xl">Strategies</h1>
        <Button asChild>
          <Link to="/strategies/new">New strategy</Link>
        </Button>
      </div>
      <nav aria-label="Strategies sections" className="-mb-px flex gap-1 overflow-x-auto border-b border-border">
        {TABS.map((t) => (
          <Link
            key={t.key}
            to={t.to}
            aria-current={t.key === tab ? "page" : undefined}
            className={cn(
              "-mb-px whitespace-nowrap border-b-2 px-3 py-1.5 text-sm no-underline",
              t.key === tab ? "border-accent text-foreground" : "border-transparent text-muted-foreground hover:text-foreground",
            )}
          >
            {t.label}
          </Link>
        ))}
      </nav>
      {children}
    </div>
  );
}

/** A route element wrapped in the Strategies frame. */
export function inStrategies(tab: StrategyTab, page: ReactNode): JSX.Element {
  return <StrategyShell tab={tab}>{page}</StrategyShell>;
}
