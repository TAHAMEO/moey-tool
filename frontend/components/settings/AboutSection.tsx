"use client";

import { Sparkles } from "lucide-react";
import { ErrorState, Skeleton } from "@/components/ui";
import { useResource } from "@/lib/hooks";
import { Row, SettingsSection } from "./shared";

type About = { name: string; version: string; creators: string[]; description: string; computer: string; python: string };

/** Settings → About: what this is, which version, and who made it. */
export function AboutSection() {
  const { data, error, reload } = useResource<About>("/about");
  return (
    <SettingsSection id="about" title="About">
      <Row>
        {!data && error ? <ErrorState compact title="Couldn't load the version details" message={error} onRetry={reload} />
          : !data ? <Skeleton className="h-20" /> : (
          <div className="flex flex-wrap items-start gap-4">
            <div className="flex size-12 shrink-0 items-center justify-center rounded-2xl bg-brand text-white shadow-glow">
              <Sparkles className="size-6" />
            </div>
            <div className="min-w-0 flex-1 space-y-1">
              <p className="text-base font-semibold">{data.name} <span className="ml-1 text-[13px] font-normal text-muted">version {data.version}</span></p>
              <p className="text-[13px] text-muted">{data.description}</p>
              <p className="pt-2 text-[13px]">
                Made by <span className="font-semibold">{data.creators.join(" and ")}</span>.
              </p>
            </div>
          </div>
        )}
      </Row>
      {data && (
        <Row className="space-y-1 text-[12px] text-muted">
          <p>Running on {data.computer} · Python {data.python}</p>
          <p>Your videos, keys and accounts stay on this computer. CLIPFORGE uses open-source parts (FFmpeg, PostgreSQL,
            faster-whisper and others); their licences are in app\THIRD_PARTY_NOTICES.md in the installation folder.</p>
        </Row>
      )}
    </SettingsSection>
  );
}
