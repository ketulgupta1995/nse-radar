import { cn } from "@/lib/utils";

interface Props {
  checked: boolean;
  onChange: (next: boolean) => void;
  /** Spoken name, e.g. "Enabled: Breakout 20". */
  label: string;
  disabled?: boolean;
}

/** An on/off switch (a button with role="switch"): keyboard and screen readers work like a checkbox. */
export function Switch({ checked, onChange, label, disabled }: Props) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className={cn(
        "relative inline-flex h-5 w-9 flex-none cursor-pointer items-center rounded-full border border-border transition-colors focus-visible:outline-2 focus-visible:outline-ring disabled:cursor-wait disabled:opacity-60",
        checked ? "bg-accent" : "bg-muted",
      )}
    >
      <span
        className={cn(
          "inline-block h-3.5 w-3.5 rounded-full bg-background shadow transition-transform",
          checked ? "translate-x-[18px]" : "translate-x-[3px]",
        )}
      />
    </button>
  );
}
