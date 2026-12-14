import { useState } from "react";
import { Link } from "react-router-dom";
import { ApiError, api } from "@/api/client";
import type { Position } from "@/api/types";
import { Button } from "@/components/ui/button";
import { toast } from "@/components/ui/toaster";
import { invalidate } from "@/lib/query";

export interface IdeaPlan {
  entry: number;
  stop: number;
  target: number;
}

/** Link to the order slip, carrying the idea's plan in the address. */
export function slipPath(symbol: string, plan: IdeaPlan): string {
  const q = new URLSearchParams({ entry: String(plan.entry), stop: String(plan.stop), target: String(plan.target) });
  return `/trades/slip/${encodeURIComponent(symbol)}?${q}`;
}

/** One-tap practice buy of an idea (SPEC §22.7); real Buy stays hidden until ladder stage 2 (N059). */
export default function IdeaBuyActions({
  symbol,
  plan,
  strategyId = null,
}: {
  symbol: string;
  plan: IdeaPlan;
  /** The idea's strategy, so the paper trade is credited to it. */
  strategyId?: number | null;
}) {
  const [busy, setBusy] = useState(false);
  const paperBuy = async () => {
    setBusy(true);
    try {
      const p = await api.post<Position>("/positions/quick", {
        symbol,
        entry_price: plan.entry,
        stop: plan.stop,
        target: plan.target,
        ...(strategyId != null ? { strategy_id: strategyId } : {}),
        paper: true,
      });
      await Promise.all([invalidate("/positions"), invalidate("/home"), invalidate("/paper")]);
      toast.success(`Paper buy logged: ${p.qty} ${symbol}. No real money used.`);
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="mt-2 flex flex-wrap gap-2" onClick={(e) => e.stopPropagation()}>
      <Button className="min-h-11 md:min-h-8" disabled={busy} onClick={() => void paperBuy()} title="Practise this idea with no real money">
        Paper buy
      </Button>
      <Button asChild variant="outline" className="min-h-11 md:min-h-8">
        <Link to={slipPath(symbol, plan)}>Order slip</Link>
      </Button>
    </div>
  );
}
