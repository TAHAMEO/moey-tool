"use client";

import clsx from "clsx";
import { AlertTriangle, CheckCircle2, ChevronDown, Download, GanttChart, Image as ImageIcon, Mic2, PenTool, Redo2, Scissors, Shuffle, SlidersHorizontal, SpellCheck, Undo2, XCircle } from "lucide-react";
import { useState } from "react";
import { ClipAdjustPanel } from "./ClipAdjust";
import { CutTimeline } from "./CutTimeline";
import { FixWords } from "./FixWords";
import { Badge } from "@/components/status";
import { useToast } from "@/components/toast";
import { Button, Card, Field, Input, Select } from "@/components/ui";
import { api, platformName, wentOut } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { Clip } from "@/lib/types";
import { EditorialPanel, VisualPanel } from "./EditorialPanel";
import { OwnWork } from "./OwnWork";
import { PackageEditor } from "./PackageEditor";
import { RateClip } from "./RateClip";
import { ThumbnailPanel, useHandEdit } from "./ThumbnailPanel";
import { ScoreBars } from "./ScoreBars";
import { VoicePanel } from "./VoicePanel";
import { WordEditor } from "./WordEditor";

const fmt = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

/** Length of the clip as cut: an editorial timeline's segments, else start to end. */
function clipSeconds(clip: Clip): number {
  const t = clip.editorial && !("superseded" in clip.editorial) ? clip.editorial : null;
  return t?.segments?.length ? t.segments.reduce((sum, s) => sum + (s.end_s - s.start_s), 0) : clip.end_s - clip.start_s;
}

export function ClipCard({ clip, onChanged, technical = false, selected, onSelect, forceEnabled = false, projectId, sourceVideo }: {
  clip: Clip; onChanged: () => void; technical?: boolean;
  /** For editing by words: the project and its whole video. */
  projectId?: string; sourceVideo?: string;
  /** Force publish: the clip can be ticked to go out with the others chosen. */
  selected?: boolean; onSelect?: (value: boolean) => void; forceEnabled?: boolean;
}) {
  const toast = useToast();
  const { can } = useAuth();
  const renders = clip.renders.filter((r) => r.status === "done");
  const expired = renders.length === 0 && clip.renders.some((r) => r.status === "expired");
  const [aspect, setAspect] = useState(renders[0]?.aspect);
  const [details, setDetails] = useState(false);
  const [panel, setPanel] = useState<"" | "thumb" | "fix" | "words" | "cut" | "voice" | "adjust">("");
  const toggle = (name: typeof panel) => setPanel(panel === name ? "" : name);
  const done = () => { setPanel(""); onChanged(); };
  const hand = useHandEdit();
  const [stepping, setStepping] = useState(false);
  const render = renders.find((r) => r.aspect === aspect) ?? renders[0];
  const reviewWords = render?.subtitles.review_words ?? [];

  /** Its file was removed by storage clean-up: make the clip again as it is. */
  async function rerender() {
    try {
      await api(`/clips/${clip.id}`, { method: "PATCH", body: { adjust: {} } });
      toast("success", "Making this clip again.");
      onChanged();
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not make the clip again");
    }
  }

  async function step(action: "undo" | "redo") {
    setStepping(true);
    try {
      const r = await api<{ render_job_id: string | null }>(`/clips/${clip.id}/${action}`, { method: "POST" });
      toast("success", r.render_job_id ? "Making that version again." : action === "undo" ? "Back to the version before." : "Your change is back.");
      onChanged();
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "That didn't work");
    } finally {
      setStepping(false);
    }
  }

  return (
    <Card className={clsx("animate-fade-up overflow-hidden", selected && "ring-2 ring-primary")}>
      {onSelect && (
        <label className="flex cursor-pointer items-center gap-2 border-b border-border bg-surface-2 px-4 py-2 text-[13px]">
          <input type="checkbox" className="size-4 accent-[var(--primary)]" checked={!!selected} onChange={(e) => onSelect(e.target.checked)} />
          <span className="font-medium">{selected ? "Selected for force publish" : "Select for force publish"}</span>
          <span className="ml-auto text-[12px] text-muted">{clip.packages.map((p) => platformName(p.platform)).join(" · ")}</span>
        </label>
      )}
      <div className="grid gap-0 md:grid-cols-[minmax(0,280px)_1fr]">
        <div className="border-b border-border bg-surface-2 md:border-b-0 md:border-r">
          {render?.video_url ? (
            <video key={render.video_url} src={render.video_url} controls preload="metadata" playsInline poster={render.thumbnail_url ?? undefined}
              className={clsx("mx-auto max-h-[520px] w-full", render.aspect === "16:9" ? "aspect-video" : render.aspect === "1:1" ? "aspect-square" : "aspect-[9/16]")}>
              {/* 0.7.15: no caption track over captions that are already in the picture (two sets of words) */}
              {render.vtt_url && !render.captions_burned && <track kind="captions" src={render.vtt_url} srcLang="en" label="Captions" />}
            </video>
          ) : (
            <div className="flex aspect-[9/16] items-center justify-center bg-black/90 p-6 text-center text-[13px] text-white/60">
              {clip.status === "candidate" ? "Moment identified from the transcript — no media was available to render it."
                : clip.status === "failed" ? (
                  <span className="space-y-3">
                    <span className="block font-medium text-white/80">This Short couldn&apos;t be made.</span>
                    {clip.shorts?.render_error && <span className="block text-[12px] text-white/50">{clip.shorts.render_error}</span>}
                    {can("editor") && (
                      <Button size="sm" variant="secondary" onClick={() => void rerender()}>Try again</Button>
                    )}
                  </span>
                )
                : expired ? (
                  <span className="space-y-3">
                    <span className="block">The files of this clip were removed by storage clean-up. It can be made again while its source video is still kept.</span>
                    {can("editor") && <Button size="sm" variant="secondary" onClick={() => void rerender()}>Make it again</Button>}
                  </span>
                )
                : "Rendering…"}
            </div>
          )}
          {renders.length > 1 && (
            <div className="flex justify-center gap-1 bg-surface p-2">
              {renders.map((r) => (
                <button key={r.aspect} onClick={() => setAspect(r.aspect)}
                  className={clsx("rounded-md px-2 py-1 text-[12px] font-medium", r.aspect === render?.aspect ? "bg-primary-soft text-primary" : "text-muted")}>
                  {r.aspect}
                </button>
              ))}
            </div>
          )}
        </div>

        <div className="min-w-0 p-5">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div className="min-w-0">
              <p className="text-[12px] font-medium text-faint">Clip {clip.rank} · {fmt(clip.start_s)}–{fmt(clip.end_s)} · {Math.round(clipSeconds(clip))}s</p>
              <h3 className="mt-0.5 text-[15px] font-semibold leading-snug">{clip.title || clip.hook}</h3>
            </div>
            {clip.total_score > 0 && (
              <div className="text-right">
                <p className="text-[11px] text-faint">Potential score</p>
                <p className="text-xl font-semibold tabular-nums">{Math.round(clip.total_score * 100)}</p>
              </div>
            )}
          </div>
          {clip.total_score > 0 && <p className="mt-1 text-[12px] text-faint">Scores estimate potential from content signals — they are not a prediction of views.</p>}

          {clip.reasons.length > 0 && (
            <div className="mt-3 flex flex-wrap gap-1.5">{clip.reasons.map((r) => <Badge key={r} tone="primary">{r}</Badge>)}</div>
          )}

          {can("editor") && clip.status !== "candidate" && <RateClip clip={clip} />}

          {render && (
            <div className="mt-4 flex flex-wrap gap-2 text-[12px]">
              <Badge tone={render.quality.passed ? "success" : "danger"}>
                {render.quality.passed ? <CheckCircle2 className="size-3" /> : <XCircle className="size-3" />} Quality checks
              </Badge>
              <Badge tone={reviewWords.length ? "warning" : "success"}>
                {reviewWords.length ? <AlertTriangle className="size-3" /> : <CheckCircle2 className="size-3" />}
                {reviewWords.length ? `${reviewWords.length} caption word(s) to review` : "Captions validated"}
              </Badge>
              {render.edits.removed_silence_s ? <Badge>{render.edits.removed_silence_s.toFixed(1)}s dead air removed</Badge> : null}
              {render.edits.crop_strategies?.includes("track") && <Badge>Face-tracked framing</Badge>}
              {render.edits.edit_style_reason && <Badge tone="primary">Style: {render.edits.edit_style_reason}</Badge>}
              {can("editor") && <AnotherLook clipId={clip.id} onDone={onChanged} />}
            </div>
          )}

          {reviewWords.length > 0 && (
            <div className="mt-3 rounded-xl bg-warning-soft px-3 py-2 text-[13px] text-warning">
              Please check with “Fix words”: {reviewWords.map((w) => `“${w.word}” at ${w.time.toFixed(1)}s (${w.reason})`).join("; ")}
            </div>
          )}

          <OwnWork clip={clip} projectId={projectId} canEdit={can("editor")} busy={hand.busy} onEdit={() => void hand.open({ clip_id: clip.id })} onChanged={onChanged} />

          <div className="mt-4 flex flex-wrap gap-2">
            {render?.video_url && <a href={`${render.video_url}?download=true`} className="inline-flex items-center gap-1.5 rounded-lg border border-border px-2.5 py-1.5 text-[12px] hover:bg-surface-2"><Download className="size-3.5" /> MP4</a>}
            {render?.video_url && (
              <details className="relative">
                <summary className="inline-flex cursor-pointer list-none items-center gap-1.5 rounded-lg border border-border px-2.5 py-1.5 text-[12px] hover:bg-surface-2 [&::-webkit-details-marker]:hidden">Other files <ChevronDown className="size-3.5" /></summary>
                <div className="absolute left-0 top-full z-20 mt-1 w-64 rounded-xl border border-border bg-surface p-1 text-[13px] shadow-pop">
                  {render?.srt_url && <a className="block rounded-lg px-3 py-1.5 hover:bg-surface-2" href={`${render.srt_url}?download=true`}>Captions (SRT)</a>}
                  {render?.vtt_url && <a className="block rounded-lg px-3 py-1.5 hover:bg-surface-2" href={`${render.vtt_url}?download=true`}>Captions (VTT)</a>}
                  {clip.transcript_url && <a className="block rounded-lg px-3 py-1.5 hover:bg-surface-2" href={`${clip.transcript_url}?download=true`}>Transcript</a>}
                  {render && <a className="block rounded-lg px-3 py-1.5 hover:bg-surface-2" href={`/api/clips/${clip.id}/handover`}>For Premiere Pro or DaVinci (ZIP)</a>}
                </div>
              </details>
            )}
            {can("editor") && clip.status !== "candidate" && (
              <>
                {render && <Button size="sm" variant="secondary" icon={<ImageIcon className="size-3.5" />} aria-expanded={panel === "thumb"} onClick={() => toggle("thumb")}>Thumbnail</Button>}
                {render?.video_url && <Button size="sm" variant="secondary" icon={<PenTool className="size-3.5" />} loading={hand.busy} onClick={() => void hand.open({ clip_id: clip.id })}>Edit by hand</Button>}
                {projectId && <Button size="sm" variant="secondary" icon={<SpellCheck className="size-3.5" />} aria-expanded={panel === "fix"} onClick={() => toggle("fix")}>Fix words</Button>}
                {projectId && !clip.own_source && <Button size="sm" variant="secondary" icon={<Scissors className="size-3.5" />} aria-expanded={panel === "words"} onClick={() => toggle("words")}>Edit by words</Button>}
                {projectId && <Button size="sm" variant="secondary" icon={<GanttChart className="size-3.5" />} aria-expanded={panel === "cut"} onClick={() => toggle("cut")}>Timeline</Button>}
                <Button size="sm" variant="ghost" icon={<Mic2 className="size-3.5" />} aria-expanded={panel === "voice"} onClick={() => toggle("voice")}>Voice & dubbing</Button>
                <Button size="sm" variant="ghost" icon={<SlidersHorizontal className="size-3.5" />} aria-expanded={panel === "adjust"} onClick={() => toggle("adjust")}>Adjust</Button>
                {!!clip.can_undo && <Button size="sm" variant="ghost" loading={stepping} icon={<Undo2 className="size-3.5" />} onClick={() => step("undo")}>Undo</Button>}
                {!!clip.can_redo && <Button size="sm" variant="ghost" loading={stepping} icon={<Redo2 className="size-3.5" />} onClick={() => step("redo")}>Redo</Button>}
              </>
            )}
          </div>

          {panel === "thumb" && <ThumbnailPanel clipId={clip.id} onChanged={onChanged} />}
          {panel === "fix" && projectId && <FixWords clip={clip} projectId={projectId} video={sourceVideo} onDone={done} />}
          {panel === "cut" && projectId && <CutTimeline clip={clip} projectId={projectId} video={sourceVideo} onDone={done} />}
          {panel === "words" && projectId && <WordEditor clip={clip} projectId={projectId} video={sourceVideo} onDone={done} />}
          {panel === "voice" && <VoicePanel clip={clip} seconds={clipSeconds(clip)} onDone={done} />}
          {panel === "adjust" && <ClipAdjustPanel clip={clip} onDone={done} projectId={projectId} video={sourceVideo} />}

          <button onClick={() => setDetails(!details)} className="mt-4 flex items-center gap-1 text-[12px] font-medium text-muted hover:text-text">
            How it was made, scores and transcript <ChevronDown className={clsx("size-3.5 transition-transform", details && "rotate-180")} />
          </button>
          {details && (
            <div className="mt-3 space-y-4">
              <EditorialPanel clip={clip} />
              {render && <VisualPanel render={render} />}
              <ShortsStatus clip={clip} />
              <EditPlan clip={clip} />
              <Variants clip={clip} onChanged={onChanged} />
              <ScoreBars scores={clip.scores} />
              <p className="rounded-xl bg-surface-2 p-3 text-[13px] leading-relaxed text-muted">{clip.transcript}</p>
              {render && (
                <ul className="grid gap-1 text-[12px] sm:grid-cols-2">
                  {render.quality.checks.map((c) => (
                    <li key={c.name} className="flex items-center gap-1.5">
                      {c.ok ? <CheckCircle2 className="size-3 text-success" /> : <XCircle className={clsx("size-3", c.blocking ? "text-danger" : "text-warning")} />}
                      <span className="text-muted">{c.detail}</span>
                    </li>
                  ))}
                </ul>
              )}
              {technical && <p className="text-[11px] text-faint">Scored by: {clip.scoring_method.replace(/_/g, " ")}</p>}
            </div>
          )}
        </div>
      </div>
      {clip.packages.length > 0 && (
        <div className="grid gap-4 border-t border-border p-5 lg:grid-cols-2">
          {clip.packages.map((pkg) => <PackageEditor key={pkg.id} pkg={pkg} onChanged={onChanged} forceEnabled={forceEnabled} />)}
        </div>
      )}
    </Card>
  );
}

const GATE_LABEL: Record<string, string> = {
  approved: "Published / scheduled", awaiting_approval: "Waiting for your approval", held: "Held for review",
  draft: "Draft only", not_approved: "Not approved",
};

/** First-3-seconds hook, loop seam and the publish decision, with the reasons. */
function ShortsStatus({ clip }: { clip: Clip }) {
  const hook = clip.shorts?.hook;
  const loop = clip.shorts?.loop;
  const gate = clip.shorts?.publish_gate_result;
  const rehook = clip.shorts?.retention_plan;
  const orig = Object.entries(clip.shorts?.originality_flags ?? {});
  const stats = Object.entries(clip.shorts?.analytics ?? {});
  const lengthPlan = clip.shorts?.length_plan;
  const ab = clip.shorts?.ab;
  if (!hook && !loop && !gate && !rehook && !orig.length && !stats.length && !lengthPlan && !ab && !clip.cost) return null;
  const pct = (v?: number | null) => (v == null ? "–" : Math.round(v * 100));
  return (
    <div className="mt-4 space-y-2 rounded-xl border border-border p-3 text-[12px]">
      <div className="flex flex-wrap gap-2">
        {hook && (
          <Badge tone={hook.status === "held" ? "warning" : "success"}>
            First 3 s: {pct(clip.hook_score)}{hook.status === "improved" ? ` (was ${pct(hook.before.score)})` : ""}
          </Badge>
        )}
        {loop && <Badge tone={loop.assessment.loopable ? "success" : "neutral"}>Loop: {pct(clip.loop_score)}{loop.bridged ? " · blended" : ""}</Badge>}
        {gate && <Badge tone={gate.result === "held" ? "warning" : gate.result === "approved" ? "success" : "neutral"}>{GATE_LABEL[gate.result] ?? gate.result}</Badge>}
        {rehook && <Badge tone={rehook.at != null ? "success" : "neutral"}>{rehook.at != null ? `Re-hook at ${rehook.at.toFixed(1)} s` : "No re-hook"}</Badge>}
        {lengthPlan && <Badge>{lengthPlan.content_type}: aim ≤ {Math.round(lengthPlan.prefer_max_s)} s</Badge>}
        {ab && <Badge>A/B {ab.dimension.replace("_", " ")}: side {ab.arm} ({ab.means})</Badge>}
        {clip.cost && (
          <Badge>{clip.cost.ai_usd > 0 ? `AI $${clip.cost.ai_usd.toFixed(4)}${clip.cost.estimated ? " (est.)" : ""}` : "No paid AI"} · {(clip.cost.processing_s / 60).toFixed(1)} min processing</Badge>
        )}
      </div>
      {(clip.shorts?.first_frame_text ?? hook?.text_hook) && <p className="text-muted">Text on frame one: <span className="font-semibold text-text">{clip.shorts?.first_frame_text ?? hook?.text_hook}</span></p>}
      {[...(hook?.changes ?? []), ...(loop?.changes ?? []), ...(rehook?.changes ?? [])].length > 0 && (
        <ul className="list-disc space-y-0.5 pl-4 text-muted">
          {[...(hook?.changes ?? []), ...(loop?.changes ?? []), ...(rehook?.changes ?? [])].map((c) => <li key={c}>{c}</li>)}
        </ul>
      )}
      {rehook?.skipped && <p className="text-faint">Re-hook skipped: {rehook.skipped}</p>}
      {(clip.shorts?.alternate_hooks ?? []).length > 0 && !hook?.alternate_used && <AlternateOpenings clip={clip} />}
      {orig.map(([platform, o]) => (o.flagged || o.switched_to) ? (
        <p key={`o-${platform}`} className={o.flagged ? "text-warning" : "text-muted"}>
          {platformName(platform)} originality: {o.reasons.join("; ")} (compared with {o.compared} recent posts)
        </p>
      ) : null)}
      {stats.map(([platform, a]) => (
        <div key={`a-${platform}`} className="text-muted">
          <span className="text-text">{platformName(platform)}:</span>{" "}
          {Object.entries(a.signals).map(([k, v]) => `${k === "average_percentage_viewed" ? Math.round(v) + "%" : Math.round(v * 100) + "%"} ${k.replace(/_/g, " ")}`).join(" · ") || "no retention numbers yet"}
          {a.flags.length > 0 && <div className="text-warning">{a.flags.join("; ")}{a.suggestion ? ` — ${a.suggestion}` : ""}</div>}
        </div>
      ))}
      {(gate?.result === "held" || hook?.status === "held") && (
        <ul className="list-disc space-y-0.5 pl-4 text-warning">
          {[...new Set([...(gate?.reasons ?? []), ...(hook?.after.reasons ?? [])])].map((r) => <li key={r}>{r}</li>)}
        </ul>
      )}
    </div>
  );
}

/** Ranked title / first-frame options; "Use" puts that title, description and hashtags on the
 *  clip's posts (anything not yet published). */
/** 0.8.5: Auto chooses this clip's look again, and not the one it has. */
function AnotherLook({ clipId, onDone }: { clipId: string; onDone: () => void }) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  async function again() {
    setBusy(true);
    try {
      await api(`/clips/${clipId}`, { method: "PATCH", body: { adjust: { another_look: true } } });
      toast("success", "Making this clip again with another look. Undo brings the old one back.");
      onDone();
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not change the look");
    } finally {
      setBusy(false);
    }
  }
  return (
    <button type="button" disabled={busy} onClick={() => void again()} title="Auto picks a different look that suits this clip"
      className="inline-flex items-center gap-1 rounded-full border border-border px-2.5 py-0.5 font-medium text-muted transition-colors hover:border-primary/50 hover:text-text disabled:opacity-60">
      <Shuffle className="size-3" /> Another look
    </button>
  );
}

function Variants({ clip, onChanged }: { clip: Clip; onChanged: () => void }) {
  const toast = useToast();
  const { can } = useAuth();
  const variants = clip.shorts?.packaging_variants ?? [];
  if (!variants.length) return null;
  const yt = clip.packages.find((p) => p.platform === "youtube");
  const current = yt ? yt.title.replace(/\s*#shorts$/i, "") : null;
  async function use(v: (typeof variants)[number]) {
    try {
      for (const pkg of clip.packages) {
        if (wentOut(pkg.status)) continue;
        const body = pkg.platform === "youtube"
          ? { title: `${v.title} #shorts`.slice(0, 100), description: v.youtube_description }
          : { caption: v.instagram_caption, hashtags: v.hashtags.instagram };
        await api(`/packages/${pkg.id}`, { method: "PATCH", body });
      }
      toast("success", "Title and description updated.");
      onChanged();
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not update the posts");
    }
  }
  return (
    <div className="mt-3 rounded-xl border border-border p-3 text-[12px]">
      <p className="mb-2 font-medium text-text">Title and first-frame options</p>
      <ol className="space-y-2">
        {variants.map((v) => (
          <li key={v.rank} className="flex flex-wrap items-center gap-2">
            <span className="text-faint">#{v.rank}</span>
            <span className="font-semibold text-text">{v.title}</span>
            <span className="text-faint">({v.title.length} chars · {Math.round(v.score * 100)})</span>
            {v.first_frame_text && <Badge tone={v.burned ? "success" : "neutral"}>{v.burned ? "On frame one: " : "Frame text: "}{v.first_frame_text}</Badge>}
            {current === v.title ? <Badge tone="success">In use</Badge>
              : can("editor") && <Button size="sm" variant="ghost" onClick={() => use(v)}>Use</Button>}
            {v.reasons.length > 0 && <span className="w-full pl-6 text-faint">{v.reasons.join("; ")}</span>}
          </li>
        ))}
      </ol>
    </div>
  );
}

/** Stronger openings found for a weak clip; "Use" re-renders the clip from there (P3). */
function AlternateOpenings({ clip }: { clip: Clip }) {
  const toast = useToast();
  const { can } = useAuth();
  async function use(start: number, end: number) {
    try {
      await api(`/clips/${clip.id}`, { method: "PATCH", body: { start_s: start, end_s: end, rerender: true } });
      toast("success", "Re-rendering with the new opening.");
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not change the opening");
    }
  }
  return (
    <div className="space-y-1">
      <p className="text-text">Stronger openings found:</p>
      {(clip.shorts?.alternate_hooks ?? []).map((a) => (
        <div key={`${a.kind}-${a.start}`} className="flex flex-wrap items-center gap-2 text-muted">
          <span>{a.change} — first 3 s {Math.round(a.score * 100)} (+{Math.round(a.delta * 100)})</span>
          {can("editor") && <Button size="sm" variant="ghost" onClick={() => use(a.start, a.end)}>Use</Button>}
        </div>
      ))}
    </div>
  );
}

/** 0.7.50: the plan written before this clip was edited, and what the review changed. */
function EditPlan({ clip }: { clip: Clip }) {
  const [open, setOpen] = useState(false);
  const plan = clip.shorts?.production_plan;
  if (!plan) return null;
  return (
    <div className="mt-3 rounded-xl border border-border p-3 text-[12px]">
      <button type="button" onClick={() => setOpen(!open)} className="flex w-full items-center gap-2 text-left font-medium">
        <span className="rounded-md bg-primary-soft px-1.5 py-0.5 text-[11px] font-semibold text-primary">Plan</span>
        <span className="truncate">A {plan.kind} clip — {plan.promise}</span>
        <ChevronDown className={clsx("ml-auto size-3.5 shrink-0 transition-transform", open && "rotate-180")} />
      </button>
      {open && (
        <div className="mt-3 grid gap-3 sm:grid-cols-2">
          <div>
            <p className="font-semibold">Beats</p>
            <ul className="mt-1 space-y-0.5 text-muted">
              {plan.beats.map((b, i) => <li key={i}><span className="font-medium text-text">{b.kind}</span> · {Math.max(0, b.at).toFixed(1)} s · {b.text}</li>)}
            </ul>
            {plan.risks.length > 0 && (<>
              <p className="mt-2 font-semibold">Risks it found</p>
              <ul className="mt-1 list-disc space-y-0.5 pl-4 text-muted">{plan.risks.map((r) => <li key={r}>{r}</li>)}</ul>
            </>)}
          </div>
          <div>
            <p className="font-semibold">Review — what it improved before editing</p>
            <ul className="mt-1 list-disc space-y-0.5 pl-4 text-muted">{plan.review.map((r) => <li key={r}>{r}</li>)}</ul>
          </div>
        </div>
      )}
    </div>
  );
}
