"use client";

import { AlertTriangle, ArrowLeft, Clapperboard, ExternalLink, RotateCcw, Trash2, Zap } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { JobCard } from "@/components/chat/JobCard";
import { ACCESS_LABELS, AccessBadge, StatusBadge } from "@/components/status";
import { useToast } from "@/components/toast";
import { Button, Card, EmptyState, ErrorState, LinkButton, Modal, Skeleton, Toggle } from "@/components/ui";
import { ClipCard } from "@/components/videos/ClipCard";
import { ChapterList } from "@/components/videos/EditorialPanel";
import { MakeMore } from "@/components/videos/MakeMore";
import { Timeline } from "@/components/videos/Timeline";
import { api, formatDate, platformName, wentOut } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useResource } from "@/lib/hooks";
import type { AllSettings, ForcePublishResult, JobDetail, ProjectDetail } from "@/lib/types";

export default function ProjectPage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const toast = useToast();
  const { can } = useAuth();
  const { data: project, error, errorStatus, reload } = useResource<ProjectDetail>(`/projects/${id}`, { poll: 6000 });
  const { data: settings, reload: reloadSettings } = useResource<AllSettings>("/settings");
  const technical = settings?.ui.show_diagnostics ?? false;
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [forcePlatforms, setForcePlatforms] = useState<string[] | null>(null);
  const [confirmForce, setConfirmForce] = useState(false);
  const [forcing, setForcing] = useState(false);
  const forceSwitch = Boolean(settings?.publishing.force_publish);
  // Pressing Force publish switches it on, which only an admin may do; editors can use it once it's on.
  const canForce = can("admin") || (can("editor") && forceSwitch);
  const forceOn = forceSwitch && canForce;
  const [switching, setSwitching] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [retrying, setRetrying] = useState(false);

  async function setForceSwitch(on: boolean) {
    setSwitching(true);
    try {
      await api("/settings/publishing", { method: "PATCH", body: { force_publish: on } });
      reloadSettings();
      toast("success", on ? "Force publish is on: tick clips and press Force publish." : "Force publish is off.");
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not change Force publish");
    } finally {
      setSwitching(false);
    }
  }

  // Deleted (here, in another tab or by a teammate), or a link to a video that never existed.
  if (errorStatus === 404 || (!project && errorStatus === 422)) {
    return (
      <div className="mx-auto max-w-6xl px-4 py-8 sm:px-6">
        <EmptyState icon={<Clapperboard className="size-5" />} title="This video no longer exists"
          description="It may have been deleted. Your other videos are still in My Videos."
          action={<LinkButton href="/videos" variant="secondary" icon={<ArrowLeft className="size-4" />}>Back to My Videos</LinkButton>} />
      </div>
    );
  }
  if (!project && error) {
    return (
      <div className="mx-auto max-w-6xl px-4 py-8 sm:px-6">
        <Link href="/videos" className="mb-4 inline-flex items-center gap-1 text-[13px] text-muted hover:text-text"><ArrowLeft className="size-3.5" /> My Videos</Link>
        <ErrorState title="Couldn't load this video" message={error} onRetry={reload} />
      </div>
    );
  }
  if (!project) {
    return <div className="mx-auto max-w-6xl space-y-4 px-4 py-8 sm:px-6"><Skeleton className="h-10 w-1/2" /><Skeleton className="h-64" /></div>;
  }
  const workflow = project.jobs.find((j) => j.type === "workflow.video");
  const running = workflow && ["queued", "running", "waiting", "paused"].includes(workflow.status);
  // 0.9.0: clips being joined, parts, a trailer …: made by jobs of their own
  const making = project.jobs.filter((j) => j.type === "media.result" && ["queued", "running", "waiting", "paused"].includes(j.status));
  const access = project.access;

  // Clips that can still go out (a package not yet published, nor waiting in the TikTok inbox).
  const publishable = project.clips.filter((c) => c.packages.some((p) => !wentOut(p.status)));
  const platformsOf = [...new Set(project.clips.filter((c) => picked.has(c.id)).flatMap((c) => c.packages.map((p) => p.platform)))];
  const chosenPlatforms = forcePlatforms ?? platformsOf;
  const forceCount = project.clips.filter((c) => picked.has(c.id))
    .flatMap((c) => c.packages).filter((p) => !wentOut(p.status) && chosenPlatforms.includes(p.platform)).length;

  function pick(clipId: string, value: boolean) {
    setPicked((prev) => { const next = new Set(prev); if (value) next.add(clipId); else next.delete(clipId); return next; });
  }

  async function forcePublish() {
    setForcing(true);
    try {
      const res = await api<ForcePublishResult>("/packages/force-publish", {
        method: "POST", body: { clip_ids: [...picked], platforms: chosenPlatforms, turn_on: true },
      });
      if (!forceSwitch) reloadSettings();
      const skipped = res.skipped.length ? ` ${res.skipped.length} skipped: ${[...new Set(res.skipped.map((s) => s.reason))].join(" ")}` : "";
      toast(res.started.length ? "success" : "error",
        res.started.length ? `Force publishing ${res.started.length} video${res.started.length === 1 ? "" : "s"}.${skipped}` : `Nothing was started.${skipped}`);
      setConfirmForce(false);
      setPicked(new Set());
      reload();
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not force publish");
    } finally {
      setForcing(false);
    }
  }

  async function remove() {
    setDeleting(true);
    try {
      await api(`/projects/${id}`, { method: "DELETE" });
      toast("success", "Project deleted.");
      router.replace("/videos");
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not delete the project");
      setDeleting(false);
    }
  }

  async function retryWorkflow(jobId: string) {
    setRetrying(true);
    try {
      await api(`/jobs/${jobId}/retry`, { method: "POST" });
      toast("info", "Retrying from checkpoint.");
      reload();
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not retry");
    } finally {
      setRetrying(false);
    }
  }

  return (
    <div className="mx-auto max-w-6xl px-4 py-8 sm:px-6">
      <Link href="/videos" className="mb-4 inline-flex items-center gap-1 text-[13px] text-muted hover:text-text"><ArrowLeft className="size-3.5" /> My Videos</Link>
      <div className="mb-6 flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <h1 className="text-2xl font-semibold tracking-tight">{project.title}</h1>
          <div className="mt-2 flex flex-wrap items-center gap-2 text-[13px] text-muted">
            <StatusBadge label={project.status_label} status={project.status} />
            <AccessBadge state={access?.state ?? project.source?.access_status} />
            {project.source?.url && (
              <a href={project.source.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 hover:text-text">
                {platformName(project.source.platform)} source <ExternalLink className="size-3" />
              </a>
            )}
            <span>· {formatDate(project.created_at)}</span>
          </div>
          {project.instruction && <p className="mt-2 max-w-2xl text-[13px] text-muted">“{project.instruction}”</p>}
        </div>
        {can("editor") && (
          <div className="flex gap-2">
            {workflow?.status === "failed" && (
              <Button variant="secondary" size="sm" icon={<RotateCcw className="size-3.5" />} loading={retrying}
                onClick={() => retryWorkflow(workflow.id)}>
                Retry
              </Button>
            )}
            <Button variant="ghost" size="sm" icon={<Trash2 className="size-3.5" />} onClick={() => setConfirmDelete(true)}>Delete</Button>
          </div>
        )}
      </div>

      {(project.limitations.length > 0 || (access?.capabilities && !access.capabilities.media)) && (
        <Card className="mb-6 border-warning/40 p-4">
          <div className="flex gap-3">
            <AlertTriangle className="mt-0.5 size-5 shrink-0 text-warning" />
            <div className="text-[13px]">
              <p className="font-semibold">{access ? ACCESS_LABELS[access.state]?.help ?? "Limited access" : "Limited access"}</p>
              <ul className="mt-1.5 space-y-1 text-muted">
                {[...new Set([...(project.limitations ?? []), ...(access?.reasons ?? [])])].map((line) => <li key={line}>{line}</li>)}
              </ul>
              {access && (access.alternatives?.length ?? 0) > 0 && (
                <div className="mt-3 flex flex-wrap gap-1.5">
                  {access.alternatives.map((alt) => (
                    <Link key={alt.action} href={alt.href} className="rounded-lg border border-border bg-surface px-2.5 py-1 text-[12px] hover:border-primary hover:text-primary">{alt.label}</Link>
                  ))}
                </div>
              )}
            </div>
          </div>
        </Card>
      )}

      {access?.method === "public_download" && access.capabilities?.media && (
        <Card className="mb-6 p-4 text-[13px]">
          <p className="text-muted">
            <span className="font-medium text-text">Downloaded from the public {platformName(access.platform)} video with yt-dlp.</span>{" "}
            {access.owned ? "It's from your connected account." : "Use these clips only if you own the video or have the creator's permission — clips from someone else's video are never published automatically."}
          </p>
        </Card>
      )}

      {project.errors.length > 0 && (
        <Card className="mb-6 border-danger/40 p-4 text-[13px]">
          {project.errors.map((e, i) => <p key={i} className="text-danger">{e.message}</p>)}
        </Card>
      )}

      {running && workflow && <div className="mb-6"><JobCard jobId={workflow.id} projectId={project.id} /></div>}

      {!project.source_video && making.map((j) => <div key={j.id} className="mb-6"><JobCard jobId={j.id} projectId={project.id} /></div>)}

      {project.source_video && (
        <div className="mt-6">
          <Timeline projectId={project.id} video={project.source_video.url} duration={project.source_video.duration_s ?? 0}
            clips={project.clips} onChanged={reload} editable={can("editor")} replayed={project.replayed} />
        </div>
      )}
      {can("editor") && project.source_video && !running && <div className="mt-6"><MakeMore project={project} onChanged={reload} /></div>}
      <ChapterList chapters={project.chapters ?? []} />

      {/* The switch's state comes from the settings: without them it would show "Off" even when it's on. */}
      {canForce && settings && publishable.length > 0 && (
        <Card className="sticky top-2 z-10 mb-4 flex flex-wrap items-center gap-x-3 gap-y-2 p-3 text-[13px]" style={{ background: "var(--surface)" }}>
          <Zap className="size-4 shrink-0 text-warning" />
          <span className="font-medium">Force publish</span>
          <Toggle checked={forceSwitch} disabled={switching || !can("admin")} onChange={setForceSwitch}
            label={forceSwitch ? "On" : "Off"} aria-label="Force publish" />
          <span className="text-muted">
            {picked.size ? `${picked.size} clip${picked.size === 1 ? "" : "s"} selected` : "tick clips below, then publish them now — no schedule, no daily limit"}
          </span>
          <div className="ml-auto flex flex-wrap gap-2">
            <Button size="sm" variant="ghost" onClick={() => setPicked(new Set(publishable.map((c) => c.id)))}>Select all</Button>
            {picked.size > 0 && <Button size="sm" variant="ghost" onClick={() => setPicked(new Set())}>Clear</Button>}
            <Button size="sm" icon={<Zap className="size-3.5" />} disabled={!picked.size}
              onClick={() => { setForcePlatforms(null); setConfirmForce(true); }}>Force publish selected</Button>
          </div>
        </Card>
      )}

      <div className="space-y-5">
        {project.clips.map((clip) => (
          <ClipCard key={clip.id} clip={clip} projectId={project.id} sourceVideo={project.source_video?.url} onChanged={reload} technical={technical} forceEnabled={forceOn}
            selected={picked.has(clip.id)}
            onSelect={canForce && clip.packages.some((p) => !wentOut(p.status)) ? (v) => pick(clip.id, v) : undefined} />
        ))}
        {!running && !making.length && project.clips.length === 0 && project.errors.length === 0 && (
          <p className="text-sm text-muted">No clips were produced for this project.</p>
        )}
      </div>

      {technical && (access?.checks.length || workflow) && (
        <details className="mt-8 rounded-xl border border-border bg-surface p-4 text-[12px]">
          <summary className="cursor-pointer font-medium text-muted">Advanced diagnostics</summary>
          {access && access.checks.length > 0 && (
            <>
              <p className="mt-3 font-medium">Access checks</p>
              <ul className="mt-1 space-y-1">
                {access.checks.map((c, i) => <li key={i}><span className="font-mono text-faint">{c.check}</span> — {c.result}</li>)}
              </ul>
              <p className="mt-2 text-faint">Method: {access.method ?? "none"} · capabilities: {Object.entries(access.capabilities ?? {}).filter(([, v]) => v).map(([k]) => k).join(", ") || "none"}</p>
            </>
          )}
          {workflow && <JobTimeline jobId={workflow.id} />}
        </details>
      )}

      <Modal open={confirmForce} onClose={() => setConfirmForce(false)} title="Force publish now?"
        footer={<><Button variant="ghost" onClick={() => setConfirmForce(false)}>Cancel</Button>
          <Button loading={forcing} disabled={!forceCount} icon={<Zap className="size-3.5" />} onClick={forcePublish}>Publish {forceCount} now</Button></>}>
        <div className="space-y-3 text-sm">
          <div className="flex flex-wrap gap-2">
            {platformsOf.map((pl) => (
              <label key={pl} className="flex items-center gap-1.5 rounded-lg border border-border px-2.5 py-1 text-[13px]">
                <input type="checkbox" className="accent-[var(--primary)]" checked={chosenPlatforms.includes(pl)}
                  onChange={(e) => setForcePlatforms(e.target.checked ? [...chosenPlatforms, pl] : chosenPlatforms.filter((x) => x !== pl))} />
                {platformName(pl)}
              </label>
            ))}
          </div>
          {!forceSwitch && <p className="rounded-lg bg-warning/10 px-3 py-2 text-[13px] text-warning">This also switches Force publish on.</p>}
          <p className="text-muted">
            {forceCount} video{forceCount === 1 ? "" : "s"} go out right away, ahead of everything else — no schedule, no daily limit.
            If a platform's own limit is reached (YouTube's daily quota or upload limit, Instagram's 24-hour limit), the rest wait for the reset and then go out by themselves.
          </p>
        </div>
      </Modal>

      <Modal open={confirmDelete} onClose={() => setConfirmDelete(false)} title="Delete this project?"
        footer={<><Button variant="ghost" onClick={() => setConfirmDelete(false)}>Cancel</Button><Button variant="danger" loading={deleting} onClick={remove}>Delete</Button></>}>
        <p className="text-sm text-muted">Rendered clips, captions and thumbnails of this project are deleted. Published videos stay on the platforms.</p>
      </Modal>
    </div>
  );
}

function JobTimeline({ jobId }: { jobId: string }) {
  const { data, error, reload } = useResource<JobDetail>(`/jobs/${jobId}`);
  if (!data && error) return <ErrorState compact className="mt-4" title="Couldn't load the job timeline" message={error} onRetry={reload} />;
  if (!data) return null;
  return (
    <>
      <p className="mt-4 font-medium">Job timeline <span className="font-normal text-faint">· {data.status} · attempt {data.attempts} of {data.max_attempts}</span></p>
      <ol className="mt-1 max-h-72 space-y-0.5 overflow-y-auto font-mono text-[11px]">
        {data.events.map((e, i) => (
          <li key={i} className={e.level === "error" ? "text-danger" : e.level === "warning" ? "text-warning" : "text-muted"}>
            <span className="text-faint">{new Date(e.at).toLocaleTimeString()}</span> {e.stage ? `[${e.stage}] ` : ""}{e.message}
          </li>
        ))}
      </ol>
      {data.children.length > 0 && (
        <p className="mt-2 text-faint">Steps: {data.children.map((c) => `${c.type.split(".").pop()} ${c.status}`).join(" · ")}</p>
      )}
    </>
  );
}
