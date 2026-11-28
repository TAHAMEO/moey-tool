"use client";

import { Badge } from "@/components/status";
import { Card } from "@/components/ui";
import type { Chapter, Clip, EditorialTimeline, Render } from "@/lib/types";

const ROLE_LABEL: Record<string, string> = {
  hook: "Hook", context: "Context", development: "Development", payoff: "Payoff", resolution: "Ending",
  setup: "Setup", punchline: "Punchline", reaction: "Reaction", body: "Body",
};
const MODE_LABEL: Record<string, string> = { perfect30: "Perfect 30s", funny: "Funny", standard: "Standard" };

function clock(s: number): string {
  const m = Math.floor(s / 60);
  return `${m}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
}

/** The editorial timeline of a clip: the segments in play order, why, and how it was decided. */
export function EditorialPanel({ clip }: { clip: Clip }) {
  const raw = clip.editorial;
  if (!raw) return null;
  const superseded = "superseded" in raw;
  const t: EditorialTimeline = superseded ? raw.superseded : raw;
  if (!t?.segments?.length) return null;
  const byModel = t.method.includes("llm:");
  const spoken = t.segments.reduce((sum, s) => sum + (s.end_s - s.start_s), 0);
  return (
    <div className="mt-4 rounded-xl border border-border p-3">
      <div className="flex flex-wrap items-center gap-2 text-[12px]">
        <Badge tone="primary">{MODE_LABEL[t.mode] ?? t.mode}</Badge>
        <span className="text-muted">{spoken.toFixed(0)}s of speech{t.target_s ? ` · target ${t.target_s.toFixed(0)}s` : ""}</span>
        <span className="text-muted">· {byModel ? `decided by ${t.method.split("llm:")[1]}` : "rule-based editor"}</span>
        {t.chapter_title && <span className="text-muted">· chapter “{t.chapter_title}”</span>}
        {superseded && <Badge tone="warning">You changed the bounds — rendered as a plain clip</Badge>}
      </div>
      <ol className="mt-2 space-y-1.5">
        {t.segments.map((s, i) => (
          <li key={i} className="text-[12px] sm:flex sm:gap-2">
            <span className="font-medium sm:w-24 sm:shrink-0">{ROLE_LABEL[s.role] ?? s.role}</span>
            <span className="ml-2 tabular-nums text-faint sm:ml-0 sm:w-24 sm:shrink-0">{clock(s.start_s)}–{clock(s.end_s)}</span>
            <span className="block text-muted sm:inline">{s.text.length > 140 ? `${s.text.slice(0, 140)}…` : s.text}</span>
          </li>
        ))}
      </ol>
      {t.rationale.length > 0 && (
        <ul className="mt-2 list-disc space-y-0.5 pl-5 text-[12px] text-muted">
          {t.rationale.slice(0, 6).map((r) => <li key={r}>{r}</li>)}
        </ul>
      )}
      {t.warnings.length > 0 && (
        <ul className="mt-2 space-y-0.5 text-[12px] text-warning">{t.warnings.map((w) => <li key={w}>⚠ {w}</li>)}</ul>
      )}
    </div>
  );
}

/** The recording's chapters (topics), found before any clip was chosen. */
export function ChapterList({ chapters }: { chapters: Chapter[] }) {
  if (!chapters.length) return null;
  return (
    <Card className="mb-6 p-4">
      <p className="text-[13px] font-semibold">Chapters</p>
      <ol className="mt-2 space-y-1.5">
        {chapters.map((c) => (
          <li key={c.index} className="flex gap-3 text-[13px]">
            <span className="w-20 shrink-0 tabular-nums text-faint">{clock(c.start_s)}–{clock(c.end_s)}</span>
            <span>
              <span className="font-medium">{c.title}</span>
              {c.summary && <span className="text-muted"> — {c.summary}</span>}
            </span>
          </li>
        ))}
      </ol>
    </Card>
  );
}

const MOTION_LABEL: Record<string, string> = { push_in: "Push-in", punch_in: "Punch-in", pace_punch: "Pacing cut" };

/** What the visual editor did to one render, each with its reason. */
export function VisualPanel({ render }: { render: Render }) {
  const e = render.edits;
  const motion = e.motion ?? [];
  const broll = e.broll ?? [];
  const suggestions = e.visual?.broll_suggestions ?? [];
  const pacing = e.visual?.pacing;
  if (!motion.length && !broll.length && !e.layout && !suggestions.length && !(e.visual?.notes ?? []).length) return null;
  return (
    <div className="mt-4 rounded-xl border border-border p-3 text-[12px]">
      <p className="font-semibold">Visual edits <span className="font-normal text-faint">· times in the finished clip</span></p>
      {e.layout && <p className="mt-1 text-muted">Split-screen — {e.layout.reason}</p>}
      {motion.length > 0 && (
        <ul className="mt-1 space-y-0.5">
          {motion.map((m, i) => (
            <li key={i} className="sm:flex sm:gap-2">
              <span className="font-medium sm:w-24 sm:shrink-0">{MOTION_LABEL[m.kind] ?? m.kind}</span>
              <span className="ml-2 tabular-nums text-faint sm:ml-0 sm:w-28 sm:shrink-0">{m.start.toFixed(1)}–{m.end.toFixed(1)}s · {Math.round((m.scale - 1) * 100)}%</span>
              <span className="block text-muted sm:inline">{m.reason}</span>
            </li>
          ))}
        </ul>
      )}
      {pacing?.pacing_effects ? (
        <p className="mt-1 text-muted">Pacing: the longest unchanged shot went from {pacing.longest_static_before_s}s to {pacing.longest_static_after_s}s.</p>
      ) : null}
      {broll.length > 0 && (
        <ul className="mt-1 space-y-0.5">
          {broll.map((b, i) => (
            <li key={i} className="text-muted"><span className="font-medium text-text">B-roll</span> {b.start.toFixed(1)}–{b.end.toFixed(1)}s “{b.title}” — {b.reason}</li>
          ))}
        </ul>
      )}
      {suggestions.length > 0 && (
        <div className="mt-2">
          <p className="font-medium">B-roll ideas (not generated)</p>
          <ul className="list-disc pl-5 text-muted">{suggestions.map((s, i) => <li key={i}>{s.start.toFixed(1)}s: {s.prompt}</li>)}</ul>
        </div>
      )}
      {(e.visual?.notes ?? []).length > 0 && (
        <ul className="mt-1 text-faint">{e.visual!.notes!.map((n) => <li key={n}>{n}</li>)}</ul>
      )}
    </div>
  );
}
