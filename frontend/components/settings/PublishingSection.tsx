"use client";

import { browserZone } from "@/components/schedule";
import { Button, Field, Input, Select, Toggle } from "@/components/ui";
import type { PublishingSettings } from "@/lib/types";
import { Choice, Chips, NumberField, Row, SettingsSection, type SectionProps } from "./shared";

export function PublishingSection({ settings, save, editable }: SectionProps) {
  const p = settings.publishing;
  const set = (patch: Partial<PublishingSettings>) => save("publishing", patch);
  return (
    <SettingsSection id="publishing" title="Publishing" description="When and where finished clips go out.">
      <Row>
        <Choice<PublishingSettings["policy"]> value={p.policy} onChange={(policy) => set({ policy })} disabled={!editable} options={[
          { value: "approval_required", label: "Ask me first", description: "Clips wait for your approval before anything is posted." },
          { value: "auto_publish", label: "Publish automatically", description: "Clips that pass every quality check are posted within your daily limits." },
          { value: "draft_only", label: "Drafts only", description: "Never publish. Download or post the clips yourself." },
        ]} />
      </Row>
      <Row className="space-y-3">
        <Field label="Platforms" group>
          <Chips value={p.platforms} disabled={!editable} onChange={(platforms) => set({ platforms })}
            options={[{ value: "youtube", label: "YouTube Shorts" }, { value: "instagram", label: "Instagram Reels" },
              { value: "tiktok", label: "TikTok" }, { value: "facebook", label: "Facebook Reels" },
              { value: "linkedin", label: "LinkedIn" }, { value: "threads", label: "Threads" }, { value: "bluesky", label: "Bluesky" }]} />
        </Field>
        <p className="text-[12px] text-muted">LinkedIn, Threads and Bluesky: open a finished Short and press “Post it myself” (free). Posting there by itself only works through the paid way below.</p>
        <p className="text-[12px] text-muted">Twitch has no way for apps to upload videos, so it can't be a publishing target — paste Twitch broadcast or clip links as sources instead.</p>
      </Row>
      <Row className="space-y-3">
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Time zone" hint="for “tomorrow at 6pm” and daily limits">
            <Input defaultValue={p.timezone} key={p.timezone} disabled={!editable} placeholder="Europe/London"
              onBlur={(e) => { const v = e.target.value.trim(); if (v && v !== p.timezone) set({ timezone: v }); }} />
            {editable && browserZone() !== p.timezone && (
              <Button size="sm" variant="ghost" className="mt-1.5" onClick={() => set({ timezone: browserZone() })}>
                Use this device's time zone ({browserZone()})
              </Button>
            )}
          </Field>
          <NumberField label="Late posts: still publish up to (minutes)" value={p.late_grace_minutes} min={5} max={10080} disabled={!editable}
            onCommit={(v) => set({ late_grace_minutes: v })} />
        </div>
        <p className="text-[12px] text-muted">
          Public YouTube videos scheduled at least 15 minutes ahead are handed to YouTube's own scheduler and go live even if this computer is off.
          Instagram posts (and unlisted or private YouTube videos) are posted by CLIPFORGE at their time; if CLIPFORGE wasn't running then, a post that
          would be later than the limit above waits for you instead of going out late.
        </p>
      </Row>
      <Row className="space-y-2">
        <Toggle checked={p.force_publish ?? false} disabled={!editable} onChange={(v) => set({ force_publish: v })}
          label="Force publish"
          description="Adds a “Force publish” button for the videos you select (My Videos → a video → tick clips). They go out right away, ahead of everything else, with no schedule and without the daily limits below. If a platform limit is hit (YouTube's daily quota or upload limit, Instagram's 24-hour limit), the video waits for the reset and then goes out by itself." />
        <p className="text-[12px] text-muted">Emergency stop, “Hold publishing” and “Drafts only” still stop forced videos. Uploading many videos a day can get a channel reviewed for spam by the platform.</p>
      </Row>
      <Row>
        <Toggle checked={p.paid_service ?? false} disabled={!editable} onChange={(v) => set({ paid_service: v })} label="Also show the paid way to connect"
          description="You don't need this. It is one sign-in at a company called Zernio: two accounts are free there, each further one costs $6 a month. Accounts that are connected keep working either way." />
      </Row>
      <Row className="grid gap-4 sm:grid-cols-2">
        <Toggle checked={p.best_times} disabled={!editable} onChange={(v) => set({ best_times: v })} label="Post at the best hours"
          description="For Full automation and “post at the best time”: the hours studies found best for each platform and weekday, until your own Shorts show better ones. Off: 12:00, 18:00 and 21:00." />
        <NumberField label="YouTube uploads per day" value={p.max_per_day_youtube} min={0} max={50} disabled={!editable} onCommit={(v) => set({ max_per_day_youtube: v })} />
        <NumberField label="Instagram posts per day" value={p.max_per_day_instagram} min={0} max={25} disabled={!editable} onCommit={(v) => set({ max_per_day_instagram: v })} />
        <NumberField label="TikTok posts per day" value={p.max_per_day_tiktok ?? 3} min={0} max={15} disabled={!editable} onCommit={(v) => set({ max_per_day_tiktok: v })} />
        <NumberField label="Facebook Reels per day" value={p.max_per_day_facebook ?? 3} min={0} max={25} disabled={!editable} onCommit={(v) => set({ max_per_day_facebook: v })} />
        <NumberField label="LinkedIn posts per day" value={p.max_per_day_linkedin ?? 2} min={0} max={25} disabled={!editable} onCommit={(v) => set({ max_per_day_linkedin: v })} />
        <NumberField label="Threads posts per day" value={p.max_per_day_threads ?? 3} min={0} max={50} disabled={!editable} onCommit={(v) => set({ max_per_day_threads: v })} />
        <NumberField label="Bluesky posts per day" value={p.max_per_day_bluesky ?? 3} min={0} max={50} disabled={!editable} onCommit={(v) => set({ max_per_day_bluesky: v })} />
        <NumberField label="YouTube uploads Google allows per day" value={p.youtube_daily_uploads ?? 100} min={1} max={100000} disabled={!editable}
          onCommit={(v) => set({ youtube_daily_uploads: v })} />
        <NumberField label="YouTube API quota per day (units)" value={p.youtube_daily_quota ?? 10000} min={1000} max={10000000} disabled={!editable}
          onCommit={(v) => set({ youtube_daily_quota: v })} />
      </Row>
      <Row className="space-y-4">
        <Field label="TikTok" group className="space-y-4">
          <Choice<PublishingSettings["tiktok_mode"]> value={p.tiktok_mode ?? "draft"} onChange={(tiktok_mode) => set({ tiktok_mode })} disabled={!editable} options={[
            { value: "draft", label: "Send to my TikTok inbox", description: "The video arrives in your TikTok app as a draft; you add a sound or edit and tap Post. Works with every TikTok app." },
            { value: "direct", label: "Post directly", description: "Posted with the privacy below. TikTok only allows public posts from apps that passed its review; until then posts are private (only you)." },
          ]} />
          {(p.tiktok_mode ?? "draft") === "direct" && (
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Who can watch">
                <Select value={p.tiktok_privacy ?? "SELF_ONLY"} onChange={(v) => set({ tiktok_privacy: v as PublishingSettings["tiktok_privacy"] })} options={[
                  { value: "SELF_ONLY", label: "Only me" }, { value: "MUTUAL_FOLLOW_FRIENDS", label: "Friends" },
                  { value: "FOLLOWER_OF_CREATOR", label: "Followers" }, { value: "PUBLIC_TO_EVERYONE", label: "Everyone" }]} />
              </Field>
              <div className="space-y-2">
                <Toggle checked={p.tiktok_allow_comments ?? true} disabled={!editable} onChange={(v) => set({ tiktok_allow_comments: v })} label="Allow comments" />
                <Toggle checked={p.tiktok_allow_duet ?? true} disabled={!editable} onChange={(v) => set({ tiktok_allow_duet: v })} label="Allow Duet" />
                <Toggle checked={p.tiktok_allow_stitch ?? true} disabled={!editable} onChange={(v) => set({ tiktok_allow_stitch: v })} label="Allow Stitch" />
              </div>
            </div>
          )}
        </Field>
      </Row>
      <Row className="space-y-4">
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="YouTube visibility">
            <Select value={p.default_privacy} onChange={(v) => set({ default_privacy: v as PublishingSettings["default_privacy"] })}
              options={[{ value: "private", label: "Private" }, { value: "unlisted", label: "Unlisted" }, { value: "public", label: "Public" }]} />
          </Field>
          <Field label="Add to YouTube playlist (ID)" hint="optional">
            <Input defaultValue={p.youtube_playlist_id ?? ""} disabled={!editable} placeholder="PL…"
              onBlur={(e) => { const v = e.target.value.trim() || null; if (v !== p.youtube_playlist_id) set({ youtube_playlist_id: v }); }} />
          </Field>
        </div>
        <Toggle checked={p.upload_youtube_captions} disabled={!editable} onChange={(v) => set({ upload_youtube_captions: v })}
          label="Upload a caption track to YouTube" description="Adds the SRT file as closed captions alongside the burned-in captions." />
        <Toggle checked={p.instagram_share_to_feed} disabled={!editable} onChange={(v) => set({ instagram_share_to_feed: v })}
          label="Also show Reels in the Instagram feed" />
        <Toggle checked={p.made_for_kids} disabled={!editable} onChange={(v) => set({ made_for_kids: v })}
          label="Content is made for kids" description="Required by YouTube for children's content. Comments and some features are limited." />
      </Row>
    </SettingsSection>
  );
}
