"use client";

import { Check, Play, Radar, Rocket, ShieldCheck, X } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { Chips } from "@/components/settings/shared";
import { Badge } from "@/components/status";
import { useToast } from "@/components/toast";
import { previousValues } from "@/components/settings/shared";
import { Button, Card, EmptyState, ErrorState, Field, Input, Modal, PageHeader, SectionHeader, Select, Skeleton, Toggle } from "@/components/ui";
import { api, platformName, timeAgo } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useResource } from "@/lib/hooks";
import type { AutomationSettings, AutomationStatus, AutomationWaiting } from "@/lib/types";

const RIGHTS: Record<string, string> = {
  owned: "your video", cc_by: "Creative Commons (credited)", permission: "creator allows clipping (credited)",
  third_party: "another creator's video (credited, waits for your OK)",
};

function TagInput({ value, onChange, placeholder, disabled, "aria-label": ariaLabel }: {
  value: string[]; onChange: (v: string[]) => void; placeholder: string; disabled?: boolean; "aria-label"?: string;
}) {
  return (
    <Input defaultValue={value.join(", ")} key={value.join("|")} placeholder={placeholder} disabled={disabled} aria-label={ariaLabel}
      onBlur={(e) => {
        const next = e.target.value.split(",").map((t) => t.trim()).filter(Boolean);
        if (next.join("|") !== value.join("|")) onChange(next);
      }} />
  );
}

export default function AutopilotPage() {
  const toast = useToast();
  const { can } = useAuth();
  const admin = can("admin");
  const editor = can("editor");
  const [deciding, setDeciding] = useState<string | null>(null);
  const { data, error, reload } = useResource<AutomationStatus>("/automation", { poll: 20000 });
  const [confirm, setConfirm] = useState<Partial<AutomationSettings> | null>(null);
  const [running, setRunning] = useState(false);
  const s = data?.settings;

  async function save(patch: Partial<AutomationSettings>) {
    const before = previousValues(s as unknown as Record<string, unknown> | undefined, patch);
    // Undo never switches automation (or publishing by itself) back on without the confirmation card.
    const unguarded = before && !Object.entries(before).some(([k, v]) => ["enabled", "auto_publish", "auto_publish_licensed"].includes(k) && v);
    try {
      await api("/settings/automation", { method: "PATCH", body: patch });
      reload();
      toast("success", "Saved.", unguarded ? {
        undo: async () => {
          await api("/settings/automation", { method: "PATCH", body: before });
          reload();
        },
      } : undefined);
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not save");
    }
  }
  // Switching on, or letting it publish by itself, always asks first.
  const guarded = (patch: Partial<AutomationSettings>) =>
    Object.entries(patch).some(([k, v]) => ["enabled", "auto_publish", "auto_publish_licensed"].includes(k) && v) ? setConfirm(patch) : save(patch);

  async function runNow() {
    setRunning(true);
    try {
      await api("/automation/run", { method: "POST" });
      toast("info", "Looking for trends — the result appears below in a minute.");
      window.setTimeout(reload, 15000);
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not start");
    } finally {
      setRunning(false);
    }
  }

  // One click: approve all of a video's Shorts (posted at each account's best free hour) or skip them.
  async function decide(w: AutomationWaiting, ok: boolean) {
    setDeciding(w.job_id);
    try {
      const ids = w.shorts.map((x) => x.package_id);
      await api(`/jobs/${w.job_id}/approve`, { method: "POST", body: ok ? { approved: ids } : { approved: [], rejected: ids } });
      toast("success", ok ? "Approved — they go out at each account's best time." : "Skipped — nothing was posted.");
      reload();
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not save");
    } finally {
      setDeciding(null);
    }
  }

  async function account(id: string, patch: { enabled?: boolean; topics?: string[] }) {
    const current = data?.accounts.find((a) => a.id === id);
    const before = previousValues(current?.automation as Record<string, unknown> | undefined, patch);
    try {
      await api(`/automation/accounts/${id}`, { method: "PATCH", body: patch });
      reload();
      toast("success", `${current?.display_name ?? "Account"}: saved.`, before ? {
        undo: async () => {
          await api(`/automation/accounts/${id}`, { method: "PATCH", body: before });
          reload();
        },
      } : undefined);
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not save");
    }
  }

  return (
    <div className="mx-auto max-w-5xl px-4 py-8 sm:px-6">
      <PageHeader title="Full automation"
        description="Finds what's trending, makes Shorts from your videos or from the trending videos themselves, posts them across your accounts — different Shorts on each — and learns what gets you views."
        action={admin && s ? <Button icon={<Play className="size-4" />} loading={running} onClick={runNow}>Run now</Button> : undefined} />

      {!data && error && <ErrorState title="Couldn't load Full automation" message={error} onRetry={reload} />}
      {!data && !error && <div className="space-y-4"><Skeleton className="h-28" /><Skeleton className="h-64" /></div>}

      {s && (
        <Card className="mb-6 p-5">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div className="flex items-start gap-3">
              <div className="flex size-10 items-center justify-center rounded-xl bg-primary-soft text-primary"><Rocket className="size-5" /></div>
              <div>
                <p className="text-[15px] font-semibold">{s.enabled ? "Full automation is on" : "Full automation is off"}</p>
                <p className="mt-0.5 max-w-xl text-[13px] text-muted">
                  {s.enabled ? `Runs every ${s.run_every_hours} h: ${s.videos_per_run} video(s), ${s.clips_per_video} Shorts each. ` : ""}
                  {s.auto_publish ? "Shorts are published by themselves within your daily limits." : "Shorts wait for your approval before anything is posted."}
                </p>
              </div>
            </div>
            <Toggle checked={s.enabled} disabled={!admin} onChange={(v) => guarded({ enabled: v })} label={s.enabled ? "On" : "Off"} aria-label="Full automation" />
          </div>
          <div className="mt-4 flex items-start gap-2 rounded-xl bg-surface-2 p-3 text-[12px] text-muted">
            <ShieldCheck className="mt-0.5 size-4 shrink-0 text-success" />
            <p>Your own videos come first. Shorts made from other creators' trending videos credit the creator and wait for your OK before posting
              (YouTube can claim the views or give a copyright strike for reposts). Creators who allow clipping can post by themselves.
              Trends come from official APIs (YouTube, Pinterest) — TikTok and Instagram give apps no trending feed.</p>
          </div>
        </Card>
      )}

      {s && (
        <Card className="mb-6 divide-y divide-border">
          <div className="space-y-4 p-4">
            <SectionHeader title="What to look for" />
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Your niche (topics)" hint="empty = whatever is trending">
                <TagInput value={s.topics} disabled={!admin} placeholder="pricing, freelancing, productivity" onChange={(topics) => save({ topics })} />
              </Field>
              <Field label="Country for trends" hint="ISO code: US, GB, PK, IN…">
                <Input defaultValue={s.region} key={s.region} maxLength={2} disabled={!admin}
                  onBlur={(e) => { const v = e.target.value.trim().toUpperCase(); if (/^[A-Z]{2}$/.test(v) && v !== s.region) save({ region: v }); }} />
              </Field>
            </div>
            <Field label="Read trends from" group>
              <Chips value={s.scan_platforms} disabled={!admin} onChange={(scan_platforms) => scan_platforms.length && save({ scan_platforms })}
                options={[{ value: "youtube", label: "YouTube (trending + searches)" }, { value: "pinterest", label: "Pinterest Trends" }]} />
            </Field>
          </div>
          <div className="space-y-4 p-4">
            <SectionHeader title="Where videos come from" />
            <Chips value={s.sources} disabled={!admin} onChange={(sources) => sources.length && guarded({ sources })}
              options={[{ value: "own_videos", label: "My own videos" },
                { value: "trending_videos", label: "Trending videos & Shorts (you OK each)" },
                { value: "creative_commons", label: "Creative Commons (credited)" },
                { value: "permission_channels", label: "Creators who allow clipping" }]} />
            {s.sources.includes("trending_videos") && (
              <div className="space-y-3 rounded-xl bg-surface-2 p-3">
                <p className="text-[12px] text-muted">
                  Uses YouTube's trending videos and the week's most viewed Shorts{s.topics.length ? " in your niche" : ""}. Each Short credits the
                  creator and waits below for your OK. Needs “Download public videos” on (Settings → Sources).
                </p>
                <div className="grid gap-4 sm:grid-cols-2">
                  <Field label="Shortest trending video" hint="20 seconds lets trending Shorts in; longer = only full videos">
                    <Select value={String(s.trending_min_seconds)} onChange={(v) => save({ trending_min_seconds: Number(v) })}
                      options={[...new Set([20, 30, 60, 120, 300, s.trending_min_seconds])].sort((a, b) => a - b)
                        .map((n) => ({ value: String(n), label: n < 60 ? `${n} seconds` : `${+(n / 60).toFixed(1)} minute${n > 60 ? "s" : ""}` }))} />
                  </Field>
                  <Toggle checked={s.skip_music} disabled={!admin} onChange={(v) => save({ skip_music: v })}
                    label="Skip music videos" description="Record labels block or claim clips of them almost every time." />
                  <Toggle checked={s.prefer_trending} disabled={!admin} onChange={(v) => save({ prefer_trending: v })}
                    label="Use trending videos first" description="Your own videos only fill the places left over. Off: the best match wins, and your own videos count more." />
                </div>
              </div>
            )}
            {(s.sources.includes("permission_channels") || s.sources.includes("trending_videos")) && (
              <Field label="Creators who allow clipping" hint="YouTube channel IDs (UC…) of creators who let you clip their videos — their Shorts can post by themselves">
                <TagInput value={s.permission_channels} disabled={!admin} placeholder="UCxxxxxxxx, UCyyyyyyyy" onChange={(permission_channels) => guarded({ permission_channels })} />
              </Field>
            )}
          </div>
          <div className="space-y-4 p-4">
            <SectionHeader title="How much, how often" />
            <div className="grid gap-4 sm:grid-cols-3">
              <Field label="Run every">
                <Select value={String(s.run_every_hours)} onChange={(v) => save({ run_every_hours: Number(v) })}
                  options={[3, 6, 12, 24, 48].map((h) => ({ value: String(h), label: `${h} hours` }))} />
              </Field>
              <Field label="Videos per run">
                <Select value={String(s.videos_per_run)} onChange={(v) => save({ videos_per_run: Number(v) })}
                  options={[1, 2, 3, 5].map((n) => ({ value: String(n), label: String(n) }))} />
              </Field>
              <Field label="Shorts per video">
                <Select value={String(s.clips_per_video)} onChange={(v) => save({ clips_per_video: Number(v) })}
                  options={[1, 2, 3, 5].map((n) => ({ value: String(n), label: String(n) }))} />
              </Field>
            </div>
            <Toggle checked={s.auto_publish} disabled={!admin} onChange={(v) => guarded({ auto_publish: v })}
              label="Publish by itself" description="Off: Shorts wait for your approval (below and in My Videos). On: they go out at each account's best free hour, within its daily limit. Shorts from other creators' trending videos always wait for your OK." />
            {s.sources.some((x) => x !== "own_videos") && (
              <Toggle checked={s.auto_publish_licensed} disabled={!admin || !s.auto_publish} onChange={(v) => guarded({ auto_publish_licensed: v })}
                label="…also Shorts from Creative Commons videos and creators who allow clipping" description="Always credited to the creator. Off: you confirm each one." />
            )}
          </div>
        </Card>
      )}

      {data && (data.waiting ?? []).length > 0 && (
        <div className="mb-6">
          <SectionHeader title="Waiting for your OK" description="Shorts Full automation made. Approve to post them at each account's best time, or skip." />
          <div className="space-y-2">
            {data.waiting.map((w) => (
              <Card key={w.job_id} className="p-3">
                <div className="flex flex-wrap items-start gap-3">
                  <div className="min-w-[200px] flex-1">
                    <p className="truncate text-[13px] font-medium">
                      <Link href={`/videos/${w.project_id}`} className="hover:underline">{w.title}</Link>
                    </p>
                    <p className="mt-0.5 text-[12px] text-muted">
                      {w.shorts.length} Short{w.shorts.length === 1 ? "" : "s"} · {[...new Set(w.shorts.map((x) => platformName(x.platform)))].join(", ")}
                      {w.rights ? ` · ${RIGHTS[w.rights] ?? w.rights}` : ""}{w.topic ? ` · “${w.topic}”` : ""}
                    </p>
                    {/* Other flags (weak opening, caption words, quality) — "another creator's video" is already said above. */}
                    {[...new Set(w.shorts.map((x) => x.reason).filter((r): r is string => !!r && !(w.rights === "third_party" && r.startsWith("made from another creator"))))]
                      .map((r) => <p key={r} className="mt-0.5 text-[12px] text-warning">{r}</p>)}
                    {w.credit && <p className="mt-0.5 line-clamp-1 text-[12px] text-faint">{w.credit}</p>}
                  </div>
                  {editor && (
                    <div className="ml-auto flex gap-2">
                      <Button variant="ghost" icon={<X className="size-4" />} disabled={deciding !== null} onClick={() => decide(w, false)}>Skip</Button>
                      <Button icon={<Check className="size-4" />} loading={deciding === w.job_id} disabled={deciding !== null} onClick={() => decide(w, true)}>Approve</Button>
                    </div>
                  )}
                </div>
              </Card>
            ))}
          </div>
        </div>
      )}

      {data && (
        <div className="mb-6">
          <SectionHeader title="Your accounts" description="Each account gets different Shorts — the ones that fit its topics best. Add accounts in Settings → Accounts." />
          {data.accounts.length === 0 ? (
            <p className="text-[13px] text-muted">No publishing accounts yet. <Link href="/settings#connections" className="text-primary hover:underline">Connect one</Link>.</p>
          ) : (
            <div className="space-y-2">
              {data.accounts.map((a) => (
                <Card key={a.id} className="flex flex-wrap items-center gap-3 p-3">
                  <Badge>{platformName(a.platform)}</Badge>
                  <span className="min-w-0 flex-1 text-[13px] font-medium">{a.display_name}</span>
                  <div className="w-full sm:w-72">
                    <TagInput value={a.automation.topics} disabled={!admin} placeholder="this account's topics" onChange={(topics) => account(a.id, { topics })}
                      aria-label={`Topics for ${a.display_name}`} />
                  </div>
                  <Toggle checked={a.automation.enabled} disabled={!admin} onChange={(v) => account(a.id, { enabled: v })} label="Use"
                    aria-label={`Use ${a.display_name}`} />
                </Card>
              ))}
            </div>
          )}
        </div>
      )}

      {data && (
        <div className="mb-6">
          <SectionHeader title="Runs" description="What each run found, what it chose and why." />
          {data.runs.length === 0 ? (
            <EmptyState icon={<Radar className="size-5" />} title="No runs yet" description="Switch it on, or press Run now."
              action={admin && s ? <Button size="sm" icon={<Play className="size-4" />} loading={running} onClick={runNow}>Run now</Button> : undefined} />
          ) : (
            <div className="space-y-3">
              {data.runs.map((run) => (
                <Card key={run.id} className="p-4">
                  <div className="flex flex-wrap items-center gap-2 text-[13px]">
                    <Badge tone={run.status === "done" ? "success" : run.status === "failed" ? "danger" : "neutral"}>{run.status}</Badge>
                    <span className="text-muted">{run.trigger === "manual" ? "Run now" : "Scheduled"} · {timeAgo(run.started_at)}</span>
                    {run.error && <span className="text-danger">{run.error}</span>}
                  </div>
                  {(run.summary.topics ?? []).length > 0 && (
                    <div className="mt-2 text-[12px]">
                      <p className="font-medium">Trending topics</p>
                      <ul className="mt-1 space-y-0.5 text-muted">
                        {(run.summary.topics ?? []).slice(0, 5).map((t) => <li key={t.name}><span className="text-text">{t.name}</span> — {t.why}</li>)}
                      </ul>
                    </div>
                  )}
                  {(run.summary.picks ?? []).length > 0 && (
                    <div className="mt-2 text-[12px]">
                      <p className="font-medium">Videos chosen</p>
                      <ul className="mt-1 space-y-0.5 text-muted">
                        {(run.summary.picks ?? []).map((p) => (
                          <li key={p.source}><span className="text-text">{p.title}</span> · {RIGHTS[p.rights] ?? p.rights} — {p.reason}</li>
                        ))}
                      </ul>
                    </div>
                  )}
                  {(run.summary.notes ?? []).length > 0 && (
                    <ul className="mt-2 space-y-0.5 text-[12px] text-faint">{(run.summary.notes ?? []).map((n, i) => <li key={i}>{n}</li>)}</ul>
                  )}
                  {(run.summary.projects ?? []).length > 0 && (
                    <div className="mt-2 flex flex-wrap gap-2 text-[12px]">
                      {(run.summary.projects ?? []).map((id) => <Link key={id} href={`/videos/${id}`} className="text-primary hover:underline">Open project →</Link>)}
                    </div>
                  )}
                </Card>
              ))}
            </div>
          )}
        </div>
      )}

      {data && (data.learned?.posts ?? 0) > 0 && (
        <div className="mb-6">
          <SectionHeader title="What it learned" description={`From ${data.learned.posts} of your published Shorts (views at 24 hours or later).`} />
          <Card className="space-y-2 p-4 text-[13px]">
            {Object.entries(data.learned.topics ?? {}).map(([topic, weight]) => (
              <p key={topic}><span className="font-medium">{topic}</span>: {weight >= 1 ? "preferred" : "used less"} ({weight}x)</p>
            ))}
            {Object.keys(data.learned.topics ?? {}).length === 0 && <p className="text-muted">Not enough automated posts with numbers yet.</p>}
          </Card>
        </div>
      )}

      {data && data.trends.length > 0 && (
        <div className="mb-6">
          <SectionHeader title="Trending now" description={s?.sources.includes("trending_videos")
            ? "From the last scan. Videos chosen above are downloaded to make Shorts; the rest are only read."
            : "From the last scan. These are only read: to make Shorts from them, switch on “Trending videos & Shorts” under “Where videos come from”."} />
          <div className="grid gap-2 sm:grid-cols-2">
            {data.trends.slice(0, 12).map((t, i) => (
              <Card key={i} className="p-3 text-[12px]">
                <p className="line-clamp-2 text-[13px] font-medium">{t.url ? <a href={t.url} target="_blank" rel="noreferrer" className="hover:underline">{t.title}</a> : t.title}</p>
                <p className="mt-1 text-muted">{platformName(t.platform)}{t.channel ? ` · ${t.channel}` : ""}{t.velocity ? ` · ${Math.round(t.velocity).toLocaleString()}${t.kind === "keyword" ? "% growth" : " views/hour"}` : ""}</p>
              </Card>
            ))}
          </div>
        </div>
      )}

      <Modal open={confirm !== null} onClose={() => setConfirm(null)} title="Let it work on its own?"
        footer={<><Button variant="ghost" onClick={() => setConfirm(null)}>Cancel</Button>
          <Button onClick={() => { if (confirm) void save(confirm); setConfirm(null); }}>Yes, switch it on</Button></>}>
        <p className="text-sm text-muted">
          Full automation will start projects{confirm?.auto_publish || confirm?.auto_publish_licensed ? " and publish Shorts" : ""} without asking, within your daily limits.
          Pause or the emergency stop (top bar) stops it at any time, and every run is listed here with its reasons.
        </p>
      </Modal>
    </div>
  );
}
