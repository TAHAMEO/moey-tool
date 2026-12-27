"use client";

import { ArrowDown, ArrowUp, Captions, Clapperboard, Copy, Download, FileText, Layers, ListOrdered, Sparkles, Trash2, Tv } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { useToast } from "@/components/toast";
import { Button, Card, Field, Input, Modal, Select, Toggle } from "@/components/ui";
import { api } from "@/lib/api";
import { useResource } from "@/lib/hooks";
import type { AllSettings, ClipAdjust, LongKit, ProjectDetail } from "@/lib/types";

type Kind = "parts" | "summary" | "trailer" | "whole";
const ACTIVE: string[] = ["queued", "running", "waiting", "paused"];
const CHOICES: { kind: Kind; icon: typeof Layers; title: string; about: string }[] = [
  { kind: "parts", icon: ListOrdered, title: "All of it in parts", about: "“Part 1 of 5”, one after the other" },
  { kind: "summary", icon: FileText, title: "Summary", about: "the most important sentences in one clip" },
  { kind: "trailer", icon: Tv, title: "Trailer", about: "strong moments that make people want more" },
  { kind: "whole", icon: Clapperboard, title: "The whole video, edited", about: "pauses and failed tries out, captions in" },
];
const clock = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

/** 0.9.0: more than single clips out of a video, and the titles, chapters and thumbnails for all of it. */
export function MakeMore({ project, onChanged }: { project: ProjectDetail; onChanged: () => void }) {
  const toast = useToast();
  const [kind, setKind] = useState<Kind | null>(null);
  const [mixing, setMixing] = useState(false);
  const [asking, setAsking] = useState(false);
  const duration = project.source_video?.duration_s ?? 0;
  const making = project.jobs.filter((j) => ["media.result", "media.long_kit"].includes(j.type) && ACTIVE.includes(j.status));
  const kitBusy = making.some((j) => j.type === "media.long_kit");
  const mixable = project.clips.filter((c) => c.renders.some((r) => r.status === "done"));

  async function kit() {
    setAsking(true);
    try {
      await api(`/projects/${project.id}/long-kit`, { method: "POST" });
      toast("success", "Writing titles and chapters and making thumbnails.");
      onChanged();
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not start");
    } finally {
      setAsking(false);
    }
  }

  return (
    <Card className="mb-6 p-4">
      <div className="flex flex-wrap items-center justify-between gap-3"><h2 className="text-[15px] font-semibold">More from this video</h2><ForClient project={project} onChanged={onChanged} /></div>
      <div className="mt-3 grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
        {CHOICES.map((c) => <Tile key={c.kind} icon={c.icon} title={c.title} about={c.about} onClick={() => setKind(c.kind)} />)}
        <Tile icon={Layers} title="Join clips into one" about="choose clips and their order" disabled={mixable.length < 2} onClick={() => setMixing(true)} />
        <Tile icon={Captions} title={project.long_kit ? "Titles and chapters again" : "Titles, chapters, thumbnails"} about="for the whole video on YouTube" disabled={kitBusy || asking} onClick={() => void kit()} />
      </div>
      {making.map((j) => <p key={j.id} className="mt-3 flex items-center gap-2 text-[13px] text-muted"><Sparkles className="size-3.5 animate-pulse text-primary" /> {j.label || "Working…"}{j.progress > 0 ? ` ${Math.round(j.progress * 100)}%` : ""}</p>)}
      {project.long_kit && <KitView kit={project.long_kit} />}
      {kind && <AskResult kind={kind} projectId={project.id} duration={duration} onClose={() => setKind(null)} onDone={() => { setKind(null); onChanged(); }} />}
      {mixing && <Mix project={project} onClose={() => setMixing(false)} />}
    </Card>
  );
}

/** Which client this video is for: that client's look and accounts for all its clips. */
function ForClient({ project, onChanged }: { project: ProjectDetail; onChanged: () => void }) {
  const toast = useToast();
  const { data: settings } = useResource<AllSettings>("/settings");
  const [next, setNext] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const kits = settings?.brand.kits ?? [];
  const now = String(project.request?.brand ?? "");
  if (!kits.length) return null;
  async function save(remake: boolean) {
    setBusy(true);
    try {
      const r = await api<{ remaking: number }>(`/projects/${project.id}`, { method: "PATCH", body: { brand: next || null, remake } });
      toast("success", r.remaking ? `Making ${r.remaking} clips again in this look.` : "Saved. New clips get this look.");
      setNext(null);
      onChanged();
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not save");
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <Select aria-label="For which client" className="sm:max-w-72" value={now} onChange={(v) => v !== now && setNext(v)} options={[{ value: "", label: "For me: my own look" }, ...kits.map((k) => ({ value: k.id, label: `For ${k.name}` }))]} />
      <Modal open={next !== null} onClose={() => setNext(null)} title={next ? `Use the look of ${kits.find((k) => k.id === next)?.name}?` : "Use your own look?"}
        footer={<><Button variant="ghost" disabled={busy} onClick={() => void save(false)}>Only new clips</Button><Button loading={busy} onClick={() => void save(true)}>Make the clips again</Button></>}>
        <p className="text-sm text-muted">Colours, logo, captions, music and accounts of this look are used. Clips that are already posted stay as they are.</p>
      </Modal>
    </>
  );
}

function Tile({ icon: Icon, title, about, onClick, disabled }: { icon: typeof Layers; title: string; about: string; onClick: () => void; disabled?: boolean }) {
  return (
    <button type="button" disabled={disabled} onClick={onClick} className="press flex items-start gap-3 rounded-xl border border-border p-3 text-left transition-colors hover:border-primary/50 hover:bg-surface-2 disabled:cursor-not-allowed disabled:opacity-50">
      <span className="grid size-9 shrink-0 place-items-center rounded-lg bg-primary-soft text-primary"><Icon className="size-4" /></span>
      <span className="min-w-0"><span className="block text-[13px] font-semibold">{title}</span><span className="block text-[12px] text-muted">{about}</span></span>
    </button>
  );
}

function AskResult({ kind, projectId, duration, onClose, onDone }: { kind: Kind; projectId: string; duration: number; onClose: () => void; onDone: () => void }) {
  const toast = useToast();
  const about = CHOICES.find((c) => c.kind === kind)!;
  const [by, setBy] = useState<"count" | "seconds">("seconds");
  const [count, setCount] = useState(5);
  const [seconds, setSeconds] = useState(kind === "parts" ? 60 : kind === "trailer" ? 30 : 60);
  const [label, setLabel] = useState(true);
  const [shape, setShape] = useState<string>(kind === "whole" ? "16:9" : "");
  const [plan, setPlan] = useState(false);
  const [when, setWhen] = useState(() => { const d = new Date(Date.now() + 864e5); d.setHours(18, 0, 0, 0); return new Date(d.getTime() - d.getTimezoneOffset() * 6e4).toISOString().slice(0, 16); });
  const [busy, setBusy] = useState(false);
  const parts = kind === "parts" ? (by === "count" ? count : Math.max(2, Math.min(40, Math.round(duration / Math.max(8, seconds))))) : 0;

  async function start() {
    setBusy(true);
    try {
      const adjust: ClipAdjust = shape ? { aspect: shape as ClipAdjust["aspect"] } : {};
      await api(`/projects/${projectId}/results`, { body: {
        kind, ...(kind === "parts" ? { ...(by === "count" ? { count } : { seconds }), label, ...(plan ? { post_from: new Date(when).toISOString() } : {}) } : kind === "whole" ? {} : { seconds }),
        ...(shape ? { adjust } : {}) } });
      toast("success", "Started. It appears below when it is ready.");
      onDone();
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not start");
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal open onClose={onClose} title={about.title} footer={<><Button variant="ghost" onClick={onClose}>Cancel</Button><Button loading={busy} onClick={start}>Make it</Button></>}>
      <div className="space-y-4 text-sm">
        {kind === "parts" && (
          <>
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Cut by"><Select value={by} onChange={(v) => setBy(v as typeof by)} options={[{ value: "seconds", label: "Length of a part" }, { value: "count", label: "Number of parts" }]} /></Field>
              {by === "count" ? <Field label="Parts"><Input type="number" min={2} max={40} value={count} onChange={(e) => setCount(Number(e.target.value))} /></Field>
                : <Field label="About how long (s)"><Input type="number" min={8} max={178} value={seconds} onChange={(e) => setSeconds(Number(e.target.value))} /></Field>}
            </div>
            {duration > 0 && <p className="text-[13px] text-muted">{clock(duration)} of video make about {parts} parts. Each ends where a sentence ends.</p>}
            <Toggle checked={label} onChange={setLabel} label="Write “Part 2 of 5” on each" />
            <Toggle checked={plan} onChange={setPlan} label="Plan them, one a day" />
            {plan && <Field label="The first one on"><Input type="datetime-local" value={when} onChange={(e) => setWhen(e.target.value)} /></Field>}
          </>
        )}
        {(kind === "summary" || kind === "trailer") && <Field label="Length (s)"><Input type="number" min={8} max={178} value={seconds} onChange={(e) => setSeconds(Number(e.target.value))} /></Field>}
        {kind === "whole" && <p className="text-muted">The whole recording with your editing settings: pauses, “um” and failed tries are cut out, the sound is made even, captions are put in. It can be up to 20 minutes long.</p>}
        <Field label="Shape"><Select value={shape} onChange={setShape} options={[{ value: "", label: "As my settings" }, { value: "9:16", label: "Upright 9:16" }, { value: "1:1", label: "Square 1:1" }, { value: "16:9", label: "Wide 16:9" }]} /></Field>
      </div>
    </Modal>
  );
}

function Mix({ project, onClose }: { project: ProjectDetail; onClose: () => void }) {
  const toast = useToast();
  const router = useRouter();
  const all = project.clips.filter((c) => c.renders.some((r) => r.status === "done"));
  const [order, setOrder] = useState<string[]>([]);
  const [title, setTitle] = useState("");
  const [busy, setBusy] = useState(false);
  const move = (i: number, by: number) => { const list = [...order]; const [x] = list.splice(i, 1); list.splice(i + by, 0, x); setOrder(list); };
  async function start() {
    setBusy(true);
    try {
      const r = await api<{ project_id: string }>("/mix", { body: { items: order.map((clip_id) => ({ clip_id })), title } });
      toast("success", "Putting them together. It is a video of its own in My Videos.");
      router.push(`/videos/${r.project_id}`);
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not put them together");
      setBusy(false);
    }
  }
  return (
    <Modal open wide onClose={onClose} title="Join clips into one" footer={<><Button variant="ghost" onClick={onClose}>Cancel</Button><Button loading={busy} disabled={order.length < 2} onClick={start}>Join {order.length || ""} clips</Button></>}>
      <div className="space-y-4 text-sm">
        <Field label="Title"><Input value={title} maxLength={200} placeholder="The tool writes one" onChange={(e) => setTitle(e.target.value)} /></Field>
        {order.length > 0 && (
          <ol className="space-y-1.5">
            {order.map((id, i) => {
              const c = all.find((x) => x.id === id)!;
              return (
                <li key={id} className="flex items-center gap-2 rounded-lg bg-primary-soft px-3 py-1.5 text-[13px]">
                  <span className="font-semibold text-primary">{i + 1}</span><span className="min-w-0 flex-1 truncate">{c.title || c.hook}</span>
                  <button type="button" aria-label="Earlier" disabled={i === 0} onClick={() => move(i, -1)} className="disabled:opacity-30"><ArrowUp className="size-4" /></button>
                  <button type="button" aria-label="Later" disabled={i === order.length - 1} onClick={() => move(i, 1)} className="disabled:opacity-30"><ArrowDown className="size-4" /></button>
                  <button type="button" aria-label="Take it out" onClick={() => setOrder(order.filter((x) => x !== id))}><Trash2 className="size-4" /></button>
                </li>
              );
            })}
          </ol>
        )}
        <div className="grid max-h-80 grid-cols-3 gap-2 overflow-y-auto sm:grid-cols-5">
          {all.filter((c) => !order.includes(c.id)).map((c) => (
            <button key={c.id} type="button" onClick={() => setOrder([...order, c.id])} title={c.title || c.hook} className="overflow-hidden rounded-lg border border-border text-left hover:border-primary">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img alt="" src={c.renders.find((r) => r.thumbnail_url)?.thumbnail_url ?? undefined} className="aspect-[9/16] w-full bg-surface-2 object-cover" />
              <span className="block truncate px-1.5 py-1 text-[11px]">{c.title || c.hook}</span>
            </button>
          ))}
        </div>
      </div>
    </Modal>
  );
}

function KitView({ kit }: { kit: LongKit }) {
  const toast = useToast();
  const [copied, setCopied] = useState("");
  useEffect(() => { if (!copied) return; const t = setTimeout(() => setCopied(""), 1500); return () => clearTimeout(t); }, [copied]);
  async function copy(what: string, text: string) {
    try { await navigator.clipboard.writeText(text); setCopied(what); } catch { toast("error", "Copying isn't allowed here; mark the text and press Ctrl+C."); }
  }
  const button = (what: string, text: string) => <Button size="sm" variant="ghost" icon={<Copy className="size-3.5" />} onClick={() => void copy(what, text)}>{copied === what ? "Copied" : "Copy"}</Button>;
  return (
    <div className="mt-4 space-y-4 border-t border-border pt-4 text-[13px]">
      <div>
        <p className="font-semibold">Titles</p>
        <ul className="mt-1 divide-y divide-border">{kit.titles.map((t) => <li key={t} className="flex items-center gap-2 py-1"><span className="min-w-0 flex-1" dir="auto">{t}</span>{button(t, t)}</li>)}</ul>
      </div>
      <div>
        <div className="flex items-center gap-2"><p className="font-semibold">Description{kit.chapters.length ? " with chapters" : ""}</p><span className="ml-auto">{button("description", kit.description)}</span></div>
        <p dir="auto" className="mt-1 max-h-56 overflow-y-auto whitespace-pre-wrap rounded-lg bg-surface-2 p-3 text-muted">{kit.description}</p>
      </div>
      {kit.tags.length > 0 && <div className="flex items-start gap-2"><p className="min-w-0 flex-1 text-muted"><span className="font-semibold text-text">Tags: </span>{kit.tags.join(", ")}</p>{button("tags", kit.tags.join(", "))}</div>}
      {kit.thumbnails.length > 0 && (
        <div>
          <p className="font-semibold">Thumbnails</p>
          <div className="mt-2 grid grid-cols-2 gap-2 sm:grid-cols-3">
            {kit.thumbnails.map((t) => (
              <a key={t.url} href={`${t.url}?download=true`} title="Download" className="group relative overflow-hidden rounded-lg border border-border">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img alt={t.text} src={t.url} className="aspect-video w-full object-cover" />
                <span className="absolute bottom-1.5 right-1.5 grid size-7 place-items-center rounded-md bg-black/60 text-white opacity-0 transition-opacity group-hover:opacity-100 group-focus-visible:opacity-100"><Download className="size-3.5" /></span>
              </a>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
