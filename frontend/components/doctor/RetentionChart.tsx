"use client";

import { useEffect, useId, useRef, useState } from "react";
import { clock, percent, type Leak } from "./types";

const H = 220, L = 38, R = 12, T = 14, B = 26;

/** Of 100 people who were there at the start, how many were still there at each second. The seconds where many left are shaded. */
export function RetentionChart({ graph, leaks, duration, onSeek }: { graph: [number, number][]; leaks: Leak[]; duration: number; onSeek?: (second: number) => void }) {
  const id = useId();
  const svg = useRef<SVGSVGElement>(null);
  const [at, setAt] = useState<number | null>(null);
  const [table, setTable] = useState(false);
  const [W, setW] = useState(640); // as wide as it is shown, so the writing keeps its size on a phone
  useEffect(() => {
    if (!svg.current) return;
    const seen = new ResizeObserver(([box]) => setW(Math.max(240, Math.round(box.contentRect.width))));
    seen.observe(svg.current);
    return () => seen.disconnect();
  }, [table]);
  const top = Math.max(1, Math.ceil(Math.max(...graph.map((p) => p[1])) * 10) / 10);
  const x = (s: number) => L + (s / duration) * (W - L - R);
  const y = (v: number) => T + (1 - v / top) * (H - T - B);
  const share = (s: number) => {
    const k = graph.findIndex((p) => p[0] >= s);
    if (k <= 0) return graph[k === 0 ? 0 : graph.length - 1][1];
    const [a, b] = [graph[k - 1], graph[k]];
    return a[1] + ((b[1] - a[1]) * (s - a[0])) / (b[0] - a[0] || 1);
  };
  const line = graph.map((p, i) => `${i ? "L" : "M"}${x(p[0]).toFixed(1)},${y(p[1]).toFixed(1)}`).join("");
  const step = duration > 90 ? 30 : duration > 40 ? 10 : 5;
  const every = step * Math.max(1, Math.ceil(44 / ((step / duration) * (W - L - R))));
  const ticks = Array.from({ length: Math.floor(duration / every) + 1 }, (_, i) => i * every);
  const second = (clientX: number) => {
    const box = svg.current!.getBoundingClientRect();
    return Math.min(duration, Math.max(0, ((((clientX - box.left) / box.width) * W - L) / (W - L - R)) * duration));
  };
  const inLeak = at !== null ? leaks.find((k) => at >= k.start && at <= k.end) : undefined;

  if (table) {
    return (
      <div>
        <div className="max-h-56 overflow-y-auto rounded-xl border border-border">
          <table className="w-full text-[13px]">
            <thead className="sticky top-0 bg-surface-2 text-left text-muted"><tr><th className="px-3 py-1.5 font-medium">Second</th><th className="px-3 py-1.5 font-medium">Still watching</th></tr></thead>
            <tbody>{Array.from({ length: Math.floor(duration) + 1 }, (_, s) => (
              <tr key={s} className="border-t border-border"><td className="px-3 py-1 tabular-nums">{clock(s)}</td><td className="px-3 py-1 tabular-nums">{percent(share(s))}</td></tr>
            ))}</tbody>
          </table>
        </div>
        <button type="button" onClick={() => setTable(false)} className="mt-2 text-[12px] font-medium text-primary hover:underline">Show the graph</button>
      </div>
    );
  }
  return (
    <div>
      <div className="relative">
        <svg ref={svg} viewBox={`0 0 ${W} ${H}`} height={H} className="block w-full touch-pan-y select-none" role="img" aria-labelledby={id} tabIndex={0}
          onPointerMove={(e) => setAt(second(e.clientX))} onPointerLeave={() => setAt(null)} onClick={(e) => onSeek?.(second(e.clientX))}
          onKeyDown={(e) => {
            if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
              e.preventDefault();
              setAt((v) => Math.min(duration, Math.max(0, (v ?? 0) + (e.key === "ArrowRight" ? 1 : -1))));
            } else if (e.key === "Enter" && at !== null) onSeek?.(at);
          }} onBlur={() => setAt(null)}>
          <title id={id}>{`People still watching, second by second.${leaks.length ? ` Many left at ${leaks.map((k) => clock(k.at)).join(", ")}.` : ""}`}</title>
          {[0, 0.5, 1].filter((v) => v <= top).map((v) => (
            <g key={v}>
              <line x1={L} x2={W - R} y1={y(v)} y2={y(v)} stroke="var(--border)" strokeWidth={1} />
              <text x={L - 6} y={y(v) + 4} textAnchor="end" fontSize={11} fill="var(--faint)">{percent(v)}</text>
            </g>
          ))}
          {ticks.map((s) => <text key={s} x={x(s)} y={H - 8} textAnchor="middle" fontSize={11} fill="var(--faint)">{clock(s)}</text>)}
          {leaks.map((k) => (
            <g key={k.start}>
              <rect x={x(k.start)} width={Math.max(4, x(k.end) - x(k.start))} y={T} height={H - T - B} fill="var(--danger)" opacity={0.13} rx={3} />
              {k.lost > 0 && <text x={Math.min(W - R - 18, Math.max(L + 18, x((k.start + k.end) / 2)))} y={H - B - 8} textAnchor="middle" fontSize={12} fontWeight={600} fill="var(--text)">−{percent(k.lost)}</text>}
            </g>
          ))}
          <path d={line} fill="none" stroke="var(--primary)" strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
          {at !== null && (
            <g pointerEvents="none">
              <line x1={x(at)} x2={x(at)} y1={T} y2={H - B} stroke="var(--muted)" strokeWidth={1} />
              <circle cx={x(at)} cy={y(share(at))} r={5} fill="var(--primary)" stroke="var(--surface)" strokeWidth={2} />
            </g>
          )}
        </svg>
        {at !== null && (
          <div className="pointer-events-none absolute top-0 z-10 rounded-lg border border-border bg-surface px-2.5 py-1.5 text-[12px] shadow-lg"
            style={{ left: `${(x(at) / W) * 100}%`, transform: at > duration * 0.7 ? "translateX(calc(-100% - 10px))" : "translateX(10px)" }}>
            <span className="font-semibold tabular-nums">{percent(share(at))}</span> <span className="text-muted">still there at {clock(at)}</span>
            {inLeak?.quote && <p className="max-w-52 truncate text-faint">“{inLeak.quote}”</p>}
          </div>
        )}
      </div>
      <div className="mt-1 flex flex-wrap items-center gap-x-4 gap-y-1 text-[12px] text-muted">
        <span className="inline-flex items-center gap-1.5"><span className="h-0.5 w-4 rounded bg-primary" aria-hidden />People still watching</span>
        {leaks.length > 0 && <span className="inline-flex items-center gap-1.5"><span className="size-3 rounded-sm bg-danger/25" aria-hidden />Where many left</span>}
        <button type="button" onClick={() => setTable(true)} className="ml-auto font-medium text-primary hover:underline">Show as a table</button>
      </div>
    </div>
  );
}

/** The same curve, small, for the list. */
export function Spark({ leaks, duration }: { leaks: Leak[]; duration: number }) {
  if (!duration) return null;
  return (
    <span className="relative block h-1.5 w-full overflow-hidden rounded-full bg-border/70" aria-hidden>
      {leaks.map((k) => <span key={k.start} className="absolute inset-y-0 rounded-full bg-danger" style={{ left: `${(k.start / duration) * 100}%`, width: `${Math.max(4, ((k.end - k.start) / duration) * 100)}%` }} />)}
    </span>
  );
}
