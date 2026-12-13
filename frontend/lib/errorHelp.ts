/**
 * "What to do" for an error (0.8): plain steps and, where it helps, one button that goes there.
 *
 * API errors carry a code (`{"error": {"code", "message"}}`). api() notes the code of each error it
 * throws (rememberError), so an error toast that was only handed the message still finds its help:
 * no call site has to change. Failed jobs bring their own `fix` from the server (the same advice as
 * "What happened today").
 */
export type HelpAction = { label: string; href?: string; reload?: boolean };
export type ErrorHelp = { steps: string; action?: HelpAction };

const ADMIN = "Only an admin can do this. Ask the owner to give you the admin role (Settings → Account & security).";
const AI = { label: "Open AI Connections", href: "/connections" };

const HELP: Record<string, ErrorHelp> = {
  network: {
    steps: "CLIPFORGE isn't answering. Open it again from the Start menu (or its desktop icon) and wait for the "
      + "“Starting…” window to close. If it is already open, quit it from the tray icon and open it again.",
    action: { label: "Try again", reload: true },
  },
  csrf: { steps: "This page is older than your session. Reload it, then do it again.", action: { label: "Reload", reload: true } },
  not_authenticated: { steps: "Your session ended. Sign in again, then do it again.", action: { label: "Sign in", href: "/login" } },
  forbidden: { steps: ADMIN },
  not_this_computer: {
    steps: "CLIPFORGE only answers pages opened on this PC. Open it from the Start menu here, not from a saved "
      + "link or another device.",
  },
  disk_space: {
    steps: "Free some disk space: delete videos you no longer need in My Videos, empty the Recycle Bin, or move "
      + "big files off this drive. CLIPFORGE needs a few GB free while it works.",
    action: { label: "Open My Videos", href: "/videos" },
  },
  too_large: { steps: "The file is bigger than CLIPFORGE accepts. Trim it, or export it at a lower size, then try again." },
  chunk_too_large: { steps: "The upload was cut off. Reload the page and upload the file again.", action: { label: "Reload", reload: true } },
  not_configured: {
    steps: "This needs setting up first. Settings → Accounts shows what is missing and walks you through it.",
    action: { label: "Open Accounts", href: "/settings#connections" },
  },
  no_provider: { steps: "Connect an AI model first. A local one on this PC is free and keeps everything private.", action: AI },
  no_model: { steps: "Connect an AI model first. A local one on this PC is free and keeps everything private.", action: AI },
  api_key: { steps: "This AI service needs its API key. Add or check it in AI Connections.", action: AI },
  not_running: {
    steps: "Ollama isn't running on this PC. Open Ollama (from the Start menu), wait a few seconds, then try again.",
    action: AI,
  },
  busy: { steps: "Something else is using it right now. Let that finish (Running work in the menu shows it), then try again." },
  secrets: {
    steps: "CLIPFORGE can't find its encryption key, so it can't store passwords or keys. Restart it; if this "
      + "stays, download an error report and send it to the CLIPFORGE team.",
    action: { label: "Download error report", href: "/api/diagnostics/report" },
  },
  internal: {
    steps: "Something went wrong inside CLIPFORGE (it was written to its log). Try again; if it happens again, "
      + "download an error report and send it to the CLIPFORGE team.",
    action: { label: "Download error report", href: "/api/diagnostics/report" },
  },
  backup: {
    steps: "The backup couldn't be written. Check there is free disk space, then try again.",
    action: { label: "Open My Videos", href: "/videos" },
  },
  open_failed: { steps: "Windows couldn't open the folder. The video's page has a download button (MP4, SRT, …) under each Short." },
  platform: {
    steps: "The platform refused (its reason is above). Try again in a while; if it keeps failing, press Test on "
      + "the account in Settings → Accounts.",
    action: { label: "Open Accounts", href: "/settings#connections" },
  },
};

/** Known code -> help. */
export function helpForCode(code?: string | null): ErrorHelp | null {
  return (code && HELP[code]) || null;
}

const recent = new Map<string, string>();

/** api() calls this for every error it throws: the message then leads back to its code. */
export function rememberError(code: string, message: string) {
  if (!HELP[code]) return;
  recent.delete(message);
  recent.set(message, code);
  if (recent.size > 40) recent.delete(recent.keys().next().value as string);
}

/** Help for an error object (an ApiError or anything with a `code`) or for a message api() threw. */
export function helpFor(error: unknown): ErrorHelp | null {
  if (error && typeof error === "object" && typeof (error as { code?: unknown }).code === "string") {
    const found = helpForCode((error as { code: string }).code);
    if (found) return found;
  }
  const message = typeof error === "string" ? error : error instanceof Error ? error.message : null;
  return message ? helpForCode(recent.get(message)) : null;
}
