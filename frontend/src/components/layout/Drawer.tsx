import * as DialogPrimitive from "@radix-ui/react-dialog";
import { X } from "lucide-react";
import type { ReactNode } from "react";
import { cn } from "../../lib/utils";

/**
 * Side drawer for narrow viewports (< lg). Built on radix Dialog, which gives
 * focus trapping, Escape-to-close and focus return to the trigger
 * (Req 7.8, 19.4, 19.5).
 */
export const Drawer = DialogPrimitive.Root;
export const DrawerTrigger = DialogPrimitive.Trigger;

export function DrawerContent({
  side,
  title,
  closeLabel,
  className,
  children,
}: {
  side: "left" | "right";
  /** Accessible name of the drawer (visually hidden). */
  title: string;
  closeLabel: string;
  className?: string;
  children: ReactNode;
}) {
  return (
    <DialogPrimitive.Portal>
      <DialogPrimitive.Overlay className="fixed inset-0 z-50 bg-graphite-950/80 lg:hidden" />
      <DialogPrimitive.Content
        aria-describedby={undefined}
        className={cn(
          "fixed inset-y-0 z-50 flex w-72 max-w-[85vw] flex-col bg-graphite-950 focus:outline-none lg:hidden",
          side === "left" ? "left-0 border-r border-graphite-700" : "right-0 border-l border-graphite-700",
          className,
        )}
      >
        <DialogPrimitive.Title className="sr-only">{title}</DialogPrimitive.Title>
        {children}
        <DialogPrimitive.Close
          className="absolute right-3 top-3.5 z-10 flex h-7 w-7 items-center justify-center rounded-xs text-ivory-500 transition-colors hover:bg-graphite-800 hover:text-ivory-100 focus-ring"
          aria-label={closeLabel}
        >
          <X className="h-4 w-4" />
        </DialogPrimitive.Close>
      </DialogPrimitive.Content>
    </DialogPrimitive.Portal>
  );
}
