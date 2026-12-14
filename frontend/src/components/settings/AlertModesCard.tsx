import { useState } from "react";
import { api } from "../../api/client";
import type { AlertMode, AlertModes } from "../../api/types";
import Explain from "../Explain";
import Num from "../Num";
import SettingsSection from "../SettingsSection";
import { invalidate, useApi } from "@/lib/query";

export const MODES: { id: AlertMode; label: string; text: string }[] = [
  { id: "combined", label: "Combined (recommended)", text: "Only stocks from strategies that have been working lately, and at most 5 a day." },
  { id: "walkforward", label: "Recently working", text: "Stocks flagged by a strategy that passed the recent-months check, or one you pinned." },
  { id: "backtest", label: "Beat the market in tests", text: "Stocks flagged by a strategy that beat the market in its past-year test, or one you pinned." },
  { id: "agreement", label: "Strategies agree", text: "Stocks flagged by 2 or more strategies, or by 1 while its sector is among the strongest." },
  { id: "top5", label: "Top 5 a day", text: "Every flagged stock is scored; only the best 5 each day alert you." },
  { id: "watchlist", label: "Watchlist only", text: "No alerts when a strategy flags a stock you follow; only the always-on alerts below." },
];

const COLUMNS: [string, string][] = [
  ["Alerts sent", "How many alerts this mode would have sent over the last 14 days, one per stock per day."],
  ["Stocks", "How many different stocks those alerts were about."],
  ["Average move after", "The average gain or loss of those stocks since the alert, after costs. Trades still open count at today's price."],
  ["Hit target", "Of the alerts that have a result, the share where the stock reached its target price."],
];

/** Settings card: pick the alert mode and compare what each would have sent (SPEC §19.3). */
export default function AlertModesCard() {
  const { data } = useApi<AlertModes>("/alerts/modes");
  const [picked, setPicked] = useState<AlertMode | null>(null);
  const current = picked ?? data?.mode ?? "combined";
  const compare = data?.compare;

  const save = async () => {
    await api.put("/settings", { alert_mode: current });
    await invalidate("/alerts/modes");
    setPicked(null);
  };

  return (
    <SettingsSection title="Alerts" onSave={save}>
      <p className="muted">
        New ideas for stocks you don't follow never alert you; they show in the evening plan. Choose when a strategy
        newly flagging a stock on your watchlist or one you hold is worth an alert. These alerts are always on, in every mode:
        reached your buy price, close to your stop, stop or target hit, results within 3 days, important news, and time stops.
      </p>
      <div role="radiogroup" aria-label="Alert mode" className="mt-2 grid gap-2">
        {MODES.map((m) => (
          <label key={m.id} className="flex cursor-pointer items-start gap-2">
            <input
              type="radio" name="alert_mode" value={m.id} checked={current === m.id}
              onChange={() => setPicked(m.id)} className="mt-1"
            />
            <span>
              <b>{m.label}</b>
              <span className="muted block">{m.text}</span>
            </span>
          </label>
        ))}
      </div>
      <p className="muted mt-2">Saving switches the mode for the next check.</p>

      <h3 className="mt-4 font-display text-base">
        What each mode would have sent in the last {compare?.days ?? 14} days
        <Explain text="Replays the recent flagged stocks under each mode so you can see how many alerts you would get and how those stocks did afterwards. It judges past days with today's strategy track records and sector ranks, so treat it as a rough guide. Updated every time alerts are checked." />
      </h3>
      {!compare ? (
        <p className="muted">Not worked out yet. It appears after the next alert check.</p>
      ) : (
        <div className="overflow-x-auto">
          <table aria-label="Alert mode comparison">
            <thead>
              <tr>
                <th>Mode</th>
                {COLUMNS.map(([name, help]) => (
                  <th key={name} className="text-right">{name}<Explain text={help} /></th>
                ))}
              </tr>
            </thead>
            <tbody>
              {MODES.map((m) => {
                const row = compare.modes[m.id];
                if (!row) return null;
                return (
                  <tr key={m.id}>
                    <td>{m.label}{m.id === current && <span className="muted"> (selected)</span>}</td>
                    <td className="text-right"><Num value={row.alerts} digits={0} /></td>
                    <td className="text-right"><Num value={row.stocks} digits={0} /></td>
                    <td className="text-right"><Num value={row.avg_return_pct} kind="pct" colored /></td>
                    <td className="text-right"><Num value={row.hit_target_pct} kind="pct" digits={0} /></td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </SettingsSection>
  );
}
