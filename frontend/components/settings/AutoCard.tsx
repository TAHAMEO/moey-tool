"use client";

import clsx from "clsx";
import { Eye, Shuffle, Wand2 } from "lucide-react";
import { Toggle } from "@/components/ui";

/** 0.8.5: one switch for everything: CLIPFORGE looks at each clip and chooses its style, captions, colours, camera, effects and sound. */
export function AutoCard({ on, disabled, onChange }: { on: boolean; disabled: boolean; onChange: (on: boolean) => void }) {
  const steps = [
    { icon: Eye, title: "Looks", text: "at the picture, the words, the pace and who is in it" },
    { icon: Wand2, title: "Plans", text: "what kind of clip it is and which looks suit it" },
    { icon: Shuffle, title: "Varies", text: "so your Shorts don't all look the same" },
  ];
  return (
    <section aria-label="Everything on Auto" className={clsx("mb-6 rounded-2xl border p-4 transition-colors", on ? "border-primary/50 bg-primary-soft" : "border-border bg-surface")}>
      <Toggle checked={on} disabled={disabled} onChange={onChange} label="Everything on Auto"
        description={on ? "CLIPFORGE edits every clip its own way: style, captions, colours, camera, effects, memes and sound. Change anything below and only that becomes yours."
          : "Your own choices below are used. Switch on and CLIPFORGE chooses everything for each clip; your choices stay saved for when you switch it off."} />
      <ul className="mt-3 grid gap-2 sm:grid-cols-3">
        {steps.map((s) => (
          <li key={s.title} className="flex items-start gap-2 text-[12.5px] text-muted">
            <s.icon className={clsx("mt-0.5 size-4 shrink-0", on ? "text-primary" : "text-faint")} />
            <span><span className="font-semibold text-text">{s.title}</span> {s.text}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}
