"use client";

import clsx from "clsx";
import { ArrowLeft, Check as Tick, CircleHelp, ClipboardPaste, Copy, Download, Eye, Grid3x3, History, Keyboard, Loader2, Magnet, MapPin, Mic, Pause, Play, Plus, Redo2, Scissors, SkipBack, SlidersHorizontal, Trash2, TriangleAlert, Undo2, X } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, uploadMedia } from "@/lib/api";
import { useToast } from "../toast";
import { Button, Modal } from "../ui";
import { type Action, type Ctx, type InspectorTab, type LibraryTab, type PanelName, action, aim } from "./actions";
import { type Area, ChoosePanel, EasyPanel, Guide, Search, guideSeen } from "./Easy";
import { Between, CropBox, Export, Versions } from "./Finish";
import { Inspector, tabsOf } from "./Inspector";
import { type Add, Library, fresh } from "./Library";
import { type Doc, type Item, type Project, allItems, camera, change, changeAll, clamp, clock, copyOf, cutOut, drawn, endOf, find, insertPiece, lengthOf, lookOf, mainTrack, newId, place, pullOut, removeItems, split, together } from "./model";
import { InsidePanel, ReadyPanel } from "./Ready";
import { Finish as FinishPanel, Keys, Look, Many, Montage, Record as RecordPanel, Recording, Speak, Translate } from "./Panels";
import { Player } from "./player";
import { type Mark, Stage, type Tool } from "./Stage";
import { type Saving, about, factsOf, finished, forget, useAbout, useOptions, useProject } from "./state";
import { Timeline } from "./Timeline";
import { Words } from "./Words";

const SAVING: Record<Saving, string> = { saved: "Saved", saving: "Saving…", waiting: "Saving…", failed: "Not saved, trying again", changed: "Changed in another window" };
let held: Item[] = [];
let look: Item | null = null;
const VIEW = "clipforge.editor.view";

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
  const [live, setLive] = useState(false);  // the player's own picture is there; before that the still stays
  const [selected, setSelected] = useState<string[]>([]);
  const [tool, setTool] = useState<Tool>({ kind: "select" });
  const [zoom, setZoom] = useState(0);
  const [snap, setSnap] = useState(true);
  const [guides, setGuides] = useState(false);
  const [sheet, setSheet] = useState<"" | "add" | "change">("");
  const [panel, setPanel] = useState<PanelName>("");
  const [onCut, setOnCut] = useState("");
  const [busy, setBusy] = useState("");      // something that was asked for, with a Stop button
  const [note, setNote] = useState("");      // something that goes on by itself
  const [full, setFull] = useState(false);
  const [guide, setGuide] = useState(false);
  const [tab, setTab] = useState<InspectorTab>("main");
  const [shelf, setShelf] = useState<LibraryTab>("media");
  /** In the simple view: which settings are open by hand, and for which kind of thing. */
  const [hand, setHand] = useState<{ tab: InspectorTab; kind: string } | null>(null);
  const [area, setArea] = useState<Area | null>(null);
  const [tolerance, setTolerance] = useState(25);
  const [recording, setRecording] = useState<{ stop: () => void; began: number } | null>(null);
  const picked = useRef<string[]>([]);
  const running = useRef<AbortController | null>(null);
  useEffect(() => { try { setFull(localStorage.getItem(VIEW) === "full"); } catch { /* the simple view then */ } if (new URLSearchParams(window.location.search).get("do") === "montage") { setPanel("montage"); window.history.replaceState(null, "", window.location.pathname); } else setGuide(!guideSeen()); }, []);
  useEffect(() => () => running.current?.abort(), []);
  const canvas = useRef<HTMLCanvasElement>(null);
  const player = useRef<Player | null>(null);
  const textBox = useRef<HTMLTextAreaElement>(null);
  const video = doc?.kind === "video", length = doc ? lengthOf(doc) : 0;
  const now = useRef(0);
  now.current = time;

  const files = useMemo(() => (doc ? [...new Set(allItems(doc).filter((i) => i.asset).map((i) => i.asset!))] : []), [doc]);
  const facts = useAbout(files);
  const select = useCallback((ids: string[]) => { picked.current = ids; setSelected((old) => (old.length === ids.length && old.every((x, i) => x === ids[i]) ? old : ids)); }, []);
  useEffect(() => { if (doc && selected.some((s) => !find(doc, s))) select(selected.filter((x) => find(doc, x))); }, [doc, select, selected]);
  useEffect(() => { if (!selected.length) setHand((h) => (h?.kind ? null : h)); }, [selected.length]);
  useEffect(() => { if (doc && tool.kind === "choose" && !find(doc, tool.item)) { setTool({ kind: "select" }); setArea(null); } }, [doc, tool]);
  useEffect(() => { if (doc && !zoom) setZoom(clamp((window.innerWidth - 260) / Math.max(4, lengthOf(doc) * 1.1), 2, 160)); }, [doc, zoom]);

  // the player
  useEffect(() => {
    if (!doc || !canvas.current || doc.kind !== "video") return;
    if (!player.current) {
      player.current = new Player(id, doc, options, canvas.current);
      player.current.onTime = (t, on) => { setTime(t); setPlaying(on); setLive(on && !!player.current?.shown); };
    } else player.current.update(doc, options);
  }, [doc, options, id]);
  useEffect(() => () => { player.current?.close(); player.current = null; }, []);
  const seek = useCallback((t: number) => { const at = Math.max(0, t); player.current?.seek(at); setTime(at); }, []);
  const toggle = useCallback(() => { const p = player.current; if (!p) return; setTool({ kind: "select" }); if (p.playing) p.stop(); else { p.rate = 1; p.time = now.current; void p.play(now.current).catch(() => toast("error", "The browser didn't let the sound start. Click Play once more.")); } }, [toast]);

  // files the browser can't play quickly get a light copy, made in the background
  const asked = useRef(new Set<string>());
  useEffect(() => {
    for (const f of files) {
      const a = facts.get(f);
      if (!a || a.ready || a.type === "image" || asked.current.has(f)) continue;
      asked.current.add(f);
      setNote("Making a light copy to edit with…");
      void api<{ job_id: string }>(`/editor/files/${encodeURIComponent(f)}/light`, { method: "POST" }).then((r) => finished(r.job_id)).then(() => { forget(f); void about(f); player.current?.renew(f); }, () => toast("info", "One file may stutter while you play it here. The export isn't affected.")).finally(() => setNote(""));
    }
  }, [files, facts, toast, doc]);

  const add: Add = useCallback((part, after, when) => {
    const d = editing.now.current;
    if (!d) return;
    const it = fresh(part, d.kind === "picture" ? 0 : Math.round((when ?? now.current) * 1000) / 1000), here = when ?? now.current;
    if (d.kind === "video" && it.type === "video" && d.tracks[0]?.type === "visual") {  // videos line up on the first track
      const main = d.tracks[0], end = Math.max(0, ...main.items.map(endOf));
      if (!allItems(d).length && !/^(loop|background):/.test(it.asset ?? "")) { const a = factsOf(it.asset); if (a?.width) edit((x) => ({ ...x, ...shapeFor(x, a.width, a.height) })); }
      if (here >= end - 0.05 || !main.items.some((i) => i.start < here + it.duration && endOf(i) > here)) it.start = here >= end - 0.05 ? end : here;
      edit((x) => place(x, [it], it.start >= end - 0.05 ? main.id : x.tracks.filter((t) => t.type === "visual")[1]?.id));
    } else {
      // a song goes as long as the video does: nobody wants three minutes of black because of the music
      const end = Math.max(0, ...d.tracks.filter((t) => t.type === "visual").flatMap((t) => t.items).map(endOf)), room = end - it.start;
      if (it.type === "audio" && room > 1 && it.duration > room && (it.asset?.startsWith("music:") || (it.duration > 60 && it.duration > 2 * room))) { it.duration = Math.round(room * 1000) / 1000; it.fade_out = Math.min(1.5, room / 3); toast("info", "The music ends with the video. Pull its end to make it longer."); }
      edit((x) => place(x, [it]));
    }
    select([it.id]);
    after?.(it.id);
  }, [edit, editing.now, select, toast]);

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
  const remove = useCallback((close: boolean) => {
    if (!selected.length) return;
    edit((d) => {
      const ids = together(d, selected).filter((s) => !find(d, s)?.locked), main = mainTrack(d);
      // in the simple view no hole stays between the videos
      return !full && d.kind === "video" && ids.some((i) => main?.items.some((x) => x.id === i)) ? pullOut(d, ids) : removeItems(d, ids, close);
    });
    select([]);
  }, [edit, full, select, selected]);
  const copy = useCallback(() => { const d = editing.now.current; if (d && selected.length) { held = structuredClone(allItems(d).filter((i) => selected.includes(i.id))); look = held[0]; } }, [editing.now, selected]);
  const paste = useCallback(() => { if (!held.length) return; const made = copyOf(held, now.current).filter((i) => editing.now.current?.kind === "video" || (i.type !== "video" && i.type !== "audio")); if (editing.now.current?.kind === "picture") made.forEach((i) => { i.x = (i.x ?? 0.5) + 0.03; i.y = (i.y ?? 0.5) + 0.03; }); edit((d) => place(d, made)); select(made.map((i) => i.id)); }, [edit, editing.now, select]);
  const double = useCallback(() => { const d = editing.now.current; if (!d || !selected.length) return; const mine = allItems(d).filter((i) => selected.includes(i.id)); const made = copyOf(mine, d.kind === "video" ? Math.max(...mine.map(endOf)) : 0); if (d.kind === "picture") made.forEach((i) => { i.x = (i.x ?? 0.5) + 0.03; i.y = (i.y ?? 0.5) + 0.03; }); edit((x) => place(x, made)); select(made.map((i) => i.id)); }, [edit, editing.now, select, selected]);

  // ---------------------------------------------------------------- one click does it: the big buttons, the search box, the small windows
  const openTab = useCallback((t: InspectorTab) => {
    const d = editing.now.current;
    if (!d) return;
    const has = (i?: Item | null) => !!i && tabsOf(i, d).includes(t);
    let it = find(d, picked.current[picked.current.length - 1]);
    if (picked.current.length ? !has(it) : t !== "main") {
      const all = d.tracks.filter((x) => !x.hidden).flatMap((x) => x.items).filter((i) => !i.hidden && has(i));
      it = all.findLast((i) => (d.kind === "picture" || (now.current >= i.start && now.current < endOf(i))) && (i.type === "video" || i.type === "image")) ?? all[0];
      if (!it) { toast("info", d.kind === "video" ? "Add or click a video, photo or sound first." : "Add or click a photo first."); return; }
      select([it.id]);
    }
    setTab(t);
    setHand({ tab: t, kind: it?.type ?? "" });
    if (window.innerWidth < 1024) setSheet("change");
  }, [editing.now, select, toast]);
  const openShelf = useCallback((t: LibraryTab) => { setShelf(t); if (window.innerWidth < 768) setSheet("add"); }, []);
  const openPanel = useCallback((p: PanelName) => { if (p) player.current?.stop(); if (p === "export") void editing.save(); setPanel(p); }, [editing]);
  const choose = useCallback((item: string, how?: string) => { player.current?.stop(); select([item]); setArea(null); setTool({ kind: "choose", item, how: (how as "object") ?? "object", mode: "add", size: 50 }); if (window.innerWidth < 1024) setSheet("change"); }, [select]);
  const latest = useRef<(fn: (c: Ctx) => Promise<void> | void) => Promise<void>>(async () => undefined);
  const work = useCallback((fn: (c: Ctx) => Promise<void> | void) => latest.current(fn), []);
  latest.current = async (fn) => {
    if (!options) return;
    const ctl = new AbortController();
    const c: Ctx = {
      editing, options, time: () => now.current, get picked() { return picked.current; }, select, add, setTool, seek, signal: ctl.signal, toast, inspector: openTab, library: openShelf, panel: openPanel, choose, work: (f) => void work(f),
      say: (text) => { if (ctl.signal.aborted) return; if (running.current && running.current !== ctl) running.current.abort(); running.current = ctl; setBusy(text); },
    };
    try { await fn(c); }
    catch (e) { if (ctl.signal.aborted) toast("info", "Stopped. Nothing was changed."); else toast("error", e instanceof Error ? e.message : "That didn't work."); }
    finally { if (running.current === ctl) { running.current = null; setBusy(""); } }
  };
  const run = useCallback((a: Action) => {
    const d = editing.now.current;
    if (!d || (running.current && a.of)) { if (d) toast("info", "One thing after the other: the last one is still being done."); return; }
    if (a.id === "delete" && picked.current.length) { remove(false); return; }
    const it = aim(a, d, picked.current, now.current);
    if (!it) { const what = a.of!.map((k) => ({ video: "video", image: "photo", text: "text", audio: "sound", shape: "shape", draw: "drawing", adjust: "" })[k]).filter(Boolean).slice(0, 2).join(" or "); toast("info", a.sound ? "Click a video or sound with a voice in it first." : `Click a ${what} first.`); return; }
    if (it.id && !picked.current.includes(it.id)) select([it.id]);
    void work((c) => a.run(c, it));
  }, [editing.now, remove, select, toast, work]);
  const ask = useCallback((m: Mark & { how?: string }) => {
    if (tool.kind !== "choose") return;
    void work(async (c) => {
      const it = find(c.editing.now.current!, tool.item);
      if (!it?.asset) return;
      const mode = !area?.rings.length ? "new" : tool.mode === "less" ? "less" : "add";
      if (mode === "new" && tool.mode === "less") { c.toast("info", "Choose something first, then take a part off."); return; }
      c.say("Looking for the edges…");
      const r = await api<{ rings: number[][][]; share: number; found: boolean }>("/editor/select", { body: { asset: it.asset, how: m.how ?? tool.how, x: m.x, y: m.y, line: m.line, size: m.size, tolerance, before: area?.rings ?? null, mode }, signal: c.signal });
      if (!r.rings.length) { c.toast("info", mode === "less" ? "Now nothing is chosen." : "Nothing was found there. Try “Paint over it” or “Draw around it”."); if (mode !== "less") return; }
      setArea({ item: it.id, rings: r.rings, share: r.share });
    });
  }, [area, tolerance, tool, work]);
  /** Files pulled in from the computer, or a thing out of the library. */
  const drop = useCallback((e: React.DragEvent, t?: number) => {
    e.preventDefault();
    const mine = e.dataTransfer.getData("text/x-clipforge"), files_ = Array.from(e.dataTransfer.files);
    void work(async (c) => {
      const video_ = c.editing.now.current!.kind === "video";
      const put = async (id_: string, name: string, at?: number) => { const a = await about(id_); if (!video_ && a.type !== "image") { c.toast("info", "Only photos fit into a picture."); return 0; } add({ type: a.type, asset: id_, name: name.slice(0, 60), duration: a.type === "image" ? 4 : a.duration }, undefined, at); return a.type === "image" ? 4 : a.duration; };
      if (mine) { const f = JSON.parse(mine) as { asset: string; name: string }; await put(f.asset, f.name, t); return; }
      let at = t;
      for (const f of files_) { c.say(`Adding ${f.name}…`); const up = await uploadMedia(f, (p) => c.say(`Adding ${f.name}… ${Math.round(p * 100)}%`), c.signal); const long = await put(up.asset_id, f.name.replace(/\.[^.]+$/, ""), at); if (at !== undefined) at += long; }
    });
  }, [add, work]);

  // J, K, L: back, stop, forward; pressed again it goes faster
  const back = useRef(0);
  const rewind = useCallback((on: boolean) => {
    clearInterval(back.current);
    if (!on) { back.current = 0; return; }
    player.current?.stop();
    let last = performance.now();
    back.current = window.setInterval(() => { const n = performance.now(); seek(now.current - (n - last) / 1000); last = n; if (now.current <= 0) { clearInterval(back.current); back.current = 0; } }, 90);
  }, [seek]);
  useEffect(() => () => clearInterval(back.current), []);

  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement;
      if (/^(textarea|select)$/i.test(el.tagName) || (el.tagName === "INPUT" && (el as HTMLInputElement).type !== "range" && (el as HTMLInputElement).type !== "checkbox") || panel || guide) return;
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
      if (tool.kind === "pen" && k === "enter") return go(() => penned(tool.points, tool.points.length > 2));
      if (tool.kind === "pen" && k === "backspace") return go(() => setTool({ ...tool, points: tool.points.slice(0, -1) }));
      if (k === "escape") return go(() => { if (running.current) { running.current.abort(); return; } if (tool.kind === "select") select([]); setTool({ kind: "select" }); setArea(null); });
      if (d.kind === "picture" || (selected.length && e.altKey)) {
        const move = { arrowleft: [-1, 0], arrowright: [1, 0], arrowup: [0, -1], arrowdown: [0, 1] }[k];
        if (move && selected.length) return go(() => { const s = e.shiftKey ? 10 : 1; edit((x) => changeAll(x, selected, (i) => ({ ...i, x: (i.x ?? 0.5) + (move[0] * s) / x.w, y: (i.y ?? 0.5) + (move[1] * s) / x.h })), "nudge"); });
      }
      if (d.kind !== "video") return;
      if (k === " ") return go(() => { rewind(false); toggle(); });
      if (k === "k") return go(() => { rewind(false); player.current?.stop(); });
      if (k === "l") return go(() => { rewind(false); const p = player.current; if (p?.playing) { p.rate = Math.min(4, p.rate * 2); p.seek(p.time); } else toggle(); });
      if (k === "j") return go(() => rewind(!back.current));
      if (/^[1-4]$/.test(k) && d.tracks.some((t) => t.name === `Camera ${k}`)) return go(() => edit((x) => camera(x, Number(k), Math.round(now.current * x.fps) / x.fps)));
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
  }, [copy, cut, double, edit, editing, guide, panel, paste, remove, rewind, seek, select, selected, toggle, tool.kind]);

  const draw = () => { add({ type: "draw", name: "Drawing", duration: 4 }, () => setTool({ kind: "draw", colour: "#FF3B30", size: 14, soft: 0.1, opacity: 1, erase: false })); };
  /** The shape drawn with the pen is finished. */
  const penned = (points: number[][], closed: boolean) => {
    const round = tool.kind === "pen" && tool.round;
    setTool({ kind: "select" });
    if (points.length < (closed ? 3 : 2)) return;
    add({ ...drawn(points, { fill: { colour: "#FFD400" }, ...(round || points.length > 40 ? { smooth: true } : {}), ...(closed ? {} : { open: true, thick: 0.03 }) }), duration: 4 });
  };
  const onFollow = async (box: number[], item: string) => {
    const d = editing.now.current!, t = now.current;
    const under = d.tracks.filter((x) => x.type === "visual").flatMap((x) => x.items).filter((i) => i.type === "video" && i.id !== item && t >= i.start && t < endOf(i));
    const v = under.at(-1);
    if (!v) { toast("info", "There is no video under this at this moment."); return; }
    setNote("Following it through the video…");
    try {
      const r = await api<{ keyframes: Item["keyframes"]; until: number; whole: boolean }>(`/editor/projects/${id}/follow`, { body: { doc: d, video: v.id, item, t, box } });
      edit((x) => change(x, item, (i) => ({ ...i, keyframes: { ...i.keyframes, ...r.keyframes } })));
      toast(r.whole ? "success" : "info", r.whole ? "It stays on it now." : `It stays on it until ${clock(r.until)}; there it was lost.`);
    } catch (e) { toast("error", e instanceof Error ? e.message : "That didn't work."); } finally { setNote(""); }
  };

  if (error) return <Shell><div className="flex h-full flex-col items-center justify-center gap-3 text-center"><TriangleAlert className="size-6 text-danger" /><p className="text-[14px]">{error}</p><div className="flex gap-2"><Button size="sm" onClick={editing.load}>Try again</Button><Link href="/editor" className="rounded-lg px-3 py-1.5 text-[13px] text-muted hover:text-white">All projects</Link></div></div></Shell>;
  if (!doc || !options || !project) return <Shell><Loader2 className="absolute left-1/2 top-1/2 size-6 animate-spin text-muted" aria-label="Loading" /></Shell>;
  const one = selected.length === 1 ? find(doc, selected[0]) : undefined;

  const last = selected.length ? find(doc, selected[selected.length - 1]) : undefined, kind = last?.type ?? "";
  const byHand = !!hand && hand.kind === kind && (!last || tabsOf(last, doc).includes(hand.tab));
  const picking = tool.kind === "choose" ? find(doc, tool.item) : undefined;
  const view = (f: boolean) => { setFull(f); setHand(null); try { localStorage.setItem(VIEW, f ? "full" : "simple"); } catch { /* only for now */ } };
  const stopChoosing = () => { setTool({ kind: "select" }); setArea(null); };
  const tip = tool.kind === "follow" ? "Draw a box around what it should follow" : tool.kind === "pick" ? "Click the colour in the picture" : tool.kind === "point" ? "Click the thing in the picture" : "";
  const pen = tool.kind === "pen" ? tool : null, bend = tool.kind === "bend" ? find(doc, tool.item) : undefined;
  const wide = () => setZoom(clamp((window.innerWidth - 260) / Math.max(1, length * 1.05), 1, 600));

  return (
    <Shell>
      <header className="flex shrink-0 flex-wrap items-center gap-1 border-b border-white/10 px-2 py-1.5">
        <Link href="/editor" aria-label="All projects" title="All projects" className="rounded-md p-2 text-muted hover:bg-white/10 hover:text-white"><ArrowLeft className="size-4.5" /></Link>
        <Title project={project} rename={editing.rename} />
        <span role="status" className={clsx("mr-2 hidden items-center gap-1 whitespace-nowrap text-[12px] xl:flex", saving === "failed" || saving === "changed" ? "!flex text-warning" : "text-faint")}>{saving === "saved" ? <Tick className="size-3.5" /> : saving === "saving" || saving === "waiting" ? <Loader2 className="size-3.5 animate-spin" /> : <TriangleAlert className="size-3.5" />}{SAVING[saving]}</span>
        {saving === "changed" && <button type="button" onClick={editing.load} className="rounded bg-white/10 px-2 py-1 text-[12px]">Load it again</button>}
        <div className="order-last basis-full pt-1.5 md:order-none md:flex-1 md:basis-auto md:pt-0"><Search doc={doc} options={options} run={run} work={work} open={openTab} /></div>
        <div className="ml-auto flex items-center gap-1">
          <Wordy label="Undo" hint="Ctrl+Z" icon={<Undo2 className="size-4.5" />} onClick={editing.undo} disabled={!editing.canUndo} />
          <Wordy label="Redo" hint="Ctrl+Y" icon={<Redo2 className="size-4.5" />} onClick={editing.redo} disabled={!editing.canRedo} />
          {full && <><Act label="Earlier versions" onClick={() => openPanel("versions")}><History className="size-4.5" /></Act>
            <Act label={doc.h > doc.w ? "Show where the buttons of TikTok, Reels and Shorts lie" : "Show the thirds"} on={guides} onClick={() => setGuides(!guides)}><Grid3x3 className="size-4.5" /></Act>
            <Act label="Keys" onClick={() => openPanel("keys")}><Keyboard className="size-4.5" /></Act></>}
          <Act label="How the editor works" onClick={() => setGuide(true)}><CircleHelp className="size-4.5" /></Act>
          <div role="group" aria-label="How much to show" className="hidden rounded-lg border border-white/15 p-0.5 sm:flex">{([["Simple", false], ["Full", true]] as const).map(([l, f]) => <button key={l} type="button" aria-pressed={full === f} title={f ? "Every setting, for people who know editing programs" : "Big buttons, one click each"} onClick={() => view(f)} className={clsx("rounded-md px-2.5 py-1 text-[13px] font-medium", full === f ? "bg-primary-soft text-white" : "text-muted hover:text-white")}>{l}</button>)}</div>
          <span data-guide="export"><Button size="sm" className="ml-1" icon={<Download className="size-4" />} onClick={() => openPanel("export")} disabled={!allItems(doc).length}>{project.cover ? "Use it" : "Export"}</Button></span>
        </div>
      </header>
      <div className="relative flex min-h-0 flex-1">
        {(pen || bend) && <div role="toolbar" aria-label="Drawing a shape" className="pointer-events-none absolute inset-x-0 top-3 z-30 flex justify-center px-3"><span className="pointer-events-auto flex flex-wrap items-center justify-center gap-2 rounded-2xl border border-white/15 bg-[#1d1e3a] px-4 py-2 text-[14px] shadow-pop">
          {pen ? <><span className="max-w-[320px] leading-snug">{pen.points.length < 1 ? "Click where the shape begins. Pull to draw freely." : pen.points.length < 3 ? "Click the next point." : "Click the big first point to finish."}</span>
            <Pill on={pen.round} onClick={() => setTool({ ...pen, round: !pen.round })}>Round</Pill>
            <Pill disabled={!pen.points.length} onClick={() => setTool({ ...pen, points: pen.points.slice(0, -1) })}>One back</Pill>
            <Pill disabled={pen.points.length < 2} onClick={() => penned(pen.points, false)}>Only a line</Pill>
            <Pill disabled={pen.points.length < 3} strong onClick={() => penned(pen.points, true)}>Finish shape</Pill></>
            : <><span>Pull the points. A double-click takes one away.</span>{bend && <Pill on={!!bend.smooth} onClick={() => edit((d) => change(d, bend.id, (i) => ({ ...i, smooth: !i.smooth || undefined })))}>Round</Pill>}<Pill strong onClick={() => setTool({ kind: "select" })}>Done</Pill></>}
          {pen && <button type="button" aria-label="Stop drawing" onClick={() => setTool({ kind: "select" })} className="rounded p-1 text-muted hover:text-white"><X className="size-4" /></button>}
        </span></div>}
        {(busy || note || tip) && <div role="status" className="pointer-events-none absolute inset-x-0 top-3 z-30 flex justify-center"><span className="pointer-events-auto flex max-w-[90vw] items-center gap-2.5 rounded-full border border-white/15 bg-[#1d1e3a] py-2 pl-4 pr-4 text-[14px] shadow-pop">{(busy || note) && <Loader2 className="size-4 shrink-0 animate-spin text-primary" />}<span className="truncate">{busy || tip || note}</span>{busy ? <button type="button" onClick={() => running.current?.abort()} className="-mr-2 rounded-full bg-white/10 px-3 py-1 text-[13px] font-medium hover:bg-white/20">Stop</button> : tip && <button type="button" onClick={() => setTool({ kind: "select" })} className="-mr-2 rounded-full bg-white/10 px-3 py-1 text-[13px] font-medium hover:bg-white/20">Cancel</button>}</span></div>}
        {sheet && <button type="button" aria-label="Close" className="fixed inset-0 z-30 lg:hidden" onClick={() => setSheet("")} />}
        <aside data-guide="library" className={clsx("shrink-0 border-white/10 bg-[#12132b] md:static md:z-auto md:block md:h-auto md:w-[300px] md:rounded-none md:border-r md:border-t-0", sheet === "add" ? SHEET : "hidden")}><Library editing={editing} doc={doc} options={options} add={(i, after, t) => { add(i, after, t); setSheet(""); }} selected={selected} select={select} onDraw={() => { draw(); setSheet(""); }} onPen={() => { select([]); setTool({ kind: "pen", points: [], round: false }); setSheet(""); }} tab={shelf} setTab={setShelf} simple={!full} captions={<Words work={work} doc={doc} selected={selected} select={select} time={time} seek={seek} playing={playing} title={project.title} busy={!!busy} />} /></aside>
        <div className="flex min-w-0 flex-1 flex-col">
          <div className="flex min-h-0 flex-1 flex-col" onDragOver={(e) => e.preventDefault()} onDrop={(e) => drop(e)}><Stage live={live} editing={editing} doc={doc} options={options} time={time} playing={playing} canvas={canvas} selected={selected} select={select} tool={tool} setTool={setTool} onPen={penned} onFollow={(b, i) => void onFollow(b, i)} onEditText={() => requestAnimationFrame(() => { textBox.current?.focus(); textBox.current?.select(); })} guides={guides} area={area} onChoose={ask} /></div>
          {full ? (
            <div className="flex h-11 shrink-0 items-center gap-0.5 border-y border-white/10 bg-[#12132b] px-2">
              {video && <><Act label="To the start (Home)" onClick={() => seek(0)}><SkipBack className="size-4.5" /></Act><Act label={playing ? "Pause (Space)" : "Play (Space)"} onClick={toggle} disabled={!length}>{playing ? <Pause className="size-5" /> : <Play className="size-5" />}</Act>
                <span className="mx-1 whitespace-nowrap text-[13px] tabular-nums text-text">{clock(time)} <span className="text-faint">/ {clock(length)}</span></span><Meter player={player} on={playing} /><i className="mx-1 h-5 w-px bg-white/10" />
                <Act label="Cut here (S)" onClick={cut} disabled={!length}><Scissors className="size-4.5" /></Act></>}
              <Act label="Delete (Del); with Shift the gap closes too" onClick={() => remove(false)} disabled={!selected.length}><Trash2 className="size-4.5" /></Act>
              <Act label="Double (Ctrl+D)" onClick={double} disabled={!selected.length}><Copy className="size-4.5" /></Act>
              <Act label="Give it the look of what was copied last" onClick={() => look && edit((d) => changeAll(d, selected, (i) => lookOf(look!, i)))} disabled={!selected.length || !look}><ClipboardPaste className="size-4.5" /></Act>
              {video && <>
                <Act label="Marker (M)" onClick={() => edit((x) => ({ ...x, markers: [...x.markers, { t: time, label: "", colour: "#FFD400" }].sort((a, b) => a.t - b.t) }))}><MapPin className="size-4.5" /></Act>
                {one?.type === "video" && [action("soundout"), action("still")].filter((a) => !a.sound || (facts.get(one.asset!)?.has_audio && !one.muted)).map((a) => <button key={a.id} type="button" title={a.hint} onClick={() => run(a)} className="hidden whitespace-nowrap rounded px-2 py-1 text-[12px] text-muted hover:bg-white/10 hover:text-white xl:block">{a.label}</button>)}
                <Act label="Things catch on to each other (N)" on={snap} onClick={() => setSnap(!snap)}><Magnet className="size-4.5" /></Act>
                <Act label="Record the screen, the camera or your voice" onClick={() => openPanel("record")}><Mic className="size-4.5" /></Act>
              </>}
              {video && <Size zoom={zoom} setZoom={setZoom} fit={wide} />}
            </div>
          ) : (
            <div className="flex h-14 shrink-0 items-center gap-1 overflow-x-auto border-y border-white/10 bg-[#12132b] px-2" data-testid="bar">
              {video && <><button type="button" onClick={toggle} disabled={!length} aria-label={playing ? "Pause" : "Play"} title="Space" className="flex h-10 w-[92px] shrink-0 items-center justify-center gap-2 rounded-lg bg-white/10 text-[14px] font-medium enabled:hover:bg-white/20 disabled:opacity-40">{playing ? <Pause className="size-5" /> : <Play className="size-5" />}{playing ? "Pause" : "Play"}</button>
                <span className="mx-2 whitespace-nowrap text-[13px] tabular-nums text-text">{clock(time, false)} <span className="text-faint">/ {clock(length, false)}</span></span>
                <Wordy label="Cut here" hint="S: cuts at the white line" icon={<Scissors className="size-5" />} onClick={cut} disabled={!length} /></>}
              <Wordy label="Delete" hint="Del" icon={<Trash2 className="size-5" />} onClick={() => remove(false)} disabled={!selected.length} />
              <Wordy label="Double" hint="Ctrl+D" icon={<Copy className="size-5" />} onClick={double} disabled={!selected.length} />
              {video && <Size zoom={zoom} setZoom={setZoom} fit={wide} />}
            </div>
          )}
          {video && <div className="h-[32vh] min-h-40 shrink-0"><Timeline editing={editing} doc={doc} options={options} facts={facts} time={time} seek={seek} playing={playing} selected={selected} select={select} zoom={zoom || 40} setZoom={setZoom} snap={snap} onTransition={(i) => { setOnCut(i); setPanel("transition"); }} onFiles={drop} /></div>}
          {video && playing && Player.simpler(doc) && <p className="shrink-0 bg-[#12132b] px-3 pb-1 text-[12px] text-faint"><Eye className="mr-1 inline size-3.5" />While it plays, some effects are left out. Pause to see the exact picture; the export has everything.</p>}
          {/* no room beside the picture on a phone or tablet: the panels come up from below */}
          <nav className="flex shrink-0 gap-2 border-t border-white/10 bg-[#12132b] p-2 lg:hidden">
            <button type="button" onClick={() => setSheet("add")} className="flex h-10 flex-1 items-center justify-center gap-2 rounded-lg bg-white/10 text-[14px] font-medium md:hidden"><Plus className="size-4.5" />Add</button>
            <button type="button" onClick={() => setSheet("change")} className="flex h-10 flex-1 items-center justify-center gap-2 rounded-lg bg-white/10 text-[14px] font-medium"><SlidersHorizontal className="size-4.5" />{selected.length ? "Change it" : "What to do"}</button>
          </nav>
        </div>
        <aside data-guide="easy" className={clsx("shrink-0 border-white/10 bg-[#12132b] lg:static lg:z-auto lg:block lg:h-auto lg:w-[320px] lg:rounded-none lg:border-l lg:border-t-0", sheet === "change" ? SHEET : "hidden")}>
          {tool.kind === "choose" && picking ? <ChoosePanel it={picking} tool={tool} setTool={setTool} area={area} setArea={setArea} tolerance={tolerance} setTolerance={setTolerance} busy={!!busy} work={work} ask={ask} done={stopChoosing} />
            : !full && !byHand ? <EasyPanel editing={editing} doc={doc} options={options} time={time} selected={selected} select={select} busy={!!busy} run={run} work={work} tabs={last ? tabsOf(last, doc) : []} textBox={textBox} more={openTab} />
              : <div className="flex h-full flex-col">
                {!full && <button type="button" onClick={() => { setHand(null); setTool({ kind: "select" }); }} className="flex h-10 shrink-0 items-center gap-2 border-b border-white/10 px-3 text-[14px] font-medium text-primary hover:bg-white/5"><ArrowLeft className="size-4" />Back to the big buttons</button>}
                <div className="min-h-0 flex-1"><Inspector editing={editing} doc={doc} options={options} time={time} selected={selected} tool={tool} setTool={(t) => { setTool(t); if (t.kind !== "select") setSheet(""); }} textBox={textBox} onCrop={() => setPanel("crop")} onDesign={doc.kind === "picture" ? () => undefined : undefined} tab={tab} setTab={(t) => { setTab(t); setHand((h) => (h ? { ...h, tab: t } : h)); }} /></div>
              </div>}
        </aside>
      </div>
      {recording && <Recording on={recording} />}
      {guide && <Guide video={!!video} full={full} onClose={() => setGuide(false)} />}
      {panel === "inside" && one && <InsidePanel onClose={() => setPanel("")} done={(id_) => { setPanel(""); void about(id_).then((a) => edit((d) => change(d, one.id, (i) => ({ ...i, inside: { asset: id_, type: a.type === "video" ? "video" : "image", x: 0.5, y: 0.5, zoom: 1 } })))); }} />}
      {panel === "finish" && <FinishPanel doc={doc} options={options} work={work} onClose={() => setPanel("")} />}
      {panel === "look" && <Look work={work} seek={seek} select={select} video={!!video} onClose={() => setPanel("")} />}
      {panel === "many" && one && <Many it={one} doc={doc} work={work} onClose={() => setPanel("")} />}
      {panel === "ready" && <ReadyPanel options={options} doc={doc} onClose={() => setPanel("")} onMade={(m) => {
        const r = insertPiece(editing.now.current!, m.doc, now.current);
        edit(() => r.doc); setPanel(""); select([]); seek(r.at);
        toast("success", `It is in, ${Math.round(r.length)} seconds long. Press Play. Everything in it can be changed.`);
      }} />}
      {panel === "montage" && <Montage options={options} work={work} onClose={() => setPanel("")} />}
      {panel === "speak" && <Speak doc={doc} selected={selected} time={time} work={work} onClose={() => setPanel("")} />}
      {panel === "translate" && <Translate doc={doc} options={options} selected={selected} work={work} onClose={() => setPanel("")} />}
      {panel === "record" && <RecordPanel time={time} work={work} play={() => player.current && !player.current.playing && toggle()} stop={() => player.current?.stop()} onClose={() => setPanel("")} onOn={setRecording} />}
      {panel === "keys" && <Keys onClose={() => setPanel("")} />}
      {panel === "export" && <Export project={project} doc={doc} editing={editing} options={options} onClose={() => setPanel("")} look={() => setPanel("look")} />}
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
  return <input aria-label="Name of the project" value={text} maxLength={200} onChange={(e) => setText(e.target.value)} onBlur={() => text.trim() && text !== project.title && void rename(text)} onKeyDown={(e) => e.key === "Enter" && (e.target as HTMLInputElement).blur()} className="w-40 min-w-0 truncate rounded-md bg-transparent px-2 py-1 text-[14px] font-medium text-white outline-none hover:bg-white/5 focus:bg-white/10 sm:w-48" />;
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
/** A button with a word under its picture. */
function Wordy({ label, hint, icon, onClick, disabled }: { label: string; hint: string; icon: React.ReactNode; onClick: () => void; disabled?: boolean }) {
  return <button type="button" title={hint} disabled={disabled} onClick={onClick} className="flex h-11 min-w-[54px] shrink-0 flex-col items-center justify-center gap-0.5 rounded-lg px-2 text-[12px] font-medium leading-none text-text enabled:hover:bg-white/10 disabled:opacity-35">{icon}{label}</button>;
}

function Size({ zoom, setZoom, fit }: { zoom: number; setZoom: (z: number) => void; fit: () => void }) {
  return <span className="ml-auto hidden items-center gap-1 pl-2 sm:flex"><input type="range" aria-label="How large the timeline is" title="How large the timeline is" min={0} max={100} value={(Math.log(zoom || 1) / Math.log(600)) * 100} onChange={(e) => setZoom(600 ** (Number(e.target.value) / 100))} className="cf-slide w-24" /><button type="button" onClick={fit} className="whitespace-nowrap rounded px-2 py-1 text-[12px] text-muted hover:text-white">Show all</button></span>;
}

const Pill = ({ on, strong, disabled, onClick, children }: { on?: boolean; strong?: boolean; disabled?: boolean; onClick: () => void; children: React.ReactNode }) => <button type="button" aria-pressed={on} disabled={disabled} onClick={onClick} className={clsx("rounded-full px-3 py-1 text-[13px] font-medium disabled:opacity-40", strong ? "bg-primary text-primary-fg" : on ? "bg-white text-black" : "bg-white/10 enabled:hover:bg-white/20")}>{children}</button>;
