"use client";

import clsx from "clsx";
import { Download, Trash2 } from "lucide-react";
import type { Picture } from "@/lib/types";

/** 0.8.6: finished pictures with their look and a download button; a click opens one in full. */
export function PictureGrid({ items, className, onRemove }: { items: Picture[]; className?: string; onRemove?: (p: Picture) => void }) {
  return (
    <ul className={clsx("grid grid-cols-2 gap-3 sm:grid-cols-3", className)}>
      {items.map((p) => (
        <li key={p.id} className="glass-card group overflow-hidden rounded-xl border">
          <a href={p.url} target="_blank" rel="noreferrer" title="Open in full size" className="grid aspect-[4/5] place-items-center bg-surface-2">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={p.url} alt={`${p.text ?? "Picture"} (${p.name})`} loading="lazy" className="max-h-full max-w-full object-contain" />
          </a>
          <div className="flex items-center gap-1 px-2.5 py-2">
            <span className="min-w-0 flex-1 truncate text-[12px] font-medium" title={p.text}>{p.name}</span>
            {onRemove && (
              <button type="button" onClick={() => onRemove(p)} aria-label={`Delete ${p.name}: ${p.text ?? ""}`} title="Delete"
                className="rounded-lg p-1.5 text-faint transition-colors hover:bg-surface-2 hover:text-danger"><Trash2 className="size-3.5" /></button>
            )}
            <a href={`${p.url}?download=true`} download aria-label={`Download ${p.name}`} title="Download"
              className="rounded-lg p-1.5 text-primary transition-colors hover:bg-primary-soft"><Download className="size-3.5" /></a>
          </div>
        </li>
      ))}
    </ul>
  );
}
