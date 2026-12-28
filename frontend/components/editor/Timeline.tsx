"use client";

import clsx from "clsx";
import { Eye, EyeOff, Lock, LockOpen, Music, Plus, Trash2, Type, Volume2, VolumeX } from "lucide-react";
import { type PointerEvent as Down, memo, useEffect, useMemo, useRef, useState } from "react";
import { type About, type Doc, type Item, type Options, type Track, allItems, asset, change, clamp, clock, endOf, lengthOf, moveItems, newId, played, roll, settle, slide, slip, sourceTime, together, trackOf, trim } from "./model";
import { Thumb } from "./fields";
import { type Editing, gesture, peaks } from "./state";

const HEAD = 116;
const TINT: Record<string, string> = { video: "#3b3f8f", image: "#2f6f7e", text: "#8a4a1f", shape: "#7a2f6b", draw: "#7a2f6b", adjust: "#5b3f9e", audio: "#1f6b4a" };
const tall = (t: Track) => (t.type === "audio" ? 44 : t.items.some((i) => i.type === "video" || i.type === "image") ? 54 : 34);

export function Timeline({ editing, doc, options, facts, time, seek, playing, selected, select, zoom, setZoom, snap, onTransition, onFiles }: {
  editing: Editing; doc: Doc; options: Options | null; facts: Map<string, About>; time: number; seek: (t: number) => void; playing: boolean; selected: string[]; select: (ids: string[]) => void; zoom: number; setZoom: (z: number) => void; snap: boolean;
  onTransition: (id: string) => void; onFiles: (e: React.DragEvent, t: number) => void;
}) {
  const scroll = useRef<HTMLDivElement>(null);
  const lanes = useRef<HTMLDivElement>(null);
  const [view, setView] = useState({ left: 0, width: 800 });
  const [mark, setMark] = useState<number | null>(null);
  const [rect, setRect] = useState<number[] | null>(null);
  const length = lengthOf(doc);
  const width = Math.max(view.width - HEAD, (length + 6) * zoom);

  useEffect(() => {
    const el = scroll.current;
    if (!el) return;
    const see = () => setView({ left: el.scrollLeft, width: el.clientWidth });
    see();
    const size = new ResizeObserver(see);
    size.observe(el);
    el.addEventListener("scroll", see, { passive: true });
    const wheel = (e: WheelEvent) => {
      if (!(e.ctrlKey || e.metaKey)) return;
      e.preventDefault();
      const x = e.clientX - el.getBoundingClientRect().left - HEAD, t = (el.scrollLeft + x) / zoom, z = clamp(zoom * (e.deltaY < 0 ? 1.2 : 1 / 1.2), 1, 600);
      setZoom(z);
      requestAnimationFrame(() => { el.scrollLeft = t * z - x; });
    };
    el.addEventListener("wheel", wheel, { passive: false });
    return () => { size.disconnect(); el.removeEventListener("scroll", see); el.removeEventListener("wheel", wheel); };
  }, [zoom, setZoom]);

  useEffect(() => {  // the picture runs along while it plays
    const el = scroll.current;
    if (!el || !playing) return;
    const x = time * zoom - el.scrollLeft;
    if (x > el.clientWidth - HEAD - 60 || x < 0) el.scrollLeft = Math.max(0, time * zoom - 80);
  }, [time, playing, zoom]);

  const points = useMemo(() => [0, ...doc.markers.map((m) => m.t), ...allItems(doc).flatMap((i) => [i.start, endOf(i)])], [doc]);
  const catchOn = (t: number, but: number[] = []): number | null => {
    if (!snap) return null;
    let best: number | null = null;
    for (const p of [...points, time]) if (!but.some((b) => Math.abs(b - p) < 1e-4) && Math.abs(p - t) * zoom < 8 && (best === null || Math.abs(p - t) < Math.abs(best - t))) best = p;
    return best;
  };
  const timeAt = (x: number) => { const el = scroll.current!; return Math.max(0, (x - el.getBoundingClientRect().left - HEAD + el.scrollLeft) / zoom); };

  const follow = (e: Down, move: (ev: PointerEvent) => void, up?: (moved: boolean) => void) => {
    let moved = false;
    const x0 = e.clientX, y0 = e.clientY;
    const go = (ev: PointerEvent) => {
      if (!moved && Math.hypot(ev.clientX - x0, ev.clientY - y0) < 4) return;
      moved = true;
      const el = scroll.current!, b = el.getBoundingClientRect();
      if (ev.clientX > b.right - 24) el.scrollLeft += 14; else if (ev.clientX < b.left + HEAD + 10) el.scrollLeft -= 14;
      move(ev);
    };
    const end = () => { window.removeEventListener("pointermove", go); window.removeEventListener("pointerup", end); window.removeEventListener("pointercancel", end); setMark(null); up?.(moved); };
    window.addEventListener("pointermove", go); window.addEventListener("pointerup", end); window.addEventListener("pointercancel", end);
  };

  const scrub = (e: Down) => {
    if (e.button !== 0) return;
    const to = (x: number) => { const t = timeAt(x), s = catchOn(t); seek(s ?? t); };
    to(e.clientX);
    follow(e, (ev) => to(ev.clientX));
  };

  const grab = (e: Down, it: Item) => {
    if (e.button !== 0) return;
    e.stopPropagation();
    if (!e.altKey && (e.shiftKey || e.ctrlKey || e.metaKey)) { select(selected.includes(it.id) ? selected.filter((i) => i !== it.id) : [...selected, it.id]); return; }
    const ids = together(doc, selected.includes(it.id) ? selected : [it.id]);
    if (!selected.includes(it.id)) select(ids);
    const home = trackOf(doc, it.id);
    if (it.locked || home?.locked) return;
    const base = editing.now.current!, t0 = timeAt(e.clientX), one = gesture(), room = (a?: string) => facts.get(a ?? "")?.duration ?? 1e9;
    if (e.altKey) {  // slip: another part of the file in the same place; with Ctrl slide: between its neighbours
      const between = e.ctrlKey || e.metaKey;
      select([it.id]);
      follow(e, (ev) => { const dt = timeAt(ev.clientX) - t0; editing.edit(() => (between ? slide(base, it, dt, room) : change(base, it.id, (i) => slip(i, dt, room(i.asset)))), one); if (!between) seek(clamp(time, it.start, endOf(it) - 0.04)); });
      return;
    }
    const mine = allItems(base).filter((i) => ids.includes(i.id)), own = mine.flatMap((i) => [i.start, endOf(i)]);
    let last: { dt: number; track?: string } = { dt: 0 };
    follow(e, (ev) => {
      let dt = timeAt(ev.clientX) - t0;
      let hold: number | null = null;
      for (const p of own) { const s = catchOn(p + dt, own); if (s !== null && (hold === null || Math.abs(s - p - dt) < Math.abs(hold))) { hold = s - p - dt; setMark(s); } }
      if (hold !== null) dt += hold; else setMark(null);
      const over = (document.elementFromPoint(ev.clientX, ev.clientY)?.closest("[data-track]") as HTMLElement | null)?.dataset.track;
      last = { dt, track: ids.length === 1 ? over : undefined };
      // while it is held it may lie over others; it finds its place when it is let go
      const first = Math.min(...mine.map((i) => i.start)), d = Math.max(-first, dt), target = over && ids.length === 1 ? base.tracks.find((t) => t.id === over) : undefined;
      const good = target && !target.locked && target.type === (it.type === "audio" ? "audio" : "visual") && target.id !== home?.id;
      editing.edit(() => ({ ...base, tracks: base.tracks.map((t) => ({ ...t, items: [...t.items.filter((i) => !(good && i.id === it.id)).map((i) => (ids.includes(i.id) ? { ...i, start: i.start + d } : i)), ...(good && t.id === target.id ? [{ ...it, start: it.start + d }] : [])] })) }), one);
    }, (moved) => {
      if (!moved) { select([it.id]); return; }
      editing.edit(() => moveItems(base, ids, last.dt, last.track ? { id: it.id, track: last.track } : undefined), one);
    });
  };

  const pull = (e: Down, it: Item, side: "start" | "end", both = false) => {
    e.stopPropagation();
    if (it.locked || trackOf(doc, it.id)?.locked) return;
    select([it.id]);
    const base = editing.now.current!, room = facts.get(it.asset ?? "")?.duration ?? 1e9, own = [it.start, endOf(it)], one = gesture();
    const home = trackOf(base, it.id)!, others = home.items.filter((i) => i.id !== it.id);
    const wall = side === "end" ? Math.min(Infinity, ...others.filter((i) => i.start >= endOf(it) - 0.01).map((i) => i.start)) : Math.max(0, ...others.filter((i) => endOf(i) <= it.start + 0.01).map(endOf));
    if (e.altKey || both) {  // roll: the cut between two moves, nothing else does
      const next = others.find((i) => Math.abs(side === "end" ? i.start - endOf(it) : endOf(i) - it.start) < 0.05);
      if (next) { follow(e, (ev) => { const t = catchOn(timeAt(ev.clientX), own) ?? timeAt(ev.clientX), out = side === "end" ? roll(base, it, next, t, (a) => facts.get(a ?? "")?.duration ?? 1e9) : roll(base, next, it, t, (a) => facts.get(a ?? "")?.duration ?? 1e9); editing.edit(() => out, one); seek(Math.max(0, t)); }); return; }
    }
    follow(e, (ev) => {
      let t = timeAt(ev.clientX);
      const s = catchOn(t, own);
      setMark(s);
      if (s !== null) t = s;
      const ripple = ev.shiftKey;  // Shift: what comes after moves along
      if (!ripple) t = side === "end" ? Math.min(t, wall) : Math.max(t, wall);
      const next = trim(it, side, t, room);
      seek(clamp(side === "end" ? endOf(next) - 0.02 : next.start, 0, 1e9));
      editing.edit(() => {
        const out = change(base, it.id, () => (ripple && side === "start" ? { ...next, start: it.start } : next));
        const by = next.duration - it.duration;
        return ripple ? { ...out, tracks: out.tracks.map((tr) => (tr.id === home.id ? { ...tr, items: tr.items.map((i) => (i.id !== it.id && i.start >= endOf(it) - 0.01 ? { ...i, start: Math.max(0, i.start + by) } : i)) } : tr)) } : out;
      }, one);
    }, (moved) => moved && editing.edit((d) => settle(d, []), one));
  };

  const lasso = (e: Down) => {
    if (e.button !== 0) return;
    const box = lanes.current!.getBoundingClientRect(), x0 = e.clientX - box.left, y0 = e.clientY - box.top;
    follow(e, (ev) => {
      const x = ev.clientX - box.left, y = ev.clientY - box.top, r = [Math.min(x, x0), Math.min(y, y0), Math.abs(x - x0), Math.abs(y - y0)];
      setRect(r);
      const got: string[] = [];
      let top = 0;
      for (const t of shown) { const h = tall(t) + 4; if (top < r[1] + r[3] && top + h > r[1]) for (const i of t.items) if (i.start * zoom < r[0] + r[2] - HEAD && endOf(i) * zoom > r[0] - HEAD) got.push(i.id); top += h; }
      select(got);
    }, (moved) => { setRect(null); if (!moved) { select([]); seek(timeAt(e.clientX)); } });
  };

  const setTrack = (id: string, more: Partial<Track>) => editing.edit((d) => ({ ...d, tracks: d.tracks.map((t) => (t.id === id ? { ...t, ...more } : t)) }));
  const shown = [...doc.tracks.filter((t) => t.type === "visual")].reverse().concat(doc.tracks.filter((t) => t.type === "audio"));
  const step = [0.1, 0.2, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600].find((s) => s * zoom > 64) ?? 1200;
  const from = Math.max(0, Math.floor(view.left / zoom / step) * step), marks: number[] = [];
  for (let t = from; t < (view.left + view.width) / zoom + step && marks.length < 200; t += step) marks.push(Math.round(t * 1000) / 1000);
  const seen: [number, number] = [view.left / zoom - 2, (view.left + view.width) / zoom + 2];

  return (
    <div ref={scroll} data-testid="timeline" className="relative h-full overflow-auto bg-[#0d0e1b]" onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); e.stopPropagation(); const t = timeAt(e.clientX); onFiles(e, catchOn(t) ?? t); }}>
      <div style={{ width: width + HEAD, minHeight: "100%" }} className="relative">
        <div className="sticky top-0 z-20 flex h-6 border-b border-white/10 bg-[#12132b]">
          <div className="sticky left-0 z-30 flex shrink-0 items-center bg-[#12132b] px-2 text-[11px] text-white/50" style={{ width: HEAD }}>{clock(length)}</div>
          <div className="relative flex-1 cursor-col-resize" onPointerDown={scrub} role="slider" aria-label="Time" aria-valuenow={Math.round(time * 10) / 10} aria-valuemin={0} aria-valuemax={Math.round(length * 10) / 10} tabIndex={0}
            onKeyDown={(e) => { const d = e.key === "ArrowLeft" ? -1 : e.key === "ArrowRight" ? 1 : 0; if (d) { e.preventDefault(); e.stopPropagation(); seek(time + (d * (e.shiftKey ? 1 : 1 / doc.fps))); } }}>
            {marks.map((t) => <span key={t} className="absolute top-0 h-full border-l border-white/20 pl-1 text-[11px] leading-5 text-white/60" style={{ left: t * zoom }}>{clock(t, step < 1)}</span>)}
            {doc.markers.map((m, n) => <button key={n} type="button" title={`${m.label || "Marker"} (double click takes it away)`} aria-label={m.label || "Marker"} className="absolute top-0 size-3 -translate-x-1/2 rotate-45 rounded-sm" style={{ left: m.t * zoom, background: m.colour }}
              onPointerDown={(e) => { e.stopPropagation(); seek(m.t); }} onDoubleClick={() => editing.edit((d) => ({ ...d, markers: d.markers.filter((_, k) => k !== n) }))} />)}
          </div>
        </div>
        <div ref={lanes} onPointerDown={lasso} className="relative min-h-28 pb-10">
          {shown.map((t) => (
            <div key={t.id} data-track={t.id} className="relative mb-1 flex" style={{ height: tall(t) }}>
              <div className="sticky left-0 z-20 flex shrink-0 items-center gap-0.5 border-r border-white/10 bg-[#12132b] px-1.5 text-white/60" style={{ width: HEAD }} onPointerDown={(e) => e.stopPropagation()}>
                {t.type === "audio" ? <Music className="size-3 shrink-0" aria-hidden /> : t.items[0]?.type === "text" ? <Type className="size-3 shrink-0" aria-hidden /> : null}
                <input aria-label="Name of the track" defaultValue={t.name || (t.type === "audio" ? "Sound" : "Layer")} key={t.name} onBlur={(e) => e.target.value !== t.name && setTrack(t.id, { name: e.target.value })} className="w-0 min-w-0 flex-1 bg-transparent text-[12px] text-white/75 outline-none focus:text-white" />
                {t.type === "visual" && <Small on={!t.hidden} label={t.hidden ? "Show the track" : "Hide the track"} click={() => setTrack(t.id, { hidden: !t.hidden })}>{t.hidden ? <EyeOff className="size-3" /> : <Eye className="size-3" />}</Small>}
                <Small on={!t.muted} label={t.muted ? "Sound on" : "Sound off"} click={() => setTrack(t.id, { muted: !t.muted })}>{t.muted ? <VolumeX className="size-3" /> : <Volume2 className="size-3" />}</Small>
                {t.items.length ? <Small on={!t.locked} label={t.locked ? "Unlock" : "Lock"} click={() => setTrack(t.id, { locked: !t.locked })}>{t.locked ? <Lock className="size-3" /> : <LockOpen className="size-3" />}</Small>
                  : <Small on label="Take the empty track away" click={() => editing.edit((d) => ({ ...d, tracks: d.tracks.filter((x) => x.id !== t.id) }))}><Trash2 className="size-3" /></Small>}
              </div>
              <div className={clsx("relative flex-1 rounded-r bg-white/[0.025]", (t.hidden || t.locked) && "opacity-45")}>
                {t.items.map((i, n) => endOf(i) < seen[0] || i.start > seen[1] ? null : (
                  <Clip key={i.id} it={i} zoom={zoom} height={tall(t)} on={selected.includes(i.id)} long={facts.get(i.asset ?? "")?.duration ?? 0} sound={facts.get(i.asset ?? "")?.has_audio ?? false} seen={seen} muted={!!t.muted} options={options}
                    grab={grab} pull={pull} joined={n > 0 && t.type === "visual" && Math.abs(endOf(t.items[n - 1]) - i.start) < 0.08} onTransition={onTransition} />
                ))}
              </div>
            </div>
          ))}
          <div className="sticky left-0 flex gap-2 px-2 pt-1" style={{ width: 260 }} onPointerDown={(e) => e.stopPropagation()}>
            {(["visual", "audio"] as const).map((k) => <button key={k} type="button" onClick={() => editing.edit((d) => { const made: Track = { id: newId(), type: k, name: "", items: [] }; const at = k === "audio" ? d.tracks.length : d.tracks.findLastIndex((t) => t.type === "visual") + 1; return { ...d, tracks: [...d.tracks.slice(0, at), made, ...d.tracks.slice(at)] }; })}
              className="flex items-center gap-1 rounded px-1.5 py-0.5 text-[11px] text-white/50 hover:bg-white/10 hover:text-white"><Plus className="size-3" />{k === "audio" ? "Sound track" : "Picture track"}</button>)}
          </div>
          {rect && <div className="pointer-events-none absolute z-20 border border-[#b4a9ff] bg-[#b4a9ff]/15" style={{ left: rect[0], top: rect[1], width: rect[2], height: rect[3] }} />}
        </div>
        {mark !== null && <div className="pointer-events-none absolute inset-y-0 z-20 w-px bg-[#ff4fd8]" style={{ left: HEAD + mark * zoom }} />}
        <div className="pointer-events-none absolute inset-y-0 z-20 w-px bg-white" style={{ left: HEAD + time * zoom }}><span className="sticky top-0 block size-0 -translate-x-[5px] border-x-[5px] border-t-[8px] border-x-transparent border-t-white" /></div>
      </div>
    </div>
  );
}

function Small({ on, label, click, children }: { on: boolean; label: string; click: () => void; children: React.ReactNode }) {
  return <button type="button" title={label} aria-label={label} onClick={click} className={clsx("rounded p-1 hover:bg-white/10 hover:text-white", !on && "text-[#ff9d5c]")}>{children}</button>;
}

const nameOf = (i: Item, o: Options | null) => i.type === "text" ? (i.text || "Text").replace(/\*/g, "").replace(/\n/g, " ") : i.name || (i.type === "shape" ? o?.shapes.find((s) => s.key === i.shape)?.label : i.type === "adjust" ? "Colours for all below" : i.type === "draw" ? "Drawing" : i.type === "audio" ? "Sound" : "Picture") || "";

const Clip = memo(function Clip({ it, zoom, height, on, long, sound, seen, muted, options, grab, pull, joined, onTransition }: {
  it: Item; zoom: number; height: number; on: boolean; long: number; sound: boolean; seen: [number, number]; muted: boolean; options: Options | null; grab: (e: Down, i: Item) => void; pull: (e: Down, i: Item, s: "start" | "end", both?: boolean) => void; joined: boolean; onTransition: (id: string) => void;
}) {
  const width = Math.max(4, it.duration * zoom);
  const grabbed = useRef(0);
  const keys = [...new Set(Object.values(it.keyframes ?? {}).flatMap((f) => f.map((k) => k.t)))];
  const pictures = it.type === "video" && height > 40;
  return (
    <>
      <div role="button" tabIndex={-1} data-item={it.id} aria-label={nameOf(it, options)} aria-pressed={on} onPointerDown={(e) => grab(e, it)}
        className={clsx("group absolute top-0 cursor-grab overflow-hidden rounded-md border text-white active:cursor-grabbing", on ? "z-10 border-white ring-1 ring-white" : "border-white/20", (it.hidden || (it.type === "audio" && (it.muted || muted))) && "opacity-40")}
        style={{ left: it.start * zoom, width, height, background: TINT[it.type] }}>
        {pictures && long > 0 && <Strip it={it} zoom={zoom} height={height} seen={seen} long={long} />}
        {it.type === "image" && it.asset && <div className="absolute inset-0 opacity-70" style={{ backgroundImage: `url("${asset(it.asset, "play")}")`, backgroundSize: "auto 100%", backgroundRepeat: "repeat-x" }} />}
        {(it.type === "audio" || sound) && !it.freeze && long > 0 && width > 12 && <Wave it={it} zoom={zoom} height={it.type === "audio" ? height - 14 : 18} seen={seen} quiet={!!it.muted || muted} />}
        <span className="pointer-events-none absolute left-1.5 top-0.5 flex max-w-[calc(100%-12px)] items-center gap-1 truncate text-[12px] font-medium leading-4 [text-shadow:0_1px_2px_#000]">
          {it.locked && <Lock className="size-2.5 shrink-0" />}{(it.speed ?? 1) !== 1 || it.speed_curve ? <b>{it.speed_curve ? "curve" : `${Math.round((it.speed ?? 1) * 100) / 100}×`}</b> : null}{it.reverse && <b>◀</b>}{nameOf(it, options)}
        </span>
        {(it.fade_in ?? 0) > 0 && <span className="pointer-events-none absolute inset-y-0 left-0" style={{ width: it.fade_in! * zoom, background: "linear-gradient(to bottom right, rgba(0,0,0,.6) 50%, transparent 50%)" }} />}
        {(it.fade_out ?? 0) > 0 && <span className="pointer-events-none absolute inset-y-0 right-0" style={{ width: it.fade_out! * zoom, background: "linear-gradient(to bottom left, rgba(0,0,0,.6) 50%, transparent 50%)" }} />}
        {keys.map((t) => <span key={t} className="pointer-events-none absolute bottom-0.5 size-1.5 -translate-x-1/2 rotate-45 bg-[#ffd400]" style={{ left: t * zoom }} />)}
        {width > 16 && (["start", "end"] as const).map((s) => <span key={s} data-side={s} onPointerDown={(e) => pull(e, it, s)} className={clsx("absolute inset-y-0 w-2 cursor-ew-resize", s === "start" ? "left-0" : "right-0", on ? "bg-white/80" : "group-hover:bg-white/40")} />)}
      </div>
      {joined && (it.transition || it.type === "video" || it.type === "image") && <button type="button" onPointerDown={(e) => { grabbed.current = e.clientX; pull(e, it, "start", true); }} onClick={(e) => { if (Math.abs(e.clientX - grabbed.current) < 4 || !e.detail) onTransition(it.id); }} title={`${it.transition ? options?.transitions.find((t) => t.key === it.transition!.type)?.label : "Click: add a transition"}. Pull: move the cut`} aria-label="Transition"
        className={clsx("absolute z-10 flex size-5 -translate-x-1/2 items-center justify-center rounded border text-[9px]", it.transition ? "border-white bg-brand text-white" : "border-white/40 bg-[#12132b] text-white/70 opacity-60 hover:opacity-100")} style={{ left: it.start * zoom, top: height / 2 - 10 }}>{it.transition ? "⧓" : "+"}</button>}
    </>
  );
});

/** Small pictures along a video, only where they can be seen. */
function Strip({ it, zoom, height, seen, long }: { it: Item; zoom: number; height: number; seen: [number, number]; long: number }) {
  const each = Math.max(2, Math.round((96 * 6) / zoom));  // seconds of the timeline in one picture of six
  const tiles = [];
  for (let a = Math.max(0, Math.floor((seen[0] - it.start) / each) * each); a < it.duration && a < seen[1] - it.start; a += each) {
    const d = Math.min(each, it.duration - a), s0 = it.freeze ? it.in ?? 0 : sourceTime(it, it.reverse ? a + d : a), s1 = it.freeze ? s0 + 0.1 : s0 + Math.abs(played(it, a + d) - played(it, a));
    if (s0 >= long) continue;
    tiles.push(<Thumb key={a} className="pointer-events-none absolute top-0" style={{ left: a * zoom, width: d * zoom + 1, transform: it.reverse ? "scaleX(-1)" : undefined, height }}
      src={`${asset(it.asset!, "strip")}?start=${s0.toFixed(1)}&end=${Math.min(long, Math.max(s0 + 0.2, s1)).toFixed(1)}&count=${clamp(Math.round((d * zoom) / 90), 1, 8)}`} />);
  }
  return <>{tiles}</>;
}

function Wave({ it, zoom, height, seen, quiet }: { it: Item; zoom: number; height: number; seen: [number, number]; quiet: boolean }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const a = clamp(seen[0] - it.start, 0, it.duration), b = clamp(seen[1] - it.start, 0, it.duration), width = Math.max(1, Math.min(4000, Math.round((b - a) * zoom)));
  useEffect(() => {
    let on = true;
    void peaks(it.asset!).then((p) => {
      const c = canvas.current, g = c?.getContext("2d");
      if (!on || !c || !g) return;
      c.width = width; c.height = height;
      g.fillStyle = quiet ? "rgba(255,255,255,.25)" : it.type === "audio" ? "#8ff0c0" : "rgba(255,255,255,.75)";
      const frames = it.keyframes?.volume, gain = Math.min(1.6, it.volume ?? 1);
      for (let x = 0; x < width; x += 2) {
        const t = a + (x / width) * (b - a), n = Math.floor(sourceTime(it, t) * p.rate), m = Math.floor(sourceTime(it, t + (2 / width) * (b - a)) * p.rate);
        let top = 0;
        for (let k = Math.min(n, m); k <= Math.max(n, m) && k < p.peaks.length; k++) top = Math.max(top, p.peaks[k]);
        let v = gain;
        if (frames?.length) { const i = frames.findIndex((f) => f.t > t); v = i <= 0 ? frames[i < 0 ? frames.length - 1 : 0].v : frames[i - 1].v + ((frames[i].v - frames[i - 1].v) * (t - frames[i - 1].t)) / (frames[i].t - frames[i - 1].t); }
        const h = Math.min(height, Math.max(1, (top / 100) * height * v));
        g.fillRect(x, height - h, 1.4, h);
      }
    }, () => undefined);
    return () => { on = false; };
  }, [it, a, b, width, height, quiet]);
  return <canvas ref={canvas} aria-hidden className="pointer-events-none absolute bottom-0" style={{ left: a * zoom, width: (b - a) * zoom, height }} />;
}

