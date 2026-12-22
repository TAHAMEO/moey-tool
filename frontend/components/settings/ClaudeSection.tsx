"use client";

import { CheckCircle2, Copy, KeyRound, Sparkles, Trash2 } from "lucide-react";
import { useState } from "react";
import { useToast } from "@/components/toast";
import { Button, ErrorState } from "@/components/ui";
import { api, formatDate, timeAgo } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useResource } from "@/lib/hooks";
import { Row, SettingsSection } from "./shared";

type McpSetup = {
  http_url: string;
  token: { hint: string; created_at: string | null } | null;
  last_connection: { client: string; version: string; transport: "stdio" | "http"; at: string } | null;
  /** One-click set-up (the Windows app only): Claude Desktop's config file and whether CLIPFORGE is in it. */
  claude_desktop: { found: boolean; path: string | null; installed: boolean; current: boolean; problem?: string | null } | null;
  changed?: boolean;
  stdio: { kind: "desktop" | "docker" | "server"; command: string; args: string[]; note?: string };
  claude_desktop_config: string;
  claude_code_stdio: string;
  claude_code_http: string;
  new_token?: string;
};

function Copyable({ value, block }: { value: string; block?: boolean }) {
  const toast = useToast();
  return (
    <div className="flex items-start gap-2 rounded-lg bg-surface-2 px-3 py-2">
      {block
        ? <pre className="min-w-0 flex-1 overflow-x-auto whitespace-pre text-[12px]">{value}</pre>
        : <code className="min-w-0 flex-1 break-all text-[12px]">{value}</code>}
      <button aria-label="Copy" className="shrink-0 text-muted hover:text-text"
        onClick={async () => {
          try {
            await navigator.clipboard.writeText(value);
            toast("success", "Copied.");
          } catch {
            toast("error", "Copying isn't allowed here: select the text and copy it.");
          }
        }}>
        <Copy className="size-3.5" />
      </button>
    </div>
  );
}

/** Claude (MCP): let Claude Desktop / Claude Code control CLIPFORGE (docs/MCP.md). Owner only. */
export function ClaudeSection() {
  const toast = useToast();
  const { can } = useAuth();
  const isOwner = can("owner");
  const { data, error, reload } = useResource<McpSetup>(isOwner ? "/mcp/setup" : null);
  const [fresh, setFresh] = useState<McpSetup | null>(null);
  const [busy, setBusy] = useState(false);
  if (!isOwner) return null;

  async function newToken() {
    setBusy(true);
    try {
      setFresh(await api<McpSetup>("/mcp/token", { method: "POST" }));
      reload();
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not make a token");
    } finally {
      setBusy(false);
    }
  }

  async function addToClaude(remove = false) {
    setBusy(true);
    try {
      const result = await api<McpSetup>("/mcp/claude-desktop", { method: remove ? "DELETE" : "POST" });
      reload();
      toast("success", remove ? "Removed from Claude Desktop. Restart Claude Desktop to finish."
        : result.changed === false ? "CLIPFORGE is already in Claude Desktop."
        : "Added to Claude Desktop. Now quit Claude Desktop completely (tray icon → Quit) and open it again.");
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not change Claude Desktop's settings");
    } finally {
      setBusy(false);
    }
  }

  async function removeToken() {
    setBusy(true);
    try {
      await api("/mcp/token", { method: "DELETE" });
      setFresh(null);
      reload();
      toast("success", "Access token removed: the HTTP connection is off.");
    } catch (err) {
      toast("error", err instanceof Error ? err.message : "Could not remove the token");
    } finally {
      setBusy(false);
    }
  }

  return (
    <SettingsSection id="claude" title="Claude (MCP)"
      description="Let Claude control CLIPFORGE: ask Claude Desktop or Claude Code to make Shorts from a link, check progress, edit clips or schedule posts. Publishing still follows your approval settings.">
      {error ? <Row><ErrorState compact message={error} onRetry={reload} /></Row> : !data ? null : (
        <>
          <Row className="space-y-2">
            <p className="flex items-center gap-1.5 text-[13px] font-semibold">
              {data.last_connection
                ? <><CheckCircle2 className="size-4 text-success" /> Claude is connected</>
                : "Not connected to Claude yet"}
            </p>
            <p className="text-[12px] text-muted" data-mcp-status={data.last_connection ? "connected" : "never"}>
              {data.last_connection
                ? <>Last used by <b>{data.last_connection.client}</b> {timeAgo(data.last_connection.at)} ({data.last_connection.transport === "stdio" ? "on this computer" : "over HTTP"}).</>
                : "Follow the steps below; this turns green the first time Claude talks to CLIPFORGE."}
            </p>
          </Row>
          <Row className="space-y-3">
            <p className="text-[13px] font-semibold">Claude Desktop (on this computer) — 3 steps</p>
            {data.claude_desktop ? (
              <ol className="list-decimal space-y-2 pl-5 text-[13px] text-muted">
                <li>
                  {data.claude_desktop.found ? (
                    data.claude_desktop.current ? (
                      <span className="flex flex-wrap items-center gap-2">
                        <span className="flex items-center gap-1 text-success"><CheckCircle2 className="size-4" /> CLIPFORGE is in Claude Desktop's settings.</span>
                        <Button size="sm" variant="ghost" disabled={busy} onClick={() => addToClaude(true)}>Remove</Button>
                      </span>
                    ) : (
                      <span className="flex flex-wrap items-center gap-2">
                        <Button size="sm" loading={busy} icon={<Sparkles className="size-3.5" />} onClick={() => addToClaude()}>
                          {data.claude_desktop.installed ? "Update CLIPFORGE in Claude Desktop" : "Add CLIPFORGE to Claude Desktop"}
                        </Button>
                        <span className="text-[12px]">One click — your other Claude settings are kept, and a backup is made first.</span>
                      </span>
                    )
                  ) : (
                    <span>Install Claude Desktop from <a className="font-medium text-primary hover:underline" href="https://claude.ai/download"
                      target="_blank" rel="noreferrer">claude.ai/download</a>, open it once and sign in, then come back and click <em>Add</em>.
                      <Button size="sm" variant="ghost" className="ml-2" onClick={reload}>Check again</Button></span>
                  )}
                  {data.claude_desktop.problem && <p className="mt-1 text-[12px] text-warning">{data.claude_desktop.problem}</p>}
                </li>
                <li><b>Quit</b> Claude Desktop completely — right-click its icon by the clock → <em>Quit</em> (closing the window isn't enough) — and open it again.</li>
                <li>In a new chat, click the <em>tools</em> (slider) icon: <b>clipforge</b> is listed. Try: <em>“Ask CLIPFORGE what's planned for today.”</em>{" "}
                  Claude asks once before using a tool — choose <em>Always allow</em>. Keep CLIPFORGE running while you use it.</li>
              </ol>
            ) : (
              <p className="text-[12px] text-muted">
                In Claude Desktop: <em>Settings → Developer → Edit Config</em>, put this in <code>claude_desktop_config.json</code>{" "}
                (merge it with any <code>mcpServers</code> already there), save and restart Claude Desktop. CLIPFORGE must be running.
              </p>
            )}
            <details className="text-[12px] text-muted">
              <summary className="cursor-pointer">{data.claude_desktop ? "Do it by hand instead (advanced)" : "The settings to paste"}</summary>
              <div className="mt-2 space-y-1.5">
                {data.claude_desktop?.path && <p>File: <code className="break-all">{data.claude_desktop.path}</code></p>}
                <Copyable block value={data.claude_desktop_config} />
                {data.stdio.note && <p>{data.stdio.note}</p>}
              </div>
            </details>
            <details className="text-[12px] text-muted">
              <summary className="cursor-pointer">clipforge isn't listed in Claude?</summary>
              <ul className="mt-2 list-disc space-y-1 pl-5">
                <li>Claude Desktop wasn't fully quit: quit it from the icon by the clock (or Task Manager → end “Claude”), then open it.</li>
                <li>In Claude Desktop open <em>Settings → Developer</em>: <b>clipforge</b> should say <em>running</em>. If it shows an error, click it to read why.</li>
                <li>CLIPFORGE was moved or reinstalled in another folder: click <em>Update CLIPFORGE in Claude Desktop</em> above.</li>
              </ul>
            </details>
          </Row>
          <Row className="space-y-2">
            <p className="text-[13px] font-semibold">Claude Code (on this computer)</p>
            <Copyable value={data.claude_code_stdio} />
          </Row>
          <Row className="space-y-2">
            <p className="text-[13px] font-semibold">Over HTTP, with an access token</p>
            <p className="text-[12px] text-muted">
              For Claude Code or another MCP client that can reach <code>{data.http_url}</code>. The token acts as you: keep it private.
              A new token replaces the old one.
            </p>
            {fresh?.new_token ? (
              <div className="space-y-2">
                <p className="text-[12px] font-medium text-warning">Copy it now: it is shown only once.</p>
                <Copyable value={fresh.new_token} />
                <Copyable value={fresh.claude_code_http} />
              </div>
            ) : data.token ? (
              <p className="text-[12px] text-muted">Token {data.token.hint} made {data.token.created_at ? formatDate(data.token.created_at) : ""}.</p>
            ) : (
              <p className="text-[12px] text-muted">No token yet: the HTTP connection is off.</p>
            )}
            <div className="flex flex-wrap gap-2">
              <Button size="sm" variant="secondary" loading={busy} icon={<KeyRound className="size-3.5" />} onClick={newToken}>
                {data.token ? "Make a new token" : "Make an access token"}
              </Button>
              {data.token && (
                <Button size="sm" variant="secondary" disabled={busy} icon={<Trash2 className="size-3.5" />} onClick={removeToken}>
                  Remove token
                </Button>
              )}
            </div>
          </Row>
        </>
      )}
    </SettingsSection>
  );
}
