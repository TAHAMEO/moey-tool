"use client";

import { Play, Plus, Trash2 } from "lucide-react";
import { useRef, useState } from "react";
import { useToast } from "@/components/toast";
import { Button, ErrorState, Field, Input, Modal, ProgressBar, Select } from "@/components/ui";
import { api, uploadInPieces } from "@/lib/api";
import { useResource } from "@/lib/hooks";
import type { LibraryItem } from "@/lib/types";

type Sound = { name: string; used_for: string };

/** A tag that keeps a sound to its words, also when its name is an effect's ("Paisa ding"); media/sfx.py. */
const WHEN_SAID = "when said";

/** 0.8.5: your own sounds, added where the sounds are: each replaces a built-in one, or plays when you say a word. */
export function OwnSounds({ sounds, editable }: { sounds: Sound[]; editable: boolean }) {
  const toast = useToast();
  const { data, reload } = useResource<LibraryItem[]>("/library");
  const [adding, setAdding] = useState(false);
  const audio = useRef<HTMLAudioElement | null>(null);
  const mine = (data ?? []).filter((i) => i.kind === "sfx");
  const when = (i: LibraryItem) => {
    const words = (i.tags ?? []).filter((t) => t !== WHEN_SAID);
    if (words.length < (i.tags ?? []).length) return `When you say: ${words.join(", ")}`;
    const said = `${i.title} ${(i.tags ?? []).join(" ")}`.toLowerCase();
    const s = sounds.find((x) => said.includes(x.name));
    return s ? `Replaces ${s.name}: ${s.used_for}` : i.tags?.length ? `When you say: ${i.tags.join(", ")}` : "Never plays: it has no word and no place yet";
  };
  function play(url: string) {
    audio.current?.pause();
    audio.current = new Audio(url);
    audio.current.play().catch(() => toast("error", "That sound can't be played here."));
  }
  async function remove(i: LibraryItem) {
    if (!window.confirm(`Delete “${i.title}”?`)) return;
    try {
      await api(`/library/${i.id}`, { method: "DELETE" });
      reload();
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not delete it");
    }
  }
  return (
    <div>
      <div className="flex items-center justify-between gap-3">
        <div>
          <p className="text-[13px] font-medium">Your own sounds</p>
          <p className="text-[12px] text-muted">Replace a built-in sound, or play yours when you say a word.</p>
        </div>
        <Button size="sm" variant="secondary" disabled={!editable} icon={<Plus className="size-3.5" />} onClick={() => setAdding(true)}>Add a sound</Button>
      </div>
      {mine.length > 0 && (
        <ul className="mt-3 divide-y divide-border border-y border-border">
          {mine.map((i) => (
            <li key={i.id} className="flex items-center gap-3 py-2">
              <button type="button" aria-label={`Play ${i.title}`} disabled={!i.url} onClick={() => play(i.url!)} className="grid size-9 shrink-0 place-items-center rounded-full bg-surface-2 hover:text-primary"><Play className="size-4" /></button>
              <span className="min-w-0 flex-1"><span className="block truncate text-[13px] font-semibold">{i.title}</span><span className="block truncate text-[12px] text-muted">{when(i)}</span></span>
              {editable && <button type="button" aria-label={`Delete ${i.title}`} onClick={() => void remove(i)} className="rounded-lg p-2 text-muted hover:text-danger"><Trash2 className="size-4" /></button>}
            </li>
          ))}
        </ul>
      )}
      {adding && <AddSound sounds={sounds} onClose={() => setAdding(false)} onAdded={() => { setAdding(false); reload(); toast("success", "Sound added. New Shorts use it."); }} />}
    </div>
  );
}

function AddSound({ sounds, onClose, onAdded }: { sounds: Sound[]; onClose: () => void; onAdded: () => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [place, setPlace] = useState("said");
  const [words, setWords] = useState("");
  const [rights, setRights] = useState(false);
  const [progress, setProgress] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  async function add() {
    if (!file) return;
    setError(null);
    setProgress(0);
    try {
      const upload_id = await uploadInPieces(file, "library", setProgress);
      const name = title.trim() || file.name.replace(/\.[^.]+$/, "");
      await api("/library/from-upload", { body: { upload_id, kind: "sfx", title: name, tags: place === "said" ? `${words}, ${WHEN_SAID}` : place, rights_confirmed: rights } });
      onAdded();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not add it");
    } finally {
      setProgress(null);
    }
  }
  return (
    <Modal open onClose={onClose} title="Add a sound"
      footer={<><Button variant="ghost" onClick={onClose}>Cancel</Button><Button loading={progress !== null} disabled={!file || !rights || (place === "said" && !words.trim())} onClick={() => void add()}>Add</Button></>}>
      <div className="space-y-4">
        <Field label="Sound file" hint="MP3, WAV, M4A or OGG; the first 3 seconds are used">
          {(id) => <input id={id} type="file" accept=".mp3,.m4a,.wav,.ogg" onChange={(e) => setFile(e.target.files?.[0] ?? null)}
            className="block w-full text-[13px] file:mr-3 file:rounded-lg file:border-0 file:bg-surface-2 file:px-3 file:py-2 file:text-[13px] file:font-medium" />}
        </Field>
        <Field label="When should it play?">
          <Select value={place} onChange={setPlace} options={[{ value: "said", label: "When I say a certain word" }, ...sounds.map((s) => ({ value: s.name, label: `Instead of ${s.name}: ${s.used_for}` }))]} />
        </Field>
        {place === "said" && <Field label="The word or words" hint="with commas"><Input value={words} placeholder="paisa, money, no way" onChange={(e) => setWords(e.target.value)} /></Field>}
        <Field label="Name" hint="optional"><Input value={title} maxLength={100} onChange={(e) => setTitle(e.target.value)} /></Field>
        <label className="flex items-start gap-2.5 text-[13px]">
          <input type="checkbox" className="mt-0.5 size-4 accent-[var(--primary)]" checked={rights} onChange={(e) => setRights(e.target.checked)} />
          <span>I made this sound or may use it in videos I publish.</span>
        </label>
        {progress !== null && <ProgressBar value={progress} />}
        {error && <ErrorState compact title="Not added" message={error} />}
      </div>
    </Modal>
  );
}
