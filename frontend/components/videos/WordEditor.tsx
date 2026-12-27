"use client";

import clsx from "clsx";
import { Play, RotateCcw, Scissors, Undo2 } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { useToast } from "@/components/toast";
import { Button, ErrorState, Skeleton } from "@/components/ui";
import { api } from "@/lib/api";
import { useResource } from "@/lib/hooks";
import type { Clip } from "@/lib/types";

type Word = [number, number, string];
/** Seconds of the video shown before and after the clip, to take in more of it. */
const AROUND = 25;

/** What the clip keeps now: an edited or editorial timeline's pieces, else its start to its end. */
function piecesOf(clip: Clip): [number, number][] {
  const t = clip.editorial && !("superseded" in clip.editorial) ? clip.editorial : null;
  return t?.segments?.length ? t.segments.map((s) => [s.start_s, s.end_s]) : [[clip.start_s, clip.end_s]];
}

/**
 * 0.8.0: edit a clip by its words. Words in the clip are dark; select words and cut them, or select grey ones to add them.
 * Play goes through exactly what is kept, jumping over the cuts, before anything is made.
 */
export function WordEditor({ clip, projectId, video, onDone }: { clip: Clip; projectId: string; video?: string; onDone: () => void }) {
  const toast = useToast();
  const { data, error, reload } = useResource<{ words: Word[] }>(`/projects/${projectId}/transcript`);
  const player = useRef<HTMLVideoElement>(null);
  // By value: the page reads the clip again every few seconds, and that must not throw unsaved cuts away.
  const saved = JSON.stringify(piecesOf(clip));
  const kept0 = useMemo(() => JSON.parse(saved) as ReturnType<typeof piecesOf>, [saved]);
  const reordered = kept0.some(([a], i) => i > 0 && a < kept0[i - 1][1] - 0.05);
  const words = useMemo(() => {
    const from = Math.min(...kept0.map(([a]) => a)) - AROUND, to = Math.max(...kept0.map(([, b]) => b)) + AROUND;
    return (data?.words ?? []).filter(([s, e]) => e > from && s < to);
  }, [data, kept0]);
  const initial = useMemo(() => new Set(words.map(([s, e], i) => (kept0.some(([a, b]) => (s + e) / 2 >= a && (s + e) / 2 < b) ? i : -1)).filter((i) => i >= 0)), [words, kept0]);
  const [kept, setKept] = useState<Set<number>>(initial);
  const [history, setHistory] = useState<Set<number>[]>([]);
  const [range, setRange] = useState<[number, number] | null>(null);
  const [dragging, setDragging] = useState(false);
  const [now, setNow] = useState(-1);
  const [busy, setBusy] = useState(false);
  useEffect(() => { setKept(initial); setHistory([]); }, [initial]);
  // Open at the clip's first word, not at what was said before it.
  const box = useRef<HTMLDivElement>(null);
  const first = initial.size ? Math.min(...initial) : 0;
  useEffect(() => {
    const word = box.current?.children[first] as HTMLElement | undefined;
    if (box.current && word) box.current.scrollTop = word.offsetTop - box.current.offsetTop - 40;
  }, [first, words]);

  // Neighbouring kept words become one piece; the pause between two kept words stays (cleaned up when the clip is made).
  const pieces = useMemo(() => {
    const out: [number, number][] = [];
    words.forEach(([s, e], i) => {
      if (!kept.has(i)) return;
      const next = words[i + 1]?.[0] ?? e + 0.3;
      const previous = words[i - 1]?.[1] ?? 0;
      if (kept.has(i - 1) && out.length) out[out.length - 1][1] = Math.min(next, e + 0.25);
      else out.push([Math.max(previous, s - 0.08), Math.min(next, e + 0.12)]);
    });
    return out;
  }, [words, kept]);
  const seconds = pieces.reduce((sum, [a, b]) => sum + b - a, 0);
  const changed = kept.size !== initial.size || [...kept].some((i) => !initial.has(i));
  const chosen = range ? [Math.min(...range), Math.max(...range)] : null;
  const chosenKept = chosen ? words.slice(chosen[0], chosen[1] + 1).some((_, k) => kept.has(chosen[0] + k)) : false;

  function apply(keep: boolean) {
    if (!chosen) return;
    setHistory((h) => [...h.slice(-49), kept]);
    const next = new Set(kept);
    for (let i = chosen[0]; i <= chosen[1]; i++) if (keep) next.add(i); else next.delete(i);
    setKept(next);
    setRange(null);
  }
  function back() {
    const last = history[history.length - 1];
    if (!last) return;
    setKept(last);
    setHistory(history.slice(0, -1));
  }

  useEffect(() => {
    const stop = () => setDragging(false);
    window.addEventListener("pointerup", stop);
    return () => window.removeEventListener("pointerup", stop);
  }, []);

  // The preview: jump from piece to piece.
  useEffect(() => {
    const v = player.current;
    if (!v) return;
    let frame = 0;
    const step = () => {
      if (!v.paused) {
        const t = v.currentTime;
        const i = pieces.findIndex(([a, b]) => t >= a - 0.05 && t < b);
        if (i < 0) {
          const next = pieces.find(([a]) => a > t);
          if (next) v.currentTime = next[0]; else v.pause();
        }
        setNow(words.findIndex(([s, e]) => t >= s && t < e));
      }
      frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
    return () => cancelAnimationFrame(frame);
  }, [pieces, words]);

  function preview() {
    const v = player.current;
    if (!v || !pieces.length) return;
    v.currentTime = pieces[0][0];
    void v.play();
  }

  async function save() {
    setBusy(true);
    try {
      await api(`/clips/${clip.id}`, { method: "PATCH", body: { pieces } });
      toast("success", "Making the clip with your cut. Undo brings the old one back.");
      onDone();
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not change the clip");
    } finally {
      setBusy(false);
    }
  }

  function onKey(e: React.KeyboardEvent) {
    if ((e.key === "Delete" || e.key === "Backspace") && chosen) { e.preventDefault(); apply(false); }
    else if (e.key === "Enter" && chosen) { e.preventDefault(); apply(true); }
    else if (e.key.toLowerCase() === "z" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); back(); }
    else if (e.key === "Escape") setRange(null);
  }

  if (!data && error) return <ErrorState compact className="mt-3" title="Couldn't load the words" message={error} onRetry={reload} />;
  if (!data) return <Skeleton className="mt-3 h-40" />;
  if (!words.length) return <p className="mt-3 rounded-xl bg-surface-2 p-4 text-[13px] text-muted">This video has no transcript, so there are no words to edit. Use Adjust to change the start and end.</p>;

  return (
    <div className="mt-3 rounded-xl border border-border p-4" onKeyDown={onKey}>
      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" variant="danger" icon={<Scissors className="size-3.5" />} disabled={!chosen || !chosenKept} onClick={() => apply(false)}>Cut</Button>
        <Button size="sm" variant="secondary" icon={<RotateCcw className="size-3.5" />} disabled={!chosen} onClick={() => apply(true)}>Keep</Button>
        <Button size="sm" variant="ghost" icon={<Undo2 className="size-3.5" />} disabled={!history.length} onClick={back}>Undo</Button>
        <span className={clsx("ml-auto text-[13px] tabular-nums", seconds < 2 || seconds > 180 ? "text-danger" : "text-muted")}>{Math.round(seconds)} s</span>
      </div>
      <div className="mt-3 grid gap-4 sm:grid-cols-[1fr_200px]">
        <div ref={box} tabIndex={0} role="group" aria-label="Words of the clip. Select words, then Delete cuts them and Enter keeps them."
          className="max-h-72 touch-pan-y select-none overflow-y-auto rounded-lg bg-surface-2 p-3 text-[15px] leading-loose">
          {words.map(([s, , text], i) => {
            const on = kept.has(i);
            const sel = chosen && i >= chosen[0] && i <= chosen[1];
            return (
              <span key={`${s}-${i}`}
                onPointerDown={(e) => { if (e.shiftKey && range) setRange([range[0], i]); else { setRange([i, i]); setDragging(true); } if (player.current) player.current.currentTime = s; }}
                onPointerEnter={() => dragging && range && setRange([range[0], i])}
                className={clsx("cursor-text rounded px-0.5", sel ? "bg-primary text-primary-fg" : i === now ? "bg-primary-soft" : "", !sel && (on ? "text-text" : "text-faint line-through decoration-1 opacity-70"))}>
                {text}{" "}
              </span>
            );
          })}
        </div>
        {video && (
          <div>
            <video ref={player} src={video} preload="metadata" playsInline className="aspect-video w-full rounded-lg bg-black object-contain" />
            <Button size="sm" variant="secondary" className="mt-2 w-full" icon={<Play className="size-3.5" />} disabled={!pieces.length} onClick={preview}>Play the cut</Button>
          </div>
        )}
      </div>
      <p className="mt-3 text-[12px] text-muted">Drag over words to select them, then Cut or Keep. Crossed-out words are not in the clip.
        {reordered && " This clip was put together out of order; saving here puts it back in the order it was said."}</p>
      <div className="mt-3"><Button size="sm" loading={busy} disabled={!changed || seconds < 2 || seconds > 180} onClick={save}>Make the clip with this cut</Button></div>
    </div>
  );
}
