"use client";

import clsx from "clsx";
import { useEffect, useId, useRef, type ReactNode } from "react";
import { Button } from "@/components/ui";

/**
 * A small "are you sure?" beside the button that opened it, for actions that stop or replace work.
 * Esc, the safe button or a click outside closes it; the safe button has the focus, so Enter never
 * stops anything by accident. Put it inside a `relative` element next to its button.
 */
export function ConfirmPopover({
  open, onClose, title, detail, confirmLabel, cancelLabel = "Cancel", onConfirm, busy, children, align = "right", className,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  detail?: ReactNode;
  confirmLabel: string;
  cancelLabel?: string;
  onConfirm: () => void;
  busy?: boolean;
  children?: ReactNode;
  align?: "left" | "right" | "stretch";
  /** Width and placement in a narrow place (the sidebar's Running work). */
  className?: string;
}) {
  const panel = useRef<HTMLDivElement>(null);
  const titleId = useId();
  useEffect(() => {
    if (!open) return;
    panel.current?.querySelector<HTMLButtonElement>("[data-autofocus]")?.focus();
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.stopPropagation();
        onClose();
      }
    };
    const onDown = (event: MouseEvent) => {
      if (panel.current && !panel.current.contains(event.target as Node)) onClose();
    };
    window.addEventListener("keydown", onKey);
    window.addEventListener("mousedown", onDown);
    return () => {
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("mousedown", onDown);
    };
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div ref={panel} role="alertdialog" aria-labelledby={titleId}
      className={clsx("animate-fade-up absolute top-full z-30 mt-1.5 rounded-xl border border-border bg-surface p-3 text-left shadow-pop",
        align === "stretch" ? "inset-x-0" : align === "right" ? "right-0 w-72" : "left-0 w-72", className)}>
      <p id={titleId} className="text-[13px] font-semibold text-text">{title}</p>
      {detail && <p className="mt-0.5 text-[12px] text-muted">{detail}</p>}
      {children && <div className="mt-2 text-[12px] text-text">{children}</div>}
      <div className="mt-3 flex justify-end gap-2">
        <Button size="sm" variant="secondary" data-autofocus onClick={onClose}>{cancelLabel}</Button>
        <Button size="sm" variant="danger" loading={busy} onClick={onConfirm}>{confirmLabel}</Button>
      </div>
    </div>
  );
}
