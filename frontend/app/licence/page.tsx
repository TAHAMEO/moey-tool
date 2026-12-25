"use client";

import { Check, Copy, FileKey2 } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { AuthCard } from "@/components/AuthCard";
import { Button } from "@/components/ui";
import { api } from "@/lib/api";

type LicenceState = {
  required: boolean; ok: boolean; request_code?: string; message?: string; code?: string;
  number?: string; customer?: string; pc?: number; pcs?: number; expires?: string | null;
};

/** Adding the licence key of this PC: the buyer sends the request code and opens the file that comes back. */
export default function LicencePage() {
  const [state, setState] = useState<LicenceState | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);
  const picker = useRef<HTMLInputElement>(null);

  const load = useCallback(() => {
    setError(null);
    api<LicenceState>("/licence").then(setState).catch((err) => setError(err instanceof Error ? err.message : "Couldn't reach CLIPFORGE."));
  }, []);
  useEffect(load, [load]);

  async function add(file: File) {
    setBusy(true);
    setError(null);
    try {
      setState(await api<LicenceState>("/licence", { body: { licence: (await file.text()) || " " } }));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn't add this licence key.");
    } finally {
      setBusy(false);
      if (picker.current) picker.current.value = ""; // the same file can be chosen again
    }
  }

  async function copy() {
    await navigator.clipboard.writeText(state?.request_code ?? "").then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    }).catch(() => setError("Couldn't copy it. Select the code and copy it by hand."));
  }

  const open = () => window.location.assign("/"); // a full load: everything asks again, now with the licence

  if (state?.ok) {
    return (
      <AuthCard title={state.required ? "Your licence key works" : "No licence key needed"}
        subtitle={state.required ? "CLIPFORGE is ready on this PC." : "This copy of CLIPFORGE works without one."}>
        {state.required && (
          <dl className="mb-5 space-y-2 text-[14px]">
            {([["Licence", state.number], ["Name", state.customer], ["This PC", `${state.pc} of ${state.pcs}`],
              ["Valid until", state.expires ?? "No end date"]] as const).filter(([, value]) => value).map(([label, value]) => (
              <div key={label} className="flex justify-between gap-4">
                <dt className="text-muted">{label}</dt>
                <dd className="text-right font-medium">{value}</dd>
              </div>
            ))}
          </dl>
        )}
        <Button className="w-full" onClick={open}>Open CLIPFORGE</Button>
      </AuthCard>
    );
  }

  return (
    <AuthCard title="Add your licence key" subtitle="Each key works on one PC only.">
      <div className="space-y-5">
        {state?.message && state.code !== "missing" && !error && (
          <p role="status" className="rounded-lg bg-info-soft px-3 py-2 text-[13px] text-info">{state.message}</p>
        )}
        {state && (
          <>
            <section>
              <h2 className="text-[14px] font-semibold">1. Send this code to your seller</h2>
              <p className="mt-2 select-all break-words rounded-lg border border-border px-3 py-2.5 text-center font-mono text-[14px] leading-relaxed"
                aria-label="Request code of this PC">{state.request_code}</p>
              <Button variant="secondary" size="sm" className="mt-2 w-full" onClick={copy}
                icon={copied ? <Check className="size-4" aria-hidden /> : <Copy className="size-4" aria-hidden />}>
                {copied ? "Copied" : "Copy code"}
              </Button>
            </section>
            <section>
              <h2 className="text-[14px] font-semibold">2. Open the licence file you get back</h2>
              <input ref={picker} type="file" accept=".licence,.json,.txt" className="sr-only" tabIndex={-1} aria-label="Licence file"
                onChange={(event) => { const file = event.target.files?.[0]; if (file) void add(file); }} />
              <Button className="mt-2 w-full" loading={busy} onClick={() => picker.current?.click()}
                icon={<FileKey2 className="size-4" aria-hidden />}>Choose licence file</Button>
            </section>
          </>
        )}
        {error && <p role="alert" className="rounded-lg bg-danger-soft px-3 py-2 text-[13px] text-danger">{error}</p>}
        {error && !state && <Button variant="secondary" className="w-full" onClick={load}>Try again</Button>}
      </div>
    </AuthCard>
  );
}
