import { useState } from "react";
import { ApiError, api } from "@/api/client";
import type { Position } from "@/api/types";
import Modal from "@/components/checklist/Modal";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

/** Optional notes on a trade you already logged: why you bought and what would prove you wrong. */
export default function NotesDialog({ position, onClose, onSaved }: { position: Position; onClose: () => void; onSaved: () => void }) {
  const [thesis, setThesis] = useState("");
  const [wrongIf, setWrongIf] = useState("");
  const [error, setError] = useState<string | null>(null);

  const save = async () => {
    try {
      await api.post(`/positions/${position.id}/notes`, { thesis, wrong_if: wrongIf });
      onSaved();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    }
  };

  return (
    <Modal title={`Notes for ${position.symbol}`} onClose={onClose}>
      <div className="flex flex-col gap-3">
        <label className="flex flex-col gap-1 text-sm">
          Why did I buy it?
          <Input value={thesis} onChange={(e) => setThesis(e.target.value)} />
        </label>
        <label className="flex flex-col gap-1 text-sm">
          What would prove me wrong?
          <Input value={wrongIf} onChange={(e) => setWrongIf(e.target.value)} />
        </label>
        {error && <p className="m-0 text-sm text-danger">{error}</p>}
        <div className="flex gap-2">
          <Button onClick={() => void save()} className="min-h-11">Save notes</Button>
          <Button variant="ghost" onClick={onClose} className="min-h-11">Cancel</Button>
        </div>
      </div>
    </Modal>
  );
}
