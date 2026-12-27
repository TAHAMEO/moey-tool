"use client";

import { Plus, Trash2, Volume2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Button, Field, Input, Select, Toggle } from "@/components/ui";
import { useResource } from "@/lib/hooks";
import type { AdvertInClip, AllSettings, Clip, ClipAdjust, LibraryItem, NameOnClip, StudioOptions } from "@/lib/types";

const ASIS = { value: "", label: "As the project" };
type Part = { adj: ClipAdjust; set: (patch: Partial<ClipAdjust>) => void };

/** Yes / no / as the project. */
function Tri({ label, value, onChange }: { label: string; value: boolean | undefined; onChange: (v: boolean | undefined) => void }) {
  return <Field label={label}><Select value={value === undefined ? "" : value ? "yes" : "no"} onChange={(v) => onChange(v ? v === "yes" : undefined)} options={[ASIS, { value: "yes", label: "Yes" }, { value: "no", label: "No" }]} /></Field>;
}

/** 0.9.0: the words on the picture: the opening line, who is speaking, a label, swear words. */
export function TextPart({ adj, set, clip, seconds }: Part & { clip: Clip; seconds: number }) {
  const made = clip.shorts?.first_frame_text ?? clip.shorts?.hook?.text_hook ?? "";
  const none = adj.hook_text === "";
  const names = adj.names ?? [];
  const name = (i: number, patch: Partial<NameOnClip>) => set({ names: names.map((n, k) => (k === i ? { ...n, ...patch } : n)) });
  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-[1fr_120px]">
        <Field label="Opening line"><Input value={adj.hook_text ?? ""} maxLength={90} disabled={none} dir="auto" placeholder={none ? "No line" : made || "Chosen by the tool"} onChange={(e) => set({ hook_text: e.target.value || undefined })} /></Field>
        <Field label="Shown for (s)"><Input type="number" min={0.5} max={8} step={0.5} disabled={none} value={adj.hook_seconds ?? ""} placeholder="Auto" onChange={(e) => set({ hook_seconds: e.target.value ? Number(e.target.value) : undefined })} /></Field>
      </div>
      <Toggle checked={none} onChange={(v) => set({ hook_text: v ? "" : undefined, hook_seconds: undefined })} label="No opening line on this clip" />
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Label at the top" hint="like “Part 2 of 5”"><Input value={adj.label ?? ""} maxLength={28} dir="auto" onChange={(e) => set({ label: e.target.value || undefined })} /></Field>
        <Field label="Swear words"><Select value={adj.clean_language ?? ""} onChange={(v) => set({ clean_language: (v || undefined) as ClipAdjust["clean_language"] })}
          options={[ASIS, { value: "off", label: "Leave them" }, { value: "text", label: "Stars in the captions" }, { value: "beep", label: "Stars and a beep" }]} /></Field>
      </div>
      <Field label="Who is speaking" group>
        <div className="space-y-2">
          {names.map((n, i) => (
            <div key={i} className="grid grid-cols-[1fr_1fr_84px_84px_auto] gap-2">
              <Input aria-label="Name" placeholder="Name" maxLength={40} value={n.name} dir="auto" onChange={(e) => name(i, { name: e.target.value })} />
              <Input aria-label="What they do" placeholder="What they do" maxLength={60} value={n.role ?? ""} dir="auto" onChange={(e) => name(i, { role: e.target.value })} />
              <Input aria-label="From second" type="number" min={0} max={Math.floor(seconds)} step={0.5} value={n.at} onChange={(e) => name(i, { at: Number(e.target.value) })} />
              <Input aria-label="For how many seconds" type="number" min={1} max={20} step={0.5} value={n.seconds} onChange={(e) => name(i, { seconds: Number(e.target.value) })} />
              <Button variant="ghost" aria-label="Remove this name" icon={<Trash2 className="size-4" />} onClick={() => set({ names: names.filter((_, k) => k !== i) })} />
            </div>
          ))}
          {names.length < 8 && <Button size="sm" variant="secondary" icon={<Plus className="size-3.5" />} onClick={() => set({ names: [...names, { name: "", role: "", at: names.length ? Math.min(seconds - 2, names[names.length - 1].at + 6) : 1, seconds: 4 }] })}>Add a name</Button>}
          {names.length > 0 && <p className="text-[12px] text-muted">The two numbers: from which second of the clip, and for how many seconds.</p>}
        </div>
      </Field>
    </div>
  );
}

/** The shape of the clip and what is cut out of it. */
export function CutPart({ adj, set }: Part) {
  return (
    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
      <Field label="Shape"><Select value={adj.aspect ?? ""} onChange={(v) => set({ aspect: (v || undefined) as ClipAdjust["aspect"] })}
        options={[ASIS, { value: "9:16", label: "Upright 9:16" }, { value: "1:1", label: "Square 1:1" }, { value: "16:9", label: "Wide 16:9" }]} /></Field>
      <Tri label="Cut out failed tries" value={adj.remove_retakes} onChange={(v) => set({ remove_retakes: v })} />
      <Tri label="Cut out pauses" value={adj.remove_silences} onChange={(v) => set({ remove_silences: v })} />
      <Tri label="Cut out “um” and “uh”" value={adj.remove_filler_words} onChange={(v) => set({ remove_filler_words: v })} />
    </div>
  );
}

/** Plays a few seconds of a mood. */
export function Listen({ mood }: { mood: string }) {
  const audio = useRef<HTMLAudioElement>(null);
  const [on, setOn] = useState(false);
  useEffect(() => { audio.current?.pause(); setOn(false); }, [mood]);
  if (!mood || ["off", "auto", "library"].includes(mood)) return null;
  return (
    <>
      <Button type="button" variant="secondary" aria-label={on ? "Stop the music" : "Listen to the music"} icon={<Volume2 className="size-4" />}
        onClick={() => { const a = audio.current; if (!a) return; if (on) { a.pause(); setOn(false); } else void a.play().then(() => setOn(true)).catch(() => setOn(false)); }}>{on ? "Stop" : "Listen"}</Button>
      <audio ref={audio} src={`/api/music/${mood}`} preload="none" onEnded={() => setOn(false)} />
    </>
  );
}

export function MusicChoice({ value, onChange, empty, library = true }: { value: string; onChange: (v: string) => void; empty?: string; library?: boolean }) {
  const { data } = useResource<StudioOptions>("/studio/options");
  const about = data?.moods.find((m) => m.key === value)?.about;
  return (
    <Field label="Music" hint={about}>
      {(id) => (
        <div className="flex gap-2">
          <Select id={id} value={value} onChange={onChange} options={[...(empty ? [{ value: "", label: empty }] : []), { value: "off", label: "No music" }, { value: "auto", label: "Auto: fits what is said" },
            ...(library ? [{ value: "library", label: "A song from my Library" }] : []), ...(data?.moods ?? []).map((m) => ({ value: m.key, label: m.label }))]} />
          <Listen mood={value} />
        </div>
      )}
    </Field>
  );
}

export function LanguageChoice({ value, onChange, empty }: { value: string; onChange: (v: string) => void; empty: string }) {
  const { data } = useResource<StudioOptions>("/studio/options");
  return <Field label="Captions in"><Select value={value} onChange={onChange} options={[{ value: "", label: empty }, ...(data?.caption_languages ?? []).map((l) => ({ value: l.code, label: l.label }))]} /></Field>;
}

/** Music, the language of the captions, and the look of a client. */
export function SoundPart({ adj, set }: Part) {
  const { data: settings } = useResource<AllSettings>("/settings");
  const kits = settings?.brand.kits ?? [];
  return (
    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
      <MusicChoice value={adj.music ?? ""} empty="As the project" onChange={(v) => set({ music: v || undefined })} />
      <LanguageChoice value={adj.caption_language ?? ""} empty="The spoken language" onChange={(v) => set({ caption_language: v || undefined })} />
      {kits.length > 0 && <Field label="Look of a client"><Select value={adj.brand ?? ""} onChange={(v) => set({ brand: v || undefined })}
        options={[ASIS, { value: "none", label: "My own look" }, ...kits.map((k) => ({ value: k.id, label: k.name }))]} /></Field>}
    </div>
  );
}

const PLACES = [{ value: "banner", label: "Strip across the picture" }, { value: "badge", label: "Small, in a corner" }, { value: "full", label: "Over the whole picture" }];

/** Paid adverts inside the clip: a picture or a video of the Library, for some seconds. */
export function AdvertPart({ adj, set, seconds }: Part & { seconds: number }) {
  const { data } = useResource<LibraryItem[]>("/library");
  const files = (data ?? []).filter((i) => i.url && i.rights_confirmed && ["advert", "logo", "broll"].includes(i.kind));
  const ads = adj.adverts ?? [];
  const put = (i: number, patch: Partial<AdvertInClip>) => set({ adverts: ads.map((a, k) => (k === i ? { ...a, ...patch } : a)) });
  return (
    <div className="space-y-3">
      {ads.map((a, i) => (
        <div key={i} className="grid gap-2 rounded-lg bg-surface-2 p-3 sm:grid-cols-2 lg:grid-cols-[1.4fr_1.2fr_80px_80px_100px_auto] lg:items-end">
          <Field label="Advert"><Select value={a.item_id} onChange={(v) => put(i, { item_id: v })} options={[...(files.some((f) => f.id === a.item_id) ? [] : [{ value: a.item_id, label: "Choose a file" }]), ...files.map((f) => ({ value: f.id, label: f.title }))]} /></Field>
          <Field label="Where"><Select value={a.place} onChange={(v) => put(i, { place: v as AdvertInClip["place"] })} options={PLACES} /></Field>
          <Field label="From (s)"><Input type="number" min={0} max={Math.floor(seconds)} value={a.at} onChange={(e) => put(i, { at: Number(e.target.value) })} /></Field>
          <Field label="For (s)"><Input type="number" min={1} max={120} value={a.seconds} onChange={(e) => put(i, { seconds: Number(e.target.value) })} /></Field>
          <Field label="Note"><Input maxLength={28} value={a.note} onChange={(e) => put(i, { note: e.target.value })} /></Field>
          <Button variant="ghost" aria-label="Remove this advert" icon={<Trash2 className="size-4" />} onClick={() => set({ adverts: ads.filter((_, k) => k !== i) })} />
        </div>
      ))}
      {files.length === 0 ? <p className="text-[13px] text-muted">Put the picture or video of the advert into your Library first (Settings → Videos and media → Library, type “Advert”).</p>
        : ads.length < 6 && <Button size="sm" variant="secondary" icon={<Plus className="size-3.5" />} onClick={() => set({ adverts: [...ads, { item_id: files[0].id, at: Math.min(3, Math.max(0, seconds - 6)), seconds: 5, place: "banner", note: "Ad" }] })}>Add an advert</Button>}
      <Toggle checked={adj.paid_promotion ?? ads.length > 0} onChange={(v) => set({ paid_promotion: v })} label="Somebody paid for this clip" description="Then “#ad” goes under the post." />
    </div>
  );
}
