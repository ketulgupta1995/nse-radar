import type { CSSProperties, ReactNode } from "react";
import Num from "@/components/Num";
import { cn } from "@/lib/utils";

export interface Heat {
  sign: "pos" | "neg" | "zero";
  /** 1 (faint) to 5 (strong); 0 for zero. */
  step: 0 | 1 | 2 | 3 | 4 | 5;
}

/** Value -> heat step on a symmetric scale: `scale` (and beyond) is step 5, under 5% of it is "flat". */
export function heatStep(value: number | null | undefined, scale: number): Heat {
  if (value === null || value === undefined || Number.isNaN(value) || scale <= 0) return { sign: "zero", step: 0 };
  const ratio = Math.min(1, Math.abs(value) / scale);
  if (ratio < 0.05) return { sign: "zero", step: 0 };
  return { sign: value > 0 ? "pos" : "neg", step: Math.min(5, Math.ceil(ratio * 5)) as Heat["step"] };
}

export function heatColor(h: Heat): string {
  return h.step === 0 ? "var(--heat-zero)" : `var(--heat-${h.sign}-${h.step})`;
}

interface Props {
  /** Change in percent points. */
  value: number | null | undefined;
  /** What this cell is (shown in the hover title). */
  label: string;
  /** The value that gets the strongest colour, in both directions (default 5). */
  scale?: number;
  /** Text above the value (e.g. the name); the value is always shown. */
  children?: ReactNode;
  onClick?: () => void;
  className?: string;
  style?: CSSProperties;
}

/** A coloured cell: green or red by size of `value`, with the value written in it. */
export function HeatCell({ value, label, scale = 5, children, onClick, className, style }: Props) {
  const heat = heatStep(value, scale);
  const cls = cn(
    "flex flex-col items-center justify-center overflow-hidden rounded-[3px] p-1 text-center leading-tight",
    onClick ? "cursor-pointer border-0 hover:brightness-125" : "",
    className,
  );
  const st: CSSProperties = { backgroundColor: heatColor(heat), color: "var(--heat-text)", ...style };
  const title = `${label}: ${value === null || value === undefined ? "no data" : `${value > 0 ? "+" : ""}${value.toFixed(1)}%`}`;
  const inner = (
    <>
      {children}
      <span className="font-display text-base font-semibold">
        <Num value={value} kind="pct" />
      </span>
    </>
  );
  return onClick ? (
    <button type="button" title={title} data-heat={`${heat.sign}-${heat.step}`} onClick={onClick} className={cls} style={st}>
      {inner}
    </button>
  ) : (
    <div title={title} data-heat={`${heat.sign}-${heat.step}`} className={cls} style={st}>
      {inner}
    </div>
  );
}
