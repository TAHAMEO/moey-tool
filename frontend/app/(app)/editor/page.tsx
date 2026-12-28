"use client";

import clsx from "clsx";
import { BookmarkCheck, BookmarkPlus, Copy, Film, Image as ImageIcon, Layers, PenTool, Sparkles, Trash2, Upload } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";
import { Thumb } from "@/components/editor/fields";
import { type Design, asset as fileUrl } from "@/components/editor/model";
import { Gallery, MakeAgain, MakePicture, MakeReady, type Mine, type Ready } from "@/components/editor/Ready";
import { RAW } from "@/components/editor/Library";
import { useOptions } from "@/components/editor/state";
import { useToast } from "@/components/toast";
import { Button, Card, EmptyState, ErrorState, Modal, PageHeader, ProgressBar, Skeleton } from "@/components/ui";
import { useHandEdit } from "@/components/videos/ThumbnailPanel";
import { api, timeAgo, uploadInPieces, uploadMedia } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useResource } from "@/lib/hooks";

type Row = { id: string; kind: "video" | "picture"; title: string; cover: string | null; width: number; height: number; preview_url: string | null; updated_at: string | null; duration: number; template: boolean; poster?: { asset: string; type: string; t: number } | null };
const SHAPES = [{ label: "Upright 9:16", w: 1080, h: 1920 }, { label: "Wide 16:9", w: 1920, h: 1080 }, { label: "Square 1:1", w: 1080, h: 1080 }, { label: "Post 4:5", w: 1080, h: 1350 }];

/** 0.10.0: edit videos and pictures by hand. */
export default function EditorHome() {
  const toast = useToast();
  const { can } = useAuth();
  const editable = can("editor");
  const { data, error, reload } = useResource<{ projects: Row[] }>("/editor/projects");
  const options = useOptions();
  const hand = useHandEdit();
  const [kind, setKind] = useState<"" | "video" | "picture">("");
  const [progress, setProgress] = useState<number | null>(null);
  const [gone, setGone] = useState<Row | null>(null);
  const [ready, setReady] = useState<Ready | null>(null);
  const [drawn, setDrawn] = useState<Design | null>(null);
  const [again, setAgain] = useState<Mine | null>(null);
  const [changed, setChanged] = useState(0);
  const file = useRef<HTMLInputElement>(null);
  const psd = useRef<HTMLInputElement>(null);
  const router = useRouter();

  async function take(f?: File | null) {
    if (!f) return;
    setProgress(0);
    try {
      if (/\.ps[db]$/i.test(f.name)) {  // Photoshop: its layers become the layers of a picture
        const upload_id = await uploadInPieces(f, "photoshop", setProgress);  // these files are large
        const p = await api<{ id: string }>("/editor/photoshop/from-upload", { body: { upload_id } });
        router.push(`/editor/${p.id}`);
        return;
      }
      const sent = await uploadMedia(f, setProgress);
      await hand.open({ kind: /^image\//.test(f.type) || RAW.split(",").includes(f.name.slice(f.name.lastIndexOf(".")).toLowerCase()) || /\.(png|jpe?g|webp)$/i.test(f.name) ? "picture" : "video", asset: sent.asset_id, title: f.name.replace(/\.[^.]+$/, "").slice(0, 200) });
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Upload failed");
    } finally {
      setProgress(null);
    }
  }
  async function act(path: string, method: "POST" | "DELETE", said = "") {
    try {
      await api(path, { method });
      reload();
      if (said) { toast("success", said); setChanged((n) => n + 1); }
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "That didn't work.");
    }
  }

  const rows = (data?.projects ?? []).filter((p) => !kind || p.kind === kind);
  return (
    <div className="mx-auto max-w-6xl px-4 py-8 sm:px-6">
      <PageHeader title="Editor" description="Take a template and put your photos in, or start with an empty page. Everything is saved by itself, with earlier versions to go back to." />
      {editable && (
        <section className="mb-8" aria-label="Templates">
          <h2 className="mb-1 text-[17px] font-semibold">What do you want to make?</h2>
          <p className="mb-3 text-[13px] text-muted">Choose one, put in your files, write your words. A video is cut on the beat by itself, and you can change everything in it afterwards.</p>
          <Gallery onPick={setReady} onMine={setAgain} changed={changed} designs={options?.designs} onDesign={setDrawn} />
        </section>
      )}
      {editable && <h2 className="mb-3 text-[17px] font-semibold">Or start by yourself</h2>}
      {editable && (
        <div className="mb-8 grid grid-cols-[minmax(0,1fr)] gap-4 md:grid-cols-2" onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); void take(e.dataTransfer.files?.[0]); }}>
          {([["video", "New video", Film], ["picture", "New picture or thumbnail", ImageIcon]] as const).map(([k, label, Icon]) => (
            <Card key={k} className="p-5">
              <h2 className="mb-3 flex items-center gap-2 text-[15px] font-semibold"><Icon className="size-4 text-primary" />{label}</h2>
              <div className="flex flex-wrap gap-2">
                {SHAPES.map((s) => (
                  <button key={s.label} type="button" disabled={hand.busy} onClick={() => void hand.open({ kind: k, w: s.w, h: s.h, title: "" })}
                    className="flex h-24 w-[calc(50%-4px)] flex-col items-center sm:w-24 justify-end gap-2 rounded-xl border border-border pb-2 text-[11px] text-muted transition-colors hover:border-primary hover:text-text disabled:opacity-50">
                    <span className="rounded-[3px] border-2 border-current" style={{ width: (s.w / Math.max(s.w, s.h)) * 44, height: (s.h / Math.max(s.w, s.h)) * 44 }} />{s.label}
                  </button>
                ))}
              </div>
            </Card>
          ))}
          <div className="md:col-span-2">
            <input ref={file} type="file" hidden accept={`video/*,image/*,audio/*,.mkv,.psd,.psb,${RAW}`} onChange={(e) => { void take(e.target.files?.[0]); e.target.value = ""; }} />
            <input ref={psd} type="file" hidden accept=".psd,.psb" onChange={(e) => { void take(e.target.files?.[0]); e.target.value = ""; }} />
            <div className="grid gap-3 sm:grid-cols-3">
              {([["Open a video or picture", "From this computer", Upload, () => file.current?.click()], ["Make a video out of my files", "Choose files and music, the rest goes by itself", Sparkles, () => void hand.open({ kind: "video", w: 1080, h: 1920, title: "" }, "?do=montage")], ["Open a Photoshop file", "PSD, with its layers", Layers, () => psd.current?.click()]] as const).map(([label, about, Icon, go]) => (
                <button key={label} type="button" disabled={progress !== null || hand.busy} onClick={go} className="flex items-center gap-3 rounded-xl border-2 border-dashed border-border px-4 py-4 text-left transition-colors hover:border-primary/50 hover:bg-surface-2 disabled:opacity-50">
                  <Icon className="size-5 shrink-0 text-primary" /><span><span className="block text-[14px] font-medium">{label}</span><span className="block text-[12px] text-muted">{about}</span></span>
                </button>
              ))}
            </div>
            {progress !== null && <div className="mt-2"><ProgressBar value={progress} /></div>}
          </div>
        </div>
      )}
      <div className="mb-3 flex items-center gap-2">
        <h2 className="mr-auto text-[15px] font-semibold">Your projects</h2>
        {([["", "All"], ["video", "Videos"], ["picture", "Pictures"]] as const).map(([k, l]) => <button key={k} type="button" aria-pressed={kind === k} onClick={() => setKind(k)} className={clsx("rounded-full border px-3 py-1 text-[12px] font-medium", kind === k ? "border-primary/50 bg-primary-soft text-primary" : "border-border text-muted hover:text-text")}>{l}</button>)}
      </div>
      {error && !data && <ErrorState title="Couldn't load your projects" message={error} onRetry={reload} />}
      {!data && !error && <Skeleton className="h-48" />}
      {data && !rows.length && <EmptyState icon={<PenTool className="size-5" />} title="Nothing here yet" description="Start one above, or click “Edit by hand” on a clip in My Videos." />}
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-5">
        {rows.map((p) => (
          <div key={p.id} className="group overflow-hidden rounded-2xl border border-border bg-surface">
            <Link href={`/editor/${p.id}`} className="block">
              <span className="flex aspect-square items-center justify-center bg-black/90">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                {p.preview_url ? <img alt="" src={p.preview_url} className="size-full object-contain" />
                  : p.poster ? <Thumb className="size-full" src={p.poster.type === "image" ? fileUrl(p.poster.asset, "play") : `${fileUrl(p.poster.asset, "strip")}?start=${p.poster.t}&end=${p.poster.t + 0.5}&count=1`} />
                  : p.kind === "video" ? <Film className="size-6 text-white/40" /> : <ImageIcon className="size-6 text-white/40" />}
              </span>
              <span className="block truncate px-3 pt-2 text-[13px] font-medium">{p.title}</span>
            </Link>
            <div className="flex items-center gap-1 px-3 pb-2 text-[11px] text-faint">
              <span className="flex-1 truncate">{p.cover ? "Thumbnail" : p.kind === "video" ? `${Math.round(p.duration)} s` : `${p.width} × ${p.height}`}{p.updated_at && ` · ${timeAgo(p.updated_at)}`}</span>
              {editable && <><button type="button" aria-label={p.template ? `${p.title} is no longer a template` : `Make ${p.title} a template`} title={p.template ? "Not a template any more" : "Make it a template: use it again with other files and words"} onClick={() => void act(`/editor/projects/${p.id}/template?on=${!p.template}`, "POST", p.template ? "It is not a template any more. The project stays." : "It is under “My templates” now.")} className={clsx("rounded p-1 hover:text-text", p.template ? "text-primary" : "text-muted")}>{p.template ? <BookmarkCheck className="size-3.5" /> : <BookmarkPlus className="size-3.5" />}</button>
                <button type="button" aria-label={`Copy ${p.title}`} onClick={() => void act(`/editor/projects/${p.id}/copy`, "POST")} className="rounded p-1 text-muted hover:text-text"><Copy className="size-3.5" /></button>
                <button type="button" aria-label={`Delete ${p.title}`} onClick={() => setGone(p)} className="rounded p-1 text-muted hover:text-danger"><Trash2 className="size-3.5" /></button></>}
            </div>
          </div>
        ))}
      </div>
      {ready && options && <MakeReady ready={ready} options={options} onClose={() => setReady(null)} onMade={(m) => void hand.open({ kind: "video", title: m.title, doc: m.doc })} />}
      {drawn && <MakePicture design={drawn} onClose={() => setDrawn(null)} onMade={(m) => void hand.open({ kind: "picture", title: m.title, doc: m.doc })} />}
      {again && <MakeAgain mine={again} onClose={() => setAgain(null)} onMade={(m) => void hand.open({ kind: again.kind, title: m.title, doc: m.doc })} />}
      {gone && <Modal open title="Delete this project?" onClose={() => setGone(null)} footer={<><Button variant="ghost" onClick={() => setGone(null)}>Keep it</Button><Button variant="danger" onClick={() => { void act(`/editor/projects/${gone.id}`, "DELETE"); setGone(null); }}>Delete</Button></>}>
        <p className="text-[14px]">“{gone.title}” and its earlier versions are removed. Exported files stay in your media.</p></Modal>}
    </div>
  );
}
