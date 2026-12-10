import { Pin } from "lucide-react";
import { useState } from "react";
import { ApiError, api } from "../../api/client";
import type { Strategy } from "../../api/types";
import Explain from "../Explain";
import { Switch } from "./Switch";
import { toast } from "@/components/ui/toaster";
import { invalidate } from "@/lib/query";
import { cn } from "@/lib/utils";

const HELP_ON =
  "On: the strategy's stocks appear on Home, in Ideas, in alerts and in the model portfolio. Off: you no longer see its stocks, but it keeps running in the background so its track record and weekly backtests stay up to date, and it can earn its way back. Positions the model portfolio already holds still play out.";
const HELP_PIN =
  "Pinned strategies always count when alerts decide which stocks are worth a notification, whatever the alert mode on the Settings page says.";

/** The on/off switch and the pin button of one strategy; each click is a PATCH. */
export function StrategySwitches({ s }: { s: Strategy }) {
  const [busy, setBusy] = useState(false);
  const patch = async (body: { enabled?: boolean; pinned?: boolean }, done: string) => {
    setBusy(true);
    try {
      await api.patch(`/strategies/${s.id}`, body);
      await invalidate("/strategies");
      toast.success(done);
    } catch (e) {
      toast.error(e instanceof ApiError || e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="flex items-center gap-3">
      <span className="inline-flex items-center gap-1.5 text-xs text-muted-foreground">
        <Switch
          checked={s.enabled}
          disabled={busy}
          label={`Enabled: ${s.name}`}
          onChange={(v) => void patch({ enabled: v }, `${s.name} is now ${v ? "on" : "off"}.`)}
        />
        {s.enabled ? "On" : "Off"}
        <Explain text={HELP_ON} />
      </span>
      <span className="inline-flex items-center gap-1 text-xs text-muted-foreground">
        <button
          type="button"
          aria-pressed={s.pinned}
          aria-label={`Pinned: ${s.name}`}
          disabled={busy}
          onClick={() => void patch({ pinned: !s.pinned }, s.pinned ? `${s.name} unpinned.` : `${s.name} pinned.`)}
          className={cn(
            "inline-flex h-7 w-7 cursor-pointer items-center justify-center rounded-control border bg-transparent focus-visible:outline-2 focus-visible:outline-ring disabled:cursor-wait disabled:opacity-60",
            s.pinned ? "border-accent text-accent" : "border-border text-muted-foreground hover:text-foreground",
          )}
        >
          <Pin size={14} aria-hidden />
        </button>
        Pin
        <Explain text={HELP_PIN} />
      </span>
    </div>
  );
}
