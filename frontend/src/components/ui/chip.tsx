import type { ButtonHTMLAttributes } from "react";
import { cn } from "@/lib/utils";

interface Props extends Omit<ButtonHTMLAttributes<HTMLButtonElement>, "onChange"> {
  active?: boolean;
  /** Small count badge after the label. */
  count?: number;
}

/** A toggle pill for filters. `active` is exposed as aria-pressed. */
export function Chip({ active = false, count, className, children, ...props }: Props) {
  return (
    <button
      type="button"
      aria-pressed={active}
      className={cn(
        "inline-flex min-h-8 cursor-pointer items-center gap-1.5 rounded-full border px-3 text-sm text-foreground",
        active ? "border-accent bg-chip-active" : "border-border bg-chip hover:border-muted-foreground",
        className,
      )}
      {...props}
    >
      {children}
      {count !== undefined ? (
        <span className="rounded-full bg-background/60 px-1.5 text-xs text-muted-foreground" data-testid="chip-count">
          {count}
        </span>
      ) : null}
    </button>
  );
}
