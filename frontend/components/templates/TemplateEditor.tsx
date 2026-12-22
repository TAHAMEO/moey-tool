"use client";

import { useState } from "react";
import { Button, Field, Input, Modal, Select } from "@/components/ui";
import { useResource } from "@/lib/hooks";
import type { StyleCatalog, Template } from "@/lib/types";
import { TemplatePicture } from "./TemplatePicture";

function Colour({ label, value, onChange }: { label: string; value: string; onChange: (v: string) => void }) {
  return (
    <Field label={label}>
      {(id) => <input id={id} type="color" value={value} onChange={(e) => onChange(e.target.value.toUpperCase())} className="h-10 w-full cursor-pointer rounded-lg border border-border bg-surface p-1" />}
    </Field>
  );
}

/** Your own version of a template: the choices people change most. Everything else stays as in the one it was copied from. */
export function TemplateEditor({ template, onClose, onSave }: { template: Template; onClose: () => void; onSave: (t: Template) => Promise<void> }) {
  const { data: catalog } = useResource<StyleCatalog>("/settings/styles");
  const [t, setT] = useState<Template>(template);
  const [busy, setBusy] = useState(false);
  const style = (patch: Partial<Template["style"]>) => setT({ ...t, style: { ...t.style, ...patch } });
  return (
    <Modal open onClose={onClose} title={template.id ? "Edit your template" : "Make your own template"} wide
      footer={<>
        <Button variant="ghost" onClick={onClose}>Cancel</Button>
        <Button loading={busy} disabled={!t.name.trim()} onClick={async () => { setBusy(true); await onSave({ ...t, name: t.name.trim() }); setBusy(false); }}>Save template</Button>
      </>}>
      <div className="grid gap-5 sm:grid-cols-[170px_1fr]">
        <div className="overflow-hidden rounded-xl"><TemplatePicture template={{ ...t, builtin: false }} /></div>
        <div className="grid content-start gap-4 sm:grid-cols-2">
          <Field label="Name"><Input value={t.name} maxLength={60} onChange={(e) => setT({ ...t, name: e.target.value })} /></Field>
          <Field label="Layout">
            <Select value={t.layout} onChange={(v) => setT({ ...t, layout: v as Template["layout"] })} options={[
              { value: "auto", label: "Auto" }, { value: "fill", label: "Full screen" }, { value: "fit", label: "Whole picture, blurred sides" },
              { value: "split", label: "Two speakers, one above the other" }, { value: "headline", label: "Headline above the video" },
              { value: "stack", label: "Second video below (gameplay)" }]} />
          </Field>
          <Field label="Captions">
            <Select value={t.style.caption_style ?? "signature"} onChange={(v) => style({ caption_style: v })} options={(catalog?.animations ?? []).map((a) => ({ value: a.key, label: a.label }))} />
          </Field>
          <Field label="Font">
            <Select value={t.style.font ?? ""} onChange={(v) => style({ font: v || undefined })} options={[{ value: "", label: "The caption style's font" }, ...(catalog?.fonts ?? []).map((f) => ({ value: f.key, label: f.family }))]} />
          </Field>
          <Colour label="Text" value={t.style.text_color ?? "#FFFFFF"} onChange={(v) => style({ text_color: v })} />
          <Colour label="Spoken word" value={t.style.highlight_color ?? "#FFE500"} onChange={(v) => style({ highlight_color: v })} />
          <Colour label="Key words" value={t.style.keyword_color ?? t.style.highlight_color ?? "#FFE500"} onChange={(v) => style({ keyword_color: v })} />
          <Field label="Sound effects">
            <Select value={t.style.sfx ?? "none"} onChange={(v) => style({ sfx: v as "none" | "soft" | "full" })} options={[{ value: "none", label: "None" }, { value: "soft", label: "Soft" }, { value: "full", label: "Full" }]} />
          </Field>
          {t.layout === "headline" && (
            <>
              <Field label="Behind the video">
                <Select value={t.background === "blur" || !t.background ? "blur" : "colour"} onChange={(v) => setT({ ...t, background: v === "blur" ? "blur" : "#101820" })}
                  options={[{ value: "blur", label: "The video, blurred" }, { value: "colour", label: "One colour" }]} />
              </Field>
              {t.background && t.background !== "blur" ? <Colour label="Background colour" value={t.background} onChange={(v) => setT({ ...t, background: v })} /> : <span className="hidden sm:block" />}
              <Colour label="Headline text" value={t.title_color ?? "#111111"} onChange={(v) => setT({ ...t, title_color: v })} />
              <Colour label="Headline box" value={t.title_box ?? "#FFFFFF"} onChange={(v) => setT({ ...t, title_box: v })} />
            </>
          )}
        </div>
      </div>
    </Modal>
  );
}
