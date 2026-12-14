import { useState } from "react";
import { ApiError, api } from "@/api/client";
import type { Position, Suggest } from "@/api/types";
import Explain from "@/components/Explain";
import Modal from "@/components/checklist/Modal";
import { Switch } from "@/components/strategies/Switch";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useApi } from "@/lib/query";

interface Props {
  symbol: string;
  /** Planned or last price, used as the starting price. */
  price: number | null;
  stop: number | null;
  /** The order slip's target: when given, the slip's stop and target are saved with the position. */
  target?: number | null;
  onClose: () => void;
  onSaved: (p: Position) => void;
}

const today = () => new Date().toISOString().slice(0, 10);

/** "I bought" (Q7f): price, number of shares and date, prefilled. One button saves it.
 * The Paper switch logs a practice trade instead, with no money at risk (SPEC §21). */
export default function BuyDialog({ symbol, price, stop, target, onClose, onSaved }: Props) {
  const q = new URLSearchParams({ symbol });
  if (price != null) q.set("entry", String(price));
  if (stop != null && price != null && stop < price) q.set("stop", String(stop));
  const [entry, setEntry] = useState<string | null>(null);
  const [qty, setQty] = useState<string | null>(null);
  const [date, setDate] = useState(today());
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [paper, setPaper] = useState(false);
  // a real buy before ladder stage 2 is sized with the ₹500 cap; practice with your own setting (§22.8)
  if (paper) q.set("paper", "true");
  const { data: suggest } = useApi<Suggest>(`/positions/suggest?${q}`);

  const shownPrice = entry ?? String(price ?? suggest?.last_close ?? "");
  const shownQty = qty ?? (suggest && suggest.qty > 0 ? String(suggest.qty) : "");

  const save = async () => {
    setSaving(true);
    setError(null);
    try {
      const body: Record<string, unknown> = { symbol, entry_date: date, paper };
      if (shownPrice) body.entry_price = Number(shownPrice);
      if (shownQty) body.qty = Number(shownQty);
      if (target != null) {
        // the levels the order slip showed (the server drops any that no longer fit the price paid)
        if (stop != null) body.stop = stop;
        body.target = target;
      }
      onSaved(await api.post<Position>("/positions/quick", body));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal title={paper ? `Paper buy: ${symbol}` : `I bought ${symbol}`} onClose={onClose}>
      <div className="flex flex-col gap-3">
        <div className="flex items-center gap-2 text-sm">
          <Switch checked={paper} onChange={setPaper} label="Paper trade" />
          <span>
            Paper trade
            <Explain text="Practise without money: the trade goes through the same steps (alerts, I sold, results) but is kept apart from your real results. Your paper record is shown next to the model portfolio." />
          </span>
        </div>
        <label className="flex flex-col gap-1 text-sm">
          <span>
            {paper ? "Price I would have paid per share" : "Price I paid per share"}
            <Explain text="What you actually paid for each share, in rupees. Pre-filled with the plan's buy price or the latest close." />
          </span>
          <Input type="number" inputMode="decimal" step="any" value={shownPrice} onChange={(e) => setEntry(e.target.value)} />
        </label>
        <label className="flex flex-col gap-1 text-sm">
          <span>
            Number of shares
            <Explain text="Pre-filled so that hitting the stop loses about the share of your capital set in Settings (risk per trade)." />
          </span>
          <Input type="number" inputMode="numeric" step="1" value={shownQty} onChange={(e) => setQty(e.target.value)} />
        </label>
        <label className="flex flex-col gap-1 text-sm">
          <span>{paper ? "Date of the paper buy" : "Date I bought"}</span>
          <Input type="date" value={date} onChange={(e) => setDate(e.target.value)} />
        </label>
        {error && <p className="m-0 text-sm text-danger">{error}</p>}
        <div className="flex flex-wrap gap-2">
          <Button onClick={() => void save()} disabled={saving} className="min-h-11">
            Save
          </Button>
          <Button variant="ghost" onClick={onClose} className="min-h-11">
            Cancel
          </Button>
        </div>
      </div>
    </Modal>
  );
}
