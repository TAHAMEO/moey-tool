"use client";

import { Copy, RefreshCw } from "lucide-react";
import { useState } from "react";
import { useToast } from "@/components/toast";
import { Button, ErrorState, Skeleton, Toggle } from "@/components/ui";
import { api } from "@/lib/api";
import { useResource } from "@/lib/hooks";
import { Row, SettingsSection } from "./shared";

type Share = { available: boolean; enabled: boolean; code: string | null; addresses: string[]; computer: string };

/** 0.8.0: use this PC from an older PC (Windows 7, 8, 8.1) or a phone in the same home network. Off until switched on. */
export function ShareSection() {
  const toast = useToast();
  const { data, error, reload } = useResource<Share>("/share");
  const [busy, setBusy] = useState(false);

  async function change(body: { enabled: boolean; new_code?: boolean }) {
    setBusy(true);
    try {
      await api("/share", { method: "PUT", body });
      reload();
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not change that");
    } finally {
      setBusy(false);
    }
  }
  const copy = (text: string) => navigator.clipboard.writeText(text).then(() => toast("success", "Copied."), () => toast("error", "Could not copy. Select the text instead."));

  if (data && !data.available) return null;
  return (
    <SettingsSection id="share" title="Use from another PC"
      description="Open CLIPFORGE on an older PC (Windows 7, 8 or 8.1) or a phone at home. The videos are still made on this PC.">
      <Row className="space-y-4">
        {!data && (error ? <ErrorState compact title="Couldn't load this" message={error} onRetry={reload} /> : <Skeleton className="h-16" />)}
        {data && (
          <Toggle checked={data.enabled} disabled={busy} onChange={(v) => void change({ enabled: v })} label="Let other devices on this network connect"
            description="They need the code below. Only turn this on at home: anyone with the code can use CLIPFORGE as you, including your connected accounts." />
        )}
        {data?.enabled && (
          <div className="grid gap-4 rounded-xl bg-surface-2 p-4 sm:grid-cols-2">
            <div>
              <p className="text-[13px] text-muted">1. Open this address on the other PC</p>
              {data.addresses.length ? data.addresses.map((a) => (
                <button key={a} type="button" onClick={() => void copy(a)} className="mt-1 flex items-center gap-2 font-mono text-[15px] font-semibold hover:text-primary">{a}<Copy className="size-3.5" aria-label="Copy" /></button>
              )) : <p className="mt-1 text-[13px] text-warning">This PC is not connected to a home network.</p>}
            </div>
            <div>
              <p className="text-[13px] text-muted">2. Type this code there</p>
              <p className="mt-1 font-mono text-[22px] font-semibold tracking-[0.15em]">{data.code?.slice(0, 4)} {data.code?.slice(4)}</p>
              <Button size="sm" variant="ghost" className="mt-1" loading={busy} icon={<RefreshCw className="size-3.5" />}
                onClick={() => window.confirm("Make a new code? Every connected device has to enter it again.") && void change({ enabled: true, new_code: true })}>New code</Button>
            </div>
            <p className="text-[12px] text-muted sm:col-span-2">If Windows asks, allow access on <b>private networks</b>. This PC must be on and CLIPFORGE running.</p>
          </div>
        )}
      </Row>
    </SettingsSection>
  );
}
