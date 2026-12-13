"use client";

import clsx from "clsx";
import { CheckCircle2, Info, Loader2, Undo2, X, XCircle } from "lucide-react";
import Link from "next/link";
import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { helpFor, type ErrorHelp } from "@/lib/errorHelp";

type Tone = "success" | "error" | "info";

export type ToastOptions = {
  /** Puts the change back. The toast offers *Undo* (0.8: every change toast that can be undone). */
  undo?: () => unknown;
  /** One more button, such as "Open". */
  action?: { label: string; run?: () => unknown; href?: string };
  /** "What to do" for an error; found by itself for errors the API answered with. */
  help?: ErrorHelp | null;
};

type Toast = { id: number; tone: Tone; message: string } & ToastOptions;
type Push = (tone: Tone, message: string, options?: ToastOptions) => void;

const ToastContext = createContext<Push>(() => {});

/** How long a toast stays: longer when it has something to press; hovering or focusing it holds it. */
const PLAIN_MS = 4500;
const ACTION_MS = 9000;

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const dismiss = useCallback((id: number) => setToasts((current) => current.filter((t) => t.id !== id)), []);
  const push = useCallback<Push>((tone, message, options = {}) => {
    const id = Date.now() + Math.random();
    const help = options.help === undefined && tone === "error" ? helpFor(message) : options.help;
    setToasts((current) => [...current.slice(-4), { id, tone, message, ...options, help }]);
  }, []);
  return (
    <ToastContext.Provider value={push}>
      {children}
      <div className="pointer-events-none fixed bottom-4 right-4 z-[60] flex w-[min(92vw,400px)] flex-col gap-2" aria-live="polite">
        {toasts.map((toast) => <ToastItem key={toast.id} toast={toast} onClose={() => dismiss(toast.id)} push={push} />)}
      </div>
    </ToastContext.Provider>
  );
}

function ToastItem({ toast, onClose, push }: { toast: Toast; onClose: () => void; push: Push }) {
  const [open, setOpen] = useState(false);
  const [undoing, setUndoing] = useState(false);
  const held = useRef(false);
  const left = useRef(toast.undo || toast.action || toast.help ? ACTION_MS : PLAIN_MS);
  const since = useRef(Date.now());
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  // The latest close, so another toast coming or going doesn't start this one's time again.
  const close = useRef(onClose);
  useEffect(() => {
    close.current = onClose;
  });

  const start = useCallback(() => {
    if (timer.current) clearTimeout(timer.current);
    since.current = Date.now();
    timer.current = setTimeout(() => close.current(), left.current);
  }, []);
  const hold = () => {
    if (held.current) return;
    held.current = true;
    if (timer.current) clearTimeout(timer.current);
    left.current = Math.max(1500, left.current - (Date.now() - since.current));
  };
  const release = () => {
    if (!held.current || open) return;
    held.current = false;
    start();
  };
  useEffect(() => {
    start();
    return () => {
      if (timer.current) clearTimeout(timer.current);
    };
  }, [start]);

  async function undo() {
    if (!toast.undo || undoing) return;
    setUndoing(true);
    try {
      await toast.undo();
      onClose();
      push("info", "Undone.");
    } catch (err) {
      onClose();
      push("error", err instanceof Error ? `Couldn't undo: ${err.message}` : "Couldn't undo that");
    }
  }

  const help = toast.help;
  const button = "rounded-lg px-2 py-1 text-[12.5px] font-semibold transition-colors";
  return (
    <div role={toast.tone === "error" ? "alert" : "status"}
      onMouseEnter={hold} onMouseLeave={release} onFocus={hold} onBlur={release}
      className="animate-fade-up pointer-events-auto rounded-2xl border border-border bg-surface/95 px-3.5 py-3 text-sm shadow-pop backdrop-blur">
      <div className="flex items-start gap-3">
        <span className={clsx("flex size-6 shrink-0 items-center justify-center rounded-full",
          toast.tone === "success" && "bg-success-soft text-success",
          toast.tone === "error" && "bg-danger-soft text-danger",
          toast.tone === "info" && "bg-info-soft text-info")} aria-hidden>
          {toast.tone === "success" && <CheckCircle2 className="size-4" />}
          {toast.tone === "error" && <XCircle className="size-4" />}
          {toast.tone === "info" && <Info className="size-4" />}
        </span>
        <span className="min-w-0 flex-1 pt-0.5 text-text">{toast.message}</span>
        {(toast.undo || toast.action || help) && (
          <button onClick={onClose} aria-label="Close" className="-mr-1 rounded-md p-1 text-faint transition-colors hover:bg-surface-2 hover:text-text">
            <X className="size-3.5" />
          </button>
        )}
      </div>
      {open && help && (
        <p className="mt-2 rounded-xl bg-surface-2 px-3 py-2 text-[12.5px] leading-relaxed text-text">{help.steps}</p>
      )}
      {(toast.undo || toast.action || help) && (
        <div className="mt-2 flex flex-wrap items-center justify-end gap-1.5">
          {help && !open && (
            <button onClick={() => { hold(); setOpen(true); }} className={clsx(button, "text-primary hover:bg-primary-soft")}>
              What to do
            </button>
          )}
          {help?.action && open && (help.action.reload ? (
            <button onClick={() => window.location.reload()} className={clsx(button, "bg-primary-soft text-primary hover:brightness-105")}>
              {help.action.label}
            </button>
          ) : help.action.href?.startsWith("/api/") ? (
            <a href={help.action.href} className={clsx(button, "bg-primary-soft text-primary hover:brightness-105")}>{help.action.label}</a>
          ) : help.action.href ? (
            <Link href={help.action.href} onClick={onClose} className={clsx(button, "bg-primary-soft text-primary hover:brightness-105")}>
              {help.action.label}
            </Link>
          ) : null)}
          {toast.action && (toast.action.href ? (
            <Link href={toast.action.href} onClick={onClose} className={clsx(button, "text-primary hover:bg-primary-soft")}>{toast.action.label}</Link>
          ) : (
            <button onClick={() => { void toast.action?.run?.(); onClose(); }} className={clsx(button, "text-primary hover:bg-primary-soft")}>
              {toast.action.label}
            </button>
          ))}
          {toast.undo && (
            <button onClick={undo} disabled={undoing} className={clsx(button, "inline-flex items-center gap-1 text-primary hover:bg-primary-soft disabled:opacity-60")}>
              {undoing ? <Loader2 className="size-3.5 animate-spin" aria-hidden /> : <Undo2 className="size-3.5" aria-hidden />}
              Undo
            </button>
          )}
        </div>
      )}
    </div>
  );
}

export function useToast() {
  return useContext(ToastContext);
}
