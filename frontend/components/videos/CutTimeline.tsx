"use client";

import clsx from "clsx";
import { ArrowLeft, ArrowRight, Copy, Play, Scissors, Trash2, Undo2 } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useToast } from "@/components/toast";
import { Button } from "@/components/ui";
import { api } from "@/lib/api";
import { useResource } from "@/lib/hooks";
import type { Clip } from "@/lib/types";
import { stretches } from "./FixWords";
import { Wave } from "./Wave";

type Piece = { id: number; a: number; b: number };
const LEAST = 0.3;
const total = (list: Piece[]) => list.reduce((sum, p) => sum + p.b - p.a, 0);
const clock = (s: number) => `${Math.floor(s / 60)}:${(s % 60).toFixed(1).padStart(4, "0")}`;

/**
 * 0.9.0: the clip as pieces on a timeline: split at the line, take a piece out, move it, double it, and pull its edges.
 * Play goes through the pieces as they will be, before anything is made.
 */
export function CutTimeline({ clip, projectId, video, onDone }: { clip: Clip; projectId: string; video?: string; onDone: () => void }) {
  const toast = useToast();
  const { data } = useResource<{ video: { url: string } | null }>(clip.own_source ? `/projects/${projectId}/transcript?clip_id=${clip.id}` : null);
  const source = clip.own_source ? data?.video?.url : video;
  const most = clip.result?.kind === "whole" || clip.result?.kind === "mix" ? 1200 : 180;
  const next = useRef(1000);
  // By value: the page reads the clip again while other clips are made, and that must not throw unsaved cuts away.
  const saved = JSON.stringify(stretches(clip));
  const initial = useMemo(() => (JSON.parse(saved) as [number, number][]).map(([a, b], id) => ({ id, a, b })), [saved]);
  const [pieces, setPieces] = useState<Piece[]>(initial);
  const [history, setHistory] = useState<Piece[][]>([]);
  const [chosen, setChosen] = useState<number>(initial[0]?.id ?? 0);
  const [at, setAt] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [busy, setBusy] = useState(false);
  const player = useRef<HTMLVideoElement>(null);
  const lane = useRef<HTMLDivElement>(null);
  const seconds = total(pieces);
  const same = pieces.length === initial.length && pieces.every((p, i) => Math.abs(p.a - initial[i].a) < 0.02 && Math.abs(p.b - initial[i].b) < 0.02);
  useEffect(() => { setPieces(initial); setHistory([]); setAt(0); setChosen(initial[0]?.id ?? 0); }, [initial]);

  const change = useCallback((list: Piece[]) => { setHistory((h) => [...h.slice(-59), pieces]); setPieces(list); }, [pieces]);
  /** Which piece plays at a moment of the clip, and where in the source that is. */
  const place = useCallback((t: number) => {
    let left = t;
    for (let i = 0; i < pieces.length; i++) {
      const long = pieces[i].b - pieces[i].a;
      if (left < long || i === pieces.length - 1) return { i, source: pieces[i].a + Math.min(left, long), before: t - left };
      left -= long;
    }
    return { i: 0, source: pieces[0]?.a ?? 0, before: 0 };
  }, [pieces]);
  const go = useCallback((t: number) => {
    const to = Math.max(0, Math.min(seconds - 0.02, t));
    setAt(to);
    if (player.current) player.current.currentTime = place(to).source;
  }, [place, seconds]);

  // Play: from piece to piece, in their order.
  const live = useRef({ i: 0, before: 0 });
  useEffect(() => {
    const v = player.current;
    if (!v || !playing) return;
    let frame = 0;
    const step = () => {
      const { i, before } = live.current, p = pieces[i];
      if (!p) { v.pause(); setPlaying(false); return; }
      if (v.currentTime >= p.b - 0.02) {
        if (i + 1 >= pieces.length) { v.pause(); setPlaying(false); return; }
        live.current = { i: i + 1, before: before + p.b - p.a };
        v.currentTime = pieces[i + 1].a;
      } else if (!v.seeking) setAt(before + Math.max(0, v.currentTime - p.a));
      frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
    return () => cancelAnimationFrame(frame);
  }, [playing, pieces]);
  function play() {
    const v = player.current;
    if (!v) return;
    if (playing) { v.pause(); setPlaying(false); return; }
    const from = at >= seconds - 0.1 ? 0 : at, p = place(from);
    live.current = { i: p.i, before: p.before };
    v.currentTime = p.source;
    void v.play().then(() => setPlaying(true)).catch(() => undefined);
  }

  const index = pieces.findIndex((p) => p.id === chosen);
  function split() {
    const p = place(at), piece = pieces[p.i];
    if (p.source - piece.a < LEAST || piece.b - p.source < LEAST) { toast("info", "Move the line further into a piece to split it."); return; }
    const right = { id: next.current++, a: p.source, b: piece.b };
    change([...pieces.slice(0, p.i), { ...piece, b: p.source }, right, ...pieces.slice(p.i + 1)]);
    setChosen(right.id);
  }
  function remove() {
    if (index < 0 || pieces.length < 2) return;
    change(pieces.filter((p) => p.id !== chosen));
    setChosen(pieces[index === pieces.length - 1 ? index - 1 : index + 1].id);
  }
  function double() {
    if (index < 0) return;
    const copy = { ...pieces[index], id: next.current++ };
    change([...pieces.slice(0, index + 1), copy, ...pieces.slice(index + 1)]);
    setChosen(copy.id);
  }
  function moveBy(by: number) {
    const to = index + by;
    if (index < 0 || to < 0 || to >= pieces.length) return;
    const list = [...pieces];
    const [p] = list.splice(index, 1);
    list.splice(to, 0, p);
    change(list);
  }
  function back() {
    const last = history[history.length - 1];
    if (last) { setPieces(last); setHistory(history.slice(0, -1)); }
  }

  // Edges are pulled with the pointer; the scale stays while pulling.
  const pull = useRef<{ id: number; edge: "a" | "b"; x: number; from: number; per: number; before: Piece[] } | null>(null);
  function down(e: React.PointerEvent, p: Piece, edge: "a" | "b") {
    e.stopPropagation();
    (e.target as HTMLElement).setPointerCapture(e.pointerId);
    setChosen(p.id);
    pull.current = { id: p.id, edge, x: e.clientX, from: p[edge], per: seconds / Math.max(1, lane.current?.clientWidth ?? 1), before: pieces };
  }
  function drag(e: React.PointerEvent) {
    const d = pull.current;
    if (!d) return;
    const to = d.from + (e.clientX - d.x) * d.per;
    setPieces(pieces.map((p) => p.id !== d.id ? p : d.edge === "a" ? { ...p, a: Math.max(0, Math.min(p.b - LEAST, to)) } : { ...p, b: Math.max(p.a + LEAST, to) }));
    if (player.current) player.current.currentTime = Math.max(0, to);
  }
  function up() {
    const d = pull.current;
    pull.current = null;
    if (d) setHistory((h) => [...h.slice(-59), d.before]);
  }
  function nudge(edge: "a" | "b", by: number) {
    if (index < 0) return;
    change(pieces.map((p) => p.id !== chosen ? p : edge === "a" ? { ...p, a: Math.max(0, Math.min(p.b - LEAST, p.a + by)) } : { ...p, b: Math.max(p.a + LEAST, p.b + by) }));
  }

  function key(e: React.KeyboardEvent) {
    if ((e.target as HTMLElement).closest("input, button")) { if (e.key !== "z") return; }
    if (e.key === " ") { e.preventDefault(); play(); }
    else if (e.key.toLowerCase() === "s") split();
    else if (e.key === "Delete" || e.key === "Backspace") { e.preventDefault(); remove(); }
    else if (e.key.toLowerCase() === "z" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); back(); }
    else if (e.key === "ArrowLeft") go(at - 0.5);
    else if (e.key === "ArrowRight") go(at + 0.5);
  }

  async function save() {
    setBusy(true);
    try {
      await api(`/clips/${clip.id}`, { method: "PATCH", body: { pieces: pieces.map((p) => [Number(p.a.toFixed(3)), Number(p.b.toFixed(3))]) } });
      toast("success", "Making the clip like this. Undo brings the old one back.");
      onDone();
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not change the clip");
    } finally {
      setBusy(false);
    }
  }

  const query = clip.own_source && clip.source_id ? `&source_id=${clip.source_id}` : "";
  return (
    <div className="mt-3 rounded-xl border border-border p-4 outline-none" tabIndex={0} onKeyDown={key} aria-label="Timeline of the clip. S splits, Delete takes a piece out, Space plays.">
      <div className="grid gap-4 sm:grid-cols-[200px_1fr]">
        <div>
          {source ? <video ref={player} src={source} preload="metadata" playsInline onLoadedMetadata={(e) => { e.currentTarget.currentTime = stretches(clip)[0]?.[0] ?? 0; }} className="aspect-video w-full rounded-lg bg-black object-contain" />
            : <div className="grid aspect-video place-items-center rounded-lg bg-surface-2 p-3 text-center text-[12px] text-muted">The source video isn&apos;t stored any more.</div>}
          <Button size="sm" variant="secondary" className="mt-2 w-full" icon={<Play className="size-3.5" />} disabled={!source} onClick={play}>{playing ? "Stop" : "Play"}</Button>
        </div>
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-1.5">
            <Button size="sm" variant="secondary" icon={<Scissors className="size-3.5" />} onClick={split}>Split</Button>
            <Button size="sm" variant="ghost" icon={<Trash2 className="size-3.5" />} disabled={pieces.length < 2} onClick={remove}>Take out</Button>
            <Button size="sm" variant="ghost" icon={<Copy className="size-3.5" />} onClick={double}>Double</Button>
            <Button size="sm" variant="ghost" aria-label="Move the piece earlier" icon={<ArrowLeft className="size-3.5" />} disabled={index < 1} onClick={() => moveBy(-1)} />
            <Button size="sm" variant="ghost" aria-label="Move the piece later" icon={<ArrowRight className="size-3.5" />} disabled={index < 0 || index >= pieces.length - 1} onClick={() => moveBy(1)} />
            <Button size="sm" variant="ghost" icon={<Undo2 className="size-3.5" />} disabled={!history.length} onClick={back}>Undo</Button>
            <span className={clsx("ml-auto text-[13px] tabular-nums", seconds < 2 || seconds > most ? "text-danger" : "text-muted")}>{clock(at)} / {clock(seconds)}</span>
          </div>
          <div ref={lane} className="relative mt-3 flex h-24 touch-none select-none overflow-hidden rounded-lg border border-border bg-surface-2"
            onPointerDown={(e) => { const r = lane.current!.getBoundingClientRect(); go(((e.clientX - r.left) / r.width) * seconds); }}>
            {pieces.map((p, i) => {
              const share = (p.b - p.a) / seconds;
              return (
                <div key={p.id} onPointerDown={() => setChosen(p.id)} title={`Piece ${i + 1}: ${clock(p.a)}–${clock(p.b)} of the video`}
                  className={clsx("relative h-full shrink-0 overflow-hidden border-r-2 border-bg", p.id === chosen && "ring-2 ring-inset ring-primary")} style={{ width: `${share * 100}%` }}>
                  <Wave projectId={projectId} a={p.a} b={p.b} query={query} pull={!!pull.current} />
                  <span className="absolute left-1.5 top-1 rounded bg-black/60 px-1 text-[10px] font-semibold text-white">{i + 1}</span>
                  {(["a", "b"] as const).map((edge) => (
                    <div key={edge} role="separator" aria-label={edge === "a" ? "Start of the piece" : "End of the piece"} onPointerDown={(e) => down(e, p, edge)} onPointerMove={drag} onPointerUp={up}
                      className={clsx("absolute inset-y-0 z-10 w-2.5 cursor-ew-resize bg-primary/70 opacity-0 transition-opacity hover:opacity-100", edge === "a" ? "left-0" : "right-0", p.id === chosen && "opacity-100")} />
                  ))}
                </div>
              );
            })}
            <div className="pointer-events-none absolute inset-y-0 z-20 w-0.5 bg-danger" style={{ left: `${(at / Math.max(0.1, seconds)) * 100}%` }} />
          </div>
          {index >= 0 && (
            <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-[12px] text-muted">
              <span>Piece {index + 1}: {clock(pieces[index].a)}–{clock(pieces[index].b)}</span>
              <span className="flex items-center gap-1">Start <Nudge onClick={() => nudge("a", -0.1)}>−</Nudge><Nudge onClick={() => nudge("a", 0.1)}>+</Nudge></span>
              <span className="flex items-center gap-1">End <Nudge onClick={() => nudge("b", -0.1)}>−</Nudge><Nudge onClick={() => nudge("b", 0.1)}>+</Nudge></span>
            </div>
          )}
        </div>
      </div>
      <p className="mt-3 text-[12px] text-muted">Click the timeline to place the red line. Pull the ends of a piece to make it longer or shorter. Keys: S splits, Delete takes out, Space plays, ← → move.</p>
      <div className="mt-3"><Button size="sm" loading={busy} disabled={same || seconds < 2 || seconds > most} onClick={save}>Make the clip like this</Button></div>
    </div>
  );
}

function Nudge({ children, onClick }: { children: string; onClick: () => void }) {
  return <button type="button" onClick={onClick} aria-label={children === "+" ? "0.1 seconds later" : "0.1 seconds earlier"} className="grid size-6 place-items-center rounded border border-border hover:bg-surface-2">{children}</button>;
}
