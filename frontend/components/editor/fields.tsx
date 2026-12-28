"use client";

import clsx from "clsx";
import { ChevronDown, Pipette } from "lucide-react";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { clamp } from "./model";

/** A number to pull or to type; double click on the name brings it back to rest. ``keys``: the diamond that makes it move over time. */
export function Slide({ label, value, min, max, step = 1, rest = 0, unit = "", onChange, keys }: {
  label: string; value: number; min: number; max: number; step?: number; rest?: number; unit?: string; onChange: (v: number) => void;
  keys?: { on: boolean; here: boolean; toggle: () => void };
}) {
  const [text, setText] = useState<string | null>(null);
  const places = step < 0.1 ? 2 : step < 1 ? 1 : 0;
  const print = (v: number) => (Math.round(v * 10 ** places) / 10 ** places).toString();
  const zero = clamp((rest - min) / (max - min), 0, 1), at = clamp((value - min) / (max - min), 0, 1);
  const done = () => { const v = parseFloat((text ?? "").replace(",", ".")); if (text !== null && Number.isFinite(v)) onChange(clamp(v, min, max)); setText(null); };
  return (
    <div className="flex h-8 items-center gap-2 text-[13px]">
      <button type="button" className={clsx("w-[104px] shrink-0 truncate text-left", Math.abs(value - rest) > 1e-6 ? "text-text" : "text-muted")} title={`${label}: double click brings it back`} onDoubleClick={() => onChange(rest)}>{label}</button>
      <input type="range" aria-label={label} min={min} max={max} step={step} value={clamp(value, min, max)} onChange={(e) => onChange(Number(e.target.value))} onDoubleClick={() => onChange(rest)} className="cf-slide min-w-0 flex-1"
        style={{ background: `linear-gradient(90deg, rgba(255,255,255,.14) ${Math.min(zero, at) * 100}%, #8b7bff ${Math.min(zero, at) * 100}%, #8b7bff ${Math.max(zero, at) * 100}%, rgba(255,255,255,.14) ${Math.max(zero, at) * 100}%)` }} />
      <input aria-label={`${label}, typed`} value={text ?? `${print(value)}${unit}`} onFocus={(e) => { setText(print(value)); requestAnimationFrame(() => e.target.select()); }} onChange={(e) => setText(e.target.value)} onBlur={done}
        onKeyDown={(e) => { if (e.key === "Enter") (e.target as HTMLInputElement).blur(); if (e.key === "ArrowUp" || e.key === "ArrowDown") { e.preventDefault(); const v = clamp(value + (e.key === "ArrowUp" ? step : -step), min, max); onChange(v); setText(print(v)); } }}
        className="h-7 w-13 shrink-0 rounded bg-white/[0.07] px-1 text-right tabular-nums text-text outline-none focus:ring-1 focus:ring-primary" />
      {keys && <Diamond {...keys} label={label} />}
    </div>
  );
}

export function Diamond({ on, here, toggle, label }: { on: boolean; here: boolean; toggle: () => void; label: string }) {
  return (
    <button type="button" onClick={toggle} aria-label={here ? `Take the keyframe of ${label} away` : `Keyframe for ${label} here`} title={here ? "Take this keyframe away" : on ? "Add a keyframe here" : "Make it change over time: set a keyframe here"} className="flex size-5 shrink-0 items-center justify-center">
      <span className={clsx("size-2 rotate-45 border", here ? "border-[#ffd400] bg-[#ffd400]" : on ? "border-[#ffd400]" : "border-white/35 hover:border-white")} />
    </button>
  );
}

export function Pick({ label, value, onChange, options, grouped }: { label: string; value: string; onChange: (v: string) => void; options: { key: string; label: string; group?: string }[]; grouped?: boolean }) {
  const groups = grouped ? [...new Set(options.map((o) => o.group ?? ""))] : [];
  return (
    <label className="flex h-9 items-center gap-2 text-[13px]">
      <span className="w-[104px] shrink-0 truncate text-muted">{label}</span>
      <select value={value} onChange={(e) => onChange(e.target.value)} className="h-8 min-w-0 flex-1 rounded-md border border-white/10 bg-[#1a1b2e] px-2 text-[13px] text-text outline-none focus:border-primary">
        {grouped ? groups.map((g) => <optgroup key={g} label={g || "More"}>{options.filter((o) => (o.group ?? "") === g).map((o) => <option key={o.key} value={o.key}>{o.label}</option>)}</optgroup>) : options.map((o) => <option key={o.key} value={o.key}>{o.label}</option>)}
      </select>
    </label>
  );
}

export function Check({ label, value, onChange, hint }: { label: string; value: boolean; onChange: (v: boolean) => void; hint?: string }) {
  return (
    <label className="flex min-h-8 cursor-pointer items-center gap-2 text-[13px] text-text" title={hint}>
      <input type="checkbox" checked={value} onChange={(e) => onChange(e.target.checked)} className="size-4 shrink-0 accent-[#8b7bff]" />{label}
    </label>
  );
}

const SWATCHES = ["#FFFFFF", "#000000", "#FFD400", "#FF3B30", "#FF7A00", "#34C759", "#00C2FF", "#2F6BFF", "#7C3AED", "#FF4FD8"];
export function Ink({ label, value, onChange, pick }: { label: string; value: string; onChange: (v: string) => void; pick?: () => void }) {
  const [text, setText] = useState(value);
  useEffect(() => setText(value), [value]);
  const [open, setOpen] = useState(false);
  return (
    <div className="text-[13px]">
      <div className="flex h-9 items-center gap-2">
        <span className="w-[104px] shrink-0 truncate text-muted">{label}</span>
        <input type="color" aria-label={label} value={value.slice(0, 7)} onChange={(e) => onChange(e.target.value.toUpperCase())} className="h-7 w-9 shrink-0 cursor-pointer rounded border border-white/15 bg-transparent p-0.5" />
        <input aria-label={`${label}, code`} value={text} onChange={(e) => { setText(e.target.value); if (/^#[0-9a-f]{6}$/i.test(e.target.value)) onChange(e.target.value.toUpperCase()); }} onBlur={() => setText(value)} className="h-7 w-[74px] rounded bg-white/[0.07] px-1.5 text-text outline-none focus:ring-1 focus:ring-primary" />
        {pick && <button type="button" title="Take a colour out of the picture" aria-label="Take a colour out of the picture" onClick={pick} className="rounded p-1 text-muted hover:bg-white/10 hover:text-white"><Pipette className="size-3.5" /></button>}
        <button type="button" aria-label="Ready colours" aria-expanded={open} onClick={() => setOpen(!open)} className="rounded p-1 text-muted hover:bg-white/10 hover:text-white"><ChevronDown className={clsx("size-3.5 transition-transform", open && "rotate-180")} /></button>
      </div>
      {open && <div className="mb-1 flex flex-wrap gap-1 pl-[112px]">{SWATCHES.map((c) => <button key={c} type="button" aria-label={c} onClick={() => onChange(c)} className="size-6 rounded border border-white/25" style={{ background: c }} />)}</div>}
    </div>
  );
}

const closed = new Set<string>();
export function Group({ title, children, action, start = true }: { title: string; children: ReactNode; action?: ReactNode; start?: boolean }) {
  const [open, setOpen] = useState(() => (closed.has(title) ? false : closed.has(`+${title}`) ? true : start));
  return (
    <section className="border-b border-white/[0.07] px-3 py-1.5">
      <div className="flex h-8 items-center justify-between">
        <button type="button" aria-expanded={open} onClick={() => { closed.delete(title); closed.delete(`+${title}`); closed.add(open ? title : `+${title}`); setOpen(!open); }} className="flex items-center gap-1 text-[13px] font-semibold text-text"><ChevronDown className={clsx("size-3.5 text-muted transition-transform", !open && "-rotate-90")} />{title}</button>
        {action}
      </div>
      {open && <div className="pb-1.5">{children}</div>}
    </section>
  );
}

export const Chip = ({ on, onClick, children, title }: { on?: boolean; onClick: () => void; children: ReactNode; title?: string }) => (
  <button type="button" title={title} aria-pressed={on} onClick={onClick} className={clsx("rounded-md border px-2.5 py-1.5 text-[12px] transition-colors", on ? "border-primary bg-primary-soft text-white" : "border-white/10 bg-white/[0.04] text-muted hover:border-white/30 hover:text-white")}>{children}</button>
);

/** The tone curve: click to add a point, pull it, double click takes it away. */
export function Curve({ points, onChange, tint }: { points: number[][]; onChange: (p: number[][]) => void; tint: string }) {
  const box = useRef<SVGSVGElement>(null);
  const S = 200, list = points.length >= 2 ? points : [[0, 0], [1, 1]];
  const at = (e: { clientX: number; clientY: number }) => { const r = box.current!.getBoundingClientRect(); return [clamp((e.clientX - r.left) / r.width, 0, 1), clamp(1 - (e.clientY - r.top) / r.height, 0, 1)]; };
  const hold = (n: number, all: number[][]) => {
    let now = all;
    const move = (e: PointerEvent) => {
      const [x, y] = at(e), edge = n === 0 || n === now.length - 1;
      now = now.map((p, i) => (i === n ? [edge && (n === 0 ? x < 0.02 : x > 0.98) ? n === 0 ? 0 : 1 : clamp(x, n ? now[n - 1][0] + 0.015 : 0, n < now.length - 1 ? now[n + 1][0] - 0.015 : 1), y] : p));
      onChange(now.map((p) => p.map((v) => Math.round(v * 1e4) / 1e4)));
    };
    const up = () => { window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up); };
    window.addEventListener("pointermove", move); window.addEventListener("pointerup", up);
  };
  const line = smooth(list);
  return (
    <svg ref={box} viewBox={`0 0 ${S} ${S}`} role="application" aria-label="Tone curve" className="my-1 aspect-square w-full touch-none rounded-md bg-black/40"
      onPointerDown={(e) => { const [x, y] = at(e); const near = list.findIndex((p) => Math.hypot(p[0] - x, p[1] - y) < 0.05); if (near >= 0) { hold(near, list); return; } if (list.length > 14) return; const next = [...list, [x, y]].sort((a, b) => a[0] - b[0]); onChange(next); hold(next.findIndex((p) => p[0] === x), next); }}
      onDoubleClick={(e) => { const [x, y] = at(e); const near = list.findIndex((p) => Math.hypot(p[0] - x, p[1] - y) < 0.05); if (near > 0 && near < list.length - 1) onChange(list.filter((_, i) => i !== near)); }}>
      {[0.25, 0.5, 0.75].map((g) => <g key={g} stroke="rgba(255,255,255,.1)"><line x1={g * S} x2={g * S} y1={0} y2={S} /><line y1={g * S} y2={g * S} x1={0} x2={S} /></g>)}
      <line x1={0} y1={S} x2={S} y2={0} stroke="rgba(255,255,255,.18)" />
      <polyline points={line.map(([x, y]) => `${x * S},${(1 - y) * S}`).join(" ")} fill="none" stroke={tint} strokeWidth={2} />
      {list.map(([x, y], i) => <circle key={i} cx={x * S} cy={(1 - y) * S} r={4.5} fill="#fff" stroke={tint} strokeWidth={2} />)}
    </svg>
  );
}

/** The same monotone curve as the server's. */
function smooth(p: number[][]): number[][] {
  const n = p.length, h: number[] = [], d: number[] = [], m = new Array(n).fill(0);
  for (let i = 0; i < n - 1; i++) { h.push(p[i + 1][0] - p[i][0]); d.push((p[i + 1][1] - p[i][1]) / Math.max(1e-6, h[i])); }
  m[0] = d[0]; m[n - 1] = d[n - 2];
  for (let i = 1; i < n - 1; i++) m[i] = d[i - 1] * d[i] <= 0 ? 0 : (3 * (h[i - 1] + h[i])) / ((2 * h[i] + h[i - 1]) / d[i - 1] + (h[i] + 2 * h[i - 1]) / d[i]);
  const out = [[0, p[0][1]]];
  for (let i = 0; i < n - 1; i++) for (let k = 0; k <= 12; k++) { const t = k / 12; out.push([p[i][0] + t * h[i], clamp((1 + 2 * t) * (1 - t) ** 2 * p[i][1] + t * (1 - t) ** 2 * h[i] * m[i] + t * t * (3 - 2 * t) * p[i + 1][1] + t * t * (t - 1) * h[i] * m[i + 1], 0, 1)]); }
  out.push([1, p[n - 1][1]]);
  return out;
}

/** A colour wheel: how far from the middle is how strong. */
export function Wheel({ label, value, onChange }: { label: string; value: { h?: number; s?: number; l?: number }; onChange: (v: { h: number; s: number; l: number }) => void }) {
  const box = useRef<HTMLDivElement>(null);
  const v = { h: value.h ?? 0, s: value.s ?? 0, l: value.l ?? 0 }, a = (v.h * Math.PI) / 180, k = Math.min(1, v.s / 60);
  const set = (e: { clientX: number; clientY: number }) => { const r = box.current!.getBoundingClientRect(), x = (e.clientX - r.left) / r.width - 0.5, y = (e.clientY - r.top) / r.height - 0.5; onChange({ ...v, h: Math.round(((Math.atan2(y, x) * 180) / Math.PI + 360) % 360), s: Math.round(Math.min(1, Math.hypot(x, y) * 2) * 60) }); };
  return (
    <div className="text-center text-[12px] text-muted">
      <div ref={box} role="slider" aria-label={`${label}: colour`} aria-valuenow={v.s} aria-valuemin={0} aria-valuemax={100} tabIndex={0} title="Pull to colour it, double click brings it back" className="relative mx-auto aspect-square w-[88px] cursor-crosshair touch-none rounded-full border border-white/15"
        style={{ background: "radial-gradient(circle, #6b6b78 0%, transparent 72%), conic-gradient(from 90deg, hsl(0 70% 50%), hsl(60 70% 50%), hsl(120 70% 45%), hsl(180 70% 45%), hsl(240 70% 58%), hsl(300 70% 50%), hsl(360 70% 50%))" }}
        onPointerDown={(e) => { set(e); const up = () => { window.removeEventListener("pointermove", set); window.removeEventListener("pointerup", up); }; window.addEventListener("pointermove", set); window.addEventListener("pointerup", up); }} onDoubleClick={() => onChange({ h: 0, s: 0, l: 0 })}
        onKeyDown={(e) => { const d = { ArrowLeft: [-5, 0], ArrowRight: [5, 0], ArrowUp: [0, 3], ArrowDown: [0, -3] }[e.key]; if (d) { e.preventDefault(); onChange({ ...v, h: (v.h + d[0] + 360) % 360, s: clamp(v.s + d[1], 0, 100) }); } }}>
        <span className="absolute size-3 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-white shadow" style={{ left: `${50 + Math.cos(a) * k * 46}%`, top: `${50 + Math.sin(a) * k * 46}%`, background: v.s ? `hsl(${v.h} 70% 50%)` : "#777" }} />
      </div>
      <input type="range" aria-label={`${label}: brightness`} min={-100} max={100} value={v.l} onChange={(e) => onChange({ ...v, l: Number(e.target.value) })} onDoubleClick={() => onChange({ ...v, l: 0 })} className="cf-slide mt-1.5 w-[88px]" style={{ background: "linear-gradient(90deg,#000,#fff)" }} />
      <div>{label}</div>
    </div>
  );
}

let running = 0;
const line: (() => void)[] = [];
const next = () => { while (running < 2 && line.length) { running++; line.shift()!(); } };
/** A small picture the server has to make first: two at a time, so they never keep the player waiting for its video. */
export function Thumb({ src, className, style }: { src: string; className?: string; style?: React.CSSProperties }) {
  const box = useRef<HTMLSpanElement>(null);
  const [url, setUrl] = useState("");
  useEffect(() => {
    let alive = true, mine = "";
    const eye = new IntersectionObserver((seen) => {
      if (!seen.some((x) => x.isIntersecting)) return;
      eye.disconnect();
      line.push(() => {
        if (!alive) { running--; next(); return; }
        fetch(src, { credentials: "same-origin" }).then((r) => (r.ok ? r.blob() : null)).then((b) => { if (b && alive) setUrl((mine = URL.createObjectURL(b))); }, () => undefined).finally(() => { running--; next(); });
      });
      next();
    }, { rootMargin: "100px" });
    if (box.current) eye.observe(box.current);
    return () => { alive = false; eye.disconnect(); if (mine) URL.revokeObjectURL(mine); };
  }, [src]);
  return <span ref={box} className={clsx("block", className)} style={style}>{url && <img alt="" draggable={false} src={url} className="pointer-events-none size-full max-w-none object-cover" />}</span>;
}
