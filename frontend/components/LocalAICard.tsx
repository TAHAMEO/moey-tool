"use client";

import { Check, Cpu, Download, ExternalLink, RefreshCw, Sparkles } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Badge, StepProgress } from "@/components/status";
import { useToast } from "@/components/toast";
import { previousValues } from "@/components/settings/shared";
import { Button, Card, ErrorState, Field, Input, Select, Toggle } from "@/components/ui";
import { api, formatBytes } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useResource } from "@/lib/hooks";
import type { AISettings, AllSettings, LocalAIActivity, LocalAIServer, LocalAIStatus } from "@/lib/types";

/**
 * Local AI on this PC: Brain Chat's assistant runs on a model server on this computer (Ollama
 * recommended) — free, private, no API key. Detects it, connects it, downloads a model with progress.
 */
export function LocalAICard({ onChanged }: { onChanged?: () => void }) {
  const toast = useToast();
  const { can } = useAuth();
  const [polling, setPolling] = useState(false);
  const { data, error, loading, reload } = useResource<LocalAIStatus>("/providers/local", { poll: polling ? 2000 : 0 });
  const [busy, setBusy] = useState<string | null>(null);
  const [custom, setCustom] = useState("");
  const wasPulling = useRef(false);

  const pulling = data?.pulling ?? null;
  useEffect(() => {
    setPolling(Boolean(pulling));
    if (wasPulling.current && !pulling) {
      toast("success", "The AI model is downloaded and connected. Try it in Brain Chat.");
      onChanged?.();
    }
    wasPulling.current = Boolean(pulling);
  }, [pulling, toast, onChanged]);

  const ollama = data?.servers.find((s) => s.kind === "ollama");
  const others = (data?.servers ?? []).filter((s) => s.kind !== "ollama" && s.running);
  const admin = can("admin");

  async function connect(server: LocalAIServer) {
    setBusy(`connect:${server.kind}`);
    try {
      const result = await api<{ test: { ok: boolean; error?: string } | null; models: string[] }>("/providers/local/connect",
        { body: { kind: server.kind } });
      if (result.test?.ok) toast("success", `${server.label} is connected: Brain Chat now uses it.`);
      else toast("error", result.test?.error ?? `${server.label} is connected, but it has no model to chat with yet.`);
      reload();
      onChanged?.();
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not connect");
    } finally {
      setBusy(null);
    }
  }

  async function pull(model: string) {
    setBusy(`pull:${model}`);
    try {
      await api("/providers/local/pull", { body: { model } });
      setPolling(true);
      reload();
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not start the download");
    } finally {
      setBusy(null);
    }
  }

  const installed = new Set((ollama?.models ?? []).map((m) => m.name));
  const ready = data?.chat_ready;

  return (
    <Card className="mb-8 p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          <div className="flex size-9 shrink-0 items-center justify-center rounded-xl bg-primary-soft text-primary"><Cpu className="size-5" /></div>
          <div>
            <h2 className="text-[15px] font-semibold">Local AI on this PC</h2>
            <p className="mt-0.5 max-w-2xl text-[13px] text-muted">
              Lets Brain Chat understand anything you ask, improve your clips (“make clip 2 punchier”, “why is clip 1 weak?”) and
              control CLIPFORGE — free, with no API key, and nothing leaves your computer.
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          {ready ? <Badge tone="success"><Check className="size-3" /> Brain Chat has an AI model</Badge>
            : data ? <Badge tone="warning">Not set up</Badge> : null}
          <Button size="sm" variant="ghost" icon={<RefreshCw className="size-3.5" />} onClick={reload} loading={loading && !data}>
            Check again
          </Button>
        </div>
      </div>

      {!data && error && (
        <ErrorState compact className="mt-4" title="Couldn't check for local AI on this PC" message={error} onRetry={reload} />
      )}

      {pulling && (
        <StepProgress className="mt-4" step={{ label: `Downloading ${pulling.model}`, progress: pulling.progress, done: 0, total: 1,
          status: pulling.status, detail: pulling.detail ?? null }} />
      )}

      {data && ollama?.running ? (
        <div className="mt-4 space-y-4">
          <div className="flex flex-wrap items-center gap-2 text-[13px]">
            <Badge tone="success">Ollama {ollama.version ?? ""} is running</Badge>
            {ollama.models.length === 0 && <span className="text-muted">No models yet — download one below.</span>}
            {ollama.models.map((m) => (
              <span key={m.name} className="rounded-full bg-surface-2 px-2.5 py-0.5 text-[12px]">
                {m.name}{m.size ? <span className="text-faint"> · {formatBytes(m.size)}</span> : null}
              </span>
            ))}
            {admin && ollama.models.length > 0 && (!ollama.connection || ollama.connection.status !== "ok") && (
              <Button size="sm" icon={<Sparkles className="size-3.5" />} loading={busy === "connect:ollama"} onClick={() => connect(ollama)}>
                Use for Brain Chat
              </Button>
            )}
            {ollama.connection?.status === "ok" && <span className="text-[12px] text-success">Connected — Brain Chat uses it.</span>}
          </div>
          {admin && (
            <div>
              <p className="mb-2 text-[13px] font-medium">Download a model</p>
              <div className="grid gap-2 sm:grid-cols-2">
                {data.recommended.map((m) => (
                  <div key={m.name} className="flex flex-col rounded-xl border border-border p-3">
                    <p className="text-[13px] font-medium">{m.label}</p>
                    <p className="text-[12px] text-faint">{m.download_gb} GB download · about {m.memory_gb} GB memory{m.licence ? ` · ${m.licence}` : ""}</p>
                    <p className="mt-1 flex-1 text-[12px] text-muted">{m.note}</p>
                    {m.fits === false && (
                      <p className="mt-1 text-[12px] text-warning">Probably too large for this PC{data.memory_gb ? ` (${data.memory_gb} GB memory)` : ""}.</p>
                    )}
                    <Button size="sm" variant={installed.has(m.name) ? "ghost" : "secondary"} className="mt-2"
                      icon={installed.has(m.name) ? <Check className="size-3.5" /> : <Download className="size-3.5" />}
                      disabled={installed.has(m.name) || Boolean(pulling)} loading={busy === `pull:${m.name}`} onClick={() => pull(m.name)}>
                      {installed.has(m.name) ? "Installed" : "Download"}
                    </Button>
                  </div>
                ))}
              </div>
              <form className="mt-2 flex gap-2" onSubmit={(e) => { e.preventDefault(); if (custom.trim()) pull(custom.trim()); }}>
                <Input value={custom} onChange={(e) => setCustom(e.target.value)} placeholder="Another Ollama model, e.g. gemma3:4b"
                  aria-label="Another Ollama model" className="max-w-xs" />
                <Button size="sm" variant="secondary" type="submit" disabled={!custom.trim() || Boolean(pulling)}>Download</Button>
              </form>
            </div>
          )}
        </div>
      ) : data ? (
        <div className="mt-4 space-y-3">
          <ol className="list-decimal space-y-1.5 pl-5 text-[13px] text-muted">
            <li>
              Install <span className="font-medium text-text">Ollama</span> (free, for Windows, macOS and Linux) and open it — it runs
              quietly in the background (look for the llama icon by the clock).
            </li>
            <li>Click <span className="font-medium text-text">Check again</span> here.</li>
            <li>Download a recommended model (Qwen 3.5 9B for the best editing decisions, or a smaller one for PCs with less memory; with progress). Brain Chat then uses it by itself.</li>
          </ol>
          <a href={data.install_url} target="_blank" rel="noreferrer"
            className="inline-flex items-center gap-1.5 rounded-lg bg-primary px-3 py-1.5 text-[13px] font-medium text-primary-fg hover:opacity-90">
            Get Ollama <ExternalLink className="size-3.5" />
          </a>
        </div>
      ) : null}

      {ready && <LocalAIBehaviour admin={admin} fastModel={data?.fast_model ?? null} fastSuggestion={data?.fast_suggestion ?? "qwen3:4b"} />}

      {others.length > 0 && (
        <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-border pt-3 text-[13px]">
          {others.map((s) => (
            <span key={s.kind} className="flex items-center gap-2">
              <Badge tone="success">{s.label} is running ({s.models.length} model{s.models.length === 1 ? "" : "s"})</Badge>
              {admin && (!s.connection || s.connection.status !== "ok") && (
                <Button size="sm" variant="secondary" loading={busy === `connect:${s.kind}`} onClick={() => connect(s)}>Use it</Button>
              )}
              {s.connection?.status === "ok" && <span className="text-[12px] text-success">Connected</span>}
            </span>
          ))}
        </div>
      )}
    </Card>
  );
}

const TASK_LABELS: Record<string, string> = { assistant: "Brain Chat", intent: "Understanding a message", editorial: "Choosing the story",
  second_look: "Checking a clip", rerank: "Ranking clips", metadata: "Titles and descriptions", chat_reply: "Answering",
  chapter_titles: "Chapter names", clip_rerank: "Ranking clips", memory_extract: "Remembering" };

/** How the local model works (thinking, time limit, the assistant's access) and what it did lately. */
function LocalAIBehaviour({ admin, fastModel, fastSuggestion }: { admin: boolean; fastModel: string | null; fastSuggestion: string }) {
  const toast = useToast();
  const { data: settings, error, reload } = useResource<AllSettings>("/settings");
  const { data: activity, error: activityError, reload: reloadActivity } = useResource<LocalAIActivity>("/providers/local/activity", { poll: 15000 });
  const ai = settings?.ai;
  if (!ai && error) {
    return <ErrorState compact className="mt-4" title="Couldn't load the local AI settings" message={error} onRetry={reload} />;
  }
  if (!ai) return null;
  async function set(patch: Partial<AISettings>) {
    const before = previousValues(ai as unknown as Record<string, unknown>, patch);
    try {
      await api("/settings/ai", { method: "PATCH", body: patch });
      reload();
      toast("success", "Saved.", before ? {
        undo: async () => {
          await api("/settings/ai", { method: "PATCH", body: before });
          reload();
        },
      } : undefined);
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not save");
    }
  }
  const s = activity?.summary;
  return (
    <div className="mt-4 space-y-4 border-t border-border pt-4">
      <div className="grid gap-4 sm:grid-cols-2">
        <Toggle checked={ai.local_thinking ?? true} disabled={!admin} onChange={(v) => set({ local_thinking: v })}
          label="Think before answering" description="Models that can reason (Qwen 3.5, DeepSeek-R1…) work the problem through first. Better decisions; each answer takes longer on a CPU." />
        <Field label="What Brain Chat may do">
          <Select value={ai.agent_access ?? "full"} onChange={(v) => set({ agent_access: v as AISettings["agent_access"] })} options={[
            { value: "full", label: "Full access — change any setting and act (logged, with Undo)" },
            { value: "ask", label: "Ask me before changing settings" }]} />
          <p className="mt-1 text-[12px] text-muted">Spending money, publishing without asking and deleting files sooner always ask first.</p>
        </Field>
      </div>
      <div>
        <Toggle checked={ai.fast_easy_jobs ?? true} disabled={!admin} onChange={(v) => set({ fast_easy_jobs: v })}
          label="Small fast model for easy jobs"
          description="Titles, tags, captions, chapter names and understanding your messages go to a small model without thinking — seconds instead of minutes on a CPU. Choosing and editing clips keeps the big model." />
        {(ai.fast_easy_jobs ?? true) && (
          <p className="mt-1 text-[12px] text-muted">
            {fastModel ? <>Easy jobs use <span className="font-medium text-text">{fastModel}</span>.</>
              : <>No small model is installed yet: download <span className="font-medium text-text">{fastSuggestion}</span> above (about 2 GB). Until then easy jobs use your other model, without thinking.</>}
          </p>
        )}
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Time limit per answer">
          <Select value={String(ai.local_timeout_s ?? 900)} onChange={(v) => set({ local_timeout_s: Number(v) })} options={[
            { value: "300", label: "5 minutes" }, { value: "600", label: "10 minutes" }, { value: "900", label: "15 minutes (recommended on a laptop)" },
            { value: "1800", label: "30 minutes" }, { value: "3600", label: "1 hour" }]} />
        </Field>
        <Field label="Thinking length">
          <Select value={String(ai.thinking_budget_tokens ?? 2048)} onChange={(v) => set({ thinking_budget_tokens: Number(v) })} options={[
            { value: "1024", label: "Short (faster)" }, { value: "2048", label: "Normal" }, { value: "4096", label: "Long (best, slowest)" }]} />
        </Field>
      </div>
      <div>
        <p className="text-[13px] font-medium">What it did lately</p>
        {!activity && activityError ? (
          <ErrorState compact className="mt-2" title="Couldn't load what it did lately" message={activityError} onRetry={reloadActivity} />
        ) : !activity || activity.calls.length === 0 ? (
          <p className="mt-1 text-[12px] text-muted">Nothing yet. Process a video or ask something in Brain Chat.</p>
        ) : (
          <>
            <p className="mt-1 text-[12px] text-muted">
              {s?.ok} of {s?.calls} answers finished{s?.avg_seconds != null ? `, ${s.avg_seconds} s on average` : ""}.
              {s && s.timeouts > 0 && " Some ran out of time: choose a longer time limit or a smaller model."}
            </p>
            <ul className="mt-2 divide-y divide-border rounded-xl border border-border text-[12px]">
              {activity.calls.slice(0, 8).map((c, i) => (
                <li key={i} className="flex items-center justify-between gap-3 px-3 py-1.5">
                  <span>{TASK_LABELS[c.task.split(":")[0]] ?? c.task} <span className="text-faint">· {c.model}</span></span>
                  <span className={c.ok ? "text-success" : "text-warning"}>
                    {c.ok ? `done in ${c.seconds} s` : c.error === "timeout" ? "ran out of time" : `failed (${c.error ?? "error"})`}
                  </span>
                </li>
              ))}
            </ul>
          </>
        )}
      </div>
    </div>
  );
}
