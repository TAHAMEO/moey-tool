"use client";

import clsx from "clsx";
import { ThumbsDown, ThumbsUp } from "lucide-react";
import { useState } from "react";
import { useToast } from "@/components/toast";
import { api } from "@/lib/api";
import type { Clip } from "@/lib/types";

/** Reasons that go with a rating (the server's learning.taste.REASONS; it checks them too). */
const REASONS: { key: string; label: string; rating: 1 | -1 }[] = [
  { key: "great_hook", label: "Great start", rating: 1 },
  { key: "useful", label: "Useful", rating: 1 },
  { key: "funny", label: "Funny or emotional", rating: 1 },
  { key: "weak_start", label: "Weak start", rating: -1 },
  { key: "cut_off", label: "Cut off / no ending", rating: -1 },
  { key: "boring", label: "Boring", rating: -1 },
  { key: "too_long", label: "Too long", rating: -1 },
  { key: "too_short", label: "Too short", rating: -1 },
  { key: "not_my_topic", label: "Not my topic", rating: -1 },
  { key: "bad_picture", label: "Bad picture or framing", rating: -1 },
];

/** 👍 / 👎 on a clip, and optionally why: CLIPFORGE picks new clips with what you like. */
export function RateClip({ clip }: { clip: Clip }) {
  const toast = useToast();
  const [rating, setRating] = useState<number | null>(clip.rating ?? null);
  const [reason, setReason] = useState<string | null>(clip.rating_reason ?? null);
  const [busy, setBusy] = useState(false);

  async function save(next: number, nextReason: string | null) {
    const before = { rating, reason };
    setRating(next || null);
    setReason(next ? nextReason : null);
    setBusy(true);
    try {
      const res = await api<{ taste: { notes: string[]; needs: string | null } }>(`/clips/${clip.id}/rating`,
        { method: "PUT", body: { rating: next, reason: next ? nextReason : null } });
      if (next && !before.rating) {
        toast("success", res.taste.needs ?? "Thanks! New clips are picked with what you like.");
      }
    } catch (err) {
      setRating(before.rating);
      setReason(before.reason);
      toast("error", err instanceof Error ? err.message : "Could not save your rating");
    } finally {
      setBusy(false);
    }
  }

  const choice = (value: 1 | -1) => () => void save(rating === value ? 0 : value, null);
  const options = REASONS.filter((r) => r.rating === rating);

  return (
    <div className="mt-4 rounded-xl border border-border bg-surface-2/50 p-3">
      <div className="flex flex-wrap items-center gap-2">
        <p className="mr-auto text-[13px] font-medium">Do you like this clip?</p>
        <button type="button" onClick={choice(1)} disabled={busy} aria-pressed={rating === 1}
          className={clsx("inline-flex h-8 items-center gap-1.5 rounded-lg border px-3 text-[13px] font-medium transition-colors disabled:opacity-60",
            rating === 1 ? "border-transparent bg-success-soft text-success" : "border-border bg-surface hover:border-success/50")}>
          <ThumbsUp className="size-3.5" /> Like
        </button>
        <button type="button" onClick={choice(-1)} disabled={busy} aria-pressed={rating === -1}
          className={clsx("inline-flex h-8 items-center gap-1.5 rounded-lg border px-3 text-[13px] font-medium transition-colors disabled:opacity-60",
            rating === -1 ? "border-transparent bg-danger-soft text-danger" : "border-border bg-surface hover:border-danger/50")}>
          <ThumbsDown className="size-3.5" /> Not for me
        </button>
      </div>
      {options.length > 0 && (
        <div className="mt-2.5">
          <p className="text-[12px] text-muted">Why? (optional — it helps CLIPFORGE learn faster)</p>
          <div className="mt-1.5 flex flex-wrap gap-1.5">
            {options.map((r) => (
              <button key={r.key} type="button" disabled={busy} aria-pressed={reason === r.key}
                onClick={() => void save(rating ?? 0, reason === r.key ? null : r.key)}
                className={clsx("rounded-full border px-2.5 py-1 text-[12px] transition-colors disabled:opacity-60",
                  reason === r.key ? "border-transparent bg-primary-soft font-medium text-primary" : "border-border bg-surface text-muted hover:text-text")}>
                {r.label}
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
