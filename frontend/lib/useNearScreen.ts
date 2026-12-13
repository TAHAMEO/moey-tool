"use client";

import { useEffect, useRef, useState } from "react";

/**
 * True once the element is within `margin` of the visible part of the page, and from then on. Long
 * lists (a video's clips, the job cards of a long chat) mount their heavy parts only then: a video
 * element, a job's live updates and its first request.
 */
export function useNearScreen<T extends Element>(margin = "600px") {
  const ref = useRef<T>(null);
  const [near, setNear] = useState(false);
  useEffect(() => {
    const element = ref.current;
    if (near || !element) return;
    if (typeof IntersectionObserver === "undefined") {
      setNear(true);
      return;
    }
    const observer = new IntersectionObserver((entries) => {
      if (entries.some((entry) => entry.isIntersecting)) {
        setNear(true);
        observer.disconnect();
      }
    }, { rootMargin: margin });
    observer.observe(element);
    return () => observer.disconnect();
  }, [near, margin]);
  return [ref, near] as const;
}
