"use client";

import clsx from "clsx";
import { AlertTriangle, CheckCircle2, ChevronDown, Download, Scissors, XCircle } from "lucide-react";
import { useState } from "react";
import { Badge } from "@/components/status";
import { useToast } from "@/components/toast";
import { Button, Card, Field, Input, Select } from "@/components/ui";
import { api, platformName, wentOut } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useNearScreen } from "@/lib/useNearScreen";
import type { Clip, ColdOpen } from "@/lib/types";
import { EditorialPanel, VisualPanel } from "./EditorialPanel";
import { PackageEditor } from "./PackageEditor";
import { RateClip } from "./RateClip";
import { ScoreBars, WhyThisClip } from "./ScoreBars";

const fmt = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;

/** Length of the clip as cut: an editorial timeline's segments, else start to end. */
function clipSeconds(clip: Clip): number {
  const t = clip.editorial && !("superseded" in clip.editorial) ? clip.editorial : null;
  return t?.segments?.length ? t.segments.reduce((sum, s) => sum + (s.end_s - s.start_s), 0) : clip.end_s - clip.start_s;
}

export function ClipCard({ clip, onChanged, technical = false, selected, onSelect, forceEnabled = false }: {
  clip: Clip; onChanged: () => void; technical?: boolean;
  /** Force publish: the clip can be ticked to go out with the others chosen. */
  selected?: boolean; onSelect?: (value: boolean) => void; forceEnabled?: boolean;
}) {
  const toast = useToast();
  const { can } = useAuth();
  // A video has up to 30 clips: each loads its video only when it comes near the screen.
  const [mediaRef, near] = useNearScreen<HTMLDivElement>();
  const renders = clip.renders.filter((r) => r.status === "done");
  const expired = renders.length === 0 && clip.renders.some((r) => r.status === "expired");
  const [aspect, setAspect] = useState(renders[0]?.aspect);
  const [details, setDetails] = useState(false);
  const [editing, setEditing] = useState(false);
  const [edit, setEdit] = useState({ start: clip.start_s.toFixed(1), end: clip.end_s.toFixed(1), style: "" });
  const render = renders.find((r) => r.aspect === aspect) ?? renders[0];
  const reviewWords = render?.subtitles.review_words ?? [];

  async function rerender() {
    try {
      await api(`/clips/${clip.id}`, { method: "PATCH", body: { start_s: Number(edit.start), end_s: Number(edit.end), caption_style: edit.style || undefined } });
      toast("success", "Re-rendering with your changes.");
      setEditing(false);
      onChanged();
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not update clip");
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
        <div ref={mediaRef} className="border-b border-border bg-black/90 md:border-b-0 md:border-r">
          {render?.video_url ? (near ? (
            <video key={render.video_url} src={render.video_url} controls preload="metadata" playsInline poster={render.thumbnail_url ?? undefined}
              className={clsx("mx-auto max-h-[520px] w-full", render.aspect === "16:9" ? "aspect-video" : render.aspect === "1:1" ? "aspect-square" : "aspect-[9/16]")}>
              {render.vtt_url && <track kind="captions" src={render.vtt_url} srcLang="en" label="Captions" />}
            </video>
          ) : (
            <div className={clsx("mx-auto max-h-[520px] w-full", render.aspect === "16:9" ? "aspect-video" : render.aspect === "1:1" ? "aspect-square" : "aspect-[9/16]")}>
              {render.thumbnail_url && <img src={render.thumbnail_url} alt="" loading="lazy" decoding="async" className="size-full object-contain" />}
            </div>
          )) : (
            <div className="flex aspect-[9/16] items-center justify-center p-6 text-center text-[13px] text-white/60">
              {clip.status === "candidate" ? "Moment identified from the transcript — no media was available to render it."
                : expired ? "The files of this clip were removed by storage clean-up. Use Adjust → Re-render to recreate them (possible while its source video is still kept, see Settings → Data)."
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

        <div className="p-5">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div className="min-w-0">
              <p className="text-[12px] font-medium text-faint">Clip {clip.rank} · {fmt(clip.start_s)}–{fmt(clip.end_s)} · {Math.round(clipSeconds(clip))}s</p>
              <h3 className="mt-0.5 text-[15px] font-semibold leading-snug">{clip.title || clip.hook}</h3>
            </div>
            <div className="text-right">
              <p className="text-[11px] text-faint">Potential score</p>
              <p className="text-xl font-semibold tabular-nums">{Math.round(clip.total_score * 100)}</p>
            </div>
          </div>
          <p className="mt-1 text-[12px] text-faint">Scores estimate potential from content signals — they are not a prediction of views.</p>

          {clip.reasons.length > 0 && (
            <div className="mt-3 flex flex-wrap gap-1.5">{clip.reasons.map((r) => <Badge key={r} tone="primary">{r}</Badge>)}</div>
          )}

          {can("editor") && clip.status !== "candidate" && <RateClip clip={clip} />}

          <EditorialPanel clip={clip} />
          {render && <VisualPanel render={render} />}
          <ShortsStatus clip={clip} />
          <Variants clip={clip} onChanged={onChanged} />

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
            </div>
          )}

          {reviewWords.length > 0 && (
            <div className="mt-3 rounded-xl bg-warning-soft px-3 py-2 text-[13px] text-warning">
              Please check: {reviewWords.map((w) => `“${w.word}” at ${w.time.toFixed(1)}s (${w.reason})`).join("; ")}
            </div>
          )}

          <div className="mt-4 flex flex-wrap gap-2">
            {render?.video_url && <a href={`${render.video_url}?download=true`} className="inline-flex items-center gap-1.5 rounded-lg border border-border px-2.5 py-1.5 text-[12px] hover:bg-surface-2"><Download className="size-3.5" /> MP4</a>}
            {render?.srt_url && <a href={`${render.srt_url}?download=true`} className="inline-flex items-center gap-1.5 rounded-lg border border-border px-2.5 py-1.5 text-[12px] hover:bg-surface-2"><Download className="size-3.5" /> SRT</a>}
            {render?.vtt_url && <a href={`${render.vtt_url}?download=true`} className="inline-flex items-center gap-1.5 rounded-lg border border-border px-2.5 py-1.5 text-[12px] hover:bg-surface-2"><Download className="size-3.5" /> VTT</a>}
            {clip.transcript_url && <a href={`${clip.transcript_url}?download=true`} className="inline-flex items-center gap-1.5 rounded-lg border border-border px-2.5 py-1.5 text-[12px] hover:bg-surface-2"><Download className="size-3.5" /> Transcript</a>}
            {can("editor") && clip.status !== "candidate" && (
              <Button size="sm" variant="ghost" icon={<Scissors className="size-3.5" />} onClick={() => setEditing(!editing)}>Adjust</Button>
            )}
          </div>

          {editing && (
            <div className="mt-3 grid gap-3 rounded-xl border border-border p-3 sm:grid-cols-4">
              <Field label="Start (s)"><Input inputMode="decimal" value={edit.start} onChange={(e) => setEdit({ ...edit, start: e.target.value })} /></Field>
              <Field label="End (s)"><Input inputMode="decimal" value={edit.end} onChange={(e) => setEdit({ ...edit, end: e.target.value })} /></Field>
              <Field label="Captions"><Select value={edit.style} onChange={(v) => setEdit({ ...edit, style: v })} options={[
                { value: "", label: "Keep style" }, { value: "bold_pop", label: "Bold pop" }, { value: "karaoke_fill", label: "Karaoke" },
                { value: "clean_lower", label: "Clean" }, { value: "boxed", label: "Boxed" }, { value: "kinetic", label: "Kinetic" },
                { value: "word_pop", label: "Word pop" }, { value: "highlight", label: "Highlighter" }]} /></Field>
              <div className="flex items-end"><Button size="sm" className="w-full" onClick={rerender}>Re-render</Button></div>
            </div>
          )}

          <button onClick={() => setDetails(!details)} className="mt-4 flex items-center gap-1 text-[12px] font-medium text-muted hover:text-text">
            Why this clip: scores & transcript <ChevronDown className={clsx("size-3.5 transition-transform", details && "rotate-180")} />
          </button>
          {details && (
            <div className="mt-3 space-y-4">
              <ScoreBars scores={clip.scores} />
              <WhyThisClip why={clip.why} />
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
  const coldOpen = clip.shorts?.cold_open;
  if (!hook && !loop && !gate && !rehook && !orig.length && !stats.length && !lengthPlan && !ab && !coldOpen && !clip.cost) return null;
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
      {coldOpen && <ColdOpenOptions clip={clip} coldOpen={coldOpen} />}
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
function Variants({ clip, onChanged }: { clip: Clip; onChanged: () => void }) {
  const toast = useToast();
  const { can } = useAuth();
  const variants = clip.shorts?.packaging_variants ?? [];
  if (!variants.length) return null;
  const yt = clip.packages.find((p) => p.platform === "youtube");
  const current = yt ? yt.title.replace(/\s*#shorts$/i, "") : null;
  async function use(v: (typeof variants)[number]) {
    const changed: { id: string; before: Record<string, unknown> }[] = [];
    try {
      for (const pkg of clip.packages) {
        if (wentOut(pkg.status)) continue;
        const youtube = pkg.platform === "youtube";
        const body = youtube
          ? { title: `${v.title} #shorts`.slice(0, 100), description: v.youtube_description }
          : { caption: v.instagram_caption, hashtags: v.hashtags.instagram };
        await api(`/packages/${pkg.id}`, { method: "PATCH", body });
        changed.push({ id: pkg.id, before: youtube ? { title: pkg.title, description: pkg.description }
          : { caption: pkg.caption, hashtags: pkg.hashtags } });
      }
      toast("success", "Title and description updated.", changed.length ? {
        undo: async () => {
          for (const { id, before } of changed) await api(`/packages/${id}`, { method: "PATCH", body: before });
          onChanged();
        },
      } : undefined);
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

/** (0.8) Cold open: a strong line from later in the clip plays first. Up to three options; "Use"
 *  re-renders with that line first, "No cold open" without one, "Automatic" lets CLIPFORGE choose. */
function ColdOpenOptions({ clip, coldOpen }: { clip: Clip; coldOpen: ColdOpen }) {
  const toast = useToast();
  const { can } = useAuth();
  const [busy, setBusy] = useState(false);
  const applied = coldOpen.applied;
  async function choose(choice: "auto" | "off" | { start: number; end: number }, done: string) {
    setBusy(true);
    try {
      await api(`/clips/${clip.id}`, { method: "PATCH", body: { cold_open: choice, rerender: true } });
      toast("success", done);
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not change the cold open");
    } finally {
      setBusy(false);
    }
  }
  const isApplied = (o: { start: number; end: number }) => !!applied && Math.abs(applied.start - o.start) < 0.05 && Math.abs(applied.end - o.end) < 0.05;
  return (
    <div className="space-y-1">
      <p className="text-text">
        Cold open: {applied ? <span className="font-semibold">“{applied.text}” plays first</span> : "none"}
        {coldOpen.choice !== "auto" && <span className="text-faint"> ({coldOpen.choice === "off" ? "turned off by you" : "picked by you"})</span>}
      </p>
      {coldOpen.note && <p className="text-faint">{coldOpen.note}</p>}
      {coldOpen.options.map((o) => (
        <div key={`${o.start}-${o.end}`} className="flex flex-wrap items-center gap-2 text-muted">
          <span>“{o.text}” at {o.start.toFixed(1)} s — first 3 s {Math.round(o.opening_score * 100)}{o.reasons.length ? ` · ${o.reasons.join(", ")}` : ""}</span>
          {isApplied(o) ? <Badge tone="success">In use</Badge>
            : can("editor") && <Button size="sm" variant="ghost" disabled={busy} onClick={() => choose({ start: o.start, end: o.end }, "Re-rendering with this cold open.")}>Use</Button>}
        </div>
      ))}
      {can("editor") && (
        <div className="flex flex-wrap gap-2">
          {applied && <Button size="sm" variant="ghost" disabled={busy} onClick={() => choose("off", "Re-rendering without a cold open.")}>No cold open</Button>}
          {coldOpen.choice !== "auto" && <Button size="sm" variant="ghost" disabled={busy} onClick={() => choose("auto", "Re-rendering; CLIPFORGE picks the cold open.")}>Automatic</Button>}
        </div>
      )}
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
