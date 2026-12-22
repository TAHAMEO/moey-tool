"use client";

import { useEffect, useState } from "react";
import { Tabs } from "@/components/ui";

export type SettingsTab = { value: string; label: string; sections: string[] };

/** 0.8.0: long settings pages show one tab at a time. Links to a section (/settings#connections) open its tab and scroll there. */
export function useSectionTab(tabs: SettingsTab[], ready: boolean): [string, (value: string) => void] {
  const [tab, setTab] = useState(tabs[0].value);
  useEffect(() => {
    if (!ready) return;
    const open = () => {
      const wanted = window.location.hash.slice(1);
      const found = tabs.find((t) => t.value === wanted || t.sections.includes(wanted));
      if (!found) return;
      setTab(found.value);
      window.setTimeout(() => document.getElementById(wanted)?.scrollIntoView(), 60); // after the tab is drawn
    };
    open();
    window.addEventListener("hashchange", open);
    return () => window.removeEventListener("hashchange", open);
  }, [tabs, ready]);
  const choose = (value: string) => {
    setTab(value);
    window.history.replaceState(null, "", `#${value}`);
  };
  return [tab, choose];
}

export function SectionTabs({ tabs, value, onChange }: { tabs: SettingsTab[]; value: string; onChange: (value: string) => void }) {
  return (
    <div className="sticky top-14 z-10 -mx-4 mb-6 overflow-x-auto bg-bg/90 px-4 py-2 backdrop-blur-lg sm:-mx-6 sm:px-6 lg:top-0">
      <Tabs value={value} onChange={onChange} tabs={tabs.map(({ value: v, label }) => ({ value: v, label }))} />
    </div>
  );
}
