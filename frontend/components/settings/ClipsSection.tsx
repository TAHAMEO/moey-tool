"use client";

import { useEffect, useState } from "react";
import { ErrorState, Field, Input, Select, Toggle } from "@/components/ui";
import { useResource } from "@/lib/hooks";
import { CLIP_FORMATS } from "@/lib/formats";
import type { BrandSettings, ClipSettings, HardwareStatus, LibraryItem, ShortsSettings } from "@/lib/types";
import { Chips, NumberField, Row, SettingsSection, type SectionProps } from "./shared";

export const CAPTION_STYLES: { value: ClipSettings["caption_style"]; label: string }[] = [
  { value: "bold_pop", label: "Bold pop — big words, active word highlighted" },
  { value: "karaoke_fill", label: "Karaoke — words fill in as they're spoken" },
  { value: "clean_lower", label: "Clean — understated lower captions" },
  { value: "boxed", label: "Boxed — text on a solid band" },
  { value: "kinetic", label: "Kinetic — big phrase-by-phrase, power words pop" },
  { value: "word_pop", label: "Word pop — words appear one by one as they're spoken" },
  { value: "highlight", label: "Highlighter — key words marked like a highlighter pen" },
];

export function ClipsSection({ settings, save, editable }: SectionProps) {
  const c = settings.clips;
  const set = (patch: Partial<ClipSettings>) => save("clips", patch);
  return (
    <SettingsSection id="clips" title="Clips & editing" description="Defaults for every new video. You can override them in Brain Chat, e.g. “make 3 clips under 30 seconds”.">
      <Row className="grid gap-4 sm:grid-cols-3">
        <NumberField label="Clips per video" value={c.default_count} min={1} max={30} disabled={!editable} onCommit={(v) => set({ default_count: v })} />
        <NumberField label="Shortest" value={c.min_seconds} min={3} max={180} suffix="sec" disabled={!editable} onCommit={(v) => set({ min_seconds: v })} />
        <NumberField label="Longest" value={c.max_seconds} min={5} max={900} suffix="sec" disabled={!editable} onCommit={(v) => set({ max_seconds: v })} />
        <div className="flex flex-wrap items-center gap-1.5 sm:col-span-3" role="group" aria-label="Clip lengths">
          <span className="mr-1 text-[13px] text-muted">Lengths:</span>
          {CLIP_FORMATS.map((f) => {
            const on = c.min_seconds === f.min && c.max_seconds === f.max;
            return (
              <button key={f.id} type="button" title={f.title} aria-pressed={on} disabled={!editable}
                onClick={() => set({ min_seconds: f.min, max_seconds: f.max })}
                className={`rounded-full border px-3 py-1 text-[13px] font-medium transition-colors disabled:opacity-60 ${on ? "border-primary bg-primary-soft text-primary" : "border-border text-muted hover:text-text"}`}>
                {f.label}
              </button>
            );
          })}
        </div>
      </Row>
      <Row className="space-y-4">
        <Toggle checked={c.smarter_clip_finder ?? true} disabled={!editable} onChange={(v) => set({ smarter_clip_finder: v })}
          label="Smarter clip finder" description="Reads Urdu, Hindi and Roman Urdu with their own word lists as well as English, counts a story as a strong opening, and marks down clips that need the screen or are greetings and housekeeping. With the AI review on (Settings → AI), the AI rates the best candidates on hook, making sense alone, payoff, emotion, novelty and quotability. Off: the 0.7 clip finder." />
        <NumberField label="Candidates the AI reviews" value={c.ai_review_candidates ?? 30} min={5} max={60}
          disabled={!editable || c.smarter_clip_finder === false} onCommit={(v) => set({ ai_review_candidates: v })} />
      </Row>
      <Row>
        <Field label="Formats" group>
          <Chips value={c.aspects} disabled={!editable} onChange={(aspects) => aspects.length && set({ aspects })} options={[
            { value: "9:16", label: "Vertical 9:16" }, { value: "1:1", label: "Square 1:1" }, { value: "16:9", label: "Landscape 16:9" }]} />
        </Field>
      </Row>
      <Row className="space-y-4">
        <Field label="Caption style">
          <Select value={c.caption_style} onChange={(v) => set({ caption_style: v as ClipSettings["caption_style"] })} options={CAPTION_STYLES} />
        </Field>
        <Toggle checked={c.burn_captions} disabled={!editable} onChange={(v) => set({ burn_captions: v })}
          label="Burn captions into the video" description="Required for Instagram Reels, which has no separate caption upload." />
        <Field label="Spoken / caption language" hint="codes such as en, ur, hi — or auto to detect the spoken language">
          <Input defaultValue={c.languages.join(", ")} disabled={!editable}
            onBlur={(e) => {
              const langs = e.target.value.split(",").map((l) => l.trim().toLowerCase()).filter(Boolean);
              if (langs.length && langs.join(",") !== c.languages.join(",")) set({ languages: langs });
            }} />
        </Field>
      </Row>
      <Row className="space-y-4">
        <Toggle checked={c.remove_silences} disabled={!editable} onChange={(v) => set({ remove_silences: v })}
          label="Remove dead air" description="Cuts pauses longer than the threshold below, keeping natural breathing room." />
        {c.remove_silences && (
          <NumberField label="Cut pauses longer than" value={c.min_silence_to_cut_s} min={0.2} max={5} step={0.1} suffix="sec" disabled={!editable} onCommit={(v) => set({ min_silence_to_cut_s: v })} />
        )}
        <Toggle checked={c.remove_filler_words} disabled={!editable} onChange={(v) => set({ remove_filler_words: v })}
          label="Cut um and uh" description="Removes single hesitation sounds (English, Hindi, Urdu) found by speech recognition." />
        <Toggle checked={c.cut_discourse_fillers ?? true} disabled={!editable || !c.remove_filler_words} onChange={(v) => set({ cut_discourse_fillers: v })}
          label="Also cut “matlab”, “yaani”, “acha”, “you know”" description="With “Cut um and uh” on: these words are cut too when they are said on their own, between pauses or after a sentence ends. In the middle of a sentence they often carry meaning, so they stay. Off: only um and uh are cut." />
        <Toggle checked={c.refine_cuts ?? true} disabled={!editable} onChange={(v) => set({ refine_cuts: v })}
          label="Check every cut on the audio" description="Each cut is moved off words into real silence, so no word is clipped. A cut with no clean place to land is skipped." />
        <NumberField label="Shortest piece between cuts" value={c.min_piece_s ?? 0.8} min={0.3} max={3} step={0.1} suffix="sec" disabled={!editable}
          onCommit={(v) => set({ min_piece_s: v })} />
        <Toggle checked={c.punch_in_zoom} disabled={!editable} onChange={(v) => set({ punch_in_zoom: v })}
          label="Subtle zoom on cuts" description="A gentle 8 % punch-in hides jump cuts. Never in the first 2 seconds and never on very short pieces." />
        <NumberField label="Loudness target" value={c.loudness_lufs} min={-30} max={-8} step={0.5} suffix="LUFS" disabled={!editable} onCommit={(v) => set({ loudness_lufs: v })} />
      </Row>
      <Row className="space-y-4">
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Frame rate" hint="the platforms play at most 60 fps">
            <Select value={c.output_fps ?? "source"} onChange={(v) => set({ output_fps: v as ClipSettings["output_fps"] })} options={[
              { value: "source", label: "Same as the video (up to 60 fps)" }, { value: "30", label: "30 fps" },
              { value: "60", label: "60 fps — smoothest on phones" },
              { value: "90", label: "90 fps — for your own screens; uploads get a 60 fps copy" }]} />
          </Field>
          <Field label="Framing" hint="square videos and close-ups in 9:16">
            <Select value={c.framing ?? "auto"} onChange={(v) => set({ framing: v as ClipSettings["framing"] })} options={[
              { value: "auto", label: "Auto — square videos and close-ups get a wider window" },
              { value: "fill", label: "Fill the screen (crop)" },
              { value: "fit", label: "Whole frame over a blurred background" }]} />
          </Field>
        </div>
        {(c.output_fps === "60" || c.output_fps === "90") && (
          <Toggle checked={c.frame_interpolation === "motion"} disabled={!editable}
            onChange={(v) => set({ frame_interpolation: v ? "motion" : "off" })}
            label="Create in-between frames" description="Above the video's own frame rate, new frames are made from the motion. Much slower to render, and fast movement can smear. Off: frames are repeated, but zooms and camera moves are still drawn for every frame." />
        )}
      </Row>
      <Row>
        <Toggle checked={c.learn_from_ratings ?? true} disabled={!editable} onChange={(v) => set({ learn_from_ratings: v })}
          label="Learn from my 👍 / 👎" description="New clips are picked with what you liked and disliked before: the kind of moment, the length and the topics. See what was learned in the Learning Center." />
      </Row>
      <Row>
        <Toggle checked={c.use_gpu ?? true} disabled={!editable} onChange={(v) => set({ use_gpu: v })}
          label="Use the graphics card" description="Makes Shorts faster when your PC has a graphics card that works for video (NVIDIA, Intel or AMD) or for speech (NVIDIA). It is tested first, and if anything goes wrong CLIPFORGE uses the processor instead." />
        <HardwareNote on={c.use_gpu ?? true} />
      </Row>
      <Row className="space-y-4">
        <Toggle checked={(c.prepare_mode ?? "smart") === "smart"} disabled={!editable} onChange={(v) => set({ prepare_mode: v ? "smart" : "full" })}
          label="Keep the original picture" description="When your video is already in a common format, CLIPFORGE keeps its picture exactly as it is instead of encoding it again. Preparing is about 4× faster and Shorts come out sharper. Other videos are encoded as before." />
        <Toggle checked={c.smooth_camera ?? true} disabled={!editable} onChange={(v) => set({ smooth_camera: v })}
          label="Smooth camera" description="When the frame follows a speaker, it glides smoothly instead of moving in small steps." />
        <Toggle checked={c.standard_colour ?? true} disabled={!editable} onChange={(v) => set({ standard_colour: v })}
          label="Standard colour for every Short" description="HDR videos from phones (HLG and HDR10, as iPhones and many Android phones film) are converted to normal colour instead of coming out grey and washed out, and every Short is marked as standard colour so it looks the same in every app. Off: colours are kept as they are, as before 0.8.1." />
        <Toggle checked={c.stabilize ?? true} disabled={!editable} onChange={(v) => set({ stabilize: v })}
          label="Steady shaky video" description="Each clip's camera shake is measured first. Shaky handheld clips are stabilized and the picture comes a little closer (cropped once, never twice); steady clips, pans and walks are left exactly as they are. Takes a little longer for shaky clips only." />
        <Toggle checked={c.clean_speech ?? true} disabled={!editable} onChange={(v) => set({ clean_speech: v })}
          label="Clean up speech" description="Background noise (hiss, hum, fans, traffic) is taken out from under the speech, on this computer, and harsh &quot;s&quot; sounds are softened. Each clip is measured first: clean recordings keep their own sound, and so do clips with music, laughter or applause. Off: the sound is kept as it is, as before 0.8.1." />
        <Toggle checked={c.exact_loudness ?? true} disabled={!editable} onChange={(v) => set({ exact_loudness: v })}
          label="Exact loudness" description="Each Short's sound is measured first and then set to the loudness target in a second pass, so every Short is equally loud and nothing pumps. Adds a second or two per Short. Off: set in one pass while it plays, as before 0.8.1." />
        <Toggle checked={c.finish_picture ?? true} disabled={!editable} onChange={(v) => set({ finish_picture: v })}
          label="Finish the picture" description="Each clip's picture is measured first: a dark clip is brightened and a grainy one is cleaned of its grain, while well-lit clips and night scenes with bright lights are left as they are. A picture that is enlarged for the Short (a vertical crop of a 1080p or smaller landscape video is) is sharpened. Off: as before 0.8.1." />
        <Toggle checked={c.auto_qc ?? true} disabled={!editable} onChange={(v) => set({ auto_qc: v })}
          label="Check and fix every Short" description="Each Short is checked when it is made: a black or frozen picture, sound that drops out or clips, captions under the apps' own buttons and text, a face cut by the edge of the picture. Captions are moved clear of the buttons; for the rest the Short is made again with the fix, and the better of the two is kept. The clip's quality checks say what was found. Off: as before 0.8.1." />
        <Toggle checked={(c.render_quality ?? "best") === "best"} disabled={!editable} onChange={(v) => set({ render_quality: v ? "best" : "balanced" })}
          label="Best picture quality for Shorts" description="Encodes Shorts more carefully on the processor: a clearly sharper picture for a little more time. Turn off to finish Shorts faster. Has no effect when the graphics card encodes." />
        <Field label="Speech threads" hint="processor cores used to recognise speech">
          <Select value={String(c.speech_threads ?? "auto")} onChange={(v) => set({ speech_threads: v === "auto" ? "auto" : Number(v) })} options={[
            { value: "auto", label: "Automatic: the cores less one, at least 4 (recommended)" },
            ...[1, 2, 3, 4, 6, 8, 12, 16].map((n) => ({ value: String(n), label: `${n} ${n === 1 ? "thread" : "threads"}` })),
          ]} />
        </Field>
        <Toggle checked={c.lower_priority ?? true} disabled={!editable} onChange={(v) => set({ lower_priority: v })}
          label="Keep the app quick while videos are made" description="Video work runs at a lower priority, so clicks and typing answer at once. It still uses the whole processor when you are not using the app. Takes effect the next time CLIPFORGE starts." />
        <Toggle checked={c.leave_one_core ?? true} disabled={!editable} onChange={(v) => set({ leave_one_core: v })}
          label="Keep one processor core free" description="On PCs with 6 or more cores, video work leaves one core for the app and your other programs. Smaller PCs keep every core for the work (giving one up made speech recognition 30% slower on a 4-core PC). Takes effect the next time CLIPFORGE starts." />
        <Toggle checked={c.one_look ?? true} disabled={!editable} onChange={(v) => set({ one_look: v })}
          label="Read each clip once" description="Faces, shot changes and the cover come from one read of the clip's video, kept for its other shapes and re-renders. Off: the older way, which reads it three times for every shape." />
        <Toggle checked={c.detect_language_once ?? true} disabled={!editable} onChange={(v) => set({ detect_language_once: v })}
          label="Detect the spoken language once per video" description="With the language on auto, CLIPFORGE listens to 5 short parts spread over the video, decides its language once and recognises all of it in that language. Off: each part decides on its own, so one English sentence could turn a whole Urdu part into English." />
        <Field label="Speech model for Urdu" hint="used only when the video is in Urdu">
          <Select value={c.urdu_speech_model ?? "urdu-whisper-turbo"} disabled={!editable} onChange={(v) => set({ urdu_speech_model: v as ClipSettings["urdu_speech_model"] })} options={[
            { value: "urdu-whisper-turbo", label: "Urdu Whisper turbo: trained for Urdu, fewer mistakes (one-time 3.2 GB download)" },
            { value: "standard", label: "Standard (the same model as every language)" },
          ]} />
        </Field>
        <Toggle checked={c.reuse_same_speech_model ?? true} disabled={!editable} onChange={(v) => set({ reuse_same_speech_model: v })}
          label="Reuse a transcript only from the same speech model" description="A saved transcript is used again only when it was made in the same language with the same speech engine and model, so a better model really transcribes the video again. Off: any saved transcript in that language is reused." />
        <Toggle checked={c.batched_speech ?? false} disabled={!editable} onChange={(v) => set({ batched_speech: v })}
          label="Faster speech recognition (test)" description="Recognises several parts of the speech at once with the Whisper engine. Off by default: in our tests it was about twice as fast on Urdu but made clearly more mistakes there; on English it was as accurate but hardly faster." />
      </Row>
      <Row className="space-y-4">
        <Toggle checked={c.use_licensed_music} disabled={!editable} onChange={(v) => set({ use_licensed_music: v })}
          label="Add background music from my library" description="Only tracks you uploaded and confirmed you hold the rights to are ever used." />
        {c.use_licensed_music && (
          <NumberField label="Music volume" value={c.music_volume_db} min={-40} max={-6} step={1} suffix="dB" disabled={!editable} onCommit={(v) => set({ music_volume_db: v })} />
        )}
      </Row>
      <ShortsRows settings={settings} save={save} editable={editable} />
    </SettingsSection>
  );
}

export function BrandSection({ settings, save, editable }: SectionProps) {
  const b = settings.brand;
  const set = (patch: Partial<BrandSettings>) => save("brand", patch);
  const { data: library, error: libraryError, reload: reloadLibrary } = useResource<LibraryItem[]>("/library");
  const logos = (library ?? []).filter((i) => i.kind === "logo");
  return (
    <SettingsSection id="brand" title="Brand" description="Applied to captions and overlays on every clip.">
      <Row className="grid gap-4 sm:grid-cols-2">
        <Field label="Channel name">
          <Input defaultValue={b.channel_name} disabled={!editable} onBlur={(e) => e.target.value !== b.channel_name && set({ channel_name: e.target.value })} />
        </Field>
        <Field label="Accent colour" hint="highlights the spoken caption word and cover text">
          {(id) => (
            <div className="flex items-center gap-2">
              <input id={id} type="color" value={b.accent_color} disabled={!editable}
                onChange={(e) => set({ accent_color: e.target.value.toUpperCase() })}
                className="h-10 w-14 cursor-pointer rounded-lg border border-border bg-surface p-1" />
              <span className="font-mono text-[13px] text-muted">{b.accent_color}</span>
            </div>
          )}
        </Field>
      </Row>
      <Row className="grid gap-4 sm:grid-cols-2">
        <Field label="Watermark" hint="PNG from your media library">
          <Select value={b.watermark_library_item_id ?? ""} onChange={(v) => set({ watermark_library_item_id: v || null })}
            options={[{ value: "", label: library && !logos.length ? "Upload a PNG logo below first" : "No watermark" }, ...logos.map((l) => ({ value: l.id, label: l.title }))]} />
          {!library && libraryError && (
            <ErrorState compact className="mt-2" title="Couldn't load your logos" message={libraryError} onRetry={reloadLibrary} />
          )}
        </Field>
        <Field label="Watermark position">
          <Select value={b.watermark_position} onChange={(v) => set({ watermark_position: v })} options={[
            { value: "top_left", label: "Top left" }, { value: "top_right", label: "Top right" },
            { value: "bottom_left", label: "Bottom left" }, { value: "bottom_right", label: "Bottom right" }]} />
        </Field>
      </Row>
    </SettingsSection>
  );
}

/** First-3-seconds hook and loop switches (each on its own; all off until you turn them on). */
function ShortsRows({ settings, save, editable }: SectionProps) {
  const s = settings.shorts;
  if (!s) return null;
  const set = (patch: Partial<ShortsSettings>) => save("shorts", patch);
  return (
    <>
      <Row>
        <Field label="Shorts: the first 3 seconds" group className="space-y-4">
          <Toggle checked={s.hook_scorer} disabled={!editable} onChange={(v) => set({ hook_scorer: v })}
            label="Score the first 3 seconds of every clip" description="Frame-one clarity, how soon the first line lands, the curiosity it opens, swipe-away risk and the on-screen text." />
          <Toggle checked={s.hook_reconstruct} disabled={!editable || !s.hook_scorer} onChange={(v) => set({ hook_reconstruct: v })}
            label="Fix weak openings" description="Cuts greetings, filler and slow starts, makes the first line land within 1.5 s and adds a bold text hook on frame one — made only from the clip's own words." />
          <Toggle checked={s.hook_gate} disabled={!editable || !s.hook_scorer} onChange={(v) => set({ hook_gate: v })}
            label="Hold clips with a weak opening for review" description="They're never published automatically; you can still publish them yourself." />
          <Toggle checked={s.tension_first} disabled={!editable || !s.hook_reconstruct} onChange={(v) => set({ tension_first: v })}
            label="Open on the question" description="When a clip gives the answer first, start it with the speaker's own question from later in the clip. Changes the order of what was said — off unless you want it." />
          <Toggle checked={!!s.cold_open} disabled={!editable} onChange={(v) => set({ cold_open: v })}
            label="Cold open" description="Play a strong 1-3 second line from later in the clip first, then the clip from its start (the line is heard again in its place). Only when it makes the first seconds stronger; each clip shows three options to pick from." />
          {s.cold_open && (
            <div className="grid gap-4 sm:grid-cols-2">
              <NumberField label="Longest cold open" value={s.cold_open_max_s ?? 3} min={1} max={5} step={0.5} suffix="sec" disabled={!editable} onCommit={(v) => set({ cold_open_max_s: v })} />
            </div>
          )}
          <div className="grid gap-4 sm:grid-cols-2">
            <NumberField label="Hold below hook score" value={Math.round(s.hook_threshold * 100)} min={0} max={100} suffix="/100" disabled={!editable} onCommit={(v) => set({ hook_threshold: v / 100 })} />
            <NumberField label="First line within" value={s.max_first_line_s} min={0.3} max={5} step={0.1} suffix="sec" disabled={!editable} onCommit={(v) => set({ max_first_line_s: v })} />
          </div>
        </Field>
      </Row>
      <Row>
        <Field label="Shorts: loop" group className="space-y-4">
          <Toggle checked={s.loop_seam} disabled={!editable} onChange={(v) => set({ loop_seam: v })}
            label="Make clips loop" description="Ends on a sentence that flows back into the opening (shorter when that stays complete); otherwise blends the last frames into the first so the replay doesn't jump." />
          <div className="grid gap-4 sm:grid-cols-3">
            <NumberField label="Prefer under" value={s.prefer_max_s} min={10} max={90} suffix="sec" disabled={!editable} onCommit={(v) => set({ prefer_max_s: v })} />
            <NumberField label="Never shorter than" value={s.min_s} min={3} max={60} suffix="sec" disabled={!editable} onCommit={(v) => set({ min_s: v })} />
            <NumberField label="Never longer than" value={s.max_s} min={15} max={180} suffix="sec" disabled={!editable} onCommit={(v) => set({ max_s: v })} />
          </div>
        </Field>
      </Row>
      <Row>
        <Field label="Shorts: keep them watching" group className="space-y-4">
          <Toggle checked={s.rehook} disabled={!editable} onChange={(v) => set({ rehook: v })}
            label="Re-hook at 20–25 seconds" description="Where a thought finishes (the moment people swipe), a quick zoom and a text line: a preview of the speaker's next line, or a neutral line like “Now the important part”. Clips under 20 s are left alone." />
          {s.rehook && (
            <div className="grid gap-4 sm:grid-cols-3">
              <NumberField label="Look from" value={s.rehook_from_s} min={5} max={60} suffix="sec" disabled={!editable} onCommit={(v) => set({ rehook_from_s: v })} />
              <NumberField label="Look until" value={s.rehook_to_s} min={10} max={90} suffix="sec" disabled={!editable} onCommit={(v) => set({ rehook_to_s: v })} />
              <NumberField label="Only clips longer than" value={s.rehook_min_clip_s} min={10} max={120} suffix="sec" disabled={!editable} onCommit={(v) => set({ rehook_min_clip_s: v })} />
            </div>
          )}
          {s.rehook && (
            <div className="grid gap-3 sm:grid-cols-3">
              <Toggle checked={s.rehook_zoom} disabled={!editable} onChange={(v) => set({ rehook_zoom: v })} label="Zoom" />
              <Toggle checked={s.rehook_text} disabled={!editable} onChange={(v) => set({ rehook_text: v })} label="Text line" />
              <Toggle checked={s.rehook_framing} disabled={!editable || !s.rehook_text} onChange={(v) => set({ rehook_framing: v })} label="Neutral line when needed" />
            </div>
          )}
          <Toggle checked={s.kinetic_captions} disabled={!editable} onChange={(v) => set({ kinetic_captions: v })}
            label="Kinetic captions" description="Large, high-contrast captions a few words at a time; 1–3 power words per line (numbers, the topic, strong words) light up and pop as they're said. Replaces the caption style above for new clips." />
          <Toggle checked={s.seo_transcript} disabled={!editable} onChange={(v) => set({ seo_transcript: v })}
            label="Save each clip's transcript" description="A .txt of everything said in the clip, kept next to the SRT and VTT for search, titles and descriptions." />
        </Field>
      </Row>
      <Row>
        <Field label="Shorts: titles and first frame" group className="space-y-4">
          <Toggle checked={s.packaging_variants} disabled={!editable} onChange={(v) => set({ packaging_variants: v })}
            label="Make 2–3 title and first-frame options" description="Titles keyword first, then the promise, built from what was said; 1–2 big words on frame one (the thumbnail on Shorts); a description with the most keyword-rich part of the transcript; hashtags per platform. The best one is used — switch with one click on each clip." />
          {s.packaging_variants && (
            <div className="grid gap-4 sm:grid-cols-3">
              <NumberField label="Title at least" value={s.title_min_chars} min={10} max={90} suffix="chars" disabled={!editable} onCommit={(v) => set({ title_min_chars: v })} />
              <NumberField label="Title at most" value={s.title_max_chars} min={20} max={95} suffix="chars" disabled={!editable} onCommit={(v) => set({ title_max_chars: v })} />
              <NumberField label="Words on frame one" value={s.first_frame_words} min={1} max={5} disabled={!editable} onCommit={(v) => set({ first_frame_words: v })} />
            </div>
          )}
        </Field>
      </Row>
      <Row>
        <Field label="Shorts: don't repeat yourself" group className="space-y-4">
          <Toggle checked={s.originality_gate} disabled={!editable} onChange={(v) => set({ originality_gate: v })}
            label="Check against my last posts before publishing" description="Compares the opening type, structure, captions and title with your last posts. Too alike: another title option is used if that fixes it; otherwise the clip waits for your review instead of going out automatically." />
          {s.originality_gate && (
            <div className="grid gap-4 sm:grid-cols-3">
              <NumberField label="Compare with last" value={s.originality_compare_last} min={5} max={30} suffix="posts" disabled={!editable} onCommit={(v) => set({ originality_compare_last: v })} />
              <NumberField label="Too alike from" value={Math.round(s.originality_threshold * 100)} min={50} max={100} suffix="%" disabled={!editable} onCommit={(v) => set({ originality_threshold: v / 100 })} />
              <NumberField label="Same template in a row" value={s.originality_streak} min={0} max={20} suffix="max" disabled={!editable} onCommit={(v) => set({ originality_streak: v })} />
            </div>
          )}
        </Field>
      </Row>
      <Row>
        <Field label="Shorts: learn from the first hours" group className="space-y-4">
          <Toggle checked={s.retention_loop} disabled={!editable} onChange={(v) => set({ retention_loop: v })}
            label="Early-retention feedback" description="After each analytics check, every posted clip gets its early numbers (viewed vs. swiped away, still watching at 3 s, share watched, replays) and a flag when it flopped, with a suggestion. Nothing is deleted or re-edited for you. Import YouTube Studio CSVs in the Learning Center." />
          {s.retention_loop && (
            <div className="grid gap-4 sm:grid-cols-3">
              <NumberField label="Flag when viewed below" value={Math.round(s.flop_viewed_rate * 100)} min={0} max={100} suffix="%" disabled={!editable} onCommit={(v) => set({ flop_viewed_rate: v / 100 })} />
              <NumberField label="…or at 3 s below" value={Math.round(s.flop_first_3s_retention * 100)} min={0} max={200} suffix="%" disabled={!editable} onCommit={(v) => set({ flop_first_3s_retention: v / 100 })} />
              <NumberField label="…or watched below" value={s.flop_avg_viewed_pct} min={0} max={200} suffix="%" disabled={!editable} onCommit={(v) => set({ flop_avg_viewed_pct: v })} />
            </div>
          )}
          <Toggle checked={s.learn_from_retention} disabled={!editable || !s.retention_loop || !s.packaging_variants} onChange={(v) => set({ learn_from_retention: v })}
            label="Rank title options by what kept viewers" description="Title styles that held viewers better on your earlier posts move up a little (only after 3+ posts of a style)." />
        </Field>
      </Row>
      <Row>
        <Field label="Shorts: length, openings and tests" group className="space-y-4">
          <Toggle checked={s.adaptive_length} disabled={!editable} onChange={(v) => set({ adaptive_length: v })}
            label="Pick the length from the kind of clip" description="A quick tip aims for about 25 s, a list or story gets more room; Instagram's limit is respected. With early-retention feedback on, the length band that kept your viewers best counts too. A clip still only ends at a finished thought." />
          <Toggle checked={s.alternate_hooks} disabled={!editable || !s.hook_scorer} onChange={(v) => set({ alternate_hooks: v })}
            label="Find other openings for weak clips" description="When the opening stays weak, lists stronger starting points: a better line a little later in the clip, or a setup line just before it. Nothing is reordered." />
          <Toggle checked={s.alternate_hooks_apply} disabled={!editable || !s.alternate_hooks} onChange={(v) => set({ alternate_hooks_apply: v })}
            label="…and use the best one automatically" description="Only when it passes the opening check; otherwise the clip still waits for you." />
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="A/B test" hint="one at a time, across clips">
              <Select value={s.ab_test} onChange={(v) => set({ ab_test: v as ShortsSettings["ab_test"] })} options={[
                { value: "off", label: "Off" }, { value: "title", label: "Titles: best vs second option" },
                { value: "first_frame", label: "First-frame text: best vs second option" },
                { value: "hook", label: "Text on frame one vs none" }]} />
            </Field>
            <NumberField label="Clips per side before deciding" value={s.ab_min_per_arm} min={5} max={50} disabled={!editable} onCommit={(v) => set({ ab_min_per_arm: v })} />
          </div>
          <p className="text-[12px] text-muted">Platforms can't show two titles of the same Short, so a test alternates new clips between the two options and compares how long viewers stayed (needs early-retention numbers). Results are in the Learning Center.</p>
        </Field>
      </Row>
    </>
  );
}

/** What is used right now (the graphics card or the processor), so the owner can see the switch work. */
function HardwareNote({ on }: { on: boolean }) {
  const { data, error, reload } = useResource<HardwareStatus>("/settings/hardware");
  const key = on ? "on" : "off";
  const [seen, setSeen] = useState(key);
  useEffect(() => {
    if (seen !== key) {
      setSeen(key);
      void reload();
    }
  }, [key, seen, reload]);
  if (!data && error) {
    return <ErrorState compact className="mt-2" title="Couldn't check what is used right now" message={error} onRetry={reload} />;
  }
  if (!data) return null;
  return (
    <p className="mt-2 text-[12px] text-muted">
      Now used — making Shorts: <span className="font-medium text-text">{data.video.label}</span>
      {" · "}speech to text: <span className="font-medium text-text">{data.speech.label}</span>
    </p>
  );
}
