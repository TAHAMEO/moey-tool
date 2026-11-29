"use client";

import { Toggle } from "@/components/ui";
import type { VisualSettings } from "@/lib/types";
import { Choice, NumberField, Row, SettingsSection, type SectionProps } from "./shared";

/** CLIPFORGE 2.0 Stage 3: motion, pacing, split-screen and B-roll. All off by default. */
export function VisualSection({ settings, save, editable }: SectionProps) {
  const v = settings.visual;
  const set = (patch: Partial<VisualSettings>) => save("visual", patch);
  return (
    <SettingsSection id="visual" title="Visual editing"
      description="Motion, pacing, split-screen and B-roll. Every effect has a reason you can read on the clip. Ask per video in Brain Chat too: “with b-roll”, “split screen”, “zoom effects”.">
      <Row className="space-y-4">
        <Toggle checked={v.motion_effects} disabled={!editable} onChange={(x) => set({ motion_effects: x })}
          label="Motion effects" description="A slow push-in on the hook, a punch-in on the payoff or the reaction to a joke, one on the most emphatic line. Smooth zooms centred on the speaker's face." />
        {v.motion_effects && (
          <Choice value={v.motion_intensity} disabled={!editable} onChange={(x) => set({ motion_intensity: x })} options={[
            { value: "subtle", label: "Subtle", description: "4–8 % zooms. Barely noticed, keeps the frame alive." },
            { value: "normal", label: "Normal", description: "6–12 % zooms. Clear emphasis." },
            { value: "strong", label: "Strong", description: "8–16 % zooms. Energetic social style." },
          ]} />
        )}
        <Toggle checked={v.pacing} disabled={!editable} onChange={(x) => set({ pacing: x })}
          label="Pacing" description="Keeps the picture changing: when a shot holds too long for the content (2.5 s energetic, 3.5 s normal, 5 s calm or emotional), a tighter framing cuts in at a word boundary." />
      </Row>
      <Row className="space-y-4">
        <Toggle checked={v.split_screen === "auto"} disabled={!editable} onChange={(x) => set({ split_screen: x ? "auto" : "off" })}
          label="Split-screen for two people" description="When two people are on screen together for most of a clip, each gets half of the vertical frame (left person on top), with captions on the divider." />
      </Row>
      <Row className="space-y-4">
        <Toggle checked={v.broll} disabled={!editable} onChange={(x) => set({ broll: x })}
          label="B-roll from my media library" description="Cutaways that match what is being said, from B-roll clips you uploaded and confirmed you hold the rights to. Never over the hook, the payoff or the ending; the voice keeps playing underneath." />
        {v.broll && (
          <>
            <NumberField label="Most of the clip covered by B-roll" value={Math.round(v.broll_max_share * 100)} min={5} max={60} suffix="%" disabled={!editable} onCommit={(x) => set({ broll_max_share: x / 100 })} />
            <NumberField label="How closely a clip must match (0–1)" value={v.broll_min_match} min={0.2} max={0.95} step={0.05} disabled={!editable} onCommit={(x) => set({ broll_min_match: x })} />
            <Toggle checked={v.broll_prompts} disabled={!editable} onChange={(x) => set({ broll_prompts: x })}
              label="Suggest B-roll ideas" description="Lists moments that would benefit from a visual you don't have yet, with a short prompt for a stock search or a video generator. Nothing is generated." />
          </>
        )}
      </Row>
    </SettingsSection>
  );
}
