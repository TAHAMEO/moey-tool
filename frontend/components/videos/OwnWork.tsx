"use client";

import clsx from "clsx";
import { ChevronDown, Mic2, PenTool, UserCheck } from "lucide-react";
import { useState } from "react";
import { useToast } from "@/components/toast";
import { Button } from "@/components/ui";
import { api } from "@/lib/api";
import type { Clip } from "@/lib/types";

const SAYS = {
  yours: ["Your own video", "text-success"],
  enough: ["Enough of you in it", "text-success"],
  some: ["Some of you in it", "text-warning"],
  little: ["Too little of you in it", "text-danger"],
} as const;

/** 0.10.0: is this clip original enough? YouTube and Instagram show clips that only repeat somebody else's video to fewer people. */
export function OwnWork({ clip, projectId, canEdit, busy, onEdit, onChanged }: { clip: Clip; projectId?: string; canEdit: boolean; busy: boolean; onEdit: () => void; onChanged: () => void }) {
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const work = clip.own_work;
  if (!work) return null;
  const [label, tone] = SAYS[work.level];
  async function mine(value: boolean) {
    try {
      await api(`/projects/${projectId}`, { method: "PATCH", body: { mine: value } });
      onChanged();
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "That didn't work.");
    }
  }
  return (
    <div className="mt-3 rounded-xl border border-border text-[13px]" data-testid="own-work">
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="flex w-full items-center gap-2 px-3 py-2 text-left">
        <UserCheck className={clsx("size-4 shrink-0", tone)} />
        <span className="flex-1"><span className="text-muted">Original enough? </span><span className={clsx("font-medium", tone)}>{label}</span></span>
        <ChevronDown className={clsx("size-3.5 text-faint transition-transform", open && "rotate-180")} />
      </button>
      {open && (
        <div className="space-y-3 border-t border-border px-3 py-3">
          {work.level === "yours"
            ? <p className="text-muted">{work.whose === "file" ? "You uploaded this file, so it is counted as your own." : "It counts as original, because the video is yours."}</p>
            : <p className="text-muted">This is someone else&apos;s video. YouTube and Instagram show clips to fewer people when they only repeat a video. Captions, a crop, a border or a permission don&apos;t change that; what you add yourself does.</p>}
          {work.has.length > 0 && <ul className="space-y-1">{work.has.map((h) => <li key={h}>+ {h}</li>)}</ul>}
          {work.add.length > 0 && (
            <div>
              <p className="mb-1 font-medium">What would help</p>
              <ul className="space-y-1 text-muted">{work.add.map((a) => <li key={a.key}>{a.text}</li>)}</ul>
            </div>
          )}
          {canEdit && (
            <div className="flex flex-wrap items-center gap-2">
              {work.add.length > 0 && <Button size="sm" loading={busy} icon={work.add[0].key === "voice" ? <Mic2 className="size-3.5" /> : <PenTool className="size-3.5" />} onClick={onEdit}>{work.add[0].key === "voice" ? "Add my voice" : "Add something of mine"}</Button>}
              {projectId && <button type="button" className="text-[12px] text-muted underline underline-offset-2 hover:text-text" onClick={() => void mine(work.whose === "others")}>{work.whose === "others" ? "This video is mine" : "This is someone else's video"}</button>}
            </div>
          )}
          <p className="text-[12px] text-faint">{work.note}</p>
        </div>
      )}
    </div>
  );
}
