"use client";

import { Check, ExternalLink, EyeOff, HeartPulse, RefreshCw, Scissors, Send, Trash2, Upload } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { useToast } from "@/components/toast";
import { Button, Card, ErrorState, Field, Input, Modal, ProgressBar, SectionHeader, Select, Skeleton, Spinner, Toggle } from "@/components/ui";
import { api, uploadMedia } from "@/lib/api";
import { useResource } from "@/lib/hooks";
import { CutEditor } from "./CutEditor";
import { RetentionChart } from "./RetentionChart";
import { clock, percent, whole, type FullCheckup, type Side } from "./types";

const day = (iso: string) => new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });

/** One Short: where people left, why, the new version, and old against new. */
export function Report({ id, editable, onChanged, onGone }: { id: string; editable: boolean; onChanged: () => void; onGone: () => void }) {
  const toast = useToast();
  const [busy, setBusy] = useState<string | null>(null);
  const [asking, setAsking] = useState<"post" | "hide" | null>(null);
  const [fast, setFast] = useState(true);
  const { data, error, reload } = useResource<FullCheckup>(`/doctor/${id}`, { poll: fast ? 2500 : 30000 });
  const [order, setOrder] = useState<number[] | null>(null);
  const [captions, setCaptions] = useState(false);
  const [title, setTitle] = useState("");
  const [seenBy, setSeenBy] = useState("private");
  const [seconds, setSeconds] = useState("");
  const [progress, setProgress] = useState<number | null>(null);
  const video = useRef<HTMLVideoElement>(null), file = useRef<HTMLInputElement>(null), studio = useRef<HTMLInputElement>(null);

  useEffect(() => setFast(!data || data.state === "reading" || data.new?.state === "making" || data.new?.state === "posting"), [data]);
  useEffect(() => { setOrder(data?.cure?.order ?? null); }, [data?.cure?.order?.join()]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (data?.new?.title) setTitle(data.new.title); }, [data?.new?.title]);
  useEffect(() => { if (data?.new?.captions) setCaptions(true); }, [data?.new?.captions]);
  useEffect(() => { if (data?.new?.privacy) setSeenBy(data.new.privacy); }, [data?.new?.privacy]);

  if (error && !data) return <ErrorState title="Couldn't load this Short" message={error} onRetry={reload} />;
  if (!data) return <Skeleton className="h-96" />;
  const { numbers, leaks, new: made, result } = data;

  async function call(what: string, path: string, body?: unknown, form?: FormData) {
    setBusy(what);
    try {
      await api(path, form ? { form } : { body: body ?? {} });
      reload();
      onChanged();
      return true;
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "That didn't work.");
      return false;
    } finally {
      setBusy(null);
    }
  }
  const readSeconds = () => seconds.split(/[\s,;]+/).filter(Boolean).map((s) => (s.includes(":") ? s.split(":").reduce((a, b) => a * 60 + Number(b), 0) : Number(s))).filter((n) => Number.isFinite(n));

  async function addFile(chosen?: File | null) {
    if (!chosen) return;
    setProgress(0);
    try {
      const sent = await uploadMedia(chosen, setProgress);
      await call("read", `/doctor/${id}/read`, { asset_id: sent.asset_id });
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Upload failed");
    } finally {
      setProgress(null);
    }
  }
  function addStudio(chosen?: File | null) {
    if (!chosen) return;
    const form = new FormData();
    form.append("file", chosen);
    void call("studio", `/doctor/${id}/graph`, undefined, form);
  }
  async function post() {
    if (!made?.package_id) return;
    setAsking(null);
    setBusy("post");
    try {
      const changed = { ...(title.trim() && title !== made.title && { title: title.trim() }), ...(seenBy !== made.privacy && { privacy: seenBy }) };
      if (Object.keys(changed).length) await api(`/packages/${made.package_id}`, { method: "PATCH", body: changed });
      await api(`/packages/${made.package_id}/publish`, { body: {} });
      toast("success", "The new version is on its way to YouTube.");
      reload();
      onChanged();
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Posting didn't work.");
    } finally {
      setBusy(null);
    }
  }
  const seek = (s: number) => { if (video.current) { video.current.currentTime = s; void video.current.play().catch(() => undefined); } };
  const read = data.state === "read" && data.lines.length > 0;
  const settled = made?.state === "posted" || made?.state === "posting";

  return (
    <div className="space-y-6">
      <Card className="p-5">
        <div className="flex items-start gap-3">
          <div className="min-w-0 flex-1">
            <h2 className="text-lg font-semibold tracking-tight" dir="auto">{data.title || "Your Short"}</h2>
            <p className="mt-0.5 text-[13px] text-muted">
              {data.posted_at && <>Posted {day(data.posted_at)} · </>}{data.duration_s > 0 && <>{Math.round(data.duration_s)} s · </>}{data.made_here ? "made in CLIPFORGE" : "made elsewhere"}
              {data.url && <> · <a href={data.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 font-medium text-primary hover:underline">Open on YouTube<ExternalLink className="size-3" /></a></>}
            </p>
          </div>
          {editable && <Button size="sm" variant="ghost" icon={<Trash2 className="size-3.5" />} loading={busy === "dismiss"} onClick={async () => { if (await call("dismiss", `/doctor/${id}/dismiss`)) onGone(); }}>Take off the list</Button>}
        </div>
        <dl className="mt-4 flex flex-wrap gap-x-8 gap-y-3">
          {numbers.views !== undefined && <Figure label="Views" value={whole(numbers.views)} hint={numbers.usual_views ? `your Shorts usually get ${whole(numbers.usual_views)}` : undefined} />}
          {data.still_at_3s !== null && data.still_at_3s !== undefined && <Figure label="Still there after 3 seconds" value={percent(data.still_at_3s)} />}
          {data.still_at_end !== null && data.still_at_end !== undefined && <Figure label="Watched to the end" value={percent(data.still_at_end)} />}
        </dl>
      </Card>

      <Card className="p-5">
        <SectionHeader title="Where people left" description={data.has_graph ? undefined
          : numbers.graph_problem === "none" ? "YouTube has no graph for this Short yet. It makes one only when enough people have watched."
          : "Without YouTube's graph I can't see the second people left. You can give it to me below."} />
        {data.has_graph && <RetentionChart graph={data.graph} leaks={leaks} duration={data.duration_s} onSeek={data.old_video_url ? seek : undefined} />}
        {read && data.verdict === "keep" && (
          <p className="mt-3 rounded-xl bg-success-soft px-4 py-3 text-[14px]">People who started watching mostly stayed. So the cut is not the problem: a new title, another time or another topic will help more than a new version.</p>
        )}
        {read && leaks.length > 0 && (
          <ul className="mt-4 space-y-2">
            {data.basis === "words" && <li className="text-[13px] text-muted">Nobody measured this one, so this is only from the words. It is a guess, not a reading.</li>}
            {leaks.map((k) => (
              <li key={`${k.start}-${k.why}`} className="flex gap-3 rounded-xl border border-border px-4 py-3">
                <button type="button" onClick={() => seek(Math.max(0, k.start - 0.5))} className="h-fit shrink-0 rounded-lg bg-danger-soft px-2 py-1 text-[13px] font-semibold tabular-nums text-danger" title="Play from here">{clock(k.at)}</button>
                <div className="min-w-0">
                  <p className="text-[14px]">{k.lost > 0 && <strong className="font-semibold">{percent(k.lost)} left here. </strong>}{k.en}</p>
                  {k.quote && <p className="mt-0.5 text-[13px] text-muted" dir="auto">“{k.quote}”</p>}
                </div>
              </li>
            ))}
          </ul>
        )}
        {read && (data.verdict === "same" || data.verdict === "none") && (
          <p className="mt-3 rounded-xl bg-surface-2 px-4 py-3 text-[14px]">I have no better cut for this one: the words are fine as they are. The first picture, the title or the topic will help more. You can still try your own cut below.</p>
        )}
        {data.state === "reading" && <p className="mt-4 flex items-center gap-2 text-[14px] text-muted"><Spinner />I'm listening to it now. {data.working && data.working !== "Completed" ? `${data.working}…` : ""}</p>}
        {data.state === "failed" && <div className="mt-4 rounded-xl bg-warning-soft px-4 py-3 text-[14px]">{data.error}</div>}
        {editable && (data.state === "found" || data.state === "failed") && (
          <div className="mt-4 flex flex-wrap gap-2">
            <Button icon={<HeartPulse className="size-4" />} loading={busy === "read"} onClick={() => call("read", `/doctor/${id}/read`)}>{data.state === "failed" ? "Try again" : "Find out why"}</Button>
            <Button variant="secondary" icon={<Upload className="size-4" />} onClick={() => file.current?.click()} disabled={progress !== null}>Add the video file</Button>
          </div>
        )}
        {progress !== null && <div className="mt-3"><ProgressBar value={progress} /></div>}
        <input ref={file} type="file" hidden accept="video/*,.mp4,.mov,.mkv,.webm" onChange={(e) => { void addFile(e.target.files?.[0]); e.target.value = ""; }} />
        <input ref={studio} type="file" hidden accept=".csv,text/csv" onChange={(e) => { addStudio(e.target.files?.[0]); e.target.value = ""; }} />
        {editable && !data.has_graph && !settled && (
          <div className="mt-5 border-t border-border pt-4">
            <p className="text-[13px] text-muted">In YouTube Studio, open this Short → Analytics → the retention graph. Type the seconds where the line falls, or add the exported file.</p>
            <div className="mt-3 flex flex-wrap items-end gap-2">
              <Field label="Seconds" className="w-48"><Input value={seconds} placeholder={data.seconds.length ? data.seconds.join(", ") : "3, 0:11"} onChange={(e) => setSeconds(e.target.value)} /></Field>
              <Button variant="secondary" disabled={!readSeconds().length} loading={busy === "seconds"} onClick={() => call("seconds", `/doctor/${id}/read`, { seconds: readSeconds().slice(0, 3) })}>Use these</Button>
              <Button variant="ghost" loading={busy === "studio"} onClick={() => studio.current?.click()}>Add the exported file</Button>
            </div>
          </div>
        )}
      </Card>

      {read && order && (
        <Card className="p-5">
          <SectionHeader title={data.verdict === "cut" ? "A better cut" : "Your cut"} description={settled ? undefined : "This is the new version, line by line. Change what you like. Your old Short stays as it is."} />
          <CutEditor checkup={data} order={order} onChange={setOrder} disabled={!editable || settled} />
          {editable && !settled && (
            <div className="mt-4 flex flex-wrap items-center gap-4 border-t border-border pt-4">
              <Button icon={<Scissors className="size-4" />} loading={busy === "make"} disabled={made?.state === "making"}
                onClick={() => call("make", `/doctor/${id}/make`, { order, ...(data.made_here ? {} : { captions }) })}>{made ? "Make it again" : "Make the new version"}</Button>
              {!data.made_here && <div className="min-w-64"><Toggle checked={captions} onChange={setCaptions} label="Add captions" description="Leave this off when the Short already has some." /></div>}
            </div>
          )}
        </Card>
      )}

      {(made || (read && data.old_video_url)) && (
        <Card className="p-5">
          <SectionHeader title="Old and new" />
          <div className="grid gap-5 sm:grid-cols-2">
            <figure>
              <figcaption className="mb-2 text-[13px] font-medium text-muted">As you posted it</figcaption>
              {data.old_video_url ? <video ref={video} src={`${data.old_video_url}#t=0.1`} controls preload="metadata" className="mx-auto aspect-[9/16] max-h-[480px] w-full rounded-2xl bg-black object-contain" />
                : <p className="text-[13px] text-muted">{data.url ? "Watch it on YouTube." : "Not stored here."}</p>}
            </figure>
            <figure>
              <figcaption className="mb-2 text-[13px] font-medium text-muted">New version</figcaption>
              {!made && <div className="flex aspect-[9/16] max-h-[480px] w-full items-center justify-center rounded-2xl border border-dashed border-border px-6 text-center text-[13px] text-muted">It appears here once you make it.</div>}
              {made?.state === "making" && <div className="flex aspect-[9/16] max-h-[480px] w-full flex-col items-center justify-center gap-3 rounded-2xl border border-border px-8 text-[13px] text-muted"><Spinner />Making it<ProgressBar value={made.progress ?? 0} /></div>}
              {made?.video_url && <video key={made.video_url} src={`${made.video_url}#t=0.1`} controls preload="metadata" className="mx-auto aspect-[9/16] max-h-[480px] w-full rounded-2xl bg-black object-contain" />}
              {made?.problem && <p className="mt-2 rounded-xl bg-warning-soft px-3 py-2 text-[13px]">{made.problem}</p>}
            </figure>
          </div>
          {made && made.state !== "making" && made.package_id && (
            <div className="mt-5 border-t border-border pt-4">
              {made.state === "ready" && editable && (
                <div className="flex flex-wrap items-end gap-3">
                  <Field label="Title" className="min-w-64 flex-1"><Input maxLength={100} value={title} onChange={(e) => setTitle(e.target.value)} dir="auto" /></Field>
                  <Button icon={<Send className="size-4" />} loading={busy === "post"} onClick={() => setAsking("post")}>Post it</Button>
                  <Link href={`/videos/${made.project_id}`} className="pb-2 text-[13px] font-medium text-primary hover:underline">Edit more, or plan a time</Link>
                </div>
              )}
              {made.state === "posting" && <p className="flex items-center gap-2 text-[14px] text-muted"><Spinner />It is being posted.</p>}
              {made.state === "posted" && (
                <p className="flex flex-wrap items-center gap-2 text-[14px]"><Check className="size-4 text-success" />Posted{made.posted_at ? ` on ${day(made.posted_at)}` : ""}.
                  {made.posted_url && <a href={made.posted_url} target="_blank" rel="noreferrer" className="font-medium text-primary hover:underline">Open the new one</a>}</p>
              )}
            </div>
          )}
        </Card>
      )}

      {made?.state === "posted" && (
        <Card className="p-5">
          <SectionHeader title="Did it help?" action={editable ? <Button size="sm" variant="secondary" icon={<RefreshCw className="size-3.5" />} loading={busy === "compare"} onClick={() => call("compare", `/doctor/${id}/compare`)}>Look now</Button> : undefined} />
          {made.privacy && made.privacy !== "public" && result?.state !== "done" && <p className="mb-2 text-[14px] text-warning">You posted it as {made.privacy}. Make it public in YouTube Studio, or nobody will find it.</p>}
          {!result && <p className="text-[14px] text-muted">I compare both over the same number of first days. YouTube needs about five days for that.</p>}
          {result?.state === "early" && <p className="text-[14px] text-muted">Too early to say. YouTube counts slowly; there are enough numbers from {day(result.ready_on!)}.</p>}
          {result?.state === "no_numbers" && <p className="text-[14px] text-muted">{result.problem ?? "I can only compare when your YouTube channel is connected and the new Short has its link."}</p>}
          {result?.state === "done" && result.old && result.new && (
            <>
              <p className="mb-4 text-[15px]">
                {result.better ? <>The new version did better: <strong>{whole(result.new.views)}</strong> views in its first {result.days} days, against <strong>{whole(result.old.views)}</strong> for the old one{result.times ? ` (${result.times} times as many)` : ""}.</>
                  : <>The new version did not do better: <strong>{whole(result.new.views)}</strong> views in its first {result.days} days, against <strong>{whole(result.old.views)}</strong> for the old one.</>}
              </p>
              <Compare old={result.old} fresh={result.new} />
              <p className="mt-3 text-[12px] text-faint">One Short is not proof: the day, the hour and luck count too.</p>
            </>
          )}
          {editable && data.url && !numbers.hidden_at && result?.better && <Button className="mt-4" size="sm" variant="ghost" icon={<EyeOff className="size-3.5" />} loading={busy === "hide"} onClick={() => setAsking("hide")}>Hide the old one on YouTube</Button>}
          {numbers.hidden_at && <p className="mt-4 text-[13px] text-muted">The old one is private on YouTube.</p>}
        </Card>
      )}

      <Modal open={asking === "post"} onClose={() => setAsking(null)} title="Post the new version?"
        footer={<><Button variant="ghost" onClick={() => setAsking(null)}>Not yet</Button><Button icon={<Send className="size-4" />} onClick={post}>Yes, post it</Button></>}>
        <p className="text-[14px]">“{title}” goes to your YouTube channel. Your old Short stays where it is.</p>
        <Field label="Who can see it" className="mt-4"><Select value={seenBy} onChange={setSeenBy}
          options={[{ value: "public", label: "Everybody" }, { value: "unlisted", label: "Only people with the link" }, { value: "private", label: "Only you" }]} /></Field>
        {seenBy !== "public" && <p className="mt-2 text-[13px] text-muted">It gets no viewers this way, so there will be nothing to compare until you make it public.</p>}
      </Modal>
      <Modal open={asking === "hide"} onClose={() => setAsking(null)} title="Hide the old Short?"
        footer={<><Button variant="ghost" onClick={() => setAsking(null)}>Keep it</Button><Button variant="danger" onClick={() => { setAsking(null); void call("hide", `/doctor/${id}/hide-old`); }}>Yes, make it private</Button></>}>
        <p className="text-[14px]">It becomes private on YouTube: nobody but you can see it. It isn't deleted, and you can make it public again in YouTube Studio.</p>
      </Modal>
    </div>
  );
}

function Figure({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div>
      <dt className="text-[12px] text-muted">{label}</dt>
      <dd className="text-xl font-semibold tabular-nums tracking-tight">{value}</dd>
      {hint && <dd className="text-[12px] text-faint">{hint}</dd>}
    </div>
  );
}

function Compare({ old, fresh }: { old: Side; fresh: Side }) {
  const most = Math.max(old.views, fresh.views, 1);
  return (
    <dl className="space-y-2.5">
      {([["Old", old, "bg-faint/60"], ["New", fresh, "bg-primary"]] as const).map(([name, side, tone]) => (
        <div key={name} className="grid grid-cols-[2.5rem_1fr_auto] items-center gap-3 text-[13px]" title={side.days.map((v, i) => `Day ${i + 1}: ${whole(v)}`).join("\n")}>
          <dt className="font-medium">{name}</dt>
          <dd className="h-3 overflow-hidden rounded-r bg-transparent"><span className={`block h-full rounded-r ${tone}`} style={{ width: `${Math.max(1, (side.views / most) * 100)}%` }} /></dd>
          <dd className="tabular-nums">{whole(side.views)} views{side.average_share !== null ? <span className="text-muted">, {Math.round(side.average_share)}% watched on average</span> : ""}</dd>
        </div>
      ))}
    </dl>
  );
}
