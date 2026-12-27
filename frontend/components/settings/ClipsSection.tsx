"use client";

import { useEffect, useState } from "react";
import { ErrorState, Field, Input, Select, Toggle } from "@/components/ui";
import { useResource } from "@/lib/hooks";
import type { BrandSettings, HardwareStatus, LibraryItem, ShortsSettings } from "@/lib/types";
import { Advanced, NumberField, Row, SettingsSection, type SectionProps } from "./shared";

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

/** 0.7.20: hooks, loops and growth. The everyday switches first; the fine-tuning under Advanced. */
export function HooksSection({ settings, save, editable }: SectionProps) {
  const s = settings.shorts;
  if (!s) return null;
  const set = (patch: Partial<ShortsSettings>) => save("shorts", patch);
  return (
    <SettingsSection id="hooks" title="Hooks and growth"
      description="The first 3 seconds decide whether people keep watching. These help the opening land, the Short loop, and you learn what works.">
      <Row className="space-y-4">
        <Toggle checked={s.hook_scorer && s.hook_reconstruct} disabled={!editable}
          onChange={(v) => set(v ? { hook_scorer: true, hook_reconstruct: true } : { hook_reconstruct: false })}
          label="Fix weak openings" description="Cuts greetings, filler and slow starts, makes the first line land within 1.5 s and adds a bold text hook on the first frame — made only from the clip's own words." />
        <Toggle checked={s.loop_seam} disabled={!editable} onChange={(v) => set({ loop_seam: v })}
          label="Make clips loop" description="Ends on a sentence that flows back into the opening, or blends the last frames into the first, so the replay doesn't jump." />
        <Toggle checked={s.rehook} disabled={!editable} onChange={(v) => set({ rehook: v })}
          label="Re-hook at 20–25 seconds" description="Where people usually swipe, a quick zoom and a text line (a preview of what comes next). Clips under 20 s are left alone." />
        <Toggle checked={settings.clips.auto_thumbnail ?? true} disabled={!editable} onChange={(v) => save("clips", { auto_thumbnail: v })}
          label="Make a thumbnail for every clip" description="The best picture of the clip with a headline, in a design that suits it. It goes out with the video. You can change it on every clip." />
        <Toggle checked={s.packaging_variants} disabled={!editable} onChange={(v) => set({ packaging_variants: v })}
          label="Make 2–3 title and cover options" description="Titles keyword first, big words on the first frame, a description and hashtags per platform. The best one is used; switch with one click on each clip." />
      </Row>
      <Advanced label="Advanced: openings">
        <Toggle checked={s.hook_scorer} disabled={!editable} onChange={(v) => set({ hook_scorer: v })}
          label="Score the first 3 seconds of every clip" description="Frame-one clarity, how soon the first line lands, the curiosity it opens, swipe-away risk and the on-screen text." />
        <Toggle checked={s.hook_gate} disabled={!editable || !s.hook_scorer} onChange={(v) => set({ hook_gate: v })}
          label="Hold clips with a weak opening for review" description="They're never published automatically; you can still publish them yourself." />
        <Toggle checked={s.tension_first} disabled={!editable || !s.hook_reconstruct} onChange={(v) => set({ tension_first: v })}
          label="Open on the question" description="When a clip gives the answer first, start it with the speaker's own question from later in the clip. Changes the order of what was said." />
        <Toggle checked={s.alternate_hooks} disabled={!editable || !s.hook_scorer} onChange={(v) => set({ alternate_hooks: v })}
          label="Find other openings for weak clips" description="Lists stronger starting points: a better line a little later, or a setup line just before. Nothing is reordered." />
        <Toggle checked={s.alternate_hooks_apply} disabled={!editable || !s.alternate_hooks} onChange={(v) => set({ alternate_hooks_apply: v })}
          label="…and use the best one automatically" description="Only when it passes the opening check; otherwise the clip still waits for you." />
        <div className="grid gap-4 sm:grid-cols-2">
          <NumberField label="Hold below hook score" value={Math.round(s.hook_threshold * 100)} min={0} max={100} suffix="/100" disabled={!editable} onCommit={(v) => set({ hook_threshold: v / 100 })} />
          <NumberField label="First line within" value={s.max_first_line_s} min={0.3} max={5} step={0.1} suffix="sec" disabled={!editable} onCommit={(v) => set({ max_first_line_s: v })} />
        </div>
        <Toggle checked={s.kinetic_captions} disabled={!editable} onChange={(v) => set({ kinetic_captions: v })}
          label="Kinetic captions" description="Large captions a few words at a time; power words pop as they're said. Replaces the style's caption animation." />
      </Advanced>
      <Advanced label="Advanced: length, loop and re-hook">
        <Toggle checked={s.adaptive_length} disabled={!editable} onChange={(v) => set({ adaptive_length: v })}
          label="Pick the length from the kind of clip" description="A quick tip aims for about 25 s, a list or story gets more room. A clip still only ends at a finished thought." />
        <div className="grid gap-4 sm:grid-cols-3">
          <NumberField label="Prefer under" value={s.prefer_max_s} min={10} max={90} suffix="sec" disabled={!editable} onCommit={(v) => set({ prefer_max_s: v })} />
          <NumberField label="Never shorter than" value={s.min_s} min={3} max={60} suffix="sec" disabled={!editable} onCommit={(v) => set({ min_s: v })} />
          <NumberField label="Never longer than" value={s.max_s} min={15} max={180} suffix="sec" disabled={!editable} onCommit={(v) => set({ max_s: v })} />
        </div>
        {s.rehook && (
          <>
            <div className="grid gap-4 sm:grid-cols-3">
              <NumberField label="Re-hook from" value={s.rehook_from_s} min={5} max={60} suffix="sec" disabled={!editable} onCommit={(v) => set({ rehook_from_s: v })} />
              <NumberField label="Re-hook until" value={s.rehook_to_s} min={10} max={90} suffix="sec" disabled={!editable} onCommit={(v) => set({ rehook_to_s: v })} />
              <NumberField label="Only clips longer than" value={s.rehook_min_clip_s} min={10} max={120} suffix="sec" disabled={!editable} onCommit={(v) => set({ rehook_min_clip_s: v })} />
            </div>
            <div className="grid gap-3 sm:grid-cols-3">
              <Toggle checked={s.rehook_zoom} disabled={!editable} onChange={(v) => set({ rehook_zoom: v })} label="Re-hook zoom" />
              <Toggle checked={s.rehook_text} disabled={!editable} onChange={(v) => set({ rehook_text: v })} label="Re-hook text line" />
              <Toggle checked={s.rehook_framing} disabled={!editable || !s.rehook_text} onChange={(v) => set({ rehook_framing: v })} label="Neutral line when needed" />
            </div>
          </>
        )}
        {s.packaging_variants && (
          <div className="grid gap-4 sm:grid-cols-3">
            <NumberField label="Title at least" value={s.title_min_chars} min={10} max={90} suffix="chars" disabled={!editable} onCommit={(v) => set({ title_min_chars: v })} />
            <NumberField label="Title at most" value={s.title_max_chars} min={20} max={95} suffix="chars" disabled={!editable} onCommit={(v) => set({ title_max_chars: v })} />
            <NumberField label="Words on frame one" value={s.first_frame_words} min={1} max={5} disabled={!editable} onCommit={(v) => set({ first_frame_words: v })} />
          </div>
        )}
      </Advanced>
      <Advanced label="Advanced: learn and test">
        <Toggle checked={s.originality_gate} disabled={!editable} onChange={(v) => set({ originality_gate: v })}
          label="Check against my last posts before publishing" description="Too alike: another title option is used if that fixes it; otherwise the clip waits for your review." />
        {s.originality_gate && (
          <div className="grid gap-4 sm:grid-cols-3">
            <NumberField label="Compare with last" value={s.originality_compare_last} min={5} max={30} suffix="posts" disabled={!editable} onCommit={(v) => set({ originality_compare_last: v })} />
            <NumberField label="Too alike from" value={Math.round(s.originality_threshold * 100)} min={50} max={100} suffix="%" disabled={!editable} onCommit={(v) => set({ originality_threshold: v / 100 })} />
            <NumberField label="Same template in a row" value={s.originality_streak} min={0} max={20} suffix="max" disabled={!editable} onCommit={(v) => set({ originality_streak: v })} />
          </div>
        )}
        <Toggle checked={s.retention_loop} disabled={!editable} onChange={(v) => set({ retention_loop: v })}
          label="Early-retention feedback" description="Every posted clip gets its early numbers (viewed vs. swiped away, still watching at 3 s, share watched) and a flag with a suggestion when it flopped." />
        {s.retention_loop && (
          <div className="grid gap-4 sm:grid-cols-3">
            <NumberField label="Flag when viewed below" value={Math.round(s.flop_viewed_rate * 100)} min={0} max={100} suffix="%" disabled={!editable} onCommit={(v) => set({ flop_viewed_rate: v / 100 })} />
            <NumberField label="…or at 3 s below" value={Math.round(s.flop_first_3s_retention * 100)} min={0} max={200} suffix="%" disabled={!editable} onCommit={(v) => set({ flop_first_3s_retention: v / 100 })} />
            <NumberField label="…or watched below" value={s.flop_avg_viewed_pct} min={0} max={200} suffix="%" disabled={!editable} onCommit={(v) => set({ flop_avg_viewed_pct: v })} />
          </div>
        )}
        <Toggle checked={s.learn_from_retention} disabled={!editable || !s.retention_loop || !s.packaging_variants} onChange={(v) => set({ learn_from_retention: v })}
          label="Rank title options by what kept viewers" description="Title styles that held viewers better on your earlier posts move up a little (after 3+ posts of a style)." />
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="A/B test" hint="one at a time, across clips">
            <Select value={s.ab_test} onChange={(v) => set({ ab_test: v as ShortsSettings["ab_test"] })} options={[
              { value: "off", label: "Off" }, { value: "title", label: "Titles: best vs second option" },
              { value: "first_frame", label: "First-frame text: best vs second option" },
              { value: "hook", label: "Text on frame one vs none" }]} />
          </Field>
          <NumberField label="Clips per side before deciding" value={s.ab_min_per_arm} min={5} max={50} disabled={!editable} onCommit={(v) => set({ ab_min_per_arm: v })} />
        </div>
      </Advanced>
    </SettingsSection>
  );
}

/** What is used right now (the graphics card or the processor), so the owner can see the switch work. */
export function HardwareNote({ on }: { on: boolean }) {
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
      {data.machine ? (
        <>
          <br />
          This PC: <span className="font-medium text-text">{Math.round(data.machine.ram_gb)} GB memory,{" "}
          {data.machine.cores} processor threads</span>
          {" · "}sized to it: {data.machine.render_lanes === 1 ? "one Short at a time" : `${data.machine.render_lanes} Shorts at a time`},
          speech on {data.machine.speech_threads} threads
        </>
      ) : null}
    </p>
  );
}
