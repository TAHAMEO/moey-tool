"use client";

import { CalendarClock, ExternalLink, Send, Zap } from "lucide-react";
import { useState } from "react";
import { choiceIso, choiceProblem, defaultChoice, formatWhen, SchedulePicker, type ScheduleChoice } from "@/components/schedule";
import { Badge, StatusBadge } from "@/components/status";
import { useToast } from "@/components/toast";
import { Button, Field, Input, Modal, Select, Textarea } from "@/components/ui";
import { api, formatDate, platformName } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { ForcePublishResult, Package } from "@/lib/types";

const PLATFORM_FORMAT: Record<string, string> = {
  youtube: "YouTube Shorts", instagram: "Instagram Reels", tiktok: "TikTok", facebook: "Facebook Reels", pinterest: "Pinterest",
};

export function PackageEditor({ pkg, onChanged, forceEnabled = false }: { pkg: Package; onChanged: () => void; forceEnabled?: boolean }) {
  const toast = useToast();
  const { can } = useAuth();
  const [draft, setDraft] = useState({
    title: pkg.title, description: pkg.description, tags: pkg.tags.join(", "),
    caption: pkg.caption, hashtags: pkg.hashtags.join(" "), privacy: pkg.privacy,
  });
  const [saving, setSaving] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const [when, setWhen] = useState<ScheduleChoice>(() => defaultChoice(pkg.scheduled_at));
  const [busy, setBusy] = useState(false);
  const youtube = pkg.platform === "youtube";
  const published = pkg.publications.find((p) => p.status === "published");
  const inInbox = pkg.status === "in_inbox"; // a TikTok draft: the creator posts it from the TikTok app
  const scheduled = pkg.status === "scheduled";
  const missed = pkg.status === "missed";
  const waitingOnYouTube = pkg.publications.find((p) => p.status === "scheduled" || p.status === "held");
  const forced = Boolean(pkg.force) && !published && !inInbox;
  const job = pkg.publish_job;
  const nextTry = job?.run_after && new Date(job.run_after).getTime() > Date.now() + 30_000 ? job.run_after : null;

  /** Saves the edits; false (and the error shown) when that failed. Before publishing it saves quietly. */
  async function save(announce = true) {
    setSaving(true);
    const body = youtube
      ? { title: draft.title, description: draft.description, tags: draft.tags.split(",").map((t) => t.trim()).filter(Boolean), privacy: draft.privacy }
      : { caption: draft.caption, hashtags: draft.hashtags.split(/\s+/).filter(Boolean) };
    const before = youtube
      ? { title: pkg.title, description: pkg.description, tags: pkg.tags, privacy: pkg.privacy }
      : { caption: pkg.caption, hashtags: pkg.hashtags };
    try {
      await api(`/packages/${pkg.id}`, { method: "PATCH", body });
      if (announce) {
        toast("success", "Saved.", JSON.stringify(body) !== JSON.stringify(before) ? {
          undo: async () => {
            await api(`/packages/${pkg.id}`, { method: "PATCH", body: before });
            setDraft((d) => ({ ...d, title: pkg.title, description: pkg.description, tags: pkg.tags.join(", "),
              caption: pkg.caption, hashtags: pkg.hashtags.join(" "), privacy: pkg.privacy }));
            onChanged();
          },
        } : undefined);
      }
      onChanged();
      return true;
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Save failed");
      return false;
    } finally {
      setSaving(false);
    }
  }

  function openPublish(mode: "now" | "later") {
    setWhen({ ...defaultChoice(pkg.scheduled_at), mode });
    setConfirm(true);
  }

  async function publish() {
    const at = choiceIso(when);
    setBusy(true);
    try {
      if (!(await save(false))) return; // don't publish the old text after a failed save
      await api(`/packages/${pkg.id}/publish`, { method: "POST", body: at ? { scheduled_at: at } : {} });
      // A post scheduled for later can be taken back; one going out now can't (it was confirmed first).
      toast("success", at
        ? `Scheduled for ${formatWhen(at)}. It's marked published only after the platform confirms.`
        : "Publishing started — it's marked published only after the platform confirms.", at ? {
        undo: async () => {
          await api(`/packages/${pkg.id}/unschedule`, { method: "POST" });
          onChanged();
        },
      } : undefined);
      setConfirm(false);
      onChanged();
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not publish");
    } finally {
      setBusy(false);
    }
  }

  async function forcePublish() {
    setBusy(true);
    try {
      if (!(await save(false))) return;
      const res = await api<ForcePublishResult>("/packages/force-publish", { method: "POST", body: { package_ids: [pkg.id], turn_on: true } });
      if (res.started.length) toast("success", "Force publishing — it goes out now, or as soon as the platform's limit resets.");
      else toast("error", res.skipped[0]?.reason ?? "Could not force publish");
      onChanged();
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not force publish");
    } finally {
      setBusy(false);
    }
  }

  async function unschedule() {
    setBusy(true);
    try {
      await api(`/packages/${pkg.id}/unschedule`, { method: "POST" });
      // Undo schedules it again for the same time, while that is still ahead (not for an upload YouTube holds).
      const at = pkg.scheduled_at;
      const again = !waitingOnYouTube && at && new Date(at).getTime() > Date.now() + 60_000;
      toast("success", waitingOnYouTube ? "Schedule cancelled. The upload stays on YouTube as a private video." : "Schedule cancelled.", again ? {
        undo: async () => {
          await api(`/packages/${pkg.id}/publish`, { method: "POST", body: { scheduled_at: at } });
          onChanged();
        },
      } : undefined);
      onChanged();
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not cancel");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="rounded-xl border border-border p-4">
      <div className="mb-3 flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="text-sm font-semibold">{PLATFORM_FORMAT[pkg.platform] ?? platformName(pkg.platform)}</span>
          {forced && <Badge tone="warning">force publish</Badge>}
          <Badge tone="neutral">{pkg.metadata_method.replace("_", " ")}</Badge>
        </div>
        <StatusBadge label={missed ? "missed its time" : inInbox ? "in your TikTok inbox" : pkg.status.replace("_", " ")} />
      </div>
      {forced && (
        <div className="mb-3 rounded-xl bg-warning-soft px-3 py-2.5 text-[13px] text-text">
          <div className="flex items-start gap-2">
            <Zap className="mt-0.5 size-4 shrink-0 text-warning" />
            <div className="min-w-0">
              <p className="font-medium">{job ? job.label : "Force publish"}{nextTry ? ` — next try ${formatWhen(nextTry)}` : ""}</p>
              <p className="mt-0.5 text-[12px] text-muted">
                Goes out ahead of everything else, with no schedule and no daily limit. If the platform's own limit is reached, it waits for the reset and then goes out by itself.
              </p>
            </div>
          </div>
          {can("editor") && (
            <div className="mt-2 flex flex-wrap gap-2">
              <Button size="sm" variant="secondary" loading={busy} onClick={forcePublish}>Try again now</Button>
              {scheduled && <Button size="sm" variant="ghost" loading={busy} onClick={unschedule}>Stop</Button>}
            </div>
          )}
        </div>
      )}
      {inInbox && (
        <div role="status" className="mb-3 rounded-xl bg-warning-soft px-3 py-2.5 text-[13px] text-text">
          <p className="font-medium">In your TikTok inbox — not posted yet</p>
          <p className="mt-0.5 text-[12px] text-muted">
            Open TikTok to finish posting it. CLIPFORGE marks it published once TikTok says it&apos;s posted (it checks for a week).
          </p>
        </div>
      )}
      {!forced && (scheduled || missed) && (
        <div className={`mb-3 rounded-xl px-3 py-2.5 text-[13px] ${missed ? "bg-warning-soft text-warning" : "bg-primary-soft/60 text-text"}`}>
          <div className="flex items-start gap-2">
            <CalendarClock className="mt-0.5 size-4 shrink-0" />
            <div className="min-w-0">
              {missed ? (
                <p>Its time ({formatWhen(pkg.scheduled_at)}) passed while CLIPFORGE wasn't running or publishing was on hold. Pick a new time or publish it now.</p>
              ) : (
                <>
                  <p className="font-medium">{pkg.scheduled_at ? `Goes live ${formatWhen(pkg.scheduled_at)}` : "Waiting for the next free slot (daily limit or quota)"}</p>
                  <p className="mt-0.5 text-[12px] text-muted">
                    {pkg.schedule_mode === "youtube"
                      ? (waitingOnYouTube ? "Uploaded as private; YouTube makes it public at that time, even if this computer is off." : "It uploads shortly as private; YouTube then makes it public at that time.")
                      : "CLIPFORGE prepares it about 10 minutes before and posts it at that time — keep CLIPFORGE running."}
                    {" "}Edits you save before then are used.
                  </p>
                </>
              )}
            </div>
          </div>
          {can("editor") && (
            <div className="mt-2 flex flex-wrap gap-2">
              <Button size="sm" variant="secondary" onClick={() => openPublish("later")}>{missed ? "Pick a new time" : "Change time"}</Button>
              <Button size="sm" variant="ghost" onClick={() => openPublish("now")}>Publish now</Button>
              <Button size="sm" variant="ghost" loading={busy} onClick={unschedule}>Cancel schedule</Button>
            </div>
          )}
        </div>
      )}
      {youtube ? (
        <div className="space-y-3">
          <Field label="Title" hint={`${draft.title.length}/100`}><Input value={draft.title} maxLength={100} onChange={(e) => setDraft({ ...draft, title: e.target.value })} /></Field>
          <Field label="Description"><Textarea rows={4} value={draft.description} onChange={(e) => setDraft({ ...draft, description: e.target.value })} /></Field>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Tags" hint="comma separated"><Input value={draft.tags} onChange={(e) => setDraft({ ...draft, tags: e.target.value })} /></Field>
            <Field label="Privacy"><Select value={draft.privacy} onChange={(v) => setDraft({ ...draft, privacy: v })}
              options={[{ value: "private", label: "Private" }, { value: "unlisted", label: "Unlisted" }, { value: "public", label: "Public" }]} /></Field>
          </div>
          <p className="text-[12px] text-muted">A separate caption track (SRT) is uploaded with the video.</p>
        </div>
      ) : (
        <div className="space-y-3">
          <Field label="Caption" hint={`${draft.caption.length}/2200`}><Textarea rows={5} maxLength={2200} value={draft.caption} onChange={(e) => setDraft({ ...draft, caption: e.target.value })} /></Field>
          <Field label="Hashtags" hint="space separated"><Input value={draft.hashtags} onChange={(e) => setDraft({ ...draft, hashtags: e.target.value })} /></Field>
          <p className="text-[12px] text-muted">Reels use the burned-in captions; the post caption above is the text description.</p>
        </div>
      )}
      <div className="mt-4 flex flex-wrap items-center gap-2">
        <Button size="sm" variant="secondary" loading={saving} onClick={() => save()} disabled={!can("editor")}>Save</Button>
        {!published && !inInbox && !scheduled && !missed && (
          <>
            <Button size="sm" icon={<Send className="size-3.5" />} onClick={() => openPublish("now")} disabled={!can("editor")}>Publish…</Button>
            <Button size="sm" variant="secondary" icon={<CalendarClock className="size-3.5" />} onClick={() => openPublish("later")} disabled={!can("editor")}>Schedule…</Button>
          </>
        )}
        {!published && !inInbox && !forced && (can("admin") || (can("editor") && forceEnabled)) && (
          <Button size="sm" variant="secondary" icon={<Zap className="size-3.5" />} loading={busy} onClick={forcePublish} disabled={!can("editor")}>Force publish</Button>
        )}
        {published?.url && (
          <a href={published.url} target="_blank" rel="noreferrer" className="flex items-center gap-1 text-[13px] font-medium text-primary hover:underline">
            View on {platformName(pkg.platform)} <ExternalLink className="size-3.5" />
          </a>
        )}
      </div>
      {pkg.publications.map((pub) => (
        <div key={pub.id} className="mt-3 rounded-lg bg-surface-2 px-3 py-2 text-[12px]">
          <div className="flex items-center justify-between">
            <StatusBadge label={pub.status === "held" ? "uploaded, private" : pub.status === "in_inbox" ? "in your TikTok inbox" : pub.status} />
            <span className="text-faint">{pub.published_at ? formatDate(pub.published_at) : pub.scheduled_at ? `goes live ${formatWhen(pub.scheduled_at)}` : ""}</span>
          </div>
          {pub.last_error && <p className="mt-1 text-danger">{pub.last_error}</p>}
          {pub.metrics && (
            <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1">
              {Object.entries(pub.metrics).slice(0, 8).map(([k, v]) => (
                <span key={k}><span className="text-muted">{k.replace("analytics_", "").replace(/_/g, " ")}:</span> {Number(v).toLocaleString()}</span>
              ))}
            </div>
          )}
          {pub.unavailable_metrics && Object.keys(pub.unavailable_metrics).length > 0 && (
            <p className="mt-1 text-faint">Not available from the platform: {Object.keys(pub.unavailable_metrics).slice(0, 5).join(", ")}</p>
          )}
        </div>
      ))}
      <Modal open={confirm} onClose={() => setConfirm(false)} title={`Publish to ${platformName(pkg.platform)}`}
        footer={<><Button variant="ghost" onClick={() => setConfirm(false)}>Cancel</Button>
          <Button loading={busy} disabled={Boolean(choiceProblem(when))} onClick={publish}>{when.mode === "later" ? "Schedule" : "Publish now"}</Button></>}>
        <div className="space-y-4">
          <SchedulePicker value={when} onChange={setWhen} platforms={[pkg.platform]} privacy={draft.privacy} />
          <p className="text-sm text-muted">
            {youtube ? `Visibility: ${draft.privacy}. ` : ""}CLIPFORGE marks it as published only after the platform confirms it.
            Duplicate uploads of the same file are blocked automatically.
          </p>
        </div>
      </Modal>
    </div>
  );
}
