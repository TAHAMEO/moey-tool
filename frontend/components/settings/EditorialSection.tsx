"use client";

import { Field, Toggle } from "@/components/ui";
import type { EditorialSettings } from "@/lib/types";
import { Advanced, Choice, NumberField, Row, SettingsSection, type SectionProps } from "./shared";

/** CLIPFORGE 2.0 editorial modes: how clips are chosen and structured. */
export function EditorialSection({ settings, save, editable }: SectionProps) {
  const e = settings.editorial;
  const set = (patch: Partial<EditorialSettings>) => save("editorial", patch);
  return (
    <SettingsSection id="editorial" title="What to clip"
      description="How CLIPFORGE decides what goes into a clip. You can also ask in Brain Chat: “make 3 perfect 30 second shorts” or “find the funniest moments”.">
      <Row>
        <Field label="Default mode" group>
          <Choice value={e.default_mode} disabled={!editable} onChange={(v) => set({ default_mode: v })} options={[
            { value: "standard", label: "Standard", description: "The classic clip finder: the strongest self-contained moments." },
            { value: "perfect30", label: "Perfect 30s", description: "A structured short: hook, context, development, payoff and a clean ending, chosen line by line." },
            { value: "funny", label: "Funny", description: "Setup, punchline and the laugh — only where real laughter follows a line." },
          ]} />
        </Field>
      </Row>
      <Row>
        <Toggle checked={e.use_llm} disabled={!editable} onChange={(v) => set({ use_llm: v })}
          label="Let the AI model make editorial decisions"
          description="Uses your connected model. Every decision is checked against the editing rules; the rule-based editor takes over when it fails or no model is connected." />
      </Row>
      <Advanced>
      <div className="space-y-4">
        <Toggle checked={e.chapters} disabled={!editable} onChange={(v) => set({ chapters: v })}
          label="Chapters" description="Splits every recording into topics first, so clips never jump between subjects. Shown on the project page." />
        {e.chapters && (
          <NumberField label="Shortest chapter" value={e.min_chapter_s} min={10} max={600} suffix="sec" disabled={!editable} onCommit={(v) => set({ min_chapter_s: v })} />
        )}
      </div>
      <div className="space-y-4">
        <p className="text-[13px] font-medium">Perfect 30-second mode</p>
        <NumberField label="Target length" value={e.perfect_target_s} min={10} max={90} suffix="sec" disabled={!editable} onCommit={(v) => set({ perfect_target_s: v })} />
        <NumberField label="Allowed difference" value={Math.round(e.perfect_tolerance * 100)} min={5} max={50} suffix="%" disabled={!editable} onCommit={(v) => set({ perfect_tolerance: v / 100 })} />
        <NumberField label="Most segments in one clip" value={e.max_segments} min={1} max={8} disabled={!editable} onCommit={(v) => set({ max_segments: v })} />
        <Toggle checked={e.allow_cold_open} disabled={!editable} onChange={(v) => set({ allow_cold_open: v })}
          label="Cold opens" description="When the first line is weak, a short, strong line from later in the moment may open the clip (it is not repeated)." />
      </div>
      <div className="space-y-4">
        <p className="text-[13px] font-medium">Funny mode</p>
        <NumberField label="Laughter needed (0–1)" value={e.funny_min_laughter} min={0.1} max={0.95} step={0.05} disabled={!editable} onCommit={(v) => set({ funny_min_laughter: v })} />
        <NumberField label="Keep after the laugh" value={e.funny_tail_s} min={0.5} max={3} step={0.1} suffix="sec" disabled={!editable} onCommit={(v) => set({ funny_tail_s: v })} />
        <NumberField label="Longest setup" value={e.funny_max_setup_s} min={3} max={90} suffix="sec" disabled={!editable} onCommit={(v) => set({ funny_max_setup_s: v })} />
      </div>
      </Advanced>
    </SettingsSection>
  );
}
