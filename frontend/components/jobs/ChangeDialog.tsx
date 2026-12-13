"use client";

import { Minus, Plus } from "lucide-react";
import { useEffect, useState } from "react";
import { useToast } from "@/components/toast";
import { Button, Field, Input, Modal, Select, Skeleton, Toggle } from "@/components/ui";
import { CLIP_FORMATS } from "@/lib/formats";
import type { ChangeResult, ProjectDetail } from "@/lib/types";
import { changeJob } from "./jobControl";

const LANGUAGES = [
  { value: "auto", label: "Detect from the audio" },
  { value: "en", label: "English" },
  { value: "ur", label: "Urdu" },
  { value: "hi", label: "Hindi" },
  { value: "pa", label: "Punjabi" },
  { value: "ar", label: "Arabic" },
  { value: "bn", label: "Bengali" },
  { value: "fa", label: "Persian" },
  { value: "tr", label: "Turkish" },
  { value: "es", label: "Spanish" },
  { value: "fr", label: "French" },
  { value: "de", label: "German" },
  { value: "pt", label: "Portuguese" },
  { value: "it", label: "Italian" },
  { value: "ja", label: "Japanese" },
];

type Choice = { count: number; min_seconds: number; max_seconds: number; burn_captions: boolean; broll: boolean; language: string;
  retranscribe: boolean };

/** The same limits as the server (services/job_change.py). */
const COUNT = { min: 1, max: 30 };
const SECONDS = { min: 5, max: 900 };

const NAMES: Record<string, string> = { english: "en", urdu: "ur", hindi: "hi", punjabi: "pa", arabic: "ar", bengali: "bn",
  persian: "fa", farsi: "fa", turkish: "tr", spanish: "es", french: "fr", german: "de", portuguese: "pt", italian: "it",
  japanese: "ja" };

/** A request's spoken language as the pipeline reads it: none given means detect it (0.8; 0.7 assumed English). */
function languageCode(value: string | undefined): string {
  const raw = (value ?? "auto").trim().toLowerCase();
  if (!raw) return "auto";
  return NAMES[raw] ?? raw.split(/[-_]/)[0];
}

function fromRequest(request: Record<string, unknown> | undefined): Choice {
  const r = request ?? {};
  const visual = (r.visual ?? {}) as { broll?: boolean };
  const languages = Array.isArray(r.languages) ? (r.languages as string[]) : [];
  return {
    count: Number(r.count ?? 5),
    min_seconds: Number(r.min_seconds ?? 15),
    max_seconds: Number(r.max_seconds ?? 59),
    burn_captions: r.burn_captions === undefined ? true : Boolean(r.burn_captions),
    broll: Boolean(visual.broll),
    language: languageCode(languages[0]),
    retranscribe: false,
  };
}

/** What a change costs: the language or Transcribe again means a new transcript; everything else reuses it. */
export function changePlan(before: Choice, after: Choice): { reuses: string; runs: string } {
  if (after.language !== before.language) {
    return { reuses: "The downloaded video and its analysis are reused.",
      runs: "The speech is transcribed again in the new language, then clips are chosen and edited." };
  }
  if (after.retranscribe) {
    return { reuses: "The downloaded video and its analysis are reused.",
      runs: "The speech is transcribed again with the current speech model, then clips are chosen and edited." };
  }
  const lengthOrCount = after.count !== before.count || after.min_seconds !== before.min_seconds || after.max_seconds !== before.max_seconds;
  if (lengthOrCount) {
    return { reuses: "The transcript and analysis are reused.",
      runs: "Only choosing the clips and editing run again; clips that stay the same are kept." };
  }
  return { reuses: "The transcript, analysis and chosen clips are reused.", runs: "The clips are edited again with the new look." };
}

export function ChangeDialog({ open, onClose, jobId, project, onChanged }: {
  open: boolean;
  onClose: () => void;
  jobId: string;
  project: ProjectDetail | null;
  onChanged: (result: ChangeResult) => void;
}) {
  const toast = useToast();
  const before = fromRequest(project?.request);
  const [choice, setChoice] = useState<Choice>(before);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const key = project ? JSON.stringify(project.request) : "";
  useEffect(() => {
    if (open) {
      setChoice(fromRequest(project?.request));
      setProblem(null);
    }
  }, [open, key]); // eslint-disable-line react-hooks/exhaustive-deps -- reset when opened or the project changed

  const set = <K extends keyof Choice>(name: K, value: Choice[K]) => setChoice((c) => ({ ...c, [name]: value }));
  const changed = (Object.keys(choice) as (keyof Choice)[]).filter((k) => choice[k] !== before[k]);
  const badLength = !(choice.min_seconds >= SECONDS.min && choice.max_seconds <= SECONDS.max && choice.min_seconds < choice.max_seconds);
  const options = LANGUAGES.some((l) => l.value === choice.language) ? LANGUAGES
    : [...LANGUAGES, { value: choice.language, label: choice.language.toUpperCase() }];
  const plan = changePlan(before, choice);

  async function apply() {
    setBusy(true);
    setProblem(null);
    try {
      const body: Record<string, unknown> = {};
      for (const k of changed) body[k] = choice[k];
      const result = await changeJob(jobId, body);
      toast("success", !result.replaced ? "Changed. The new settings are used when it gets to the clips."
        : choice.count !== before.count ? `Making ${choice.count} clips instead of ${before.count}.` : "Changed. Making the clips again.");
      onChanged(result);
      onClose();
    } catch (err) {
      setProblem(err instanceof Error ? err.message : "The change didn't go through");
    } finally {
      setBusy(false);
    }
  }

  const label = changed.length === 1 && changed[0] === "count" ? `Make ${choice.count} clips`
    : changed.length === 1 && changed[0] === "retranscribe" ? "Transcribe again" : "Apply changes";
  return (
    <Modal open={open} onClose={onClose} title="Change this video's clips" footer={
      <>
        <Button variant="ghost" onClick={onClose}>Cancel</Button>
        <Button loading={busy} disabled={!project || !changed.length || badLength} onClick={apply}>{label}</Button>
      </>
    }>
      {!project ? <div className="space-y-3"><Skeleton className="h-10" /><Skeleton className="h-10" /><Skeleton className="h-16" /></div> : (
      <div className="space-y-4">
        <Field label="Clips" group>
          <div className="flex items-center gap-2">
            <Button size="sm" variant="secondary" aria-label="Fewer clips" disabled={choice.count <= COUNT.min}
              onClick={() => set("count", Math.max(COUNT.min, choice.count - 1))}><Minus className="size-3.5" /></Button>
            <span className="w-10 text-center text-[15px] font-semibold tabular-nums" aria-live="polite">{choice.count}</span>
            <Button size="sm" variant="secondary" aria-label="More clips" disabled={choice.count >= COUNT.max}
              onClick={() => set("count", Math.min(COUNT.max, choice.count + 1))}><Plus className="size-3.5" /></Button>
            <div className="ml-2 flex gap-1">
              {[3, 6, 10].filter((n) => n !== choice.count).map((n) => (
                <button key={n} type="button" onClick={() => set("count", n)} aria-label={`${n} clips`}
                  className="rounded-lg border border-border px-2 py-1 text-[12px] text-muted transition-colors hover:border-primary hover:text-primary">{n}</button>
              ))}
            </div>
          </div>
        </Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Shortest (seconds)">
            <Input type="number" min={SECONDS.min} max={SECONDS.max - 1} value={choice.min_seconds}
              onChange={(e) => set("min_seconds", Number(e.target.value))} />
          </Field>
          <Field label="Longest (seconds)">
            <Input type="number" min={SECONDS.min + 1} max={SECONDS.max} value={choice.max_seconds}
              onChange={(e) => set("max_seconds", Number(e.target.value))} />
          </Field>
        </div>
        <div className="-mt-1 flex flex-wrap gap-1.5" role="group" aria-label="Clip lengths">
          {CLIP_FORMATS.map((f) => {
            const on = choice.min_seconds === f.min && choice.max_seconds === f.max;
            return (
              <button key={f.id} type="button" title={f.title} aria-pressed={on}
                onClick={() => { set("min_seconds", f.min); set("max_seconds", f.max); }}
                className={`rounded-lg border px-2 py-1 text-[12px] transition-colors ${on ? "border-primary bg-primary-soft text-primary" : "border-border text-muted hover:border-primary hover:text-primary"}`}>
                {f.label}
              </button>
            );
          })}
        </div>
        {badLength && <p className="-mt-2 text-[12px] text-danger">Pick a length between {SECONDS.min} and {SECONDS.max} seconds, shortest below longest.</p>}
        <Toggle checked={choice.burn_captions} onChange={(v) => set("burn_captions", v)} label="Captions on the video" />
        <Toggle checked={choice.broll} onChange={(v) => set("broll", v)} label="B-roll"
          description="Cut-away pictures from your own library over the talk." />
        <Field label="Spoken language">
          <Select value={choice.language} onChange={(v) => set("language", v)} options={options} />
        </Field>
        <Toggle checked={choice.retranscribe} onChange={(v) => set("retranscribe", v)} label="Transcribe again"
          description="Make a new transcript with the current speech model, even though one is saved: after changing the speech model, or when words came out wrong." />
        {changed.length > 0 && (
          <div className="rounded-xl bg-surface-2 px-3 py-2.5 text-[12px] text-muted">
            <p>{plan.reuses}</p>
            <p className="mt-0.5">{plan.runs}</p>
          </div>
        )}
        {problem && <p role="alert" className="rounded-xl bg-danger-soft px-3 py-2 text-[13px] text-danger">{problem}</p>}
      </div>
      )}
    </Modal>
  );
}
