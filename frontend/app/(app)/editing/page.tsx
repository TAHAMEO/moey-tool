"use client";

import clsx from "clsx";
import { useEffect, useState } from "react";
import { HardwareNote, HooksSection } from "@/components/settings/ClipsSection";
import { EditorialSection } from "@/components/settings/EditorialSection";
import { useSettingsSaver } from "@/components/settings/shared";
import { AnimationsSection, BackgroundSection, ColorSection, SoundSection, CaptionsSection, CutsSection, FontMotionSection, PictureSoundSection, StyleSection } from "@/components/settings/VideoEditing";
import { VisualSection } from "@/components/settings/VisualSection";
import { ErrorState, PageHeader, Skeleton } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { useResource } from "@/lib/hooks";
import type { AllSettings } from "@/lib/types";

/** 0.7.20: Video editing, its own page (above Schedule): how every Short is cut, captioned and styled. */
const SECTIONS = [
  { id: "style", label: "Editing style" }, { id: "captions", label: "Font style" }, { id: "motion", label: "Font motion" },
  { id: "background", label: "Camera and background" }, { id: "color", label: "Colour" }, { id: "animations", label: "Animations" }, { id: "sound", label: "Sound" }, { id: "picture", label: "Icons, transitions" },
  { id: "clips", label: "Clips and cuts" }, { id: "hooks", label: "Hooks and growth" },
  { id: "editorial", label: "What to clip" }, { id: "visual", label: "Split-screen and B-roll" },
];

export default function EditingPage() {
  const { can } = useAuth();
  const { data: settings, error, reload } = useResource<AllSettings>("/settings");
  const save = useSettingsSaver(reload);
  const [active, setActive] = useState("style");
  const editable = can("admin");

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
        <PageHeader title="Video editing" />
        <ErrorState title="Couldn't load your editing settings" message={error} onRetry={reload} />
      </div>
    );
  }
  if (!settings) {
    return <div className="mx-auto max-w-6xl space-y-4 px-4 py-8 sm:px-6"><Skeleton className="h-10 w-48" /><Skeleton className="h-96" /></div>;
  }
  const props = { settings, save, editable };
  return (
    <div className="mx-auto max-w-6xl px-4 py-8 sm:px-6">
      <PageHeader title="Video editing"
        description={editable ? "How every Short is cut, captioned, styled and moved. Changes save automatically." : "You can view these; an admin can change them."} />
      <div className="lg:grid lg:grid-cols-[190px_1fr] lg:gap-10">
        <nav aria-label="Video editing sections" className="sticky top-14 z-10 -mx-4 mb-6 flex gap-1 overflow-x-auto border-b border-border bg-bg/85 px-4 py-2 backdrop-blur-lg sm:-mx-6 sm:px-6 lg:top-8 lg:mx-0 lg:mb-0 lg:block lg:self-start lg:space-y-0.5 lg:border-0 lg:bg-transparent lg:px-0 lg:py-0 lg:backdrop-blur-none">
          {SECTIONS.map((s) => (
            <a key={s.id} href={`#${s.id}`} onClick={() => setActive(s.id)}
              className={clsx("block whitespace-nowrap rounded-lg px-3 py-1.5 text-[13px] font-medium transition-colors",
                active === s.id ? "bg-primary-soft text-primary" : "text-muted hover:bg-surface-2 hover:text-text")}>
              {s.label}
            </a>
          ))}
        </nav>
        <div className="min-w-0 space-y-10">
          <StyleSection {...props} />
          <CaptionsSection {...props} />
          <FontMotionSection {...props} />
          <BackgroundSection {...props} />
          <ColorSection {...props} />
          <AnimationsSection {...props} />
          <SoundSection {...props} />
          <PictureSoundSection {...props} hardwareNote={<HardwareNote on={settings.clips.use_gpu ?? true} />} />
          <CutsSection {...props} />
          <HooksSection {...props} />
          <EditorialSection {...props} />
          <VisualSection {...props} />
        </div>
      </div>
    </div>
  );
}
