"use client";

import { Check, Copy, Download, ExternalLink, Smartphone } from "lucide-react";
import { useEffect, useState } from "react";
import { QrCode } from "@/components/qr";
import { useToast } from "@/components/toast";
import { Button, ErrorState, Field, Input, LinkButton, Modal, Skeleton } from "@/components/ui";
import { api, platformName } from "@/lib/api";
import type { ByHand } from "@/lib/types";

/** Copies text also where the clipboard isn't offered (http:// addresses other than localhost). */
async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    const area = document.createElement("textarea");
    area.value = text;
    area.style.cssText = "position:fixed;opacity:0";
    (document.querySelector("[role=dialog]") ?? document.body).appendChild(area);
    area.select();
    let ok = false;
    try { ok = document.execCommand("copy"); } catch { /* not offered either */ }
    area.remove();
    return ok;
  }
}

/** 0.8.1: post a finished Short yourself, without connecting anything: text, video and upload page in one place. */
export function PostByHand({ packageId, platform, onClose, onPosted }: {
  packageId: string; platform: string; onClose: () => void; onPosted: () => void;
}) {
  const toast = useToast();
  const [info, setInfo] = useState<ByHand | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState<string | null>(null);
  const [phone, setPhone] = useState<{ urls: string[]; minutes: number } | null>(null);
  const [busy, setBusy] = useState<"phone" | "posted" | null>(null);
  const [url, setUrl] = useState("");
  const [round, setRound] = useState(0);
  const name = platformName(platform);

  useEffect(() => {
    let alive = true;
    setError(null);
    api<ByHand>(`/packages/${packageId}/by-hand`).then((got) => { if (alive) setInfo(got); })
      .catch((err) => { if (alive) setError(err instanceof Error ? err.message : "Could not load it"); });
    return () => { alive = false; };
  }, [packageId, round]);

  async function copy(what: string, text: string) {
    if (await copyText(text)) setCopied(what);
    else toast("error", "Couldn't copy it. Select the text and copy it yourself.");
  }

  async function makeCode() {
    setBusy("phone");
    try {
      setPhone(await api(`/packages/${packageId}/by-hand/phone`, { method: "POST" }));
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not make the code");
    } finally {
      setBusy(null);
    }
  }

  async function posted() {
    setBusy("posted");
    try {
      await api(`/packages/${packageId}/by-hand/posted`, { body: { url: url.trim() || null } });
      toast("success", "Marked as posted. CLIPFORGE won't post this one again.");
      onPosted();
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not save that");
    } finally {
      setBusy(null);
    }
  }

  return (
    <Modal open onClose={onClose} wide title={`Post to ${name} yourself`}
      footer={<><Button variant="ghost" onClick={onClose}>Close</Button>
        <Button loading={busy === "posted"} disabled={!info} onClick={() => void posted()}>I posted it</Button></>}>
      {error ? <ErrorState compact title="Not ready to post" message={error} onRetry={() => setRound((r) => r + 1)} />
        : !info ? <Skeleton className="h-48" /> : (
          <div className="space-y-5">
            <div className="space-y-3">
              {info.title && (
                <Field label="Title" group>
                  <div className="flex items-start gap-2">
                    <p className="min-w-0 flex-1 break-words rounded-lg bg-surface-2 px-3 py-2 text-sm">{info.title}</p>
                    <CopyButton done={copied === "title"} onClick={() => void copy("title", info.title)} />
                  </div>
                </Field>
              )}
              <Field label={info.title ? "Description" : "Caption"} group>
                <div className="flex items-start gap-2">
                  <p className="max-h-40 min-w-0 flex-1 overflow-y-auto whitespace-pre-wrap break-words rounded-lg bg-surface-2 px-3 py-2 text-sm">{info.text || "No text"}</p>
                  {info.text && <CopyButton done={copied === "text"} onClick={() => void copy("text", info.text)} />}
                </div>
              </Field>
            </div>
            <div className="flex flex-wrap gap-2">
              <a href={info.video_url} download={info.filename}
                className="inline-flex h-10 items-center gap-2 rounded-xl border border-border bg-surface px-4 text-sm font-medium hover:bg-surface-2"><Download className="size-4" /> Save the video</a>
              {info.cover_url && <a href={info.cover_url} download={info.filename.replace(/\.\w+$/, "") + " thumbnail.jpg"}
                className="inline-flex h-10 items-center gap-2 rounded-xl border border-border bg-surface px-4 text-sm font-medium hover:bg-surface-2"><Download className="size-4" /> Save the thumbnail</a>}
              {info.upload_page && <LinkButton href={info.upload_page} external variant="secondary" icon={<ExternalLink className="size-4" />}>Open {name}</LinkButton>}
              {info.phone && !phone && <Button variant="secondary" icon={<Smartphone className="size-4" />} loading={busy === "phone"} onClick={() => void makeCode()}>Send to my phone</Button>}
            </div>
            {phone && (
              <div className="flex flex-col items-center gap-4 rounded-xl bg-surface-2 p-4 sm:flex-row sm:items-start">
                <QrCode value={phone.urls[0]} label="Code to open this video on your phone" size={168} />
                <div className="space-y-2 text-sm">
                  <p>Scan it with your phone's camera. The page has this video and its text, ready to post in the {name} app.</p>
                  <p className="text-[13px] text-muted">The phone must be on the same Wi-Fi. The code opens only this video and stops working after {phone.minutes} minutes. If Windows asks, allow access on private networks.</p>
                  {phone.urls.length > 1 && <p className="break-all text-[12px] text-muted">Doesn't open? Try {phone.urls.slice(1).join(" or ")}</p>}
                </div>
              </div>
            )}
            <Field label="Link to the post (optional)" hint="kept with this clip">
              <Input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://…" inputMode="url" />
            </Field>
          </div>
        )}
    </Modal>
  );
}

function CopyButton({ done, onClick }: { done: boolean; onClick: () => void }) {
  return <Button size="sm" variant="secondary" icon={done ? <Check className="size-3.5" /> : <Copy className="size-3.5" />} onClick={onClick}>{done ? "Copied" : "Copy"}</Button>;
}
