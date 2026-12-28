"use client";

import clsx from "clsx";
import { ArrowLeft, Check as Tick, ClipboardPaste, Copy, Download, Eye, Grid3x3, History, Loader2, Magnet, MapPin, Mic, MicOff, Pause, Play, Plus, Redo2, RotateCcw, Scissors, SkipBack, SlidersHorizontal, Trash2, TriangleAlert, Undo2, Volume2 } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, timeAgo } from "@/lib/api";
import { useToast } from "../toast";
import { Button, LinkButton, Modal, ProgressBar } from "../ui";
import { Check, Chip, Group, Pick, Slide } from "./fields";
import { Inspector } from "./Inspector";
import { type Add, Library, fresh } from "./Library";
import { type Doc, type Item, type Move, type Project, allItems, asset, cards, change, changeAll, clamp, clock, copyOf, cutOut, endOf, find, lengthOf, lookOf, newId, place, played, removeItems, sourceTime, split, together } from "./model";
import { Player } from "./player";
import { Stage, type Tool } from "./Stage";
import { type Job, type Saving, about, factsOf, finished, forget, useAbout, useOptions, useProject } from "./state";
import { Timeline } from "./Timeline";

const SAVING: Record<Saving, string> = { saved: "Saved", saving: "Saving…", waiting: "Saving…", failed: "Not saved, trying again", changed: "Changed in another window" };
let held: Item[] = [];
let look: Item | null = null;

/** A panel on a small screen: over the lower half, so the picture stays in view. */
const SHEET = "fixed inset-x-0 bottom-0 z-40 h-[52vh] overflow-hidden rounded-t-2xl border-t shadow-pop";

export function Editor({ id }: { id: string }) {
  const editing = useProject(id);
  useEffect(() => { if (editing.brought) toast("success", "Your last changes hadn't been saved when this was closed. They are back. Ctrl+Z takes them away."); }, [editing.brought]);
  const { doc, project, error, saving, edit } = editing;
  const options = useOptions();
  const toast = useToast();
  const [time, setTime] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [selected, setSelected] = useState<string[]>([]);
  const [tool, setTool] = useState<Tool>({ kind: "select" });
  const [zoom, setZoom] = useState(0);
  const [snap, setSnap] = useState(true);
  const [guides, setGuides] = useState(false);
  const [sheet, setSheet] = useState<"" | "add" | "change">("");
  const [panel, setPanel] = useState<"" | "export" | "versions" | "crop" | "transition">("");
  const [onCut, setOnCut] = useState("");
  const [busy, setBusy] = useState("");
  const canvas = useRef<HTMLCanvasElement>(null);
  const player = useRef<Player | null>(null);
  const textBox = useRef<HTMLTextAreaElement>(null);
  const video = doc?.kind === "video", length = doc ? lengthOf(doc) : 0;
  const now = useRef(0);
  now.current = time;

  const files = useMemo(() => (doc ? [...new Set(allItems(doc).filter((i) => i.asset).map((i) => i.asset!))] : []), [doc]);
  const facts = useAbout(files);
  const select = useCallback((ids: string[]) => setSelected((old) => (old.length === ids.length && old.every((x, i) => x === ids[i]) ? old : ids)), []);
  useEffect(() => { if (doc && selected.some((s) => !find(doc, s))) setSelected((s) => s.filter((x) => find(doc, x))); }, [doc, selected]);
  useEffect(() => { if (doc && !zoom) setZoom(clamp((window.innerWidth - 260) / Math.max(4, lengthOf(doc) * 1.1), 2, 160)); }, [doc, zoom]);

  // the player
  useEffect(() => {
    if (!doc || !canvas.current || doc.kind !== "video") return;
    if (!player.current) {
      player.current = new Player(id, doc, options, canvas.current);
      player.current.onTime = (t, on) => { setTime(t); setPlaying(on); };
    } else player.current.update(doc, options);
  }, [doc, options, id]);
  useEffect(() => () => { player.current?.close(); player.current = null; }, []);
  const seek = useCallback((t: number) => { const at = Math.max(0, t); player.current?.seek(at); setTime(at); }, []);
  const toggle = useCallback(() => { const p = player.current; if (!p) return; setTool({ kind: "select" }); if (p.playing) p.stop(); else { p.time = now.current; void p.play(now.current).catch(() => toast("error", "The browser didn't let the sound start. Click Play once more.")); } }, [toast]);

  // files the browser can't play quickly get a light copy, made in the background
  const asked = useRef(new Set<string>());
  useEffect(() => {
    for (const f of files) {
      const a = facts.get(f);
      if (!a || a.ready || a.type === "image" || asked.current.has(f)) continue;
      asked.current.add(f);
      setBusy("Making a light copy to edit with…");
      void api<{ job_id: string }>(`/editor/files/${encodeURIComponent(f)}/light`, { method: "POST" }).then((r) => finished(r.job_id)).then(() => { forget(f); void about(f); player.current?.renew(f); }, () => toast("info", "One file may stutter while you play it here. The export isn't affected.")).finally(() => setBusy(""));
    }
  }, [files, facts, toast, doc]);

  const add: Add = useCallback((part, after) => {
    const d = editing.now.current;
    if (!d) return;
    const it = fresh(part, d.kind === "picture" ? 0 : Math.round(now.current * 1000) / 1000);
    if (d.kind === "video" && it.type === "video" && d.tracks[0]?.type === "visual") {  // videos line up on the first track
      const main = d.tracks[0], end = Math.max(0, ...main.items.map(endOf));
      if (!allItems(d).length && !/^(loop|background):/.test(it.asset ?? "")) { const a = factsOf(it.asset); if (a?.width) edit((x) => ({ ...x, ...shapeFor(x, a.width, a.height) })); }
      if (now.current >= end - 0.05 || !main.items.some((i) => i.start < now.current + it.duration && endOf(i) > now.current)) it.start = now.current >= end - 0.05 ? end : now.current;
      edit((x) => place(x, [it], it.start >= end - 0.05 ? main.id : x.tracks.filter((t) => t.type === "visual")[1]?.id));
    } else edit((x) => place(x, [it]));
    select([it.id]);
    after?.(it.id);
  }, [edit, editing.now, select]);

  // ---------------------------------------------------------------- what the buttons and keys do
  const cut = useCallback(() => {
    const d = editing.now.current;
    if (!d) return;
    const t = now.current, under = allItems(d).filter((i) => t > i.start + 0.02 && t < endOf(i) - 0.02).map((i) => i.id);
    const ids = selected.some((s) => under.includes(s)) ? together(d, selected) : under;
    let made: string[] = [];
    edit((x) => { const r = split(x, ids, Math.round(t * x.fps) / x.fps); made = r.made; return r.doc; });
    if (made.length && selected.length) select(made);
  }, [edit, editing.now, select, selected]);
  const remove = useCallback((close: boolean) => { if (!selected.length) return; edit((d) => removeItems(d, together(d, selected).filter((s) => !find(d, s)?.locked), close)); select([]); }, [edit, select, selected]);
  const copy = useCallback(() => { const d = editing.now.current; if (d && selected.length) { held = structuredClone(allItems(d).filter((i) => selected.includes(i.id))); look = held[0]; } }, [editing.now, selected]);
  const paste = useCallback(() => { if (!held.length) return; const made = copyOf(held, now.current).filter((i) => editing.now.current?.kind === "video" || (i.type !== "video" && i.type !== "audio")); if (editing.now.current?.kind === "picture") made.forEach((i) => { i.x = (i.x ?? 0.5) + 0.03; i.y = (i.y ?? 0.5) + 0.03; }); edit((d) => place(d, made)); select(made.map((i) => i.id)); }, [edit, editing.now, select]);
  const double = useCallback(() => { const d = editing.now.current; if (!d || !selected.length) return; const mine = allItems(d).filter((i) => selected.includes(i.id)); const made = copyOf(mine, d.kind === "video" ? Math.max(...mine.map(endOf)) : 0); if (d.kind === "picture") made.forEach((i) => { i.x = (i.x ?? 0.5) + 0.03; i.y = (i.y ?? 0.5) + 0.03; }); edit((x) => place(x, made)); select(made.map((i) => i.id)); }, [edit, editing.now, select, selected]);

  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement;
      if (/^(textarea|select)$/i.test(el.tagName) || (el.tagName === "INPUT" && (el as HTMLInputElement).type !== "range" && (el as HTMLInputElement).type !== "checkbox") || panel) return;
      const mod = e.ctrlKey || e.metaKey, k = e.key.toLowerCase();
      const d = editing.now.current;
      if (!d) return;
      const go = (fn: () => void) => { e.preventDefault(); fn(); };
      if (mod && k === "z") return go(e.shiftKey ? editing.redo : editing.undo);
      if (mod && k === "y") return go(editing.redo);
      if (mod && k === "s") return go(() => void editing.save());
      if (mod && k === "c") return go(copy);
      if (mod && k === "x") return go(() => { copy(); remove(false); });
      if (mod && k === "v") return go(paste);
      if (mod && k === "d") return go(double);
      if (mod && k === "a") return go(() => select(allItems(d).map((i) => i.id)));
      if (mod && k === "g") return go(() => { const g = e.shiftKey ? undefined : newId(); edit((x) => changeAll(x, selected, (i) => { const o = { ...i, group: g }; if (!g) delete o.group; return o; })); });
      if (mod) return;
      if (k === "delete" || k === "backspace") return go(() => remove(e.shiftKey));
      if (k === "escape") return go(() => { setTool({ kind: "select" }); select([]); });
      if (d.kind === "picture" || (selected.length && e.altKey)) {
        const move = { arrowleft: [-1, 0], arrowright: [1, 0], arrowup: [0, -1], arrowdown: [0, 1] }[k];
        if (move && selected.length) return go(() => { const s = e.shiftKey ? 10 : 1; edit((x) => changeAll(x, selected, (i) => ({ ...i, x: (i.x ?? 0.5) + (move[0] * s) / x.w, y: (i.y ?? 0.5) + (move[1] * s) / x.h })), "nudge"); });
      }
      if (d.kind !== "video") return;
      if (k === " " || k === "k") return go(toggle);
      if (k === "s") return go(cut);
      if (k === "m") return go(() => edit((x) => ({ ...x, markers: [...x.markers, { t: now.current, label: "", colour: "#FFD400" }].sort((a, b) => a.t - b.t) })));
      if (k === "n") return go(() => setSnap((s) => !s));
      if (k === "q" || k === "w") return go(() => { const t = now.current, under = allItems(d).filter((i) => t > i.start + 0.02 && t < endOf(i) - 0.02 && (!selected.length || selected.includes(i.id))); if (under.length !== 1) return; const i = under[0]; edit((x) => cutOut(x, [k === "q" ? [i.start, t] : [t, endOf(i)]])); if (k === "q") seek(i.start); });
      if (k === "home") return go(() => seek(0));
      if (k === "end") return go(() => seek(lengthOf(d)));
      if (k === "arrowleft" || k === "arrowright") return go(() => seek(now.current + (k === "arrowleft" ? -1 : 1) * (e.shiftKey ? 1 : 1 / d.fps)));
      if (k === "arrowup" || k === "arrowdown") return go(() => { const edges = [...new Set([0, ...allItems(d).flatMap((i) => [i.start, endOf(i)])])].sort((a, b) => a - b); const t = now.current; const to = k === "arrowup" ? edges.findLast((x) => x < t - 0.01) : edges.find((x) => x > t + 0.01); if (to !== undefined) seek(to); });
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [copy, cut, double, edit, editing, panel, paste, remove, seek, select, selected, toggle]);

  const draw = () => { add({ type: "draw", name: "Drawing", duration: 4 }, () => setTool({ kind: "draw", colour: "#FF3B30", size: 14, soft: 0.1, opacity: 1, erase: false })); };
  const onFollow = async (box: number[], item: string) => {
    const d = editing.now.current!, t = now.current;
    const under = d.tracks.filter((x) => x.type === "visual").flatMap((x) => x.items).filter((i) => i.type === "video" && i.id !== item && t >= i.start && t < endOf(i));
    const v = under.at(-1);
    if (!v) { toast("info", "There is no video under this at this moment."); return; }
    setBusy("Following it through the video…");
    try {
      const r = await api<{ keyframes: Item["keyframes"]; until: number; whole: boolean }>(`/editor/projects/${id}/follow`, { body: { doc: d, video: v.id, item, t, box } });
      edit((x) => change(x, item, (i) => ({ ...i, keyframes: { ...i.keyframes, ...r.keyframes } })));
      toast(r.whole ? "success" : "info", r.whole ? "It stays on it now." : `It stays on it until ${clock(r.until)}; there it was lost.`);
    } catch (e) { toast("error", e instanceof Error ? e.message : "That didn't work."); } finally { setBusy(""); }
  };

  if (error) return <Shell><div className="flex h-full flex-col items-center justify-center gap-3 text-center"><TriangleAlert className="size-6 text-danger" /><p className="text-[14px]">{error}</p><div className="flex gap-2"><Button size="sm" onClick={editing.load}>Try again</Button><Link href="/editor" className="rounded-lg px-3 py-1.5 text-[13px] text-muted hover:text-white">All projects</Link></div></div></Shell>;
  if (!doc || !options || !project) return <Shell><Loader2 className="absolute left-1/2 top-1/2 size-6 animate-spin text-muted" aria-label="Loading" /></Shell>;
  const one = selected.length === 1 ? find(doc, selected[0]) : undefined;

  return (
    <Shell>
      <header className="flex h-12 shrink-0 items-center gap-1 border-b border-white/10 px-2">
        <Link href="/editor" aria-label="All projects" className="rounded-md p-2 text-muted hover:bg-white/10 hover:text-white"><ArrowLeft className="size-4" /></Link>
        <Title project={project} rename={editing.rename} />
        <span role="status" className={clsx("ml-1 hidden items-center gap-1 text-[11px] sm:flex", saving === "failed" || saving === "changed" ? "text-warning" : "text-faint")}>{saving === "saved" ? <Tick className="size-3" /> : saving === "saving" || saving === "waiting" ? <Loader2 className="size-3 animate-spin" /> : <TriangleAlert className="size-3" />}{SAVING[saving]}</span>
        {saving === "changed" && <button type="button" onClick={editing.load} className="rounded bg-white/10 px-2 py-0.5 text-[11px]">Load it again</button>}
        <span className="mx-auto truncate px-2 text-[12px] text-primary">{busy && <span className="flex items-center gap-1.5"><Loader2 className="size-3.5 animate-spin" />{busy}</span>}{tool.kind === "follow" && "Draw a box around what it should follow"}{tool.kind === "pick" && "Click the colour in the picture"}</span>
        <Act label="Undo (Ctrl+Z)" onClick={editing.undo} disabled={!editing.canUndo}><Undo2 className="size-4" /></Act>
        <Act label="Redo (Ctrl+Y)" onClick={editing.redo} disabled={!editing.canRedo}><Redo2 className="size-4" /></Act>
        <Act label="Earlier versions" onClick={() => setPanel("versions")}><History className="size-4" /></Act>
        <Act label={doc.h > doc.w ? "Show where the buttons of TikTok, Reels and Shorts lie" : "Show the thirds"} on={guides} onClick={() => setGuides(!guides)}><Grid3x3 className="size-4" /></Act>
        <Button size="sm" className="ml-1" icon={<Download className="size-4" />} onClick={() => { player.current?.stop(); void editing.save(); setPanel("export"); }} disabled={!allItems(doc).length}>{project.cover ? "Use it" : "Export"}</Button>
      </header>
      <div className="flex min-h-0 flex-1">
        {sheet && <button type="button" aria-label="Close" className="fixed inset-0 z-30 lg:hidden" onClick={() => setSheet("")} />}
        <aside className={clsx("shrink-0 border-white/10 bg-[#12132b] md:static md:z-auto md:block md:h-auto md:w-[290px] md:rounded-none md:border-r md:border-t-0", sheet === "add" ? SHEET : "hidden")}><Library editing={editing} doc={doc} options={options} add={(i, after) => { add(i, after); setSheet(""); }} selected={selected} select={select} onDraw={() => { draw(); setSheet(""); }} captions={<Captions editing={editing} doc={doc} select={select} setBusy={setBusy} selected={selected} />} /></aside>
        <div className="flex min-w-0 flex-1 flex-col">
          <Stage editing={editing} doc={doc} options={options} time={time} playing={playing} canvas={canvas} selected={selected} select={select} tool={tool} setTool={setTool} onFollow={(b, i) => void onFollow(b, i)} onEditText={() => requestAnimationFrame(() => { textBox.current?.focus(); textBox.current?.select(); })} guides={guides} />
          <div className="flex h-10 shrink-0 items-center gap-0.5 border-y border-white/10 bg-[#12132b] px-2">
            {video && <><Act label="To the start (Home)" onClick={() => seek(0)}><SkipBack className="size-4" /></Act><Act label={playing ? "Pause (Space)" : "Play (Space)"} onClick={toggle} disabled={!length}>{playing ? <Pause className="size-5" /> : <Play className="size-5" />}</Act>
              <span className="mx-1 whitespace-nowrap text-[12px] tabular-nums text-text">{clock(time)} <span className="text-faint">/ {clock(length)}</span></span><Meter player={player} on={playing} /><i className="mx-1 h-5 w-px bg-white/10" />
              <Act label="Cut here (S)" onClick={cut} disabled={!length}><Scissors className="size-4" /></Act></>}
            <Act label="Delete (Del); with Shift the gap closes too" onClick={() => remove(false)} disabled={!selected.length}><Trash2 className="size-4" /></Act>
            <Act label="Double (Ctrl+D)" onClick={double} disabled={!selected.length}><Copy className="size-4" /></Act>
            <Act label="Give it the look of what was copied last" onClick={() => look && edit((d) => changeAll(d, selected, (i) => lookOf(look!, i)))} disabled={!selected.length || !look}><ClipboardPaste className="size-4" /></Act>
            {video && <>
              <Act label="Marker (M)" onClick={() => edit((x) => ({ ...x, markers: [...x.markers, { t: time, label: "", colour: "#FFD400" }].sort((a, b) => a.t - b.t) }))}><MapPin className="size-4" /></Act>
              {one?.type === "video" && facts.get(one.asset!)?.has_audio && !one.muted && <button type="button" onClick={() => { const a = fresh({ type: "audio", asset: one.asset, in: one.in, speed: one.speed, speed_curve: one.speed_curve, reverse: one.reverse, volume: one.volume, fade_in: one.fade_in, fade_out: one.fade_out, sound: one.sound, duration: one.duration, name: `Sound of ${one.name ?? "video"}` }, one.start); edit((d) => place(change(d, one.id, (i) => ({ ...i, muted: true })), [a])); }} className="hidden items-center gap-1 whitespace-nowrap rounded px-2 py-1 text-[11px] text-muted hover:bg-white/10 hover:text-white lg:flex"><Volume2 className="size-3.5" />Sound on its own</button>}
              {one?.type === "video" && <button type="button" onClick={() => { const t = clamp(time - one.start, 0, one.duration), src = sourceTime(one, t); edit((d) => { let x = split(d, [one.id], one.start + t).doc; const f = fresh({ type: "video", asset: one.asset, freeze: true, in: src, duration: 1.5, name: "Still picture", fit: one.fit, crop: one.crop, colour: one.colour, muted: true, x: one.x, y: one.y, scale: one.scale }, one.start + t); x = { ...x, tracks: x.tracks.map((tr) => (tr.items.some((i) => i.id === one.id) ? { ...tr, items: tr.items.map((i) => (i.start >= one.start + t - 0.01 && i.id !== one.id ? { ...i, start: i.start + 1.5 } : i)) } : tr)) }; const home = x.tracks.find((tr) => tr.items.some((i) => i.id === one.id)); return place(x, [f], home?.id); }); }} className="hidden whitespace-nowrap rounded px-2 py-1 text-[11px] text-muted hover:bg-white/10 hover:text-white lg:block">Still picture</button>}
              <Act label="Things catch on to each other (N)" on={snap} onClick={() => setSnap(!snap)}><Magnet className="size-4" /></Act>
              <Voice time={time} play={() => player.current && !player.current.playing && toggle()} stop={() => player.current?.stop()} done={(file, start) => { void about(file).then((a) => { const it = fresh({ type: "audio", asset: file, duration: a.duration, name: "My voice", sound: { denoise: 30 } }, start); edit((d) => place(d, [it])); select([it.id]); }); }} />
              <input type="range" aria-label="How large the timeline is" min={0} max={100} value={(Math.log(zoom || 1) / Math.log(600)) * 100} onChange={(e) => setZoom(600 ** (Number(e.target.value) / 100))} className="cf-slide ml-auto hidden w-24 sm:block" />
              <button type="button" onClick={() => setZoom(clamp((window.innerWidth - 260) / Math.max(1, length * 1.05), 1, 600))} className="rounded px-1.5 py-1 text-[11px] text-muted hover:text-white">Fit</button>
            </>}
          </div>
          {video && <div className="h-[34vh] min-h-40 shrink-0"><Timeline editing={editing} doc={doc} options={options} facts={facts} time={time} seek={seek} playing={playing} selected={selected} select={select} zoom={zoom || 40} setZoom={setZoom} snap={snap} onTransition={(i) => { setOnCut(i); setPanel("transition"); }} /></div>}
          {video && playing && Player.simpler(doc) && <p className="shrink-0 bg-[#12132b] px-3 pb-1 text-[11px] text-faint"><Eye className="mr-1 inline size-3" />While it plays, some effects are left out. Pause to see the exact picture; the export has everything.</p>}
          {/* no room beside the picture on a phone or tablet: the panels come up from below */}
          <nav className="flex shrink-0 gap-2 border-t border-white/10 bg-[#12132b] p-2 lg:hidden">
            <button type="button" onClick={() => setSheet("add")} className="flex h-10 flex-1 items-center justify-center gap-2 rounded-lg bg-white/10 text-[13px] font-medium md:hidden"><Plus className="size-4" />Add</button>
            <button type="button" onClick={() => setSheet("change")} className="flex h-10 flex-1 items-center justify-center gap-2 rounded-lg bg-white/10 text-[13px] font-medium"><SlidersHorizontal className="size-4" />{selected.length ? "Change it" : "Settings"}</button>
          </nav>
        </div>
        <aside className={clsx("shrink-0 border-white/10 bg-[#12132b] lg:static lg:z-auto lg:block lg:h-auto lg:w-[310px] lg:rounded-none lg:border-l lg:border-t-0", sheet === "change" ? SHEET : "hidden")}><Inspector editing={editing} doc={doc} options={options} time={time} selected={selected} tool={tool} setTool={(t) => { setTool(t); if (t.kind !== "select") setSheet(""); }} textBox={textBox} onCrop={() => setPanel("crop")} onDesign={doc.kind === "picture" ? () => undefined : undefined} /></aside>
      </div>
      {panel === "export" && <Export project={project} doc={doc} editing={editing} onClose={() => setPanel("")} />}
      {panel === "versions" && <Versions id={id} onClose={() => setPanel("")} back={(p) => { editing.load(); void p; setPanel(""); }} save={editing.save} />}
      {panel === "crop" && one && <CropBox it={one} time={time} doc={doc} onClose={() => setPanel("")} done={(crop) => { edit((d) => change(d, one.id, (i) => { const o = { ...i, crop }; if (!crop) delete o.crop; return o as Item; })); setPanel(""); }} />}
      {panel === "transition" && <Modal open title="Between the two" onClose={() => setPanel("")}><Between doc={doc} id={onCut} options={options.transitions} set={(m) => edit((d) => change(d, onCut, (i) => { const o = { ...i, transition: m }; if (!m) delete o.transition; return o; }), "transition")} all={(m) => edit((d) => ({ ...d, tracks: d.tracks.map((t) => (t.items.some((i) => i.id === onCut) ? { ...t, items: t.items.map((i, n) => (n && Math.abs(endOf(t.items[n - 1]) - i.start) < 0.08 ? { ...i, transition: m } : i)) } : t)) }))} /></Modal>}
    </Shell>
  );
}

const shapeFor = (d: Doc, w: number, h: number) => (d.w > d.h) === (w > h) ? {} : h >= w ? { w: 1080, h: 1920 } : { w: 1920, h: 1080 };

function Shell({ children }: { children: React.ReactNode }) {
  return <div className="ink fixed inset-0 z-40 flex flex-col overflow-hidden bg-[#0b0b18] text-text" data-testid="editor">{children}</div>;
}

function Act({ label, onClick, disabled, on, children }: { label: string; onClick: () => void; disabled?: boolean; on?: boolean; children: React.ReactNode }) {
  return <button type="button" title={label} aria-label={label} aria-pressed={on} disabled={disabled} onClick={onClick} className={clsx("shrink-0 rounded-md p-1.5 transition-colors disabled:opacity-30", on ? "bg-primary-soft text-primary" : "text-muted enabled:hover:bg-white/10 enabled:hover:text-white")}>{children}</button>;
}

function Title({ project, rename }: { project: Project; rename: (t: string) => Promise<void> }) {
  const [text, setText] = useState(project.title);
  useEffect(() => setText(project.title), [project.title]);
  return <input aria-label="Name of the project" value={text} maxLength={200} onChange={(e) => setText(e.target.value)} onBlur={() => text.trim() && text !== project.title && void rename(text)} onKeyDown={(e) => e.key === "Enter" && (e.target as HTMLInputElement).blur()} className="w-40 min-w-0 truncate rounded-md bg-transparent px-2 py-1 text-[13px] font-medium text-white outline-none hover:bg-white/5 focus:bg-white/10 sm:w-64" />;
}

function Meter({ player, on }: { player: React.RefObject<Player | null>; on: boolean }) {
  const bar = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    if (!on) { if (bar.current) bar.current.style.width = "0%"; return; }
    let raf = 0, held_ = 0;
    const go = () => { held_ = Math.max(player.current?.level() ?? 0, held_ * 0.92); if (bar.current) { bar.current.style.width = `${held_ * 100}%`; bar.current.style.background = held_ > 0.97 ? "#ff6b6b" : held_ > 0.8 ? "#ffd400" : "#3ccf7f"; } raf = requestAnimationFrame(go); };
    go();
    return () => cancelAnimationFrame(raf);
  }, [on, player]);
  return <span title="How loud it is" className="hidden h-1.5 w-16 overflow-hidden rounded-full bg-white/10 md:block"><span ref={bar} className="block h-full rounded-full" /></span>;
}

function Between({ doc, id, options, set, all }: { doc: Doc; id: string; options: { key: string; label: string; group?: string }[]; set: (m?: Move) => void; all: (m: Move) => void }) {
  const m = find(doc, id)?.transition;
  return (
    <div className="space-y-3">
      {[...new Set(options.map((o) => o.group))].map((g) => <div key={g}><p className="mb-1 text-[12px] font-medium text-muted">{g}</p><div className="flex flex-wrap gap-1.5">{options.filter((o) => o.group === g).map((o) => <button key={o.key} type="button" aria-pressed={m?.type === o.key} onClick={() => set({ type: o.key, duration: m?.duration ?? 0.5 })} className={clsx("rounded-lg border px-2.5 py-1.5 text-[12px]", m?.type === o.key ? "border-primary bg-primary-soft text-primary" : "border-border text-muted hover:text-text")}>{o.label}</button>)}</div></div>)}
      {m && <label className="flex items-center gap-3 text-[13px]">How long<input type="range" min={0.1} max={2} step={0.05} value={m.duration} onChange={(e) => set({ ...m, duration: Number(e.target.value) })} className="flex-1 accent-[#7c3aed]" /><span className="w-12 tabular-nums">{m.duration.toFixed(2)} s</span></label>}
      {m && <div className="flex gap-2"><Button size="sm" variant="secondary" onClick={() => all(m)}>Use it on every cut of this track</Button><Button size="sm" variant="ghost" onClick={() => set(undefined)}>None</Button></div>}
    </div>
  );
}

// ------------------------------------------------------------------ captions and pauses
type Word = { text: string; start: number; end: number };
function Captions({ editing, doc, select, setBusy, selected }: { editing: ReturnType<typeof useProject>; doc: Doc; select: (ids: string[]) => void; setBusy: (t: string) => void; selected: string[] }) {
  const toast = useToast();
  const [most, setMost] = useState(4);
  const [language, setLanguage] = useState("auto");
  const [working, setWorking] = useState(false);
  const [least, setLeast] = useState(0.5);
  const spoken = allItems(doc).filter((i) => (i.type === "video" || i.type === "audio") && !i.muted && !i.freeze && !i.reverse && !/^(sfx|music|loop):/.test(i.asset ?? "") && factsOf(i.asset)?.has_audio && !i.sound?.duck);
  const mine = spoken.filter((i) => selected.includes(i.id)), from = mine.length ? mine : spoken;
  /** A second of the file as a second of the timeline. */
  const back = (i: Item, s: number) => { let lo = 0, hi = i.duration; for (let n = 0; n < 40; n++) { const mid = (lo + hi) / 2; if ((i.in ?? 0) + played(i, mid) < s) lo = mid; else hi = mid; } return i.start + (lo + hi) / 2; };
  const write = async () => {
    setWorking(true);
    try {
      const all: Word[] = [];
      for (const i of from) {
        const a = i.in ?? 0, b = a + played(i, i.duration);
        setBusy("Listening to what is said…");
        const { job_id } = await api<{ job_id: string }>(`/editor/files/${encodeURIComponent(i.asset!)}/words`, { body: { language, start: a, end: b } });
        const r = await finished(job_id, (j: Job) => setBusy(`${j.label ?? "Listening"} ${Math.round(j.progress * 100)}%`)).catch((e) => { if (/No speech/.test(String(e))) return { words: [] }; throw e; });
        for (const w of r.words as Word[]) { const s = back(i, Math.max(a, w.start)), e = back(i, Math.min(b, w.end)); if (e - s > 0.02) all.push({ text: w.text, start: s, end: e }); }
      }
      if (!all.length) { toast("info", "No speech was found."); return; }
      const made = cards(all.sort((x, y) => x.start - y.start), most).map((c) => fresh({ type: "text", text: c.text, duration: Math.round((c.end - c.start) * 1000) / 1000, font: "montserrat", size: 0.045, stroke: { colour: "#000000", width: 0.12 }, y: 0.74, group: "captions" }, c.start));
      editing.edit((d) => ({ ...d, tracks: [...d.tracks.filter((t) => t.name !== "Captions").flatMap((t) => [t]), { id: newId(), type: "visual" as const, name: "Captions", items: made }].sort((a, b) => (a.type === b.type ? 0 : a.type === "audio" ? 1 : -1)) }));
      select([made[0].id]);
      toast("success", `${made.length} captions written. Change one, or choose several to change them together.`);
    } catch (e) { toast("error", e instanceof Error ? e.message : "That didn't work."); } finally { setWorking(false); setBusy(""); }
  };
  const quiet = async () => {
    setWorking(true); setBusy("Looking for pauses…");
    try {
      const spans: number[][] = [];
      for (const i of from) { const a = i.in ?? 0, b = a + played(i, i.duration); const r = await api<{ pauses: number[][] }>(`/editor/files/${encodeURIComponent(i.asset!)}/pauses?start=${a.toFixed(2)}&end=${b.toFixed(2)}&least=${least}`); spans.push(...r.pauses.map(([x, y]) => [back(i, x), back(i, y)])); }
      // a pause of one voice isn't a pause when somebody else speaks in it
      const talking = from.length < 2 ? spans : common(from, spans);
      if (!talking.length) { toast("info", "There are no pauses this long."); return; }
      const before = lengthOf(editing.now.current!);
      editing.edit((d) => cutOut(d, talking));
      toast("success", `${talking.length} pauses cut out, ${(before - lengthOf(editing.now.current!)).toFixed(1)} s shorter. Ctrl+Z brings them back.`);
    } catch (e) { toast("error", e instanceof Error ? e.message : "That didn't work."); } finally { setWorking(false); setBusy(""); }
  };
  const track = doc.tracks.find((t) => t.name === "Captions");
  return (
    <>
      <Group title="Write the captions by itself">
        <Pick label="Language" value={language} onChange={setLanguage} options={[["auto", "Hear it by itself"], ["en", "English"], ["hi", "Hindi"], ["ur", "Urdu"], ["es", "Spanish"], ["fr", "French"], ["de", "German"], ["pt", "Portuguese"], ["ar", "Arabic"], ["tr", "Turkish"], ["id", "Indonesian"]].map(([key, label]) => ({ key, label }))} />
        <Slide label="Words at once" value={most} min={1} max={12} rest={4} onChange={setMost} />
        <Button size="sm" className="mt-2 w-full" loading={working} disabled={!from.length} onClick={() => void write()}>{track ? "Write them again" : "Write captions"}</Button>
        {!from.length && <p className="pt-2 text-[11px] text-faint">Put a video with speech on the timeline first.</p>}
        {track && track.items.length > 0 && <div className="flex flex-wrap gap-1 pt-2"><Chip onClick={() => select(track.items.map((i) => i.id))}>Choose all captions</Chip><Chip onClick={() => editing.edit((d) => ({ ...d, tracks: d.tracks.filter((t) => t.name !== "Captions") }))}>Take them away</Chip></div>}
      </Group>
      {track && track.items.length > 0 && <Group title="The words">{track.items.map((i) => <div key={i.id} className="flex items-center gap-1.5 py-0.5"><button type="button" onClick={() => select([i.id])} className="w-10 shrink-0 text-left text-[10px] tabular-nums text-faint hover:text-white">{clock(i.start)}</button><input aria-label={`Caption at ${clock(i.start)}`} value={i.text ?? ""} onChange={(e) => editing.edit((d) => change(d, i.id, (x) => ({ ...x, text: e.target.value })), `cap${i.id}`)} className="h-7 min-w-0 flex-1 rounded bg-white/[0.06] px-2 text-[12px] text-text outline-none focus:ring-1 focus:ring-primary" /></div>)}</Group>}
      <Group title="Pauses">
        <Slide label="Longer than" value={least} min={0.2} max={2} step={0.05} rest={0.5} unit="s" onChange={setLeast} />
        <Button size="sm" variant="secondary" className="mt-2 w-full" loading={working} disabled={!from.length} onClick={() => void quiet()}>Cut the pauses out</Button>
        <p className="pt-1.5 text-[11px] text-faint">{mine.length ? "Only in what is chosen." : "In everything with speech."}</p>
      </Group>
    </>
  );
}

/** The stretches in which everybody who is there is quiet. */
function common(from: Item[], spans: number[][]): number[][] {
  const edges = [...new Set(spans.flat())].sort((a, b) => a - b), out: number[][] = [];
  for (let n = 1; n < edges.length; n++) {
    const [a, b] = [edges[n - 1], edges[n]], m = (a + b) / 2, there = from.filter((i) => m > i.start && m < endOf(i)).length;
    if (there && spans.filter(([x, y]) => m > x && m < y).length >= there) { const last = out.at(-1); if (last && Math.abs(last[1] - a) < 1e-6) last[1] = b; else out.push([a, b]); }
  }
  return out;
}

/** Speak over the video: it plays while you speak. */
function Voice({ time, play, stop, done }: { time: number; play: () => void; stop: () => void; done: (asset: string, start: number) => void }) {
  const toast = useToast();
  const [on, setOn] = useState(false);
  const rec = useRef<MediaRecorder | null>(null);
  const go = async () => {
    if (rec.current) { rec.current.stop(); return; }
    try {
      const mic = await navigator.mediaDevices.getUserMedia({ audio: true }), parts: Blob[] = [], start = time;
      const r = (rec.current = new MediaRecorder(mic));
      r.ondataavailable = (e) => parts.push(e.data);
      r.onstop = async () => {
        rec.current = null; setOn(false); stop(); mic.getTracks().forEach((t) => t.stop());
        try { const { uploadMedia } = await import("@/lib/api"); const up = await uploadMedia(new File(parts, `My voice ${new Date().toLocaleTimeString().replace(/:/g, "-")}.webm`, { type: "audio/webm" }), () => undefined); done(up.asset_id, start); } catch (e) { toast("error", e instanceof Error ? e.message : "The recording couldn't be kept."); }
      };
      r.start(); setOn(true); play();
    } catch { toast("error", "The microphone isn't allowed. Allow it for CLIPFORGE in the browser, then try again."); }
  };
  return <Act label={on ? "Stop recording" : "Speak over the video"} on={on} onClick={() => void go()}>{on ? <MicOff className="size-4 text-danger" /> : <Mic className="size-4" />}</Act>;
}

// ------------------------------------------------------------------ crop
function CropBox({ it, time, doc, onClose, done }: { it: Item; time: number; doc: Doc; onClose: () => void; done: (c?: Item["crop"]) => void }) {
  const [c, setC] = useState(it.crop ?? { l: 0, t: 0, r: 0, b: 0 });
  const [ratio, setRatio] = useState<number | null>(null);
  const box = useRef<HTMLDivElement>(null);
  const a = factsOf(it.asset), at = sourceTime(it, clamp(time - it.start, 0, it.duration));
  const shape = (r: number | null) => { setRatio(r); if (!r || !a?.width) return; const k = r / (a.width / a.height), w = Math.min(1, k), h = Math.min(1, 1 / k); setC({ l: (1 - w) / 2, r: (1 - w) / 2, t: (1 - h) / 2, b: (1 - h) / 2 }); };
  const hold = (e: React.PointerEvent, sx: number, sy: number) => {
    e.stopPropagation();
    const r = box.current!.getBoundingClientRect(), x0 = e.clientX, y0 = e.clientY, was = c;
    const move = (ev: PointerEvent) => {
      const dx = (ev.clientX - x0) / r.width, dy = (ev.clientY - y0) / r.height;
      if (!sx && !sy) { const x = clamp(dx, -was.l, was.r), y = clamp(dy, -was.t, was.b); setC({ l: was.l + x, r: was.r - x, t: was.t + y, b: was.b - y }); return; }
      const n = { ...was };
      if (sx < 0) n.l = clamp(was.l + dx, 0, 0.95 - was.r); if (sx > 0) n.r = clamp(was.r - dx, 0, 0.95 - was.l);
      if (sy < 0) n.t = clamp(was.t + dy, 0, 0.95 - was.b); if (sy > 0) n.b = clamp(was.b - dy, 0, 0.95 - was.t);
      if (ratio && a) { const w = 1 - n.l - n.r, h = Math.min(0.999, (w * (a.width / a.height)) / ratio); if (sy < 0) n.t = clamp(1 - n.b - h, 0, 0.95); else n.b = clamp(1 - n.t - h, 0, 0.95); }
      setC(n);
    };
    const up = () => { window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up); };
    window.addEventListener("pointermove", move); window.addEventListener("pointerup", up);
  };
  const any = c.l + c.t + c.r + c.b > 0.002;
  return (
    <Modal open wide title="Crop" onClose={onClose} footer={<><Button size="sm" variant="ghost" onClick={() => done(undefined)}>Whole picture</Button><Button size="sm" onClick={() => done(any ? (Object.fromEntries(Object.entries(c).map(([k, v]) => [k, Math.round(v * 1e4) / 1e4])) as typeof c) : undefined)}>Use it</Button></>}>
      <div className="mb-3 flex flex-wrap gap-1.5">{([["Free", null], ["Like the project", doc.w / doc.h], ["9:16", 9 / 16], ["1:1", 1], ["4:5", 0.8], ["16:9", 16 / 9]] as const).map(([l, r]) => <button key={l} type="button" aria-pressed={ratio === r} onClick={() => shape(r)} className={clsx("rounded-lg border px-2.5 py-1 text-[12px]", ratio === r ? "border-primary bg-primary-soft text-primary" : "border-border text-muted")}>{l}</button>)}</div>
      <div className="flex justify-center"><div ref={box} className="relative w-fit touch-none select-none overflow-hidden rounded-lg bg-black">
        {it.type === "image" ? <img alt="" draggable={false} src={asset(it.asset!, "play")} className="max-h-[55vh] max-w-full" /> : <video src={`${asset(it.asset!, "play")}#t=${at.toFixed(2)}`} muted playsInline preload="auto" className="max-h-[55vh] max-w-full" />}
        <div role="application" aria-label="The part that stays" onPointerDown={(e) => hold(e, 0, 0)} className="absolute cursor-move border-2 border-white shadow-[0_0_0_2000px_rgba(0,0,0,0.6)]" style={{ left: `${c.l * 100}%`, top: `${c.t * 100}%`, right: `${c.r * 100}%`, bottom: `${c.b * 100}%` }}>
          {[[-1, -1], [1, -1], [1, 1], [-1, 1], ...(ratio ? [] : [[0, -1], [0, 1], [-1, 0], [1, 0]])].map(([x, y]) => <span key={`${x}${y}`} onPointerDown={(e) => hold(e, x, y)} className="absolute size-4 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-[#7c3aed] bg-white" style={{ left: `${(x + 1) * 50}%`, top: `${(y + 1) * 50}%`, cursor: x * y > 0 ? "nwse-resize" : x * y < 0 ? "nesw-resize" : x ? "ew-resize" : "ns-resize" }} />)}
        </div>
      </div></div>
    </Modal>
  );
}

// ------------------------------------------------------------------ versions and export
function Versions({ id, onClose, back, save }: { id: string; onClose: () => void; back: (p: Project) => void; save: () => Promise<void> }) {
  const toast = useToast();
  const [list, setList] = useState<{ id: string; label: string; created_at: string; items: number }[] | null>(null);
  useEffect(() => { void save().then(() => api<{ versions: NonNullable<typeof list> }>(`/editor/projects/${id}/versions`)).then((r) => setList(r.versions), () => setList([])); }, [id, save]);
  return (
    <Modal open title="Earlier versions" onClose={onClose}>
      <p className="mb-3 text-[13px] text-muted">Every few minutes of work are kept. Going back keeps the version of now too.</p>
      {!list && <Loader2 className="mx-auto size-5 animate-spin" />}
      {list && !list.length && <p className="py-4 text-center text-[13px] text-muted">There is no earlier version yet.</p>}
      <ul className="divide-y divide-border">{list?.map((v) => <li key={v.id} className="flex items-center gap-3 py-2 text-[13px]"><span className="flex-1">{timeAgo(v.created_at)}{v.label && <span className="text-muted">: {v.label}</span>}<span className="block text-[12px] text-faint">{v.items} {v.items === 1 ? "thing" : "things"} in it</span></span>
        <Button size="sm" variant="secondary" icon={<RotateCcw className="size-3.5" />} onClick={() => void api<Project>(`/editor/projects/${id}/versions/${v.id}`, { method: "POST" }).then(back, (e) => toast("error", e.message))}>Go back to it</Button></li>)}</ul>
    </Modal>
  );
}

type Made = { url: string; filename?: string; posts?: number; cover?: string | null; duration?: number; width?: number; height?: number };
function Export({ project, doc, editing, onClose }: { project: Project; doc: Doc; editing: ReturnType<typeof useProject>; onClose: () => void }) {
  const [quality, setQuality] = useState("good");
  const [ending, setEnding] = useState("jpg");
  const [part, setPart] = useState(false);
  const [job, setJob] = useState<Job | null>(null);
  const [made, setMade] = useState<Made | null>(null);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const [used, setUsed] = useState<{ project_id: string; posts: number } | null>(null);
  const marks = doc.markers, video = doc.kind === "video";
  const use = async () => {
    setBusy(true); setProblem("");
    try { setUsed(await api(`/editor/projects/${project.id}/use`, { method: "POST" })); } catch (e) { setProblem(e instanceof Error ? e.message : "That didn't work."); } finally { setBusy(false); }
  };
  const go = async () => {
    setBusy(true); setProblem("");
    try {
      await editing.save();
      const r = await api<Made & { job_id?: string }>(`/editor/projects/${project.id}/export`, { body: { quality, ending, ...(part && marks.length > 1 ? { start: marks[0].t, end: marks[marks.length - 1].t } : {}) } });
      setMade(r.job_id ? await finished(r.job_id, setJob) : r);
    } catch (e) { setProblem(e instanceof Error ? e.message : "The export didn't work."); } finally { setBusy(false); setJob(null); }
  };
  return (
    <Modal open wide={!!made} title={made ? "Finished" : project.cover ? "Use this thumbnail" : "Export"} onClose={onClose}
      footer={made ? <><a href={`${made.url}?download=true`} download={made.filename} className="inline-flex h-8 items-center gap-2 rounded-lg bg-brand px-3 text-[13px] font-medium text-white"><Download className="size-4" />Download</a>{video && project.clip_id && !project.cover && (used ? <LinkButton size="sm" variant="secondary" href={`/videos/${used.project_id}`}>Back to the clip</LinkButton> : <Button size="sm" variant="secondary" loading={busy} onClick={() => void use()}>Use it for the clip</Button>)}</> : <Button size="sm" loading={busy} onClick={() => void go()}>{project.cover ? "Use it" : "Export"}</Button>}>
      {made ? (
        <div className="space-y-3 text-[13px]">
          {video ? <video src={made.url} controls playsInline className="mx-auto max-h-[52vh] rounded-lg bg-black" /> : <img alt="The finished picture" src={made.url} className="mx-auto max-h-[52vh] rounded-lg" />}
          {video && project.clip_id && !project.cover && !problem && <p className="text-center text-muted">{used ? `The clip is this version now${used.posts ? `, and ${used.posts === 1 ? "its post goes" : `its ${used.posts} posts go`} out with it` : ""}. “Undo” at the clip brings the old one back.` : "“Use it for the clip” posts this version in place of the old one."}</p>}
          {made && problem && <p role="alert" className="rounded-lg bg-danger-soft px-3 py-2 text-danger">{problem}</p>}
          {made.cover && <p className="text-center text-muted">The video uses it now{made.posts ? `, and so ${made.posts === 1 ? "does its post" : `do its ${made.posts} posts`}` : ""}. It is published together with the video.</p>}
        </div>
      ) : (
        <div className="space-y-4 text-[13px]">
          {project.cover && <p className="text-muted">The clip and its posts get this picture as their thumbnail.</p>}
          {video && <div><p className="mb-1.5 font-medium">Quality</p><div className="grid gap-2 sm:grid-cols-3">{([["draft", "Quick look", "half the size, fast"], ["good", "Good", "for posting"], ["best", "Best", "largest file"]] as const).map(([k, l, n]) => <button key={k} type="button" aria-pressed={quality === k} onClick={() => setQuality(k)} className={clsx("rounded-xl border px-3 py-2 text-left", quality === k ? "border-primary bg-primary-soft" : "border-border")}><span className="block font-medium">{l}</span><span className="text-[12px] text-muted">{n}</span></button>)}</div></div>}
          {video && marks.length > 1 && <Check label={`Only from the first to the last marker (${clock(marks[0].t)} to ${clock(marks[marks.length - 1].t)})`} value={part} onChange={setPart} />}
          {!video && !project.cover && <div className="flex gap-2">{["jpg", "png", "webp"].map((k) => <button key={k} type="button" aria-pressed={ending === k} onClick={() => setEnding(k)} className={clsx("rounded-xl border px-4 py-2 font-medium uppercase", ending === k ? "border-primary bg-primary-soft" : "border-border")}>{k}</button>)}</div>}
          <p className="text-[12px] text-faint">{doc.w} × {doc.h}{video && ` · ${doc.fps} pictures a second · ${clock(part && marks.length > 1 ? marks[marks.length - 1].t - marks[0].t : lengthOf(doc))}`}. No watermark, no limit, nothing to pay.</p>
          {job && <div><ProgressBar value={job.progress} /><p className="mt-1.5 text-muted">{job.status === "queued" ? "Waiting for its turn" : job.label} {Math.round(job.progress * 100)}%</p></div>}
          {problem && <p role="alert" className="rounded-lg bg-danger-soft px-3 py-2 text-danger">{problem}</p>}
        </div>
      )}
    </Modal>
  );
}
