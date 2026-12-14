import { useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import type { Suggest } from "@/api/types";
import Explain from "@/components/Explain";
import Modal from "@/components/checklist/Modal";
import Num from "@/components/Num";
import BuyDialog from "@/components/trades/BuyDialog";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { toast } from "@/components/ui/toaster";
import { invalidate, useApi } from "@/lib/query";
import { copyText, slipAdvice } from "@/lib/orderSlip";
import { useIsPhone } from "@/lib/useIsPhone";

const num = (v: string | null): number | null => {
  const n = v === null ? NaN : Number(v);
  return Number.isFinite(n) && n > 0 ? n : null;
};

function Row({ label, explain, children }: { label: string; explain: string; children: React.ReactNode }) {
  return (
    <div className="flex items-baseline justify-between gap-3 border-b border-border py-2 last:border-0">
      <span className="text-sm text-muted-foreground">
        {label}
        <Explain text={explain} />
      </span>
      <span className="font-display text-xl">{children}</span>
    </div>
  );
}

/** The order slip (SPEC §22.7): what to type into your broker. A full-screen sheet on a phone. */
export default function OrderSlip() {
  const { symbol: raw = "" } = useParams();
  const symbol = raw.toUpperCase();
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const phone = useIsPhone();
  const [placing, setPlacing] = useState(false);

  const entryQ = num(params.get("entry"));
  const stopQ = num(params.get("stop"));
  const targetQ = num(params.get("target"));
  const q = new URLSearchParams({ symbol });
  if (entryQ != null) q.set("entry", String(entryQ));
  if (stopQ != null && entryQ != null && stopQ < entryQ) q.set("stop", String(stopQ));
  const { data: s, isLoading, error } = useApi<Suggest>(`/positions/suggest?${q}`);

  // the same levels the server sized the order on (an unusable stop or target falls back to the suggested
  // one), so the slip, the copy text and "I placed it" all carry one quantity and one set of levels
  const limit = entryQ ?? s?.last_close ?? null;
  const stop = limit != null && stopQ != null && stopQ < limit ? stopQ : (s?.suggested_stop ?? null);
  const target = limit != null && targetQ != null && targetQ > limit ? targetQ : (s?.suggested_target ?? null);
  const ready = s && limit != null && stop != null && target != null && s.qty > 0;
  const advice = slipAdvice();

  const copy = async () => {
    if (!ready) return;
    try {
      await navigator.clipboard.writeText(copyText({ symbol, qty: s.qty, limit, stop, target }));
      toast.success("Copied. Paste it into your broker's app.");
    } catch {
      toast.error("Could not copy. Type the numbers in by hand.");
    }
  };

  const body = (
    <div className="flex flex-col gap-3">
      {isLoading ? (
        <Skeleton className="h-48 w-full" />
      ) : error ? (
        <p className="m-0 text-sm text-danger" role="alert">{error.message}</p>
      ) : !ready && s && limit != null && limit > (s.capital * 20) / 100 ? (
        <p className="m-0 text-sm">
          One share of {symbol} costs more than 20% of your capital (set in Settings), so no number of shares fits
          this plan safely. Skip this one.
        </p>
      ) : !ready ? (
        <p className="m-0 text-sm">
          There is no safe number of shares for {symbol} with this plan (the stop must be below the buy price, and the
          price must fit your capital in Settings).
        </p>
      ) : (
        <>
          <p className="m-0 font-medium" data-testid="slip-advice">
            {advice.headline}
            <Explain text={advice.hint} />
          </p>
          <div>
            <Row label="Limit price" explain="The most you will pay for each share. Your order fills at this price or lower.">
              <Num value={limit} kind="inr" digits={2} />
            </Row>
            <Row label="Number of shares" explain="Worked out from your capital and the risk you accept per trade in Settings, and never more than 20% of your capital in one stock.">
              <Num value={s.qty} />
            </Row>
            <Row label="Stop-loss" explain="If the price falls to this level, sell to limit the loss.">
              <Num value={stop} kind="inr" digits={2} />
            </Row>
            <Row label="Target" explain="The price where the plan says to take the profit.">
              <Num value={target} kind="inr" digits={2} />
            </Row>
            <Row label="Money needed" explain="Shares times the limit price: the cash this order uses.">
              <Num value={s.money_needed} kind="inr" />
            </Row>
            <Row label="Money at risk" explain="Shares times the gap between the limit price and the stop-loss: what you lose if the stop is hit.">
              <Num value={s.money_at_risk} kind="inr" />
            </Row>
          </div>
          {s.capped && (
            <p className="m-0 text-xs text-muted-foreground">
              The share count is held down so this trade is at most 20% of your capital.
            </p>
          )}
          <div className="flex flex-wrap gap-2">
            <Button className="min-h-11 md:min-h-8" variant="outline" onClick={() => void copy()}>
              Copy for your broker
            </Button>
            <Button className="min-h-11 md:min-h-8" onClick={() => setPlacing(true)}>
              I placed it
            </Button>
          </div>
          <p className="disclaimer m-0">Ideas to research, not advice. Prices are from the last close.</p>
        </>
      )}
    </div>
  );

  return (
    <>
      {phone ? (
        <Modal title={`Order slip: ${symbol}`} onClose={() => navigate(-1)}>
          {body}
        </Modal>
      ) : (
        <Card className="max-w-lg">
          <h1 className="font-display">Order slip: {symbol}</h1>
          {body}
        </Card>
      )}
      {placing && ready && (
        <BuyDialog
          symbol={symbol}
          price={limit}
          stop={stop}
          target={target}
          onClose={() => setPlacing(false)}
          onSaved={(p) => {
            setPlacing(false);
            void invalidate("/positions");
            toast.success(`Logged your ${p.symbol} buy`);
            navigate("/trades");
          }}
        />
      )}
    </>
  );
}
