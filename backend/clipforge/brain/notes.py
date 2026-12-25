"""0.8.5: what the assistant remembers about the person it talks to, and what it asks about later.

"kal mera exam hai" is kept as an event; the next day it asks how the exam went. "mujhe cricket pasand hai" is kept, and it asks for the
favourite player. Everything works without an AI model, in English, Hindi, Urdu and Hinglish, and across conversations. The notes stay in
this computer's database, one list for each user; they can be seen, changed and deleted in Settings, or by saying "bhool jao".

Only sentences the person says about themselves are kept. Passwords, codes and long numbers never are. Orders ("post clip 2 tomorrow")
are not notes: :func:`hear` returns None for them and the rest of the Brain goes on as before.
"""

from __future__ import annotations

import copy
import re
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from ..db.models import AppSetting
from ..speech import hinglish

LIMIT, VALUE_MAX = 200, 90
#: an answer to its question counts for this long; an unanswered question is asked at most twice
WAITS, TIMES = timedelta(minutes=30), 2


@dataclass
class Heard:
    """What to say (``hi`` in Devanagari), and how the character looks."""

    text: str
    mood: str = "happy"
    kind: str = "note"
    ends: bool = True        # False: something is added to another answer
    changed: list[dict] = field(default_factory=list)


# ------------------------------------------------------------------ keeping
def _key(user_id: uuid.UUID | str) -> str:
    return f"notes:{user_id}"


def load(db: Session, user_id: uuid.UUID | str) -> dict:
    row = db.get(AppSetting, _key(user_id))
    kept = copy.deepcopy(row.value) if row is not None and isinstance(row.value, dict) else {}
    return {"facts": list(kept.get("facts") or []), "pending": kept.get("pending"), "asked": dict(kept.get("asked") or {}), "last_question": kept.get("last_question") or "", "welcomed": kept.get("welcomed") or ""}


def save(db: Session, user_id: uuid.UUID | str, notes: dict) -> None:
    notes = {**notes, "facts": notes["facts"][-LIMIT:]}
    row = db.get(AppSetting, _key(user_id))
    if row is None:
        db.add(AppSetting(key=_key(user_id), value=notes))
    else:
        row.value = notes
    db.flush()


def _new(kind: str, value: str, *, about: str = "", day: date | None = None, now: datetime) -> dict:
    return {"id": uuid.uuid4().hex[:12], "kind": kind, "about": about.lower(), "value": value[:VALUE_MAX], "day": day.isoformat() if day else "", "at": now.isoformat(timespec="seconds"), "done": False, "result": ""}


#: one of these at a time; a new one takes the place of the old one
_ONE = {"birthday", "home", "work", "channel", "channel_name", "subscribers", "goal", "favourite", "relation"}


def _put(notes: dict, fact: dict) -> dict:
    same = [f for f in notes["facts"] if f["kind"] == fact["kind"] and f["about"] == fact["about"] and (fact["kind"] in _ONE or f["value"].lower() == fact["value"].lower() and f["day"] == fact["day"])]
    if fact["kind"] in ("like", "dislike"):  # a changed mind
        same += [f for f in notes["facts"] if f["kind"] in ("like", "dislike") and f["value"].lower() == fact["value"].lower() and f not in same]
    if same:
        fact["id"] = same[0]["id"]
    notes["facts"] = [f for f in notes["facts"] if f not in same] + [fact]
    return fact


def find(notes: dict, kind: str, about: str = "") -> dict | None:
    return next((f for f in reversed(notes["facts"]) if f["kind"] == kind and (not about or f["about"] == about.lower())), None)


# ------------------------------------------------------------------ one spelling
#: the small words of these sentences in Urdu letters (the rest, a name, stays as written)
_URDU = {"میرا": "mera", "میری": "meri", "میرے": "mere", "مجھے": "mujhe", "میں": "main", "ہوں": "hoon", "ہے": "hai", "ہیں": "hain", "پسند": "pasand", "نہیں": "nahi", "کا": "ka", "کی": "ki", "کے": "ke", "نام": "naam",
         "کل": "kal", "آج": "aaj", "پرسوں": "parso", "امتحان": "exam", "پیپر": "exam", "شادی": "shaadi", "انٹرویو": "interview", "بہن": "behen", "بھائی": "bhai", "امی": "ammi", "ابو": "abbu", "بیوی": "biwi", "دوست": "dost",
         "بیٹا": "beta", "بیٹی": "beti", "سالگرہ": "birthday", "برتھ": "birthday", "کو": "ko", "رہتا": "rehta", "رہتی": "rehti", "یاد": "yaad", "رکھنا": "rakhna", "رکھو": "rakho", "کہ": "ke", "بھول": "bhool", "جاؤ": "jao", "کیا": "kya",
         "کب": "kab", "کہاں": "kahan", "کون": "kaun", "بہت": "bahut", "سب": "sab", "بارے": "baare", "چینل": "channel", "تھا": "tha", "تھی": "thi", "پسندیدہ": "favourite", "تمہیں": "tumhe", "میٹنگ": "meeting", "جا": "ja", "رہا": "raha", "رہی": "rahi",
         "کرکٹ": "cricket", "فٹبال": "football", "موسیقی": "music", "گانے": "songs", "کھانا": "khana", "فلمیں": "films", "سے": "se", "پر": "par", "مارچ": "march", "جنوری": "january", "فروری": "february", "اپریل": "april", "مئی": "may", "جون": "june",
         "جولائی": "july", "اگست": "august", "ستمبر": "september", "اکتوبر": "october", "نومبر": "november", "دسمبر": "december", "کچھ": "kuch", "دو": "do", "گیا": "gaya", "ہوا": "hua",
         "ہم": "hum", "نے": "ne", "ہمیں": "hamen", "کرنا": "karna", "کرنی": "karni", "کرنے": "karne", "کر": "kar", "رہے": "rahe", "تھے": "the", "کام": "kaam", "باقی": "baaki", "ویڈیو": "video", "ویڈیوز": "videos", "بنانا": "banana",
         "بنانی": "banani", "بنانے": "banane", "بنائی": "banayi", "بنایا": "banaya", "پچھلی": "pichli", "پچھلا": "pichla", "پچھلے": "pichle", "بار": "baar", "آخری": "aakhri", "کونسا": "kaunsa", "کونسی": "kaunsi", "کون سا": "kaunsa", "سا": "sa", "سی": "si", "تک": "tak", "رکے": "ruke", "چھوڑا": "chhoda",
         "چل": "chal", "بتاؤ": "batao", "دلاؤ": "dilao", "دلانا": "dilana", "ادھورا": "adhura", "پہلے": "pehle", "اپلوڈ": "upload", "اپ": "up", "لوڈ": "load", "والی": "wali", "والا": "wala", "والے": "wale", "اور": "aur", "یہ": "ye", "وہ": "wo", "کس": "kis", "پہ": "pe", "کروں": "karoon", "کرو": "karo",
         "ریکارڈ": "record", "پوڈکاسٹ": "podcast", "گیمنگ": "gaming", "شارٹس": "shorts", "شارٹ": "short", "تھمبنیل": "thumbnail", "تھمب": "thumb", "اگلی": "agli", "اگلا": "agla", "اگلے": "agle", "اسپانسر": "sponsor", "سپانسر": "sponsor", "کہا": "kaha", "بھولنا": "bhoolna", "مت": "mat", "پیر": "monday",
         "منگل": "tuesday", "بدھ": "wednesday", "جمعرات": "thursday", "جمعہ": "friday", "جمعے": "friday", "ہفتہ": "saturday", "ہفتے": "saturday", "اتوار": "sunday", "ملنا": "milna", "خریدنا": "khareedna", "لینا": "lena", "دینا": "dena", "جانا": "jana", "بھیجنا": "bhejna", "ایک": "ek", "دن": "din", "بات": "baat", "باتیں": "baatein", "لیے": "liye", "لئے": "liye", "آنے": "aane", "آنا": "aana", "موضوع": "topic", "سوچا": "socha", "سوچی": "sochi", "تاریخ": "tareekh", "پیدا": "paida", "ذہن": "zehn", "دماغ": "dimaag",
         "دھیان": "dhyaan", "خیال": "khayal", "نوٹ": "note", "لو": "lo", "ڈاکٹر": "doctor", "سفر": "safar", "شہر": "shehar", "جگہ": "jagah", "مہینے": "mahine", "ہوتا": "hota", "ہوتی": "hoti", "ہو": "ho", "ہوگا": "hoga", "ہوگی": "hogi", "بھی": "bhi", "تو": "to", "نئے": "naye", "نئی": "nayi", "نیا": "naya",
         "پیسے": "paise", "کمپنی": "company", "کیمرہ": "camera", "کیمرا": "camera", "ایڈیٹر": "editor", "ایڈٹ": "edit", "گھر": "ghar", "بلی": "billi", "کتا": "kutta", "رنگ": "rang", "دینے": "dene", "خریدنی": "khareedni", "خرید": "khareed", "سیریز": "series", "دفعہ": "baar", "مرتبہ": "baar", "ریویو": "review", "وی": "v", "لاگ": "log", "شوٹنگ": "shooting", "شوٹ": "shoot",
         "تیرہ": "terah", "چودہ": "chaudah", "پندرہ": "pandrah", "سولہ": "solah", "سترہ": "satrah", "اٹھارہ": "atharah", "انیس": "unnis", "بیس": "bees", "اکیس": "ikkis", "بائیس": "baais", "تئیس": "teis", "چوبیس": "chaubis", "پچیس": "pachchis", "چھبیس": "chhabbis", "ستائیس": "sattais", "اٹھائیس": "atthais", "انتیس": "untis", "تیس": "tees",
         "دس": "das", "گیارہ": "gyarah", "بارہ": "baarah", "تین": "teen", "چار": "chaar", "پانچ": "paanch", "چھ": "chhe", "سات": "saat", "آٹھ": "aath", "نو": "nau"}
_SPELL = {w: k for k, line in {
    "cricket": "kriket krikat krikit", "itwar": "itwaar itvaar etwar etvar", "mangal": "mangalwar mangalwaar mangalvaar mungal", "budh": "budhwar budhwaar budhvaar", "jumerat": "jumeraat jumayraat", "juma": "jumma jummah jumah", "hafta": "haftah", "exam": "egzam egjam eggzam igzam imtihan imtehan imtihaan paper pariksha", "interview": "intarvyu intervyu", "birthday": "janamdin janmdin salgirah saalgirah saalgira salgira bday barthde barthday berthde",
    "singer": "singar gayak", "baare": "bare baray barey", "favourite": "favorite fav fevret feverit fevrit pasandida pasandeeda pasandidaa", "channel": "chainal chenal", "meeting": "miting", "shaadi": "shadi", "football": "futbal futbol", "cooking": "kuking", "gaming": "geming", "doctor": "daktar",
    "bahut": "bohot bohat boht bahot bhot kaafi kafi", "hoon": "hun hu hoo", "hai": "he hy", "mein": "me", "rehta": "rahta", "rehti": "rahti", "march": "maj marj mach marc maarch", "behen": "bhehen bhen bhehan behn bahan bahen behan", "yaad": "yad yaj yaat yaadh yadh", "rakhna": "rakho rakhiye rakh rakhiyega rakhlo", "parso": "parson parsoon",
    "pasand": "pasnd", "achha": "acha accha", "achhi": "achi acchi", "achhe": "ache acche", "kaun": "kon", "kahan": "kaha kidhar", "tumhe": "tumhen tumhein aapko apko", "naam": "nam", "nahi": "nahin nhi", "wedding": "veding", "match": "maich", "trip": "trippe",
    "subscribers": "subscriber sabskraibar sabskraibars subs", "biwi": "bivi", "january": "janvari janavari", "february": "farvari farvary", "april": "aprail", "may": "mai", "june": "joon jun", "july": "julai", "august": "agast", "september": "sitambar", "october": "aktubar", "november": "navambar", "december": "disambar"}.items() for w in line.split()}
_KNOWN = {"interval", "entrance", "create", "correct", "crocket", "again", "agar", "akram", "ikram"}
_NUMBER = {w: str(n) for n, line in enumerate((
    "", "ek one", "do two", "teen three tin", "chaar char four", "paanch panch five", "chhe chhah chhai six che", "saat seven", "aath aat eight", "nau nine", "das ten", "gyarah gyaarah eleven", "baarah barah twelve", "terah thirteen", "chaudah fourteen", "pandrah pandrh fifteen",
    "solah sixteen", "satrah seventeen", "atharah eighteen", "unnis nineteen", "bees bis twenty", "ikkis", "baais bais", "teis tais", "chaubis", "pachchis pachis", "chhabbis", "sattais", "atthais", "untis", "tees tis thirty", "ikattis iktis")) for w in line.split()}


_URDU_SCRIPT = re.compile(r"[\u0600-\u06ff]")


#: how a word sounds without its vowels: the ears write "antarvoo", "igzaam", "barthde", "krikit"
_SOUNDS = ((r"[ie]?[aeiou]?n?t[a]?rv[wy]?", "interview"), (r"[aei][gkj][zjs]?m", "exam"), (r"b[r]?rthd[y]?", "birthday"), (r"s[a]?bskr[a-z]*", "subscribers"), (r"[kc]r[kc]+t", "cricket"), (r"jnmdn", "birthday"), (r"slgr[h]*", "birthday"))


def _by_sound(word: str) -> str:
    low = word.lower()
    if not low.isascii() or not 4 <= len(low) <= 14 or low in _KNOWN:
        return word
    bones = low[0] + re.sub(r"[aeiouy]", "", low[1:])
    bones = re.sub(r"(.)\1", r"\1", bones)
    return next((right for pattern, right in _SOUNDS if re.fullmatch(pattern, bones)), word)


def plain(text: str) -> str:
    """Latin letters, one spelling for the words these sentences are made of; names keep their capitals."""
    line = " ".join(_URDU.get(w.strip("؟،۔.!?,"), w) for w in (text or "").split())
    line = hinglish.text(line)
    line = re.sub(r"[’‘`]", "'", line)
    line = re.sub(r"[^\w\s'+&.,-]|(?<!\d)[.,]|[.,](?!\d)", " ", line)
    line = re.sub(r"\b(ba?he?n|bhai|ammi|abbu|bi[wv]i|beti|bete|dost|channel)(ka|ki|ke)\b", r"\1 \2", line, flags=re.IGNORECASE)  # "bahenka", heard as one word
    line = " ".join(_SPELL.get(w.lower()) or _by_sound(w) for w in line.split())
    line = re.sub(r"\b(remind|tell|about|for|to|with|ask|give|call|help|let|show|make|told|know) mein\b", r"\1 me", line, flags=re.IGNORECASE)  # the English "me"
    return re.sub(r"(?<=\S )main(?= (?:rehta|rehti|rehte|kya|kuch|hai|sab)\b|$)", "mein", re.sub(r"\bbaare main\b", "baare mein", line)) if _URDU_SCRIPT.search(text or "") else line


def _tidy(value: str, *, name: bool = False, number: bool = False) -> str:
    value = re.sub(r"^(a|an|the|to|toh|bhi|hi|sirf|bas|ke|ki|that)\s+" if number else r"^(a|an|the|ek|to|toh|bhi|hi|sirf|bas|ke|ki|that)\s+", "", value.strip(" .,'-"), flags=re.IGNORECASE)
    value = re.sub(r"\s+(hai|hain|hoon|bhi|hi|to|too|also|very much|a lot|so much|bahut|zyada|sabse|please|yaar|na|bhai|now|abhi)$", "", value, flags=re.IGNORECASE).strip(" .,'-")
    return " ".join(w[:1].upper() + w[1:] for w in value.split()) if name else value


_ASKS = re.compile(r"\b(kya|kab|kahan|kaun\w*|kaise|kaisa|kaisi|kitn[aei]|kyun|kyu|kis|what|when|where|who|whom|how|why|which)\b", re.IGNORECASE)
_SECRET = re.compile(r"\b(pass ?word|passcode|otp|cvv|pin (code|number)|my pin|mera pin|credit card|debit card|card number|cnic|aadhaar|aadhar)\b|(?:\d[ -]?){9,}", re.IGNORECASE)
#: orders and talk about the work at hand are not about the person
_ORDER = re.compile(r"\b(clips?|shorts|reels?|captions?|publish|upload|schedule|render|template|link|post (it|them|kar\w*)|bana ?(do|o)|kar ?do|make|create|edit)\b|https?:", re.IGNORECASE)
_MY = r"(?:my|mera|meri|mere|hamara|hamari|our)"
_IS = r"(?:is|are|was|hai|hain|h)"
_WHO = {k: k for k in ["behen", "bhai", "ammi", "abbu", "biwi", "shohar", "beta", "beti", "dost", "billi", "kutta", "teacher", "boss", "chacha", "mamu", "nana", "nani", "dada", "dadi"]} | {
    "sister": "sister", "brother": "brother", "mother": "mother", "mom": "mom", "mum": "mum", "father": "father", "dad": "dad", "papa": "papa", "maa": "maa", "wife": "wife", "husband": "husband", "pati": "pati", "patni": "patni", "son": "son",
    "daughter": "daughter", "friend": "friend", "best friend": "best friend", "girlfriend": "girlfriend", "boyfriend": "boyfriend", "cat": "cat", "dog": "dog", "uncle": "uncle", "aunt": "aunt", "cousin": "cousin"}
#: the same person in both languages, and the word in Devanagari
_SAME = ({"behen", "sister"}, {"bhai", "brother"}, {"ammi", "mother", "mom", "mum", "maa"}, {"abbu", "father", "dad", "papa"}, {"biwi", "wife", "patni"}, {"shohar", "husband", "pati"}, {"beta", "son"}, {"beti", "daughter"}, {"dost", "friend", "best friend"}, {"billi", "cat"}, {"kutta", "dog"})
_REL = "|".join(sorted(_WHO, key=len, reverse=True))
_REL_HI = {"behen": "बहन", "bhai": "भाई", "ammi": "अम्मी", "abbu": "अब्बू", "biwi": "बीवी", "shohar": "शौहर", "beta": "बेटा", "beti": "बेटी", "dost": "दोस्त", "billi": "बिल्ली", "kutta": "कुत्ता"}
_FEMALE = {"बहन", "अम्मी", "बीवी", "बेटी", "बिल्ली"}
_REL_EN = {"behen": "sister", "bhai": "brother", "ammi": "mother", "abbu": "father", "biwi": "wife", "shohar": "husband", "beta": "son", "beti": "daughter", "dost": "friend", "billi": "cat", "kutta": "dog"}


def _rel(word: str) -> str:
    word = word.lower()
    return next((next(k for k in group if k in _REL_HI) for group in _SAME if word in group), word)


_EVENTS = {"exam": "exam|test", "interview": "interview", "shaadi": "shaadi|wedding|nikah|marriage", "meeting": "meeting", "match": "match", "trip": "trip|safar|tour|vacation|holiday", "flight": "flight", "appointment": "appointment|doctor ke paas|doctor's",
           "result": "result|results", "presentation": "presentation", "party": "party", "operation": "operation|surgery", "birthday": "birthday", "function": "function|programme|program", "class": "class|lecture", "competition": "competition|tournament|muqabla"}
_EVENT_HI = {"exam": "एग्ज़ाम", "interview": "इंटरव्यू", "shaadi": "शादी", "meeting": "मीटिंग", "match": "मैच", "trip": "ट्रिप", "flight": "फ़्लाइट", "appointment": "अपॉइंटमेंट", "result": "रिज़ल्ट", "presentation": "प्रेज़ेंटेशन", "party": "पार्टी",
             "operation": "ऑपरेशन", "birthday": "जन्मदिन", "function": "फ़ंक्शन", "class": "क्लास", "competition": "कॉम्पिटिशन"}
_EVENT_EN = {"shaadi": "wedding"}
_SHE = {"शादी", "मीटिंग", "ट्रिप", "फ़्लाइट", "प्रेज़ेंटेशन", "पार्टी", "क्लास", "अपॉइंटमेंट"}
_MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]
_DAYS = {**{d: i for i, d in enumerate(["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"])}, "somvar": 0, "somwar": 0, "peer": 0, "mangal": 1, "mangalvar": 1, "budh": 2, "budhvar": 2, "jumerat": 3, "guruvar": 3, "juma": 4, "jumma": 4, "shukravar": 4, "shanivar": 5, "hafte ko": 5, "itwar": 6, "itvar": 6, "ravivar": 6}


# ------------------------------------------------------------------ days
def _day(text: str, today: date, *, past: bool = False) -> tuple[date | None, str]:
    """The day that is named, and the words that named it. "kal" is yesterday only when the sentence is about the past."""
    low = text.lower()
    m = re.search(rf"\b(\d{{1,2}})(?:st|nd|rd|th)? (?:of )?({'|'.join(_MONTHS)}|{'|'.join(x[:3] for x in _MONTHS)})\b|\b({'|'.join(_MONTHS)}) (\d{{1,2}})(?:st|nd|rd|th)?\b", low)
    if not m:
        words = low.split()
        for i, w in enumerate(words[:-1]):
            if w in _NUMBER and words[i + 1] in _MONTHS:
                m = re.match(r"(\d+) (\w+)", f"{_NUMBER[w]} {words[i + 1]}")
                low = low.replace(f"{w} {words[i + 1]}", m[0])
                return _month_day(int(m[1]), words[i + 1], today, past), f"{w} {words[i + 1]}"
    if m:
        number, month = (m[1], m[2]) if m[1] else (m[4], m[3])
        return _month_day(int(number), month, today, past), m[0]
    sign = -1 if past else 1
    for pattern, days in ((r"day after tomorrow", 2), (r"tomorrow", 1), (r"yesterday", -1), (r"today|tonight|aaj( raat| shaam)?", 0), (r"parso", 2 * sign), (r"kal", sign), (r"next week|agle hafte", 7), (r"next month|agle mahine", 30), (r"last week|pichhle hafte|pichle hafte", -7)):
        if m := re.search(rf"\b(?:{pattern})\b", low):
            return today + timedelta(days=days), m[0]
    if m := re.search(r"\b(\w+) (?:din|days?) (?:baad|mein|later)\b|\bin (\w+) days\b", low):
        count = m[1] or m[2]
        count = _NUMBER.get(count, count)
        if count.isdigit() and int(count) < 400:
            return today + timedelta(days=int(count)), m[0]
    if m := re.search(rf"\b(?:on |next |is |iss |agle )?({'|'.join(_DAYS)})\b(?: ko)?", low):
        ahead = (_DAYS[m[1]] - today.weekday()) % 7 or 7
        return today + timedelta(days=ahead - 7 if past else ahead), m[0]
    return None, ""


def _month_day(number: int, month: str, today: date, past: bool) -> date | None:
    which = next(i for i, m in enumerate(_MONTHS, 1) if m.startswith(month[:3]))
    for year in (today.year, today.year - 1 if past else today.year + 1, today.year + 2, today.year + 3):
        try:
            day = date(year, which, number)
        except ValueError:
            continue
        if past or day >= today:
            return day
    return None


def _day_words(day: date, today: date, hindi: bool) -> str:
    away = (day - today).days
    if away in (0, 1, 2, -1):
        return {0: ("today", "आज"), 1: ("tomorrow", "कल"), 2: ("the day after tomorrow", "परसों"), -1: ("yesterday", "कल")}[away][hindi]
    months = ["जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर"]
    return f"{day.day} {months[day.month - 1]} को" if hindi else f"on {day.strftime('%B')} {day.day}"


# ------------------------------------------------------------------ what was told
def learn(text: str, today: date, now: datetime) -> dict | None:
    """The one lasting thing this sentence tells about the person, as a note; None when there is none."""
    said = plain(text)
    low = said.lower()
    if len(low.split()) < 2 or len(said) > 240:
        return None
    asks = text.strip().endswith(("?", "؟")) or bool(_ASKS.search(low))

    def m(pattern: str) -> re.Match | None:
        return re.fullmatch(rf"(?:(?:so|well|and|aur|haan|yes|acha|achha|waise|by the way|actually|suno|yaar|to|dekho|vaise) )*(?:{pattern})(?: (?:yaar|na|bhai|please|btw|too|bhi))*", said, re.IGNORECASE)
    if asks or _ORDER.search(low) and not re.search(r"\bchannel\b", low):
        return None
    # a birthday, one's own or somebody's
    if "birthday" in low and re.search(rf"\b{_MY}\b", low):
        day, _ = _day(said, today)
        who = re.search(rf"\b{_MY} ({_REL})(?:'s| ka| ki| ke)?\b", low)
        if day:
            return _new("birthday", "", about=_rel(who[1]) if who else "", day=day, now=now)
    if x := m(rf"{_MY} ({_REL})(?:'s| ka| ki| ke) (?:naam|name) (?:{_IS} )?(.{{2,40}}?)(?: {_IS})?") or m(rf"{_MY} ({_REL}) is (?:called|named) (.{{2,40}})"):
        return _new("relation", _tidy(x[2], name=True), about=_rel(x[1]), now=now)
    if x := m(rf"{_MY} channel(?:'s| ka| ke| ki)? (?:naam|name) (?:{_IS} )?(.{{2,60}}?)(?: hai)?") or m(rf"{_MY} channel is called (.{{2,60}})"):
        return _new("channel_name", _tidy(x[1]), now=now)
    if x := m(rf"(?:{_MY}|i have|main?re paas) (?:abhi |about |around |almost |total )?([\d.,]+ ?(?:k|m|lakh|hazar|hazaar|million|crore)?|\w+ (?:lakh|hazar|hazaar|thousand|million|hundred|sau|crore)) subscribers(?: .*)?"):
        return _new("subscribers", x[1], now=now)
    if x := m(rf"{_MY} channel (?:{_IS} )?(?:about )?(.{{2,60}}?) (?:ke baare mein|par|pe|ka|ki|wala)(?: hai)?") or m(rf"(?:{_MY} channel is|i (?:make|run|have) a channel) (?:about|on|for) (.{{2,60}})"):
        return _new("channel", _tidy(x[1]), now=now)
    if x := m(rf"{_MY} (?:sabse )?favourite (.{{2,60}}?) (?:is|are) (.{{2,60}})") or m(rf"{_MY} (?:sabse )?favourite (color|colour|rang|khana|food|dish|movie|film|song|gaana|gana|singer|actor|actress|hero|player|team|game|khel|sport|book|kitab|city|shehar|jagah|teacher|subject|youtuber|creator|show|drama|cricketer|[\w]+) (.{{2,60}}?)(?: hai| hain)?"):
        return _new("favourite", _tidy(x[2]), about=_FAV.get(x[1].lower(), x[1].lower()), now=now)
    if x := m(rf"{_MY} (?:sabse )?(?:bada |bara |main |biggest )?(?:goal|target|sapna|khwab|maqsad|dream) (?:{_IS} )?(?:ke |to |that )?(.{{3,80}}?)(?: hai)?"):
        return _new("goal", _tidy(x[1], number=True), now=now)
    if x := m(r"i want to (?:reach|get|hit|have|get to) (.{2,60}(?:subscribers|followers|views|million|k)(?: .{1,30})?)") or m(r"mujhe (.{2,40} (?:subscribers|followers)) (?:chahiye|karne hain|tak pohanchna hai)"):
        return _new("goal", _tidy(x[1], number=True), now=now)
    if x := m(r"main (.{2,40}?) (?:mein|se) (?:rehta|rehti|rehte) (?:hoon|hain)") or m(r"i (?:live|stay) in (.{2,40})") or m(r"i(?:'m| am) from (.{2,40})") or m(r"main (.{2,30}?) se hoon"):
        return _new("home", _tidy(x[1], name=True), now=now)
    # an event: a day, a kind of thing, and that it is one's own
    past = bool(re.search(r"\b(tha|thi|the|gaya|gayi|hua|hui|was|had|went|yesterday)\b", low))
    day, words = _day(said, today, past=past)
    mine = re.search(rf"\b({_MY}|mujhe|main|hum|i|i'm|i've|we|we're|we've)\b", low)
    if day and mine:
        kind = next((k for k, forms in _EVENTS.items() if re.search(rf"\b(?:{forms})\b", low)), None)
        if kind:
            who = re.search(rf"\b(?:{_MY} )?({_REL})(?:'s| ka| ki| ke| has)\b", low)
            what = re.search(rf"\b(\w+) (?:ka|ki|ke) (?:{_EVENTS[kind]})\b|\b(\w+) (?:{_EVENTS[kind]})\b", low)
            detail = next((g for g in (what.groups() if what else ()) if g), "")
            detail = "" if who or detail in _DULL or detail in words else detail
            return _new("event", detail, about=kind if not who else f"{kind}:{_rel(who[1])}", day=day, now=now)
        x = re.search(r"\b(?:main|hum|mujhe) (?:\w+ )?([a-z]{3,20}) (?:ja raha|ja rahi|ja rahe|jaana|jana|jaunga|jaungi|jaoonga|jaoongi|gaya|gayi)\b", low) or re.search(r"\b(?:i|we)(?:'m| am|'ll| will|'re| are)? (?:going|travell?ing|flying|go|went|be going) to ([a-z]{3,20})\b", low)
        if x and x[1] not in _DULL and x[1] not in words.split() and x[1] not in ("sleep", "bed", "work", "office", "school", "sona", "ghar", "bahar", "thak", "bhool", "bhul", "mar", "reh", "rah", "gir", "ban", "pareshan", "pak", "ruk", "phas", "fas", "dar", "chala", "aa", "mil", "tired", "crazy", "mad", "to", "well", "wrong", "live", "through"):
            return _new("event", x[1].title(), about="trip", day=day, now=now)
    if x := m(rf"(?:main |i am |i'm )(?:ek |an? )?((?:\w+ )?(?:{_JOBS}))(?: hoon)?"):
        return _new("work", _tidy(x[1]), now=now)
    if x := m(r"i work ((?:at|in|for) .{3,40})"):
        return _new("work", x[1], now=now)
    if x := m(r"(?:i work as|i am|i'm) (?:a|an) (.{3,40})") or m(r"main (?:ek |a )(.{3,40}?) hoon") or m(r"main (.{3,40}?) ka kaam (?:karta|karti) hoon"):
        value = _tidy(x[1])
        fan = re.fullmatch(r"(?:big |huge )?fan of (.+)", value, re.IGNORECASE)
        if fan:
            return _new("like", _tidy(fan[1]), now=now)
        if not re.search(r"\b(bit|little|lot|fan|huge|big|tired|sad|happy|bore|bored|bimar|theek|udaas|insaan|human|person|good|bad)\b", value.lower()) and len(value.split()) <= 5:
            return _new("work", value, now=now)
    # likes
    x = m(r"(?:mujhe|mujhko|hume|hamen) (.{2,50}?) (?:bahut |sabse zyada |zyada |bilkul )*(nahi )?(?:pasand|achh[aie] lagt[aie])( nahi)?(?: hai| hain)?")
    if x and x[1].lower() not in _NOT_LIKED and x[1].lower().split()[0] not in _NOT_LIKED:
        return _new("dislike" if x[2] or x[3] or re.search(r"\bnahi$", x[1], re.IGNORECASE) else "like", _tidy(re.sub(r"\s+(nahi|bahut|bilkul|sabse)$", "", x[1], flags=re.IGNORECASE)), now=now)
    x = m(r"i play (?:the )?([\w ]{3,25})") or m(r"main (\w+) (?:khelta|khelti|bajata|bajati) hoon")
    if x and x[1].lower().split()[0] not in _NOT_LIKED:
        return _new("like", _tidy(x[1]), now=now)
    x = m(r"i (?:really |just |also |absolutely )*(like|love|enjoy|adore|hate|don't like|do not like|don't enjoy|can't stand) (.{2,50})")
    if x and x[2].lower().split()[0] not in _NOT_LIKED:
        return _new("like" if x[1].lower() in ("like", "love", "enjoy", "adore") else "dislike", _tidy(x[2]), now=now)
    return None


_FAV = {"colour": "color", "rang": "color", "khana": "food", "dish": "food", "film": "movie", "gaana": "song", "gana": "song", "khel": "game", "kitab": "book", "shehar": "city", "cricketer": "player", "actress": "actor", "hero": "actor", "creator": "youtuber"}
_FAV_HI = {"color": "रंग", "food": "खाना", "movie": "फ़िल्म", "song": "गाना", "singer": "सिंगर", "actor": "ऐक्टर", "player": "खिलाड़ी", "team": "टीम", "game": "गेम", "book": "किताब", "city": "शहर", "youtuber": "यूट्यूबर", "subject": "सब्जेक्ट", "teacher": "टीचर"}
_DULL = {"mera", "meri", "mere", "my", "a", "an", "the", "kal", "aaj", "parso", "ek", "hai", "have", "to", "ko", "tomorrow", "today", "main", "mujhe", "i", "is", "ka", "ki", "ke", "se", "bhi", "big", "bada", "badi", "important", "our", "hum", "next", "week", "agle", "hafte", "for", "of", "on", "at", "and", "had",
         *_MONTHS, *_DAYS, *_NUMBER}
_JOBS = "teacher|doctor|student|engineer|designer|driver|developer|programmer|editor|youtuber|creator|nurse|lawyer|vakeel|businessman|business man|shopkeeper|dukandar|chef|cook|artist|singer|actor|writer|photographer|accountant|manager|salesman|farmer|kisaan|electrician|mechanic|barber|trainer|coach|housewife|freelancer|pilot|journalist"
_NOT_LIKED = {"tum", "tumhari", "tumhara", "aap", "aapki", "aapka", "ye", "yeh", "yah", "wo", "woh", "vah", "is", "iss", "it", "this", "that", "these", "those", "you", "your", "to", "how", "the", "when", "what", "clip", "video", "bahut", "nahi", "isko", "usko", "him", "her", "them", "ab", "bhi", "kuch", "itna"}


#: something to be done: "banani hai", "karna hai", "have to", "need to"
_PLAN = re.compile(r"\b\w{2,}n[aei](?: (?:hai|hain|h|hoga|hogi|padega|padegi|chahiye)\b|$)|\b(?:hogi|hoga|honge|karoonga|karoongi|karunga|karungi|banaunga|banaungi|banaoonga)\b|\b(?:have|need|want|has|got|going|plan\w*|supposed) to\b|\b(?:must|will|should|i'll|we'll|gotta)\b|\bdeadline\b", re.IGNORECASE)


def is_plan(value: str) -> bool:
    return bool(_PLAN.search(plain(value)))


#: "note kar lo, …", "dimaag mein rakhna ke …", "keep this in mind: …", "…, ye baat yaad rakhna", "…, note it down"
_KEEPING = (r"(?:(?:ye |yeh |is |meri |ek )?(?:baat )?(?:ko )?(?:apne )?(?:yaad(?: se)? (?:rakhna|rakho|rakhiye|rakhiyega|kar lo|kar lena|kar lijiye|dilana|dila dena)|(?:yaad se )?note (?:kar lo|karo|kar lena|kar lijiye|kar)|likh (?:lo|lena|ke rakhna|kar rakhna)|(?:dimaa?g|zeh[ae]?n|zehen|dhyaa?n|dhiyan|khayal) (?:mein |main |me )?(?:rakh\w*|kar lo)|bhoo?lna (?:mat|nahi)|mat bhoo?lna|bhool mat jaa?na)"
            r"|(?:please )?(?:make a (?:mental )?note(?: of (?:this|that))?|note(?: this| that| it)?(?: down)?|take a note|write (?:this|that|it) down|jot (?:this|that|it) down|(?:keep|bear) (?:this |that |it )?in mind|remember(?: this| that)?|don'?t forget(?: this| that)?|save this|for your (?:notes|memory)))")
_KEEP_FIRST = re.compile(rf"(?:(?:\w+|hey \w+) )?{_KEEPING}(?: na| zara| please| yaar)?(?:\s*[,:.–-]+\s*|\s+)(?:(?:ke|ki|that|ye|yeh) )?(.{{6,200}})", re.IGNORECASE)
_KEEP_LAST = re.compile(rf"(.{{6,200}}?)(?:\s*[,:.–-]+\s*|\s+){_KEEPING}(?: na| zara| please| yaar| bhai)?\.?", re.IGNORECASE)


def told(text: str) -> str | None:
    """"yaad rakhna ke …", "remember that …": the thing itself, or None when it isn't put like that."""
    from . import leftoff

    said = plain(text)
    if leftoff.asked(text):
        return None  # "kal maine kaunsi video banayi thi, yaad dila do": a question
    if not re.search(r"[?؟]\s*$", text) and (x := _KEEP_FIRST.fullmatch(said) or _KEEP_LAST.fullmatch(said)) and not _ASKS.search(" ".join(x[1].lower().split()[:3])):
        return x[1].strip(" ,.")
    if re.search(r"[?؟]\s*$", text) or re.search(r"\b(?:sakte|sakti|sakta) (?:ho|hai|hain)\b", said, re.IGNORECASE) or re.search(r"\bremind me (?:what|where|which|who|when|how|why)\b|\b(?:remember|yaad hai)\b.{0,30}\b(?:what|where|kya|kahan) (?:we|i|hum|maine|main)\b|\byaad (?:dilao|dila do) (?:ke |ki )?(?:\w+ ){0,4}(?:kya|kahan|kaun\w*|kab)\b", said, re.IGNORECASE):
        return None  # "can you remember things?"
    x = re.fullmatch(r"(?:\w+ )?(?:ye |yeh |ye baat |mera |meri )?yaad (?:rakhna|kar lo|rehna chahiye|dilana|dila dena|dilao)(?: na)?(?: (?:ke|ki|ye|yeh))? (.{4,200})", said, re.IGNORECASE) or re.fullmatch(r"(?:please |can you |could you )*remind me (?:to |that |about )?(.{4,200})", said, re.IGNORECASE) or re.fullmatch(r"mujhe (.{4,200}?)(?: ka| ke liye| ki)? yaad (?:dilana|dila dena|dila do)", said, re.IGNORECASE) or re.fullmatch(
        r"(?:please |can you |could you )*(?:remember|note(?: this| that| it)?(?: down)?|write (?:this |that |it )?down|save this|don't forget|do not forget|keep in mind)(?: that| this| for me)*:? (.{4,200})", said, re.IGNORECASE) or re.fullmatch(
        r"(.{4,200}?)(?: ye| yeh| isko| ise| mujhe)? yaad (?:rakhna|rakho|kar lo|dila dena|dilana|dila do|dila dijiye|dilao)(?: na| yaar| bhai| please)?", said, re.IGNORECASE) or re.fullmatch(r"(.{4,200}?)(?: ye| yeh)? (?:mat bhoolna|bhoolna mat|note kar lo)", said, re.IGNORECASE)
    if x:
        return x[1].strip()
    # "mujhe kal yaad dilana ke bill bharna hai"
    x = re.fullmatch(r"(?:mujhe |please )*(\w+(?: \w+){0,2}?)(?: mujhe)? yaad (?:dilana|dila dena|dila do|rakhna)(?: ke| ki)? (.{4,200})", said, re.IGNORECASE)
    return f"{x[1]} {x[2]}".strip() if x and _day(x[1], date(2026, 1, 1))[0] else None


# ------------------------------------------------------------------ saying it
def _by_word(about: str, hindi: bool) -> str:
    return (_REL_HI.get(about, about) if hindi else _REL_EN.get(about, about))


def _event(fact: dict, hindi: bool) -> str:
    """"आपका मैथ का एग्ज़ाम", "your maths exam"."""
    kind, _, who = fact["about"].partition(":")
    if hindi:
        word = _EVENT_HI.get(kind, kind)
        mine, of = ("आपकी", "की") if word in _SHE else ("आपका", "का")
        if who:
            person = _by_word(who, True)
            return f"{'आपकी' if person in _FEMALE else 'आपके'} {'बेटे' if person == 'बेटा' else 'कुत्ते' if person == 'कुत्ता' else person} {of} {word}"
        if kind == "trip" and fact["value"]:
            return f"{mine} {fact['value']} {of} {word}"
        return f"{mine} {fact['value'] + ' ' + of + ' ' if fact['value'] else ''}{word}"
    word = _EVENT_EN.get(kind, kind)
    return f"your {_by_word(who, False)}'s {word}" if who else f"your {fact['value'] + ' ' if fact['value'] else ''}{word}"


def line(fact: dict, today: date, hindi: bool) -> str:
    """One note as a sentence to the person."""
    kind, value, about = fact["kind"], fact["value"], fact["about"]
    day = date.fromisoformat(fact["day"]) if fact.get("day") else None
    if kind == "event":
        when = _day_words(day, today, hindi) if day else ""
        over = bool(day and (day < today or fact.get("result")))
        tail = (f" {fact['result']}" if hindi else f" ({fact['result']})") if fact.get("result") else ""
        what = _event(fact, hindi)
        she = _EVENT_HI.get(about.partition(":")[0], "") in _SHE
        return f"{when} {what} {('थी' if she else 'था') if over else 'है'}।{tail}" if hindi else f"{what[0].upper()}{what[1:]} {'was' if over else 'is'} {when}{tail}."
    if kind == "birthday":
        when = _day_words(_next_birthday(day, today), today, hindi)
        if hindi:
            person = _by_word(about, True)
            return f"{f'''आप{'की' if person in _FEMALE else 'के'} {'बेटे' if person == 'बेटा' else person} का''' if about else 'आपका'} जन्मदिन {when} है।"
        return f"Your {_by_word(about, False) + chr(39) + 's ' if about else ''}birthday is {when}."
    if hindi:
        person = _by_word(about, True)
        return {"relation": f"{'आपकी' if person in _FEMALE else 'आपके'} {'बेटे' if person == 'बेटा' else 'कुत्ते' if person == 'कुत्ता' else person} का नाम {value} है।", "home": f"आप {value} से हैं।", "work": f"आपका काम: {value}।", "note": f"{value} ({_day_words(day, today, True)})।" if day else f"{value}।",
                "channel": f"आपका चैनल {value} पर है।", "channel_name": f"आपके चैनल का नाम {value} है।", "subscribers": f"आपके {value} सब्सक्राइबर हैं।", "goal": f"आपका लक्ष्य: {value}।", "like": f"आपको {value} पसंद है।",
                "dislike": f"आपको {value} पसंद नहीं।", "favourite": f"{'आपकी पसंदीदा' if about in ('team', 'movie', 'book') else 'आपका पसंदीदा'} {_FAV_HI.get(about, about)} {value} है।"}.get(kind, f"{value}।")
    return {"relation": f"Your {_by_word(about, False)}'s name is {value}.", "home": f"You're from {value}.", "work": f"Your work: {value}.", "note": f"{value} ({_day_words(day, today, False)})." if day else f"{value}.", "channel": f"Your channel is about {value}.", "channel_name": f"Your channel is called {value}.",
            "subscribers": f"You have {value} subscribers.", "goal": f"Your goal: {value}.", "like": f"You like {value}.", "dislike": f"You don't like {value}.", "favourite": f"Your favourite {about} is {value}."}.get(kind, f"{value}.")


def _next_birthday(day: date, today: date) -> date:
    for year in range(today.year, today.year + 5):
        try:
            if (again := day.replace(year=year)) >= today:
                return again
        except ValueError:  # 29 February
            continue
    return day


# ------------------------------------------------------------------ asking on
#: slot -> (English, Hindi). "{v}" is what was just told.
_QUESTIONS = {
    "subscribers": ("How many subscribers do you have right now?", "अभी कितने सब्सक्राइबर हैं?"),
    "goal": ("And how far do you want to take it?", "और कहाँ तक ले जाना है? आपका लक्ष्य क्या है?"),
    "channel": ("By the way, what is your channel about?", "वैसे, आपका चैनल किस बारे में है?"),
    "work": ("And what do you do there?", "और आप करते क्या हैं?"),
    "birthday": ("By the way, when is your birthday?", "वैसे, आपका जन्मदिन कब है?"),
    "home": ("By the way, where are you from?", "वैसे, आप रहते कहाँ हैं?"),
    "favourite:player": ("Who is your favourite player?", "आपका पसंदीदा खिलाड़ी कौन है?"),
    "favourite:singer": ("Who is your favourite singer?", "आपका पसंदीदा सिंगर कौन है?"),
    "favourite:movie": ("Which one is your favourite?", "सबसे पसंदीदा फ़िल्म कौन सी है?"),
    "favourite:game": ("Which game do you play most?", "सबसे ज़्यादा कौन सा गेम खेलते हैं?"),
    "favourite:food": ("Now I'm hungry! What's your favourite dish?", "मुँह में पानी आ गया! सबसे पसंदीदा डिश कौन सी है?"),
    "why": ("What do you like most about it?", "इसमें सबसे अच्छा क्या लगता है?"),
    "ready": ("Are you ready for it?", "तैयारी कैसी चल रही है?"),
    "result": ("How did it go?", "कैसा रहा?"),
}
_AFTER_LIKE = ((r"cricket|football|hockey|tennis|sports?|kabaddi", "favourite:player"), (r"music|songs?|ga+n[aeo]|geet|singing|qawwali|ghazal", "favourite:singer"), (r"movies?|films?|cinema|dram[ae]s?", "favourite:movie"),
               (r"gam(es?|ing)", "favourite:game"), (r"food|khana|khane|cooking|biryani|pizza|burger", "favourite:food"))
#: asked by itself in quiet moments, one a day
_PROFILE = ("channel", "goal", "birthday", "favourite:food", "home")


def _next_question(fact: dict, notes: dict) -> str:
    kind = fact["kind"]
    slot = ""
    if kind == "like":
        slot = next((s for p, s in _AFTER_LIKE if re.search(rf"\b(?:{p})\b", fact["value"].lower())), "why")
    elif kind in ("channel", "channel_name"):
        slot = "subscribers" if not find(notes, "subscribers") else ""
        if kind == "channel_name" and not find(notes, "channel"):
            slot = "channel"
    elif kind == "subscribers":
        slot = "goal"
    elif kind == "home":
        slot = "work"
    elif kind == "event" and fact["day"] and ":" not in fact["about"] and fact["about"] in ("exam", "interview", "presentation", "match", "competition"):
        slot = "ready"
    if not slot or slot not in ("why", "ready", "result") and find(notes, *slot.split(":")[:1], slot.partition(":")[2]):
        return ""
    return slot if notes["asked"].get(slot, 0) < TIMES or slot in ("why", "ready", "result") else ""


def _ask(notes: dict, slot: str, now: datetime, fact: dict | None = None) -> None:
    notes["pending"] = {"slot": slot, "id": (fact or {}).get("id", ""), "at": now.isoformat(timespec="seconds")}
    if slot not in ("why", "ready", "result"):
        notes["asked"][slot] = notes["asked"].get(slot, 0) + 1


def _question(slot: str, hindi: bool) -> str:
    return _QUESTIONS[slot][hindi]


def due(notes: dict, today: date) -> tuple[dict, str] | None:
    """Something that calls for a word today: a birthday, an event of today or tomorrow, one that is over and not asked about."""
    for fact in reversed(notes["facts"]):
        if not fact.get("day") or fact.get("done") == today.isoformat():
            continue
        day = date.fromisoformat(fact["day"])
        if fact["kind"] == "birthday" and _next_birthday(day, today) == today:
            return fact, "birthday"
        if fact["kind"] == "note" and day == today and fact["at"][:10] != today.isoformat():
            return fact, "reminder"
        if fact["kind"] == "event":
            away = (day - today).days
            if -10 <= away < 0 and not fact.get("result") and fact.get("done") != "asked":
                return fact, "result"
            if away in (0, 1) and fact["at"][:10] != today.isoformat():
                return fact, "today" if away == 0 else "tomorrow"
        if fact["kind"] == "mood" and 1 <= (today - day).days <= 3:
            return fact, "mood"
    return None


def opener(notes: dict, now: datetime, hindi: bool, *, quiet: bool = False) -> str:
    """What it brings up by itself when a talk begins; ``quiet``: in a pause, where it may also ask to know somebody better (once a day)."""
    today = now.date()
    if found := due(notes, today):
        fact, why = found
        what = _event(fact, hindi) if fact["kind"] == "event" else ""
        fact["done"] = today.isoformat()
        if why == "birthday":
            person = _by_word(fact["about"], hindi) if fact["about"] else ""
            if hindi:
                return f"आज {'आपकी' if person in _FEMALE else 'आपके'} {'बेटे' if person == 'बेटा' else person} का जन्मदिन है, मेरी तरफ़ से भी मुबारक!" if person else "और हाँ, जन्मदिन बहुत बहुत मुबारक!"
            return f"It's your {person}'s birthday today, don't forget to call!" if person else "And happy birthday to you!"
        if why == "reminder":
            return f"आपने कहा था आज याद दिलाना: {fact['value']}।" if hindi else f"You asked me to remember this for today: {fact['value']}."
        if why == "result":
            fact["done"] = "asked"
            _ask(notes, "result", now, fact)
            when = _day_words(date.fromisoformat(fact["day"]), today, hindi)
            she = _EVENT_HI.get(fact["about"].partition(":")[0], "") in _SHE
            return f"{when} {what} {'थी' if she else 'था'} ना? {'कैसी रही' if she else 'कैसा रहा'}?" if hindi else f"{what[0].upper()}{what[1:]} was {when}, right? How did it go?"
        if why == "mood":
            notes["facts"].remove(fact)
            _ask(notes, "mood", now)
            return "पिछली बार आप थोड़े उदास थे। अब कैसा लग रहा है?" if hindi else "Last time you were feeling low. How are you now?"
        she = _EVENT_HI.get(fact["about"].partition(":")[0], "") in _SHE
        if hindi:
            return f"{'आज' if why == 'today' else 'कल'} {what} है ना? मेरी तरफ़ से {'ढेर सारी शुभकामनाएँ' if why == 'today' or she else 'ऑल द बेस्ट'}!"
        return f"{what[0].upper()}{what[1:]} is {why}, right? Good luck!"
    if quiet and notes["last_question"] != today.isoformat():
        slot = next((s for s in _PROFILE if notes["asked"].get(s, 0) < TIMES and not find(notes, s.split(":")[0], s.partition(":")[2])), "")
        if slot:
            notes["last_question"] = today.isoformat()
            _ask(notes, slot, now)
            return {"goal": ("By the way, what's your biggest goal this year?", "वैसे, इस साल का आपका सबसे बड़ा लक्ष्य क्या है?"),
                    "favourite:food": ("By the way, what's your favourite dish?", "वैसे, आपकी सबसे पसंदीदा डिश कौन सी है?")}.get(slot, _QUESTIONS[slot])[hindi]
    return ""


# ------------------------------------------------------------------ a message
_NO = re.compile(r"(?:nahi|no|nope|nah|skip|leave it|chhodo|chodo|rehne do|pata nahi|mujhe nahi pata|not now|don't know|i don't know|abhi nahi|kuch nahi|nothing|baad mein|later|never mind)(?: (?:yaar|bhai|hai|na|abhi|thanks))*", re.IGNORECASE)
_GOOD = re.compile(r"\b(achh[aie]|badhiya|zabardast|mast|great|good|well|amazing|awesome|perfect|pass(?:ed)?|jeet|won|selected|ho gaya|theek|nice|excellent|shandar|haan|yes|done|ready)\b", re.IGNORECASE)
_BAD = re.compile(r"\b(kharab|bura|buri|bekar|fail|bad|badly|terrible|awful|lost|haar|nahi|not (?:good|well|great)|mushkil|hard|tough|cancel\w*)\b", re.IGNORECASE)


def _answer(notes: dict, text: str, now: datetime, hindi: bool, female: bool) -> Heard | None:
    """The reply to the question it asked last. None: this is something else."""
    pending = notes.get("pending")
    if not pending:
        return None
    notes["pending"] = None
    if now - datetime.fromisoformat(pending["at"]) > WAITS:
        return None
    from . import smalltalk

    if pending["slot"] == "fix":  # a name it heard wrongly: "nahi, Babar Azam"
        wrong = next((f for f in notes["facts"] if f["id"] == pending["id"]), None)
        x = re.fullmatch(r"(?:nahi|no|not that|galat|wrong)(?: (?:nahi|no|galat|it's|its|naam|hai|wo|mera matlab|i said|i mean|maine kaha))* (.{2,40}?)(?: hai| bola| kaha)?", plain(text), re.IGNORECASE)
        if wrong is None or x is None or text.strip().endswith("?") or _ORDER.search(x[1]) or smalltalk.topic_of(x[1]):
            return None
        wrong["value"] = _tidy(x[1], name=True)
        return _thanks(notes, wrong, now, hindi, female, chain=False)
    slot, said = pending["slot"], plain(text)
    low = said.lower()
    fact = next((f for f in notes["facts"] if f["id"] == pending.get("id")), None)
    if text.strip().endswith(("?", "؟")) or _ASKS.search(low) or _ORDER.search(low) or len(said) > 200 or smalltalk.ends_call(text) or smalltalk.my_name(text):
        return None
    if slot == "forget_all":
        if re.match(r"(haan|yes|ok|okay|sure|bilkul|kar do|theek|ji)\b", low):
            notes.update(facts=[], asked={}, last_question="")
            return Heard("ठीक है, मैंने सब भुला दिया।" if hindi else "Done. I've forgotten everything.", "idle")
        return Heard(("अच्छा, तो कुछ नहीं भूलूँगी।" if female else "अच्छा, तो कुछ नहीं भूलूँगा।") if hindi else "Okay, I'll keep everything.")
    topic = smalltalk.topic_of(text)
    judged = slot in ("result", "ready", "mood")
    if judged and len(low.split()) > 6 and not (_GOOD.search(low) or _BAD.search(low)):
        return None
    if topic is not None and not (judged and (topic.key in ("smart", "insult") or _GOOD.search(low) and len(low.split()) <= 6) or judged and topic.key in ("fine", "ok", "sad", "tired", "laugh", "how")) and not _NO.fullmatch(low):
        return None
    if judged:
        bad, good = bool(_BAD.search(low)), bool(_GOOD.search(low))
        if slot == "result" and fact is not None:
            fact["result"], fact["done"] = _tidy(said)[:VALUE_MAX], "asked"
        if slot == "mood":
            return Heard(("कोई बात नहीं, धीरे धीरे ठीक होगा। मैं यहीं हूँ, बात करनी हो तो बोलिए।" if hindi else "It takes time. I'm here if you want to talk.") if bad else ("ये सुनकर दिल ख़ुश हो गया!" if hindi else "That makes me really happy!"), "worried" if bad else "happy")
        if slot == "ready":
            return Heard(("घबराइए मत, एक एक चीज़ लीजिए, हो जाएगा। बाद में पूछूँ{0} कैसा रहा।" if bad else "बहुत बढ़िया! ऑल द बेस्ट। बाद में पूछूँ{0} कैसा रहा।").format("गी" if female else "गा") if hindi
                         else ("Don't worry, one thing at a time. I'll ask you how it went!" if bad else "Great! Good luck, I'll ask you how it went."), "worried" if bad else "happy")
        return Heard(("ओह। कोई बात नहीं, अगली बार और अच्छा होगा। क्या मुश्किल लगा?" if hindi else "Oh. Never mind, next time will be better. What was the hard part?") if bad and not re.search(r"\bnahi (?:kharab|bura)\b", low)
                     else ("वाह, बहुत बहुत मुबारक! मुझे तो पहले से यक़ीन था।" if hindi else "Congratulations! I knew it.") if good else ("अच्छा, समझ {}। याद रखूँ{}।".format("गई" if female else "गया", "गी" if female else "गा") if hindi else "I see. I'll remember that."),
                     "worried" if bad else "happy")
    if _NO.fullmatch(low):
        notes["asked"][slot] = TIMES
        return Heard("कोई बात नहीं! जब मन हो तब बताइएगा।" if hindi else "No problem! Tell me whenever you like.")
    today = now.date()
    value = re.sub(rf"^(?:(?:{_MY}|main|mujhe|wo|woh|vo|it's|it is|its|they're|i think|i|um|uh|ji|haan|yes|favourite|of course|bas) )+", "", said, flags=re.IGNORECASE)
    value = _tidy(value, number=slot in ("goal", "subscribers"))
    kind, _, about = slot.partition(":")
    if kind == "birthday":
        day, _w = _day(said, today)
        if not day:
            return None
        new = _new("birthday", "", about=about, day=day, now=now)
    elif slot == "why":
        if fact is None or len(low.split()) < 1:
            return None
        new = _new("note", f"{fact['value']}: {value}", now=now)
    else:
        if not value or len(value.split()) > 14:
            return None
        if kind == "home":
            value = re.sub(r"\s+(?:mein|se)(?: (?:rehta|rehti|rehte)( hoon| hain)?| hoon)?$", "", value, flags=re.IGNORECASE)
        elif kind == "channel":
            value = re.sub(r"\s+(?:ke baare mein|par|pe|ka|wala)$|^(?:about|on)\s+|^channel\s+", "", value, flags=re.IGNORECASE)
        elif kind == "subscribers":
            value = re.sub(r"\s*(?:subscribers|hain|hai|about|around|almost|lagbhag|kareeb|qareeb)\s*", " ", value, flags=re.IGNORECASE).strip()
            if not re.search(r"\d|\b(?:lakh|hazar|hazaar|thousand|million|hundred|sau|zero|" + "|".join(_NUMBER) + r")\b", value.lower()):
                return None
        elif kind == "goal":
            value = re.sub(r"\s+(?:tak|karne hain|karna hai|chahiye|poore karne hain|pohanchna hai)\b.*$|^(?:to|till|up to)\s+", "", value, flags=re.IGNORECASE)
        elif kind == "work":
            value = re.sub(r"^(?:ek|a|an|work as|work at|am a|am)\s+|\s+(?:hoon|ka kaam (?:karta|karti)(?: hoon)?|karta hoon|karti hoon)$", "", value, flags=re.IGNORECASE)
        if re.match(r"(?:main|i|i'm|mera|meri|mere|my) ", low) and (slot not in ("home", "work") and not re.match(rf"(?:mera|meri|mere|my) (?:{about or kind}|favourite|goal|channel)", low)):
            return None  # something about themselves, not the answer
        if kind == "favourite" and (tail := re.fullmatch(r"(.+?) (?:wala|wali|wale)", value, re.IGNORECASE)) and (liked := find(notes, "like")):
            value = f"{tail[1]} {liked['value']}"
        new = _new(kind, _tidy(value, number=kind in ("goal", "subscribers"), name=kind in ("home",) or about in ("player", "singer")), about=about, now=now)
    _put(notes, new)
    return _thanks(notes, new, now, hindi, female, chain=slot != "why")


def _thanks(notes: dict, fact: dict, now: datetime, hindi: bool, female: bool, *, chain: bool = True) -> Heard:
    today = now.date()
    slot = _next_question(fact, notes) if chain else ""
    keep = "याद रखूँ" + ("गी" if female else "गा")
    kind, value = fact["kind"], fact["value"][:1].upper() + fact["value"][1:]
    if kind == "event":
        day = date.fromisoformat(fact["day"])
        if day < today:
            fact["done"] = "asked"
            _ask(notes, "result", now, fact)
            return Heard("अच्छा! और कैसा रहा?" if hindi else "Oh! And how did it go?")
        she = _EVENT_HI.get(fact["about"].partition(":")[0], "") in _SHE
        text = (f"अच्छा, {line(fact, today, True)} {keep}, और बाद में पूछूँ{'गी' if female else 'गा'} {'कैसी रही' if she else 'कैसा रहा'}।" if hindi else f"Got it: {line(fact, today, False)} I'll remember, and ask you how it went.")
    elif kind == "birthday":
        text = f"अच्छा! {line(fact, today, True)} {keep}, और उस दिन सबसे पहले मैं मुबारकबाद दूँ{'गी' if female else 'गा'}!" if hindi else f"Noted! {line(fact, today, False)} I won't forget."
    elif kind == "subscribers":
        text = f"{value} सब्सक्राइबर, शाबाश!" if hindi else f"{value} subscribers, well done!"
    elif kind == "goal":
        text = f"“{value}”: बढ़िया लक्ष्य है। {keep}, साथ मिलकर पहुँचेंगे।" if hindi else f"“{value}”: a good goal. I'll remember it, and we'll get there together."
    elif kind == "dislike":
        text = f"ठीक है, {value} नहीं। {keep}।" if hindi else f"Okay, no {value}. I'll remember."
    elif kind == "favourite":
        text = f"{value}! अच्छी पसंद है, {keep}।" if hindi else f"{value}! Good choice, I'll remember."
    elif kind == "relation":
        text = f"{value}, प्यारा नाम है! {keep}।" if hindi else f"{value}, what a nice name! I'll remember."
    elif kind == "like" and slot:
        text = f"अरे वाह, {value}! {keep}।" if hindi else f"Oh, {value}! I'll remember that."
    else:
        text = f"अच्छा! {keep}।" if hindi else "Good to know, I'll remember that."
    if slot:
        _ask(notes, slot, now, fact)
        text += " " + _question(slot, hindi)
    elif kind in ("favourite", "relation", "home", "channel_name"):
        notes["pending"] = {"slot": "fix", "id": fact["id"], "at": now.isoformat(timespec="seconds")}
    return Heard(text, "happy", kind, changed=[fact])


def _recall(notes: dict, text: str, now: datetime, hindi: bool, female: bool) -> Heard | None:
    """A question about something it was told."""
    said = plain(text)
    low, today = said.lower(), now.date()

    def full(pattern: str) -> re.Match | None:
        return re.fullmatch(rf"(?:(?:so|and|aur|to|acha|achha|batao|tell me|tumhe yaad hai|do you (?:know|remember)|yaad hai|tumhe pata hai) )*(?:{pattern})(?: (?:batao|yaad hai|pata hai|na|yaar|again|hai|tha|bolo))*", low)
    if full(r"(?:tum |tumhe )?mere baare mein (?:tum |tumhe )?(?:kya(?: kya)?|kuch)(?: (?:jaante|jante|yaad|pata|malum)(?: ho| hai)?)?|(?:tum |tumhe )?kya(?: kya)? yaad hai(?: (?:tumhe|mere baare mein))?|(?:what do )?you (?:know|remember) about me(?:in)?|what do you (?:know|remember)(?: about me(?:in)?)?|(?:what |everything )?(?:do )?you remember(?: about me(?:in)?)?|what have i told you|tumhe kya(?: kya)? yaad hai|maine (?:tumhe )?kya(?: kya)? bataya(?: tha)?"):
        if not notes["facts"]:
            _ask(notes, "channel", now)
            return Heard("अभी तो आपने ज़्यादा कुछ बताया नहीं। चलिए शुरू करते हैं: आपका चैनल किस बारे में है?" if hindi else "You haven't told me much yet. Let's start: what is your channel about?", kind="recall")
        shown = [f for f in notes["facts"] if f["kind"] != "mood"][-12:]
        return Heard(("मुझे याद है:\n" if hindi else "I remember:\n") + "\n".join(f"• {line(f, today, hindi)}" for f in reversed(shown)), kind="recall")
    rules = (
        (rf"{_MY} birthday kab(?: hota)?(?: hai| aata hai)?|when is my birthday|when's my birthday", "birthday", ""),
        (rf"{_MY} ({_REL})(?:'s| ka| ki| ke) birthday kab(?: hota)?(?: hai| aata hai)?|when is my ({_REL})'s birthday", "birthday", None),
        (rf"{_MY} ({_REL})(?:'s| ka| ki| ke) (?:naam|name)(?: kya)?(?: hai)?|what(?:'s| is) my ({_REL})'s name", "relation", None),
        (rf"{_MY} (?:sabse )?favourite (\w+) (?:kya|kaun|kaun sa|kaun si|konsa)(?: hai)?|what(?:'s| is) my favourite (\w+)|who(?:'s| is) my favourite (\w+)", "favourite", None),
        (r"main kahan (?:rehta|rehti|se)(?: hoon)?|where (?:do i live|am i from)", "home", ""), (r"main kya (?:kaam )?(?:karta|karti)(?: hoon)?|mera kaam kya(?: hai)?|what do i do(?: for a living)?|what(?:'s| is) my job", "work", ""),
        (rf"{_MY} channel (?:kis (?:baare mein|cheez ka|par)|kya)(?: hai)?|what(?:'s| is) my channel about", "channel", ""), (rf"{_MY} channel ka naam(?: kya)?(?: hai)?|what(?:'s| is) my channel(?:'s name| called)", "channel_name", ""),
        (rf"{_MY} kitne subscribers(?: hain)?|how many subscribers do i have", "subscribers", ""), (rf"{_MY} (?:goal|target|sapna|dream) kya(?: hai)?|what(?:'s| is) my (?:goal|dream|target)", "goal", ""),
        (r"mujhe kya(?: kya)? pasand(?: hai)?|what do i like", "like", ""))
    for pattern, kind, about in rules:
        x = full(pattern)
        if not x:
            continue
        if about is None:
            word = next((g for g in x.groups() if g), "")
            about = _FAV.get(word, word) if kind == "favourite" else _rel(word)
        if kind == "like":
            liked = [f["value"] for f in notes["facts"] if f["kind"] in ("like", "favourite")]
            if liked:
                return Heard(f"आपको {', '.join(liked[-6:])} पसंद है।" if hindi else f"You like {', '.join(liked[-6:])}.", kind="recall")
        own = next((f for f in reversed(notes["facts"]) if f["kind"] == kind and f["about"] == about), None)
        if own:
            return Heard(line(own, today, hindi), kind="recall")
        slot = f"{kind}:{about}" if about else kind
        if kind != "like":
            notes["pending"] = {"slot": slot, "id": "", "at": now.isoformat(timespec="seconds")}
        return Heard(f"ये आपने अभी तक बताया नहीं। बता दीजिए, याद रखूँ{'गी' if female else 'गा'}।" if hindi else "You haven't told me that yet. Tell me and I'll remember.", kind="recall")
    if full(r"mujhe kya(?: kya)?(?: \w+)? (?:nahi pasand|pasand nahi)|what (?:don't|do not) i like|what i (?:don't|do not) like|what do i (?:hate|not like)"):
        out = [f["value"] for f in notes["facts"] if f["kind"] == "dislike"]
        if out:
            return Heard(f"आपको {', '.join(out[-6:])} पसंद नहीं।" if hindi else f"You don't like {', '.join(out[-6:])}.", kind="recall")
    planned = full(r"(?:(?:mera|meri|mujhe|main|hum) )*(kal|parso|aaj|\w+) (?:(?:mera|meri|mujhe|ko|ka) )*(?:kya(?: kya)?(?: (?:karna|hai|plan|program|kaam))*|(?:kya )?plan kya)(?: (?:mujhe|hai|mera|tha|na))*|(?:what (?:do i have|have i got|am i doing|is my plan(?: for)?|are my plans(?: for)?)|do i have anything) (?:on |for )?(\w+)")
    if planned and (day := _day(planned[1] or planned[2], today)[0]) and day > today:
        hits = [f for f in notes["facts"] if (f["day"] == day.isoformat() or f["kind"] == "note" and not f["day"] and _day(f["value"].lower(), today)[0] == day) and f["kind"] in ("event", "note") or f["kind"] == "birthday" and _next_birthday(date.fromisoformat(f["day"]), today) == day]
        when = _day_words(day, today, hindi)
        if hits:
            return Heard("\n".join(line(f, today, hindi) for f in hits), kind="recall")
        return Heard(f"{when} के लिए आपने मुझे कुछ नहीं बताया। कुछ है?" if hindi else f"You haven't told me about anything {when}. Is there something?", kind="recall")
    if x := full(r"(?:ye |yeh )?(\w+(?: \w+)?) kaun(?: hai| hain)?|who(?:'s| is) (\w+(?: \w+)?)"):
        own = next((f for f in notes["facts"] if f["kind"] in ("relation", "favourite") and f["value"].lower() == (x[1] or x[2])), None)
        if own:
            return Heard(line(own, today, hindi), kind="recall")
    if re.search(r"\bkab\b|^when\b", low):  # "when are we going to Dubai?"
        named = [f for f in notes["facts"] if f["kind"] in ("event", "note") and f["day"] and set(f["value"].lower().split()) & (set(low.split()) - _DULL)]
        if named:
            return Heard(line(named[-1], today, hindi), kind="recall")
    if x := re.search(r"\b(?:mer[aie] |my )?(?:\w+ )?(" + "|".join(_EVENTS.values()) + r")\b.*\bkab\b|\bwhen(?:'s| is) my (?:\w+ )?(" + "|".join(_EVENTS.values()) + r")\b", low):
        kind = next(k for k, forms in _EVENTS.items() if re.fullmatch(forms, x[1] or x[2]))
        own = next((f for f in reversed(notes["facts"]) if f["kind"] == "event" and f["about"].partition(":")[0] == kind), None)
        if own:
            return Heard(line(own, today, hindi), kind="recall")
        return None
    if x := full(r"maine (?:tumhe )?(.{2,40}?) ke baare mein kya (?:bataya|kaha|bola)(?: tha)?|what did i (?:tell|say)(?: to)?(?: you)? about (.{2,40})"):
        wanted = set((x[1] or x[2]).lower().split()) - _DULL
        hits = [f for f in notes["facts"] if wanted & set(f"{f['value']} {f['about']} {f['kind']}".lower().replace(":", " ").split())]
        if hits:
            return Heard("\n".join(line(f, today, hindi) for f in hits[-4:]), kind="recall")
        return Heard("इस बारे में तो मुझे कुछ याद नहीं। बताइए?" if hindi else "I don't have anything about that. Tell me?", kind="recall")
    return _look_up(notes, text, low, today, hindi)


#: "mujhe kya karna tha?", "what did I ask you to remember?"
_WHAT_PLAN = re.compile(r"\b(?:mujhe|main|maine|mera|meri|hume|hamen|hum|mujhko)\b.*\b(?:kya|kia|kaun\w*|kis)\b.*\b(?:\w{2,}n[aei]|plan|program|yaad|kaha|bola|kaam)\b|\b(?:kya|kia) (?:kya )?(?:\w+n[aei]) (?:tha|thi|the|hai|hain)\b.*|\bwhat (?:did|do|should|must|was|am|were|have|had) (?:i|we)\b.*\b(?:do|make|edit|remember|remind|supposed|plan\w*|have to|need to|tell you|ask you|note|finish|record|buy|upload)\b|"
                        r"\bwhat (?:is|was|are|were) (?:my|the|our) (?:plans?|reminders?|to ?do\w*|notes?|task)\b|\b(?:kya|kia)\b.*\byaad (?:dila\w*|rakhn\w*|karwa\w*)\b", re.IGNORECASE)
_ASKING = {"kya", "kia", "kab", "kahan", "kaun", "kaunsa", "kaunsi", "kaunse", "kon", "konsa", "konsi", "kis", "kiska", "kiski", "kiske", "kisne", "kitna", "kitne", "kitni", "kaisa", "kaisi", "what", "what's", "which", "who", "who's", "whose", "when", "where", "how", "much", "many", "did", "do", "does", "was", "were", "are", "tell", "batao", "bata", "know",
           "sa", "si", "tha", "thi", "the", "thay", "me", "you", "tum", "tumhe", "tumko", "maine", "ne", "said", "say", "kaha", "bola", "bataya", "yaad", "remember", "remind", "remembered", "ka", "karna", "karni", "karne", "banana", "banani", "banane", "make", "video", "videos", "it", "this", "that", "ye", "wo", "supposed", "ask", "asked", "mein", "par", "pe", "hogi", "hoga", "name", "naam", "wali", "wala", "wale", "need", "should", "chahiye", "will", "be"}


#: words for one thing, in the three languages: "the pet" finds the note about the billi, "which city" the one about Lahore
_ALIKE = {w: group for group, line in {
    "pet": "billi kutta kutte kutti cat dog pet pets tota parrot janwar bird khargosh rabbit puppy", "child": "beti beta bachchi bachcha bachche bacha bachi son daughter child kid kids larka larki",
    "sponsor": "sponsor sponsors sponsored sponsorship sponser company brand paise paisa paid pay pays paying deal client", "edit": "edit edits editing editor edited",
    "camera": "camera kemra shoot shoots shooting film filming lens gear", "food": "food khana khane eat eating allergic allergy allergies avoid parhez dish",
    "topic": "topic series mauzu mauzoo subject theme about idea socha sochi", "travel": "safar trip travel travelling traveling jana jaana jaane jane jaunga shehar sheher shahar city country mulk jagah going go visit shooting tour flight ghoomne ghumne",
    "born": "birthday born paida salgirah saalgirah janamdin tareekh tarikh date", "colour": "colour color rang colours colors", "meet": "interview baat talk meeting milna milne mulaqat call podcast guest mehmaan mehman",
    "video": "video videos vlog vlogs clip clips episode review reel short shorts", "buy": "kharidna khareedna kharidne khareedne kharid buy lena leni lene purchase order bazar bazaar market shopping", "phone": "phone mobile iphone number",
    "money": "paise paisa money rupay rupaye price qeemat fees fee budget kharcha", "work": "job naukri kaam office work", "partner": "biwi shohar wife husband partner", "friend": "dost friend yaar saathi", "home": "ghar home rehta rehti live address",
    "goal": "goal target maqsad subscribers milestone", "like": "pasand favourite favorite best achha", "day": "kab when din day date tareekh tarikh time waqt", "name": "naam name called bulate bulaate",
}.items() for w in line.split()}
#: words that can stand for two things
_ALSO = {"shoot": {"camera", "video"}, "shooting": {"camera", "travel", "video"}, "brand": {"sponsor", "camera"}, "podcast": {"meet", "video"}, "interview": {"meet", "video"}, "kahan": {"travel", "home"}, "where": {"travel", "home"}, "review": {"video"}, "date": {"born", "day"}}


def _alike(words: str) -> set[str]:
    """The things a sentence is about, whatever word was used for them."""
    found: set[str] = set()
    for w in re.findall(r"[^\W_]+", plain(words).lower()):
        found |= _ALSO.get(w) or ({_ALIKE[w]} if w in _ALIKE else set())
    return found


def _bare(words: str) -> set[str]:
    from .controls import _snd

    return {_snd(w) for w in re.findall(r"[^\W_]+", plain(words).lower()) if w not in _ASKING and w not in _DULL and w not in _ALL_DAYS and len(w) > 2} - {""}


_ALL_DAYS = {w for k in _DAYS for w in k.split()} | {"kal", "aaj", "parso", "today", "tomorrow", "week", "hafte", "agli", "agle", "agla", "next", "pichli", "last"}


def _look_up(notes: dict, text: str, low: str, today: date, hindi: bool) -> Heard | None:
    """0.8.6: any note, asked for in other words: "who is the sponsor?", "mujhe Friday ko kya karna tha?"."""
    if not (_ASKS.search(low) or text.strip().endswith(("?", "؟"))):
        return None
    kept = [f for f in notes["facts"] if f["kind"] in ("note", "event", "relation", "birthday", "favourite", "goal", "like", "dislike")]
    if not kept:
        return None
    mine = bool(re.search(rf"\b(?:{_MY[3:-1]}|mujhe|mujhko|maine|main|mein|apn[aei]|i|me|we|hum|humne|hume)\b", low))

    def told_them(found: list[dict]) -> Heard:
        return Heard("\n".join(line(f, today, hindi) for f in found[-4:]), kind="recall")
    wanted = _bare(text)
    scored = sorted(((len(wanted & _bare(f"{f['value']} {f['about'].replace(':', ' ')}")), i) for i, f in enumerate(kept)), reverse=True)
    if wanted and scored[0][0] >= max(1, (len(wanted) + 1) // 2) and (kept[scored[0][1]]["kind"] in ("note", "event") or mine):
        return told_them([kept[scored[0][1]]])
    if mine and not re.search(r"\b(?:clip \d|setting|settings|autopilot|caption\w*|publish\w*|upload\w*)\b", low):
        about, asked_day = _alike(text), _day(low, today)[0]
        points = []
        for i, f in enumerate(kept):
            words = f"{f['value']} {f['about'].replace(':', ' ')} {'birthday' if f['kind'] == 'birthday' else ''} {'naam' if f['kind'] == 'relation' else ''}"
            that_day = bool(asked_day) and (f["day"] == asked_day.isoformat() or _day(f["value"].lower(), today)[0] == asked_day)
            if asked_day and not that_day and (f["day"] or _day(f["value"].lower(), today)[0]):
                continue  # another day's plan
            score = 2 * len(wanted & _bare(words)) + len((about - {"name", "day", "like"}) & _alike(words)) + 0.5 * len(about & {"name", "like"} & _alike(words)) + 2 * that_day
            points.append((score, i))
        points.sort(reverse=True)
        best = [kept[i] for score, i in points if score >= 1 and score == points[0][0]]
        if 1 <= len(best) <= 3:
            return told_them(best[::-1])
    if _WHAT_PLAN.search(low) or re.search(r"\b(?:agli|agla|next)\b", low) and not wanted:
        past = bool(re.search(r"\b(?:yesterday|pichl[aei]|last)\b", low))
        day = _day(low, today, past=past)[0]
        on = [f for f in kept if day and f["day"] == day.isoformat()]
        if on:
            return told_them(on)
        if day and wanted:
            return None
        if not day:
            ahead = [f for f in kept if (not f["day"] or f["day"] >= today.isoformat()) and (f["kind"] == "event" or is_plan(f["value"]) or "yaad" in low or "remember" in low or "remind" in low or "note" in low)]
            return told_them(ahead) if ahead else None
    return None


def _forget(notes: dict, text: str, now: datetime, hindi: bool) -> Heard | None:
    said = plain(text)
    x = re.fullmatch(r"(?:please )?forget(?: about)?(?: that| my)? (.{2,60})|(.{2,60}?)(?: ko| ki baat| wali baat| ke baare mein)? bhool ja(?:o|na|iye|ie|yiye)?", said, re.IGNORECASE)
    if not x:
        return None
    what = (x[1] or x[2]).lower()
    if re.fullmatch(r"(?:sab|sab kuch|everything|all|it all|everything about me|mere baare mein sab|sab kuch jo .*)", what):
        if not notes["facts"]:
            return Heard("मेरे पास कुछ है ही नहीं भूलने को।" if hindi else "There's nothing to forget.")
        notes["pending"] = {"slot": "forget_all", "id": "", "at": now.isoformat(timespec="seconds")}
        count = len(notes["facts"])
        return Heard(f"पक्का? मुझे आपकी {count} बातें याद हैं। सब भुला दूँ?" if hindi else f"Are you sure? I remember {count} things about you. Forget them all?", "worried")
    wanted = {_FAV.get(w, _rel(w)) for w in re.sub(rf"\b{_MY}\b", " ", what).split()} - _DULL
    scores = [(len(wanted & set(re.sub(r"[:,]", " ", f"{f['value']} {f['about']} {f['kind']}".lower()).split())), f) for f in notes["facts"]]
    best = max((s for s, _f in scores), default=0)
    if not best:
        return None
    gone = [f for s, f in scores if s == best]
    notes["facts"] = [f for f in notes["facts"] if f not in gone]
    return Heard("ठीक है, ये भुला दिया।" if hindi else "Okay, I've forgotten that.", "idle", "forget", changed=gone)


def hear(notes: dict, text: str, *, now: datetime, hindi: bool, female: bool = False, work: bool = False) -> Heard | None:
    """The answer when this message is about what it remembers: an answer to its question, a question, "forget", or something to keep.
    ``notes`` is changed in place. ``work``: "remember …" about clips and captions belongs to the editing memory."""
    if not (text or "").strip() or len(text) > 400:
        return None
    said_to_keep = told(text)
    fact = learn(said_to_keep or text, now.date(), now)
    if _SECRET.search(plain(text)) and (said_to_keep or fact or notes.get("pending")):
        notes["pending"] = None
        return Heard("पासवर्ड, कोड और कार्ड नंबर मैं याद नहीं रखता। उन्हें किसी को मत बताइए।".replace("रखता", "रखती" if female else "रखता") if hindi else "I don't keep passwords, codes or card numbers. Please don't share them with anybody.", "worried")
    if fact is None:
        waiting, notes["pending"] = notes["pending"], None
        if (reply := _recall(notes, text, now, hindi, female) or _forget(notes, text, now, hindi)) is not None:
            return reply
        notes["pending"] = waiting
        if (reply := _answer(notes, text, now, hindi, female)) is not None:
            return reply
    if fact is not None:
        notes["pending"] = None
        _put(notes, fact)
        if fact["kind"] == "event" and ":" not in fact["about"] and fact["day"] <= now.date().isoformat() and re.search(r"\b(aaya|aayi|aya|gaya|gayi|hua|hui|tha|thi|was|went|got|passed|failed|won|lost)\b", low := plain(text).lower()) and (_GOOD.search(low) or _BAD.search(low)):
            _ask(notes, "result", now, fact)  # told together with how it went
            return _answer(notes, text, now, hindi, female) or _thanks(notes, fact, now, hindi, female)
        return _thanks(notes, fact, now, hindi, female)
    day, words = _day(said_to_keep, now.date()) if said_to_keep else (None, "")
    if said_to_keep and (not work or day or is_plan(said_to_keep)):
        value = _tidy(re.sub(rf"\s*\b{re.escape(words)}\b(?: ko)?\s*", " ", said_to_keep, count=1, flags=re.IGNORECASE)) if words else _tidy(said_to_keep)
        new = _new("note", value[:1].upper() + value[1:], day=day, now=now)
        _put(notes, new)
        if day and day > now.date():
            when = _day_words(day, now.date(), hindi)
            return Heard(f"ठीक है, {new['value']}। {when} बात होगी तो याद दिला दूँ{'गी' if female else 'गा'}।" if hindi else f"Got it: {new['value']}. I'll bring it up when we talk {when}.", "happy", "note", changed=[new])
        return Heard("ठीक है, याद रखूँगी।" if hindi and female else "ठीक है, याद रखूँगा।" if hindi else "Got it, I'll remember that.", "happy", "note", changed=[new])
    return None


def feeling(notes: dict, now: datetime) -> None:
    """Somebody was sad: it asks about it another day, once."""
    notes["facts"] = [f for f in notes["facts"] if f["kind"] != "mood"] + [_new("mood", "sad", day=now.date(), now=now)]


def known(notes: dict, today: date) -> str:
    """For a connected model: what it knows, in a few lines."""
    return "\n".join(f"- {line(f, today, False)}" for f in notes["facts"][-25:] if f["kind"] != "mood")


def listed(notes: dict, today: date) -> list[dict]:
    return [{"id": f["id"], "kind": f["kind"], "text": line(f, today, False), "value": f["value"], "at": f["at"]} for f in reversed(notes["facts"]) if f["kind"] != "mood"]


def add(notes: dict, text: str, now: datetime) -> dict:
    """Written into the list in Settings."""
    if _SECRET.search(plain(text)):
        raise ValueError("Passwords, codes and card numbers are not kept here.")
    return _put(notes, learn(text, now.date(), now) or _new("note", _tidy(text), now=now))


def no_question(notes: dict, heard: Heard) -> None:
    """Follow-up questions are switched off: only what it says, except when it has to be sure ("forget everything?")."""
    slot = (notes.get("pending") or {}).get("slot", "")
    if slot in _QUESTIONS or slot.startswith("favourite:"):
        notes["pending"] = None
        if heard.kind != "recall":
            for asked in _QUESTIONS.get(slot, ()):
                heard.text = heard.text.replace(asked, "").strip()
