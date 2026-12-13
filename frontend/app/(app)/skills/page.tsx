"use client";

import { ChevronDown, Plus, RotateCcw, Sparkles, Trash2, Wand2 } from "lucide-react";
import { useMemo, useState } from "react";
import { Chips } from "@/components/settings/shared";
import { Badge } from "@/components/status";
import { useToast } from "@/components/toast";
import { previousValues } from "@/components/settings/shared";
import { Button, Card, EmptyState, ErrorState, Field, Input, LinkButton, Modal, PageHeader, Select, Skeleton, Tabs, Textarea, Toggle } from "@/components/ui";
import { api, timeAgo } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useResource } from "@/lib/hooks";
import type { EditingSkill, SkillTask } from "@/lib/types";

const TASK_LABELS: Record<SkillTask, string> = {
  select: "Choosing moments", edit: "Editing", copy: "Titles & captions", strategy: "Posting strategy",
};
const CATEGORIES = ["selection", "hook", "story", "editing", "captions", "titles", "audio", "visual", "platform", "growth"];

type Filter = "all" | SkillTask | "mine";
type Draft = { slug?: string; name: string; category: string; tasks: SkillTask[]; keywords: string; instructions: string };

const EMPTY: Draft = { name: "", category: "editing", tasks: ["edit"], keywords: "", instructions: "" };

export default function SkillsPage() {
  const toast = useToast();
  const { can } = useAuth();
  const editor = can("editor");
  const { data, error, loading, reload } = useResource<{ skills: EditingSkill[] }>("/skills");
  const [filter, setFilter] = useState<Filter>("all");
  const [editing, setEditing] = useState<Draft | null>(null);
  const skills = useMemo(() => data?.skills ?? [], [data]);
  const shown = skills.filter((s) => filter === "all" || (filter === "mine" ? !s.bundled || s.customized : s.tasks.includes(filter)));

  async function save(patch: Partial<EditingSkill>, slug: string) {
    const skill = skills.find((s) => s.slug === slug);
    const before = previousValues(skill as unknown as Record<string, unknown> | undefined, patch);
    try {
      await api(`/skills/${slug}`, { method: "PATCH", body: patch });
      reload();
      toast("success", `${skill?.name ?? "Skill"}: saved.`, before ? {
        undo: async () => {
          await api(`/skills/${slug}`, { method: "PATCH", body: before });
          reload();
        },
      } : undefined);
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not save");
    }
  }

  return (
    <div className="mx-auto max-w-5xl px-4 py-8 sm:px-6">
      <PageHeader title="Editing skills"
        description="The editing know-how the AI applies when it picks moments, edits clips, writes titles and plans posts. Turn skills off, rewrite them in your own words, or add your own — or just tell Brain Chat “make a skill: …”."
        action={editor ? <Button icon={<Plus className="size-4" />} onClick={() => setEditing({ ...EMPTY })}>New skill</Button> : undefined} />
      <Tabs value={filter} onChange={setFilter} tabs={[
        { value: "all", label: "All", count: skills.length },
        ...(Object.keys(TASK_LABELS) as SkillTask[]).map((t) => ({ value: t, label: TASK_LABELS[t], count: skills.filter((s) => s.tasks.includes(t)).length })),
        { value: "mine", label: "Mine", count: skills.filter((s) => !s.bundled || s.customized).length },
      ]} />
      {!data && error ? (
        <ErrorState title="Couldn't load the skills" message={error} onRetry={reload} />
      ) : loading && !data ? (
        <div className="mt-4 space-y-3">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-20" />)}</div>
      ) : shown.length === 0 ? (
        <EmptyState icon={<Wand2 className="size-5" />} title="No skills here yet"
          description="Add a skill with your own house rules, or ask Brain Chat to make one."
          action={editor ? (
            <div className="flex flex-wrap justify-center gap-2">
              <Button size="sm" icon={<Plus className="size-4" />} onClick={() => setEditing({ ...EMPTY })}>New skill</Button>
              <LinkButton size="sm" variant="secondary" href={`/?say=${encodeURIComponent("Make a skill: ")}`}>Ask Brain Chat</LinkButton>
            </div>
          ) : undefined} />
      ) : (
        <div className="mt-4 space-y-3">
          {shown.map((skill) => (
            <SkillCard key={skill.slug} skill={skill} editor={editor} admin={can("admin")} onToggle={(v) => save({ enabled: v }, skill.slug)}
              onEdit={() => setEditing({ slug: skill.slug, name: skill.name, category: skill.category, tasks: skill.tasks,
                keywords: skill.keywords.join(", "), instructions: skill.instructions })}
              onChanged={reload} />
          ))}
        </div>
      )}
      {editing && <SkillEditor draft={editing} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); reload(); }} />}
    </div>
  );
}

function SkillCard({ skill, editor, admin, onToggle, onEdit, onChanged }: {
  skill: EditingSkill; editor: boolean; admin: boolean; onToggle: (v: boolean) => void; onEdit: () => void; onChanged: () => void;
}) {
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const settings = Object.entries(skill.settings ?? {});

  async function remove() {
    const reset = skill.bundled;
    if (!window.confirm(reset ? "Put this skill back as it was shipped?" : "Delete this skill?")) return;
    try {
      await api(`/skills/${skill.slug}`, { method: "DELETE" });
      toast("success", reset ? "Skill reset." : "Skill deleted.");
      onChanged();
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not change the skill");
    }
  }

  async function applySettings() {
    try {
      const res = await api<{ applied: Record<string, unknown>; skipped: Record<string, string> }>(`/skills/${skill.slug}/apply-settings`, { method: "POST" });
      const n = Object.keys(res.applied).length;
      const skipped = Object.entries(res.skipped);
      toast(n ? "success" : "info", `${n} setting${n === 1 ? "" : "s"} applied.${skipped.length ? ` Not changed: ${skipped.map(([k, why]) => `${k} (${why})`).join("; ")}.` : ""}`);
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not apply the settings");
    }
  }

  return (
    <Card className="p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <button className="min-w-0 flex-1 text-left" onClick={() => setOpen(!open)} aria-expanded={open}>
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-[14px] font-medium">{skill.name}</span>
            {skill.always.length > 0 && <Badge tone="primary">Core rule</Badge>}
            {!skill.bundled && <Badge tone="info">Yours</Badge>}
            {skill.customized && <Badge tone="info">Edited</Badge>}
            {skill.tasks.map((t) => <Badge key={t}>{TASK_LABELS[t]}</Badge>)}
          </div>
          <p className="mt-1 line-clamp-1 text-[12px] text-muted">
            {skill.uses ? `Used ${skill.uses} time${skill.uses === 1 ? "" : "s"}${skill.last_used_at ? `, last ${timeAgo(skill.last_used_at)}` : ""}` : "Not used yet"}
            {skill.keywords.length > 0 && <> · when: {skill.keywords.slice(0, 6).join(", ")}{skill.keywords.length > 6 ? "…" : ""}</>}
          </p>
        </button>
        <div className="flex items-center gap-2">
          <Toggle checked={skill.enabled} disabled={!editor} onChange={onToggle} label={skill.enabled ? "On" : "Off"} aria-label={`Use ${skill.name}`} />
          <ChevronDown className={`size-4 text-muted transition-transform ${open ? "rotate-180" : ""}`} />
        </div>
      </div>
      {open && (
        <div className="mt-3 space-y-3 border-t border-border pt-3">
          <p className="whitespace-pre-wrap text-[13px] leading-relaxed">{skill.instructions}</p>
          {settings.length > 0 && (
            <div className="text-[12px] text-muted">
              Recommended settings: {settings.map(([k, v]) => `${k.replace(/_/g, " ")} = ${String(v)}`).join(" · ")}
            </div>
          )}
          {editor && (
            <div className="flex flex-wrap gap-2">
              <Button size="sm" variant="secondary" onClick={onEdit}>Edit</Button>
              {settings.length > 0 && admin && <Button size="sm" variant="secondary" icon={<Sparkles className="size-3.5" />} onClick={applySettings}>Apply its settings</Button>}
              {(skill.customized || !skill.bundled) && (
                <Button size="sm" variant="ghost" icon={skill.bundled ? <RotateCcw className="size-3.5" /> : <Trash2 className="size-3.5" />} onClick={remove}>
                  {skill.bundled ? "Reset to shipped" : "Delete"}
                </Button>
              )}
            </div>
          )}
        </div>
      )}
    </Card>
  );
}

function SkillEditor({ draft, onClose, onSaved }: { draft: Draft; onClose: () => void; onSaved: () => void }) {
  const toast = useToast();
  const [form, setForm] = useState<Draft>(draft);
  const [describe, setDescribe] = useState("");
  const [busy, setBusy] = useState<"save" | "draft" | null>(null);
  const set = (patch: Partial<Draft>) => setForm({ ...form, ...patch });

  async function aiDraft() {
    setBusy("draft");
    try {
      const res = await api<{ draft: { name: string; category: string; tasks: SkillTask[]; keywords: string[]; instructions: string }; model: string }>(
        "/skills/draft", { method: "POST", body: { description: describe } });
      setForm({ ...form, name: res.draft.name, category: res.draft.category, tasks: res.draft.tasks,
        keywords: res.draft.keywords.join(", "), instructions: res.draft.instructions });
      toast("success", `Drafted by ${res.model} — check it, then save.`);
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not draft the skill");
    } finally {
      setBusy(null);
    }
  }

  async function save() {
    setBusy("save");
    const body = { name: form.name, category: form.category, tasks: form.tasks, instructions: form.instructions,
      keywords: form.keywords.split(",").map((k) => k.trim()).filter(Boolean) };
    try {
      await api(form.slug ? `/skills/${form.slug}` : "/skills", { method: form.slug ? "PATCH" : "POST", body });
      toast("success", "Skill saved — the AI uses it from now on.");
      onSaved();
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not save the skill");
    } finally {
      setBusy(null);
    }
  }

  return (
    <Modal open onClose={onClose} wide title={form.slug ? "Edit skill" : "New skill"}
      footer={<><Button variant="ghost" onClick={onClose}>Cancel</Button>
        <Button loading={busy === "save"} disabled={!form.name.trim() || form.instructions.trim().length < 20 || !form.tasks.length} onClick={save}>Save skill</Button></>}>
      <div className="space-y-4">
        {!form.slug && (
          <Field label="Describe it and let the AI draft it" hint="the AI writes the rules; you check them" className="rounded-xl border border-dashed border-border p-3">
            <Textarea rows={2} value={describe} onChange={(e) => setDescribe(e.target.value)}
              placeholder="e.g. For my cooking channel: show the finished dish in the first second and keep every step under 5 seconds" />
            <Button size="sm" variant="secondary" className="mt-2" icon={<Wand2 className="size-3.5" />} loading={busy === "draft"}
              disabled={describe.trim().length < 5} onClick={aiDraft}>Draft with AI</Button>
          </Field>
        )}
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Name"><Input value={form.name} onChange={(e) => set({ name: e.target.value })} maxLength={80} /></Field>
          <Field label="Kind"><Select value={form.category} onChange={(v) => set({ category: v })} options={CATEGORIES.map((c) => ({ value: c, label: c[0].toUpperCase() + c.slice(1) }))} /></Field>
        </div>
        <Field label="Used when the AI is…" group>
          <Chips value={form.tasks} onChange={(tasks) => set({ tasks })} options={(Object.keys(TASK_LABELS) as SkillTask[]).map((t) => ({ value: t, label: TASK_LABELS[t] }))} />
        </Field>
        <Field label="Keywords" hint="comma separated — the skill is used when the video or request mentions them">
          <Input value={form.keywords} onChange={(e) => set({ keywords: e.target.value })} placeholder="cooking, recipe, kitchen" />
        </Field>
        <Field label="Rules" hint={`${form.instructions.length}/1500`}>
          <Textarea rows={7} value={form.instructions} maxLength={1500} onChange={(e) => set({ instructions: e.target.value })}
            placeholder="Concrete rules, e.g. “Open on the finished dish. Keep each step under 5 seconds. Put the ingredient amounts on screen.”" />
        </Field>
      </div>
    </Modal>
  );
}
