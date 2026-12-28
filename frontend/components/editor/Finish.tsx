"use client";

// The windows that open over the editor: crop, transition, earlier versions, export.

import clsx from "clsx";
import { Download, Loader2, RotateCcw } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api, timeAgo } from "@/lib/api";
import { useToast } from "../toast";
import { Button, LinkButton, Modal, ProgressBar } from "../ui";
import { Check } from "./fields";
import { type Doc, type Item, type Move, type Options, type Project, asset, clamp, clock, find, lengthOf, sourceTime } from "./model";
import { type Job, type useProject, factsOf, finished } from "./state";

const Opt = ({ on, onClick, children }: { on: boolean; onClick: () => void; children: React.ReactNode }) => <button type="button" aria-pressed={on} onClick={onClick} className={clsx("rounded-lg border px-2.5 py-1.5 text-left text-[13px]", on ? "border-primary bg-primary-soft text-primary" : "border-border text-muted hover:text-text")}>{children}</button>;

export function Between({ doc, id, options, set, all }: { doc: Doc; id: string; options: { key: string; label: string; group?: string }[]; set: (m?: Move) => void; all: (m: Move) => void }) {
  const m = find(doc, id)?.transition;
  return (
    <div className="space-y-3">
      {[...new Set(options.map((o) => o.group))].map((g) => <div key={g}><p className="mb-1 text-[12px] font-medium text-muted">{g}</p><div className="flex flex-wrap gap-1.5">{options.filter((o) => o.group === g).map((o) => <button key={o.key} type="button" aria-pressed={m?.type === o.key} onClick={() => set({ type: o.key, duration: m?.duration ?? 0.5 })} className={clsx("rounded-lg border px-2.5 py-1.5 text-[12px]", m?.type === o.key ? "border-primary bg-primary-soft text-primary" : "border-border text-muted hover:text-text")}>{o.label}</button>)}</div></div>)}
      {m && <label className="flex items-center gap-3 text-[13px]">How long<input type="range" min={0.1} max={2} step={0.05} value={m.duration} onChange={(e) => set({ ...m, duration: Number(e.target.value) })} className="flex-1 accent-[#7c3aed]" /><span className="w-12 tabular-nums">{m.duration.toFixed(2)} s</span></label>}
      {m && <div className="flex gap-2"><Button size="sm" variant="secondary" onClick={() => all(m)}>Use it on every cut of this track</Button><Button size="sm" variant="ghost" onClick={() => set(undefined)}>None</Button></div>}
    </div>
  );
}

// ------------------------------------------------------------------ crop
export function CropBox({ it, time, doc, onClose, done }: { it: Item; time: number; doc: Doc; onClose: () => void; done: (c?: Item["crop"]) => void }) {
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
export function Versions({ id, onClose, back, save }: { id: string; onClose: () => void; back: (p: Project) => void; save: () => Promise<void> }) {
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

type Made = { url: string; print?: { mm: number[]; dpi: number; edge: number }; filename?: string; posts?: number; cover?: string | null; duration?: number; width?: number; height?: number };
const PAPERS = [["a3", "A3 poster"], ["a4", "A4 page"], ["a5", "A5 flyer"], ["a6", "Postcard"], ["card", "Business card"], ["photo", "Photo 10 × 15"]] as const;
export function Export({ project, doc, editing, options, onClose, look }: { project: Project; doc: Doc; options: Options; editing: ReturnType<typeof useProject>; onClose: () => void; look?: () => void }) {
  const [quality, setQuality] = useState("good");
  const [ending, setEnding] = useState(doc.background.type === "none" && !project.cover ? "png" : "jpg");
  const [part, setPart] = useState(false);
  const [paper, setPaper] = useState("a4");
  const [edge, setEdge] = useState(true);
  const [format, setFormat] = useState("mp4");
  const [short, setShort] = useState(0);
  const [fps, setFps] = useState(0);
  const [all, setAll] = useState(false);
  const [job, setJob] = useState<Job | null>(null);
  const [made, setMade] = useState<Made | null>(null);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);
  const [used, setUsed] = useState<{ project_id: string; posts: number } | null>(null);
  const marks = doc.markers.filter((m) => m.label !== "Beat"), video = doc.kind === "video", picture = options.formats.find((f) => f.key === format)?.picture ?? true, playable = format === "mp4";
  const use = async () => {
    setBusy(true); setProblem("");
    try { setUsed(await api(`/editor/projects/${project.id}/use`, { method: "POST" })); } catch (e) { setProblem(e instanceof Error ? e.message : "That didn't work."); } finally { setBusy(false); }
  };
  const go = async () => {
    setBusy(true); setProblem("");
    try {
      await editing.save();
      const r = await api<Made & { job_id?: string }>(`/editor/projects/${project.id}/export`, { body: { quality, ending, ...(ending === "pdf" ? { paper, edge } : {}), ...(video ? { format, short: picture ? short : 0, fps: picture ? fps : 0 } : {}), ...(part && marks.length > 1 ? { start: marks[0].t, end: marks[marks.length - 1].t } : {}) } });
      setMade(r.job_id ? await finished(r.job_id, setJob) : r);
    } catch (e) { setProblem(e instanceof Error ? e.message : "The export didn't work."); } finally { setBusy(false); setJob(null); }
  };
  return (
    <Modal open wide={!!made} title={made ? "Finished" : project.cover ? "Use this thumbnail" : "Export"} onClose={onClose}
      footer={made ? <><a href={`${made.url}?download=true`} download={made.filename} className="inline-flex h-8 items-center gap-2 rounded-lg bg-brand px-3 text-[13px] font-medium text-white"><Download className="size-4" />Download</a>{playable && video && project.clip_id && !project.cover && (used ? <LinkButton size="sm" variant="secondary" href={`/videos/${used.project_id}`}>Back to the clip</LinkButton> : <Button size="sm" variant="secondary" loading={busy} onClick={() => void use()}>Use it for the clip</Button>)}</> : <Button size="sm" loading={busy} onClick={() => void go()}>{project.cover ? "Use it" : "Export"}</Button>}>
      {made ? (
        <div className="space-y-3 text-[13px]">
          {!video ? (ending === "psd" ? <p className="py-6 text-center text-[14px]">The Photoshop file is ready, every layer on its own. Words and shapes are pixels in it.</p> : ending === "pdf" ? <p className="py-6 text-center text-[14px] leading-relaxed">The page is ready: {made.print?.mm.join(" × ")} mm{made.print?.edge ? `, with ${made.print.edge} mm more on every side to cut off` : ""}, {made.print?.dpi} dots an inch.<br /><span className="text-[13px] text-muted">Very bright colours look calmer on paper; ask for one test print first.</span></p> : <img alt="The finished picture" src={made.url} className="mx-auto max-h-[52vh] rounded-lg" />)
            : playable ? <video src={made.url} controls playsInline className="mx-auto max-h-[52vh] rounded-lg bg-black" />
              : format === "gif" ? <img alt="The finished moving picture" src={made.url} className="mx-auto max-h-[52vh] rounded-lg" /> : !picture ? <audio src={made.url} controls className="mx-auto w-full" /> : <p className="py-6 text-center text-[14px]">The file is ready. Not every browser can play this kind; download it to use it.</p>}
          {playable && video && project.clip_id && !project.cover && !problem && <p className="text-center text-muted">{used ? `The clip is this version now${used.posts ? `, and ${used.posts === 1 ? "its post goes" : `its ${used.posts} posts go`} out with it` : ""}. “Undo” at the clip brings the old one back.` : "“Use it for the clip” posts this version in place of the old one."}</p>}
          {made && problem && <p role="alert" className="rounded-lg bg-danger-soft px-3 py-2 text-danger">{problem}</p>}
          {made.cover && <p className="text-center text-muted">The video uses it now{made.posts ? `, and so ${made.posts === 1 ? "does its post" : `do its ${made.posts} posts`}` : ""}. It is published together with the video.</p>}
        </div>
      ) : (
        <div className="space-y-4 text-[13px]">
          {project.cover && <p className="text-muted">The clip and its posts get this picture as their thumbnail.</p>}
          {video && <div><p className="mb-1.5 font-medium">Quality</p><div className="grid gap-2 sm:grid-cols-3">{([["draft", "Quick look", "half the size, fast"], ["good", "Good", "for posting"], ["best", "Best", "largest file"]] as const).map(([k, l, n]) => <button key={k} type="button" aria-pressed={quality === k} onClick={() => setQuality(k)} className={clsx("rounded-xl border px-3 py-2 text-left", quality === k ? "border-primary bg-primary-soft" : "border-border")}><span className="block font-medium">{l}</span><span className="text-[12px] text-muted">{n}</span></button>)}</div></div>}
          {video && !all && <button type="button" onClick={() => setAll(true)} className="text-[13px] text-primary hover:underline">More: only the sound, GIF, 4K, for another program…</button>}
          {video && all && <>
            <div><p className="mb-1.5 font-medium">Kind of file</p><div className="grid gap-1.5 sm:grid-cols-2">{options.formats.map((f) => <Opt key={f.key} on={format === f.key} onClick={() => setFormat(f.key)}>{f.label}</Opt>)}</div></div>
            {picture && <div><p className="mb-1.5 font-medium">Size</p><div className="flex flex-wrap gap-1.5">{options.sides.map((x) => <Opt key={x.key} on={short === x.key} onClick={() => setShort(x.key)}>{x.label}</Opt>)}</div></div>}
            {picture && <div><p className="mb-1.5 font-medium">Pictures a second</p><div className="flex flex-wrap gap-1.5">{[0, 24, 25, 30, 50, 60].map((n) => <Opt key={n} on={fps === n} onClick={() => setFps(n)}>{n || "As the project"}</Opt>)}</div></div>}
          </>}
          {video && marks.length > 1 && <Check label={`Only from the first to the last marker (${clock(marks[0].t)} to ${clock(marks[marks.length - 1].t)})`} value={part} onChange={setPart} />}
          {!video && !project.cover && <div className="grid grid-cols-2 gap-2">{([["jpg", "JPG", "small, for posting"], ["png", "PNG", "sharp, can be see-through"], ["webp", "WebP", "smallest"], ["psd", "Photoshop", "with its layers"], ["pdf", "For printing", "PDF in printing colours"]] as const).map(([k, l, n]) => <button key={k} type="button" aria-pressed={ending === k} onClick={() => setEnding(k)} className={clsx("rounded-xl border px-3 py-2 text-left", ending === k ? "border-primary bg-primary-soft" : "border-border")}><span className="block font-medium">{l}</span><span className="text-[12px] text-muted">{n}</span></button>)}</div>}
          {!video && ending === "pdf" && <div><p className="mb-1.5 font-medium">How large on paper</p><div className="flex flex-wrap gap-1.5">{PAPERS.map(([k, l]) => <Opt key={k} on={paper === k} onClick={() => setPaper(k)}>{l}</Opt>)}</div><div className="mt-2"><Check label="3 mm more on every side, which the print shop cuts off" value={edge} onChange={setEdge} /></div></div>}
          <p className="text-[12px] text-faint">{video && short ? `${Math.round((doc.w / Math.min(doc.w, doc.h)) * short / 2) * 2} × ${Math.round((doc.h / Math.min(doc.w, doc.h)) * short / 2) * 2}` : `${doc.w} × ${doc.h}`}{video && ` · ${fps || doc.fps} pictures a second · ${clock(part && marks.length > 1 ? marks[marks.length - 1].t - marks[0].t : lengthOf(doc))}`}. No watermark, no limit, nothing to pay.</p>
          {look && !project.cover && !job && !busy && <button type="button" onClick={look} className="text-[13px] text-primary hover:underline">Look it over first: words cut off, hard to read, holes…</button>}
          {job && <div><ProgressBar value={job.progress} /><p className="mt-1.5 text-muted">{job.status === "queued" ? "Waiting for its turn" : job.label} {Math.round(job.progress * 100)}%</p></div>}
          {problem && <p role="alert" className="rounded-lg bg-danger-soft px-3 py-2 text-danger">{problem}</p>}
        </div>
      )}
    </Modal>
  );
}
