import { useCallback, type MouseEvent, type ReactNode } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import type { PriceSeries } from "@/api/types";
import PriceChart from "@/components/chart/PriceChart";
import { Button } from "@/components/ui/button";
import { SidePanel } from "@/components/ui/side-panel";
import { Skeleton } from "@/components/ui/skeleton";
import { useApi } from "@/lib/query";
import SummaryStrip from "./SummaryStrip";

const PARAM = "peek";

/** `open(sym)` shows the side panel for a stock by putting `?peek=SYM` in the URL; `close()` removes it. */
export function usePeek() {
  const [params, setParams] = useSearchParams();
  const symbol = params.get(PARAM);
  const open = useCallback(
    (sym: string) =>
      setParams((p) => {
        const next = new URLSearchParams(p);
        next.set(PARAM, sym.toUpperCase());
        return next;
      }),
    [setParams],
  );
  const close = useCallback(
    () =>
      setParams((p) => {
        const next = new URLSearchParams(p);
        next.delete(PARAM);
        return next;
      }),
    [setParams],
  );
  return { symbol, open, close };
}

interface LinkProps {
  symbol: string;
  className?: string;
  children?: ReactNode;
  onClick?: (e: MouseEvent<HTMLAnchorElement>) => void;
}

/** A stock link for lists: a plain click opens the side panel, Ctrl/Cmd/Shift or a middle click goes to the full page. */
export function StockLink({ symbol, className, children, onClick }: LinkProps) {
  const { open } = usePeek();
  return (
    <Link
      to={`/stock/${encodeURIComponent(symbol)}`}
      className={className}
      onClick={(e) => {
        onClick?.(e);
        if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
        e.preventDefault();
        open(symbol);
      }}
    >
      {children ?? symbol}
    </Link>
  );
}

function sixMonthsAgo(): string {
  const d = new Date();
  d.setDate(d.getDate() - 200);
  return d.toISOString().slice(0, 10);
}

function MiniChart({ symbol }: { symbol: string }) {
  const q = new URLSearchParams({ start: sixMonthsAgo(), indicators: "" });
  const { data, isLoading } = useApi<PriceSeries>(`/prices/${encodeURIComponent(symbol)}?${q}`);
  if (isLoading) return <Skeleton className="h-56" />;
  if (!data || data.bars.length === 0) return <p className="text-sm text-muted-foreground">No prices for this stock yet.</p>;
  return <PriceChart data={data} active={[]} catalogue={[]} mini />;
}

/** The global side panel (bottom sheet on a phone): the summary strip, a 6-month chart and a link to the full page. */
export default function StockPeek() {
  const { symbol, close } = usePeek();
  const navigate = useNavigate();
  if (!symbol) return null;
  const page = `/stock/${encodeURIComponent(symbol)}`;
  return (
    <SidePanel
      open
      onOpenChange={(o) => !o && close()}
      title={symbol}
      footer={
        <Button asChild>
          <Link to={page}>Open full page</Link>
        </Button>
      }
    >
      <div className="flex flex-col gap-4">
        <MiniChart symbol={symbol} />
        <SummaryStrip symbol={symbol} onAsk={() => navigate(`${page}?ask=1`)} />
      </div>
    </SidePanel>
  );
}
