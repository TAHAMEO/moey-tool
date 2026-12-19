"""The editing skills CLIPFORGE ships with — short-form editing know-how written as rules a model can
follow. Each skill says which kind of decision it helps with (``tasks``):

* ``select``   — choosing and judging moments (clip ranking, Perfect 30, Funny mode);
* ``edit``     — how a clip is cut, framed, captioned and finished (Brain Chat's assistant);
* ``copy``     — titles, descriptions, captions and hashtags;
* ``strategy`` — what to post, where and when (automation, the assistant).

``always`` names the tasks a skill applies to every time (the core rules); otherwise a skill is
picked when the video or the request is about it (``keywords`` and meaning). ``settings`` are recommended settings the owner can
apply with one click (``section.key`` → value, validated like any settings change).

Owners can switch any skill off, rewrite it, or add their own (Skills page, or ask Brain Chat).
"""

from __future__ import annotations

BUNDLED: list[dict] = [
    # ------------------------------------------------------------------ choosing moments
    {"slug": "standalone-moment", "name": "A clip must stand on its own", "category": "selection", "tasks": ["select"],
     "always": ["select"], "keywords": ["context", "standalone", "complete"],
     "instructions": "Pick moments a stranger understands with no other context. The clip must contain its own setup and "
                     "payoff. Reject openings that lean on earlier parts (\"as I said\", \"this\", \"that one\", \"he\" with "
                     "no name) and endings that stop mid-thought. References to slides, links or things off screen "
                     "make a clip weak unless the words explain them."},
    {"slug": "hook-first-3-seconds", "name": "Hook in the first 3 seconds", "category": "hook",
     "tasks": ["select", "edit", "copy"], "always": ["select"],
     "keywords": ["hook", "opening", "start", "intro", "first line", "boring", "slow start", "engaging"],
     "instructions": "The first spoken line decides if people stay. It must open a question, make a bold claim, promise a "
                     "result or start mid-action. Cut greetings, \"so\", \"um\", \"today I want to\", throat-clearing and "
                     "setup the payoff doesn't need. The first words should be heard within 0.5-1.5 s. If the strongest "
                     "line comes later and the start is slow, lead with it (a cold open of 2-3 s) only when it stays "
                     "truthful to the context.",
     "settings": {"shorts.hook_scorer": True, "shorts.hook_reconstruct": True}},
    {"slug": "payoff-ending", "name": "End on the payoff", "category": "story", "tasks": ["select", "edit"], "always": ["select"],
     "keywords": ["ending", "end", "payoff", "conclusion", "punchline", "cut off"],
     "instructions": "End right after the payoff: the answer, the punchline, the result or the lesson. Cut trailing \"so "
                     "yeah\", \"anyway\", \"and that's it\" and the start of the next topic. Never end before the payoff "
                     "lands; keep 0.3-0.8 s after the last word (1-1.5 s after a punchline for the laugh)."},
    {"slug": "story-arc", "name": "Mini story arc", "category": "story", "tasks": ["select", "edit"],
     "keywords": ["story", "happened", "remember", "when i", "once", "time i", "experience", "journey"],
     "instructions": "A story clip needs: the situation in one line, the conflict, the turn, the lesson. Start at the "
                     "conflict, not the backstory; compress the middle; keep the turn and the lesson word for word. "
                     "30-60 s is enough for most stories."},
    {"slug": "how-to-tip", "name": "Actionable tip", "category": "selection", "tasks": ["select", "edit", "copy"],
     "keywords": ["how to", "tip", "tips", "step", "steps", "tutorial", "guide", "trick", "hack", "setup", "fix",
                  "recipe", "cooking", "diy", "make your own"],
     "instructions": "Tips win when the promise comes first (\"Do this to fix X\"), the steps are concrete and the result "
                     "is shown or stated. Cut preambles and credentials. One tip per clip; numbered steps on screen help. "
                     "End on the result, not a sign-off."},
    {"slug": "list-format", "name": "Lists and countdowns", "category": "selection", "tasks": ["select", "edit", "copy"],
     "keywords": ["things", "reasons", "ways", "mistakes", "rules", "signs", "list", "top 3", "top 5", "top 10",
                  "number one"],
     "instructions": "Say the count in the first line (\"3 mistakes…\"). Keep each item under ~8 s and cut the filler "
                     "between items. Save the strongest item for last, or open with it and promise more. Put the item "
                     "number on screen."},
    {"slug": "strong-opinion", "name": "Strong opinions and myths", "category": "selection", "tasks": ["select", "copy"],
     "keywords": ["opinion", "controversial", "hot take", "unpopular", "wrong", "myth", "truth", "overrated", "lie",
                  "nobody tells"],
     "instructions": "Clips that challenge a common belief travel far. Keep the claim AND the reason behind it — a claim cut "
                     "away from its reasoning misrepresents the speaker. Never cut so it says the opposite of what was "
                     "meant; titles must not exaggerate the claim."},
    {"slug": "question-answer", "name": "Question and answer", "category": "selection", "tasks": ["select", "edit"],
     "keywords": ["question", "asked", "why", "what", "how come", "q&a", "ama", "answer"],
     "instructions": "Open on the question — it creates the tension (keep the asker if it takes under ~5 s). Cut the "
                     "\"great question\" and the warm-up; end right after the answer's strongest line."},
    {"slug": "numbers-and-proof", "name": "Numbers and proof", "category": "selection", "tasks": ["select", "copy"],
     "keywords": ["percent", "%", "$", "million", "thousand", "data", "study", "research", "results", "revenue", "grew"],
     "instructions": "Specific numbers and proof make a clip believable and shareable. Prefer moments with a concrete "
                     "figure or result; keep the number in the opening when possible and put it on screen; never round "
                     "or change a number the speaker said."},
    {"slug": "emotional-peak", "name": "Emotional peaks", "category": "selection", "tasks": ["select", "edit"],
     "keywords": ["cry", "cries", "crying", "tears", "love", "fear", "afraid", "proud", "angry", "heart", "lost", "grief",
                  "emotional", "sad", "died", "passed away", "family", "mother", "father"],
     "instructions": "Include 3-5 s of build-up before the emotional peak and hold the reaction after it. No punch-in zooms, "
                     "sound effects or jokes in captions over a sincere moment; quieter captions read as respect."},
    {"slug": "interview-podcast", "name": "Podcasts and interviews", "category": "selection", "tasks": ["select", "edit"],
     "keywords": ["podcast", "interview", "guest", "host", "episode", "conversation", "show"],
     "instructions": "Frame whoever is speaking; use split-screen when both people react. Keep the host's question only "
                     "if the answer needs it (under ~5 s). Name the guest in the title or caption when the clip depends "
                     "on who they are. Cross-talk at a cut point: cut on the next clean sentence.",
     "settings": {"visual.split_screen": "auto"}},
    {"slug": "education-explainer", "name": "Explain one idea", "category": "selection", "tasks": ["select", "edit", "copy"],
     "keywords": ["explain", "science", "learn", "concept", "means", "because", "works", "history", "theory"],
     "instructions": "One concept per clip. Open with the surprising fact or the question the concept answers; keep the "
                     "analogy; drop tangents and caveats that need another clip. End on the takeaway in one sentence."},
    {"slug": "motivation", "name": "Motivation and mindset", "category": "selection", "tasks": ["select", "copy"],
     "keywords": ["motivation", "mindset", "success", "discipline", "dream", "goal", "hustle", "never give up", "habit"],
     "instructions": "The quotable line is the hook — open on it or build to it within 10 s. Keep the personal example that "
                     "makes it real. Avoid generic advice with no story; captions should let the key sentence breathe."},
    {"slug": "product-review", "name": "Reviews and products", "category": "selection", "tasks": ["select", "copy"],
     "keywords": ["review", "product", "unboxing", "buy", "worth", "price", "vs", "comparison", "test", "tested"],
     "instructions": "Give the verdict early (\"worth it\" / \"skip it\" and why). Show the product while it's discussed. "
                     "Keep pros AND cons — one-sided cuts mislead. Disclose sponsorships in the caption when the video "
                     "says it was sponsored."},
    {"slug": "gaming-highlights", "name": "Gaming highlights", "category": "selection", "tasks": ["select", "edit"],
     "keywords": ["game", "gaming", "stream", "streamer", "play", "kill", "win", "clutch", "boss", "rank", "match"],
     "instructions": "Pick the play plus the reaction: 2-3 s before the moment, the moment, the reaction. Loud audio spikes "
                     "and chat-worthy reactions mark peaks. Keep the face cam visible; 60 fps keeps fast motion smooth.",
     "settings": {"clips.output_fps": "60"}},
    {"slug": "sports-highlights", "name": "Sports and action", "category": "selection", "tasks": ["select", "edit"],
     "keywords": ["goal", "score", "team", "player", "match", "race", "fight", "dunk", "touchdown", "workout"],
     "instructions": "Show the build-up (2-4 s), the action and the celebration. Never cut in the middle of the motion. "
                     "60 fps for fast action. Only use footage the owner has the rights to.",
     "settings": {"clips.output_fps": "60"}},
    {"slug": "comedy-timing", "name": "Comedy timing", "category": "story", "tasks": ["select", "edit"],
     "keywords": ["funny", "joke", "laugh", "laughing", "comedy", "hilarious", "lol", "prank", "roast"],
     "instructions": "Keep the setup short but complete — without it the punchline dies. Never cut the pause before the "
                     "punchline; it is the timing. Hold 1-1.5 s of the reaction or laughter after it. Nervous or polite "
                     "laughter is not a joke. Captions must not spoil the punchline before it is said."},
    # ------------------------------------------------------------------ hooks and retention
    {"slug": "curiosity-gap", "name": "Curiosity gap", "category": "hook", "tasks": ["select", "copy"],
     "keywords": ["curiosity", "secret", "nobody", "surprising", "shocking", "reveal", "wait"],
     "instructions": "Open a loop the viewer wants closed: tease the result without giving it away, then pay it off before "
                     "the end. The title and the first-frame text should complete each other, not repeat each other. "
                     "Never promise something the clip doesn't deliver."},
    {"slug": "pattern-interrupt", "name": "Keep them watching", "category": "editing", "tasks": ["edit"],
     "keywords": ["retention", "drop off", "boring", "long", "keep watching", "swipe", "scroll", "attention", "engaging",
                  "watch time"],
     "instructions": "Change something on screen every 3-5 s on talking heads: a cut, a gentle zoom, a caption emphasis, "
                     "B-roll. Around 20-25 s, where people swipe, add a re-hook (a line that previews what's next). "
                     "Shorter is usually better: cut anything that doesn't move the point forward.",
     "settings": {"visual.pacing": True, "shorts.rehook": True}},
    {"slug": "loopable-ending", "name": "Loop the ending", "category": "story", "tasks": ["edit"],
     "keywords": ["loop", "replay", "rewatch", "seamless"],
     "instructions": "When the last line can flow into the first, end on it so the replay feels continuous (replays count "
                     "as watch time). Avoid a black final frame or a sign-off.",
     "settings": {"shorts.loop_seam": True}},
    {"slug": "cold-open", "name": "Cold open", "category": "story", "tasks": ["select", "edit"],
     "keywords": ["cold open", "teaser", "slow start", "flash forward"],
     "instructions": "If the clip starts slowly but has a striking line later, open with that line (2-3 s), then go back "
                     "to the start. The jump must be obvious and the teased line must play again in context; never "
                     "change its meaning."},
    # ------------------------------------------------------------------ cutting and finishing
    {"slug": "jump-cut-pacing", "name": "Tight jump cuts", "category": "editing", "tasks": ["edit"],
     "keywords": ["pause", "pauses", "silence", "dead air", "faster", "pacing", "tight", "slow", "jump cut"],
     "instructions": "Remove pauses longer than 0.5-0.7 s in talking heads, keeping a breath so speech still sounds "
                     "natural. Never leave a piece shorter than ~0.8 s between cuts (it stutters). A gentle 8 % zoom on "
                     "alternate jump cuts hides them; no zoom in the first 2 s.",
     "settings": {"clips.remove_silences": True, "clips.min_silence_to_cut_s": 0.6, "clips.punch_in_zoom": True,
                  "clips.min_piece_s": 0.8}},
    {"slug": "clean-audio-cuts", "name": "Clean cuts", "category": "editing", "tasks": ["edit"], "always": ["edit"],
     "keywords": ["cut", "cuts", "choppy", "clipped", "word", "words cut", "audio pop", "click"],
     "instructions": "Cut only in silence, never inside a word: keep consonant tails and breaths; snap cuts to the quietest "
                     "point; 20 ms fades on every join so nothing clicks. A cut with no clean place to land is better "
                     "skipped than forced.",
     "settings": {"clips.refine_cuts": True}},
    {"slug": "filler-words", "name": "Filler words", "category": "editing", "tasks": ["edit"],
     "keywords": ["um", "uh", "filler", "fillers", "you know", "like", "basically", "stutter"],
     "instructions": "Remove \"um\"/\"uh\" hesitations when they slow the line down, but keep natural rhythm: a few left in "
                     "sound human. Never cut words that carry meaning (\"like\" as a comparison, \"you know\" as a "
                     "question).",
     "settings": {"clips.remove_filler_words": True}},
    {"slug": "smooth-reframing", "name": "Framing people", "category": "visual", "tasks": ["edit"],
     "keywords": ["framing", "crop", "zoomed", "too close", "square", "face", "cut off", "reframe", "shaky"],
     "instructions": "Keep the speaker's eyes near the upper third; don't chase small movements (a steady frame beats a "
                     "nervous one). Square videos and close-ups look over-zoomed in 9:16: show them through a wider "
                     "window over a blurred background. Never cut off a face or on-screen text.",
     "settings": {"clips.framing": "auto"}},
    {"slug": "zoom-emphasis", "name": "Zoom for emphasis", "category": "visual", "tasks": ["edit"],
     "keywords": ["zoom", "punch in", "push in", "emphasis", "dynamic", "motion", "movement"],
     "instructions": "A slow push-in on the hook, a quick punch-in on the key line. Subtle (4-8 %) reads as professional; "
                     "constant zooming reads as gimmicky. No zooms during sincere or emotional moments.",
     "settings": {"visual.motion_effects": True, "visual.motion_intensity": "subtle"}},
    {"slug": "broll-cutaways", "name": "B-roll cutaways", "category": "visual", "tasks": ["edit"],
     "keywords": ["b-roll", "broll", "cutaway", "footage", "visuals", "show", "illustrate"],
     "instructions": "Cut away when the speaker names something concrete the viewer could see. Keep B-roll under ~30 % of "
                     "the clip and off the first second and the punchline. Only footage the owner has the rights to.",
     "settings": {"visual.broll": True}},
    {"slug": "smooth-motion", "name": "Smooth motion and frame rate", "category": "visual", "tasks": ["edit"],
     "keywords": ["fps", "frame rate", "smooth", "choppy video", "60fps", "90fps", "laggy", "stutter", "judder"],
     "instructions": "Keep the source's own frame rate (24/25/30 stay as they are; converting 25 to 30 judders). 60 fps for "
                     "gaming, sports and fast motion. Platforms play at most 60 fps — a 90 fps render is for local "
                     "screens and is uploaded as a 60 fps copy.",
     "settings": {"clips.output_fps": "source"}},
    {"slug": "readable-captions", "name": "Readable captions", "category": "captions", "tasks": ["edit"], 
     "keywords": ["caption", "captions", "subtitle", "subtitles", "text", "font", "readable"],
     "instructions": "2-5 words per caption, ONE line (a line that wraps makes the captions jump), bold sans-serif with a "
                     "heavy outline or a soft shadow. Keep captions out of the bottom ~20 % and the right edge (platform "
                     "buttons), off faces and off text already in the picture. Colour at most one word per line; the "
                     "spoken word already moves. Captions must match what is said, word for word."},
    # 0.7.20: what editors' guides teach about type, placement and the newer effects
    {"slug": "caption-typography", "name": "Caption fonts that read on a phone", "category": "captions", "tasks": ["edit"],
     "keywords": ["font", "fonts", "typeface", "typography", "bold", "thin", "script", "handwriting", "letters"],
     "instructions": "Use a bold sans-serif (Montserrat ExtraBold, Poppins, Roboto Black, Anton for tall capitals). Never "
                     "thin or light weights and no script fonts for the main captions: they vanish on busy footage. One "
                     "caption font per Short; a second, different font only for the hook or big words. CAPITALS for "
                     "energy, sentence case for calm and premium looks. Contrast first: white with a dark outline or "
                     "shadow, or dark text on a light box."},
    {"slug": "font-for-the-topic", "name": "Choose the font by the kind of Short", "category": "captions", "tasks": ["edit"],
     "keywords": ["style", "look", "vibe", "aesthetic", "gaming", "podcast", "business", "vlog", "tech", "funny"],
     "instructions": "Business and education: heavy rounded capitals (Poppins Black, Montserrat). Podcasts and interviews: "
                     "calm sentence case (Poppins, Manrope) with a soft shadow. Gaming and reactions: playful (Luckiest "
                     "Guy, Bangers, Bowlby One). Tech and premium: Apple-like clean (Inter, Manrope, Space Grotesk) with a "
                     "soft glow or smooth fade. Vlogs and stories: a marker or brush font (Permanent Marker) for the big "
                     "words only. Pick the editing style that matches, or let Auto pick it.",
     "settings": {"clips.edit_style": "auto"}},
    {"slug": "caption-placement", "name": "Where captions go", "category": "captions", "tasks": ["edit"],
     "keywords": ["position", "placement", "covered", "buttons", "safe zone", "too low", "overlap", "on top of"],
     "instructions": "Centre captions in the middle 80 % of the width, about 65-80 % down the frame. Never in the bottom "
                     "~20 % (description, buttons) or the top ~12 %. Move a line off a face, and off any text already in "
                     "the picture (a name strip, the video's own subtitles); a text hook sits above the caption line.",
     "settings": {"clips.caption_face_aware": True, "clips.hide_source_subtitles": True}},
    {"slug": "text-behind-speaker", "name": "Text behind the speaker", "category": "visual", "tasks": ["edit"],
     "keywords": ["behind", "behind the person", "depth", "text behind", "cutout", "3d text", "layered"],
     "instructions": "Put the strongest word of a moment huge behind the person: the footage, then the word, then the "
                     "person cut out on top. Use it for a few key words (a number, the topic), not every line, and on "
                     "steady talking-head shots: a fast-moving subject makes the cut-out flicker.",
     "settings": {"clips.text_behind": "on"}},
    {"slug": "bottom-focus-blur", "name": "Soft blur at the bottom", "category": "visual", "tasks": ["edit"],
     "keywords": ["blur", "focus", "gradient", "readable", "background", "depth of field", "cinematic"],
     "instructions": "A soft blur and slight darkening rising from the bottom of the frame keeps the captions steady to "
                     "read and draws the eye up to the speaker. Keep it below the captions' top; never blur the face.",
     "settings": {"clips.bottom_blur": "on"}},
    {"slug": "sound-design", "name": "Sound effects that fit", "category": "audio", "tasks": ["edit"],
     "keywords": ["sound", "sound effect", "sfx", "whoosh", "pop", "ding", "boom", "audio", "swoosh"],
     "instructions": "Sound follows what happens: a whoosh on a transition, a pop when text lands, a short hit on a "
                     "number, a riser into an answer. Keep them well under the voice, at most one every few seconds, and "
                     "never the same sound over and over. Calm and emotional Shorts get few or none.",
     "settings": {"clips.sound_effects": "auto"}},
    {"slug": "keyword-icons", "name": "Icons that explain", "category": "visual", "tasks": ["edit"],
     "keywords": ["icon", "icons", "emoji", "graphics", "motion graphics", "2d", "animation", "explain"],
     "instructions": "When a concept is said (money, time, an idea, a win), a small animated icon above the captions makes "
                     "it land without sound. One every few seconds at most, never over a face or the hook text.",
     "settings": {"clips.keyword_icons": "on"}},
    {"slug": "dialogue-animations", "name": "Animations that follow the words", "category": "visual", "tasks": ["edit"],
     "keywords": ["animation", "animations", "2d", "counter", "number", "tick", "check", "arrow", "motion graphics"],
     "instructions": "Small 2D motion graphics on the lines that matter: a said number counts up (a percentage fills a "
                     "bar), a tick draws in on \"right\", a cross on \"wrong\", an arrow rises on \"grow\", a step badge on "
                     "\"first\". Up to three a clip, never two at once, never over the hook text or a face.",
     "settings": {"clips.animations": "auto"}},
    {"slug": "end-after-the-payoff", "name": "End after the payoff", "category": "editing", "tasks": ["edit"],
     "keywords": ["ending", "end", "payoff", "complete", "cut off", "mid scene", "reaction", "landing"],
     "instructions": "A clip ends when its moment is over, not at a round number: finish the sentence, keep the laugh "
                     "after the punchline and the answer after the question, and let an action (a jump, a fall, a reveal) "
                     "play out until the shot changes. A few seconds more beats a clip that stops mid-moment.",
     "settings": {"shorts.complete_moments": True}},
    {"slug": "transitions", "name": "Transitions", "category": "editing", "tasks": ["edit"],
     "keywords": ["transition", "transitions", "flash", "fade", "cut", "jump", "whip"],
     "instructions": "Plain jump cuts on removed pauses (with a small zoom); a quick flash, dip or blur only where the "
                     "clip skips ahead in time. Overused transitions look cheap: one every five seconds at most.",
     "settings": {"clips.transitions": "auto"}},
    {"slug": "kinetic-captions", "name": "Energetic captions", "category": "captions", "tasks": ["edit"],
     "keywords": ["energetic", "hype", "fast", "kinetic", "animated", "pop", "bold"],
     "instructions": "For fast, energetic content: big phrase-by-phrase captions with power words popping as they are "
                     "said. For calm or emotional content keep them quieter.",
     "settings": {"shorts.kinetic_captions": True}},
    {"slug": "multilingual-captions", "name": "Urdu, Hindi and other languages", "category": "captions",
     "tasks": ["edit", "copy"],
     "keywords": ["urdu", "hindi", "arabic", "punjabi", "language", "translate", "roman urdu", "hinglish"],
     "instructions": "Caption in the language that is spoken; right-to-left scripts need an RTL font and alignment. Keep "
                     "code-switched words as said. Titles and hashtags in the audience's language — add English only "
                     "when the audience is mixed."},
    {"slug": "voice-clarity", "name": "Clear voice, quiet music", "category": "audio", "tasks": ["edit"],
     "keywords": ["audio", "sound", "music", "loud", "quiet", "volume", "voice", "noise"],
     "instructions": "Voice at about -14 LUFS (platform loudness). Music sits well under speech (around -22 dB) and ducks "
                     "while someone talks; no music under emotional or important lines. Only licensed music.",
     "settings": {"clips.loudness_lufs": -14.0, "clips.music_volume_db": -22.0}},
    # ------------------------------------------------------------------ titles, captions, platforms
    {"slug": "shorts-titles", "name": "Titles that get clicks honestly", "category": "titles", "tasks": ["copy"],
     "always": ["copy"], "keywords": ["title", "titles", "headline", "name"],
     "instructions": "30-50 characters, the main keyword first, then the promise or the tension (\"Pricing mistake that "
                     "costs you clients\"). Use the speaker's own strongest words. No ALL CAPS, no more than one emoji, "
                     "no claim the clip doesn't support."},
    {"slug": "hashtags-and-captions", "name": "Captions and hashtags", "category": "titles", "tasks": ["copy"],
     "always": ["copy"], "keywords": ["hashtag", "hashtags", "description", "caption text", "seo", "tags"],
     "instructions": "First line of the post caption = the hook (it shows before \"more\"). End with a question that invites "
                     "comments. 3-5 hashtags: one broad, two or three niche, one branded — relevant ones only. Mention "
                     "the source or guest when it's not the owner's own content."},
    {"slug": "platform-tiktok", "name": "TikTok", "category": "platform", "tasks": ["copy", "edit", "strategy"],
     "keywords": ["tiktok", "tik tok", "fyp"],
     "instructions": "Vertical 9:16, captions burned in, on-screen text in the first frame. Short clips (about 20-35 s) "
                     "usually hold viewers best, though longer videos are allowed. Hook in the first second. Keep the "
                     "caption short with 3-5 hashtags. Use only licensed or original sound. Post 1-3 times a day, "
                     "spaced out."},
    {"slug": "platform-reels", "name": "Instagram Reels", "category": "platform", "tasks": ["copy", "edit", "strategy"],
     "keywords": ["instagram", "reels", "reel", "insta", "ig"],
     "instructions": "9:16, 7-30 s loops do best (up to 3 min allowed). Burned-in captions; a clean cover frame; no other "
                     "platforms' watermarks. Caption: hook line first, 3-8 hashtags. Share to the feed for reach."},
    {"slug": "platform-youtube-shorts", "name": "YouTube Shorts", "category": "platform",
     "tasks": ["copy", "edit", "strategy"], "keywords": ["youtube", "shorts", "yt"],
     "instructions": "9:16, under 60 s usually performs best (up to 3 min allowed). Title 30-50 characters with the keyword "
                     "first; #shorts in the title or description. Loops and replays help; a strong last line can link "
                     "to the full video."},
    {"slug": "platform-facebook-reels", "name": "Facebook Reels", "category": "platform",
     "tasks": ["copy", "edit", "strategy"], "keywords": ["facebook", "fb", "meta"],
     "instructions": "A broader, often older audience: clear context, captions always on (many watch muted), 15-30 s, "
                     "story-driven. Caption with a plain-language hook; fewer hashtags (2-3)."},
    {"slug": "platform-pinterest", "name": "Pinterest video pins", "category": "platform",
     "tasks": ["copy", "edit", "strategy"], "keywords": ["pinterest", "pin", "pins", "idea pin"],
     "instructions": "Evergreen, useful content (how-to, recipes, DIY, style, tips) works; news and drama don't. Hook in "
                     "the first few seconds and keep most pins under a minute. Text overlay with the keyword; a "
                     "keyword-rich title (up to 100 characters) and description; a link to the full video or site."},
    # ------------------------------------------------------------------ strategy and automation
    {"slug": "trend-riding", "name": "Riding trends", "category": "growth", "tasks": ["strategy", "select"],
     "keywords": ["trend", "trending", "viral", "popular", "hot", "news"],
     "instructions": "Post about a trend within 24-48 h while it is rising. Adapt the trend to the owner's niche and voice "
                     "instead of copying it. Trending sounds only when licensed for the platform. A trend outside the "
                     "niche usually brings views but not followers."},
    {"slug": "posting-cadence", "name": "Posting cadence", "category": "growth", "tasks": ["strategy"],
     "keywords": ["schedule", "when to post", "how often", "frequency", "best time", "cadence", "grow", "growth",
                  "followers", "views", "what to post", "post more", "audience"],
     "instructions": "1-3 Shorts a day per account, spaced at least 3-4 h apart, at the hours the audience is active (learn "
                     "them from the owner's own analytics). Vary formats; don't post the same clip on two accounts of the "
                     "same platform. Consistency beats bursts."},
    {"slug": "rights-and-reuse", "name": "Rights and reuse", "category": "growth", "tasks": ["strategy", "select", "copy"],
     "always": ["strategy"], "keywords": ["rights", "copyright", "repost", "reupload", "credit", "license", "permission"],
     "instructions": "Only publish what the owner made, licensed, or has written permission to reuse (or Creative Commons "
                     "with attribution). Re-uploading other creators' videos as they are breaks platform rules and gets "
                     "accounts struck. Commentary and reactions must add real substance; credit the original creator."},
]
