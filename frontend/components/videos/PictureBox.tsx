"use client";

import clsx from "clsx";
import { Maximize2, Plus, Trash2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Button, Field } from "@/components/ui";
import type { HandFrame } from "@/lib/types";

const clock = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

/** 0.9.0: drag the frame over the part of the picture the clip shows; from any moment on it can be another part. */
export function PictureBox({ video, start, end, ratio, frames, onChange }: {
  video: string; start: number; end: number; /** width / height of the finished clip */ ratio: number;
  frames: HandFrame[]; onChange: (frames: HandFrame[]) => void;
}) {
  const player = useRef<HTMLVideoElement>(null), area = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState<[number, number]>([16, 9]);
  const [at, setAt] = useState(start);
  const [grab, setGrab] = useState<{ x: number; y: number; fx: number; fy: number } | null>(null);
  useEffect(() => { if (player.current) player.current.currentTime = at; }, [at]);

  const now = Math.max(0, frames.findLastIndex((f) => (f.from ?? 0) <= at + 0.01));
  const f = frames[now];
  // the frame in shares of the picture, as the maker cuts it
  const [w, h] = size;
  const high = f ? Math.min(h, w / ratio) / Math.max(1, f.zoom) : 0, wide = high * ratio;
  const clamp = (v: number, half: number) => Math.max(half, Math.min(1 - half, v));
  const cx = f ? clamp(f.x, wide / w / 2) : 0.5, cy = f ? clamp(f.y, high / h / 2) : 0.5;

  /** Each stretch goes on until the next one starts. */
  function put(list: HandFrame[]) {
    const sorted = [...list].sort((p, q) => (p.from ?? 0) - (q.from ?? 0));
    onChange(sorted.map((x, i) => ({ ...x, to: sorted[i + 1]?.from ?? null })));
  }
  const set = (patch: Partial<HandFrame>) => f && put(frames.map((x, i) => (i === now ? { ...x, ...patch } : x)));

  if (!frames.length) {
    return <Button size="sm" variant="secondary" onClick={() => put([{ from: null, x: 0.5, y: 0.5, zoom: 1 }])}>Choose the part of the picture myself</Button>;
  }
  return (
    <div className="space-y-3">
      <div ref={area} className="relative mx-auto w-full max-w-lg touch-none select-none overflow-hidden rounded-lg bg-black" style={{ aspectRatio: `${w} / ${h}` }}
        onPointerMove={(e) => {
          const r = area.current?.getBoundingClientRect();
          if (grab && r) set({ x: clamp(grab.fx + (e.clientX - grab.x) / r.width, wide / w / 2), y: clamp(grab.fy + (e.clientY - grab.y) / r.height, high / h / 2) });
        }}
        onPointerUp={() => setGrab(null)}>
        <video ref={player} src={video} preload="auto" muted playsInline className="absolute inset-0 size-full"
          onLoadedMetadata={(e) => { const v = e.currentTarget; if (v.videoWidth) setSize([v.videoWidth, v.videoHeight]); v.currentTime = at; }} />
        {f && !f.whole && (
          <div role="slider" tabIndex={0} aria-label="The part of the picture that is shown. Drag it, or use the arrow keys." aria-valuenow={Math.round(cx * 100)}
            onPointerDown={(e) => { e.currentTarget.setPointerCapture(e.pointerId); setGrab({ x: e.clientX, y: e.clientY, fx: cx, fy: cy }); }}
            onKeyDown={(e) => {
              const by = { ArrowLeft: [-0.01, 0], ArrowRight: [0.01, 0], ArrowUp: [0, -0.01], ArrowDown: [0, 0.01] }[e.key];
              if (by) { e.preventDefault(); set({ x: clamp(cx + by[0], wide / w / 2), y: clamp(cy + by[1], high / h / 2) }); }
            }}
            className={clsx("absolute rounded-sm border-2 border-primary shadow-[0_0_0_9999px_rgba(0,0,0,.55)] outline-none focus-visible:border-white", grab ? "cursor-grabbing" : "cursor-grab")}
            style={{ left: `${(cx - wide / w / 2) * 100}%`, top: `${(cy - high / h / 2) * 100}%`, width: `${(wide / w) * 100}%`, height: `${(high / h) * 100}%` }} />
        )}
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label={`Moment ${clock(at)}`}>{(id) => <input id={id} type="range" className="w-full accent-[var(--primary)]" min={start} max={end} step={0.1} value={at} onChange={(e) => setAt(Number(e.target.value))} />}</Field>
        <Field label={`Closer ${f?.zoom.toFixed(1)}×`}>{(id) => <input id={id} type="range" className="w-full accent-[var(--primary)]" min={1} max={4} step={0.1} disabled={f?.whole} value={f?.zoom ?? 1} onChange={(e) => set({ zoom: Number(e.target.value) })} />}</Field>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" variant="secondary" icon={<Plus className="size-3.5" />} disabled={at - (f?.from ?? start) < 0.5}
          onClick={() => f && put([...frames, { ...f, from: Number(at.toFixed(1)) }])}>Another part from {clock(at)} on</Button>
        <Button size="sm" variant={f?.whole ? "primary" : "ghost"} icon={<Maximize2 className="size-3.5" />} aria-pressed={!!f?.whole} onClick={() => set({ whole: !f?.whole })}>Whole picture</Button>
        <Button size="sm" variant="ghost" icon={<Trash2 className="size-3.5" />} onClick={() => put(now === 0 ? frames.slice(1).map((x, i) => (i ? x : { ...x, from: null })) : frames.filter((_, i) => i !== now))}>
          {frames.length > 1 ? "Remove this one" : "Let the tool choose"}</Button>
      </div>
      {frames.length > 1 && (
        <div className="flex flex-wrap gap-1.5 text-[12px]">
          {frames.map((x, i) => (
            <button key={i} type="button" onClick={() => setAt(Math.max(start, x.from ?? start))} className={clsx("rounded-lg border px-2 py-1", i === now ? "border-primary bg-primary-soft text-primary" : "border-border text-muted")}>
              from {clock(Math.max(start, x.from ?? start))}{x.whole ? " · whole" : ""}</button>
          ))}
        </div>
      )}
    </div>
  );
}
