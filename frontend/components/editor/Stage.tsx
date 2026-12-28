"use client";

import clsx from "clsx";
import { Loader2, RotateCw } from "lucide-react";
import { type PointerEvent as Down, type RefObject, useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { type Doc, type Item, type Options, bent, change, changeAll, clamp, endOf, find, round_, setValue, valueAt } from "./model";
import { type Editing, type Sprite, gesture, sprite, useShot } from "./state";

/** What the pointer does on the picture. */
export type Tool =
  | { kind: "select" }
  | { kind: "draw"; colour: string; size: number; soft: number; opacity: number; erase: boolean }
  | { kind: "retouch"; mark: string; size: number; soft: number; amount: number; from?: [number, number] }
  | { kind: "mask"; size: number; soft: number; erase: boolean }
  | { kind: "corners" }
  | { kind: "follow"; item: string }
  | { kind: "point"; item: string; done: (x: number, y: number) => void }
  | { kind: "choose"; item: string; how: "object" | "colour" | "lasso" | "box" | "paint"; mode: "new" | "add" | "less"; size: number }
  | { kind: "pick"; done: (hex: string) => void }
  /** Clicking a shape together, point by point; pulling the points of a finished one. */
  | { kind: "pen"; points: number[][]; round: boolean }
  | { kind: "bend"; item: string };

type Box = [number, number, number, number, number];
const turn = (x: number, y: number, deg: number) => { const a = (deg * Math.PI) / 180; return [x * Math.cos(a) - y * Math.sin(a), x * Math.sin(a) + y * Math.cos(a)]; };
/** A point of the picture (shares) as a point of the item (shares of its box). */
const inside = (b: Box, px: number, py: number, W: number, H: number, it?: Item): [number, number] => {
  const [x, y] = turn((px - b[0]) * W, (py - b[1]) * H, -b[4]);
  return [(it?.flip_h ? -1 : 1) * (x / (b[2] * W)) + 0.5, (it?.flip_v ? -1 : 1) * (y / (b[3] * H)) + 0.5];
};
/** And back: a point of the item's box as a point of the picture. */
const outside = (b: Box, u: number, v: number, W: number, H: number, it?: Item): [number, number] => {
  const [x, y] = turn((u - 0.5) * (it?.flip_h ? -1 : 1) * b[2] * W, (v - 0.5) * (it?.flip_v ? -1 : 1) * b[3] * H, b[4]);
  return [b[0] + x / W, b[1] + y / H];
};
export type Mark = { x?: number; y?: number; line?: number[][]; size?: number };

export function Stage({ editing, doc, options, time, playing, live: moving, canvas, selected, select, tool, setTool, onFollow, onEditText, guides, area: chosen, onChoose, onPen }: {
  editing: Editing; doc: Doc; options: Options | null; time: number; playing: boolean; live: boolean; canvas: RefObject<HTMLCanvasElement | null>; selected: string[]; select: (ids: string[]) => void; tool: Tool; setTool: (t: Tool) => void;
  onFollow: (box: number[], item: string) => void; onEditText: () => void; guides: boolean; area?: { item: string; rings: number[][][] } | null; onChoose?: (m: Mark) => void; onPen?: (points: number[][], closed: boolean) => void;
}) {
  const room = useRef<HTMLDivElement>(null);
  const area = useRef<HTMLDivElement>(null);
  const [space, setSpace] = useState({ w: 0, h: 0 });
  const [zoom, setZoom] = useState(1);
  useLayoutEffect(() => {
    const el = room.current;
    if (!el) return;
    const see = new ResizeObserver(() => setSpace({ w: el.clientWidth, h: el.clientHeight }));
    see.observe(el);
    return () => see.disconnect();
  }, []);
  const fit = Math.min((space.w - 32) / doc.w, (space.h - 32) / doc.h) || 0;
  const W = Math.max(0, doc.w * fit * zoom), H = Math.max(0, doc.h * fit * zoom);
  useEffect(() => {
    const el = room.current;
    if (!el) return;
    const wheel = (e: WheelEvent) => { if (e.ctrlKey || e.metaKey) { e.preventDefault(); setZoom((z) => clamp(z * (e.deltaY < 0 ? 1.12 : 1 / 1.12), 0.2, 8)); } };
    el.addEventListener("wheel", wheel, { passive: false });
    return () => el.removeEventListener("wheel", wheel);
  }, []);

  // While something is dragged: the picture without it stays as it is, and the thing itself moves on top of it.
  const [drag, setDrag] = useState<{ ids: string[]; base: Doc; boxes: Record<string, Box>; sprites: Record<string, Sprite> } | null>(null);
  const [lines, setLines] = useState<{ x?: number; y?: number }>({});
  const [live, setLive] = useState<{ points: number[][]; rect?: number[] } | null>(null);
  const lifted = drag && drag.ids.length === 1 && drag.sprites[drag.ids[0]]?.image ? drag.ids : [];
  const ratio = typeof window === "undefined" ? 1 : Math.min(2, window.devicePixelRatio || 1);
  const { shot, problem, busy } = useShot(editing.id, drag && lifted.length ? drag.base : doc, time, Math.min(doc.kind === "picture" ? 1920 : 1080, W * ratio), lifted, !playing);

  const local = useCallback((it: Item) => clamp(time - it.start, 0, it.duration), [time]);
  /** Where an item is now: as the server measured it, moved on by what has changed since. */
  const boxOf = useCallback((it: Item): Box | null => {
    const b = drag?.boxes[it.id] ?? shot?.boxes[it.id];
    const was = drag ? find(drag.base, it.id) : shot ? find(shot.doc, it.id) : it;
    if (!b) return null;
    if (!was || was === it || was.type !== it.type) return b as Box;
    const t = doc.kind === "picture" ? 0 : local(it), v = (i: Item, p: string) => valueAt(options, i, p, t);
    const k = v(it, "scale") / Math.max(1e-6, v(was, "scale"));
    const wide = it.type === "text" ? 1 : (v(it, "stretch_x") / v(was, "stretch_x")) * (it.type === "shape" ? it.w! / was.w! : 1), high = (v(it, "stretch_y") / v(was, "stretch_y")) * (it.type === "shape" ? it.h! / was.h! : 1);
    const lx = it.type === "text" ? it.size! / was.size! : 1;
    return [b[0] + v(it, "x") - v(was, "x"), b[1] + v(it, "y") - v(was, "y"), b[2] * k * wide * lx, b[3] * k * high * lx, b[4] + v(it, "rotate") - v(was, "rotate")];
  }, [drag, shot, doc.kind, local, options]);

  const at = (e: { clientX: number; clientY: number }): [number, number] => { const r = area.current!.getBoundingClientRect(); return [(e.clientX - r.left) / r.width, (e.clientY - r.top) / r.height]; };
  const visible = doc.tracks.filter((t) => t.type === "visual" && !t.hidden).flatMap((t) => t.items.map((i) => ({ i, locked: t.locked || i.locked })))
    .filter(({ i }) => !i.hidden && i.type !== "adjust" && (doc.kind === "picture" || (time >= i.start - 1e-6 && time < endOf(i))));

  /** Everything that lies at this place, the top one first (right-click). */
  const [pile, setPile] = useState<{ x: number; y: number; all: Item[] } | null>(null);
  const under = (x: number, y: number) => [...visible].reverse().filter(({ i }) => { const b = boxOf(i); if (!b) return false; const [u, v] = inside(b, x, y, W, H); return u >= 0 && u <= 1 && v >= 0 && v <= 1; }).map(({ i }) => i);
  const hit = (x: number, y: number): Item | null => {
    for (const { i, locked } of [...visible].reverse()) {
      const b = boxOf(i);
      if (!b || locked) continue;
      const [u, v] = inside(b, x, y, W, H);
      const pad = 6 / Math.max(20, Math.min(b[2] * W, b[3] * H));
      if (u > -pad && u < 1 + pad && v > -pad && v < 1 + pad) return i;
    }
    return null;
  };

  const track = (e: Down, move: (x: number, y: number, ev: PointerEvent) => void, up?: (moved: boolean) => void) => {
    let moved = false;
    const sx = e.clientX, sy = e.clientY;
    const onMove = (ev: PointerEvent) => { if (!moved && Math.hypot(ev.clientX - sx, ev.clientY - sy) < 3) return; moved = true; const [x, y] = at(ev); move(x, y, ev); };
    const end = () => { window.removeEventListener("pointermove", onMove); window.removeEventListener("pointerup", end); window.removeEventListener("pointercancel", end); up?.(moved); };
    window.addEventListener("pointermove", onMove); window.addEventListener("pointerup", end); window.addEventListener("pointercancel", end);
  };

  const lift = (ids: string[]) => {
    const base = editing.now.current!;
    const boxes: Record<string, Box> = {};
    for (const id of ids) { const it = find(base, id), b = it && boxOf(it); if (b) boxes[id] = b; }
    setDrag({ ids, base, boxes, sprites: {} });
    const one = ids.length === 1 ? find(base, ids[0]) : null;
    if (one && ["text", "image", "shape", "draw"].includes(one.type) && (one.blend ?? "normal") === "normal")
      void sprite(editing.id, base, one.id, Math.min(1200, W * ratio)).then((s) => setDrag((d) => (d && d.base === base ? { ...d, sprites: { [one.id]: s } } : d)), () => undefined);
    return { base, boxes };
  };
  const landed = () => { setDrag(null); setLines({}); };

  const startMove = (e: Down, ids: string[], onClick?: () => void) => {
    const [x0, y0] = at(e);
    let from: ReturnType<typeof lift> | null = null;
    const one = gesture();
    track(e, (x, y, ev) => {
      from ??= lift(ids);
      let dx = x - x0, dy = y - y0;
      if (ev.shiftKey) { if (Math.abs(dx * W) > Math.abs(dy * H)) dy = 0; else dx = 0; }
      const b = from.boxes[ids[0]];
      const near: { x?: number; y?: number } = {};
      if (b && !ev.altKey) {  // it catches on the middle, the edges and the thirds
        const [bw, bh] = [Math.abs(b[2]) / 2, Math.abs(b[3]) / 2], straight = Math.abs(b[4] % 180) < 0.5;
        const catchOn = (c: number, half: number, size: number, lines_: number[]) => { let best: [number, number] | null = null; for (const l of lines_) for (const o of straight ? [0, -half, half] : [0]) { const d = l - (c + o); if (Math.abs(d) * size < 7 && (!best || Math.abs(d) < Math.abs(best[0]))) best = [d, l]; } return best; };
        const others = visible.filter(({ i }) => !ids.includes(i.id)).map(({ i }) => boxOf(i)).filter(Boolean) as Box[];
        const gx = catchOn(b[0] + dx, bw, W, [0.5, 0, 1, 1 / 3, 2 / 3, ...others.map((o) => o[0])]), gy = catchOn(b[1] + dy, bh, H, [0.5, 0, 1, 1 / 3, 2 / 3, ...others.map((o) => o[1])]);
        if (gx) { dx += gx[0]; near.x = gx[1]; }
        if (gy) { dy += gy[0]; near.y = gy[1]; }
      }
      setLines(near);
      const base = from.base;
      editing.edit((d) => changeAll(d, ids, (i) => { const was = find(base, i.id)!, t = local(was); return setValue(setValue(i, "x", valueAt(options, was, "x", t) + dx, t), "y", valueAt(options, was, "y", t) + dy, t); }), one);
    }, (moved) => { if (moved) landed(); else onClick?.(); });
  };

  const startScale = (e: Down, it: Item, cx: number, cy: number) => {
    e.stopPropagation(); e.preventDefault();
    const b = boxOf(it);
    if (!b) return;
    let from: ReturnType<typeof lift> | null = null;
    const [x0, y0] = at(e), t = local(it), one = gesture();
    const d0 = turn((x0 - b[0]) * W, (y0 - b[1]) * H, -b[4]);
    track(e, (x, y, ev) => {
      from ??= lift([it.id]);
      const was = find(from.base, it.id)!, d = turn((x - b[0]) * W, (y - b[1]) * H, -b[4]);
      if (cx && cy) {
        const k = clamp(Math.hypot(...(d as [number, number])) / Math.max(4, Math.hypot(...(d0 as [number, number]))), 0.02, 50);
        editing.edit((q) => change(q, it.id, (i) => setValue(i, "scale", clamp(valueAt(options, was, "scale", t) * k, 0.01, 20), t)), one);
      } else {
        const axis = cx ? 0 : 1, k = clamp(Math.abs(d[axis]) / Math.max(4, Math.abs(d0[axis])), 0.05, 20);
        editing.edit((q) => change(q, it.id, (i) => (was.type === "text" ? { ...i, width: clamp((was.width ?? 0.86) * k, 0.05, 3) } : was.type === "shape" ? { ...i, [cx ? "w" : "h"]: clamp((cx ? was.w! : was.h!) * k, 0.002, 4) }
          : setValue(i, cx ? "stretch_x" : "stretch_y", clamp(valueAt(options, was, cx ? "stretch_x" : "stretch_y", t) * k, 0.05, 10), t))), one);
      }
      void ev;
    }, landed);
  };

  const startTurn = (e: Down, it: Item) => {
    e.stopPropagation(); e.preventDefault();
    const b = boxOf(it);
    if (!b) return;
    const angle = (x: number, y: number) => (Math.atan2((y - b[1]) * H, (x - b[0]) * W) * 180) / Math.PI;
    const a0 = angle(...at(e)), t = local(it), one = gesture();
    let from: ReturnType<typeof lift> | null = null;
    track(e, (x, y, ev) => {
      from ??= lift([it.id]);
      const was = valueAt(options, find(from.base, it.id)!, "rotate", t);
      let r = was + angle(x, y) - a0;
      const near = Math.round(r / (ev.shiftKey ? 15 : 90)) * (ev.shiftKey ? 15 : 90);
      if (ev.shiftKey || Math.abs(r - near) < 3) r = near;
      editing.edit((q) => change(q, it.id, (i) => setValue(i, "rotate", Math.round(r * 10) / 10, t)), one);
    }, landed);
  };

  const colourAt = async (x: number, y: number) => {
    if (!shot) return null;
    const im = new Image();
    im.src = shot.image;
    await im.decode();
    const c = document.createElement("canvas");
    c.width = c.height = 1;
    const g = c.getContext("2d")!;
    g.drawImage(im, clamp(Math.floor(x * im.width), 0, im.width - 1), clamp(Math.floor(y * im.height), 0, im.height - 1), 1, 1, 0, 0, 1, 1);
    return `#${[...g.getImageData(0, 0, 1, 1).data.slice(0, 3)].map((v) => v.toString(16).padStart(2, "0")).join("")}`.toUpperCase();
  };

  const single = selected.length === 1 ? find(doc, selected[0]) : undefined;
  const onDown = (e: Down<HTMLDivElement>) => {
    if (e.button !== 0 || playing) return;
    const [x, y] = at(e);
    (document.activeElement as HTMLElement | null)?.blur?.();
    if (tool.kind === "pick") { void colourAt(x, y).then((c) => { if (c) tool.done(c); setTool({ kind: "select" }); }); return; }
    if (tool.kind === "pen") {  // a click is a point, pulling draws freely, a click on the first point closes it
      const [p, first] = [[x, y], tool.points[0]], px = (a: number[], b: number[]) => Math.hypot((a[0] - b[0]) * W, (a[1] - b[1]) * H);
      if (first && tool.points.length > 2 && px(p, first) < 12) { onPen?.(tool.points, true); return; }
      const line = [...tool.points, p];
      setTool({ ...tool, points: line });
      track(e, (a, b) => { const c = [a, b]; if (px(c, line[line.length - 1]) > 13 && line.length < 1000) { line.push(c); setTool({ ...tool, points: [...line] }); } }, (moved) => { if (moved && line.length > 8 && px(line[line.length - 1], line[0]) < 22) onPen?.(line, true); });
      return;
    }
    if (tool.kind === "bend") return;
    if (tool.kind === "follow") {
      let rect = [x, y, 0, 0];
      track(e, (a, b) => { rect = [Math.min(x, a), Math.min(y, b), Math.abs(a - x), Math.abs(b - y)]; setLive({ points: [], rect }); }, () => { setLive(null); setTool({ kind: "select" }); if (rect[2] * W > 8 && rect[3] * H > 8) onFollow(rect, tool.item); });
      return;
    }
    if (tool.kind === "point" || tool.kind === "choose") {
      const it = find(doc, tool.item), b = it && boxOf(it);
      if (!it || !b) return;
      const c = it.crop ?? { l: 0, t: 0, r: 0, b: 0 }, ends = (n: number) => Math.round(clamp(n, 0, 1) * 1e4) / 1e4;
      const file = (px: number, py: number): [number, number] => { const [u, v] = inside(b, px, py, W, H, it); return [ends(c.l + u * (1 - c.l - c.r)), ends(c.t + v * (1 - c.t - c.b))]; };
      const [u, v] = inside(b, x, y, W, H, it);
      if (tool.kind === "point" || tool.how === "object" || tool.how === "colour") {
        if (u < 0 || u > 1 || v < 0 || v > 1) return;
        const [fx, fy] = file(x, y);
        if (tool.kind === "point") { setTool({ kind: "select" }); tool.done(fx, fy); } else onChoose?.({ x: fx, y: fy });
        return;
      }
      const side = Math.min((b[2] * W) / (1 - c.l - c.r), (b[3] * H) / (1 - c.t - c.b)), way = [[x, y]];
      setLive({ points: way });
      track(e, (a, d) => {
        if (tool.how === "box") { way.splice(1, 3, [a, y], [a, d], [x, d]); setLive({ points: [...way], rect: [Math.min(x, a), Math.min(y, d), Math.abs(a - x), Math.abs(d - y)] }); return; }
        const last = way[way.length - 1];
        if (Math.hypot((a - last[0]) * W, (d - last[1]) * H) > 2) { way.push([a, d]); setLive({ points: [...way] }); }
      }, () => {
        setLive(null);
        if (tool.how === "paint") onChoose?.({ line: way.map(([a, d]) => file(a, d)), size: clamp(tool.size / side, 0.002, 1) });
        else if (way.length > 2) onChoose?.({ line: way.map(([a, d]) => file(a, d)) });
      });
      return;
    }
    if (tool.kind === "draw" || tool.kind === "retouch" || tool.kind === "mask") {
      const it = single;
      if (!it) return;
      const b: Box | null = tool.kind === "draw" ? [valueAt(options, it, "x", 0), valueAt(options, it, "y", 0), 1, 1, 0] : boxOf(it);
      if (!b) return;
      const c = (tool.kind === "retouch" && it.crop) || { l: 0, t: 0, r: 0, b: 0 };
      const spot = (px: number, py: number) => { const [u, v] = inside(b, px, py, W, H, it); return [c.l + u * (1 - c.l - c.r), c.t + v * (1 - c.t - c.b)].map((n) => Math.round(clamp(n, -1.9, 2.9) * 1e4) / 1e4); };
      const side = Math.min((b[2] * W) / (1 - c.l - c.r), (b[3] * H) / (1 - c.t - c.b)), size = clamp(tool.size / side, 0.002, tool.kind === "retouch" ? 0.6 : 1);
      const canvasPoints = [[x, y]], points = [spot(x, y)];
      if (tool.kind === "retouch" && tool.mark === "clone" && (!tool.from || e.altKey)) { setTool({ ...tool, from: points[0] as [number, number] }); return; }
      const from = tool.kind === "retouch" && tool.mark === "clone" ? { from: [clamp(tool.from![0] - points[0][0], -1, 1), clamp(tool.from![1] - points[0][1], -1, 1)] } : {};
      setLive({ points: canvasPoints });
      const add = (a: number, d: number) => { const last = canvasPoints[canvasPoints.length - 1]; if (Math.hypot((a - last[0]) * W, (d - last[1]) * H) < 2) return; canvasPoints.push([a, d]); points.push(spot(a, d)); setLive({ points: [...canvasPoints] }); };
      track(e, add, () => {
        setTimeout(() => setLive(null), 260);
        editing.edit((q) => change(q, it.id, (i) => tool.kind === "draw" ? { ...i, strokes: [...(i.strokes ?? []), { points, size, soft: tool.soft, colour: tool.colour, opacity: tool.opacity, erase: tool.erase }] }
          : tool.kind === "retouch" ? { ...i, retouch: [...(i.retouch ?? []), { kind: tool.mark, points, size, soft: tool.soft, amount: tool.amount, ...from }] }
          : i.mask ? { ...i, mask: { ...i.mask, strokes: [...(i.mask.strokes ?? []), { points, size, soft: tool.soft, colour: "#FFFFFF", opacity: 1, erase: tool.erase }] } } : i));
      });
      return;
    }
    const got = hit(x, y), mates = (i: Item) => (i.group && i.shape === "free" ? visible.filter((v) => v.i.group === i.group).map((v) => v.i.id) : [i.id]);  // a drawing stays together
    const keep = selected.find((id) => { const it = find(doc, id), b = it && boxOf(it); if (!b) return false; const [u, v] = inside(b, x, y, W, H); return u > 0 && u < 1 && v > 0 && v < 1; });
    if (e.shiftKey && got) { select(selected.includes(got.id) ? selected.filter((i) => !mates(got).includes(i)) : [...selected, ...mates(got)]); return; }
    if (!got && !keep) { select([]); return; }
    const locked = single && visible.find((v) => v.i.id === single.id)?.locked;
    if (keep && !locked) startMove(e, selected, () => got && !selected.includes(got.id) && select(mates(got)));
    else if (got) { select(mates(got)); startMove(e, mates(got)); }
  };

  const showHandles = !playing && tool.kind === "select" && single && !single.locked && single.type !== "adjust" && visible.some((v) => v.i.id === single.id && !v.locked);
  const bending = tool.kind === "bend" ? find(doc, tool.item) : undefined, bendBox = bending && boxOf(bending);
  // several things at once: one frame around all of them, its corners make everything larger or smaller
  const many = !playing && tool.kind === "select" && selected.length > 1 ? selected.map((s) => visible.find((v) => v.i.id === s && !v.locked)?.i).filter((i): i is Item => !!i && i.type !== "adjust") : [];
  const frames = many.map((i) => boxOf(i)).filter(Boolean) as Box[], around = frames.length > 1 ? frames.reduce((r, b) => { const a = (b[4] * Math.PI) / 180, w = (Math.abs(b[2] * W * Math.cos(a)) + Math.abs(b[3] * H * Math.sin(a))) / 2 / W, h = (Math.abs(b[2] * W * Math.sin(a)) + Math.abs(b[3] * H * Math.cos(a))) / 2 / H; return [Math.min(r[0], b[0] - w), Math.min(r[1], b[1] - h), Math.max(r[2], b[0] + w), Math.max(r[3], b[1] + h)]; }, [9, 9, -9, -9]) : null;
  const growAll = (e: Down) => {
    e.stopPropagation();
    if (!around) return;
    const ids = many.map((i) => i.id), base = editing.now.current!, cx = (around[0] + around[2]) / 2, cy = (around[1] + around[3]) / 2, far = (p: number[]) => Math.hypot((p[0] - cx) * W, (p[1] - cy) * H), from = Math.max(1, far(at(e))), one = gesture();
    lift(ids);
    track(e, (x, y) => {
      const k = clamp(far([x, y]) / from, 0.03, 30), move = (v: number, c: number) => round_(c + (v - c) * k);
      editing.edit((d) => changeAll(d, ids, (i) => {
        const was = find(base, i.id)!, keys = was.keyframes && Object.fromEntries(Object.entries(was.keyframes).map(([p, f]) => [p, p === "scale" ? f.map((q) => ({ ...q, v: round_(q.v * k) })) : p === "x" ? f.map((q) => ({ ...q, v: move(q.v, cx) })) : p === "y" ? f.map((q) => ({ ...q, v: move(q.v, cy) })) : f]));
        return { ...i, x: move(was.x ?? 0.5, cx), y: move(was.y ?? 0.5, cy), scale: round_((was.scale ?? 1) * k), ...(keys ? { keyframes: keys } : {}) };
      }), one);
    }, landed);
  };
  const box = showHandles || tool.kind === "corners" ? single && boxOf(single) : null;
  const painting = tool.kind === "choose" && tool.how === "paint", brushing = tool.kind === "draw" || tool.kind === "retouch" || tool.kind === "mask" || painting;
  const brush = "size" in tool ? tool.size : 0;
  /** Points of an item's file on the screen. */
  const onScreen = (it: Item, b: Box, [fx, fy]: number[]) => { const c = it.crop ?? { l: 0, t: 0, r: 0, b: 0 }; return outside(b, (fx - c.l) / (1 - c.l - c.r), (fy - c.t) / (1 - c.t - c.b), W, H, it); };
  const part = chosen?.rings.length ? find(doc, chosen.item) : undefined, partBox = part && boxOf(part);
  const outline = part && partBox ? chosen!.rings.map((r) => `M${r.map((p) => { const [a, d] = onScreen(part, partBox, p); return `${(a * W).toFixed(1)} ${(d * H).toFixed(1)}`; }).join("L")}Z`).join("") : "";
  const source = tool.kind === "retouch" && tool.mark === "clone" && tool.from && single && boxOf(single) ? onScreen(single, boxOf(single)!, tool.from) : null;
  const [cursor, setCursor] = useState<number[] | null>(null);
  const lift1 = lifted.length ? find(doc, lifted[0]) : undefined;
  const info = lift1 && drag?.sprites[lift1.id], liftBox = lift1 && boxOf(lift1), t1 = lift1 ? local(lift1) : 0;

  return (
    <div ref={room} className="relative min-h-0 min-w-0 flex-1 overflow-auto bg-[#07070e]" onPointerDown={(e) => { if (e.target === e.currentTarget) select([]); }}>
      <div className="flex min-h-full min-w-full items-center justify-center p-4" style={{ width: W + 32, height: H + 32 }} onPointerDown={(e) => { if (e.target === e.currentTarget && tool.kind === "select") select([]); }}>
        <div ref={area} role="application" aria-label="The picture: click something to change it" data-testid="stage" className="relative shrink-0 touch-none select-none"
          style={{ width: W, height: H, cursor: tool.kind === "pick" || tool.kind === "follow" || tool.kind === "point" || tool.kind === "pen" || (tool.kind === "choose" && !painting) ? "crosshair" : brushing ? "none" : "default", background: doc.background.type === "none" ? "repeating-conic-gradient(#2a2b3c 0 25%, #1c1d2c 0 50%) 0 0/16px 16px" : "#000" }}
          onContextMenu={(e) => { e.preventDefault(); const [x, y] = at(e), all = tool.kind === "select" ? under(x, y) : []; setPile(all.length ? { x: x * W, y: y * H, all } : null); }} onPointerDown={(e) => { setPile(null); if (e.button === 2) return; onDown(e); }} onPointerMove={(e) => (brushing || tool.kind === "pen") && setCursor(at(e))} onPointerLeave={() => setCursor(null)}
          onDoubleClick={(e) => { const got = hit(...at(e)); if (got?.type === "text") { select([got.id]); onEditText(); } }}>
          <canvas ref={canvas} width={Math.max(2, Math.round(Math.min(960, W * ratio)))} height={Math.max(2, Math.round((Math.min(960, W * ratio) * doc.h) / doc.w))} className={clsx("absolute inset-0 size-full", !moving && "opacity-0")} />
          {shot && !moving && <img src={shot.image} alt="" draggable={false} className="absolute inset-0 size-full" />}
          {lift1 && info?.image && liftBox && drag && (
            <img src={info.image} alt="" draggable={false} className="pointer-events-none absolute" style={{
              width: `${info.w! * 100}%`, height: `${info.h! * 100}%`, left: `${(valueAt(options, lift1, "x", t1) - info.w! * info.middle![0]) * 100}%`, top: `${(valueAt(options, lift1, "y", t1) - info.h! * info.middle![1]) * 100}%`,
              transformOrigin: `${info.middle![0] * 100}% ${info.middle![1] * 100}%`, opacity: valueAt(options, lift1, "opacity", t1),
              transform: `rotate(${valueAt(options, lift1, "rotate", t1)}deg) scale(${(valueAt(options, lift1, "scale", t1) / ((find(drag.base, lift1.id)?.scale) || 1)) * (lift1.flip_h ? -1 : 1)}, ${(valueAt(options, lift1, "scale", t1) / ((find(drag.base, lift1.id)?.scale) || 1)) * (lift1.flip_v ? -1 : 1)})`,
            }} />
          )}
          {guides && !playing && <Guides tall={doc.h > doc.w} />}
          <svg className="pointer-events-none absolute inset-0 size-full overflow-visible">
            {lines.x !== undefined && <line x1={lines.x * W} x2={lines.x * W} y1={0} y2={H} stroke="#ff4fd8" strokeWidth={1} />}
            {lines.y !== undefined && <line x1={0} x2={W} y1={lines.y * H} y2={lines.y * H} stroke="#ff4fd8" strokeWidth={1} />}
            {!playing && selected.map((id) => { const it = find(doc, id), b = it && it.type !== "audio" && it.type !== "adjust" && visible.some((v) => v.i.id === id) && boxOf(it);
              return b ? <rect key={id} x={-Math.abs(b[2] * W) / 2} y={-Math.abs(b[3] * H) / 2} width={Math.abs(b[2] * W)} height={Math.abs(b[3] * H)} fill="none" stroke="#b4a9ff" strokeWidth={1.5} strokeDasharray={it!.locked ? "4 3" : undefined} transform={`translate(${b[0] * W} ${b[1] * H}) rotate(${b[4]})`} /> : null; })}
            {outline && !playing && <><path d={outline} fillRule="evenodd" fill="#8b7bff" fillOpacity={0.28} /><path d={outline} fill="none" stroke="#000" strokeWidth={1.6} /><path d={outline} fill="none" stroke="#fff" strokeWidth={1.6} strokeDasharray="6 5" className="cf-ants" /></>}
            {source && <g stroke="#fff" strokeWidth={1.5} style={{ mixBlendMode: "difference" }}><line x1={source[0] * W - 9} x2={source[0] * W + 9} y1={source[1] * H} y2={source[1] * H} /><line x1={source[0] * W} x2={source[0] * W} y1={source[1] * H - 9} y2={source[1] * H + 9} /></g>}
            {live && live.points.length > 1 && tool.kind === "choose" && tool.how === "lasso" && <polygon points={live.points.map(([x, y]) => `${x * W},${y * H}`).join(" ")} fill="#b4a9ff33" stroke="#fff" strokeWidth={1.5} strokeDasharray="5 4" />}
            {live && live.points.length > 0 && brushing && <polyline points={(live.points.length === 1 ? [live.points[0], [live.points[0][0] + 1e-4, live.points[0][1]]] : live.points).map(([x, y]) => `${x * W},${y * H}`).join(" ")} fill="none" stroke={tool.kind === "draw" && !tool.erase ? tool.colour : "#b4a9ff"} strokeOpacity={tool.kind === "draw" ? tool.opacity : 0.45} strokeWidth={brush} strokeLinecap="round" strokeLinejoin="round" />}
            {tool.kind === "pen" && tool.points.length > 0 && <>
              <polyline points={[...tool.points, ...(cursor ? [cursor] : [])].map(([x, y]) => `${x * W},${y * H}`).join(" ")} fill="#b4a9ff33" stroke="#fff" strokeWidth={1.8} strokeLinejoin="round" />
              {(tool.points.length > 60 ? [tool.points[0]] : tool.points).map(([x, y], n) => <circle key={n} cx={x * W} cy={y * H} r={n ? 4 : 7} fill={n ? "#fff" : "#7c5cff"} stroke={n ? "#6d5ce8" : "#fff"} strokeWidth={1.5} />)}</>}
            {around && <rect x={around[0] * W} y={around[1] * H} width={(around[2] - around[0]) * W} height={(around[3] - around[1]) * H} fill="none" stroke="#b4a9ff" strokeWidth={1} strokeDasharray="5 4" />}
            {live?.rect && <rect x={live.rect[0] * W} y={live.rect[1] * H} width={live.rect[2] * W} height={live.rect[3] * H} fill="#b4a9ff22" stroke="#b4a9ff" strokeWidth={2} />}
            {brushing && cursor && <circle cx={cursor[0] * W} cy={cursor[1] * H} r={brush / 2} fill="none" stroke="#fff" strokeWidth={1.2} style={{ mixBlendMode: "difference" }} />}
          </svg>
          {box && single && showHandles && (
            <div className="absolute" style={{ left: box[0] * W, top: box[1] * H, transform: `rotate(${box[4]}deg)` }}>
              {[[-1, -1], [1, -1], [1, 1], [-1, 1], [1, 0], [-1, 0], [0, 1], [0, -1]].map(([cx, cy]) => {
                const w = Math.abs(box[2] * W) / 2, h = Math.abs(box[3] * H) / 2, corner = cx && cy;
                if (!corner && ((single.type === "text" && cy) || single.type === "draw" || Math.min(w, h) < 14)) return null;
                return <button key={`${cx}${cy}`} type="button" aria-label={corner ? "Make larger or smaller" : "Stretch"} onPointerDown={(e) => startScale(e, single, cx, cy)}
                  className={clsx("absolute -translate-x-1/2 -translate-y-1/2 border border-[#6d5ce8] bg-white shadow", corner ? "size-3 rounded-full" : cx ? "h-5 w-1.5 rounded" : "h-1.5 w-5 rounded")}
                  style={{ left: cx * w, top: cy * h, cursor: corner ? (cx * cy > 0 ? "nwse-resize" : "nesw-resize") : cx ? "ew-resize" : "ns-resize" }} />;
              })}
              <button type="button" aria-label="Turn" onPointerDown={(e) => startTurn(e, single)} className="absolute flex size-6 -translate-x-1/2 -translate-y-1/2 cursor-grab items-center justify-center rounded-full bg-white text-[#4a36d0] shadow" style={{ left: 0, top: Math.abs(box[3] * H) / 2 + 22 }}><RotateCw className="size-3.5" /></button>
            </div>
          )}
          {pile && <div role="menu" aria-label="What lies here" data-testid="pile" onPointerDown={(e) => e.stopPropagation()} className="absolute z-40 w-56 overflow-hidden rounded-xl border border-white/15 bg-[#191a33] py-1 text-left shadow-pop" style={{ left: Math.max(0, Math.min(pile.x, W - 224)), top: Math.max(0, Math.min(pile.y, H - 40 - 34 * Math.min(8, pile.all.length))) }}>
            <p className="px-3 pb-1 pt-1.5 text-[12px] text-muted">{pile.all.length === 1 ? "This lies here" : "Choose what you mean"}</p>
            {pile.all.slice(0, 8).map((i) => <button key={i.id} type="button" role="menuitem" onClick={() => { setPile(null); select([i.id]); }} className="block w-full truncate px-3 py-1.5 text-left text-[13px] hover:bg-primary-soft">{i.type === "text" ? `“${(i.text ?? "").replaceAll("*", "").replace(/\n/g, " ").slice(0, 40)}”` : i.name || { video: "Video", image: "Photo", shape: "Shape", draw: "Drawing", adjust: "Colours", audio: "Sound", text: "Text" }[i.type]}</button>)}
          </div>}
          {around && [[0, 1], [2, 1], [2, 3], [0, 3]].map(([a, b], n) => <button key={n} type="button" aria-label="Make all of them larger or smaller" onPointerDown={growAll} className="absolute size-3.5 -translate-x-1/2 -translate-y-1/2 rounded-full border border-[#6d5ce8] bg-white shadow" style={{ left: around[a] * W, top: around[b] * H, cursor: n % 2 ? "nesw-resize" : "nwse-resize" }} />)}
          {bending?.rings && bendBox && bending.rings.flatMap((r, a) => r.map((p, n) => {
            const [x, y] = outside(bendBox, p[0], p[1], W, H, bending);
            return <button key={`${a}-${n}`} type="button" aria-label={`Point ${n + 1}`} title="Pull it. Double-click takes it away" className="absolute size-3.5 -translate-x-1/2 -translate-y-1/2 cursor-move rounded-full border-2 border-[#6d5ce8] bg-white shadow" style={{ left: x * W, top: y * H }}
              onDoubleClick={(e) => { e.stopPropagation(); if (r.length > 3) editing.edit((d) => change(d, bending.id, (i) => { const less = { ...i, rings: i.rings!.map((q, b) => (b === a ? q.filter((_, m) => m !== n) : q)) }; return bent(d, less, a, 0, less.rings[a][0]); })); }}
              onPointerDown={(e) => { e.stopPropagation(); const one = gesture(), base = editing.now.current!, was = find(base, bending.id)!, b = bendBox; track(e, (u, v) => { const to = inside(b, u, v, W, H, was); editing.edit((d) => change(d, was.id, () => bent(base, was, a, n, to)), one); }); }} />;
          }))}
          {tool.kind === "corners" && box && single && (single.corners ?? [[0, 0], [1, 0], [1, 1], [0, 1]]).map(([u, v], n) => {
            const [dx, dy] = turn((u - 0.5) * box[2] * W, (v - 0.5) * box[3] * H, box[4]);
            return <button key={n} type="button" aria-label={`Corner ${n + 1}`} className="absolute size-4 -translate-x-1/2 -translate-y-1/2 cursor-move rounded-full border-2 border-white bg-[#c026d3] shadow" style={{ left: box[0] * W + dx, top: box[1] * H + dy }}
              onPointerDown={(e) => { e.stopPropagation(); const b = box, one = gesture(); track(e, (x, y) => { const p = inside(b, x, y, W, H, single).map((c) => Math.round(c * 1e4) / 1e4); editing.edit((d) => change(d, single.id, (i) => ({ ...i, corners: (i.corners ?? [[0, 0], [1, 0], [1, 1], [0, 1]]).map((c, m) => (m === n ? p : c)) })), one); }); }} />;
          })}
        </div>
      </div>
      {problem && !playing && <p role="alert" className="absolute inset-x-4 top-3 mx-auto w-fit max-w-[90%] rounded-lg bg-danger px-3 py-1.5 text-[13px] text-white">{problem}</p>}
      {busy && !playing && !drag && <Loader2 className="absolute right-3 top-3 size-4 animate-spin text-white/50" aria-label="Drawing" />}
      <button type="button" onClick={() => setZoom(1)} title="Ctrl + mouse wheel makes it larger" className="absolute bottom-2 right-3 rounded-md bg-black/60 px-2 py-0.5 text-[11px] tabular-nums text-white/80 hover:text-white">{Math.round(fit * zoom * 100)}%{zoom !== 1 && " · fit"}</button>
    </div>
  );
}

/** Where the buttons and texts of TikTok, Reels and Shorts lie over an upright video, and the thirds. */
function Guides({ tall }: { tall: boolean }) {
  return (
    <div className="pointer-events-none absolute inset-0">
      {[1 / 3, 2 / 3].map((p) => <span key={p}><span className="absolute inset-y-0 w-px bg-white/25" style={{ left: `${p * 100}%` }} /><span className="absolute inset-x-0 h-px bg-white/25" style={{ top: `${p * 100}%` }} /></span>)}
      {tall && <><span className="absolute inset-x-0 top-0 h-[8%] bg-red-500/20" /><span className="absolute inset-x-0 bottom-0 h-[19%] bg-red-500/20" /><span className="absolute bottom-[19%] right-0 h-[34%] w-[13%] bg-red-500/20" /></>}
    </div>
  );
}
