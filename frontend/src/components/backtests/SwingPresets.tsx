import { useEffect, useState } from "react";
import { api } from "../../api/client";
import type { BacktestConfig, Strategy, SwingPreset } from "../../api/types";
import type { FormConfig } from "../../lib/backtests";
import Explain from "../Explain";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";

interface Props {
  cfg: FormConfig;
  busy: boolean;
  onRun: (configs: BacktestConfig[], names: string[]) => void;
  onLoad: (preset: SwingPreset) => void;
}

/** One config per preset: the form's settings (stocks, money, positions, dates) with the preset's rule and exits. */
export function buildSwingBatch(cfg: FormConfig, presets: SwingPreset[]): { configs: BacktestConfig[]; names: string[] } {
  return {
    configs: presets.map((p) => ({
      ...structuredClone(cfg),
      entry_rule: structuredClone(p.entry_rule),
      exits: structuredClone(p.exits),
    })),
    names: presets.map((p) => p.name),
  };
}

export default function SwingPresets({ cfg, busy, onRun, onLoad }: Props) {
  const [presets, setPresets] = useState<SwingPreset[] | null>(null);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    api
      .get<Strategy[]>("/strategies")
      .then((list) => setPresets(list.filter((s) => s.origin === "swing")))
      .catch(() => setPresets([]));
  }, []);

  if (!presets || presets.length === 0) return null;
  return (
    <Card className="my-3" aria-label="Swing strategies">
      <h3>
        Swing strategies
        <Explain text="Ready-made buy rules that hold a stock for days to a few weeks. Each uses its own buy signal and sell rules, and only buys stocks in a long-term uptrend. Running them all uses your settings above (stocks, money, max positions, dates), so you can compare them fairly." />
      </h3>
      <p>
        <Button type="button" disabled={busy} onClick={() => { const b = buildSwingBatch(cfg, presets); onRun(b.configs, b.names); }}>
          Run all {presets.length}
        </Button>{" "}
        <Button type="button" variant="ghost" aria-expanded={open} onClick={() => setOpen(!open)}>
          {open ? "▾ Hide the list" : "▸ Show the list"}
        </Button>
      </p>
      {open && (
        <ul className="space-y-2">
          {presets.map((p) => (
            <li key={p.key}>
              <strong>{p.name}</strong>{" "}
              <Button type="button" variant="outline" size="sm" aria-label={`Load ${p.name} into form`} onClick={() => onLoad(p)}>
                Load into form
              </Button>
              <br />
              <span className="text-muted-foreground">{p.description}</span>
            </li>
          ))}
        </ul>
      )}
      <p className="disclaimer">Educational, rules-based output from public data. Not investment advice.</p>
    </Card>
  );
}
