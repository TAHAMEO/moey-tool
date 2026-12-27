"use client";

import Link from "next/link";
import { HardwareNote, HooksSection } from "@/components/settings/ClipsSection";
import { DecorationSection, MemesSection, MomentsSection, ScenesSection, SwapSection } from "@/components/settings/EffectsSections";
import { EditorialSection } from "@/components/settings/EditorialSection";
import { SectionTabs, useSectionTab, type SettingsTab } from "@/components/settings/SectionTabs";
import { AutoCard } from "@/components/settings/AutoCard";
import { SectionAuto, useSettingsSaver, type AutoMap } from "@/components/settings/shared";
import { AnimationsSection, BackgroundSection, ColorSection, SoundSection, CaptionsSection, CutsSection, FontMotionSection, PictureSoundSection, StyleSection } from "@/components/settings/VideoEditing";
import { WordsSection } from "@/components/settings/WordsSection";
import { VisualSection } from "@/components/settings/VisualSection";
import { ErrorState, PageHeader, Skeleton } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { useResource } from "@/lib/hooks";
import type { AllSettings } from "@/lib/types";

/** Video editing: how every Short is cut, captioned and styled. 0.8.0: six tabs instead of twelve sections in one page. */
const TABS: SettingsTab[] = [
  { value: "look", label: "Style and captions", sections: ["style", "captions", "motion", "words"] },
  { value: "scene", label: "Picture", sections: ["background", "swap", "decoration", "color", "visual"] },
  { value: "effects", label: "Animations and sound", sections: ["animations", "scenes", "sound", "picture"] },
  { value: "memes", label: "Memes", sections: ["memes", "moments"] },
  { value: "cuts", label: "Clips and cuts", sections: ["clips", "editorial"] },
  { value: "growth", label: "Hooks and growth", sections: ["hooks"] },
];

export default function EditingPage() {
  const { can } = useAuth();
  const { data: settings, error, reload } = useResource<AllSettings>("/settings");
  const save = useSettingsSaver(reload);
  const [tab, setTab] = useSectionTab(TABS, Boolean(settings));
  const editable = can("admin");
  const { data: autoMap } = useResource<AutoMap>("/settings/auto");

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
  const auto = settings.clips.full_auto ?? false;
  // With everything on Auto the page shows what is used: Auto everywhere, not the choices resting underneath.
  const shown = auto && autoMap ? { ...settings, clips: { ...settings.clips, ...Object.assign({}, ...Object.values(autoMap)) } } : settings;
  const props = { settings: shown, save, editable };
  return (
    <div className="mx-auto max-w-6xl px-4 py-8 sm:px-6">
      <PageHeader title="Video editing"
        description={editable ? "How every Short is cut, captioned, styled and moved. Changes save automatically." : "You can view these; an admin can change them."} />
      <AutoCard on={auto} disabled={!editable} onChange={(v) => void save("clips", { full_auto: v })} />
      <Link href="/templates" className="mb-4 flex items-center justify-between gap-3 rounded-2xl border border-border bg-surface px-4 py-3 text-[13px] transition-colors hover:border-primary/40">
        <span className="text-muted">{shown.clips.template
          ? <>A <span className="font-medium text-text">template</span> is on: it decides the look; these settings fill in the rest.</>
          : <>In a hurry? A <span className="font-medium text-text">template</span> sets all of this in one click.</>}</span>
        <span className="shrink-0 font-medium text-primary">Open Templates</span>
      </Link>
      <SectionTabs tabs={TABS} value={tab} onChange={setTab} />
      <SectionAuto.Provider value={autoMap ? { map: autoMap, clips: shown.clips, editable, set: (patch) => void save("clips", patch) } : null}>
      <div className="space-y-10">
        {tab === "look" && <><StyleSection {...props} /><CaptionsSection {...props} /><FontMotionSection {...props} /><WordsSection {...props} /></>}
        {tab === "scene" && <><BackgroundSection {...props} /><SwapSection {...props} /><DecorationSection {...props} /><ColorSection {...props} /><VisualSection {...props} /></>}
        {tab === "effects" && (
          <><AnimationsSection {...props} /><ScenesSection {...props} /><SoundSection {...props} /><PictureSoundSection {...props} hardwareNote={<HardwareNote on={settings.clips.use_gpu ?? true} />} /></>
        )}
        {tab === "memes" && <><MemesSection {...props} /><MomentsSection {...props} /></>}
        {tab === "cuts" && <><CutsSection {...props} /><EditorialSection {...props} /></>}
        {tab === "growth" && <HooksSection {...props} />}
      </div>
      </SectionAuto.Provider>
    </div>
  );
}
