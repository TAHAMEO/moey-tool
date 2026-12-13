"use client";

import clsx from "clsx";
import { Suspense, useEffect, useRef, useState } from "react";
import { AccountsSection } from "@/components/settings/AccountsSection";
import { AutomationSection, UISection } from "@/components/settings/AutomationSection";
import { BrandSection, ClipsSection } from "@/components/settings/ClipsSection";
import { DataSection } from "@/components/settings/DataSection";
import { EditorialSection } from "@/components/settings/EditorialSection";
import { VisualSection } from "@/components/settings/VisualSection";
import { LibrarySection } from "@/components/settings/LibrarySection";
import { LiveSection } from "@/components/settings/LiveSection";
import { PublishingSection } from "@/components/settings/PublishingSection";
import { SecuritySection } from "@/components/settings/SecuritySection";
import { SourcesSection } from "@/components/settings/SourcesSection";
import { QueryFromUrl, SearchField, useSettingsSearch } from "@/components/settings/SettingsSearch";
import { SettingsSection, useSettingsSaver } from "@/components/settings/shared";
import { useToast } from "@/components/toast";
import { ThisComputerRows } from "@/components/BrowserHelpers";
import { AppUpdates } from "@/components/Updates";
import { Button, ErrorState, PageHeader, Skeleton } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { useResource } from "@/lib/hooks";
import { SETTINGS_SECTIONS } from "@/lib/nav";
import type { AllSettings } from "@/lib/types";

const SECTIONS = SETTINGS_SECTIONS;

const PLATFORM_NAMES: Record<string, string> = { youtube: "YouTube", instagram: "Instagram", google_drive: "Google Drive" };

export default function SettingsPage() {
  const toast = useToast();
  const { can, me } = useAuth();
  const { data: settings, error, reload } = useResource<AllSettings>("/settings");
  const save = useSettingsSaver(reload, settings);
  const [active, setActive] = useState("publishing");
  const editable = can("admin");
  const [query, setQuery] = useState("");
  const sectionsRef = useRef<HTMLDivElement>(null);
  const found = useSettingsSearch(sectionsRef, query, settings);

  // A new search starts at the top, where its first result is.
  useEffect(() => {
    if (query.trim() && window.scrollY > 160) window.scrollTo({ top: 0 });
  }, [query]);

  // Result of an OAuth round-trip (the backend redirects here with ?connected= or ?connection_error=).
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const connected = params.get("connected");
    const failed = params.get("connection_error");
    if (connected) toast("success", `${PLATFORM_NAMES[connected] ?? connected} connected.`);
    if (failed) toast("error", failed === "access_denied" || failed === "cancelled" ? "Sign-in was cancelled." : `Could not connect: ${failed}`);
    if (connected || failed) window.history.replaceState(null, "", `/settings${window.location.hash}`);
  }, [toast]);

  // Highlight the section in view.
  useEffect(() => {
    if (!settings) return;
    const observer = new IntersectionObserver((entries) => {
      const visible = entries.filter((e) => e.isIntersecting).sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top);
      if (visible[0]) setActive(visible[0].target.id);
    }, { rootMargin: "-20% 0px -70% 0px" });
    SECTIONS.forEach((s) => { const el = document.getElementById(s.id); if (el) observer.observe(el); });
    if (window.location.hash) document.getElementById(window.location.hash.slice(1))?.scrollIntoView();
    return () => observer.disconnect();
  }, [settings]);

  if (!settings && error) {
    return (
      <div className="mx-auto max-w-6xl px-4 py-8 sm:px-6">
        <PageHeader title="Settings" />
        <ErrorState title="Couldn't load your settings" message={error} onRetry={reload} />
      </div>
    );
  }
  if (!settings) {
    return <div className="mx-auto max-w-5xl space-y-4 px-4 py-8 sm:px-6"><Skeleton className="h-10 w-48" /><Skeleton className="h-64" /><Skeleton className="h-64" /></div>;
  }
  const props = { settings, save, editable };

  return (
    <div className="mx-auto max-w-6xl px-4 py-8 sm:px-6">
      <Suspense fallback={null}><QueryFromUrl onQuery={setQuery} /></Suspense>
      <PageHeader title="Settings" description={editable ? "Changes save automatically." : "You can view settings; an admin can change them."}
        action={<SearchField value={query} onChange={setQuery} />} />
      <div className="lg:grid lg:grid-cols-[200px_1fr] lg:gap-10">
        <nav aria-label="Settings sections" className="sticky top-14 z-10 -mx-4 mb-6 flex gap-1 overflow-x-auto border-b border-border bg-bg/85 px-4 py-2 backdrop-blur-lg sm:-mx-6 sm:px-6 lg:top-8 lg:mx-0 lg:mb-0 lg:block lg:self-start lg:space-y-0.5 lg:border-0 lg:bg-transparent lg:px-0 lg:py-0 lg:backdrop-blur-none">
          {(found ? SECTIONS.filter((s) => found.sections.includes(s.id)) : SECTIONS).map((s) => (
            <a key={s.id} href={`#${s.id}`} onClick={() => setActive(s.id)}
              className={clsx("block whitespace-nowrap rounded-lg px-3 py-1.5 text-[13px] font-medium transition-colors",
                active === s.id ? "bg-primary-soft text-primary" : "text-muted hover:bg-surface-2 hover:text-text")}>
              {s.label}
            </a>
          ))}
        </nav>
        <div className="min-w-0">
        {found && found.rows === 0 && (
          <div className="rounded-2xl border border-dashed border-border bg-surface/60 px-6 py-12 text-center">
            <p className="text-[15px] font-semibold text-text">No settings mention “{query.trim()}”</p>
            <p className="mt-1 text-[13px] text-muted">Try fewer or other words, such as “captions”, “GPU” or “backup”.</p>
            <Button className="mt-4" size="sm" variant="secondary" onClick={() => setQuery("")}>Clear the search</Button>
          </div>
        )}
        <div ref={sectionsRef} className="min-w-0 space-y-10">
          <PublishingSection {...props} />
          <AccountsSection />
          <SourcesSection {...props} />
          <ClipsSection {...props} />
          <EditorialSection {...props} />
          <VisualSection {...props} />
          <BrandSection {...props} />
          <LiveSection />
          <LibrarySection />
          <AutomationSection {...props} reload={reload} />
          {!me?.local && <SecuritySection />}
          <DataSection />
          <SettingsSection id="advanced" title="Advanced">
            <AppUpdates {...props} />
            <ThisComputerRows />
            <UISection {...props} />
            {can("admin") && <Diagnostics />}
          </SettingsSection>
        </div>
        </div>
      </div>
    </div>
  );
}

type Diag = Record<string, { ok?: boolean; [key: string]: unknown }>;

function Diagnostics() {
  const [open, setOpen] = useState(false);
  const { data, error, reload } = useResource<Diag>(open ? "/diagnostics" : null);
  return (
    <div className="p-4">
      <div className="flex flex-wrap items-center gap-3">
        <button onClick={() => setOpen(!open)} className="text-[13px] font-semibold hover:text-primary">{open ? "Hide" : "Show"} system diagnostics</button>
        <a href="/api/diagnostics/report" className="text-[13px] font-medium text-primary hover:underline">Download error report</a>
      </div>
      {open && (
        <div className="mt-3 space-y-2">
          {data ? Object.entries(data).map(([key, value]) => (
            <details key={key} className="rounded-lg border border-border px-3 py-2">
              <summary className="cursor-pointer text-[13px]">
                <span className={clsx("mr-2 inline-block size-2 rounded-full", value?.ok === false ? "bg-danger" : value?.ok ? "bg-success" : "bg-faint")} />
                {key.replace(/_/g, " ")}
              </summary>
              <pre className="mt-2 overflow-x-auto text-[11px] text-muted">{JSON.stringify(value, null, 2)}</pre>
            </details>
          )) : error ? <ErrorState compact title="Couldn't load the diagnostics" message={error} onRetry={reload} /> : <Skeleton className="h-24" />}
        </div>
      )}
    </div>
  );
}
