// The project of the editor: the same format as backend/clipforge/studio/document.py, and everything that can be done to it.

export type Frame = { t: number; v: number; ease: string; curve?: number[] };
export type Paint = { colour: string; gradient?: string[]; angle?: number };
export type Move = { type: string; duration: number };
export type Stroke = { points: number[][]; size: number; soft: number; colour: string; opacity: number; erase: boolean };
export type Mask = { shape: string; x: number; y: number; w: number; h: number; rotate: number; feather: number; radius: number; invert: boolean; strokes?: Stroke[] };
export type Colour = Record<string, any>;
export type Sound = { denoise?: number; bass?: number; mid?: number; treble?: number; pitch?: number; echo?: number; reverb?: number; compress?: number; pan?: number; voice?: string; enhance?: boolean; duck?: boolean; keep_pitch?: boolean };
export type ItemType = "video" | "image" | "text" | "shape" | "draw" | "adjust" | "audio";

export type Item = {
  id: string; type: ItemType; start: number; duration: number; name?: string; group?: string; hidden?: boolean; locked?: boolean;
  asset?: string; in?: number; speed?: number; speed_curve?: number[][]; volume?: number; fade_in?: number; fade_out?: number; reverse?: boolean; muted?: boolean; freeze?: boolean; stabilise?: number; smooth?: string; sound?: Sound;
  x?: number; y?: number; scale?: number; rotate?: number; opacity?: number; blend?: string; stretch_x?: number; stretch_y?: number; flip_h?: boolean; flip_v?: boolean;
  mask?: Mask; colour?: Colour; effects?: { type: string; amount: number; colour?: string }[];
  shadow?: { colour: string; opacity: number; blur: number; x: number; y: number }; outline?: { colour: string; width: number };
  anim_in?: Move; anim_out?: Move; anim_loop?: Move; transition?: Move; keyframes?: Record<string, Frame[]>;
  fit?: string; crop?: { l: number; t: number; r: number; b: number }; corners?: number[][]; cutout?: string; chroma?: { colour: string; similar: number; smooth: number; spill: number }; radius?: number;
  retouch?: { kind: string; points: number[][]; size: number; amount: number; soft: number }[];
  text?: string; font?: string; size?: number; fill?: Paint; accent?: string; align?: string; width?: number; line?: number; spacing?: number; caps?: boolean; underline?: boolean; italic?: boolean; curve?: number;
  stroke?: { colour: string; width: number }; glow?: { colour: string; amount: number }; depth?: { colour: string; amount: number; angle: number };
  box?: { fill: Paint; opacity: number; pad: number; radius: number; each_line: boolean; slant: number };
  shape?: string; w?: number; h?: number; filled?: boolean; thick?: number; strokes?: Stroke[];
};
export type Track = { id: string; type: "visual" | "audio"; name: string; items: Item[]; hidden?: boolean; muted?: boolean; locked?: boolean };
export type Doc = {
  v: number; kind: "video" | "picture"; w: number; h: number; fps: number; background: Paint & { type: string; blur: number }; tracks: Track[];
  markers: { t: number; label: string; colour: string }[]; master: { volume: number; even: boolean };
};

type Choice = { key: string; label: string; group?: string };
export type Options = {
  blends: Choice[]; eases: { key: string; label: string; points: number[] }[]; masks: Choice[]; shapes: Choice[]; fits: Choice[]; voices: Choice[]; retouch: Choice[];
  speeds: { key: string; label: string; curve: number[][] }[]; keyed: Record<string, [number, number]>; effects: Choice[]; transitions: Choice[];
  in: { key: string; label: string; words: boolean; poses: Record<string, number>[] }[]; loop: { key: string; label: string; poses: Record<string, number>[] }[];
  sliders: { key: string; label: string; group: string; min: number; max: number }[]; looks: { key: string; label: string; group: string; settings: Colour }[];
  colours: string[]; wheels: string[]; curves: string[]; designs: { key: string; label: string; group: string; about: string; wants: string }[]; sizes: { key: string; w: number; h: number }[];
  qualities: Choice[]; icons: { asset: string; label: string }[]; backgrounds: { asset: string; label: string }[]; loops: { asset: string; label: string }[]; sounds: { asset: string; label: string }[];
  music: { asset: string; label: string; about: string }[]; fonts: { key: string; label: string; own: boolean }[];
};
export type About = { asset: string; type: "video" | "image" | "audio"; width: number; height: number; duration: number; has_audio: boolean; ready: boolean };
export type Project = { id: string; kind: "video" | "picture"; title: string; revision: number; clip_id: string | null; cover: string | null; width: number; height: number; preview_url: string | null; result_url: string | null; updated_at: string; duration: number; doc?: Doc };

export const newId = () => Array.from(crypto.getRandomValues(new Uint8Array(5)), (b) => b.toString(16).padStart(2, "0")).join("");
export const clamp = (v: number, lo: number, hi: number) => Math.max(lo, Math.min(hi, v));
const round = (v: number, n = 4) => Math.round(v * 10 ** n) / 10 ** n;

export const allItems = (doc: Doc) => doc.tracks.flatMap((t) => t.items);
export const lengthOf = (doc: Doc) => allItems(doc).reduce((m, i) => (i.hidden ? m : Math.max(m, i.start + i.duration)), 0);
export const find = (doc: Doc, id: string | null | undefined) => (id ? allItems(doc).find((i) => i.id === id) : undefined);
export const trackOf = (doc: Doc, id: string) => doc.tracks.find((t) => t.items.some((i) => i.id === id));
export const endOf = (i: Item) => i.start + i.duration;
export const asset = (id: string, what: string) => `/api/editor/files/${encodeURIComponent(id)}/${what}`;

export function clock(t: number, tenths = true): string {
  const s = Math.max(0, t);
  const m = Math.floor(s / 60);
  const rest = s - m * 60;
  const h = Math.floor(m / 60);
  const text = `${h ? `${h}:${String(m % 60).padStart(2, "0")}` : m}:${String(Math.floor(rest)).padStart(2, "0")}`;
  return tenths ? `${text}.${Math.floor((rest % 1) * 10)}` : text;
}

// ------------------------------------------------------------------ movement (the same sums as the server's)
function bezier(u: number, [x1, y1, x2, y2]: number[]): number {
  let lo = 0, hi = 1, s = u;
  for (let i = 0; i < 24; i++) {
    const x = 3 * (1 - s) ** 2 * s * x1 + 3 * (1 - s) * s * s * x2 + s ** 3;
    if (Math.abs(x - u) < 1e-5) break;
    if (x < u) lo = s; else hi = s;
    s = (lo + hi) / 2;
  }
  return 3 * (1 - s) ** 2 * s * y1 + 3 * (1 - s) * s * s * y2 + s ** 3;
}

export function easeAt(o: Options | null, u: number, name: string, curve?: number[]): number {
  if (u <= 0) return 0;
  if (u >= 1) return 1;
  if (curve?.length === 4) return bezier(u, curve);
  const points = o?.eases.find((e) => e.key === name)?.points;
  if (!points) return u;
  const at = u * (points.length - 1), i = Math.floor(at);
  return points[i] + (points[Math.min(i + 1, points.length - 1)] - points[i]) * (at - i);
}

const REST: Record<string, number> = { x: 0.5, y: 0.5, rotate: 0, blur: 0, mask_x: 0.5, mask_y: 0.5, mask_w: 0.6, mask_h: 0.6, mask_rotate: 0, exposure: 0, contrast: 0, saturation: 0, temperature: 0 };

export function valueAt(o: Options | null, it: Item, prop: string, t: number): number {
  const frames = it.keyframes?.[prop];
  if (!frames?.length) return restOf(it, prop);
  if (t <= frames[0].t) return frames[0].v;
  for (let i = 1; i < frames.length; i++) {
    const a = frames[i - 1], b = frames[i];
    if (t < b.t) return a.v + (b.v - a.v) * easeAt(o, (t - a.t) / Math.max(1e-6, b.t - a.t), a.ease, a.curve);
  }
  return frames[frames.length - 1].v;
}

export function restOf(it: Item, prop: string): number {
  if (prop.startsWith("mask_")) return (it.mask as any)?.[prop.slice(5)] ?? REST[prop];
  if (["exposure", "contrast", "saturation", "temperature"].includes(prop)) return it.colour?.[prop] ?? 0;
  return (it as any)[prop] ?? REST[prop] ?? 1;
}

export function played(it: Item, t: number): number {
  const curve = it.speed_curve;
  if (!curve?.length) return t * (it.speed ?? 1);
  if (t <= 0) return t * curve[0][1];
  let total = 0;
  for (let i = 1; i < curve.length; i++) {
    const [u0, v0] = curve[i - 1], [u1, v1] = curve[i];
    const a = u0 * it.duration, b = u1 * it.duration;
    if (t <= a || b <= a) continue;
    const end = Math.min(t, b);
    total += ((v0 + v0 + ((v1 - v0) * (end - a)) / (b - a)) / 2) * (end - a);
  }
  return total + Math.max(0, t - it.duration) * curve[curve.length - 1][1];
}

export function sourceTime(it: Item, t: number): number {
  if (it.freeze) return it.in ?? 0;
  if (it.reverse) return Math.max(0, (it.in ?? 0) + played(it, it.duration) - played(it, t));
  return Math.max(0, (it.in ?? 0) + played(it, t));
}

export function speedAt(it: Item, t: number): number {
  const c = it.speed_curve;
  if (!c?.length) return it.speed ?? 1;
  const u = clamp(t / it.duration, 0, 1);
  for (let i = 1; i < c.length; i++) if (u <= c[i][0]) return c[i - 1][1] + ((c[i][1] - c[i - 1][1]) * (u - c[i - 1][0])) / Math.max(1e-6, c[i][0] - c[i - 1][0]);
  return c[c.length - 1][1];
}

export type Pose = { dx: number; dy: number; scale: number; angle: number; opacity: number; wide: number };

export function poseAt(o: Options | null, it: Item, t: number): Pose {
  const out: Pose = { dx: 0, dy: 0, scale: 1, angle: 0, opacity: 1, wide: 1 };
  if (!o) return out;
  const add = (p: Record<string, number> | null) => {
    if (!p) return;
    out.dx += p.dx ?? 0; out.dy += p.dy ?? 0; out.angle += p.angle ?? 0;
    out.scale *= p.scale ?? 1; out.opacity *= p.opacity ?? 1; out.wide *= p.wide ?? 1;
  };
  const at = (poses: Record<string, number>[], p: number) => {
    const x = clamp(p, 0, 1) * (poses.length - 1), i = Math.floor(x), a = poses[i], b = poses[Math.min(i + 1, poses.length - 1)];
    return Object.fromEntries(Object.keys(a).map((k) => [k, a[k] + ((b[k] ?? a[k]) - a[k]) * (x - i)]));
  };
  const move = (m: Move | undefined, p: number) => {
    const e = m && o.in.find((x) => x.key === m.type);
    if (e) add(e.words ? { opacity: clamp(p * 1.5, 0, 1) } : at(e.poses, p));
  };
  if (it.anim_in && t < it.anim_in.duration) move(it.anim_in, t / it.anim_in.duration);
  if (it.anim_out && it.duration - t < it.anim_out.duration) move(it.anim_out, (it.duration - t) / it.anim_out.duration);
  if (it.anim_loop) {
    const l = o.loop.find((x) => x.key === it.anim_loop!.type);
    if (l) add(at(l.poses, l.key.startsWith("drift") ? t / it.duration : (t / it.anim_loop.duration) % 1));
  }
  return out;
}

// ------------------------------------------------------------------ changing it: every function gives a new project and leaves the old one alone
export function change(doc: Doc, id: string, fn: (i: Item) => Item): Doc {
  return { ...doc, tracks: doc.tracks.map((t) => (t.items.some((i) => i.id === id) ? { ...t, items: t.items.map((i) => (i.id === id ? fn(i) : i)) } : t)) };
}

export function changeAll(doc: Doc, ids: Iterable<string>, fn: (i: Item) => Item): Doc {
  const set = new Set(ids);
  return { ...doc, tracks: doc.tracks.map((t) => (t.items.some((i) => set.has(i.id)) ? { ...t, items: t.items.map((i) => (set.has(i.id) ? fn(i) : i)) } : t)) };
}

export const sorted = (items: Item[]) => [...items].sort((a, b) => a.start - b.start);

/** Set something that can have keyframes: at ``t`` when it has some (or the diamond is on), else for the whole item. */
export function setValue(it: Item, prop: string, v: number, t: number, onlyKeys = false): Item {
  const frames = it.keyframes?.[prop];
  if (frames?.length || onlyKeys) {
    const at = round(clamp(t, 0, it.duration));
    const old = frames?.find((f) => Math.abs(f.t - at) < 0.02);
    const next = [...(frames ?? []).filter((f) => f !== old), { ...(old ?? { ease: "smooth" }), t: old?.t ?? at, v }].sort((a, b) => a.t - b.t);
    return { ...it, keyframes: { ...it.keyframes, [prop]: next } };
  }
  if (prop.startsWith("mask_")) return it.mask ? { ...it, mask: { ...it.mask, [prop.slice(5)]: v } } : it;
  if (["exposure", "contrast", "saturation", "temperature"].includes(prop)) return { ...it, colour: { ...it.colour, [prop]: v } };
  return { ...it, [prop]: v };
}

export function dropKey(it: Item, prop: string, t: number): Item {
  const frames = (it.keyframes?.[prop] ?? []).filter((f) => Math.abs(f.t - t) > 0.02);
  const keyframes = { ...it.keyframes };
  if (frames.length) keyframes[prop] = frames;
  else delete keyframes[prop];
  const out: Item = frames.length ? { ...it, keyframes } : { ...setValue({ ...it, keyframes: undefined }, prop, valueAt(OPTIONS, it, prop, t), t), keyframes };
  if (!Object.keys(keyframes).length) delete out.keyframes;
  return out;
}

const free = (t: Track, start: number, end: number, but: Set<string>) => !t.locked && t.items.every((i) => but.has(i.id) || endOf(i) <= start + 0.001 || i.start >= end - 0.001);

/** Put items in: on ``track`` when there is room, else on the next one with room, else on a new one. */
export function place(doc: Doc, items: Item[], trackId?: string): Doc {
  let out = doc;
  for (const it of items) {
    const kind = it.type === "audio" ? "audio" : "visual";
    if (doc.kind === "picture") {
      const last = out.tracks.findLast((t) => t.type === "visual" && !t.locked);
      out = last ? { ...out, tracks: out.tracks.map((t) => (t === last ? { ...t, items: [...t.items, it] } : t)) } : { ...out, tracks: [...out.tracks, { id: newId(), type: "visual", name: "Layers", items: [it] }] };
      continue;
    }
    const same = out.tracks.filter((t) => t.type === kind);
    const wish = same.findIndex((t) => t.id === trackId);
    const order = wish >= 0 ? same.slice(wish) : it.type === "video" ? same : [...same.slice(kind === "audio" ? 0 : Math.min(1, same.length))];
    const home = order.find((t) => free(t, it.start, endOf(it), new Set()));
    if (home) out = { ...out, tracks: out.tracks.map((t) => (t === home ? { ...t, items: sorted([...t.items, it]) } : t)) };
    else {
      const made: Track = { id: newId(), type: kind, name: "", items: [it] };
      const lastVisual = out.tracks.findLastIndex((t) => t.type === "visual");
      out = { ...out, tracks: kind === "audio" ? [...out.tracks, made] : [...out.tracks.slice(0, lastVisual + 1), made, ...out.tracks.slice(lastVisual + 1)] };
    }
  }
  return out;
}

/** Everything that belongs to these items: their groups too. */
export function together(doc: Doc, ids: Iterable<string>): string[] {
  const set = new Set(ids);
  const groups = new Set(allItems(doc).filter((i) => set.has(i.id) && i.group).map((i) => i.group));
  return allItems(doc).filter((i) => set.has(i.id) || (i.group && groups.has(i.group))).map((i) => i.id);
}

/** Move items by ``dt`` seconds, and the first of them to another track. */
export function moveItems(doc: Doc, ids: string[], dt: number, to?: { id: string; track: string }): Doc {
  const set = new Set(ids);
  const first = Math.min(...allItems(doc).filter((i) => set.has(i.id)).map((i) => i.start));
  const d = Math.max(-first, dt);
  let moved = changeAll(doc, ids, (i) => ({ ...i, start: round(i.start + d) }));
  if (to) {
    const it = find(moved, to.id), target = moved.tracks.find((t) => t.id === to.track);
    if (it && target && target.type === (it.type === "audio" ? "audio" : "visual") && !target.locked)
      moved = { ...moved, tracks: moved.tracks.map((t) => ({ ...t, items: t.id === target.id ? [...t.items.filter((i) => i.id !== it.id), it] : t.items.filter((i) => i.id !== it.id) })) };
  }
  return settle(moved, ids);
}

/** Nothing lies over something else on a track: what was moved goes to another track instead. */
export function settle(doc: Doc, ids: string[]): Doc {
  const set = new Set(ids);
  let out: Doc = { ...doc, tracks: doc.tracks.map((t) => ({ ...t, items: sorted(t.items) })) };
  const homeless: { it: Item; track: string }[] = [];
  out = { ...out, tracks: out.tracks.map((t) => ({ ...t, items: t.items.filter((i) => {
    if (!set.has(i.id)) return true;
    const clash = t.items.some((o) => o.id !== i.id && !set.has(o.id) && o.start < endOf(i) - 0.001 && endOf(o) > i.start + 0.001);
    if (clash) homeless.push({ it: i, track: t.id });
    return !clash;
  }) })) };
  for (const { it, track } of homeless) out = place(out, [it], track);
  return out;
}

export function split(doc: Doc, ids: string[], at: number): { doc: Doc; made: string[] } {
  const made: string[] = [];
  const set = new Set(ids);
  const groups = new Map<string, string>();
  const tracks = doc.tracks.map((t) => (t.locked ? t : { ...t, items: t.items.flatMap((i) => {
    if (!set.has(i.id) || at <= i.start + 0.02 || at >= endOf(i) - 0.02) return [i];
    const [a, b] = cutAt(i, at - i.start);
    if (i.group) {
      if (!groups.has(i.group)) groups.set(i.group, newId());
      b.group = groups.get(i.group);
    }
    made.push(b.id);
    return [a, b];
  }) }));
  return { doc: { ...doc, tracks }, made };
}

function cutAt(i: Item, d: number): [Item, Item] {
  const a: Item = { ...i, duration: round(d) }, b: Item = { ...i, id: newId(), start: round(i.start + d), duration: round(i.duration - d) };
  if (i.type === "video" || i.type === "audio") {
    if (i.speed_curve?.length) {  // each part keeps the speed it had there, evened out
      const part = (x: number, y: number) => { const s = Math.max(0.05, (played(i, y) - played(i, x)) / (y - x)); return { speed: round(s) }; };
      Object.assign(a, part(0, d)); Object.assign(b, part(d, i.duration));
      delete a.speed_curve; delete b.speed_curve;
    }
    if (!i.freeze) {
      if (i.reverse) a.in = round((i.in ?? 0) + played(i, i.duration) - played(i, d));
      else b.in = round((i.in ?? 0) + played(i, d));
    }
    a.fade_out = 0; b.fade_in = 0;
  }
  delete a.anim_out; delete b.anim_in; delete b.transition;
  if (i.keyframes) {
    const one = (from: number, to: number) => Object.fromEntries(Object.entries(i.keyframes!).map(([k, frames]) => {
      const inside = frames.filter((f) => f.t > from + 1e-3 && f.t < to - 1e-3).map((f) => ({ ...f, t: round(f.t - from) }));
      const edge = (t: number): Frame => ({ t: round(t - from), v: round(valueAt(OPTIONS, i, k, t), 5), ease: [...frames].reverse().find((f) => f.t <= t + 1e-3)?.ease ?? "smooth" });
      return [k, [edge(from), ...inside, edge(to)]];
    }));
    a.keyframes = one(0, d); b.keyframes = one(d, i.duration);
  }
  return [a, b];
}

/** The eases are needed when an item is cut in the middle of a movement. */
let OPTIONS: Options | null = null;
export const learn = (o: Options) => { OPTIONS = o; };

/** Take items out; with ``close`` everything after them moves up. */
export function removeItems(doc: Doc, ids: string[], close = false): Doc {
  const set = new Set(ids);
  const gone = allItems(doc).filter((i) => set.has(i.id));
  let out: Doc = { ...doc, tracks: doc.tracks.map((t) => (t.locked ? t : { ...t, items: t.items.filter((i) => !set.has(i.id)) })) };
  if (close && gone.length) out = closeGaps(out, gone.map((i) => [i.start, endOf(i)]));
  return out;
}

/** Take stretches of time out of the whole project: what lies in them goes, what comes after moves up. */
export function closeGaps(doc: Doc, spans: number[][]): Doc {
  const list = merge(spans).reverse();
  let out = doc;
  for (const [a, b] of list) {
    const over = allItems(out).filter((i) => i.start < b - 0.001 && endOf(i) > a + 0.001);
    out = { ...out, tracks: out.tracks.map((t) => ({ ...t, items: t.items.map((i) => (i.start >= b - 0.001 && !over.includes(i) ? { ...i, start: round(i.start - (b - a)) } : i)) })), markers: out.markers.map((m) => (m.t >= b ? { ...m, t: m.t - (b - a) } : m)) };
  }
  return settle(out, []);
}

const merge = (spans: number[][]) => {
  const out: number[][] = [];
  for (const [a, b] of [...spans].sort((x, y) => x[0] - y[0])) {
    const last = out[out.length - 1];
    if (last && a <= last[1] + 0.001) last[1] = Math.max(last[1], b);
    else out.push([a, b]);
  }
  return out;
};

/** Cut stretches (seconds of the timeline) out of everything, as "cut the pauses out" does. */
export function cutOut(doc: Doc, spans: number[][]): Doc {
  let out = doc;
  for (const [a, b] of merge(spans).reverse()) {
    if (b - a < 0.05) continue;
    // words, pictures and shapes over the cut stay one piece, only shorter
    const over = (i: Item) => i.type !== "video" && i.type !== "audio" && !(i.start >= a - 0.002 && endOf(i) <= b + 0.002) && i.start < b && endOf(i) > a;
    out = { ...out, tracks: out.tracks.map((t) => ({ ...t, items: t.items.map((i) => (over(i) ? { ...i, start: round(i.start > a ? b : i.start), duration: round(i.duration - (Math.min(b, endOf(i)) - Math.max(a, i.start))) } : i)) })) };
    const media = () => allItems(out).filter((i) => i.type === "video" || i.type === "audio").map((i) => i.id);
    out = split(out, media(), a).doc;
    out = split(out, media(), b).doc;
    const inside = allItems(out).filter((i) => i.start >= a - 0.002 && endOf(i) <= b + 0.002).map((i) => i.id);
    out = removeItems(out, inside);
    out = { ...out, tracks: out.tracks.map((t) => ({ ...t, items: t.items.map((i) => (i.start >= b - 0.002 ? { ...i, start: round(i.start - (b - a)) } : i)) })), markers: out.markers.map((m) => (m.t >= b ? { ...m, t: round(m.t - (b - a)) } : m)) };
  }
  return out;
}

/** Trim one end to ``to`` (seconds of the timeline). */
export function trim(it: Item, side: "start" | "end", to: number, room: number): Item {
  const least = 0.05;
  if (side === "end") {
    let d = Math.max(least, to - it.start);
    if ((it.type === "video" || it.type === "audio") && !it.freeze && !it.speed_curve) d = Math.min(d, Math.max(least, (it.reverse ? it.duration : (room - (it.in ?? 0)) / (it.speed ?? 1))));
    const out = { ...it, duration: round(d) };
    if (it.reverse && !it.freeze) out.in = round((it.in ?? 0) + (it.duration - d) * (it.speed ?? 1));
    return out;
  }
  let start = Math.min(to, endOf(it) - least);
  if ((it.type === "video" || it.type === "audio") && !it.freeze && !it.speed_curve && !it.reverse) start = Math.max(start, it.start - (it.in ?? 0) / (it.speed ?? 1));
  start = Math.max(0, start);
  const by = start - it.start;
  const out: Item = { ...it, start: round(start), duration: round(it.duration - by) };
  if ((it.type === "video" || it.type === "audio") && !it.freeze && !it.reverse) out.in = round(Math.max(0, (it.in ?? 0) + played(it, by)));
  if (it.keyframes) out.keyframes = Object.fromEntries(Object.entries(it.keyframes).map(([k, f]) => [k, f.map((x) => ({ ...x, t: round(Math.max(0, x.t - by)) }))]));
  return out;
}

export function setSpeed(it: Item, speed: number): Item {
  const out = { ...it, speed, duration: round(played(it, it.duration) / speed) };
  delete out.speed_curve;
  return out;
}

export function setCurve(it: Item, curve: number[][] | null): Item {
  const source = played(it, it.duration);
  if (!curve) { const out = { ...it, duration: round(source / (it.speed ?? 1)) }; delete out.speed_curve; return out; }
  let mean = 0;
  for (let i = 1; i < curve.length; i++) mean += ((curve[i][1] + curve[i - 1][1]) / 2) * (curve[i][0] - curve[i - 1][0]);
  return { ...it, speed_curve: curve, duration: round(source / Math.max(0.05, mean)) };
}

export function copyOf(items: Item[], at: number): Item[] {
  const first = Math.min(...items.map((i) => i.start));
  const groups = new Map<string, string>();
  return items.map((i) => {
    if (i.group && !groups.has(i.group)) groups.set(i.group, newId());
    return { ...structuredClone(i), id: newId(), start: round(i.start - first + at), ...(i.group ? { group: groups.get(i.group) } : {}) };
  });
}

/** The things "Copy the look" takes over to other items. */
const LOOK = ["colour", "effects", "shadow", "outline", "anim_in", "anim_out", "anim_loop", "blend", "mask", "radius", "chroma", "font", "fill", "stroke", "glow", "depth", "box", "accent", "caps", "underline", "italic", "spacing", "line", "size", "align"] as const;
export function lookOf(from: Item, to: Item): Item {
  const out: any = { ...to };
  for (const k of LOOK) {
    const text = ["font", "fill", "stroke", "glow", "depth", "box", "accent", "caps", "underline", "italic", "spacing", "line", "size", "align"].includes(k);
    if (text && from.type !== to.type) continue;
    if (from[k] === undefined) delete out[k];
    else out[k] = structuredClone(from[k]);
  }
  return out;
}

/** Words as caption cards of a few words each. */
export function cards(words: { text: string; start: number; end: number }[], most: number): { text: string; start: number; end: number }[] {
  const out: { text: string; start: number; end: number; n: number }[] = [];
  for (const w of words) {
    const last = out[out.length - 1];
    if (last && last.n < most && w.start - last.end < 0.5 && !/[.!?…।]$/.test(last.text)) { last.text += ` ${w.text}`; last.end = w.end; last.n++; }
    else out.push({ ...w, n: 1 });
  }
  out.forEach((c, i) => { const next = out[i + 1]; c.end = Math.min(c.end + 0.25, next ? next.start : Infinity); });
  return out.map(({ text, start, end }) => ({ text, start: round(start, 3), end: round(Math.max(end, start + 0.1), 3) }));
}
