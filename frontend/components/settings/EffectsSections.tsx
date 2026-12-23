"use client";

import clsx from "clsx";
import { Check, Plus } from "lucide-react";
import { useState } from "react";
import { Button, Field, Select, Toggle } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { useResource } from "@/lib/hooks";
import type { ClipSettings, LibraryItem } from "@/lib/types";
import { AddToLibrary } from "./LibrarySection";
import { Chips, Row, SettingsSection, type SectionProps } from "./shared";

/** 0.8.2: memes, camera moments, animated scenes, a new background and decoration. Every picture is a real frame made by CLIPFORGE. */

type Option<T extends string = string> = { value: T; label: string; hint?: string };
type KeysOf<K extends keyof ClipSettings> = Exclude<NonNullable<ClipSettings[K]>, "auto" | "off">;

export const REACTION_LOOKS: Option<KeysOf<"reaction_look">>[] = [
  { value: "shock", label: "Shock zoom", hint: "a flash, a snap zoom on the eyes, a boom" },
  { value: "dramatic", label: "Black and white", hint: "cinema bars, a slow push to the eyes" },
  { value: "manga", label: "Comic speed lines", hint: "lines rush in around the face" },
  { value: "glitch", label: "Glitch", hint: "the colours split and jump" },
  { value: "blackout", label: "Black screen", hint: "only the word is left" },
  { value: "alarm", label: "Red alarm", hint: "a red light around the edge" },
];
export const AIR: Option<KeysOf<"decoration">>[] = [
  { value: "dust", label: "Dust", hint: "specks drifting in the light" }, { value: "light_leak", label: "Light leaks", hint: "warm light across the picture" },
  { value: "film", label: "Old film", hint: "grain and scratches" }, { value: "bokeh", label: "Bokeh", hint: "big soft lights" },
  { value: "snow", label: "Snow", hint: "gentle snowfall" }, { value: "sparks", label: "Sparks", hint: "glowing embers rise" },
  { value: "vhs", label: "VHS tape", hint: "scan lines, a tracking stripe" },
];
export const FRAMES: Option<KeysOf<"frame">>[] = [
  { value: "rounded", label: "Rounded", hint: "soft corners on black" }, { value: "photo", label: "Photo", hint: "a white border" },
  { value: "neon", label: "Neon", hint: "a glowing edge in your accent colour" }, { value: "film_strip", label: "Film strip", hint: "holes along the sides" },
  { value: "camcorder", label: "Camcorder", hint: "REC and corner marks" }, { value: "cinema", label: "Cinema bars", hint: "black above and below" },
];
export const BACKGROUNDS: Option[] = [
  { value: "blur", label: "Your own, blurred" }, { value: "grey", label: "Your own, black and white" }, { value: "studio", label: "Podcast studio" },
  { value: "library", label: "Library" }, { value: "office", label: "Bright office" }, { value: "newsroom", label: "News studio" }, { value: "brick", label: "Brick wall" },
  { value: "spotlight", label: "Dark spotlight" }, { value: "gold", label: "Gold lights" }, { value: "neon", label: "Neon lights" }, { value: "sunset", label: "Sunset" },
  { value: "space", label: "Space" }, { value: "pastel", label: "Pastel" }, { value: "paper", label: "Notebook" }, { value: "comic", label: "Comic" },
];
type MemeKind = NonNullable<ClipSettings["meme_kinds"]>[number];
const MEME_KINDS: (Option<MemeKind> & { hint: string })[] = [
  { value: "sticker", label: "Stickers", hint: "a big emoji that suits the line drops in beside the head" },
  { value: "alert", label: "Funny alerts", hint: "a phone message, an error box, breaking news" },
  { value: "shades", label: "Boss glasses", hint: "pixel sunglasses land on the eyes and stay there" },
  { value: "confused", label: "Question marks", hint: "float up on “why”, “weird”, “kyun”" },
  { value: "confetti", label: "Confetti", hint: "two cannons on a win" },
  { value: "own", label: "Your own memes", hint: "pop in when one of their tags is said" },
];
const PALETTES: (Option<NonNullable<ClipSettings["scene_palette"]>> & { colours: [string, string] })[] = [
  { value: "auto", label: "A new one each clip", colours: ["#6366f1", "#ec4899"] }, { value: "midnight", label: "Midnight", colours: ["#0B1026", "#27348B"] },
  { value: "candy", label: "Candy", colours: ["#FF4D8D", "#FF9A5A"] }, { value: "ocean", label: "Ocean", colours: ["#04405C", "#0FA3B1"] },
  { value: "paper", label: "Paper", colours: ["#F6F1E4", "#E6DCC3"] }, { value: "forest", label: "Forest", colours: ["#0C2E22", "#2C7A50"] },
  { value: "grape", label: "Grape", colours: ["#2B0F54", "#7B2FBE"] },
  { value: "slate", label: "Slate", colours: ["#0E1013", "#363D46"] },
];
const ONOFF = [{ value: "auto", label: "Auto — when the editing style uses it" }, { value: "on", label: "On" }, { value: "off", label: "Off" }];

/** Picture cards; one or several can be on. */
function Cards({ options, on, onPick, disabled, folder, wide, label }: {
  options: Option[]; on: (v: string) => boolean; onPick: (v: string) => void; disabled?: boolean; folder: string; wide?: boolean; label: string;
}) {
  return (
    <div role="group" aria-label={label} className={clsx("grid gap-2", wide ? "grid-cols-2 sm:grid-cols-3 lg:grid-cols-5" : "grid-cols-3 sm:grid-cols-4 lg:grid-cols-7")}>
      {options.map((o) => (
        <button key={o.value} type="button" disabled={disabled} aria-pressed={on(o.value)} onClick={() => onPick(o.value)}
          className={clsx("flex flex-col overflow-hidden rounded-xl border text-left transition-all disabled:cursor-not-allowed disabled:opacity-60",
            on(o.value) ? "border-primary ring-2 ring-primary/30" : "border-border hover:border-primary/40")}>
          <div className="relative w-full">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={`/fx-previews/${folder}-${o.value}.webp`} alt="" loading="lazy" className={clsx("w-full bg-surface-2 object-cover", wide ? "aspect-video" : "aspect-[9/16]")} />
            {on(o.value) && <span className="absolute right-1.5 top-1.5 grid size-5 place-items-center rounded-full bg-primary text-white"><Check className="size-3" /></span>}
          </div>
          <div className="p-2"><div className="text-[12px] font-semibold">{o.label}</div>{o.hint && <div className="text-[11px] leading-snug text-muted">{o.hint}</div>}</div>
        </button>
      ))}
    </div>
  );
}

const useClips = ({ settings, save }: SectionProps) => ({ c: settings.clips, set: (patch: Partial<ClipSettings>) => save("clips", patch) });

export function MemesSection(props: SectionProps) {
  const { c, set } = useClips(props);
  const { can } = useAuth();
  const { data: library, reload } = useResource<LibraryItem[]>("/library");
  const [adding, setAdding] = useState(false);
  const mine = (library ?? []).filter((i) => i.kind === "meme");
  const mode = c.memes ?? "auto";
  const kinds = c.meme_kinds ?? MEME_KINDS.map((k) => k.value);
  return (
    <SettingsSection id="memes" title="Memes"
      description="Funny things that land on what is said, one at a time, never on the face or the captions. The stickers, jokes and sounds are free to use: made for CLIPFORGE or openly licensed.">
      <Row>
        <Field label="How many" group>
          <Chips value={[mode]} disabled={!props.editable} onChange={(v) => v.length && set({ memes: v[v.length - 1] as ClipSettings["memes"] })} options={[
            { value: "auto", label: "Auto (funny styles only)" }, { value: "on", label: "On (up to 3)" }, { value: "more", label: "More (up to 6)" }, { value: "off", label: "Off" }]} />
        </Field>
      </Row>
      {mode !== "off" && (
        <Row className="space-y-4">
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6" role="group" aria-label="Which memes">
            {MEME_KINDS.map((k) => {
              const on = kinds.includes(k.value);
              return (
                <button key={k.value} type="button" aria-pressed={on} disabled={!props.editable}
                  onClick={() => { const next = on ? kinds.filter((x) => x !== k.value) : [...kinds, k.value]; if (next.length) set({ meme_kinds: next }); }}
                  className={clsx("flex flex-col overflow-hidden rounded-xl border text-left transition-all disabled:cursor-not-allowed",
                    on ? "border-primary ring-2 ring-primary/30" : "border-border opacity-70 hover:opacity-100")}>
                  <div className="relative w-full">
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img src={`/fx-previews/meme-${k.value}.webp`} alt="" loading="lazy" className="aspect-[4/5] w-full bg-surface-2 object-cover object-top" />
                    {on && <span className="absolute right-1.5 top-1.5 grid size-5 place-items-center rounded-full bg-primary text-white"><Check className="size-3" /></span>}
                  </div>
                  <div className="p-2"><div className="text-[12px] font-semibold">{k.label}</div><div className="text-[11px] leading-snug text-muted">{k.hint}</div></div>
                </button>
              );
            })}
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Language of the jokes">
              <Select value={c.meme_language ?? "en"} onChange={(v) => set({ meme_language: v as ClipSettings["meme_language"] })} options={[
                { value: "en", label: "English" }, { value: "roman", label: "Roman Urdu / Hindi" }]} />
            </Field>
            <Toggle checked={c.meme_sounds ?? true} disabled={!props.editable} onChange={(v) => set({ meme_sounds: v })}
              label="Meme sounds" description="A boing, a rimshot, an alert. Quiet when sound effects are off." />
          </div>
        </Row>
      )}
      <Row className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <p className="text-[13px] font-medium">Your own memes</p>
            <p className="text-[12px] text-muted">Pictures, GIFs or short videos you may use. Each one pops in when a word from its tags is said.</p>
          </div>
          {can("editor") && <Button size="sm" variant="secondary" icon={<Plus className="size-3.5" />} onClick={() => setAdding(true)}>Add a meme</Button>}
        </div>
        {mine.length > 0 && (
          <ul className="flex flex-wrap gap-2">
            {mine.map((m) => (
              <li key={m.id} className="rounded-full border border-border px-3 py-1 text-[12px]">
                <span className="font-medium">{m.title}</span><span className="text-muted"> · {m.tags?.length ? m.tags.join(", ") : "said by its name"}</span>
              </li>
            ))}
          </ul>
        )}
        <AddToLibrary open={adding} onClose={() => setAdding(false)} onAdded={reload} only="meme" />
      </Row>
    </SettingsSection>
  );
}

export function MomentsSection(props: SectionProps) {
  const { c, set } = useClips(props);
  const look = c.reaction_look ?? "auto";
  return (
    <SettingsSection id="moments" title="Camera moments and reactions"
      description="The camera finds the speaker's eyes, and a surprised or shocking line looks like one.">
      <Row>
        <div className="grid gap-4 sm:grid-cols-3">
          <Field label="Move to the eyes" hint="and follow them, on lines said straight to the viewer">
            <Select value={c.eye_focus ?? "auto"} onChange={(v) => set({ eye_focus: v as ClipSettings["eye_focus"] })} options={ONOFF} />
          </Field>
          <Field label="Zoom on strong words" hint="in and out, up to five a clip">
            <Select value={c.word_zoom ?? "auto"} onChange={(v) => set({ word_zoom: v as ClipSettings["word_zoom"] })} options={ONOFF} />
          </Field>
          <Field label="Shocked moments" hint="on “wow”, “no way”, “kya?”, up to three a clip">
            <Select value={c.reactions ?? "auto"} onChange={(v) => set({ reactions: v as ClipSettings["reactions"] })} options={ONOFF} />
          </Field>
        </div>
      </Row>
      {(c.reactions ?? "auto") !== "off" && (
        <Row>
          <Field label="How a shocked moment looks" hint={look === "auto" ? "now: chosen by what is said" : "press it again to let CLIPFORGE choose"} group>
            <Cards label="How a shocked moment looks" folder="look" options={REACTION_LOOKS} disabled={!props.editable} on={(v) => look === v}
              onPick={(v) => set({ reaction_look: (look === v ? "auto" : v) as ClipSettings["reaction_look"] })} />
          </Field>
        </Row>
      )}
    </SettingsSection>
  );
}

export function ScenesSection(props: SectionProps) {
  const { c, set } = useClips(props);
  const mode = c.animated_scenes ?? "auto";
  return (
    <SettingsSection id="scenes" title="Animated scenes"
      description="Animation drawn from what is said: numbers count up, percentages fill a ring, years roll by, places get a pin on a globe, charts grow, two cards for “this or that”, checklists, icons and moving type. Nothing is downloaded.">
      <Row className="space-y-4">
        <Field label="Where" group>
          <Chips value={[mode]} disabled={!props.editable} onChange={(v) => v.length && set({ animated_scenes: v[v.length - 1] as ClipSettings["animated_scenes"] })} options={[
            { value: "auto", label: "Auto (what the picture needs)" }, { value: "mix", label: "Up to 4 in a Short" }, { value: "busy", label: "Many" }, { value: "full", label: "The whole Short is animation" }, { value: "off", label: "Off" }]} />
        </Field>
        <Field label="Place" group>
          <Chips value={[c.scene_layout ?? "auto"]} disabled={!props.editable || mode === "full" || mode === "off"} onChange={(v) => v.length && set({ scene_layout: v[v.length - 1] as ClipSettings["scene_layout"] })} options={[
            { value: "auto", label: "Both in turn" }, { value: "share", label: "Above the speaker" }, { value: "full", label: "Over the whole picture" }]} />
        </Field>
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src="/fx-previews/scenes.webp" alt="Six animated scenes: a number, a chart, two cards, a checklist, a question and an icon" loading="lazy" className="w-full rounded-xl" />
        <Field label="Colours" group>
          <div className="flex flex-wrap gap-2" role="radiogroup" aria-label="Colours of the animated scenes">
            {PALETTES.map((p) => {
              const on = (c.scene_palette ?? "auto") === p.value;
              return (
                <button key={p.value} type="button" role="radio" aria-checked={on} disabled={!props.editable} onClick={() => set({ scene_palette: p.value })}
                  className={clsx("flex items-center gap-2 rounded-full border py-1 pl-1 pr-3 text-[12px] font-medium disabled:opacity-60", on ? "border-primary bg-primary-soft text-primary" : "border-border text-muted hover:text-text")}>
                  <span className="size-6 rounded-full border border-border" style={{ background: `linear-gradient(135deg, ${p.colours[0]}, ${p.colours[1]})` }} />{p.label}
                </button>
              );
            })}
          </div>
        </Field>
      </Row>
    </SettingsSection>
  );
}

export function SwapSection(props: SectionProps) {
  const { c, set } = useClips(props);
  const { can } = useAuth();
  const { data: library, reload } = useResource<LibraryItem[]>("/library");
  const [adding, setAdding] = useState(false);
  const mine = (library ?? []).filter((i) => i.kind === "background");
  const now = c.background_swap ?? "off";
  return (
    <SettingsSection id="swap" title="New background"
      description="The speaker is cut out and put in another place. Best with one person, good light and a wall behind them; a clip without a clear person keeps its own background. It makes a Short slower to render.">
      <Row className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <Chips value={now === "off" ? ["off"] : []} disabled={!props.editable} onChange={() => set({ background_swap: "off" })} options={[{ value: "off", label: "Keep the video's own background" }]} />
          {can("editor") && <Button size="sm" variant="secondary" icon={<Plus className="size-3.5" />} onClick={() => setAdding(true)}>Add your background</Button>}
        </div>
        <Cards wide label="Backgrounds" folder="bg" options={BACKGROUNDS} disabled={!props.editable} on={(v) => now === v} onPick={(v) => set({ background_swap: now === v ? "off" : v })} />
        {mine.length > 0 && (
          <Field label="Yours" group>
            <Chips value={[now]} disabled={!props.editable} onChange={(v) => set({ background_swap: v[v.length - 1] ?? "off" })} options={mine.map((m) => ({ value: `custom:${m.id}`, label: m.title }))} />
          </Field>
        )}
        <AddToLibrary open={adding} onClose={() => setAdding(false)} onAdded={reload} only="background" />
      </Row>
    </SettingsSection>
  );
}

export function DecorationSection(props: SectionProps) {
  const { c, set } = useClips(props);
  const air = c.decoration ?? "auto";
  const frame = c.frame ?? "auto";
  const modes = [{ value: "auto", label: "Auto (editing style)" }, { value: "off", label: "None" }];
  return (
    <SettingsSection id="decoration" title="Decoration" description="Something soft in the air over the picture, and a frame around it. The captions stay on top.">
      <Row className="space-y-3">
        <Field label="In the air" group>
          <Chips value={[air]} disabled={!props.editable} onChange={(v) => set({ decoration: (v[v.length - 1] ?? "auto") as ClipSettings["decoration"] })} options={modes} />
        </Field>
        <Cards label="In the air" folder="air" options={AIR} disabled={!props.editable} on={(v) => air === v} onPick={(v) => set({ decoration: (air === v ? "off" : v) as ClipSettings["decoration"] })} />
      </Row>
      <Row className="space-y-3">
        <Field label="Frame" group>
          <Chips value={[frame]} disabled={!props.editable} onChange={(v) => set({ frame: (v[v.length - 1] ?? "auto") as ClipSettings["frame"] })} options={modes} />
        </Field>
        <Cards label="Frame" folder="frame" options={FRAMES} disabled={!props.editable} on={(v) => frame === v} onPick={(v) => set({ frame: (frame === v ? "off" : v) as ClipSettings["frame"] })} />
      </Row>
    </SettingsSection>
  );
}
