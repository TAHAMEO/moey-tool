"""A picture or a font given in the chat (0.8.6): words are put on the picture, the font joins the caption fonts.

    [photo] "is par 'Never give up' likho, story ke liye"
    [photo]                    -> "What should I write on it?"  "Mehnat ka phal meetha hota hai"
    "poster style", "peela", "aur dikhao"                        (about the picture before)
    [Brand.ttf] "captions isi font mein"
"""

from __future__ import annotations

import re
import uuid
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from ..db.models import MediaAsset
from ..services import app_settings, auth, pictures
from ..storage import get_storage

FONTS = {".ttf", ".otf", ".woff", ".zip"}

_STYLES = (("behind", r"behind|(?:ke )?p(?:ee|i)+chh?e|पीछे|پیچھے"), ("poster", r"posters?|पोस्टर|پوسٹر"),
           ("editorial", r"magazine|elegant|classy|serif|मैगज़ीन|मैगजीन|میگزین"), ("cinema", r"cinema\w*|film\w*|movie|फ़िल्म\w*|फिल्म\w*|सिनेमा|فلم\w*"),
           ("clean", r"clean|simple|minimal|saaf|saada|sada|सादा|साफ़|साफ|سادہ|صاف"), ("label", r"labels?|strips?|box(?:es)?|patti\w*|डिब्बे|पट्टी|پٹی"),
           ("card", r"cards?|frames?|कार्ड|फ़्रेम|फ्रेम|کارڈ|فریم"), ("quote", r"quotes?|quotation|कोट|کوٹ"))
_SHAPES = (("9:16", r"9 ?[:x] ?16|story|stories|status|reels?|shorts?|vertical|khad[iea]|स्टोरी|स्टेटस|रील|शॉर्ट|खड़ी|اسٹوری|سٹوری|اسٹیٹس|ریل"),
           ("16:9", r"16 ?[:x] ?9|thumbnail\w*|youtube|landscape|horizontal|chaud[iea]|थंबनेल|थम्बनेल|यूट्यूब|चौड़ी|تھمب ?نیل|یوٹیوب"),
           ("1:1", r"1 ?[:x] ?1|square|chau?kor|चौकोर|स्क्वेयर|چوکور|اسکوائر"), ("4:5", r"4 ?[:x] ?5|(?:insta\w* |facebook |fb )?post|portrait|पोस्ट|پوسٹ"))
_COLOURS = (("#E11D2E", r"red|laal|lal|लाल|لال|سرخ"), ("#FFD400", r"yellow|peel[aei]|pil[aei]|पीला|पीले|पीली|پیلا|پیلے|پیلی"), ("#1D6FFF", r"blue|neel[aei]|nil[aei]|नीला|नीले|नीली|نیلا|نیلے|نیلی"),
            ("#16A34A", r"green|har[aei]|हरा|हरे|हरी|ہرا|ہرے|ہری|سبز"), ("#FF7A1A", r"orange|narangi|naranji|नारंगी|ऑरेंज|نارنجی"), ("#FF3B7F", r"pink|gulabi|गुलाबी|گلابی"),
            ("#8B5CF6", r"purple|violet|jamn[iu]|baingani|बैंगनी|जामुनी|جامنی"), ("#E0A52E", r"gold(?:en)?|sune?hr[aei]|सुनहरा|सुनहरी|सुनहरे|سنہرا|سنہری"), ("#FFFFFF", r"white|safe[d]|safaid|सफ़ेद|सफेद|سفید"),
            ("#14151A", r"black|kaal[aei]|काला|काले|काली|کالا|کالے"))
_MORE = re.compile(r"\b(more|others?|another|different|aur|koi aur|dusr[aei]|doosr[aei]|alag|next)\b|और|दूसरा|दूसरे|दूसरी|अलग|اور|دوسرا|دوسرے|دوسری|الگ", re.IGNORECASE)
_BIGGER = re.compile(r"\b(bigger|larger|big|large|bad[aei]|bar[aei])\b|बड़ा|बड़े|बड़ी|بڑا|بڑے|بڑی", re.IGNORECASE)
_SMALLER = re.compile(r"\b(smaller|small|chh?ot[aei])\b|छोटा|छोटे|छोटी|چھوٹا|چھوٹے|چھوٹی", re.IGNORECASE)
_NO = re.compile(r"^\W*(no|nahi+n?|nah?|cancel|leave it|never ?mind|rehne do|rahne do|chh?od[oi]?|chh?oro|kuch? nahi+n?|नहीं|रहने दो|छोड़ो|कुछ नहीं|نہیں|رہنے دو|چھوڑو|کچھ نہیں)\b\W*(yaar|bhai|do|it|यार|भाई|یار)?\W*$", re.IGNORECASE)

#: The words that ask for it, in every way of writing; what stands between them is the headline.
_WRITE = r"(?:likh\w*|write|put|add|place|type|daal\w*|dal(?:o|do|na)|laga\w*|लिख\w*|लिखो|लगाओ|लगा|डालो|डाल|لکھ\w*|لگا\w*|ڈال\w*)"
_ON = (r"(?:(?:is|iss|isi|us|this|it|the|that|my|mer[iae]|इस|इसके|इसी|मेरी|اس|اسی|میری)\s*)?(?:(?:photo|picture|pic|image|tasveer|tasvir|foto|फ़ोटो|फोटो|तस्वीर|इमेज|تصویر|فوٹو)\s*)?"
       r"(?:ke upar|ke uper|ke oopar|pe|par|per|mein|main|me|के ऊपर|पर|पे|में|کے اوپر|پر|پہ|میں)")
_EN_ON = r"(?:on|over|onto|across)\s+(?:it|this|the|that|my)(?:\s+(?:photo|picture|pic|image))?"
_TAIL = r"(?:\s*(?:do|dena|dijiye|dijiyega|de|na|hai|hain|please|plz|yaar|bhai|zara|दो|देना|दीजिए|दे|ना|है|यार|भाई|دو|دینا|دیجیے|دے|نا|ہے|یار|بھائی))*"
_QUOTED = re.compile(r"[“\"«]([^”\"»]{2,220})[”\"»]|(?:(?<=\s)|^)[‘']([^’']{2,220})[’'](?=\W|$)")
_PLEASE = r"(?:please |can you |could you |now |zara |bhai |yaar )*"
_ASKING = tuple(re.compile(p, re.IGNORECASE) for p in (
    rf"(?:^|(?<=\s)){_ON}\s+(?P<it>\S.*?)\s+{_WRITE}{_TAIL}(?=\W*(?:$|[,.;।۔]))",  # is par … likho
    rf"(?:^|\band |\bthen |[,;.] ?)\W*{_PLEASE}(?:write|put|add|place|type)\s+(?P<it>\S.*?)\s+{_EN_ON}",  # write … on it
    rf"^\W*{_PLEASE}(?:write|put|add|type)\s+{_EN_ON}\s*[,:]?\s*(?P<it>\S.*)$",  # write on it …
    rf"^\W*{_PLEASE}(?:{_ON}\s+)?(?:likh(?:o|na|do|en|iye|dena)?|लिखो|लिखना|लिख|لکھو|لکھنا|لکھ)(?:\s+(?:do|dena|दो|देना|دو|دینا))?\s+(?P<it>(?!{_ON}(?:\W|$))\S.*)$",  # likho …
    rf"^(?P<it>\S.*?)\s+{_WRITE}{_TAIL}(?:\s+{_ON})?(?=\W*(?:$|[,.;।۔]))",  # … likho is par
    rf"(?:^|\band |\bthen )\W*{_PLEASE}(?:write|put|add|type)\s+(?P<it>\S.*?)$"))  # write …
_NOTHING = re.compile(r"^\W*(?:some|a|an|the|nice|good|something|anything|here|it|this|koi|kuch|kuchh|achh?a|achh?i|sa|si|text|words?|title|headline|line|quote|font|style|stylish|professional|text likho|"
                      r"कुछ|कोई|अच्छा|अच्छी|सा|सी|टेक्स्ट|लाइन|کچھ|کوئی|اچھا|اچھی|سا|سی|ٹیکسٹ|\W)*$", re.IGNORECASE)
_ABOUT_CLIPS = re.compile(r"\b(caption\w*|clips?|videos?|subtitles?|music|settings?|schedule\w*|publish\w*|template\w*)\b|कैप्शन|क्लिप|वीडियो|म्यूज़िक|सेटिंग|کیپشن|کلپ|ویڈیو", re.IGNORECASE)


def _find(table, text: str) -> str:
    return next((key for key, words in table if re.search(rf"(?<!\w)(?:{words})(?!\w)", text, re.IGNORECASE)), "")


def headline(text: str) -> tuple[str, str]:
    """(what to write, the rest of the message). Empty when nothing was said to write."""
    text = " ".join(str(text or "").replace("\n", " | ").split())
    if quoted := [next(g for g in m.groups() if g) for m in _QUOTED.finditer(text)]:
        author = re.search(r"[”\"»’']\s*[—–-]\s*([^,;|]{2,40})\s*$", text)
        return (" | ".join(quoted[:2]) if len(quoted) > 1 else quoted[0] + (f" — {author[1].strip()}" if author else "")), _QUOTED.sub(" ", text)
    if m := re.search(rf"^(.{{0,60}}?{_WRITE}{_TAIL}(?:\s+{_EN_ON}|\s+{_ON})?|text|words|headline|caption)\s*[:：]\s*(.{{2,}})$", text, re.IGNORECASE):
        return m[2].strip(), m[1]
    for pattern in _ASKING:
        if m := pattern.search(text):
            it, rest = _own_words(m["it"])
            return ("", text) if _NOTHING.match(it) else (it, f"{text[:m.start('it')]} {rest} {text[m.end('it'):]}")
    return "", text


def _own_words(it: str) -> tuple[str, str]:
    """The headline without what belongs to the request: "on it" at its ends, ", magazine style" after it."""
    it = re.sub(rf"^(?:{_EN_ON}|{_ON}|(?:the |a |this )?(?:title|headline|text|words?|line)|yeh?|ye|यह|ये|یہ)\s+(?=\S)", "", it.strip(" ,:;"), flags=re.IGNORECASE)
    it = re.sub(rf"\s+(?:{_EN_ON}|instead)$", "", it, flags=re.IGNORECASE)
    if (m := re.search(r"[,;]\s*([^,;]{2,40})$", it)) and wishes(m[1]) and re.search(r"style|look|font|colou?r|rang|size|for |ke liye|mein|main|^in |स्टाइल|रंग|फ़ॉन्ट|के लिए|में|سٹائل|اسٹائل|رنگ|فونٹ|کے لیے|میں", m[1], re.IGNORECASE):
        return it[:m.start()].strip(" ,:;"), m[1]
    return it.strip(" ,:;"), ""


def wishes(text: str) -> dict[str, Any]:
    """Look, shape, colour, size and font asked for."""
    from . import controls

    found: dict[str, Any] = {}
    if style := _find(_STYLES, text):
        found["styles"] = [style]
    if shape := _find(_SHAPES, text):
        found["shape"] = shape
    if colour := _find(_COLOURS, text):
        found["colour"] = colour
    if _BIGGER.search(text):
        found["size"] = 1.2
    elif _SMALLER.search(text):
        found["size"] = 0.8
    if re.search(r"font|फ़ॉन्ट|फॉन्ट|فونٹ", text, re.IGNORECASE) and (font := controls._font_named(controls._said(text), controls._fonts())):
        found["font"] = font[0]
    return found


def _suffix(asset: MediaAsset) -> str:
    return Path(str((asset.info or {}).get("filename") or asset.storage_key)).suffix.lower()


def sort_out(db: Session, attachments: list[str]) -> tuple[list[MediaAsset], list[MediaAsset], list[str]]:
    """(pictures, fonts, everything else) of a message's files."""
    photos, fonts, rest = [], [], []
    for asset_id in attachments:
        asset = db.get(MediaAsset, uuid.UUID(str(asset_id)))
        if asset is not None and pictures.is_picture(asset):
            photos.append(asset)
        elif asset is not None and _suffix(asset) in FONTS:
            fonts.append(asset)
        else:
            rest.append(asset_id)
    return photos, fonts, rest


def answer(db: Session, user, text: str, attachments: list[str], before: dict, lang: str) -> dict[str, Any] | None:
    """The reply when the message is about a picture or a font: ``{"text", "cards", "actions", "picture"?}``; else None."""
    hindi = lang == "hi"
    photos, fonts, rest = sort_out(db, attachments)
    if rest:
        return None
    if fonts:
        return _fonts(db, user, text, fonts, hindi)
    last = before.get("picture") or {}
    if photos:
        head, other = headline(text)
        if not head and text.strip() and not wishes(text) and not _ABOUT_CLIPS.search(text) and len(text.split()) > 1 and not re.search(_WRITE, text, re.IGNORECASE):
            head, other = text.strip(), ""  # only the words themselves
        want = {"asset": str(photos[0].id), "text": head, **wishes(other)}
        if not head:
            return {"text": "इस पर क्या लिखूँ? मुझे वही शब्द बता दीजिए। चाहें तो साथ में यह भी कि स्टोरी, पोस्ट या थंबनेल के लिए।" if hindi else
                    "What should I write on it? Give me the words, and if you like the shape too: story, post or thumbnail.", "cards": [], "actions": [], "picture": want}
        return _made(db, want, hindi)
    if not last.get("asset") or attachments:
        return None
    if _NO.match(text):
        return None if last.get("text") else {"text": "ठीक है, रहने देते हैं।" if hindi else "All right, we leave it.", "cards": [], "actions": []}
    head, other = headline(text)
    if not last.get("text"):  # it was asked what to write
        if not head:
            head, other = text.strip(), ""
        return _made(db, {**last, "text": head, **wishes(other)}, hindi)
    if _ABOUT_CLIPS.search(text) or len(text.split()) > 14:
        return None
    asked = wishes(other)
    if head and re.search(_WRITE, text, re.IGNORECASE):
        return _made(db, {**last, "text": head, **asked}, hindi)
    if asked:
        if "size" in asked:
            asked["size"] = min(1.4, max(0.6, float(last.get("size") or 1.0) * asked["size"]))
        return _made(db, {**last, **({"styles": last["looks"]} if last.get("looks") else {}), **asked}, hindi)  # another colour: the looks they saw last
    if _MORE.search(text) and len(text.split()) <= 7:
        from ..media.picture_text import STYLES

        left = [s for s in STYLES if s not in (last.get("shown") or [])]
        return _made(db, {**last, "styles": left or list(STYLES)}, hindi, more=True)
    return None


def _made(db: Session, want: dict[str, Any], hindi: bool, *, more: bool = False) -> dict[str, Any]:
    try:
        made = pictures.make(db, uuid.UUID(want["asset"]), want["text"], styles=want.get("styles"), shape=want.get("shape") or "keep", font=want.get("font") or "",
                             colour=want.get("colour") or "", size=float(want.get("size") or 1.0))
    except pictures.PictureError as exc:
        return {"text": str(exc), "cards": [], "actions": []}
    names = [p["name"] for p in made]
    shown = [*(want.get("shown") or []), *(p["style"] for p in made)] if more else [p["style"] for p in made]
    count = len(made)
    said = (f"लीजिए, {count} तरह से बना दी: {', '.join(names)}। रंग, फ़ॉन्ट, साइज़ या शेप बदलना हो तो बोल दीजिए।" if count > 1 else "लीजिए, बन गई। कुछ बदलना हो तो बोल दीजिए।") if hindi else (
        f"Here you go, {count} looks: {', '.join(names)}. Tell me if you want another colour, font, size or shape." if count > 1 else f"Here you go: {names[0]}. Tell me what to change.")
    return {"text": said, "actions": [{"step": "Wrote on the picture", "detail": ", ".join(names)}],
            "cards": [{"type": "pictures", "items": made}, {"type": "link", "href": f"/pictures?photo={want['asset']}", "label": "Change it on the Pictures page"}],
            "picture": {k: v for k, v in {**want, "shown": shown, "looks": [p["style"] for p in made]}.items() if k != "styles"}}


def _fonts(db: Session, user, text: str, assets: list[MediaAsset], hindi: bool) -> dict[str, Any]:
    from ..media import own_fonts

    added, problem = [], ""
    for asset in assets:
        try:
            added += own_fonts.keep(db, get_storage().local_path(asset.storage_key), str((asset.info or {}).get("filename") or "font.ttf"), license_note="Given in the chat")
        except own_fonts.FontError as exc:
            problem = str(exc)
    if not added:
        return {"text": problem, "cards": [], "actions": []}
    names, first = ", ".join(i.title for i in added), added[0].meta
    actions = [{"step": "Added a font", "detail": f"{i.title}: {(i.meta or {}).get('note', '')}"} for i in added]
    wants = re.search(r"\b(use|set|caption\w*|laga\w*|isi|isme|ismein|yahi|yehi|rakh\w*)\b|लगा|कैप्शन|इसी|रखो|لگا|کیپشن|اسی|رکھو", text, re.IGNORECASE)
    if wants and auth.role_at_least(user.role, "admin"):
        undo = {"caption_font": app_settings.get_section(db, "clips").caption_font}
        app_settings.update_section(db, "clips", {"caption_font": first["key"]}, user_id=user.id)
        return {"text": f"{names} जोड़ दिया, और अब कैप्शन इसी फ़ॉन्ट में बनेंगे।" if hindi else f"Added {names}. New captions are set in {first['label']} from now on.", "actions": actions,
                "cards": [{"type": "settings_changed", "section": "clips", "patch": {"caption_font": first["key"]}, "undo": undo}]}
    return {"text": f"{names} जोड़ दिया। कैप्शन में लगाना हो तो नीचे दबाइए, या बोलिए: “{first['label']} फ़ॉन्ट लगाओ”।" if hindi else
            f"Added {names}. To use it for captions press the button, or say “use the {first['label']} font”.", "actions": actions,
            "cards": [{"type": "settings_suggestion", "section": "clips", "patch": {"caption_font": first["key"]}, "reason": f"Set captions in {first['label']}"}]}
