"use client";

import clsx from "clsx";
import { Loader2, Search, Upload, X } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, uploadMedia } from "@/lib/api";
import { useToast } from "../toast";
import { Button, Modal, ProgressBar } from "../ui";
import { Thumb } from "./fields";
import { type Design, type Doc, type Options, asset, clock } from "./model";
import { smart } from "./state";

export type Ready = { key: string; label: string; group: string; about: string; least: number; most: number; good: string; size: string; music: string; sound: boolean; fields: { key: string; label: string; example: string; lines: boolean }[] };
export type Mine = { id: string; kind: "video" | "picture"; title: string; width: number; height: number; preview_url: string | null; poster?: { asset: string; type: string; t: number } | null; places: number; texts: { key: string; text: string }[] };
type Made = { doc: Doc; title: string; duration: number };
type FileOf = { asset: string; type: string; name: string; duration: number | null; url: string };
const field = "w-full rounded-lg border border-border bg-surface-2 px-3 py-2 text-[14px] text-text outline-none focus:border-primary";
export const Choice = ({ on, onClick, children, disabled }: { on: boolean; onClick: () => void; children: React.ReactNode; disabled?: boolean }) => <button type="button" aria-pressed={on} disabled={disabled} onClick={onClick} className={clsx("rounded-lg border px-3 py-1.5 text-[13px] disabled:opacity-40", on ? "border-primary bg-primary-soft text-primary" : "border-border text-muted hover:text-text")}>{children}</button>;

/** Photos and videos to choose from, in the order in which they are clicked; new ones come from the computer. */
export function FilePick({ mine, setMine, most = 60, pictures }: { mine: string[]; setMine: (fn: (m: string[]) => string[]) => void; most?: number; pictures?: boolean }) {
  const toast = useToast();
  const [files, setFiles] = useState<FileOf[] | null>(null);
  const [share, setShare] = useState<number | null>(null);
  const [over, setOver] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const load = useCallback(() => api<{ files: FileOf[] }>("/editor/media").then((r) => setFiles(r.files.filter((f) => f.type === "image" || (f.type === "video" && !pictures))), () => setFiles([])), [pictures]);
  useEffect(() => { void load(); }, [load]);
  const add = (id: string) => setMine((m) => (m.includes(id) ? m : most === 1 ? [id] : m.length < most ? [...m, id] : m));
  const take = async (list: File[]) => {
    const n = list.length;
    for (let i = 0; i < n; i++) {
      setShare(i / n);
      try { const up = await uploadMedia(list[i], (p) => setShare((i + p) / n)); await load(); add(up.asset_id); } catch (e) { toast("error", `${list[i].name}: ${e instanceof Error ? e.message : "this file can't be used."}`); }
    }
    setShare(null);
  };
  return (
    <div onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={(e) => { e.preventDefault(); setOver(false); void take(Array.from(e.dataTransfer.files)); }} className={clsx("rounded-xl", over && "ring-2 ring-primary")}>
      <input ref={input} type="file" multiple={most > 1} hidden accept={`${pictures ? "image/*" : "video/*,image/*,.mkv"},.cr2,.cr3,.nef,.nrw,.arw,.dng,.orf,.rw2,.raf,.pef,.srw`} onChange={(e) => { if (e.target.files) void take(Array.from(e.target.files)); e.target.value = ""; }} />
      <div className="grid max-h-60 grid-cols-3 gap-2 overflow-y-auto sm:grid-cols-5">
        <button type="button" onClick={() => input.current?.click()} className="flex h-20 flex-col items-center justify-center gap-1 rounded-lg border-2 border-dashed border-border text-[13px] text-muted hover:border-primary hover:text-text">{share !== null ? <><Loader2 className="size-5 animate-spin" />{Math.round(share * 100)}%</> : <><Upload className="size-5" />Add files</>}</button>
        {files?.map((f) => {
          const n = mine.indexOf(f.asset);
          return (
            <button key={f.asset} type="button" aria-pressed={n >= 0} aria-label={f.name} title={f.name} onClick={() => (n >= 0 ? setMine((m) => m.filter((a) => a !== f.asset)) : add(f.asset))} className={clsx("relative h-20 overflow-hidden rounded-lg border-2 bg-black", n >= 0 ? "border-primary" : "border-transparent")}>
              <Thumb className="size-full" src={f.type === "image" ? f.url : `${asset(f.asset, "strip")}?start=${((f.duration ?? 1) / 3).toFixed(1)}&end=${((f.duration ?? 1) / 3 + 0.5).toFixed(1)}&count=1`} />
              {n >= 0 && <span className="absolute left-1 top-1 flex size-5 items-center justify-center rounded-full bg-primary text-[12px] font-bold text-primary-fg">{n + 1}</span>}
              {f.duration ? <span className="absolute bottom-1 right-1 rounded bg-black/70 px-1 text-[11px] text-white">{clock(f.duration, false)}</span> : null}
            </button>
          );
        })}
      </div>
    </div>
  );
}

const SIZES = [["9:16", "Upright", 1080, 1920], ["16:9", "Wide", 1920, 1080], ["1:1", "Square", 1080, 1080], ["4:5", "Post", 1080, 1350]] as const;
const COLOURS = ["auto", "#FFD400", "#FF3B30", "#FF7A00", "#22C55E", "#22D3EE", "#3B82F6", "#8B5CF6", "#EC4899", "#FFFFFF"];

/** One window: files, words, done. ``fixed``: the shape of the project it goes into. */
export function MakeReady({ ready, options, fixed, onClose, onMade }: { ready: Ready; options: Options; fixed?: { w: number; h: number }; onClose: () => void; onMade: (m: Made) => void }) {
  const [mine, setMine] = useState<string[]>([]);
  const [words, setWords] = useState<Record<string, string>>(() => Object.fromEntries(ready.fields.map((f) => [f.key, f.example])));
  const [size, setSize] = useState<string>(ready.size);
  const [music, setMusic] = useState(ready.music && `music:${ready.music}`);
  const [accent, setAccent] = useState("#FFD400");
  const [more, setMore] = useState(false);
  const run = useWork(onMade);
  const lacks = Math.max(0, ready.least - mine.length);
  const go = () => {
    const s = SIZES.find((x) => x[0] === size)!;
    run.go({ what: "template", key: ready.key, files: mine, words, w: fixed?.w ?? s[2], h: fixed?.h ?? s[3], accent, ...(music ? { music } : {}) });
  };
  const files = ready.most === ready.least ? `${ready.least}` : ready.least ? `${ready.least} to ${ready.most}` : `up to ${ready.most}`;
  return (
    <Modal open wide title={ready.label} onClose={() => { run.stop(); onClose(); }} footer={<Go run={run} ready={!lacks} go={go} label={lacks ? `Choose ${lacks} more ${lacks === 1 ? "file" : "files"}` : fixed ? "Put it in" : "Make my video"} />}>
      <div className="grid gap-5 text-[14px] sm:grid-cols-[168px_minmax(0,1fr)]">
        <div className="hidden sm:block">
          <Moving kind={ready.key} size={fixed ? (fixed.w > fixed.h ? "16:9" : "9:16") : size} always />
          <p className="mt-2 text-[13px] text-muted">{ready.about}</p>
        </div>
        <div className="min-w-0 space-y-4">
          <div><p className="mb-2 font-medium">1. Your photos and videos <span className="font-normal text-muted">({files}{ready.good && `: ${ready.good}`})</span></p><FilePick mine={mine} setMine={(fn) => setMine((m) => fn(m))} most={ready.most} /></div>
          <div><p className="font-medium">2. Your words</p><p className="mb-2 text-[12px] text-muted">These are examples. Write your own; what you empty is left out. *Stars* around a word give it the colour.</p>
            <div className="space-y-2">{ready.fields.map((f) => (
              <label key={f.key} className="block"><span className="mb-1 block text-[13px] text-muted">{f.label}{f.lines && " (one in each line)"}</span>
                {f.lines ? <textarea rows={Math.min(6, words[f.key].split("\n").length + 1)} value={words[f.key]} maxLength={2000} onChange={(e) => setWords({ ...words, [f.key]: e.target.value })} className={field} />
                  : <input value={words[f.key]} maxLength={300} onChange={(e) => setWords({ ...words, [f.key]: e.target.value })} className={field} />}</label>))}</div></div>
          <button type="button" aria-expanded={more} onClick={() => setMore(!more)} className="text-[13px] font-medium text-primary">{more ? "Hide shape, music and colour" : "Change shape, music and colour"}</button>
          {more && <div className="space-y-3">
            {!fixed && <div className="flex flex-wrap gap-1.5">{SIZES.map(([k, label]) => <Choice key={k} on={size === k} onClick={() => setSize(k)}>{label} {k}</Choice>)}</div>}
            <div className="flex flex-wrap gap-1.5">{[...options.music, { asset: "", label: "No music", about: "" }].map((m) => <Choice key={m.asset} on={music === m.asset} onClick={() => setMusic(m.asset)}>{m.label}</Choice>)}</div>
            <div className="flex flex-wrap items-center gap-1.5">{COLOURS.map((c) => <button key={c} type="button" aria-pressed={accent === c} aria-label={c === "auto" ? "Colour out of the photo" : `Colour ${c}`} onClick={() => setAccent(c)} className={clsx("h-8 rounded-lg border-2", c === "auto" ? "px-2 text-[12px]" : "w-8", accent === c ? "border-primary" : "border-border")} style={c === "auto" ? undefined : { background: c }}>{c === "auto" && "From the photo"}</button>)}</div>
          </div>}
        </div>
      </div>
    </Modal>
  );
}

/** A picture out of a design: photos, words, shape, done. */
export function MakePicture({ design: d, onClose, onMade }: { design: Design; onClose: () => void; onMade: (m: { doc: Doc; title: string }) => void }) {
  const toast = useToast();
  const most = d.wants === "none" ? 0 : d.wants === "four" ? 4 : d.wants === "two" ? 2 : 1;
  const [mine, setMine] = useState<string[]>([]);
  const [headline, setHeadline] = useState(d.words[0]);
  const [small, setSmall] = useState(d.words[1]);
  const [more, setMore] = useState<Record<string, string>>(() => Object.fromEntries(d.fields.map((f) => [f.key, f.example])));
  const [size, setSize] = useState("4:5");
  const [accent, setAccent] = useState("#FFD400");
  const [busy, setBusy] = useState(false);
  const go = async () => {
    const s = SIZES.find((x) => x[0] === size) ?? SIZES[0];
    setBusy(true);
    try { const r = await api<{ doc: Doc }>("/editor/design", { body: { key: d.key, w: s[2], h: s[3], headline: headline.trim() || " ", small, more, photos: mine, accent: accent === "auto" ? "" : accent } }); onMade({ doc: r.doc, title: headline.replace(/\*/g, "").trim().slice(0, 80) || d.label }); }
    catch (e) { toast("error", e instanceof Error ? e.message : "That didn't work."); setBusy(false); }
  };
  return (
    <Modal open wide title={d.label} onClose={onClose} footer={<Button disabled={busy} onClick={() => void go()}>{busy ? "Making it…" : "Make my picture"}</Button>}>
      <div className="grid gap-5 text-[14px] sm:grid-cols-[168px_minmax(0,1fr)]">
        <div className="hidden sm:block">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img alt="" src={`/api/editor/designs/${d.key}/${size === "16:9" ? "wide" : "tall"}.jpg`} className="w-full rounded-xl" />
          <p className="mt-2 text-[13px] text-muted">{d.about}</p>
        </div>
        <div className="min-w-0 space-y-4">
          <div className="flex flex-wrap gap-1.5">{SIZES.map(([k, label]) => <Choice key={k} on={size === k} onClick={() => setSize(k)}>{label} {k}</Choice>)}</div>
          {most > 0 && <div><p className="mb-2 font-medium">Your {most === 1 ? "photo" : "photos"} <span className="font-normal text-muted">{most === 1 ? "" : `(up to ${most})`}{d.wants === "person" ? "(a clear person or thing is cut out by itself)" : ""}</span></p><FilePick pictures mine={mine} setMine={(fn) => setMine((m) => fn(m))} most={most} /></div>}
          <div><p className="font-medium">Your words</p><p className="mb-2 text-[12px] text-muted">These are examples. What you empty is left out. *Stars* around a word give it the colour.</p>
            <div className="space-y-2">
              <input aria-label="Main line" value={headline} maxLength={300} onChange={(e) => setHeadline(e.target.value)} className={field} />
              {(d.words[1] || d.group !== "Collage") && <input aria-label="Small line" placeholder="Small line" value={small} maxLength={200} onChange={(e) => setSmall(e.target.value)} className={field} />}
              {d.fields.map((f) => <label key={f.key} className="block"><span className="mb-1 block text-[13px] text-muted">{f.label}{f.lines && " (one in each line)"}</span>
                {f.lines ? <textarea rows={Math.min(7, more[f.key].split("\n").length + 1)} value={more[f.key]} maxLength={1000} onChange={(e) => setMore({ ...more, [f.key]: e.target.value })} className={field} /> : <input value={more[f.key]} maxLength={300} onChange={(e) => setMore({ ...more, [f.key]: e.target.value })} className={field} />}</label>)}
            </div></div>
          <div className="flex flex-wrap items-center gap-1.5"><span className="mr-1 text-[13px] text-muted">Colour</span>{COLOURS.map((c) => <button key={c} type="button" aria-pressed={accent === c} aria-label={c === "auto" ? "Colour out of the photo" : `Colour ${c}`} onClick={() => setAccent(c)} className={clsx("h-8 rounded-lg border-2", c === "auto" ? "px-2 text-[12px]" : "w-8", accent === c ? "border-primary" : "border-border")} style={c === "auto" ? undefined : { background: c }}>{c === "auto" && "From the photo"}</button>)}</div>
        </div>
      </div>
    </Modal>
  );
}

/** A project of your own once more: other files, other words, all the rest as it was. */
export function MakeAgain({ mine: m, onClose, onMade }: { mine: Mine; onClose: () => void; onMade: (m: Made) => void }) {
  const [files, setFiles] = useState<string[]>([]);
  const [words, setWords] = useState<Record<string, string>>(() => Object.fromEntries(m.texts.map((t) => [t.key, t.text])));
  const run = useWork(onMade);
  return (
    <Modal open wide title={m.title} onClose={() => { run.stop(); onClose(); }} footer={<Go run={run} ready go={() => run.go({ what: "again", project: m.id, files, words })} label={m.kind === "video" ? "Make my video" : "Make my picture"} />}>
      <div className="space-y-4 text-[14px]">
        {m.places > 0 && <div><p className="mb-2 font-medium">New files <span className="font-normal text-muted">({m.places === 1 ? "one place" : `${m.places} places`}, in the order in which they are seen; the places you don&apos;t fill stay as they are)</span></p><FilePick mine={files} setMine={(fn) => setFiles((x) => fn(x))} most={m.places} pictures={m.kind === "picture"} /></div>}
        {m.texts.length > 0 && <div><p className="mb-2 font-medium">New words</p><div className="space-y-2">{m.texts.map((t) => <input key={t.key} aria-label={`Instead of ${t.text}`} value={words[t.key]} maxLength={1000} onChange={(e) => setWords({ ...words, [t.key]: e.target.value })} className={field} />)}</div></div>}
      </div>
    </Modal>
  );
}

type Run = { said: string; go: (body: Record<string, unknown>) => void; stop: () => void };
function useWork(onMade: (m: Made) => void): Run {
  const toast = useToast();
  const [said, setSaid] = useState("");
  const at = useRef<AbortController | null>(null);
  const stop = () => { at.current?.abort(); at.current = null; setSaid(""); };
  useEffect(() => () => at.current?.abort(), []);
  const go = (body: Record<string, unknown>) => {
    const c = new AbortController();
    at.current = c;
    setSaid("Starting…");
    smart<Made>(body, setSaid, c.signal).then((r) => { if (!c.signal.aborted) onMade(r); }, (e) => { if (!c.signal.aborted) { toast("error", e instanceof Error ? e.message : "That didn't work."); setSaid(""); } });
  };
  return { said, go, stop };
}
const Go = ({ run, ready, go, label }: { run: Run; ready: boolean; go: () => void; label: string }) => run.said
  ? <div className="flex w-full items-center gap-3"><span role="status" className="min-w-0 flex-1 truncate text-[13px] text-muted">{run.said}</span><div className="w-28"><ProgressBar value={Number(/(\d+)%/.exec(run.said)?.[1] ?? 3) / 100} /></div><Button size="sm" variant="ghost" onClick={run.stop}>Stop</Button></div>
  : <Button disabled={!ready} onClick={go}>{label}</Button>;

/** What a template looks like: a picture, and the whole of it in quick motion while the mouse is over it. */
function Moving({ kind, size, always, className }: { kind: string; size: string; always?: boolean; className?: string }) {
  const [on, setOn] = useState(false);
  const wide = size === "16:9", url = `/api/editor/templates/${kind}/${wide ? "wide" : "tall"}`;
  return (
    <span onMouseEnter={() => setOn(true)} onMouseLeave={() => setOn(false)} className={clsx("relative block overflow-hidden rounded-xl bg-black", className ?? (wide ? "aspect-video" : "aspect-[9/16]"))}>
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img alt="" loading="lazy" src={`${url}.jpg`} className="absolute inset-0 size-full object-cover" />
      {/* eslint-disable-next-line @next/next/no-img-element */}
      {(on || always) && <img alt="" key={url} src={`${url}.webp`} className="absolute inset-0 size-full object-cover" />}
    </span>
  );
}

/** What most people come for stands first. */
const ORDER = ["Posts", "Business", "Occasions", "Collage"];
const first = (g: string) => (ORDER.includes(g) ? ORDER.indexOf(g) : 9);

/** Everything that is ready-made, by what it is for. */
export function Gallery({ onPick, onMine, changed, designs, onDesign }: { onPick: (r: Ready) => void; onMine?: (m: Mine) => void; changed?: number; designs?: Design[]; onDesign?: (d: Design) => void }) {
  const [pictures, setPictures] = useState(false);
  const [all, setAll] = useState<{ templates: Ready[]; mine: Mine[] } | null>(null);
  const [group, setGroup] = useState("");
  const [find, setFind] = useState("");
  useEffect(() => { let on = true; api<{ templates: Ready[]; mine: Mine[] }>("/editor/templates").then((r) => { if (on) setAll(r); }, () => undefined); return () => { on = false; }; }, [changed]);
  const groups = useMemo(() => [...new Set((pictures ? designs : all?.templates)?.map((t) => t.group) ?? [])].sort((a, b) => (pictures ? first(a) - first(b) : 0)), [all, designs, pictures]);
  const want = find.trim().toLowerCase();
  const shown = (all?.templates ?? []).filter((t) => (want ? `${t.label} ${t.about} ${t.group} ${t.good}`.toLowerCase().includes(want) : !group || t.group === group));
  const drawn = [...(designs ?? [])].sort((a, b) => first(a.group) - first(b.group)).filter((d) => (want ? `${d.label} ${d.about} ${d.group}`.toLowerCase().includes(want) : !group || d.group === group));
  const mine = onMine && (!group || group === "mine") && !want ? (all?.mine ?? []).filter((m) => (m.kind === "picture") === pictures) : [];
  return (
    <div>
      <div className="mb-3 flex flex-wrap items-center gap-1.5">
        {designs && <span role="tablist" aria-label="What to make" className="mr-2 flex rounded-xl bg-surface-2 p-1">{([["Videos", false], ["Pictures", true]] as const).map(([label, on]) => <button key={label} type="button" role="tab" aria-selected={pictures === on} onClick={() => { setPictures(on); setGroup(""); }} className={clsx("rounded-lg px-4 py-1.5 text-[14px] font-semibold", pictures === on ? "bg-primary text-primary-fg" : "text-muted hover:text-text")}>{label}</button>)}</span>}
        <label className="relative mr-1 min-w-40 flex-1 sm:max-w-60"><Search className="pointer-events-none absolute left-2.5 top-2.5 size-4 text-muted" /><input aria-label="Search the templates" placeholder="Search: birthday, sale, quiz…" value={find} onChange={(e) => setFind(e.target.value)} className={clsx(field, "h-9 pl-8 text-[13px]")} />{find && <button type="button" aria-label="Clear the search" onClick={() => setFind("")} className="absolute right-2 top-2.5 text-muted"><X className="size-4" /></button>}</label>
        {["", ...groups].map((g) => <Choice key={g} on={group === g && !want} onClick={() => { setGroup(g); setFind(""); }}>{g || "All"}</Choice>)}
        {onMine && !!all?.mine.some((m) => (m.kind === "picture") === pictures) && <Choice on={group === "mine" && !want} onClick={() => { setGroup("mine"); setFind(""); }}>My templates</Choice>}
      </div>
      <div className="flex gap-3 overflow-x-auto pb-2">
        {mine.map((m) => (
          <button key={m.id} type="button" onClick={() => onMine!(m)} title="Your own project, with new files and words" className="w-32 shrink-0 text-left">
            <span className="flex aspect-[9/16] items-center justify-center overflow-hidden rounded-xl border-2 border-primary/50 bg-black">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              {m.preview_url ? <img alt="" src={m.preview_url} className="size-full object-contain" /> : m.poster ? <Thumb className="size-full" src={m.poster.type === "image" ? asset(m.poster.asset, "play") : `${asset(m.poster.asset, "strip")}?start=${m.poster.t}&end=${m.poster.t + 0.5}&count=1`} /> : null}
            </span>
            <span className="mt-1 block truncate text-[13px] font-medium">{m.title}</span><span className="block truncate text-[12px] text-muted">Yours</span>
          </button>))}
        {pictures && group !== "mine" && drawn.map((d) => (
          <button key={d.key} type="button" onClick={() => onDesign!(d)} title={d.about} className="group w-32 shrink-0 text-left">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img alt="" loading="lazy" src={`/api/editor/designs/${d.key}/tall.jpg`} className="aspect-[9/16] w-full rounded-xl border border-border object-cover group-hover:border-primary" />
            <span className="mt-1 block truncate text-[13px] font-medium">{d.label}</span><span className="block truncate text-[12px] text-muted">{d.wants === "none" ? "no photo needed" : d.wants === "four" ? "3 or 4 photos" : d.wants === "two" ? "2 photos" : "1 photo"}</span>
          </button>))}
        {!pictures && group !== "mine" && shown.map((t) => (
          <button key={t.key} type="button" onClick={() => onPick(t)} title={t.about} className="group w-32 shrink-0 text-left">
            <Moving kind={t.key} size="9:16" className="aspect-[9/16] border border-border group-hover:border-primary" />
            <span className="mt-1 block truncate text-[13px] font-medium">{t.label}</span><span className="block truncate text-[12px] text-muted">{t.good || t.group}</span>
          </button>))}
        {all && !(pictures ? drawn : shown).length && !mine.length && <p className="py-8 text-[14px] text-muted">Nothing fits “{find}”. Try another word.</p>}
        {!all && Array.from({ length: 7 }, (_, i) => <span key={i} className="aspect-[9/16] w-32 shrink-0 animate-pulse rounded-xl bg-surface-2" />)}
      </div>
    </div>
  );
}

/** Inside the editor: a ready-made piece goes into the project that is open. */
export function ReadyPanel({ options, doc, onClose, onMade }: { options: Options; doc: Doc; onClose: () => void; onMade: (m: Made) => void }) {
  const [one, setOne] = useState<Ready | null>(null);
  if (one) return <MakeReady ready={one} options={options} fixed={{ w: doc.w, h: doc.h }} onClose={() => setOne(null)} onMade={onMade} />;
  return <Modal open wide title="Ready-made" onClose={onClose}><p className="mb-3 text-[14px] text-muted">An intro, an end screen, a quiz, photos on the beat: it goes in where the line stands, and everything in it can be changed.</p><Gallery onPick={setOne} /></Modal>;
}

/** Which photo or video stands in the letters. */
export function InsidePanel({ onClose, done }: { onClose: () => void; done: (asset: string) => void }) {
  const [mine, setMine] = useState<string[]>([]);
  return <Modal open wide title="Photo in the letters" onClose={onClose} footer={<Button disabled={!mine.length} onClick={() => done(mine[0])}>Put it in</Button>}><p className="mb-3 text-[14px] text-muted">Choose a photo or a video. It is seen only where the letters or the shape are; thick letters show the most.</p><FilePick mine={mine} setMine={(fn) => setMine((m) => fn(m))} most={1} /></Modal>;
}
