"use client";

import { useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";

const kept = new Map<string, number[]>();

/** The pictures of a stretch of the video, with its sound drawn over them. Loads once the edges stand still. */
export function Wave({ projectId, a, b, query = "", pull = false, pictures = true, count }: {
  projectId: string; a: number; b: number; query?: string; pull?: boolean; pictures?: boolean; count?: number;
}) {
  const box = useRef<HTMLDivElement>(null), canvas = useRef<HTMLCanvasElement>(null);
  const [at, setAt] = useState({ a, b });
  const [wide, setWide] = useState(0);
  const [failed, setFailed] = useState(false);
  const [peaks, setPeaks] = useState<number[]>([]);
  useEffect(() => {
    if (pull) return;
    const timer = setTimeout(() => setAt({ a: Math.max(0, Math.floor(a * 2) / 2), b: Math.ceil(b * 2) / 2 }), 350);
    return () => clearTimeout(timer);
  }, [a, b, pull]);
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const watch = new ResizeObserver(() => setWide(el.clientWidth));
    watch.observe(el);
    return () => watch.disconnect();
  }, []);
  const n = Math.max(20, Math.min(2000, Math.round(wide / 3)));
  const long = Math.max(0.5, at.b - at.a);
  useEffect(() => {
    if (!wide) return;
    const path = `/projects/${projectId}/peaks?start=${at.a.toFixed(1)}&end=${(at.a + long).toFixed(1)}&count=${n}${query}`;
    const have = kept.get(path);
    if (have) { setPeaks(have); return; }
    let on = true;
    api<{ peaks: number[] }>(path).then((r) => { if (kept.size > 200) kept.clear(); kept.set(path, r.peaks); if (on) setPeaks(r.peaks); }).catch(() => undefined);
    return () => { on = false; };
  }, [projectId, at.a, long, n, query, wide]);
  useEffect(() => {
    const c = canvas.current;
    if (!c || !wide) return;
    const h = c.clientHeight, k = window.devicePixelRatio || 1;
    c.width = wide * k; c.height = h * k;
    const g = c.getContext("2d");
    if (!g) return;
    g.scale(k, k);
    g.fillStyle = getComputedStyle(c).color;
    const step = wide / Math.max(1, peaks.length);
    peaks.forEach((p, i) => { const y = Math.max(1, (p / 100) * (h - 4)); g.fillRect(i * step, (h - y) / 2, Math.max(1, step - 1), y); });
  }, [peaks, wide]);
  const frames = count ?? Math.max(4, Math.min(60, Math.round(wide / 80)));
  return (
    <div ref={box} className="pointer-events-none absolute inset-0 flex flex-col">
      {pictures && !failed && wide > 0 && (
        // eslint-disable-next-line @next/next/no-img-element
        <img alt="" draggable={false} onError={() => setFailed(true)} className="h-3/5 w-full object-fill"
          src={`/api/projects/${projectId}/strip?start=${at.a.toFixed(1)}&end=${(at.a + long).toFixed(1)}&count=${frames}${query}`} />
      )}
      <canvas ref={canvas} className="min-h-0 w-full flex-1 text-primary/70" />
    </div>
  );
}
