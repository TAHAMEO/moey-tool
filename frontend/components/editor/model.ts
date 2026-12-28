// The project of the editor: the same format as backend/clipforge/studio/document.py, and everything that can be done to it.

export type Frame = { t: number; v: number; ease: string; curve?: number[] };
export type Inside = { asset: string; type: "image" | "video"; x: number; y: number; zoom: number };
export type Paint = { colour: string; gradient?: string[]; angle?: number };
export type Move = { type: string; duration: number };
export type Stroke = { points: number[][]; size: number; soft: number; colour: string; opacity: number; erase: boolean };
export type Mask = { shape: string; x: number; y: number; w: number; h: number; rotate: number; feather: number; radius: number; invert: boolean; strokes?: Stroke[]; rings?: number[][][] };
export type Colour = Record<string, any>;
export type Sound = { denoise?: number; bass?: number; mid?: number; treble?: number; pitch?: number; echo?: number; reverb?: number; compress?: number; pan?: number; voice?: string; enhance?: boolean; duck?: boolean; keep_pitch?: boolean };
export type ItemType = "video" | "image" | "text" | "shape" | "draw" | "adjust" | "audio";

export type Item = {
  id: string; type: ItemType; start: number; duration: number; name?: string; group?: string; hidden?: boolean; locked?: boolean;
  asset?: string; in?: number; speed?: number; speed_curve?: number[][]; volume?: number; fade_in?: number; fade_out?: number; reverse?: boolean; muted?: boolean; freeze?: boolean; stabilise?: number; /** Slow motion: "blend"/"flow"; a shape of your own: round. */ smooth?: string | boolean; sound?: Sound;
  x?: number; y?: number; scale?: number; rotate?: number; opacity?: number; blend?: string; stretch_x?: number; stretch_y?: number; flip_h?: boolean; flip_v?: boolean;
  mask?: Mask; colour?: Colour; effects?: { type: string; amount: number; colour?: string }[];
  shadow?: { colour: string; opacity: number; blur: number; x: number; y: number }; outline?: { colour: string; width: number };
  anim_in?: Move; anim_out?: Move; anim_loop?: Move; transition?: Move; keyframes?: Record<string, Frame[]>;
  fit?: string; crop?: { l: number; t: number; r: number; b: number }; corners?: number[][]; cutout?: string; chroma?: { colour: string; similar: number; smooth: number; spill: number }; radius?: number;
  retouch?: { kind: string; points: number[][]; size: number; amount: number; soft: number; from?: number[] }[];
  matte?: { asset: string; start: number; end: number; exact?: boolean }; behind?: { blur: number; what: string }; skin?: number; said?: number[]; lit?: string;
  text?: string; font?: string; size?: number; fill?: Paint; accent?: string; align?: string; width?: number; line?: number; spacing?: number; caps?: boolean; underline?: boolean; italic?: boolean; curve?: number;
  stroke?: { colour: string; width: number }; glow?: { colour: string; amount: number }; depth?: { colour: string; amount: number; angle: number };
  box?: { fill: Paint; opacity: number; pad: number; radius: number; each_line: boolean; slant: number };
  inside?: Inside;
  shape?: string; w?: number; h?: number; filled?: boolean; thick?: number; strokes?: Stroke[];
  /** A shape of your own (0.12.0): its lines in its own box; round corners; a line instead of an area. */
  rings?: number[][][]; open?: boolean;
  /** Made of several things that can be taken apart again; the words of a Photoshop layer. */
  joined?: boolean; letters?: Partial<Item>;
};
export type Track = { id: string; type: "visual" | "audio"; name: string; items: Item[]; hidden?: boolean; muted?: boolean; locked?: boolean };
export type Doc = {
  v: number; kind: "video" | "picture"; w: number; h: number; fps: number; background: Paint & { type: string; blur: number }; tracks: Track[];
  markers: { t: number; label: string; colour: string }[]; master: { volume: number; even: boolean };
};

type Choice = { key: string; label: string; group?: string };
export type Design = { key: string; label: string; group: string; about: string; wants: string; words: [string, string]; fields: { key: string; label: string; example: string; lines: boolean }[] };
export type Options = {
  blends: Choice[]; eases: { key: string; label: string; points: number[] }[]; masks: Choice[]; shapes: Choice[]; fits: Choice[]; voices: Choice[]; retouch: Choice[];
  speeds: { key: string; label: string; curve: number[][] }[]; keyed: Record<string, [number, number]>; effects: Choice[]; transitions: Choice[];
  in: { key: string; label: string; words: boolean; poses: Record<string, number>[] }[]; loop: { key: string; label: string; poses: Record<string, number>[] }[];
  sliders: { key: string; label: string; group: string; min: number; max: number }[]; looks: { key: string; label: string; group: string; settings: Colour }[];
  colours: string[]; wheels: string[]; curves: string[]; designs: Design[]; sizes: { key: string; w: number; h: number }[];
  lit: Choice[]; formats: { key: string; label: string; picture: boolean }[]; sides: { key: number; label: string }[]; languages: Choice[];
  qualities: Choice[]; icons: { asset: string; label: string }[]; backgrounds: { asset: string; label: string }[]; loops: { asset: string; label: string }[]; sounds: { asset: string; label: string }[];
  music: { asset: string; label: string; about: string }[]; fonts: { key: string; label: string; own: boolean }[];
};
export type About = { asset: string; type: "video" | "image" | "audio"; width: number; height: number; duration: number; has_audio: boolean; ready: boolean };
export type Project = { id: string; kind: "video" | "picture"; title: string; revision: number; clip_id: string | null; cover: string | null; width: number; height: number; preview_url: string | null; result_url: string | null; updated_at: string; duration: number; doc?: Doc };

export const newId = () => Array.from(crypto.getRandomValues(new Uint8Array(5)), (b) => b.toString(16).padStart(2, "0")).join("");
export const clamp = (v: number, lo: number, hi: number) => Math.max(lo, Math.min(hi, v));
export const round_ = (v: number) => Math.round(v * 1e6) / 1e6;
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
  let out = doc, main = trackId;
  for (const it of items) {
    const kind = it.type === "audio" ? "audio" : "visual";
    if (doc.kind === "picture") {
      const last = out.tracks.findLast((t) => t.type === "visual" && !t.locked);
      out = last ? { ...out, tracks: out.tracks.map((t) => (t === last ? { ...t, items: [...t.items, it] } : t)) } : { ...out, tracks: [...out.tracks, { id: newId(), type: "visual", name: "Layers", items: [it] }] };
      continue;
    }
    const same = out.tracks.filter((t) => t.type === kind);
    const wish = same.findIndex((t) => t.id === main);
    const order = wish >= 0 ? same.slice(wish) : it.type === "video" ? same : [...same.slice(kind === "audio" ? 0 : Math.min(1, same.length))];
    const home = order.find((t) => free(t, it.start, endOf(it), new Set()));
    if (home) out = { ...out, tracks: out.tracks.map((t) => (t === home ? { ...t, items: sorted([...t.items, it]) } : t)) };
    else {
      const first = kind === "visual" && !same.length && (it.type === "video" || it.type === "image");  // the first track is the video itself: what follows joins it
      const made: Track = { id: newId(), type: kind, name: first ? "Video" : "", items: [it] };
      if (first) main = made.id;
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
  if (i.said) b.said = i.said.map((t) => round(t - d));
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

/** Take clips off the main track and let the rest move up, as people expect who don't think in tracks: words and sounds that belong to a clip
 *  go with it, what comes later moves along, and music plays on. */
export function pullOut(doc: Doc, ids: string[]): Doc {
  const set = new Set(ids), main = mainTrack(doc);
  const gone = main?.items.filter((i) => set.has(i.id)) ?? [];
  let out = removeItems(doc, ids);
  for (const g of [...gone].sort((a, b) => b.start - a.start)) {
    const a = g.start, b = endOf(g), by = b - a;
    out = { ...out, tracks: out.tracks.map((t) => (t.locked ? t : { ...t, items: t.items.filter((i) => t.id === main!.id || /^music:/.test(i.asset ?? "") || i.start < a - 0.01 || endOf(i) > b + 0.01).map((i) => (i.start >= b - 0.01 ? { ...i, start: Math.max(0, i.start - by) } : i)) })) };
  }
  return out;
}
/** The track on which the videos stand one after the other. */
export const mainTrack = (doc: Doc) => doc.tracks.find((t) => t.type === "visual" && t.items.some((i) => i.type === "video" || i.type === "image"));

/** Put something behind an item, for as long as it is there; what was put there before goes. */
export function beneath(doc: Doc, id: string, made: Item | null): Doc {
  const it = find(doc, id), rest = doc.tracks.filter((t) => t.name !== "Behind" || t.items.some((i) => i.id === id));
  if (!it || !made) return { ...doc, tracks: rest };
  const n = rest.findIndex((t) => t.items.some((i) => i.id === id));
  return { ...doc, tracks: [...rest.slice(0, n), { id: newId(), type: "visual" as const, name: "Behind", items: [{ ...made, start: it.start, duration: it.duration }] }, ...rest.slice(n)] };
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
    out = { ...out, tracks: out.tracks.map((t) => ({ ...t, items: t.items.map((i) => (over(i) ? { ...i, ...without(i, a, b), start: round(i.start > a ? b : i.start), duration: round(i.duration - (Math.min(b, endOf(i)) - Math.max(a, i.start))) } : i)).filter((i) => i.type !== "text" || !i.said || i.text) })) };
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
  const out: Item = { ...it, start: round(start), duration: round(it.duration - by), ...(it.said ? { said: it.said.map((t) => round(t - by)) } : {}) };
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

/** A finished piece (a ready-made intro, a quiz…) goes in at the cut next to ``t``: what comes later moves along, what goes on over the cut
 *  (music, a logo) stays. Its layers lie on tracks that are free there, in their order. */
export function insertPiece(doc: Doc, piece: Doc, t: number): { doc: Doc; at: number; length: number; ids: string[] } {
  const long = lengthOf(piece), main = doc.tracks.find((x) => x.type === "visual" && x.items.length);
  const cuts = [0, ...(main?.items.flatMap((i) => [i.start, endOf(i)]) ?? [])];
  const at = cuts.reduce((a, b) => (Math.abs(b - t) < Math.abs(a - t) ? b : a));
  const tracks: Track[] = doc.tracks.map((x) => ({ ...x, items: x.locked ? x.items : x.items.map((i) => (i.start >= at - 0.01 ? { ...i, start: round(i.start + long) } : i)) }));
  const end = at + long, ids: string[] = [], groups = new Map<string, string>();
  const own = (i: Item): Item => { const id = newId(); ids.push(id); if (i.group && !groups.has(i.group)) groups.set(i.group, newId()); return { ...structuredClone(i), id, start: round(i.start + at), ...(i.group ? { group: groups.get(i.group) } : {}) }; };
  const over = (x: Track) => x.items.some((i) => i.start < end - 0.01 && endOf(i) > at + 0.01);
  const sings = tracks.some((x) => x.type === "audio" && over(x));  // there is music already: a second song over it would be noise
  let visual = tracks.findLastIndex((x) => x.type === "visual" && over(x)) + 1, audio = 0;
  for (const p of piece.tracks) {
    if (!p.items.length || (sings && p.name === "Music")) continue;
    const from = p.type === "visual" ? visual : audio;
    let k = tracks.findIndex((x, n) => n >= from && x.type === p.type && !x.locked && !x.hidden && !x.muted && !over(x));
    if (k < 0) {
      k = p.type === "visual" ? tracks.findLastIndex((x) => x.type === "visual") + 1 : tracks.length;
      tracks.splice(k, 0, { id: newId(), type: p.type, name: p.name, items: [] });
    }
    tracks[k] = { ...tracks[k], items: sorted([...tracks[k].items, ...p.items.map(own)]) };
    if (p.type === "visual") visual = k + 1; else audio = k + 1;
  }
  return { doc: { ...doc, tracks }, at, length: long, ids };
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

/** Words as caption cards of a few words each; ``said``: when each word begins, seconds into its card. */
export function cards(words: Word[], most: number): { text: string; start: number; end: number; said: number[] }[] {
  const out: { text: string; start: number; end: number; at: number[] }[] = [];
  const single = words.flatMap((w) => { const parts = w.text.split(/\s+/).filter(Boolean); return parts.map((text, k) => ({ text, start: w.start + ((w.end - w.start) * k) / parts.length, end: w.start + ((w.end - w.start) * (k + 1)) / parts.length })); });
  for (const w of single) {
    const last = out[out.length - 1], text = w.text;
    if (last && last.at.length < most && w.start - last.end < 0.5 && !/[.!?…।]$/.test(last.text)) { last.text += ` ${text}`; last.end = w.end; last.at.push(w.start); }
    else out.push({ text, start: w.start, end: w.end, at: [w.start] });
  }
  out.forEach((c, i) => { const next = out[i + 1]; c.end = Math.min(c.end + 0.25, next ? next.start : Infinity); });
  return out.map(({ text, start, end, at }) => ({ text, start: round(start, 3), end: round(Math.max(end, start + 0.1), 3), said: at.map((t) => round(Math.max(0, t - start), 3)) }));
}

/** A caption over a cut: the words that were said in the cut go, the others keep their moment. */
function without(i: Item, a: number, b: number): Partial<Item> {
  if (!i.said || !i.text) return {};
  const parts = i.text.split(/(\s+)/), start = i.start > a ? a : i.start, said: number[] = [];
  let n = 0, text = "";
  if (parts.filter((p) => p.trim()).length !== i.said.length) return { said: i.said.map((t) => round((i.start + t >= b ? i.start + t - (b - a) : Math.min(i.start + t, a)) - start)) };
  for (const p of parts) {
    if (!p.trim()) { if (text && !/\s$/.test(text)) text += p; continue; }
    const t = i.start + i.said[n++];
    if (t >= a - 0.02 && t < b - 0.02) continue;
    text += p;
    said.push(round((t >= b - 0.02 ? t - (b - a) : t) - start));
  }
  return { text: text.trim(), said };
}

// ------------------------------------------------------------------ what is said (0.11.0): the words of the files, seen on the timeline
export type Word = { text: string; start: number; end: number };
export type Heard = Word & { item: string; n: number };

/** A second of an item's file as a second of the timeline. */
export function onTimeline(i: Item, s: number): number {
  let lo = 0, hi = i.duration;
  for (let n = 0; n < 40; n++) { const mid = (lo + hi) / 2; if ((i.in ?? 0) + played(i, mid) < s) lo = mid; else hi = mid; }
  return i.start + (lo + hi) / 2;
}

/** The words as they are heard now, after every cut. ``n`` counts the words of the file. */
export function heard(items: Item[], known: (asset: string) => Word[] | undefined): Heard[] {
  const out: Heard[] = [];
  for (const i of items) {
    const a = i.in ?? 0, b = a + played(i, i.duration);
    known(i.asset!)?.forEach((w, n) => {
      const mid = (w.start + w.end) / 2;
      if (mid < a || mid >= b) return;
      out.push({ text: w.text, item: i.id, n, start: onTimeline(i, Math.max(a, w.start)), end: onTimeline(i, Math.min(b, w.end)) });
    });
  }
  return out.sort((x, y) => x.start - y.start);
}

/** The stretches to cut so that these words (numbers in ``all``) are gone and nothing of the others is. */
export function wordSpans(all: Heard[], gone: Iterable<number>): number[][] {
  const set = new Set(gone), out: number[][] = [];
  for (let i = 0; i < all.length; i++) {
    if (!set.has(i)) continue;
    let k = i;
    while (set.has(k + 1)) k++;
    const before = all[i - 1], next = all[k + 1], a = Math.max(before ? before.end : 0, all[i].start - 0.06), end = all[k].end;
    out.push([Math.min(a, all[i].start), next ? Math.max(Math.min(end, next.start), Math.min(next.start - 0.03, end + 0.25)) : end + 0.1]);
    i = k;
  }
  return out;
}

export function captionItems(words: Word[], most: number, look: Partial<Item>): Item[] {
  return cards(words, most).map((c) => ({ id: newId(), type: "text", x: 0.5, y: 0.74, scale: 1, rotate: 0, opacity: 1, blend: "normal", font: "montserrat", size: 0.045, fill: { colour: "#FFFFFF" }, accent: "#FFD400", align: "center", width: 0.86, line: 1.05, spacing: 0, stroke: { colour: "#000000", width: 0.12 }, group: "captions",
    ...structuredClone(look), text: c.text, said: c.said, start: c.start, duration: round(c.end - c.start, 3) }) as Item);
}
export const withCaptions = (doc: Doc, items: Item[]): Doc => ({ ...doc, tracks: [...doc.tracks.filter((t) => t.name !== "Captions"), { id: newId(), type: "visual" as const, name: "Captions", items }].sort((a, b) => (a.type === b.type ? 0 : a.type === "audio" ? 1 : -1)) });

// subtitle files: they are read and written here, nothing has to be uploaded
const stamp = (t: number, mark: string) => { const ms = Math.round(Math.max(0, t) * 1000), p = (v: number, n = 2) => String(v).padStart(n, "0"); return `${p(Math.floor(ms / 3600000))}:${p(Math.floor(ms / 60000) % 60)}:${p(Math.floor(ms / 1000) % 60)}${mark}${p(ms % 1000, 3)}`; };
export const toSrt = (items: Item[], vtt = false) => (vtt ? "WEBVTT\n\n" : "") + sorted(items).map((i, n) => `${n + 1}\n${stamp(i.start, vtt ? "." : ",")} --> ${stamp(endOf(i), vtt ? "." : ",")}\n${(i.text ?? "").replaceAll("*", "")}\n`).join("\n");
export function fromSrt(text: string): Word[] {
  const at = (s: string) => { const m = /(?:(\d+):)?(\d+):(\d+)[.,](\d+)/.exec(s); return m ? Number(m[1] ?? 0) * 3600 + Number(m[2]) * 60 + Number(m[3]) + Number(`0.${m[4]}`) : NaN; };
  return text.replace(/^\ufeff/, "").replace(/\r/g, "").split(/\n\s*\n/).flatMap((block) => {
    const lines = block.split("\n"), n = lines.findIndex((l) => l.includes("-->"));
    if (n < 0) return [];
    const [a, b] = lines[n].split("-->").map(at), words = lines.slice(n + 1).join("\n").replace(/<[^>]*>|\{\\[^}]*\}/g, "").trim();
    return words && b > a ? [{ text: words, start: a, end: b }] : [];
  });
}

/** Words spread over a card when nobody knows when each was said. */
export const spread = (text: string, seconds: number): number[] => { const w = text.split(/\s+/).filter(Boolean), all = w.reduce((s, x) => s + x.length + 1, 0); let at = 0; return w.map((x) => { const t = (at / Math.max(1, all)) * seconds * 0.92; at += x.length + 1; return round(t, 3); }); };

// ------------------------------------------------------------------ moving inside a cut, as in Premiere
type Room = (asset?: string) => number;
const media = (i: Item) => i.type === "video" || i.type === "audio";
/** Slip: other seconds of the file in the same place. */
export function slip(it: Item, dt: number, room: number): Item {
  if (!media(it) || it.freeze) return it;
  return { ...it, in: round(clamp((it.in ?? 0) - dt * (it.speed ?? 1), 0, Math.max(0, room - played(it, it.duration)))) };
}
/** Roll: the cut between two items moves, everything else stays. */
export function roll(doc: Doc, left: Item, right: Item, to: number, room: Room): Doc {
  const a = trim(left, "end", to, room(left.asset)), b = trim(right, "start", Math.min(endOf(a), endOf(right) - 0.05), room(right.asset)), at = b.start;
  return change(change(doc, left.id, () => trim(left, "end", at, room(left.asset))), right.id, () => b);
}
/** Slide: an item moves between its neighbours, which give way or fill up. */
export function slide(doc: Doc, it: Item, dt: number, room: Room): Doc {
  const items = trackOf(doc, it.id)?.items ?? [], left = items.find((i) => Math.abs(endOf(i) - it.start) < 0.02), right = items.find((i) => Math.abs(i.start - endOf(it)) < 0.02);
  let d = dt;
  if (left) d = endOf(trim(left, "end", it.start + d, room(left.asset))) - it.start;
  if (right) d = trim(right, "start", endOf(it) + d, room(right.asset)).start - endOf(it);
  d = Math.max(d, left ? left.start + 0.05 - it.start : -it.start);
  let out = change(doc, it.id, (i) => ({ ...i, start: round(it.start + d) }));
  if (left) out = change(out, left.id, () => trim(left, "end", it.start + d, room(left.asset)));
  if (right) out = change(out, right.id, () => trim(right, "start", endOf(it) + d, room(right.asset)));
  return out;
}

// ------------------------------------------------------------------ one click (0.11.0)
/** Items onto a track of their own right above another item (in a picture: right above it in the same pile). */
export function above(doc: Doc, id: string, items: Item[]): Doc {
  const out = over(doc, id, items);
  return items.some((i) => i.asset) ? coversOnTop(out) : out;
}

const isCover = (i: Item) => i.type === "adjust" && /^Hidden face/.test(i.name ?? "");
/** Faces that were hidden stay hidden: no copy of the same video or photo ("behind the person", a part on its own layer) may lie over the cover. */
export function coversOnTop(doc: Doc): Doc {
  const all = doc.tracks.filter((t) => t.type === "visual").flatMap((t) => t.items), covers = all.filter(isCover);
  if (!covers.length) return doc;
  const meets = (i: Item) => doc.kind === "picture" || covers.some((c) => c.start < endOf(i) && endOf(c) > i.start);
  const shown = all.map((i, n) => ({ i, n })).filter(({ i }) => (i.type === "video" || i.type === "image") && i.asset && meets(i)), end = Math.max(...covers.map((c) => all.indexOf(c))), first = Math.min(...covers.map((c) => all.indexOf(c)));
  const under_ = new Set(shown.filter(({ n }) => n < end).map(({ i }) => i.asset)), last = shown.filter(({ i }) => under_.has(i.asset)).at(-1);
  if (!last || last.n < first) return doc;
  const bare = { ...doc, tracks: doc.tracks.map((t) => (t.items.some(isCover) ? { ...t, items: t.items.filter((i) => !isCover(i)) } : t)).filter((t, n) => t.items.length || !doc.tracks[n].items.length) };
  return over(bare, last.i.id, covers);
}

/** New covers for these items: they take the place of older ones there, and lie over every copy of the same file. */
export function coverFaces(doc: Doc, ids: string[], covers: Item[]): Doc {
  const on = ids.flatMap((id) => find(doc, id) ?? []), old = (c: Item) => isCover(c) && (doc.kind === "picture" || on.some((i) => c.start + c.duration / 2 > i.start && c.start + c.duration / 2 < endOf(i)));
  const bare = { ...doc, tracks: doc.tracks.map((t) => (t.items.some(old) ? { ...t, items: t.items.filter((i) => !old(i)) } : t)).filter((t, n) => t.items.length || !doc.tracks[n].items.length) };
  return covers.length && on.length ? coversOnTop(over(bare, on[on.length - 1].id, covers)) : bare;
}

function over(doc: Doc, id: string, items: Item[]): Doc {
  const n = doc.tracks.findIndex((t) => t.items.some((i) => i.id === id));
  if (n < 0) return place(doc, items);
  if (doc.kind === "picture") return { ...doc, tracks: doc.tracks.map((t, k) => { if (k !== n) return t; const at = t.items.findIndex((i) => i.id === id) + 1; return { ...t, items: [...t.items.slice(0, at), ...items, ...t.items.slice(at)] }; }) };
  const rows: Item[][] = [];
  for (const it of sorted(items)) { const row = rows.find((r) => endOf(r[r.length - 1]) <= it.start + 0.001); if (row) row.push(it); else rows.push([it]); }
  return { ...doc, tracks: [...doc.tracks.slice(0, n + 1), ...rows.map((r) => ({ id: newId(), type: "visual" as const, name: "", items: r })), ...doc.tracks.slice(n + 1)] };
}

/** What lies under an item at a moment: the photo or video people see there. */
export function under(doc: Doc, it: Item, t: number): Item | undefined {
  const all = doc.tracks.filter((x) => x.type === "visual" && !x.hidden).flatMap((x) => x.items), n = all.findIndex((i) => i.id === it.id);
  return all.slice(0, n < 0 ? all.length : n).findLast((i) => (i.type === "video" || i.type === "image") && !i.hidden && !/^icon:/.test(i.asset ?? "") && (doc.kind === "picture" || (t >= i.start - 0.001 && t < endOf(i))));
}

/** Words behind the person: the person once more, cut out, in front of them. */
export function behindThem(doc: Doc, id: string, t: number): { doc: Doc; made: string } | null {
  const it = find(doc, id);
  if (!it || !under(doc, it, t)) return null;
  const front = (base: Item, from: number, to: number) => {
    let one: Item = { ...structuredClone(base), id: newId(), name: "In front of the words" };
    if (doc.kind === "video") { one = trim(trim(one, "start", from, 1e9), "end", to, 1e9); one.start = round(from); }
    if (one.type === "video") one.muted = true;
    delete one.group; delete one.transition; delete one.behind; delete one.anim_in; delete one.anim_out;
    one.cutout = base.matte || base.type === "image" ? "object" : "person";
    return one;
  };
  if (doc.kind === "picture") { const one = front(under(doc, it, t)!, 0, 0); return { doc: above(doc, id, [one]), made: one.id }; }
  // one for every piece the words run over
  const edges = [...new Set([it.start, endOf(it), ...doc.tracks.filter((x) => x.type === "visual").flatMap((x) => x.items.flatMap((i) => [i.start, endOf(i)]))])].filter((x) => x >= it.start && x <= endOf(it)).sort((a, b) => a - b), pieces: [Item, number, number][] = [];
  for (let n = 1; n < edges.length; n++) {
    const [a, b] = [edges[n - 1], edges[n]], base = b - a > 0.02 ? under(doc, it, (a + b) / 2) : undefined, last = pieces.at(-1);
    if (base) { if (last && last[0] === base && Math.abs(last[2] - a) < 0.03) last[2] = b; else pieces.push([base, a, b]); }
  }
  const all = pieces.map(([base, a, b]) => front(base, a, b));
  return all.length ? { doc: above(doc, id, all), made: (all.find((i) => t >= i.start && t < endOf(i)) ?? all[0]).id } : null;
}

/** Closer and back again at every new sentence, as good editors do with somebody who talks. */
export function autoZoom(it: Item, words: Heard[]): Item {
  const starts: number[] = [];
  words.filter((w) => w.item === it.id).forEach((w, n, all) => { const last = all[n - 1]; if (!last || /[.!?…।]$/.test(last.text) || w.start - last.end > 0.45) starts.push(w.start - it.start); });
  if (starts.length < 2) for (let t = 4, n = 0; t < it.duration - 1.5; t += 4, n++) starts.push(t);
  const at = starts.filter((t) => t > 0.8 && t < it.duration - 0.6).reduce<number[]>((l, t) => (t - (l[l.length - 1] ?? 0) >= 2.2 ? [...l, t] : l), []);
  const rest = it.scale ?? 1, frames: Frame[] = [{ t: 0, v: rest, ease: "hold" }];
  at.forEach((t, n) => { const last = frames[frames.length - 1].v, v = n % 2 ? rest : round(rest * 1.16); frames.push({ t: round(t), v: last, ease: "out" }, { t: round(t + 0.12), v, ease: "hold" }); });
  return { ...it, keyframes: { ...it.keyframes, scale: frames } };
}

/** Every cut of these items on a beat: each gets a little shorter, and the next moves up. */
export function onBeats(doc: Doc, ids: string[], beats: number[]): Doc {
  const set = new Set(ids);
  return { ...doc, tracks: doc.tracks.map((t) => {
    if (!t.items.some((i) => set.has(i.id)) || t.type !== "visual") return t;
    let shift = 0;
    const items = sorted(t.items).map((i) => {
      const start = round(i.start + shift);
      if (!set.has(i.id)) return { ...i, start };
      const goal = beats.findLast((b) => b <= start + i.duration + 0.02 && b >= start + 0.3);
      if (goal === undefined) return { ...i, start };
      const next = trim({ ...i, start }, "end", goal, 1e9);
      shift += next.duration - i.duration;
      return next;
    });
    return { ...t, items };
  }) };
}

/** Several cameras: from ``t`` to the next cut this one is seen. All of them lie over each other, in the same group. */
export function camera(doc: Doc, n: number, t: number): Doc {
  const cams = doc.tracks.filter((x) => /^Camera \d$/.test(x.name));
  const ids = cams.flatMap((c) => c.items.filter((i) => t > i.start + 0.02 && t < endOf(i) - 0.02).map((i) => i.id));
  const out = split(doc, ids, t).doc;
  return { ...out, tracks: out.tracks.map((x) => { const m = /^Camera (\d)$/.exec(x.name); return m ? { ...x, items: x.items.map((i) => { if (!(t >= i.start - 0.001 && t < endOf(i))) return i; const o = { ...i }; if (Number(m[1]) === n) delete o.hidden; else o.hidden = true; return o; }) } : x; }) };
}

// ------------------------------------------------------------------ shapes of your own
/** Points on the picture (shares of it) as a shape. */
export function drawn(points: number[][], more: Partial<Item>): Partial<Item> & { type: "shape" } {
  const xs = points.map((p) => p[0]), ys = points.map((p) => p[1]), x0 = Math.min(...xs), y0 = Math.min(...ys), w = Math.max(0.002, Math.max(...xs) - x0), h = Math.max(0.002, Math.max(...ys) - y0);
  return { shape: "free", name: more.open ? "My line" : "My shape", x: round(x0 + w / 2), y: round(y0 + h / 2), w: round(w), h: round(h), rings: [points.map(([x, y]) => [round((x - x0) / w, 5), round((y - y0) / h, 5)])], ...more, type: "shape" };
}
/** One point of a shape put somewhere else (in shares of its box): the box follows, everything else stays where it is. */
export function bent(doc: Doc, it: Item, ring: number, n: number, to: number[]): Item {
  const rings = it.rings!.map((r, a) => (a === ring ? r.map((p, b) => (b === n ? to : p)) : r)), all = rings.flat();
  const x0 = Math.min(...all.map((p) => p[0])), y0 = Math.min(...all.map((p) => p[1])), w = Math.max(1e-3, Math.max(...all.map((p) => p[0])) - x0), h = Math.max(1e-3, Math.max(...all.map((p) => p[1])) - y0);
  const k = it.scale ?? 1, a = ((it.rotate ?? 0) * Math.PI) / 180;
  const dx = (x0 + w / 2 - 0.5) * it.w! * doc.w * k * (it.stretch_x ?? 1) * (it.flip_h ? -1 : 1), dy = (y0 + h / 2 - 0.5) * it.h! * doc.h * k * (it.stretch_y ?? 1) * (it.flip_v ? -1 : 1);
  return { ...it, w: round(it.w! * w, 6), h: round(it.h! * h, 6), x: round((it.x ?? 0.5) + (dx * Math.cos(a) - dy * Math.sin(a)) / doc.w, 6), y: round((it.y ?? 0.5) + (dx * Math.sin(a) + dy * Math.cos(a)) / doc.h, 6),
    rings: rings.map((r) => r.map((p) => [round((p[0] - x0) / w, 5), round((p[1] - y0) / h, 5)])) };
}

// ------------------------------------------------------------------ several things as one
/** ``made`` in the place of what it was made of: on the track of the lowest of them. */
export function joinedIn(doc: Doc, ids: string[], made: Item): Doc {
  const set = new Set(ids), kind = made.type === "audio" ? "audio" : "visual", home = doc.tracks.find((t) => t.type === kind && t.items.some((i) => set.has(i.id)));
  const at = home?.items.findIndex((i) => set.has(i.id)) ?? 0, before = home?.items.slice(0, at).length ?? 0;
  const less: Doc = { ...doc, tracks: doc.tracks.map((t) => ({ ...t, items: t.items.filter((i) => !set.has(i.id)) })) };
  if (doc.kind === "picture") return { ...less, tracks: less.tracks.map((t) => (t.id === home?.id ? { ...t, items: [...t.items.slice(0, before), made, ...t.items.slice(before)] } : t)) };
  const placed = place(less, [made], home?.id);
  return { ...placed, tracks: placed.tracks.filter((t) => t.items.length || t.type === "audio" || !doc.tracks.find((x) => x.id === t.id)?.items.length) };
}
/** The things a joined clip was made of, back in its place. */
export function apartIn(doc: Doc, it: Item, tracks: Track[]): { doc: Doc; ids: string[] } {
  const by = it.start - (it.in ?? 0), names = new Map<string, string>(), ids: string[] = [], home = trackOf(doc, it.id)!, n = doc.tracks.indexOf(home);
  const own = (i: Item): Item => { const id = newId(); ids.push(id); if (i.group && !names.has(i.group)) names.set(i.group, ["captions", "cameras", "original"].includes(i.group) ? i.group : newId()); return { ...i, id, start: doc.kind === "picture" ? 0 : round(Math.max(0, i.start + by)), ...(i.group ? { group: names.get(i.group) } : {}) }; };
  if (doc.kind === "picture") {
    const back = tracks.flatMap((t) => t.items.map(own));
    return { ids, doc: { ...doc, tracks: doc.tracks.map((t) => (t === home ? { ...t, items: t.items.flatMap((i) => (i.id === it.id ? back : [i])) } : t)) } };
  }
  const less = doc.tracks.map((t) => (t === home ? { ...t, items: t.items.filter((i) => i.id !== it.id) } : t)), seen = tracks.filter((t) => t.type === "visual").map((t) => ({ ...t, id: newId(), items: t.items.map(own) })), heard_ = tracks.filter((t) => t.type === "audio").map((t) => ({ ...t, id: newId(), items: t.items.map(own) }));
  const [first, ...rest] = seen, fits = first && home.type === "visual" && first.items.every((i) => less[n].items.every((o) => o.start >= endOf(i) - 0.001 || endOf(o) <= i.start + 0.001));
  const base = less.map((t, k) => (k === n && fits ? { ...t, items: sorted([...t.items, ...first.items]) } : t));
  base.splice(n + 1, 0, ...(fits ? rest : seen));
  return { ids, doc: { ...doc, tracks: [...base.filter((t) => t.items.length || (t.id !== home.id && !(t.type === "audio" && heard_.length))), ...heard_] } };
}
