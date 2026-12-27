"use client";

import clsx from "clsx";
import { Magnet, Pause, Play, Scissors, Sparkles, X, ZoomIn, ZoomOut } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useToast } from "@/components/toast";
import { Button, Card } from "@/components/ui";
import { api } from "@/lib/api";
import { useResource } from "@/lib/hooks";
import type { Clip } from "@/lib/types";
import { FindMoment } from "./FindMoment";
import { Wave } from "./Wave";

const COLOURS = ["#7C5CFF", "#22C55E", "#F59E0B", "#EF4444", "#06B6D4", "#EC4899", "#84CC16", "#F97316"];
type Word = [number, number, string];

function clock(s: number) {
  const m = Math.floor(s / 60);
  return `${m}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
}

/** Sentence edges from the words (a word ending in . ! ? closes one): marks snap to them. */
function sentenceEdges(words: Word[]): { starts: number[]; ends: number[] } {
  const starts: number[] = [], ends: number[] = [];
  let open = true;
  for (const [s, e, t] of words) {
    if (open) starts.push(s);
    open = /[.!?…۔؟।]["'”’)]*$/.test(t);
    if (open) ends.push(e);
  }
  return { starts, ends };
}

function nearest(list: number[], t: number, within: number) {
  let best = t, gap = within;
  for (const x of list) {
    const d = Math.abs(x - t);
    if (d < gap) { gap = d; best = x; }
  }
  return best;
}

/** 0.7.40/0.7.50: the source video with a timeline under it. Clips show as coloured bars (click to
 * play one). Drag across the timeline to mark a stretch; drag its edges to adjust it; marks snap to
 * whole sentences (magnet). The words being said scroll under the player (click one to jump there).
 * Keys: Space plays/pauses, I and O set the mark's start and end at the playhead, ← → move 5 s.
 * Then clip exactly that, or press Auto to let CLIPFORGE find the best moment in it. */
export function Timeline({ projectId, video, duration, clips, onChanged, editable, replayed = [] }: {
  projectId: string; video: string; duration: number; clips: Clip[]; onChanged: () => void; editable: boolean;
  /** 0.9.0: what viewers of the original watched again: from, to, how much (0-1). */
  replayed?: [number, number, number][];
}) {
  const toast = useToast();
  const player = useRef<HTMLVideoElement>(null);
  const bar = useRef<HTMLDivElement>(null);
  const { data: transcript } = useResource<{ words: Word[] }>(`/projects/${projectId}/transcript`);
  const words = useMemo(() => transcript?.words ?? [], [transcript]);
  const edges = useMemo(() => sentenceEdges(words), [words]);
  const [now, setNow] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [mark, setMark] = useState<[number, number] | null>(null);
  const [drag, setDrag] = useState<{ kind: "new" | "start" | "end"; from: number } | null>(null);
  const [snap, setSnap] = useState(true);
  const [zoom, setZoom] = useState(1);
  const [busy, setBusy] = useState<"" | "clip" | "auto">("");
  const total = Math.max(1, duration || player.current?.duration || 1);
  // the visible window of the timeline (zoomed in around the playhead)
  const span = total / zoom;
  const view0 = Math.max(0, Math.min(total - span, now - span / 2));
  const pct = (t: number) => ((t - view0) / span) * 100;

  useEffect(() => {
    const v = player.current;
    if (!v) return;
    const tick = () => {
      setNow(v.currentTime);
      if (mark && !v.paused && v.currentTime >= mark[1]) v.pause();
    };
    v.addEventListener("timeupdate", tick);
    return () => v.removeEventListener("timeupdate", tick);
  }, [mark]);

  const seek = useCallback((t: number) => { if (player.current) player.current.currentTime = t; setNow(t); }, []);
  const toggle = useCallback(() => (player.current?.paused ? void player.current.play() : player.current?.pause()), []);
  const snapStart = useCallback((t: number) => (snap && edges.starts.length ? nearest(edges.starts, t, 4) : t), [snap, edges]);
  const snapEnd = useCallback((t: number) => (snap && edges.ends.length ? nearest(edges.ends, t, 4) + 0.15 : t), [snap, edges]);

  const at = (clientX: number) => {
    const r = bar.current!.getBoundingClientRect();
    return Math.max(0, Math.min(total, view0 + ((clientX - r.left) / r.width) * span));
  };

  function down(e: React.PointerEvent) {
    const t = at(e.clientX);
    const near = span / 120;
    if (mark && Math.abs(t - mark[0]) < near) setDrag({ kind: "start", from: t });
    else if (mark && Math.abs(t - mark[1]) < near) setDrag({ kind: "end", from: t });
    else { setDrag({ kind: "new", from: t }); setMark(null); seek(t); }
    (e.target as HTMLElement).setPointerCapture(e.pointerId);
  }
  function move(e: React.PointerEvent) {
    if (!drag) return;
    const t = at(e.clientX);
    if (drag.kind === "new") {
      if (Math.abs(t - drag.from) > span / 400) setMark([Math.min(drag.from, t), Math.max(drag.from, t)]);
    } else if (mark) {
      setMark(drag.kind === "start" ? [Math.min(t, mark[1] - 1), mark[1]] : [mark[0], Math.max(t, mark[0] + 1)]);
      seek(t);
    }
  }
  function up() {
    if (drag && mark) setMark([snapStart(mark[0]), Math.max(snapStart(mark[0]) + 1, snapEnd(mark[1]))]);
    setDrag(null);
  }

  useEffect(() => {
    function key(e: KeyboardEvent) {
      const target = e.target as HTMLElement;
      if (target.closest("input, textarea, select, [contenteditable=true]")) return;
      if (!target.closest("[data-timeline]")) return;
      if (e.key === " ") { e.preventDefault(); toggle(); }
      else if (e.key.toLowerCase() === "i") setMark((m) => [snapStart(now), Math.max(snapStart(now) + 1, m?.[1] ?? Math.min(total, now + 30))]);
      else if (e.key.toLowerCase() === "o") setMark((m) => [Math.min(m?.[0] ?? Math.max(0, now - 30), now - 1), snapEnd(now)]);
      else if (e.key === "ArrowRight") seek(Math.min(total, now + 5));
      else if (e.key === "ArrowLeft") seek(Math.max(0, now - 5));
    }
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [now, total, toggle, seek, snapStart, snapEnd]);

  function playStretch(a: number, b: number) {
    setMark([a, b]);
    seek(a);
    void player.current?.play();
  }

  async function makeClip() {
    if (!mark) return;
    setBusy("clip");
    try {
      await api(`/projects/${projectId}/clips`, { body: { start_s: mark[0], end_s: mark[1] } });
      toast("success", `Making a clip of ${clock(mark[0])}–${clock(mark[1])} with your editing settings.`);
      setMark(null);
      onChanged();
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not make the clip");
    } finally {
      setBusy("");
    }
  }

  async function auto() {
    setBusy("auto");
    try {
      const r = await api<{ clips: { start_s: number; end_s: number }[] }>(`/projects/${projectId}/clips/auto`, {
        body: mark ? { start_s: mark[0], end_s: mark[1], count: 1 } : { count: 1 } });
      const c = r.clips[0];
      toast("success", c ? `Found a moment at ${clock(c.start_s)}–${clock(c.end_s)}; making it now.` : "Making the best new moment.");
      setMark(null);
      onChanged();
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Auto couldn't find a new moment");
    } finally {
      setBusy("");
    }
  }

  // the words around the playhead (about 12 s), the one being said highlighted
  const nearby = words.filter(([s]) => s >= now - 4 && s <= now + 8);
  const ticks = Array.from({ length: 9 }, (_, k) => view0 + (span * k) / 8);

  return (
    <Card className="overflow-hidden" data-timeline>
      <div className="bg-black">
        <video ref={player} src={video} preload="metadata" playsInline className="mx-auto max-h-[420px] w-full"
          onPlay={() => setPlaying(true)} onPause={() => setPlaying(false)} onClick={toggle} />
      </div>
      <div className="space-y-3 p-4" tabIndex={-1}>
        <div className="flex flex-wrap items-center gap-2">
          <button type="button" aria-label={playing ? "Pause" : "Play"} onClick={toggle}
            className="grid size-9 shrink-0 place-items-center rounded-full bg-primary text-white">
            {playing ? <Pause className="size-4" /> : <Play className="size-4" />}
          </button>
          <span className="font-mono text-[12px] tabular-nums text-muted">{clock(now)} / {clock(total)}</span>
          <div className="ml-auto flex items-center gap-1">
            <button type="button" title="Snap marks to whole sentences" aria-pressed={snap} onClick={() => setSnap(!snap)}
              className={clsx("grid size-8 place-items-center rounded-lg border", snap ? "border-primary bg-primary-soft text-primary" : "border-border text-muted")}>
              <Magnet className="size-4" />
            </button>
            <button type="button" title="Zoom out" disabled={zoom <= 1} onClick={() => setZoom(Math.max(1, zoom / 2))}
              className="grid size-8 place-items-center rounded-lg border border-border text-muted disabled:opacity-40"><ZoomOut className="size-4" /></button>
            <button type="button" title="Zoom in" disabled={zoom >= 16} onClick={() => setZoom(Math.min(16, zoom * 2))}
              className="grid size-8 place-items-center rounded-lg border border-border text-muted disabled:opacity-40"><ZoomIn className="size-4" /></button>
          </div>
          {mark && (
            <span className="flex items-center gap-2 rounded-lg bg-primary-soft px-2 py-1 text-[12px] font-medium text-primary">
              Marked {clock(mark[0])}–{clock(mark[1])} ({Math.round(mark[1] - mark[0])} s)
              <button type="button" aria-label="Clear the mark" onClick={() => setMark(null)}><X className="size-3.5" /></button>
            </span>
          )}
        </div>
        <div>
          <div className="relative mb-1 h-4 text-[10px] tabular-nums text-faint">
            {ticks.map((t) => <span key={t} className="absolute -translate-x-1/2" style={{ left: `${pct(t)}%` }}>{clock(t)}</span>)}
          </div>
          <div ref={bar} role="slider" aria-label="Timeline" aria-valuemin={0} aria-valuemax={Math.round(total)} aria-valuenow={Math.round(now)} tabIndex={0}
            onPointerDown={down} onPointerMove={move} onPointerUp={up}
            className="relative h-28 cursor-crosshair select-none overflow-hidden rounded-lg border border-border bg-surface-2">
            <Wave projectId={projectId} a={view0} b={view0 + span} pull={playing && zoom > 1} />
            {replayed.map(([a, b, v]) => (
              <div key={a} title="Viewers watched this again" className="pointer-events-none absolute bottom-0 bg-warning"
                style={{ left: `${pct(a)}%`, width: `${((b - a) / span) * 100}%`, height: `${8 + v * 26}%`, opacity: 0.35 + v * 0.3 }} />
            ))}
            {clips.map((c, i) => (
              <button key={c.id} type="button" title={`Clip ${c.rank}: ${clock(c.start_s)}–${clock(c.end_s)}${c.title ? ` · ${c.title}` : ""}`}
                onPointerDown={(e) => e.stopPropagation()} onClick={() => playStretch(c.start_s, c.end_s)}
                className="absolute top-1.5 h-5 truncate rounded-md px-1 text-[10px] font-bold text-white shadow-sm hover:brightness-110"
                style={{ left: `${pct(c.start_s)}%`, width: `${Math.max(0.6, ((c.end_s - c.start_s) / span) * 100)}%`, background: COLOURS[i % COLOURS.length] }}>
                {c.rank}{c.title ? ` · ${c.title}` : ""}
              </button>
            ))}
            {mark && (<>
              <div className="pointer-events-none absolute bottom-1.5 top-8 rounded-md border-2 border-primary bg-primary/25"
                style={{ left: `${pct(mark[0])}%`, width: `${((mark[1] - mark[0]) / span) * 100}%` }} />
              {[mark[0], mark[1]].map((t, k) => (
                <div key={k} className="pointer-events-none absolute bottom-0.5 top-7 w-1.5 -translate-x-1/2 cursor-ew-resize rounded bg-primary"
                  style={{ left: `${pct(t)}%` }} />
              ))}
            </>)}
            <div className="pointer-events-none absolute inset-y-0 w-0.5 bg-text" style={{ left: `${pct(now)}%` }} />
          </div>
        </div>
        {nearby.length > 0 && (
          <p className="max-h-16 overflow-hidden rounded-lg bg-surface-2 px-3 py-2 text-[13px] leading-relaxed">
            {nearby.map(([s, e, t], k) => (
              <button key={`${s}-${k}`} type="button" onClick={() => seek(s)}
                className={clsx("mr-1 rounded px-0.5", s <= now && now < e ? "bg-primary text-white" : s < now ? "text-muted" : "text-text", mark && s >= mark[0] && e <= mark[1] && "underline decoration-primary decoration-2")}>
                {t}
              </button>
            ))}
          </p>
        )}
        <p className="text-[12px] text-muted">
          Drag across the timeline to mark a stretch, drag its edges to adjust. Space plays, I / O set the start / end at the playhead,
          ← → move 5 s. {snap ? "Marks snap to whole sentences." : ""}{replayed.length > 0 && " Orange: what viewers of the original watched again."}
        </p>
        {editable && (
          <div className="flex flex-wrap gap-2">
            <Button size="sm" icon={<Scissors className="size-3.5" />} disabled={!mark || (mark[1] - mark[0]) < 3} loading={busy === "clip"} onClick={makeClip}>
              Clip the marked part
            </Button>
            <Button size="sm" variant="secondary" icon={<Sparkles className="size-3.5" />} loading={busy === "auto"} onClick={auto}>
              {mark ? "Auto — best moment in the mark" : "Auto — find another moment"}
            </Button>
            {mark && <Button size="sm" variant="ghost" icon={<Play className="size-3.5" />} onClick={() => playStretch(mark[0], mark[1])}>Play the mark</Button>}
          </div>
        )}
        {editable && words.length > 0 && <div className="border-t border-border pt-4"><FindMoment projectId={projectId} onPlay={playStretch} onChanged={onChanged} /></div>}
      </div>
    </Card>
  );
}
