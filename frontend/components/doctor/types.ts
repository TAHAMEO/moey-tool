export type Leak = { start: number; end: number; at: number; lost: number; why?: string; line?: number; quote?: string; en?: string; hi?: string };
export type Change = { do: "cut" | "first" | "start" | "tighten"; why: string; lines: number[]; start: number; end: number; text: string; again?: boolean };
export type Line = { i: number; text: string; start: number; end: number; lost: number | null; flags: string[]; loved: boolean };
export type Side = { views: number; days: number[]; average_share: number | null };
export type NewVersion = {
  clip_id: string; project_id: string; state: "making" | "ready" | "posting" | "posted" | "failed"; progress: number | null; problem: string | null;
  video_url: string | null; captions: boolean; package_id: string | null; title: string; description: string; privacy: string | null; posted_at: string | null; posted_url: string | null;
};
export type Checkup = {
  id: string; platform: string; url: string | null; title: string; posted_at: string | null; duration_s: number;
  state: "found" | "reading" | "read" | "failed"; error: string | null; working: string | null;
  numbers: { views?: number; usual_views?: number; likes?: number; checked_at?: string; graph_problem?: string | null; stuck?: boolean; hidden_at?: string };
  seconds: number[]; made_here: boolean; has_graph: boolean; leaks: Leak[]; verdict: "cut" | "same" | "keep" | "none" | null;
  result: {
    state: "early" | "done" | "no_numbers"; days?: number; ready_on?: string; old?: Side; new?: Side; better?: boolean; times?: number | null; new_url?: string | null; problem?: string;
  } | null;
  new: NewVersion | null; created_at: string;
};
export type FullCheckup = Checkup & {
  graph: [number, number][]; basis: "viewers" | "you" | "words" | null; still_at_3s: number | null; still_at_end: number | null; strongest: number | null;
  cure: { order: number[]; changes: Change[]; before_s: number; after_s: number; by_hand?: boolean } | null; lines: Line[]; old_video_url: string | null;
};
export type Overview = {
  connected: boolean; looking: boolean; looked_at: string | null; problem: string | null;
  last: { shorts: number; stuck: number; new: number; usual_views: number | null; problems: string[] } | null; checkups: Checkup[];
};

export const clock = (seconds: number) => {
  const s = Math.round(seconds);
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
};
export const whole = (n: number) => Math.round(n).toLocaleString();
export const percent = (share: number) => `${Math.round(share * 100)}%`;
