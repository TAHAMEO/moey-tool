"use client";

import { useEffect, useState } from "react";

/**
 * How many of `count` items to draw now (0.8): the first `first` at once, then `step` more after each
 * drawn frame until all are there. A long list shows its top part sooner (My Videos: 200 cards took
 * 147 ms to draw in one go) and the rest follows within a few frames.
 */
export function useInSteps(count: number, first = 24, step = 48): number {
  const [shown, setShown] = useState(first);
  useEffect(() => {
    if (shown >= count) return;
    let timer = 0;
    // After the frame is drawn: requestAnimationFrame runs just before it, the timeout just after.
    const frame = requestAnimationFrame(() => {
      timer = window.setTimeout(() => setShown((n) => n + step), 0);
    });
    return () => {
      cancelAnimationFrame(frame);
      clearTimeout(timer);
    };
  }, [shown, count, step]);
  return Math.min(shown, count);
}
