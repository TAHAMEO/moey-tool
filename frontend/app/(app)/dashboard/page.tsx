"use client";

import clsx from "clsx";
import { Activity, AlertTriangle, CalendarClock, Clapperboard, DollarSign, Gauge, OctagonPause, Pause, Play, Send, ShieldAlert } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { GuideCard, useGuide } from "@/components/GettingStarted";
import { browserZone, formatWhen } from "@/components/schedule";
import { Badge, StatusBadge, StepProgress } from "@/components/status";
import { useToast } from "@/components/toast";
import { Button, Card, EmptyState, ErrorState, LinkButton, Modal, PageHeader, ProgressBar, SectionHeader, Skeleton, Stat, Toggle } from "@/components/ui";
import { api, money, platformName, timeAgo } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useResource } from "@/lib/hooks";
import { useJobBatches, useJobStreamLive } from "@/lib/jobStream";
import type { DayReport, JobSummary, ProjectSummary, ScheduleItem, YouTubeQuota } from "@/lib/types";

const ACTIVE_JOB = ["queued", "running", "waiting", "paused"];
/** Background housekeeping (never listed as running work; see ROUTINE_PREFIXES in api/routes/jobs.py). */
const ROUTINE_JOB = ["maintenance.", "analytics.", "learning.", "folders.", "memory."];

const JOB_NAMES: Record<string, string> = {
  "workflow.video": "Video production", "workflow.publish": "Publishing", "batch.ingest_file": "Taking in a video from a watched folder",
  "media.render": "Re-rendering a clip", "ai.pull_model": "Downloading an AI model", "live.process": "Live stream",
};

type Usage = { today_usd: number; month_usd: number; budgets: { daily: number; monthly: number }; cache_hits_month: number };
type Connections = { accounts: { platform: string; status: string }[]; youtube_quota_remaining: number; youtube_quota?: YouTubeQuota };
type Diagnostics = Record<string, { ok?: boolean; [k: string]: unknown }>;

/** Today in one look. The full report (why things failed and what to do) is on What happened today. */
function TodaySoFar() {
  const { data: report, error, reload } = useResource<DayReport>(`/report/day?tz=${encodeURIComponent(browserZone())}`, { poll: 30000 });
  return (
    <Card className="p-5" role="region" aria-label="Today so far">
      <SectionHeader title="Today so far" action={<Link href="/today" className="text-[13px] font-medium text-primary">Full report →</Link>} />
      {!report && (error
        ? <ErrorState compact title="Couldn't load today's numbers" message={error} onRetry={reload} />
        : <Skeleton className="h-20" />)}
      {report && (
        <>
          <p className="text-[13px] text-muted">{report.headline}</p>
          <div className="mt-3 grid grid-cols-3 gap-2 text-center">
            {([["Posted", report.summary.posted], ["Didn't work", report.summary.failed], ["Shorts made", report.summary.shorts_made]] as const).map(([label, n]) => (
              <div key={label} className="rounded-xl bg-surface-2/60 px-1 py-2.5">
                <p className={clsx("text-[20px] font-semibold leading-tight tabular-nums", label === "Didn't work" && n > 0 && "text-danger")}>{n}</p>
                <p className="mt-0.5 text-[11px] text-muted">{label}</p>
              </div>
            ))}
          </div>
          {report.needs_you.length > 0 && (
            <Link href="/today" className="mt-3 flex items-start gap-2 rounded-xl bg-warning-soft p-3 text-[13px] text-warning hover:brightness-105">
              <AlertTriangle className="mt-0.5 size-4 shrink-0" />
              <span>
                <span className="font-medium">{report.needs_you[0].title}</span>
                {report.needs_you.length > 1 ? ` and ${report.needs_you.length - 1} more thing${report.needs_you.length > 2 ? "s" : ""}` : ""}
              </span>
            </Link>
          )}
        </>
      )}
    </Card>
  );
}

/** Scheduled (and missed) posts, soonest first, with how each one will go out. */
function UpcomingPosts() {
  const { data, error, reload } = useResource<{ timezone: string; items: ScheduleItem[] }>("/schedule", { poll: 30000 });
  if (!data && error) {
    return (
      <Card className="p-5">
        <SectionHeader title="Upcoming posts" />
        <ErrorState compact title="Couldn't load your scheduled posts" message={error} onRetry={reload} />
      </Card>
    );
  }
  if (!data || data.items.length === 0) return null;
  return (
    <Card className="p-5">
      <SectionHeader title="Upcoming posts" description={`Times shown in your time zone. Schedules use ${data.timezone} for “tomorrow at 6pm” and daily limits.`} />
      <ul className="divide-y divide-border">
        {data.items.slice(0, 12).map((item) => (
          <li key={item.package_id} className="flex items-center gap-3 py-2.5">
            <CalendarClock className={`size-4 shrink-0 ${item.status === "missed" ? "text-warning" : "text-primary"}`} />
            <div className="min-w-0 flex-1">
              <Link href={`/videos/${item.project_id}`} className="block truncate text-[13px] font-medium hover:text-primary">{item.title}</Link>
              <p className="truncate text-[12px] text-muted">
                {platformName(item.platform)} · {item.status === "missed" ? `missed (${formatWhen(item.scheduled_at)})` : formatWhen(item.scheduled_at)}
                {!item.owner_time && item.status !== "missed" ? " · next free slot" : ""}
              </p>
            </div>
            {item.status === "missed" ? <Badge tone="warning">Pick a new time</Badge>
              : item.on_hold ? <Badge tone="warning">On hold</Badge>
              : item.mode === "youtube" ? <Badge tone="success">{item.uploaded ? "With YouTube" : "YouTube schedules it"}</Badge>
              : <Badge tone="info">CLIPFORGE posts it</Badge>}
          </li>
        ))}
      </ul>
      {data.items.some((i) => i.mode === "held" && i.status === "scheduled") && (
        <p className="mt-3 text-[12px] text-faint">“CLIPFORGE posts it” needs CLIPFORGE running at that time (the PC on and CLIPFORGE started).</p>
      )}
    </Card>
  );
}

export default function DashboardPage() {
  const { can } = useAuth();
  const toast = useToast();
  // Running work is kept current by the tab's job stream; the list is asked for again only when a job
  // starts or ends (and every 30 s to be safe), or every 3 s while the stream isn't getting through.
  const live = useJobStreamLive();
  const { data: jobs, error: jobsError, reload: reloadJobs, setData: setJobs } =
    useResource<JobSummary[]>("/jobs?active=true", { poll: live ? 30000 : 3000 });
  useJobBatches((batch) => {
    const listed = new Set((jobs ?? []).map((j) => j.id));
    const changed = batch.filter((j) => !j.parent_id && !ROUTINE_JOB.some((prefix) => j.type.startsWith(prefix)));
    setJobs((prev) => prev?.map((j) => changed.find((u) => u.id === j.id) ?? j) ?? prev);
    if (changed.some((j) => listed.has(j.id) !== ACTIVE_JOB.includes(j.status))) reloadJobs();
  });
  const { data: projects, error: projectsError, reload: reloadProjects } = useResource<ProjectSummary[]>("/projects?limit=8", { poll: 10000 });
  const { data: usage, error: usageError, reload: reloadUsage } = useResource<Usage>("/usage/summary", { poll: 30000 });
  const { data: connections, error: connectionsError, reload: reloadConnections } = useResource<Connections>("/connections");
  const { data: settings, error: settingsError, reload: reloadSettings } = useResource<{ control: { paused: boolean; emergency_stop: boolean }; publishing: { force_publish: boolean } }>("/settings");
  const { data: diagnostics, error: diagnosticsError, reload: reloadDiagnostics } = useResource<Diagnostics>(can("admin") ? "/diagnostics" : null, { poll: 30000 });
  const { guide, setHidden } = useGuide();
  const [confirmStop, setConfirmStop] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);

  async function control(action: string) {
    setBusy(action);
    try {
      const result = await api<{ cancelled_jobs?: number; unscheduled_posts?: number }>(`/control/${action}`, { method: "POST" });
      // Pausing and resuming can be undone; the emergency stop can't (the jobs it cancelled stay cancelled).
      const back = action === "pause" ? "resume" : action === "resume" ? "pause" : null;
      toast("success", action === "emergency_stop"
        ? `Emergency stop on. ${result.cancelled_jobs ?? 0} job(s) and ${result.unscheduled_posts ?? 0} scheduled post(s) cancelled.`
        : action === "pause" ? "Paused: new jobs wait until you resume." : action === "resume" ? "Automation resumed."
        : "Emergency stop is off.", back ? {
        undo: async () => {
          await api(`/control/${back}`, { method: "POST" });
          reloadSettings();
        },
      } : undefined);
      reloadSettings();
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Action failed");
    } finally {
      setBusy(null);
      setConfirmStop(false);
    }
  }

  const ready = projects?.filter((p) => ["ready", "completed", "published", "partially_published"].includes(p.status)).length ?? 0;
  const published = projects?.filter((p) => p.status === "published").length ?? 0;
  const control_ = settings?.control;

  return (
    <div className="mx-auto max-w-6xl px-4 py-8 sm:px-6">
      <PageHeader title="Dashboard" description="Everything CLIPFORGE is doing, at a glance." />

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label="Active jobs" value={jobs ? jobs.length : "—"} icon={<Activity className="size-4" />}
          hint={jobs?.some((j) => j.status === "waiting") ? "some are waiting for you" : "running now"} />
        <Stat label="Projects ready" value={projects ? ready : "—"} icon={<Clapperboard className="size-4" />} hint={`${published} published`} />
        <Stat label="AI spend this month" value={usage ? money(usage.month_usd) : "—"} icon={<DollarSign className="size-4" />}
          hint={usage ? `budget ${money(usage.budgets.monthly)} · ${usage.cache_hits_month} cached answers` : undefined} />
        <Stat label="YouTube quota left" value={connections ? connections.youtube_quota_remaining.toLocaleString() : "—"}
          icon={<Gauge className="size-4" />}
          hint={connections?.youtube_quota ? `≈ ${connections.youtube_quota.uploads_left} more Short${connections.youtube_quota.uploads_left === 1 ? "" : "s"} today · resets midnight PT` : "units today (resets midnight PT)"} />
      </div>
      {connections?.youtube_quota?.warning && connections.accounts.some((a) => a.platform === "youtube") && (
        <Card className="mt-3 flex items-start gap-2 border-warning/40 bg-warning-soft p-3 text-[13px]">
          <Gauge className="mt-0.5 size-4 shrink-0 text-warning" />
          <p>{connections.youtube_quota.warning} <span className="text-muted">Quota resets {formatWhen(connections.youtube_quota.resets_at)}.</span></p>
        </Card>
      )}

      {guide && !guide.hidden && (
        <GuideCard guide={guide} className="mt-6"
          onHide={() => setHidden(true).catch((err) => toast("error", err instanceof Error ? err.message : "Could not hide it"))} />
      )}

      <div className="mt-6 grid gap-6 lg:grid-cols-3">
        <div className="space-y-6 lg:col-span-2">
          <Card className="p-5">
            <SectionHeader title="Working on now" description="Live progress of every running workflow." />
            {!jobs && (jobsError
              ? <ErrorState compact title="Couldn't load what's running" message={jobsError} onRetry={reloadJobs} />
              : <Skeleton className="h-16" />)}
            {jobs && jobs.length === 0 && <p className="text-sm text-muted">Nothing running. Paste a link in Brain Chat to start.</p>}
            <ul className="divide-y divide-border">
              {jobs?.map((job) => (
                <li key={job.id} className="py-3">
                  <div className="flex items-center justify-between gap-3">
                    <Link href={job.project_id ? `/videos/${job.project_id}` : "#"} className="truncate text-sm font-medium hover:text-primary">
                      {JOB_NAMES[job.type] ?? "Background task"}
                    </Link>
                    <StatusBadge label={job.label} status={job.step ? "running" : job.status} />
                  </div>
                  <div className="mt-2 flex items-center gap-3">
                    <ProgressBar value={job.progress} />
                    <span className="w-16 shrink-0 text-right text-[12px] text-faint">{timeAgo(job.created_at)}</span>
                  </div>
                  {job.step && <StepProgress step={job.step} className="mt-2" />}
                </li>
              ))}
            </ul>
          </Card>

          <UpcomingPosts />

          <Card className="p-5">
            <SectionHeader title="Recent projects" action={<Link href="/videos" className="text-[13px] font-medium text-primary">All videos →</Link>} />
            {!projects && projectsError && (
              <ErrorState compact title="Couldn't load your recent projects" message={projectsError} onRetry={reloadProjects} />
            )}
            {projects && projects.length === 0 && (
              <EmptyState icon={<Clapperboard className="size-5" />} title="No projects yet" description="Send a video link in Brain Chat."
                action={<LinkButton href="/?focus=1" size="sm">Make your first Shorts</LinkButton>} />
            )}
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              {projects?.map((p) => (
                <Link key={p.id} href={`/videos/${p.id}`} className="group">
                  <div className="thumb-placeholder aspect-[9/12] overflow-hidden rounded-xl border border-border transition-[border-color,box-shadow] group-hover:border-primary/40 group-hover:shadow-card">
                    {p.thumbnail_url
                      ? <img src={p.thumbnail_url} alt="" loading="lazy" decoding="async" className="size-full object-cover transition-transform duration-300 group-hover:scale-[1.03]" />
                      : <div className="flex size-full items-center justify-center">
                          <span className="flex size-11 items-center justify-center rounded-full bg-surface/70 text-primary shadow-card ring-1 ring-border backdrop-blur"><Clapperboard className="size-5" /></span>
                        </div>}
                  </div>
                  <p className="mt-2 truncate text-[13px] font-medium transition-colors group-hover:text-primary">{p.title}</p>
                  <StatusBadge label={p.status_label} status={p.status} />
                </Link>
              ))}
            </div>
          </Card>
        </div>

        <div className="space-y-6">
          <TodaySoFar />

          <Card className="p-5">
            <SectionHeader title="Controls" description="Stop everything instantly if you need to." />
            {!settings && settingsError && (
              <ErrorState compact title="Couldn't load the controls" message={settingsError} onRetry={reloadSettings} />
            )}
            {control_ && (
              <div className="space-y-2">
                {control_.paused
                  ? <Button className="w-full" variant="secondary" icon={<Play className="size-4" />} loading={busy === "resume"} onClick={() => control("resume")} disabled={!can("admin")}>Resume automation</Button>
                  : <Button className="w-full" variant="secondary" icon={<Pause className="size-4" />} loading={busy === "pause"} onClick={() => control("pause")} disabled={!can("admin")}>Pause automation</Button>}
                {control_.emergency_stop
                  ? <Button className="w-full" variant="secondary" icon={<ShieldAlert className="size-4" />} loading={busy === "clear_emergency"} onClick={() => control("clear_emergency")} disabled={!can("admin")}>Clear emergency stop</Button>
                  : <Button className="w-full" variant="danger" icon={<OctagonPause className="size-4" />} onClick={() => setConfirmStop(true)} disabled={!can("admin")}>Emergency stop</Button>}
              </div>
            )}
            {settings?.publishing && (
              <div className="mt-3 border-t border-border pt-2">
                <Toggle checked={settings.publishing.force_publish} disabled={!can("admin") || busy === "force"}
                  label="Force publish"
                  description="Publish the clips you pick now — no schedule, no daily limit. In My Videos: Force publish → pick videos."
                  onChange={async (on) => {
                    setBusy("force");
                    try {
                      await api("/settings/publishing", { method: "PATCH", body: { force_publish: on } });
                      reloadSettings();
                      toast("success", on ? "Force publish is on." : "Force publish is off.", {
                        undo: async () => {
                          await api("/settings/publishing", { method: "PATCH", body: { force_publish: !on } });
                          reloadSettings();
                        },
                      });
                    } catch (err) {
                      toast("error", err instanceof Error ? err.message : "Could not change Force publish");
                    } finally {
                      setBusy(null);
                    }
                  }} />
              </div>
            )}
            {!usage && usageError && (
              <ErrorState compact className="mt-5" title="Couldn't load today's AI spend" message={usageError} onRetry={reloadUsage} />
            )}
            {usage && (
              <div className="mt-5">
                <div className="flex justify-between text-[13px]"><span className="text-muted">Today</span><span>{money(usage.today_usd)} / {money(usage.budgets.daily)}</span></div>
                <div className="mt-1.5"><ProgressBar value={usage.budgets.daily ? usage.today_usd / usage.budgets.daily : 0} tone={usage.today_usd > usage.budgets.daily * 0.8 ? "warning" : "primary"} /></div>
              </div>
            )}
          </Card>

          <Card className="p-5">
            <SectionHeader title="Accounts" />
            {!connections && connectionsError ? (
              <ErrorState compact title="Couldn't load your accounts" message={connectionsError} onRetry={reloadConnections} />
            ) : (
              <ul className="space-y-2 text-[13px]">
                {["youtube", "instagram", "google_drive"].map((platform) => {
                  const account = connections?.accounts.find((a) => a.platform === platform);
                  return (
                    <li key={platform} className="flex items-center justify-between">
                      <span>{platformName(platform)}</span>
                      {account ? <StatusBadge label={account.status === "connected" ? "Connected" : "Reconnect"} /> : <Link href="/settings#connections" className="text-primary">Connect</Link>}
                    </li>
                  );
                })}
              </ul>
            )}
            <Link href="/settings#connections" className="mt-4 flex items-center gap-1.5 text-[13px] font-medium text-primary"><Send className="size-3.5" /> Manage publishing</Link>
          </Card>

          {(diagnostics || diagnosticsError) && (
            <Card className="p-5">
              <SectionHeader title="System health" />
              {diagnostics ? (
                <ul className="space-y-1.5 text-[13px]">
                  {["database", "workers", "ffmpeg", "redis", "disk"].map((key) => (
                    <li key={key} className="flex items-center justify-between">
                      <span className="capitalize text-muted">{key}</span>
                      <StatusBadge label={diagnostics[key]?.ok ? "OK" : key === "redis" ? "Degraded (optional)" : "Check"} />
                    </li>
                  ))}
                </ul>
              ) : (
                <ErrorState compact title="Couldn't check the system" message={diagnosticsError} onRetry={reloadDiagnostics} />
              )}
            </Card>
          )}
        </div>
      </div>

      <Modal open={confirmStop} onClose={() => setConfirmStop(false)} title="Emergency stop?"
        footer={<><Button variant="ghost" onClick={() => setConfirmStop(false)}>Cancel</Button>
          <Button variant="danger" loading={busy === "emergency_stop"} onClick={() => control("emergency_stop")}>Stop everything</Button></>}>
        <p className="text-sm text-muted">This cancels every running and queued job and every scheduled post, blocks publishing and stops all calls to external AI providers until you clear it. Videos already waiting on YouTube are switched to private.</p>
      </Modal>
    </div>
  );
}
