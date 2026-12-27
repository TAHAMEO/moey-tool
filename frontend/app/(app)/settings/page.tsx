"use client";

import clsx from "clsx";
import { useState } from "react";
import { AccountsSection } from "@/components/settings/AccountsSection";
import { AssistantSection, PhoneSection } from "@/components/settings/AssistantSection";
import { AutomationSection, UISection } from "@/components/settings/AutomationSection";
import { AdvertsRan, ClientLooks } from "@/components/settings/ClientLooks";
import { ClaudeSection } from "@/components/settings/ClaudeSection";
import { BrandSection } from "@/components/settings/ClipsSection";
import { DataSection } from "@/components/settings/DataSection";
import { LibrarySection } from "@/components/settings/LibrarySection";
import { LiveSection } from "@/components/settings/LiveSection";
import { PublishingSection } from "@/components/settings/PublishingSection";
import { SectionTabs, useSectionTab, type SettingsTab } from "@/components/settings/SectionTabs";
import { SecuritySection } from "@/components/settings/SecuritySection";
import { ShareSection } from "@/components/settings/ShareSection";
import { SourcesSection } from "@/components/settings/SourcesSection";
import { SettingsSection, useSettingsSaver } from "@/components/settings/shared";
import { StorageSection } from "@/components/settings/StorageSection";
import { useToast } from "@/components/toast";
import { ErrorState, PageHeader, Skeleton } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { useResource } from "@/lib/hooks";
import type { AllSettings } from "@/lib/types";

/** 0.8.0: four tabs, one at a time; each section keeps its rarely-changed settings under "Advanced settings". */
const TABS: SettingsTab[] = [
  { value: "posting", label: "Publishing", sections: ["publishing", "connections", "brand", "clients", "adverts"] },
  { value: "assistant", label: "Assistant and phone", sections: ["assistant", "phone"] },
  { value: "media", label: "Videos and media", sections: ["sources", "library", "live"] },
  { value: "safety", label: "Storage and safety", sections: ["storage", "automation", "security", "data"] },
  { value: "devices", label: "Other PCs and apps", sections: ["share", "claude", "advanced"] },
];

export default function SettingsPage() {
  const toast = useToast();
  const { can, me } = useAuth();
  const { data: settings, error, reload } = useResource<AllSettings>("/settings");
  const save = useSettingsSaver(reload);
  const [tab, setTab] = useSectionTab(TABS, Boolean(settings));
  const editable = can("admin");

  // Result of an OAuth round-trip (the backend redirects here with ?connected= or ?connection_error=).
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
      <PageHeader title="Settings" description={editable ? "Changes save automatically." : "You can view settings; an admin can change them."} />
      <SectionTabs tabs={TABS} value={tab} onChange={setTab} />
      <div className="space-y-10">
        {tab === "posting" && <><PublishingSection {...props} /><AccountsSection /><BrandSection {...props} /><ClientLooks {...props} /><AdvertsRan /></>}
        {tab === "assistant" && <><AssistantSection {...props} /><PhoneSection {...props} /></>}
        {tab === "media" && <><SourcesSection {...props} /><LibrarySection /><LiveSection /></>}
        {tab === "safety" && <>{can("admin") && <StorageSection />}<AutomationSection {...props} reload={reload} />{!me?.local && <SecuritySection />}<DataSection /></>}
        {tab === "devices" && (
          <>
            {me?.local && can("admin") && <ShareSection />}
            <ClaudeSection />
            <SettingsSection id="advanced" title="Advanced">
              <UISection {...props} />
              {can("admin") && <Diagnostics />}
            </SettingsSection>
          </>
        )}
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
