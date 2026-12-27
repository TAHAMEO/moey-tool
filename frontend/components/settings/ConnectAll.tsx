"use client";

import clsx from "clsx";
import { Check, CheckCircle2, ExternalLink, Smartphone } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { QrCode } from "@/components/qr";
import { useToast } from "@/components/toast";
import { Button, ErrorState, LinkButton, Modal, Skeleton } from "@/components/ui";
import { api, platformName } from "@/lib/api";
import type { ConnectionsResponse, PublishPlatform, SocialAccount } from "@/lib/types";
import { Row } from "./shared";

export const ALL: PublishPlatform[] = ["youtube", "instagram", "tiktok", "facebook", "linkedin", "threads", "bluesky"];

const monthly = (accounts: number, free: number, price: number) => Math.max(0, accounts - free) * price;

/** 0.8.1: one sign-in (Zernio) that connects every platform in turn, without keys or developer apps. */
export function ConnectAll({ data, busy, onConnect, onPhone, onSignOut }: {
  data: ConnectionsResponse; busy: boolean; onConnect: (platforms: PublishPlatform[]) => void;
  onPhone: (platform: PublishPlatform) => void; onSignOut: () => void;
}) {
  const z = data.zernio;
  const missing = ALL.filter((p) => !data.accounts.some((a) => a.platform === p && a.status === "connected"));
  const room = Math.max(0, z.free_accounts - z.accounts);
  const [picked, setPicked] = useState<PublishPlatform[] | null>(null);
  // Only what is free is ticked to begin with: anything that costs money is the owner's own click.
  const chosen = (picked ?? missing.slice(0, room)).filter((p) => missing.includes(p));
  const cost = monthly(z.accounts + chosen.length, z.free_accounts, z.price);
  const expired = z.signed_in && z.status !== "connected";
  const toggle = (p: PublishPlatform) => setPicked(chosen.includes(p) ? chosen.filter((x) => x !== p) : ALL.filter((x) => x === p || chosen.includes(x)));

  return (
    <Row className="space-y-4">
      <div>
        <p className="text-[15px] font-semibold">{expired ? "Sign in to Zernio again" : missing.length === ALL.length ? "Connect all accounts with one sign-in" : missing.length ? "Connect more platforms" : "All platforms are connected"}</p>
        <p className="mt-1 max-w-[62ch] text-[13px] text-muted">
          {expired
            ? "Its sign-in ran out. Your accounts are still connected there; signing in once brings them all back."
            : missing.length
              ? "One window walks you through: sign in, then press Allow on each platform. No keys and no developer account. It works through Zernio, a posting service whose apps these platforms accept."
              : "Posts go out through the accounts below."}
        </p>
      </div>
      {!expired && missing.length > 0 && (
        <div role="group" aria-label="Platforms to connect" className="flex flex-wrap gap-2">
          {missing.map((p) => {
            const on = chosen.includes(p);
            return (
              <button key={p} type="button" role="checkbox" aria-checked={on} onClick={() => toggle(p)}
                className={clsx("flex min-h-10 items-center gap-2 rounded-xl border px-3 text-[13px] font-medium transition-colors",
                  on ? "border-primary bg-primary-soft text-text" : "border-border text-muted hover:bg-surface-2 hover:text-text")}>
                <span aria-hidden className={clsx("flex size-4 items-center justify-center rounded border", on ? "border-primary bg-primary text-white" : "border-border-strong")}>
                  {on && <Check className="size-3" strokeWidth={3} />}
                </span>
                {platformName(p)}
              </button>
            );
          })}
        </div>
      )}
      {!expired && missing.length > 0 && (
        <p className="text-[13px]" data-monthly={cost}>
          <span className="font-semibold">{chosen.length === 0 ? "" : cost ? `$${cost} a month at Zernio in total. ` : "Free. "}</span>
          <span className="text-muted">The first {z.free_accounts} accounts cost nothing, each one after that ${z.price} a month (Zernio asks for a card first).</span>
        </p>
      )}
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        {(expired || missing.length > 0) && (
          <Button loading={busy} disabled={!expired && chosen.length === 0} onClick={() => onConnect(expired ? [] : chosen)}>
            {expired ? "Sign in again" : chosen.length > 1 ? `Connect ${chosen.length} accounts` : chosen.length === 1 ? `Connect ${platformName(chosen[0])}` : "Pick a platform"}
          </Button>
        )}
        {z.signed_in && !expired && chosen.length === 1 && (
          <Button variant="secondary" icon={<Smartphone className="size-4" />} onClick={() => onPhone(chosen[0])}>Use my phone</Button>
        )}
        {z.signed_in && (
          <span className="flex flex-wrap items-center gap-x-2 gap-y-1 text-[12px] text-muted">
            {!expired && <CheckCircle2 className="size-3.5 text-success" />}
            {expired ? "Not signed in" : `Signed in to Zernio, ${z.accounts} ${z.accounts === 1 ? "account" : "accounts"}`}
            <a href={z.billing_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-0.5 whitespace-nowrap text-primary hover:underline">open Zernio <ExternalLink className="size-3" /></a>
            <button type="button" className="whitespace-nowrap hover:text-danger hover:underline" onClick={onSignOut}>sign out</button>
          </span>
        )}
      </div>
    </Row>
  );
}

type Progress = { status: string; opened: boolean; message: string | null; options: { id: string; name: string; detail: string | null; picture: string | null }[] };

/** A code for the phone's camera: the platform's app is signed in there, so allowing it takes one tap. */
export function PhoneConnect({ platform, account, billingUrl, onClose, onDone }: {
  platform: PublishPlatform; account?: SocialAccount | null; billingUrl?: string; onClose: () => void; onDone: () => void;
}) {
  const toast = useToast();
  const [link, setLink] = useState<{ id: string; url: string } | null>(null);
  const [state, setState] = useState<Progress | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [round, setRound] = useState(0);
  const [pages, setPages] = useState<string[]>([]);
  const [saving, setSaving] = useState(false);
  const done = useRef(onDone);
  done.current = onDone;
  const name = platformName(platform);

  useEffect(() => {
    let alive = true;
    let timer: number | undefined;
    setLink(null);
    setState(null);
    setError(null);
    async function follow(id: string, misses = 0) {
      if (!alive) return;
      let next = misses;
      try {
        const now = await api<Progress>(`/connections/zernio/progress/${encodeURIComponent(id)}`);
        if (!alive) return;
        next = 0;
        setState(now);
        if (now.status === "connected") { toast("success", `${name} connected.`); done.current(); return; }
        if (now.status === "failed" || now.status === "expired") { setError(now.message ?? "The code was not used in time."); return; }
        if (now.status === "awaiting_selection") return;
      } catch (err) {
        next = misses + 1; // one lost answer isn't the end
        if (alive && next >= 5) { setError(err instanceof Error ? err.message : "No answer"); return; }
      }
      timer = window.setTimeout(() => void follow(id, next), 3000);
    }
    api<{ id: string; url: string }>("/connections/zernio/phone", { body: { platform, account_id: account?.id ?? null } })
      .then((got) => { if (alive) { setLink(got); void follow(got.id); } })
      .catch((err) => { if (alive) setError(err instanceof Error ? err.message : "Could not make the code"); });
    return () => { alive = false; window.clearTimeout(timer); };
  }, [platform, account?.id, round, name, toast]);

  async function choose() {
    if (!link) return;
    setSaving(true);
    try {
      await api(`/connections/zernio/progress/${encodeURIComponent(link.id)}/choose`, { body: { option_ids: pages } });
      toast("success", `${name} connected.`);
      onDone();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not connect it");
    } finally {
      setSaving(false);
    }
  }

  const choosing = state?.status === "awaiting_selection" && state.options.length > 0;
  return (
    <Modal open onClose={onClose} title={choosing ? "Which Page?" : `Connect ${name} with your phone`}
      footer={<><Button variant="ghost" onClick={onClose}>Close</Button>
        {choosing && !error && <Button loading={saving} disabled={!pages.length} onClick={() => void choose()}>Connect</Button>}</>}>
      {error ? <ErrorState compact title="Not connected" message={error} onRetry={() => setRound((r) => r + 1)}
        action={billingUrl && /payment card/.test(error) ? <LinkButton size="sm" external href={billingUrl}>Open Zernio</LinkButton> : undefined} /> : choosing ? (
        <div className="space-y-2">
          {state.options.map((o) => (
            <label key={o.id} className="flex min-h-11 cursor-pointer items-center gap-3 rounded-xl border border-border px-3 py-2 text-sm">
              <input type="checkbox" className="size-4 accent-[var(--color-primary)]" checked={pages.includes(o.id)}
                onChange={(e) => setPages(e.target.checked ? [...pages, o.id] : pages.filter((x) => x !== o.id))} />
              <span><span className="font-medium">{o.name}</span>{o.detail && <span className="block text-[12px] text-muted">{o.detail}</span>}</span>
            </label>
          ))}
        </div>
      ) : (
        <div className="flex flex-col items-center gap-5 sm:flex-row sm:items-start">
          {link ? <QrCode value={link.url} label={`Code to connect ${name}`} /> : <Skeleton className="size-52 shrink-0" />}
          <div className="space-y-2 text-sm">
            <p>Point your phone's camera at the code and open the link.</p>
            <p>Press <b>Allow</b> in {name}. This window closes by itself.</p>
            <p className="text-[13px] text-muted" role="status">{state?.opened ? "Opened on your phone. Waiting for you to allow it." : "Waiting for your phone. The code works for 30 minutes."}</p>
          </div>
        </div>
      )}
    </Modal>
  );
}
