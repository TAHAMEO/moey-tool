"use client";

import clsx from "clsx";
import { Loader2, X } from "lucide-react";
import Link from "next/link";
import { type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode, type TextareaHTMLAttributes, useEffect } from "react";
import { createPortal } from "react-dom";

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "secondary" | "ghost" | "danger";
  size?: "sm" | "md" | "lg";
  loading?: boolean;
  icon?: ReactNode;
};

function buttonClasses(variant: NonNullable<ButtonProps["variant"]>, size: NonNullable<ButtonProps["size"]>, className?: string) {
  return clsx(
    "inline-flex select-none items-center justify-center gap-2 font-medium transition-[background-color,border-color,box-shadow,filter,transform] duration-150 active:translate-y-px disabled:cursor-not-allowed disabled:opacity-50 disabled:active:translate-y-0",
    size === "sm" && "h-8 rounded-lg px-3 text-[13px]",
    size === "md" && "h-10 rounded-xl px-4 text-sm",
    size === "lg" && "h-12 rounded-xl px-5 text-[15px]",
    variant === "primary" && "bg-brand text-white shadow-glow hover:brightness-110",
    variant === "secondary" && "border border-border bg-surface text-text shadow-xs hover:border-primary/40 hover:bg-surface-2/60",
    variant === "ghost" && "text-muted hover:bg-surface-2 hover:text-text",
    variant === "danger" && "bg-danger text-white shadow-[0_10px_24px_-12px_var(--danger)] hover:brightness-110",
    className,
  );
}

export function Button({ variant = "primary", size = "md", loading, icon, className, children, disabled, ...rest }: ButtonProps) {
  return (
    <button
      {...rest}
      disabled={disabled || loading}
      className={buttonClasses(variant, size, className)}
    >
      {loading ? <Loader2 className="size-4 animate-spin" aria-hidden /> : icon}
      {children}
    </button>
  );
}

/** A link that looks like a button (a <button> inside a link is not valid HTML). */
export function LinkButton({ href, variant = "primary", size = "md", icon, className, children, onClick, external }: {
  href: string; variant?: ButtonProps["variant"]; size?: ButtonProps["size"]; icon?: ReactNode; className?: string;
  children: ReactNode; onClick?: (event: React.MouseEvent<HTMLAnchorElement>) => void; external?: boolean;
}) {
  const classes = buttonClasses(variant ?? "primary", size ?? "md", className);
  if (external) {
    return <a href={href} target="_blank" rel="noreferrer" className={classes} onClick={onClick}>{icon}{children}</a>;
  }
  return <Link href={href} className={classes} onClick={onClick}>{icon}{children}</Link>;
}

export function Card({ className, children, ...rest }: { className?: string; children: ReactNode } & React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div {...rest} className={clsx("rounded-2xl border border-border bg-surface shadow-card", className)}>
      {children}
    </div>
  );
}

export function SectionHeader({ title, description, action }: { title: string; description?: string; action?: ReactNode }) {
  return (
    <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h2 className="text-base font-semibold tracking-tight text-text">{title}</h2>
        {description && <p className="mt-0.5 text-[13px] text-muted">{description}</p>}
      </div>
      {action}
    </div>
  );
}

export function PageHeader({ title, description, action }: { title: string; description?: string; action?: ReactNode }) {
  return (
    <div className="mb-8 flex flex-wrap items-end justify-between gap-4">
      <div className="min-w-0">
        <div className="mb-3 h-1 w-10 rounded-full bg-brand" aria-hidden />
        <h1 className="text-[26px] font-semibold tracking-[-0.02em] text-text sm:text-[30px]">{title}</h1>
        {description && <p className="mt-1.5 max-w-2xl text-[15px] leading-relaxed text-muted">{description}</p>}
      </div>
      {action}
    </div>
  );
}

const FIELD =
  "w-full rounded-xl border border-border bg-surface text-sm text-text shadow-xs transition-[border-color,box-shadow] placeholder:text-faint hover:border-faint/50 focus:border-primary/60 focus:outline-none focus:ring-4 focus:ring-primary/15";

export function Input({ className, ...rest }: InputHTMLAttributes<HTMLInputElement>) {
  return <input {...rest} className={clsx("h-10 px-3.5", FIELD, className)} />;
}

export function Textarea({ className, ...rest }: TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return <textarea {...rest} className={clsx("px-3.5 py-2.5", FIELD, className)} />;
}

export function Label({ children, hint }: { children: ReactNode; hint?: string }) {
  return (
    <label className="mb-1.5 block text-[13px] font-medium text-text">
      {children}
      {hint && <span className="ml-1.5 font-normal text-faint">{hint}</span>}
    </label>
  );
}

export function Select({ value, onChange, options, className }: {
  value: string;
  onChange: (value: string) => void;
  options: { value: string; label: string }[];
  className?: string;
}) {
  return (
    <select
      value={value}
      onChange={(event) => onChange(event.target.value)}
      className={clsx("select-chevron h-10 cursor-pointer appearance-none pl-3.5 pr-9", FIELD, className)}
    >
      {options.map((option) => (
        <option key={option.value} value={option.value}>
          {option.label}
        </option>
      ))}
    </select>
  );
}

export function Toggle({ checked, onChange, label, description, disabled }: {
  checked: boolean;
  onChange: (value: boolean) => void;
  label: string;
  description?: string;
  disabled?: boolean;
}) {
  return (
    <label className={clsx("flex cursor-pointer items-start justify-between gap-4 py-2", disabled && "opacity-50")}>
      <span>
        <span className="block text-sm font-medium text-text">{label}</span>
        {description && <span className="mt-0.5 block text-[13px] text-muted">{description}</span>}
      </span>
      <button
        type="button"
        role="switch"
        aria-checked={checked}
        aria-label={label}
        disabled={disabled}
        onClick={() => onChange(!checked)}
        className={clsx("relative mt-0.5 h-6 w-11 shrink-0 rounded-full transition-[background-color,box-shadow] duration-200",
          checked ? "bg-brand shadow-[0_4px_14px_-4px_rgba(124,58,237,0.65)]" : "bg-border")}
      >
        <span className={clsx("absolute top-0.5 size-5 rounded-full bg-white shadow-sm ring-1 ring-black/5 transition-[left] duration-200",
          checked ? "left-[22px]" : "left-0.5")} />
      </button>
    </label>
  );
}

export function ProgressBar({ value, tone = "primary" }: { value: number; tone?: "primary" | "success" | "danger" | "warning" }) {
  return (
    <div className="h-1.5 w-full overflow-hidden rounded-full bg-border/60" role="progressbar" aria-valuenow={Math.round(value * 100)}>
      <div
        className={clsx(
          "h-full rounded-full transition-[width] duration-500",
          tone === "primary" && "bg-brand",
          tone === "success" && "bg-success",
          tone === "danger" && "bg-danger",
          tone === "warning" && "bg-warning",
        )}
        style={{ width: `${Math.max(3, Math.min(100, value * 100))}%` }}
      />
    </div>
  );
}

export function Spinner({ className }: { className?: string }) {
  return <Loader2 className={clsx("size-4 animate-spin text-muted", className)} aria-label="Loading" />;
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={clsx("skeleton", className)} />;
}

export function EmptyState({ icon, title, description, action }: { icon: ReactNode; title: string; description?: string; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center rounded-2xl border border-dashed border-border bg-surface/60 px-6 py-14 text-center">
      <div className="mb-4 flex size-12 items-center justify-center rounded-2xl bg-brand text-white shadow-glow">{icon}</div>
      <p className="text-[15px] font-semibold text-text">{title}</p>
      {description && <p className="mt-1 max-w-sm text-[13px] leading-relaxed text-muted">{description}</p>}
      {action && <div className="mt-5">{action}</div>}
    </div>
  );
}

export function Modal({ open, onClose, title, children, footer, wide }: {
  open: boolean;
  onClose: () => void;
  title: string;
  children: ReactNode;
  footer?: ReactNode;
  wide?: boolean;
}) {
  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => event.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);
  if (!open || typeof document === "undefined") return null;
  // Rendered at the end of <body>: an animated (transformed) ancestor would otherwise trap the
  // fixed-position overlay inside it and let later page content paint over the dialog.
  return createPortal(
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-[#07070e]/55 p-0 backdrop-blur-[3px] sm:items-center sm:p-4" onClick={onClose}>
      <div
        role="dialog"
        aria-modal="true"
        aria-label={title}
        className={clsx("animate-fade-up max-h-[90vh] w-full overflow-y-auto rounded-t-3xl border border-border bg-surface shadow-pop sm:rounded-2xl",
          wide ? "sm:max-w-2xl" : "sm:max-w-lg")}
        onClick={(event) => event.stopPropagation()}
      >
        <div className="flex items-center justify-between gap-3 border-b border-border px-5 py-4">
          <h3 className="text-base font-semibold tracking-tight">{title}</h3>
          <button onClick={onClose} className="rounded-lg p-1.5 text-muted transition-colors hover:bg-surface-2 hover:text-text" aria-label="Close">
            <X className="size-4" />
          </button>
        </div>
        <div className="px-5 py-4">{children}</div>
        {footer && <div className="flex flex-wrap justify-end gap-2 border-t border-border bg-surface-2/50 px-5 py-3">{footer}</div>}
      </div>
    </div>
  , document.body);
}

export function Tabs<T extends string>({ value, onChange, tabs }: { value: T; onChange: (value: T) => void; tabs: { value: T; label: string; count?: number }[] }) {
  return (
    <div className="mb-5 flex w-fit max-w-full gap-1 overflow-x-auto rounded-xl border border-border bg-surface-2/70 p-1" role="tablist">
      {tabs.map((tab) => (
        <button
          key={tab.value}
          role="tab"
          aria-selected={tab.value === value}
          onClick={() => onChange(tab.value)}
          className={clsx(
            "whitespace-nowrap rounded-lg px-3.5 py-1.5 text-[13px] font-medium transition-[background-color,color,box-shadow]",
            tab.value === value ? "bg-surface text-text shadow-card" : "text-muted hover:text-text",
          )}
        >
          {tab.label}
          {tab.count !== undefined && (
            <span className={clsx("ml-1.5 rounded-full px-1.5 py-px text-[11px] tabular-nums",
              tab.value === value ? "bg-primary-soft text-primary" : "bg-border/60 text-muted")}>{tab.count}</span>
          )}
        </button>
      ))}
    </div>
  );
}

export function Stat({ label, value, hint, icon }: { label: string; value: ReactNode; hint?: ReactNode; icon?: ReactNode }) {
  return (
    <Card className="p-4">
      <div className="flex items-center justify-between gap-2 text-[13px] font-medium text-muted">
        {label}
        {icon && <span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-primary-soft text-primary">{icon}</span>}
      </div>
      <div className="mt-2 text-[28px] font-semibold leading-tight tracking-tight tabular-nums">{value}</div>
      {hint && <div className="mt-1 text-[12px] text-muted">{hint}</div>}
    </Card>
  );
}
