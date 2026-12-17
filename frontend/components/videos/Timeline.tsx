"use client";

import clsx from "clsx";
import { Pause, Play, Scissors, Sparkles, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useToast } from "@/components/toast";
import { Button, Card } from "@/components/ui";
import { api } from "@/lib/api";
import type { Clip } from "@/lib/types";

const COLOURS = ["#7C5CFF", "#22C55E", "#F59E0B", "#EF4444", "#06B6D4", "#EC4899", "#84CC16", "#F97316"];

function clock(s: number) {
  const m = Math.floor(s / 60);
  return `${m}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
}

/** 0.7.40: the source video with a timeline under it. The clips made from it show as coloured bars
 * (click one to play it). Drag on the timeline to mark a stretch, then make a clip of exactly that,
 * or press Auto to let CLIPFORGE find the best moment in it (or in the whole video). */
export function Timeline({ projectId, video, duration, clips, onChanged, editable }: {
  projectId: string; video: string; duration: number; clips: Clip[]; onChanged: () => void; editable: boolean;
}) {
  const toast = useToast();
  const player = useRef<HTMLVideoElement>(null);
  const bar = useRef<HTMLDivElement>(null);
  const [now, setNow] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [mark, setMark] = useState<[number, number] | null>(null);
  const [drag, setDrag] = useState<number | null>(null);
  const [busy, setBusy] = useState<"" | "clip" | "auto">("");
  const total = Math.max(1, duration || player.current?.duration || 1);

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

  const at = (clientX: number) => {
    const r = bar.current!.getBoundingClientRect();
    return Math.max(0, Math.min(total, ((clientX - r.left) / r.width) * total));
  };
  const seek = (t: number) => { if (player.current) player.current.currentTime = t; setNow(t); };

  function down(e: React.PointerEvent) {
    const t = at(e.clientX);
    setDrag(t);
    setMark(null);
    seek(t);
    (e.target as HTMLElement).setPointerCapture(e.pointerId);
  }
  function move(e: React.PointerEvent) {
    if (drag == null) return;
    const t = at(e.clientX);
    if (Math.abs(t - drag) > total / 400) setMark([Math.min(drag, t), Math.max(drag, t)]);
  }
  function up() { setDrag(null); }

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

  return (
    <Card className="overflow-hidden">
      <div className="bg-black">
        <video ref={player} src={video} preload="metadata" playsInline className="mx-auto max-h-[420px] w-full"
          onPlay={() => setPlaying(true)} onPause={() => setPlaying(false)} onClick={() => (player.current?.paused ? player.current.play() : player.current?.pause())} />
      </div>
      <div className="space-y-3 p-4">
        <div className="flex items-center gap-3">
          <button type="button" aria-label={playing ? "Pause" : "Play"} onClick={() => (player.current?.paused ? player.current.play() : player.current?.pause())}
            className="grid size-9 shrink-0 place-items-center rounded-full bg-primary text-white">
            {playing ? <Pause className="size-4" /> : <Play className="size-4" />}
          </button>
          <span className="font-mono text-[12px] tabular-nums text-muted">{clock(now)} / {clock(total)}</span>
          {mark && (
            <span className="ml-auto flex items-center gap-2 rounded-lg bg-primary-soft px-2 py-1 text-[12px] font-medium text-primary">
              Marked {clock(mark[0])}–{clock(mark[1])} ({Math.round(mark[1] - mark[0])} s)
              <button type="button" aria-label="Clear the mark" onClick={() => setMark(null)}><X className="size-3.5" /></button>
            </span>
          )}
        </div>
        <div ref={bar} role="slider" aria-label="Timeline" aria-valuemin={0} aria-valuemax={Math.round(total)} aria-valuenow={Math.round(now)} tabIndex={0}
          onPointerDown={down} onPointerMove={move} onPointerUp={up}
          onKeyDown={(e) => { if (e.key === "ArrowRight") seek(Math.min(total, now + 5)); if (e.key === "ArrowLeft") seek(Math.max(0, now - 5)); }}
          className="relative h-14 cursor-crosshair select-none rounded-lg border border-border bg-surface-2">
          {clips.map((c, i) => (
            <button key={c.id} type="button" title={`Clip ${c.rank}: ${clock(c.start_s)}–${clock(c.end_s)}${c.title ? ` · ${c.title}` : ""}`}
              onPointerDown={(e) => e.stopPropagation()} onClick={() => playStretch(c.start_s, c.end_s)}
              className="absolute top-1.5 h-5 rounded-md text-[10px] font-bold text-white shadow-sm hover:brightness-110"
              style={{ left: `${(c.start_s / total) * 100}%`, width: `${Math.max(0.6, ((c.end_s - c.start_s) / total) * 100)}%`, background: COLOURS[i % COLOURS.length] }}>
              {c.rank}
            </button>
          ))}
          {mark && (
            <div className="pointer-events-none absolute bottom-1.5 top-8 rounded-md border-2 border-primary bg-primary/25"
              style={{ left: `${(mark[0] / total) * 100}%`, width: `${((mark[1] - mark[0]) / total) * 100}%` }} />
          )}
          <div className="pointer-events-none absolute inset-y-0 w-0.5 bg-text" style={{ left: `${(now / total) * 100}%` }} />
        </div>
        <p className="text-[12px] text-muted">Coloured bars are your clips (click to play one). Drag across the timeline to mark a stretch.</p>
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
      </div>
    </Card>
  );
}
