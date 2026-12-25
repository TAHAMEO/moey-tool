"use client";

import clsx from "clsx";
import { Check, Copy, Download, Pencil, Trash2, Upload, Wand2, X } from "lucide-react";
import { useMemo, useRef, useState } from "react";
import { useSettingsSaver } from "@/components/settings/shared";
import { TemplateEditor } from "@/components/templates/TemplateEditor";
import { TemplatePicture } from "@/components/templates/TemplatePicture";
import { useToast } from "@/components/toast";
import { Button, ErrorState, PageHeader, Skeleton } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { useResource } from "@/lib/hooks";
import type { AllSettings, Template, TemplateCatalog } from "@/lib/types";

const CATEGORIES: { key: string; label: string }[] = [
  { key: "", label: "All" }, { key: "podcast", label: "Podcast" }, { key: "education", label: "Teaching" }, { key: "business", label: "Business" },
  { key: "story", label: "Stories" }, { key: "motivation", label: "Motivation" }, { key: "entertainment", label: "Fun and gaming" },
  { key: "meme", label: "Memes" }, { key: "animated", label: "Animated" }, { key: "news", label: "News" }, { key: "minimal", label: "Clean" }, { key: "mine", label: "Mine" },
];

/** 0.8.0: ready-made templates. One click decides the layout, captions, colours, pacing and sound of new Shorts. */
export default function TemplatesPage() {
  const toast = useToast();
  const { can } = useAuth();
  const editable = can("admin");
  const { data, error, reload } = useResource<TemplateCatalog>("/settings/templates");
  const { data: settings, reload: reloadSettings } = useResource<AllSettings>("/settings");
  const save = useSettingsSaver(() => { reload(); reloadSettings(); });
  const file = useRef<HTMLInputElement>(null);
  const [category, setCategory] = useState("");
  const [editing, setEditing] = useState<Template | null>(null);
  const custom = settings?.clips.custom_templates ?? [];
  const templates = useMemo(() => data?.templates ?? [], [data]);
  const shown = templates.filter((t) => !category || (category === "mine" ? !t.builtin : t.category === category));
  const present = CATEGORIES.filter((c) => !c.key || templates.some((t) => (c.key === "mine" ? !t.builtin : t.category === c.key)));
  const current = data?.current ?? "";
  const chosen = templates.find((t) => t.key === current);

  const choose = (key: string) => editable && key !== current && void save("clips", { template: key });

  function strip(t: Template): Template {
    const { key: _key, builtin: _builtin, ...rest } = t;
    return rest;
  }
  async function keep(t: Template) {
    const clean = strip(t);
    return save("clips", { custom_templates: [...custom.filter((x) => x.id !== clean.id), clean] });
  }
  async function upload(f: File) {
    try {
      const t = JSON.parse(await f.text()) as Template;
      if (!t || typeof t !== "object" || !t.name || !t.style) throw new Error("That file is not a CLIPFORGE template.");
      if (await keep(t)) setCategory("");
    } catch (err) {
      toast("error", err instanceof SyntaxError ? "That file is not a CLIPFORGE template." : err instanceof Error ? err.message : "Could not add the template");
    }
  }
  function download(t: Template) {
    const url = URL.createObjectURL(new Blob([JSON.stringify(strip(t), null, 2)], { type: "application/json" }));
    Object.assign(document.createElement("a"), { href: url, download: `${t.name.toLowerCase().replace(/[^a-z0-9]+/g, "-")}.cftemplate` }).click();
    URL.revokeObjectURL(url);
  }
  async function remove(t: Template) {
    if (!window.confirm(`Delete your template “${t.name}”?`)) return;
    await save("clips", { custom_templates: custom.filter((x) => x.id !== t.id), ...(current === t.key ? { template: "" } : {}) });
  }

  return (
    <div className="mx-auto max-w-6xl px-4 py-8 sm:px-6">
      <PageHeader title="Templates" description="Pick a look once and every new Short uses it. You can still choose another one for a single video or clip."
        action={editable ? (
          <>
            <input ref={file} type="file" accept=".cftemplate,.json,application/json" className="hidden"
              onChange={(e) => { const f = e.target.files?.[0]; if (f) void upload(f); e.target.value = ""; }} />
            <Button size="sm" variant="secondary" icon={<Upload className="size-3.5" />} onClick={() => file.current?.click()}>Add from a file</Button>
          </>
        ) : undefined} />

      <div className="mb-6 flex flex-wrap items-center gap-3 rounded-2xl border border-border bg-surface p-3 pl-4">
        <p className="min-w-0 flex-1 text-[14px]">
          <span className="text-muted">New Shorts use: </span>
          <span className="font-semibold">{current === "auto" ? "Auto, the best template for each clip" : chosen ? chosen.name : "no template (your Video editing settings)"}</span>
        </p>
        <Button size="sm" variant={current === "auto" ? "primary" : "secondary"} disabled={!editable} icon={<Wand2 className="size-3.5" />} onClick={() => choose("auto")}>Auto</Button>
        {current && <Button size="sm" variant="ghost" disabled={!editable} icon={<X className="size-3.5" />} onClick={() => choose("")}>Use no template</Button>}
      </div>

      <div className="mb-5 flex flex-wrap gap-1.5" role="group" aria-label="Kind of video">
        {present.map((c) => (
          <button key={c.key} type="button" aria-pressed={category === c.key} onClick={() => setCategory(c.key)}
            className={clsx("rounded-full px-3.5 py-1.5 text-[13px] font-medium transition-colors",
              category === c.key ? "bg-text text-bg" : "bg-surface-2 text-muted hover:text-text")}>
            {c.label}
          </button>
        ))}
      </div>

      {!data && error && <ErrorState title="Couldn't load the templates" message={error} onRetry={reload} />}
      {!data && !error && <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-4">{[0, 1, 2, 3].map((k) => <Skeleton key={k} className="aspect-[4/3]" />)}</div>}
      <ul className="grid grid-cols-2 items-end gap-x-4 gap-y-7 sm:grid-cols-3 lg:grid-cols-4">
        {shown.map((t) => {
          const on = t.key === current;
          return (
            <li key={t.key} className="group">
              <button type="button" disabled={!editable} aria-pressed={on} onClick={() => choose(t.key!)}
                className={clsx("relative block w-full overflow-hidden rounded-2xl text-left ring-offset-2 ring-offset-bg transition-shadow disabled:cursor-default",
                  on ? "ring-2 ring-primary" : "ring-1 ring-border hover:shadow-pop")}>
                <TemplatePicture template={t} />
                {on && <span className="absolute right-2 top-2 grid size-7 place-items-center rounded-full bg-primary text-primary-fg"><Check className="size-4" aria-label="In use" /></span>}
              </button>
              <div className="mt-2.5 flex items-start justify-between gap-1">
                <p className="text-[14px] font-semibold leading-tight">{t.name}</p>
                <span className="-mr-1 -mt-0.5 flex shrink-0">
                  {editable && (
                    <IconButton label={t.builtin ? `Make my own version of ${t.name}` : `Edit ${t.name}`} onClick={() => setEditing(t.builtin ? { ...strip(t), id: undefined, name: `My ${t.name}` } : t)}>
                      {t.builtin ? <Copy className="size-3.5" /> : <Pencil className="size-3.5" />}
                    </IconButton>
                  )}
                  <IconButton label={`Save ${t.name} as a file`} onClick={() => download(t)}><Download className="size-3.5" /></IconButton>
                  {!t.builtin && editable && <IconButton label={`Delete ${t.name}`} onClick={() => void remove(t)}><Trash2 className="size-3.5" /></IconButton>}
                </span>
              </div>
              <p className="mt-0.5 text-[12px] leading-snug text-muted">{t.best_for || t.description}</p>
            </li>
          );
        })}
      </ul>
      {editing && <TemplateEditor template={editing} onClose={() => setEditing(null)} onSave={async (t) => { if (await keep(t)) setEditing(null); }} />}
    </div>
  );
}

function IconButton({ label, onClick, children }: { label: string; onClick: () => void; children: React.ReactNode }) {
  return (
    <button type="button" aria-label={label} title={label} onClick={onClick}
      className="rounded-lg p-1.5 text-faint transition-colors hover:bg-surface-2 hover:text-text">{children}</button>
  );
}
