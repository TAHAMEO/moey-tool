"use client";

import { Toggle } from "@/components/ui";
import type { VisualSettings } from "@/lib/types";
import { Advanced, NumberField, Row, SettingsSection, type SectionProps } from "./shared";

/** Split-screen and B-roll. 0.7.20: zooms and pacing come with the editing style. */
export function VisualSection({ settings, save, editable }: SectionProps) {
  const v = settings.visual;
  const set = (patch: Partial<VisualSettings>) => save("visual", patch);
  return (
    <SettingsSection id="visual" title="Split-screen and B-roll"
      description="Zooms and pacing come with the editing style. Ask per video in Brain Chat too: “with b-roll”, “split screen”.">
      <Row className="space-y-4">
        <Toggle checked={v.split_screen === "auto"} disabled={!editable} onChange={(x) => set({ split_screen: x ? "auto" : "off" })}
          label="Split-screen for two people" description="When two people are on screen together for most of a clip, each gets half of the vertical frame, with captions on the divider." />
        <Toggle checked={v.broll} disabled={!editable} onChange={(x) => set({ broll: x })}
          label="B-roll from my media library" description="Cutaways that match what is being said, from clips you uploaded and hold the rights to. The voice keeps playing underneath." />
      </Row>
      <Advanced>
        <NumberField label="Most of the clip covered by B-roll" value={Math.round(v.broll_max_share * 100)} min={5} max={60} suffix="%" disabled={!editable} onCommit={(x) => set({ broll_max_share: x / 100 })} />
        <NumberField label="How closely B-roll must match (0–1)" value={v.broll_min_match} min={0.2} max={0.95} step={0.05} disabled={!editable} onCommit={(x) => set({ broll_min_match: x })} />
        <Toggle checked={v.broll_prompts} disabled={!editable} onChange={(x) => set({ broll_prompts: x })}
          label="Suggest B-roll ideas" description="Lists moments that would benefit from a visual you don't have yet, with a short search prompt. Nothing is generated." />
      </Advanced>
    </SettingsSection>
  );
}
