"use client";

import clsx from "clsx";
import { CheckCircle2, Info, XCircle } from "lucide-react";
import { createContext, useCallback, useContext, useState, type ReactNode } from "react";

type Toast = { id: number; tone: "success" | "error" | "info"; message: string };

const ToastContext = createContext<(tone: Toast["tone"], message: string) => void>(() => {});

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const push = useCallback((tone: Toast["tone"], message: string) => {
    const id = Date.now() + Math.random();
    setToasts((current) => [...current, { id, tone, message }]);
    setTimeout(() => setToasts((current) => current.filter((t) => t.id !== id)), 4500);
  }, []);
  return (
    <ToastContext.Provider value={push}>
      {children}
      <div className="pointer-events-none fixed bottom-4 right-4 z-[60] flex w-[min(92vw,380px)] flex-col gap-2" aria-live="polite">
        {toasts.map((toast) => (
          <div
            key={toast.id}
            className="animate-fade-up pointer-events-auto flex items-start gap-3 rounded-2xl border border-border bg-surface/95 px-3.5 py-3 text-sm shadow-pop backdrop-blur"
          >
            <span className={clsx("flex size-6 shrink-0 items-center justify-center rounded-full",
              toast.tone === "success" && "bg-success-soft text-success",
              toast.tone === "error" && "bg-danger-soft text-danger",
              toast.tone === "info" && "bg-info-soft text-info")} aria-hidden>
              {toast.tone === "success" && <CheckCircle2 className="size-4" />}
              {toast.tone === "error" && <XCircle className="size-4" />}
              {toast.tone === "info" && <Info className="size-4" />}
            </span>
            <span className="pt-0.5 text-text">{toast.message}</span>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast() {
  return useContext(ToastContext);
}
