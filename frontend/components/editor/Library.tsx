"use client";

import clsx from "clsx";
import { ArrowDown, ArrowUp, Blend, Brush, Eye, EyeOff, FileType, Image as ImageIcon, LayoutTemplate, Layers, Loader2, Lock, LockOpen, Music, Pause, PenTool, Play, Shapes, SlidersHorizontal, Smile, Sparkles, Trash2, Type, Upload } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, uploadMedia } from "@/lib/api";
import { useToast } from "../toast";
import { Chip, Group, Thumb } from "./fields";
import { type Doc, type Item, type Options, asset, clock, newId, place } from "./model";
import type { LibraryTab } from "./actions";
import { type Editing, about, smart } from "./state";

type File_ = { asset: string; type: "video" | "image" | "audio"; kind: string; name: string; duration: number | null; url: string };
export type Add = (item: Partial<Item> & { type: Item["type"] }, after?: (id: string) => void, at?: number) => void;
type Tab = LibraryTab;

export function Library({ editing, doc, options, add, selected, select, onDraw, onPen, captions, tab, setTab, simple }: { editing: Editing; doc: Doc; options: Options; add: Add; selected: string[]; select: (ids: string[]) => void; onDraw: () => void; onPen: () => void; captions?: React.ReactNode; tab: Tab; setTab: (t: Tab) => void; simple: boolean }) {
  const picture = doc.kind === "picture";
  const tabs: { key: Tab; label: string; icon: typeof Type }[] = [
    { key: "media", label: picture ? "Photos" : "Media", icon: ImageIcon }, ...(picture ? [{ key: "designs" as const, label: "Designs", icon: LayoutTemplate }] : []), { key: "text", label: "Text", icon: Type },
    ...(picture ? [] : [{ key: "captions" as const, label: "Captions", icon: Sparkles }, { key: "sound" as const, label: "Sound", icon: Music }]), { key: "stickers", label: "Stickers", icon: Smile }, { key: "shapes", label: "Shapes", icon: Shapes }, ...(simple && !picture && tab !== "layers" ? [] : [{ key: "layers" as const, label: "Layers", icon: Layers }]),
  ];
  return (
    <div className="flex h-full min-h-0">
      <div role="tablist" aria-orientation="vertical" className="flex w-[76px] shrink-0 flex-col gap-1 border-r border-white/10 py-2">
        {tabs.map(({ key, label, icon: Icon }) => <button key={key} type="button" role="tab" aria-selected={tab === key} onClick={() => setTab(key)} className={clsx("mx-1 flex flex-col items-center gap-1 rounded-lg py-2 text-[12px] font-medium", tab === key ? "bg-white/[0.09] text-white" : "text-muted hover:text-white")}><Icon className="size-5" />{label}</button>)}
      </div>
      <div className="min-w-0 flex-1 overflow-y-auto">
        {tab === "media" && <Media add={add} picture={picture} editing={editing} select={select} />}
        {tab === "designs" && <Designs editing={editing} doc={doc} options={options} select={select} />}
        {tab === "text" && <Texts add={add} />}
        {tab === "captions" && captions}
        {tab === "sound" && <Sounds options={options} add={add} />}
        {tab === "stickers" && <Stickers options={options} add={add} picture={picture} />}
        {tab === "shapes" && (
          <Group title="Shapes"><div className="grid grid-cols-3 gap-1.5">{options.shapes.map((s) => <button key={s.key} type="button" onClick={() => add({ type: "shape", shape: s.key, w: 0.3, h: ["line", "underline"].includes(s.key) ? 0.02 : (0.3 * doc.w) / doc.h, fill: { colour: "#FFD400" }, ...(["frame", "ring", "bracket"].includes(s.key) ? { filled: false } : {}) })} className="truncate rounded-md border border-white/10 bg-white/[0.04] px-1 py-3 text-[12px] text-muted hover:border-white/30 hover:text-white">{s.label}</button>)}</div>
            <div className="flex flex-col gap-1.5 pt-3">
              <Wide icon={PenTool} onClick={onPen}>Draw your own shape</Wide>
              <SvgFile editing={editing} add={add} select={select} />
              <Wide icon={Brush} onClick={onDraw}>Draw by hand</Wide>
              <Wide icon={SlidersHorizontal} onClick={() => add({ type: "adjust", name: "Colours for all below", colour: { contrast: 10 } })}>Colours for everything below</Wide>
              <Wide icon={Blend} onClick={() => add({ type: "shape", shape: "rect", name: "Shade", x: 0.5, y: 0.75, w: 1, h: 0.5, fill: { colour: "#000000", gradient: ["#00000000", "#000000CC"], angle: 90 } })}>Dark shade for text</Wide>
            </div></Group>
        )}
        {tab === "layers" && <LayerList editing={editing} doc={doc} options={options} selected={selected} select={select} />}
      </div>
    </div>
  );
}

const Wide = ({ icon: Icon, onClick, children }: { icon: typeof Type; onClick: () => void; children: React.ReactNode }) => <button type="button" onClick={onClick} className="flex items-center gap-2 rounded-md border border-white/10 bg-white/[0.04] px-3 py-2 text-left text-[12px] text-text hover:border-white/30"><Icon className="size-4 text-primary" />{children}</button>;

/** An SVG file (a logo, an icon) as shapes that can be coloured and moved; in a video a drawing of several parts comes as one picture. */
export async function openDrawing(f: File, editing: Editing, select: (ids: string[]) => void, add: Add): Promise<string> {
  const d = editing.now.current!, form = new FormData(), name = f.name.replace(/\.svg$/i, "").slice(0, 60) || "Drawing";
  form.append("file", f);
  const r = await api<{ items: Item[]; left_out: string[] }>(`/editor/drawing?w=${d.w}&h=${d.h}`, { form });
  const made = r.items.map((i) => ({ ...fresh(i, 0), name, group: r.items.length > 1 ? i.group : undefined }));
  if (d.kind === "picture") { editing.edit((x) => place(x, made)); select(made.map((i) => i.id)); }
  else if (made.length < 2) add({ ...made[0], duration: 4 });
  else {
    const one = await smart<{ item: Partial<Item> & { type: "image" } }>({ what: "join", items: made.map((i) => i.id), doc: { ...d, kind: "picture", background: { type: "none" }, tracks: [{ type: "visual", items: made }], markers: [] } });
    add({ ...one.item, name, duration: 4 });
  }
  return r.left_out.length ? `Opened. Left out: ${r.left_out.join(", ")}.` : "";
}

function SvgFile({ editing, add, select }: { editing: Editing; add: Add; select: (ids: string[]) => void }) {
  const toast = useToast();
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const take = async (f?: File) => {
    if (!f) return;
    setBusy(true);
    try { const left = await openDrawing(f, editing, select, add); if (left) toast("info", left); } catch (e) { toast("error", e instanceof Error ? e.message : "That drawing can't be used."); } finally { setBusy(false); }
  };
  return <><input ref={input} type="file" hidden data-testid="svg" accept=".svg,image/svg+xml" onChange={(e) => { void take(e.target.files?.[0]); e.target.value = ""; }} /><Wide icon={busy ? Loader2 : FileType} onClick={() => input.current?.click()}>Open a logo or drawing (SVG)</Wide></>;
}

/** What a camera or phone may give us as a photo, besides what the browser knows. */
export const RAW = ".cr2,.cr3,.nef,.nrw,.arw,.dng,.orf,.rw2,.raf,.pef,.srw";

function Media({ add, picture, editing, select }: { add: Add; picture: boolean; editing: Editing; select: (ids: string[]) => void }) {
  const toast = useToast();
  const [kind, setKind] = useState("");
  const [files, setFiles] = useState<File_[] | null>(null);
  const [share, setShare] = useState<number | null>(null);
  const [over, setOver] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const load = useCallback(() => api<{ files: File_[] }>(`/editor/media?kind=${kind}`).then((r) => setFiles(r.files), () => setFiles([])), [kind]);
  useEffect(() => { void load(); }, [load]);
  const use = async (f: { asset: string; type: string; name: string }) => {
    try {
      const a = await about(f.asset);
      add({ type: a.type, asset: f.asset, name: f.name.slice(0, 60), duration: a.type === "image" ? 4 : a.duration, ...(picture ? {} : {}) });
    } catch (e) { toast("error", e instanceof Error ? e.message : "That file can't be used."); }
  };
  const take = async (list: FileList | File[]) => {
    for (const f of Array.from(list)) {
      setShare(0);
      try {
        if (/\.svg$/i.test(f.name)) { const left = await openDrawing(f, editing, select, add); if (left) toast("info", left); continue; }
        const up = await uploadMedia(f, setShare);
        await load();
        await use({ asset: up.asset_id, type: "", name: f.name.replace(/\.[^.]+$/, "") });
      } catch (e) { toast("error", e instanceof Error ? e.message : "That file can't be used."); }
    }
    setShare(null);
  };
  const shown = (files ?? []).filter((f) => !picture || f.type === "image");
  return (
    <div className={clsx("min-h-full p-3", over && "bg-primary-soft")} onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={(e) => { e.preventDefault(); setOver(false); void take(e.dataTransfer.files); }}>
      <input ref={input} type="file" multiple hidden accept={`${picture ? "image/*" : "video/*,audio/*,image/*,.mkv"},.svg,${RAW}`} onChange={(e) => { if (e.target.files) void take(e.target.files); e.target.value = ""; }} />
      <button type="button" onClick={() => input.current?.click()} disabled={share !== null} className="flex w-full items-center justify-center gap-2 rounded-lg border border-dashed border-white/25 py-4 text-[14px] font-medium text-text hover:border-primary">
        {share !== null ? <><Loader2 className="size-4 animate-spin" />{Math.round(share * 100)}%</> : <><Upload className="size-4" />Add your files</>}
      </button>
      <div className="flex flex-wrap gap-1 py-2">{[["", "All"], ["uploads", "Mine"], ...(picture ? [] : [["clips", "Clips"], ["exports", "Exports"]]), ["pictures", "Pictures"], ["library", "Library"]].map(([k, l]) => <Chip key={k} on={k === kind} onClick={() => setKind(k)}>{l}</Chip>)}</div>
      {!files && <Loader2 className="mx-auto mt-6 size-5 animate-spin text-muted" />}
      {files && !shown.length && <p className="py-6 text-center text-[12px] text-faint">Nothing here yet.</p>}
      <div className="grid grid-cols-2 gap-1.5">
        {shown.map((f) => (
          <button key={f.asset} type="button" onClick={() => void use(f)} title={`${f.name}: click to use it, or pull it onto the timeline`} draggable onDragStart={(e) => { e.dataTransfer.setData("text/x-clipforge", JSON.stringify({ asset: f.asset, name: f.name })); e.dataTransfer.effectAllowed = "copy"; }} className="group relative overflow-hidden rounded-md border border-white/10 bg-black/40 text-left hover:border-primary">
            <span className="flex h-[72px] items-center justify-center">{f.type === "audio" ? <Music className="size-5 text-muted" /> : <Thumb className="size-full" src={f.type === "image" ? f.url : `${asset(f.asset, "strip")}?start=${((f.duration ?? 1) / 3).toFixed(1)}&end=${((f.duration ?? 1) / 3 + 0.5).toFixed(1)}&count=1`} />}</span>
            {f.duration ? <span className="absolute right-1 top-1 rounded bg-black/70 px-1 text-[12px] tabular-nums text-white">{clock(f.duration, false)}</span> : null}
            <span className="block truncate px-1.5 py-1 text-[11.5px] text-muted group-hover:text-white">{f.name}</span>
          </button>
        ))}
      </div>
    </div>
  );
}

function Designs({ editing, doc, options, select }: { editing: Editing; doc: Doc; options: Options; select: (ids: string[]) => void }) {
  const toast = useToast();
  const [busy, setBusy] = useState("");
  const [group, setGroup] = useState("All");
  const [words, setWords] = useState<string | null>(null);
  // what is in the picture now goes into the design: the photos and the main line
  const items = doc.tracks.flatMap((t) => t.items), photos = [...new Set(items.filter((i) => i.type === "image" && i.asset && !/^(icon|background):/.test(i.asset)).map((i) => i.asset!))].slice(0, 4);
  const main = items.find((i) => i.type === "text" && i.name === "Headline") ?? [...items].filter((i) => i.type === "text").sort((a, b) => (b.size ?? 0) - (a.size ?? 0))[0];
  const text = words ?? (main?.text ?? "").replace(/\n/g, " ");
  const use = async (key: string) => {
    setBusy(key);
    try {
      const r = await api<{ doc: Doc }>("/editor/design", { body: { key, w: doc.w, h: doc.h, headline: text, photos } });
      // what was done to a photo by hand stays on it
      const own = new Map(items.filter((i) => i.type === "image" && (i.retouch || i.colour)).map((i) => [i.asset, i]));
      editing.edit(() => ({ ...r.doc, tracks: r.doc.tracks.map((t) => ({ ...t, items: t.items.map((i) => { const was = own.get(i.asset); return was && !(i as Item).colour ? { ...i, ...(was.retouch ? { retouch: was.retouch } : {}), ...(was.colour ? { colour: was.colour } : {}) } : i; }) })) }));
      select([]);
    } catch (e) { toast("error", e instanceof Error ? e.message : "That didn't work."); } finally { setBusy(""); }
  };
  const groups = ["All", ...new Set(options.designs.map((d) => d.group))];
  return (
    <div className="p-3">
      <textarea aria-label="Words for the design" rows={2} value={text} onChange={(e) => setWords(e.target.value)} placeholder="Your headline. *Stars* colour a word." className="w-full resize-y rounded-md border border-white/10 bg-black/30 px-2 py-1.5 text-[12px] text-text outline-none focus:border-primary" />
      <div className="flex flex-wrap gap-1 py-2">{groups.map((g) => <Chip key={g} on={g === group} onClick={() => setGroup(g)}>{g}</Chip>)}</div>
      <div className="grid grid-cols-2 gap-2">
        {options.designs.filter((d) => group === "All" || d.group === group).map((d) => (
          <button key={d.key} type="button" disabled={!!busy} onClick={() => void use(d.key)} title={d.about} className="relative overflow-hidden rounded-md border border-white/10 text-left hover:border-primary">
            <img alt="" loading="lazy" src={`/api/editor/designs/${d.key}/${doc.h >= doc.w ? "tall" : "wide"}.jpg`} className={clsx("w-full object-cover", doc.h >= doc.w ? "aspect-[9/16]" : "aspect-video")} />
            {busy === d.key && <span className="absolute inset-0 flex items-center justify-center bg-black/60"><Loader2 className="size-5 animate-spin" /></span>}
            <span className="block truncate px-1.5 py-1 text-[11.5px] text-muted">{d.label}</span>
          </button>
        ))}
      </div>
    </div>
  );
}

const TEXTS: { label: string; item: Partial<Item> }[] = [
  { label: "Title", item: { text: "Your title", font: "anton", size: 0.09, stroke: { colour: "#000000", width: 0.08 }, y: 0.25 } },
  { label: "Yellow and loud", item: { text: "WATCH *THIS*", font: "anton", size: 0.1, caps: true, accent: "#FFD400", stroke: { colour: "#000000", width: 0.1 }, y: 0.25 } },
  { label: "White box", item: { text: "Read this first", font: "montserrat", size: 0.045, fill: { colour: "#111111" }, box: { fill: { colour: "#FFFFFF" }, opacity: 1, pad: 0.35, radius: 0.25, each_line: true, slant: 0 }, y: 0.3 } },
  { label: "Subtitle", item: { text: "A quieter line", font: "montserrat", size: 0.035, y: 0.8 } },
  { label: "Name strip", item: { text: "Name\nwhat they do", font: "montserrat", size: 0.032, align: "left", box: { fill: { colour: "#7C3AED" }, opacity: 1, pad: 0.5, radius: 0.12, each_line: false, slant: 0 }, x: 0.3, y: 0.72, width: 0.5 } },
  { label: "Neon", item: { text: "GAME ON", font: "bebas", size: 0.11, glow: { colour: "#FF2BD6", amount: 85 }, y: 0.3 } },
  { label: "Big number", item: { text: "3", font: "anton", size: 0.3, fill: { colour: "#FFD400" }, stroke: { colour: "#000000", width: 0.05 } } },
  { label: "Quote", item: { text: "“Say it in their words.”", font: "dm_serif", size: 0.05, y: 0.45 } },
];
function Texts({ add }: { add: Add }) {
  return <Group title="Add text"><div className="flex flex-col gap-1.5">{TEXTS.map((t) => <button key={t.label} type="button" onClick={() => add({ type: "text", duration: 3, ...structuredClone(t.item) })} className="rounded-md border border-white/10 bg-white/[0.04] px-3 py-2.5 text-left hover:border-white/30"><span className="block truncate text-[14px] font-semibold text-white">{t.item.text!.replaceAll("*", "").split("\n")[0]}</span><span className="text-[12px] text-faint">{t.label}</span></button>)}</div></Group>;
}

function Stickers({ options, add, picture }: { options: Options; add: Add; picture: boolean }) {
  return (
    <>
      <Group title="Stickers"><div className="grid grid-cols-5 gap-1">{options.icons.map((i) => <button key={i.asset} type="button" aria-label={i.label} onClick={() => add({ type: "image", asset: i.asset, name: "Sticker", fit: "contain", scale: 0.25, duration: 3 })} className="aspect-square rounded-md p-1.5 hover:bg-white/10"><img alt="" loading="lazy" src={asset(i.asset, "play")} className="size-full object-contain" /></button>)}</div></Group>
      <Group title="Backgrounds"><div className="grid grid-cols-3 gap-1">{options.backgrounds.map((i) => <button key={i.asset} type="button" title={i.label} aria-label={i.label} onClick={() => add({ type: "image", asset: i.asset, name: i.label, duration: 5 })} className="h-14 overflow-hidden rounded-md border border-white/10 hover:border-primary"><img alt="" loading="lazy" src={asset(i.asset, "play")} className="size-full object-cover" /></button>)}</div></Group>
      {!picture && <Group title="Moving pictures"><div className="grid grid-cols-3 gap-1">{options.loops.map((i) => <button key={i.asset} type="button" title={i.label} aria-label={i.label} onClick={() => void about(i.asset).then((a) => add({ type: "video", asset: i.asset, name: i.label, duration: a.duration }))} className="h-14 overflow-hidden rounded-md border border-white/10 hover:border-primary"><Thumb src={`${asset(i.asset, "strip")}?start=1&end=1.5&count=1`} className="size-full" /></button>)}</div></Group>}
    </>
  );
}

function Sounds({ options, add }: { options: Options; add: Add }) {
  const player = useRef<HTMLAudioElement | null>(null);
  const [on, setOn] = useState("");
  const [busy, setBusy] = useState("");
  useEffect(() => () => player.current?.pause(), []);
  const hear = (id: string) => {
    player.current?.pause();
    if (on === id) { setOn(""); return; }
    const a = (player.current = new Audio(asset(id, "play")));
    a.onended = () => setOn("");
    setOn(id);
    void a.play().catch(() => setOn(""));
  };
  const use = async (id: string, name: string, more: Partial<Item>) => {
    setBusy(id);
    try { const a = await about(id); add({ type: "audio", asset: id, name, duration: a.duration, ...more }); } catch { /* shown by the timeline */ } finally { setBusy(""); }
  };
  const row = (id: string, name: string, about_: string, more: Partial<Item>) => (
    <div key={id} className="flex items-center gap-1 rounded-md hover:bg-white/[0.06]">
      <button type="button" aria-label={on === id ? `Stop ${name}` : `Hear ${name}`} onClick={() => hear(id)} className="p-2 text-muted hover:text-white">{on === id ? <Pause className="size-3.5" /> : <Play className="size-3.5" />}</button>
      <button type="button" onClick={() => void use(id, name, more)} className="min-w-0 flex-1 py-1.5 text-left"><span className="block truncate text-[12px] text-text">{name}</span>{about_ && <span className="block truncate text-[12px] text-faint">{about_}</span>}</button>
      {busy === id && <Loader2 className="mr-2 size-3.5 animate-spin text-muted" />}
    </div>
  );
  return (
    <>
      <Group title="Music, free to use everywhere">{options.music.map((m) => row(m.asset, m.label, m.about, { volume: 0.35, fade_in: 0.5, fade_out: 1.5, sound: { duck: true } }))}</Group>
      <Group title="Sounds">{options.sounds.map((s) => row(s.asset, s.label, "", {}))}</Group>
    </>
  );
}

function LayerList({ editing, doc, options, selected, select }: { editing: Editing; doc: Doc; options: Options; selected: string[]; select: (ids: string[]) => void }) {
  const change = (track: string, fn: (items: Item[]) => Item[]) => editing.edit((d) => ({ ...d, tracks: d.tracks.map((t) => (t.id === track ? { ...t, items: fn(t.items) } : t)) }));
  const name = (i: Item) => i.type === "text" ? (i.text ?? "").replaceAll("*", "").replace(/\n/g, " ") : i.name || (i.type === "shape" ? options.shapes.find((s) => s.key === i.shape)?.label : { video: "Video", image: "Picture", draw: "Drawing", adjust: "Colours", audio: "Sound", text: "Text" }[i.type]);
  return (
    <Group title="Layers, the top one first">
      {[...doc.tracks].reverse().map((t) => [...t.items].reverse().map((i) => {
        const n = t.items.indexOf(i);
        return (
          <div key={i.id} className={clsx("group flex h-8 items-center gap-1 rounded-md px-1.5 text-[12px]", selected.includes(i.id) ? "bg-primary-soft text-white" : "text-muted hover:bg-white/[0.05]")}>
            <button type="button" aria-label={i.hidden ? "Show" : "Hide"} onClick={() => change(t.id, (l) => l.map((x) => (x.id === i.id ? { ...x, hidden: !x.hidden || undefined } : x)))}>{i.hidden ? <EyeOff className="size-3.5" /> : <Eye className="size-3.5" />}</button>
            <button type="button" onClick={(e) => select(e.shiftKey ? [...selected, i.id] : [i.id])} className="min-w-0 flex-1 truncate text-left">{name(i)}</button>
            {doc.kind === "picture" && <>
              <button type="button" aria-label="Higher" disabled={n === t.items.length - 1} onClick={() => change(t.id, (l) => { const o = [...l]; [o[n], o[n + 1]] = [o[n + 1], o[n]]; return o; })} className="opacity-0 disabled:!opacity-20 group-hover:opacity-100"><ArrowUp className="size-3.5" /></button>
              <button type="button" aria-label="Lower" disabled={!n} onClick={() => change(t.id, (l) => { const o = [...l]; [o[n], o[n - 1]] = [o[n - 1], o[n]]; return o; })} className="opacity-0 disabled:!opacity-20 group-hover:opacity-100"><ArrowDown className="size-3.5" /></button>
            </>}
            <button type="button" aria-label={i.locked ? "Unlock" : "Lock"} onClick={() => change(t.id, (l) => l.map((x) => (x.id === i.id ? { ...x, locked: !x.locked || undefined } : x)))} className={clsx(!i.locked && "opacity-0 group-hover:opacity-100")}>{i.locked ? <Lock className="size-3.5" /> : <LockOpen className="size-3.5" />}</button>
            <button type="button" aria-label="Delete" onClick={() => change(t.id, (l) => l.filter((x) => x.id !== i.id))} className="opacity-0 hover:text-danger group-hover:opacity-100"><Trash2 className="size-3.5" /></button>
          </div>
        );
      }))}
      {!doc.tracks.some((t) => t.items.length) && <p className="py-4 text-center text-[12px] text-faint">Empty so far.</p>}
    </Group>
  );
}

export const fresh = (item: Partial<Item> & { type: Item["type"] }, start: number): Item => {
  const base: any = { id: newId(), start, duration: 3 };
  if (item.type !== "audio") Object.assign(base, { x: 0.5, y: 0.5, scale: 1, rotate: 0, opacity: 1, blend: "normal" });
  if (item.type === "video" || item.type === "audio") Object.assign(base, { in: 0, speed: 1, volume: 1, fade_in: 0, fade_out: 0 });
  if (item.type === "video" || item.type === "image") base.fit = "cover";
  if (item.type === "text") Object.assign(base, { text: "Text", font: "anton", size: 0.08, fill: { colour: "#FFFFFF" }, accent: "#FFD400", align: "center", width: 0.86, line: 1.05, spacing: 0 });
  if (item.type === "shape") Object.assign(base, { shape: "rect", w: 0.3, h: 0.2, fill: { colour: "#FF3B30" }, filled: true, radius: 0, thick: 0.08 });
  if (item.type === "draw") base.strokes = [];
  return { ...base, ...item } as Item;
};
