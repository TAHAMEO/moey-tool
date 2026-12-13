"use client";

import { ArrowRight, Lightbulb } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import type { JobFix } from "@/lib/types";

/** A failed job's "What to do": the advice the server gives for its error, and a button to the place to fix it. */
export function WhatToDo({ fix, className, open: startOpen = false }: { fix: JobFix; className?: string; open?: boolean }) {
  const [open, setOpen] = useState(startOpen);
  return (
    <div className={className}>
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)}
        className="inline-flex items-center gap-1.5 rounded-lg border border-current/25 bg-surface/70 px-2.5 py-1 text-[12px] font-semibold transition-colors hover:bg-surface">
        <Lightbulb className="size-3.5" aria-hidden /> What to do
      </button>
      {open && (
        <div className="animate-fade-up mt-2 rounded-lg bg-surface px-3 py-2.5 text-[13px] leading-relaxed text-text shadow-xs">
          <p>{fix.what}</p>
          {fix.action && (
            <Link href={fix.action.href} className="mt-2 inline-flex items-center gap-1 text-[13px] font-semibold text-primary hover:underline">
              {fix.action.label} <ArrowRight className="size-3.5" aria-hidden />
            </Link>
          )}
        </div>
      )}
    </div>
  );
}
