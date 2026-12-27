"use client";

import { ChevronRight, RefreshCw } from "lucide-react";
import { useState } from "react";
import { useToast } from "@/components/toast";
import { AIR, BACKGROUNDS, FRAMES, REACTION_LOOKS } from "@/components/settings/EffectsSections";
import { Button, Field, Input, Select } from "@/components/ui";
import { api } from "@/lib/api";
import { useResource } from "@/lib/hooks";
import type { Clip, ClipAdjust, LibraryItem, StyleCatalog, TemplateCatalog } from "@/lib/types";
import { stretches } from "./FixWords";
import { PictureBox } from "./PictureBox";
import { AdvertPart, CutPart, SoundPart, TextPart } from "./TextAndSound";

const ONOFF = [{ value: "", label: "As the project" }, { value: "auto", label: "Style decides" }, { value: "on", label: "On" }, { value: "off", label: "Off" }];

/** 0.7.40: Adjust one clip: its bounds, editing style and add-ons, then make it again. The other clips keep theirs. */
export function ClipAdjustPanel({ clip, onDone, projectId, video }: { clip: Clip; onDone: () => void; projectId?: string; video?: string }) {
  const toast = useToast();
  const { data: catalog } = useResource<StyleCatalog>("/settings/styles");
  const { data: templates } = useResource<TemplateCatalog>("/settings/templates");
  const { data: library } = useResource<LibraryItem[]>("/library");
  const { data: own } = useResource<{ video: { url: string } | null }>(clip.own_source && projectId ? `/projects/${projectId}/transcript?clip_id=${clip.id}` : null);
  const source = clip.own_source ? own?.video?.url : video;
  const kept = stretches(clip);
  const from = Math.min(...kept.map(([a]) => a)), to = Math.max(...kept.map(([, b]) => b));
  const seconds = kept.reduce((sum, [a, b]) => sum + b - a, 0);
  const [start, setStart] = useState(clip.start_s.toFixed(1));
  const [end, setEnd] = useState(clip.end_s.toFixed(1));
  const [adj, setAdj] = useState<ClipAdjust>(clip.adjust ?? {});
  const [busy, setBusy] = useState(false);
  const set = (patch: Partial<ClipAdjust>) => setAdj({ ...adj, ...patch });
  const pick = <K extends keyof ClipAdjust>(key: K, label: string, options: { value: string; label: string }[]) => (
    <Field label={label}>
      <Select value={(adj[key] as string) ?? ""} onChange={(v) => set({ [key]: (v || undefined) as ClipAdjust[K] })} options={options} />
    </Field>
  );

  async function save() {
    setBusy(true);
    try {
      const adjust = Object.fromEntries(Object.entries({
        edit_style: null, template: null, camera_moves: null, focus_blur: null, text_behind: null, animations: null, keyword_icons: null,
        explainer_cards: null, sound_effects: null, transitions: null, bottom_blur: null, bottom_fade: null, focus_look: null,
        color_look: null, eye_focus: null, word_zoom: null, reactions: null, reaction_look: null, memes: null, animated_scenes: null, scene_layout: null,
        decoration: null, frame: null, background_swap: null,
        hook_text: null, hook_seconds: null, label: null, clean_language: null, aspect: null, remove_retakes: null, remove_silences: null, remove_filler_words: null,
        music: null, caption_language: null, brand: null, paid_promotion: null, ...adj,
        names: adj.names?.filter((n) => n.name.trim()).length ? adj.names.filter((n) => n.name.trim()) : null,
        picture: adj.picture?.length ? adj.picture : null, adverts: adj.adverts?.length ? adj.adverts : null,
      }).map(([k, v]) => [k, v ?? null]));
      // the bounds only when they were changed: sending them turns a clip cut by its words back into a plain one
      const moved = start !== clip.start_s.toFixed(1) || end !== clip.end_s.toFixed(1);
      await api(`/clips/${clip.id}`, { method: "PATCH", body: { ...(moved ? { start_s: Number(start), end_s: Number(end) } : {}), adjust } });
      toast("success", "Making this clip again with your changes.");
      onDone();
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not update the clip");
    } finally {
      setBusy(false);
    }
  }

  const shape = adj.aspect ?? clip.renders.find((r) => r.status === "done")?.aspect ?? "9:16";
  const [w, h] = shape.split(":").map(Number);
  const section = (title: string, note: string, children: React.ReactNode, open = false) => (
    <details className="group rounded-xl border border-border" open={open}>
      <summary className="flex cursor-pointer list-none items-center gap-2 px-3 py-2.5 text-[13px] font-medium [&::-webkit-details-marker]:hidden">
        <ChevronRight className="size-3.5 shrink-0 text-muted transition-transform group-open:rotate-90" />{title}<span className="truncate font-normal text-faint">{note}</span>
      </summary>
      <div className="border-t border-border p-3">{children}</div>
    </details>
  );

  return (
    <div className="mt-3 space-y-4 rounded-xl border border-border p-4">
      <p className="text-[12px] text-muted">Only this clip changes; the others keep their look. Empty = as the project.</p>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        <Field label="Start (s)"><Input inputMode="decimal" value={start} onChange={(e) => setStart(e.target.value)} /></Field>
        <Field label="End (s)"><Input inputMode="decimal" value={end} onChange={(e) => setEnd(e.target.value)} /></Field>
        <Field label="Template">
          <Select value={adj.template ?? ""} onChange={(v) => set({ template: v || undefined })} options={[
            { value: "", label: "As the project" }, { value: "none", label: "No template" }, { value: "auto", label: "Auto — the best for this clip" },
            ...(templates?.templates ?? []).map((t) => ({ value: t.key!, label: t.name }))]} />
        </Field>
        <Field label="Editing style">
          <Select value={adj.edit_style ?? ""} onChange={(v) => set({ edit_style: v || undefined })} options={[
            { value: "", label: "As the project" }, { value: "auto", label: "Auto — picked for this clip" },
            ...(catalog?.styles ?? []).map((s) => ({ value: s.key ?? s.id ?? s.name, label: s.name }))]} />
        </Field>
      </div>
      <div className="space-y-2">
        {section("Text on the picture", "opening line, names, label, swear words", <TextPart adj={adj} set={set} clip={clip} seconds={seconds} />)}
        {section("Shape and cuts", "upright, square, wide · failed tries, pauses", <CutPart adj={adj} set={set} />)}
        {source && section("The part of the picture", "move the frame yourself", <PictureBox video={source} start={from} end={to} ratio={w / h} frames={adj.picture ?? []} onChange={(picture) => set({ picture })} />)}
        {section("Music, language and client", "music the tool makes, captions in 35 languages", <SoundPart adj={adj} set={set} />)}
        {section("Adverts", "paid adverts inside the clip", <AdvertPart adj={adj} set={set} seconds={seconds} />)}
      </div>
      <details className="group">
        <summary className="cursor-pointer text-[13px] font-medium text-muted hover:text-text">Look and effects</summary>
        <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {pick("camera_moves", "Camera", [{ value: "", label: "As the project" }, { value: "auto", label: "Style decides" },
          { value: "podcast", label: "Podcast drift" }, { value: "still", label: "Still" }])}
        {pick("focus_blur", "Focus moments", ONOFF)}
        {pick("focus_look", "Background mood", [{ value: "", label: "As the project" }, { value: "auto", label: "Auto" },
          { value: "blur", label: "Blur" }, { value: "mono", label: "Grey world, speaker in colour" }, { value: "dim", label: "Dim spotlight" },
          { value: "dream", label: "Dreamy" }, { value: "warm", label: "Warm" }, { value: "cool", label: "Cool" }])}
        {pick("color_look", "Colour look", [{ value: "", label: "As the project" }, { value: "auto", label: "Style's look" },
          { value: "none", label: "None (corrected only)" }, { value: "cinematic", label: "Cinematic" }, { value: "warm", label: "Warm" },
          { value: "cool", label: "Cool" }, { value: "moody", label: "Moody" }, { value: "vivid", label: "Vivid" }, { value: "film", label: "Film" },
          { value: "bw", label: "Black & white" }, { value: "vintage", label: "Vintage" }])}
        {pick("memes", "Memes", [{ value: "", label: "As the project" }, { value: "auto", label: "Style decides" }, { value: "on", label: "On (up to 3)" },
          { value: "more", label: "More (up to 6)" }, { value: "off", label: "Off" }])}
        {pick("reactions", "Shocked moments", ONOFF)}
        {pick("reaction_look", "Their look", [{ value: "", label: "As the project" }, { value: "auto", label: "Auto — by what is said" }, ...REACTION_LOOKS])}
        {pick("eye_focus", "Move to the eyes", ONOFF)}
        {pick("word_zoom", "Zoom on strong words", ONOFF)}
        {pick("animated_scenes", "Animated scenes", [{ value: "", label: "As the project" }, { value: "auto", label: "Style decides" },
          { value: "mix", label: "Up to 4" }, { value: "busy", label: "Many" }, { value: "full", label: "The whole Short" }, { value: "off", label: "Off" }])}
        {pick("scene_layout", "Place of the scenes", [{ value: "", label: "As the project" }, { value: "auto", label: "Both in turn" },
          { value: "share", label: "Above the speaker" }, { value: "full", label: "Over the whole picture" }])}
        {pick("background_swap", "New background", [{ value: "", label: "As the project" }, { value: "off", label: "Own background" }, ...BACKGROUNDS,
          ...(library ?? []).filter((i) => i.kind === "background").map((i) => ({ value: `custom:${i.id}`, label: i.title }))])}
        {pick("decoration", "In the air", [{ value: "", label: "As the project" }, { value: "auto", label: "Style decides" }, ...AIR, { value: "off", label: "Nothing" }])}
        {pick("frame", "Frame", [{ value: "", label: "As the project" }, { value: "auto", label: "Style decides" }, ...FRAMES, { value: "off", label: "None" }])}
        {pick("text_behind", "Words behind the speaker", ONOFF)}
        {pick("animations", "Animations", [{ value: "", label: "As the project" }, { value: "auto", label: "Auto (up to 3)" },
          { value: "more", label: "More (up to 6)" }, { value: "off", label: "Off" }])}
        {pick("explainer_cards", "Explainer cards (B-roll)", ONOFF)}
        {pick("keyword_icons", "Keyword icons", ONOFF)}
        {pick("sound_effects", "Sound effects", [{ value: "", label: "As the project" }, { value: "auto", label: "Style decides" },
          { value: "full", label: "Full" }, { value: "soft", label: "Soft" }, { value: "transitions", label: "Transitions only" }, { value: "off", label: "Off" }])}
        {pick("transitions", "Transitions", [{ value: "", label: "As the project" }, { value: "auto", label: "Style decides" },
          { value: "flash", label: "White flash" }, { value: "dip", label: "Dip to black" }, { value: "blur", label: "Soft blur" }, { value: "paparazzi", label: "Camera flashes" }, { value: "off", label: "Off" }])}
        {pick("bottom_fade", "Dark fade at the bottom", ONOFF)}
        </div>
      </details>
      <Button icon={<RefreshCw className="size-4" />} loading={busy} onClick={save}>Make this clip again</Button>
    </div>
  );
}
