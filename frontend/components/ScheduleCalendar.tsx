"use client";

import clsx from "clsx";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { useState } from "react";
import { platformName } from "@/lib/api";
import type { ReadyPost, ScheduleItem } from "@/lib/types";

const DAY = 86_400_000;
const key = (d: Date) => `${d.getFullYear()}-${d.getMonth()}-${d.getDate()}`;
const COLOUR: Record<string, string> = { youtube: "#e5484d", instagram: "#c13584", tiktok: "#0d9488", facebook: "#1877f2", linkedin: "#0a66c2", threads: "#6b7280", bluesky: "#0085ff" };

/** 0.9.0: the month at a glance; drag a post to another day (the hour stays), or click a day's post to change it. */
export function ScheduleCalendar({ items, recent, editable, onMove, onOpen }: {
  items: ScheduleItem[]; recent: ReadyPost[]; editable: boolean; onMove: (item: ScheduleItem, to: Date) => void; onOpen: (item: ScheduleItem) => void;
}) {
  const now = new Date();
  const [month, setMonth] = useState(new Date(now.getFullYear(), now.getMonth(), 1));
  const [drag, setDrag] = useState<string | null>(null);
  const [over, setOver] = useState<string | null>(null);
  const start = new Date(month);
  start.setDate(1 - ((month.getDay() + 6) % 7)); // weeks start on Monday
  const last = new Date(month.getFullYear(), month.getMonth() + 1, 0);
  const weeks = Math.ceil((Math.round((last.getTime() - start.getTime()) / DAY) + 1) / 7);
  const days = Array.from({ length: weeks * 7 }, (_, i) => new Date(start.getFullYear(), start.getMonth(), start.getDate() + i));
  const planned = new Map<string, ScheduleItem[]>(), posted = new Map<string, ReadyPost[]>();
  for (const i of items) if (i.scheduled_at && i.status !== "missed") planned.set(key(new Date(i.scheduled_at)), [...(planned.get(key(new Date(i.scheduled_at))) ?? []), i]);
  for (const p of recent) if (p.published_at) posted.set(key(new Date(p.published_at)), [...(posted.get(key(new Date(p.published_at))) ?? []), p]);
  const today = key(now);

  function drop(day: Date) {
    const item = items.find((i) => i.package_id === drag);
    setDrag(null); setOver(null);
    if (!item?.scheduled_at) return;
    const old = new Date(item.scheduled_at);
    const to = new Date(day.getFullYear(), day.getMonth(), day.getDate(), old.getHours(), old.getMinutes());
    if (key(to) !== key(old)) onMove(item, to);
  }
  const go = (by: number) => setMonth(new Date(month.getFullYear(), month.getMonth() + by, 1));
  return (
    <div>
      <div className="mb-3 flex items-center gap-2">
        <p className="flex-1 text-[15px] font-semibold">{month.toLocaleDateString(undefined, { month: "long", year: "numeric" })}</p>
        <button type="button" className="rounded-lg border border-border px-2.5 py-1 text-[12px] hover:bg-surface-2" onClick={() => setMonth(new Date(now.getFullYear(), now.getMonth(), 1))}>Today</button>
        <button type="button" aria-label="Month before" className="rounded-lg border border-border p-1.5 hover:bg-surface-2" onClick={() => go(-1)}><ChevronLeft className="size-4" /></button>
        <button type="button" aria-label="Next month" className="rounded-lg border border-border p-1.5 hover:bg-surface-2" onClick={() => go(1)}><ChevronRight className="size-4" /></button>
      </div>
      <div className="overflow-x-auto">
        <div className="min-w-[640px]">
          <div className="grid grid-cols-7 text-center text-[11px] font-semibold uppercase tracking-wide text-faint">
            {days.slice(0, 7).map((d) => <span key={d.getDay()} className="pb-1">{d.toLocaleDateString(undefined, { weekday: "short" })}</span>)}
          </div>
          <div className="grid grid-cols-7 overflow-hidden rounded-xl border-l border-t border-border">
            {days.map((d) => {
              const k = key(d), past = d.getTime() + DAY < now.getTime() && k !== today;
              const list = (planned.get(k) ?? []).sort((a, b) => a.scheduled_at!.localeCompare(b.scheduled_at!));
              return (
                <div key={k} data-day={k} onDragOver={(e) => { if (drag && !past) { e.preventDefault(); setOver(k); } }} onDragLeave={() => setOver(null)} onDrop={(e) => { e.preventDefault(); if (!past) drop(d); }}
                  className={clsx("min-h-24 space-y-1 border-b border-r border-border p-1.5", d.getMonth() !== month.getMonth() && "bg-surface-2/60 text-faint", over === k && "bg-primary-soft")}>
                  <span className={clsx("inline-grid size-5 place-items-center rounded-full text-[11px] tabular-nums", k === today && "bg-primary font-semibold text-white")}>{d.getDate()}</span>
                  {(posted.get(k) ?? []).slice(0, 3).map((p) => <p key={p.package_id} title={`Posted on ${platformName(p.platform)}: ${p.title}`} className="truncate rounded px-1.5 py-0.5 text-[11px] text-muted line-through decoration-transparent">✓ {p.title}</p>)}
                  {list.slice(0, 5).map((i) => (
                    <button key={i.package_id} type="button" draggable={editable} onDragStart={(e) => { e.dataTransfer.setData("text/plain", i.package_id); e.dataTransfer.effectAllowed = "move"; setDrag(i.package_id); }} onDragEnd={() => { setDrag(null); setOver(null); }}
                      onClick={() => editable && onOpen(i)} title={`${platformName(i.platform)}: ${i.title}`}
                      className={clsx("flex w-full items-center gap-1 rounded border-l-[3px] bg-surface-2 px-1.5 py-0.5 text-left text-[11px] text-text", editable && "cursor-grab active:cursor-grabbing", drag === i.package_id && "opacity-40")}
                      style={{ borderLeftColor: COLOUR[i.platform] ?? "var(--primary)" }}>
                      <span className="shrink-0 tabular-nums text-muted">{new Date(i.scheduled_at!).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" })}</span><span className="truncate">{i.title}</span>
                    </button>
                  ))}
                  {list.length > 5 && <p className="px-1.5 text-[11px] text-muted">and {list.length - 5} more</p>}
                </div>
              );
            })}
          </div>
        </div>
      </div>
      {editable && <p className="mt-2 text-[12px] text-faint">Drag a post to another day: the hour stays the same. Click it for an exact time.</p>}
    </div>
  );
}
