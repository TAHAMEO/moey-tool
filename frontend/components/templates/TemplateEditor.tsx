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
export function TemplateEditor({ template, found, onClose, onSave }: { template: Template; /** what was understood, for a template just made from words or a video */ found?: string[]; onClose: () => void; onSave: (t: Template) => Promise<void> }) {
  const { data: catalog } = useResource<StyleCatalog>("/settings/styles");
  const [t, setT] = useState<Template>(template);
  const [busy, setBusy] = useState(false);
  const style = (patch: Partial<Template["style"]>) => setT({ ...t, style: { ...t.style, ...patch } });
  const set = (key: string) => t.settings?.[key];
  return (
    <Modal open onClose={onClose} title={template.id ? "Edit your template" : "Make your own template"} wide
      footer={<>
        <Button variant="ghost" onClick={onClose}>Cancel</Button>
        <Button loading={busy} disabled={!t.name.trim()} onClick={async () => { setBusy(true); await onSave({ ...t, name: t.name.trim() }); setBusy(false); }}>Save template</Button>
      </>}>
      {!!found?.length && <p className="mb-4 rounded-xl bg-primary-soft px-3.5 py-2.5 text-[13px]"><span className="font-semibold">Understood: </span>{found.join(", ")}. Change anything below.</p>}
      <div className="grid gap-5 sm:grid-cols-[170px_1fr]">
        <div className="overflow-hidden rounded-xl"><TemplatePicture template={{ ...t, builtin: false }} /></div>
        <div className="grid content-start gap-4 sm:grid-cols-2">
          <Field label="Name"><Input value={t.name} maxLength={60} onChange={(e) => setT({ ...t, name: e.target.value })} /></Field>
          <Field label="Layout">
            <Select value={t.layout} onChange={(v) => setT({ ...t, layout: v as Template["layout"] })} options={[
              { value: "auto", label: "Auto" }, { value: "fill", label: "Full screen" }, { value: "fit", label: "Whole picture, blurred sides" },
              { value: "split", label: "Two speakers, one above the other" }, { value: "headline", label: "Headline above the video" },
              { value: "stack", label: "Second video below (gameplay)" }, { value: "explain", label: "Moving pictures above, you underneath" },
              { value: "title", label: "Full screen, headline stays on top" }, { value: "card", label: "Round card on a page, like a post" }]} />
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
          <Field label="Zooms and pace">
            <Select value={t.style.pacing ? "fast" : t.style.motion ?? "auto"} options={[{ value: "auto", label: "Decided for each clip" }, { value: "off", label: "Still" }, { value: "subtle", label: "Gentle" }, { value: "normal", label: "Normal" }, { value: "fast", label: "Fast" }]}
              onChange={(v) => style({ motion: v === "auto" ? undefined : v === "fast" ? "strong" : v as "off" | "subtle" | "normal", pacing: v === "fast" ? true : undefined })} />
          </Field>
          <Field label="Colours of the picture">
            <Select value={t.style.look ?? ""} onChange={(v) => style({ look: v || undefined })} options={[{ value: "", label: "Natural" }, { value: "cinematic", label: "Cinema" }, { value: "warm", label: "Warm" }, { value: "cool", label: "Cool" },
              { value: "moody", label: "Dark and moody" }, { value: "vivid", label: "Strong colours" }, { value: "film", label: "Film" }, { value: "vintage", label: "Old tape" }, { value: "bw", label: "Black and white" }]} />
          </Field>
          <Field label="Memes and animation">
            <Select value={set("memes") === "more" || set("memes") === "on" ? "memes" : set("animated_scenes") === "full" ? "full" : set("animated_scenes") === "busy" ? "busy" : "auto"}
              options={[{ value: "auto", label: "Decided for each clip" }, { value: "memes", label: "Memes and funny effects" }, { value: "busy", label: "Many animated scenes" }, { value: "full", label: "Only animation, no face" }]}
              onChange={(v) => { const { memes: _m, reactions: _r, animated_scenes: _a, ...rest } = t.settings ?? {};
                setT({ ...t, settings: { ...rest, ...(v === "memes" ? { memes: "more", reactions: "on" } : v === "auto" ? {} : { animated_scenes: v }) } }); }} />
          </Field>
          {t.layout === "stack" && (
            <Field label="Video below" hint="when your library has none">
              <Select value={t.second || "run"} onChange={(v) => setT({ ...t, second: v as Template["second"] })} options={[{ value: "run", label: "Ball run" }, { value: "pendulum", label: "Pendulum wave" }, { value: "arcs", label: "Bouncing arcs" }]} />
            </Field>
          )}
          {(t.layout === "title" || t.layout === "card" || t.layout === "headline") && (
            <Field label="Headline">
              <Select value={t.title ?? "box"} onChange={(v) => setT({ ...t, title: v as Template["title"] })} options={[{ value: "box", label: "In a box" }, { value: "plain", label: "Plain words" }, { value: "question", label: "Question card" }, { value: "post", label: "Like a post" }]} />
            </Field>
          )}
          {t.layout === "title" && <><Colour label="Headline text" value={t.title_color ?? "#111111"} onChange={(v) => setT({ ...t, title_color: v })} /><Colour label="Headline box" value={t.title_box ?? "#FFFFFF"} onChange={(v) => setT({ ...t, title_box: v })} /></>}
          {(t.layout === "headline" || t.layout === "card") && (
            <>
              <Field label="Behind the video">
                <Select value={t.background === "blur" || !t.background ? "blur" : "colour"} onChange={(v) => setT({ ...t, background: v === "blur" ? "blur" : "#101820" })}
                  options={[{ value: "blur", label: "The video, blurred" }, { value: "colour", label: "One colour" }]} />
              </Field>
              {t.background && t.background !== "blur" ? <Colour label="Background colour" value={t.background.split(",")[0]} onChange={(v) => setT({ ...t, background: [v, ...t.background!.split(",").slice(1)].join(",") })} /> : <span className="hidden sm:block" />}
              <Colour label="Headline text" value={t.title_color ?? "#111111"} onChange={(v) => setT({ ...t, title_color: v })} />
              <Colour label="Headline box" value={t.title_box ?? "#FFFFFF"} onChange={(v) => setT({ ...t, title_box: v })} />
            </>
          )}
        </div>
      </div>
    </Modal>
  );
}
