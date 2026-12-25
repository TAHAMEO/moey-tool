"use client";

import clsx from "clsx";
import { Check, Copy, Download, Pencil, Plus, Trash2, Wand2, X } from "lucide-react";
import { useMemo, useState } from "react";
import { useSettingsSaver } from "@/components/settings/shared";
import { AddTemplate } from "@/components/templates/AddTemplate";
import { TemplateEditor } from "@/components/templates/TemplateEditor";
import { TemplatePicture } from "@/components/templates/TemplatePicture";
import { TemplateSheet } from "@/components/templates/TemplateSheet";
import { Button, ErrorState, PageHeader, Skeleton } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { useResource } from "@/lib/hooks";
import type { AllSettings, Template, TemplateCatalog } from "@/lib/types";

const CATEGORIES: { key: string; label: string }[] = [
  { key: "", label: "All" }, { key: "viral", label: "Viral now" }, { key: "podcast", label: "Podcast" }, { key: "education", label: "Teaching" }, { key: "business", label: "Business" },
  { key: "story", label: "Stories" }, { key: "motivation", label: "Motivation" }, { key: "entertainment", label: "Fun and gaming" },
  { key: "meme", label: "Memes" }, { key: "animated", label: "Animated" }, { key: "news", label: "News" }, { key: "minimal", label: "Clean" }, { key: "mine", label: "Mine" },
];

/** 0.8.0: ready-made templates. One click decides the layout, captions, colours, pacing and sound of new Shorts. */
export default function TemplatesPage() {
  const { can } = useAuth();
  const editable = can("admin");
  const { data, error, reload } = useResource<TemplateCatalog>("/settings/templates");
  const { data: settings, reload: reloadSettings } = useResource<AllSettings>("/settings");
  const save = useSettingsSaver(() => { reload(); reloadSettings(); });
  const [adding, setAdding] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  const [found, setFound] = useState<string[]>([]);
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
    const { key: _key, builtin: _builtin, parts: _parts, ...rest } = t;
    return rest;
  }
  async function keep(t: Template) {
    const clean = strip(t);
    return save("clips", { custom_templates: [...custom.filter((x) => x.id !== clean.id), clean] });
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

  const edit = (t: Template) => { setOpen(null); setFound([]); setEditing(t.builtin ? { ...strip(t), id: undefined, name: `My ${t.name}` } : t); };
  const looking = templates.find((t) => t.key === open);

  return (
    <div className="mx-auto max-w-6xl px-4 py-8 sm:px-6">
      <PageHeader title="Templates" description="A template edits the whole Short: screen, cuts, camera, colours, captions and sound. Pick one and every new Short uses it, or choose another for a single video or clip."
        action={editable ? (
          <Button size="sm" icon={<Plus className="size-3.5" />} onClick={() => setAdding(true)}>Add your own</Button>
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
      {!data && !error && <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-4">{[0, 1, 2, 3].map((k) => <Skeleton key={k} className="aspect-[9/16]" />)}</div>}
      <ul className="grid grid-cols-2 items-end gap-x-4 gap-y-7 sm:grid-cols-3 lg:grid-cols-4">
        {shown.map((t) => {
          const on = t.key === current;
          return (
            <li key={t.key} className="group">
              <button type="button" aria-label={`${t.name}: look inside`} onClick={() => setOpen(t.key!)}
                className={clsx("relative block w-full overflow-hidden rounded-2xl text-left ring-offset-2 ring-offset-bg transition-shadow disabled:cursor-default",
                  on ? "ring-2 ring-primary" : "ring-1 ring-border hover:shadow-pop")}>
                <TemplatePicture template={t} />
                {on && <span className="absolute right-2 top-2 grid size-7 place-items-center rounded-full bg-primary text-primary-fg"><Check className="size-4" aria-label="In use" /></span>}
              </button>
              <div className="mt-2.5 flex items-start justify-between gap-1">
                <p className="text-[14px] font-semibold leading-tight">{t.name}</p>
                <span className="-mr-1 -mt-0.5 flex shrink-0">
                  {editable && (
                    <IconButton label={t.builtin ? `Make my own version of ${t.name}` : `Edit ${t.name}`} onClick={() => edit(t)}>
                      {t.builtin ? <Copy className="size-3.5" /> : <Pencil className="size-3.5" />}
                    </IconButton>
                  )}
                  <IconButton label={`Save ${t.name} as a file`} onClick={() => download(t)}><Download className="size-3.5" /></IconButton>
                  {!t.builtin && editable && <IconButton label={`Delete ${t.name}`} onClick={() => void remove(t)}><Trash2 className="size-3.5" /></IconButton>}
                </span>
              </div>
              <p className="mt-0.5 text-[12px] leading-snug text-muted">{t.best_for || t.description}</p>
              {editable && !on && <button type="button" onClick={() => choose(t.key!)} className="mt-1.5 text-[13px] font-semibold text-primary hover:underline" aria-label={`Use ${t.name}`}>Use</button>}
              {on && <p className="mt-1.5 text-[13px] font-semibold text-muted">In use</p>}
            </li>
          );
        })}
      </ul>
      {looking && <TemplateSheet template={looking} used={looking.key === current} editable={editable} onClose={() => setOpen(null)} onEdit={() => edit(looking)} onUse={() => { choose(looking.key!); setOpen(null); }} />}
      {adding && <AddTemplate onClose={() => setAdding(false)} onDraft={(t, said) => { setAdding(false); setFound(said); setEditing({ ...t, id: undefined }); }} />}
      {editing && <TemplateEditor template={editing} found={found} onClose={() => setEditing(null)} onSave={async (t) => { if (await keep(t)) { setEditing(null); if (!t.id) setCategory("mine"); } }} />}
    </div>
  );
}

function IconButton({ label, onClick, children }: { label: string; onClick: () => void; children: React.ReactNode }) {
  return (
    <button type="button" aria-label={label} title={label} onClick={onClick}
      className="rounded-lg p-1.5 text-faint transition-colors hover:bg-surface-2 hover:text-text">{children}</button>
  );
}
