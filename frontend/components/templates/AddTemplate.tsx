"use client";

import clsx from "clsx";
import { FileJson, Film, PencilLine } from "lucide-react";
import { useRef, useState } from "react";
import { Button, ErrorState, Field, Input, Modal, ProgressBar, Textarea } from "@/components/ui";
import { api, uploadInPieces } from "@/lib/api";
import type { EditStyle, Template } from "@/lib/types";

type Way = "words" | "video" | "file";
const WAYS: { key: Way; label: string; text: string; icon: typeof Film }[] = [
  { key: "words", label: "Describe it", text: "Write how it should look", icon: PencilLine },
  { key: "video", label: "From a video", text: "A Short whose style you like", icon: Film },
  { key: "file", label: "From a file", text: "A .cftemplate or style file", icon: FileJson },
];
const IDEAS = ["Big yellow words, red key words, comic font, fast zooms, memes", "White page like a post, black text, clean font, calm", "Neeche gameplay, gulabi aur hare words, uchhalte huye"];

/** 0.8.5: your own template in three ways. Each gives a draft with what was understood; the editor opens with it, nothing is saved before that. */
export function AddTemplate({ onClose, onDraft }: { onClose: () => void; onDraft: (t: Template, found: string[]) => void }) {
  const [way, setWay] = useState<Way>("words");
  const [text, setText] = useState("");
  const [name, setName] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [over, setOver] = useState(false);
  const [progress, setProgress] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const pick = useRef<HTMLInputElement>(null);
  const busy = progress !== null;
  const accept = way === "video" ? "video/mp4,video/quicktime,video/webm,.mp4,.mov,.webm,.mkv,.m4v" : ".cftemplate,.json,.txt,application/json";

  async function make() {
    setError(null);
    setProgress(0);
    try {
      let made: { draft: Template; found: string[] };
      if (way === "words") made = await api("/settings/templates/describe", { body: { text, name } });
      else {
        const upload_id = await uploadInPieces(file!, "library", (v) => setProgress(v * 0.8));
        setProgress(0.85);
        made = await api("/settings/templates/from-upload", { body: { upload_id, name } });
      }
      onDraft(made.draft, made.found);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not make the template");
    } finally {
      setProgress(null);
    }
  }

  return (
    <Modal open onClose={onClose} title="Add your own template" wide
      footer={<><Button variant="ghost" onClick={onClose}>Cancel</Button>
        <Button loading={busy} disabled={way === "words" ? text.trim().length < 3 : !file} onClick={() => void make()}>Make it</Button></>}>
      <div className="space-y-5">
        <div className="grid grid-cols-3 gap-2" role="radiogroup" aria-label="How to add it">
          {WAYS.map((w) => (
            <button key={w.key} type="button" role="radio" aria-checked={way === w.key} disabled={busy} onClick={() => { setWay(w.key); setFile(null); setError(null); }}
              className={clsx("rounded-xl border p-3 text-left transition-colors", way === w.key ? "border-primary bg-primary-soft" : "border-border hover:bg-surface-2")}>
              <w.icon className={clsx("size-4", way === w.key ? "text-primary" : "text-muted")} />
              <span className="mt-2 block text-[13px] font-semibold">{w.label}</span>
              <span className="mt-0.5 hidden text-[12px] leading-snug text-muted sm:block">{w.text}</span>
            </button>
          ))}
        </div>
        {way === "words" ? (
          <div>
            <Field label="How should it look?" hint="English, Hindi or Urdu">
              <Textarea rows={3} maxLength={600} value={text} autoFocus placeholder={IDEAS[0]} onChange={(e) => setText(e.target.value)} />
            </Field>
            <div className="mt-2 flex flex-wrap gap-1.5">
              {IDEAS.map((i) => <button key={i} type="button" onClick={() => setText(i)} className="rounded-full bg-surface-2 px-3 py-1.5 text-left text-[12px] text-muted hover:text-text">{i}</button>)}
            </div>
          </div>
        ) : (
          <div>
            <input ref={pick} type="file" accept={accept} className="hidden" aria-label="File" onChange={(e) => { setFile(e.target.files?.[0] ?? null); setError(null); e.target.value = ""; }} />
            <button type="button" disabled={busy} onClick={() => pick.current?.click()}
              onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
              onDrop={(e) => { e.preventDefault(); setOver(false); const f = e.dataTransfer.files?.[0]; if (f) { setFile(f); setError(null); } }}
              className={clsx("flex w-full flex-col items-center gap-1 rounded-2xl border border-dashed px-4 py-8 text-center transition-colors", over ? "border-primary bg-primary-soft" : "border-border-strong hover:bg-surface-2")}>
              <span className="text-[14px] font-semibold">{file ? file.name : way === "video" ? "Choose a finished Short" : "Choose a template file"}</span>
              <span className="max-w-[46ch] text-[12px] text-muted">
                {way === "video" ? "Its layout, caption colours, cutting speed and colours are measured. The video itself is not kept or used."
                  : "Files saved here with “Save as a file”, or a style file. Templates of other apps don't open here: use a video made with them instead."}
              </span>
            </button>
          </div>
        )}
        <Field label="Name" hint="optional"><Input value={name} maxLength={60} onChange={(e) => setName(e.target.value)} /></Field>
        {busy && way !== "words" && <ProgressBar value={progress} />}
        {error && <ErrorState compact title="Not added" message={error} />}
      </div>
    </Modal>
  );
}

/** A caption and movement style from a description, for Video editing. */
export function DescribeStyle({ onClose, onMade }: { onClose: () => void; onMade: (s: EditStyle, found: string[]) => Promise<boolean> }) {
  const [text, setText] = useState("");
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function make() {
    setBusy(true);
    setError(null);
    try {
      const made = await api<{ draft: EditStyle; found: string[] }>("/settings/templates/describe", { body: { text, name, make: "style" } });
      if (await onMade(made.draft, made.found)) onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not make the style");
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal open onClose={onClose} title="Describe a caption style"
      footer={<><Button variant="ghost" onClick={onClose}>Cancel</Button><Button loading={busy} disabled={text.trim().length < 3} onClick={() => void make()}>Make it</Button></>}>
      <div className="space-y-4">
        <Field label="How should the words look?" hint="English, Hindi or Urdu">
          <Textarea rows={3} maxLength={600} value={text} autoFocus placeholder="Big yellow words one at a time, red key words, comic font" onChange={(e) => setText(e.target.value)} />
        </Field>
        <Field label="Name" hint="optional"><Input value={name} maxLength={60} onChange={(e) => setName(e.target.value)} /></Field>
        <p className="text-[12px] text-muted">You can name colours, a font (comic, handwriting, serif, typewriter), a movement (one word, bounce, karaoke, box, bubble), an effect (glow, gold, neon) and the pace.</p>
        {error && <ErrorState compact title="Not added" message={error} />}
      </div>
    </Modal>
  );
}
