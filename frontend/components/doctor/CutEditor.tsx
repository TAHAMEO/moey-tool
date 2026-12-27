"use client";

import clsx from "clsx";
import { ArrowDown, ArrowUp, Plus, RotateCcw, Star, X } from "lucide-react";
import { Button } from "@/components/ui";
import { clock, type FullCheckup } from "./types";

const TAGS: Record<string, string> = { hello: "greeting", ask: "asks for a like", filler: "filler", repeat: "said twice", pause: "silence after it", slow: "slow", long: "very long" };

/** The new version as lines, in the order they will be played. Every line can be moved, taken out or put back. */
export function CutEditor({ checkup, order, onChange, disabled }: { checkup: FullCheckup; order: number[]; onChange: (order: number[]) => void; disabled?: boolean }) {
  const { lines, cure } = checkup;
  const out = lines.filter((x) => !order.includes(x.i));
  const seconds = order.reduce((sum, i) => sum + lines[i].end - lines[i].start, 0);
  const move = (from: number, to: number) => {
    if (to < 0 || to >= order.length) return;
    const next = [...order];
    next.splice(to, 0, next.splice(from, 1)[0]);
    onChange(next);
  };
  const back = (i: number) => {
    const next = [...order];
    const before = next.findIndex((k, n) => k > i && (n === 0 ? next.length < 2 || next[1] > k : true));
    next.splice(before < 0 ? next.length : before, 0, i);
    onChange(next);
  };
  const changed = cure !== null && cure.order.join() !== order.join();
  return (
    <div>
      <ol className="space-y-1.5">
        {order.map((i, n) => (
          <li key={`${i}-${n}`} className="flex items-start gap-3 rounded-xl border border-border bg-surface px-3 py-2">
            <span className="mt-0.5 w-9 shrink-0 text-[12px] tabular-nums text-faint">{clock(lines[i].start)}</span>
            <span className="min-w-0 flex-1 text-[14px] leading-relaxed" dir="auto">
              {lines[i].text}{" "}
              {n === 0 && i !== 0 && <span className="mr-1 inline-flex items-center gap-1 rounded-full bg-primary-soft px-2 py-0.5 text-[11px] font-medium text-primary"><Star className="size-3" />opens the Short</span>}
              {order.indexOf(i) !== n && <span className="rounded-full bg-surface-2 px-2 py-0.5 text-[11px] text-muted">again, in its place</span>}
            </span>
            {!disabled && (
              <span className="flex shrink-0 gap-0.5 text-muted">
                <IconButton label="Move up" onClick={() => move(n, n - 1)} off={n === 0}><ArrowUp className="size-4" /></IconButton>
                <IconButton label="Move down" onClick={() => move(n, n + 1)} off={n === order.length - 1}><ArrowDown className="size-4" /></IconButton>
                <IconButton label="Take this line out" onClick={() => onChange(order.filter((_, k) => k !== n))} off={order.length === 1}><X className="size-4" /></IconButton>
              </span>
            )}
          </li>
        ))}
      </ol>
      {out.length > 0 && (
        <div className="mt-3">
          <p className="mb-1.5 text-[12px] font-medium text-muted">Taken out</p>
          <ul className="space-y-1">
            {out.map((x) => (
              <li key={x.i} className="flex items-start gap-3 rounded-xl bg-surface-2 px-3 py-1.5">
                <span className="mt-0.5 w-9 shrink-0 text-[12px] tabular-nums text-faint">{clock(x.start)}</span>
                <span className="min-w-0 flex-1 text-[13px] text-muted" dir="auto">
                  <span className="line-through decoration-1">{x.text}</span>{" "}
                  {x.flags.filter((f) => TAGS[f]).slice(0, 2).map((f) => <span key={f} className="mr-1 inline-block rounded-full border border-border px-2 text-[11px]">{TAGS[f]}</span>)}
                </span>
                {!disabled && <IconButton label="Put this line back" onClick={() => back(x.i)}><Plus className="size-4" /></IconButton>}
              </li>
            ))}
          </ul>
        </div>
      )}
      <div className="mt-3 flex flex-wrap items-center gap-3 text-[13px] text-muted">
        <span className="tabular-nums">{Math.round(lines[lines.length - 1].end)} s before, about {Math.round(changed || !cure ? seconds : cure.after_s)} s now</span>
        {changed && !disabled && <Button size="sm" variant="ghost" icon={<RotateCcw className="size-3.5" />} onClick={() => onChange(cure!.order)}>Back to the suggestion</Button>}
      </div>
    </div>
  );
}

function IconButton({ label, onClick, off, children }: { label: string; onClick: () => void; off?: boolean; children: React.ReactNode }) {
  return (
    <button type="button" aria-label={label} title={label} onClick={onClick} disabled={off}
      className={clsx("rounded-md p-1.5 transition-colors", off ? "opacity-30" : "hover:bg-surface-2 hover:text-text")}>{children}</button>
  );
}
