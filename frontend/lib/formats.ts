/** Clip formats (0.8): one click sets the shortest and longest clip length. The clip finder picks the best
 *  moments that fit; "3–5 min" is the extended cut (on YouTube, a vertical video over 3 minutes posts as a
 *  regular video, not a Short). */
export const CLIP_FORMATS = [
  { id: "short", label: "15–30 s", title: "Short: 15 to 30 seconds", min: 15, max: 30 },
  { id: "long", label: "60–90 s", title: "Long: 60 to 90 seconds", min: 60, max: 90 },
  { id: "extended", label: "3–5 min", title: "Extended cut: 3 to 5 minutes (over 3 minutes posts as a regular YouTube video)", min: 180, max: 300 },
] as const;

export function formatOf(min: number, max: number): string | null {
  return CLIP_FORMATS.find((f) => f.min === min && f.max === max)?.id ?? null;
}
