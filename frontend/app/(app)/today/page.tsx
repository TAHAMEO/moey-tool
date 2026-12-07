"use client";

import clsx from "clsx";
import { AlertTriangle, CalendarClock, CheckCircle2, ChevronLeft, ChevronRight, Clapperboard, ExternalLink, Eye, RotateCcw,
  Rocket, Send, XCircle } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { browserZone } from "@/components/schedule";
import { Badge, StatusBadge } from "@/components/status";
import { useToast } from "@/components/toast";
import { Button, Card, EmptyState, ErrorState, LinkButton, PageHeader, SectionHeader, Skeleton, Stat } from "@/components/ui";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useResource } from "@/lib/hooks";
import type { DayReport, ReportFailure } from "@/lib/types";

/** "2026-12-06" moved by whole days (worked on the date itself, so time zones can't shift it). */
function shiftDay(day: string, by: number): string {
  const date = new Date(`${day}T12:00:00Z`);
  date.setUTCDate(date.getUTCDate() + by);
  return date.toISOString().slice(0, 10);
}

/** Today's date ("2026-12-06") where the viewer is. */
function todayIn(zone: string): string {
  try {
    return new Intl.DateTimeFormat("en-CA", { timeZone: zone, year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date());
  } catch {
    return new Date().toISOString().slice(0, 10);
  }
}

function time(value: string): string {
  return new Date(value).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
}

function plural(n: number, word: string): string {
  return `${n} ${word}${n === 1 ? "" : "s"}`;
}

function Failure({ item, onRetry, retrying, canRetry }: {
  item: ReportFailure; onRetry: (jobId: string) => void; retrying: boolean; canRetry: boolean;
}) {
  return (
    <li className={clsx("py-4 first:pt-0 last:pb-0", item.resolved && "opacity-70")} data-kind={item.kind}>
      <div className="flex items-start gap-3">
        {item.resolved ? <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-success" /> : <XCircle className="mt-0.5 size-4 shrink-0 text-danger" />}
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <p className="font-medium">{item.kind === "video" ? `Making Shorts from “${item.title}”` : item.kind === "post" ? `“${item.title}”` : item.title}</p>
            {item.platform_name && <Badge>{item.platform_name}</Badge>}
            {item.times > 1 && <Badge tone="warning">failed {item.times} times</Badge>}
            {item.resolved && <Badge tone="success">{item.kind === "post" ? "Fixed: it went out later" : "Fixed since"}</Badge>}
            <span className="text-[12px] text-faint">{time(item.at)}</span>
          </div>
          <p className="mt-1.5 text-[13px]"><span className="font-medium">Why: </span><span className="text-muted">{item.why}</span></p>
          {!item.resolved && (
            <>
              <p className="mt-1 text-[13px]"><span className="font-medium">What to do: </span><span className="text-muted">{item.fix.what}</span></p>
              <div className="mt-3 flex flex-wrap gap-2">
                {item.fix.action && <LinkButton href={item.fix.action.href} size="sm" variant="primary">{item.fix.action.label}</LinkButton>}
                {item.retry_job_id && canRetry && (
                  <Button size="sm" variant="secondary" loading={retrying} icon={<RotateCcw className="size-3.5" />}
                    onClick={() => onRetry(item.retry_job_id!)}>Retry</Button>
                )}
                {item.project_id && item.fix.action?.href !== `/videos/${item.project_id}` && (
                  <LinkButton href={`/videos/${item.project_id}`} size="sm" variant="ghost">Open the video</LinkButton>
                )}
              </div>
            </>
          )}
        </div>
      </div>
    </li>
  );
}

export default function TodayPage() {
  const toast = useToast();
  const { can } = useAuth();
  const [day, setDay] = useState<string | null>(null);
  const [ready, setReady] = useState(false);
  const [retrying, setRetrying] = useState<string | null>(null);

  // ?date=2026-12-05 opens another day (links from Brain Chat); without it, today.
  useEffect(() => {
    const asked = new URLSearchParams(window.location.search).get("date");
    if (asked && /^\d{4}-\d{2}-\d{2}$/.test(asked) && asked < todayIn(browserZone())) setDay(asked);
    setReady(true);
  }, []);

  const zone = typeof window === "undefined" ? "UTC" : browserZone();
  const path = ready ? `/report/day?tz=${encodeURIComponent(zone)}${day ? `&date=${day}` : ""}` : null;
  const { data: report, error, reload, setData } = useResource<DayReport>(path, { poll: 30000 });

  // Another day: drop the one on screen so it can't be mistaken for the new one while it loads.
  const go = useCallback((next: string | null) => {
    const asked = next && next >= todayIn(zone) ? null : next;
    setData(null);
    setDay(asked);
    window.history.replaceState(null, "", asked ? `/today?date=${asked}` : "/today");
  }, [setData, zone]);

  async function retry(jobId: string) {
    setRetrying(jobId);
    try {
      await api(`/jobs/${jobId}/retry`, { method: "POST" });
      toast("success", "Retrying. It shows here when it's done.");
      reload();
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not retry");
    } finally {
      setRetrying(null);
    }
  }

  const current = day ?? report?.date ?? (ready ? todayIn(zone) : null);
  const title = !report || report.is_today ? "What happened today" : `What happened: ${report.label}`;
  const nothing = report && !report.posted.length && !report.failed.length && !report.videos.length && !report.needs_you.length
    && !report.upcoming.length && !report.automation.runs;

  return (
    <div className="mx-auto max-w-5xl px-4 py-8 sm:px-6">
      <PageHeader title={title} description={report?.headline ?? "What went out, what didn't and what to do about it."}
        action={current && (
          <div className="flex items-center gap-1.5" role="group" aria-label="Pick a day">
            <Button size="sm" variant="secondary" aria-label="Previous day" icon={<ChevronLeft className="size-4" />}
              onClick={() => go(shiftDay(current, -1))} />
            <Button size="sm" variant={day === null ? "primary" : "secondary"} onClick={() => go(null)}>Today</Button>
            <Button size="sm" variant="secondary" aria-label="Next day" icon={<ChevronRight className="size-4" />}
              disabled={day === null} onClick={() => go(shiftDay(current, 1))} />
          </div>
        )} />

      {error && !report && (
        <ErrorState title="Couldn't load this day's report" message={error} onRetry={reload}
          action={day !== null && <Button size="sm" variant="secondary" onClick={() => go(null)}>Back to today</Button>} />
      )}
      {!report && !error && <div className="space-y-3"><Skeleton className="h-24" /><Skeleton className="h-64" /></div>}

      {report && (
        <div className="space-y-6">
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Stat label="Posted" value={report.summary.posted} icon={<Send className="size-4" />}
              hint={report.summary.in_inbox ? `${plural(report.summary.in_inbox, "draft")} in your TikTok inbox`
                : report.summary.views !== null ? `${report.summary.views.toLocaleString()} views so far` : "Shorts that went out"} />
            <Stat label="Didn't work" value={report.summary.failed} icon={<XCircle className="size-4" />}
              hint={report.summary.failed ? "see below for what to do" : report.failed.length ? "all fixed since" : "nothing failed"} />
            <Stat label="Shorts made" value={report.summary.shorts_made} icon={<Clapperboard className="size-4" />}
              hint={report.summary.videos_added ? `from ${plural(report.summary.videos_added, "new video")}`
                : report.summary.shorts_made ? "from videos added earlier" : "none yet"} />
            <Stat label={report.is_today ? "Needs you" : "Day"} value={report.is_today ? report.summary.needs_you : report.label}
              icon={report.is_today ? <AlertTriangle className="size-4" /> : <CalendarClock className="size-4" />}
              hint={report.is_today ? (report.summary.needs_you ? "things to do now" : "all good right now") : report.date} />
          </div>

          {report.needs_you.length > 0 && (
            <Card className="border-warning/40 p-5" role="region" aria-label="Needs you">
              <SectionHeader title="Needs you" description="Things to do now, most urgent first." />
              <ul className="space-y-3">
                {report.needs_you.map((need) => (
                  <li key={`${need.kind}-${need.title}`} className="flex flex-wrap items-start gap-3 rounded-xl bg-warning-soft/60 p-3.5" data-kind={need.kind}>
                    <AlertTriangle className="mt-0.5 size-4 shrink-0 text-warning" />
                    <div className="min-w-0 flex-1">
                      <p className="text-[14px] font-medium">{need.title}</p>
                      <p className="mt-0.5 text-[13px] text-muted">{need.detail}</p>
                    </div>
                    {need.action && <LinkButton href={need.action.href} size="sm" variant="secondary">{need.action.label}</LinkButton>}
                  </li>
                ))}
              </ul>
            </Card>
          )}

          {report.failed.length > 0 && (
            <Card className="p-5" role="region" aria-label="Didn't work">
              <SectionHeader title="Didn't work" description="Why, and what to do about it." />
              <ul className="divide-y divide-border">
                {report.failed.map((item) => (
                  <Failure key={`${item.kind}-${item.retry_job_id ?? item.title}-${item.at}`} item={item} onRetry={retry}
                    retrying={retrying === item.retry_job_id} canRetry={can("editor")} />
                ))}
              </ul>
            </Card>
          )}

          {report.posted.length > 0 && (
            <Card className="p-5" role="region" aria-label="Posted">
              <SectionHeader title="Posted" />
              <ul className="divide-y divide-border">
                {report.posted.map((post) => (
                  <li key={`${post.platform}-${post.at}-${post.title}`} className="flex flex-wrap items-center gap-3 py-3 first:pt-0 last:pb-0">
                    <CheckCircle2 className="size-4 shrink-0 text-success" />
                    <div className="min-w-0 flex-1">
                      <Link href={`/videos/${post.project_id}`} className="line-clamp-2 break-words text-[14px] font-medium hover:text-primary">“{post.title}”</Link>
                      <p className="text-[12px] text-muted">
                        {post.platform_name}{post.account ? ` · ${post.account}` : ""} · {time(post.at)}
                        {post.note ? ` · ${post.note}` : ""}
                      </p>
                    </div>
                    {post.views !== null && <Badge tone="info"><Eye className="size-3" /> {post.views.toLocaleString()}</Badge>}
                    {post.url && <LinkButton href={post.url} external size="sm" variant="ghost" icon={<ExternalLink className="size-3.5" />}>Open</LinkButton>}
                  </li>
                ))}
              </ul>
            </Card>
          )}

          {report.videos.length > 0 && (
            <Card className="p-5" role="region" aria-label="Videos and Shorts">
              <SectionHeader title="Videos and Shorts" />
              <ul className="divide-y divide-border">
                {report.videos.map((video) => (
                  <li key={video.project_id} className="flex flex-wrap items-center gap-3 py-3 first:pt-0 last:pb-0">
                    <Clapperboard className="size-4 shrink-0 text-primary" />
                    <div className="min-w-0 flex-1">
                      <Link href={`/videos/${video.project_id}`} className="line-clamp-2 break-words text-[14px] font-medium hover:text-primary">{video.title}</Link>
                      <p className="text-[12px] text-muted">
                        {video.added ? "Added" : "Added earlier"}{video.shorts ? ` · ${plural(video.shorts, "Short")} made` : ""}
                      </p>
                    </div>
                    <StatusBadge label={video.status_label} status={video.status} />
                  </li>
                ))}
              </ul>
            </Card>
          )}

          {report.upcoming.length > 0 && (
            <Card className="p-5" role="region" aria-label="Coming up">
              <SectionHeader title="Coming up" description="The next 24 hours." />
              <ul className="space-y-2">
                {report.upcoming.map((post) => (
                  <li key={`${post.platform}-${post.at}-${post.title}`} className="flex items-center gap-3 text-[13px]">
                    <CalendarClock className="size-4 shrink-0 text-primary" />
                    <Link href={`/videos/${post.project_id}`} className="min-w-0 flex-1 truncate font-medium hover:text-primary">“{post.title}”</Link>
                    <span className="shrink-0 text-muted">{post.platform_name} · {time(post.at)}</span>
                  </li>
                ))}
              </ul>
            </Card>
          )}

          {(report.automation.runs > 0 || (report.automation.enabled && report.is_today)) && (
            <Card className="p-5" role="region" aria-label="Full automation">
              <SectionHeader title="Full automation"
                description={report.automation.runs ? `Ran ${plural(report.automation.runs, "time")}.` : "On, but it hasn't run on this day yet."}
                action={<Link href="/autopilot" className="text-[13px] font-medium text-primary">Open Full automation →</Link>} />
              {report.automation.picked.length > 0 && (
                <ul className="space-y-1.5 text-[13px]">
                  {report.automation.picked.map((pick) => (
                    <li key={`${pick.title}-${pick.topic}`} className="flex flex-wrap items-center gap-2">
                      <Rocket className="size-3.5 shrink-0 text-primary" />
                      {pick.project_id ? <Link href={`/videos/${pick.project_id}`} className="font-medium hover:text-primary">{pick.title}</Link>
                        : <span className="font-medium">{pick.title}</span>}
                      <span className="text-muted">{pick.topic ? `· ${pick.topic} ` : ""}· {pick.rights}</span>
                    </li>
                  ))}
                </ul>
              )}
              {report.automation.failed.map((run) => (
                <p key={run.at} className="mt-2 text-[13px] text-danger">A run at {time(run.at)} failed: {run.why}</p>
              ))}
              {report.automation.notes.length > 0 && (
                <ul className="mt-3 space-y-1 text-[12px] text-muted">
                  {report.automation.notes.map((note) => <li key={note}>• {note}</li>)}
                </ul>
              )}
            </Card>
          )}

          {nothing && (
            <EmptyState icon={<CalendarClock className="size-5" />}
              title={report.is_today ? "Nothing has happened yet today" : "Nothing happened on this day"}
              description="Posts, failures and Shorts made show up here as they happen."
              action={report.is_today ? <LinkButton href="/" size="sm">Open Brain Chat</LinkButton> : undefined} />
          )}

          <p className="text-[12px] text-faint">Times are in your time zone ({report.timezone}). The page updates by itself.</p>
        </div>
      )}
    </div>
  );
}
