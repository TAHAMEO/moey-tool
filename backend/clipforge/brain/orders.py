"""0.8.5: the app by voice or in plain words, at once and without an AI model: "memes band karo", "sab kuch auto kar do",
"clip 2 par breaking news template lagao", "clip 1 ka look badlo", "settings kholo", "ollama connect karo".

:func:`read` turns one clear order in English, Hindi, Urdu or Hinglish into an :class:`Order`; anything else is None and goes to the
rest of the Brain (and to a connected model). :func:`carry_out` does it through the same code as the buttons, with the caller's
permissions. Nothing here posts, deletes or spends: those keep their own questions.
"""

from __future__ import annotations

import logging
import re
import uuid
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db.models import Clip, Project
from ..services import app_settings, auth, clip_edits

log = logging.getLogger(__name__)


@dataclass
class Order:
    kind: str                                   # look | setting | another_look | undo | redo | more_clips | open | cancel | connect_ai | auto | undo_setting | title …
    clips: list[int] = field(default_factory=list)   # [0]: every clip; empty: none named
    values: dict[str, Any] = field(default_factory=dict)  # settings of "clips" (or "section.key")
    says: tuple[str, str] = ("", "")            # what changes, in English and in Devanagari
    count: int = 0
    where: str = ""
    heard: list[str] = field(default_factory=list)   # the words of the message: a video can be named in it


#: words in every script -> one word
_WORDS = {w: k for k, line in {
    "clip": "klip clips klips shorts short shots reel reels क्लिप क्लिप्स शॉर्ट शॉर्ट्स रील کلپ کلپس شارٹ شارٹس ریل", "video": "vidio videos vedio वीडियो विडियो वीडियोज़ ویڈیو ویڈیوز", "memes": "meme memz mims mims मीम मीम्स میم میمز",
    "stickers": "sticker स्टिकर स्टिकर्स اسٹیکر", "zoom": "zooms zum ज़ूम जूम زوم", "sound": "sounds साउंड ساؤنڈ", "effects": "effect ifekts इफ़ेक्ट इफेक्ट इफ़ेक्ट्स इफेक्ट्स ایفیکٹ ایفیکٹس", "animations": "animation एनिमेशन اینیمیشن",
    "captions": "caption kaption subtitles subtitle कैप्शन कैप्शंस कैप्शन्स کیپشن کیپشنز", "template": "templates टेम्पलेट टेम्प्लेट ٹیمپلیٹ", "style": "styles स्टाइल اسٹائل", "look": "looks लुक لک", "music": "myuzik म्यूजिक म्यूज़िक موسیقی میوزک",
    "auto": "automatic automate ऑटो ऑटोमैटिक आटो آٹو", "settings": "setting सेटिंग सेटिंग्स سیٹنگ سیٹنگز", "background": "बैकग्राउंड بیک_گراؤنڈ", "transitions": "transition ट्रांज़िशन ٹرانزیشن", "undo": "अनडू", "ollama": "olama ulama ulema oolama ओलामा उलामा ओलमा اولاما",
    "band": "bandh bnd stop बंद बन्द बंध بند", "off": "ऑफ ऑफ़ آف", "on": "ऑन آن", "chalu": "chaalu shuru चालू शुरू चालु چالو شروع", "karo": "kro kar kr karna karen karein kardo krdo kijiye kare करो कर करना करें करदो कीजिए کرو کر کرنا کریں کیجیے",
    "do": "dou dena de dijiye दो दे देना दीजिए دو دے دیں دینا", "lagao": "laga lagado lagana lagaiye daalo dalo daal dal लगाओ लगा लगाना डालो डाल لگاؤ لگا ڈالو", "hatao": "hata hatado hatana nikalo हटाओ हटा हटाना निकालो ہٹاؤ ہٹا نکالو",
    "badlo": "badal badaldo badlna change बदलो बदल बदलना بدلو بدل", "banao": "bana banado banana bnao बनाओ बना बनाना بناؤ بنا", "kholo": "khol kholdo khulo open दिखाओ dikhao dikha खोलो खोल کھولو کھول دکھاؤ", "connect": "jodo jod jor joro link कनेक्ट जोड़ो जोड़ کنیکٹ جوڑو",
    "sab": "sabhi saare saari sari sara all every everything सब सभी सारे सारी सारा سب سارے ساری", "kuch": "कुछ کچھ", "cheez": "cheezein chiz chizen cheezen har चीज़ चीज चीज़ें हर چیز ہر", "mat": "nahi nahin nhi na mt मत नहीं नही ना न مت نہیں نہ", "aur": "और اور more", "wapas": "vapas dobara pehle revert back वापस दोबारा पहले واپس دوبارہ پہلے",
    "mein": "me main में मे میں", "par": "pe पर पे پر پہ", "ko": "को کو", "ka": "ki ke का की के کا کی کے", "is": "ye yeh isi iss this it यह ये इस इसी یہ اس اسی", "dusra": "doosra dusri doosri naya nayi another different new दूसरा दूसरी नया नई دوسرا دوسری نیا", "cancel": "kainsal कैंसिल कैंसल کینسل",
    "chahiye": "chahie chaiye चाहिए چاہیے", "awaaz": "awaz avaaz aawaz voice आवाज़ आवाज آواز", "peele": "peela peeli pila pile pili yellow पीले पीला पीली پیلے پیلا", "safed": "white सफ़ेद सफेद سفید", "laal": "lal red लाल سرخ لال", "hare": "hara hari green हरे हरा سبز ہرے", "neele": "neela nila neeli blue नीले नीला نیلے نیلا",
    "ek": "one एक ایک", "do_": "", "teen": "tin three तीन تین", "chaar": "char four चार چار", "paanch": "panch five पाँच पांच پانچ", "kaam": "काम کام", "editing": "edit एडिटिंग ایڈیٹنگ",
}.items() for w in (k, *line.split()) if w}
_NUMBERS = {"ek": 1, "do": 2, "two": 2, "teen": 3, "chaar": 4, "paanch": 5}


def _tokens(text: str) -> list[str]:
    low = (text or "").lower().replace("بیک گراؤنڈ", "بیک_گراؤنڈ").replace("b-roll", "broll").replace("b roll", "broll").replace("बी रोल", "broll")
    return [_WORDS.get(w, w) for w in re.findall(r"[\w\u0900-\u097f\u0600-\u06ff&]+", low)]


_OFF, _ON, _MORE = {"band", "off", "hatao", "remove", "disable", "without", "no", "bina"}, {"on", "chalu", "lagao", "enable", "add", "use"}, {"zyada", "extra", "aur"}
#: what must be there for something to be an order at all
_ACTS = _OFF | _ON | {"karo", "do", "badlo", "banao", "turn", "switch", "make", "set", "put", "chahiye", "mat", "try", "give", "want", "rakho", "keep"}
_ASKS = re.compile(r"\b(kya|kyun|kyu|kaise|kab|kitn\w|kahan|kaun|what|why|how|when|where|which|who|can you|could you explain|do you)\b|क्या|क्यों|कैसे|कब|کیا|کیوں|کیسے")

#: a feature -> (words, {setting: (off, on, more)}, English, Hindi)
_FEATURE = (
    (r"\bmemes\b|\bstickers\b", {"memes": ("off", "on", "more")}, "memes and stickers", "मीम और स्टिकर"),
    (r"\bzoom\b", {"word_zoom": ("off", "on", "on"), "camera_moves": ("still", "auto", "auto")}, "zooms", "ज़ूम"),
    (r"\bcamera\b", {"camera_moves": ("still", "auto", "podcast")}, "camera moves", "कैमरे की हरकत"),
    (r"\bsound effects\b|\bsfx\b|\bsound\b", {"sound_effects": ("off", "auto", "full")}, "sound effects", "साउंड इफ़ेक्ट"),
    (r"\banimations\b", {"animations": ("off", "auto", "more")}, "animations", "एनिमेशन"),
    (r"\banimated scenes?\b|\bscenes?\b", {"animated_scenes": ("off", "auto", "busy")}, "animated scenes", "एनिमेटेड सीन"),
    (r"\b(icons?|emojis?)\b", {"keyword_icons": ("off", "on", "on")}, "icons", "आइकन"),
    (r"\bexplainer( cards?)?\b", {"explainer_cards": ("off", "on", "on")}, "explainer cards", "समझाने वाले कार्ड"),
    (r"\btransitions\b", {"transitions": ("off", "auto", "auto")}, "transitions", "ट्रांज़िशन"),
    (r"\breactions?\b", {"reactions": ("off", "on", "on")}, "reaction moments", "रिऐक्शन"),
    (r"\beye focus\b|\beyes?\b", {"eye_focus": ("off", "on", "on")}, "the eye focus", "आँखों का फ़ोकस"),
    (r"\bfocus blur\b|\bbackground (blur|dhundhla)\b|\bblur\b", {"focus_blur": ("off", "on", "on")}, "the background blur", "बैकग्राउंड ब्लर"),
    (r"\btext behind\b|\bwords behind\b", {"text_behind": ("off", "on", "on")}, "words behind the speaker", "पीछे वाले शब्द"),
    (r"\bdecorations?\b", {"decoration": ("off", "auto", "auto")}, "decoration", "सजावट"),
    (r"\bbroll\b", {"visual.broll": (False, True, True)}, "B-roll pictures", "बी-रोल"),
    (r"\bprogress bar\b", {"progress_bar": (False, True, True)}, "the progress bar", "प्रोग्रेस बार"),
    (r"\bcaptions\b", {"burn_captions": (False, True, True)}, "captions", "कैप्शन"),
    (r"\bsplit screen\b", {"visual.split_screen": ("off", "auto", "on")}, "the split screen", "स्प्लिट स्क्रीन"),
)
_COLOURS = {"cinematic": ("cinematic", "सिनेमैटिक"), "dull": ("vivid", "चटक"), "feeka": ("vivid", "चटक"), "feeke": ("vivid", "चटक"), "pheeke": ("vivid", "चटक"), "फीके": ("vivid", "चटक"), "फीका": ("vivid", "चटक"), "colourful": ("vivid", "चटक"), "colorful": ("vivid", "चटक"), "warm": ("warm", "गर्म"), "warmer": ("warm", "गर्म"), "cool": ("cool", "ठंडे"), "garam": ("warm", "गर्म"), "गर्म": ("warm", "गर्म"), "गरम": ("warm", "गर्म"), "thande": ("cool", "ठंडे"), "thanda": ("cool", "ठंडे"), "ठंडे": ("cool", "ठंडे"), "cooler": ("cool", "ठंडे"), "moody": ("moody", "मूडी"), "vivid": ("vivid", "चटक"), "vintage": ("vintage", "पुराने"), "bw": ("bw", "ब्लैक एंड वाइट"), "सिनेमैटिक": ("cinematic", "सिनेमैटिक"), "विंटेज": ("vintage", "पुराने")}
_CAPTION_COLOUR = {"peele": ("#FFD60A", "yellow", "पीले"), "safed": ("#FFFFFF", "white", "सफ़ेद"), "laal": ("#FF3B30", "red", "लाल"), "hare": ("#34C759", "green", "हरे"), "neele": ("#38BDF8", "blue", "नीले")}
_PAGES = (("doctor", "/doctor", "Clip Doctor", "क्लिप डॉक्टर"), ("settings", "/settings", "Settings", "सेटिंग्स"), ("template", "/templates", "Templates", "टेम्पलेट्स"), ("schedule", "/schedule", "Schedule", "शेड्यूल"), ("editing", "/editing", "Video editing", "वीडियो एडिटिंग"),
          ("connections", "/connections", "Connections", "कनेक्शन"), ("connect", "/connections", "Connections", "कनेक्शन"), ("skills", "/skills", "Skills", "स्किल्स"), ("learning", "/learning", "Learning", "लर्निंग"), ("today", "/today", "Today", "आज"),
          ("autopilot", "/autopilot", "Autopilot", "ऑटोपायलट"), ("about", "/about", "About", "अबाउट"), ("video", "/videos", "My Videos", "मेरे वीडियो"), ("clip", "/videos", "My Videos", "मेरे वीडियो"))
_CALM = re.compile(r"\b(calm|calmer|quieter|less busy|simple|simpler|saada|sada|sadgi|seedha|sober|professional|relaxed)\b|(?<!\S)(?:सादा|सादी|शांत|सिंपल|سادہ|پرسکون)(?!\S)")
_LIVELY = re.compile(r"\b(livelier|lively|fun|funny|funnier|energetic|exciting|mazedaar|mazedar|mazaydar|mazakiya|dhamakedar|zabardast|josh|joshila|masaledar|punchy|punchier)\b|(?<!\S)(?:मज़ेदार|मजेदार|धमाकेदार|ज़बरदस्त|जोशीला|مزیدار|زبردست)(?!\S)")
_CALM_LOOK = {"memes": "off", "animations": "off", "word_zoom": "off", "camera_moves": "still", "sound_effects": "soft"}
_LIVELY_LOOK = {"memes": "more", "animations": "more", "word_zoom": "on", "camera_moves": "auto", "sound_effects": "full"}
_WHO = {"chiku": "chiku", "mishti": "mishti", "bolt": "bolt", "momo": "momo", "sheru": "sheru", "sher": "sheru", "lion": "sheru", "bhootu": "bhootu", "bhoot": "bhootu", "ghost": "bhootu", "chai": "chai", "panda": "panda", "golu": "panda", "mirchi": "mirchi", "dino": "dino", "dinosaur": "dino", "billi": "momo", "robot": "bolt",
        "पांडा": "panda", "चिकू": "chiku", "मिष्टी": "mishti", "शेरू": "sheru", "शेर": "sheru", "भूत": "bhootu", "मिर्ची": "mirchi", "डायनो": "dino", "पंडा": "panda", "بلی": "momo", "پانڈا": "panda"}


_COMMON = set(_WORDS.values()) | {"with", "from", "this", "that", "your"}


def _refs(t: list[str]) -> list[int]:
    said = " ".join(t)
    if re.search(r"\bsab (ka |ko )?(clip|video)\b|\b(clip|video) (ka )?sab\b", said):
        return [0]
    out = [int(n) for n in re.findall(r"\bclip (?:number |no |nambar )?(\d{1,2})\b", said)]
    out += [_NUMBERS[w] for w in re.findall(r"\bclip (?:number |no |nambar )?(ek|two|teen|chaar|paanch)\b", said)]
    out += [{"first": 1, "pehla": 1, "pehli": 1, "second": 2, "dusra": 2, "third": 3, "teesra": 3, "teesri": 3, "last": -1, "aakhri": -1}[w] for w in re.findall(r"\b(first|pehla|pehli|second|third|teesra|teesri|last|aakhri) clip\b", said)]
    return list(dict.fromkeys(out))


def _named(t: list[str], names: dict[str, str]) -> tuple[str, str] | None:
    """The template or style whose name is in the sentence: its longest match."""
    said, best = f" {' '.join(t)} ", None
    for key, label in names.items():
        for form in {key.replace("_", " "), re.sub(r"[^\w ]", "", label.lower())}:
            form = " ".join(_WORDS.get(w, w) for w in form.split())
            if len(form) >= 4 and f" {form} " in said and (best is None or len(form) > best[2]):
                best = (key, label, len(form))
    return best[:2] if best else None


def _wishes(text: str) -> tuple[list[Order], bool]:
    """0.8.6: every switch and slider, in any script (brain/controls.py), and whether nothing was left over."""
    from . import controls

    if found := controls.page(text):
        return [Order("open", says=found[1:], where=found[0])], True
    found, complete = controls.wishes(text)
    orders: list[Order] = []
    for wish in found:
        values = {k.removeprefix("clips."): v for k, v in wish.values.items()}
        look = all(k.startswith(("clips.", "visual.")) for k in wish.values)
        order = Order("auto", values=values) if set(values) == {"full_auto"} else Order("look" if look else "set", values=values, says=wish.says)
        if orders and orders[-1].kind == order.kind and order.kind != "auto":
            orders[-1].values |= order.values
            orders[-1].says = (f"{orders[-1].says[0]}, {order.says[0]}", f"{orders[-1].says[1]}, {order.says[1]}")
        else:
            orders.append(order)
    return orders, complete


#: 0.8.8: "check my dead shorts", "mere mare hue clips theek karo", "clip doctor chalao"
_DOCTOR = re.compile(r"\b(clip doctor|doctor) (chala\w*|chalu|run|start|shuru|laga\w*)\b|\b(run|start|use) (the )?(clip )?doctor\b|क्लिप डॉक्टर (चला|चालू|शुरू|लगा)|کلپ ڈاکٹر (چلا|چالو|شروع|لگا)"
                     r"|\b(find|check|revive|fix|repair|save|bring back)\b.{0,20}\b(dead|dying|flopp?ed|stuck) (shorts?|clips?|videos?|reels?)\b|\bbring (my )?(dead |old )?(shorts?|clips?|videos?) back to life\b"
                     r"|\b(mar[ei] h(?:ue|ui)|dead|flop) .{0,8}(shorts?|clips?|videos?)\b.{0,30}\b(theek|thik|check|zinda|dekho|dhoo?ndh?o|nikalo|jagao|bachao|find)\b|(मरे|मरी|डेड|फ़्लॉप|फ्लॉप) .{0,8}(शॉर्ट|क्लिप|वीडियो).{0,30}(ठीक|चेक|ज़िंदा|जिंदा|देखो|ढूँढ|ढूंढ|बचा)"
                     r"|(مرے|مری|ڈیڈ|فلاپ) .{0,8}(شارٹ|کلپ|ویڈیو).{0,30}(ٹھیک|چیک|زندہ|دیکھو|ڈھونڈ|بچا)", re.IGNORECASE)


def read(text: str, *, custom_templates: list | None = None, custom_styles: list | None = None) -> Order | None:
    """The one clear order in ``text``; None for a question, talk, or anything less clear."""
    if not text or len(text) > 160 or re.search(r"https?://", text) or text.strip().endswith(("?", "؟")) or _ASKS.search(text.lower()):
        return None
    t = _tokens(text)
    said, words = " ".join(t), set(t)
    refs = _refs(t)
    if not t or len(t) > 18:
        return None
    if _DOCTOR.search(text):
        return Order("doctor", says=("Clip Doctor", "क्लिप डॉक्टर"), where="/doctor")
    if words & {"remember", "yaad", "forget", "prefer", "audience", "याद", "یاد"}:
        return None  # something to keep in mind, not to do now
    if words & {"publish", "post", "upload", "schedule"} and "kholo" not in words:
        return None  # posting has its own rules
    if ("ollama" in words or re.search(r"\b(local|lokal) (ai|model)\b", said)) and words & {"connect", "karo", "chalu", "on", "use", "lagao", "enable"} and not words & _OFF:
        return Order("connect_ai")
    if m := re.search(r"\bkholo\b", said):
        for word, href, en, hi in _PAGES:
            if word in words and not refs:
                return Order("open", says=(en, hi), where=href)
        del m
    if "cancel" in words and refs in ([], [0]) and words & {"video", "is", "kaam", "current", "karo", "job", "rendering"} | ({"cancel"} if len(t) <= 2 else set()):
        return Order("cancel", count=0 if "sab" in words or refs else 1)
    if re.search(r"\bban (jao|ja)\b|\bbecome\b|\bcharacter\b|\bबन जाओ\b|बन जा|بن جاؤ", said) and (who := next((_WHO[w] for w in t if w in _WHO), None)):
        return Order("character", values={"character": who})
    if not words & _ACTS and "undo" not in words and "wapas" not in words:
        return None
    # everything on Auto
    if "auto" in words and not refs and (words & {"sab", "kuch", "cheez", "editing"} or re.search(r"\bfull auto\b|\bauto (editing|mode)\b", said)) and not words & {"captions", "template", "memes"}:
        off = bool(words & (_OFF | {"mat"}))
        return Order("auto", values={"full_auto": not off})
    # one clip again, or as it was
    if refs or "is" in words and "clip" in words:
        if "undo" in words or "wapas" in words and words & {"karo", "do", "jaisa", "banao", "lao"} and not words & {"on", "chalu"}:
            return Order("undo", refs)
        if "redo" in words:
            return Order("redo", refs)
    look = "look" in words or "style" in words or "design" in words
    if look and words & {"dusra", "badlo", "alag"} and not _named(t, _template_names(custom_templates)) and not _named(t, _style_names(custom_styles)) and "captions" not in words:
        return Order("another_look", refs)
    if m := re.search(r"\b(\d{1,2}|ek|do|two|teen|chaar|paanch) aur (?:naya |dusra )?clip\b|\baur (\d{1,2}|ek|do|two|teen|chaar|paanch) clip\b", said):
        n = m[1] or m[2]
        return Order("more_clips", count=min(10, int(n) if n.isdigit() else _NUMBERS[n]))
    if re.fullmatch(r"(clip )?(undo)( karo| it| that| is| do)*|(is )?wapas (karo|do)( do)?|(setting )?wapas (karo|do)", said):
        return Order("undo_setting")
    turned_off = bool(words & _OFF or "mat" in words) and not (words & _OFF and "mat" in words)
    if (refs or re.search(r"\bis (?:wali |wala )?clip\b", said)) and not turned_off and not words & {"title", "captions", "music", "template"}:
        for mood, look_values, en, hi in ((_CALM, _CALM_LOOK, "calmer: no memes, zooms or animations, soft sounds", "सादी: बिना मीम, ज़ूम और एनिमेशन के, हल्के साउंड के साथ"),
                                          (_LIVELY, _LIVELY_LOOK, "livelier: more memes and animations, zooms on the big words, more sounds", "मज़ेदार: ज़्यादा मीम, एनिमेशन, ज़ूम और साउंड के साथ")):
            if mood.search(said):
                return Order("look", refs, dict(look_values), (en, hi))
    if words & _OFF and "mat" in words:
        return None  # "memes band mat karo": leave it as it is
    if ("template" in words or look) and not turned_off:
        style = None if "captions" in words or "template" in words or "style" not in words else _named(t, _style_names(custom_styles))
        if not style and (found := _named(t, _template_names(custom_templates))):
            return Order("look", refs, {"template": found[0]}, (f"the “{found[1]}” template", f"“{found[1]}” टेम्पलेट"))
        if "captions" not in words and (found := _named(t, _style_names(custom_styles))):
            return Order("look", refs, {"edit_style": found[0]}, (f"the “{found[1]}” style", f"“{found[1]}” स्टाइल"))
    if "template" in words:
        return Order("look", refs, {"template": "none"}, ("no template", "बिना टेम्पलेट")) if turned_off else None
    if "awaaz" in words and not refs and words & (_OFF | _ON | {"mat"}) and not words & {"over", "clean", "cleanup", "video", "clip"}:
        return Order("voice", values={"voice": not turned_off})
    if "captions" in words and (c := next((w for w in t if w in _CAPTION_COLOUR), None)) and not turned_off:
        hexa, en, hi = _CAPTION_COLOUR[c]
        return Order("look", refs, {"caption_text_color": hexa}, (f"{en} captions", f"{hi} कैप्शन"))
    if (c := next((w for w in t if w in _COLOURS), None)) and not turned_off and len(t) <= 10 and not words & {"captions", "background"}:
        en, hi = _COLOURS[c]
        return Order("look", refs, {"color_look": en}, (f"{en} colours", f"{hi} रंग"))
    for pattern, settings, en, hi in _FEATURE:
        if re.search(pattern, said):
            if pattern == r"\bcaptions\b" and not words & _OFF and len(words - {"captions", "clip", "video", "mein", "ko", "ka", "se", "par", "do", "karo", "turn", "the", "sab", "from", "on", "in", "add", "please"} - _OFF - _ON - {w for w in t if w.isdigit()}) > 0:
                return None  # a caption style or something finer: the other parser
            if not turned_off and not words & (_ON | {"karo", "do", "turn", "more", "zyada", "chahiye", "auto"}):
                return None
            at = 0 if turned_off else 2 if words & _MORE else 1
            if "auto" in words and not turned_off:
                settings, at = {k: (v[0], "auto" if isinstance(v[0], str) else True, v[2]) for k, v in settings.items()}, 1
            state = (("without {}", "{} बंद"), ("with {}", "{} चालू"), ("more {}", "ज़्यादा {}"))[at]
            return Order("look", refs, {k: v[at] for k, v in settings.items()}, (state[0].format(en), state[1].format(hi)))
    return None


_JOIN = re.compile(r"\s*(?:,|،|;|\b(?:and then|and also|then|and|phir|uske baad|aur phir|aur)\b|(?<!\S)(?:और|फिर|और फिर|اور|پھر)(?!\S))\s*", re.IGNORECASE)


_FILLER = {"kuch", "karo", "please", "zara", "jaldi", "thoda", "do", "something", "plz", "yaar", "bhai", "thanks", "shukriya"}


def read_all(text: str, *, custom_templates: list | None = None, custom_styles: list | None = None) -> tuple[list[Order], bool]:
    """Every order in one message ("clip 1 ke memes hata do aur rang garam kar do"), and whether all of it was understood. A part
    without a clip number means the clip named before it."""
    names = {"custom_templates": custom_templates, "custom_styles": custom_styles}
    refs = _refs(_tokens(text or ""))
    mine, all_of_it = _wishes(text) if text else ([], False)
    fits = mine and (refs != [0] or any(o.kind != "look" or o.values.keys() & {"default_count", "length_mode"} for o in mine))
    for order in mine:
        order.heard = _tokens(text)
    if fits and all_of_it:
        return mine, True
    found, complete = _by_part(text, names)
    return (mine, False) if fits and not complete else (found, complete)


def _by_part(text: str, names: dict) -> tuple[list[Order], bool]:
    parts = [p for p in _JOIN.split(text or "") if p.strip()]
    whole = read(text, **names)
    heard = _tokens(text)
    if whole:
        whole.heard = heard
    if len(parts) < 2 or whole is not None and whole.kind == "more_clips":
        return ([whole] if whole else []), whole is not None
    found, clips, complete, off = [], [], True, False
    for part in parts:
        said = set(_tokens(part))
        order = read(part, **names) or (None if said & _ACTS else read(f"{part} {'band karo' if off else 'karo'}", **names))
        off = bool(said & _OFF or "mat" in said) or off and not said & _ACTS
        if order is None:
            mood = " ".join(_tokens(part))  # "make clip 1 calmer and less busy": the same wish twice
            complete = complete and (len(_tokens(part)) < 2 or bool(found) and set(mood.split()) <= _FILLER or bool(found and len(mood.split()) < 4 and "title" not in mood and (_CALM.search(mood) or _LIVELY.search(mood))))
            clips = _refs(_tokens(part)) or clips
            continue
        if order.kind in ("look", "undo", "redo", "another_look"):
            clips = order.clips = order.clips or clips
        found.append(order)
    if not found:
        return ([whole] if whole else []), whole is not None
    for order in found:
        order.heard = heard
    merged: list[Order] = []
    for order in found:  # several changes to the same clip are one new video, not three
        last = merged[-1] if merged else None
        if last and last.kind == order.kind == "look" and last.clips == order.clips:
            last.values |= order.values
            last.says = (f"{last.says[0]}, {order.says[0]}", f"{last.says[1]}, {order.says[1]}")
        else:
            merged.append(order)
    return merged, complete


def _template_names(custom: list | None) -> dict[str, str]:
    from .. import templates

    return {k: getattr(v, "label", "") or getattr(v, "name", "") or k for k, v in templates.all_templates(custom or []).items()}


def _style_names(custom: list | None) -> dict[str, str]:
    from .. import styles

    return {k: getattr(v, "label", "") or getattr(v, "name", "") or k for k, v in styles.all_styles(custom or []).items()}


#: what one clip can have of its own (api/routes/projects.py ClipAdjust); the rest are settings for the clips to come
_CLIP_OWN = {"template", "edit_style", "camera_moves", "focus_blur", "text_behind", "animations", "keyword_icons", "explainer_cards", "sound_effects", "transitions", "color_look", "eye_focus", "word_zoom", "reactions", "memes", "animated_scenes", "decoration"}


# ------------------------------------------------------------------ doing it
def carry_out(db: Session, order: Order, *, user_id: uuid.UUID, role: str, conversation_id: str | None, hindi: bool, female: bool = False,
              project_id: str | None = None) -> dict:
    """Do it. ``{"text", "cards", "actions"}``; the text says what really happened."""
    out: dict[str, Any] = {"text": "", "cards": [], "actions": []}

    def say(en: str, hi: str) -> dict:
        out["text"] = hi if hindi else en
        return out
    en, hi = order.says
    done = ("कर दिया", "कर दी")[0]
    settings_order = order.kind in ("set", "auto", "voice", "character", "undo_setting", "connect_ai") or order.kind == "look" and not order.clips
    if not auth.role_at_least(role, "admin" if settings_order else "editor") and order.kind != "open":
        return say("Only an admin can change that." if settings_order else "Only an editor can change clips.", "ये बदलने की इजाज़त आपके अकाउंट को नहीं है।")
    if order.kind == "open":
        out["cards"] = [{"type": "link", "href": order.where, "label": f"Open {en}", "go": True}]
        return say(f"Opening {en}.", f"लीजिए, {hi} खोल {'रही' if female else 'रहा'} हूँ।")
    if order.kind == "doctor":
        from ..doctor import service as doctor
        from ..jobs import queue

        out["cards"] = [{"type": "link", "href": order.where, "label": "Open Clip Doctor", "go": True}]
        if not doctor.channels(db):
            return say("Clip Doctor needs your YouTube channel first: connect it under Settings, Accounts. Until then you can give it one Short as a file.",
                       "Clip Doctor को पहले आपका यूट्यूब चैनल चाहिए: Settings के Accounts में जोड़ दीजिए। तब तक आप एक शॉर्ट की फ़ाइल दे सकते हैं।")
        queue.enqueue(db, "doctor.scan", {"by_hand": True}, dedupe_key="doctor-scan", user_id=user_id, priority=50, max_attempts=2, status_label="Looking through your channel")
        out["actions"] = [{"step": "Clip Doctor", "detail": "Looking through your channel"}]
        return say("I'm looking through your channel for Shorts that got stuck. They show up in Clip Doctor, and nothing is posted without your yes.",
                   f"मैं आपके चैनल में वो शॉर्ट्स ढूँढ {'रही' if female else 'रहा'} हूँ जो अटक गए। वो Clip Doctor में दिखेंगे, और आपकी हाँ के बिना कुछ पोस्ट नहीं होगा।")
    if order.kind == "connect_ai":
        return _connect_ai(db, out, say)
    if order.kind == "auto":
        on = order.values["full_auto"]
        app_settings.update_section(db, "clips", {"full_auto": on}, user_id=user_id)
        out["actions"] = [{"step": "Everything on Auto" if on else "Auto is off", "detail": "Video editing"}]
        out["cards"] = [{"type": "link", "href": "/editing", "label": "Open Video editing"}]
        return say("Everything is on Auto now. I look at each video and choose its style, captions, colours, sound and effects." if on else "Auto is off. Your own choices in Video editing count again.",
                   "सब कुछ ऑटो पर है। हर वीडियो को देखकर उसका स्टाइल, कैप्शन, रंग, साउंड और इफ़ेक्ट मैं ख़ुद चुनूँ" + ("गी।" if female else "गा।") if on else f"ऑटो बंद {done}। अब वीडियो एडिटिंग में आपकी अपनी पसंद चलेगी।")
    if order.kind == "character":
        app_settings.update_section(db, "companion", order.values, user_id=user_id)
        out["actions"] = [{"step": "Changed the character", "detail": order.values["character"]}]
        return say("Ta-da! How do I look?", "लीजिए, बदल गया! कैसा लग रहा हूँ?".replace("गया", "गई").replace("कैसा", "कैसी").replace("रहा", "रही") if app_settings.get_section(db, "companion").character in ("mishti", "momo", "chai", "mirchi") else "लीजिए, बदल गया! कैसा लग रहा हूँ?")
    if order.kind == "voice":
        app_settings.update_section(db, "companion", order.values, user_id=user_id)
        on = order.values["voice"]
        return say("I'll speak aloud." if on else "Okay, I'll only write.", ("अब मैं बोलकर जवाब दूँ" if on else "ठीक है, अब मैं सिर्फ़ लिखूँ") + ("गी।" if female else "गा।"))
    if order.kind == "undo_setting":
        from .assistant import _undo_settings

        result = _undo_settings(user_id)
        out["actions"] = result["done"]
        return say("Done: " + "; ".join(d["detail"] for d in result["done"]) if result["done"] else " ".join(result["problems"]), "ठीक है, पिछला बदलाव वापस कर दिया।" if result["done"] else "मेरा कोई बदलाव वापस करने को नहीं है। किसी क्लिप के लिए बोलिए: क्लिप 1 वापस करो।")
    if order.kind == "cancel":
        return _cancel(db, order, out, say)
    if order.kind == "set" or order.kind == "look" and not order.clips:
        return _settings(db, order, out, say, user_id, female)
    return _clips(db, order, out, say, user_id, conversation_id, project_id)


def _settings(db: Session, order: Order, out: dict, say, user_id: uuid.UUID, female: bool = False) -> dict:
    from ..security.audit import audit

    before, patches = {}, {}
    for name, value in order.values.items():
        section, _, key = name.rpartition(".")
        patches.setdefault(section or "clips", {})[key] = value
    for section, patch in patches.items():
        old = app_settings.get_section(db, section).model_dump()
        for key, value in patch.items():  # a little more or less than now
            if isinstance(value, tuple):
                _by, step, least, most = value
                patch[key] = round(min(most, max(least, old[key] + step)), 2)
        if patch.items() <= old.items() and any(isinstance(v, tuple) for v in order.values.values()):
            return say("That is as far as it goes already.", "ये पहले से ही आख़िरी हद पर है।")
        before[section] = {k: old.get(k) for k in patch}
        app_settings.update_section(db, section, patch, user_id=user_id)
        for key, value in patch.items():
            audit(db, "ai.settings.update", user_id=user_id, target_type="settings", target_id=section, details={"key": key, "before": before[section][key], "after": value})
        out["cards"].append({"type": "settings_changed", "section": section, "patch": patch, "undo": before[section]})
    out["actions"] = [{"step": "Changed a setting", "detail": order.says[0]}]
    if order.kind == "set":
        line = order.says[1]
        for man, woman in (("ऊँगा", "ऊँगी"), ("ूँगा", "ूँगी"), ("चुनूँगा", "चुनूँगी")):
            line = line.replace(man, woman) if female else line
        return say(f"Done: {order.says[0]}.", f"हो गया: {line}।")
    return say(f"Done: {order.says[0]}, from the next video on. For a clip you already have, say “clip 1” with it.", f"हो गया: अगली वीडियो से {order.says[1]}। जो क्लिप बन चुकी है उसके लिए साथ में “क्लिप 1” बोलिए।")


def _short(title: str | None) -> str:
    return re.sub(r"\.(mp4|mov|mkv|webm|avi|m4v)$", "", title or "", flags=re.IGNORECASE)


def _named_in(title: str | None, words: set[str]) -> bool:
    name = {w for w in _tokens(re.sub(r"[_\-.]", " ", _short(title))) if len(w) >= 3 and w not in _COMMON}
    return bool(name) and name <= {part for w in words for part in w.split("_")}


def _which_video(db: Session, order: Order, conversation_id: str | None) -> Project | None:
    """The video an order about clips means: the one named in it, the one this chat is about, else the newest that has clips."""
    from . import assistant

    made = select(Project).join(Clip, Clip.project_id == Project.id).group_by(Project.id).order_by(Project.created_at.desc()).limit(40)
    ready = list(db.execute(made).scalars())
    words = set(order.heard)
    for project in ready:
        if _named_in(project.title, words):
            return project
    focus = assistant.focus_project(db, conversation_id)
    return focus if focus is None or not ready or any(p.id == focus.id for p in ready) else ready[0]


def _clips(db: Session, order: Order, out: dict, say, user_id: uuid.UUID, conversation_id: str | None, project_id: str | None = None) -> dict:
    from . import assistant

    project = db.get(Project, uuid.UUID(project_id)) if project_id else _which_video(db, order, conversation_id)
    if project is None:
        return say("There is no video yet. Send me one first.", "अभी कोई वीडियो नहीं है। पहले एक वीडियो भेजिए।")
    link = {"type": "link", "href": f"/videos/{project.id}", "label": "Open the project"}
    try:
        if order.kind == "more_clips":
            made = clip_edits.auto_clips(db, project, count=order.count, user_id=user_id)
            out["cards"] = [link]
            out["actions"] = [{"step": "New clip", "detail": f"{clip.start_s:.0f}-{clip.end_s:.0f} s"} for clip, _job in made]
            n = len(made)
            short = "" if n == order.count else " That is all I found."
            return say(f"I'm making {n} more from “{_short(project.title)}”.{short}", f"इसी वीडियो से {n} और बना रहा हूँ।" + ("" if n == order.count else " इतने ही नए अच्छे पल मिले।"))
        refs = order.clips or [None]
        targets: list[Clip] = []
        for ref in refs:
            targets += assistant._clips_for(db, str(project.id), ref)
        if order.clips and not targets:
            return say(f"There is no clip {order.clips[0]} in “{_short(project.title)}”.", f"इस वीडियो में क्लिप {order.clips[0]} नहीं है।")
        if not order.clips and len(targets) != 1:
            if not targets:
                return say("This video has no clips yet.", "इस वीडियो की अभी कोई क्लिप नहीं बनी।")
            return say(f"Which one? “{_short(project.title)}” has clips 1 to {len(targets)}.", f"कौन सी? इस वीडियो की {len(targets)} क्लिप हैं। जैसे बोलिए: क्लिप 1।")
        names = "all clips" if order.clips == [0] and len(targets) > 1 else ", ".join(f"clip {c.rank}" for c in targets)
        names_hi = "सब क्लिप" if order.clips == [0] and len(targets) > 1 else "क्लिप " + ", ".join(str(c.rank) for c in targets)
        later = {}
        for clip in targets:
            if order.kind in ("undo", "redo"):
                clip_edits.step_version(db, clip, redo=order.kind == "redo", user_id=user_id)
            elif order.kind == "another_look":
                clip_edits.edit_clip(db, clip, adjust={"another_look": True}, user_id=user_id)
            else:
                own = {k: v for k, v in order.values.items() if k in _CLIP_OWN}
                later = {k: v for k, v in order.values.items() if k not in _CLIP_OWN and k != "burn_captions"}
                burn = order.values.get("burn_captions")
                if own or burn is not None:
                    clip_edits.edit_clip(db, clip, adjust=own or None, burn_captions=burn, user_id=user_id)
        if later and order.kind == "look":
            _settings(db, Order("look", [], later, order.says), {"cards": out["cards"], "actions": []}, lambda *_a: {}, user_id)
            for clip in targets:
                clip_edits.edit_clip(db, clip, force_render=True, user_id=user_id)
    except clip_edits.EditError as exc:
        db.rollback()
        return say(str(exc), "ये क्लिप अभी बन रही है। बन जाए तो दोबारा बोलिए।" if "being made" in str(exc) else f"ये नहीं हो पाया: {exc}")
    out["cards"].append(link)
    what = {"undo": ("as it was before", "पहले जैसी"), "redo": ("with the change again", "बदलाव के साथ"), "another_look": ("with another look", "नए लुक में")}.get(order.kind, order.says)
    out["actions"] = [{"step": f"Clip {c.rank}", "detail": what[0]} for c in targets]
    return say(f"On it: {names} of “{_short(project.title)}”, {what[0]}. I'll tell you when it's ready.", f"ठीक है, “{_short(project.title)}” की {names_hi}: {what[1]}। बन जाए तो बताऊँगा।")


def _cancel(db: Session, order: Order, out: dict, say) -> dict:
    from ..jobs import queue
    from . import companion

    running = [w for w in companion.working_on(db, 20)]
    if not running:
        return say("Nothing is being made right now.", "अभी कुछ बन ही नहीं रहा।")
    named = [w for w in running if _named_in(w["title"], set(order.heard))]
    if order.count and not named and len(running) > 1 and not running[1]["queued"]:
        return say("Several are being made: " + ", ".join(f"“{w['title']}”" for w in running[:5]) + ". Cancel the one you mean in My Videos, or say “cancel all videos”.", "कई बन रहे हैं। जो रोकना है उसे मेरे वीडियो में कैंसिल कीजिए, या बोलिए: सब वीडियो कैंसिल करो।")
    chosen = named or (running[:1] if order.count else running)
    for w in chosen:
        queue.cancel(db, uuid.UUID(w["job_id"]))
    out["actions"] = [{"step": "Cancelled", "detail": w["title"]} for w in chosen]
    out["cards"] = [{"type": "link", "href": "/videos", "label": "Open My Videos"}]
    return say(f"Cancelled: {', '.join('“' + w['title'] + '”' for w in chosen)}. You can start it again in My Videos.", f"कैंसिल कर दिया: {', '.join('“' + w['title'] + '”' for w in chosen)}। मेरे वीडियो में दोबारा चला सकते हैं।")


def _connect_ai(db: Session, out: dict, say) -> dict:
    from ..providers import local_ai

    page = {"type": "link", "href": "/connections#local-ai", "label": "Open Local AI"}
    out["cards"] = [page]
    found = local_ai._probe(local_ai.server("ollama"), 1.5)
    if not found["running"]:
        return say("Ollama isn't running on this PC. Install it once from ollama.com (free), open it, and say it again.", "Ollama इस कंप्यूटर पर चल नहीं रहा। एक बार ollama.com से इंस्टॉल करके खोल दीजिए, वो फ़्री है, फिर मुझसे दोबारा कहिए।")
    if not found["models"]:
        return say("Ollama is running but has no model yet. Press “Download” on the next page; qwen2.5:3b (1.9 GB) is enough to begin.", "Ollama चल रहा है, पर उसमें अभी मॉडल नहीं है। अगले पेज पर डाउनलोड दबाइए, शुरू में qwen2.5:3b काफ़ी है, 1.9 GB का।")
    _conn, report = local_ai.connect(db, "ollama")
    if report and not report.get("ok"):
        return say(f"Ollama answered, but the test failed: {report.get('error')}", f"Ollama मिला, पर टेस्ट नहीं चला: {report.get('error')}")
    names = ", ".join(m["name"] for m in found["models"][:3])
    out["actions"] = [{"step": "Connected Ollama", "detail": names}]
    return say(f"Connected to Ollama ({names}). Now we can talk about anything, and I understand longer orders too.", f"Ollama से जुड़ गया: {names}। अब हम किसी भी बारे में बात कर सकते हैं, और लंबे काम भी समझ आएँगे।")
