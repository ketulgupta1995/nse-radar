import * as DialogPrimitive from "@radix-ui/react-dialog";
import { X } from "lucide-react";
import type { ReactNode } from "react";
import { useIsPhone } from "@/lib/useIsPhone";
import { cn } from "@/lib/utils";

interface Props {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  children: ReactNode;
  footer?: ReactNode;
}

/** A panel from the right edge on a laptop, a bottom sheet on a phone. Esc, the backdrop and the close button close it. */
export function SidePanel({ open, onOpenChange, title, children, footer }: Props) {
  const phone = useIsPhone();
  return (
    <DialogPrimitive.Root open={open} onOpenChange={onOpenChange}>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className="fixed inset-0 z-50 bg-black/50" data-testid="side-panel-backdrop" />
        <DialogPrimitive.Content
          aria-describedby={undefined}
          data-variant={phone ? "sheet" : "side"}
          className={cn(
            "fixed z-50 flex flex-col border-border bg-popover text-popover-foreground shadow-xl",
            phone
              ? "inset-x-0 bottom-0 max-h-[85vh] rounded-t-card border-t"
              : "inset-y-0 right-0 w-[min(480px,100vw)] border-l",
          )}
        >
          <div className="flex items-center justify-between gap-2 border-b border-border px-4 py-3">
            <DialogPrimitive.Title className="m-0 font-display text-xl font-semibold">{title}</DialogPrimitive.Title>
            <DialogPrimitive.Close
              aria-label="Close"
              className="inline-flex size-9 cursor-pointer items-center justify-center rounded-control border-0 bg-transparent text-muted-foreground hover:text-foreground"
            >
              <X size={18} />
            </DialogPrimitive.Close>
          </div>
          <div className="min-h-0 flex-1 overflow-y-auto p-4">{children}</div>
          {footer ? <div className="border-t border-border px-4 py-3">{footer}</div> : null}
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}
