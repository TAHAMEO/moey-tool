"use client";

import { useEffect } from "react";
import { BrandMark } from "@/components/brand";
import { ErrorState } from "@/components/ui";

/** Something failed while rendering a page outside the app frame (or the frame itself). */
export default function RootError({ error, retry }: { error: unknown; retry: () => void }) {
  useEffect(() => {
    console.error(error);
  }, [error]);
  return (
    <main className="flex min-h-dvh flex-col items-center justify-center gap-4 px-4">
      <BrandMark className="size-11" />
      <ErrorState
        className="w-full max-w-md"
        title="Something went wrong"
        message="CLIPFORGE couldn't show this page. Try again, or reload the page if it keeps happening."
        onRetry={retry}
      />
    </main>
  );
}
