"use client";

import clsx from "clsx";
import { ImagePlus, Sparkles, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { PictureGrid } from "@/components/pictures/PictureGrid";
import { useToast } from "@/components/toast";
import { Button, Card, EmptyState, ErrorState, Field, Input, PageHeader, ProgressBar, SectionHeader, Select, Skeleton, Textarea } from "@/components/ui";
import { api, uploadMedia } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useResource } from "@/lib/hooks";
import type { Picture, PictureChoices } from "@/lib/types";

const COLOURS = ["#E11D2E", "#FF7A1A", "#FFD400", "#16A34A", "#1D6FFF", "#8B5CF6", "#FF3B7F", "#FFFFFF", "#14151A"];
const SIZES = [{ value: 0.8, label: "Smaller" }, { value: 1, label: "Normal" }, { value: 1.2, label: "Larger" }];

/** 0.8.6: a photo (your own, or one from Pexels) and a line of text become finished pictures in several looks. */
export default function PicturesPage() {
  const toast = useToast();
  const { can } = useAuth();
  const editable = can("editor");
  const { data, error, reload } = useResource<PictureChoices>("/pictures");
  const file = useRef<HTMLInputElement>(null);
  const [photo, setPhoto] = useState<{ id: string; name: string } | null>(null);
  const [progress, setProgress] = useState<number | null>(null);
  const [over, setOver] = useState(false);
  const [form, setForm] = useState({ text: "", small: "", shape: "keep", font: "", colour: "", size: 1 });
  const [styles, setStyles] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [made, setMade] = useState<Picture[]>([]);
  const set = (patch: Partial<typeof form>) => setForm((f) => ({ ...f, ...patch }));

  useEffect(() => { // from the chat: "Change it on the Pictures page"
    const id = new URLSearchParams(window.location.search).get("photo");
    if (!id || !data) return;
    const last = data.latest.find((p) => p.from === id);
    setPhoto((p) => p ?? { id, name: "Your picture" });
    if (last) setForm((f) => (f.text ? f : { ...f, text: last.text ?? "", small: last.small ?? "" }));
  }, [data]);

  async function take(chosen?: File | null) {
    if (!chosen) return;
    if (!/\.(png|jpe?g|webp)$/i.test(chosen.name)) return toast("error", "Choose a JPG, PNG or WebP picture.");
    setProgress(0);
    try {
      const sent = await uploadMedia(chosen, setProgress);
      setPhoto({ id: sent.asset_id, name: chosen.name });
      setMade([]);
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Upload failed");
    } finally {
      setProgress(null);
    }
  }

  async function make() {
    if (!photo) return;
    setBusy(true);
    try {
      const done = await api<{ pictures: Picture[] }>("/pictures", { body: { asset_id: photo.id, styles, ...form } });
      setMade(done.pictures);
      reload();
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "That didn't work.");
    } finally {
      setBusy(false);
    }
  }

  async function remove(p: Picture) {
    try {
      await api(`/pictures/${p.id}`, { method: "DELETE" });
      setMade((m) => m.filter((x) => x.id !== p.id));
      reload();
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "That didn't work.");
    }
  }

  const older = (data?.latest ?? []).filter((p) => !made.some((m) => m.id === p.id));
  return (
    <div className="mx-auto max-w-6xl px-4 py-8 sm:px-6">
      <PageHeader title="Pictures" description="Give a photo and a line of text. The words go where the photo is calm, in its own colours, never over a face." />
      {error && !data && <ErrorState title="Couldn't load the looks" message={error} onRetry={reload} />}
      {!data && !error && <Skeleton className="h-80" />}
      {data && (
        <div className="grid items-start gap-6 lg:grid-cols-[360px_1fr]">
          {editable && (
            <Card className="space-y-5 p-5">
              <div onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
                onDrop={(e) => { e.preventDefault(); setOver(false); void take(e.dataTransfer.files?.[0]); }}>
                <input ref={file} type="file" hidden accept="image/jpeg,image/png,image/webp,.jpg,.jpeg,.png,.webp" onChange={(e) => { void take(e.target.files?.[0]); e.target.value = ""; }} />
                {photo ? (
                  <div className="relative overflow-hidden rounded-xl border border-border bg-surface-2">
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img src={`/api/media/${photo.id}`} alt={photo.name} className="mx-auto max-h-56 object-contain" />
                    <div className="flex items-center gap-2 px-3 py-2 text-[12px]">
                      <span className="min-w-0 flex-1 truncate text-muted">{photo.name}</span>
                      <button type="button" onClick={() => file.current?.click()} className="font-medium text-primary hover:underline">Change</button>
                      <button type="button" onClick={() => { setPhoto(null); setMade([]); }} aria-label="Remove the picture" className="rounded p-0.5 text-muted hover:text-text"><X className="size-3.5" /></button>
                    </div>
                  </div>
                ) : (
                  <button type="button" onClick={() => file.current?.click()}
                    className={clsx("flex w-full flex-col items-center gap-2 rounded-xl border-2 border-dashed px-4 py-9 text-center transition-colors", over ? "border-primary bg-primary-soft" : "border-border hover:border-primary/50 hover:bg-surface-2")}>
                    <ImagePlus className="size-6 text-primary" />
                    <span className="text-[14px] font-medium">Choose a picture, or drop it here</span>
                    <span className="text-[12px] text-muted">JPG, PNG or WebP. Large ones look best.</span>
                  </button>
                )}
                {progress !== null && <div className="mt-2"><ProgressBar value={progress} /></div>}
              </div>
              <Field label="Words" hint="put *stars* around the word to colour">
                <Textarea rows={3} maxLength={220} value={form.text} placeholder="Discipline beats motivation" onChange={(e) => set({ text: e.target.value })} />
              </Field>
              <Field label="Small line" hint="optional"><Input maxLength={120} value={form.small} placeholder="A name, a date, a price" onChange={(e) => set({ small: e.target.value })} /></Field>
              <Field label="Shape"><Select value={form.shape} onChange={(v) => set({ shape: v })} options={data.shapes.map((s) => ({ value: s.key, label: s.size ? `${s.name} (${s.key})` : s.name }))} /></Field>
              <Field label="Look" hint={styles.length ? undefined : "none chosen: the four that suit it best"} group>
                <div className="flex flex-wrap gap-1.5">
                  {data.styles.map((s) => (
                    <button key={s.key} type="button" title={s.description} aria-pressed={styles.includes(s.key)}
                      onClick={() => setStyles((v) => (v.includes(s.key) ? v.filter((x) => x !== s.key) : [...v, s.key]))}
                      className={clsx("rounded-full border px-3 py-1 text-[12px] font-medium transition-colors", styles.includes(s.key) ? "border-primary/50 bg-primary-soft text-primary" : "border-border text-muted hover:text-text")}>{s.name}</button>
                  ))}
                </div>
              </Field>
              <Field label="Font"><Select value={form.font} onChange={(v) => set({ font: v })} options={[{ value: "", label: "The look's own" }, ...data.fonts.map((f) => ({ value: f.key, label: f.own ? `${f.family.replace(/ Own$/, "")} (yours)` : f.family }))]} /></Field>
              <div className="grid grid-cols-2 gap-4">
                <Field label="Colour" group>
                  <div className="flex flex-wrap gap-1.5">
                    <button type="button" onClick={() => set({ colour: "" })} aria-pressed={!form.colour} title="A colour that is already in the photo"
                      className={clsx("h-6 rounded-full border px-2 text-[11px] font-medium", form.colour ? "border-border text-muted" : "border-primary/50 bg-primary-soft text-primary")}>From the photo</button>
                    {COLOURS.map((c) => <button key={c} type="button" onClick={() => set({ colour: c })} aria-label={`Colour ${c}`} aria-pressed={form.colour === c} style={{ background: c }}
                      className={clsx("size-6 rounded-full border", form.colour === c ? "border-primary ring-2 ring-primary/40" : "border-border")} />)}
                  </div>
                </Field>
                <Field label="Size"><Select value={String(form.size)} onChange={(v) => set({ size: Number(v) })} options={SIZES.map((s) => ({ value: String(s.value), label: s.label }))} /></Field>
              </div>
              <Button className="w-full" icon={<Sparkles className="size-4" />} disabled={!photo || !form.text.trim() || progress !== null} loading={busy} onClick={make}>Make the pictures</Button>
            </Card>
          )}
          <div className={clsx("min-w-0 space-y-8", !editable && "lg:col-span-2")}>
            {made.length > 0 && <section><SectionHeader title="Just made" /><PictureGrid items={made} onRemove={editable ? remove : undefined} /></section>}
            {older.length > 0 && <section><SectionHeader title={made.length ? "Before" : "Your pictures"} /><PictureGrid items={older} onRemove={editable ? remove : undefined} className="xl:grid-cols-4" /></section>}
            {!made.length && !older.length && <EmptyState icon={<ImagePlus className="size-5" />} title="No pictures yet" description="Add a photo and write what should stand on it. In the chat it works too: attach the photo and write the line." />}
          </div>
        </div>
      )}
    </div>
  );
}
