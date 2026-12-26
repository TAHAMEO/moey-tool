"use client";

import { Check, Copy, Pencil, Volume2, VolumeX } from "lucide-react";
import { useState } from "react";
import { Button, Modal } from "@/components/ui";
import type { Template } from "@/lib/types";
import { TemplatePicture } from "./TemplatePicture";

/** 0.8.5: one template, playing, with everything it decides. */
export function TemplateSheet({ template: t, used, editable, onUse, onEdit, onClose }: {
  template: Template; used: boolean; editable: boolean; onUse: () => void; onEdit: () => void; onClose: () => void;
}) {
  const [sound, setSound] = useState(false);
  return (
    <Modal open onClose={onClose} title={t.name} wide
      footer={editable ? <>
        <Button variant="ghost" icon={t.builtin ? <Copy className="size-4" /> : <Pencil className="size-4" />} onClick={onEdit}>{t.builtin ? "Make my own version" : "Edit"}</Button>
        <Button disabled={used} icon={used ? <Check className="size-4" /> : undefined} onClick={onUse}>{used ? "In use" : "Use for new Shorts"}</Button>
      </> : undefined}>
      <div className="grid gap-5 sm:grid-cols-[220px_1fr]">
        <div className="relative mx-auto w-[200px] overflow-hidden rounded-2xl sm:w-full">
          {t.builtin ? (
            <video key={t.key} src={`/template-previews/${t.key}.mp4`} poster={`/template-previews/${t.key}.webp`} autoPlay loop playsInline muted={!sound} className="block aspect-[9/16] w-full bg-slate-900 object-cover" />
          ) : <TemplatePicture template={t} />}
          {t.builtin && (
            <button type="button" aria-pressed={sound} aria-label={sound ? "Sound off" : "Sound on"} onClick={() => setSound(!sound)}
              className="absolute bottom-2 right-2 grid size-10 place-items-center rounded-full bg-black/60 text-white">{sound ? <Volume2 className="size-4" /> : <VolumeX className="size-4" />}</button>
          )}
        </div>
        <div>
          <p className="text-[14px] leading-relaxed">{t.description}</p>
          {t.best_for && <p className="mt-1 text-[13px] text-muted">Good for: {t.best_for}</p>}
          {t.builtin && <p className="mt-1 text-[12px] text-muted">The person in this example is made by AI. In your Short it is you.</p>}
          <dl className="mt-4 divide-y divide-border border-y border-border">
            {(t.parts ?? []).map((p) => (
              <div key={p.what} className="grid grid-cols-[92px_1fr] gap-3 py-2 text-[13px]"><dt className="text-muted">{p.what}</dt><dd>{p.how}</dd></div>
            ))}
          </dl>
        </div>
      </div>
    </Modal>
  );
}
