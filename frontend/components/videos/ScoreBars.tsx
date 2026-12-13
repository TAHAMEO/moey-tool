import type { ClipWhy } from "@/lib/types";

const LABELS: Record<string, string> = {
  hook: "Hook", clarity: "Clarity", emotion: "Emotion", novelty: "Novelty", information: "Information",
  completeness: "Completeness", visual: "Visual", audio: "Audio", relevance: "Relevance", platform: "Platform fit",
};

export function ScoreBars({ scores }: { scores: Record<string, number> }) {
  return (
    <div className="grid grid-cols-2 gap-x-4 gap-y-1.5">
      {Object.entries(LABELS).map(([key, label]) => {
        const value = scores[key];
        if (value === undefined) return null;
        return (
          <div key={key} className="flex items-center gap-2 text-[12px]">
            <span className="w-24 shrink-0 text-muted">{label}</span>
            <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-surface-2">
              <div className="h-full rounded-full bg-primary" style={{ width: `${Math.round(value * 100)}%` }} />
            </div>
            <span className="w-8 text-right tabular-nums text-faint">{Math.round(value * 100)}</span>
          </div>
        );
      })}
    </div>
  );
}

const AI_LABELS: Record<string, string> = {
  hook: "Hook", standalone: "Makes sense alone", payoff: "Payoff", emotion: "Emotion", novelty: "Novelty",
  quotable: "Quotable", fit: "Fits your request", value: "Value", overall: "Overall",
};
const KIND_LABELS: Record<string, string> = {
  humor: "funny moments", story: "stories", advice: "advice and tips", insight: "insights", emotion: "emotional moments",
  opinion: "opinions and hot takes", fact: "facts and numbers", "question-answer": "questions and answers",
};

/** "Why this clip" (0.8): what the AI review rated (0–10) and how well the clip fits what was asked for. */
export function WhyThisClip({ why }: { why?: ClipWhy }) {
  if (!why) return null;
  const review = why.ai_review ?? {};
  const ratings = Object.entries(AI_LABELS).filter(([key]) => typeof review[key] === "number");
  const reason = typeof review.reason === "string" ? review.reason : "";
  if (!ratings.length && !why.prompt_kind && why.wps === undefined) return null;
  return (
    <div className="space-y-3 text-[12px]">
      {why.prompt_kind && why.prompt_fit !== undefined && (
        <p className="text-muted">
          Fits what you asked for ({KIND_LABELS[why.prompt_kind] ?? why.prompt_kind}):{" "}
          <span className="font-medium tabular-nums text-text">{Math.round(why.prompt_fit * 100)}</span>
        </p>
      )}
      {ratings.length > 0 && (
        <div>
          <p className="mb-1.5 text-faint">AI review (out of 10)</p>
          <div className="grid grid-cols-2 gap-x-4 gap-y-1.5">
            {ratings.map(([key, label]) => {
              const value = review[key] as number;
              return (
                <div key={key} className="flex items-center gap-2">
                  <span className="w-28 shrink-0 text-muted">{label}</span>
                  <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-surface-2">
                    <div className="h-full rounded-full bg-primary" style={{ width: `${Math.round(value * 10)}%` }} />
                  </div>
                  <span className="w-6 text-right tabular-nums text-faint">{Math.round(value)}</span>
                </div>
              );
            })}
          </div>
          {reason && <p className="mt-1.5 text-muted">“{reason}”</p>}
        </div>
      )}
      {why.wps !== undefined && why.duration !== undefined && (
        <p className="text-faint">
          {Math.round(why.duration)} s, {why.wps.toFixed(1)} words a second
          {why.reactions ? ` · audience reaction ${Math.round(why.reactions * 100)}` : ""}
        </p>
      )}
    </div>
  );
}
