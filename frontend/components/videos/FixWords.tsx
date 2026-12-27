"use client";

import clsx from "clsx";
import { Check, EyeOff, RotateCcw } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { useToast } from "@/components/toast";
import { Button, ErrorState, Input, Skeleton, Toggle } from "@/components/ui";
import { api } from "@/lib/api";
import { useResource } from "@/lib/hooks";
import type { Clip } from "@/lib/types";

type Word = [number, number, string];
type Words = { words: Word[]; fixed: number[]; unsure: number[]; video: { url: string } | null };
type Change = { now: string | null; everywhere: boolean; remember: boolean };

/** The stretches of the source a clip shows. */
export function stretches(clip: Clip): [number, number][] {
  const t = clip.editorial && !("superseded" in clip.editorial) ? clip.editorial : null;
  return t?.segments?.length ? t.segments.map((s) => [s.start_s, s.end_s]) : [[clip.start_s, clip.end_s]];
}

/** 0.9.0: click a word of the captions and type it right: here, everywhere in this video, and for every video after it. */
export function FixWords({ clip, projectId, video, onDone }: { clip: Clip; projectId: string; video?: string; onDone: () => void }) {
  const toast = useToast();
  const { data, error, reload } = useResource<Words>(`/projects/${projectId}/transcript?clip_id=${clip.id}`);
  const [changes, setChanges] = useState<Record<number, Change>>({});
  const [open, setOpen] = useState<number | null>(null);
  const [text, setText] = useState("");
  const [everywhere, setEverywhere] = useState(false);
  const [remember, setRemember] = useState(false);
  const [busy, setBusy] = useState<"" | "clip" | "all">("");
  const player = useRef<HTMLVideoElement>(null);
  const field = useRef<HTMLInputElement>(null);
  const source = clip.own_source ? data?.video?.url : video;

  const shown = useMemo(() => {
    const kept = stretches(clip);
    const fixed = new Set(data?.fixed), unsure = new Set(data?.unsure);
    return (data?.words ?? []).map(([s, e, t], i) => ({ i, s, e, t, fixed: fixed.has(i), unsure: unsure.has(i) }))
      .filter((w) => kept.some(([a, b]) => w.s >= a - 0.05 && w.s < b));
  }, [data, clip]);
  const guessed = shown.filter((w) => w.unsure && !changes[w.i]);
  const count = Object.keys(changes).length;
  useEffect(() => { if (open !== null) field.current?.select(); }, [open]);

  function pick(i: number) {
    const w = shown.find((x) => x.i === i);
    if (!w) return;
    const c = changes[i];
    setOpen(i);
    setText(c ? c.now ?? w.t : w.t);
    setEverywhere(c?.everywhere ?? false);
    setRemember(c?.remember ?? false);
    const v = player.current;
    if (v) { v.currentTime = Math.max(0, w.s - 0.4); void v.play().catch(() => undefined); }
  }
  function keep(now: string | null) {
    if (open === null) return;
    const w = shown.find((x) => x.i === open);
    const next = { ...changes };
    if (now !== null && w && now === w.t && !everywhere && !remember) delete next[open];
    else next[open] = { now, everywhere, remember };
    setChanges(next);
    setOpen(null);
  }
  useEffect(() => {
    const v = player.current, w = shown.find((x) => x.i === open);
    if (!v || !w) return;
    const stop = () => { if (v.currentTime > w.e + 0.4) v.pause(); };
    v.addEventListener("timeupdate", stop);
    return () => v.removeEventListener("timeupdate", stop);
  }, [open, shown]);

  async function save(remake: "clip" | "all") {
    setBusy(remake);
    try {
      // the ones for everywhere or for later videos go on their own: the choice belongs to the word, not to all of them
      const groups = new Map<string, { everywhere: boolean; remember: boolean; list: { at: number; now: string | null }[] }>();
      for (const [i, c] of Object.entries(changes)) {
        const w = shown.find((x) => x.i === Number(i));
        if (!w) continue;
        const key = `${c.everywhere}-${c.remember}`;
        const g = groups.get(key) ?? { everywhere: c.everywhere, remember: c.remember, list: [] };
        g.list.push({ at: w.s, now: c.now });
        groups.set(key, g);
      }
      const all = [...groups.values()];
      for (const [n, g] of all.entries()) {
        await api(`/projects/${projectId}/words`, { method: "PUT", body: {
          changes: g.list, everywhere: g.everywhere, remember: g.remember, clip_id: clip.id, remake: n === all.length - 1 ? remake : "none" } });
      }
      toast("success", remake === "all" ? "Corrected. Every clip that says these words is made again." : "Corrected. Making this clip again.");
      setChanges({});
      reload();
      onDone();
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not correct the words");
    } finally {
      setBusy("");
    }
  }

  if (!data && error) return <ErrorState compact className="mt-3" title="Couldn't load the words" message={error} onRetry={reload} />;
  if (!data) return <Skeleton className="mt-3 h-40" />;
  if (!shown.length) return <p className="mt-3 rounded-xl bg-surface-2 p-4 text-[13px] text-muted">There are no spoken words in this clip.</p>;
  const everywhereToo = Object.values(changes).some((c) => c.everywhere);

  return (
    <div className="mt-3 rounded-xl border border-border p-4">
      <p className="text-[13px] text-muted">Click a word to correct it.
        {guessed.length > 0 && <> <span className="font-medium text-warning">{guessed.length} yellow word{guessed.length === 1 ? " was" : "s were"} hard to hear</span>: look at {guessed.length === 1 ? "it" : "those"} first.</>}</p>
      <div className="mt-3 grid gap-4 sm:grid-cols-[1fr_200px]">
        <div role="group" aria-label="Words of the captions" className="max-h-72 overflow-y-auto rounded-lg bg-surface-2 p-3 text-[15px] leading-loose">
          {shown.map((w) => {
            const c = changes[w.i];
            return (
              <button key={w.i} type="button" onClick={() => pick(w.i)} aria-pressed={open === w.i}
                title={w.unsure ? "Hard to hear: please check" : w.fixed ? "Corrected before" : undefined}
                className={clsx("mr-1 rounded px-1 transition-colors hover:bg-primary-soft", open === w.i && "bg-primary text-primary-fg hover:bg-primary",
                  open !== w.i && (c ? "bg-success-soft text-success" : w.unsure ? "bg-warning-soft text-warning" : w.fixed && "text-success"),
                  c?.now === "" && "line-through opacity-70")}>
                {c?.now || w.t}
              </button>
            );
          })}
        </div>
        {source && <video ref={player} src={source} preload="metadata" playsInline onLoadedMetadata={(e) => { e.currentTarget.currentTime = stretches(clip)[0]?.[0] ?? 0; }} className="aspect-video w-full rounded-lg bg-black object-contain" />}
      </div>
      {open !== null && (
        <form className="mt-3 space-y-3 rounded-lg bg-surface-2 p-3" onSubmit={(e) => { e.preventDefault(); keep(text.trim()); }}>
          <div className="flex flex-wrap gap-2">
            <Input ref={field} aria-label="Right spelling" value={text} maxLength={80} onChange={(e) => setText(e.target.value)} className="min-w-40 flex-1" dir="auto" />
            <Button size="md" type="submit" icon={<Check className="size-4" />}>OK</Button>
          </div>
          <div className="flex flex-wrap items-center gap-x-5 gap-y-2 text-[13px]">
            <Toggle checked={everywhere} onChange={setEverywhere} label="Everywhere in this video" />
            <Toggle checked={remember} onChange={setRemember} label="In all my videos from now on" />
            <button type="button" onClick={() => keep("")} className="inline-flex items-center gap-1 text-muted hover:text-text"><EyeOff className="size-3.5" /> Leave it out of the captions</button>
            {shown.find((w) => w.i === open)?.fixed && (
              <button type="button" onClick={() => keep(null)} className="inline-flex items-center gap-1 text-muted hover:text-text"><RotateCcw className="size-3.5" /> As it was heard</button>
            )}
          </div>
        </form>
      )}
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <Button size="sm" loading={busy === "clip"} disabled={!count || !!busy} onClick={() => save("clip")}>
          {count ? `Make this clip with ${count} correction${count === 1 ? "" : "s"}` : "Make this clip again"}</Button>
        {everywhereToo && <Button size="sm" variant="secondary" loading={busy === "all"} disabled={!!busy} onClick={() => save("all")}>…and every clip that says them</Button>}
        {count > 0 && <Button size="sm" variant="ghost" onClick={() => setChanges({})}>Forget the changes</Button>}
      </div>
    </div>
  );
}
