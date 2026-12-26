"""Your own template or caption style, made for you (0.8.5):

``from_words``   "big yellow words, black outline, comic font, fast, with memes" (English, Hindi, Urdu, any spelling);
``from_video``   a finished Short whose look you like: the layout, the words' place and colours, how often it cuts and its
                 colours are measured, and the nearest look CLIPFORGE can make is put together. Nothing of the video
                 itself is kept or used: no picture, no sound, no font file.
``from_file``    a ``.cftemplate``, a style file, or either of them inside a chat answer.

Each returns a draft and, in words, what was understood; the owner looks at it, changes it and saves it.
"""

from __future__ import annotations

import colorsys
import json
import re
from pathlib import Path

from .styles import StyleSpec
from .templates import Template

COLOURS = {
    "#FFE500": "yellow peela peeli pila pili peele pile zard", "#FF3B30": "red laal lal surkh", "#22C55E": "green hara hari hare sabz", "#2F7BFF": "blue neela neeli nila nili neele nile",
    "#38BDF8": "sky skyblue aasmani asmani", "#FF7A1A": "orange narangi naarangi kesari santri", "#FF4D9D": "pink gulabi", "#8B3DFF": "purple violet baingani jamuni jaamni",
    "#22D3EE": "cyan turquoise teal firozi", "#FFFFFF": "white safed safaid sufaid saphed", "#111111": "black kaala kala kaali kali kaale kale siyah", "#F5C451": "golden sunehra sunehri sona",
    "#9CA3AF": "grey gray slate silver", "#A3E635": "lime", "#8A5A34": "brown bhoora bhura", "#E11D48": "maroon crimson",
}
_COLOUR = {w: c for c, line in COLOURS.items() for w in line.split()}
_NAMES = {c: line.split()[0] for c, line in COLOURS.items()}
#: word pattern -> font; the first that is found wins
FONTS = (
    (r"hand ?writ\w*|hand ?writing|haath se|likhawat|likhai|marker", "permanent_marker"), (r"brush", "caveat_brush"), (r"typewriter|type writer|courier|script font", "courier"),
    (r"pixel|8 ?bit|arcade", "pixel"), (r"vhs|camcorder|terminal", "vt323"), (r"comic|cartoon|kartoon", "bangers"), (r"impact|meme font", "passion"),
    (r"serif|elegant|magazine|classy|shahi|royal|luxury", "dm_serif"), (r"gaming|gamer|game", "russo"), (r"futur\w*|sci ?fi|cyber\w*", "unbounded"), (r"sport\w*|cricket|gym", "teko"),
    (r"cute|bubbly|bachon|bachchon|kids", "titan"), (r"round\w*|gol\b|soft", "gabarito"), (r"tik ?tok|native", "tiktok_sans"), (r"apple|minimal\w*|clean|simple|saada|sada\b|saaf", "inter"),
    (r"horror|daravna|darawna|scary", "chango"), (r"thin|patla|patli|light font", "instrument_serif"), (r"tall|narrow|lamba|lambe|lambi|condensed", "bebas"),
    (r"heavy|thick|bold|mota|mote|moti|bhaari|bhari", "montserrat"),
)
MOTIONS = (
    (r"one word|single word|ek ek (shabd|lafz|word)|ek (shabd|lafz|word)|word by word|aik aik", "one_word"), (r"typewriter|type ho|letter by letter|harf", "typewriter"),
    (r"karaoke|fill\w*|bharta|bharte", "karaoke_fill"), (r"bounc\w*|uchhal\w*|uchal\w*|jump\w*", "bounce"), (r"bubble|chat|message", "bubble"), (r"glass|sheesh\w*|shish\w*|transparent box", "glass"),
    (r"sticker|cut ?out|paper", "sticker"), (r"wav(e|y)|lehar|lahar", "wave"), (r"shin(y|e|ing)|chamakt\w*", "shine"), (r"roll\w*|rotat\w*|ghoom\w*|ghum\w*", "roll"), (r"hack\w*|decod\w*|scrambl\w*|matrix", "decode"), (r"highlighter|marker pen|underline", "highlight"),
    (r"box around|word box|box on (the |each |every )?word|har (word|shabd|lafz) (pe|par|ke peeche) box", "word_box"), (r"box|dabba|dabbe|dibba|dibbe|patti|strip", "boxed"),
    (r"stack\w*|line by line|ek ke neeche", "stack"), (r"lyric\w*|gaan\w*|song", "lyrics"), (r"focus|blurr?y words", "focus"), (r"flip\w*|palat\w*", "flip"),
    (r"pop\w*", "word_pop"), (r"smooth\w*|aaram|gentle|calm|slow|dheem\w*|dhim\w*|shaant|shant", "smooth"), (r"glow\w*|chamak\w*|neon", "glow_word"), (r"serif|elegant|magazine", "editorial"),
)
EFFECTS = ((r"lightning|bijli", "lightning"), (r"neon", "neon"), (r"glow\w*|chamak\w*", "glow"), (r"gold\w*|sone (ka|ki|jais\w*)|sunehr\w*", "gold"), (r"chrome|metal\w*|steel|loha", "chrome"),
           (r"sunset|shaam", "sunset"), (r"\bice|icy|frozen|barf\w*", "ice"), (r"shadow|saaya|saya|parchhai", "shadow"))
LAYOUTS = ((r"split|two (people|speakers)|do (log|bande|speaker\w*)|upar neeche dono", "split"), (r"gameplay|game below|neeche (game|video)|second video|satisfying|brain ?rot", "stack"),
           (r"question card|sawa+l\w*|question on top", "title"), (r"tweet|post style|post jais\w*|like a post|round card|card", "card"), (r"headline|title (on top|upar)|upar (title|headline)|news", "headline"),
           (r"whole (picture|frame|video)|poori (video|picture|frame)|nothing cut|kuch na kate", "fit"), (r"full ?screen|poori screen", "fill"))
LOOKS = ((r"black (and|n|&) white|b ?& ?w|monochrome|shwet shyam", "bw"), (r"cinema\w*|movie|film\w* look|filmy", "cinematic"), (r"vintage|old|purana|purani|retro", "vintage"), (r"warm|garam|cozy|cosy", "warm"),
         (r"cool|cold|thand\w*", "cool"), (r"dark|moody|andhera", "moody"), (r"vivid|colou?rful|rangeen|rangin|bright colou?rs?", "vivid"))


#: English words as they are written in Hindi and Urdu letters, and the Urdu words for colours and letters
_LOAN = {w: en for en, line in {
    "font": "फॉन्ट फ़ॉन्ट फोंट فونٹ", "handwriting": "हैंडराइटिंग हैंडराइटिंग ہینڈرائٹنگ", "sound": "साउंड साउन्ड ساؤنڈ آواز आवाज़ आवाज", "camera": "कैमरा کیمرا کیمرہ", "zoom": "ज़ूम जूम زوم",
    "comic": "कॉमिक کامک", "cartoon": "कार्टून کارٹون", "neon": "नियॉन نیون", "glow": "ग्लो گلو", "box": "बॉक्स باکس", "text": "टेक्स्ट ٹیکسٹ", "background": "बैकग्राउंड बैकग्राउन्ड بیک گراؤنڈ پیچھے", "highlight": "हाइलाइट ہائی لائٹ",
    "headline": "हेडलाइन ہیڈ لائن", "title": "टाइटल ٹائٹل", "gameplay": "गेमप्ले گیم پلے", "memes": "मीम मीम्स میم میمز مزاحیہ", "funny": "मज़ेदार मजेदार फनी مزیدار", "flash": "फ्लैश फ़्लैश فلیش", "cinematic": "सिनेमैटिक سنیما فلمی",
    "typewriter": "टाइपराइटर ٹائپ رائٹر", "bold": "बोल्ड بولڈ موٹے موٹا", "simple": "सिंपल سادہ", "big": "بڑے بڑا بڑی", "small": "چھوٹے چھوٹا چھوٹی", "fast": "تیز", "slow": "آہستہ آرام", "words": "الفاظ لفظ حروف लफ़्ज़ लफ्ज़", "key": "اہم خاص",
    "yellow": "پیلے پیلا پیلی زرد", "red": "سرخ لال", "green": "سبز ہرا ہرے", "blue": "نیلا نیلے نیلی", "white": "سفید", "black": "کالا کالے کالی سیاہ", "pink": "گلابी گلابی", "orange": "نارنجی", "golden": "سنہرا سنہری", "purple": "جامنی",
    "no": "بغیر نہیں", "shadow": "शैडो سایہ شیڈو", "effects": "इफेक्ट इफ़ेक्ट इफेक्ट्स ایفیکٹ", "animation": "एनिमेशन اینیمیشن", "style": "स्टाइल سٹائل", "video": "वीडियो ویڈیو", "page": "पेज صفحہ", "outline": "आउटलाइन آؤٹ لائن"}.items() for w in line.split()}


def _roman(text: str) -> str:
    from .speech import hinglish

    text = " ".join(_LOAN.get(w.strip(".,،۔।!?؟"), w) for w in text.split())

    if re.search(r"[\u0900-\u097f]", text):
        text = hinglish.text(text)
    return " ".join(re.sub(r"[^\w#&\s]", " ", text.casefold()).split())


def _first(table, text: str) -> str | None:
    return next((value for pattern, value in table if re.search(rf"\b(?:{pattern})\b", text)), None)


#: what the colour is for, by the words around it
_TEXT = r"(text|words?|captions?|letters?|likha\w*|shabd\w*|akshar\w*|harf|huroof|lafz|alfaaz|font|subtitles?)"
_KEY = r"(key( words?)?|key ?words?|important|strong|khaas|khas|zaroori|main words?|ahem)"
_SPOKEN = r"(spoken|highlight\w*|current|active|bola\w*|bolte|jo bol\w*|chalta)"
_BACK = r"(background|page|peeche|pichhe|piche|back|backdrop)"
_EDGE = r"(outline|border|edge|kinara|kinare|stroke)"
_GLOW = r"(glow\w*|neon|chamak\w*|light)"
_BOX = r"(box|dabba|dabbe|dibba|dibbe|patti|strip|bubble)"


def _coloured(text: str) -> dict[str, str]:
    """{"text" | "key" | "spoken" | "back" | "edge" | "glow" | "box": colour} from the words next to each colour."""
    out: dict[str, str] = {}
    words = re.findall(r"#[0-9a-f]{6}\b|[^\s]+", text)
    spots = [(i, w.upper() if re.fullmatch(r"#[0-9a-f]{6}", w) else _COLOUR[w]) for i, w in enumerate(words) if w in _COLOUR or re.fullmatch(r"#[0-9a-f]{6}", w)]
    loose = []
    kinds = (("back", _BACK), ("edge", _EDGE), ("glow", _GLOW), ("key", _KEY), ("spoken", _SPOKEN), ("box", _BOX), ("text", _TEXT))
    for n, (i, colour) in enumerate(spots):
        end = spots[n + 1][0] if n + 1 < len(spots) else len(words)
        start = spots[n - 1][0] + 1 if n else 0
        if words[i:i + 3] in (["black", "and", "white"], ["black", "&", "white"], ["black", "n", "white"]) or n and words[i - 2:i] in (["black", "and"], ["black", "&"], ["black", "n"]):
            continue
        best = None                                       # (how far, after or before, what): the nearest word decides
        for far in range(1, 5):
            for at, side in ((i + far, 0), (i - far, 1)):
                if best is None and start <= at < end:
                    pair = " ".join(words[at:at + 2])
                    best = next(((far, side, k) for k, p in kinds if re.match(rf"{p}\b", pair)), None)
        if best and best[2] not in out:
            out[best[2]] = colour
        else:
            loose.append(colour)
    for colour in loose:  # "yellow and green": the spoken word first, then the key words
        for free in ("spoken", "key", "text"):
            if free not in out:
                out[free] = colour
                break
    return out


def from_words(text: str, *, template: bool = True, name: str = "") -> tuple[dict, list[str]]:
    """(draft, what was understood). The draft is a Template's fields, or a StyleSpec's without ``template``."""
    low = _roman(text)
    found: list[str] = []
    style: dict = {}
    colours = _coloured(low)
    if "text" in colours and "spoken" not in colours and colours["text"] != "#FFFFFF":
        # "yellow words": the words are yellow; what is being said stands out in white (or yellow on dark letters)
        style.update(text_color=colours["text"], highlight_color="#FFFFFF" if colours["text"] != "#111111" else "#FFE500")
        found.append(f"{_NAMES.get(colours['text'], colours['text'])} words")
    elif "text" in colours:
        style["text_color"] = colours["text"]
        found.append(f"{_NAMES.get(colours['text'], colours['text'])} words")
    for key, field, says in (("spoken", "highlight_color", "the spoken word in"), ("key", "keyword_color", "key words in"), ("glow", "glow_color", "a glow in"), ("box", "box_color", "a box in")):
        if key in colours:
            style[field] = colours[key]
            found.append(f"{says} {_NAMES.get(colours[key], colours[key])}")
    motion, font, effect = _first(MOTIONS, low), _first(FONTS, low), _first(EFFECTS, low)
    from .media.caption_styles import STYLE_NAMES
    from .vendor.autoclip.captions import FONTS as FILES

    if "box" in colours and motion not in ("word_box", "bubble", "boxed", "glass"):
        motion = "boxed"
    if motion == "word_box" and "box" in colours:
        style["highlight_color"] = style.pop("box_color")
    if motion:
        style["caption_style"] = motion
        found.append(f"captions: {STYLE_NAMES[motion]}")
    if font:
        style["font"] = font
        found.append(f"font: {FILES[font][0]}")
    if effect is None and "glow" in colours:
        effect = "glow"
    if effect:
        style["effect"] = effect
        found.append(f"letters with {'a ' if effect in ('shadow', 'glow') else ''}{effect}")
    if re.search(r"\b(big|bade|bada|badi|bare|bara|large|huge|giant)\b", low):
        style["size"] = "large"
        found.append("large words")
    elif re.search(r"\b(small|chhot\w*|chot\w*|little|tiny)\b", low):
        style["size"] = "small"
        found.append("small words")
    if re.search(r"\b(capitals?|caps|upper ?case|bade akshar)\b", low):
        style["case"] = "upper"
        found.append("capitals")
    elif re.search(r"\b(small letters|lower ?case|sentence case|normal letters|no caps)\b", low):
        style["case"] = "sentence"
        found.append("normal letters, no capitals")
    if re.search(r"\b(no zooms?|zoom (nahi|na ho|mat)|still|static|bina zoom|without zooms?)\b", low):
        style.update(motion="off", camera="still")
        found.append("no zooms")
    elif re.search(r"\b(fast|tez|energetic|hype|quick|jaldi)\b", low):
        style.update(motion="strong", pacing=True)
        found.append("fast, strong zooms")
    elif re.search(r"\b(slow|calm|dheem\w*|dhim\w*|shaant|shant|dheer\w*|dhir\w*|aaram|sukoon|relax\w*|gentle)\b", low):
        style.update(motion="off", camera="drift")
        found.append("calm, a slow camera")
    elif re.search(r"\bzooms?\b", low):
        style["motion"] = "normal"
        found.append("zooms on strong words")
    if re.search(r"\b(no sounds?( effects?)?|without (sounds?|effects)|sound (nahi|na ho|mat)|bina (sound|awaaz|awaz)|(koi|no) sound( effects?)? (nahi|no)|sound no|(koi )?sound (nahi|na))\b", low):
        style["sfx"] = "none"
        found.append("no sound effects")
    elif re.search(r"\b(sound effects?|sounds?|sfx|dhamaka|awaaz\w*)\b", low):
        style["sfx"] = "soft" if re.search(r"\b(soft|halk\w*|light) (sound|sfx|effects?)", low) else "full"
        found.append("sound effects" if style["sfx"] == "full" else "soft sound effects")
    look = _first(LOOKS, re.sub(r"\bdark (red|blue|green|pink|purple|grey|gray)\b", "", low))
    if look:
        style["look"] = look
        found.append({"bw": "black and white picture", "cinematic": "cinema colours", "vintage": "old-tape colours", "warm": "warm colours", "cool": "cool colours", "moody": "dark, moody picture", "vivid": "strong colours"}[look])
    if re.search(r"\bflash\w*\b", low):
        style["transition"] = "flash"
        found.append("white flashes on cuts")
    if re.search(r"\b(progress bar|bar neeche|time bar)\b", low):
        style["progress_bar"] = True
        found.append("a progress bar")
    if re.search(r"\b(icons?|emojis?)\b", low):
        style["icons"] = True
        found.append("icons for what is said")
    if re.search(r"\b(behind (me|the speaker|you)|mere peeche|peeche (bade )?(words?|shabd|lafz))\b", low):
        style["text_behind"] = True
        found.append("big words behind you")
    label = (name or "").strip() or _name_in(text)
    if not template:
        style.setdefault("caption_style", "signature")
        return StyleSpec(name=label, description=text.strip()[:300], **style).model_dump(exclude_none=True), found
    style.setdefault("caption_style", "bold_pop")
    draft: dict = {"name": label, "description": text.strip()[:300], "category": "mine", "layout": "auto", "settings": {}}
    layout = _first(LAYOUTS, low)
    if layout is None and "back" in colours:
        layout = "card"
    if layout:
        draft["layout"] = layout
        found.insert(0, {"split": "two speakers, one above the other", "stack": "a second video below", "title": "the headline stays on top", "card": "the video as a card on a page",
                         "headline": "a headline above the video", "fit": "the whole picture", "fill": "full screen"}[layout])
    if layout == "title":
        draft["title"] = "question"
        draft["title_box"] = "#8B3DFF"
    if layout == "card":
        draft.update(title="post", background="#FFFFFF", title_color="#111111")
    if "back" in colours and layout in ("card", "headline"):
        dark = _dark(colours["back"])
        draft.update(background=colours["back"], title_color="#FFFFFF" if dark else "#111111", title="plain" if layout == "headline" else "post")
        found.append(f"a {_NAMES.get(colours['back'], colours['back'])} page")
    if layout == "card" and not _dark(draft["background"]):
        style.setdefault("text_color", "#111111")
        if style.get("highlight_color") in (None, "#FFFFFF", "#FFE500"):
            style["highlight_color"] = "#1D6FFF"
    options = draft["settings"]
    if re.search(r"\b(memes?|funny|mazaak|mazak|hasi|mazedar|comedy)\b", low):
        options.update(memes="more", reactions="on")
        found.append("memes and funny effects")
    if re.search(r"\b(animat\w*|animation|explainer|scenes?)\b", low):
        options["animated_scenes"] = "full" if re.search(r"\b(fully|full|poora|poori|only|sirf|faceless)\b", low) else "busy"
        found.append("animated scenes" + (" for the whole Short" if options["animated_scenes"] == "full" else ""))
    for pattern, field, value, says in ((r"dust|dhool", "decoration", "dust", "dust in the light"), (r"scratch\w*|old film", "decoration", "film", "film scratches"), (r"snow|baraf|barf", "decoration", "snow", "snow"),
                                        (r"vhs|tape", "decoration", "vhs", "tape lines"), (r"spark\w*|chingari", "decoration", "sparks", "sparks"), (r"light leak\w*", "decoration", "light_leak", "light leaks"),
                                        (r"black bars|cinema bars|letterbox", "frame", "cinema", "cinema bars"), (r"photo frame|polaroid", "frame", "photo", "an instant-photo edge"),
                                        (r"neon (frame|border)", "frame", "neon", "a neon frame"), (r"camcorder|rec\b", "frame", "camcorder", "a camcorder display")):
        if re.search(rf"\b(?:{pattern})\b", low) and field not in options:
            options[field] = value
            found.append(says)
    if seconds := re.search(r"\b(\d{2}) ?(s|sec\w*|second\w*)\b", low):
        draft["length"] = min(("20", "30", "45", "60"), key=lambda v: abs(int(v) - int(seconds.group(1))))
        found.append(f"about {draft['length']} seconds")
    draft["style"] = StyleSpec(name=label, **style).model_dump(exclude_none=True)
    return Template(**draft).model_dump(exclude_none=True), found


def _dark(colour: str) -> bool:
    r, g, b = (int(colour[i:i + 2], 16) for i in (1, 3, 5))
    return 0.3 * r + 0.59 * g + 0.11 * b < 140


def _name_in(text: str) -> str:
    said = re.search(r"\b(?:called|named|name it|naam)\s+[\"“']?([^\"”'.,\n]{2,40})", text, re.IGNORECASE)
    if said:
        return said.group(1).strip()
    return " ".join(re.sub(r"[^\w\s\u0900-\u097f-]", " ", text).split()[:4])[:60].strip().capitalize() or "My template"


# ------------------------------------------------------------------ from a finished Short
def from_video(path: Path, *, name: str = "") -> tuple[dict, list[str]]:
    """(draft, what was seen). Raises ValueError with a sentence for the owner when it can't be read."""
    import cv2
    import numpy as np

    from .media import ffmpeg_tools
    from .visual import split

    try:
        info = ffmpeg_tools.probe(path)
        length = float(info.duration_s or 0)
        if not info.width or not info.height or length < 2:
            raise ValueError
    except Exception as exc:  # whatever is wrong with it, it can't be looked at
        raise ValueError("That file could not be read as a video. Choose a finished Short (MP4, MOV, WebM), at least 2 seconds long.") from exc
    if length > 600:
        raise ValueError("That video is longer than 10 minutes. Choose one finished Short, so its style can be measured.")
    span = min(length, 40.0)
    tall = info.height > info.width * 1.2
    frames = [f for _t, f in ffmpeg_tools.sample_frames(path, fps=5.0, width=270, start_s=0.0, end_s=span)]
    if len(frames) < 8:
        raise ValueError("Too little of that video could be read. Try another file.")
    stack = np.stack(frames)                                   # RGB
    n, h, w = stack.shape[:3]
    grey = stack.astype(np.float32).mean(3)
    seen: list[str] = []

    # cuts: most of the picture becomes another one between two samples
    small = np.stack([cv2.resize(g, (32, 56), interpolation=cv2.INTER_AREA) for g in grey])
    jump = (np.abs(np.diff(small, axis=0)) > 22).mean((1, 2))
    cuts = [i for i in range(len(jump)) if jump[i] > 0.42 and (i == 0 or jump[i - 1] <= 0.42)]
    every = span / (len(cuts) + 1)
    light = grey.mean((1, 2))
    middle = float(np.median(light))
    flash = sum(1 for i in range(1, n - 1) if light[i] > 215 and light[i] > middle + 60)
    black = sum(1 for i in range(1, n - 1) if light[i] < 8 and middle > 30)

    # the page: rows (and edges) that never change and are one plain colour
    moves = np.percentile(np.abs(grey - np.median(grey, 0)), 85, axis=0)
    still_row = (moves < 5).mean(1)
    layout, page, box = "fill" if tall else "auto", None, None
    if tall:
        middle_rgb = np.median(stack, 0)                       # h, w, 3
        ends = [middle_rgb[int(h * 0.02):int(h * 0.075)], middle_rgb[int(h * 0.93):int(h * 0.985)]]
        colours = [np.median(e.reshape(-1, 3), 0) for e in ends]
        plain = all(np.abs(e - c).mean() < 9 for e, c in zip(ends, colours, strict=True)) and min(still_row[int(h * 0.02):int(h * 0.075)].min(), still_row[int(h * 0.93):int(h * 0.985)].min()) > 0.85
        blend = np.linspace(0, 1, h)[:, None]
        away = np.abs(middle_rgb - (colours[0][None] * (1 - blend) + colours[1][None] * blend)[:, None]).max(2)
        picture = _picture_rows(away, moves) if plain else None
        if picture and picture[0] > 0.1 * h and picture[1] - picture[0] < 0.75 * h:
            page = _hex(colours[0])
            if np.abs(colours[0] - colours[1]).max() > 26:
                page += "," + _hex(colours[1])
            top, bottom = picture
            side = moves[top + (bottom - top) // 4:bottom - (bottom - top) // 4]
            edge = float((side[:, :max(2, w // 45)] < 5).mean())
            layout = "card" if edge > 0.8 else "headline"
            box = (top / h, bottom / h)
        else:
            seam = _seam(grey, h)
            if seam is not None:
                faces = split.sample_faces(path, [(0.0, min(span, 12.0))], fps=1.0, max_samples=8)
                half = [[f for f in s["faces"] if f["area"] > 0.004] for s in faces]
                up, low = (sum(any((f["cy"] < seam) is above for f in s) for s in half) for above in (True, False))
                layout = "split" if min(up, low) >= max(2, len(half) // 2) else "explain" if low > up and seam < 0.5 else "stack"
    seen.append({"split": "two speakers, one above the other", "stack": "a second video below the speaker", "explain": "moving pictures above, the speaker below", "headline": "a headline above the video", "card": "the video as a card on a page",
                 "fill": "full screen", "auto": "a wide video: its colours and pace are used, the screen is Auto"}[layout])
    if page:
        seen.append("the page is " + " and ".join(_near(c) for c in page.split(",")))

    words = _caption_look(path, span, box)
    style: dict = {"caption_style": "bold_pop", "font": "montserrat"}
    if words:
        style.update({k: v for k, v in words.items() if k in ("text_color", "highlight_color", "keyword_color", "caption_style", "size", "case")})
        colours = [words["text_color"], *([words["highlight_color"]] if words.get("coloured") else [])]
        seen.append("captions in " + " and ".join(_near(c) for c in colours) + (", one or two words at a time" if words["caption_style"] in ("one_word", "word_pop") else ", a line at a time"))
    else:
        seen.append("no captions found: CLIPFORGE's bold ones are used")
    if every < 1.8:
        style.update(motion="strong", pacing=True, sfx="full")
    elif every < 3.5:
        style.update(motion="normal", pacing=True, sfx="soft")
    elif every < 7:
        style.update(motion="subtle", sfx="soft")
    else:
        style.update(motion="off", camera="drift", sfx="none")
    seen.append(f"the picture changes every {every:.1f} seconds" if cuts else "one shot without cuts")
    if flash and flash <= n * 0.12:
        style["transition"] = "flash"
        seen.append("white flashes")
    elif black and black <= n * 0.12:
        style["transition"] = "dip"
        seen.append("dips to black")

    inside = stack[:, int((box or (0, 1))[0] * h):int((box or (0, 1))[1] * h) + 1]
    hsv = cv2.cvtColor(inside.reshape(-1, w, 3), cv2.COLOR_RGB2HSV)
    lab = cv2.cvtColor(inside.reshape(-1, w, 3), cv2.COLOR_RGB2LAB)
    sat, value, warm = float(hsv[..., 1].mean()), float(hsv[..., 2].mean()), float(lab[..., 2].mean()) - 128
    look = "bw" if float((hsv[..., 1] > 40).mean()) < 0.06 else "moody" if value < 62 else "vivid" if sat > 135 and value > 110 else "warm" if warm > 14 else "cool" if warm < -9 else None
    if look:
        style["look"] = look
        seen.append({"bw": "black and white", "moody": "a dark, moody picture", "vivid": "strong colours", "warm": "warm colours", "cool": "cool colours"}[look])
    label = (name or "").strip()[:60] or "Like my sample"
    length_of = min(("20", "30", "45", "60"), key=lambda v: abs(int(v) - length)) if length <= 90 else ""
    draft = {"name": label, "description": "Made from a sample video: " + ", ".join(seen) + ".", "category": "mine", "layout": layout, "settings": {},
             "length": length_of, "style": StyleSpec(name=label, **style)}
    if page:
        dark = _dark(page.split(",")[0])
        draft.update(background=page, title="post" if layout == "card" else "plain", title_color="#FFFFFF" if dark else "#111111")
        if not words and not dark:
            draft["style"] = StyleSpec(name=label, **{**style, "text_color": "#111111", "highlight_color": "#1D6FFF"})
    draft["description"] = draft["description"][:300]
    return Template(**draft).model_dump(exclude_none=True), seen


def _picture_rows(away, moves) -> tuple[int, int] | None:
    """The first and last row of the moving picture on a page: the longest run of rows that are mostly not page
    (``away``: how far each spot is from the page's colour there)."""
    busy = ((away > 24) | (moves > 6)).mean(1) > 0.62
    best, start = None, None
    for y, on in enumerate([*busy, False]):
        if on and start is None:
            start = y
        elif not on and start is not None:
            if best is None or y - start > best[1] - best[0]:
                best = (start, y)
            start = None
    return best if best and best[1] - best[0] > len(busy) * 0.2 else None


def _seam(grey, h: int) -> float | None:
    """A straight line across the whole width that stays put near the middle: two pictures, one above the other."""
    import numpy as np

    step = np.abs(np.diff(grey, axis=1))                       # n, h-1, w
    strong = (step > 9).mean(0)                                # how often there is an edge there
    across = (strong > 0.55).mean(1)
    a, b = int(h * 0.38), int(h * 0.64)
    y = a + int(np.argmax(across[a:b]))
    return (y + 1) / h if across[y] > 0.36 else None  # words and moving pictures cover much of it; without two pictures it stays under 0.25


def _caption_look(path: Path, span: float, box: tuple[float, float] | None) -> dict | None:
    """The burned-in words: where they are, their colours, how many at a time. None when there are none."""
    import cv2
    import numpy as np

    from .media import ffmpeg_tools

    frames = [f for _t, f in ffmpeg_tools.sample_frames(path, fps=2.0, width=540, start_s=0.3, end_s=span)][:60]
    if len(frames) < 4:
        return None
    h, w = frames[0].shape[:2]
    letters, seen, plain, coloured, wide, high = [], 0, [], [], [], []
    before = None
    y0, y1 = int(h * 0.2), int(h * 0.88)
    for f in frames:
        part = f[y0:y1]
        hsv = cv2.cvtColor(part, cv2.COLOR_RGB2HSV)
        light = ((hsv[..., 2] > 225) & ((hsv[..., 1] < 38) | (hsv[..., 1] > 120))) | ((hsv[..., 2] > 190) & (hsv[..., 1] > 165))
        dark = hsv[..., 2] < 42
        found = None
        for mask, near in ((light, dark), (dark, hsv[..., 2] > 225)):
            blobs = _letters(mask.astype(np.uint8), near, w)
            if len(blobs) >= 3:
                found = (mask, blobs) if found is None or len(blobs) > len(found[1]) else found
                break
        if not found:
            before = None
            continue
        mask, blobs = found
        row = np.median([b[1] + b[3] / 2 for b in blobs])
        tall = np.median([b[3] for b in blobs])
        line = [b for b in blobs if abs(b[1] + b[3] / 2 - row) < tall * 0.8]
        if len(line) < 2:
            continue
        x0, x1 = min(b[0] for b in line), max(b[0] + b[2] for b in line)
        here = (round(row / 8), x1 - x0)
        seen += 1
        letters.append(here != before)
        before = here
        wide.append((x1 - x0) / w)
        high.append(tall / h)
        for b in line:
            cell = part[b[1]:b[1] + b[3], b[0]:b[0] + b[2]][mask[b[1]:b[1] + b[3], b[0]:b[0] + b[2]]]
            colour = np.median(cell, 0)
            (coloured if colour.max() - colour.min() > 70 else plain).append(colour)
    if seen < max(3, len(frames) * 0.3) or sum(letters) < seen * 0.25:   # a title that never changes is not a caption
        return None

    def hexed(values) -> str:
        return _hex(np.median(np.array(values), 0))

    def main_hue(values) -> list:
        hues = np.array([colorsys.rgb_to_hsv(*(v / 255))[0] for v in values])
        counts, _ = np.histogram(hues, bins=18, range=(0, 1))
        k = int(np.argmax(counts))
        return [v for v, q in zip(values, hues, strict=True) if k / 18 <= q <= (k + 1) / 18]

    text = _snap(hexed(plain)) if len(plain) >= len(coloured) * 0.25 and plain else None
    mark = _snap(hexed(main_hue(coloured))) if len(coloured) >= max(4, 0.04 * len(plain)) else None
    few = float(np.median(wide)) < 0.42
    size = float(np.median(high))
    return {"text_color": text or mark, "highlight_color": mark or ("#FFE500" if text != "#111111" else "#1D6FFF"), "coloured": bool(mark and text),
            "caption_style": "one_word" if few and size > 0.04 else "word_pop" if few else "bold_pop",
            "size": "large" if size > 0.043 else "small" if size < 0.017 else "medium"}


def _letters(mask, near, width: int) -> list[tuple[int, int, int, int]]:
    """Blobs of the size of letters whose surroundings are of the other lightness (an outline, a page)."""
    import cv2
    import numpy as np

    count, _labels, stats, _c = cv2.connectedComponentsWithStats(mask, connectivity=8)
    out = []
    ring = cv2.dilate(near.astype(np.uint8), np.ones((3, 3), np.uint8))
    for k in range(1, min(count, 900)):
        x, y, bw, bh, area = stats[k]
        if not (width * 0.022 < bh < width * 0.2 and width * 0.006 < bw < width * 0.24 and 0.16 < area / (bw * bh) < 0.93):
            continue
        a, b, c, d = max(0, y - 3), y + bh + 3, max(0, x - 3), x + bw + 3
        if ring[a:b, c:d].mean() > 0.22:
            out.append((int(x), int(y), int(bw), int(bh)))
    return out


def _hex(rgb) -> str:
    return "#{:02X}{:02X}{:02X}".format(*(round(float(v)) for v in rgb))


def _snap(colour: str) -> str:
    """Compression moves colours a little: near-white is white, near-black black."""
    r, g, b = (int(colour[i:i + 2], 16) for i in (1, 3, 5))
    if min(r, g, b) > 222:
        return "#FFFFFF"
    return "#111111" if max(r, g, b) < 48 else colour


def _near(colour: str) -> str:
    r, g, b = (int(colour[i:i + 2], 16) for i in (1, 3, 5))

    def far(c: str) -> float:
        q = [int(c[i:i + 2], 16) for i in (1, 3, 5)]
        return (r - q[0]) ** 2 + (g - q[1]) ** 2 + (b - q[2]) ** 2

    return _NAMES[min(COLOURS, key=far)]


# ------------------------------------------------------------------ from a file
def from_file(raw: str, *, filename: str = "") -> tuple[dict, list[str]]:
    """A template or a style file, also when it is wrapped in a chat answer (``` … ```). ValueError with what is wrong."""
    text = raw.strip().lstrip("\ufeff")
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    try:
        data = json.loads(fenced.group(1) if fenced else text)
    except ValueError as exc:
        try:
            data = json.loads(text[text.index("{"):text.rindex("}") + 1])
        except ValueError:
            raise ValueError("That file is not a CLIPFORGE template. Templates of other apps (CapCut and so on) only work in those apps: "
                             "save a video made with it and choose that video here instead.") from exc
    if not isinstance(data, dict):
        raise ValueError("That file is not a CLIPFORGE template.")  # noqa: TRY004 - shown to the owner
    data = {k: v for k, v in data.items() if k not in ("key", "builtin", "parts")}
    label = str(data.get("name") or Path(filename).stem or "My template").strip()[:60]
    if "style" not in data and any(k in data for k in StyleSpec.model_fields if k not in ("id", "name", "description")):
        data = {"name": label, "description": data.get("description") or "", "style": {**data, "name": label}}  # an editing style: a template around it
    if "style" not in data:
        raise ValueError("That file has no “style” in it, so it can't become a template."
                         + (" It looks like a CapCut project: save the video and choose that instead." if {"tracks", "materials"} & set(data) else ""))
    data.update(name=label, category="mine")
    if isinstance(data["style"], dict):
        data["style"].setdefault("name", label)
    dropped = []
    known = set(Template.model_fields)
    for k in [k for k in data if k not in known]:
        data.pop(k)
        dropped.append(k)
    from .templates import ALLOWED

    if isinstance(data.get("settings"), dict):
        for k in [k for k in data["settings"] if k not in ALLOWED]:
            data["settings"].pop(k)
            dropped.append(k)
    try:
        t = Template(**data)
    except ValueError as exc:
        first = exc.errors()[0] if hasattr(exc, "errors") else {"msg": str(exc), "loc": ()}
        where = " → ".join(str(x) for x in first["loc"])
        raise ValueError(f"One value in that file doesn't fit ({where or 'template'}): {str(first['msg']).removeprefix('Value error, ')}") from exc
    return t.model_dump(exclude_none=True), [f"left out, CLIPFORGE doesn't know it: {', '.join(dropped[:6])}"] if dropped else []
