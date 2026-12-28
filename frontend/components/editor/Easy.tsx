"use client";

// The simple view (0.11.0): what is chosen, and big buttons that do one thing each. The full settings are one click away, and the search box
// finds everything by its name.

import clsx from "clsx";
import {
  ArrowLeft, Blend, Box, Check as Tick, Droplets, Eraser, Gauge, Image as ImageIcon, Layers, Lasso, MousePointerClick, Music, Paintbrush, Palette, Search as Glass, SlidersHorizontal, Sparkles, SquareDashed, Type,
  UserRound, Video, Volume2, WandSparkles, X, Zap, type LucideIcon,
} from "lucide-react";
import { type RefObject, useEffect, useMemo, useRef, useState } from "react";
import { type Action, ACTIONS, type Ctx, type InspectorTab, MENU, action, aim, bared, reshape, usable } from "./actions";
import { Chip, Ink, Pick, Slide } from "./fields";
import { type Doc, type Item, type Options, above, allItems, asset as fileUrl, beneath, change, changeAll, endOf, find, newId, setSpeed, trackOf, valueAt } from "./model";
import type { Mark, Tool } from "./Stage";
import { type Editing, about, factsOf, smart } from "./state";
import { CAPTION_LOOKS, relook, retext, writeCaptions } from "./Words";
import { STYLES } from "./Inspector";
import { fresh } from "./Library";
import { api, uploadMedia } from "@/lib/api";

type Work = (fn: (c: Ctx) => Promise<void> | void) => void;
const ICONS: Record<string, LucideIcon> = { video: Video, image: ImageIcon, text: Type, audio: Music, shape: Box, draw: Paintbrush, adjust: Palette };
const KINDS: Record<string, string> = { video: "Video", image: "Photo", text: "Text", audio: "Sound", shape: "Shape", draw: "Drawing", adjust: "Colours for all below" };
const HAND: Record<InspectorTab, { label: string; icon: LucideIcon }> = {
  main: { label: "Place, size", icon: SquareDashed }, colour: { label: "Colours", icon: Palette }, effects: { label: "Effects", icon: Sparkles }, motion: { label: "Movement", icon: Zap }, cut: { label: "Cut-out", icon: UserRound },
  speed: { label: "Speed", icon: Gauge }, sound: { label: "Sound", icon: Volume2 }, retouch: { label: "Brushes", icon: Paintbrush },
};

const SWATCH = ["#FFFFFF", "#111111", "#FFD400", "#FF3B30", "#FF7A00", "#22C55E", "#3B82F6", "#8B5CF6", "#EC4899"];

/** One big button: a picture and a word. */
export function Big({ a, on, off, go }: { a: Action; on?: boolean; off?: boolean; go: () => void }) {
  const Icon = a.icon;
  return (
    <button type="button" data-action={a.id} title={a.hint} aria-pressed={on} disabled={off} onClick={go}
      className={clsx("relative flex min-h-[52px] items-center gap-2.5 rounded-xl border px-2.5 py-2 text-left text-[13px] font-medium leading-tight transition-colors disabled:opacity-40", on ? "border-primary bg-primary-soft text-white" : "border-white/10 bg-white/[0.05] text-text enabled:hover:border-white/40 enabled:hover:bg-white/10")}>
      <span className={clsx("flex size-8 shrink-0 items-center justify-center rounded-lg", on ? "bg-primary text-primary-fg" : "bg-primary-soft text-primary")}>{on ? <Tick className="size-4.5" /> : <Icon className="size-4.5" />}</span>{a.label}
    </button>
  );
}

export function EasyPanel({ editing, doc, options, time, selected, select, busy, run, work, tabs, textBox, more }: {
  editing: Editing; doc: Doc; options: Options; time: number; selected: string[]; select: (ids: string[]) => void; busy: boolean; run: (a: Action) => void; work: Work; tabs: InspectorTab[]; textBox: RefObject<HTMLTextAreaElement | null>; more: (tab: InspectorTab) => void;
}) {
  const it = selected.length ? find(doc, selected[selected.length - 1]) : undefined, mixed = new Set(selected.map((s) => find(doc, s)?.type)).size > 1, menu = mixed ? [] : (MENU[`${doc.kind}:${it?.type ?? ""}`] ?? []);
  const Icon = it ? ICONS[it.type] : null, sound = it && (it.type === "audio" || (it.type === "video" && factsOf(it.asset)?.has_audio));
  const set = (more_: Partial<Item>, key?: string) => editing.edit((d) => changeAll(d, selected.filter((s) => find(d, s)?.type === it!.type), (i) => { const o: any = { ...i, ...more_ }; for (const k of Object.keys(more_)) if (o[k] === undefined) delete o[k]; return o; }), key && `${it!.id}:${key}`);
  const speed = (v: number) => editing.edit((d) => {  // what comes after moves up or makes room
    const now = find(d, it!.id)!, next = setSpeed(now, v), by = next.duration - now.duration, home = trackOf(d, it!.id);
    return { ...d, tracks: d.tracks.map((t) => (t.id === home?.id ? { ...t, items: t.items.map((i) => (i.id === now.id ? next : i.start >= endOf(now) - 0.01 ? { ...i, start: i.start + by } : i)) } : t)) };
  });
  const group = (g: (typeof menu)[number]) => {
    const list = g.ids.map((id) => action(id)).filter((a) => usable(a, doc) && (!a.sound || !it || sound) && (!a.when || (!!it && a.when(it))));
    return list.length ? <Section key={g.title} title={g.title}><div className="grid grid-cols-2 gap-1.5">{list.map((a) => <Big key={a.id} a={a} on={!!it && a.on?.(it)} off={busy} go={() => run(a)} />)}</div></Section> : null;
  };
  return (
    <div className="h-full overflow-y-auto pb-8" data-testid="easy">
      <div className="sticky top-0 z-10 flex items-center gap-2 border-b border-white/10 bg-[#12132b] px-3 py-2.5">
        {it && Icon ? <><Icon className="size-4.5 shrink-0 text-primary" /><p className="min-w-0 flex-1 truncate text-[14px] font-semibold">{selected.length > 1 ? `${selected.length} things chosen` : KINDS[it.type]}{selected.length === 1 && it.type !== "text" && it.name && <span className="font-normal text-muted"> · {it.name}</span>}</p><button type="button" aria-label="Choose nothing" onClick={() => select([])} className="rounded p-1 text-muted hover:bg-white/10 hover:text-white"><X className="size-4" /></button></>
          : <p className="text-[14px] font-semibold">What do you want to do?</p>}
      </div>
      {!it && allItems(doc).length > 0 && <p className="px-3 pt-3 text-[13px] leading-relaxed text-muted">Click {doc.kind === "video" ? "a video, a photo or a text" : "something in the picture"} to see what you can do with it.</p>}
      {selected.length > 1 && group({ title: "Together", ids: ["join"] })}
      {it && selected.length === 1 && group({ title: "This one", ids: ["takeapart", "letters"] })}
      {it?.type === "text" && !mixed && <Words_ it={it} set={set} editing={editing} options={options} textBox={textBox} />}
      {it?.type === "shape" && !mixed && <Section title="Colour"><div className="flex flex-wrap items-center gap-2">{SWATCH.map((k) => <button key={k} type="button" aria-label={`Colour ${k}`} aria-pressed={it.fill?.colour === k && !it.fill?.gradient} onClick={() => set({ fill: { colour: k } })} className={clsx("size-8 rounded-full border-2", it.fill?.colour === k && !it.fill?.gradient ? "border-white" : "border-white/20 hover:border-white/60")} style={{ background: k }} />)}<Ink label="Any colour" value={it.fill?.colour ?? "#FFD400"} onChange={(k) => set({ fill: { colour: k } }, "fill")} /></div></Section>}
      {mixed && <p className="px-3 pt-3 text-[13px] leading-relaxed text-muted">Pull one to move them all. The corners of the frame make everything larger or smaller.</p>}
      {menu.slice(0, 1).map(group)}
      {it && !mixed && (it.type === "video" || it.type === "image") && (it.cutout === "object" || it.cutout === "person") && <Behind it={it} doc={doc} editing={editing} options={options} work={work} />}
      {it && !mixed && (it.behind || it.skin || it.stabilise) && <Section title="How strong">
        {it.behind && <Slide label="Blur" value={it.behind.blur} min={1} max={100} rest={45} onChange={(blur) => set({ behind: { ...it.behind!, blur } }, "behind")} />}
        {!!it.skin && <Slide label="Smooth skin" value={it.skin} min={1} max={100} rest={45} onChange={(skin) => set({ skin }, "skin")} />}
        {!!it.stabilise && <Slide label="Hold it still" value={it.stabilise} min={1} max={100} rest={60} onChange={(stabilise) => set({ stabilise }, "steady")} />}
      </Section>}
      {menu.slice(1).map(group)}
      {it && !mixed && (it.type === "video" || it.type === "audio") && !it.freeze && <Section title="Speed"><div className="flex flex-wrap gap-1.5">{[0.5, 1, 1.5, 2, 4].map((v) => <Chip key={v} on={!it.speed_curve && Math.abs((it.speed ?? 1) - v) < 0.01} onClick={() => speed(v)}>{v}×</Chip>)}</div></Section>}
      {it && !mixed && sound && !it.muted && <Section title="Loudness"><Slide label="Loudness" value={valueAt(options, it, "volume", Math.max(0, time - it.start)) * 100} min={0} max={200} rest={100} unit="%" onChange={(v) => set({ volume: v / 100, keyframes: it.keyframes?.volume ? Object.fromEntries(Object.entries(it.keyframes).filter(([k]) => k !== "volume")) : it.keyframes }, "volume")} /></Section>}
      {it && !mixed && ["text", "image", "shape", "video"].includes(it.type) && doc.kind === "video" && <Section title="Comes in"><div className="flex flex-wrap gap-1.5">{["", ...COME].map((k) => options.in.find((x) => x.key === k) ?? (k ? null : { key: "", label: "Just there" })).filter((x) => !!x).map((x) => <Chip key={x.key} on={(it.anim_in?.type ?? "") === x.key} onClick={() => set({ anim_in: x.key ? { type: x.key, duration: Math.min(0.5, it.duration / 2) } : undefined })}>{x.label}</Chip>)}</div></Section>}
      {!it && <Section title={doc.kind === "video" ? "Shape of the video" : "Shape of the picture"}><div className="grid grid-cols-4 gap-1.5">{SHAPES.map((s) => { const on = Math.abs(doc.w / doc.h - s.w / s.h) < 0.01; return <button key={s.label} type="button" aria-pressed={on} disabled={busy} title={s.about} onClick={() => work((c) => reshape(c, s.w, s.h))} className={clsx("flex h-[76px] flex-col items-center justify-end gap-1 rounded-xl border pb-1.5 text-[12px] disabled:opacity-40", on ? "border-primary bg-primary-soft text-white" : "border-white/10 bg-white/[0.05] text-muted enabled:hover:border-white/40")}><span className="rounded-[3px] border-2 border-current" style={{ width: (s.w / Math.max(s.w, s.h)) * 30, height: (s.h / Math.max(s.w, s.h)) * 30 }} />{s.label}</button>; })}</div></Section>}
      {!mixed && <Section title={it ? "By hand" : "More"}>
        <div className="grid grid-cols-2 gap-1.5">{(it ? tabs : (["main"] as InspectorTab[])).map((t) => { const I = it ? HAND[t].icon : SlidersHorizontal; return <button key={t} type="button" data-tab={t} onClick={() => more(t)} className="flex h-10 items-center gap-2 rounded-lg border border-white/10 px-2.5 text-[13px] text-muted hover:border-white/40 hover:text-white"><I className="size-4 shrink-0" /><span className="flex-1 truncate text-left">{it ? (t === "main" && it.type === "text" ? "All settings" : HAND[t].label) : "Size, background, sound"}</span></button>; })}</div>
      </Section>}
    </div>
  );
}
/** What stands behind something that was cut out. */
function Behind({ it, doc, editing, options, work }: { it: Item; doc: Doc; editing: Editing; options: Options; work: Work }) {
  const file = useRef<HTMLInputElement>(null);
  const has = doc.tracks.find((t) => t.name === "Behind"), bg = doc.background, colour = !has && bg.type === "colour" ? (bg.colour ?? "#000000") : "";
  const back = (to: Partial<Doc["background"]>) => editing.edit((d) => ({ ...beneath(d, it.id, null), background: { ...d.background, ...to } }), "behind");
  const put = (asset: string, name: string, type: Item["type"], duration: number) => editing.edit((d) => beneath(d, it.id, fresh({ type, asset, name, duration, ...(type === "video" ? { muted: true } : {}) }, it.start)));
  const own = (f?: File) => f && work(async (c) => { c.say("Adding it…"); const up = await uploadMedia(f, (p) => c.say(`Adding it… ${Math.round(p * 100)}%`), c.signal), a = await about(up.asset_id); if (a.type === "audio") throw new Error("Choose a photo or a video."); put(up.asset_id, "Behind", a.type, it.duration); });
  return (
    <Section title="Behind it">
      <div className="flex flex-wrap items-center gap-1.5 pb-1.5">
        {doc.kind === "picture" && <Chip on={!has && bg.type === "none"} onClick={() => back({ type: "none" })}>Nothing</Chip>}
        {["#FFFFFF", "#000000", "#FFD400", "#22C55E", "#3B82F6", "#EC4899"].map((k) => <button key={k} type="button" aria-label={`Colour ${k}`} aria-pressed={colour === k} onClick={() => back({ type: "colour", colour: k, gradient: undefined })} className={clsx("size-7 rounded-full border-2", colour === k ? "border-primary ring-2 ring-primary" : "border-white/25")} style={{ background: k }} />)}
      </div>
      <Ink label="Any colour" value={colour || "#FFFFFF"} onChange={(k) => back({ type: "colour", colour: k, gradient: undefined })} />
      <input ref={file} type="file" hidden accept="image/*,video/*" onChange={(e) => { own(e.target.files?.[0]); e.target.value = ""; }} />
      <div className="mt-1.5 grid grid-cols-4 gap-1.5">
        <button type="button" onClick={() => file.current?.click()} className="h-14 rounded-lg border border-dashed border-white/30 text-[12px] leading-tight text-muted hover:border-primary hover:text-white">My photo</button>
        {options.backgrounds.slice(0, 7).map((b) => <button key={b.asset} type="button" title={b.label} aria-label={b.label} aria-pressed={has?.items[0]?.asset === b.asset} onClick={() => put(b.asset, b.label, "image", it.duration)} className={clsx("h-14 overflow-hidden rounded-lg border", has?.items[0]?.asset === b.asset ? "border-primary ring-1 ring-primary" : "border-white/10 hover:border-white/50")}><img alt="" loading="lazy" src={fileUrl(b.asset, "play")} className="size-full object-cover" /></button>)}
      </div>
    </Section>
  );
}
const COME = ["fade", "pop", "slide_up", "slide_left", "zoom_in", "drop", "typewriter", "words_pop"];
const SHAPES = [{ label: "9:16", w: 1080, h: 1920, about: "Upright: TikTok, Reels, Shorts" }, { label: "16:9", w: 1920, h: 1080, about: "Wide: YouTube" }, { label: "1:1", w: 1080, h: 1080, about: "Square" }, { label: "4:5", w: 1080, h: 1350, about: "Post on Instagram" }];
const Section = ({ title, children }: { title: string; children: React.ReactNode }) => <section className="px-3 pt-3.5"><h3 className="mb-1.5 text-[13px] font-semibold text-muted">{title}</h3>{children}</section>;

function Words_({ it, set, editing, options, textBox }: { it: Item; set: (m: Partial<Item>, key?: string) => void; editing: Editing; options: Options; textBox: RefObject<HTMLTextAreaElement | null> }) {
  const caption = it.group === "captions";
  return (
    <>
      <Section title="Words">
        <textarea ref={textBox} aria-label="Text" value={it.text ?? ""} onChange={(e) => editing.edit((d) => change(d, it.id, (i) => retext(i, e.target.value)), `${it.id}:text`)} rows={2} className="w-full resize-y rounded-lg border border-white/10 bg-black/30 px-2.5 py-2 text-[14px] text-text outline-none focus:border-primary" />
        <Pick label="Font" value={it.font ?? "anton"} onChange={(font) => set({ font })} options={options.fonts} />
        <Slide label="Size" value={(it.size ?? 0.08) * 1000} min={10} max={400} rest={80} onChange={(v) => set({ size: v / 1000 }, "size")} />
        <Ink label="Colour" value={it.fill?.colour ?? "#FFFFFF"} onChange={(colour) => set({ fill: { colour } }, "fill")} />
      </Section>
      <Section title={caption ? "Look (for all captions)" : "Look"}>
        <div className="grid grid-cols-3 gap-1.5">
          {caption ? CAPTION_LOOKS.map((l) => <Chip key={l.key} on={(it.lit ?? "") === (l.lit ?? "") && it.font === l.look.font && !!it.box === !!l.look.box} onClick={() => editing.edit((d) => changeAll(d, allItems(d).filter((i) => i.type === "text" && i.group === "captions").map((i) => i.id), (i) => relook(i, l)))}>{l.label}</Chip>)
            : STYLES.map((s) => <button key={s.label} type="button" onClick={() => set({ stroke: undefined, glow: undefined, depth: undefined, box: undefined, ...structuredClone(s.look) })} className="flex h-11 items-center justify-center overflow-hidden rounded-lg border border-white/10 bg-[#2a2b45] text-[14px] font-black hover:border-white/50"><Tile look={s.look}>{s.label}</Tile></button>)}
        </div>
      </Section>
    </>
  );
}
/** The look of a text style, in its own button. */
export function Tile({ look, children }: { look: Partial<Item>; children: React.ReactNode }) {
  const g = look.fill?.gradient, box = look.box?.fill.colour, edge = look.stroke?.colour;
  return <span className="px-1.5" style={{ ...(g ? { backgroundImage: `linear-gradient(180deg, ${g.join(",")})`, WebkitBackgroundClip: "text", color: "transparent" } : box ? { color: look.fill?.colour, background: box, borderRadius: 4, opacity: look.box!.opacity < 1 ? 0.9 : 1, transform: look.box!.slant ? "skewX(-8deg)" : undefined } : { color: look.fill?.colour }),
    textShadow: g ? undefined : look.glow ? `0 0 7px ${look.glow.colour}, 0 0 12px ${look.glow.colour}` : look.depth ? `1px 1px 0 ${look.depth.colour}, 2px 2px 0 ${look.depth.colour}` : edge ? `0 0 2px ${edge}, 1px 1px 0 ${edge}, -1px -1px 0 ${edge}, 1px -1px 0 ${edge}, -1px 1px 0 ${edge}` : undefined }}>{children}</span>;
}

// ------------------------------------------------------------------ the search box
type Hit = { key: string; label: string; hint: string; icon: LucideIcon; words: string; go: () => void };
/** Everything the editor can do, found by its name: tools, sliders, effects, looks, transitions, music. */
const SPLIT = /\s*(?:,|;|\+|&|\band then\b|\band\b|\bthen\b|\baur\b|\bphir\b|\bund\b|\by\b|\bet\b|और|फिर|اور|پھر)\s*/;
const SMALL = new Set("the a an my this that these it its me for please can you i want to of in on with some all do make add put give be is so from video photo picture clip ko ka ki ke se mein karo kar do dalo lagao mera meri isko yeh ye please die das den der ein eine bitte mach".split(" "));
const OPENS = new Set(["captions", "words", "finish", "look", "ready", "montage", "speak", "record", "translate", "music", "text", "files", "designs", "stickers", "shapes", "layers", "crop", "inside", "many", "pen", "draw", "select", "clone", "pickout", "erase"]);
export function Search({ doc, options, run, work, open: openTab }: { doc: Doc; options: Options; run: (a: Action) => void; work: Work; open: (tab: InspectorTab, type?: string) => void }) {
  const [text, setText] = useState("");
  const [on, setOn] = useState(false);
  const [n, setN] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => { const key = (e: KeyboardEvent) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); input.current?.focus(); input.current?.select(); } }; window.addEventListener("keydown", key); return () => window.removeEventListener("keydown", key); }, []);
  const all = useMemo<Hit[]>(() => {
    const video = doc.kind === "video", onTop = (c: Ctx, types: string[]) => aim({ id: "", label: "", hint: "", icon: Glass, of: types as Action["of"], run: () => undefined }, c.editing.now.current!, c.picked, c.time());
    const need = (c: Ctx) => c.toast("info", `Add or click ${video ? "a video or photo" : "a photo"} first.`);
    return [
      ...ACTIONS.filter((a) => usable(a, doc)).map((a) => ({ key: a.id, label: a.label, hint: a.hint, icon: a.icon, words: a.words ?? "", go: () => run(a) })),
      ...options.sliders.map((s) => ({ key: `s${s.key}`, label: s.label, hint: "Colours, by hand", icon: Palette, words: "slider colour light", go: () => openTab("colour") })),
      ...([["Curves", "colour", "rgb tone curve"], ["Colour wheels", "colour", "shadows midtones highlights lift gamma gain"], ["One colour at a time", "colour", "hsl hue saturation lightness mixer selective"], ["Own look (.cube)", "colour", "lut import"], ["Opacity", "main", "transparent see-through"], ["Blend mode", "main", "multiply screen overlay"], ["Mirror", "main", "flip horizontal vertical upside down"], ["Turn", "main", "rotate angle"],
        ["Shadow and outline", "main", "border drop shadow stroke"], ["Round corners", "main", "radius"], ["Corners", "main", "perspective distort corner pin"], ["Green screen", "cut", "chroma key"], ["Mask", "cut", "shape circle heart brush"], ...(video ? [["Speed", "speed", "faster slower time"], ["Backwards", "speed", "reverse rewind"], ["Speed curve", "speed", "ramp velocity"], ["Keyframes", "motion", "animation animate"], ["Movement in and out", "motion", "animation in out loop"], ["Follow something", "motion", "tracking motion track"], ["Change the voice", "sound", "robot deep chipmunk pitch effect"], ["Echo and room", "sound", "reverb"], ["Bass and treble", "sound", "equalizer eq"], ["Noise away", "sound", "denoise hiss"]] : [["Brushes for photos", "retouch", "heal blemish lighter darker blur sharpen dodge burn"]])] as [string, InspectorTab, string][])
        .map(([label, tab, words]) => ({ key: `t${label}`, label, hint: `${HAND[tab].label}, by hand`, icon: HAND[tab].icon, words, go: () => openTab(tab, tab === "sound" ? "sound" : undefined) })),
      ...options.effects.map((e) => ({ key: `e${e.key}`, label: e.label, hint: `Effect${e.group ? ` · ${e.group}` : ""}`, icon: Sparkles, words: "effect filter", go: () => work((c) => { const it = onTop(c, ["video", "image", "text", "shape", "adjust"]); if (!it) return need(c); c.select([it.id]); c.editing.edit((d) => change(d, it.id, (i) => ({ ...i, effects: [...(i.effects ?? []).filter((x) => x.type !== e.key), { type: e.key, amount: 50 }] }))); c.inspector("effects"); }) })),
      ...options.looks.map((l) => ({ key: `l${l.key}`, label: l.label, hint: `Colour look · ${l.group}`, icon: Palette, words: "filter look lut colour grade", go: () => work((c) => { const it = onTop(c, ["video", "image", "adjust"]); if (!it) return need(c); c.select([it.id]); c.editing.edit((d) => change(d, it.id, (i) => ({ ...i, colour: { ...i.colour, look: l.key, look_amount: 100 } }))); }) })),
      ...(video ? options.transitions.map((x) => ({ key: `x${x.key}`, label: x.label, hint: `Transition${x.group ? ` · ${x.group}` : ""}`, icon: Blend, words: "transition between cut", go: () => work((c) => {
        const d = c.editing.now.current!, t = c.time(), cuts = d.tracks.filter((q) => q.type === "visual").flatMap((q) => q.items.filter((i, k) => k && (i.type === "video" || i.type === "image") && Math.abs(endOf(q.items[k - 1]) - i.start) < 0.08)).sort((a, b) => Math.abs(a.start - t) - Math.abs(b.start - t));
        if (!cuts.length) { c.toast("info", "A transition goes between two videos or photos that touch each other."); return; }
        c.editing.edit((q) => change(q, cuts[0].id, (i) => ({ ...i, transition: { type: x.key, duration: 0.5 } }))); c.seek(Math.max(0, cuts[0].start - 0.8)); c.toast("success", `“${x.label}” is on the cut nearest to the white line.`);
      }) })) : []),
      ...(video ? [...options.music.map((m) => ({ key: m.asset, label: m.label, hint: "Music", icon: Music, words: `music song ${m.about}`, go: () => work(async (c) => { const a = await about(m.asset); c.add({ type: "audio", asset: m.asset, name: m.label, duration: a.duration, volume: 0.35, fade_in: 0.5, fade_out: 1.5, sound: { duck: true } }); }) })),
        ...options.sounds.map((m) => ({ key: m.asset, label: m.label, hint: "Sound", icon: Volume2, words: "sound effect sfx", go: () => work(async (c) => { const a = await about(m.asset); c.add({ type: "audio", asset: m.asset, name: m.label, duration: a.duration }); }) }))] : []),
      { key: "keys", label: "Keys", hint: "Keyboard shortcuts", icon: Zap, words: "keyboard shortcuts hotkeys help", go: () => work((c) => c.panel("keys")) }, { key: "versions", label: "Earlier versions", hint: "Go back to how it was", icon: Layers, words: "history backup restore", go: () => work((c) => c.panel("versions")) }, { key: "export", label: "Export", hint: "The finished file", icon: ImageIcon, words: "save render download mp4 gif mp3 png psd", go: () => work((c) => c.panel("export")) },
    ];
  }, [doc.kind, options, run, work, openTab]); // eslint-disable-line react-hooks/exhaustive-deps
  const hits = useMemo(() => {
    const parts = text.toLowerCase().split(/\s+/).filter(Boolean);
    if (!parts.length) return all.slice(0, 0);
    const score = (h: Hit) => { const l = h.label.toLowerCase(), w = `${h.words} ${h.hint}`.toLowerCase(); let s = 0; for (const p of parts) { const at = l.startsWith(p) ? 6 : l.split(/[\s,(“]+/).some((x) => x.startsWith(p)) ? 4 : ` ${w}`.includes(` ${p}`) ? 2 : l.includes(p) ? 1.5 : w.includes(p) ? 0.5 : -99; s += at; } return s - (/^[elxs]/.test(h.key) || h.key.includes(":") ? 0.4 : 0); };
    return all.map((h) => ({ h, s: score(h) })).filter((x) => x.s > 0).sort((a, b) => b.s - a.s).slice(0, 9).map((x) => x.h);
  }, [all, text]);
  // “remove background and add captions”: several wishes in one line, done one after the other
  const wishes = useMemo(() => {
    const parts = text.toLowerCase().split(SPLIT).map((p) => p.split(/\s+/).filter((w) => w && !SMALL.has(w))).filter((p) => p.length);
    const tools = ACTIONS.filter((a) => usable(a, doc));
    const best = (p: string[]) => { let top: Action | null = null, most = 0; for (const a of tools) { const l = a.label.toLowerCase(), w = ` ${l} ${a.words ?? ""} ${a.hint} `.toLowerCase(); let s = 0; for (const x of p) s += l.split(/[\s“”]+/).some((y) => y && (y.startsWith(x) || (y.length > 3 && x.startsWith(y)))) ? 4 : w.includes(` ${x}`) ? 2 : -1.5; if (s / p.length > most) { most = s / p.length; top = a; } } return most >= 1.2 ? top : null; };
    const list = parts.map(best).filter((a): a is Action => !!a).filter((a, k, l) => l.indexOf(a) === k);
    return { list, missed: parts.length - parts.map(best).filter(Boolean).length, said: parts.length };
  }, [text, doc]);
  const together = wishes.said > 1 && wishes.list.length > 1, one = !hits.length && wishes.list.length === 1;
  const doAll = () => {
    setOn(false); setText(""); input.current?.blur();
    // what opens a window comes last: the rest is done by then
    const turn = (a: Action) => (["again", "um", "pauses", "shots"].includes(a.id) ? 0 : a.id === "captions" ? 2 : OPENS.has(a.id) ? 3 : 1);
    const list = [...wishes.list].sort((a, b) => turn(a) - turn(b));
    if (list.length === 1) { run(list[0]); return; }
    void work(async (c) => {
      for (const a of list) {
        if (c.signal.aborted) return;
        if (a.id === "captions") { const n = await writeCaptions(c); c.toast(n ? "success" : "info", n ? `${n} captions written.` : "No speech was found."); continue; }
        const it = aim(a, c.editing.now.current!, c.picked, c.time());
        if (!it) { c.toast("info", `“${a.label}” needs something it can be done with.`); continue; }
        await a.run(c, it);
      }
    });
  };
  const go = (h?: Hit) => { if (!h) return; setOn(false); setText(""); input.current?.blur(); h.go(); };
  return (
    <div className="relative min-w-0 flex-1 sm:max-w-sm" data-guide="search">
      <Glass className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted" />
      <input ref={input} type="search" role="combobox" aria-expanded={on && !!text} aria-controls="editor-hits" aria-label="Find a tool" placeholder="Say what you want, or find a tool" value={text} onFocus={() => setOn(true)} onBlur={() => setTimeout(() => setOn(false), 150)} onChange={(e) => { setText(e.target.value); setN(0); setOn(true); }}
        onKeyDown={(e) => { if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); setN((x) => Math.max(0, Math.min(hits.length - 1, x + (e.key === "ArrowDown" ? 1 : -1)))); } if (e.key === "Enter") { if (together || one) doAll(); else go(hits[n]); } if (e.key === "Escape") { setText(""); input.current?.blur(); } }}
        className="h-9 w-full rounded-lg border border-white/10 bg-white/[0.06] pl-9 pr-2 text-[13px] text-text outline-none placeholder:text-faint focus:border-primary" />
      {on && !!text && <ul id="editor-hits" role="listbox" className="absolute left-0 top-11 z-50 w-[min(92vw,400px)] overflow-hidden rounded-xl border border-white/15 bg-[#191a33] py-1 shadow-pop">
        {hits.map((h, k) => { const I = h.icon; return <li key={h.key} role="option" aria-selected={k === n}><button type="button" onPointerDown={(e) => e.preventDefault()} onClick={() => go(h)} onPointerEnter={() => setN(k)} className={clsx("flex w-full items-center gap-3 px-3 py-2 text-left", k === n && "bg-primary-soft")}><I className="size-4.5 shrink-0 text-primary" /><span className="min-w-0"><span className="block truncate text-[14px] text-text">{h.label}</span><span className="block truncate text-[12px] text-muted">{h.hint}</span></span></button></li>; })}
        {(together || one) && <li role="option" aria-selected><button type="button" onPointerDown={(e) => e.preventDefault()} onClick={doAll} data-testid="wishes" className="flex w-full items-center gap-3 bg-primary-soft px-3 py-2.5 text-left"><WandSparkles className="size-5 shrink-0 text-primary" /><span className="min-w-0"><span className="block text-[13.5px] font-medium">{together ? `Do these ${wishes.list.length}: ` : ""}{wishes.list.map((a) => a.label).join(", then ")}</span><span className="block text-[12px] text-muted">{wishes.missed ? "The rest wasn't understood. " : ""}Press Enter</span></span></button></li>}
        {!hits.length && !together && !one && <li className="px-3 py-3 text-[13px] text-muted">Nothing found. Try another word, for example “blur”, “music” or “crop”.</li>}
      </ul>}
    </div>
  );
}

// ------------------------------------------------------------------ choosing a part of a photo
export type Area = { item: string; rings: number[][][]; share: number };
const WAYS: { how: Extract<Tool, { kind: "choose" }>["how"]; label: string; icon: LucideIcon; tip: string }[] = [
  { how: "object", label: "Click a thing", icon: MousePointerClick, tip: "Click the thing or person. Click again to add more to it." }, { how: "paint", label: "Paint over it", icon: Paintbrush, tip: "Paint over what you mean." },
  { how: "lasso", label: "Draw around it", icon: Lasso, tip: "Hold the mouse and draw a line around it." }, { how: "colour", label: "Same colour", icon: Droplets, tip: "Click a colour: everything like it is chosen." }, { how: "box", label: "Box", icon: SquareDashed, tip: "Pull a box." },
];
const local = (it: Item, rings: number[][][]) => { const c = it.crop ?? { l: 0, t: 0, r: 0, b: 0 }; return rings.map((r) => r.map(([x, y]) => [Math.round(((x - c.l) / (1 - c.l - c.r)) * 1e4) / 1e4, Math.round(((y - c.t) / (1 - c.t - c.b)) * 1e4) / 1e4])); };
const maskOf = (it: Item, rings: number[][][], invert = false, feather = 0.004): Item["mask"] => ({ shape: "area", x: 0.5, y: 0.5, w: 1, h: 1, rotate: 0, feather, radius: 0, invert, rings: local(it, rings) });
/** The chosen part once more, on a layer of its own. */
const partOf = (it: Item, area: Area, more: Partial<Item>): Item => { const { shadow: _s, outline: _o, behind: _b, ...rest } = structuredClone(it); return { ...rest, id: newId(), name: "Chosen part", mask: maskOf(it, area.rings), ...more } as Item; };

export function ChoosePanel({ it, tool, setTool, area, setArea, tolerance, setTolerance, busy, work, ask, done }: {
  it: Item; tool: Extract<Tool, { kind: "choose" }>; setTool: (t: Tool) => void; area: Area | null; setArea: (a: Area | null) => void; tolerance: number; setTolerance: (n: number) => void; busy: boolean; work: Work; ask: (m: Mark & { how?: string }) => void; done: () => void;
}) {
  const has = !!area?.rings.length;
  const finish = (fn: (c: Ctx, now: Item, a: Area) => void | Promise<void>) => work(async (c) => { const now = find(c.editing.now.current!, it.id); if (!now || !area) return; await fn(c, now, area); setArea(null); });
  const results: [string, string, LucideIcon, () => void][] = [
    ["Take it out", "Gone, and the place is filled", Eraser, () => finish(async (c, now, a) => { const r = await smart<{ asset: string }>({ what: "erase", asset: now.asset, rings: a.rings }, c.say, c.signal); await about(r.asset); c.editing.edit((d) => change(d, now.id, (i) => ({ ...i, asset: r.asset }))); c.toast("success", "It is gone. Click the next thing, or press Done."); })],
    ["Keep only this", "Everything else is see-through", UserRound, () => finish((c, now, a) => { c.editing.edit((d) => change(bared(d, now.id), now.id, (i) => ({ ...i, mask: maskOf(i, a.rings) }))); done(); })],
    ["Blur the rest", "This part stays sharp", Blend, () => finish((c, now, a) => { c.editing.edit((d) => above(change(d, now.id, (i) => ({ ...i, colour: { ...i.colour, blur: 55 } })), now.id, [partOf(now, a, {})])); done(); })],
    ["Blur it", "Nobody can see it", Droplets, () => finish((c, now, a) => { c.editing.edit((d) => above(d, now.id, [partOf(now, a, { effects: [{ type: "pixelate", amount: 45 }], name: "Hidden part" })])); done(); })],
    ["New colour", "Only this part changes", Palette, () => finish((c, now, a) => { const p = partOf(now, a, { name: "New colour", colour: { ...now.colour, hue: 40 } }); c.editing.edit((d) => above(d, now.id, [p])); done(); c.select([p.id]); c.inspector("colour"); c.toast("info", "Pull “Hue” for another colour, “Exposure” for lighter or darker."); })],
    ["Make it look good", "Lighter, only this part", WandSparkles, () => finish(async (c, now, a) => { const r = await api<{ colour: Item["colour"] }>(`/editor/projects/${c.editing.id}/suggest`, { body: { doc: c.editing.now.current, item: now.id, t: 0 } }); const p = partOf(now, a, { colour: { ...r.colour, exposure: Math.max(10, Number(r.colour?.exposure ?? 0)) }, mask: maskOf(now, a.rings, false, 0.03) }); c.editing.edit((d) => above(d, now.id, [p])); done(); c.select([p.id]); })],
    ["On its own layer", "To move it or change it", Layers, () => finish((c, now, a) => { const p = partOf(now, a, {}); c.editing.edit((d) => above(d, now.id, [p])); done(); c.select([p.id]); })],
    ["Cut a hole", "This part is see-through", X, () => finish((c, now, a) => { c.editing.edit((d) => change(bared(d, now.id), now.id, (i) => ({ ...i, mask: maskOf(i, a.rings, true) }))); done(); })],
  ];
  return (
    <div className="h-full overflow-y-auto pb-8" data-testid="choose">
      <div className="sticky top-0 z-10 flex items-center gap-2 border-b border-white/10 bg-[#12132b] px-3 py-2.5"><button type="button" onClick={done} className="flex items-center gap-1 rounded-md px-1.5 py-1 text-[13px] text-muted hover:bg-white/10 hover:text-white"><ArrowLeft className="size-4" />Back</button><p className="flex-1 text-[14px] font-semibold">Choose a part</p><button type="button" onClick={done} className="rounded-md bg-white/10 px-3 py-1 text-[13px] font-medium hover:bg-white/20">Done</button></div>
      <Section title="1. What do you mean?">
        <div className="grid grid-cols-2 gap-1.5">{WAYS.map((w) => <button key={w.how} type="button" aria-pressed={tool.how === w.how} onClick={() => setTool({ ...tool, how: w.how })} className={clsx("flex h-10 items-center gap-2 rounded-lg border px-2.5 text-[13px]", tool.how === w.how ? "border-primary bg-primary-soft text-white" : "border-white/10 bg-white/[0.05] text-muted hover:text-white")}><w.icon className="size-4 text-primary" />{w.label}</button>)}
          <button type="button" disabled={busy} onClick={() => ask({ how: "main" })} className="flex h-10 items-center gap-2 rounded-lg border border-white/10 bg-white/[0.05] px-2.5 text-[13px] text-muted hover:text-white disabled:opacity-40"><UserRound className="size-4 text-primary" />The main thing</button></div>
        <p className="py-2 text-[13px] leading-relaxed text-muted">{WAYS.find((w) => w.how === tool.how)?.tip}</p>
        {tool.how === "paint" && <Slide label="Brush size" value={tool.size} min={5} max={200} rest={50} onChange={(size) => setTool({ ...tool, size })} />}
        {tool.how === "colour" && <Slide label="How alike" value={tolerance} min={1} max={100} rest={25} onChange={setTolerance} />}
        <div className="flex flex-wrap gap-1 pt-1">
          <Chip on={tool.mode !== "less"} onClick={() => setTool({ ...tool, mode: "add" })}>Add</Chip><Chip on={tool.mode === "less"} onClick={() => setTool({ ...tool, mode: "less" })}>Take off</Chip>
          {has && <><Chip onClick={() => ask({ how: "turn" })}>The other way round</Chip><Chip onClick={() => ask({ how: "grow" })}>Wider</Chip><Chip onClick={() => ask({ how: "shrink" })}>Narrower</Chip><Chip onClick={() => setArea(null)}>Start again</Chip></>}
        </div>
      </Section>
      <Section title="2. What should happen with it?">
        <div className="grid grid-cols-2 gap-1.5">{results.map(([l, hint, Icon, go]) => <button key={l} type="button" title={hint} disabled={!has || busy} onClick={go} className="flex min-h-[52px] items-center gap-2.5 rounded-xl border border-white/10 bg-white/[0.05] px-2.5 py-2 text-left text-[13px] font-medium leading-tight enabled:hover:border-white/40 disabled:opacity-35"><span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-primary-soft text-primary"><Icon className="size-4.5" /></span>{l}</button>)}</div>
        {has && <p className="pt-2 text-[12px] text-faint">{Math.max(1, Math.round(area!.share * 100))} % of the photo is chosen.</p>}
      </Section>
    </div>
  );
}

// ------------------------------------------------------------------ the first time: three steps
const SEEN = "clipforge.editor.guide.11";
export const guideSeen = () => { try { return localStorage.getItem(SEEN) === "1"; } catch { return true; } };
export function Guide({ video, full, onClose }: { video: boolean; full: boolean; onClose: () => void }) {
  const [n, setN] = useState(0);
  const [at, setAt] = useState<DOMRect | null>(null);
  const steps = [
    { on: "library", title: "1. Put something in", text: video ? "Add your videos and photos here. One click on a file puts it on the timeline. Text, captions, music and stickers are here too." : "Add your photo here, or begin with a ready design. Text, stickers and shapes are here too." },
    { on: "easy", title: "2. Click it, then press a button", text: full ? "Click something in the picture. Its settings are here, by hand. “Simple” at the top shows the one-click buttons." : `Click ${video ? "a video" : "the photo"}. Here are the things you can do with it, one click each: remove the background, ${video ? "clean the voice, cut the pauses" : "take something out, make it larger"} and more. Undo takes everything back.` },
    { on: "export", title: "3. Get the finished file", text: "Press Export. No watermark, no limit. Can't find something? Type its name into the search box at the top." },
  ];
  const s = steps[n];
  useEffect(() => { const see = () => setAt(document.querySelector(`[data-guide="${s.on}"]`)?.getBoundingClientRect() ?? null); see(); const again = setInterval(see, 200); return () => clearInterval(again); }, [s.on]);
  const end = () => { try { localStorage.setItem(SEEN, "1"); } catch { /* it is shown once more */ } onClose(); };
  const wide = 320, r = at && at.width > 0 ? at : null, left = r ? Math.max(12, Math.min(window.innerWidth - wide - 12, r.left > window.innerWidth / 2 ? (r.width > 200 ? r.left - wide - 16 : r.right - wide) : r.right + 16)) : window.innerWidth / 2 - wide / 2, top = r ? Math.max(12, Math.min(window.innerHeight - 220, r.width > 200 ? r.top + 60 : r.bottom + 14)) : window.innerHeight / 2 - 100;
  return (
    <div className="fixed inset-0 z-[55]" role="dialog" aria-label="How the editor works" data-testid="guide" onKeyDown={(e) => e.key === "Escape" && end()}>
      {r ? <div className="pointer-events-none absolute rounded-xl border-2 border-[#ffd400] shadow-[0_0_0_4000px_rgba(5,5,15,0.62)] transition-all" style={{ left: r.left + 2, top: r.top + 2, width: r.width - 4, height: r.height - 4 }} /> : <div className="absolute inset-0 bg-[#05050f]/60" />}
      <div className="absolute rounded-2xl border border-white/15 bg-[#1d1e3a] p-4 shadow-pop" style={{ left, top, width: Math.min(wide, window.innerWidth - 24) }}>
        <p className="text-[16px] font-semibold">{s.title}</p><p className="mt-1.5 text-[14px] leading-relaxed text-muted">{s.text}</p>
        <div className="mt-4 flex items-center gap-2"><button type="button" onClick={end} className="text-[13px] text-faint hover:text-white">Skip</button><span className="ml-auto text-[12px] text-faint">{n + 1} of 3</span><button type="button" autoFocus onClick={() => (n < 2 ? setN(n + 1) : end())} className="rounded-lg bg-brand px-4 py-1.5 text-[14px] font-medium text-white">{n < 2 ? "Next" : "Got it"}</button></div>
      </div>
    </div>
  );
}
