import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import type { Decision, IndicatorDef, Strategy } from "../../api/types";
import Explain from "../Explain";
import IndicatorPicker from "./IndicatorPicker";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Dialog, DialogContent, DialogTitle } from "@/components/ui/dialog";
import { Select } from "@/components/ui/select";
import { useIsPhone } from "@/lib/useIsPhone";

export type Detail = "simple" | "detailed";

/** What the chart shows (SPEC §23.5). Indicators and the timeframe live elsewhere. */
export interface Layers {
  plan: boolean;
  past: boolean;
  strategy: boolean;
  nifty: boolean;
  sector: boolean;
  smc: boolean;
  corp: boolean;
  detail: Detail;
}
type Toggle = Exclude<keyof Layers, "detail">;

/** Keys match the ones used before N064, so a saved Smart money or Simple/Detailed choice carries over. */
const KEYS: Record<keyof Layers, string> = {
  plan: "nr.layers.plan",
  past: "nr.layers.past",
  strategy: "nr.layers.strategy",
  nifty: "nr.layers.nifty",
  sector: "nr.layers.sector",
  smc: "nr.smc",
  corp: "nr.layers.corp",
  detail: "nr.chartDetail",
};

export const DEFAULT_LAYERS: Layers = {
  plan: true, past: true, strategy: false, nifty: false, sector: false, smc: false, corp: true, detail: "simple",
};

function readFlag(key: string, fallback: boolean): boolean {
  try {
    const v = localStorage.getItem(key);
    return v === null ? fallback : v === "1";
  } catch {
    return fallback;
  }
}

export function loadLayers(): Layers {
  const flag = (k: Toggle) => readFlag(KEYS[k], DEFAULT_LAYERS[k]);
  let detail: Detail = DEFAULT_LAYERS.detail;
  try {
    detail = localStorage.getItem(KEYS.detail) === "detailed" ? "detailed" : "simple";
  } catch {
    /* private mode */
  }
  return {
    plan: flag("plan"), past: flag("past"), strategy: flag("strategy"), nifty: flag("nifty"),
    sector: flag("sector"), smc: flag("smc"), corp: flag("corp"), detail,
  };
}

/**
 * The Layers state. Choices are remembered in localStorage, except the strategy picked for "Strategy trades",
 * which is kept only for the stock it was picked on (`sym`).
 */
export function useLayers(sym?: string) {
  const [layers, setLayers] = useState<Layers>(loadLayers);
  const [pick, setPick] = useState<{ sym?: string; key: string } | null>(null);
  const set = useCallback(<K extends keyof Layers>(k: K, v: Layers[K]) => {
    setLayers((l) => ({ ...l, [k]: v }));
    try {
      localStorage.setItem(KEYS[k], typeof v === "boolean" ? (v ? "1" : "0") : String(v));
    } catch {
      /* private mode: the choice just isn't remembered */
    }
  }, []);
  return {
    layers,
    set,
    strategyPick: pick && pick.sym === sym ? pick.key : null,
    pickStrategy: (key: string) => setPick({ sym, key }),
  };
}

/** The strategy picked by itself: the decision's leading strategy if it is switched on, else the first switched-on one. */
export function autoStrategy(strategies: Strategy[], decision?: Decision | null): string {
  const on = strategies.filter((s) => s.enabled);
  const lead = decision?.strategy ? on.find((s) => s.id === decision.strategy?.id) : undefined;
  return (lead ?? on[0])?.key ?? "";
}

/** Number on for the button: the seven switches plus one for indicators when any is picked. */
export function countOn(l: Layers, indicators: number): number {
  return [l.plan, l.past, l.strategy, l.nifty, l.sector, l.smc, l.corp].filter(Boolean).length + (indicators > 0 ? 1 : 0);
}

export const SMC_HELP =
  "BOS (break of structure): price closes beyond the last swing high or low in the direction of the trend. " +
  "CHoCH (change of character): the first such break against the trend, an early hint it may be turning. " +
  "Order block: the last opposite-coloured candle before a strong move, where big buyers or sellers may have acted. " +
  "Fair-value gap: a hole left between candles when price jumped, which price often returns to fill. " +
  "Sweep: price pokes past a recent high or low, then closes back inside, as if stops were grabbed. " +
  "HH, HL, LH, LL label each swing as a higher or lower high or low than the one before.";

export const STRATEGY_HELP =
  "Pick a strategy to see every trade it would have taken on this stock in the past: a Buy arrow when it would have bought, " +
  "a Sell arrow when it would have sold, and for each trade a green box up to its profit target and a red box down to its stop-loss, with the result at the right edge. " +
  "The strategy is picked for you: the one that leads this stock's decision, else the first one switched on.";

interface Props {
  layers: Layers;
  onChange: <K extends keyof Layers>(k: K, v: Layers[K]) => void;
  catalogue: IndicatorDef[];
  active: string[];
  onActiveChange: (v: string[]) => void;
  strategies: Strategy[];
  strategyKey: string;
  onStrategyPick: (key: string) => void;
  /** Candle and log controls, shown at the top of the phone sheet (on the laptop they sit in the toolbar). */
  candles?: ReactNode;
  /** Why the vs sector line cannot be drawn (SPEC §23.6); disables that row while it is off. */
  sectorReason?: string | null;
}

const ROWS: { key: Toggle; label: string; help: string }[] = [
  { key: "plan", label: "Plan lines", help: "Entry, stop and target for the current idea (or your buy, stop and target when you hold it), with a tinted band." },
  { key: "past", label: "Past ideas", help: "Earlier ideas on this stock: a grey ▲ where each was bought and a grey ▼ where it was sold. Results are not shown on the chart." },
  { key: "strategy", label: "Strategy trades", help: "Every trade one strategy would have taken on this stock, with boxes to its target and stop." },
  { key: "nifty", label: "vs Nifty 500", help: "Draws this stock against the Nifty 500 index, rebased to the same start." },
  { key: "sector", label: "vs sector", help: "Draws this stock against its sector, rebased to the same start." },
  { key: "smc", label: "Smart money", help: SMC_HELP },
  { key: "corp", label: "Corporate actions", help: "Marks dividends, splits and bonus issues on the chart with a letter (B for bonus, S for other actions)." },
];

export default function LayersMenu({ layers, onChange, catalogue, active, onActiveChange, strategies, strategyKey, onStrategyPick, candles, sectorReason }: Props) {
  const phone = useIsPhone();
  const [open, setOpen] = useState(false);
  const [showOff, setShowOff] = useState(false);
  const boxRef = useRef<HTMLDivElement>(null);
  const count = countOn(layers, active.length);

  // laptop popover: a click outside closes it
  useEffect(() => {
    if (!open || phone) return;
    const onDown = (e: MouseEvent) => {
      if (boxRef.current && !boxRef.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", onDown);
    return () => document.removeEventListener("mousedown", onDown);
  }, [open, phone]);

  const options = strategies.filter((s) => s.enabled || showOff || s.key === strategyKey);

  const toggle = (k: Toggle, disabled = false) => {
    const row = ROWS.find((r) => r.key === k);
    return (
      <div className="flex items-center gap-2">
        <Button variant={layers[k] ? "default" : "outline"} size="sm" aria-pressed={layers[k]} disabled={disabled} onClick={() => onChange(k, !layers[k])}>
          {row?.label}
        </Button>
        <Explain text={row?.help ?? ""} />
      </div>
    );
  };

  const panel = (
    <>
      {candles && <div className="flex flex-wrap items-center gap-2 border-b border-border pb-2">{candles}</div>}
      <ol className="m-0 flex list-none flex-col gap-3 p-0" aria-label="Layers">
        <li>{toggle("plan")}</li>
        <li>{toggle("past")}</li>
        <li className="flex flex-col gap-1">
          {toggle("strategy")}
          <div className="flex flex-wrap items-center gap-2 pl-1">
            <Select aria-label="Strategy for trades" value={strategyKey} onChange={(e) => onStrategyPick(e.target.value)}>
              <option value="">None</option>
              {options.map((s) => (
                <option key={s.key} value={s.key}>{s.name}</option>
              ))}
            </Select>
            <Button variant="ghost" size="sm" aria-pressed={showOff} onClick={() => setShowOff((v) => !v)}>
              Show switched-off
            </Button>
            <Explain text={STRATEGY_HELP} />
          </div>
        </li>
        <li>{toggle("nifty")}</li>
        <li className="flex flex-col gap-1">
          {toggle("sector", Boolean(sectorReason) && !layers.sector)}
          {sectorReason && <p className="pl-1 text-xs text-muted-foreground">{sectorReason}</p>}
        </li>
        <li className="flex flex-col gap-1">
          <span className="text-sm font-medium">Indicators</span>
          <IndicatorPicker catalogue={catalogue} value={active} onChange={onActiveChange} />
        </li>
        <li>{toggle("smc")}</li>
        <li>{toggle("corp")}</li>
        <li>
          <div className="flex gap-1" role="group" aria-label="Chart detail">
            {(["simple", "detailed"] as const).map((d) => (
              <Button key={d} variant={d === layers.detail ? "default" : "outline"} size="sm" aria-pressed={d === layers.detail} onClick={() => onChange("detail", d)}>
                {d === "simple" ? "Simple" : "Detailed"}
              </Button>
            ))}
          </div>
        </li>
      </ol>
    </>
  );

  return (
    <div className="relative" ref={boxRef}>
      <Button variant="outline" size="sm" aria-haspopup="dialog" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        Layers: {count} on
      </Button>
      {open && !phone && (
        <Card className="absolute right-0 top-9 z-20 flex w-[340px] flex-col gap-3 p-3 shadow-lg" role="dialog" aria-label="Layers">
          {panel}
        </Card>
      )}
      {phone && (
        <Dialog open={open} onOpenChange={setOpen}>
          <DialogContent
            aria-describedby={undefined}
            className="bottom-0 left-0 top-auto flex max-h-[85vh] w-full translate-x-0 flex-col gap-3 overflow-y-auto rounded-b-none border-x-0 border-b-0 p-3 pb-[calc(0.75rem+env(safe-area-inset-bottom))]"
          >
            <DialogTitle className="text-base font-semibold">Layers</DialogTitle>
            {panel}
          </DialogContent>
        </Dialog>
      )}
    </div>
  );
}
