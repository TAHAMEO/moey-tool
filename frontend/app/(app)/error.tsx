"use client";

import { useEffect } from "react";
import { ErrorState, LinkButton } from "@/components/ui";

/** A page failed while rendering: say so inside the app (the sidebar still works) and offer to try again. */
export default function AppError({ error, retry }: { error: unknown; retry: () => void }) {
  useEffect(() => {
    console.error(error);
  }, [error]);
  return (
    <div className="mx-auto max-w-3xl px-4 py-8 sm:px-6">
      <ErrorState
        title="This page ran into a problem"
        message="Try again. If it keeps happening, reload the page or open another one from the menu."
        onRetry={retry}
        action={<LinkButton href="/" size="sm" variant="ghost">Go to Brain Chat</LinkButton>}
      />
    </div>
  );
}
