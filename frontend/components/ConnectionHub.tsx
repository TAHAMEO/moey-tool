"use client";

import clsx from "clsx";
import { Bot, Check, Cpu, MessageCircle, Play, RefreshCw, Send, Share2, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { useToast } from "@/components/toast";
import { Button, LinkButton } from "@/components/ui";
import { api, platformName } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useResource } from "@/lib/hooks";
import type { AccountTestResult, ConnectionsResponse, ConnectionTest, ProvidersResponse, PublishPlatform } from "@/lib/types";

type State = "on" | "problem" | "off";
type Line = { key: string; name: string; icon: LucideIcon; does: string; state: State; note: string; action?: React.ReactNode; test?: () => Promise<void> };
type Phone = { status?: string; problem?: string | null } | null;
type Phones = { whatsapp: Phone; telegram: Phone };
const POSTING: PublishPlatform[] = ["youtube", "instagram", "tiktok", "facebook", "linkedin", "threads", "bluesky"];

/** 0.8.5: every connection in one list: what it does, whether it works, and one button to connect it or put it right. */
export function ConnectionHub({ providers, onChanged }: { providers: ProvidersResponse | null; onChanged: () => void }) {
  const toast = useToast();
  const { can, me } = useAuth();
  const { data, reload } = useResource<ConnectionsResponse>("/connections");
  const { data: phones, reload: reloadPhones } = useResource<Phones>("/messenger");
  const { data: claude } = useResource<{ token: unknown; last_connection: unknown; claude_desktop: { current: boolean } | null }>(can("owner") ? "/mcp/setup" : null);
  const [busy, setBusy] = useState<string | null>(null);
  const [checked, setChecked] = useState<Record<string, { ok: boolean; note: string }>>({});
  const admin = can("admin");

  // the sign-in window reports back when it is done
  useEffect(() => {
    const done = (event: MessageEvent) => { if (event.origin === window.location.origin) { reload(); onChanged(); } };
    const back = () => reload();
    window.addEventListener("message", done);
    window.addEventListener("focus", back);
    return () => { window.removeEventListener("message", done); window.removeEventListener("focus", back); };
  }, [reload, onChanged]);

  async function connect(platforms: PublishPlatform[], account_id: string | null = null) {
    setBusy(platforms.join() || "all");
    const popup = window.open("about:blank", "clipforge-signin", "popup,width=560,height=760");
    try {
      const res = await api<{ auth_url: string }>("/connections/zernio/start", { body: { platforms, account_id, origin: window.location.origin } });
      if (popup) popup.location.href = res.auth_url;
      else window.location.href = res.auth_url;
    } catch (err) {
      popup?.close();
      toast("error", err instanceof Error ? err.message : "Could not start the sign-in");
    } finally {
      setBusy(null);
    }
  }

  const lines: Line[] = POSTING.map((p) => {
    const mine = (data?.accounts ?? []).filter((a) => a.platform === p);
    const good = mine.find((a) => a.status === "connected");
    const refused = checked[p]?.ok === false;
    const bad = mine.find((a) => a.status !== "connected") ?? (refused ? good : undefined);
    return {
      key: p, name: platformName(p), icon: p === "youtube" ? Play : Share2, does: "Posts your Shorts there",
      state: good ? "on" : bad ? "problem" : "off",
      note: good ? (good.display_name || "Connected") : bad ? "The sign-in ran out" : "Not connected",
      action: admin && (!good || refused) ? <Button size="sm" variant={bad ? "primary" : "secondary"} loading={busy === p} onClick={() => void connect([p], bad?.id ?? null)}>{bad ? "Sign in again" : "Connect"}</Button> : undefined,
      test: good && admin ? async () => {
        const r = await api<AccountTestResult>(`/connections/${good.id}/test`, { body: { mode: "check" } });
        setChecked((c) => ({ ...c, [p]: { ok: r.ok, note: r.ok ? "Works" : r.steps.find((s) => !s.ok)?.detail || r.summary } }));
      } : undefined,
    };
  });
  for (const [key, name, icon] of [["whatsapp", "WhatsApp", MessageCircle], ["telegram", "Telegram", Send]] as const) {
    const phone = phones?.[key];
    const on = phone?.status === "active" && !phone.problem;
    lines.push({
      key, name, icon, does: "Tells your phone what happened, takes orders", state: on ? "on" : phone ? "problem" : "off",
      note: on ? "Connected" : phone ? phone.problem || "Waiting for your answer on the phone" : "Not connected",
      action: admin && !on ? <LinkButton size="sm" variant="secondary" href="/settings#phone">{phone ? "Finish" : "Connect"}</LinkButton> : undefined,
      test: on && admin ? async () => {
        await api(`/messenger/${key}/test`, { method: "POST" });
        setChecked((c) => ({ ...c, [key]: { ok: true, note: "Message sent, look at your phone" } }));
      } : undefined,
    });
  }
  const models = providers?.connections ?? [];
  const working = models.find((c) => c.enabled && c.status === "ok");
  lines.push({
    key: "ai", name: "AI model", icon: Cpu, does: "Talks about anything, better titles and clips", state: working ? "on" : models.length ? "problem" : "off",
    note: working ? working.name || working.provider_label : models.length ? "None of them answers" : "Not connected. Free on this PC",
    action: working ? undefined : <LinkButton size="sm" variant="secondary" href="#local-ai">{models.length ? "Look" : "Set up"}</LinkButton>,
    test: working && admin ? async () => {
      const r = await api<{ test: ConnectionTest }>(`/providers/${working.id}/test`, { method: "POST" });
      setChecked((c) => ({ ...c, ai: { ok: r.test.ok, note: r.test.ok ? "Works" : r.test.error || "Did not answer" } }));
    } : undefined,
  });
  if (can("owner")) {
    const used = Boolean(claude?.last_connection || claude?.claude_desktop?.current);
    lines.push({ key: "claude", name: "Claude app", icon: Bot, does: "Runs CLIPFORGE from Claude", state: used ? "on" : "off", note: used ? "Connected" : "Not connected",
      action: used ? undefined : <LinkButton size="sm" variant="secondary" href="/settings#claude">Connect</LinkButton> });
  }
  const testable = lines.filter((l) => l.test);
  const missing = lines.filter((l) => POSTING.includes(l.key as PublishPlatform) && l.state === "off").map((l) => l.key as PublishPlatform);

  async function checkAll() {
    setBusy("check");
    setChecked({});
    await Promise.all(testable.map((l) => l.test!().catch((err) => setChecked((c) => ({ ...c, [l.key]: { ok: false, note: err instanceof Error ? err.message : "Did not answer" } })))));
    setBusy(null);
    reload();
    reloadPhones();
    onChanged();
  }

  const on = lines.filter((l) => l.state === "on").length;
  return (
    <section aria-label="All connections" className="mb-10 rounded-2xl border border-border bg-surface">
      <div className="flex flex-wrap items-center gap-3 border-b border-border px-4 py-3">
        <p className="min-w-0 flex-1 text-[14px]"><span className="font-semibold">{on} of {lines.length} connected</span>{me?.local && on === 0 && <span className="text-muted">. Nothing here is needed to make Shorts.</span>}</p>
        {testable.length > 0 && <Button size="sm" variant="ghost" loading={busy === "check"} icon={<RefreshCw className="size-3.5" />} onClick={() => void checkAll()}>Check all</Button>}
        {admin && missing.length > 1 && <Button size="sm" loading={busy === missing.join()} onClick={() => void connect(missing)}>Connect all accounts</Button>}
      </div>
      <ul className="grid sm:grid-cols-2">
        {lines.map((l) => {
          const c = checked[l.key];
          const state: State = c ? (c.ok ? "on" : "problem") : l.state;
          return (
            <li key={l.key} data-connection={l.key} data-state={state} className="flex min-h-[68px] items-center gap-3 border-b border-border px-4 py-3 last:border-b-0 sm:odd:border-r">
              <span className="relative grid size-10 shrink-0 place-items-center rounded-xl bg-surface-2"><l.icon className="size-[18px]" />
                {state !== "off" && <span className={clsx("absolute -bottom-0.5 -right-0.5 grid size-4 place-items-center rounded-full text-white ring-2 ring-surface", state === "on" ? "bg-success" : "bg-warning")}>{state === "on" ? <Check className="size-2.5" strokeWidth={4} /> : <span className="text-[10px] font-bold leading-none">!</span>}</span>}
              </span>
              <span className="min-w-0 flex-1">
                <span className="block text-[14px] font-semibold">{l.name}</span>
                <span className={clsx("block text-[12px] leading-snug", state === "problem" ? "text-warning" : "text-muted")}>{c?.note ?? (l.state === "off" ? l.does : l.note)}</span>
              </span>
              {l.action}
            </li>
          );
        })}
      </ul>
      <p className="border-t border-border px-4 py-3 text-[12px] text-muted">Accounts connect through one sign-in at Zernio, a posting service. Your own Google or Meta app works too: <Link href="/settings#connections" className="text-primary hover:underline">more ways to connect</Link>.</p>
    </section>
  );
}
