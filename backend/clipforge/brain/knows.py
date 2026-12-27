"""0.8.8: answers any question about CLIPFORGE, at once and without an AI model.

What it knows is in brain/knows_topics.py. :func:`find` ranks the subjects for a question by the words in it (compared by their sound, so
"कैप्शन", "کیپشن" and "caption" are one word), rare words counting more than common ones. :func:`answer` turns the best one into a spoken
answer; when two are equally likely it asks which one is meant, and when nothing fits it says None and the rest of the Brain goes on.
:func:`facts` gives the same knowledge to a connected AI model, so that it doesn't make things up about the app.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from functools import lru_cache

from ..speech import hinglish
from .controls import _FASTER, _PATIENT, _bones, _snd, words
from .knows_details import DETAILS
from .knows_more import MORE
from .knows_new import NEW
from .knows_topics import TOPICS as MAIN
from .knows_topics import Topic

TOPICS = MAIN + DETAILS + MORE + NEW

#: words that say nothing about the subject, in English and Hinglish (Hindi and Urdu letters are compared by sound)
_SMALL = ["a", "an", "the", "this", "that", "these", "those", "it", "its", "is", "are", "am", "was", "were", "be", "been", "being", "do", "does", "did", "done", "doing", "have", "has", "had", "having", "can", "could", "will", "would", "shall", "should", "may", "might", "must", "i", "me", "my", "mine", "we", "us", "our", "you", "your", "yours", "he", "she", "they", "them", "their", "of", "in", "on", "at", "to", "for", "from", "with", "without", "by", "about", "into", "onto", "up", "down", "over", "so", "and", "or", "but", "if", "then", "than", "as", "also", "too", "not", "no", "yes", "please", "hey", "hi", "ok", "okay", "just", "only", "really", "very", "much", "sabse", "sab", "sa", "si", "kaunsa", "many", "some", "any", "all", "every", "each", "one", "what", "whats", "which", "who", "whom", "when", "where", "why", "how", "there", "here", "thing", "things", "something", "anything", "stuff", "way", "want", "wants", "need", "needs", "like", "know", "tell", "show", "explain", "let", "get", "gets", "got", "give", "gives", "go", "goes", "going", "make", "makes", "put", "see", "say", "said", "mean", "means", "use", "uses", "using", "used", "work", "works", "working", "happen", "happens", "happening", "clipforge", "app", "tool", "brother", "bro", "bhai", "yaar", "sir", "help", "possible", "kya", "kyun", "kyu", "kyon", "kaise", "kaisa", "kaisi", "kaun", "kaunsa", "kaunsi", "konsa", "kaha", "kahan", "kidhar", "kab", "kitna", "kitne", "kitni", "ka", "ki", "ke", "ko", "se", "me", "mein", "main", "par", "pe", "aur", "ya", "bhi", "hi", "to", "toh", "na", "nahi", "nahin", "hai", "hain", "hun", "hoon", "ho", "hota", "hoti", "hote", "tha", "thi", "the", "ga", "gi", "ge", "gaya", "gayi", "gaye", "raha", "rahi", "rahe", "rha", "rhi", "rhe", "kar", "karu", "karun", "karna", "karo", "karte", "karta", "karti", "kare", "karein", "kiya", "kijiye", "karke", "sakta", "sakti", "sakte", "sakta", "de", "do", "dena", "dete", "deta", "deti", "diya", "le", "lo", "lena", "leta", "leti", "ye", "yeh", "wo", "woh", "vo", "is", "us", "iska", "uska", "iski", "uski", "iske", "uske", "isko", "usko", "isme", "usme", "isse", "usse", "jo", "jab", "agar", "mera", "meri", "mere", "mujhe", "mujhse", "mai", "hum", "humara", "hamara", "aap", "aapka", "aapki", "tum", "tumhara", "tumhari", "tumhe", "tera", "ek", "apna", "apni", "apne", "wala", "wale", "wali", "batao", "bata", "bataye", "batana", "chahiye", "chahta", "chahti", "liye", "jaise", "aisa", "aise", "abhi", "phir", "koi", "kuch", "sab", "ap", "video", "videos", "clip", "clips", "short", "shorts", "vidio", "jaye", "jata", "jati", "jate", "jaana", "ja", "aata", "aati", "aate", "aa", "aaye", "aana", "hona", "hoga", "hogi", "honge", "ban", "bana", "banta", "lag", "lagta", "lagti", "lage", "padta", "padega", "karwa", "karwana", "par", "liya", "rakh", "rakhna", "accha", "acha", "achha", "theek", "bol", "bolo", "bolu", "bolun", "wahan", "yahan", "waha", "yaha", "exactly", "actually", "now", "time", "first", "new", "kaam", "matlab", "samajh", "samjhao", "dikhao", "kaisay", "zara", "thoda", "bas", "even", "still", "ever", "always", "never", "don't", "doesn't", "isn't", "can't", "won't", "i'm", "it's", "i've", "there's", "what's", "s", "t", "re", "ll", "ve", "d", "m"]
#: the same small words in Hindi and Urdu letters
_SMALL_DESI = frozenset(["क्यो", "आरहे", "आरहा", "आरही", "जो", "किन", "बातों", "बातें", "बनेंगी", "चुनना", "हर", "उसको", "हटेगा", "दबाया", "दिख", "दोनों", "हमारे", "शो", "ज़रूरी", "चली", "चले", "चलाने", "अरे", "अच्छा", "देखकर", "रही", "जाती", "देता", "गई", "गए", "भेजनी", "लिखा", "इलाज", "पढ़ाने", "वजह", "मान", "मानो", "होने", "बनते", "दिखता", "दिखती", "का", "की", "के", "को", "से", "में", "मे", "पर", "पे", "ने", "और", "या", "भी", "ही", "तो", "ना", "न", "नहीं", "नही", "मत", "है", "हैं", "हूँ", "हूं", "हो", "था", "थी", "थे", "होता", "होती", "होते", "होगा", "होगी", "होंगे", "हुआ", "हुई", "हुए", "होना", "हों", "जो", "जब", "अगर", "तब", "अब", "अभी", "यह", "ये", "वह", "वो", "इस", "उस", "इसे", "उसे", "इसका", "इसकी", "इसके", "उसका", "उसकी", "उसके", "इससे", "उससे", "इसमें", "उसमें", "इसको", "उसको", "इन", "उन", "उनको", "इनको", "उनका", "इनका", "क्या", "क्यों", "क्यूँ", "कैसे", "कैसा", "कैसी", "कौन", "कौनसा", "कौनसी", "किस", "किसका", "कहाँ", "कहां", "किधर", "कब", "कितना", "कितने", "कितनी", "मैं", "मैंने", "मुझे", "मुझको", "मुझसे", "मेरा", "मेरी", "मेरे", "हम", "हमें", "हमारा", "हमारी", "आप", "आपका", "आपकी", "आपके", "तुम", "तुम्हारा", "तुम्हारी", "तू", "एक", "कोई", "कुछ", "सब", "सबसे", "सारे", "सारी", "कर", "करना", "करने", "करनी", "करके", "करें", "करे", "करूँ", "करूं", "करूंगा", "करते", "करता", "करती", "किया", "की", "कीजिए", "करो", "सकता", "सकती", "सकते", "सकूँ", "दे", "देना", "देने", "देता", "देती", "देते", "दिया", "दो", "दूँ", "दें", "ले", "लेना", "लेता", "लेती", "लेते", "लिया", "लूँ", "जा", "जाता", "जाती", "जाते", "जाना", "जाए", "जाएगा", "जाएगी", "गया", "गई", "गए", "आ", "आता", "आती", "आते", "आना", "आए", "आएगा", "रहा", "रही", "रहे", "रख", "रखता", "रखना", "रखूँ", "लग", "लगता", "लगती", "लगाना", "लगाऊँ", "लगाऊं", "लगा", "लगे", "बता", "बताना", "बताओ", "बताता", "बताते", "बताए", "पता", "चल", "चला", "चलता", "चलती", "चलेगा", "चलेगी", "डाल", "डालना", "डालने", "डालें", "डालूँ", "डालूं", "दिख", "दिखेगा", "दिखेगी", "दिखेंगे", "दिखता", "देख", "देखना", "देखें", "देखूँ", "मिल", "मिलेगा", "मिलेगी", "मिलेंगे", "मिलता", "बना", "बनाते", "बनाना", "बनता", "बनती", "बने", "बनेगा", "पड़ता", "पड़ेगा", "पड़ेगी", "चाहिए", "चाहता", "चाहती", "वाला", "वाली", "वाले", "तरह", "लिए", "लिये", "साथ", "तक", "फिर", "बाद", "पहले", "यहाँ", "वहाँ", "इधर", "उधर", "अपना", "अपनी", "अपने", "जैसे", "ऐसे", "ऐसा", "वैसे", "ठीक", "अच्छा", "अच्छी", "बस", "सिर्फ़", "सिर्फ", "बहुत", "थोड़ा", "ज़रा", "जी", "भाई", "यार", "प्लीज़", "ऐप", "वीडियो", "क्लिप", "क्लिप्स", "शॉर्ट", "शॉर्ट्स", "चीज़", "काम", "इस्तेमाल", "यूज़", "यूज", "बारे", "मतलब", "जाते", "कह", "कहते", "کا", "کی", "کے", "کو", "سے", "میں", "پر", "نے", "اور", "یا", "بھی", "ہی", "تو", "نہ", "نہیں", "ہے", "ہیں", "ہوں", "ہو", "تھا", "تھی", "تھے", "ہوتا", "ہوتی", "ہوتے", "ہوگا", "ہوگی", "ہوا", "ہوئی", "جو", "جب", "اگر", "اب", "ابھی", "یہ", "وہ", "اس", "کیا", "کیوں", "کیسے", "کیسا", "کیسی", "کون", "کہاں", "کب", "کتنا", "کتنے", "کتنی", "مجھے", "میرا", "میری", "میرے", "ہم", "ہمارا", "آپ", "آپکا", "تم", "ایک", "کوئی", "کچھ", "سب", "کر", "کرنا", "کرنے", "کروں", "کرتے", "کرتا", "کرتی", "سکتا", "سکتی", "سکتے", "دے", "دینا", "دیتا", "لے", "لینا", "لیتا", "جا", "جاتا", "جاتی", "گیا", "گئی", "آ", "آتا", "آتی", "رہا", "رہی", "رہے", "لگتا", "لگاؤں", "لگا", "بتا", "چلتا", "چلے", "گا", "گی", "گے", "ڈال", "ڈالنا", "دیکھ", "دیکھنا", "ملے", "ملتا", "بنا", "بناتے", "بنتا", "چاہیے", "والا", "والی", "والے", "لیے", "ساتھ", "پھر", "بعد", "پہلے", "ویڈیو", "کلپ", "شارٹ", "شارٹس", "چیز", "کام", "استعمال", "بارے", "ایپ", "اچھا", "بس", "صرف", "بہت"])
#: said in another way, so it is found all the same: everyday word -> the words of knows_topics
_ALSO = {
    "पार्ट्स": "part", "पार्ट": "part", "پارٹس": "part", "trailor": "trailer", "tralier": "trailer",
    "व्यूज़": "views", "व्यूज": "views", "व्यू": "views", "वियुज": "views", "व्युज": "views", "vyuz": "views", "viewz": "views",
    "helper": "assistant", "sidekick": "assistant", "buddy": "assistant", "robot": "assistant character", "साथी": "assistant", "sathi": "assistant", "saathi": "assistant", "avatar": "assistant character",
    "cartoon": "assistant character", "akshar": "caption", "अक्षर": "caption", "harf": "caption", "likhawat": "caption", "text": "words", "writing": "caption", "translate": "dub", "bulwa": "dub", "bulwana": "dub",
    "shut": "quiet", "chup": "quiet", "चुप": "quiet", "khamosh": "quiet", "mute": "quiet", "net": "internet", "band": "off", "बंद": "off", "bandh": "off", "off": "off", "atak": "stuck", "atka": "stuck",
    "अटक": "stuck", "अटका": "stuck", "hang": "stuck", "nuksan": "problem", "kharab": "problem", "banda": "person", "बंदे": "person", "dost": "friend", "bhasha": "language", "zaban": "language", "boli": "language",
    "chota": "shorter", "chhota": "shorter", "छोटा": "shorter", "lamba": "longer", "password": "password", "secret": "password", "pin": "password", "gana": "music", "gaana": "music", "geet": "music",
    "dollar": "cost", "rupee": "cost", "rupees": "cost", "kharcha": "cost", "ख़र्चा": "cost", "keemat": "cost", "qeemat": "cost", "price": "cost", "paid": "cost", "free": "free cost", "muft": "free cost", "मुफ़्त": "free cost",
    "followers": "views", "viewers": "views", "audience": "views", "reach": "views", "log": "people", "लोग": "people", "bande": "people", "faces": "face people", "naapasand": "thumbs dislike", "नापसंद": "thumbs dislike",
    "naukri": "", "galat": "wrong", "ग़लत": "wrong", "गलत": "wrong", "incorrect": "wrong", "colour": "color", "rang": "color", "रंग": "color", "tarjuma": "dub translate", "anuvad": "dub translate",
    "darwaza": "", "mitana": "delete", "mita": "delete", "erase": "delete", "hatana": "remove", "hata": "remove", "hatao": "remove", "हटा": "remove", "nikal": "remove find", "kaat": "cut", "katna": "cut", "काटता": "cut", "काटना": "cut",
    "jod": "connect", "jodna": "connect", "jode": "connect", "जोड़ें": "connect", "जोड़ना": "connect", "जोड़": "connect", "link": "link connect", "gpu": "graphics card gpu", "slow": "slow", "dheere": "slow", "dheema": "slow", "der": "long time slow",
    "जल्दी": "faster", "jaldi": "faster", "tez": "faster", "तेज़": "faster", "quick": "faster", "speed": "faster speed", "yaad": "remember", "याद": "remember", "bhool": "forget", "बातें": "", "tasveer": "photo", "tasvir": "photo", "तस्वीर": "photo",
    "peeche": "background", "पीछे": "background", "behind": "background", "naam": "name", "नाम": "name", "awaz": "voice", "awaaz": "voice", "आवाज़": "voice", "aawaz": "voice", "mic": "microphone", "maik": "microphone",
    "kal": "tomorrow", "कल": "tomorrow", "roz": "daily", "रोज़": "daily", "khud": "itself automatic", "ख़ुद": "itself automatic", "apne-aap": "itself automatic", "automatically": "itself automatic", "yourself": "itself", "puche": "asking permission",
    "pooche": "asking permission", "पूछे": "asking permission", "asking": "asking permission", "ijazat": "permission", "इजाज़त": "permission", "mobile": "phone", "मोबाइल": "phone", "smartphone": "phone", "computer": "pc computer",
    "laptop": "pc laptop", "system": "pc", "folder": "folder", "dark": "dark theme", "seekha": "learned learning", "सीखा": "learned learning", "seekhta": "learn learning", "learned": "learn learning", "learnt": "learn learning",
    "salam": "hello", "hello": "hello", "greeting": "hello", "strongest": "strongest line", "lines": "line", "damdar": "strongest", "purani": "old", "purana": "old", "purane": "old", "rokna": "stop", "roko": "stop", "rok": "stop", "ruk": "stop", "paisa": "cost", "paise": "cost", "paisay": "cost", "juda": "connect", "jude": "connect", "judi": "connect", "views": "views", "viuz": "views", "vyuj": "views",
    "samay": "time", "waqt": "time", "vakt": "time", "taim": "time", "dubara": "again", "dobara": "again", "twice": "twice again", "chhod": "left", "chhodkar": "left", "chod": "left", "chor": "left", "leave": "left", "jagah": "place", "turant": "now immediately", "brother": "person", "sister": "person", "wife": "person", "employee": "person",
    "forever": "slow long", "upcoming": "upcoming schedule", "sideways": "vertical", "firm": "company", "bacha": "left", "bachi": "left", "kota": "quota", "abroad": "", "alarm": "alarm remind", "reminder": "remind", "remind": "remind", "dashboard": "dashboard", "disburd": "dashboard", "kam": "low", "zyada": "more",
    "kampyutar": "pc computer", "कंप्यूटर": "pc computer", "कम्प्यूटर": "pc computer", "लैपटॉप": "pc laptop", "कंपनी": "company", "रूप": "look", "बंदा": "person", "लोगों": "people", "लाइक": "like", "समय": "time", "वक़्त": "time", "टाइम": "time", "निकल": "time+nikal", "बदलें": "change", "बदलना": "change", "सुन": "sun hear", "सुनता": "sun hear", "सुनाई": "hear", "नया": "new", "नए": "new", "नई": "new", "बोलता": "talk", "बोलती": "talk", "बोलने": "talk", "जुड़ा": "connect", "जोड़े": "connect", "रोकना": "stop", "रोकें": "stop", "छोड़": "left", "जगह": "place", "पैसा": "cost", "किसी": "someone", "दूसरे": "other", "दूसरों": "other", "यूट्यूब": "youtube", "पैसे": "cost", "दोबारा": "again", "बार": "again", "आधार": "", "फ़ोन": "phone", "फोन": "phone", "बात": "talk", "किसी और": "", "hua": "", "dhundla": "blurry", "bulana": "call name", "bulate": "call name", "bulaye": "call name", "bulaun": "call name", "bulau": "call name", "bolta": "talk", "bolti": "talk", "bole": "talk", "bolne": "talk", "speaks": "talk", "talks": "talk",
    "writings": "caption", "script": "transcript", "samajh": "", "sikho": "learn", "shuru": "start", "shuruaat": "start", "begin": "start", "ghar": "home", "sasta": "cheap cost", "installed": "install", "पुरानी": "old", "पुराना": "old", "nakal": "copy clone", "chehra": "face", "चेहरा": "face",
    "samne": "", "guests": "people face", "reel": "reels instagram", "रील": "reels instagram", "reels": "reels", "insta": "instagram", "wapas": "back undo", "वापस": "back undo", "mistake": "mistake undo", "galti": "mistake undo", "ग़लती": "mistake undo", "ghalti": "mistake undo",
}


_GET = frozenset(("get", "gets", "got", "getting", "of", "plane", "planes"))  # not a song ("geet"), not "off" and no plan, though they sound the same


def _stem(word: str) -> str:
    """One form for a word's endings, then its sound."""
    if word in ("funny", "funniest", "funnier"):
        word = "comedy"  # it sounds like "phone"
    if word.isascii() and len(word) > 4:
        word = re.sub(r"(ies)$", "y", word)
        word = re.sub(r"(?<=[a-z]{3})(ing|ed|es|s|er)$", "", word)
        word = re.sub(r"(.)\1$", r"\1", word)
    elif word.isascii() and len(word) == 4 and word.endswith("s") and not word.endswith("ss"):
        word = word[:-1]
    return _snd(word)


#: everyday verbs in all their forms: "banata", "lagaun", "dikhenge"
_VERBS = ["kar", "ho", "hu", "ja", "jaa", "aa", "de", "le", "ban", "bana", "banwa", "lag", "laga", "lagwa", "rakh", "dikh", "dikha", "dal", "daal", "chal", "chala", "bata", "mil", "sak", "chah", "pad", "paa", "la", "rah", "kah", "reh", "dekh", "sun", "suna"]
_ENDINGS = ["a", "i", "e", "o", "u", "un", "ta", "ti", "te", "na", "ne", "ni", "ga", "gi", "ge", "ega", "egi", "enge", "unga", "ungi", "oge", "ogi", "ogay", "iye", "kar", "ke", "ya", "yi", "ye", "ye", "aya", "ayi", "aye", "ayega", "ayegi", "ayenge", "ao", "ate", "ati", "ata", "ana", "ane", "aun", "aunga", "aungi", "aega", "aegi", "aoge", "eta", "eti", "ete", "ega", "dena", "deta", "deti", "dete", "do", "diya"]


def _flat(sound: str) -> str:
    """Only that there is a vowel, not which: "पैसा" and "paisa"."""
    return re.sub("[aiu]+", "a", sound)


_STOP = frozenset({_snd(w) for w in _SMALL} | {_stem(w) for w in _SMALL} | {_snd(v + e) for v in _VERBS for e in ("", *_ENDINGS)}) - {""}
_STOP_FLAT = frozenset(_flat(w) for w in _STOP) | {re.sub("[aiu]", "", w) for w in _STOP if len(re.sub("[aiu]", "", w)) >= 2}


@lru_cache(maxsize=1)
def _also() -> dict[str, tuple[str, ...]]:
    out: dict[str, tuple[str, ...]] = {}
    for word, means in _ALSO.items():
        forms = tuple(_stem(w) for part in means.split() for w in part.split("+"))
        for key in {_stem(word.lower()), _snd(word.lower())}:
            out[key] = forms
            out.setdefault("^" + _flat(key), forms)
    return out


def _tokens(text: str) -> list[tuple[str, ...]]:
    """Each word that says something: its own sound first, then what else it can mean."""
    out: list[tuple[str, ...]] = []
    low = re.sub(r"\bb[- ]roll\b|बी[- ]?रोल", "broll", re.sub(r"\btik[- ]tok\b|टिक ?टॉक|ٹک ?ٹاک", "tiktok", (text or "").lower()))
    low = re.sub(r"\b(you|u) ?tube\b|यू ?ट्यूब|یو ?ٹیوب", "youtube", re.sub(r"\bwhats ?app\b|व्हाट्स ?[एऐ]प|वॉट्स ?[एऐ]प|वाट्स ?एप|واٹس ?ایپ", "whatsapp", low))
    low = re.sub(r"\b(?:wh|h|sw)oosh\w*|[वहस]्?[वह]?[ूु]श(?![\u0900-\u097f])", "sfx", low)  # "us" is a small word
    for word in words(low):
        word = word.strip("'").removesuffix("'s")
        own = ""
        if not word.isascii() and word != "मैच" and (english := hinglish.known(word).lower()) and _stem(english) in _vocabulary():
            own, word = _stem(word), english  # "अपलोड", "व्यूज़": English words in Hindi letters ("मैच" is cricket, not "do they match")
        stem, desi = _stem(word), not word.isascii()
        if not stem or word in _SMALL_DESI or word in _GET:
            continue
        also = _also().get(stem) or _also().get(_snd(word)) or (_also().get("^" + _flat(stem)) if desi and len(stem) >= 4 and stem != "sadi" else None) or ()
        if not also and (stem in _STOP or _snd(word) in _STOP or desi and stem not in _vocabulary() and (_flat(stem) in _STOP_FLAT or stem in _STOP_FLAT)):
            continue
        forms = (stem, *also, *((own,) if own and own in _vocabulary() else ()))
        if desi and not also:
            forms += (f"^{_flat(stem)}", f"~{_bones(word)}")
        out.append(forms)
    return out


@dataclass
class _Entry:
    topic: Topic
    words: dict[str, float]                   # one word -> how much it says (1.0; "!": 2.0)
    pairs: tuple[frozenset[str], ...]         # words that say it together
    asks: tuple[tuple[frozenset[str], str], ...]  # whole questions


@lru_cache(maxsize=1)
def _index() -> tuple[tuple[_Entry, ...], dict[str, float]]:
    entries = []
    for topic in TOPICS:
        single: dict[str, float] = {}
        pairs = []
        for item in topic.words.lower().split():
            parts = [p for p in (_stem(w) for w in item.lstrip("!").replace("b+roll", "broll").split("+")) if p]
            if len(parts) == 1:
                single[parts[0]] = 2.0 if item.startswith("!") else 1.0
            elif parts:
                pairs.append(frozenset(parts))
        asks = tuple((frozenset(f for forms in _tokens(q) for f in forms if f[0] not in "^~"), q) for q in topic.asks.split("|") if q)
        entries.append(_Entry(topic, single, tuple(dict.fromkeys(pairs)), asks))
    seen: dict[str, int] = {}
    for entry in entries:
        for word in {*entry.words, *(w for p in entry.pairs for w in p), *(w for a, _ in entry.asks for w in a)}:
            seen[word] = seen.get(word, 0) + 1
    return tuple(entries), {w: math.log(1 + len(entries) / n) for w, n in seen.items()}


@lru_cache(maxsize=1)
def _vocabulary() -> frozenset[str]:
    """Every word of the single words and pairs, by its sound."""
    return frozenset(p for t in TOPICS for item in t.words.lower().split() for w in item.lstrip("!").split("+") if (p := _stem(w)) and p not in _STOP)


@lru_cache(maxsize=1)
def _alike() -> dict[str, set[str]]:
    """The words by "there is a vowel here" (^) and without vowels (~): Hindi and Urdu letters leave some out."""
    out: dict[str, set[str]] = {}
    for word in _index()[1]:
        bones = re.sub("[aiu]", "", word)
        if len(word) >= 3:
            out.setdefault("^" + _flat(word), set()).add(word)
        if len(bones) >= 3:
            out.setdefault("~" + bones, set()).add(word)
    return out


#: one letter off a word of the tool, and still another word: "old trains" is no trailer
_WORDS_OF_THEIR_OWN = frozenset(_stem(w) for w in ("train", "trains", "training"))
_JOIN = re.compile(r"\b(do|two|dono|sab|teen|three) (clips?|shorts?|videos?) (ko )?(ek|one|mila)\b|(दो|दोनों|सब|तीन|सारी) (क्लिप|क्लिप्स|वीडियो|शॉर्ट्स?) ?(को )?(एक|मिला)", re.IGNORECASE)
_WHERE_IT = re.compile(r"\bwhere (is|are|did) (my|the) (videos?|shorts?|clips?)\b|\b(meri|mera|mere) (video|clips?|shorts?) (kahan|kidhar)\b|(मेरी|मेरा|मेरे) (वीडियो|क्लिप|क्लिप्स|शॉर्ट्स?) (कहाँ|कहां|किधर)", re.IGNORECASE)


def _near(word: str, known: dict[str, float]) -> set[str]:
    """A word that nobody wrote down here: one letter off in a long word ("captoin", "shedule")."""
    from .smalltalk import _one_off

    if len(word) < 5 or word in _WORDS_OF_THEIR_OWN:
        return set()
    return {k for k in known if len(k) >= 5 and k[0] == word[0] and _one_off(k, word)}


@dataclass(frozen=True)
class Found:
    topic: Topic
    score: float
    strange: float = 0.0        # how much of the question is words nobody uses about the tool
    known: int = 0              # how many of its words mean something here


_MAKING = re.compile(r"\b(shorts?|clips?|reels?)\b.{0,30}\b(make|made|create|get|ban\w*)\b|\b(make|create|get|ban\w*)\b.{0,30}\b(shorts?|clips?|reels?)\b|(शॉर्ट|क्लिप|रील).{0,30}(बन|बना)|(شارٹ|کلپ|ریل).{0,30}بن", re.IGNORECASE)
_THIS = re.compile(r"\bwhat (is|does|can) (this|it)\b|\b(ye|yeh|is) .{0,12}(kya|kaam|kis)\b|\bkya (hai|karta) ?(ye|yeh)?\W*$|(ये|यह|इस).{0,12}(क्या|काम|किस)|(یہ|اس).{0,12}(کیا|کام)", re.IGNORECASE)
#: the least that counts as an answer, and as a guess to ask about
SURE, MAYBE = 0.40, 0.24
SAFE = 0.65  # from here on it is said without "or did you mean …?"
CLEAR = 0.8  # for a sentence that isn't worded as a question


_BROKEN = re.compile(r"\b(is|are|does|do|did)(n'?t| not) (work|run|start|open)\w*|\bstopped working|\bbroken\b|\bnahi+n? (chal|khul|ho|kar) ra?h|नहीं (चल|खुल) रह|نہیں چل رہ", re.IGNORECASE)
_HOW_LONG = re.compile(r"\bhow (much time|long)\b|\bkitn[ai] (time|waqt|samay|der)\b|कितन[ाी] (टाइम|वक़्त|वक्त|समय|देर)|کتن[اےی] (وقت|ٹائم|دیر)", re.IGNORECASE)


def find(text: str, *, about: str = "") -> list[Found]:
    """The subjects a question can be about, the likeliest first. ``about``: the subject talked about just before."""
    entries, weight = _index()
    rare = max(weight.values())
    said: list[tuple[set[str], float]] = []
    loose = 0
    for forms in _tokens(text):
        known = {f for f in forms if f in weight}
        if not known & _vocabulary():  # Hindi and Urdu letters: also the words that sound alike, written another way
            exact = bool(known)
            for f in forms:
                if f[0] in "^~" and (exact or not known):
                    known = known | _alike().get(f, set())
            loose += bool(known) and not exact and len(forms[0]) < 6
        if not known:
            known = _near(forms[0], weight)
            loose += bool(known)
        said.append((known, max((weight[k] for k in known), default=rare)))  # a word nobody uses about the tool: it is about something else
    if not said:  # "isse shorts kaise bante hain?": only small words, and still a question
        plain = "problem" if _BROKEN.search(text or "") else "join" if _JOIN.search(text or "") else "where_clips" if _WHERE_IT.search(text or "") else "status" if _HOW_LONG.search(text or "") else "make" if _MAKING.search(text or "") else "app" if _THIS.search(text or "") else ""
        return [Found(e.topic, 0.6) for e in entries if e.topic.key == plain]
    total = sum(w for _, w in said)
    strange, many = sum(w for known, w in said if not known) / total, sum(bool(known) for known, _ in said)
    every = {k for known, _ in said for k in known} | {_stem(w) for w in words(text)}  # "how many clips": here the small words count too
    found = []
    for entry in entries:
        own = joined = 0.0
        for known, w in said:
            hit = max((entry.words[k] for k in known if k in entry.words), default=0.0)
            own += w * min(hit, 1.6)
        used: set[str] = set()
        for pair in entry.pairs:
            if pair <= every:
                says = sum(0.5 if k in _STOP else weight.get(k, rare) for k in pair) / (2 * rare)  # two rare words say more than two common ones
                joined = max(joined, min(1.0, 0.35 + 0.75 * says)) + (0.08 if used else 0.0)
                used |= pair
        for known, w in said:
            if known & used and not any(k in entry.words for k in known):
                own += w
        like = 0.0
        for ask, _ in entry.asks:
            if not ask:
                continue
            both = sum(max((weight.get(k, 0) for k in known & ask), default=0.0) for known, _ in said)
            size = math.sqrt(sum(weight.get(k, rare) ** 2 for k in ask) * sum(w * w for _, w in said))
            near = sum(max((weight.get(k, 0) for k in known & ask), default=0.0) ** 2 for known, _ in said) / size if size else 0.0
            like = max(like, near if both else 0.0)
        score = 0.42 * own / total + 0.38 * like + 0.45 * min(joined, 1.0) * (1 - 0.7 * strange)
        if loose and many - loose < 1:  # nothing but words that only sound a little alike
            score *= 0.45
        if about == entry.topic.key and score:
            score += 0.08
        if score > 0.05:
            found.append(Found(entry.topic, round(score, 3), round(strange, 2), many))
    return sorted(found, key=lambda f: -f.score)[:5]


# ------------------------------------------------------------------ is it a question about the tool?
_WAY = re.compile(r"\b(how (do|can|to|does|would|should|will|did|big|long|many|much|is|are)|where|what('?s| is| are| does| do| happens| if| kind)|why|which|who (made|can|sees|is)|difference|explain|tell me about|"
                  r"kaise|kese|kaisay|kahan|kaha|kidhar|kyun|kyu|kyon|kyoon|kitn[aei]|kaun\w*|konsa|konsi|kab|farq|fark|farak|matlab|baare|bare (mein|me)|samjhao|tareeqa|tarika)\b"
                  r"|कैसे|कैसा|कैसी|कहाँ|कहां|किधर|क्यों|क्यूँ|कितन|कौन|कब|फ़र्क|फर्क|मतलब|बारे|समझा|तरीक|کیسے|کہاں|کیوں|کتن|کون|کب|فرق|مطلب|بارے|طریقہ", re.IGNORECASE)
_CAN = re.compile(r"[?؟]\s*$|^\W*(\w+\s+){0,3}?(can|could|does|do|is|are|will|would|did|has|have|should|may)\b|\b(can|does|do|is|are|will|should) (it|he|she|they|i|we|my|the|this|that|you)\b|\b(kya|sakt[aei]|chalega|chalegi|hota hai|hoti hai|chalta hai|chalti hai|zaroori|possible|chahiye)\b"
                  r"|क्या|सकत|सकूँ|चलेगा|चलेगी|होता है|होती है|ज़रूरी|जरूरी|चाहिए|کیا|سکت|چلے گا|ہوتا ہے|ہوتی ہے|ضروری|چاہی", re.IGNORECASE)
_TROUBLE = re.compile(r"\b(not work\w*|doesn'?t|does not|didn'?t|did not|isn'?t|won'?t|can'?t|cannot|stuck|fail\w*|error|problem|broke\w*|wrong|slow|private|blurry|disappeared|lost|missing|nahi|nahin|atak\w*|kharab|galat|masla)\b"
                      r"|नहीं|अटक|ख़राब|खराब|ग़लत|गलत|एरर|نہیں|اٹک|خراب|غلط", re.IGNORECASE)
_BACK = re.compile(r"\bcan i\b|\bdo i\b|\bis there\b|\bwill it\b|\bdoes it\b|\bcan it\b", re.IGNORECASE)  # "i cut too much, can i get it back"
#: said to be done now, not asked about: "clip 2 post kar do", "make 3 shorts"
_DO = re.compile(r"^\W*(?:please |now |ok |okay )?(?:watch|check|monitor|keep an eye on|look (?:at|through)) (?!out\b)|\b(kar ?do|kardo|kar ?de|karo|kar ?dijiye|kariye|lagao|laga ?do|hata ?do|hatao|bana ?do|banao|khol ?do|kholo|dikhao|bhejo|bhej ?do)\W*$|(कर ?दो|करो|कीजिए|लगाओ|लगा ?दो|हटा ?दो|हटाओ|बना ?दो|बनाओ|खोलो|भेजो)\W*$"
                 r"|(کر ?دو|کرو|لگاؤ|ہٹاؤ|بناؤ|کھولو)\W*$|^\W*(please\s+)?(make|create|post|publish|upload|schedule|open|turn|switch|stop|pause|resume|remove|delete|add|use|set|change|cancel|start|find|show)\b", re.IGNORECASE)
#: about what is going on now or about their own numbers: the parts that look it up answer these
_LIVE = re.compile(r"\b(which|what) (video|short|clip|reel|post|one)s? (of mine )?(did|do|does|is|was|got|gets|perform\w*|has|have) (\w+ )?(best|better|worst|most|more|top)\b|\b(kaun|kon)s[iae] (video|short|clip|reel|post)s? (\w+ ){0,2}(achh?[ai]|zyada|jyada|best) (chal\w*|gay\w*|dekh\w*)|\bhow('?s| is) (it|everything) going\b|\bwhat('?s| is) (running|going on|the status|next)\b|\bwhat (are|were) you (doing|working)|\bwhat (happened|did you (post|do|make|publish))\b|\bhow much (have|did|has) (we|i|you|it)\b.{0,20}\b(spen|cost)"
                   r"|\bhow (did|do|are|were) (my|the|our) .{0,40}\b(do|doing|perform\w*|going)\b|\bwhat (have|did) (you|we) learn|\bis (force ?publish\w*|publishing|posting|autopilot|full automation|everything|it) (still )?(on|off|paused|running|switched|turned)\b"
                   r"|\bwhat (are|is) my (tasks?|to-?dos?|plan|work)\b|\b(any|are there|which) (posts?|shorts?|clips?|videos?) (waiting|scheduled|ready|posted|failed)\b|\baaj .{0,12}(post|hua)\b.{0,12}\b(hua|hue|hui)\b(?!.*kaise)|\bmy (last|latest|best) (video|short|clip|post)s?\b"
                   r"|\b(kitna kharch\w* (hua|ho)|kya (chal|kar|ho) ra?h[aei]|aaj (kya|ke|mera|mere)|aj kya|(pichh?li|akhri|aakhri) (video|clip|short)|kya (post|taiy?ar) hu[aie])\b|कितना ख़?र्च (हुआ|हो)|क्या (चल|कर|हो) रह|आज (क्या|के|मेर)|पिछली (वीडियो|क्लिप)"
                   r"|کتنا خرچ (ہوا|ہو)|کیا (چل|کر|ہو) رہ|آج (کیا|کے|میر)", re.IGNORECASE)
#: how long the work that runs now still takes, and what it was told about the person: asked of the parts that know
_NOW = re.compile(r"\bhow (long|much longer|much time) (will|is|until|till|more|left)\b(?!.{0,12}\b(?:know|see)\b)|\bwhen (will|is|are) .{0,40}(ready|done|finish\w*|complete)\b|\bkitn[aei] (der|time|waqt) (aur|lagegi|lagega|lagenge|baki|baaki)\b|\bkab (tak )?.{0,20}(ready|taiy?ar|ban|khatam|ho ?ga)\w*"
                  r"|कितनी देर (और|लगेगी)|कितना (समय|टाइम|वक़्त|वक्त) (और|लगेगा)|कब (तक )?.{0,20}(तैयार|बने|ख़त्म|खत्म)|کتنی دیر (اور|لگے)|کب (تک )?.{0,20}(تیار|بنے)"
                  r"|^\W*(\w+ ){0,3}(know|remember) about me\W*$|\bmere baare (mein|me) (tumhe )?(kya|kuch) .{0,12}(yaad|jaant\w*|pata)|मेरे बारे में .{0,12}(याद|जानत|पता)|میرے بارے میں .{0,12}(یاد|جانت|پتا)", re.IGNORECASE)
#: advice about Shorts in general is for a connected model
_ADVICE = re.compile(r"\bare you (a |an )?(robot|bot|human|real|person|ai|machine)\b|\b(going to|gonna|will it) rain\b|\b(rain|weather) (today|tomorrow)\b|\bhow much (is|are|for|does) (a|an|the) (new |good |used )?(laptop|phone|pc|computer|camera|graphics card|microphone)\b|\blearn to (?!use|edit|make|post|work)\w+\b|\b(ideal|works? best for|perform\w* best|most successful|give me (a |some )?(tips?|ideas?|advice)|tips? for|ideas? for|advice (on|for)|how (do|can|should) i write)\b", re.IGNORECASE)
_ONE = re.compile(r"\b(clip|short|reel|klip) ?(number |no\.? |nambar )?\d{1,2}\b|क्लिप ?(नंबर )?[\d०-९]|https?://", re.IGNORECASE)
_MORE = re.compile(r"\W*((haan?|yes|yeah|yep|ok|okay|acha|accha|sure|please|go on|and|aur|हाँ|हां|जी|अच्छा|और|ہاں|اور)\W*)*((tell|say|explain|know) (me )?more|more( about (it|that|this))?|go on|continue|go ahead|details?|"
                   r"(thoda |zara )?(aur|or) (bata\w*|btao|sunao|bolo|samjhao|kuch)|aage( bata\w*| bolo)?|detail (mein|me)( bata\w*)?|(थोड़ा |ज़रा )?और (बता\w*|सुना\w*|बोलो|समझा\w*|कुछ)|आगे( बता\w*| बोलो)?|विस्तार से|اور (بتا\w*|سنا\w*)|"
                   r"haan?|yes|yeah|yep|ok|okay|sure|please|हाँ|हां|जी( हाँ| हां)?|बताओ|बताइए|batao|bataiye|ہاں|جی)\W*", re.IGNORECASE)
#: "or did you mean …?" — "yes, that", and "do you mean A or B?" — "neither"
_THAT = re.compile(r"\W*((yes|yeah|yep|haan?|ji|right|exactly|no|nahi|nahin|हाँ|हां|जी|नहीं|ہاں|جی|نہیں)\W*)*((the )?(that|that one|second|other one|other|latter)|(wo|woh|vo|wahi|vahi|dusr[aei]|doosr[aei])( wala| wali)?|वो|वह|वही|दूसरा|दूसरी|दूसरे|(वो|दूसर[ाीे]) वाल[ाीे]|وہ|وہی|دوسرا|yes|yeah|yep|haan?|ji|right|exactly|हाँ|हां|जी|ہاں|جی)\W*", re.IGNORECASE)
_NEITHER = re.compile(r"\W*(no|nope|neither|none|nahi|nahin|koi (bhi )?nahi|dono nahi|नहीं|नही|कोई नहीं|दोनों नहीं|نہیں|کوئی نہیں)\W*", re.IGNORECASE)
_OPEN_IT = re.compile(r"\W*((haan?|yes|ok|okay|acha|हाँ|जी|अच्छा)\W*)*((please )?(open|show) (it|that|this|the page|me)( page)?|take me there|go there|(usko |use |wo |isko |ye |woh )?(page )?(khol|dikha) ?(do|o|na|iye)?|kholo|dikhao|wahan le chalo|"
                      r"(उसको |उसे |वो |इसे |ये )?(पेज )?(खोल ?दो|खोलो|खोलिए|दिखाओ|दिखा ?दो|दिखाइए)|वहाँ ले चलो|(اسے |وہ )?(کھولو|کھول دو|دکھاؤ))\W*", re.IGNORECASE)


_WHAT_FOR = re.compile(r"\b(any way to|who|what|whether|meaning|i (want|wanna|need|would like) to (know|see|look|understand)|poochh?\w*|matlab|batata hai|samajhta|kis ?liye|kis ?kaam|kya hai|kaun|kitn[aei]|dikhta hai|hai kya|kya)\b|क्या|कौन|किसलिए|किस लिए|کیا|کون|کس لیے", re.IGNORECASE)


def about_now(text: str) -> bool:
    """The numbers and the work of this moment, advice in general, or a link: others know that."""
    from .leftoff import asked

    return not text or len(text) > 260 or bool(asked(text)) and not plainly(text) or bool(_LIVE.search(text) or _NOW.search(text) or _ADVICE.search(text)) or "http" in text


def names_a_clip(text: str) -> bool:
    return bool(_ONE.search(text)) and not re.search(r"\bhow (do|can|to)\b|\bkaise\b|कैसे|کیسے|\bwhere\b|\bkahan\b|कहाँ", text, re.IGNORECASE)


def asks(text: str) -> bool:
    """A question (or a complaint), not an order and not about the numbers of the moment."""
    if about_now(text) or names_a_clip(text):
        return False
    way = bool(_WAY.search(text))
    if told(text) and not way:
        return False
    return way or bool(_BOTHERS.search(text) or _CAN.search(text) or _TROUBLE.search(text) or _BACK.search(text) or _WHAT_FOR.search(text))


_ME = re.compile(r"\b(can|could|may|should|do|did|will|am|are) (i|we|my|anything|something)\b|\b(kya|to|toh) (main|mai|mein|hum|meri|mera|mere|humari)\b|\bsakt[aei] h(u|oo|un|oon|ai|ain)\b|सकत[ाेी] (हूँ|हूं|हैं)|سکت[ایے] (ہوں|ہیں)", re.IGNORECASE)
_IS_IT = re.compile(r"^\W*(?:so |and |but |hey |ok |okay )?(is|are|was|were|does|has|have|will|would|should|do(?! (it|that|this|clip|short|so|not|the|a|an|one|two|three|four|five|some|another|more|\d+)\b)|can(?! (you|u|we)\b)|could(?! (you|u|we)\b)) \w+|\b(does|do|will|can) (my|the|it|this|these|they|shorts|clips|videos)\b|"
                    r"^\W*(\w+\W+){0,2}?(is|are|was|were|does|do|did|has|have|will|would|should) (it|he|she|they|there|the|this|that|these|my|your|people|everyone|someone|any\w*|youtube|instagram|tiktok|clipforge)\b|\b(will|does|is) (it|there)\b|(\bkya|क्या|کیا|[?؟])\W*$", re.IGNORECASE)
#: asked of the assistant itself: "can you …?", "kar sakte ho?", "kar doge?" may be meant as an order
_POLITE = re.compile(r"\b(can|could|will|would|shall|should) (you|u|we)\b|\b(can|could|may) i (get|have|please)\b|\bsakt[ei] ho\b|\b(doge|dogi|dega|degi|denge|karoge|karogi|dijiyega|kijiyega)\b|सकत[ेी] हो|(दोगे|दोगी|देगा|देगी|करोगे|करोगी|दीजिएगा|कीजिएगा)|سکت[ےی] ہو", re.IGNORECASE)
_BIDS = re.compile(r"\b(do|de|dena|dijiye|kijiye|karna|karo|kar|rakho|rakhna|jao|lo|lena|batao|batana|sunao|dikhao|please|plz)\W*$|(दो|दे|देना|दीजिए|कीजिए|करना|करो|रखो|रखना|जाओ|लो|लेना|बताओ|सुनाओ|दिखाओ)\W*$|(دو|دینا|دیجیے|کیجیے|کرنا|کرو|رکھو|جاؤ|لو|بتاؤ)\W*$", re.IGNORECASE)


#: something bothers them: "the cuts keep chopping my words, sounds awful"
_BOTHERS = re.compile(r"\bh[iae]+ (nahi+n?|kat|nhi)\b|\bh[iae]+ ga[iy]\w*|ही (नहीं|कट)|\bnever (went|came|got|goes)\b|\b(likha|dikha) aa? ?rah[aei]\b|(लिखा|दिखा) (आ )?रह|\bphir bhi\b|फिर भी|پھر بھی|\b(still|but it) (posted|went|goes|did|does|came|comes|says|shows)\b|\bkeeps? (on )?\w+ing\b|\b(awful|annoying|ugly|horrible|terrible|sucks|irritating|weird)\b|\b(ajeeb|bekaar|bekar|ganda|gandi|kharab)\b|\b(band|gayab|ghayab) ho ga[iy]\w*|\b(jaa?|kar) rah[aei] (hai|h)\b|अजीब|बेकार|गंदा|गंदी|ख़राब|खराब|(बंद|ग़ायब|गायब) हो गए?ी?", re.IGNORECASE)
_THEN_DO = re.compile(r"\b(make|turn|remove|add|use|set|change|switch|put|stop|fix|delete|no more|kar ?do|karo|hata\w*|laga ?o|laga ?do|bana ?do)\b|(कर ?दो|करो|हटा|लगा|बना ?दो)", re.IGNORECASE)


_WAS = re.compile(r"^\W*\w+ (kiya|kia|kar ?diya|किया|कर ?दिया) (hua )?(tha|thi|था|थी)\b", re.IGNORECASE)


def told(text: str) -> bool:
    """Told to do it now; "pause kiya tha" only says that it was done."""
    return bool(_DO.search(text)) and not _WAS.search(text)


def bothers(text: str) -> bool:
    """Something went wrong for them: "it was paused and still went out"."""
    return bool(_BOTHERS.search(text) or _TROUBLE.search(text)) and plainly(text)


def not_heard(text: str) -> bool:
    """"I keep saying your name and it doesn't listen": it wants to be heard, not switched off."""
    found = find(text) if _BOTHERS.search(text) or _TROUBLE.search(text) else []
    return bool(found) and found[0].topic.key == "nothear" and found[0].score >= SAFE


def only_asks(text: str) -> bool:
    """Surely a question: whatever it names, nothing is to be switched, posted or changed ("PC band rahega to post hogi kya")."""
    if not text or _PATIENT.search(text) or _FASTER.search(text) or told(text) or _BIDS.search(text) or _POLITE.search(text) or names_a_clip(text) or "http" in text:
        return False
    return bool(_WAY.search(text) or _ME.search(text) or _IS_IT.search(text) or _BOTHERS.search(text) and not _THEN_DO.search(text))


# ------------------------------------------------------------------ the answer
def _filled(line: str, female: bool) -> str:
    from .smalltalk import voiced

    if "{templates}" in line:
        from ..templates import all_templates

        line = line.replace("{templates}", str(len(all_templates())))
    if "{version}" in line:
        from ..services.error_report import app_version

        line = line.replace("{version}", app_version())
    return voiced(line, female)


def _sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?।])\s+", text.strip()) if s]


def brief(text: str, hindi: bool, most: int = 210) -> tuple[str, str]:
    """What is said first in a call, and what is left for "go on": nobody listens to a whole page."""
    parts, said = _sentences(text), ""
    for i, part in enumerate(parts):
        if said and len(said) + len(part) > most:
            rest = " ".join(parts[i:])
            return said + (" और बताऊँ?" if hindi else " Shall I go on?"), rest
        said = f"{said} {part}".strip()
    return said, ""


def topic(key: str) -> Topic | None:
    return next((t for t in TOPICS if t.key == key), None)


def _card(found: Topic) -> list[dict]:
    return [{"type": "link", "href": found.page[0], "label": found.page[1]}] if found.page[0] else []


def _out(found: Topic, text: str, *, hindi: bool, spoken: bool, left: str = "") -> dict:
    first, rest = brief(text, hindi) if spoken else (text, "")
    left = " ".join(x for x in (rest, left) if x)
    return {"text": first, "topic": f"knows:{found.key}", "left": left, "cards": _card(found), "intent": "about_the_tool"}


def answer(text: str, *, hindi: bool, female: bool = False, spoken: bool = False, last: dict | None = None, anyway: bool = False) -> dict | None:
    """``{"text", "topic", "left", "cards"}``, or None when this is not a question about the tool, or not one it can answer for sure.

    ``anyway``: nobody could carry it out as an order, so what is known about it helps more than "I didn't understand".
    ``last``: what the answer before kept ({"topic": "knows:captions", "left": what was not said yet})."""
    lang = 1 if hindi else 0
    before = str((last or {}).get("topic") or "")
    about, _, or_that = before.removeprefix("knows:").partition("|") if before.startswith("knows:") else ("", "", "")
    if or_that and (other := topic(or_that)) and (_THAT.fullmatch(text or "") or asks_for(text, other, about)):  # "or did you mean …?"
        return _full(other, lang, female, hindi, spoken)
    if about and (was := topic(about)):
        if was.page[0] and _OPEN_IT.fullmatch(text or ""):
            name = was.page[1].removeprefix("Open ")
            return {"text": f"लीजिए, {name} खोल {'रही' if female else 'रहा'} हूँ।" if hindi else f"Opening {name}.", "topic": f"knows:{about}", "left": "", "intent": "about_the_tool",
                    "cards": [{**_card(was)[0], "go": True}]}
        if _MORE.fullmatch(text or ""):
            left = str((last or {}).get("left") or "")
            if left:
                return {**_out(was, left, hindi=hindi, spoken=spoken), "cards": _card(was)}
            return {"text": "इसके बारे में बस इतना ही। और कुछ पूछना हो तो पूछिए।" if hindi else "That's all there is to it. Ask me anything else.", "topic": "", "left": "", "cards": _card(was), "intent": "about_the_tool"}
    if before.startswith("knows?") and (of_these := [t for k in before[6:].split(",") if (t := topic(k))]):  # "do you mean A or B?"
        if _NEITHER.fullmatch(text or ""):
            return {"text": "अच्छा, तो ज़रा दूसरे लफ़्ज़ों में पूछिए।" if hindi else "Okay, then ask me in other words.", "topic": "", "left": "", "cards": [], "intent": "about_the_tool"}
        if picked := _picked(text, of_these):
            return _full(picked, lang, female, hindi, spoken)
    plain = asks(text)
    if not plain and (about_now(text) or not anyway and (names_a_clip(text) or told(text))):
        return None
    found = find(text, about=about)
    if not sure(found) or not plain and found[0].score < CLEAR:  # not worded as a question: only when it is plain what it is about
        return None
    said = _full(found[0].topic, lang, female, hindi, spoken)
    ahead = found[0].score - (found[1].score if len(found) > 1 else 0.0)
    if len(found) > 1 and found[0].score < SAFE and ahead < 0.25 and found[1].score >= 0.18 and frozenset((found[0].topic.key, found[1].topic.key)) not in _TWINS:  # it may well be the other one: say so, a "yes" gets it
        first, rest = brief(_filled((found[0].topic.en, found[0].topic.hi)[lang], female), hindi, most=150)
        other = found[1].topic
        said.update(text=(first.removesuffix(" और बताऊँ?") + f" या आप {other.name[1]} के बारे में पूछ रहे थे?") if hindi else first.removesuffix(" Shall I go on?") + f" Or did you mean {other.name[0]}?",
                    topic=f"knows:{found[0].topic.key}|{other.key}", left=" ".join(x for x in (rest, _filled(found[0].topic.more[lang], female)) if x))
    if found[0].topic.key in _YES and _ABLE.search(text) and not _WAY.search(text) and not re.match(r"(Yes|No|हाँ|नहीं)\b", said["text"]):
        said["text"] = ("हाँ! " if hindi else "Yes. ") + said["text"]
    return said


#: two subjects that say much the same: nobody is asked which of them was meant
_TWINS = frozenset(frozenset(p.split()) for p in ("phone phone_news", "pictures text_photo", "find moment", "where_clips myvideos", "where_clips save_file", "post post_now", "both_places post", "limits quota", "nolink link_refused",
                                                  "problem needs_you", "captions captions_big", "obs live", "gameplay gamer_cam", "stop pause_stop", "faster pc"))
#: "can you …?" gets its yes first, for the things that are simply so
_YES = frozenset(["phone", "dub", "voiceover", "memes", "music", "pictures", "background", "live", "folder", "silent", "instagram", "tiktok", "schedule", "post", "fonts", "captions", "broll", "effects", "framing", "cover", "brand", "hinglish", "claude", "otherpc", "looks", "find", "change", "undo", "templates", "count"])
_ABLE = re.compile(r"^\W*(\w+\s+){0,2}?(can|could|does|do|is it possible|are you able)\b|\bsakt[aei]\b|सकत|सकते|سکت", re.IGNORECASE)


def sure(found: list[Found]) -> bool:
    """Good enough to be the answer: much in common with the question, or less but far ahead of everything else."""
    if not found:
        return False
    ahead = found[0].score - (found[1].score if len(found) > 1 else 0.0)
    best = found[0]
    if best.strange > 0.3:  # "how do I learn to drive?"
        return best.score >= SURE + 0.12 and (best.known >= 2 or best.score >= 0.65) or best.score >= 0.37 and ahead >= 0.2 and best.known >= 2
    return best.score >= SURE or best.score >= 0.24 and ahead >= 0.09 and best.known >= 2


def plainly(text: str) -> bool:
    """Beyond doubt about one part of the tool, whatever else its words could mean ("does it post without asking?" is not "what is left to post?")."""
    found = find(text)
    return bool(found) and found[0].score >= SAFE and found[0].score - (found[1].score if len(found) > 1 else 0.0) >= 0.2


def _full(found: Topic, lang: int, female: bool, hindi: bool, spoken: bool) -> dict:
    return _out(found, _filled((found.en, found.hi)[lang], female), hindi=hindi, spoken=spoken, left=_filled(found.more[lang], female))


def _picked(text: str, of_these: list[Topic]) -> Topic | None:
    low = (text or "").lower() if len((text or "").split()) <= 6 else ""  # "the first one"; a longer sentence is a new question
    if len(of_these) > 2 and re.search(r"\b(third|last|tees?r[aei]|aakhri)\b|तीसर|आख़िरी|آخری|تیسر", low):
        return of_these[2]
    if len(of_these) == 1 and _THAT.fullmatch(text or ""):
        return of_these[0]
    if len(of_these) > 1 and re.search(r"\b(second|dusr[aei]|doosr[aei]|other|last)\b|दूसर|دوسر", low):
        return of_these[1]
    if re.search(r"\b(first|pehl[aei]|one)\b|पहल|پہل", low):
        return of_these[0]
    keys = {f.topic.key: f.score for f in find(text)}
    best = max(of_these, key=lambda t: keys.get(t.key, 0.0))
    return best if keys.get(best.key, 0.0) >= MAYBE else None


def asks_for(text: str, other: Topic, about: str) -> bool:
    """A few words that name the other one: "the schedule", "haan, music"."""
    if len(words(text or "")) > 4:
        return False
    found = {f.topic.key: f.score for f in find(text)}
    return found.get(other.key, 0.0) >= MAYBE and found.get(other.key, 0.0) > found.get(about, 0.0)


def guess(text: str, *, hindi: bool) -> dict | None:
    """Not sure, and no AI model to ask: "do you mean A or B?" instead of a wrong answer."""
    if about_now(text):
        return None
    found = find(text)
    near = [f for f in found if f.score >= (0.18 if asks(text) else MAYBE) and f.score >= found[0].score - 0.16][:3]
    if not near or near[0].strange > 0.36 or near[0].known < 2 and near[0].score < SURE:
        return None
    names = [f.topic.name[1 if hindi else 0] for f in near]
    if len(near) == 1:
        line = f"आप {names[0]} के बारे में पूछ रहे हैं?" if hindi else f"Do you mean {names[0]}?"
    elif hindi:
        line = f"ठीक से समझ नहीं आया। आप {', '.join(names[:-1])} के बारे में पूछ रहे हैं, या {names[-1]} के बारे में?"
    else:
        line = f"I'm not sure I got that. Do you mean {', '.join(names[:-1])}, or {names[-1]}?"
    return {"text": line, "topic": "knows?" + ",".join(f.topic.key for f in near), "left": "", "cards": [], "intent": "about_the_tool"}


def facts(text: str, most: int = 4) -> str:
    """What a connected AI model is told about the app for this question."""
    return "\n".join(f"- {f.topic.name[0]}: {_filled(f.topic.en, False)} {_filled(f.topic.more[0], False)}".rstrip() for f in find(text)[:most] if f.score >= 0.12)


def cards(text: str) -> list[dict]:
    """The page a question belongs to."""
    found = find(text)
    return _card(found[0].topic) if found else []
