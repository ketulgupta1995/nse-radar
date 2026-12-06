import type { ReactNode } from "react";
import Explain from "@/components/Explain";
import Num, { formatNum, type NumKind } from "@/components/Num";
import { cn } from "@/lib/utils";

interface Props {
  label: string;
  value: number | null | undefined;
  kind?: NumKind;
  digits?: number;
  /** Change shown under the value, as percent points, coloured by sign (price direction only). */
  delta?: number | null;
  /** "fear" for a gauge where a rise is bad news (India VIX): no green or red, a rise is shown in the warning colour. */
  deltaTone?: "price" | "fear";
  sub?: ReactNode;
  /** Plain-language help for the number. */
  explain?: string;
  onClick?: () => void;
  className?: string;
}

/** A label, one big number, an optional change and a small line under it. A button when `onClick` is set. */
export function Tile({ label, value, kind, digits, delta, deltaTone = "price", sub, explain, onClick, className }: Props) {
  const body = (
    <>
      <span className="block text-xs text-muted-foreground">
        {label}
        {explain ? <Explain text={explain} /> : null}
      </span>
      <span className="block font-display text-3xl font-semibold leading-tight">
        <Num value={value} kind={kind} digits={digits} />
      </span>
      {delta !== undefined ? (
        <span className="block text-sm">
          {deltaTone === "fear" ? (
            <span className={cn("num", delta != null && delta > 0 && "text-warning")}>{formatNum(delta, "pct")}</span>
          ) : (
            <Num value={delta} kind="pct" delta={delta} />
          )}
        </span>
      ) : null}
      {sub ? <span className="block text-xs text-muted-foreground">{sub}</span> : null}
    </>
  );
  const cls = cn("block rounded-card border border-tile-border bg-tile p-3 text-left text-foreground", className);
  if (onClick)
    return (
      <button type="button" onClick={onClick} className={cn(cls, "cursor-pointer hover:border-accent")}>
        {body}
      </button>
    );
  return <div className={cls}>{body}</div>;
}
