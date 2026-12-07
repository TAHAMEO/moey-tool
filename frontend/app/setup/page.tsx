"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { AuthCard } from "@/components/AuthCard";
import { Button, Field, Input } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { Me } from "@/lib/types";

type SetupStatus = { local?: boolean; setup_code_required?: boolean };

export default function SetupPage() {
  const [form, setForm] = useState({ display_name: "", email: "", password: "", setup_code: "" });
  // On a server, creating the owner account needs the code the installer printed, so nobody else
  // who reaches the server first can claim it.
  const [needsCode, setNeedsCode] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const { signIn } = useAuth();
  const router = useRouter();

  useEffect(() => {
    // The installer's link carries the code (…/setup?code=…): fill it in, and take it out of the
    // address bar so it doesn't stay in the browser's history.
    const code = new URLSearchParams(window.location.search).get("code");
    if (code) {
      setForm((current) => ({ ...current, setup_code: code }));
      window.history.replaceState(null, "", window.location.pathname);
    }
    api<SetupStatus>("/auth/status")
      .then((status) => {
        // The single-person Windows app has no sign-in: go straight in.
        if (status.local) router.replace("/");
        else setNeedsCode(Boolean(status.setup_code_required));
      })
      .catch(() => undefined);
  }, [router]);

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const me = await api<Me>("/auth/setup", { body: form });
      signIn(me);
      router.replace("/");
    } catch (err) {
      if (err instanceof ApiError && err.code === "setup_code") setNeedsCode(true);
      setError(err instanceof ApiError ? err.message : "Setup failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthCard title="Set up CLIPFORGE" subtitle="Create the owner account. You can invite teammates later.">
      <form onSubmit={submit} className="space-y-4">
        {needsCode && (
          <Field label="Setup code">
            <Input required autoComplete="off" spellCheck={false} value={form.setup_code}
              onChange={(e) => setForm({ ...form, setup_code: e.target.value })} />
            <p className="mt-1.5 text-[12px] leading-relaxed text-muted">
              The installer printed it at the end, in the link to this page. Lost it? Run{" "}
              <code className="rounded bg-surface-2 px-1 py-0.5 text-[11.5px]">docker compose exec api clipforge setup-code</code>{" "}
              on the server.
            </p>
          </Field>
        )}
        <Field label="Your name">
          <Input autoComplete="name" value={form.display_name} onChange={(e) => setForm({ ...form, display_name: e.target.value })} />
        </Field>
        <Field label="Email">
          <Input type="email" required autoComplete="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} />
        </Field>
        <Field label="Password" hint="at least 10 characters">
          <Input type="password" required autoComplete="new-password" minLength={10} value={form.password}
            onChange={(e) => setForm({ ...form, password: e.target.value })} />
        </Field>
        {error && <p className="rounded-lg bg-danger-soft px-3 py-2 text-[13px] text-danger">{error}</p>}
        <Button type="submit" className="w-full" loading={busy}>
          Create owner account
        </Button>
      </form>
    </AuthCard>
  );
}
