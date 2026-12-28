"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ApiError, api } from "@/lib/api";
import { type About, type Doc, type Item, type Options, type Project, type Word, asset, find, learn, played } from "./model";

let gestures = 0;
export const gesture = () => `!${++gestures}`;

export type Saving = "saved" | "saving" | "waiting" | "failed" | "changed";

/** What isn't saved yet also lies in this browser, so a crash, a power cut or a stopped app takes nothing away. */
const COPY = "clipforge.editor.";
const keepCopy = (id: string, revision: number, doc: Doc) => { try { localStorage.setItem(COPY + id, JSON.stringify({ revision, doc })); } catch { /* the browser's storage is full: saving goes on as always */ } };
const dropCopy = (id: string) => { try { localStorage.removeItem(COPY + id); } catch { /* nothing to drop */ } };
const copyOf = (id: string): { revision: number; doc: Doc } | null => { try { return JSON.parse(localStorage.getItem(COPY + id) || "null"); } catch { return null; } };

/** The open project: every change can be undone, and is saved by itself about a second later. */
export function useProject(id: string) {
  const [project, setProject] = useState<Project | null>(null);
  const [doc, setDoc] = useState<Doc | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState<Saving>("saved");
  const [counts, setCounts] = useState({ undo: 0, redo: 0 });
  const now = useRef<Doc | null>(null);
  const past = useRef<Doc[]>([]);
  const future = useRef<Doc[]>([]);
  const joined = useRef<{ key: string; at: number } | null>(null);
  const revision = useRef(0);
  const saved = useRef<Doc | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const busy = useRef<Promise<void> | null>(null);
  const copying = useRef<ReturnType<typeof setTimeout> | null>(null);
  const copied = useRef(0);
  const saveNow = useRef<(() => Promise<void>) | null>(null);
  const [brought, setBrought] = useState(false);

  const take = useCallback((p: Project) => {
    setProject(p);
    revision.current = p.revision;
    if (p.doc) { now.current = saved.current = p.doc; setDoc(p.doc); }
  }, []);

  const load = useCallback(() => {
    setError(null);
    api<Project>(`/editor/projects/${id}`).then((p) => {
      take(p); setSaving("saved"); past.current = []; future.current = [];
      const left = copyOf(id);
      if (left && p.doc && left.revision === p.revision && left.doc?.kind === p.doc.kind && Array.isArray(left.doc.tracks)) {  // the last changes never reached the app: they come back, and can be undone
        past.current = [p.doc]; now.current = left.doc; setDoc(left.doc); setSaving("waiting"); setBrought(true);
        timer.current = setTimeout(() => void saveNow.current?.(), 300);
      } else dropCopy(id);
      setCounts({ undo: past.current.length, redo: 0 });
    }, (e) => setError(e instanceof Error ? e.message : "This project couldn't be opened."));
  }, [id, take]);
  useEffect(load, [load]);

  const save = useCallback(async (): Promise<void> => {
    if (timer.current) { clearTimeout(timer.current); timer.current = null; }
    if (busy.current) await busy.current;
    const mine = now.current;
    if (!mine || mine === saved.current) return;
    setSaving("saving");
    busy.current = (async () => {
      try {
        const p = await api<Project>(`/editor/projects/${id}`, { method: "PUT", body: { doc: mine, revision: revision.current } });
        revision.current = p.revision;
        saved.current = mine;
        if (now.current === mine) { if (copying.current) { clearTimeout(copying.current); copying.current = null; } dropCopy(id); } else if (now.current) keepCopy(id, p.revision, now.current);
        setSaving(now.current === mine ? "saved" : "waiting");
      } catch (e) {
        const other = e instanceof ApiError && e.code === "changed";
        setSaving(other ? "changed" : "failed");
        if (!other) timer.current = setTimeout(() => void save(), 5000);  // tried again until it works
      } finally {
        busy.current = null;
      }
    })();
    await busy.current;
  }, [id]);
  useEffect(() => { saveNow.current = save; }, [save]);

  useEffect(() => {
    const leave = (e: BeforeUnloadEvent) => { if (now.current !== saved.current) { if (now.current) keepCopy(id, revision.current, now.current); void save(); e.preventDefault(); } };
    const gone = () => { if (now.current && now.current !== saved.current) keepCopy(id, revision.current, now.current); };
    window.addEventListener("beforeunload", leave);
    window.addEventListener("pagehide", gone);
    return () => { window.removeEventListener("beforeunload", leave); window.removeEventListener("pagehide", gone); void save(); };
  }, [id, save]);

  const put = useCallback((next: Doc) => {
    now.current = next;
    setDoc(next);
    setCounts({ undo: past.current.length, redo: future.current.length });
    setSaving((s) => (s === "changed" ? s : "waiting"));
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(() => void save(), 900);
    const copy = () => { copied.current = Date.now(); if (now.current && now.current !== saved.current) keepCopy(id, revision.current, now.current); };
    if (Date.now() - copied.current > 250) copy();  // at once, and not more than four times a second while a slider is pulled
    else copying.current ??= setTimeout(() => { copying.current = null; copy(); }, 250);
  }, [id, save]);

  /** ``key``: changes with the same key close after each other (a slider being pulled) are undone together; one that begins with "!" belongs
   *  to one movement of the mouse, however long it takes. */
  const edit = useCallback((fn: (d: Doc) => Doc, key?: string) => {
    if (!now.current) return;
    const next = fn(now.current);
    if (next === now.current) return;
    const t = Date.now();
    if (!(key && joined.current?.key === key && (key.startsWith("!") || t - joined.current.at < 1200))) {
      past.current.push(now.current);
      if (past.current.length > 200) past.current.shift();
    }
    joined.current = key ? { key, at: t } : null;
    future.current = [];
    put(next);
  }, [put]);

  const undo = useCallback(() => {
    const last = past.current.pop();
    if (!last || !now.current) return;
    future.current.push(now.current);
    joined.current = null;
    put(last);
  }, [put]);
  const redo = useCallback(() => {
    const next = future.current.pop();
    if (!next || !now.current) return;
    past.current.push(now.current);
    joined.current = null;
    put(next);
  }, [put]);

  const rename = useCallback(async (title: string) => {
    await save();
    const p = await api<Project>(`/editor/projects/${id}`, { method: "PUT", body: { title, revision: revision.current } });
    revision.current = p.revision;
    setProject((old) => (old ? { ...old, title: p.title } : old));
  }, [id, save]);

  return useMemo(() => ({ id, project, doc, now, error, saving, brought, load, take, save, edit, undo, redo, rename, canUndo: counts.undo > 0, canRedo: counts.redo > 0 }), [id, project, doc, error, saving, brought, load, take, save, edit, undo, redo, rename, counts]);
}
export type Editing = ReturnType<typeof useProject>;

let options: Promise<Options> | null = null;
export function useOptions(): Options | null {
  const [o, setO] = useState<Options | null>(null);
  useEffect(() => {
    options ??= api<Options>("/editor/options").catch((e) => { options = null; throw e; });
    options.then((x) => { learn(x); setO(x); }, () => undefined);
  }, []);
  return o;
}

// ------------------------------------------------------------------ what is known about the files, once for the whole screen
const known = new Map<string, Promise<About>>();
const facts = new Map<string, About>();
export function about(id: string): Promise<About> {
  let p = known.get(id);
  if (!p) {
    p = api<About>(`/editor/files/${encodeURIComponent(id)}/about`).then((a) => { facts.set(id, a); return a; });
    p.catch(() => known.delete(id));
    known.set(id, p);
  }
  return p;
}
export const factsOf = (id?: string) => (id ? facts.get(id) : undefined);
export const forget = (id: string) => { known.delete(id); facts.delete(id); };

export function useAbout(ids: string[]): Map<string, About> {
  const [, tick] = useState(0);
  const key = ids.join("|");
  useEffect(() => {
    let on = true;
    for (const id of key ? key.split("|") : []) if (!facts.has(id)) about(id).then(() => on && tick((n) => n + 1), () => undefined);
    return () => { on = false; };
  }, [key]);
  return facts;
}

type Peaks = { rate: number; peaks: number[] };
const waves = new Map<string, Promise<Peaks>>();
export function peaks(id: string): Promise<Peaks> {
  let p = waves.get(id);
  if (!p) { p = api<Peaks>(`/editor/files/${encodeURIComponent(id)}/peaks`); p.catch(() => waves.delete(id)); waves.set(id, p); }
  return p;
}

export type Job = { id: string; status: string; progress: number; label: string | null; error: { message?: string } | null; result: any };
/** Wait for a job; ``tell`` hears how far it is. */
export async function finished(id: string, tell?: (j: Job) => void, signal?: AbortSignal): Promise<any> {
  for (;;) {
    if (signal?.aborted) throw new Error("Stopped");
    const job = await api<Job>(`/jobs/${id}`);
    tell?.(job);
    if (job.status === "completed") return job.result;
    if (["failed", "cancelled", "dead", "blocked"].includes(job.status)) throw new Error(job.error?.message ?? (job.status === "cancelled" ? "Stopped" : "That didn't work."));
    await new Promise((r) => setTimeout(r, 700));
  }
}

/** One of the big buttons (0.11.0): a job of the server; ``say`` hears in words what is being done. */
export async function smart<T = any>(body: Record<string, unknown>, say?: (text: string) => void, signal?: AbortSignal): Promise<T> {
  const { job_id } = await api<{ job_id: string }>("/editor/smart", { body });
  const stop = () => void api(`/jobs/${job_id}/cancel`, { method: "POST" }).catch(() => undefined);
  signal?.addEventListener("abort", stop, { once: true });
  try { return await finished(job_id, (j) => say?.(j.status === "queued" ? "Waiting for its turn…" : `${j.label ?? "Working"}${j.progress > 0.02 ? ` · ${Math.round(j.progress * 100)}%` : ""}`), signal); }
  finally { signal?.removeEventListener("abort", stop); }
}

// ------------------------------------------------------------------ what is said in the files: heard once, used for captions, for cutting by words and for the zooms
type Listened = { from: number; to: number; language: string; words: Word[] };
const heardIn = new Map<string, Listened>();
const HEARD = "clipforge.editor.words.";
let tellHeard: (() => void)[] = [];
export function wordsOf(id: string): Word[] | undefined { return listened(id)?.words; }
function listened(id: string): Listened | undefined {
  if (!heardIn.has(id)) try { const got = JSON.parse(localStorage.getItem(HEARD + id) || "null"); if (Array.isArray(got?.words)) heardIn.set(id, got); } catch { /* it is heard again */ }
  return heardIn.get(id);
}
export function useHeard(): number {
  const [n, tick] = useState(0);
  useEffect(() => { const f = () => tick((x) => x + 1); tellHeard.push(f); return () => { tellHeard = tellHeard.filter((g) => g !== f); }; }, []);
  return n;
}
/** What of these items still has to be listened to. */
export const unheard = (items: Item[]) => items.filter((i) => { const h = listened(i.asset!), a = i.in ?? 0; return !h || h.from > a + 0.05 || h.to < a + played(i, i.duration) - 0.05; });
export async function listen(items: Item[], language: string, say: (t: string) => void, signal?: AbortSignal, again = false): Promise<void> {
  for (const id of new Set((again ? items : unheard(items)).map((i) => i.asset!))) {
    const mine = items.filter((i) => i.asset === id), from = Math.min(...mine.map((i) => i.in ?? 0)), to = Math.max(...mine.map((i) => (i.in ?? 0) + played(i, i.duration)));
    say("Listening to what is said…");
    const { job_id } = await api<{ job_id: string }>(`/editor/files/${encodeURIComponent(id)}/words`, { body: { language, start: from, end: to } });
    const words: Word[] = await finished(job_id, (j) => say(`${j.label ?? "Listening"} · ${Math.round(j.progress * 100)}%`), signal).then((r) => r.words, (e) => { if (/No speech/.test(String(e))) return []; throw e; });
    const h: Listened = { from, to, language, words };
    heardIn.set(id, h);
    try { const text = JSON.stringify(h); if (text.length < 700_000) localStorage.setItem(HEARD + id, text); } catch { /* full: it is known until the page is closed */ }
    tellHeard.forEach((f) => f());
  }
}

// ------------------------------------------------------------------ the picture from the server: exactly what the export will have
export type Shot = { image: string; boxes: Record<string, [number, number, number, number, number]>; t: number; doc: Doc };

/** The exact picture at ``t``; while things change only the newest is asked for, one at a time. */
export function useShot(id: string, doc: Doc | null, t: number, width: number, without: string[], on: boolean) {
  const [shot, setShot] = useState<Shot | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const wish = useRef<{ doc: Doc; t: number; width: number; without: string[] } | null>(null);
  const running = useRef(false);
  const alive = useRef(true);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);
  const run = useCallback(async () => {
    if (running.current) return;
    running.current = true;
    setBusy(true);
    while (wish.current && alive.current) {
      const body = wish.current;
      wish.current = null;
      try {
        const got = { ...(await api<Shot>(`/editor/projects/${id}/frame`, { body })), doc: body.doc };
        const im = new Image();
        im.src = got.image;
        await im.decode().catch(() => undefined);  // shown only when it is ready, so nothing flickers
        if (alive.current) { setShot(got); setProblem(null); }
      } catch (e) {
        if (alive.current) setProblem(e instanceof Error ? e.message : "The picture couldn't be drawn.");
      }
    }
    running.current = false;
    if (alive.current) setBusy(false);
  }, [id]);
  const left = without.join("|");
  useEffect(() => {
    if (!doc || !on || width < 32) return;
    wish.current = { doc, t: Math.max(0, t), width: Math.round(width), without: left ? left.split("|") : [] };
    const wait = setTimeout(() => void run(), 25);
    return () => clearTimeout(wait);
  }, [doc, t, width, left, on, run]);
  return { shot, problem, busy };
}

export type Sprite = { image: string | null; w?: number; h?: number; middle?: [number, number]; mask?: boolean };
const sprites = new Map<string, Promise<Sprite>>();
/** One item alone as a picture with nothing behind it; the same looks are asked for once. */
export function sprite(id: string, doc: Doc, item: string, width: number, t?: number): Promise<Sprite> {
  const it = find(doc, item);
  if (!it) return Promise.resolve({ image: null });
  const { x: _x, y: _y, rotate: _r, start: _s, opacity: _o, keyframes: _k, anim_in: _i, anim_out: _u, anim_loop: _l, transition: _t, flip_h: _h, flip_v: _v, volume: _w, group: _g, ...looks } = it;
  const key = `${id}|${t ?? ""}|${width}|${doc.w}x${doc.h}|${JSON.stringify(looks)}`;
  let p = sprites.get(key);
  if (!p) {
    const alone: Doc = { ...doc, tracks: [{ id: "one", type: "visual", name: "", items: [it] }], markers: [] };
    p = api<Sprite>(`/editor/projects/${id}/item`, { body: { doc: alone, item, width: Math.round(width), ...(t === undefined ? {} : { t }) } });
    p.catch(() => sprites.delete(key));
    sprites.set(key, p);
    if (sprites.size > 600) sprites.delete(sprites.keys().next().value!);
  }
  return p;
}

const tables = new Map<string, Promise<ImageBitmap>>();
/** A colour setting as a table for the player. */
export function table(colour: object): Promise<ImageBitmap> {
  const key = JSON.stringify(colour);
  let p = tables.get(key);
  if (!p) {
    p = (async () => {
      const { apiRaw } = await import("@/lib/api");
      const r = await apiRaw("/editor/colour", key, "application/json");
      return createImageBitmap(await r.blob(), { colorSpaceConversion: "none", premultiplyAlpha: "none" });
    })();
    p.catch(() => tables.delete(key));
    tables.set(key, p);
    if (tables.size > 60) tables.delete(tables.keys().next().value!);
  }
  return p;
}

export const playUrl = (id: string, light = 0) => `${asset(id, "play")}${light ? `?v=${light}` : ""}`;
