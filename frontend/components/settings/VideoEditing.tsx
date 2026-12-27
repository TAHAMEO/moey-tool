"use client";

import clsx from "clsx";
import { DescribeStyle } from "@/components/templates/AddTemplate";
import { CaptionLook } from "@/components/templates/CaptionLook";
import { Check, Download, Sparkles, Trash2, Upload, Volume2, Wand2 } from "lucide-react";
import { useRef, useState } from "react";
import { useToast } from "@/components/toast";
import { Button, ErrorState, Field, Input, Select, Skeleton, Toggle } from "@/components/ui";
import { useResource } from "@/lib/hooks";
import { LanguageChoice, MusicChoice } from "@/components/videos/TextAndSound";
import type { ClipSettings, EditStyle, StyleCatalog } from "@/lib/types";
import { AddToLibrary } from "./LibrarySection";
import { OwnSounds } from "./OwnSounds";
import { Advanced, Chips, NumberField, Row, SettingsSection, type SectionProps } from "./shared";

/** Settings > Video editing (0.7.20): the editing style, the captions, the cuts and the picture & sound. */

const FALLBACK_COLOURS = { text: "#FFFFFF", highlight: "#FFE500", keyword: "#3CF07A" };

/** @font-face rules for the bundled caption fonts, so previews show the real fonts. */
function FontFaces({ catalog }: { catalog: StyleCatalog }) {
  const css = catalog.fonts.map((f) =>
    `@font-face{font-family:"cf-${f.key}";src:url("/api/settings/styles/fonts/${f.file}") format("truetype");font-display:swap;}`).join("");
  return <style>{css}</style>;
}

const EFFECT_NAMES: Record<string, string> = {
  style: "Style's own", none: "Outline", shadow: "Shadow", glow: "Glow", neon: "Neon", lightning: "Lightning", glass: "Glass",
  gold: "Gold", chrome: "Chrome", sunset: "Sunset", ice: "Ice",
};

/** A caption sample drawn like the Short: the chosen font, colours, effect and letter case. */
function CaptionPreview({ look, className }: {
  look: { font?: string; text?: string; highlight?: string; keyword?: string; effect?: string; case?: string; glow?: string };
  className?: string;
}) {
  const filled = { gold: "#F6B73C", chrome: "#C9D1DC", sunset: "#FF7A59", ice: "#A8E4FF" }[look.effect ?? ""];
  const upper = look.case !== "sentence";
  const words = upper ? ["WE", "MADE", "300%"] : ["We", "made", "300%"];
  const glowColour = look.glow ?? (look.effect === "neon" ? look.highlight : look.effect === "lightning" ? "#38BDF8" : "#FFFFFF");
  const glow = look.effect === "glow" || look.effect === "neon" || look.effect === "lightning"
    ? `0 0 10px ${glowColour}, 0 0 22px ${glowColour}` : "";
  const shadow = look.effect === "shadow" ? "0 6px 10px rgba(0,0,0,.65)" : "";
  const outline = "-2px -2px 0 #000, 2px -2px 0 #000, -2px 2px 0 #000, 2px 2px 0 #000";
  const textShadow = [outline, shadow, glow].filter(Boolean).join(", ");
  return (
    <div className={clsx("relative flex aspect-[9/16] items-end justify-center overflow-hidden rounded-xl bg-gradient-to-br from-[#14162B] to-[#4A3A9E] pb-[30%]", className)}>
      <p className={clsx("relative z-10 flex flex-wrap justify-center gap-x-[0.3em] gap-y-1 px-2 text-center text-[17px] leading-none", look.effect === "lightning" && "animate-pulse")}
        style={{ fontFamily: look.font ? `"cf-${look.font}", Anton, sans-serif` : "Anton, sans-serif", textShadow }}>
        <span style={{ color: filled ?? look.text ?? FALLBACK_COLOURS.text }}>{words[0]}</span>
        <span style={{ color: look.highlight ?? FALLBACK_COLOURS.highlight, transform: "scale(1.12)", display: "inline-block" }}>{words[1]}</span>
        <span style={{ color: look.keyword ?? FALLBACK_COLOURS.keyword }}>{words[2]}</span>
      </p>
    </div>
  );
}

function styleLook(s: EditStyle) {
  return { font: s.font, text: s.text_color, highlight: s.highlight_color, keyword: s.keyword_color, effect: s.effect, case: s.case, glow: s.glow_color };
}

function motionLabel(s: EditStyle) {
  const parts = [];
  if (s.motion && s.motion !== "off") parts.push(`${s.motion} zooms`);
  if (s.pacing) parts.push("fast pacing");
  if (s.transition && s.transition !== "none") parts.push(`${s.transition} transitions${s.transition_sound ? " + whoosh" : ""}`);
  if (s.sfx && s.sfx !== "none") parts.push(s.sfx === "full" ? "sound effects" : "soft sound effects");
  if (s.icons) parts.push("keyword icons");
  if (s.text_behind) parts.push("words behind the speaker");
  if (s.bottom_blur) parts.push("bottom blur");
  if (s.progress_bar) parts.push("progress bar");
  return parts.join(" · ");
}

// ------------------------------------------------------------------------------------------------ style
export function StyleSection({ settings, save, editable }: SectionProps) {
  const toast = useToast();
  const c = settings.clips;
  const { data: catalog, error, reload } = useResource<StyleCatalog>("/settings/styles");
  const file = useRef<HTMLInputElement>(null);
  const [describing, setDescribing] = useState(false);
  const current = c.edit_style ?? "auto";
  const custom = c.custom_styles ?? [];

  async function choose(key: string) {
    if (editable && key !== current) await save("clips", { edit_style: key });
  }

  async function upload(f: File) {
    try {
      const spec = JSON.parse(await f.text()) as EditStyle;
      if (!spec || typeof spec !== "object" || !spec.name) throw new Error("The file needs at least a \"name\".");
      const { key: _key, builtin: _builtin, ...clean } = spec;
      const ok = await save("clips", { custom_styles: [...custom.filter((s) => s.name !== clean.name), clean] });
      if (ok) { toast("success", `Style “${clean.name}” added.`); reload(); }
    } catch (err) {
      toast("error", err instanceof SyntaxError ? "That file is not a style file (JSON)." : err instanceof Error ? err.message : "Could not add the style");
    }
  }

  async function remove(style: EditStyle) {
    const left = custom.filter((s) => s.id !== style.id);
    const ok = await save("clips", { custom_styles: left, ...(current === style.key ? { edit_style: "auto" } : {}) });
    if (ok) reload();
  }

  function downloadTemplate() {
    if (!catalog) return;
    const blob = new Blob([JSON.stringify(catalog.template, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = Object.assign(document.createElement("a"), { href: url, download: "clipforge-style.json" });
    a.click();
    URL.revokeObjectURL(url);
  }

  return (
    <SettingsSection id="style" title="Editing style"
      description="How your Shorts look and move: captions, fonts, colours, zooms and pacing in one click. Auto looks at each clip and picks the style that suits it.">
      <Row>
        {!catalog && error && <ErrorState compact title="Couldn't load the styles" message={error} onRetry={reload} />}
        {!catalog && !error && <div className="grid gap-3 sm:grid-cols-3"><Skeleton className="h-56" /><Skeleton className="h-56" /><Skeleton className="h-56" /></div>}
        {catalog && (
          <>
            <FontFaces catalog={catalog} />
            <div className="mb-4 rounded-xl border border-primary/30 bg-primary-soft/60 p-3">
              <Toggle checked={current === "auto"} disabled={!editable} onChange={(v) => void choose(v ? "auto" : "signature")}
                label="Auto: pick the best style for every clip"
                description="Reads each clip (what is said, how fast and how lively, a conversation, a joke, a story) and uses the style that suits it best. Turn off to use one style for every clip." />
            </div>
            <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4" role="radiogroup" aria-label="Editing style">
              <StyleCard selected={current === "auto"} disabled={!editable} onSelect={() => choose("auto")}
                name="Auto" icon={<Wand2 className="size-4" />}
                description="Looks at every clip (energy, topic, a conversation or a joke) and picks the best style for it. The reason is shown on each clip."
                preview={<div className="grid aspect-[4/3] grid-cols-2 gap-1 overflow-hidden rounded-xl">
                  {["bold_creator", "apple_motion", "comic_pop", "pill_box"].map((k) => <CaptionLook key={k} name={`style-${k}`} alt="" />)}
                </div>} />
              {catalog.styles.map((s) => (
                <StyleCard key={s.key} selected={current === s.key} disabled={!editable} onSelect={() => choose(s.key!)}
                  name={s.name} description={s.description ?? ""} detail={motionLabel(s)}
                  preview={s.builtin ? <CaptionLook name={`style-${s.key}`} alt="" className="rounded-xl" /> : <CaptionPreview look={styleLook(s)} className="!aspect-[4/3]" />}
                  onRemove={!s.builtin && editable ? () => remove(s) : undefined} />
              ))}
            </div>
            <div className="mt-4 flex flex-wrap items-center gap-2">
              <input ref={file} type="file" accept="application/json,.json" className="hidden"
                onChange={(e) => { const f = e.target.files?.[0]; if (f) void upload(f); e.target.value = ""; }} />
              <Button size="sm" variant="secondary" icon={<Upload className="size-3.5" />} disabled={!editable} onClick={() => file.current?.click()}>
                Add style
              </Button>
              <Button size="sm" icon={<Sparkles className="size-3.5" />} disabled={!editable} onClick={() => setDescribing(true)}>Describe a style</Button>
              <Button size="sm" variant="ghost" icon={<Download className="size-3.5" />} onClick={downloadTemplate}>Download a style file to edit</Button>
              {describing && <DescribeStyle onClose={() => setDescribing(false)} onMade={async (s, found) => {
                const { id: _id, ...clean } = s;
                const ok = await save("clips", { custom_styles: [...custom.filter((x) => x.name !== clean.name), clean] });
                if (ok) { toast("success", `Style “${clean.name}” added: ${found.join(", ")}.`); reload(); }
                return Boolean(ok);
              }} />}
              <p className="text-[12px] text-muted">A style is a small .json file: name, font, colours, effect, zooms and pacing. Edit the example and add it back.</p>
            </div>
          </>
        )}
      </Row>
    </SettingsSection>
  );
}

function StyleCard({ selected, disabled, onSelect, name, description, detail, preview, icon, onRemove }: {
  selected: boolean; disabled: boolean; onSelect: () => void; name: string; description: string; detail?: string;
  preview: React.ReactNode; icon?: React.ReactNode; onRemove?: () => void;
}) {
  return (
    <div className={clsx("group relative rounded-2xl border p-2.5 transition-all",
      selected ? "border-primary bg-primary-soft shadow-[0_0_0_3px_var(--primary-soft)]" : "border-border hover:-translate-y-0.5 hover:bg-surface-2")}>
      <button role="radio" aria-checked={selected} disabled={disabled} onClick={onSelect} className="block w-full text-left disabled:cursor-not-allowed">
        {preview}
        <div className="mt-2.5 flex items-center gap-1.5 px-0.5">
          {icon ?? <Sparkles className="size-4 text-primary" />}
          <p className={clsx("text-[13px] font-semibold", selected && "text-primary")}>{name}</p>
          {selected && <Check className="ml-auto size-4 text-primary" />}
        </div>
        <p className="mt-0.5 px-0.5 text-[12px] leading-snug text-muted">{description}</p>
        {detail && <p className="mt-1 px-0.5 text-[11px] font-medium text-faint">{detail}</p>}
      </button>
      {onRemove && (
        <button onClick={onRemove} aria-label={`Remove ${name}`}
          className="absolute right-3 top-3 rounded-lg bg-black/50 p-1.5 text-white opacity-0 transition-opacity group-hover:opacity-100 focus:opacity-100">
          <Trash2 className="size-3.5" />
        </button>
      )}
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ captions
function ColourField({ label, value, fallback, onChange, disabled }: {
  label: string; value: string; fallback: string; onChange: (v: string) => void; disabled: boolean;
}) {
  return (
    <Field label={label} hint={value ? undefined : "from the style"}>
      {(id) => (
        <div className="flex items-center gap-2">
          <input id={id} type="color" value={value || fallback} disabled={disabled} onChange={(e) => onChange(e.target.value.toUpperCase())}
            className="h-10 w-14 cursor-pointer rounded-lg border border-border bg-surface p-1 disabled:opacity-60" />
          {value ? <button className="text-[12px] text-muted underline-offset-2 hover:underline" disabled={disabled} onClick={() => onChange("")}>Use the style&apos;s</button>
            : <span className="font-mono text-[12px] text-faint">{fallback}</span>}
        </div>
      )}
    </Field>
  );
}

export function CaptionsSection({ settings, save, editable }: SectionProps) {
  const c = settings.clips;
  const set = (patch: Partial<ClipSettings>) => save("clips", patch);
  const { data: catalog, reload: reloadCatalog } = useResource<StyleCatalog>("/settings/styles");
  const [adding, setAdding] = useState(false);
  const style = catalog?.styles.find((s) => s.key === c.edit_style) ?? catalog?.styles[0];
  const look = {
    font: c.caption_font || style?.font, text: c.caption_text_color || style?.text_color,
    highlight: c.caption_highlight_color || style?.highlight_color || settings.brand.accent_color,
    keyword: c.caption_keyword_color || style?.keyword_color,
    effect: c.caption_effect && c.caption_effect !== "style" ? c.caption_effect : style?.effect,
    case: c.caption_case && c.caption_case !== "style" ? c.caption_case : style?.case,
  };
  const pick = <T extends string>(v: T | undefined) => v ?? ("style" as T);
  return (
    <SettingsSection id="captions" title="Font style"
      description="How the captions look: the font, the colours, the size, and an effect (glass, glow, neon, lightning, shadow). Leave a choice on “Style” to keep what the editing style uses.">
      <Row className="grid gap-5 lg:grid-cols-[180px_1fr]">
        <div className="space-y-2">
          {catalog && <FontFaces catalog={catalog} />}
          <CaptionPreview look={look} />
          <p className="text-center text-[11px] text-faint">Preview{c.edit_style === "auto" || !c.edit_style ? " (Auto picks the style per clip)" : ""}</p>
        </div>
        <div className="space-y-4">
          <Toggle checked={c.burn_captions} disabled={!editable} onChange={(v) => set({ burn_captions: v })}
            label="Show captions in the video" description="Needed for Instagram Reels and TikTok. Off: only a caption file is made." />
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Font">
              <Select value={c.caption_font ?? ""} onChange={(v) => set({ caption_font: v })} options={[
                { value: "", label: "Style's font" },
                ...(catalog?.fonts ?? []).map((f) => ({ value: f.key, label: `${f.family.replace(/ Own$/, "")} — ${f.description}` }))]} />
            </Field>
            {editable && (
              <div className="flex items-end">
                <Button variant="secondary" icon={<Upload className="size-4" />} onClick={() => setAdding(true)}>Add your own font</Button>
                <AddToLibrary open={adding} onClose={() => setAdding(false)} onAdded={reloadCatalog} only="font" />
              </div>
            )}
          </div>
          <Field label="Effect" group>
            <div className="grid grid-cols-3 gap-2 sm:grid-cols-4" role="radiogroup" aria-label="Effect">
              {[{ key: "style", label: "Style's own" }, ...(catalog?.effects ?? [])].map((e) => {
                const on = pick(c.caption_effect) === e.key;
                return (
                  <button key={e.key} type="button" role="radio" aria-checked={on} disabled={!editable} title={e.label}
                    onClick={() => set({ caption_effect: e.key as ClipSettings["caption_effect"] })}
                    className={clsx("flex flex-col overflow-hidden rounded-lg border text-left disabled:opacity-60", on ? "border-primary bg-primary-soft" : "border-border hover:bg-surface-2")}>
                    {e.key === "style" ? <span className="grid aspect-[16/8] place-items-center text-[12px] text-muted">Style decides</span>
                      : <CaptionLook name={`effect-${e.key}`} alt="" className="!aspect-[16/8]" />}
                    <span className={clsx("block truncate px-2 py-1.5 text-[12px]", on && "font-medium text-primary")}>{EFFECT_NAMES[e.key] ?? e.label}</span>
                  </button>
                );
              })}
            </div>
          </Field>
          <div className="grid gap-4 sm:grid-cols-3">
            <ColourField label="Text" value={c.caption_text_color ?? ""} fallback={style?.text_color ?? FALLBACK_COLOURS.text} disabled={!editable} onChange={(v) => set({ caption_text_color: v })} />
            <ColourField label="Spoken word" value={c.caption_highlight_color ?? ""} fallback={style?.highlight_color ?? settings.brand.accent_color} disabled={!editable} onChange={(v) => set({ caption_highlight_color: v })} />
            <ColourField label="Key words" value={c.caption_keyword_color ?? ""} fallback={style?.keyword_color ?? FALLBACK_COLOURS.keyword} disabled={!editable} onChange={(v) => set({ caption_keyword_color: v })} />
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Size" group>
              <Chips value={[pick(c.caption_size)]} disabled={!editable} onChange={(v) => v.length && set({ caption_size: v[v.length - 1] as ClipSettings["caption_size"] })}
                options={[{ value: "style", label: "Style" }, { value: "small", label: "Small" }, { value: "medium", label: "Medium" }, { value: "large", label: "Large" }]} />
            </Field>
            <Field label="Letters" group>
              <Chips value={[pick(c.caption_case)]} disabled={!editable} onChange={(v) => v.length && set({ caption_case: v[v.length - 1] as ClipSettings["caption_case"] })}
                options={[{ value: "style", label: "Style" }, { value: "upper", label: "CAPITALS" }, { value: "sentence", label: "Sentence case" }]} />
            </Field>
            <Field label="Place" hint="a face is always kept clear" group>
              <Chips value={[pick(c.caption_place)]} disabled={!editable} onChange={(v) => v.length && set({ caption_place: v[v.length - 1] as ClipSettings["caption_place"] })}
                options={[{ value: "style", label: "Style" }, { value: "low", label: "Low" }, { value: "middle", label: "Middle" }, { value: "high", label: "High" }]} />
            </Field>
          </div>
        </div>
      </Row>
      <Advanced>
        <Field label="Spoken / caption language" hint="codes such as en, ur, hi — or auto to detect the spoken language">
          <Input defaultValue={c.languages.join(", ")} disabled={!editable}
            onBlur={(e) => {
              const langs = e.target.value.split(",").map((l) => l.trim().toLowerCase()).filter(Boolean);
              if (langs.length && langs.join(",") !== c.languages.join(",")) set({ languages: langs });
            }} />
        </Field>
        <LanguageChoice value={c.caption_language ?? ""} empty="The spoken language" onChange={(v) => set({ caption_language: v })} />
        <Toggle checked={c.caption_script === "latin"} disabled={!editable} onChange={(v) => set({ caption_script: v ? "latin" : "spoken" })}
          label="Hinglish captions" description="Hindi speech is written the way people type it: “nahi, yeh mushkil hai” instead of “नहीं, यह मुश्किल है”." />
        <Toggle checked={c.check_language ?? true} disabled={!editable} onChange={(v) => set({ check_language: v })}
          label="Check the spoken language" description="A video clearly spoken in another language gets its captions in that language, not in the one above." />
        {settings.shorts && (
          <Toggle checked={settings.shorts.seo_transcript} disabled={!editable} onChange={(v) => save("shorts", { seo_transcript: v })}
            label="Save each clip's transcript" description="A .txt of everything said in the clip, kept next to the SRT and VTT for search, titles and descriptions." />
        )}
      </Advanced>
    </SettingsSection>
  );
}

// ------------------------------------------------------------------------------------------------ cuts
export function CutsSection({ settings, save, editable }: SectionProps) {
  const c = settings.clips;
  const set = (patch: Partial<ClipSettings>) => save("clips", patch);
  return (
    <SettingsSection id="clips" title="Clips and cuts" description="How many Shorts, how long, and what is cut out. You can override them per video in Brain Chat, e.g. “make 3 clips under 30 seconds”.">
      <Row className="space-y-4">
        <NumberField label="Clips per video" value={c.default_count} min={1} max={30} disabled={!editable} onCommit={(v) => set({ default_count: v })} />
        <Field label="Clip length" hint={(c.length_mode ?? "auto") === "auto" ? "each clip is the whole engaging part, up to 3 minutes on YouTube (90 s on Instagram)" : undefined} group>
          <Chips value={[c.length_mode ?? "auto"]} disabled={!editable}
            onChange={(v) => v.length && set({ length_mode: v[v.length - 1] as ClipSettings["length_mode"] })} options={[
              { value: "auto", label: "Auto — the whole moment" }, { value: "20", label: "~20 s" }, { value: "30", label: "~30 s" },
              { value: "45", label: "~45 s" }, { value: "60", label: "~60 s" }, { value: "custom", label: "Custom" }]} />
        </Field>
        {c.length_mode === "custom" && (
          <div className="grid gap-4 sm:grid-cols-2">
            <NumberField label="Shortest" value={c.min_seconds} min={3} max={180} suffix="sec" disabled={!editable} onCommit={(v) => set({ min_seconds: v })} />
            <NumberField label="Longest" value={c.max_seconds} min={5} max={900} suffix="sec" disabled={!editable} onCommit={(v) => set({ max_seconds: v })} />
          </div>
        )}
      </Row>
      <Row>
        <Field label="Formats" group>
          <Chips value={c.aspects} disabled={!editable} onChange={(aspects) => aspects.length && set({ aspects })} options={[
            { value: "9:16", label: "Vertical 9:16" }, { value: "1:1", label: "Square 1:1" }, { value: "16:9", label: "Landscape 16:9" }]} />
        </Field>
      </Row>
      <Row className="space-y-4">
        <Toggle checked={c.remove_silences} disabled={!editable} onChange={(v) => set({ remove_silences: v })}
          label="Cut long pauses" description="Removes dead air but keeps natural breathing room. Every cut is checked on the audio, so no word is clipped." />
        <Toggle checked={c.remove_filler_words} disabled={!editable} onChange={(v) => set({ remove_filler_words: v })}
          label="Cut “um” and “uh”" description="Removes hesitation sounds (English, Hindi, Urdu) and keeps them out of the captions." />
        <Toggle checked={c.remove_retakes ?? false} disabled={!editable} onChange={(v) => set({ remove_retakes: v })}
          label="Cut failed tries" description="When a sentence is said again because the first try went wrong, only the last one stays." />
        <Toggle checked={c.punch_in_zoom} disabled={!editable} onChange={(v) => set({ punch_in_zoom: v })}
          label="Zoom a little on every cut" description="A gentle punch-in hides jump cuts and keeps the picture alive." />
        {settings.shorts && (
          <Toggle checked={settings.shorts.complete_moments ?? true} disabled={!editable} onChange={(v) => save("shorts", { complete_moments: v })}
            label="End when the moment is over" description="A clip doesn’t stop mid-scene: it keeps the punchline’s laugh, the answer, or the landing after a jump (a few seconds more, within the longest length)." />
        )}
      </Row>
      <Advanced>
        {c.remove_silences && (
          <NumberField label="Cut pauses longer than" value={c.min_silence_to_cut_s} min={0.2} max={5} step={0.1} suffix="sec" disabled={!editable} onCommit={(v) => set({ min_silence_to_cut_s: v })} />
        )}
        <NumberField label="Shortest piece between cuts" value={c.min_piece_s ?? 0.8} min={0.3} max={3} step={0.1} suffix="sec" disabled={!editable}
          onCommit={(v) => set({ min_piece_s: v })} />
        <Toggle checked={c.learn_from_ratings ?? true} disabled={!editable} onChange={(v) => set({ learn_from_ratings: v })}
          label="Learn from my 👍 / 👎" description="New clips are picked with what you liked and disliked before. See what was learned in the Learning Center." />
        <Toggle checked={c.adapt_to_habits ?? true} disabled={!editable} onChange={(v) => set({ adapt_to_habits: v })}
          label="Adapt to how I work" description="CLIPFORGE learns from what you do — the caption and editing styles you keep picking, how you trim clips, when you post — and makes it the default. Brain Chat and Claude know it too. See and forget it in the Learning Center." />
      </Advanced>
    </SettingsSection>
  );
}

// ------------------------------------------------------------------------------------------------ picture & sound
export function PictureSoundSection({ settings, save, editable, hardwareNote }: SectionProps & { hardwareNote?: React.ReactNode }) {
  const c = settings.clips;
  const set = (patch: Partial<ClipSettings>) => save("clips", patch);
  return (
    <SettingsSection id="picture" title="Icons, transitions and picture"
      description="Every Short is framed on the speaker and sharpened. Icons and transitions follow the editing style unless you choose here.">
      <Row className="space-y-4">
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Transitions" hint="only where a clip skips ahead">
            <Select value={c.transitions ?? "auto"} onChange={(v) => set({ transitions: v as ClipSettings["transitions"] })} options={[
              { value: "auto", label: "Auto — the editing style's" }, { value: "flash", label: "White flash" },
              { value: "dip", label: "Quick dip to black" }, { value: "blur", label: "Soft blur" }, { value: "paparazzi", label: "Camera flashes" }, { value: "off", label: "Off — plain cuts" }]} />
          </Field>
        </div>
        <Field label="Keyword icons" hint="motion graphics that explain what is said">
          <Select value={c.keyword_icons ?? "auto"} onChange={(v) => set({ keyword_icons: v as ClipSettings["keyword_icons"] })} options={[
            { value: "auto", label: "Auto — when the editing style uses them" },
            { value: "on", label: "Always — 💰 for money, ⏰ for time, 💡 for an idea … above the captions" },
            { value: "off", label: "Off" }]} />
        </Field>
        <Toggle checked={c.sound_leads ?? true} disabled={!editable} onChange={(v) => set({ sound_leads: v })}
          label="Sound before the picture (J-cut)" description="Where a clip jumps, the next sentence is heard a moment before it is seen, as editors do it. Only over silence, so lips never move without a voice." />
        <Toggle checked={c.screen_focus ?? true} disabled={!editable} onChange={(v) => set({ screen_focus: v })}
          label="Follow the action on screens" description="Screen recordings and slides: the whole screen first, then a close view of the part that changes. Off: the whole screen all the time." />
        <Toggle checked={c.progress_bar ?? true} disabled={!editable} onChange={(v) => set({ progress_bar: v })}
          label="Progress bar" description="A thin bar in your accent colour along the top that fills as the Short plays. Some styles turn it off." />
        <Toggle checked={c.color_boost ?? false} disabled={!editable} onChange={(v) => set({ color_boost: v })}
          label="Colour boost" description="A light lift of contrast and colour, so a flat or grey video looks fresher on the phone. Off keeps the source's own colours." />
      </Row>
      <Advanced>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Framing" hint="square videos and close-ups in 9:16">
            <Select value={c.framing ?? "auto"} onChange={(v) => set({ framing: v as ClipSettings["framing"] })} options={[
              { value: "auto", label: "Auto — square videos and close-ups get a wider window" },
              { value: "fill", label: "Fill the screen (crop)" },
              { value: "fit", label: "Whole frame over a blurred background" }]} />
          </Field>
          <Field label="Frame rate" hint="the platforms play at most 60 fps">
            <Select value={c.output_fps ?? "source"} onChange={(v) => set({ output_fps: v as ClipSettings["output_fps"] })} options={[
              { value: "source", label: "Same as the video (up to 60 fps)" }, { value: "30", label: "30 fps" },
              { value: "60", label: "60 fps — smoothest on phones" },
              { value: "90", label: "90 fps — for your own screens; uploads get a 60 fps copy" }]} />
          </Field>
        </div>
        {(c.output_fps === "60" || c.output_fps === "90") && (
          <Toggle checked={c.frame_interpolation === "motion"} disabled={!editable} onChange={(v) => set({ frame_interpolation: v ? "motion" : "off" })}
            label="Create in-between frames" description="New frames are made from the motion. Much slower to render, and fast movement can smear." />
        )}
        <Toggle checked={c.watch_video ?? true} disabled={!editable} onChange={(v) => set({ watch_video: v })}
          label="Look at each clip before editing it" description="A connected AI model that can see gets six small pictures of the clip and tells what it shows and its mood; the edit follows (nothing playful on a sad moment, no drawings over a busy picture). Without such a model the clip is only measured, as before." />
        <Toggle checked={(c.render_quality ?? "best") === "best"} disabled={!editable} onChange={(v) => set({ render_quality: v ? "best" : "balanced" })}
          label="Best picture quality" description="Encodes more carefully on the processor: sharper, a little slower. No effect when the graphics card encodes." />
        <Toggle checked={(c.edit_copy_max ?? 1080) === 1440} disabled={!editable} onChange={(v) => set({ edit_copy_max: v ? 1440 : 1080 })}
          label="Sharper Shorts from 1440p and 4K videos" description="Works from a 1440p copy instead of 1080p: more detail, but slower and more memory." />
        <Toggle checked={c.use_gpu ?? true} disabled={!editable} onChange={(v) => set({ use_gpu: v })}
          label="Use the graphics card" description="Faster when your PC has a graphics card that works for video (NVIDIA, Intel or AMD) or speech (NVIDIA). Tested first; the processor takes over if anything goes wrong." />
        {hardwareNote}
        <Toggle checked={c.batched_speech ?? false} disabled={!editable} onChange={(v) => set({ batched_speech: v })}
          label="Faster speech recognition (test)" description="About twice as fast on Urdu but with more mistakes there; on English as accurate but hardly faster." />
      </Advanced>
    </SettingsSection>
  );
}

// ------------------------------------------------------------------------------------------------ font motion
const MOTIONS: { value: NonNullable<ClipSettings["caption_animation"]>; label: string; description: string }[] = [
  { value: "style", label: "Style's motion", description: "Whatever the editing style uses." },
  { value: "signature", label: "Pop", description: "A bold line pops in; the spoken word pops and turns your colour." },
  { value: "smooth", label: "Smooth (Apple)", description: "Each word fades in from a soft blur: calm and clean." },
  { value: "rise", label: "Rise", description: "Each word rises up out of the line as it is said." },
  { value: "word_pop", label: "Word by word", description: "Words appear one at a time, each with a quick pop." },
  { value: "karaoke_fill", label: "Karaoke", description: "Words fill with colour exactly as they are spoken." },
  { value: "kinetic", label: "Kinetic", description: "Big phrases; the strongest words pop larger." },
  { value: "highlight", label: "Highlighter", description: "Key words get a highlighter-pen marker." },
  { value: "bold_pop", label: "Bold pop", description: "Chunky words; the spoken one grows and changes colour." },
  { value: "boxed", label: "Boxed", description: "Text on a solid band, readable on anything." },
  { value: "bounce", label: "Bounce", description: "The spoken word drops in big and bounces into place." },
  { value: "typewriter", label: "Typewriter", description: "Each word types itself out, letter by letter." },
  { value: "one_word", label: "One word", description: "One huge word at a time, punched in as it is said." },
  { value: "hollow", label: "Hollow fill", description: "Outlined words fill with colour as they are spoken." },
  { value: "word_box", label: "Word box", description: "A rounded colour box jumps from word to word with the voice." },
  { value: "lyrics", label: "Lyrics", description: "The whole line waits dimmed; words light up as they are said." },
  { value: "glow_word", label: "Glow", description: "The spoken word glows in your colour." },
  { value: "flip", label: "Flip", description: "Each word turns into place like a card." },
  { value: "zoom_line", label: "Zoom in", description: "Short lines rush in and settle." },
  { value: "stack", label: "Stack", description: "Words build up on their own lines around one huge word." },
  { value: "sticker", label: "Sticker", description: "Cut-out words stuck on a little crooked." },
  { value: "wave", label: "Wave", description: "A wave runs through the letters of the spoken word." },
  { value: "decode", label: "Decode", description: "Letters scramble like a code and lock into the word." },
  { value: "shine", label: "Shine", description: "A light runs through the spoken word, letter by letter." },
  { value: "roll", label: "Roll", description: "One word at a time rolls into place, like a counter wheel." },
  { value: "focus", label: "Focus", description: "Only the spoken word is sharp." },
  { value: "bubble", label: "Bubble", description: "The line sits in a round speech bubble." },
  { value: "glass", label: "Glass", description: "The line sits on a clear pane of glass." },
  { value: "editorial", label: "Editorial", description: "Quiet lines like a magazine; the key word is set in colour." },
];

export function FontMotionSection({ settings, save, editable }: SectionProps) {
  const c = settings.clips;
  const value = c.caption_animation ?? "style";
  return (
    <SettingsSection id="motion" title="Font motion" description="How the words move on screen as they are said.">
      <Row>
        <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3" role="radiogroup" aria-label="Font motion">
          {MOTIONS.map((m) => (
            <button key={m.value} role="radio" aria-checked={value === m.value} disabled={!editable}
              onClick={() => save("clips", { caption_animation: m.value })}
              className={clsx("flex flex-col overflow-hidden rounded-xl border text-left transition-colors disabled:cursor-not-allowed disabled:opacity-60",
                value === m.value ? "border-primary bg-primary-soft" : "border-border hover:bg-surface-2")}>
              {m.value !== "style" && <CaptionLook name={`motion-${m.value}`} alt="" className="!aspect-[16/7]" />}
              <span className="block p-3">
                <span className={clsx("block text-[13px] font-semibold", value === m.value && "text-primary")}>{m.label}</span>
                <span className="mt-0.5 block text-[12px] text-muted">{m.description}</span>
              </span>
            </button>
          ))}
        </div>
      </Row>
    </SettingsSection>
  );
}

// ------------------------------------------------------------------------------------------------ background effects
export function BackgroundSection({ settings, save, editable }: SectionProps) {
  const c = settings.clips;
  const set = (patch: Partial<ClipSettings>) => save("clips", patch);
  const opts = [{ value: "auto", label: "Auto — when the editing style uses it" }, { value: "on", label: "Always" }, { value: "off", label: "Off" }];
  const colour = c.behind_text_color ?? "auto";
  return (
    <SettingsSection id="background" title="Camera and background"
      description="How the camera moves, and effects that sit behind the speaker or under the captions. The speaker always stays whole, sharp and in front.">
      <Row className="space-y-4">
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Words behind the speaker" hint="huge key words, the person cut out in front">
            <Select value={c.text_behind ?? "auto"} onChange={(v) => set({ text_behind: v as ClipSettings["text_behind"] })} options={opts} />
          </Field>
          <Field label="Their colour" hint={colour === "auto" ? "picked against the background" : undefined}>
            {(id) => (
              <div className="flex items-center gap-2">
                <input id={id} type="color" value={colour === "auto" ? "#FFFFFF" : colour} disabled={!editable}
                  onChange={(e) => set({ behind_text_color: e.target.value.toUpperCase() })}
                  className="h-10 w-14 cursor-pointer rounded-lg border border-border bg-surface p-1 disabled:opacity-60" />
                {colour !== "auto"
                  ? <button className="text-[12px] text-muted underline-offset-2 hover:underline" disabled={!editable} onClick={() => set({ behind_text_color: "auto" })}>Auto colour</button>
                  : <span className="text-[12px] text-faint">Auto: white on dark, black on light</span>}
              </div>
            )}
          </Field>
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Camera" hint="how the frame moves between cuts">
            <Select value={c.camera_moves ?? "auto"} onChange={(v) => set({ camera_moves: v as ClipSettings["camera_moves"] })} options={[
              { value: "auto", label: "Auto — the editing style's" },
              { value: "podcast", label: "Podcast — eases slowly in on the speaker, resets on cuts" },
              { value: "still", label: "Still — holds the frame (zooms only on cuts and key lines)" }]} />
          </Field>
          <Field label="Focus moments" hint="the background changes, the speaker stays as they are">
            <Select value={c.focus_blur ?? "auto"} onChange={(v) => set({ focus_blur: v as ClipSettings["focus_blur"] })} options={opts} />
          </Field>
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Background mood" hint="what the background does in those moments">
            <Select value={c.focus_look ?? "auto"} onChange={(v) => set({ focus_look: v as ClipSettings["focus_look"] })} options={[
              { value: "auto", label: "Auto — blur, or grey on an emotional story" }, { value: "blur", label: "Blur (portrait)" },
              { value: "mono", label: "Black & white world, speaker in colour" }, { value: "dim", label: "Dim — a spotlight on the speaker" },
              { value: "dream", label: "Dreamy — soft glow" }, { value: "warm", label: "Warm" }, { value: "cool", label: "Cool" }]} />
          </Field>
          <Field label="When">
            <Select value={c.focus_span ?? "moments"} onChange={(v) => set({ focus_span: v as ClipSettings["focus_span"] })} options={[
              { value: "moments", label: "On the strongest lines (a couple a clip)" }, { value: "whole", label: "The whole clip" }]} />
          </Field>
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Soft blur at the bottom" hint="draws the eye up to the speaker">
            <Select value={c.bottom_blur ?? "auto"} onChange={(v) => set({ bottom_blur: v as ClipSettings["bottom_blur"] })} options={opts} />
          </Field>
          <Field label="Dark fade at the bottom" hint="captions read on any footage">
            <Select value={c.bottom_fade ?? "auto"} onChange={(v) => set({ bottom_fade: v as ClipSettings["bottom_fade"] })} options={opts} />
          </Field>
        </div>
      </Row>
    </SettingsSection>
  );
}

// ------------------------------------------------------------------------------------------------ animations
type AnimationKind = NonNullable<ClipSettings["animation_kinds"]>[number];
const ANIMATIONS: { key: AnimationKind; label: string; when: string; preview: string }[] = [
  { key: "counter", label: "Number counter", when: "“10,000”, “$500”, “73%” count up (a % also fills a bar)", preview: "counter" },
  { key: "check", label: "Tick", when: "draws itself in on “right”, “works”, “exactly”", preview: "check" },
  { key: "cross", label: "Cross", when: "on “wrong”, “never”, “mistake”, “myth”", preview: "cross" },
  { key: "arrow_up", label: "Arrow up", when: "rises on “grow”, “double”, “boost”", preview: "arrow_up" },
  { key: "arrow_down", label: "Arrow down", when: "drops on “lose”, “dropped”, “fell”", preview: "arrow_down" },
  { key: "step", label: "Step badge", when: "a numbered badge on “first”, “step two”, “number three”", preview: "step" },
  { key: "burst", label: "Burst", when: "lines burst out on “boom”, “insane”, “huge”", preview: "burst" },
];
const ALL_ANIMATIONS = ANIMATIONS.map((a) => a.key);

export function AnimationsSection({ settings, save, editable }: SectionProps) {
  const c = settings.clips;
  const set = (patch: Partial<ClipSettings>) => save("clips", patch);
  const mode = c.animations ?? "auto";
  const kinds = c.animation_kinds ?? ALL_ANIMATIONS;
  const toggle = (k: AnimationKind) => {
    const next = kinds.includes(k) ? kinds.filter((x) => x !== k) : [...kinds, k];
    if (next.length) set({ animation_kinds: next });
  };
  return (
    <SettingsSection id="animations" title="Animations"
      description="Small 2D motion graphics that follow what is said: a number counts up, a tick draws itself in, an arrow rises. A few per clip on the lines that matter, never two at once, just above the captions.">
      <Row>
        <Field label="How many" group>
          <Chips value={[mode]} disabled={!editable} onChange={(v) => v.length && set({ animations: v[v.length - 1] as ClipSettings["animations"] })} options={[
            { value: "auto", label: "Auto (up to 3)" }, { value: "more", label: "More (up to 6)" }, { value: "off", label: "Off" }]} />
        </Field>
      </Row>
      <Row>
        <Field label="Explainer cards (generated B-roll)" hint="a 2-second cut-away: the frame blurs, a big icon of what is said pops in with the word; the voice keeps playing">
          <Select value={c.explainer_cards ?? "auto"} onChange={(v) => set({ explainer_cards: v as ClipSettings["explainer_cards"] })} options={[
            { value: "auto", label: "Auto — when the editing style uses them (Bold Creator, Documentary, Podcast Cinema …)" },
            { value: "on", label: "Always — up to two a clip" }, { value: "off", label: "Off" }]} />
        </Field>
      </Row>
      {mode !== "off" && (
        <Row>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {ANIMATIONS.map((a) => {
              const on = kinds.includes(a.key);
              return (
                <button key={a.key} type="button" disabled={!editable} onClick={() => toggle(a.key)} aria-pressed={on}
                  className={clsx("group overflow-hidden rounded-xl border text-left transition-all",
                    on ? "border-primary ring-2 ring-primary/30" : "border-border opacity-70 hover:opacity-100")}>
                  <div className="relative">
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img src={`/anim-previews/${a.preview}.webp`} alt="" className="aspect-[360/253] w-full object-cover" />
                    {on && <span className="absolute right-2 top-2 grid h-6 w-6 place-items-center rounded-full bg-primary text-white"><Check className="h-3.5 w-3.5" /></span>}
                  </div>
                  <div className="space-y-0.5 p-3">
                    <div className="text-[13px] font-semibold">{a.label}</div>
                    <div className="text-[12px] leading-snug text-muted">{a.when}</div>
                  </div>
                </button>
              );
            })}
          </div>
        </Row>
      )}
    </SettingsSection>
  );
}

// ------------------------------------------------------------------------------------------------ sound
type Sound = { name: string; used_for: string };
const SFX_LEVELS: { value: NonNullable<ClipSettings["sound_effects"]>; label: string; description: string }[] = [
  { value: "auto", label: "Auto", description: "What the editing style uses." },
  { value: "full", label: "Full", description: "Transitions, the hook, numbers, questions, strong words." },
  { value: "soft", label: "Soft", description: "Transitions, the hook text and numbers only." },
  { value: "transitions", label: "Transitions only", description: "Just a whoosh where the clip jumps." },
  { value: "off", label: "Off", description: "No sound effects." },
];

/** 0.7.30: Sound — the voice, the sound effects (each can be played), the music and the loudness. */
export function SoundSection({ settings, save, editable }: SectionProps) {
  const c = settings.clips;
  const set = (patch: Partial<ClipSettings>) => save("clips", patch);
  const { data } = useResource<{ sounds: Sound[] }>("/settings/sounds");
  const [playing, setPlaying] = useState<string | null>(null);
  const audio = useRef<HTMLAudioElement | null>(null);
  const level = c.sound_effects ?? "auto";
  function play(name: string) {
    audio.current?.pause();
    const a = new Audio(`/api/settings/sounds/${name}`);
    a.volume = Math.min(1, Math.pow(10, ((c.sfx_volume_db ?? -16) + 16) / 20));
    a.onended = () => setPlaying(null);
    audio.current = a;
    setPlaying(name);
    a.play().catch(() => setPlaying(null));
  }
  return (
    <SettingsSection id="sound" title="Sound"
      description="The voice is cleaned up and evened out, sound effects land on the moments that matter, and every Short ends at phone loudness.">
      <Row className="space-y-4">
        <Field label="Sound effects" group>
          <div className="grid gap-2 sm:grid-cols-3 lg:grid-cols-5" role="radiogroup" aria-label="Sound effects">
            {SFX_LEVELS.map((l) => (
              <button key={l.value} type="button" role="radio" aria-checked={level === l.value} disabled={!editable}
                onClick={() => set({ sound_effects: l.value })}
                className={clsx("rounded-xl border p-3 text-left transition-all", level === l.value ? "border-primary bg-primary-soft ring-2 ring-primary/30" : "border-border hover:border-primary/40")}>
                <div className="text-[13px] font-semibold">{l.label}</div>
                <div className="mt-0.5 text-[12px] leading-snug text-muted">{l.description}</div>
              </button>
            ))}
          </div>
        </Field>
        {level !== "off" && data?.sounds && (
          <Field label="Hear them" hint="the built-in sounds and where each is used" group>
            <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
              {data.sounds.map((snd) => (
                <button key={snd.name} type="button" onClick={() => play(snd.name)}
                  className={clsx("flex items-center gap-3 rounded-xl border px-3 py-2 text-left transition-colors", playing === snd.name ? "border-primary bg-primary-soft" : "border-border hover:bg-surface-2")}>
                  <span className={clsx("grid size-8 shrink-0 place-items-center rounded-full", playing === snd.name ? "bg-primary text-white" : "bg-surface-2 text-text")}>
                    <Volume2 className="size-4" />
                  </span>
                  <span className="min-w-0">
                    <span className="block text-[13px] font-semibold capitalize">{snd.name}</span>
                    <span className="block truncate text-[12px] text-muted">{snd.used_for}</span>
                  </span>
                </button>
              ))}
            </div>
          </Field>
        )}
        {level !== "off" && (
          <NumberField label="Sound effects volume" value={c.sfx_volume_db ?? -16} min={-30} max={-6} step={1} suffix="dB" disabled={!editable} onCommit={(v) => set({ sfx_volume_db: v })} />
        )}
        <OwnSounds sounds={data?.sounds ?? []} editable={editable} />
      </Row>
      <Row className="space-y-4">
        <Toggle checked={c.voice_cleanup ?? true} disabled={!editable} onChange={(v) => set({ voice_cleanup: v })}
          label="Clean up the voice" description="Removes rumble and gently lowers steady background noise (fans, hum, room tone)." />
        <Toggle checked={c.voice_leveling ?? true} disabled={!editable} onChange={(v) => set({ voice_leveling: v })}
          label="Even out the voice" description="Quiet and loud moments are brought closer, so every word is heard on a phone speaker." />
        <MusicChoice value={c.music ?? "off"} library={false} onChange={(v) => set({ music: v })} />
        <p className="text-[12px] text-muted">This music is made on this computer for each clip. Nobody else owns it, so no platform can claim it. It gets quieter under the voice.</p>
        <Toggle checked={c.use_licensed_music} disabled={!editable} onChange={(v) => set({ use_licensed_music: v })}
          label="Background music from my library" description="Only tracks you uploaded and confirmed you hold the rights to. The music ducks under the voice." />
        {c.use_licensed_music && (
          <NumberField label="Music volume" value={c.music_volume_db} min={-40} max={-6} step={1} suffix="dB" disabled={!editable} onCommit={(v) => set({ music_volume_db: v })} />
        )}
      </Row>
      <Advanced>
        <NumberField label="Loudness" value={c.loudness_lufs} min={-30} max={-8} step={0.5} suffix="LUFS" disabled={!editable} onCommit={(v) => set({ loudness_lufs: v })} />
        <p className="text-[12px] text-muted">−14 LUFS is what YouTube, Instagram and TikTok play at; louder gets turned down, quieter sounds weak.</p>
      </Advanced>
    </SettingsSection>
  );
}

// ------------------------------------------------------------------------------------------------ colour
type Look = NonNullable<ClipSettings["color_look"]>;
const LOOK_CARDS: { key: Look; label: string; hint: string }[] = [
  { key: "auto", label: "Auto", hint: "the editing style's look" }, { key: "none", label: "None", hint: "corrected only" },
  { key: "cinematic", label: "Cinematic", hint: "teal shadows, warm skin" }, { key: "warm", label: "Warm", hint: "golden, friendly" },
  { key: "cool", label: "Cool", hint: "clean, techy" }, { key: "moody", label: "Moody", hint: "deeper, quieter colours" },
  { key: "vivid", label: "Vivid", hint: "punchy, energetic" }, { key: "film", label: "Film", hint: "soft contrast, filmic" },
  { key: "bw", label: "Black & white", hint: "timeless" }, { key: "vintage", label: "Vintage", hint: "faded, nostalgic" },
];

function Slider({ label, value, onChange, disabled }: { label: string; value: number; onChange: (v: number) => void; disabled?: boolean }) {
  const [v, setV] = useState(value);
  return (
    <label className="block">
      <span className="flex justify-between text-[13px] font-medium"><span>{label}</span><span className="tabular-nums text-muted">{v > 0 ? "+" : ""}{Math.round(v * 100)}</span></span>
      <input type="range" min={-100} max={100} step={5} value={Math.round(v * 100)} disabled={disabled}
        onChange={(e) => setV(Number(e.target.value) / 100)} onPointerUp={() => onChange(v)} onKeyUp={() => onChange(v)}
        className="mt-1 w-full accent-[var(--primary)]" />
    </label>
  );
}

/** 0.7.50: Colour — correction measured on each clip, a creative look or your own LUT, and sliders. */
export function ColorSection({ settings, save, editable }: SectionProps) {
  const c = settings.clips;
  const set = (patch: Partial<ClipSettings>) => save("clips", patch);
  const { data: library } = useResource<{ id: string; kind: string; title: string }[]>("/library");
  const luts = (library ?? []).filter((i) => i.kind === "lut");
  const look = c.color_look ?? "auto";
  return (
    <SettingsSection id="color" title="Colour"
      description="Like a colourist: first the picture is corrected (only what it needs, measured on each clip), then a look is laid on top.">
      <Row className="space-y-4">
        <Toggle checked={c.color_correct ?? true} disabled={!editable} onChange={(v) => set({ color_correct: v })}
          label="Auto correct" description="Fixes exposure, black and white points, a colour cast, dark badly lit scenes and flat or over-strong colours — each only when the clip needs it, and only part of the way." />
        <Toggle checked={c.color_per_shot ?? true} disabled={!editable || !(c.color_correct ?? true)} onChange={(v) => set({ color_per_shot: v })}
          label="Correct every shot on its own" description="A clip that changes between cameras or places gets a correction for each; the same camera always gets the same one. Off: one correction for the whole clip." />
        <Toggle checked={c.auto_sharpen ?? true} disabled={!editable} onChange={(v) => set({ auto_sharpen: v })}
          label="Sharpen soft pictures" description="A gentle sharpen when a clip is soft (out of focus or heavily compressed); sharp clips are left alone." />
      </Row>
      <Row>
        <Field label="Look" group>
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-5">
            {LOOK_CARDS.map((l) => (
              <button key={l.key} type="button" disabled={!editable || !!c.color_lut} onClick={() => set({ color_look: l.key })} aria-pressed={look === l.key}
                className={clsx("overflow-hidden rounded-xl border text-left transition-all disabled:opacity-50", look === l.key ? "border-primary ring-2 ring-primary/30" : "border-border hover:border-primary/40")}>
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={`/color-previews/${l.key === "auto" ? "cinematic" : l.key}.webp`} alt="" className="aspect-[4/5] w-full object-cover object-top" />
                <div className="p-2"><div className="text-[12px] font-semibold">{l.label}</div><div className="text-[11px] text-muted">{l.hint}</div></div>
              </button>
            ))}
          </div>
        </Field>
      </Row>
      <Row className="space-y-4">
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label={`Look strength: ${Math.round((c.color_look_strength ?? 0.6) * 100)} %`}>
            {(id) => (
              <input id={id} type="range" min={0} max={100} step={5} defaultValue={Math.round((c.color_look_strength ?? 0.6) * 100)} disabled={!editable}
                onPointerUp={(e) => set({ color_look_strength: Number((e.target as HTMLInputElement).value) / 100 })}
                onKeyUp={(e) => set({ color_look_strength: Number((e.target as HTMLInputElement).value) / 100 })}
                className="mt-2 w-full accent-[var(--primary)]" />
            )}
          </Field>
          <Field label="Your LUT" hint={luts.length ? "replaces the look" : "add .cube files in Settings → Media library"}>
            <Select value={c.color_lut ?? ""} onChange={(v) => set({ color_lut: v })} options={[{ value: "", label: "None" }, ...luts.map((l) => ({ value: l.id, label: l.title || "LUT" }))]} />
          </Field>
        </div>
      </Row>
      <Advanced>
        <div className="grid gap-4 sm:grid-cols-2">
          <Slider label="Exposure" value={c.color_exposure ?? 0} disabled={!editable} onChange={(v) => set({ color_exposure: v })} />
          <Slider label="Contrast" value={c.color_contrast ?? 0} disabled={!editable} onChange={(v) => set({ color_contrast: v })} />
          <Slider label="Saturation" value={c.color_saturation ?? 0} disabled={!editable} onChange={(v) => set({ color_saturation: v })} />
          <Slider label="Temperature (warm ← → cool)" value={c.color_temperature ?? 0} disabled={!editable} onChange={(v) => set({ color_temperature: v })} />
          <Slider label="Tint (green ← → magenta)" value={c.color_tint ?? 0} disabled={!editable} onChange={(v) => set({ color_tint: v })} />
        </div>
      </Advanced>
    </SettingsSection>
  );
}
