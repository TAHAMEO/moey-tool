export type Me = { id: string; email: string; display_name: string; role: string; csrf_token: string; local?: boolean };

export type JobSummary = {
  id: string;
  type: string;
  status: "queued" | "running" | "waiting" | "paused" | "failed" | "completed" | "cancelled";
  label: string;
  stage: string | null;
  progress: number;
  attempts: number;
  max_attempts: number;
  error: { message?: string; code?: string } | null;
  project_id: string | null;
  created_at: string;
  finished_at: string | null;
  waiting?: {
    type?: string; label?: string; packages?: ApprovalPackage[]; schedule?: RequestedSchedule | null;
    rights?: "third_party_download" | null; flags?: { package_id: string; reason: string }[];
  } | null;
  /** Live figures of a running step (a download: bytes, speed in bytes/s, seconds left, file n of m). */
  detail?: JobLiveDetail | null;
  /** What a waiting workflow is doing now: the steps it waits for and their combined progress. */
  step?: JobStep | null;
  /** How long a running production still needs, learned from earlier runs on this computer. */
  eta?: JobEta | null;
};

export type JobEta = {
  remaining_s: number; low_s: number; high_s: number; elapsed_s: number; ready_at: number; learned: boolean;
  source_s: number; clips: number;
  steps: { key: string; label: string; state: "done" | "running" | "todo"; seconds: number; spent: number | null }[];
};

export type JobLiveDetail = {
  downloaded?: number; total?: number | null; speed?: number | null; eta?: number | null; part?: number; parts?: number;
};

export type JobStep = {
  label: string; progress: number; done: number; total: number; status: string; detail: JobLiveDetail | null;
};

/** A publish time asked for in chat ("…and post them tomorrow at 6pm"). */
export type RequestedSchedule = { at: string; every_minutes: number | null; assumed_time?: boolean; timezone?: string; phrase?: string };

export type JobDetail = JobSummary & {
  result: Record<string, unknown> | null;
  events: { at: string; level: string; stage: string | null; message: string }[];
  children: JobSummary[];
};

export type ApprovalPackage = {
  package_id: string;
  platform: string;
  rank: number;
  title: string;
  qc_passed: boolean;
  review_words: number;
};

export type Card =
  | { type: "job"; job_id: string; project_id: string | null; title?: string }
  | { type: "settings_suggestion"; section: string; patch: Record<string, unknown>; reason?: string }
  | { type: "settings_changed"; section: string; patch: Record<string, unknown>; undo: Record<string, unknown> }
  | { type: "memory_matches"; items: { id: string; memory: string }[] }
  | { type: "pictures"; items: Picture[] }
  | { type: "link"; href: string; label: string; go?: boolean };

/** 0.8.6: a photo with words on it, in one of the looks. */
export type Picture = { id: string; url: string; style: string; name: string; width: number; height: number; text?: string; small?: string; from?: string; created_at?: string };
export type PictureChoices = {
  styles: { key: string; name: string; description: string }[];
  shapes: { key: string; name: string; size: [number, number] | null }[];
  fonts: { key: string; family: string; own: boolean }[];
  latest: Picture[];
};

export type Message = {
  id: string;
  role: "user" | "assistant";
  content: string;
  meta: { intent?: string; actions?: { step: string; detail: string }[]; cards?: Card[]; attachments?: string[]; renamed?: string | boolean | null; speak?: string; mood?: string; lang?: string; power?: string };
  created_at?: string;
};

export type Conversation = { id: string; title: string; updated_at: string };

export type ProjectSummary = {
  id: string;
  title: string;
  status: string;
  status_label: string;
  analysis_level: string | null;
  created_at: string;
  updated_at: string;
  clips: number;
  thumbnail_url: string | null;
  source: { platform: string; url: string | null; access_status: string; title?: string } | null;
  job: JobSummary | null;
};

export type Render = {
  id: string;
  aspect: string;
  status: string;
  video_url: string | null;
  srt_url: string | null;
  vtt_url: string | null;
  thumbnail_url: string | null;
  captions_burned: boolean;
  quality: { passed?: boolean; checks: { name: string; ok: boolean; detail: string; blocking: boolean }[]; loudness?: Record<string, number> };
  subtitles: { passed?: boolean; issues?: { type: string; detail: string }[]; review_words?: { word: string; reason: string; time: number }[]; max_cps?: number; misspelled?: string[]; language?: string };
  edits: {
    removed_silence_s?: number; crop_strategies?: string[]; punch_in_cuts?: number; notes?: string[];
    /** 0.7.20: the editing style used, and why (Auto's reason). */
    edit_style?: string; edit_style_reason?: string;
    motion?: { kind: string; start: number; end: number; scale: number; reason: string }[];
    layout?: { kind: string; reason?: string; coverage?: number } | null;
    broll?: { start: number; end: number; title: string; reason: string; match: number }[];
    visual?: { pacing?: { longest_static_before_s?: number; longest_static_after_s?: number; pacing_effects?: number };
               notes?: string[]; broll_suggestions?: { start: number; end: number; concept: string; prompt: string }[] };
  };
};

export type Publication = {
  id: string;
  /** … | published | in_inbox (TikTok draft; ``published_at`` is then when it reached the inbox) */
  status: string;
  url: string | null;
  external_id: string | null;
  published_at: string | null;
  scheduled_at: string | null;
  last_error: string | null;
  metrics: Record<string, number> | null;
  unavailable_metrics: Record<string, string> | null;
  /** The owner posted it themselves (components/videos/PostByHand.tsx). */
  by_hand?: boolean;
};

export type ByHand = {
  platform: string; title: string; text: string; upload_page: string | null; video_url: string; filename: string; cover_url?: string | null;
  /** A phone in the same home network can open it (the Windows app). */
  phone: boolean;
};

export type Package = {
  id: string;
  platform: PublishPlatform;
  /** … | published | in_inbox (a TikTok draft: the creator finishes posting it in the TikTok app) */
  status: string;
  title: string;
  description: string;
  tags: string[];
  caption: string;
  hashtags: string[];
  privacy: string;
  metadata_method: string;
  thumbnail_url: string | null;
  scheduled_at: string | null;
  /** youtube: YouTube's own scheduler · held: CLIPFORGE publishes at the time · now: not scheduled */
  schedule_mode: "youtube" | "held" | "now";
  /** Force publish: goes out as soon as possible; platform limits are waited out. */
  force?: boolean;
  /** The publish job acting on it: what it waits for and until when. */
  publish_job?: { id: string; status: string; label: string; run_after: string | null } | null;
  publications: Publication[];
};
export type ForcePublishResult = {
  started: { package_id: string; platform: string; job_id: string | null; title: string }[];
  skipped: { package_id: string; platform: string; reason: string }[];
};

export type ScheduleItem = {
  package_id: string; platform: PublishPlatform; status: "scheduled" | "missed"; title: string; clip_rank: number;
  project_id: string; project_title: string; scheduled_at: string | null; owner_time: boolean;
  mode: "youtube" | "held" | "now"; privacy: string; uploaded: boolean; remote_status: string | null; on_hold: boolean;
  last_error: string | null; thumbnail_url: string | null;
};

export type ReadyPost = {
  package_id: string; platform: PublishPlatform; status: string; title: string; clip_rank: number;
  project_id: string; project_title: string; privacy: string; duration_s: number; published_at: string | null;
  thumbnail_url: string | null;
};

export type ScheduleOverview = { timezone: string; items: ScheduleItem[]; ready: ReadyPost[]; recent: ReadyPost[] };

export type Clip = {
  id: string;
  rank: number;
  start_s: number;
  end_s: number;
  title: string;
  hook: string;
  transcript: string;
  scores: Record<string, number>;
  total_score: number;
  reasons: string[];
  status: string;
  scoring_method: string;
  renders: Render[];
  packages: Package[];
  hook_score?: number | null;
  loop_score?: number | null;
  shorts?: ClipShorts;
  transcript_url?: string | null;
  cost?: ClipCost | null;
  editorial?: EditorialTimeline | { superseded: EditorialTimeline; reason: string } | null;
  /** The owner's verdict: 1 = 👍, -1 = 👎, null = not rated. */
  rating?: number | null;
  rating_reason?: string | null;
  adjust?: ClipAdjust;
  can_undo?: number; can_redo?: number;
  /** 0.9.0: part, summary, trailer, whole or mix; a clip put together from far-apart stretches has a source of its own. */
  result?: { kind?: string; n?: number; of?: number } | null; own_source?: boolean; source_id?: string;
  /** 0.10.0: how much of the clip is the owner's own work. */
  own_work?: { whose: "yours" | "others" | "file"; level: "yours" | "enough" | "some" | "little"; points: number; has: string[]; add: { key: string; text: string }[]; note: string } | null;
};

export type EditorialSegment = {
  role: "hook" | "context" | "development" | "payoff" | "resolution" | "setup" | "punchline" | "reaction" | "body";
  first: number; last: number; start_s: number; end_s: number; text: string;
};
export type EditorialTimeline = {
  mode: "standard" | "perfect30" | "funny"; target_s: number | null; segments: EditorialSegment[]; title: string;
  hook_text: string | null; chapter: number | null; chapter_title?: string | null; scores: Record<string, number>;
  total: number; rationale: string[]; warnings: string[]; method: string; steps: string[];
};
export type Chapter = {
  index: number; first: number; last: number; start_s: number; end_s: number; title: string; summary: string;
  keywords: string[]; method: string;
};
export type VisualSettings = {
  motion_effects: boolean; motion_intensity: "subtle" | "normal" | "strong"; pacing: boolean; split_screen: "off" | "auto"; split_follow?: boolean;
  broll: boolean; broll_max_share: number; broll_min_match: number; broll_prompts: boolean; broll_stock?: boolean; broll_free?: boolean;
};
export type EditorialSettings = {
  default_mode: "standard" | "perfect30" | "funny"; chapters: boolean; min_chapter_s: number; use_llm: boolean;
  perfect_target_s: number; perfect_tolerance: number; allow_cold_open: boolean; max_segments: number;
  funny_min_laughter: number; funny_tail_s: number; funny_max_setup_s: number;
};

export type ClipShorts = {
  /** 0.7.50: the plan written before the edit, and the review that improved it. */
  production_plan?: { kind: string; promise: string; duration_s: number; words_per_s: number;
    beats: { kind: string; at: number; text: string }[]; risks: string[]; decisions: Record<string, unknown>; review: string[] };
  hook?: { status: "ok" | "improved" | "held"; text_hook: string | null; changes: string[]; alternate_used?: { change: string } | null;
           before: { score: number; reasons: string[] }; after: { score: number; reasons: string[]; parts: Record<string, number> } };
  loop?: { end: number; changes: string[]; bridge_s: number; bridged?: boolean; visual_similarity?: number | null;
           assessment: { score: number; loopable: boolean; reasons: string[] } };
  publish_gate_result?: { result: "approved" | "awaiting_approval" | "held" | "draft" | "not_approved"; reasons: string[]; at: string };
  original_bounds?: [number, number];
  retention_plan?: { at: number | null; text: string | null; text_kind: "own_words" | "framing" | null; zoom: [number, number] | null;
                     changes: string[]; skipped: string | null };
  first_frame_text?: string;
  /** 0.7.20: why the render failed (the clip's status is then "failed"). */
  render_error?: string;
  packaging_variants?: PackagingVariant[];
  seo?: { transcript_asset_id: string; keyword: string; keywords: string[]; words: number };
  originality_flags?: Record<string, { flagged: boolean; max_similarity: number; reasons: string[]; compared: number;
                                       switched_to: number | null; matches: { title: string; similarity: number }[] }>;
  analytics?: Record<string, { signals: Record<string, number>; flags: string[]; suggestion: string | null; sources: string[];
                               age_hours: number | null; missing: string[] }>;
  length_plan?: { content_type: string; prefer_max_s: number; max_s: number; reasons: string[] };
  alternate_hooks?: { kind: "later" | "earlier"; start: number; end: number; score: number; delta: number; first_line: string; change: string }[];
  ab?: { test_id: string; dimension: string; arm: "A" | "B"; means: string };
};

export type ClipCost = { ai_usd: number; ai_calls_own: number; ai_calls_shared: number; processing_s: number; estimated: boolean };
export type ABTestResult = {
  id: string; dimension: string; status: "running" | "concluded" | "stopped"; arms: Record<string, string>; min_per_arm: number;
  started_at: string; ended_at: string | null; metric: string | null; assigned: Record<string, number>; measured: Record<string, number>;
  mean: Record<string, number | null>; p_value?: number; winner?: string | null; conclusion?: string;
};
export type CostReport = {
  ai_usd: number; processing_s: number; published: number; avg_ai_usd_per_short: number | null;
  shorts: { publication_id: string; platform: string; title: string; ai_usd: number; processing_s: number; views: number | null;
            usd_per_1k_views: number | null; estimated: boolean }[];
};

export type RetentionReport = {
  ranking: { dimension: string; style: string; posts: number; relative_retention: number; enough_data: boolean }[];
  segments: Record<string, { clip_id: string; start_s: number; end_s: number; hook: string; platform: string; metric: string; value: number }[]>;
  flops: { clip_id: string; publication_id: string; platform: string; title: string; flags: string[]; suggestion: string | null; url: string | null }[];
  clips: number; with_retention: number; note: string;
};

export type PackagingVariant = {
  rank: number; title: string; first_frame_text: string | null; template: string; score: number; parts: Record<string, number>;
  youtube_description: string; instagram_caption: string; hashtags: { youtube: string[]; instagram: string[] };
  reasons: string[]; burned: boolean;
};

export type AccessDetail = {
  state: string;
  platform: string;
  method: string | null;
  capabilities: { metadata: boolean; transcript: boolean; media: boolean; live: boolean };
  metadata: Record<string, unknown>;
  live_status: string | null;
  owned: boolean | null;
  reasons: string[];
  alternatives: { action: string; label: string; href: string }[];
  checks: { check: string; result: string }[];
};

export type ProjectDetail = ProjectSummary & {
  instruction: string;
  request: Record<string, unknown>;
  limitations: string[];
  errors: { code: string; message: string }[];
  access: AccessDetail | null;
  clips: Clip[];
  chapters?: Chapter[];
  jobs: JobSummary[];
  source_video?: { url: string; duration_s: number | null } | null;
  /** 0.9.0: what viewers of the original watched again [from, to, 0-1], and the titles, chapters and thumbnails for all of it. */
  replayed?: [number, number, number][]; long_kit?: LongKit | null;
};

export type ProviderModel = {
  id: string;
  model_id: string;
  enabled: boolean;
  quality_tier: number;
  capabilities: Record<string, unknown>;
  context_window: number | null;
  price_in_per_mtok: number | null;
  price_out_per_mtok: number | null;
  price_source: string;
  calls: number;
  latency_ms: number | null;
  success_rate: number;
};

export type ProviderConnection = {
  id: string;
  provider_type: string;
  provider_label: string;
  name: string;
  base_url: string | null;
  enabled: boolean;
  is_local: boolean;
  status: string;
  last_error: string | null;
  last_tested_at: string | null;
  cooldown_until: string | null;
  key_hint: string | null;
  usage_30d: { calls: number; cost_usd: number; tokens: number };
  models: ProviderModel[];
};

export type ProvidersResponse = {
  connections: ProviderConnection[];
  available_types: { type: string; label: string; needs_key: boolean; needs_base_url: boolean }[];
};

export type ConnectionTest = { ok: boolean; models_discovered: number; chat_ok: boolean | null; error: string | null; probe_model?: string; discovery_error?: string };

export type UsageSummary = {
  today_usd: number;
  month_usd: number;
  budgets: { daily: number; monthly: number; per_job: number };
  cache_hits_month: number;
  failed_calls_month: number;
  calls_with_estimated_prices: number;
  by_model: { provider_type: string; model: string; calls: number; cost_usd: number; input_tokens: number; output_tokens: number }[];
  by_task: { task: string; calls: number; cost_usd: number }[];
};

export type AISettings = {
  local_first: boolean; allow_paid_apis: boolean; daily_budget_usd: number; monthly_budget_usd: number; per_job_budget_usd: number;
  consensus_max_providers: number; llm_rerank_clips: boolean;
  local_thinking: boolean; thinking_budget_tokens: number; local_timeout_s: number; agent_access: "full" | "ask";
  fast_easy_jobs: boolean; fast_model: string;
};
export type LocalAIActivity = {
  calls: { task: string; model: string; ok: boolean; error: string | null; seconds: number | null; at: string }[];
  summary: { calls: number; ok: number; timeouts: number; avg_seconds: number | null };
};
export type PublishingSettings = {
  policy: "approval_required" | "auto_publish" | "draft_only"; platforms: PublishPlatform[]; default_privacy: "private" | "unlisted" | "public";
  max_per_day_youtube: number; max_per_day_instagram: number; upload_youtube_captions: boolean; instagram_share_to_feed: boolean;
  youtube_category_id: string; youtube_playlist_id: string | null; made_for_kids: boolean;
  timezone: string; late_grace_minutes: number; best_times: boolean;
  max_per_day_tiktok: number; max_per_day_facebook: number; max_per_day_linkedin?: number; max_per_day_threads?: number; max_per_day_bluesky?: number;
  tiktok_mode: "draft" | "direct"; tiktok_privacy: "SELF_ONLY" | "MUTUAL_FOLLOW_FRIENDS" | "FOLLOWER_OF_CREATOR" | "PUBLIC_TO_EVERYONE";
  tiktok_allow_comments: boolean; tiktok_allow_duet: boolean; tiktok_allow_stitch: boolean;
  youtube_daily_quota: number; youtube_daily_uploads?: number; paid_service?: boolean; force_publish: boolean;
};
export type SourceSettings = { public_downloads: boolean };
/** 0.7.20: an editing style (built-in or uploaded); see backend/clipforge/styles.py. */
export type EditStyle = {
  key?: string; builtin?: boolean; id?: string; name: string; description?: string; caption_style?: string; font?: string;
  text_color?: string; highlight_color?: string; keyword_color?: string; glow_color?: string;
  effect?: string; size?: "small" | "medium" | "large"; case?: "upper" | "sentence";
  punch_in?: boolean; motion?: "off" | "subtle" | "normal" | "strong"; pacing?: boolean; progress_bar?: boolean;
  transition?: "none" | "flash" | "dip" | "blur" | "paparazzi"; transition_sound?: boolean; box_color?: string;
  sfx?: "none" | "soft" | "full"; icons?: boolean; text_behind?: boolean; bottom_blur?: boolean; bottom_fade?: boolean; look?: string; camera?: "drift" | "still";
};
/** 0.8.0: a ready-made template: layout, captions, colours, pacing and sound in one choice (backend/clipforge/templates.py). */
export type Template = {
  key?: string; builtin?: boolean; id?: string; name: string; description?: string; category: string; best_for?: string;
  layout: "auto" | "fill" | "fit" | "split" | "headline" | "stack" | "card" | "title" | "explain"; background?: string; title?: "box" | "plain" | "question" | "post"; second?: "" | "run" | "pendulum" | "arcs"; title_color?: string;
  title_box?: string; length?: string; style: EditStyle; settings?: Record<string, unknown>;
  /** 0.8.5: everything it decides, in words */
  parts?: { what: string; how: string }[];
};
export type TemplateCatalog = { current: string; templates: Template[] };

export type StyleCatalog = {
  styles: EditStyle[]; fonts: { key: string; family: string; file: string; description: string }[];
  effects: { key: string; label: string }[]; animations: { key: string; label: string }[]; template: EditStyle;
};

export type ClipSettings = {
  default_count: number; min_seconds: number; max_seconds: number; aspects: ("9:16" | "1:1" | "16:9")[];
  caption_style: "signature" | "bold_pop" | "karaoke_fill" | "clean_lower" | "boxed" | "kinetic" | "word_pop" | "highlight" | "smooth" | "rise" | "bounce" | "typewriter" | "one_word" | "hollow" | "word_box" | "lyrics" | "glow_word" | "flip" | "zoom_line" | "editorial" | "stack" | "sticker" | "wave" | "decode" | "focus" | "bubble" | "glass" | "shine" | "roll"; burn_captions: boolean; languages: string[]; remove_silences: boolean; remove_retakes?: boolean; music?: string; caption_language?: string;
  min_silence_to_cut_s: number; remove_filler_words: boolean; punch_in_zoom: boolean; loudness_lufs: number; music_volume_db: number; use_licensed_music: boolean;
  refine_cuts: boolean; min_piece_s: number; output_fps: "source" | "30" | "60" | "90"; frame_interpolation: "off" | "motion";
  framing: "auto" | "fill" | "fit"; learn_from_ratings: boolean; adapt_to_habits?: boolean; use_gpu: boolean;
  prepare_mode: "smart" | "full"; smooth_camera: boolean; caption_face_aware?: boolean; hide_source_subtitles?: boolean; text_card_audiogram?: boolean; close_framing?: boolean; voice_leveling?: boolean; sharpen_upscale?: boolean; voice_cleanup?: boolean; edit_copy_max?: 1080 | 1440; progress_bar?: boolean; render_quality: "best" | "balanced"; batched_speech: boolean;
  /** 0.7.20: editing style ("auto", a preset key or "custom:<id>") and the owner's caption look. */
  /** 0.8.5: every look is chosen for each clip by looking at it. */
  full_auto?: boolean;
  edit_style?: string; caption_animation?: "style" | ClipSettings["caption_style"];
  caption_font?: string; caption_text_color?: string; caption_highlight_color?: string; caption_keyword_color?: string;
  caption_effect?: "style" | "none" | "shadow" | "glow" | "neon" | "lightning" | "glass" | "gold" | "chrome" | "sunset" | "ice"; caption_script?: "spoken" | "latin"; watch_video?: boolean;
  caption_size?: "style" | "small" | "medium" | "large"; caption_case?: "style" | "upper" | "sentence"; caption_place?: "style" | "low" | "middle" | "high";
  custom_styles?: EditStyle[]; color_boost?: boolean;
  /** 0.8.0: the ready-made template new clips use: "" none, "auto", a key or "custom:<id>". */
  template?: string; custom_templates?: Template[];
  sound_effects?: "auto" | "full" | "soft" | "transitions" | "off"; sfx_volume_db?: number; transitions?: "auto" | "off" | "flash" | "dip" | "blur" | "paparazzi";
  keyword_icons?: "auto" | "on" | "off"; length_mode?: "auto" | "20" | "30" | "45" | "60" | "custom"; camera_moves?: "auto" | "podcast" | "still"; focus_look?: "auto" | "blur" | "dim" | "mono" | "dream" | "warm" | "cool"; focus_span?: "moments" | "whole"; explainer_cards?: "auto" | "on" | "off";
  color_correct?: boolean; color_look?: "auto" | "none" | "cinematic" | "warm" | "cool" | "moody" | "vivid" | "film" | "bw" | "vintage";
  color_look_strength?: number; color_lut?: string; auto_thumbnail?: boolean; color_exposure?: number; color_contrast?: number; color_saturation?: number;
  color_temperature?: number; color_tint?: number; auto_sharpen?: boolean; focus_blur?: "auto" | "on" | "off"; animations?: "auto" | "more" | "off";
  animation_kinds?: ("counter" | "check" | "cross" | "arrow_up" | "arrow_down" | "step" | "burst")[]; text_behind?: "auto" | "on" | "off"; bottom_blur?: "auto" | "on" | "off";
  bottom_fade?: "auto" | "on" | "off"; behind_text_color?: string;
  /** 0.8.2 */
  eye_focus?: "auto" | "on" | "off"; word_zoom?: "auto" | "on" | "off"; reactions?: "auto" | "on" | "off";
  reaction_look?: "auto" | "shock" | "dramatic" | "manga" | "glitch" | "blackout" | "alarm"; memes?: "auto" | "on" | "more" | "off";
  animated_scenes?: "auto" | "mix" | "busy" | "full" | "off";
  /** 0.8.3 */
  scene_layout?: "auto" | "share" | "full"; color_per_shot?: boolean; sound_leads?: boolean; screen_focus?: boolean; check_language?: boolean;
  decoration?: "auto" | "off" | "dust" | "light_leak" | "film" | "bokeh" | "snow" | "sparks" | "vhs";
  frame?: "auto" | "off" | "rounded" | "photo" | "neon" | "film_strip" | "camcorder" | "cinema"; background_swap?: string;
  meme_kinds?: ("sticker" | "alert" | "shades" | "confused" | "confetti" | "own")[]; meme_sounds?: boolean; meme_language?: "en" | "roman";
  scene_palette?: "auto" | "midnight" | "candy" | "ocean" | "paper" | "forest" | "grape" | "slate";
};
export type ShortsSettings = {
  hook_scorer: boolean; hook_reconstruct: boolean; hook_gate: boolean; hook_threshold: number; max_first_line_s: number;
  runway_search_s: number; text_hook: boolean; text_hook_seconds: number; tension_first: boolean; loop_seam: boolean;
  loop_threshold: number; loop_search_s: number; prefer_max_s: number; max_s: number; min_s: number; complete_moments?: boolean;
  rehook: boolean; rehook_from_s: number; rehook_to_s: number; rehook_min_clip_s: number; rehook_zoom: boolean; rehook_text: boolean;
  rehook_framing: boolean; kinetic_captions: boolean; seo_transcript: boolean; packaging_variants: boolean;
  title_min_chars: number; title_max_chars: number; first_frame_words: number;
  originality_gate: boolean; originality_threshold: number; originality_compare_last: number; originality_streak: number;
  retention_loop: boolean; flop_viewed_rate: number; flop_first_3s_retention: number; flop_avg_viewed_pct: number;
  learn_from_retention: boolean;
  adaptive_length: boolean; alternate_hooks: boolean; alternate_hooks_apply: boolean;
  ab_test: "off" | "title" | "first_frame" | "hook"; ab_min_per_arm: number;
};
export type BrandSettings = { accent_color: string; watermark_library_item_id: string | null; watermark_position: string; channel_name: string; kits?: BrandKit[] };
export type WordSettings = { names: { word: string; heard?: string[] }[]; clean_language: "off" | "text" | "beep" };
export type RetentionSettings = { source_media_days: number; work_files_days: number; live_buffer_minutes: number; keep_renders_days: number };
export type AllSettings = {
  ai: AISettings; publishing: PublishingSettings; sources: SourceSettings; control: { paused: boolean; emergency_stop: boolean; disabled_integrations: string[] };
  clips: ClipSettings; shorts: ShortsSettings; editorial: EditorialSettings; visual: VisualSettings; brand: BrandSettings; words?: WordSettings; analytics: { collection_offsets_hours: number[] }; retention: RetentionSettings; ui: { show_diagnostics: boolean };
  companion: { enabled: boolean; character: "chiku" | "mishti" | "bolt" | "momo" | "sheru" | "bhootu" | "chai" | "panda" | "mirchi" | "dino"; name: string; person: string; language: "same" | "english" | "hindi"; voice_en: string; voice_hi: string; call_by_name: boolean; interrupt: boolean; pace: "quick" | "normal" | "patient"; remember: boolean; ask_back: boolean; voice: boolean; voice_gender: "character" | "female" | "male"; voice_speed: number; wake_word: boolean; talk_while_working: boolean; asleep: boolean; listen_again: boolean; off_words: string; left_off: boolean };
  messenger: { shorts_ready: boolean; posted: boolean; problems: boolean; daily_hour: number; send_videos: boolean; two_way: boolean };
};

/** The last three (0.9.0) go through "Connect all" only. */
export type PublishPlatform = "youtube" | "instagram" | "tiktok" | "facebook" | "linkedin" | "threads" | "bluesky";
export type SocialAccount = {
  id: string; platform: PublishPlatform | "google_drive"; display_name: string;
  external_id: string; status: string; scopes: string[]; connected_at: string; token_expires_at: string | null;
  /** What "Test upload" does on this platform (null: it can't be tested, e.g. Google Drive). */
  test_upload?: string | null;
  /** "zernio": connected with "Connect all"; null: with the platform directly. */
  via?: "zernio" | null;
  sign_in_ends?: string | null;
  /** The sign-in runs out within days: reconnect before a post fails. */
  ends_soon?: boolean;
  meta: { username?: string | null; account_type?: string | null; channel_title?: string | null; email?: string | null;
    page_name?: string | null; default?: boolean;
    label?: string | null; avatar_url?: string | null;
    /** Through Zernio: why it needs reconnecting. */
    note?: "signed_out" | "removed" | "parked" | null;
    /** The last Settings → Accounts → Test (cleared when a failed one is followed by a reconnect). */
    last_test?: { ok: boolean; mode: "check" | "upload"; at: string; summary: string } | null };
};
export type SocialAppStatus = {
  configured: boolean; source: AppSource; client_id: string | null; relay_url: string | null; redirect_uri: string | null;
  relay_target: string | null; problem: string | null; direct_redirect_uri: string; https: boolean; console: string;
  label: string; id_name: string; shared_relay_url?: string | null; config_id?: string | null;
  desktop?: boolean; desktop_redirect_uri?: string | null;
};
export type AppSource = "saved" | "built_in" | "env" | null;
export type GoogleAppStatus = {
  configured: boolean; source: AppSource; kind: "web" | "desktop" | null; client_id: string | null;
  redirect_uri: string | null; problem: string | null; web_redirect_uri: string;
  enable_url?: string | null;
};
export type InstagramAppStatus = {
  configured: boolean; source: AppSource; app_id: string | null; relay_url: string | null; redirect_uri: string | null;
  relay_target: string | null; problem: string | null; direct_redirect_uri: string; https: boolean;
  shared_relay_url?: string | null;
};

export type ConnectionsResponse = {
  accounts: SocialAccount[];
  apps: { google: GoogleAppStatus; instagram: InstagramAppStatus; tiktok: SocialAppStatus; facebook: SocialAppStatus; youtube_api_key: boolean };
  zernio: { enabled: boolean; signed_in: boolean; account_id: string | null; status: string | null; accounts: number;
    free_accounts: number; price: number; monthly_usd: number; billing_url: string };
  youtube_quota_remaining: number;
  youtube_quota?: YouTubeQuota;
};

export type LiveSession = {
  id: string; status: string; protocol: string; port: number; source_id: string | null; connections: number; segments: number;
  stream_seconds: number; candidates: { start: number; end: number; score: number; text?: string }[]; retention_minutes: number;
  started_at: string | null; ended_at: string | null; created_at: string; publish_url?: string; note?: string;
};

export type LibraryItem = { id: string; kind: string; title: string; tags: string[]; license_note: string; rights_confirmed: boolean; url: string | null; created_at: string };

export type MemoryItem = { id: string; memory: string; score?: number; metadata?: Record<string, unknown> | null; created_at?: string; updated_at?: string | null };

export type KnowledgeItem = {
  id: string; topic: string | null; question: string; answer: string; providers: string[]; agreement: string | null; disagreements: string[];
  confidence: number; verification_status: string; reuse_count: number; responses: { provider?: string; model?: string; answer?: string }[] | null; created_at: string;
};

export type LearningRecord = {
  id: string; kind: string; finding: string; evidence: Record<string, unknown>; platform: string | null; confidence: number;
  limitations: string; causal_claim: boolean; strategy_id: string | null; next_experiment: string | null;
  related_publications: number; status: string; created_at: string;
};
export type Strategy = { id: string; version: number; name: string; status: string; params: Record<string, unknown>; rationale: string; parent_id: string | null; created_at: string; activated_at: string | null };
export type Experiment = {
  id: string; name: string; hypothesis: string; platform: string | null; status: string; allocation: number; metric: string; min_samples_per_arm: number;
  result: Record<string, unknown> | null; started_at: string; ended_at: string | null; control_strategy_id: string; variant_strategy_id: string;
};
export type AnalyticsSummary = {
  text: string;
  platforms: Record<string, { published_with_data: number; median_views: number; median_engagement_rate: number | null;
    top: { title: string; views: number; age_hours: number }[]; bottom: { title: string; views: number; age_hours: number }[] }>;
};
export type PublicationAnalytics = {
  id: string; platform: string; status: string; title: string; url: string | null; published_at: string | null; last_error: string | null;
  snapshots: { at: string; age_hours: number; metrics: Record<string, number>; unavailable: Record<string, string> }[];
};

export type BatchRecipe = {
  instruction: string; count: number | null; min_seconds?: number | null; max_seconds?: number | null;
  platforms: PublishPlatform[]; aspects?: string[] | null; caption_style?: string | null; focus?: string | null;
  publish: "drafts" | "approve" | "auto"; privacy: "private" | "unlisted" | "public" | null;
  schedule: { mode: "now" | "slots"; times: string[]; start_date: string | null };
};

export type WatchFolderInfo = {
  id: string; name: string; path: string; enabled: boolean; include_subfolders: boolean; after_processing: "keep" | "move";
  last_scan_at: string | null; last_error: string | null; waiting_files: number; batch_id: string | null;
};

export type BatchSummary = {
  id: string; name: string; origin: "upload" | "folder"; status: "open" | "running" | "paused" | "completed" | "cancelled";
  recipe: BatchRecipe; recipe_summary: string; next_slot: string | null; created_at: string;
  counts: { total: number; waiting: number; processing: number; ready: number; scheduled: number; published: number; attention: number; skipped: number };
  folder: WatchFolderInfo | null;
};

export type FolderListing = {
  root: string; path: string; exists: boolean; writable: boolean; videos: number;
  folders: { name: string; path: string; videos: number }[]; watched: WatchFolderInfo[];
};

/** Local AI on this PC (Connections → Local AI). */
export type LocalAIServer = {
  kind: "ollama" | "lmstudio" | "jan" | "llamacpp";
  label: string;
  url: string;
  running: boolean;
  version: string | null;
  models: { name: string; size: number | null; family: string | null; parameters: string | null }[];
  connection: { id: string; enabled: boolean; status: string; models: string[] } | null;
};

export type LocalAIStatus = {
  servers: LocalAIServer[];
  recommended: { name: string; label: string; download_gb: number; memory_gb: number; note: string; role?: string; fits?: boolean | null }[];
  memory_gb?: number | null; editorial_models?: string[];
  install_url: string;
  chat_ready: boolean;
  pulling: (JobSummary & { model: string }) | null;
  /** The small model easy jobs go to (null: none installed or switched off). */
  fast_model?: string | null; fast_suggestion?: string;
};

export type SkillTask = "select" | "edit" | "copy" | "strategy";
export type EditingSkill = {
  slug: string; name: string; category: string; tasks: SkillTask[]; keywords: string[]; always: SkillTask[];
  instructions: string; settings: Record<string, unknown>; source: "bundled" | "user"; bundled: boolean; customized: boolean;
  enabled: boolean; uses: number; last_used_at: string | null;
};

export type AutomationSource = "own_videos" | "creative_commons" | "permission_channels" | "trending_videos";
export type AutomationSettings = {
  enabled: boolean; scan_platforms: "youtube"[]; region: string; topics: string[];
  sources: AutomationSource[]; permission_channels: string[]; trending_min_seconds: number; skip_music: boolean; prefer_trending: boolean;
  run_every_hours: number; videos_per_run: number; clips_per_video: number; auto_publish: boolean;
  auto_publish_licensed: boolean; reuse_after_days: number;
  new_uploads?: boolean; own_channel?: string; new_uploads_min_minutes?: number;
};
/** Shorts Full automation made that wait for your OK (approved or skipped with one click). */
export type AutomationWaiting = {
  project_id: string; job_id: string; title: string; topic: string | null; rights: string | null; credit: string | null;
  created_at: string; shorts: { package_id: string; platform: string; title: string | null; reason: string | null }[];
};
export type AutomationRunRow = {
  id: string; trigger: string; status: string; error: string | null; started_at: string; finished_at: string | null;
  summary: {
    notes?: string[]; topics?: { name: string; score: number; why: string }[];
    picks?: { source: string; url: string | null; title: string; topic: string; rights: string; reason: string }[];
    projects?: string[]; signals?: Record<string, number>;
  };
};
export type AutomationStatus = {
  settings: AutomationSettings;
  accounts: { id: string; platform: string; display_name: string; status: string; automation: { enabled: boolean; topics: string[] } }[];
  runs: AutomationRunRow[];
  trends: { platform: string; kind: string; title: string; url: string | null; channel: string | null; views: number | null;
    velocity: number | null; keywords: string[]; license: string | null; scanned_at: string }[];
  learned: { topics?: Record<string, number>; hours?: Record<string, number[]>; posts?: number; updated_at?: string };
  waiting: AutomationWaiting[];
  own_channel?: { channel: string | null; name: string | null; looked_at: string | null };
};

/** Today's YouTube API quota: used, left, what used it and how many Shorts still fit. */
export type YouTubeQuota = {
  limit: number; used: number; remaining: number; upload_cost: number; uploads_left: number; waiting_uploads: number;
  exhausted: boolean; resets_at: string; by_operation: Record<string, number>; uploads: { used: number; limit: number };
  searches: { used: number; limit: number }; warning: string | null;
};

/** What CLIPFORGE learned from the owner's 👍 / 👎 on clips (GET /api/learning/taste). */
export type HabitsSummary = {
  enabled: boolean;
  habits: { key: string; title: string; text: string; evidence: string; value: unknown; applies: string;
    suggestion: { section: string; setting: string; value: unknown; label: string } | null }[];
  observed: Record<string, number>;
};
export type TasteSummary = {
  liked: number; disliked: number; weights: Record<string, number>; target_s: number | null; interests: number; avoid: number;
  notes: string[]; active: boolean; needs: string | null; enabled: boolean;
  reasons: { key: string; label: string; rating: number }[];
};

/** GET /settings/hardware: what encodes Shorts and recognises speech on this PC. */
export interface HardwareStatus {
  allowed: boolean;
  video: { device: "gpu" | "cpu"; label: string; tried: Record<string, string> };
  speech: { device: "gpu" | "cpu"; label: string; detail: string };
  /** 0.7.60: this PC and how the work is sized to it. */
  machine?: { ram_gb: number; cores: number; tier: "light" | "standard" | "strong" | "studio"; render_lanes: number;
    speech_threads: number; summary: string };
}

/** POST /connections/{id}/test (quick check) or the result of an account.test job (test upload). */
export interface AccountTestResult {
  ok: boolean;
  platform: string;
  mode: "check" | "upload";
  summary: string;
  steps: { label: string; ok: boolean; detail: string }[];
  reconnect: boolean;
  left_behind: string | null;
}

/** GET /guide — Get started: each step from a fresh install to the first post (services/guide.py). */
export type GuideAction = { label: string; href: string };
export type GuideStep = {
  key: string; title: string; detail: string; done: boolean;
  /** done | todo | working (under way) | problem (needs you) */
  state: "done" | "todo" | "working" | "problem";
  action: GuideAction | null; progress: { value: number; goal: number } | null;
};
export type Guide = {
  steps: GuideStep[]; extras: GuideStep[]; notes: string[]; done: number; total: number; finished: boolean;
  hidden: boolean; finished_at: string | null; next: string | null;
};

/** GET /report/day — what happened on a day (services/daily_report.py). */
export type ReportAction = { label: string; href: string } | null;
export type ReportNeed = { kind: string; title: string; detail: string; action: ReportAction };
export type ReportPost = {
  title: string; platform: string; platform_name: string; account: string | null; url: string | null; at: string;
  note: string | null; tag: string | null; views: number | null; project_id: string;
};
export type ReportFailure = {
  kind: "post" | "video" | "other"; title: string; platform: string | null; platform_name: string | null; at: string;
  why: string; code: string; fix: { what: string; action: ReportAction }; times: number; resolved: boolean;
  retry_job_id: string | null; project_id: string | null; task?: string;
};
export type ReportVideo = { project_id: string; title: string; added: boolean; shorts: number; status: string; status_label: string; at: string };
export type DayReport = {
  date: string; label: string; timezone: string; is_today: boolean; start: string; end: string; headline: string;
  /** ``posted`` counts what is live; ``in_inbox`` TikTok drafts the creator still posts from the app. */
  summary: { posted: number; in_inbox?: number; failed_posts: number; failed_videos: number; failed: number; shorts_made: number;
    videos_added: number; videos_in_progress: number; needs_you: number; views: number | null };
  needs_you: ReportNeed[]; posted: ReportPost[]; failed: ReportFailure[]; videos: ReportVideo[];
  upcoming: { title: string; platform: string; platform_name: string; at: string; project_id: string }[];
  automation: { enabled: boolean; runs: number; picked: { title: string; topic: string; rights: string; project_id: string | null }[];
    notes: string[]; failed: { at: string; why: string }[] };
};

/** 0.7.40: one clip's own editing over the project's ("Adjust" on the clip). */
/** 0.8.4: a voice-over or a dub on one clip. */
export type ClipSpeech = { mode: "over" | "dub"; language: "en" | "hi" | "ur"; gender: "female" | "male"; speed: number; text: string; original: "under" | "mute" };

export type ClipAdjust = {
  speech?: ClipSpeech; caption_script?: "spoken" | "latin";
  another_look?: boolean; edit_style?: string; template?: string; camera_moves?: "auto" | "podcast" | "still"; focus_blur?: "auto" | "on" | "off";
  text_behind?: "auto" | "on" | "off"; animations?: "auto" | "more" | "off"; keyword_icons?: "auto" | "on" | "off";
  explainer_cards?: "auto" | "on" | "off"; sound_effects?: "auto" | "full" | "soft" | "transitions" | "off";
  transitions?: "auto" | "off" | "flash" | "dip" | "blur" | "paparazzi"; bottom_blur?: "auto" | "on" | "off"; bottom_fade?: "auto" | "on" | "off";
  focus_look?: "auto" | "blur" | "dim" | "mono" | "dream" | "warm" | "cool";
  color_look?: "auto" | "none" | "cinematic" | "warm" | "cool" | "moody" | "vivid" | "film" | "bw" | "vintage";
  /** 0.8.2 */
  eye_focus?: "auto" | "on" | "off"; word_zoom?: "auto" | "on" | "off"; reactions?: "auto" | "on" | "off";
  reaction_look?: "auto" | "shock" | "dramatic" | "manga" | "glitch" | "blackout" | "alarm"; memes?: "auto" | "on" | "more" | "off";
  animated_scenes?: "auto" | "mix" | "busy" | "full" | "off"; scene_layout?: "auto" | "share" | "full";
  decoration?: "auto" | "off" | "dust" | "light_leak" | "film" | "bokeh" | "snow" | "sparks" | "vhs";
  frame?: "auto" | "off" | "rounded" | "photo" | "neon" | "film_strip" | "camcorder" | "cinema"; background_swap?: string;
  /** 0.9.0 */
  hook_text?: string; hook_seconds?: number; names?: NameOnClip[]; label?: string; picture?: HandFrame[]; clean_language?: "off" | "text" | "beep";
  aspect?: "9:16" | "1:1" | "16:9"; remove_retakes?: boolean; remove_silences?: boolean; remove_filler_words?: boolean;
  music?: string; caption_language?: string; brand?: string; adverts?: AdvertInClip[]; paid_promotion?: boolean;
};
export type NameOnClip = { name: string; role?: string; at: number; seconds: number };
/** The part of the picture the owner chose; from/to in seconds of the source video. */
export type HandFrame = { from?: number | null; to?: number | null; x: number; y: number; zoom: number; whole?: boolean };
export type AdvertInClip = { item_id: string; at: number; seconds: number; place: "banner" | "badge" | "full"; note: string };
export type StudioOptions = { moods: { key: string; label: string; about: string }[]; caption_languages: { code: string; label: string }[] };
export type LongKit = {
  titles: string[]; description: string; chapters: string[]; tags: string[];
  thumbnails: { url: string; text: string; style: string }[]; by?: string; made_at: string;
};
/** The look of one client or channel. Empty values: as in your own settings. */
export type BrandKit = {
  id: string; name: string; accent_color: string; channel_name: string; watermark_library_item_id: string | null; watermark_position: string;
  caption_font: string; caption_text_color: string; caption_highlight_color: string; template: string; edit_style: string; music: string;
  caption_language: string; names: string[]; post_ending: string; accounts: Record<string, string>;
};
