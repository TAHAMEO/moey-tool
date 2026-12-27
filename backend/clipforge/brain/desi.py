"""0.8.4: Hindi, Urdu and Hinglish (Roman Hindi/Urdu) orders, read without any AI model.

Hinglish was close to unreadable for the Brain: "clip 2 kal shaam 6 baje post kar do" was understood as "publish clip 2" with
its time lost, which queued the clip straight away. :func:`to_english` turns such a message into the plain English order the
rest of the Brain already understands ("publish clip 2 tomorrow at 6:00 pm"), so there is one set of rules for what happens,
whatever language it is asked in. Three steps:

1. every script becomes one spelling: Devanagari and Urdu words, and the many Roman spellings, map to one Roman key;
2. the parts of the order are found: what to do, which clips, how many, when, where, which captions, how long;
3. they are written as one English sentence. A message without a known order is returned unchanged (and marked so).

"don't" and questions are decided first: "post mat karo" never posts, "clip 2 post ho gaya?" asks.
"""

from __future__ import annotations

import re
import unicodedata

_URL = re.compile(r"(?:https?://|www\.)\S+|\b(?:youtu\.be|(?:m\.)?youtube\.com|instagram\.com)/\S+", re.IGNORECASE)

#: one key -> its other spellings: Roman, Devanagari, Urdu
_WORDS: dict[str, str] = {
    # doing
    "banao": "banao bnao banado bnado bana bna banaao banaiye banaen banaein banana bnana banaye banade बनाओ बना बनाना बनाइए बनाइये बनाएं बनादो بناؤ بناو بنا بنانا بنائیں بنائیے",
    "nikalo": "nikalo nikal nikaal nikaalo nikaldo निकालो निकाल نکالو نکال",
    "karo": "karo kro krdo kardo kar kr karna krna karen karein kare kijiye kijie karie कर करो करना करें कीजिए कीजिये करदो کرو کر کرنا کریں کیجئے کیجیے",
    "do": "do dou dena dedo de dijiye dijie दो दे देना दीजिए दीजिये دو دے دینا دیجئے دیں",
    "post": "post posting पोस्ट پوسٹ", "publish": "publish पब्लिश پبلش", "upload": "upload अपलोड اپلوڈ اپ‌لوڈ",
    "dalo": "dalo daal dal daalo daldo डालो डाल ڈالو ڈال", "schedule": "schedule shedule शेड्यूल शेड्यूल شیڈول",
    "roko": "roko rok rook roko रोको रोक روکو روک", "band": "band bandh बंद बन्द بند", "pause": "pause पॉज़ पॉज پاز",
    "chalu": "chalu chaalu shuru shru चालू शुरू शुरु چالو شروع", "dobara": "dobara dubara phir phr fir wapas दोबारा फिर वापस دوبارہ پھر واپس",
    "lagao": "lagao laga lagado lagana lga lagaiye लगाओ लगा लगाना لگاؤ لگاو لگا لگانا", "hatao": "hatao hata hatado hatana nikaal हटाओ हटा हटाना ہٹاؤ ہٹاو ہٹا ہٹانا",
    "kaato": "kaato kato kaat katdo काटो काट کاٹو کاٹ", "badlo": "badlo badal badaldo बदलो बदल بدلو بدل", "rakho": "rakho rakh rkho रखो रख رکھو رکھ",
    "batao": "batao bata btao bta batado bataiye btana batana बताओ बता बताइए बताना بتاؤ بتاو بتا بتائیں بتانا", "dikhao": "dikhao dikha दिखाओ दिखा دکھاؤ دکھاو دکھا",
    "approve": "approve manzoor अप्रूव मंज़ूर मंजूर منظور", "samjhao": "samjhao samjha समझाओ سمجھاؤ",
    # not
    "mat": "mat mt nahi nahin nhi na naa mut मत नहीं नही न ना مت نہیں نہ",
    # asking
    "kya": "kya kia kiya क्या کیا", "kab": "kab कब کب", "kitna": "kitna kitne kitni ktna कितना कितने कितनी کتنا کتنے کتنی", "kahan": "kahan kahaan kaha kidhar कहाँ कहां कहा کہاں کدھر",
    "kaise": "kaise kese kaisa kaisi कैसे कैसा कैसी کیسے کیسا کیسی", "kyun": "kyun kyu kyon kiun क्यों क्यूँ کیوں", "kaun": "kaun kon konsa kaunsa कौन कौनसा کون کونسا",
    # being and past
    "hua": "hua huwa hui hue huye hogaya हुआ हुई हुए ہوا ہوئی ہوئے", "ho": "ho hoga hogi raha rahi rahe rha rhi rhe हो होगा रहा रही रहे ہو ہوگا رہا رہی رہے", "gaya": "gaya gya gayi gaye chuka chuki गया गयी गई गए चुका گیا گئی گئے چکا",
    "tha": "tha thi the था थी थे تھا تھی تھے", "hai": "hai hain he h है हैं ہے ہیں", "sakte": "sakte sakta sakti skte skta saktay सकते सकता सकती سکتے سکتا سکتی",
    "kharab": "kharab fail failed masla खराब ख़राब फेल मसला خراب فیل مسئلہ",
    # time
    "aaj": "aaj aj आज آج", "kal": "kal kl कल کل", "parson": "parson parso parsoon परसों परसो پرسوں", "abhi": "abhi abi foran turant अभी तुरंत फ़ौरन फौरन ابھی فوراً فورا",
    "subah": "subah subha subh सुबह صبح", "dopahar": "dopahar dopehar dopeher dupehar दोपहर دوپہر", "shaam": "shaam sham shyam शाम شام", "raat": "raat rat रात رات",
    "baje": "baje bajay bje bajke baj बजे बजकर बज بجے بج", "ghante": "ghante ghanta ghanton घंटे घंटा घण्टे گھنٹے گھنٹہ", "minat": "minute minutes minat mint मिनट منٹ",
    "roz": "roz rozana roj rozaana daily रोज़ रोज रोज़ाना रोजाना روز روزانہ", "din": "din दिन دن", "baad": "baad bad बाद بعد", "saade": "saade sade sadhe साढ़े साढे ساڑھے",
    "sawa": "sawa सवा سوا", "paune": "paune pone पौने پونے", "har": "har हर ہر",
    "monday": "somvar somwar peer pir सोमवार पीर پیر سوموار", "tuesday": "mangal mangalvar mangalwar मंगलवार मंगल منگل", "wednesday": "budh budhvar budhwar बुधवार बुध بدھ",
    "thursday": "guruvar jumerat jumeraat गुरुवार जुमेरात جمعرات", "friday": "shukravar shukrwar jumma juma शुक्रवार जुम्मा जुमा جمعہ", "saturday": "shanivar shaniwar hafta शनिवार ہفتہ",
    "sunday": "ravivar raviwar itwar itvar रविवार इतवार اتوار",
    # things
    "clip": "clip klip क्लिप کلپ", "clips": "clips klips क्लिप्स क्लिपें کلپس", "shorts": "shorts short shots शॉर्ट्स शॉर्ट शार्ट्स शोर्ट्स شارٹس شارٹ", "reels": "reels reel रील्स रील ریلز ریل",
    "video": "video vidio vedio videos वीडियो विडियो वीडियोज़ वीडियोज ویڈیو ویڈیوز", "captions": "captions caption kaption subtitles subtitle कैप्शन कैप्शंस कैप्शन्स सबटाइटल کیپشن کیپشنز سب‌ٹائٹل",
    "karaoke": "karaoke kareoke कराओके कैराओके کراوکے کراؤکے", "sab": "sab sb sabhi saare sare saari sari tamam poora pura सब सभी सारे सारी तमाम पूरा سب سبھی سارے ساری تمام پورا", "kuch": "kuch kuchh kch कुछ کچھ",
    "kaam": "kaam kam काम کام", "tasks": "tasks task टास्क टास्क्स ٹاسک", "report": "report रिपोर्ट رپورٹ", "chhota": "chhota chota choti chote chhoti छोटा छोटी छोटे چھوٹا چھوٹی چھوٹے", "lamba": "lamba lambi lambe लंबा लम्बा लंबी لمبا لمبی",
    "pehla": "pehla pehle pehli pahla pahle phle pehlay पहला पहले पहली پہلا پہلے پہلی", "aakhri": "aakhri akhri आखिरी आख़िरी آخری", "second": "second seconds sec sekand सेकंड सेकेंड सैकंड سیکنڈ",
    "acha": "acha accha achha achi best behtar अच्छा अच्छे अच्छी बेहतर اچھا اچھے بہتر", "views": "views व्यूज़ व्यूज ویوز", "kharcha": "kharcha paisa paise kharch खर्चा ख़र्चा पैसा पैसे خرچہ خرچ پیسے پیسہ",
    "time": "time waqt samay टाइम समय वक़्त वक्त ٹائم وقت", "namaste": "namaste namaskar salam salaam assalam asalam नमस्ते नमस्कार सलाम سلام السلام", "suprabhat": "suprabhat shubh sbh सुप्रभात शुभ",
    "linkedin": "linkedin लिंक्डइन لنکڈان", "threads": "threads थ्रेड्स تھریڈز", "bluesky": "bluesky ब्लूस्काई بلوسکائی",
    "youtube": "youtube यूट्यूब यूटूब یوٹیوب", "instagram": "instagram insta इंस्टाग्राम इंस्टा انسٹاگرام انسٹا", "tiktok": "tiktok टिकटॉक टिकटोक ٹک‌ٹاک", "facebook": "facebook फेसबुक فیس‌بک",
    "tum": "tum tu aap ap तुम आप तू تم آپ", "force": "force zabardasti फोर्स ज़बरदस्ती زبردستی",
    "aur": "aur or और اور", "good": "good गुड گڈ", "morning": "morning मॉर्निंग मोर्निंग مارننگ", "evening": "evening इवनिंग ایوننگ", "night": "night नाइट نائٹ",
    "tak": "tak तक تک", "se": "se say से سے", "wala": "wala wali wale वाला वाली वाले والا والی والے", "is": "is iss ye yeh इस यह ये اس یہ", "ke": "ke ka ki ko के का की को کے کا کی کو", "par": "par pe pr per पर पे پر پہ", "mein": "mein me main में मे میں",
}
_KEY = {unicodedata.normalize("NFC", s): key for key, forms in _WORDS.items() for s in (key, *forms.split())}
_NUMBERS = {n: str(i) for i, names in enumerate((
    "ek एक ایک", "do दो دو", "teen tin तीन تین", "char chaar चार چار", "paanch panch पांच पाँच پانچ", "chhe chhah cheh che छह छः छे چھ چھے", "saat सात سات", "aath ath आठ آٹھ", "nau नौ نو",
    "das dus दस دس", "gyarah ग्यारह گیارہ", "barah baarah बारह بارہ"), start=1) for n in names.split()}
#: words that show a message is Hindi/Urdu in Roman letters (English words of the table do not)
_DESI = {"banao", "nikalo", "karo", "dalo", "roko", "chalu", "dobara", "lagao", "hatao", "kaato", "badlo", "rakho", "batao", "dikhao", "mat", "kya", "kab", "kitna", "kahan", "kaise", "kyun", "kaun", "hua", "gaya", "tha", "hai", "sakte", "aaj", "kal", "parson", "abhi", "subah", "dopahar", "shaam", "raat", "baje", "ghante", "roz", "baad", "saade", "sab", "kuch", "kaam", "chhota", "lamba", "pehla", "aakhri", "acha", "namaste", "suprabhat", "wala", "mein", "ke", "par", "se", "tum"}
#: ... but these spellings are English words too, and count only next to others
_ALSO_ENGLISH = {"do", "is", "me", "main", "the", "he", "or", "per", "par", "to", "daily", "best", "time", "say", "bad", "band", "hue", "rat", "sham", "dal", "sec", "short", "post", "bandh", "na", "h", "a", "tin", "ath",
                 "fir", "har", "tu", "ho", "sari", "shots", "mint", "das", "hi", "kaisa", "jam", "ki", "pr", "on", "pir", "peer", "phir", "pause", "force", "kam", "kr", "kl", "aj", "ap", "sb", "pone", "baj", "loo"}
TIME_WORDS = {"kal", "parson", "subah", "dopahar", "shaam", "raat", "baje", "ghante", "minat", "baad", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"}


def tokens(text: str) -> list[str]:
    """The message in one spelling: keys of the table, digits, and other words as they are."""
    text = unicodedata.normalize("NFC", _URL.sub(" ", text or "")).lower().replace("\u200c", " ")
    text = text.translate({ord(a): str(i % 10) for i, a in enumerate("०१२३४५६७८९۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩")})
    out = []
    for raw in re.findall(r"\d{1,2}:\d{2}|\d+|[^\W\d_]+(?:[\u0900-\u097f\u0600-\u06ff'’]+[^\W\d_]*)*", text):
        out.append(_KEY.get(raw, raw))
    return out


def is_desi(text: str) -> bool:
    """Hindi or Urdu, in any script?"""
    plain = _URL.sub(" ", text or "")
    if re.search(r"[\u0900-\u097f\u0600-\u06ff]", plain):
        return True
    words = re.findall(r"[a-z]+", plain.lower())
    strong = [w for w in words if _KEY.get(w) in _DESI and w not in _ALSO_ENGLISH and w not in ("captions",)]
    weak = [w for w in words if _KEY.get(w) and (w in _ALSO_ENGLISH or w in _NUMBERS)]
    return len(strong) >= 2 or (len(strong) == 1 and (len(words) <= 6 or len(weak) >= 1))


def _number(word: str) -> str | None:
    return word if word.isdigit() else _NUMBERS.get(word)


def _when(t: list[str], raw: list[str]) -> tuple[str, bool]:
    """(English time, was a time named but not read?)"""
    has = set(t)
    part = next((p for p in ("subah", "dopahar", "shaam", "raat") if p in has), None)
    day = ("today" if "aaj" in has else "tomorrow" if "kal" in has else "day after tomorrow" if "parson" in has else
           next((f"on {d}" for d in ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday") if d in has), ""))
    clock = ""
    for i, w in enumerate(t):
        if w != "baje" or i == 0:
            continue
        said = t[i - 1]
        if ":" in said:
            hour, minute = (int(x) for x in said.split(":"))
        elif (n := _number(raw[i - 1]) or _number(said)) is not None:
            hour, minute = int(n), 0
        else:
            return day, True
        before = t[i - 2] if i > 1 else ""
        if before == "saade":
            minute = 30
        elif before == "sawa":
            minute = 15
        elif before == "paune":
            hour, minute = (hour - 1) or 12, 45
        if not 0 <= hour <= 23 or minute > 59:
            return day, True
        if hour > 12 or hour == 0:
            clock = f"{hour:02d}:{minute:02d}"
        else:  # subah 9 = am; dopahar 2, shaam 6, raat 9 = pm; raat 12-3 = after midnight; none: the way posts are planned
            pm = {"subah": False, "dopahar": hour != 11, "shaam": True, "raat": 5 <= hour <= 11}.get(part, hour <= 7 or hour == 12)
            clock = f"{hour}:{minute:02d} {'pm' if pm else 'am'}"
            if part == "raat" and (hour == 12 or hour <= 4):  # "kal raat 12 baje": the night that starts that evening
                day = {"": "tomorrow", "today": "tomorrow", "tomorrow": "day after tomorrow"}.get(day, day)
        break
    for i, w in enumerate(t):  # "2 ghante baad"
        if w in ("ghante", "minat") and i and "baad" in t[i + 1:i + 3] and (n := _number(raw[i - 1])):
            return f"in {n} {'hours' if w == 'ghante' else 'minutes'}", False
    if not clock and part and (day or part != "subah"):
        clock = {"subah": "9:00 am", "dopahar": "2:00 pm", "shaam": "6:00 pm", "raat": "9:00 pm"}[part]
    if not clock and not day:
        return "", bool(has & (TIME_WORDS - {"minat", "baad"}))
    return " ".join(x for x in (day, f"at {clock}" if clock else "") if x), False


def _raw(text: str) -> list[str]:
    text = unicodedata.normalize("NFC", _URL.sub(" ", text or "")).lower().replace("\u200c", " ")
    text = text.translate({ord(a): str(i % 10) for i, a in enumerate("०१२३४५६७८९۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩")})
    return re.findall(r"\d{1,2}:\d{2}|\d+|[^\W\d_]+(?:[\u0900-\u097f\u0600-\u06ff'’]+[^\W\d_]*)*", text)


_SCENE = frozenset(["scene", "scenes", "seen", "part", "hissa", "hisse", "moment", "shot", "सीन", "हिस्सा", "हिस्से", "पार्ट", "मोमेंट", "शॉट", "سین", "حصہ", "حصے", "پارٹ", "شاٹ"])
_BEFORE_SCENE = frozenset(["sirf", "bas", "mujhe", "hamen", "humein", "us", "uss", "wo", "woh", "jo", "aur", "best", "acha", "acche", "ache", "sabse", "zyada", "funny", "mazedar", "pehla", "pehle", "aakhri", "doosra", "सिर्फ", "बस", "मुझे", "हमें", "उस", "वो", "वह", "जो", "और", "अच्छा", "अच्छे", "सबसे", "ज्यादा", "मजेदार", "पहला", "पहले", "आखिरी", "दूसरा", "صرف", "بس", "مجھے", "ہمیں", "اس", "وہ", "جو", "اور", "اچھا", "اچھے", "سب"])


def scene(raw: list[str], t: list[str]) -> str:
    """"car wala scene nikalo" -> "car": what is to be seen in the part that is asked for (Hindi and Urdu letters come out in Latin ones)."""
    from ..speech import hinglish

    for i in range(1, len(t) - 1):
        if t[i] == "wala" and raw[i + 1] in _SCENE:
            named: list[str] = []
            for k in range(i - 1, max(-1, i - 4), -1):
                if t[k] in _DESI or t[k] in ("video", "clip", "clips", "shorts", "reels", "is", "tak") or raw[k] in _BEFORE_SCENE or raw[k].isdigit():
                    break
                named.insert(0, raw[k])
            return hinglish.text(" ".join(named))
    return ""


def to_english(text: str) -> tuple[str, bool]:
    """(the order in plain English, a time was named but not understood). Unchanged when it is not Hindi/Urdu/Hinglish,
    or names no order this module knows (an AI model may still read it)."""
    if not text or not is_desi(text):
        return text, False
    raw, t = _raw(text), tokens(text)
    has = set(t)
    links = " ".join(m.group(0) for m in _URL.finditer(text))
    asks = "?" in text or "؟" in text or bool(has & {"kab", "kitna", "kahan", "kaise", "kyun", "kaun"}) or bool(raw and raw[0] in ("kya", "kia", "क्या", "کیا"))
    no = "mat" in has
    past = bool(has & {"hua", "gaya", "tha"}) or "kiya" in raw or "کیا" in raw[1:]
    places = [p for p in ("youtube", "instagram", "tiktok", "facebook", "linkedin", "threads", "bluesky") if p in has]
    on = f" to {' and '.join(places)}" if places else ""

    refs = [int(raw[i + 1]) for i, w in enumerate(t[:-1]) if w in ("clip", "clips", "shorts", "reels", "video") and raw[i + 1].isdigit()
            and not (i + 2 < len(t) and t[i + 2] in ("baje", "second", "shorts", "clips", "minat", "ghante"))]
    for i, w in enumerate(t[:-1]):  # "clip 2 aur 3", "pehla clip", "pehle wale ko"
        if refs and w == "aur" and raw[i + 1].isdigit() and not (i + 2 < len(t) and t[i + 2] in ("baje", "shorts", "clips", "second")):
            refs.append(int(raw[i + 1]))
        if w == "pehla" and t[i + 1] in ("clip", "shorts", "wala", "reels", "video"):
            refs.append(1)
    refs = list(dict.fromkeys(refs))
    everything = "sab" in has
    which = " and ".join(f"clip {n}" for n in refs) if refs else "all clips" if everything else "it"

    count = None
    for i, w in enumerate(t):
        n = _number(raw[i])
        if n and i + 1 < len(t) and t[i + 1] in ("shorts", "clips", "clip", "reels", "video") and (i == 0 or t[i - 1] not in ("clip", "clips")):
            count = n
            kind = {"reels": "reels"}.get(t[i + 1], "shorts")
            break
    seconds = next((_number(raw[i]) for i, w in enumerate(t[1:]) if w == "second" and _number(raw[i])), None)
    when_text, unread = _when(t, raw)
    posting = bool(has & {"post", "publish", "upload", "schedule"}) or ("dalo" in has and bool(places))
    making = bool(has & {"banao", "nikalo"})

    def give(order: str, *, time_named: bool = False) -> tuple[str, bool]:
        return " ".join(x for x in (order, links) if x).strip(), unread and time_named

    # --- stop and go: before anything else, and never out of a question or a "don't"
    if not asks and not links:
        if has & {"roko", "band", "pause"} and not no:
            if posting:
                return give("pause publishing")
            if has & {"sab", "kuch", "kaam"}:
                return give("pause everything")
        if "chalu" in has and has & {"sab", "kaam", "dobara"} and not no and not making:
            return give("resume publishing" if posting else "resume everything")
        if no and posting:
            return give("don't post anything for now, pause publishing" if everything or "kuch" in has or not refs else f"don't publish {which}")
    # --- a link: make something from it
    if links:
        order = f"make {count + ' ' if count else ''}{kind if count else 'shorts'}{on.replace(' to ', ' for ')}"
        if named := scene(raw, t):
            order += f" of the {named} scene,"
        if seconds:
            order += f" under {seconds} seconds"
        if "karaoke" in has:
            order += " with karaoke captions"
        if "captions" in has and (no or "hatao" in has):
            order += " without captions"
        if posting and not no:
            return give(f"{order} and post them {when_text}".strip(), time_named=True)
        return give(order)
    # --- questions
    if (has & {"tum"} or asks) and "sakte" in has and has & {"kya", "kaise"} and not posting and not making:
        return give("what can you do?")
    if has & {"kab", "time", "acha"} and posting and (asks or "batao" in has):
        return give(f"what is the best time to post{on.replace(' to ', ' on ')}?")
    if (asks or "batao" in has or "dikhao" in has or "report" in has or "tasks" in has) and not (making and count):
        if "kharcha" in has:
            return give("how much have we spent?")
        if "views" in has:
            return give("how did my last videos do? views")
        if "kal" in has and (past or "report" in has):
            return give("what happened yesterday?")
        if posting and (past or "ho" in has) and refs:
            return give("what is the status?")
        if "kaam" in has and has & {"kahan", "kitna", "tak", "ho", "chalu"} and "aaj" not in has:
            return give("what is the status?")
        if "tasks" in has and not past:
            return give("what are my tasks?")
        if "aaj" in has or ("kya" in has and "hua" in has) or "tasks" in has:
            return give("what happened today?")
        if has & {"kahan", "tak", "kitna"} and has & {"video", "clip", "clips", "shorts", "kaam", "ho"}:
            return give("what is the status?")
        if asks:
            return text, False
    # --- publish and approve
    if posting and not no and not past:
        now = " now" if "abhi" in has and not when_text else ""
        order = f"{'force publish' if 'force' in has else 'publish'} {which}{on}{now}"
        if "roz" in has:
            order += " every day"
        return give(f"{order} {when_text}".strip(), time_named=True)
    if "approve" in has and not no:
        return give(f"approve {which if refs else 'all clips' if everything else ''}".strip())
    # --- changing clips
    if "captions" in has or "karaoke" in has:
        target = "on all clips" if everything or not refs else "on " + which
        if "hatao" in has or (no and not has & {"lagao"}):
            return give(f"remove the captions {'from' + target[2:]}")
        style = next((w for w in raw if w in ("karaoke", "kinetic", "highlight", "smooth", "glow", "lyrics", "signature", "editorial", "flip")), "karaoke" if "karaoke" in has else "")
        if style and has & {"lagao", "karo", "badlo", "rakho", "do", "dalo"}:
            return give(f"use {style} captions {target}")
    if seconds and (refs or everything or "clip" in has or "is" in has):
        subject = which if refs or everything else "it"
        if "chhota" in has:
            return give(f"make {subject} {seconds} seconds shorter")
        if "lamba" in has:
            return give(f"make {subject} {seconds} seconds longer")
        if has & {"kaato", "hatao"}:
            return give(f"cut the {'last' if 'aakhri' in has else 'first'} {seconds} seconds of {subject}")
    if making:
        named = scene(raw, t)
        return give(f"make {count + ' ' if count else ''}{kind if count else 'shorts'}{on.replace(' to ', ' for ')}" + (f" of the {named} scene" if named else ""))
    # --- hello
    if has & {"namaste", "suprabhat"} or (raw and raw[0] == "good"):
        return give("what happened today?" if has & {"kaam", "tasks"} else "hello")
    return text, False
