"use client";

import { Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import { Button, Field, Input } from "@/components/ui";
import type { WordSettings } from "@/lib/types";
import { Choice, Row, SettingsSection, type SectionProps } from "./shared";

/** 0.9.0: names and words the tool must spell right in every video, and what happens to swear words. */
export function WordsSection({ settings, save, editable }: SectionProps) {
  const w: WordSettings = settings.words ?? { names: [], clean_language: "off" };
  const [word, setWord] = useState("");
  const [heard, setHeard] = useState("");
  const set = (patch: Partial<WordSettings>) => save("words", patch);

  async function add() {
    const name = word.trim();
    if (!name) return;
    const as = heard.split(",").map((x) => x.trim()).filter(Boolean);
    const rest = w.names.filter((n) => n.word.toLowerCase() !== name.toLowerCase());
    if (await set({ names: [...rest, { word: name, heard: as }] })) { setWord(""); setHeard(""); }
  }
  return (
    <SettingsSection id="words" title="Words" description="Names, brands and special words, spelled the way you want in every caption, title and post.">
      <Row className="space-y-4">
        {w.names.length > 0 && (
          <ul className="divide-y divide-border rounded-xl border border-border">
            {w.names.map((n) => (
              <li key={n.word} className="flex items-center gap-3 px-3 py-2 text-[13px]">
                <span className="font-medium" dir="auto">{n.word}</span>
                {(n.heard?.length ?? 0) > 0 && <span className="min-w-0 flex-1 truncate text-muted" dir="auto">instead of {n.heard!.join(", ")}</span>}
                {editable && <Button size="sm" variant="ghost" className="ml-auto" aria-label={`Remove ${n.word}`} icon={<Trash2 className="size-3.5" />} onClick={() => void set({ names: w.names.filter((x) => x !== n) })} />}
              </li>
            ))}
          </ul>
        )}
        {editable && (
          <form className="grid gap-3 sm:grid-cols-[1fr_1.4fr_auto] sm:items-end" onSubmit={(e) => { e.preventDefault(); void add(); }}>
            <Field label="Right spelling"><Input value={word} maxLength={80} dir="auto" placeholder="Nova Coffee" onChange={(e) => setWord(e.target.value)} /></Field>
            <Field label="Often written wrong as" hint="separate with commas, may stay empty"><Input value={heard} maxLength={400} dir="auto" placeholder="Nowa Cofee, No vacancy" onChange={(e) => setHeard(e.target.value)} /></Field>
            <Button type="submit" variant="secondary" disabled={!word.trim()} icon={<Plus className="size-4" />}>Add</Button>
          </form>
        )}
        <p className="text-[12px] text-muted">When you correct a word on a clip with “Fix words”, you can put it on this list with one tick.</p>
      </Row>
      <Row>
        <Field label="Swear words" group>
          <Choice<WordSettings["clean_language"]> value={w.clean_language} disabled={!editable} onChange={(clean_language) => void set({ clean_language })} options={[
            { value: "off", label: "Leave them", description: "Nothing is changed." },
            { value: "text", label: "Stars in the captions", description: "“f***” in captions and titles. The sound stays." },
            { value: "beep", label: "Stars and a beep", description: "The word is also beeped over in the sound." }]} />
        </Field>
      </Row>
    </SettingsSection>
  );
}
