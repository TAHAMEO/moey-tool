"use client";

import { Music, Trash2, Upload } from "lucide-react";
import { useState } from "react";
import { Badge } from "@/components/status";
import { useToast } from "@/components/toast";
import { Button, ErrorState, Field, Input, Modal, ProgressBar, Select } from "@/components/ui";
import { api, timeAgo, uploadInPieces } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useResource } from "@/lib/hooks";
import type { LibraryItem } from "@/lib/types";
import { Row, SettingsSection } from "./shared";

const KINDS = [
  { value: "music", label: "Music", accept: ".mp3,.m4a,.wav,.aac,.flac,.ogg" },
  { value: "sfx", label: "Sound effect", accept: ".mp3,.m4a,.wav,.ogg" },
  { value: "lut", label: "Colour LUT (.cube)", accept: ".cube" },
  { value: "broll", label: "B-roll video", accept: ".mp4,.mov,.webm,.mkv" },
  { value: "meme", label: "Meme (picture, GIF, short video)", accept: ".png,.jpg,.jpeg,.webp,.gif,.mp4,.mov,.webm" },
  { value: "background", label: "Background (picture or video)", accept: ".png,.jpg,.jpeg,.webp,.mp4,.mov,.webm" },
  { value: "advert", label: "Advert (picture or video)", accept: ".png,.jpg,.jpeg,.webp,.mp4,.mov,.webm" },
  { value: "logo", label: "Logo / watermark (PNG)", accept: ".png" },
  { value: "font", label: "Caption font (TTF, OTF, WOFF or ZIP)", accept: ".ttf,.otf,.woff,.zip" },
  { value: "master", label: "Original master of one of my videos", accept: ".mp4,.mov,.mkv,.webm,.m4v" },
];

const KIND_NOTES: Record<string, string> = {
  advert: "Put it into a clip under Adjust → Adverts. A picture with a see-through background looks best as a strip.",
  master: "Name the file after the video's YouTube title. CLIPFORGE matches it by name, checks the length matches, then cuts clips from this full-quality original.",
  meme: "It pops in when one of its tags is said. Write the words in Tags, for example: money, paisa, no way.",
  font: "The TTF or OTF file of the weight you want, Bold or Black reads best; or the ZIP Google Fonts gives you. It appears first in the font list. English, Hindi and Urdu fonts work.",
  background: "A picture or a video that loops. Wide ones (16:9, 1920 × 1080 or larger) look best.",
};

/** The upload dialog, also opened from the Memes and Background settings with the type already chosen. */
export function AddToLibrary({ open, onClose, onAdded, only }: { open: boolean; onClose: () => void; onAdded: () => void; only?: string }) {
  const toast = useToast();
  const [file, setFile] = useState<File | null>(null);
  const [form, setForm] = useState({ kind: only ?? "music", title: "", license_note: "", tags: "", rights: false });
  const [progress, setProgress] = useState<number | null>(null);
  const kind = KINDS.find((k) => k.value === form.kind)!;

  async function upload() {
    if (!file) return;
    setProgress(0);
    try {
      // In pieces of a few MB: one big request is cut off at 10 MB by the Windows app's web server.
      const uploadId = await uploadInPieces(file, "library", setProgress);
      await api("/library/from-upload", {
        body: { upload_id: uploadId, kind: form.kind, title: form.title, license_note: form.license_note, tags: form.tags,
                rights_confirmed: form.rights },
      });
      toast("success", "Added to your library.");
      setFile(null);
      setForm({ kind: only ?? "music", title: "", license_note: "", tags: "", rights: false });
      onClose();
      onAdded();
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Upload failed");
    } finally {
      setProgress(null);
    }
  }

  return (
    <Modal open={open} onClose={onClose} title={only ? `Add a ${only}` : "Add to media library"}
      footer={<><Button variant="ghost" onClick={onClose}>Cancel</Button><Button disabled={!file || !form.rights} loading={progress !== null} onClick={upload}>Upload</Button></>}>
      <div className="space-y-4">
        {!only && <Field label="Type"><Select value={form.kind} onChange={(v) => { setForm({ ...form, kind: v }); setFile(null); }} options={KINDS} /></Field>}
        <Field label="File">
          {(id) => (
            <>
              <input id={id} type="file" accept={kind.accept} onChange={(e) => setFile(e.target.files?.[0] ?? null)}
                className="block w-full text-[13px] file:mr-3 file:rounded-lg file:border-0 file:bg-surface-2 file:px-3 file:py-2 file:text-[13px] file:font-medium" />
              {KIND_NOTES[form.kind] && <p className="mt-1 text-[12px] text-muted">{KIND_NOTES[form.kind]}</p>}
            </>
          )}
        </Field>
        <Field label="Title" hint="optional"><Input value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} /></Field>
        <Field label="Licence note" hint="where it's from / licence"><Input value={form.license_note} placeholder="e.g. Purchased from … licence #…" onChange={(e) => setForm({ ...form, license_note: e.target.value })} /></Field>
        <Field label="Tags" hint="comma separated"><Input value={form.tags} placeholder={form.kind === "meme" ? "money, paisa, no way" : form.kind === "font" ? "brand" : "calm, upbeat"} onChange={(e) => setForm({ ...form, tags: e.target.value })} /></Field>
        <label className="flex items-start gap-2.5 text-[13px]">
          <input type="checkbox" className="mt-0.5 size-4 accent-[var(--primary)]" checked={form.rights} onChange={(e) => setForm({ ...form, rights: e.target.checked })} />
          <span>I own this file or hold a licence that allows using it in videos I publish.</span>
        </label>
        {progress !== null && <ProgressBar value={progress} />}
      </div>
    </Modal>
  );
}

export function LibrarySection() {
  const toast = useToast();
  const { can } = useAuth();
  const { data, error, reload } = useResource<LibraryItem[]>("/library");
  const [open, setOpen] = useState(false);
  const [removing, setRemoving] = useState<string | null>(null);

  async function remove(item: LibraryItem) {
    setRemoving(item.id);
    try {
      await api(`/library/${item.id}`, { method: "DELETE" });
      toast("success", `${item.title} removed.`);
      reload();
    } catch (err) {
      toast("error", err instanceof Error ? err.message : `Could not remove ${item.title}`);
    } finally {
      setRemoving(null);
    }
  }

  return (
    <SettingsSection id="library" title="Media library"
      description="Music, sound effects, B-roll, memes, backgrounds, fonts and logos you own or licensed. CLIPFORGE never adds stock or third-party media on its own.">
      <Row className="flex justify-end">
        {can("editor") && <Button size="sm" variant="secondary" icon={<Upload className="size-3.5" />} onClick={() => setOpen(true)}>Add file</Button>}
      </Row>
      {!data && error && <Row><ErrorState compact title="Couldn't load your media library" message={error} onRetry={reload} /></Row>}
      {data?.length === 0 && <Row className="text-[13px] text-muted">Your library is empty.</Row>}
      {(data ?? []).map((item) => (
        <Row key={item.id} className="flex items-center gap-3">
          <div className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-surface-2 text-muted"><Music className="size-4" /></div>
          <div className="min-w-0 flex-1">
            <p className="truncate text-[13px] font-medium">{item.title}</p>
            <p className="truncate text-[12px] text-muted">{KINDS.find((k) => k.value === item.kind)?.label} · {item.license_note || "rights confirmed"} · {timeAgo(item.created_at)}</p>
          </div>
          {item.rights_confirmed && <Badge tone="success">Rights confirmed</Badge>}
          {can("editor") && (
            <button aria-label={`Remove ${item.title}`} onClick={() => remove(item)} disabled={removing === item.id}
              className="rounded-lg p-1.5 text-muted hover:bg-danger-soft hover:text-danger disabled:opacity-50"><Trash2 className="size-4" /></button>
          )}
        </Row>
      ))}

      <AddToLibrary open={open} onClose={() => setOpen(false)} onAdded={reload} />
    </SettingsSection>
  );
}
