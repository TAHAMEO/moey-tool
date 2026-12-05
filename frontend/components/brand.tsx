import clsx from "clsx";
import { Sparkles } from "lucide-react";

/** The CLIPFORGE mark: a spark on the brand gradient. Size it with a size-* class (default size-9). */
export function BrandMark({ className }: { className?: string }) {
  return (
    <span className={clsx("flex shrink-0 items-center justify-center rounded-xl bg-brand text-white shadow-glow", className ?? "size-9")} aria-hidden>
      <Sparkles className="size-[55%]" />
    </span>
  );
}
