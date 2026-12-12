# Local AI that finishes, an assistant with full access, and editing skills

Added 2026-11-29. Code: `backend/clipforge/providers/` (thinking, time limits),
`brain/assistant.py` + `services/settings_catalog.py` (the assistant), `skills/` (the library),
`api/routes/skills.py` and the **Skills** page.

## Why the local model "used the laptop but did nothing"

Three causes were found and fixed:

1. **Time limits made for cloud models.** Every AI decision had a 90–240 s limit. A 9B model on a
   laptop CPU needs several minutes for a long transcript, so it ran out of time, the connection was
   put on a short cooldown, and the rule-based editor did the work. (Ollama kept computing after the
   timeout, so the laptop stayed busy.) Models on this PC now get **Settings → AI → time limit per
   answer** (15 minutes by default, 1–60 min); cloud models keep the task's own limit.
2. **Requests never reached the AI.** "Make my clips 60 fps" was read as "make clips" and answered
   with "which video?". Requests about how CLIPFORGE works (frame rate, framing, captions, zooms,
   thinking, watermark, channel name, publishing, skills…) now go to the assistant.
3. **Answers were dropped.** For messages the rules couldn't classify, the assistant's reply was
   replaced by "I'm not sure how to help with that yet". The reply is now shown.

The **Local AI** card (AI Connections) shows what the model did lately: each answer's task, model,
time taken and outcome, with a hint when answers ran out of time.

## Thinking mode

**Think before answering** is on by default. Models that can reason (Qwen 3.5, DeepSeek-R1, QwQ…;
detected through Ollama's `/api/show` capabilities) work the problem through before answering —
usually better decisions, more time per answer on a CPU. The reasoning gets its own budget
(**Thinking length**: short 1,024 / normal 2,048 / long 4,096 tokens) on top of the answer's, so it
cannot use up the answer's tokens. If a model still spends everything on thinking and returns no
answer, it is asked once more without thinking. Answers are validated exactly as before.

## Small fast model for easy jobs

**Small fast model for easy jobs** (Settings → AI → Local AI, on by default) sends the easy jobs —
titles, tags, descriptions and captions (`metadata`), chapter names, understanding a chat message
(`intent`), short chat answers and memory notes — to a small model on this PC **without thinking**.
On a CPU that is seconds instead of minutes. Choosing, ranking and editing clips (Perfect 30, Funny,
re-ranking, the second look) and the assistant's actions keep the big editorial model.

The small model is the first installed of `qwen3.5:4b`, `qwen3:4b`, `llama3.2:3b`, `phi3.5`,
`gemma2:2b`, `qwen2.5:1.5b`, else the largest other installed 1.5–4.5B model (1B models are too weak
for good titles). You can name another one (`fast_model`). With no small model installed, easy jobs
use the usual model but still skip thinking; the Local AI card suggests downloading Qwen 3 4B
(about 2.5 GB, Apache-2.0). Since 0.8.0 Qwen 2.5 3B is never picked by itself: its model card lists the
Qwen Research License, which does not allow commercial use (you can still name it yourself). Every answer is validated exactly as before, and a failing model falls back as before.

## The assistant (Brain Chat) with full access

The assistant can change **any setting** (114 of them, read from the settings models with their
types, allowed values and descriptions — `services/settings_catalog.py`), and still edit clips,
titles, re-render, pause/resume and save skills.

- The prompt lists the settings sections the request is about (keywords and setting names) and an
  index of the rest; the model can ask to see another section (one extra round).
- Each value is converted to the setting's type and the whole section is validated before anything
  is applied.
- **Settings → AI → What Brain Chat may do**: *Full access* (default) applies changes at once; each
  shows a card with **Undo**, is written to the activity log with its old value, and "undo that"
  in chat puts back the last changes. *Ask me first* turns every change into a confirm card.
- Always asks first, whatever the access: allowing paid AI or raising a budget, publishing without
  approval, raising daily post limits, public posts by default, public TikTok posts, TikTok direct
  posting, posting to another platform, force publish, YouTube's made-for-kids setting, deleting
  files sooner, downloading public videos, Full automation and whose videos it uses, and the
  assistant's own access.
- When an **AI model** planned the change, it applies at once only if it is about how clips are
  chosen, cut, framed, captioned and branded, or how this PC's models run (`MODEL_MAY_CHANGE` in
  `services/settings_catalog.py`). Anything else waits for your OK. The model reads the titles and
  transcripts of the videos you work on, and whoever made a video controls those: text planted in
  one must not be able to change where, when or how your clips are posted. For the same reason a
  model never switches publishing or automation back on (say "resume publishing" yourself), and a
  skill it saves stays **off** until you read it and switch it on in Skills.
- Settings need an admin, clip changes an editor — the assistant acts with your account's role.
- Without any AI model, common changes still work: "60 fps", "turn on thinking", "whole frame",
  "kinetic captions", "call my channel …".

## Editing skills

A **skill** is a named set of editing rules the AI applies — "Hook in the first 3 seconds",
"Comedy timing", "TikTok", "Clean cuts". CLIPFORGE ships 42 of them:

| Kind of decision (`tasks`) | Where it is used | Examples |
|---|---|---|
| Choosing moments (`select`) | clip ranking, Perfect 30, Funny mode | standalone moment, hook, payoff, story arc, tips, lists, Q&A, podcasts, emotional peaks, gaming, sports, comedy timing |
| Editing (`edit`) | Brain Chat's assistant | clean cuts, tight jump cuts, filler words, framing, zooms, B-roll, frame rate, readable captions, voice clarity |
| Titles & captions (`copy`) | titles, descriptions, hashtags | honest titles, captions and hashtags, Urdu/Hindi, one skill per platform |
| Posting strategy (`strategy`) | the assistant (automation next) | trends, posting cadence, rights and reuse |

**How skills are picked**: each kind of decision has a few *core rules* that always apply (for
choosing moments: standalone, hook, payoff; for editing: clean cuts; for titles: honest titles and
hashtags; for strategy: rights). Then up to three skills whose keywords the video or the request
mentions are added, most matches first. Local embeddings only order the matches — measured on the
library, they did not separate the right skill from unrelated ones reliably enough to pick on their
own. The prompt budget is about 2,600 characters, so small local models stay fast.

**What the owner can do** (Skills page, or Brain Chat): switch any skill off, rewrite a shipped
skill in their own words (only the change is stored; *Reset to shipped* undoes it), add their own
skill, let the AI draft one from a description (validated, then reviewed before saving), and
apply a skill's recommended settings in one click (the same confirm rules as the assistant). Each
skill shows how often the AI used it — counted only when a model actually answered with it.

Skills steer decisions; they never bypass a check: every answer is still validated against its
schema and the editorial rules.

## Tests

`tests/test_fast_local_ai.py` (contract, fake Ollama): which small model is picked; easy jobs use it
without thinking while editorial jobs keep the big model with thinking; switched off restores the old
routing; without a small model easy jobs still skip thinking; the Local AI status names the model.


`tests/test_local_ai_agent.py` (12): thinking with its own budget, the retry without thinking,
the local time limit (a 2 s answer with a 1 s task limit succeeds), the activity endpoint, the
settings catalog and value conversion, full-access changes with undo, the always-ask list, ask
mode, unknown settings and roles, a settings request reaching the assistant, the extra round for
another section, and common settings without a model.
`tests/test_skills.py` (8): the library, picking, budget and counting, owner changes, the API, an
AI-drafted skill, skills in the title prompt, and a skill saved from Brain Chat.

Not verified here: real Qwen 3.5 thinking on a laptop CPU (the Ollama registry was unreachable);
the time limit and thinking budget defaults should be checked on the target PC.
